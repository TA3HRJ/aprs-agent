"""
Station Database
================
In-memory database of all APRS stations heard in the current session.
Combines live APRS data with an optional static Turkey Repeaters JSON file.

Developed by TA3HX, TA3PKS & TA3EKM
"""
from __future__ import annotations

import bisect
import heapq
import json
import math
import re
import sqlite3
import threading
import time
from array import array
from collections import deque
from pathlib import Path
from typing import Any, Optional

from packet_parser import (
    OFFLINE_THRESHOLD,
    STATION_ICON,
    _latlon_to_locator,
    _on_earth,
    _plausible,
    classify_symbol,
    looks_like_callsign,
    misread_position,
    parse_packet,
)

# Every write in this module can collide with the registry flush, which
# rewrites the whole stations table once a minute and holds the write lock
# while it does: 9.95-18.24 s measured on 252,427 rows (2026-09-15). Python's
# default busy timeout is 5 s, and a write that waited that long was dropped -
# 13 of 247 propagation openings in a week. The wait has to outlast the
# flush. It is safe only off the event loop, which is where every caller in
# web_gui.py now runs; tools/check_db_lock.py holds both halves.
_BUSY_TIMEOUT_S = 60

# Readers do not wait for that flush at all in WAL mode; in the rollback
# journal they queued behind it, and the public map's timeline request took
# 8-9 s at the wrong second while its query needed 4 ms (2026-09-24,
# tools/check_db_wal.py). The mode lives in the file, so it is set by the
# first writable connection and this only remembers that it has been. Paths
# where it cannot hold (":memory:", a busy first attempt) are simply tried
# again next time.
_WAL_PATHS: set[str] = set()


def _connect(path: str, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect("file:%s?mode=ro" % path, uri=True,
                               timeout=_BUSY_TIMEOUT_S)
    con = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_S)
    if path not in _WAL_PATHS:
        try:
            if con.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal":
                _WAL_PATHS.add(path)
        except sqlite3.Error:
            pass
    return con

# US amateur prefixes: A[A-L], and K/N/W optionally followed by one letter,
# then a digit. Deliberately narrow — this is used to cast doubt on a station's
# position, so a false positive is worse than a miss.
_US_CALL_RE = re.compile(r"^(A[A-L]|[KNW][A-Z]?)[0-9]")
# The beacon text of a personal hotspot. Required alongside the callsign and
# hemisphere: on its own, "US callsign at an eastern longitude" also catches
# objects, non-amateur identifiers and people genuinely operating abroad — 610
# records live, against 178 with this signature present.
_HOTSPOT_RE = re.compile(r"MMDVM|D-?STAR|PI-?STAR|DMRGATEWAY", re.I)


# How close two stations must be before they are reported as possibly one site.
# REPORTED ONLY — it never affects whether a cell alerts. Position cannot tell a
# club site with two callsigns from two neighbours with separate power, and
# collapsing the second case would delete a real independent witness. The number
# is published so the judgement can be made by someone who knows the difference.
_SITE_RADIUS_KM = 0.2


def _call_owner(callsign: str) -> str:
    """The operator behind an SSID. `KC9QAA-B` and `KC9QAA-N` are one person."""
    return callsign.split("-")[0].split(" ")[0]


def owner_sites(calls) -> int:
    """Distinct operators among a set of silent stations.

    F-25. The detector counts callsigns, and a callsign is not a witness — three
    SSIDs of one base callsign are three radios in one shack, sharing one aerial,
    one power strip and one internet connection. They cannot fail independently,
    so counting them as three observations of a regional event is counting the
    same observation three times. NM58 reached the operator as an outage in
    China on exactly this arithmetic.

    Unambiguous by construction, which is why this is the count that qualifies
    an alert while the proximity one below only gets reported.
    """
    return len({_call_owner(c) for c in calls})


def colocated_sites(calls, pos: dict) -> int:
    """Distinct sites, merging both same-operator and same-place stations.

    Reported, never acted on — see _SITE_RADIUS_KM.
    """
    groups: list[list[str]] = []
    for c in calls:
        groups.append([c])

    def near(a: str, b: str) -> bool:
        pa, pb = pos.get(a), pos.get(b)
        if not pa or not pb or pa[0] is None or pb[0] is None:
            return False
        dla = math.radians(pb[0] - pa[0])
        dlo = math.radians(pb[1] - pa[1])
        h = (math.sin(dla / 2) ** 2
             + math.cos(math.radians(pa[0])) * math.cos(math.radians(pb[0]))
             * math.sin(dlo / 2) ** 2)
        return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h))) <= _SITE_RADIUS_KM

    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                if any(_call_owner(x) == _call_owner(y) for x in a for y in b) \
                        or any(near(x, y) for x in a for y in b):
                    groups[i] = a + b
                    groups.pop(j)
                    merged = True
                    break
            if merged:
                break
    return len(groups)


# APRS-IS core servers. A station whose q-construct names one of these did not
# arrive through anybody's igate — it opened its own internet connection to the
# backbone, which is what a phone app or an internet-connected tracker does.
#
# Deliberately narrow: `T2*` is the tier-2 naming convention and is
# unambiguous. Matching more loosely would start discounting real igates, and a
# real igate wrongly discounted is a worse error than a backbone server missed.
_BACKBONE_GATE_RE = re.compile(r"^(T2[A-Z0-9]*|FIRST|SECOND|THIRD|FOURTH|FIFTH)$",
                               re.IGNORECASE)


def is_backbone_gate(gate: str) -> bool:
    """True when the 'gate' is the internet rather than an igate: an APRS-IS
    core server, or "TCPIP/<login>" - a packet injected over the internet
    under someone else's login (F-2026-10-06-03)."""
    g = (gate or "").strip()
    return g.upper().startswith("TCPIP/") or bool(_BACKBONE_GATE_RE.match(g))


def gate_independence(gate_of: dict, calls) -> "tuple[int, int, int]":
    """(independent gates, self-gated stations, backbone-gated stations).

    Two kinds of gate are not evidence of an independent observation path, and
    both were being counted as if they were:

    *Self-gated.* A Pi-Star that reaches APRS-IS through its own `-BS` uplink is
    not using a gate, it *is* its own gate. That is what made four boxes in one
    house look like four independently-observed witnesses in NM58.

    *Backbone.* A station gated by `T2HK` reached the backbone over its own
    internet connection. Four such stations name four different T2 servers —
    because rotate.aprs2.net hands out a different one on each reconnect — and
    the detector read that as four independent paths. Measured 2026-08-14: China
    held 6.1% of the registry and produced 77.1% of all silence cells, a 12.7x
    over-representation, and every gate behind those 27 cells was a T2 server.
    Not one local igate among them. Their silence is an internet or app
    dropout; it cannot support a claim about a region's power or radio
    infrastructure, which is what `outage` had been asserting for all 27.
    """
    indep, selfed, backbone = set(), 0, 0
    for c in calls:
        gw = gate_of.get(c)
        if not gw:
            continue
        if _call_owner(gw) == _call_owner(c):
            selfed += 1
        elif is_backbone_gate(gw):
            backbone += 1
        else:
            indep.add(gw)
    return len(indep), selfed, backbone


# ── Callsign region corroboration ──────────────────────────────────────────
#
# Six outside readings of propagation bundles agreed on one thing: the third
# question — is this RF path physically real — could not be answered at all,
# because both positions are self-reported and nothing in the file corroborated
# them. Every reading said "unverified" at ~95%, which is correct and useless.
#
# A callsign prefix is allocated by country, and an operator's own transmitted
# position either falls inside that allocation or does not. It is not proof:
# consistency is weak (an error inside the right country still looks fine), and
# inconsistency is ambiguous (a wrong position, or an operator away from home).
# But it is the one independent fact available, and stating it beats leaving the
# question blank.
#
# Measured on 147,307 positioned stations, 2026-08-15: 64% carry a real callsign
# shape at all — the rest are APRS object and item names, which an earlier
# version of this judged as if they were callsigns and reported 18% of the
# world as misplaced. Of the callsign-shaped ones the table recognises 96.6%,
# and 5.8% of those sit outside their allocation.
_CALLSIGN_SHAPE = re.compile(r"^[A-Z0-9]{1,2}[0-9][A-Z]{1,4}$")

# prefix -> (name, south, west, north, east). Conservative by design: a country
# appears only if its allocation is unambiguous and a box means something for
# it. Anything absent returns "unknown", which is an honest answer where a
# wrong box would be worse than none.
_REGIONS = [
    (r"^(TA|TB|TC|YM)",            "Turkey",         35.5,  25.5,  42.5,  45.0),
    (r"^(F[0-9]|TM|TK|HW|HX|HY)",  "France",         41.0,  -5.5,  51.5,   9.8),
    (r"^(D[A-R])",                 "Germany",        47.0,   5.5,  55.2,  15.2),
    (r"^(EA|EB|EC|ED|EE|EF|EG|EH)","Spain",          35.8, -18.5,  44.0,   4.5),
    (r"^(I[0-9]|IK|IZ|IW|IU|IT|IR|IQ|IN|IO|II)", "Italy", 35.4, 6.5, 47.1, 18.6),
    (r"^(G[0-9]|M[0-9]|2E|G[A-Z]|M[A-Z])", "UK",     49.8, -8.7,  61.0,   2.0),
    (r"^(HB)",                     "Switzerland",    45.8,   5.9,  47.9,  10.5),
    (r"^(OE)",                     "Austria",        46.3,   9.5,  49.1,  17.2),
    (r"^(S5)",                     "Slovenia",       45.4,  13.3,  46.9,  16.7),
    (r"^(SP|SN|SO|SQ|SR|3Z|HF)",   "Poland",         49.0,  14.1,  54.9,  24.2),
    (r"^(OK|OL)",                  "Czechia",        48.5,  12.0,  51.1,  18.9),
    (r"^(OM)",                     "Slovakia",       47.7,  16.8,  49.7,  22.6),
    (r"^(HA|HG)",                  "Hungary",        45.7,  16.1,  48.6,  22.9),
    (r"^(YO|YP|YQ|YR)",            "Romania",        43.6,  20.2,  48.3,  29.7),
    (r"^(LZ)",                     "Bulgaria",       41.2,  22.3,  44.3,  28.7),
    (r"^(SV|SW|SX|SY|SZ|J4)",      "Greece",         34.7,  19.3,  41.8,  29.7),
    (r"^(9A)",                     "Croatia",        42.3,  13.4,  46.6,  19.5),
    (r"^(E7)",                     "Bosnia",         42.5,  15.7,  45.3,  19.7),
    (r"^(YT|YU|YZ)",               "Serbia",         42.2,  18.8,  46.2,  23.1),
    (r"^(Z3)",                     "North Macedonia",40.8,  20.4,  42.4,  23.1),
    (r"^(ZA)",                     "Albania",        39.6,  19.2,  42.7,  21.1),
    (r"^(LA|LB|LC|LN)",            "Norway",         57.9,   4.0,  71.4,  31.2),
    (r"^(SM|SA|SB|SC|SD|SE|SF|SG|SH|SI|SJ|SK|SL|7S|8S)", "Sweden", 55.3, 10.9, 69.1, 24.2),
    (r"^(OH|OF|OG|OI)",            "Finland",        59.7,  19.1,  70.1,  31.6),
    (r"^(OZ|OU|OV|5P|5Q)",         "Denmark",        54.5,   8.0,  57.8,  15.2),
    (r"^(PA|PB|PC|PD|PE|PF|PG|PH|PI)", "Netherlands",50.7,   3.3,  53.6,   7.3),
    (r"^(ON|OO|OP|OQ|OR|OS|OT)",   "Belgium",        49.4,   2.5,  51.6,   6.5),
    (r"^(CT|CQ|CR|CS)",            "Portugal",       36.9, -31.5,  42.2,  -6.1),
    (r"^(EI|EJ)",                  "Ireland",        51.3, -10.6,  55.5,  -5.9),
    (r"^(LY)",                     "Lithuania",      53.8,  20.9,  56.5,  26.9),
    (r"^(YL)",                     "Latvia",         55.6,  20.9,  58.1,  28.3),
    (r"^(ES)",                     "Estonia",        57.5,  21.7,  59.7,  28.3),
    (r"^(UR|US|UT|UU|UV|UW|UX|UY|UZ|EM|EN|EO)", "Ukraine", 44.3, 22.1, 52.4, 40.3),
    (r"^(EU|EV|EW)",               "Belarus",        51.2,  23.1,  56.2,  32.8),
    (r"^(4X|4Z)",                  "Israel",         29.4,  34.2,  33.4,  35.9),
    (r"^(5B|C4|P3)",               "Cyprus",         34.5,  32.2,  35.8,  34.7),
    (r"^(VK)",                     "Australia",     -44.0, 112.0, -10.0, 154.0),
    (r"^(ZL|ZM)",                  "New Zealand",   -47.5, 166.0, -34.0, 179.0),
    (r"^(B[A-Z])",                 "China",          17.9,  73.4,  53.6, 134.8),
    (r"^(BV)",                     "Taiwan",         21.8, 119.3,  25.4, 122.1),
    (r"^(J[A-S]|7[J-N]|8[J-N])",   "Japan",          24.0, 122.9,  45.6, 146.0),
    (r"^(HL|DS|DT|6K|6L|6M|6N)",   "South Korea",    33.0, 125.0,  38.7, 129.7),
    (r"^(9M|9W)",                  "Malaysia",        0.8,  99.6,   7.4, 119.3),
    (r"^(9V)",                     "Singapore",       1.1, 103.6,   1.5, 104.1),
    (r"^(HS|E2)",                  "Thailand",        5.6,  97.3,  20.5, 105.7),
    (r"^(YB|YC|YD|YE|YF|YG|YH|8A|8B|7A|7B)", "Indonesia", -11.1, 95.0, 6.1, 141.1),
    (r"^(DU|DV|DW|DX|DY|DZ|4D|4E|4F|4G|4H|4I)", "Philippines", 4.6, 116.9, 21.1, 126.6),
    (r"^(VU|AT|AU|AV|AW)",         "India",           6.7,  68.1,  35.5,  97.4),
    (r"^(9K)",                     "Kuwait",         28.5,  46.5,  30.1,  48.4),
    (r"^(A6|A9|A4|A7)",            "Gulf",           22.6,  50.7,  26.6,  59.9),
    (r"^(ZS|ZR|ZT|ZU)",            "South Africa",  -35.0,  16.4, -22.1,  32.9),
    (r"^(PY|PP|PQ|PR|PS|PT|PU|PV|PW|ZV|ZW|ZX|ZY|ZZ)", "Brazil", -34.0, -74.0, 5.3, -34.8),
    (r"^(LU|AY|AZ|L[2-9])",        "Argentina",     -55.1, -73.6, -21.8, -53.6),
    (r"^(CE|CA|CB|CC|XQ|XR|3G)",   "Chile",         -56.0, -75.7, -17.5, -66.4),
    (r"^(XE|XF|4A|4B|4C|6D|6E|6F|6G|6H|6I|6J)", "Mexico", 14.5, -118.4, 32.7, -86.7),
    (r"^(VE|VA|VO|VY|CF|CG|CH|CI|CJ|CK|XJ|XK|XL|XM|XN|XO)", "Canada", 41.6, -141.0, 83.2, -52.6),
    # United States, mainland only. KH6/KL7 and the other island prefixes are
    # deliberately absent rather than widening the box to the Pacific, which
    # would make the test meaningless for the 48 states.
    (r"^(A[A-L]|[KNW][A-Z]?[0-9])","USA (mainland)", 24.4, -125.0,  49.4,  -66.9),
    (r"^(R[A-Z]|U[A-I])",          "Russia",         41.1,  19.6,  77.7, 190.0),
    (r"^(4L)",                     "Georgia",        41.0,  40.0,  43.6,  46.7),
    (r"^(EK)",                     "Armenia",        38.8,  43.4,  41.3,  46.6),
    (r"^(EP|EQ)",                  "Iran",           25.0,  44.0,  39.8,  63.3),
    (r"^(9N)",                     "Nepal",          26.3,  80.0,  30.5,  88.2),
    (r"^(S2)",                     "Bangladesh",     20.6,  88.0,  26.6,  92.7),
    (r"^(4S)",                     "Sri Lanka",       5.9,  79.6,   9.9,  81.9),
    (r"^(HZ|7Z|8Z)",               "Saudi Arabia",   16.3,  34.5,  32.2,  55.7),
    (r"^(SU)",                     "Egypt",          21.9,  24.7,  31.7,  36.9),
    (r"^(CN)",                     "Morocco",        27.6, -13.2,  35.9,  -1.0),
    (r"^(3V|TS)",                  "Tunisia",        30.2,   7.5,  37.5,  11.6),
    (r"^(5T)",                     "Mauritania",     14.7, -17.1,  27.3,  -4.8),
    (r"^(TF)",                     "Iceland",        63.2, -24.6,  66.6, -13.5),
    (r"^(LX)",                     "Luxembourg",     49.4,   5.7,  50.2,   6.5),
    (r"^(9H)",                     "Malta",          35.8,  14.1,  36.1,  14.6),
]
_REGIONS_C = [(re.compile(p), n, s, w, no, e) for p, n, s, w, no, e in _REGIONS]


def callsign_region(callsign: str) -> Optional[dict]:
    """The area a callsign's prefix is allocated to, or None if not known."""
    base = (callsign or "").split("-")[0].split(" ")[0].upper()
    if not _CALLSIGN_SHAPE.match(base):
        return None
    for rx, name, s, w, n, e in _REGIONS_C:
        if rx.match(base):
            return {"region": name, "bbox": [s, w, n, e]}
    return None


def position_corroboration(callsign: str, lat, lon) -> dict:
    """Does a station's own reported position agree with its own callsign?

    Deliberately three-valued. `null` means the prefix is not in the table or
    the identifier is not a callsign at all, and saying so is better than
    guessing — an APRS object named TABOR is not a Turkish station.
    """
    out = {"callsign": callsign, "consistent": None, "region": None}
    if lat is None or lon is None:
        out["note"] = "no position reported"
        return out
    # 0,0 is not a place anyone transmits from; it is an unset GPS. Worth its
    # own note because it is unambiguous where the region test is not.
    if abs(lat) < 0.001 and abs(lon) < 0.001:
        out["consistent"] = False
        out["note"] = ("position is 0,0 — an unset GPS rather than a location, "
                       "so any distance computed from it is meaningless")
        return out
    reg = callsign_region(callsign)
    if not reg:
        out["note"] = ("no allocation known for this identifier — either the "
                       "prefix is not in the table or this is an APRS object "
                       "name rather than a callsign")
        return out
    s, w, n, e = reg["bbox"]
    out["region"] = reg["region"]
    out["consistent"] = bool(s <= lat <= n and w <= lon <= e)
    out["note"] = ("position falls inside the area this prefix is allocated to"
                   if out["consistent"] else
                   "position falls OUTSIDE the area this prefix is allocated "
                   "to — either the position is wrong, or the operator is "
                   "transmitting away from home, and this evidence cannot "
                   "separate those")
    return out


def suspect_position(rec) -> bool:
    """True when a station's own beacon puts a US callsign in the east.

    F-33. MMDVM/Pi-Star hotspots whose configured longitude has lost its minus
    sign transmit `09047.94E` where they mean `09047.94W`, which puts a
    St. Louis D-Star gateway in western China. The control case is the same
    operator's tracker, which sends the same coordinate as `09047.93W` and maps
    correctly — so the packet really does say E and the parser is decoding it
    correctly. There is nothing to fix in the decode.

    But a silence cell built out of these is counting witnesses that are not
    where it believes they are, and NM58 — four "stations", two sites, all of
    them actually in Missouri and Illinois — reached the operator as a regional
    outage in China. They are flagged rather than dropped: a station on the
    wrong continent should be a visible doubt, not a silent subtraction from a
    number someone is reading.
    """
    lon = getattr(rec, "lon", None)
    if lon is None or not (20.0 < lon < 170.0):
        return False
    base = rec.callsign.split("-")[0].split(" ")[0]
    if not _US_CALL_RE.match(base):
        return False
    return bool(_HOTSPOT_RE.search(rec.comment or ""))


# The NWS APRS gateway broadcasts severe-weather products as ORDINARY
# STATIONS, not as objects: `TBWSVR`, `CTPSVR`, `ABRSVS` and ~200 more, one
# per weather-service office per product. Their traffic is a message addressed
# to `NWS-WARN`:
#
#     TBWSVR  :NWS-WARN :171915z,SVR_STORM,FLC053{R00AA
#     INDFLS  :NWS-WARN :130200z,FLOOD,INC015,INC181{D20AA
#
# Matched on the addressee rather than on the callsign. The tempting rule is
# "no digit in the base callsign", which the README already states as the way
# to tell a service addressee from an allocated callsign — and it is true of
# every one of these. It was measured and rejected: 2,215 positioned stations
# in the live registry carry no digit, and roughly half of them are REAL
# transmitters using tactical names (`SADDLE` — South Saddle Mountain
# digipeater, `HOGBAK-10`, `EUGENE`, `KYIV-1`). A mountain digipeater going
# quiet is exactly the news this detector exists for. See F-2026-08-26-07.
_NWS_PRODUCT_RE = re.compile(r":\s*NWS-WARN\s*:", re.IGNORECASE)


def binom_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p), summed in log space. The quake watch's
    test (F-2026-10-10-02): k stations quiet near a quake out of n, when the
    rest of the world lost a share p of its own at the same moment."""
    if k <= 0:
        return 1.0
    if n <= 0 or k > n or p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lp, lq, base = math.log(p), math.log1p(-p), math.lgamma(n + 1)
    total = 0.0
    for x in range(k, n + 1):
        t = (base - math.lgamma(x + 1) - math.lgamma(n - x + 1)
             + x * lp + (n - x) * lq)
        total += math.exp(t)
        if t < -60 and x > n * p:
            break                   # past the mode, the rest cannot matter
    return min(1.0, total)


def is_event_broadcast(rec) -> bool:
    """True for a station whose transmissions are events, not a heartbeat.

    Silence detection rests entirely on cadence: a station is silent when the
    gap since its last packet exceeds 3x its own smoothed beacon interval. A
    weather-warning broadcaster has no such interval to exceed. It transmits
    while a severe thunderstorm warning is in force and says nothing for the
    days or weeks between — so its "silence" is fair weather, reported as a
    regional radio outage.

    The object exclusion two lines above this one in `silence_cells` already
    carries the right intent — *event advisory, expires by design* — and
    misses these only because they arrive as stations. A validity rule
    enforced at one entrance is not enforced.

    Measured over 14 days of stored snapshots: 3,250 of 21,886 cell-snapshots
    (14.9%) held at least one of these, and **503 consisted of nothing else**.
    `EN03`, the cell F-25 was written from, is one of them — six silent
    "stations", all of them expired warnings from three weather offices, and
    the "two pairs a hundred metres apart" are each office's SVR and SVS
    sharing one position.
    """
    return bool(_NWS_PRODUCT_RE.search(getattr(rec, "comment", "") or ""))


# An earthquake report sent as an Object (F-2026-12-05-02). Several stations
# turn the same national and USGS catalogues into objects, each quake under a
# new name that is never killed: 295 of them heard in 24 h on 2026-12-05, from
# at least four sources, many below M2.5. The map's own quake layer is the
# USGS one, so they are hidden there unless asked for. Read from the stored
# comment, which for an object is its whole information field, symbol
# included. Measured on 65,782 stored objects: every match read as a quake.
_QUAKE_WORD_RE = re.compile(
    # Whole words: QUAKERTOWN, PA sends traffic and fire objects.
    r"\b(?:(?:earth\s*)?quakes?|deprem\w*|seism\w*|sism[aio]\w*"
    r"|terremoto\w*|erdbeben)\b",
    re.IGNORECASE)
# "M2.9 KUCUKLU", "EQM=3.4", "ML 2.0", "MAG:3.5", "Magnitudo:4.1"
_QUAKE_MAG_RE = re.compile(
    r"(?:^|[\s!Q])M[LDWwbs]?\s*=?\s*\d\.\d\b"
    r"|\bmag(?:nitud\w*)?\s*[:=]?\s*\d", re.IGNORECASE)
# The QUAKE feed's own shape after a \Q symbol: " 4.4 69.317km Dec03 ..."
_QUAKE_Q_RE = re.compile(r"^\s*\d(?:\.\d+)?\s+\d[\d.]*\s*km\b")
# An object's header up to and including the symbol code of an uncompressed
# position; the text follows. Searched whole, "QSeismos" has no word
# boundary before the S.
_OBJ_HEAD_RE = re.compile(r";.{9}[*_]\d{6}[zh/].{18}.")


def is_quake_object(rec) -> bool:
    """True for an Object that reports an earthquake. Stations are never
    included: a seismograph or a station beaconing "EQ M2.0" stays on the map
    as what it is."""
    if not getattr(rec, "is_object", False):
        return False
    c = getattr(rec, "comment", "") or ""
    if not c:
        return False
    m = _OBJ_HEAD_RE.match(c)
    text = c[m.end():] if m else c
    if _QUAKE_WORD_RE.search(text) or _QUAKE_MAG_RE.search(text):
        return True
    return (getattr(rec, "symbol", "") == "Q"
            and bool(_QUAKE_Q_RE.search(text)))


# From this magnitude the map shows a quake Object without being asked, with
# the quake symbol whatever symbol it came with (F-2026-12-06-01). The page
# has the same number.
QUAKE_MAP_MIN_MAG = 4.0

# The magnitude a quake Object states (F-2026-12-06-01), in the order the
# formats were found: "M2.9", "EQM=3.4", "ML 2.0"; "MAG:3.5", "Magnitud 3";
# a quake word then the number ("Earthquake 5.4", "Seismos 1.1R"); the QUAKE
# feed's " 4.4 69.317km". One digit before the point: "Terremoto 2026" is
# not a magnitude.
_QUAKE_MAGNUM_RES = (
    re.compile(r"(?:^|[\s!Q])M[LDWwbs]?\s*=?\s*(\d(?:\.\d+)?)(?!\d)"),
    re.compile(r"\bmag(?:nitud\w*)?\s*[:=]?\s*(\d(?:\.\d+)?)(?!\d)",
               re.IGNORECASE),
    re.compile(r"\b(?:(?:earth\s*)?quakes?|deprem\w*|seism\w*|sism[aio]\w*"
               r"|terremoto\w*|erdbeben)\s*[:=]?\s*(\d(?:\.\d+)?)(?!\d)",
               re.IGNORECASE),
    re.compile(r"^\s*(\d(?:\.\d+)?)\s+\d[\d.]*\s*km\b"),
)


def quake_magnitude(rec) -> Optional[float]:
    """The magnitude a quake Object states, or None when it states none
    that can be read. Only asked of what is_quake_object() took."""
    c = getattr(rec, "comment", "") or ""
    m = _OBJ_HEAD_RE.match(c)
    text = c[m.end():] if m else c
    for rx in _QUAKE_MAGNUM_RES:
        g = rx.search(text)
        if g:
            return float(g.group(1))
    return None


# The payload of an NWS product, past the addressee:
#   :NWS-WARN :182230z,SVR_STORM,PAC023,PAC047,PAC083{G30AA
#            issued ^^^^^^^  ^^^^^^^^^ product   ^^^^^^ FIPS areas
_NWS_BODY_RE = re.compile(
    r":\s*NWS-WARN\s*:\s*(\d{6})z\s*,\s*([A-Z_]+)\s*,?\s*([A-Z0-9,]*)",
    re.IGNORECASE)


def parse_hazard(parsed: dict[str, Any]) -> Optional[dict[str, Any]]:
    """One weather-service warning, from the packet that carries it.

    Read from the LIVE packet rather than from the station record, and that
    distinction is the whole reason this function exists. `update_from_parsed`
    sets `comment` only when the field is still empty, so a station's stored
    comment is its FIRST warning, not its current one — the registry showed
    day-13 and day-17 products on 2026-08-26. A table fed from there would
    record history that had already scrolled past.

    Returns None for anything that is not an NWS product.
    """
    m = _NWS_BODY_RE.search(str(parsed.get("comment") or ""))
    if not m:
        return None
    issued, product, areas = m.group(1), m.group(2).upper(), m.group(3)
    return {
        "callsign": parsed.get("callsign", ""),
        "issued": issued,                  # DDHHMM in UTC, as transmitted
        "product": product,                # SVR_STORM, FLASH_FLOOD, TORNADO…
        "areas": ",".join(a for a in areas.split(",") if a),
        # Deliberately absent here. A warning arrives as a MESSAGE and carries
        # no position — the first live rows landed with an empty cell, which
        # broke the only join this table exists for. The position comes from
        # the station's own separate beacon, so the caller supplies it from
        # the record (F-2026-08-26-11).
        "lat": None, "lon": None,
    }


def _hazard_cell(lat, lon) -> str:
    """The Maidenhead square a warning is filed under: its office's own
    beacon position, not the warned counties. The table and the in-memory
    copy the silence readers use key on this one function, so the live
    annotation joins exactly as the measurement did (F-2026-11-01-02)."""
    if lat is None or lon is None:
        return ""
    try:
        return _latlon_to_locator(float(lat), float(lon))[:4].upper()
    except Exception:
        return ""


def record_hazards(path: str, rows: list[dict[str, Any]]) -> int:
    """Append hazard warnings, one row per (callsign, issued).

    Event-driven and deduplicated on the pair, because a warning beacons for
    as long as it is in force — a row per packet would store the same warning
    hundreds of times. Pruned on the same retention window as the other
    histories.

    This stores and decides nothing. It exists because the question it will
    answer cannot be asked yet: a silence cell can only be correlated against
    a warning that was ACTIVE at the time, and an NWS callsign is reused for
    every new product from that office, so the registry holds one timestamp
    per office and no history at all (F-2026-08-26-10). Fourteen days of this
    table makes the question answerable; until then nothing reads it.
    """
    if not rows:
        return 0
    con = _connect(path)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS hazard_history ("
            "ts INTEGER, callsign TEXT, issued TEXT, product TEXT, "
            "areas TEXT, lat REAL, lon REAL, cell TEXT, "
            "PRIMARY KEY (callsign, issued))")
        con.execute("CREATE INDEX IF NOT EXISTS idx_hazard_cell_ts "
                    "ON hazard_history (cell, ts)")
        n = 0
        for r in rows:
            cell = _hazard_cell(r.get("lat"), r.get("lon"))
            cur = con.execute(
                "INSERT OR IGNORE INTO hazard_history VALUES (?,?,?,?,?,?,?,?)",
                (int(r.get("ts") or time.time()), r.get("callsign", ""),
                 r.get("issued", ""), r.get("product", ""),
                 r.get("areas", ""), r.get("lat"), r.get("lon"), cell))
            n += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        con.execute("DELETE FROM hazard_history WHERE ts < ?",
                    (int(time.time()) - StationDB._HISTORY_RETENTION_S,))
        con.commit()
        return n
    except sqlite3.Error:
        return 0
    finally:
        con.close()


# A hard ceiling on stored messages, independent of the time window. The
# scope filter below is driven by the operator's own station filter, and a
# filter of "*" with the world feed on would otherwise store 48,000 rows a
# day — measured on the live feed, 2026-09-01. Fourteen days bounds the age;
# this bounds the size whatever the filter says.
#
# 20,000 until v3.3.44. Measured 2026-12-05 (F-2026-12-05-08): the cap held
# 1.99 days, because a net's check-ins are copied to every member - 18,230
# rows in twelve hours of APRS Thursday, one check-in to 302 stations - and
# each Thursday evicted the week. With each fan-out stored once (below) the
# same 20,000 rows are ~2,130, about 1,065 a day: fourteen days is ~15,000.
# 60,000 leaves room for a bot loop (9,709 rows in a day, F-2026-09-27-01)
# without the cap deciding the age again. ~80 bytes a row: about 5 MB.
_MSG_HISTORY_MAX_ROWS = 60000

# A message copied to many stations - a net's check-in to every member, the
# same text from the same sender to one recipient after another - is one
# message. Stored once, with `fanout` counting the recipients. Measured on
# 2026-12-05: collapsing within 600 s, 1,800 s or 3,600 s of the first copy
# leaves 2,190, 2,131 and 2,093 of 20,000 rows; 1,800 s is taken.
_MSG_FANOUT_WINDOW_S = 1800


def _fold_fanout(con: "sqlite3.Connection") -> int:
    """Fold the fan-out copies an existing table holds into their first row
    (the rule record_messages applies on the way in). Returns rows removed."""
    first: "dict[tuple, tuple[int, int, str]]" = {}
    drop: "list[int]" = []
    add: "dict[int, int]" = {}
    for rowid, ts, d, frm, to, text in con.execute(
            "SELECT rowid, ts, dir, from_call, to_call, text "
            "FROM message_history WHERE COALESCE(channel, 'APRS') = 'APRS' "
            "ORDER BY ts, rowid"):
        k = (d, frm, text)
        g = first.get(k)
        if g and ts - g[1] <= _MSG_FANOUT_WINDOW_S and to != g[2]:
            drop.append(rowid)
            add[g[0]] = add.get(g[0], 0) + 1
            continue
        if not g or ts - g[1] > _MSG_FANOUT_WINDOW_S:
            first[k] = (rowid, ts, to)
    for rowid, k in add.items():
        con.execute("UPDATE message_history SET fanout = COALESCE(fanout, 1) + ? "
                    "WHERE rowid = ?", (k, rowid))
    for i in range(0, len(drop), 500):
        part = drop[i:i + 500]
        con.execute("DELETE FROM message_history WHERE rowid IN (%s)"
                    % ",".join("?" * len(part)), part)
    return len(drop)


def record_messages(path: str, rows: "list[dict[str, Any]]") -> int:
    """Append APRS messages worth keeping, and prune on age and on count.

    The Messages panel is a 400-entry in-memory ring. Measured on the live
    world feed on 2026-09-01 that is **twelve minutes**, of which 0 rows
    involved the gateway and 7 of 400 involved the operator's own prefixes:
    98% of what it holds is other people's traffic, and the one conversation
    the operator wants is the one it never has. A restart empties it as well.

    So the ring stays as it is — it is the live view of a firehose and it is
    good at that — and the small fraction worth keeping is written here
    instead. What counts as worth keeping is decided by the caller.

    Deduplicated on the message itself rather than on arrival: the same
    message reaches us once per igate that gated it, and the in-memory
    de-duplication window does not survive a restart.
    """
    if not rows:
        return 0
    con = _connect(path)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS message_history ("
            "ts INTEGER, dir TEXT, from_call TEXT, to_call TEXT, "
            "text TEXT, msg_id TEXT, channel TEXT, kind TEXT, "
            "fanout INTEGER DEFAULT 1, "
            "PRIMARY KEY (ts, from_call, to_call, msg_id, text))")
        # The primary key leads with ts, so a lookup by correspondent cannot
        # use it — the same trap silence_history hit and had to be indexed out
        # of. Both directions get an index because the gateway appears as
        # to_call on the question and from_call on the answer.
        con.execute("CREATE INDEX IF NOT EXISTS idx_msg_to_ts "
                    "ON message_history (to_call, ts)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_msg_from_ts "
                    "ON message_history (from_call, ts)")
        cols = {c[1] for c in con.execute("PRAGMA table_info(message_history)")}
        if "fanout" not in cols:
            # A table from before v3.3.44: add the column and fold the
            # fan-out copies it already holds, once
            con.execute("ALTER TABLE message_history "
                        "ADD COLUMN fanout INTEGER DEFAULT 1")
            _fold_fanout(con)
        n = 0
        for r in rows:
            ts = int(r.get("ts") or time.time())
            frm = (r.get("from") or "").upper()
            to = (r.get("to") or "").upper()
            text = r.get("text", "")
            d = r.get("dir", "")
            if (r.get("channel") or "APRS") == "APRS":
                # the same text from the same sender to another recipient,
                # within the window of its first copy: one more recipient
                hit = con.execute(
                    "SELECT rowid, to_call FROM message_history "
                    "WHERE from_call = ? AND ts BETWEEN ? AND ? AND dir = ? "
                    "AND text = ? AND channel = 'APRS' ORDER BY ts LIMIT 1",
                    (frm, ts - _MSG_FANOUT_WINDOW_S, ts, d, text)).fetchone()
                if hit and hit[1] != to:
                    con.execute("UPDATE message_history SET fanout = "
                                "COALESCE(fanout, 1) + 1 WHERE rowid = ?",
                                (hit[0],))
                    continue
            cur = con.execute(
                "INSERT OR IGNORE INTO message_history (ts, dir, from_call, "
                "to_call, text, msg_id, channel, kind, fanout) "
                "VALUES (?,?,?,?,?,?,?,?,1)",
                (ts, d, frm, to, text, str(r.get("msg_id") or ""),
                 r.get("channel", ""), r.get("kind", "")))
            n += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        con.execute("DELETE FROM message_history WHERE ts < ?",
                    (int(time.time()) - StationDB._HISTORY_RETENTION_S,))
        # Age is not enough on its own; see _MSG_HISTORY_MAX_ROWS. The cap
        # bounds the station-filter traffic, channel "APRS", and leaves the
        # service's own conversations - the AI gateway and the bridges, a few
        # dozen rows a day - to the age limit alone, since keeping them is
        # what this table is for. Counted across all channels, a two-bot loop
        # of 6,102 messages on 2026-09-25 evicted three people's questions to
        # DMWGPT (F-2026-09-27-01).
        con.execute(
            "DELETE FROM message_history WHERE channel = 'APRS' AND rowid NOT IN "
            "(SELECT rowid FROM message_history WHERE channel = 'APRS' "
            "ORDER BY ts DESC LIMIT ?)",
            (_MSG_HISTORY_MAX_ROWS,))
        con.commit()
        return n
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def read_messages(path: str, limit: int = 1000,
                  channel: "Optional[str]" = None,
                  services: bool = False,
                  since: "Optional[int]" = None) -> "list[dict[str, Any]]":
    """The kept messages, oldest first so the panel can append as it does live.

    `channel` reads one channel on its own. Without it the newest rows win,
    and the world-feed traffic this table also keeps drowns the gateway's own
    conversation: measured 2026-09-23, the newest 2000 rows held 29 of the
    257 gateway messages stored. Fourteen days is only true for a
    conversation that can be asked for by name.

    `services` reads every channel but APRS: what reached the service's own
    names (DMWGPT and the bridge aliases) and what they sent. Every alias is
    labelled whether its bridge is on or not (_build_channel_map).

    `since` reads only rows at or after that time, for a view that already
    holds the rest and asks for what is new.
    """
    try:
        con = _connect(path, readonly=True)
    except sqlite3.Error:
        return []
    try:
        cols = {c[1] for c in con.execute("PRAGMA table_info(message_history)")}
        sql = ("SELECT ts, dir, from_call, to_call, text, msg_id, channel, kind, "
               + ("fanout " if "fanout" in cols else "1 ") +
               "FROM message_history ")
        args: "list[Any]" = []
        where = []
        if channel:
            where.append("channel = ?")
            args.append(channel)
        elif services:
            where.append("COALESCE(channel, 'APRS') != 'APRS'")
        if since:
            where.append("ts >= ?")
            args.append(int(since))
        if where:
            sql += "WHERE " + " AND ".join(where) + " "
        sql += "ORDER BY ts DESC LIMIT ?"
        args.append(int(limit))
        rows = con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = [{"ts": r[0], "dir": r[1], "from": r[2], "to": r[3], "text": r[4],
            "msg_id": r[5], "channel": r[6], "kind": r[7]} for r in rows]
    for o, r in zip(out, rows):
        if r[8] and r[8] > 1:
            o["fanout"] = r[8]
    out.reverse()
    return out


def record_gateway_users(path: str, rows: "list[dict[str, Any]]") -> int:
    """Tally the stations that have asked the gateway something.

    One row per station, not per message, and keyed on the base callsign so
    that a man with two SSIDs is one man. It rides the same persistence tick
    as the messages themselves.

    Kept apart from `message_history` on purpose: that table holds fourteen
    days and twenty thousand rows, which answers "today" and forgets "ever".
    The question the operator actually asked on the day this was written was
    how many people had used the service at all.

    Automatic stations are tallied too, in their own column: they are traffic
    but they are not users, and the difference is the interesting part.
    """
    from packet_parser import looks_like_callsign
    seen: "dict[str, list]" = {}
    for r in rows:
        if (r.get("channel") or "") != "AI" or r.get("dir") != "rx":
            continue
        call = (r.get("from") or "").upper().split("-")[0]
        if not call:
            continue
        ts = int(r.get("ts") or time.time())
        e = seen.setdefault(call, [ts, ts, 0])
        e[0], e[1] = min(e[0], ts), max(e[1], ts)
        e[2] += 1
    if not seen:
        return 0
    con = _connect(path)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS gateway_users ("
            "callsign TEXT PRIMARY KEY, is_bot INTEGER, "
            "first_ts INTEGER, last_ts INTEGER, questions INTEGER)")
        for call, (first, last, n) in seen.items():
            con.execute(
                "INSERT INTO gateway_users VALUES (?,?,?,?,?) "
                "ON CONFLICT(callsign) DO UPDATE SET "
                "last_ts=max(last_ts,excluded.last_ts), "
                "first_ts=min(first_ts,excluded.first_ts), "
                "questions=questions+excluded.questions",
                (call, 0 if looks_like_callsign(call) else 1, first, last, n))
        con.commit()
        return len(seen)
    except sqlite3.Error:
        return 0
    finally:
        con.close()


def gateway_stats(path: str) -> "dict[str, Any]":
    """Who has used the gateway: today, ever, and how much.

    Aggregates only. The callsigns themselves stay in the database, where the
    operator can look at them; a public page saying who asked what is a
    different object from a count of how many did.
    """
    out = {"today": 0, "total": 0, "questions": 0, "bots": 0, "since": 0}
    if not Path(path).exists():
        return out
    con = _connect(path, readonly=True)
    try:
        day0 = int(time.mktime(time.strptime(
            time.strftime("%Y-%m-%d"), "%Y-%m-%d")))
        row = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(questions),0), "
            "COALESCE(MIN(first_ts),0) FROM gateway_users "
            "WHERE is_bot=0").fetchone()
        out["total"], out["questions"], out["since"] = int(row[0]), int(row[1]), int(row[2])
        out["today"] = int(con.execute(
            "SELECT COUNT(*) FROM gateway_users WHERE is_bot=0 AND last_ts>=?",
            (day0,)).fetchone()[0])
        out["bots"] = int(con.execute(
            "SELECT COUNT(*) FROM gateway_users WHERE is_bot=1").fetchone()[0])
    except sqlite3.Error:
        pass
    finally:
        con.close()
    return out


def save_meta(path: str, key: str, value: str) -> None:
    """Store a small persistent counter/setting (e.g. lifelong uptime)."""
    con = _connect(path)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        con.commit()
    finally:
        con.close()


def load_meta(path: str, key: str, default: str = "") -> str:
    if not Path(path).exists():
        return default
    con = _connect(path)
    try:
        row = con.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row and row[0] is not None else default
    except sqlite3.Error:
        return default
    finally:
        con.close()


def void_silence_history(path: str, start: float, end: float,
                         reason: str) -> int:
    """Move the snapshots of a period the agent could not hear out of history.

    F-2026-10-07-02. Moved, not deleted: into `silence_history_void`, with the
    reason, so nothing is lost and the move can be undone. What stays behind
    is read as fact - by the timeline, and by the recurrence and persistence
    tests that decide whether a new alert is news - and on 2026-10-07 the deaf
    hours were 52 % of the stored rows. Idempotent: a second run moves nothing.
    """
    if not Path(path).exists():
        return 0
    con = _connect(path)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                           "AND name='silence_history'").fetchone():
            return 0
        con.execute("CREATE TABLE IF NOT EXISTS silence_history_void AS "
                    "SELECT *, '' AS void_reason FROM silence_history WHERE 0")
        n = con.execute("INSERT INTO silence_history_void SELECT *, ? FROM "
                        "silence_history WHERE ts BETWEEN ? AND ?",
                        (reason, int(start), int(end))).rowcount
        con.execute("DELETE FROM silence_history WHERE ts BETWEEN ? AND ?",
                    (int(start), int(end)))
        con.commit()
        return n
    finally:
        con.close()


def silence_history_range(path: str) -> Optional[dict[str, int]]:
    """Return {"min": ts, "max": ts} of stored snapshots, or None if empty."""
    if not Path(path).exists():
        return None
    con = _connect(path)
    try:
        row = con.execute(
            "SELECT MIN(ts), MAX(ts) FROM silence_history").fetchone()
        if not row or row[0] is None:
            return None
        return {"min": int(row[0]), "max": int(row[1])}
    except sqlite3.Error:
        return None
    finally:
        con.close()


def cell_silence_history(path: str, cell: str,
                         limit: int = 12) -> dict[str, Any]:
    """Past alerting snapshots for one cell, summarised.

    Without this, an exported evidence bundle is a single frame: it can say
    "one of seven stations is quiet" but not whether that station is the last
    one still down after the other six came back. That is the first question
    an operator asks, and a reader with no way to answer it will guess — so
    the answer is served here instead.

    Note the history is deliberately sparse: only cells with at least one
    silent station are snapshotted, so a gap means "nothing was silent", not
    "not recorded".
    """
    out: dict[str, Any] = {"snapshots": 0, "alerting_snapshots": 0,
                           "peak": None, "recent": [], "per_station": {}}
    if not Path(path).exists():
        return out
    con = _connect(path)
    try:
        row = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(alert),0), MIN(ts), MAX(ts) "
            "FROM silence_history WHERE cell = ?", (cell,)).fetchone()
        if not row or not row[0]:
            return out
        out["alerting_snapshots"] = int(row[1])
        out["first_ts"], out["last_ts"] = int(row[2]), int(row[3])
        # Only cells that met the threshold are ever written, so COUNT(*)
        # counts alerting rows and nothing else — "alerting in every stored
        # snapshot" was true of every cell by construction, and the AI prompt
        # built on it told the operator that every cell was chronic. The real
        # denominator is how many snapshot RUNS happened since this cell first
        # appeared; runs are shared across cells, so the distinct timestamps
        # are the run log.
        runs = con.execute(
            "SELECT COUNT(DISTINCT ts) FROM silence_history WHERE ts >= ?",
            (out["first_ts"],)).fetchone()
        out["snapshots"] = max(int((runs or [0])[0] or 0),
                               out["alerting_snapshots"])

        peak = con.execute(
            "SELECT ts, silent, baseline, ratio FROM silence_history "
            "WHERE cell = ? ORDER BY silent DESC, ts DESC LIMIT 1",
            (cell,)).fetchone()
        if peak:
            out["peak"] = {"ts": int(peak[0]), "silent": peak[1],
                           "baseline": peak[2], "ratio": peak[3]}

        for ts_, silent, baseline, ratio, alert, calls in con.execute(
                "SELECT ts, silent, baseline, ratio, alert, silent_calls "
                "FROM silence_history WHERE cell = ? "
                "ORDER BY ts DESC LIMIT ?", (cell, limit)):
            try:
                parsed = json.loads(calls or "[]")
            except Exception:
                parsed = []
            out["recent"].append({
                "ts": int(ts_), "silent": silent, "baseline": baseline,
                "ratio": ratio, "alert": bool(alert), "silent_calls": parsed,
            })

        # How often each station was named silent across the whole history —
        # this separates "never came back" from "goes quiet regularly".
        counts: dict[str, int] = {}
        for (calls,) in con.execute(
                "SELECT silent_calls FROM silence_history WHERE cell = ?",
                (cell,)):
            try:
                for c in json.loads(calls or "[]"):
                    counts[c] = counts.get(c, 0) + 1
            except Exception:
                continue
        out["per_station"] = counts
        return out
    except sqlite3.Error:
        return out
    finally:
        con.close()


def load_silence_history(path: str, ts: int) -> dict[str, Any]:
    """Return the snapshot nearest to (at or before) the requested time.

    Falls back to the earliest snapshot when ts predates all data.
    """
    empty: dict[str, Any] = {"ts": None, "cells": []}
    if not Path(path).exists():
        return empty
    con = _connect(path)
    try:
        row = con.execute(
            "SELECT MAX(ts) FROM silence_history WHERE ts <= ?", (ts,)
        ).fetchone()
        snap_ts = row[0] if row and row[0] is not None else None
        if snap_ts is None:
            row = con.execute(
                "SELECT MIN(ts) FROM silence_history").fetchone()
            snap_ts = row[0] if row and row[0] is not None else None
        if snap_ts is None:
            return empty
        try:
            rows = list(con.execute(
                "SELECT cell, baseline, silent, ratio, alert, cause,"
                " silent_calls, since, ai_note FROM silence_history"
                " WHERE ts = ?", (snap_ts,)))
        except sqlite3.OperationalError:
            # v2.7.15 schema without ai_note
            rows = [r + ("",) for r in con.execute(
                "SELECT cell, baseline, silent, ratio, alert, cause,"
                " silent_calls, since FROM silence_history WHERE ts = ?",
                (snap_ts,))]
        cells = []
        for (cell, baseline, silent, ratio, alert, cause,
             silent_calls, since, ai_note) in rows:
            try:
                calls = json.loads(silent_calls or "[]")
            except Exception:
                calls = []
            cells.append({
                "cell": cell, "baseline": baseline, "silent": silent,
                "ratio": ratio, "alert": bool(alert), "cause": cause,
                # The stored column IS the raw threshold result — that is the
                # whole point of keeping it raw — so a replayed snapshot can
                # answer both questions from the one value. Without this the
                # map, which draws on threshold_met since v3.2.15, silently
                # dropped every historical cell and the timeline replayed
                # empty.
                "threshold_met": bool(alert),
                # Not recomputed for a past moment: chronic is a statement
                # about a cell's whole history, and asserting it as of a
                # replayed instant would be inventing a number the row does
                # not contain.
                "chronic": False,
                "silent_calls": calls, "since": since,
                "ai_note": ai_note or "",
                "bounds": _cell_bounds(cell),
            })
        return {"ts": int(snap_ts), "cells": cells}
    except sqlite3.Error:
        return empty
    finally:
        con.close()


def record_prop_event(path: str, event: dict[str, Any]) -> None:
    """Append one propagation-opening event (event-driven, not periodic:
    openings are rare, a row per event keeps the table tiny). Prunes rows
    older than the same retention window the silence history uses."""
    con = _connect(path)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS prop_history ("
            "ts INTEGER, region TEXT, note TEXT, links TEXT)")
        con.execute(
            "INSERT INTO prop_history VALUES (?,?,?,?)",
            (int(event["ts"]), event["region"], event.get("note", ""),
             json.dumps(event["links"])))
        con.execute("DELETE FROM prop_history WHERE ts < ?",
                    (int(time.time()) - StationDB._HISTORY_RETENTION_S,))
        con.commit()
    finally:
        con.close()


def read_prop_events(path: str, since_ts: float,
                     limit: int = 500) -> list[dict[str, Any]]:
    """Stored opening events from since_ts on, newest first, for the Atom
    feed. Each is one opening as announced: two or more senders in a field."""
    if not Path(path).exists():
        return []
    con = _connect(path)
    try:
        out = []
        for ts, region, note, raw in con.execute(
                "SELECT ts, region, note, links FROM prop_history "
                "WHERE ts >= ? ORDER BY ts DESC LIMIT ?",
                (int(since_ts), int(limit))):
            try:
                links = json.loads(raw or "[]")
            except Exception:
                continue
            out.append({"ts": int(ts), "region": region or "",
                        "note": note or "", "links": links})
        return out
    except sqlite3.Error:
        return []                           # no table yet
    finally:
        con.close()


def find_prop_event(path: str, call: str, gate: str, ts: int,
                    window_s: int = 3600) -> Optional[dict[str, Any]]:
    """The stored opening event that contains this link, if any.

    A single link is the smallest thing on the map, but the finding is the
    opening: two or more distinct senders in one field. Handing over the link
    without the event it belongs to invites the reader to treat one packet as
    the whole story.
    """
    if not Path(path).exists():
        return None
    con = _connect(path)
    try:
        for ev_ts, region, note, raw in con.execute(
                "SELECT ts, region, note, links FROM prop_history "
                "WHERE ts BETWEEN ? AND ?", (ts - window_s, ts + window_s)):
            try:
                links = json.loads(raw or "[]")
            except Exception:
                continue
            if not any(l.get("call") == call and l.get("gate") == gate
                       for l in links):
                continue
            senders = sorted({str(l.get("call", "")).split("-")[0]
                              for l in links})
            return {
                "ts": int(ev_ts), "region": region, "note": note or "",
                "links": links, "link_count": len(links),
                "distinct_senders": senders,
                "max_km": max((l.get("km", 0) for l in links), default=0),
            }
        return None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def load_prop_history(path: str, ts: int,
                      window_s: int = 1800) -> list[dict[str, Any]]:
    """Links of every propagation event within ±window_s of ts (for the map
    timeline: scrubbing near an opening replays its links)."""
    if not Path(path).exists():
        return []
    con = _connect(path)
    try:
        links: list[dict[str, Any]] = []
        for (note, raw) in con.execute(
                "SELECT note, links FROM prop_history"
                " WHERE ts BETWEEN ? AND ?", (ts - window_s, ts + window_s)):
            try:
                event_links = json.loads(raw or "[]")
                if note:
                    # The note is stored once per event (region+time), not
                    # per link -- copy it onto each link dict so the map
                    # popup can show it same as the live view does.
                    for l in event_links:
                        l["note"] = note
                links.extend(event_links)
            except Exception:
                pass
        return links
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _cell_bounds(cell4: str) -> Optional[list[list[float]]]:
    """Bounds of a 4-char Maidenhead square: [[south, west], [north, east]].

    A square (e.g. KM69) spans 1° of latitude by 2° of longitude.
    """
    if len(cell4) < 4:
        return None
    try:
        lon = (ord(cell4[0]) - 65) * 20 - 180 + int(cell4[2]) * 2
        lat = (ord(cell4[1]) - 65) * 10 - 90 + int(cell4[3])
    except (ValueError, TypeError):
        return None
    return [[lat, lon], [lat + 1, lon + 2]]


def callsign_query(query: str) -> "Optional[re.Pattern]":
    """An aprs.fi-style callsign search, compiled: "*" is any run of
    characters, "?" exactly one, case is ignored, and a query with no
    wildcard is an exact callsign. None when the query has fewer than three
    literal characters - "*" or "TA*" would walk the whole registry (some
    300,000 calls) for every keystroke of every visitor to the public map."""
    q = (query or "").strip().upper()
    if len(re.sub(r"[*?]", "", q)) < 3 or not re.fullmatch(r"[A-Z0-9*?/-]+", q):
        return None
    return re.compile("".join(".*" if c == "*" else "." if c == "?"
                              else re.escape(c) for c in q))


# What the station analysis may keep (F-2026-10-21-01): the model answers
# the text "null" for nothing found, and 16 % of the organisations it found
# on the live registry were only a callsign.
_AI_EMPTY = {"", "null", "none", "n/a", "na", "unknown", "-"}
_CALLSIGN_ONLY = re.compile(
    r"^(?:[A-Z]{1,2}|[0-9][A-Z]|[A-Z][0-9])[0-9][A-Z]{1,4}(?:-[0-9A-Z]{1,2})?$")


def clean_ai_org(value: Any) -> str:
    """An extracted organisation, or "" when it is no organisation."""
    s = str(value or "").strip()
    if s.lower() in _AI_EMPTY or _CALLSIGN_ONLY.match(s.upper()):
        return ""
    return s


def clean_ai_description(value: Any) -> str:
    s = str(value or "").strip()
    return "" if s.lower() in _AI_EMPTY else s


def _take_unsaved(r: "StationRecord") -> bool:
    """True once per change: reports and clears the record's unsaved mark."""
    if r.unsaved:
        r.unsaved = False
        return True
    return False


class StationRecord:
    """All known data about a single station (callsign + SSID)."""

    __slots__ = (
        "callsign", "base_call",
        "station_type", "icon",
        "symbol", "symbol_table", "symbol_overlay",
        "city", "district", "location", "country", "ta_region",
        "lat", "lon", "locator",
        "freq_mhz", "tone_hz", "offset_mhz",
        "band", "mode", "db_status",
        "echolink", "url", "comment",
        "wx_temp_c", "wx_humidity", "wx_pressure_mb", "wx_wind_gust_ms",
        "db_record",       # raw dict from Turkey Repeaters DB (or None)
        "first_seen",
        "last_seen",
        "packet_count",
        "packets_today",
        "last_packet",
        "prev_online",     # last known online state (for transition detection)
        "ai_org",          # AI-extracted organization/club name
        "ai_description",  # AI-extracted station description
        "ai_analyzed",     # True once AI analysis has been attempted
        "ema_interval_s",  # smoothed beacon interval (silence detection baseline)
        "last_gate",       # igate that last gated this station to APRS-IS
        "hour_counts",     # packets heard per local hour-of-day (diurnal profile)
        "self_beacon",     # True = this agent's own Fixed Beacon (see below)
        "is_object",       # True = APRS Object packet (event advisory, not infra)
        "position_unreadable",  # sends a position we cannot read (F-2026-10-10-03)
        "unsaved",         # heard since the last flush to SQLite (not persisted)
        "slim_dirty",      # queued for its map row (StationDB.slim_mark)
        "_qo_key",         # (is_object, comment) quake_obj was worked out for
        "_qo",             # and its answer (not persisted)
        "_qm",             # and the magnitude it states (not persisted)
    )

    def __init__(self, callsign: str) -> None:
        self.callsign    = callsign
        self.base_call   = callsign.split("-")[0]
        # In memory only: re-derived at load from the stored packet text, and
        # by the next packet anyway.
        self.position_unreadable = False
        self.station_type: str = "unknown"
        self.icon: str = STATION_ICON["unknown"]
        self.symbol: str = ""          # APRS symbol code (e.g. '#')
        self.symbol_table: str = ""    # '/', '\\' or overlay char (e.g. 'L')
        self.symbol_overlay: str = ""  # overlay char to draw on top, if any
        self.city: str = ""
        self.district: str = ""
        self.location: str = ""   # site name, e.g. "Rüzgarlı Tepe"
        self.country: str = ""
        self.ta_region: str = ""
        self.lat: Optional[float] = None
        self.lon: Optional[float] = None
        self.locator: str = ""
        self.freq_mhz: Optional[float] = None
        self.tone_hz: Optional[float] = None
        self.offset_mhz: Optional[float] = None
        self.band: str = ""
        self.mode: str = ""
        self.db_status: Optional[bool] = None   # True = active per DB
        self.echolink: str = ""
        self.url: str = ""
        self.comment: str = ""
        self.wx_temp_c: Optional[float] = None
        self.wx_humidity: Optional[int] = None
        self.wx_pressure_mb: Optional[float] = None
        self.wx_wind_gust_ms: Optional[float] = None
        self.db_record: Optional[dict] = None
        now = time.time()
        self.first_seen   = now
        self.last_seen    = now
        self.packet_count = 0
        self.packets_today = 0
        self.last_packet: str = ""
        self.prev_online: Optional[bool] = None  # sentinel: not yet checked
        self.ai_org: str = ""
        self.ai_description: str = ""
        self.ai_analyzed: bool = False
        self.ema_interval_s: Optional[float] = None
        self.last_gate: str = ""
        self.hour_counts: list[int] = [0] * 24
        # The agent's own Fixed Beacon is self-generated: it keeps beaconing no
        # matter what happens at its claimed location (the agent may even run on
        # a VPS in another country). It must show on the map but must NEVER act
        # as a silence sensor — otherwise it would be a phantom "still active"
        # vote that masks a genuine outage in its cell.
        self.self_beacon: bool = False
        # Object packets (;NAME*…) describe events, not infrastructure:
        # fire/incident advisories from emergency services, hamfest markers…
        # They expire by design when the event closes, so they must never be
        # silence sensors (a cell of expired advisories is not an outage).
        # Persisted to SQLite — the flag must survive the hourly-update
        # restarts, or every deploy would re-arm this false-positive class.
        self.is_object: bool = False
        self.unsaved: bool = True
        self.slim_dirty: bool = False
        self._qo_key: Optional[tuple] = None
        self._qo: Optional[bool] = None
        self._qm: Optional[float] = None

    def update_from_parsed(self, parsed: dict[str, Any]) -> None:
        """Merge fields extracted from a new APRS packet into this record."""
        ts = parsed.get("ts", int(time.time()))
        # Beacon cadence: smoothed interval between packets. Ignore gaps under
        # 30 s (digipeated duplicates of one beacon) and over 24 h (stale).
        dt = ts - self.last_seen
        if self.packet_count > 0 and 30 <= dt <= 86400:
            if self.ema_interval_s is None:
                self.ema_interval_s = float(dt)
            else:
                self.ema_interval_s = 0.3 * dt + 0.7 * self.ema_interval_s
        self.hour_counts[time.localtime(ts).tm_hour] += 1
        if parsed.get("object_sender"):
            self.is_object = True
        if parsed.get("gate"):
            gate = parsed["gate"]
            # A TCPIP* packet carried under another login was injected over
            # the internet - VU3QAA-13's weather station sends twenty
            # repeaters' beacons that way, none of them on air. The login is
            # not an igate that heard anything; recorded as "TCPIP/<login>"
            # so it reads as internet everywhere, and survives a restart.
            # Its own login (an openSPOT, a Pi-Star) stays self-gated.
            if (parsed.get("tcpip") and not is_backbone_gate(gate)
                    and gate.split("-")[0].upper()
                    != str(parsed.get("callsign", "")).split("-")[0].upper()):
                gate = "TCPIP/" + gate
            self.last_gate = gate
        self.last_seen    = ts
        self.unsaved      = True
        self.packet_count += 1
        self.last_packet  = parsed.get("raw", "")[:200]

        if "station_type" in parsed and parsed["station_type"] != "unknown":
            self.station_type = parsed["station_type"]
            self.icon = STATION_ICON.get(self.station_type, "❓")

        # APRS symbol for sprite rendering (only overwrite when a packet has one)
        if parsed.get("symbol"):
            self.symbol = parsed["symbol"]
            self.symbol_table = parsed.get("symbol_table", "/")
            self.symbol_overlay = parsed.get("symbol_overlay", "")

        # A station matched to the repeater database keeps the position it
        # has (the database's, or its first). Any other station is where its
        # latest packet says it is. Until v3.3.14 every station kept the
        # first position it was ever heard at: a tracker stayed at home, a
        # first position misread at the parser stayed on the wrong continent,
        # and 493 silence sensors sat in the wrong square (F-2026-11-19-01).
        # The parser sets lat, lon and locator together, so they move
        # together. locator is initialised to "" (not None) - both are unset.
        moves = self.db_record is None and "lat" in parsed
        for field in ("lat", "lon", "locator"):
            if field in parsed and (moves
                                    or getattr(self, field) in (None, "")):
                setattr(self, field, parsed[field])
        if "lat" in parsed:
            self.position_unreadable = False
        elif parsed.get("position_unreadable") and self.lat is None:
            self.position_unreadable = True

        # Prefer DB freq/tone; fill in from APRS if missing
        for field in ("freq_mhz", "tone_hz", "offset_mhz"):
            if field in parsed and getattr(self, field) is None:
                setattr(self, field, parsed[field])

        for field in ("echolink", "url", "comment"):
            if parsed.get(field) and not getattr(self, field):
                setattr(self, field, parsed[field])

        for wx in ("wx_temp_c", "wx_humidity", "wx_pressure_mb", "wx_wind_gust_ms"):
            if wx in parsed:
                setattr(self, wx, parsed[wx])

    def update_from_db(self, db: dict[str, Any]) -> None:
        """Overlay structured data from Turkey Repeaters DB.

        The station's own position wins: the DB's is a listing, often
        approximate, and a station that beacons says where it is
        (F-2026-10-20-03: a matched club weather station moved to the
        repeater site)."""
        self.db_record = db
        self.city     = db.get("city") or self.city
        self.district = db.get("district") or self.district
        self.location = db.get("location") or self.location
        self.ta_region = db.get("ta_region") or self.ta_region
        if self.lat is None or self.lon is None:
            if db.get("lat") is not None and db.get("lon") is not None:
                self.lat, self.lon = db["lat"], db["lon"]
            self.locator = db.get("locator") or self.locator
        # Frequency — DB is authoritative
        if db.get("frequency") is not None:
            self.freq_mhz = float(db["frequency"])
        if db.get("offset") is not None:
            self.offset_mhz = float(db["offset"])
        if db.get("tone") is not None:
            try:
                self.tone_hz = float(str(db["tone"]).replace("D", ""))
            except ValueError:
                pass
        self.band = db.get("band") or self.band
        self.mode = db.get("mode") or self.mode
        self.db_status = db.get("status")   # True/False/None
        # Only repeaters are matched now (StationDB._db_entry), so the type
        # stays what the station's own symbol says

    @property
    def quake_obj(self) -> Optional[bool]:
        """True for an earthquake Object, None otherwise: None is dropped
        from the map row, so only those rows carry the key.

        Kept until is_object or the comment changes, which for an object is
        once: the test is 0.7 s over the registry's 65k objects, and every
        full build of the map rows (each start, the 15-minute audit) asks."""
        self._qo_check()
        return self._qo

    @property
    def quake_mag(self) -> Optional[float]:
        """The magnitude an earthquake Object states, None for anything else
        or when it states none (F-2026-12-06-01): the map shows a quake
        object from QUAKE_MAP_MIN_MAG without being asked."""
        self._qo_check()
        return self._qm

    def _qo_check(self) -> None:
        k = (self.is_object, self.comment)
        if k != self._qo_key:
            self._qo = True if is_quake_object(self) else None
            self._qm = quake_magnitude(self) if self._qo else None
            self._qo_key = k

    @property
    def online(self) -> Optional[bool]:
        """None if never seen live; True/False based on last_seen age."""
        if self.packet_count == 0:
            return None   # DB-only record
        threshold = OFFLINE_THRESHOLD.get(self.station_type, 4 * 3600)
        return (time.time() - self.last_seen) < threshold

    @property
    def last_seen_ago_s(self) -> Optional[int]:
        if self.packet_count == 0:
            return None
        return int(time.time() - self.last_seen)

    def to_dict(self) -> dict[str, Any]:
        ago = self.last_seen_ago_s
        online = self.online
        return {
            "callsign":    self.callsign,
            "base_call":   self.base_call,
            "type":        self.station_type,
            "icon":        self.icon,
            "symbol":        self.symbol,
            "symbol_table":  self.symbol_table,
            "symbol_overlay": self.symbol_overlay,
            "city":        self.city,
            "district":    self.district,
            "location":    self.location,
            "country":     self.country,
            "ta_region":   self.ta_region,
            "lat":         self.lat,
            "lon":         self.lon,
            "locator":     self.locator,
            "freq_mhz":    self.freq_mhz,
            "tone_hz":     self.tone_hz,
            "offset_mhz":  self.offset_mhz,
            "band":        self.band,
            "mode":        self.mode,
            "db_status":   self.db_status,
            "echolink":    self.echolink,
            "url":         self.url,
            "comment":     self.comment,
            "wx_temp_c":         self.wx_temp_c,
            "wx_humidity":       self.wx_humidity,
            "wx_pressure_mb":    self.wx_pressure_mb,
            "wx_wind_gust_ms":   self.wx_wind_gust_ms,
            "ai_org":         self.ai_org,
            "ai_description": self.ai_description,
            "ai_analyzed":    self.ai_analyzed,
            "ema_interval_s": self.ema_interval_s,
            "last_gate":      self.last_gate,
            "self_beacon":    self.self_beacon,
            "is_object":      self.is_object,
            "quake_obj":      self.quake_obj,
            "quake_mag":      self.quake_mag,
            "has_db":      self.db_record is not None,
            "online":      online,
            "first_seen":  int(self.first_seen),
            "last_seen":   int(self.last_seen),
            "last_seen_ago_s": ago,
            "packet_count": self.packet_count,
            "last_packet": self.last_packet,
        }



class _SlimResort(Exception):
    """A map row would go out of last-heard order (the clock went back)."""


def _row_cell(row: dict) -> Optional[int]:
    """The grid cell of a map row, or None for a row without a position."""
    lat, lon = row.get("lat"), row.get("lon")
    if lat is None or lon is None:
        return None
    return (math.floor(lat) + 90) * 400 + math.floor(lon) + 180


def _cell_tuple(c: dict) -> tuple:
    """A grid cell as published: its rows' numbers, newest first, as new
    ints made together. Box reads sort them, and on the server ints lying
    together in memory sorted 10-15% faster than the ones shared with the
    cell's dict (F-2026-12-03-07); ~6 MB for the registry."""
    return tuple(array("i", reversed(c.values())))


def _cell_key(lat_deg: int, lon_deg: int) -> int:
    """The slim-row grid's key for the 1-degree cell at (lat_deg, lon_deg),
    floors of a latitude and a longitude (F-2026-12-03-05)."""
    return (lat_deg + 90) * 400 + lon_deg + 180

class StationDB:
    """
    In-memory station registry.

    Usage:
        db = StationDB()
        db.load_repeater_db("path/to/repeaters.json")  # optional
        db.ingest(raw_aprs_line)
        stations = db.get_all()                        # list of dicts
    """

    # ── RF propagation constants (phase 1 defaults; calibrated against the
    #    live worldwide feed — see the v2.10.0 calibration notes) ──
    # A link shorter than this is never anomalous, whatever the baseline:
    # normal VHF/UHF terrestrial range plus a wide margin.
    #
    # 250 since 2026-10-06. 300 was set by judgement (F-2026-08-12-03) and
    # never calibrated; against vhf.dxview.org's paths of 250 km or more the
    # map caught 13 % of 250-299 km, and a 29 h replay of the raw feed showed
    # 250 doubling the openings, 44 -> 90 a day (F-2026-10-06-01, -02).
    PROP_MIN_KM = 250.0
    # A sender whose position moved farther than this from its previous one,
    # faster than this, sent a corrupt or stale position, not a radio path
    # (F-2026-10-05-06: SV0QAA-1 put itself on the Caspian, SQ9QAA-5 in the
    # Western Sahara). Above an airliner's ground speed.
    PROP_JUMP_KM = 100.0
    PROP_JUMP_KMH = 1200.0
    # Links longer than this are treated as data errors (GPS garbage,
    # misconfigured coordinates) — even extreme sporadic-E stays below it.
    PROP_MAX_KM = 5000.0
    # Senders above this altitude (balloons) see 500+ km by line of sight —
    # geometry, not propagation.
    PROP_MAX_ALT_M = 3000
    # Gate baselines firm up after this many measured links.
    PROP_MIN_SAMPLES = 20
    # …but "does this gate always measure the SAME distance" converges much
    # faster than "how far does this gate normally hear", because it is a
    # question about spread rather than about a level. Five identical readings
    # already answer it; twenty are needed only to trust a mean.
    #
    # Measured over 1106 young gates on the live feed: a threshold of 5 catches
    # 6 of them (0.54%), every one with a coefficient of variation under 0.006
    # and two with a sigma of exactly zero. The nearest gate NOT caught sits at
    # 0.10. Lowering it to 3 adds two gates on evidence too thin to call a
    # repetition; raising it to 10 loses three genuinely fixed ones with 6-8
    # samples. See F-2026-08-26-04.
    PROP_GEOMETRY_MIN_SAMPLES = 5
    # EMA smoothing for per-gate distance statistics.
    _PROP_ALPHA = 0.05

    # Station types that move under their own power (or a person's) — a
    # weak silence sensor. It falling quiet usually means it drove/walked
    # out of coverage, not that its area lost power; a real regional outage
    # is still caught by the area's stationary repeaters/igates/houses.
    _MOBILE_TYPES = frozenset({
        "mobile", "car", "jeep", "truck", "bus", "van", "motorcycle",
        "ambulance", "police", "railway", "aircraft", "helo", "balloon",
        "glider", "rocket", "ship", "yacht", "canoe", "bike",
        "walker", "girl", "phone", "mic-e",
    })
    # Histogram bucket upper bounds (km) for threshold calibration.
    _PROP_BUCKETS = (25, 50, 100, 150, 200, 300, 500, 800, 1200, 2000, 5000)

    def __init__(self) -> None:
        self._stations: dict[str, StationRecord] = {}
        self.load_dropped_positions = 0
        # base_call → list of DB records for fast lookup
        # Turkey Repeaters DB, by callsign as listed: "YM2QC" or "TA6QAA-L"
        self._repeater_index: dict[str, list[dict]] = {}
        # Maidenhead fields (first two chars, e.g. "KM") that silence detection
        # is scoped to. A prefix station filter such as p/TA also matches
        # callsigns abroad, and clusters of those produced alerts for regions
        # the operator does not care about. Empty = worldwide.
        self.silence_grids: list[str] = []
        # What the current APRS-IS feed can hear (allowed_callsigns patterns;
        # empty = full feed). Stations outside this scope are invisible to the
        # feed, so their "silence" says nothing — after narrowing the filter,
        # the registry's foreign stations must not raise outage alerts.
        self.feed_filter: list[str] = []
        # Wall-clock of the last ingested packet: if the agent itself has
        # heard nothing for a while (APRS-IS down), it is deaf and cannot
        # judge anyone's silence.
        self.last_ingest_ts: float = 0.0
        # F-2026-10-07-02. When this process started, so that one which never
        # hears a packet is deaf too; and the stretch the agent has been
        # listening, so that time it did not listen is not counted as anyone's
        # silence. A break is (last packet before, first packet after) two
        # packets more than _DEAF_AFTER_S apart; the first packet of a process
        # is measured against the newest stored one. Breaks older than any
        # station silence is judged over are dropped.
        self.started_ts: float = time.time()
        self.stored_newest_seen: float = 0.0
        # Pruned callsigns that have not come back (count_ever)
        self.gone_count: int = 0
        self._breaks: deque = deque(maxlen=200)
        # (stations unheard across a break and not yet judged, newest break
        # end) from the last silence_cells() walk.
        self.silence_awaiting: tuple = (0, 0.0)
        # Shared get_slim() cache: the sort + per-station dict build is the
        # expensive part (O(n log n) over the whole registry) and identical
        # for every viewer regardless of their bbox/limit — with many
        # concurrent visitors polling every 5s, redoing it per request was
        # the actual cost, not the JSON encoding. Recomputed at most once
        # per _SLIM_CACHE_TTL; per-request bbox/limit filtering stays cheap
        # list-comprehension work on top of the shared result.
        self._slim_cache: Optional[list[dict[str, Any]]] = None
        # (rows, 1-degree grid over them, rows by number), set together
        # (_slim_snapshot)
        self._slim_state: "Optional[tuple[list, dict, list]]" = None
        self._slim_cache_ts: float = 0.0
        # How long the last _slim_all() rebuild took; drives the adaptive
        # cache window so the rebuild can never cost more than it saves.
        self._slim_build_s: float = 0.0
        # Kept up to date record by record (F-2026-12-03-06), owned by the
        # thread holding _slim_lock; readers only see what _slim_publish()
        # hands them. callsign -> row, oldest first; callsign -> its row's
        # number, rising with that order; number -> row (None where a row
        # left); cell -> {callsign: number}, oldest first; callsign -> when
        # its row turns offline, and a heap of the same.
        self._slim_q: deque = deque()
        self._slim_lock = threading.Lock()
        self._slim_order: Optional[dict] = None
        self._slim_seq: dict = {}
        self._slim_byseq: list = []
        self._slim_cells: dict = {}
        self._slim_flip_at: dict = {}
        self._slim_flips: list = []
        self._slim_audit_ts: float = 0.0
        self._slim_born = int(time.time() * 1000)
        self._slim_version = 0
        # For the caller to report (this module does not print).
        self.slim_audit_last: Optional[tuple] = None   # (ts, differences, rows, examples)
        self.slim_errors = 0
        self.slim_last_error = ""
        self.slim_resorts = 0
        self.slim_last_resort = ""
        self._slim_now = 0.0            # the time the rows were last made for
        self.slim_renumbers = 0
        # ── RF propagation link engine (phase 1) ──
        # Per-gate running stats of realised RF link distances (km):
        # gate → [count, ema_mean, ema_var].
        #
        # "In-memory only; baselines re-learn within hours of a restart" is
        # what this comment used to say, and it was the assumption that made
        # every propagation number meaningless. Measured 2026-08-15: three and
        # a half minutes after a restart the highest sample count across all
        # gates was 3, and NO gate had reached the 20 required to establish a
        # baseline. With eight releases in a day — plus an updater that checks
        # hourly — they never could. The >=20 branch was effectively dead code
        # and the detector ran permanently on the floor alone (300 km then), which I
        # then measured and reported as the detector being 86% noise. It was
        # my deploy cadence. See F-43.
        #
        # So they persist now, through the same checkpoint that already saves
        # station records, cadence history and lifetime uptime.
        self._gate_stats: dict[str, list[float]] = {}
        # Gates that can no longer flag anything, held as names only. See
        # _update_gate_reach for why this is maintained here rather than
        # computed on demand.
        self._deaf_gates: set[str] = set()
        # Weather-service warnings seen since the last flush, keyed on
        # (callsign, issued) so a warning that beacons for an hour is noted
        # once. Written by the periodic task, never from ingest — see
        # record_hazards. Bounded by the number of offices with an active
        # product, which measured 557 across the whole feed.
        self._hazards_pending: dict[tuple, dict[str, Any]] = {}
        # The same warnings by square, kept HAZARD_RECENT_S for the silence
        # readers: square -> {(callsign, issued): (first seen, product)}.
        # Not the table - a request may not do I/O on the event loop.
        self._hazards_recent: dict[str, dict[tuple, tuple]] = {}
        # Recent anomalous links for /api/prop and (later) the map layer
        self._prop_links: deque = deque(maxlen=500)
        # Calibration: global distance histogram + counters, so thresholds
        # can be tuned from live-feed evidence instead of guesses.
        self._prop_total = 0
        self._prop_anomalous = 0
        self._prop_hist = [0] * len(self._PROP_BUCKETS)

    # ------------------------------------------------------------------
    def load_repeater_db(self, path: str) -> int:
        """Load Turkey Repeaters JSON. Returns number of records loaded."""
        p = Path(path)
        if not p.exists():
            return 0
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return 0
        records = data if isinstance(data, list) else data.get("repeaters", [])
        for rec in records:
            raw_call = rec.get("callsign")
            if not raw_call:
                continue
            call = str(raw_call).strip().upper()
            self._repeater_index.setdefault(call, []).append(rec)
        # Enrich stations already in memory (e.g. loaded from SQLite before
        # the repeater DB was available).
        for st in list(self._stations.values()):
            if st.db_record is None:
                entry = self._db_entry(st)
                if entry:
                    st.update_from_db(entry)
                    self.slim_mark(st)
        return len(records)

    def _db_entry(self, st: "StationRecord") -> Optional[dict]:
        """The repeater DB record for this station, or None.

        A listing with an SSID matches that callsign exactly. A listing
        without one is a club or owner callsign that also names its digis,
        igates and weather stations, so it matches only a station whose own
        symbol says repeater. Before 2026-10-20 the base callsign matched
        anything: of 71 stations matched on the live registry, 9 were
        repeaters (F-2026-10-20-03)."""
        call = st.callsign.upper()
        if "-" in call:
            exact = self._repeater_index.get(call)
            if exact:
                return exact[0]
        if st.station_type == "repeater":
            plain = self._repeater_index.get(st.base_call.upper())
            if plain:
                return plain[0]
        return None

    # ------------------------------------------------------------------
    def ingest(self, raw_line: str, own: bool = False) -> Optional[StationRecord]:
        """Parse a raw APRS-IS line and update the station record.

        own=True marks the record as this agent's own Fixed Beacon, so it
        appears on the map but is excluded from silence detection.
        """
        parsed = parse_packet(raw_line)
        callsign = parsed.get("callsign", "")
        if not callsign:
            return None
        # Where the station was before this packet moves it - the propagation
        # check needs it to see a position jump, and the update below
        # overwrites it.
        _old = self._stations.get(callsign)
        prev = ((_old.lat, _old.lon, _old.last_seen)
                if _old is not None and _old.lat is not None else None)

        # One lookup, not "in" then []: prune_unheard() can remove the key
        # from another thread between the two (F-2026-12-03-03).
        rec = self._stations.get(callsign)
        if rec is None:
            rec = StationRecord(callsign)
            self._stations[callsign] = rec

        rec.update_from_parsed(parsed)
        # Matched once its own symbol is known: the match depends on it
        if rec.db_record is None and self._repeater_index:
            entry = self._db_entry(rec)
            if entry:
                rec.update_from_db(entry)
        if own:
            rec.self_beacon = True
        # After every change above, so the map row is rebuilt from all of it.
        self.slim_mark(rec)
        if not own:
            # Our own beacon is fed in from the outbound log line, so it says
            # nothing about whether the feed is reaching us.
            # Not `prev`: that name is the station's previous position, and
            # v3.2.158 overwrote it here with a timestamp - the propagation
            # check then failed on the first gated packet and took the log
            # task with it (F-2026-10-07-04).
            now = time.time()
            last_heard = self.last_ingest_ts or self.stored_newest_seen
            if last_heard and now - last_heard > self._DEAF_AFTER_S:
                self._breaks.append((last_heard, now))
                while self._breaks and self._breaks[0][1] < now - 7 * 86400:
                    self._breaks.popleft()
            self.last_ingest_ts = now
        if not own:
            self._ingest_prop_link(parsed, rec, prev)
            self._note_hazard(parsed, rec)
        return rec

    def _note_hazard(self, parsed: dict[str, Any], rec: "StationRecord") -> None:
        """Note a weather-service warning for the periodic writer. O(1).

        Called from ingest, so it does no I/O and no parsing beyond one regex
        on packets that carry a comment at all. The pair (callsign, issued)
        collapses a warning that beacons for an hour into one entry.
        """
        h = parse_hazard(parsed)
        if not h:
            return
        key = (h["callsign"], h["issued"])
        if key in self._hazards_pending:
            return
        # The warning packet carries no position; the station's own beacon
        # does. Without this the row lands with an empty cell and the join
        # against silence cells — the only reason this table exists — matches
        # nothing. Caught on the first four live rows (F-2026-08-26-11).
        if h.get("lat") is None:
            h["lat"], h["lon"] = rec.lat, rec.lon
        h["ts"] = int(parsed.get("ts") or time.time())
        self._hazards_pending[key] = h
        cell = _hazard_cell(h["lat"], h["lon"])
        if cell:
            self._hazards_recent.setdefault(cell, {}).setdefault(
                key, (h["ts"], h["product"]))

    def take_hazards(self) -> list[dict[str, Any]]:
        """Hand the pending warnings to the writer and clear the buffer.
        Also ages out the in-memory copy, here because this runs on a timer
        and ingest must stay O(1)."""
        rows = list(self._hazards_pending.values())
        self._hazards_pending.clear()
        cutoff = time.time() - self.HAZARD_RECENT_S
        for cell in list(self._hazards_recent):
            kept = {k: v for k, v in self._hazards_recent[cell].items()
                    if v[0] >= cutoff}
            if kept:
                self._hazards_recent[cell] = kept
            else:
                del self._hazards_recent[cell]
        return rows

    # Weather-service warnings near a silence (F-2026-11-01-02). Measured over
    # 33 days: 13 of 130 silence episodes in squares that also carry NWS
    # warnings had one within 2 h, against 4-7 with the window shifted by one
    # to seven days. Above chance, and about half of such matches are still
    # coincidence - so this informs a reader and decides nothing, like quakes.
    HAZARD_WINDOW_S = 2 * 3600
    # A week covers any episode worth annotating; the table keeps fourteen days.
    HAZARD_RECENT_S = 7 * 24 * 3600

    def hazards_in(self, cell: str, since_ts,
                   until_ts=None) -> list[dict[str, Any]]:
        """Warnings filed under this square from HAZARD_WINDOW_S before the
        silence began until now (or until_ts, for a past snapshot), oldest
        first. Same square, same window as the measurement; nothing wider is
        supported by it."""
        if not cell or not since_ts:
            return []
        lo = float(since_ts) - self.HAZARD_WINDOW_S
        hi = float(until_ts) if until_ts else float("inf")
        out = [{"ts": ts, "product": prod, "callsign": key[0]}
               for key, (ts, prod)
               in list(self._hazards_recent.get(cell.upper(), {}).items())
               if lo <= ts <= hi]
        out.sort(key=lambda h: h["ts"])
        return out

    def _load_recent_hazards(self, con: sqlite3.Connection) -> None:
        """Refill the in-memory warnings from the table after a restart,
        or a cell alerting in the first minutes would show none."""
        try:
            rows = con.execute(
                "SELECT callsign, issued, ts, product, cell FROM hazard_history "
                "WHERE cell != '' AND ts >= ?",
                (int(time.time() - self.HAZARD_RECENT_S),)).fetchall()
        except sqlite3.Error:
            return                          # no table yet
        for cs, issued, ts, prod, cell in rows:
            self._hazards_recent.setdefault(cell, {}).setdefault(
                (cs, issued), (int(ts), prod or ""))

    def _matches_feed(self, callsign: str) -> bool:
        """Can the current feed hear this station at all?"""
        if not self.feed_filter:
            return True
        base = callsign.split("-")[0]
        for pat in self.feed_filter:
            if pat == "*":
                return True
            if pat.endswith("*"):
                # The wildcard is a prefix and catches identifiers that are
                # not stations — TACTICAL under "TA*", and the alias beacons
                # some igates emit. A silence sensor has to be a station with
                # a beacon cadence to fall silent against; this is the same
                # error F-2026-08-26-07 found in weather broadcasts, arriving
                # through the filter instead of through the feed
                # (F-2026-09-06-02). An exact entry is honoured as written.
                if (callsign.startswith(pat[:-1])
                        and looks_like_callsign(callsign)):
                    return True
            elif callsign == pat or base == pat:
                return True
        return False

    # ── RF propagation link engine ────────────────────────────────────
    @staticmethod
    def _haversine_km(lat1: float, lon1: float,
                      lat2: float, lon2: float) -> float:
        rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
        dlat = rlat2 - rlat1
        dlon = math.radians(lon2 - lon1)
        a = (math.sin(dlat / 2) ** 2
             + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2)
        return 6371.0 * 2 * math.asin(math.sqrt(a))

    def _ingest_prop_link(self, parsed: dict[str, Any],
                          rec: StationRecord, prev=None) -> None:
        """Measure the realised RF link of a direct, RF-gated position packet.

        Every qAR/qAO packet that reached its igate without digi hops is one
        radio path whose length we know exactly: sender's (fresh, in-packet)
        position to the gate's known position. Per-gate baselines separate
        "this gate always hears far" (a mountain-top LoRa igate) from "the
        band just opened" (tropo / sporadic-E).
        """
        if not parsed.get("rf_direct"):
            return
        if "object_sender" in parsed:      # object's position, not sender's
            return
        if rec.self_beacon:
            return
        lat, lon = parsed.get("lat"), parsed.get("lon")
        if lat is None or lon is None:     # need the position from THIS packet
            return
        if abs(lat) < 0.5 and abs(lon) < 0.5:
            # "Null Island": an uninitialised GPS beacons 0°N 0°E, which is
            # 4300-4900 km from European gates — just under the 5000 km data
            # error cap. Live feed showed these as dramatic fake purple
            # lines. There is no land (and no APRS) within half a degree of
            # (0,0) — open Gulf of Guinea.
            return
        if parsed.get("altitude_m", 0) > self.PROP_MAX_ALT_M:
            return                          # balloon — line of sight, not propagation
        gate = parsed.get("gate", "")
        if not gate or gate == rec.callsign or gate == rec.base_call:
            return                          # gate heard itself
        if gate.split("-")[0] == rec.base_call:
            # Sender and gate share a base callsign: one owner's tracker
            # "heard" by their own igate hundreds of km away almost always
            # means one of their devices has stale/misconfigured
            # coordinates, not propagation. A real opening will be
            # evidenced by other stations anyway.
            return
        g = self._stations.get(gate)
        if g is None or g.lat is None or g.lon is None:
            return                          # gate position unknown (yet)
        if abs(g.lat) < 0.5 and abs(g.lon) < 0.5:
            return                          # gate itself parked on Null Island
        if g.is_object or g.self_beacon:
            return

        dist = self._haversine_km(lat, lon, g.lat, g.lon)
        if dist > self.PROP_MAX_KM:
            return                          # GPS garbage / misconfigured coords

        # Calibration histogram + totals
        self._prop_total += 1
        for i, ub in enumerate(self._PROP_BUCKETS):
            if dist <= ub:
                self._prop_hist[i] += 1
                break

        # A suspect link: the sender's position jumped from its previous one
        # at an impossible speed, or the sender is a balloon whose packet
        # carried no altitude for PROP_MAX_ALT_M to catch. It is still drawn
        # and flagged - the record stays - but it does not move the gate's
        # baseline and it does not count toward an opening. Fed in, one
        # balloon took SK3QA-11's bar from 166 to 1,363 km in an hour, and in
        # a 29 h replay four gates went deaf below 1,000 km only from such
        # links (F-2026-10-05-06, F-2026-10-06-02).
        suspect = ""
        if prev and prev[0] is not None and prev[1] is not None \
                and not (abs(prev[0]) < 0.5 and abs(prev[1]) < 0.5):
            jump = self._haversine_km(prev[0], prev[1], lat, lon)
            now_ts = float(parsed.get("ts") or time.time())
            dt = max(now_ts - float(prev[2] or 0.0), 60.0)
            if jump > self.PROP_JUMP_KM and jump / dt * 3600.0 > self.PROP_JUMP_KMH:
                suspect = "jump"
        if not suspect and (rec.station_type == "balloon"
                            or "balloon" in str(parsed.get("comment") or "").lower()):
            suspect = "balloon"

        # Per-gate EMA baseline (mean + variance). The anomaly decision uses
        # the PRE-update baseline: folding the outlier in first would inflate
        # σ and let the outlier mask itself. The link still updates the
        # baseline afterwards, so a permanently misconfigured "DX" station
        # gradually becomes that gate's normal and stops alerting - unless it
        # is suspect, which is judged against the baseline and leaves it alone.
        st = self._gate_stats.get(gate)
        if suspect:
            count, mean, var = st if st is not None else (0.0, dist, 0.0)
        else:
            if st is None:
                st = self._gate_stats[gate] = [0.0, dist, 0.0]
            count, mean, var = st
            a = self._PROP_ALPHA
            st[0] = count + 1
            st[1] = (1 - a) * mean + a * dist
            st[2] = (1 - a) * var + a * (dist - mean) ** 2
            # A gate can quietly lose the ability to flag anything at all, and
            # this is the only place its numbers move — so it is where that
            # gets noticed. O(1); see _update_gate_reach.
            self._update_gate_reach(gate, st)

        # Anomaly: beyond the absolute floor AND well beyond this gate's own
        # normal — or the gate is too new to have a normal, in which case the
        # absolute floor alone decides (phase 3's ≥2-independent-pairs rule
        # is the defence against a single bogus sender).
        if dist < self.PROP_MIN_KM:
            return
        # The bar this distance actually had to clear, computed once and
        # recorded on the link rather than left to be recomputed later from
        # numbers that have moved (F-16, F-2026-08-16-01).
        #
        # The floor is folded into the established branch deliberately. It
        # changes no decision — dist >= PROP_MIN_KM is already guaranteed two
        # lines up, so `dist < max(floor, X)` and `dist < X` select exactly the
        # same links — but it makes threshold_km the ONE number the distance
        # had to beat, and one that can never fall below 300 km. That is what
        # makes it safe to divide by, which the EMA never was: a gate hearing
        # its neighbours has an EMA near zero and published 5382x for a link
        # its neighbour would have called 2696x (F-2026-08-16-01b).
        sigma = math.sqrt(max(var, 0.0))
        established = count >= self.PROP_MIN_SAMPLES
        if established:
            gate_bar = max(3 * mean, mean + 4 * sigma)
            threshold = max(self.PROP_MIN_KM, gate_bar)
            if dist < threshold:
                return
            # Which of the two constraints actually bound. On a gate that
            # mostly hears its neighbours, 3x an EMA of 0.1 km is 0.3 km — so
            # a link is 'established' by sample count while the number that
            # truly stopped everything shorter was the floor. Calling that
            # "judged against this gate's own history" is wrong exactly on
            # the links this finding is about, and it is what the popup and
            # the line weight have been drawing since v3.2.15.
            gate_decided = gate_bar >= self.PROP_MIN_KM
            judged = ("gate baseline" if gate_decided
                      else "%d km floor — this gate's own bar is lower"
                      % self.PROP_MIN_KM)
        else:
            gate_bar = None
            gate_decided = False
            threshold = self.PROP_MIN_KM
            judged = "%d km floor alone" % self.PROP_MIN_KM
        self._prop_anomalous += 1
        # The baseline AS IT STOOD when this flag was raised (F-16). Reading it
        # at export time instead produced two confident, opposite verdicts on
        # the same physical link an hour apart, because the numbers had moved
        # underneath — in that case all the way back to zero, via a restart.
        # `count`/`mean` here are the pre-update values the decision used.
        self._prop_links.append({
            "ts": parsed.get("ts", int(time.time())),
            "call": rec.callsign, "gate": gate,
            "km": round(dist, 1),
            "at_flag": {
                "samples": int(count),
                "ema_km": round(mean, 1) if count else None,
                # The other two thirds of the decision. Shipped in v3.2.34
                # carrying only the count and the mean, which left the bundle
                # unable to show what the distance was compared against — so
                # the export-time baseline got read as the flag-time one, and
                # an outside reader computed a confident verdict from a circle.
                "sigma_km": round(sigma, 1) if count else None,
                # The gate's OWN bar, and the bar that actually applied. They
                # differ whenever the gate's bar sits under the floor,
                # which is most of the interesting cases.
                "gate_bar_km": round(gate_bar, 1) if gate_bar is not None else None,
                "threshold_km": round(threshold, 1),
                # Computed here, not in the popup. The client used to divide
                # by ema_km, which is a denominator that can approach zero.
                "times_threshold": round(dist / threshold, 1),
                "established": bool(established),
                # What actually decided it — three states, not two. `samples`
                # answers "does this gate have a history"; this answers "did
                # that history decide anything", and they are not the same
                # question on a low-EMA gate.
                "judged_by": judged,
                # The same fact as a flag. judged_by is prose for a reader;
                # the map matched on a substring of it for one version, which
                # is a UI that silently reverts to the wrong state the day
                # somebody rewords the sentence.
                "gate_decided": gate_decided,
                # Whether this link is the gate's own repeated distance rather
                # than an observation. Carried so the map is not silently
                # drawing nineteen identical lines as nineteen discoveries,
                # and so the bundle says why the grouping ignored it. The
                # link stays: remove it from the inference, not the record.
                #
                # Evaluated against the baseline as it stands INCLUDING this
                # link, which is the same state the grouping pass will read a
                # moment later — the two agree, which matters more here than
                # matching the flag-time convention of the fields above.
                "fixed_geometry": self.fixed_geometry_link(gate, dist),
            },
            "s_lat": round(lat, 4), "s_lon": round(lon, 4),
            "g_lat": round(g.lat, 4), "g_lon": round(g.lon, 4),
            # "", "jump" or "balloon": drawn, but kept out of the gate's
            # baseline and of the opening grouping.
            "suspect": suspect,
        })

    # A gate with one or two samples carries a baseline that is still mostly
    # its own first packet, so losing it to a restart costs nothing worth
    # writing every minute — and on the live feed most of the 2,000+ gates are
    # exactly that. The ones worth keeping are the ones on their way to 20.
    _GATE_STATS_MIN_KEEP = 3

    def _update_gate_reach(self, gate: str, st: list[float]) -> None:
        """Track gates whose own bar has climbed past the detection ceiling.

        A gate's bar is `max(3·mean, mean + 4·sigma)`. Once that passes
        `PROP_MAX_KM` nothing can ever clear it, because a longer link is
        discarded as GPS garbage before the comparison is reached. The gate
        stops flagging and **no counter moves to say so** — it simply goes
        quiet, which is indistinguishable from a quiet band.

        Measured on the live feed 2026-08-26: 25 of 7316 established gates
        were already there, and two were watched crossing over inside one
        7.4 h window — flagging every link they carried while young, then
        nothing at all from the sample that made them established. There is no
        state in between (F-2026-08-26-01).

        Maintained here, at O(1), because this is the only place the numbers
        change. Deriving it on request would put a walk of 8000+ gates on the
        event loop, which the house rule forbids and which would also be
        wasted work: the answer only moves when a link arrives.
        """
        if st[0] < self.PROP_MIN_SAMPLES:
            return
        bar = max(3 * st[1], st[1] + 4 * math.sqrt(max(st[2], 0.0)))
        if bar >= self.PROP_MAX_KM:
            self._deaf_gates.add(gate)
        else:
            # Recoverable: a baseline poisoned by a transient stream of bad
            # positions decays back out, which DB0QAA did over ~1900 samples.
            self._deaf_gates.discard(gate)

    def deaf_gates(self) -> list[dict[str, Any]]:
        """The gates that can no longer flag, with the numbers that did it.

        Walks the deaf set — 25 on the live feed — never the full registry.

        `mean` and `sigma` travel with each one because they separate the two
        ways a gate arrives here, and the two have opposite prognoses. A
        transient stream of bad positions decays out on its own. A gate whose
        **own** position is wrong never recovers, because every link returns
        the same wrong distance and an EMA cannot decay an error its input
        keeps re-supplying — that case shows a large mean with almost no
        spread (`SV1QAA-10`: mean 4979.4 km, sigma 4.7 km).

        `fixed_distance` reports that signature. It changes no decision here.
        """
        out: list[dict[str, Any]] = []
        for g in self._deaf_gates:
            st = self._gate_stats.get(g)
            if not st:
                continue
            sigma = math.sqrt(max(st[2], 0.0))
            out.append({
                "gate": g,
                "samples": int(st[0]),
                "mean_km": round(st[1], 1),
                "sigma_km": round(sigma, 1),
                "bar_km": round(max(3 * st[1], st[1] + 4 * sigma), 1),
                "ceiling_km": self.PROP_MAX_KM,
                "fixed_distance": bool(st[1] >= 1000.0
                                       and sigma < 0.1 * st[1]),
            })
        out.sort(key=lambda r: -r["bar_km"])
        return out

    def fixed_geometry_link(self, gate: str, km: float) -> bool:
        """Is this link the gate's own repeated distance, rather than a new one?

        Some gates measure the same large distance every time, because the
        error is in a fixed coordinate rather than in the traffic. `KC3QAA-2`
        carries **793 links at 1250.5 km ± 0.4 km**; `LU9QAA` 514 at 1694.9 km
        with a sigma of exactly zero. No propagation mechanism produces that,
        and no busy gate does either — it is one geometry, repeated.

        Such a link is not evidence of anything, and it is dangerous
        specifically at the grouping stage: repeated, it supplies a "second
        sender" and manufactures an opening. Audited over 14 days of stored
        events, 3 of 245 openings existed only because of one (F-2026-08-26-03).

        **The test is on the link, not only on the gate.** A gate with this
        signature that suddenly measures a *different* distance has made a real
        observation, and dropping that would silence the one thing worth
        hearing from it. So the link is excluded only when it sits on the
        gate's own repeated value.

        The band is floored at 1% of the mean because a sigma near zero would
        otherwise make it razor-thin — on a 1250 km baseline that is still
        ±12.5 km, far tighter than any genuine change in path length.

        The sample bar is `PROP_GEOMETRY_MIN_SAMPLES`, not `PROP_MIN_SAMPLES`.
        A young gate is exactly where this matters most: until it reaches 20
        samples the floor decides alone, so a misplaced one flags
        *everything* it carries — `VE2QAA-1` flagged 10 of 10, `RA4QAA-1`
        produced 19 identical records at 1170.6 km ± 0.35 — and then goes
        permanently silent the moment its own bar is consulted. Waiting for 20
        samples would leave the noisy half of that untouched, and the constant
        above records why five is enough to answer this particular question.
        """
        st = self._gate_stats.get(gate)
        if not st or st[0] < self.PROP_GEOMETRY_MIN_SAMPLES:
            return False
        mean = st[1]
        sigma = math.sqrt(max(st[2], 0.0))
        if not (mean >= 1000.0 and sigma < 0.1 * mean):
            return False                     # no fixed-distance signature
        band = max(3 * sigma, 0.01 * mean)
        return abs(float(km) - mean) <= band

    # The opening rule's window, and the buffer's own horizon. Both matter to
    # a reader: "no other sender in this field" means nothing without saying
    # how far back that was looked for.
    PROP_OPENING_WINDOW_S = 1800

    def prop_link_context(self, link: dict[str, Any]) -> dict[str, Any]:
        """Everything around one link that the link alone cannot say.

        Three findings want the same few counts, so they are computed once:

        **F-09** — `opening: null` conflates three different situations. A
        reader cannot tell "no other sender was heard here" from "the rule was
        met but nothing was recorded". The field counts below separate them.

        **F-22** — the opening rule groups by the midpoint of the two
        positions, which cannot see the strongest evidence there is: one gate
        hearing several distant unrelated senders. Grouping by the receiving
        gate is reported here beside the field grouping, so the two can be
        compared before either is trusted.

        **F-23** — a gate with four anomalies in six measured links is a
        candidate for being misplaced, and reads today as four separate
        discoveries. Its anomalous share travels with the link.

        All of it is read from the in-memory ring, which holds the last 500
        anomalous links and roughly seven hours on the live feed. That horizon
        is reported rather than assumed: a count of zero over an unstated
        window is not a fact.
        """
        from packet_parser import _latlon_to_locator

        ts = int(link.get("ts", 0) or 0)
        call, gate = link.get("call", ""), link.get("gate", "")
        base = str(call).split("-")[0]
        win = self.PROP_OPENING_WINDOW_S
        ring = list(self._prop_links)

        field = ""
        if link.get("s_lat") is not None and link.get("g_lat") is not None:
            field = _latlon_to_locator(
                (link["s_lat"] + link["g_lat"]) / 2,
                (link["s_lon"] + link["g_lon"]) / 2)[:2]

        def _field(l):
            if l.get("s_lat") is None or l.get("g_lat") is None:
                return ""
            return _latlon_to_locator((l["s_lat"] + l["g_lat"]) / 2,
                                      (l["s_lon"] + l["g_lon"]) / 2)[:2]

        near = [l for l in ring if abs(int(l.get("ts", 0) or 0) - ts) <= win]
        in_field = [l for l in near if field and _field(l) == field]
        at_gate = [l for l in near if l.get("gate") == gate]
        pair = [l for l in ring
                if l.get("call") == call and l.get("gate") == gate]

        f_senders = sorted({str(l.get("call", "")).split("-")[0]
                            for l in in_field})
        g_senders = sorted({str(l.get("call", "")).split("-")[0]
                            for l in at_gate})

        st = self._gate_stats.get(gate)
        gate_links = int(st[0]) if st else 0
        gate_anom = len([l for l in ring if l.get("gate") == gate])

        kms = [round(float(l.get("km", 0)), 1) for l in pair]
        return {
            "buffer": {
                "anomalous_links_held": len(ring),
                "window_s": win,
                "note": ("counts below come from the in-memory ring of recent "
                         "anomalous links, which a restart empties; a zero "
                         "here means 'not in this buffer', not 'never'"),
            },
            "field": field,
            # F-09
            "in_field": {
                "anomalous_links": len(in_field),
                "distinct_senders": f_senders,
                "rule_met": len(f_senders) >= 2,
            },
            # F-22 — the same question asked of the receiving gate instead
            "at_this_gate": {
                "anomalous_links": len(at_gate),
                "distinct_senders": g_senders,
                "rule_met": len(g_senders) >= 2,
                "note": ("one gate hearing several unrelated distant senders "
                         "is stronger evidence than two links sharing a "
                         "midpoint, and the field rule cannot see it. "
                         "Reported, not acted on"),
            },
            # F-09 — the repeat count for this pair
            "this_pair": {
                "records_held": len(pair),
                "distinct_distances_km": sorted(set(kms)),
                "note": ("the same station beaconing from the same spot is "
                         "flagged again every time; one distance repeated is "
                         "one finding, not several"),
            },
            # F-23
            "gate_anomalous_share": {
                "links_measured_lifetime": gate_links,
                "anomalous_in_buffer": gate_anom,
                "note": ("a gate whose links are nearly all anomalous is a "
                         "candidate for being misplaced rather than a "
                         "candidate for being remarkable"),
            },
        }

    def export_gate_stats(self) -> dict[str, list]:
        """Gate baselines worth carrying across a restart."""
        return {g: [round(v[0], 3), round(v[1], 3), round(v[2], 3)]
                for g, v in self._gate_stats.items()
                if v[0] >= self._GATE_STATS_MIN_KEEP}

    def import_gate_stats(self, data: dict) -> int:
        """Restore baselines saved by a previous run.

        No grace window, unlike the silence episodes: an episode is a claim
        about right now and goes stale, while "what this gate normally hears"
        is a property of an aerial on a hill. It is still an average the next
        link will move, so a gate that has genuinely changed corrects itself.
        """
        n = 0
        for g, v in (data or {}).items():
            try:
                if len(v) == 3:
                    self._gate_stats[str(g)] = [float(v[0]), float(v[1]), float(v[2])]
                    n += 1
            except (TypeError, ValueError):
                continue
        # Rebuild the deaf set from what was just restored. One walk, at
        # startup, off any request path. Without it a gate that was already
        # deaf before the restart stays unreported until its next packet —
        # and the gates most worth reporting are the quietest ones.
        self._deaf_gates.clear()
        for g, v in self._gate_stats.items():
            self._update_gate_reach(g, v)
        return n

    def gate_baseline(self, gate: str) -> dict[str, Any]:
        """What this gate normally hears — the number the anomaly was judged
        against. A link is only interesting relative to its own gate: 400 km
        is routine for a mountain-top igate and remarkable for a rooftop one,
        and without the baseline a reader cannot tell which they are holding.
        """
        st = self._gate_stats.get(gate)
        if st is None:
            # Baselines live in memory only, so a restart empties them. That
            # is not the same as "this gate is new", and a reader told only
            # "samples: 0" would reasonably conclude the wrong one — most of
            # all on a historical link, where the gate may be long gone.
            return {"gate": gate, "samples": 0, "established": False,
                    "note": "no baseline in this process — gate statistics "
                            "are in-memory and reset on restart, so this "
                            "means 'not measured since the agent last "
                            "started', not 'a new gate'"}
        count, mean, var = st
        sigma = math.sqrt(max(var, 0.0))
        established = count >= self.PROP_MIN_SAMPLES
        if not established:
            # Below PROP_MIN_SAMPLES there is no mean and no standard
            # deviation to report, and publishing these numbers as "mean_km"
            # and "sigma_km" invited every reader to compute with them anyway
            # — four separate outside readings did exactly that, one
            # concluding from "sigma 0.0" that all six samples must lie at the
            # identical distance.
            #
            # They do not. The EMA is SEEDED with the gate's first measured
            # distance and learns at _PROP_ALPHA, so a young baseline mostly
            # describes that one packet; a sigma of zero says the variance has
            # not moved off its seed, not that the samples agree. So the
            # figure is still given — it is the only thing known about the
            # gate — but under a name that cannot be mistaken for a statistic,
            # with the weight the first packet still carries stated outright.
            weight, note = self._young_gate_note(count)
            return {
                "gate": gate,
                "samples": int(count),
                "established": False,
                "ema_km": round(mean, 1),
                "ema_alpha": self._PROP_ALPHA,
                "first_sample_weight": round(weight, 3),
                "threshold_km": self.PROP_MIN_KM,
                "note": note,
            }
        return {
            "gate": gate,
            "samples": int(count),
            "established": True,
            "mean_km": round(mean, 1),
            "sigma_km": round(sigma, 1),
            # The threshold this link had to beat.
            "threshold_km": round(max(3 * mean, mean + 4 * sigma), 1),
        }

    def _young_gate_note(self, count: float) -> tuple[float, str]:
        """The warning that goes with an unestablished gate's figure.

        One wording, used by both the live baseline and the flag-time one:
        two texts saying almost the same thing about the same gate is how a
        reader ends up believing they are two facts.
        """
        weight = (1.0 - self._PROP_ALPHA) ** max(int(count) - 1, 0)
        return weight, (
            "no mean and no standard deviation are offered: this gate "
            "has {n} of the {need} measured links one would need. "
            "ema_km is an exponential moving average seeded with the "
            "gate's FIRST measured distance and updated at "
            "ema_alpha, so {pct}% of it is still that first "
            "observation — read it as 'roughly what this gate first "
            "heard', not as this gate's normal, and do not compute "
            "how far a link sits above or below it. This link was "
            "judged by the {floor} km floor alone."
        ).format(n=int(count), need=self.PROP_MIN_SAMPLES,
                 pct=round(weight * 100), floor=self.PROP_MIN_KM)

    def gate_baseline_at_flag(self, link: dict[str, Any]) -> dict[str, Any]:
        """The gate's baseline AS IT STOOD when this link was flagged.

        This is the block a link has to be judged by, and it is the one the
        bundle publishes as `gate_baseline`. Until now that name carried the
        LIVE figure, read at export time — so the "gate's own history" offered
        against an event included the event itself, and every sample that
        arrived after it. Measured on the live feed: between 1 and 29 extra
        samples, the busier the gate the worse. An outside reader computed a
        threshold, a margin and a confident verdict from that circle and was
        not being careless; the file handed it one (F-2026-08-16-01).

        Everything here comes off the link. Nothing is read from the current
        gate statistics, which is the whole point.
        """
        at = dict(link.get("at_flag") or {})
        gate = link.get("gate", "")
        if not at:
            return {
                "gate": gate, "recorded": False,
                "note": "this link predates flag-time recording, so what the "
                        "decision compared against cannot be reconstructed. "
                        "gate_baseline_now is the CURRENT figure and is not "
                        "what judged this link.",
            }
        count = int(at.get("samples") or 0)
        established = bool(at.get("established"))
        out: dict[str, Any] = {
            "gate": gate,
            "recorded": True,
            "read_at": "flag time",
            "samples": count,
            "established": established,
            "threshold_km": at.get("threshold_km"),
        }
        if established:
            out["mean_km"] = at.get("ema_km")
            out["sigma_km"] = at.get("sigma_km")
            out["gate_bar_km"] = at.get("gate_bar_km")
            out["judged_by"] = at.get("judged_by")
            out["gate_decided"] = at.get("gate_decided")
        else:
            out["ema_km"] = at.get("ema_km")
            out["ema_alpha"] = self._PROP_ALPHA
            weight, note = self._young_gate_note(count)
            out["first_sample_weight"] = round(weight, 3)
            out["note"] = note
        if at.get("threshold_km") is None:
            # v3.2.34 .. v3.2.80 recorded the count and the mean but not the
            # bar. Say so rather than reconstructing it from today's numbers,
            # which is the mistake this whole block exists to stop.
            out["threshold_km"] = None
            out["note"] = (
                "recorded before the threshold was kept on the link, so the "
                "bar this distance had to clear is not known for this event. "
                "The samples and the mean below ARE the flag-time ones."
            )
        return out

    def prop_detection_params(self) -> dict[str, Any]:
        """The rule that selected an anomalous link, for an outside reader."""
        return {
            "min_km": self.PROP_MIN_KM,
            "max_km": self.PROP_MAX_KM,
            "max_altitude_m": self.PROP_MAX_ALT_M,
            "gate_min_samples": self.PROP_MIN_SAMPLES,
            "rule": ("distance > min_km AND (the gate has fewer than "
                     "gate_min_samples measured links, or distance exceeds "
                     "max(3*mean, mean + 4*sigma) of that gate's own "
                     "smoothed distance baseline)"),
            "opening_rule": ("2 or more DISTINCT senders in the same "
                             "Maidenhead field within 30 minutes; one long "
                             "link alone is never an opening, because a "
                             "single misconfigured GPS can fake any distance. "
                             "Three kinds of link are excluded from this "
                             "grouping while remaining on the map: a suspect "
                             "one (`suspect`: the sender's position jumped "
                             "from its previous one faster than 1200 km/h, or "
                             "the sender is a balloon), which also leaves the "
                             "gate's baseline alone; one whose "
                             "own position contradicts its callsign "
                             "allocation, and one sitting on the repeated "
                             "distance of a gate that measures the same "
                             "value every time (mean >= 1000 km with sigma "
                             "under 10% of it) — that is a fixed coordinate "
                             "error, and repeated it supplies its own second "
                             "sender"),
            "excluded": ("internet-origin and digipeated packets, objects, "
                         "balloons above max_altitude_m, and links beyond "
                         "max_km (GPS garbage)"),
        }

    def prop_summary(self, max_links: int = 200) -> dict[str, Any]:
        """Current propagation picture: recent anomalous links + calibration
        stats (global distance histogram, per-gate baseline count)."""
        links = list(self._prop_links)[-max_links:]
        return {
            "links": links,
            "total_links": self._prop_total,
            "anomalous": self._prop_anomalous,
            "gates": len(self._gate_stats),
            # Gates that have stopped being able to flag. Reported rather than
            # left to be inferred from an absence, because that is what an
            # absence looks like from outside: nothing (F-2026-08-26-01).
            "deaf_gates": len(self._deaf_gates),
            "deaf": self.deaf_gates(),
            "hist": [{"lt": ub, "n": n} for ub, n
                     in zip(self._PROP_BUCKETS, self._prop_hist)],
        }

    # ------------------------------------------------------------------
    def get_all(self) -> list[dict[str, Any]]:
        """Return all stations as a list of dicts, sorted by last_seen desc."""
        rows = [r.to_dict() for r in list(self._stations.values())]
        rows.sort(key=lambda r: r["last_seen"] or 0, reverse=True)
        return rows

    # Fields the stations table, map markers and popups actually consume.
    # Everything else (comment, last_packet, wx, DB enrichment details…) is
    # served per-station by /api/stations/{callsign} when a row is opened —
    # on a full worldwide feed the complete dump grew past 40 MB per poll.
    _SLIM_FIELDS = (
        "callsign", "type", "icon", "symbol", "symbol_table",
        "symbol_overlay", "city", "district", "locator", "lat", "lon",
        "freq_mhz", "ai_org",
        # Only an earthquake Object carries it (F-2026-12-05-02): the map
        # hides those unless asked to show them.
        "quake_obj",
        # and its magnitude: from QUAKE_MAP_MIN_MAG it is shown all the same
        # (F-2026-12-06-01)
        "quake_mag",
        "online", "last_seen",
        # last_seen_ago_s is deliberately NOT here: it is last_seen subtracted
        # from now, and it cost 83 KB of a 1.24 MB response to send a number
        # the client can work out from the field beside it. to_dict() still
        # carries it, so the single-station endpoint and the desktop GUI are
        # unaffected.
        "self_beacon",
    )

    # _SLIM_FIELDS up to the three that _slim_all() works out itself (online,
    # last_seen, self_beacon), each with the record attribute it is read from.
    _SLIM_ATTRS = tuple(
        (k, "station_type" if k == "type" else k) for k in _SLIM_FIELDS
        if k not in ("online", "last_seen", "self_beacon"))

    _SLIM_CACHE_TTL = 2.0
    # The safety net: every this many seconds one full build is compared
    # with the rows kept record by record (F-2026-12-03-06).
    _SLIM_AUDIT_S = 900.0
    # Kept rows a refresh places again before it builds everything anew
    _SLIM_TAIL_MAX = 20000

    def slim_stale(self) -> bool:
        """True when _slim_all() would rebuild: no rows yet, or the adaptive
        window has passed."""
        window = max(self._SLIM_CACHE_TTL, self._slim_build_s * 4.0)
        return (self._slim_cache is None
                or time.time() - self._slim_cache_ts >= window)

    def _slim_rows(self) -> list[dict[str, Any]]:
        """The rows as they stand, rebuilt only if there are none yet.

        Readers do not wait for a rebuild: web_gui starts one in the
        background when the rows are stale and answers from these
        (F-2026-12-03-02). Calling _slim_all() here instead would also rebuild
        on the event loop whenever the window ran out between the web
        handler's refresh and this read."""
        rows = self._slim_cache
        return rows if rows is not None else self._slim_all()

    def _slim_snapshot(self) -> "tuple[list[dict[str, Any]], dict, list]":
        """(rows, index, byseq): the rows as _slim_rows() gives them, a
        1-degree grid over them, {_cell_key(floor(lat), floor(lon)):
        (numbers,)}, and the rows by number. A row's number rises with its
        place from the oldest row, so each cell, newest first like the rows,
        holds falling numbers (F-2026-12-03-05, -07). Rows set without an
        index (tests do) get one built here."""
        rows = self._slim_rows()
        st = self._slim_state
        if st is not None and st[0] is rows:
            return st
        top = len(rows) - 1
        cells: dict = {}
        for i, r in enumerate(rows):
            k = _row_cell(r)
            if k is not None:
                cells.setdefault(k, []).append(top - i)
        st = (rows, {k: tuple(v) for k, v in cells.items()}, rows[::-1])
        self._slim_state = st
        return st

    # Below this share of all stations in the box's cells, a request with
    # a time cut reads the cells; above it, the walk. With a
    # cut the walk stops at the first row older than it, so it reads only
    # the recent rows, of every area; the cells read the recent rows of the
    # box, then sort. Measured on the server 2026-12-03: the cells were
    # faster for the USA (21%), slower for Europe (29%) (F-2026-12-03-05).
    _GRID_CUT_SHARE = 0.2

    @staticmethod
    def _bbox_rows(
        rows: list, grid: dict, byseq: list,
        bbox: "tuple[float, float, float, float]",
        cut: Optional[float] = None,
    ) -> "Optional[list[dict[str, Any]]]":
        """The rows of the stations inside bbox (and heard at or after
        `cut`, if given), in row order: the same rows in the same order a
        walk of every row gives, from only the grid cells the box touches.
        None when the walk is the cheaper way to the same answer: the
        caller then walks, exactly as every request did before.

        Before this, a bbox read all ~227k rows on every request, 1-2.4 s on
        the server beside a rebuild (F-2026-12-03-05)."""
        s, w, n, e = bbox
        if s != s or w != w or n != n or e != e:          # NaN: matches nothing
            return []
        # Infinite or absurd bounds clamp to the same answer, and floor()
        # cannot take an infinity.
        s, w, n, e = (min(max(v, -1000.0), 1000.0) for v in (s, w, n, e))
        lat0, lat1 = max(math.floor(s), -90), min(math.floor(n), 90)
        lon0, lon1 = max(math.floor(w), -180), min(math.floor(e), 180)
        if lat0 > lat1 or lon0 > lon1:
            return []
        if (lat1 - lat0 + 1) * (lon1 - lon0 + 1) > len(grid):
            # A box with more cells than the grid holds is most of the
            # world: gathering and sorting nearly every row costs more.
            return None
        cells = [(y, x, grid.get(_cell_key(y, x)))
                 for y in range(lat0, lat1 + 1)
                 for x in range(lon0, lon1 + 1)]
        if cut is not None:
            held = sum(len(c) for _, _, c in cells if c)
            if held > len(rows) * StationDB._GRID_CUT_SHARE:
                return None
        out: list[int] = []
        for cy, cx, lst in cells:
            if not lst:
                continue
            inner = s <= cy and cy + 1 <= n and w <= cx and cx + 1 <= e
            if inner and cut is None:
                out.extend(lst)
                continue
            for i in lst:
                r = byseq[i]
                if cut is not None and (r.get("last_seen") or 0) < cut:
                    break                       # each cell is newest first
                if inner or (s <= r["lat"] <= n and w <= r["lon"] <= e):
                    out.append(i)
        # Newest first across the cells, in the rows' own order. The sort is
        # of the rows' numbers, small ints: sorting by last_seen, an int
        # past 2**30 that Python compares the slow way, took 3x as long
        # (F-2026-12-03-07).
        out.sort()
        return [byseq[i] for i in reversed(out)]

    def slim_mark(self, rec: "StationRecord") -> None:
        """Queue a station for its map row: call it after any change to a
        field the row carries (_SLIM_ATTRS, packet_count, last_seen,
        self_beacon), and when a record leaves the registry.

        The row is rebuilt at the next refresh, from the record as it stands
        then. A record is queued once however often it changes, so the queue
        never holds more than the registry. check_slim_live fails if a field
        is assigned anywhere that does not end here (F-2026-12-03-06)."""
        if not rec.slim_dirty:
            rec.slim_dirty = True
            self._slim_q.append(rec)

    def _slim_row(self, r: "StationRecord", now: float) -> dict[str, Any]:
        """The map row of one station as of `now`.

        Each row is read straight off the record. It used to go through
        to_dict(), which builds 45 keys to keep 16: on a 456k-station
        registry that was 70% of a 4.7 s rebuild, and 7-18 s on the server
        (F-2026-12-03-02). The rows are the same as before, key order
        included; check_slim_rebuild compares them with to_dict().

        Empty is not information, and at 4000 rows it is not free either.
        Measured on the live feed 2026-08-14, in a 1.24 MB response:
        city and district empty on 100% of rows (67 KB), self_beacon
        false on 100% (80 KB), ai_org empty on 97%, symbol_overlay on
        62%, freq_mhz absent on 65%. A quarter of the payload was keys
        carrying nothing, re-sent every poll.

        `online` is deliberately NOT dropped when false: false means
        offline and null means unknown, and the map draws those
        differently. Absent reads as null, so dropping false would
        silently promote every offline station to unknown."""
        row = {}
        for k, a in self._SLIM_ATTRS:
            v = getattr(r, a)
            if v is None or v == "":
                continue
            row[k] = v
        if r.packet_count != 0:          # StationRecord.online
            row["online"] = (now - r.last_seen) < OFFLINE_THRESHOLD.get(
                r.station_type, 4 * 3600)
        row["last_seen"] = int(r.last_seen)
        if r.self_beacon:
            row["self_beacon"] = r.self_beacon
        return row

    def _slim_flip(self, cs: str, r: "StationRecord", row: dict) -> None:
        """Schedule the moment an online row turns offline: no packet comes
        to say so, only time passes."""
        if row.get("online"):
            t = r.last_seen + OFFLINE_THRESHOLD.get(r.station_type, 4 * 3600)
            if self._slim_flip_at.get(cs) != t:
                self._slim_flip_at[cs] = t
                heapq.heappush(self._slim_flips, (t, cs))
        else:
            self._slim_flip_at.pop(cs, None)

    def _slim_publish(self, rows: list, grid: dict, byseq: list) -> None:
        # Rows, their index and the rows by number together, in one
        # assignment, so a reader on another thread never pairs new rows
        # with an old index. None of them is changed after this: the next
        # refresh makes new ones.
        self._slim_state = (rows, grid, byseq)
        self._slim_cache = rows
        self._slim_version += 1

    def _slim_number(self, order: dict) -> dict:
        """Number the rows of `order` from 0, oldest first, and index them
        by cell: sets _slim_seq, _slim_byseq and _slim_cells, and returns
        the grid to publish. Runs with every full build, and when the
        numbers left by moved rows outnumber the rows (_slim_update)."""
        seqof: dict = {}
        cells: dict = {}
        for i, (cs, row) in enumerate(order.items()):
            seqof[cs] = i
            k = _row_cell(row)
            if k is not None:
                c = cells.get(k)
                if c is None:
                    cells[k] = {cs: i}
                else:
                    c[cs] = i
        self._slim_seq = seqof
        self._slim_byseq = list(order.values())
        self._slim_cells = cells
        return {k: _cell_tuple(c) for k, c in cells.items()}

    def _slim_renumber(self) -> dict:
        """_slim_number() without reading the rows: the cells keep their
        stations and their order, only the numbers close up. Returns the
        grid to publish."""
        order = self._slim_order
        seqof = dict(zip(order, range(len(order))))
        cells = {k: {cs: seqof[cs] for cs in c}
                 for k, c in self._slim_cells.items()}
        self._slim_seq = seqof
        self._slim_byseq = list(order.values())
        self._slim_cells = cells
        return {k: _cell_tuple(c) for k, c in cells.items()}

    def _slim_holes_max(self, rows: int) -> int:
        """Each moved row leaves a hole in _slim_byseq; past this many,
        _slim_update renumbers: a pass over the kept rows, none rebuilt,
        about once per registry's worth of moves (~50 min on the server)."""
        return rows + 4096

    def _slim_full(self, now: float) -> None:
        """Every row built anew, and the structures that keep them: at
        start, after a load, and whenever the incremental path cannot go
        on (an error, a clock that went back)."""
        q = self._slim_q
        while q:                        # what changes after this is queued again
            try:
                q.popleft().slim_dirty = False
            except IndexError:
                break
        # Each row is placed by the last_seen it carries. Sorting the
        # records first and building their rows after placed a station heard
        # in between (the build takes seconds, packets keep coming) by its
        # older time, and no later refresh moved it: its row had not changed
        # since (F-2026-12-03-09).
        recs = list(self._stations.values())
        rows = [self._slim_row(r, now) for r in recs]
        # Floats: they sort in CPython's fast path, last_seen's ints do not
        # (F-2026-12-03-07); and no tuple per row for the GC to track.
        keys = [float(row["last_seen"]) for row in rows]
        place = sorted(range(len(rows)), key=keys.__getitem__, reverse=True)
        rows = [rows[i] for i in place]
        recs = [recs[i] for i in place]
        order: dict = {}
        self._slim_flip_at = {}
        for r, row in zip(reversed(recs), reversed(rows)):     # oldest first
            cs = r.callsign
            order[cs] = row
            if row.get("online"):
                self._slim_flip_at[cs] = r.last_seen + OFFLINE_THRESHOLD.get(
                    r.station_type, 4 * 3600)
        self._slim_flips = [(t, cs) for cs, t in self._slim_flip_at.items()]
        heapq.heapify(self._slim_flips)
        self._slim_order = order
        grid = self._slim_number(order)
        self._slim_publish(rows, grid, self._slim_byseq)

    def _slim_update(self, now: float) -> bool:
        """Rebuild the rows of the queued stations and of those whose
        online time ran out, and publish. False when nothing changed.
        Raises _SlimResort when a row would go out of order (the clock
        went back): the caller then builds in full."""
        order = self._slim_order
        cells = self._slim_cells
        seqof = self._slim_seq
        flip_at = self._slim_flip_at
        heap = self._slim_flips
        todo: dict = {}
        q = self._slim_q
        for _ in range(len(q)):
            try:
                rec = q.popleft()
            except IndexError:
                break
            rec.slim_dirty = False      # before reading it: a change after
            todo[rec.callsign] = rec    # this queues it again
        due = []
        while heap and heap[0][0] <= now:
            due.append(heapq.heappop(heap))
        for t, cs in due:
            if flip_at.get(cs) == t:
                del flip_at[cs]
                todo.setdefault(cs, None)
        if len(heap) > 2 * len(flip_at) + 1024:
            heap[:] = [(t, cs) for cs, t in flip_at.items()]
            heapq.heapify(heap)
        if not todo:
            return False
        # A copy: readers keep the list they were handed, unchanged.
        byseq = list(self._slim_byseq)
        touched: set = set()
        resort: set = set()
        moved = []
        changed = False
        for cs in todo:
            rec = self._stations.get(cs)
            old = order.get(cs)
            if rec is None:                          # pruned
                if old is not None:
                    del order[cs]
                    byseq[seqof.pop(cs)] = None
                    k = _row_cell(old)
                    if k is not None:
                        c = cells[k]
                        del c[cs]
                        if not c:
                            del cells[k]
                        touched.add(k)
                    flip_at.pop(cs, None)
                    changed = True
                continue
            row = self._slim_row(rec, now)
            self._slim_flip(cs, rec, row)
            if row == old:
                continue
            changed = True
            if old is None or old["last_seen"] != row["last_seen"]:
                moved.append((row["last_seen"], cs, row, old))
                continue
            order[cs] = row                          # keeps its place
            seq = seqof[cs]                          # and its number
            byseq[seq] = row
            ko, kn = _row_cell(old), _row_cell(row)
            if ko == kn:
                continue                             # the cell holds numbers
            if ko is not None:
                c = cells[ko]
                del c[cs]
                if not c:
                    del cells[ko]
                touched.add(ko)
            if kn is not None:
                c = cells.get(kn)
                if c is None:
                    cells[kn] = {cs: seq}
                else:
                    c[cs] = seq
                    resort.add(kn)              # placed by its number
                touched.add(kn)
        if moved:
            moved.sort(key=lambda m: (m[0], m[1]))
            moving = {m[1] for m in moved}
            # A kept row can be newer than a moved one: packets arrive while
            # rows are being built, and the row built last is the newest.
            # Those few seconds of rows at the newest end are placed again
            # together with the moved ones. Building everything anew instead
            # took seconds, in which the same happened again: every refresh
            # became a full build (F-2026-12-04-01).
            oldest = moved[0][0]
            tail = []
            for cs in reversed(order):
                if cs in moving:
                    continue
                row = order[cs]
                if row["last_seen"] <= oldest:
                    break
                tail.append((row["last_seen"], cs, row, row))
                if len(tail) > self._SLIM_TAIL_MAX:  # the clock went far back
                    self.slim_last_resort = "%s heard %d, after %s %d" % (
                        moved[0][1], oldest, tail[0][1], tail[0][0])
                    raise _SlimResort()
            if tail:
                moved += tail
                moved.sort(key=lambda m: (m[0], m[1]))
            for _, cs, row, old in moved:
                s0 = seqof.get(cs)
                if s0 is not None:
                    byseq[s0] = None
                seq = len(byseq)
                byseq.append(row)
                seqof[cs] = seq
                order.pop(cs, None)
                order[cs] = row                      # newest end
                ko, kn = (_row_cell(old) if old is not None else None,
                          _row_cell(row))
                if ko is not None and ko != kn:
                    c = cells[ko]
                    del c[cs]
                    if not c:
                        del cells[ko]
                    touched.add(ko)
                if kn is not None:
                    c = cells.get(kn)
                    if c is None:
                        cells[kn] = {cs: seq}
                    else:
                        c.pop(cs, None)
                        c[cs] = seq
                    touched.add(kn)
        for k in resort:
            c = cells.get(k)
            if c:
                cells[k] = dict(sorted(c.items(), key=lambda kv: kv[1]))
        if not changed:
            return False
        if len(byseq) - len(order) > self._slim_holes_max(len(order)):
            self.slim_renumbers += 1
            grid = self._slim_renumber()
            byseq = self._slim_byseq
        else:
            self._slim_byseq = byseq
            grid = dict(self._slim_state[1]) if self._slim_state else {}
            for k in touched:
                c = cells.get(k)
                if c:
                    grid[k] = _cell_tuple(c)
                else:
                    grid.pop(k, None)
        self._slim_publish(list(reversed(order.values())), grid, byseq)
        return True

    def _slim_audit(self, now: float) -> int:
        """The safety net: build every row in full and compare with the rows
        kept record by record. Returns the differences found; with any, the
        full build replaces them. A station changed while this runs is
        queued again and is not counted."""
        recs = list(self._stations.values())
        want = {r.callsign: self._slim_row(r, now) for r in recs}
        order = self._slim_order or {}
        seqof = self._slim_seq
        byseq = self._slim_byseq
        # (callsign, what): object and item names hold spaces ("HB9QAA A"),
        # so the callsign is never parsed back out of a joined string; doing
        # so missed the skip below for them (F-2026-12-03-10).
        bad = [(cs, "") for cs, row in want.items() if order.get(cs) != row]
        bad += [(cs, "") for cs in order if cs not in want]
        prev = None
        for row in order.values():                   # oldest first
            if prev is not None and row["last_seen"] < prev:
                bad.append((row["callsign"], "order"))
                break
            prev = row["last_seen"]
        last = -1
        for cs, row in order.items():
            s = seqof.get(cs)
            if (s is None or s <= last or s >= len(byseq)
                    or byseq[s] is not row):
                bad.append((cs, "number"))
                break
            last = s
        if (len(seqof) != len(order)
                or len(byseq) - byseq.count(None) != len(order)):
            bad.append(("", "number count"))
        held = 0
        for k, c in self._slim_cells.items():
            held += len(c)
            last = -1
            for cs, s in c.items():
                row = order.get(cs)
                if (row is None or seqof.get(cs) != s or s <= last
                        or _row_cell(row) != k):
                    bad.append((cs, "cell"))
                last = s
        if held != sum(1 for row in order.values()
                       if _row_cell(row) is not None):
            bad.append(("", "cell count"))
        real = []
        for cs, what in bad:
            r = self._stations.get(cs)
            if r is not None and r.slim_dirty:
                continue                             # changed meanwhile
            real.append(cs + (" (%s)" % what if what else ""))
        self.slim_audit_last = (now, len(real), len(want), real[:3])
        if real:
            self._slim_full(now)
        return len(real)

    def _slim_all(self) -> list[dict[str, Any]]:
        """The shared, cached base for get_slim(): every station, slim
        fields only, most recently heard first.

        Since v3.3.34 a refresh rebuilds only the rows of stations that
        changed (slim_mark) or went offline, a few hundred of ~227k; the
        full build of every row runs at start, after a load, on an error,
        and every _SLIM_AUDIT_S as the safety net (F-2026-12-03-06). Until
        then every refresh built every row: 1.5 s on the server, holding
        the GIL while map requests waited for it.

        The cache window ADAPTS to how long the rebuild actually takes. A
        fixed 2 s window livelocked a worldwide feed once the registry grew
        past ~70k stations: the rebuild itself took longer than the window,
        so every request found the cache already stale and rebuilt again,
        and the event loop never got a turn — packets kept flowing but the
        whole HTTP API stopped answering. Holding the result for a multiple
        of the build cost keeps that from recurring at any registry size,
        instead of needing this constant re-tuned as the feed grows.
        """
        window = max(self._SLIM_CACHE_TTL, self._slim_build_s * 4.0)
        if (self._slim_cache is not None
                and time.time() - self._slim_cache_ts < window):
            return self._slim_cache
        with self._slim_lock:
            # Another thread may have refreshed while this one waited.
            if (self._slim_cache is not None
                    and time.time() - self._slim_cache_ts < window):
                return self._slim_cache
            t0 = now = time.time()
            full = self._slim_cache is None or self._slim_order is None
            if not full and now < self._slim_now - 1:
                # Rows already turned offline may be online again.
                self.slim_last_resort = "the clock went back %d s" % (
                    self._slim_now - now)
                self.slim_resorts += 1
                full = True
            self._slim_now = now
            if not full:
                try:
                    self._slim_update(now)
                    if now - self._slim_audit_ts >= self._SLIM_AUDIT_S:
                        self._slim_audit_ts = now
                        self._slim_audit(now)
                except _SlimResort:
                    self.slim_resorts += 1
                    full = True
                except Exception as e:      # noqa: BLE001 - fall back, counted
                    self.slim_errors += 1
                    self.slim_last_error = repr(e)
                    full = True
            if full:
                self._slim_full(now)
                self._slim_audit_ts = now
            self._slim_cache_ts = time.time()
            self._slim_build_s = self._slim_cache_ts - t0
            return self._slim_cache

    def get_slim(
        self, limit: int = 0,
        bbox: "Optional[tuple[float, float, float, float]]" = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """List view of the registry: only the fields the station table and
        the map need, most recently heard first, optionally capped at
        `limit` rows. `bbox` = (south, west, north, east) keeps only
        stations inside that box (applied before the cap, so a zoomed map
        view gets every station of the area even when the global list is
        capped). Returns (rows, total_matching_count)."""
        if bbox is not None:
            # Through the grid, not a walk of every row (F-2026-12-03-05).
            # A station with no position has no "lat" key at all (v3.2.29
            # dropped empty values) and is simply not in the grid; reading
            # it with [] once answered every bbox request with 500 for a day.
            rows, grid, byseq = self._slim_snapshot()
            found = self._bbox_rows(rows, grid, byseq, bbox)
            if found is None:
                s, w, n, e = bbox
                found = [r for r in rows
                         if r.get("lat") is not None
                         and r.get("lon") is not None
                         and s <= r["lat"] <= n and w <= r["lon"] <= e]
            rows = found
            total = len(rows)
            if limit > 0:
                rows = rows[:limit]
            return rows, total
        rows = self._slim_rows()
        total = len(rows)
        if limit > 0:
            rows = rows[:limit]
        return rows, total

    def slim_clusters(
        self, bbox: "tuple[float, float, float, float]", cell_deg: float,
        max_age_s: float, quake_obj: bool = True,
    ) -> "tuple[list[dict[str, Any]], int]":
        """The map's badges below zoom 9 (2026-10-10): every station of the
        box heard within max_age_s, bucketed on a cell_deg grid. Returns
        ([{"n", "lat", "lon"} per bucket, a lone station as its own slim row
        with n=1], stations counted). quake_obj=False leaves earthquake
        Objects out of the count as well as the map (F-2026-12-05-02),
        those below QUAKE_MAP_MIN_MAG since F-2026-12-06-01.

        Until now the browser bucketed `/api/stations?limit=3000&bbox=`, most
        recently heard first. Over Europe that was the last two minutes - about
        3,000 of the 29,014 heard there in 24 h - and under 3,000 it was the
        whole registry of the area, dead stations included: one badge, two
        meanings. Counted here there is no cap, and the answer is a few
        hundred buckets instead of thousands of rows.
        """
        cut = time.time() - max_age_s
        cell = max(float(cell_deg), 1e-4)
        buckets: dict = {}
        total = 0
        # The stations of the box heard since `cut`, newest first: from the
        # grid cells the box touches, or, where that is not cheaper, the
        # walk of every row as before (F-2026-12-03-05). The tests below
        # are the walk's; the cells' rows pass them all.
        rows, grid, byseq = self._slim_snapshot()
        found = self._bbox_rows(rows, grid, byseq, bbox, cut)
        s, w, n, e = bbox
        for r in (rows if found is None else found):
            if (r.get("last_seen") or 0) < cut:
                break
            lat, lon = r.get("lat"), r.get("lon")
            if (lat is None or lon is None
                    or not (s <= lat <= n and w <= lon <= e)):
                continue
            if (not quake_obj and r.get("quake_obj")
                    and (r.get("quake_mag") or 0) < QUAKE_MAP_MIN_MAG):
                continue
            total += 1
            k = (math.floor(lat / cell), math.floor(lon / cell))
            b = buckets.get(k)
            if b is None:
                buckets[k] = [1, lat, lon, r]
            else:
                b[0] += 1
                b[1] += lat
                b[2] += lon
        out = []
        for cnt, slat, slon, first in buckets.values():
            if cnt == 1:
                out.append(dict(first, n=1))
            else:
                out.append({"n": cnt, "lat": round(slat / cnt, 5),
                            "lon": round(slon / cnt, 5)})
        return out, total

    def slim_cache_token(self) -> str:
        """Cheap version stamp for the current get_slim() base — changes
        exactly when a refresh changed a row (F-2026-12-03-06), and with
        every start. Used for ETag: identical
        bbox/limit requests within the same cache window return the same
        bytes, so a client holding a matching ETag can be told 304 instead
        of re-encoding/re-sending the payload."""
        return "%d.%d" % (self._slim_born, self._slim_version)

    def get_one(self, callsign: str) -> Optional[dict[str, Any]]:
        rec = self._stations.get(callsign)
        return rec.to_dict() if rec else None

    def search(self, query: str, exclude_base: "set", limit: int = 20
               ) -> "tuple[int, list[dict[str, Any]]]":
        """Callsigns matching an aprs.fi-style query, newest-heard first.

        Returns (total matches, at most `limit` of them). `exclude_base` holds
        base calls that asked not to be looked up (NOLOOKUP); they are left
        out. A station with no position is kept and says so - the detail can
        still be opened, there is just nowhere on the map to go.
        """
        pat = callsign_query(query)
        if pat is None:
            return 0, []
        # Most queries start with literal characters (TA3HX*): a startswith
        # on ~300,000 keys is a fraction of the cost of a regex on each.
        q = query.strip().upper()
        prefix = re.split(r"[*?]", q, maxsplit=1)[0]
        if prefix == q:                       # no wildcard: one dict lookup
            calls = [q] if q in self._stations else []
        else:
            keys = list(self._stations)       # one C-level copy, then filter
            if prefix:
                keys = [k for k in keys if k.startswith(prefix)]
            calls = [k for k in keys if pat.fullmatch(k)]
        hits = [r for r in (self._stations.get(c) for c in calls
                            if c.split("-")[0] not in exclude_base)
                if r is not None]
        hits.sort(key=lambda r: r.last_seen or 0, reverse=True)
        out = []
        for r in hits[:max(0, limit)]:
            has_pos = r.lat is not None and r.lon is not None
            out.append({"callsign": r.callsign, "lat": r.lat, "lon": r.lon,
                        "has_position": has_pos,
                        # Sends a position we cannot read, as against none at
                        # all (F-2026-10-10-03).
                        "position_unreadable": bool(
                            not has_pos and r.position_unreadable),
                        "last_seen": int(r.last_seen or 0),
                        "last_seen_ago_s": r.last_seen_ago_s,
                        "type": r.station_type})
        return len(hits), out

    def has_gated(self, callsign: str) -> bool:
        """True when this callsign has been seen gating somebody to APRS-IS.

        A symbol says what a station calls itself; this says what it has
        actually done. An igate that is only a symbol helps nobody who is
        looking for a way onto the network.
        """
        return callsign.upper() in self._gate_stats

    def nearest_of_type(self, lat: float, lon: float, kinds: "tuple",
                        max_km: float = 250.0,
                        limit: int = 3) -> "list[tuple[dict, float]]":
        """Closest stations of the given symbol types, nearest first.

        Walks the whole registry like nearest_wx, so it belongs off the event
        loop. The type test comes first: on the live feed it rejects nine
        records in ten before any trigonometry runs.
        """
        hits: "list[tuple[float, Any]]" = []
        for rec in list(self._stations.values()):
            if (rec.station_type not in kinds
                    or rec.lat is None or rec.lon is None):
                continue
            d = self._haversine_km(lat, lon, rec.lat, rec.lon)
            if d <= max_km:
                hits.append((d, rec))
        hits.sort(key=lambda h: h[0])
        return [(rec.to_dict(), d) for d, rec in hits[:limit]]

    def nearest_wx(self, lat: float, lon: float,
                   max_km: float = 100.0) -> "Optional[tuple[dict, float]]":
        """The closest station carrying a live weather reading, or None.

        Walks the whole registry, so call it off the event loop like
        silence_cells(). The temperature test comes first and rejects all but
        a few thousand records before any trigonometry runs.
        """
        best, best_km = None, None
        for rec in list(self._stations.values()):
            if rec.wx_temp_c is None or rec.lat is None or rec.lon is None:
                continue
            d = self._haversine_km(lat, lon, rec.lat, rec.lon)
            if best_km is None or d < best_km:
                best, best_km = rec, d
        if best is None or best_km > max_km:
            return None
        return best.to_dict(), best_km

    def count(self) -> int:
        return len(self._stations)

    def check_transitions(
        self,
        watch_filter: "set[str]" = None,
    ) -> "list[tuple[StationRecord, str]]":
        """
        Detect online↔offline transitions for DB-matched repeaters.

        Returns list of (record, event) where event is "offline" or "online".
        On the very first call, prev_online is initialised with no alerts.
        Only stations with a DB record are checked.
        watch_filter: if non-empty, only check those base callsigns.
        """
        # A snapshot: this runs on the web loop while the agent thread adds
        # stations. Iterating the live dict ended the monitor loop eight
        # times in November with "dictionary changed size during
        # iteration" (F-2026-11-18-01).
        results = []
        for rec in list(self._stations.values()):
            if rec.db_record is None:
                continue
            if watch_filter and rec.base_call not in watch_filter:
                continue
            current = rec.online  # True / False / None
            if current is None:
                continue          # DB-only, never heard live — skip
            if rec.prev_online is None:
                # First evaluation: just store, no alert
                rec.prev_online = current
                continue
            if current != rec.prev_online:
                event = "online" if current else "offline"
                results.append((rec, event))
                rec.prev_online = current
        return results

    def get_unanalyzed(self, max_n: int = 20) -> "list[StationRecord]":
        """
        Return up to max_n stations that have a comment but no AI analysis yet.
        Prioritises DB-matched stations, then others.
        """
        candidates = [
            r for r in list(self._stations.values())
            if not r.ai_analyzed and r.comment.strip()
        ]
        # DB-matched first
        candidates.sort(key=lambda r: (not r.db_record, -r.packet_count))
        return candidates[:max_n]

    def reset(self) -> None:
        self._stations.clear()

    # ------------------------------------------------------------------
    # SQLite persistence — survives agent/GUI restarts so the beacon-cadence
    # baseline (silence detection) builds up over days, not sessions.

    _SQL_COLS = (
        "callsign", "first_seen", "last_seen", "packet_count",
        "lat", "lon", "locator", "symbol", "symbol_table", "symbol_overlay",
        "station_type", "icon", "city", "district", "freq_mhz", "tone_hz",
        "comment", "ai_org", "ai_description", "ai_analyzed",
        "ema_interval_s", "last_gate", "hour_counts", "is_object",
    )

    def save_sqlite(self, path: str, full: bool = True) -> int:
        """Persist station records. Returns number of rows written.

        full=False writes only the records heard since the last flush. The
        minute flush used to rewrite every row: 252,427 took 10-18 s in
        September (F-2026-09-15-01) and the registry held 419,192 on
        2026-11-18, while only a few thousand are heard in a minute
        (F-2026-11-18-02). A change made outside a packet - an AI note, a
        geocoded city - waits for the next full flush, which the persist
        loop runs hourly and at shutdown.
        """
        con = _connect(path)
        try:
            con.execute(
                "CREATE TABLE IF NOT EXISTS stations ("
                "callsign TEXT PRIMARY KEY, first_seen REAL, last_seen REAL,"
                "packet_count INTEGER, lat REAL, lon REAL, locator TEXT,"
                "symbol TEXT, symbol_table TEXT, symbol_overlay TEXT,"
                "station_type TEXT, icon TEXT, city TEXT, district TEXT,"
                "freq_mhz REAL, tone_hz REAL, comment TEXT,"
                "ai_org TEXT, ai_description TEXT, ai_analyzed INTEGER,"
                "ema_interval_s REAL, last_gate TEXT, hour_counts TEXT,"
                "is_object INTEGER)"
            )
            # Migrate pre-v2.9.3 tables that lack the is_object column
            try:
                con.execute(
                    "ALTER TABLE stations ADD COLUMN is_object INTEGER")
            except sqlite3.OperationalError:
                pass
            rows = [
                (r.callsign, r.first_seen, r.last_seen, r.packet_count,
                 r.lat, r.lon, r.locator, r.symbol, r.symbol_table,
                 r.symbol_overlay, r.station_type, r.icon, r.city, r.district,
                 r.freq_mhz, r.tone_hz, r.comment, r.ai_org, r.ai_description,
                 int(r.ai_analyzed), r.ema_interval_s, r.last_gate,
                 json.dumps(r.hour_counts), int(r.is_object))
                # list() snapshot: this runs in an executor thread while the
                # event loop keeps ingesting — iterating the live dict raised
                # "dictionary changed size during iteration" ~20% of flushes
                # on the 90 pkt/s worldwide feed. list(dict.values()) is a
                # single C-level call, atomic under the GIL.
                for r in list(self._stations.values())
                # Cleared before the fields are read: a packet landing in
                # between sets it again and the record goes next minute.
                if _take_unsaved(r) or full
            ]
            con.executemany(
                "INSERT OR REPLACE INTO stations VALUES ("
                + ",".join("?" * len(self._SQL_COLS)) + ")", rows)
            con.commit()
            return len(rows)
        finally:
            con.close()

    # A station not heard for this long leaves the registry and the database
    # (operator's decision, 2026-12-03, F-2026-12-03-03). The registry had
    # only grown: 459,288 stations, 51% of them last heard over 30 days
    # before. Silence judgement looks back 24 h, so it never used them.
    REGISTRY_MAX_AGE_S = 30 * 86400

    def prune_unheard(self, path: Optional[str] = None,
                      max_age_s: float = REGISTRY_MAX_AGE_S,
                      ) -> tuple[int, int]:
        """Drop stations not heard for max_age_s, from memory and from the
        database at `path`. Returns (records, rows) removed.

        The age is measured from the newest packet heard, not the clock: a
        server that was down for a month must not wake to an empty registry.
        Records with no packet (repeater-database only) are never dropped.
        Runs in an executor thread while packets keep arriving, so each
        record is looked up again before it goes."""
        ref = max(self.last_ingest_ts or 0.0, self.stored_newest_seen or 0.0)
        if not ref:
            return 0, 0
        cut = ref - max_age_s
        gone = 0
        for cs, r in list(self._stations.items()):
            if r.packet_count and (r.last_seen or 0) < cut:
                if self._stations.get(cs) is r and (r.last_seen or 0) < cut:
                    self._stations.pop(cs, None)
                    self.slim_mark(r)           # its map row goes too
                    gone += 1
        rows = 0
        if path and Path(path).exists():
            con = _connect(path)
            try:
                # The callsign alone stays behind, so the station count can
                # still cover every station ever tracked (count_ever).
                con.execute(self._GONE_DDL)
                con.execute(
                    "INSERT OR IGNORE INTO stations_gone(callsign) "
                    "SELECT callsign FROM stations WHERE last_seen < ? "
                    "AND packet_count > 0", (cut,))
                # A row older than the cut whose record was heard again
                # within the last minute is deleted here and written back
                # by the next flush: the record is still marked unsaved.
                rows = con.execute(
                    "DELETE FROM stations WHERE last_seen < ? "
                    "AND packet_count > 0", (cut,)).rowcount
                con.commit()
                self.gone_count = self._count_gone(con)
            except sqlite3.Error:
                rows = 0
            finally:
                con.close()
        return gone, rows

    # Callsigns pruned from the registry (F-2026-12-03-04). Only the callsign:
    # it is what keeps a returning station from being counted twice.
    _GONE_DDL = ("CREATE TABLE IF NOT EXISTS stations_gone "
                 "(callsign TEXT PRIMARY KEY)")

    @staticmethod
    def _count_gone(con: "sqlite3.Connection") -> int:
        """Pruned callsigns not back in the stations table."""
        try:
            return con.execute(
                "SELECT count(*) FROM stations_gone g WHERE NOT EXISTS "
                "(SELECT 1 FROM stations s WHERE s.callsign = g.callsign)"
            ).fetchone()[0]
        except sqlite3.Error:
            return 0

    def count_ever(self) -> int:
        """Every station ever tracked: the registry plus the callsigns pruned
        from it that have not come back. A station that returns is counted
        twice until the next hourly prune recounts, at most an hour's worth."""
        return len(self._stations) + self.gone_count

    def load_sqlite(self, path: str) -> int:
        """Load persisted records (skips callsigns already in memory)."""
        if not Path(path).exists():
            return 0
        con = _connect(path)
        try:
            # load runs BEFORE the first save at startup — migrate here too,
            # or the SELECT below fails on a pre-v2.9.3 database and the
            # whole persisted registry is silently lost.
            try:
                con.execute(
                    "ALTER TABLE stations ADD COLUMN is_object INTEGER")
            except sqlite3.OperationalError:
                pass
            cur = con.execute(
                "SELECT " + ",".join(self._SQL_COLS) + " FROM stations")
            n = 0
            dropped = 0
            voided: dict = {}
            for row in cur:
                d = dict(zip(self._SQL_COLS, row))
                cs = d["callsign"]
                if not cs or cs in self._stations:
                    continue
                r = StationRecord(cs)
                r.first_seen   = d["first_seen"] or time.time()
                r.last_seen    = d["last_seen"] or r.first_seen
                r.packet_count = d["packet_count"] or 0
                # A position is checked wherever it enters, not only at the
                # parser: rows written before that rule existed would
                # otherwise be reloaded on every start, complete with the
                # malformed locators they produced on the way in.
                #
                # Three cases, not two. A row with no position is not a row
                # with a bad one — conflating them made the first version of
                # this report 28,086 where the truth was 47, and blanked the
                # locator of every position-less station, which the repeater
                # database can supply without any lat/lon being parsed.
                r.locator = d["locator"] or ""
                # F-2026-10-10-03: a placeholder (0/0, 90/180, north of what
                # Mercator draws) is no position, and neither is the value the
                # unanchored pattern used to read from a malformed field - when
                # the stored packet text still shows that is where it came
                # from. Every one dropped is kept in meta `positions_voided`.
                misread = misread_position(d["comment"] or "")
                if d["lat"] is None or d["lon"] is None:
                    r.position_unreadable = misread is not None
                else:
                    lat, lon = float(d["lat"]), float(d["lon"])
                    # Misread first: KC8QAA-D's 88 N is also north of the
                    # map, but what it needs is the label "unreadable".
                    if (misread is not None
                            and abs(misread[0] - lat) < 1e-4
                            and abs(misread[1] - lon) < 1e-4):
                        why = "misread"
                    else:
                        why = ("" if _plausible(lat, lon)
                               else "off earth" if not _on_earth(lat, lon)
                               else "placeholder")
                    if not why:
                        r.lat, r.lon = d["lat"], d["lon"]
                    else:
                        voided[cs] = [d["lat"], d["lon"], r.locator, why]
                        r.locator = ""          # derived from the bad fix
                        r.position_unreadable = why == "misread"
                        dropped += 1
                r.symbol       = d["symbol"] or ""
                r.symbol_table = d["symbol_table"] or ""
                r.symbol_overlay = d["symbol_overlay"] or ""
                r.station_type = d["station_type"] or "unknown"
                r.icon         = d["icon"] or STATION_ICON["unknown"]
                r.city         = d["city"] or ""
                r.district     = d["district"] or ""
                r.freq_mhz     = d["freq_mhz"]
                r.tone_hz      = d["tone_hz"]
                r.comment      = d["comment"] or ""
                # cleaned on load: rows stored before the rule are fixed
                # by the next save
                r.ai_org       = clean_ai_org(d["ai_org"])
                r.ai_description = clean_ai_description(d["ai_description"])
                r.ai_analyzed  = bool(d["ai_analyzed"])
                r.ema_interval_s = d["ema_interval_s"]
                r.last_gate    = d["last_gate"] or ""
                r.is_object    = bool(d.get("is_object") or 0)
                try:
                    hc = json.loads(d["hour_counts"] or "[]")
                    if isinstance(hc, list) and len(hc) == 24:
                        r.hour_counts = hc
                except Exception:
                    pass
                r.unsaved = False         # on disk as it stands
                self._stations[cs] = r
                if r.last_seen > self.stored_newest_seen:
                    self.stored_newest_seen = r.last_seen
                n += 1
            # Read by the caller, which does the logging. This module has no
            # print statements and this count is not a reason to start.
            self.load_dropped_positions = dropped
            self.gone_count = self._count_gone(con)
            if n:
                # Loaded records were never marked: the next map refresh
                # builds every row.
                self._slim_order = None
            self._load_recent_hazards(con)
            if voided:
                # Merged, not replaced: rows are rewritten only when their
                # station is saved again, so a later start can drop the same
                # row once more - and an earlier start may have dropped others.
                try:
                    con.execute("CREATE TABLE IF NOT EXISTS meta "
                                "(key TEXT PRIMARY KEY, value TEXT)")
                    got = con.execute("SELECT value FROM meta WHERE "
                                      "key='positions_voided'").fetchone()
                    old = json.loads(got[0]) if got and got[0] else {}
                    old.update(voided)
                    con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",
                                ("positions_voided", json.dumps(old)))
                    con.commit()
                except (sqlite3.Error, ValueError):
                    pass
            return n
        except sqlite3.Error:
            return 0
        finally:
            con.close()

    # ------------------------------------------------------------------
    # Silence history — timeline scrubbing support. Snapshots of the computed
    # cell state are appended periodically so past events can be replayed.

    _HISTORY_RETENTION_S = 14 * 24 * 3600

    def record_silence_history(
        self, path: str, ai_notes: Optional[dict[str, str]] = None,
        episode_starts: Optional[dict[str, float]] = None,
    ) -> int:
        """Append the current silence-cell state as a timestamped snapshot.

        Only cells with at least one silent station are stored; AI assessments
        (cell → note) are stored alongside so the timeline can replay them.
        Rows older than the retention window are pruned. Returns rows written.
        """
        # Only alert cells: the timeline replay paints alert cells only, and
        # worldwide the "any silent station" criterion produced 1000+ rows
        # per 10-minute snapshot (~140k/day) for cells nobody would see.
        cells = [c for c in self.silence_cells() if c["alert"]]
        ai_notes = ai_notes or {}
        episode_starts = episode_starts or {}
        for c in cells:
            # Anchor "since" to the current alert episode's start, not the
            # longest-silent individual station — a cell that recovered and
            # re-alerted should show the new episode, not a stale one.
            start = episode_starts.get(c["cell"])
            if c["alert"] and start:
                c["since"] = int(start)
        now = int(time.time())
        con = _connect(path)
        try:
            con.execute(
                "CREATE TABLE IF NOT EXISTS silence_history ("
                "ts INTEGER, cell TEXT, baseline INTEGER, silent INTEGER,"
                "ratio REAL, alert INTEGER, cause TEXT, silent_calls TEXT,"
                "since INTEGER, ai_note TEXT, PRIMARY KEY (ts, cell))"
            )
            # The primary key indexes (ts, cell) — leading column ts — so
            # anything asking "WHERE cell = ?" cannot use it and scans the
            # whole table. cell_silence_history() does that FOUR times per
            # evidence request (totals, peak, recent, and the per-station pass
            # that JSON-parses every row), which is most of why that endpoint
            # has been measured anywhere from 1.5 s to over 20 s.
            #
            # (cell, ts) rather than (cell) alone: it also serves the ORDER BY
            # ts and the MIN/MAX(ts) in the same queries.
            con.execute("CREATE INDEX IF NOT EXISTS idx_silence_cell_ts "
                        "ON silence_history (cell, ts)")
            # Migrate v2.7.15 tables that predate the ai_note column
            try:
                con.execute(
                    "ALTER TABLE silence_history ADD COLUMN ai_note TEXT")
            except sqlite3.OperationalError:
                pass
            con.executemany(
                "INSERT OR REPLACE INTO silence_history VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(now, c["cell"], c["baseline"], c["silent"], c["ratio"],
                  int(c["alert"]), c["cause"], json.dumps(c["silent_calls"]),
                  c["since"], ai_notes.get(c["cell"], "")) for c in cells])
            con.execute("DELETE FROM silence_history WHERE ts < ?",
                        (now - self._HISTORY_RETENTION_S,))
            # The voided rows keep the history's retention (AUDIT-2026-10-08
            # F8): kept so a void can be undone, not forever.
            try:
                con.execute("DELETE FROM silence_history_void WHERE ts < ?",
                            (now - self._HISTORY_RETENTION_S,))
            except sqlite3.OperationalError:
                pass                        # no void table yet
            con.commit()
            return len(cells)
        finally:
            con.close()

    # ------------------------------------------------------------------
    # Silence clustering — Phase 3 of the silence-map roadmap.

    # A cell that has met the threshold in essentially every snapshot it has
    # is not reporting an event — it is describing itself. Three cells read by
    # outside models were alerting in 198/198, 314/314 and 860/860 stored
    # snapshots, and all three readings called them an artefact of station
    # selection rather than an incident, at 94-99% confidence (F-26).
    #
    # So "alert" is narrowed to mean the silence is NEWS: the threshold is met
    # AND either the cell is not chronic, or it has gone past its own worst.
    # The threshold result itself is still published as threshold_met, and it
    # is still what gets WRITTEN to silence_history — the stored column keeps
    # its original meaning so the 860 snapshots already recorded do not
    # quietly change what they say, and so this can always be recomputed.
    # Chronic was first defined as "alerts in >=90% of runs". Measured on
    # live data that never fired once: the busiest cell reached 0.63, and
    # cells alerting in as little as 2% of runs still had the identical cast
    # of silent stations every time. How OFTEN a cell alerts was never the
    # question — whether it is the SAME THING AGAIN is. See _NOVEL_RECURRENCE.
    # persistence is still published, because it is real and a reader may want
    # it; it just no longer decides anything.
    _PERSIST_TTL_S = 60.0
    _persist_cache: tuple = (0.0, None)

    def _persistence_stats(self, path: str) -> dict[str, tuple]:
        """Per cell: how much of its stored history was already alerting.

        Cached for a minute — persistence moves over hundreds of snapshots, so
        recomputing it on every cell rebuild would scan the history table for
        a number that cannot have changed.
        """
        now = time.time()
        cached_at, stats = self._persist_cache
        if stats is not None and (now - cached_at) < self._PERSIST_TTL_S:
            return stats
        out: dict[str, tuple] = {}
        try:
            con = _connect(path)
            try:
                # record_silence_history stores ONLY cells that met the
                # threshold — worldwide, storing every cell with one silent
                # station produced 1000+ rows per snapshot. So a cell's own
                # rows are all alerting rows, and "alerting rows over its own
                # rows" is 1.0 for every cell by construction. It is not a
                # measurement; the first live run returned exactly 1.00 for
                # all 39 cells, which is what gave it away.
                #
                # The honest denominator is how many snapshot RUNS happened
                # since the cell first appeared. Runs are shared across cells
                # — one pass writes the same ts for all of them — so the
                # distinct timestamps are the run log.
                runs = [int(r[0]) for r in con.execute(
                    "SELECT DISTINCT ts FROM silence_history ORDER BY ts")]
                for cell, n, peak, first_ts in con.execute(
                        "SELECT cell, COUNT(*), MAX(silent), MIN(ts) "
                        "FROM silence_history GROUP BY cell"):
                    first_ts = int(first_ts or 0)
                    since = len(runs) - bisect.bisect_left(runs, first_ts)
                    out[cell] = (max(since, int(n)), int(n),
                                 int(peak or 0), first_ts)
            finally:
                con.close()
        except sqlite3.Error:
            # No history yet, or it cannot be read. Nothing is chronic until
            # shown to be: an alert must never be narrowed away by a failure
            # to read the very evidence that would justify narrowing it.
            out = {}
        self._persist_cache = (now, out)
        return out

    # A station's recurrence: of the times ITS cell alerted, how often was it
    # one of the silent ones. Below this it is unusual for that cell, and its
    # silence is the thing worth telling someone about.
    #
    # Measured before choosing: across 38 live alerting cells, 17 contained no
    # unusual station at all — the same faces every time — while 21 contained
    # at least one below this line. Persistence could not see the difference:
    # cells alerting in 2-7% of runs still had the same cast every time, so
    # "how often does this cell alert" was never the question.
    _NOVEL_RECURRENCE = 0.35
    # Below this many alerts, recurrence means nothing: a cell that has alerted
    # once has every station at 1.0 by arithmetic.
    _RECUR_MIN_ALERTS = 12
    _recur_cache: tuple = (0.0, None)

    def _recurrence_stats(self, path: str,
                          cells: list) -> dict[str, dict[str, float]]:
        """Per cell: {callsign: share of that cell's alerts it was silent in}.

        Only the cells that currently meet the threshold are read — a few
        dozen rather than the whole registry — and the result is cached beside
        the persistence figures, which move on the same timescale.
        """
        now = time.time()
        cached_at, stats = self._recur_cache
        if stats is not None and (now - cached_at) < self._PERSIST_TTL_S:
            return stats
        out: dict[str, dict[str, float]] = {}
        if cells:
            try:
                con = _connect(path)
                try:
                    marks = ",".join("?" * len(cells))
                    counts: dict[str, dict[str, int]] = {}
                    totals: dict[str, int] = {}
                    for cell, calls in con.execute(
                            "SELECT cell, silent_calls FROM silence_history "
                            "WHERE cell IN (%s)" % marks, list(cells)):
                        totals[cell] = totals.get(cell, 0) + 1
                        try:
                            parsed = json.loads(calls or "[]")
                        except Exception:
                            continue
                        per = counts.setdefault(cell, {})
                        for c in parsed:
                            per[c] = per.get(c, 0) + 1
                    for cell, per in counts.items():
                        t = totals.get(cell, 0)
                        if t:
                            out[cell] = {c: n / t for c, n in per.items()}
                finally:
                    con.close()
            except sqlite3.Error:
                # Same rule as persistence: nothing is chronic until shown to
                # be. Failing to read the evidence must never narrow an alert.
                out = {}
        self._recur_cache = (now, out)
        return out

    # How long without an ingested packet before the agent stops judging
    # anyone's silence. An APRS-IS server sends a comment line every ~20 s, so
    # ten minutes of nothing is not a quiet feed, it is a broken one.
    _DEAF_AFTER_S = 600.0

    def deaf_since(self) -> float:
        """0.0 while the feed is live; otherwise the last packet's wall-clock.

        F-35. `silence_cells()` refuses to judge while deaf and returns `[]`,
        which is the same value as "nothing is silent anywhere in the world".
        Anything that reports to a human has to tell those two apart, so the
        refusal is published here as a state instead of being inferred from an
        empty list. On 2026-08-14 it was not: 28 cells were announced cleared,
        two propagation events closed and five stations called back on the air,
        in the same second, because the feed had stopped for twelve minutes.

        F-2026-10-07-02: a process that has heard nothing since it started is
        deaf too, once it has been up that long - the date is then its start.
        Before this it read `last_ingest_ts == 0` as "not deaf", and a host
        that came up without a network opened 776 silence alerts in 5 h 40 min.
        """
        now = time.time()
        if self.last_ingest_ts:
            if now - self.last_ingest_ts > self._DEAF_AFTER_S:
                return self.last_ingest_ts
        elif now - self.started_ts > self._DEAF_AFTER_S:
            return self.started_ts
        return 0.0

    def add_break(self, gap_from: float, listen_from: float) -> None:
        """Record a stretch the agent did not hear, kept in time order.

        F-2026-10-07-05: breaks lived only in memory and were found only by
        comparing the first packet with the newest stored `last_seen` - which
        the agent's own beacon keeps fresh every 15 minutes whether anything is
        heard or not. After eight deaf hours the restart saw no break at all and
        946 cells alerted. Breaks are now checkpointed and restored, and known
        deaf periods are added here at start-up.
        """
        if not (gap_from and listen_from and listen_from > gap_from):
            return
        b = (float(gap_from), float(listen_from))
        if b in self._breaks:
            return
        merged = sorted(list(self._breaks) + [b])
        self._breaks.clear()
        self._breaks.extend(merged)

    def export_breaks(self) -> list:
        return [list(b) for b in self._breaks]

    def _silence_walk(self, r: "StationRecord", threshold: float,
                      now: float) -> tuple[float, float]:
        """(clock, listen_from) for one station (F-2026-10-07-02, -06).

        `clock` is chosen so that the station is silent when now - clock >
        threshold, and clock + threshold is when it became so. `listen_from` is
        the end of the newest break after its last packet that it had not
        already crossed its threshold before, or 0.

        After a break a station is silent once its whole gap exceeds its
        threshold AND it has been listened for one beacon interval (at least
        15 min) since the break - not three. A station alive through the break
        is heard again within an interval; the 3x margin is for jitter while
        we listen throughout. The first version waited 3x after every break:
        eight hours after F-2026-10-07-04 the map was empty, 7,246 of the
        unjudged stations last heard just before it, and the median one would
        have waited until 02:32 rather than 00:18 (F-2026-10-07-06).

        A station that had already become silent before a break began keeps
        that. Every break is walked in order, not only the newest.
        """
        breaks = list(self._breaks)
        if (not self.last_ingest_ts and self.stored_newest_seen
                and now - self.stored_newest_seen > self._DEAF_AFTER_S):
            # Started after a break and not a packet yet: the break is still
            # going on, and nobody has been listened for since it began.
            breaks.append((self.stored_newest_seen, now))
        interval = max(r.ema_interval_s or 0.0, 900.0)
        listen_from = 0.0
        for gap_from, lf in breaks:
            if lf <= r.last_seen:
                continue                    # before its last packet
            since = r.last_seen + threshold
            if listen_from:
                since = max(since, listen_from + interval)
            if since <= gap_from:
                break                       # became silent while we listened
            listen_from = lf
        if not listen_from:
            return r.last_seen, 0.0
        return max(r.last_seen, listen_from + interval - threshold), listen_from

    def _silence_clock(self, r: "StationRecord", threshold: float,
                       now: float) -> float:
        return self._silence_walk(r, threshold, now)[0]

    def silence_cells(
        self,
        min_history: int = 5,
        baseline_window_s: int = 24 * 3600,
        min_silent: int = 3,
        min_ratio: float = 0.5,
        history_path: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Group recently-silent stations into Maidenhead squares (4-char).

        A station is "recently silent" when the gap since its last packet
        exceeds 3× its own smoothed beacon interval (min 15 minutes) while it
        was active inside the baseline window. Cells where enough of the
        normally-active stations fell silent become alert candidates; if all
        silent stations were gated by one igate that is itself silent, the
        cause is reported as an igate failure instead of a regional outage.
        """
        now = time.time()

        # Deaf guard: if WE have heard nothing for 10 minutes, the problem is
        # our own feed (APRS-IS down, reconnecting) — everyone would look
        # silent, and none of it would be true. No judgement while deaf.
        #
        # This still returns [], because there is no honest cell list to give.
        # What changed in F-35 is that callers no longer have to guess what the
        # empty list means: deaf_since() says so outright, and every consumer
        # that speaks to a human checks it first.
        if self.deaf_since():
            return []

        def gate_active(gate: str) -> Optional[bool]:
            g = self._stations.get(gate)
            if g is None or g.packet_count == 0:
                return None                      # gate not tracked
            return (now - g.last_seen) < 1800    # heard in last 30 min

        cells: dict[str, dict[str, Any]] = {}
        awaiting, newest_break = 0, 0.0
        # list() snapshot — also called from executor threads (history
        # snapshots) while the event loop mutates the dict.
        for r in list(self._stations.values()):
            if r.self_beacon:
                continue    # self-generated — never a silence sensor
            if r.is_object:
                continue    # event advisory object — expires by design
            if is_event_broadcast(r):
                continue    # the same thing arriving as a station, not an
                            # object: an NWS warning broadcast has no cadence
                            # to fall silent against (F-2026-08-26-07)
            if r.station_type in self._MOBILE_TYPES:
                continue    # moves under its own power — weak silence sensor
            if not self._matches_feed(r.callsign):
                continue    # feed can't hear it — its silence says nothing
            if r.packet_count < min_history or not r.locator:
                continue
            if r.lat is None or r.lon is None:
                continue
            if (now - r.last_seen) > baseline_window_s:
                continue                          # long dead — not baseline
            if r.ema_interval_s is None:
                continue                          # no cadence baseline yet
            cell = r.locator[:4].upper()
            if self.silence_grids and cell[:2] not in self.silence_grids:
                continue        # outside the region this station monitors
            c = cells.setdefault(cell, {
                "cell": cell, "baseline": 0, "silent": 0,
                "silent_calls": [], "gate_of": {}, "first_silent": None,
                "suspect_position": 0, "pos": {}, "owners": set(),
                "last_stop": 0.0,
            })
            c["baseline"] += 1
            # The ratio's denominator in operators. A set add and a string
            # split per station — unlike the co-location grouping two blocks
            # down, which is why that one is confined to the silent set and
            # this one is not.
            c["owners"].add(_call_owner(r.callsign))
            threshold = max(3.0 * r.ema_interval_s, 900.0)
            clock, listen_from = self._silence_walk(r, threshold, now)
            gap = now - clock
            if gap <= threshold and listen_from                     and now - r.last_seen > threshold:
                # Unheard across a break, not yet listened for an interval
                # since: neither silent nor heard (F-2026-10-07-06).
                awaiting += 1
                newest_break = max(newest_break, listen_from)
            if gap > threshold:
                c["silent"] += 1
                c["silent_calls"].append(r.callsign)
                # Counted only over the SILENT set: this exists to qualify the
                # witnesses an alert is built on, not to survey the cell.
                if suspect_position(r):
                    c["suspect_position"] += 1
                # Kept only for the co-location count below, and dropped before
                # the entry is built — the silent set is a handful of stations,
                # so this costs nothing; doing the same for the baseline would
                # mean grouping the whole cell, which the walk cannot afford.
                c["pos"][r.callsign] = (r.lat, r.lon)
                if r.last_gate:
                    c["gate_of"][r.callsign] = r.last_gate
                # When this station crossed its silence threshold
                went = clock + threshold
                if c["first_silent"] is None or went < c["first_silent"]:
                    c["first_silent"] = went
                # The newest last packet among the silent: an event after it
                # cannot have silenced any of them (F-2026-10-10-01).
                c["last_stop"] = max(c["last_stop"], r.last_seen)

        # Published for the map, which must not read an empty list after a
        # break as "nothing is silent" (F-2026-10-07-06, as F-35 for deafness).
        self.silence_awaiting = (awaiting, newest_break)

        # Only consulted when a history path is supplied. record_silence_history
        # deliberately does not supply one: what it stores must stay the raw
        # threshold result.
        persist = self._persistence_stats(history_path) if history_path else {}
        # First pass settles the threshold and the cause, both purely from
        # memory. Only then is the history read, and only for the handful of
        # cells that qualified — a few dozen instead of a few thousand.
        staged = []
        for c in cells.values():
            # F-2026-08-26-08. Both ends of the ratio count OPERATORS, not
            # callsigns. Three SSIDs of one base callsign are three radios in
            # one shack on one power strip; counting them as three observations
            # of a regional event counts the same observation three times, and
            # `few_sites` has qualified the alert on operators since v3.2.25
            # while this line still divided callsigns by callsigns. Two units
            # in one cell: a reader was told "80% of this square fell silent"
            # about two operators, one of whom is still transmitting.
            #
            # Measured over 20,423 stored cell-snapshots: 44.3% hold more
            # callsigns than operators, and on those the silent count falls
            # 5.96 -> 4.24 on average.
            n_sites = owner_sites(c["silent_calls"])
            n_owners = len(c["owners"])
            ratio = n_sites / n_owners if n_owners else 0.0
            # The callsign figure every stored snapshot until now was written
            # with. Published beside the new one rather than replaced, because
            # fourteen days of history mean what they were computed with.
            ratio_callsigns = (c["silent"] / c["baseline"]
                               if c["baseline"] else 0.0)
            # `threshold_met` keeps its callsign count deliberately: it is the
            # RAW result, kept so the narrower definition hides nothing, and
            # `few_sites` is where the operator count does its qualifying.
            threshold_met = c["silent"] >= min_silent and ratio >= min_ratio
            cause = "outage"
            shared_gate = ""
            if threshold_met:
                # Before anything else: was there a local witness at all? If
                # every silent station either gated itself or dialled the
                # APRS-IS backbone directly, no igate ever heard any of them
                # over the air, and `outage` — a claim about a region's power
                # and radio infrastructure — has nothing under it. On the live
                # feed this was 27 cells out of 35, every one of them reading
                # `outage`, and every gate behind them a T2 server.
                _g, _s, _b = gate_independence(c["gate_of"], c["silent_calls"])
                if _g == 0 and _b:
                    cause = "backbone"
                # Gates used by the silent stations — excluding silent
                # stations that are themselves someone's gate (an igate that
                # died takes its own beacon down with it).
                raw_gates = set(c["gate_of"].values())
                eff_gates = {g for call, g in c["gate_of"].items()
                             if call not in raw_gates}
                if cause != "backbone" and len(eff_gates) == 1:
                    only_gate = next(iter(eff_gates))
                    shared_gate = only_gate
                    state = gate_active(only_gate)
                    if state is False:
                        cause = "igate"
                    elif state is None:
                        # The gate is not in the registry, so we cannot show
                        # that it went quiet — and "cannot show" used to fall
                        # through to "outage", the more alarming branch. Most
                        # igates never beacon their own position, so that is
                        # the common case, not an edge one: a whole cell was
                        # reported as a regional power failure when every
                        # silent station in it arrived through one gate we
                        # simply cannot see. Sharing a single gate is itself
                        # strong evidence of a shared path failing.
                        cause = "shared_gate"
            staged.append((c, ratio, ratio_callsigns, n_sites,
                           threshold_met, cause, shared_gate))

        recur = (self._recurrence_stats(
                     history_path,
                     [s[0]["cell"] for s in staged if s[2]])
                 if history_path else {})

        out = []
        for (c, ratio, ratio_callsigns, n_sites,
             threshold_met, cause, shared_gate) in staged:
            n, n_alert, peak, first_ts = persist.get(c["cell"], (0, 0, 0, 0))
            calls = sorted(c["silent_calls"])[:20]
            cell_recur = recur.get(c["cell"], {})
            shares = {call: round(cell_recur.get(call, 0.0), 3)
                      for call in calls}
            # The stations that are unusual HERE. One of these is the whole
            # reason to tell somebody: "X is silent, and X is normally not."
            novel = sorted(k for k, v in shares.items()
                           if v < self._NOVEL_RECURRENCE)
            # Chronic: this cell has alerted often enough for its cast to be
            # known, and not one of the stations currently silent is a
            # surprise. The mean would be the wrong test — a cell can average
            # 0.66 and still contain a station at 0.06, which is exactly the
            # case worth surfacing, so the decision rests on the minimum.
            chronic = bool(threshold_met
                           and n_alert >= self._RECUR_MIN_ALERTS
                           and cell_recur and not novel)
            # F-25. How many separate parties the silent set actually
            # represents, and how much of the path is genuinely independent.
            n_near = colocated_sites(c["silent_calls"], c["pos"])
            n_gates, n_selfed, n_backbone = gate_independence(
                c["gate_of"], c["silent_calls"])
            # Nothing local ever observed these stations: every one of them
            # either gated itself or dialled the APRS-IS backbone directly. A
            # cell like that can say "these internet clients stopped
            # reporting"; it cannot say anything about a region.
            no_local_path = bool(threshold_met and n_gates == 0
                                 and (n_backbone or n_selfed))
            # A cell whose silent stations belong to fewer than min_silent
            # operators cannot be evidence of a regional event, however many
            # callsigns it holds — one shack losing power produces exactly this
            # and it is not news about a region. Demoted the same way a chronic
            # cell is: still measured, still drawn, no longer announced.
            #
            # No "past its own peak" escape hatch here, unlike chronic. A cell
            # that has never had more than one owner in it does not become a
            # regional outage by having a worse day.
            few_sites = bool(threshold_met and n_sites < min_silent)
            # Past its own worst is still news, even for a chronic cell —
            # that is the case plain suppression would have hidden.
            #
            # no_local_path has no such exemption, for the same reason
            # few_sites has none: a cell that never had a local witness does
            # not acquire one by having a worse day.
            alert = (threshold_met and not few_sites and not no_local_path
                     and (not chronic or c["silent"] > peak))
            b = _cell_bounds(c["cell"])
            entry = {
                "cell": c["cell"],
                "baseline": c["baseline"],
                "silent": c["silent"],
                # Operators silent / operators in the cell (F-2026-08-26-08).
                "ratio": round(ratio, 2),
                # The denominator, named. A ratio published without what it
                # divided by is how F-2026-08-16-01b happened on the
                # propagation side; there is no reason to repeat it here.
                "baseline_sites": len(c["owners"]),
                # What every stored snapshot before v3.2.94 was written with,
                # kept so fourteen days of history stay readable against the
                # number they were computed from.
                "ratio_callsigns": round(ratio_callsigns, 2),
                "alert": alert,
                # What alert used to mean, kept so nothing is hidden by the
                # narrower definition and a reader can see both.
                "threshold_met": threshold_met,
                "cause": cause if threshold_met else "",
                # Which gate each silent station last arrived through. This is
                # the fact that settles most cells, and it used to be visible
                # only to the classifier — readers had to infer it from
                # timing, or invent something else.
                "gate_of": dict(c["gate_of"]),
                "shared_gate": shared_gate if threshold_met else "",
                "silent_calls": calls,
                # How many of the silent stations are somewhere their own
                # beacon cannot be trusted about (F-33). A cell where this
                # equals `silent` is not describing the region it is drawn on.
                "suspect_position": c["suspect_position"],
                # F-25. `sites` is the count that qualifies the alert: distinct
                # operators, which is not a judgement call. `sites_colocated`
                # additionally merges stations within site_radius_m of each
                # other and is REPORTED ONLY — position cannot distinguish one
                # club site from two neighbours, so it informs a reader and
                # decides nothing.
                "sites": n_sites,
                "sites_colocated": n_near,
                # Gates that are somebody else's, and stations that reach
                # APRS-IS through their own uplink and so were never
                # independently observed at all.
                # Gates that are somebody else's igate. Backbone servers and a
                # station's own uplink are counted separately below, because
                # neither one observed anything independently.
                "independent_gates": n_gates,
                "self_gated": n_selfed,
                "backbone_gated": n_backbone,
                "few_sites": few_sites,
                "no_local_path": no_local_path,
                "since": int(c["first_silent"]) if c["first_silent"] else None,
                # The last silent station's last packet. `since` is when the
                # FIRST one crossed its threshold; a quake between the two can
                # still be the cause of every later stop (F-2026-10-10-01).
                "last_stop": int(c["last_stop"]) if c["last_stop"] else None,
                "bounds": b,
            }
            if history_path:
                # Published whether or not the cell is chronic, so a reader can
                # check the verdict instead of taking it.
                entry["chronic"] = chronic
                entry["snapshots"] = n
                entry["alerting_snapshots"] = n_alert
                entry["persistence"] = round(n_alert / n, 3) if n else None
                entry["peak_silent"] = peak
                # Per silent station: the share of this cell's own alerts it
                # was one of the missing in. This, not persistence, is what
                # separates "the usual suspects" from "something new".
                #
                # Published ONLY for cells that met the threshold, because
                # only those were queried. For the rest these would be zeros
                # from a lookup never performed — and a zero here reads as
                # "this station is never normally missing", which is the
                # strongest claim the field can make. Omitting beats
                # answering from an empty dict.
                if threshold_met:
                    entry["recurrence"] = shares
                    entry["novel_stations"] = novel
                    entry["novel_threshold"] = self._NOVEL_RECURRENCE
            out.append(entry)
        # threshold_met keeps its place in the ordering so a chronic cell still
        # outranks quiet noise — it is demoted, not buried.
        out.sort(key=lambda x: (-int(x["alert"]), -int(x["threshold_met"]),
                                -x["ratio"]))
        return out

    # ── Quake-anchored watch (NEXT 18, F-2026-10-10-02) ──────────────────────
    # The cell rule asks whether most of one square fell silent. The Panama
    # M7.7 silenced 10 of 85 fixed stations within 300 km in the hour after
    # it, spread over four squares, and no square met the rule. This asks the
    # other question: around one large quake, how many stations that were on
    # the air went quiet, against the rest of the world at the same moment.
    # Replayed on the raw feed: Panama p = 3e-6; 1 of 300 random places and
    # times under 1e-4.
    QUAKE_WATCH_S = 3 * 3600      # stations are counted for this long after it
    QUAKE_FAR_KM = 1000.0         # the comparison: every station farther away
    QUAKE_UNUSUAL_P = 1e-4
    QUAKE_UNUSUAL_MIN = 5

    def quake_watch_scan(self, watches: list, now: float) -> None:
        """Advance quake watches by one scan, in place.

        A watch is a dict with id, lat, lon, ts (the quake) and radius_km. Each
        scan inside QUAKE_WATCH_S of the quake adds the stations quiet at that
        moment to its cumulative set, near and far, and rewrites
        `w["result"]`. A station counts when it was on the air at the quake -
        known before it, and heard within its own threshold before it - and
        quiet means what it means for the cell rule: past its threshold, with
        time the agent did not listen left out (_silence_walk). Cumulative,
        because the Panama stations came back within one to two hours; a
        snapshot three hours on found 3 of the 10.

        A scan while the agent cannot hear judges nothing and marks the watch
        interrupted; an interrupted watch is not called unusual.
        """
        live = [w for w in watches
                if w["ts"] <= now <= w["ts"] + self.QUAKE_WATCH_S + 600]
        if not live:
            return
        if self.deaf_since():
            for w in live:
                w["interrupted"] = True
            return
        for w in live:
            w.setdefault("quiet", set())
            w.setdefault("far_quiet", set())
            w["_n"] = w["_far_n"] = 0
            w["_quiet_now"] = set()
            # A cheap latitude test before the haversine: the far set is
            # most of the world, the near set a few hundred stations.
            w["_dlat"] = w["radius_km"] / 111.0
        for r in list(self._stations.values()):
            if (r.self_beacon or r.is_object or is_event_broadcast(r)
                    or r.station_type in self._MOBILE_TYPES
                    or r.packet_count < 5 or r.lat is None or r.lon is None
                    or r.ema_interval_s is None or not r.first_seen
                    or not self._matches_feed(r.callsign)):
                continue
            threshold = max(3.0 * r.ema_interval_s, 900.0)
            quiet = None
            for w in live:
                if r.first_seen >= w["ts"] or r.last_seen < w["ts"] - threshold:
                    continue                # not on the air when it struck
                if abs(r.lat - w["lat"]) <= w["_dlat"]:
                    d = self._haversine_km(w["lat"], w["lon"], r.lat, r.lon)
                    near = d <= w["radius_km"]
                    far = d > self.QUAKE_FAR_KM
                else:
                    near = False
                    far = (abs(r.lat - w["lat"]) * 111.0 > self.QUAKE_FAR_KM
                           or self._haversine_km(w["lat"], w["lon"], r.lat,
                                                 r.lon) > self.QUAKE_FAR_KM)
                if not (near or far):
                    continue
                if quiet is None:
                    clock, _ = self._silence_walk(r, threshold, now)
                    quiet = now - clock > threshold
                if near:
                    w["_n"] += 1
                    if quiet:
                        w["quiet"].add(r.callsign)
                        w["_quiet_now"].add(r.callsign)
                else:
                    w["_far_n"] += 1
                    if quiet:
                        w["far_quiet"].add(r.callsign)
        for w in live:
            n, k = w["_n"], len(w["quiet"])
            fn, fk = w["_far_n"], len(w["far_quiet"])
            p0 = fk / fn if fn else 0.0
            pv = binom_tail(k, n, p0) if n else 1.0
            w["result"] = {
                "n": n, "k": k,
                # The same share as the rest of the world, in stations here.
                "expected": round(n * p0, 1),
                "p": pv,
                "unusual": bool(k >= self.QUAKE_UNUSUAL_MIN
                                and pv < self.QUAKE_UNUSUAL_P
                                and not w.get("interrupted")),
                "back": len(w["quiet"] - w["_quiet_now"]),
                "quiet_calls": sorted(w["quiet"])[:20],
                "measured_until": int(now),
                "done": now - w["ts"] >= self.QUAKE_WATCH_S,
            }

    def onset_facts(self, callsigns) -> dict[str, Any]:
        """When a cell's silent stations stopped, as facts rather than a verdict.

        Measured from each station's last packet. silence_state()'s `since`
        adds the station's own threshold (3x its interval), which makes a
        10-minute and a 30-minute beacon that stopped together look an hour
        apart. `opening` counts the stations that stopped within one beacon
        interval of the first - the first station's own interval, at least
        15 min. The longest in the cell was used at first, and one station
        beaconing every 4-6 h stretched the window to hours.

        A wide spread does not mean independent causes (F-2026-10-05-03,
        corrected): after a mains failure, stations on UPS, battery or solar
        stop later than the unprotected ones, minutes to hours apart.
        """
        seen = []
        for call in callsigns:
            r = self._stations.get(call)
            if r is not None and r.last_seen:
                seen.append((r.last_seen, r.ema_interval_s or 0.0))
        if not seen:
            return {"n": 0, "spread_s": 0, "opening": 0, "window_s": 0}
        seen.sort()
        first = seen[0][0]
        window = max(900.0, seen[0][1])
        return {"n": len(seen),
                "spread_s": int(seen[-1][0] - first),
                "opening": sum(1 for t, _ in seen if t - first <= window),
                "window_s": int(window)}

    def silence_state(self, callsigns) -> dict[str, dict[str, Any]]:
        """Current silence detail for a named set of stations.

        silence_cells() already works out every station's silence threshold
        and the moment it crossed it, then discards all of it when the
        per-station data is aggregated into a cell — so the one question an
        operator actually has during an incident ("which of these never came
        back, and since when?") could not be answered from anywhere in the
        app. This exposes it on demand for specific callsigns, rather than
        widening the /api/silence payload with per-station detail for every
        cell in a worldwide feed.
        """
        now = time.time()
        deaf = bool(self.deaf_since())
        out: dict[str, dict[str, Any]] = {}
        for call in callsigns:
            r = self._stations.get(call)
            if r is None:
                continue
            threshold = (max(3.0 * r.ema_interval_s, 900.0)
                         if r.ema_interval_s else 900.0)
            clock, listen_from = self._silence_walk(r, threshold, now)
            silent = not deaf and (now - clock) > threshold
            out[call] = {
                "call": call,
                "silent": silent,
                # F-2026-10-07-02. Not silent, and not heard either: we are
                # deaf, or have not listened for its threshold since a break.
                # The missing list reads "not silent" as heard again, and with
                # the clock above that would call every station on it back on
                # the air the moment the feed returned - F-35's false
                # retractions again, from the other side.
                "unknown": not silent and (deaf or (
                    bool(listen_from) and now - r.last_seen > threshold)),
                # When it crossed its own threshold, not when it was last
                # heard: that is the point it became noteworthy.
                "since": int(clock + threshold),
                "last_seen": int(r.last_seen),
                "type": r.station_type,
                "lat": r.lat,
                "lon": r.lon,
                "locator": r.locator,
            }
        return out
