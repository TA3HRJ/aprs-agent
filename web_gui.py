"""
APRS-Agent Web GUI
==================
Web-based interface for APRS-Agent. Runs on any OS with a browser.

  python web_gui.py                        Start with defaults
  python web_gui.py -c /path/to/config     Use a specific config
  python web_gui.py --host 0.0.0.0 -p 8080 Listen on all interfaces

On Windows: automatically opens browser to http://localhost:PORT
On Linux  : access via http://SERVER_IP:PORT

Developed by TA3HX, TA3PKS & TA3EKM
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import html
import json
import math
import os
import queue
import re
import sys
import threading
import time
import traceback
import webbrowser
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any, Optional, Set

from aiohttp import WSCloseCode, web

import config as cfg_module
import aprs_connection
import live_apply
import extension_server as ext_server_module
from extensions import ExtensionRegistry
import station_db as station_db_module
from packet_parser import parse_message, looks_like_callsign
from station_db import StationDB


def _resolve_path(name: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / name
        if p.exists():
            return p
    p = Path(__file__).parent / name
    if p.exists():
        return p
    return Path(name)


_STATIC_DIR = _resolve_path("static")
_DEFAULT_CFG = Path(__file__).parent / "aprsconfig.toml"

# Cache headers: app shell revalidates via ETag, immutable assets cache for a day
_NO_CACHE = {"Cache-Control": "no-cache"}
_DAY_CACHE = {"Cache-Control": "public, max-age=86400"}
# Brand assets revalidate instead of sitting in the cache for a day.
# Replacing the logo changed the bytes and the ETag, and browsers that
# already held it kept showing the old mark because max-age told them not
# to ask. A conditional GET on a 17 KB file is cheap; being wrong for a
# day is not.
_REVALIDATE = {"Cache-Control": "public, no-cache"}
# Leaflet is served from here, not from unpkg.com (2026-10-15): one outside
# host fewer that every visitor's address reaches, and no second DNS lookup
# and TLS handshake on a first visit (unpkg cost 0.25-0.4 s of that, measured
# from Turkey). The name carries the version, so a year's cache is safe. The
# files match Leaflet's published SRI hashes.
_IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
_LEAFLET = {"leaflet-1.9.4.js": "application/javascript",
            "leaflet-1.9.4.css": "text/css"}

# In-memory gzip cache for index.html, keyed by file mtime/size so edits
# during development are picked up automatically.
_GZ_CACHE: dict = {}


def _gzipped_asset(name: str) -> tuple[bytes, bytes]:
    """(raw, gzipped) bytes of a file in static/, compressed once per mtime."""
    path = _STATIC_DIR / name
    st = path.stat()
    key = (st.st_mtime_ns, st.st_size)
    cached = _GZ_CACHE.get("asset:" + name)
    if not cached or cached[0] != key:
        raw = path.read_bytes()
        cached = (key, raw, gzip.compress(raw, 9))
        _GZ_CACHE["asset:" + name] = cached
    return cached[1], cached[2]


def _public_base(request: "web.Request", cfg: dict) -> str:
    """The public page's own address, ending in '/'. The configured one when
    it is an http(s) URL, otherwise the scheme and host this request used."""
    base = str(cfg.get("public_base_url", "") or "").strip()
    if not re.match(r"^https?://[^\s/]+", base):
        proto = request.headers.get("X-Forwarded-Proto", request.scheme)
        base = f"{proto}://{request.host}/"
    return base if base.endswith("/") else base + "/"


# What the public page is, in its <title> and description: it was
# "APRS-Agent", the admin panel's name, so a search result said nothing about
# a map (2026-11-29). The admin panel keeps its own title.
PUBLIC_DESC = ("A live, read-only map of the APRS-IS feed: stations and their "
               "last positions, regional silence that may mean a power or "
               "network outage, and RF propagation openings between stations "
               "and igates.")


def _gzipped_index(public: bool = False,
                   canonical: str = "",
                   title: str = "") -> tuple[bytes, bytes, str]:
    """Return (raw_html, gzipped_html, etag).

    Injects the running version as window.BUILD, which is how an already-open
    page notices it is running an old build: a tab never re-requests the shell
    on its own, so without this it keeps executing whatever JavaScript it
    loaded, however many times the server is redeployed. The public variant
    additionally gets window.PUBLIC so the page renders in read-only mode.
    """
    path = _STATIC_DIR / "index.html"
    st = path.stat()
    # The version belongs in the key and the ETag as well: a release that
    # bumps VERSION without touching index.html would otherwise keep serving
    # a page that reports the previous build, and the page would either never
    # notice the update or never stop noticing it.
    key = (st.st_mtime_ns, st.st_size, cfg_module.VERSION, canonical, title)
    ck = "index-pub" if public else "index"
    cached = _GZ_CACHE.get(ck)
    if not cached or cached[0] != key:
        raw = path.read_bytes()
        inject = b'<script>window.BUILD="' + cfg_module.VERSION.encode() + b'"'
        if public:
            inject += b";window.PUBLIC=true"
        inject += b"</script>"
        if public:
            name = html.escape(title or "APRS-Agent")
            raw = raw.replace(
                b"<title>APRS-Agent</title>",
                ("<title>Live APRS map – outage alerts and propagation "
                 "openings · %s</title>" % name).encode(), 1)
            inject += ('<meta name="description" content="%s">'
                       '<meta property="og:title" content="Live APRS map · %s">'
                       '<meta property="og:description" content="%s">'
                       % (html.escape(PUBLIC_DESC), name,
                          html.escape(PUBLIC_DESC))).encode()
        if canonical:
            # One page under several names (map.aprsagent.com, the duckdns
            # name, query strings) is one page to a search engine.
            inject += (b'<link rel="canonical" href="'
                       + canonical.replace('"', "%22").encode() + b'">')
        raw = raw.replace(b"</head>", inject + b"</head>", 1)
        body = gzip.compress(raw, 9)
        suffix = "-p" if public else ""
        if canonical or title:
            key_s = canonical + "|" + title
            suffix += "-" + hashlib.sha1(key_s.encode()).hexdigest()[:8]
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}-{cfg_module.VERSION}{suffix}"'
        cached = (key, raw, body, etag)
        _GZ_CACHE[ck] = cached
    return cached[1], cached[2], cached[3]


class _QueueWriter:
    """Bounded stderr redirect: drops the oldest lines when the browser
    cannot keep up, so memory stays flat on long unattended runs.

    Message lines also go to `msg_lines`, which the message history reads
    instead of the display queue. The display may lose lines; the record may
    not. On 2026-12-09 1,114 packets arrived in one burst after a 13 s stall,
    the queue (2,000 writes, two per printed line) dropped the oldest, and a
    question to the gateway never reached the history (F-2026-12-11-03).
    """

    def __init__(self, q: queue.Queue, msg_lines: "Optional[deque]" = None):
        self._q = q
        self._msg_lines = msg_lines

    def write(self, text: str) -> None:
        if not text:
            return
        # A message is "::" after the header; a sent line starts "--> ".
        # Telemetry definitions match too and are sorted out by
        # _track_messages, as they always were.
        if self._msg_lines is not None and ("::" in text or "--> " in text):
            self._msg_lines.append(text if text.endswith("\n") else text + "\n")
        try:
            self._q.put_nowait(text)
        except queue.Full:
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(text)
            except queue.Full:
                pass

    def flush(self) -> None:
        pass


# Source callsign of packets echoed by the logger extension, e.g.
# "[logger] TA3ABC-9>APRS,TCPIP*,qAC,...:payload"
_SRC_CALL_RE = re.compile(r"^\[logger\] ([A-Z0-9]{3,9}(?:-[A-Z0-9]{1,2})?)>", re.M)
# Full raw APRS line extracted from logger output
_SRC_LINE_RE = re.compile(r"^\[logger\] (.+)$", re.M)
# The same marker, for tests that ask "is this line a packet" one line at a time.
_PKT_MARK = "[logger] "
# The agent's own Fixed Beacon (outbound — never echoed back by APRS-IS).
# Ingested locally so the station shows on the map; flagged so it is excluded
# from silence detection.
_OWN_BEACON_RE = re.compile(r"^\[fixed_beacon\] beacon sent: (.+)$", re.M)
# Outbound packets, printed by the APRS-IS send loop for every extension.
# APRS-IS never echoes our own traffic, so this is the only way to see the
# messages we send (AI replies, Telegram/WhatsApp/email bridges).
_TX_LINE_RE = re.compile(r"^--> (.+)$", re.M)

# Messages panel: rolling in-memory buffer (~400 × ~500 B ≈ 200 KB)
_MSG_BUFFER = 400
_MSG_DEDUP_S = 30      # same message re-gated by another igate

# Log-line classification for the RX/TX/error stat counters. These mirror the
# browser's cls() classifier so the server-authoritative counts match what the
# live log colouring shows — but, unlike the old client-side tally, they survive
# a page refresh because they live on the server alongside the packet counter.
_AIRESP_MARK = "[ai-gateway] AI response"
_AIERR_RE = re.compile(r"\[ai-gateway\].*error|failed", re.I)
_ERR_RE = re.compile(r"error|fail|fatal", re.I)

_MAX_STATIONS = 200     # last-heard chip table (most recent N callsigns)
_STATS_INTERVAL = 2.0   # seconds between stats pushes to browsers
# An alert episode opens only once the cell has met the rule on every scan for
# this long, and survives a dip below it for up to _SILENCE_HOLD_S. Replayed
# over two weeks (F-2026-10-05-05) the pair cut alert onsets 38 %, 127 -> 79
# a day: one-scan blips never announced, and a cell flickering across the
# threshold (KM59, five onsets on 2026-10-03) announced once. The price is
# about ten minutes on a real event, and a new event in the same cell within
# the hour riding on the open episode.
_SILENCE_CONFIRM_S = 600
_SILENCE_HOLD_S = 3600
_AI_NOTE_COOLDOWN_S = 3 * 3600   # reuse a silence/prop AI note this long

# ── Earthquake correlation (USGS, free, no API key, refreshed every minute)
# A regional silence cluster and a nearby earthquake look identical to the
# detector — both are "many stations stopped at once". Pulling the quake in
# turns the AI's verdict from "shared infrastructure or power issue" into
# something an operator can act on, and costs one cached HTTP GET.
_QUAKE_URL = ("https://earthquake.usgs.gov/earthquakes/feed/v1.0/"
              "summary/4.5_day.geojson")
_QUAKE_TTL = 600.0          # scans run every 5 min; don't hammer USGS
_QUAKE_RADIUS_KM = 500.0    # generous: report it, let the AI weigh it
_QUAKE_WINDOW_S = 24 * 3600
_quake_cache: "tuple[float, list]" = (0.0, [])


_slim_lock: "asyncio.Lock | None" = None


def _get_slim_lock() -> "asyncio.Lock":
    """Created lazily so it binds to the running loop, and shared by the
    admin and public apps (same process, same loop)."""
    global _slim_lock
    if _slim_lock is None:
        _slim_lock = asyncio.Lock()
    return _slim_lock


_slim_refresh: "asyncio.Task | None" = None


async def _slim_rebuild(db: "StationDB") -> None:
    async with _get_slim_lock():
        await asyncio.get_event_loop().run_in_executor(None, db._slim_all)
    _slim_report(db)


_slim_said: dict = {}


def _slim_report(db: "StationDB") -> None:
    """Journal what the map rows' safety net found (F-2026-12-03-06): every
    audit in one line; an error or a re-sort the first time, then at 10,
    100, 1000... so a fault that repeats every refresh stays loud without
    flooding."""
    a = db.slim_audit_last
    if a is not None and _slim_said.get("audit") != a[0]:
        _slim_said["audit"] = a[0]
        print(f"[stations] audit: {a[1]} differences in {a[2]} rows"
              + (f", rebuilt in full: {', '.join(a[3])}" if a[1] else ""),
              file=sys.__stderr__)
    for key, n, what in (
            ("errors", db.slim_errors,
             f"incremental refresh failed, rebuilt in full: "
             f"{db.slim_last_error}"),
            ("resorts", db.slim_resorts,
             f"rows out of order, rebuilt in full: {db.slim_last_resort}")):
        if n and n != _slim_said.get(key) and (
                n == 1 or str(n).strip("0") == "1"):
            _slim_said[key] = n
            print(f"[stations] {what} ({n} so far)", file=sys.__stderr__)


async def _slim_ready(db: "StationDB") -> None:
    """Make sure the map's station rows exist, without making anyone wait
    for a fresh copy of them.

    Only the very first request waits. After that, stale rows start one
    rebuild in the background and the request is answered from the rows
    already there, a few seconds old. Waiting for the rebuild instead held
    every map request for 7-18 s about once a minute on a 459k-station
    registry (F-2026-12-03-02)."""
    global _slim_refresh
    if db._slim_cache is None:
        await _slim_rebuild(db)
        return
    if db.slim_stale() and (_slim_refresh is None or _slim_refresh.done()):
        _slim_refresh = asyncio.create_task(_slim_rebuild(db))
        _slim_refresh.add_done_callback(_slim_refresh_done)


_SLIM_KEEP_S = 15.0


async def _slim_keep_fresh(db: "StationDB") -> None:
    """Refresh the map's rows whether or not anyone looks at the map.

    Requests are answered from the rows there are. With refreshes started
    only by requests, the first visitor after a quiet day got a 27-hour-old
    map (F-2026-12-04-01). The first turn also builds the rows at startup, so
    the first request does not wait for that (F-2026-12-03-08)."""
    while True:
        await _slim_ready(db)
        await asyncio.sleep(_SLIM_KEEP_S)


def _slim_refresh_done(task: "asyncio.Task") -> None:
    if not task.cancelled() and task.exception() is not None:
        print(f"[stations] background rebuild failed: {task.exception()!r}",
              file=sys.__stderr__)


# One lock per event loop, because this module runs two: the aiohttp app's and
# the agent thread's. An asyncio.Lock binds to the first loop that uses it and
# raises RuntimeError for a caller on any other. Measured live 2026-09-07:
# twelve `[silence] scan failed ... is bound to a different event loop` in nine
# hours, each one a silence scan that did not happen. `cells_warm_task` runs at
# app startup and bound it to the web loop, so it was always the agent's watch
# that lost.
#
# This is also, almost certainly, what killed the watch outright on 2026-08-29
# — F-2026-08-31-01 could not name the exception because the task was gone by
# the time anyone looked. The guard added in v3.2.99 is what turned it into a
# logged line instead of a silent death, and that line is what named it.
#
# Two loops can now rebuild concurrently, costing one extra 0.3-0.9 s scan in a
# thread, with the cache correct either way. Against a scan that does not
# happen at all, that is not a close call.
_cells_locks: "dict[object, asyncio.Lock]" = {}


def _get_cells_lock() -> "asyncio.Lock":
    loop = asyncio.get_running_loop()
    lk = _cells_locks.get(loop)
    if lk is None:
        # A stopped agent leaves its loop behind; drop those rather than hold
        # a reference to every loop the process ever ran.
        for dead in [l for l in _cells_locks if l.is_closed()]:
            del _cells_locks[dead]
        lk = _cells_locks[loop] = asyncio.Lock()
    return lk
# (built_at, build_seconds, cells) — built_at 0.0 means "never built", which is
# the only thing that makes a caller wait. An empty result is a result.
_cells_cache: "tuple[float, float, list]" = (0.0, 0.0, [])
# Floor for the adaptive window. It used to be 2.0 s, which quietly undid the
# adaptation it sat in front of: the window is computed from the LAST build, so
# a fast build granted 2.0 s and the next build — measured at up to 2.4 s on
# 145k stations — had already outlived the window it was given. The walk ran
# essentially without pause (F-36: ~1 request in 5 rebuilt, cached answers
# 0.07-0.30 s against rebuilds of 0.6-2.4 s). The map polls every few seconds
# and does not need cells fresher than this.
_CELLS_MIN_TTL_S = 10.0


# Periods the agent did not hear the feed, and how long what it recorded about
# silence afterwards is void. (gap_from, listen_from, void_until, reason),
# epoch seconds. Each is loaded as a break in the feed at start-up, and the
# record from gap_from to void_until is taken out of the record.
#   F-2026-10-07-02: the host came up without a network, 03:31-09:13 CEST;
#     until 09:45 stations were judged against packets from before it.
#   F-2026-10-07-04/05: v3.2.158's ingest fault ended the log task 11:02:12;
#     v3.2.160 heard again at 23:12:28 but knew no break, and judged everyone
#     against packets from before 11:02 until the next release.
_DEAF_PERIODS = [
    (1791336660, 1791357225, 1791359100, "F-2026-10-07-02"),
    (1791363732, 1791407548, 1791409800, "F-2026-10-07-05"),
]


def _heard_again(st) -> bool:
    """Whether a station on the missing list has left it (F-2026-10-07-02).

    Gone from the registry, or neither silent nor unknown. Unknown - while we
    are deaf, or before a station has been listened for since a break in the
    feed - keeps it on the list: nobody has heard it.
    """
    return st is None or not (st["silent"] or st.get("unknown"))


async def silence_cells_cached(db, history_path: str = "") -> list:
    """silence_cells() off the event loop, shared by every caller.

    The history path is what turns on the narrower definition of `alert`: with
    it the cells carry `chronic` and `persistence` and a cell that has been in
    this state through its whole recorded history stops being called news.
    Without it the raw threshold result comes back, which is what
    record_silence_history() wants to store.

    It walks the whole station registry: measured at 0.3-0.9 s against 165k
    stations. Run inline it stops everything else for that long, and the map
    polls it on a timer — which is how the API came to answer some requests in
    six seconds and hang others past forty. Exactly the shape of the v3.1.2
    livelock, which fixed /api/stations and left this one behind; v3.2.0 then
    copied the synchronous call into the evidence endpoint.

    The window scales with the measured build, as it does for the station
    cache: a rebuild that takes longer than its own TTL can never finish
    before the next caller starts another one.
    """
    global _cells_cache

    # F-35: while the feed is deaf, silence_cells() returns [] as a refusal to
    # judge, not as a finding. Rebuilding here would overwrite the last true
    # reading with that refusal, and every consumer downstream would read it as
    # "nothing is silent anywhere". Hold what we last knew and let the callers
    # label it — they ask db.deaf_since() for themselves.
    if db.deaf_since():
        return _cells_cache[2]

    built_at, build_s, cells = _cells_cache
    now = time.time()
    if built_at and now - built_at < max(_CELLS_MIN_TTL_S, build_s * 4):
        return cells

    async with _get_cells_lock():
        # Another caller may have rebuilt it while this one waited.
        built_at, build_s, cells = _cells_cache
        now = time.time()
        if built_at and now - built_at < max(_CELLS_MIN_TTL_S, build_s * 4):
            return cells
        t0 = time.time()
        try:
            fresh = await asyncio.get_event_loop().run_in_executor(
                None, lambda: db.silence_cells(history_path=history_path))
        except Exception:
            return cells
        _cells_cache = (time.time(), time.time() - t0, fresh)
        return fresh


def _fetch_quakes() -> list:
    """Recent M4.5+ quakes worldwide. Never raises: correlation is extra
    context, never a precondition for alerting — if USGS is unreachable the
    silence alert must still go out exactly as before.

    BLOCKING — call only via run_in_executor (the silence watch loop warms
    the cache once per scan). Inline on the event loop it would freeze every
    other request for the whole HTTP timeout.
    """
    global _quake_cache
    ts, data = _quake_cache
    now = time.time()
    if now - ts < _QUAKE_TTL:
        return data
    try:
        import urllib.request, json as _json
        req = urllib.request.Request(
            _QUAKE_URL,
            headers={"User-Agent": f"APRS-Agent/{cfg_module.VERSION}"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = _json.loads(resp.read())
        out = []
        for f in raw.get("features", []):
            p = f.get("properties") or {}
            g = (f.get("geometry") or {}).get("coordinates") or []
            if len(g) < 2 or p.get("mag") is None:
                continue
            out.append({
                "mag": round(float(p["mag"]), 1),
                "place": (p.get("place") or "").strip(),
                "ts": float(p.get("time") or 0) / 1000.0,
                "depth_km": (round(float(g[2])) if len(g) > 2
                             and g[2] is not None else None),
                "lat": float(g[1]), "lon": float(g[0]),
                # The quake watch keys on the event and shows only PAGER
                # yellow and above (F-2026-10-10-02). PAGER arrives tens of
                # minutes to hours after the event and can be revised.
                "id": f.get("id") or "",
                "alert": p.get("alert"),
            })
        _quake_cache = (now, out)
        return out
    except Exception:
        # Keep whatever we had and back off for a full TTL rather than
        # retrying on every cell of every scan.
        _quake_cache = (now, data)
        return data


def _quakes_near(lat: float, lon: float, since_ts: float,
                 until_ts: "float | None" = None) -> list:
    """Quakes close enough, and recent enough, to be a candidate cause for a
    silence that began at since_ts. Ordered strongest-and-nearest first.

    until_ts is the last silent station's last packet. A quake up to then can
    still have stopped the later stations; only one after every station had
    already stopped explains none of them. Bounded by since_ts alone, a quake
    10 minutes after the FIRST station crossed its threshold was dropped
    whatever followed it - the Panama M7.7 reached EJ88's alert by four
    minutes (F-2026-10-10-01)."""
    upper = max(since_ts, until_ts or 0.0) + 600
    out = []
    # Cache only — never fetches. Warmed off-loop by the silence watch loop;
    # until it has been warmed this returns nothing, which is the correct
    # degradation (no quake context) rather than a stalled request.
    for q in _quake_cache[1]:
        if not (since_ts - _QUAKE_WINDOW_S <= q["ts"] <= upper):
            continue
        try:
            d = StationDB._haversine_km(lat, lon, q["lat"], q["lon"])
        except Exception:
            continue
        if d <= _QUAKE_RADIUS_KM:
            out.append(dict(q, dist_km=int(round(d))))
    out.sort(key=lambda q: (-q["mag"], q["dist_km"]))
    return out[:3]


def _cell_quakes(cell: str, since_ts: "float | None",
                 until_ts: "float | None" = None) -> list:
    """Quake candidates for a Maidenhead cell, measured from its centre."""
    b = station_db_module._cell_bounds(cell)
    if not b or not since_ts:
        return []
    lat = (b[0][0] + b[1][0]) / 2.0
    lon = (b[0][1] + b[1][1]) / 2.0
    return _quakes_near(lat, lon, since_ts, until_ts)


def _alert_quakes(c: dict) -> list:
    """Quake candidates for one silence cell, up to its last silent station's
    last packet. Every reader of a cell asks through this, so the map, the
    evidence file, the AI note and both Telegram formats name the same ones."""
    return _cell_quakes(c["cell"], c.get("since"), c.get("last_stop"))


# ── Quake-anchored watch (NEXT 18, F-2026-10-10-02) ──────────────────────────
# Every quake from M5.5 is watched from the first scan that sees it, because
# PAGER comes later and stations that went quiet and came back in the meantime
# would be lost; the map shows only PAGER yellow and above - the operator's
# choice, 2026-10-10: map only, yellow and up.
_QUAKE_WATCH_MIN_MAG = 5.5
_PAGER_SHOWN = ("yellow", "orange", "red")


def _quake_watch_radius(mag: float) -> float:
    """Where stations are counted. 300 km is where the Panama M7.7 measured
    best (cumulative at 60 min: p = 3e-6; 8e-6 at 500 km, 0.05 at 150);
    the other two are the same scale stepped by magnitude, not measured."""
    return 500.0 if mag >= 8.0 else 300.0 if mag >= 7.0 else 150.0


def _grid_center(grid: str):
    """Centre of a 2- or 4-character Maidenhead locator, and how far from it
    a quake ring may be and still touch it (about half the diagonal)."""
    g = grid.upper()
    lon = (ord(g[0]) - 65) * 20 - 180
    lat = (ord(g[1]) - 65) * 10 - 90
    if len(g) >= 4:
        return lat + int(g[3]) + 0.5, lon + int(g[2]) * 2 + 1, 100.0
    return lat + 5, lon + 10, 800.0


def _quake_reaches(w: dict, grid: str):
    """Distance from a grid to a watched quake, or None when its ring does
    not reach the grid."""
    lat0, lon0, reach = _grid_center(grid)
    km = StationDB._haversine_km(lat0, lon0, w["lat"], w["lon"])
    return km if km <= (w.get("radius_km") or 150.0) + reach else None


def _quake_watch_public(watches) -> list:
    """The watches the map is given: PAGER yellow and above, counted or not.

    Until v3.2.173 only counted ones: the Panama M7.7, M6.6 and M6.0 were
    watched and never drawn, because the ring went live 20 h after the first
    and the 3 h count was long over. A quake the agent was not counting for
    is still drawn, marked `measured: false`."""
    out = []
    for w in watches:
        if w.get("alert") not in _PAGER_SHOWN or not w.get("ts"):
            continue
        r = w.get("result")
        e = {k: w.get(k) for k in ("id", "mag", "place", "depth_km", "alert",
                                   "lat", "lon", "ts", "radius_km")}
        e["ts"] = int(e["ts"] or 0)
        e["interrupted"] = bool(w.get("interrupted"))
        e["first_scan"] = int(w.get("first_scan") or 0)
        e["measured"] = bool(r)
        if r:
            e.update(r)
        out.append(e)
    out.sort(key=lambda e: -e["ts"])
    return out


# What a watch keeps across a restart (meta `quake_watches`). The day the
# ring shipped the agent restarted four times; a restart inside a quake's
# first 3 h used to drop its count and start again from nothing.
_QW_KEEP = ("id", "lat", "lon", "ts", "mag", "place", "depth_km", "alert",
            "radius_km", "first_scan", "interrupted", "result")


def _quake_watches_dump(watches: dict) -> str:
    out = {}
    for k, w in watches.items():
        d = {f: w[f] for f in _QW_KEEP if w.get(f) is not None}
        d["quiet"] = sorted(w.get("quiet") or ())
        d["far_quiet"] = sorted(w.get("far_quiet") or ())
        out[k] = d
    return json.dumps(out)


def _quake_watches_load(text: str, now: float) -> dict:
    """Watches from meta, those still inside their 24 h, sets restored."""
    try:
        raw = json.loads(text or "{}")
    except ValueError:
        return {}
    out = {}
    for k, d in (raw.items() if isinstance(raw, dict) else ()):
        # One unreadable entry skipped, not every watch lost (F-2026-10-31-04)
        try:
            if (not isinstance(d, dict) or not d.get("ts")
                    or now - float(d["ts"]) > _QUAKE_WINDOW_S):
                continue
        except (TypeError, ValueError):
            continue
        d["quiet"] = set(d.get("quiet") or ())
        d["far_quiet"] = set(d.get("far_quiet") or ())
        out[k] = d
    return out


# A quake this strong, or this close, is named in the AI note's summary
# whatever the note concludes (F-2026-10-10-01). Weaker, farther candidates
# stay in the prompt as evidence without the demand: in Chile or Japan an
# M4.6 400 km away is a daily event and would crowd out everything else.
_QUAKE_NAME_MAG = 6.0
_QUAKE_NAME_KM = 100


def _gate_evidence(mgr: "AgentManager", c: dict) -> dict:
    """Which gate each silent station came through, and whether we can see it.

    Eight stations up to 100 km apart all falling quiet inside nine seconds is
    not a region losing power; it is one path going away. The registry knew
    which path, and the bundle did not carry it, so readers inferred a "shared
    dependency" from timing when they could have been told.
    """
    gate_of = c.get("gate_of") or {}
    out: dict = {"gate_of": gate_of, "distinct_gates": len(set(gate_of.values())),
                 "shared_gate": c.get("shared_gate") or "", "detail": {}}
    now = time.time()
    for g in sorted(set(gate_of.values())):
        if not g:
            continue
        r = mgr._station_db._stations.get(g)
        if r is None or not r.packet_count:
            out["detail"][g] = {
                "tracked": False,
                "note": "this gate is not in the registry — it never beacons "
                        "its own position, or sits outside the feed. Its "
                        "silence cannot be confirmed either way",
            }
        else:
            out["detail"][g] = {
                "tracked": True,
                "last_seen": int(r.last_seen),
                "silent_for_s": max(0, int(now - r.last_seen)),
                # The same 30-minute rule the cause branch uses.
                "considered_silent": (now - r.last_seen) >= 1800,
            }
    return out


def _cell_context_stats(c: dict, history: dict) -> dict:
    """Where the current state sits in this cell's own history.

    A cell that has been at this ratio in every stored snapshot is telling a
    different story from one that has just reached it, and the difference took
    reading hundreds of rows to see.
    """
    recent = (history or {}).get("recent") or []
    snaps = (history or {}).get("snapshots") or 0
    alerting = (history or {}).get("alerting_snapshots") or 0
    ratio = c.get("ratio") or 0.0
    at_or_above = sum(1 for r in recent if (r.get("ratio") or 0) >= ratio)
    # Both numbers used to come from the cell's own stored rows, and only
    # alerting cells are stored — so "alerting in every snapshot" was true of
    # every cell, always. The prompt asserted it, the model repeated it with a
    # /high confidence tag, and the popup ended up calling a cell a possible
    # outage and chronically normal in the same breath. snapshots is now the
    # number of snapshot RUNS since the cell was first seen.
    pct = int(round(100.0 * alerting / snaps)) if snaps else 0
    # How often a cell alerts turned out not to be the useful question — cells
    # alerting in 2% of runs still had the identical cast of silent stations
    # every time. Whether any station currently silent is one this cell does
    # NOT usually miss is the question, so the prompt gets that too, and gets
    # it named rather than implied.
    recur = c.get("recurrence") or {}
    novel = c.get("novel_stations") or []
    if not recur:
        stations = ""
    elif novel:
        stations = (" These stations are silent and are NOT usually among "
                    "this cell's missing: {n}. That is the part that needs "
                    "explaining; the rest of the silent set is routine for "
                    "this cell.").format(n=", ".join(novel))
    else:
        stations = (" Every station currently silent here is one that is "
                    "usually among this cell's missing, so this is the same "
                    "set as before rather than something new.")
    return {
        "snapshots": snaps,
        "alerting_snapshots": alerting,
        "alerting_share": round(alerting / snaps, 3) if snaps else None,
        "always_alerting": bool(snaps) and pct >= 90,
        "station_recurrence": recur,
        "novel_stations": novel,
        "recent_sampled": len(recent),
        "recent_at_or_above_current_ratio": at_or_above,
        "reading": (
            "this cell has alerted in {a} of the {n} snapshot runs taken "
            "since it was first seen ({p}%). {v}"
        ).format(a=alerting, n=snaps, p=pct, v=(
            "That is essentially all of them: the current state is this "
            "cell's normal rather than a change."
            if pct >= 90 else
            "So it alerts intermittently, and has recovered in between — do "
            "not describe it as permanently or chronically silent."
        )) + stations if snaps else "no stored history for this cell yet",
    }


def _quake_evidence(c: dict) -> list:
    """Quake candidates carrying the two fields the map popup never showed:
    how long before the silence each one happened, and its hypocentral
    (slant) distance, which accounts for depth.

    Both are already computable from what we store; neither reaches the
    operator. The time offset in particular is what separates "10 minutes
    before" from "20 hours before" — the difference between causation and
    coincidence.
    """
    out = []
    since = c.get("since")
    for q in _alert_quakes(c):
        e = dict(q)
        if since:
            # Positive = the quake happened before the silence began.
            e["offset_s"] = int(since - q["ts"])
        depth = q.get("depth_km")
        if depth is not None:
            e["hypocentral_km"] = int(round(math.hypot(q["dist_km"], depth)))
        out.append(e)
    return out


def _fmt_quake(q: dict) -> str:
    """One-line human summary, e.g. 'M7.4 120 km away, 40m before, 103 km deep'."""
    depth = f", {q['depth_km']} km deep" if q.get("depth_km") is not None else ""
    where = f" ({q['place']})" if q.get("place") else ""
    return f"M{q['mag']} {q['dist_km']} km away{depth}{where}"


def _hazard_when(h: dict, since) -> str:
    """'40 min before' / '3 h after' the silence began; '' without a start."""
    if not since:
        return ""
    d = int(since - h["ts"])
    m = abs(d) // 60
    span = f"{m} min" if m < 120 else f"{m // 60} h"
    return f"{span} {'before' if d >= 0 else 'after'}"


def _fmt_hazard(h: dict, since) -> str:
    """One line, e.g. 'NWS SVR_STORM from TWCSVR, 40 min before'."""
    when = _hazard_when(h, since)
    return (f"NWS {h['product'] or '?'} from {h['callsign']}"
            + (f", {when}" if when else ""))


def _hazard_evidence(hazards, since) -> list:
    """The warnings with the offset a reader needs to weigh them."""
    out = []
    for h in hazards:
        e = dict(h)
        if since:
            # Positive = the warning came before the silence began.
            e["offset_s"] = int(since - h["ts"])
        out.append(e)
    return out


# Bridge events that are traffic carried or a link made, not a refusal; the
# rest go on the admin panel's list of recent refusals as well
_BRIDGE_CARRIED = frozenset({"mail_in", "mail_out", "mail_code", "mail_linked",
                             "tg_on_air", "tg_code", "tg_linked"})
_BRIDGE_RECENT_N = 50


class AgentManager:

    def __init__(self, config_path: str):
        self.config_path = config_path
        # Bridge links (extensions/bridge_links.py), beside the config
        from extensions.bridge_links import BridgeLinks
        self._bridge_links = BridgeLinks(
            Path(config_path).resolve().with_name("bridge_links.json"))
        self.running = False
        self._log_queue: queue.Queue = queue.Queue(maxsize=2000)
        # Message lines kept apart from the display queue (_QueueWriter).
        # About 33 messages a minute on the world feed: 20,000 is ten minutes
        # of nothing being drained, not a limit a burst can reach.
        self._msg_lines: deque = deque(maxlen=20000)
        self._ws_clients: Set[web.WebSocketResponse] = set()
        self._public_ws: Set[web.WebSocketResponse] = set()  # read-only viewers
        self._thread: Optional[threading.Thread] = None
        self._agent_loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        # The running agent's config and extensions by key, for a live Save
        # (live_apply.py); set by _agent_main.
        self._run_config: Optional[dict] = None
        self._ext_live: dict = {}
        self._tg_ext = None
        self._original_stderr = sys.stderr
        # Strong references to the long-lived background loops. Without this
        # the tasks are reachable from nothing and an exception inside one is
        # reported only if and when the Task object is garbage collected —
        # which on this VPS's CPython 3.10 it was not. See _supervise().
        self._loop_tasks: Set["asyncio.Task"] = set()
        # Live stats shown in the browser (packet counter + last-heard stations)
        self._started_at: Optional[float] = None
        self._pkt_count = 0
        self._unique_count = 0          # distinct call+SSID pairs ever heard
        self._unique_calls = 0          # distinct base callsigns (SSID stripped)
        self._ai_rx = 0                 # AI-gateway messages received (RX)
        self._ai_tx = 0                 # AI-gateway messages sent (TX)
        self._err_count = 0             # error/failure log lines
        self._stations: "OrderedDict[str, list]" = OrderedDict()  # call -> [last_ts, count]
        self._seen_calls: "set[str]" = set()       # full call+SSID
        self._seen_base_calls: "set[str]" = set()  # base callsign only
        self._last_stats_sent = 0.0
        self._station_db: StationDB = StationDB()
        # SQLite persistence lives next to the config file
        self._sta_db_path = str(
            Path(config_path).resolve().with_name("aprs_stations.db"))
        try:
            n = self._station_db.load_sqlite(self._sta_db_path)
            self._restore_feed_breaks()
            if n:
                print(f"[station-db] Restored {n} stations from "
                      f"{self._sta_db_path}", file=sys.__stderr__)
            bad = getattr(self._station_db, "load_dropped_positions", 0)
            if bad:
                # Written before positions were validated anywhere. Saying it
                # out loud is how anyone learns the stored data had them.
                print(f"[station-db] dropped {bad} stored position(s): off "
                      f"Earth, placeholders or misread (F-2026-10-10-03); "
                      f"the values are in meta positions_voided",
                      file=sys.__stderr__)
        except Exception as e:
            print(f"[station-db] SQLite load failed: {e}", file=sys.__stderr__)
        # Lifelong uptime: seconds accumulated by every previous run. The
        # current session is added on top when reported, and folded in here
        # when the agent stops — so a restart (a release, a reboot) no longer
        # loses the station's total service time.
        try:
            self._uptime_base = float(
                station_db_module.load_meta(self._sta_db_path, "uptime_total", "0"))
        except (ValueError, TypeError):
            self._uptime_base = 0.0
        # Lifetime AI analysis call counter (silence + propagation + station
        # AI — the auto-triggered calls that eat the provider quota; the AI
        # Gateway's user-triggered RF replies are its own concern). Persisted
        # so the operator can watch the Puter/Groq quota across restarts.
        try:
            self._ai_calls = int(
                station_db_module.load_meta(self._sta_db_path,
                                            "ai_calls_total", "0"))
        except (ValueError, TypeError):
            self._ai_calls = 0
        # Gateway usage counts. Read here at startup and refreshed once a
        # minute off the event loop; a second initialiser further down used to
        # wipe this one, which put the first-minute blank straight back.
        try:
            self._gw_stats = station_db_module.gateway_stats(self._sta_db_path)
        except Exception:
            self._gw_stats = {}
        # Silence watch (Phase 4): active alert episodes + AI assessments
        self._silence_active: dict[str, float] = {}
        self._silence_ai_notes: dict[str, str] = {}
        # USGS event id -> watch (F-2026-10-10-02). In memory: a watch lives
        # 24 h and counts for 3; a restart inside those 3 h starts counting
        # again from its first scan, which the map says ("counted from").
        self._quake_watches: dict[str, dict] = {}
        self._qw_saved = ""
        # DMWGPT delivery, per UTC day: [answers, answers fully acked, parts,
        # parts acked] - what the landing page's ack rate is computed from.
        # Seeded once from gateway_delivery_seed.json beside the config (built
        # from the journal) when the meta key is still empty.
        self._delivery: dict[str, list] = {}
        try:
            raw = station_db_module.load_meta(self._sta_db_path,
                                              "gateway_delivery", "")
            if not raw:
                seed = Path(self.config_path).with_name("gateway_delivery_seed.json")
                if seed.exists():
                    raw = seed.read_text(encoding="utf-8")
            d = json.loads(raw or "{}")
            self._delivery = {k: [int(x) for x in v][:4] for k, v in d.items()
                              if isinstance(v, list) and len(v) >= 4}
        except Exception as e:
            print(f"[gateway] delivery counts not restored: {e}",
                  file=sys.__stderr__)
        # The bridges' person-to-person events per UTC day, {event: n} -
        # refused mail, bad codes, unlinked chats: abuse shows as numbers
        self._bridge_events: dict[str, dict] = {}
        # The last refusals with who (a callsign, or a masked address/chat),
        # for the admin panel only; in memory, gone on restart, never stored
        self._bridge_recent: deque = deque(maxlen=_BRIDGE_RECENT_N)
        self._bridge_saved_at = 0.0
        self._bridge_save_due = False
        try:
            d = json.loads(station_db_module.load_meta(
                self._sta_db_path, "bridge_events", "") or "{}")
            self._bridge_events = {k: {e: int(n) for e, n in v.items()}
                                   for k, v in d.items() if isinstance(v, dict)}
        except Exception as e:
            print(f"[bridges] event counts not restored: {e}", file=sys.__stderr__)
        try:
            self._quake_watches = _quake_watches_load(
                station_db_module.load_meta(self._sta_db_path,
                                            "quake_watches", "{}"),
                time.time())
            if self._quake_watches:
                print(f"[quake] restored {len(self._quake_watches)} "
                      f"watch(es)", file=sys.__stderr__)
        except Exception as e:
            print(f"[quake] could not restore watches: {e}",
                  file=sys.__stderr__)
        # Every station seen silent in a cell during its current alert episode.
        # Those no longer silent have come back while the alert ran - one of the
        # facts that separate drop-outs from an outage (F-2026-10-05-03). Kept
        # in memory: a restart starts the count again, which only undercounts.
        self._silence_seen: dict[str, set] = {}
        # A: when a cell first met the alert rule, while it waits out
        # _SILENCE_CONFIRM_S. B: when an open episode's cell fell below it.
        self._silence_pending_since: dict[str, float] = {}
        self._silence_dip: dict[str, float] = {}
        # Stations that crossed their silence threshold while their cell was
        # alerting and have not been heard since. Deliberately NOT cleared
        # when the cell's alert clears: in the Colombia M7.4 case the cell
        # fell below the alert ratio as soon as 5 of 7 stations recovered,
        # which dropped the whole cell from the alert list — including the
        # two stations that never came back, i.e. the only two worth looking
        # at. Entries leave this dict when the station is heard again.
        # callsign -> {"cell": str, "flagged": float}
        self._missing: dict[str, dict] = {}
        # Ingest failures by exception type (F-2026-10-07-04).
        self._ingest_errors: dict[str, int] = {}
        # AUDIT-2026-10-08 F1/F2: when the log task last went round, when each
        # kept-alive loop died, and which health notices are outstanding.
        self._beat: float = time.time()
        self._loop_deaths: dict[str, list] = {}
        self._health_sent: dict[str, float] = {}
        # Digest mode: alerts queued here between flushes (list of (ts, cell
        # dict, ai note)); lost on restart, same as the episode state above.
        self._silence_pending: list = []
        self._silence_last_flush = time.time()
        # Set while the feed is deaf, so entering and leaving that state each
        # log once instead of every 5-minute scan (F-35).
        self._silence_deaf_at: float = 0.0
        # Gate baselines are checkpointed on a slower cadence than the rest.
        self._gate_stats_saved_at: float = 0.0
        # Propagation openings: active episodes per Maidenhead field
        # (region → first-detected ts). Alert once per episode, like silence.
        self._prop_active: dict[str, float] = {}
        # Restore alert episodes (silence + propagation) so a restart doesn't
        # blind the "Since" duration or re-fire notifications for an outage
        # already in progress. Only trusted if the checkpoint is recent — if
        # the agent was down for a while, cells may have flapped through
        # several real episodes in the meantime, and none of that history is
        # recoverable; starting fresh is more honest than resurrecting a
        # stale start time or duplicating a still-open episode's alert.
        try:
            ckpt = float(station_db_module.load_meta(
                self._sta_db_path, "episodes_checkpoint_ts", "0"))
        except (ValueError, TypeError):
            ckpt = 0.0
        if ckpt and (time.time() - ckpt) <= 1800:
            try:
                self._silence_active.update(json.loads(
                    station_db_module.load_meta(
                        self._sta_db_path, "silence_episodes", "{}")))
            except Exception:
                pass
            try:
                self._prop_active.update(json.loads(
                    station_db_module.load_meta(
                        self._sta_db_path, "prop_episodes", "{}")))
            except Exception:
                pass
            # Only for episodes that came back with them. A note describes one
            # open episode; kept without it, it would be a verdict about
            # something that is no longer happening.
            try:
                notes = json.loads(station_db_module.load_meta(
                    self._sta_db_path, "silence_notes", "{}"))
                self._silence_ai_notes.update(
                    {k: v for k, v in notes.items()
                     if k in self._silence_active and v})
            except Exception:
                pass
        # Gate baselines are restored unconditionally, with no grace window.
        # An episode is a claim about right now and goes stale; "what this gate
        # normally hears" is a property of an aerial on a hill. Without this,
        # no gate ever reached the 20 samples its own threshold requires, and
        # the propagation detector ran permanently on the absolute floor (F-43).
        try:
            n = self._station_db.import_gate_stats(json.loads(
                station_db_module.load_meta(
                    self._sta_db_path, "prop_gate_stats", "{}")))
            if n:
                print(f"[prop] {n} gate baselines restored", file=sys.stderr)
        except Exception:
            pass
        # Missing stations are restored WITHOUT the checkpoint grace window
        # the episodes above use. A station that never came back is a
        # multi-day concern, and the whole point of tracking it is that it
        # survives — including a restart, which is exactly when its cell may
        # no longer be alerting and so would never re-flag it. Stale entries
        # are self-correcting: the first scan drops anyone heard since.
        try:
            self._missing.update(json.loads(
                station_db_module.load_meta(
                    self._sta_db_path, "missing_stations", "{}")))
        except Exception:
            pass
        self._void_deaf_periods()
        # AI-note cooldown cache: cell/region -> (note, generated_ts). A cell
        # that recovers and re-alerts minutes later doesn't need a fresh AI
        # read — the previous verdict is reused within _AI_NOTE_COOLDOWN_S,
        # which is where a meaningful share of world-mode AI call volume was
        # going (flapping cells re-alerting repeatedly). RAM-only, same as
        # the propagation link stats — re-learns within hours of a restart.
        self._silence_note_cache: dict[str, tuple[str, float]] = {}
        self._prop_note_cache: dict[str, tuple[str, float]] = {}
        # Messages panel: rolling buffer of APRS messages (in + out)
        self._messages: deque = deque(maxlen=_MSG_BUFFER)
        # Messages worth keeping, waiting for the next persistence tick. The
        # ring above is twelve minutes of world feed and holds none of the
        # gateway's own traffic; see station_db.record_messages.
        self._msg_pending: list = []
        self._msg_seen: dict[tuple, int] = {}   # dedup key → last seen ts
        self._channel_map: dict[str, str] = {}  # callsign → AI/Telegram/…

    def get_config(self) -> dict:
        return cfg_module.load_config(self.config_path)

    def save_config(self, data: dict) -> None:
        cfg_module.sync_config_to_file(data, self.config_path)

    def start(self) -> bool:
        # `running` alone is not enough to tell whether an agent already
        # exists: _run_agent sets it True only after it has built its loop,
        # its stop event and loaded the config, so between thread.start() and
        # that line a second start is admitted. The second _run_agent then
        # replaces self._agent_loop and self._stop_event, and from that moment
        # stop() sets an Event nothing is waiting on — the first _agent_main
        # is parked on the previous object forever, the receive loop is never
        # cancelled, and `running` never returns to False. Seen live on
        # 2026-09-06: four stop requests answered 200, the packet counter
        # climbing throughout (F-2026-09-06-01). The thread is the honest
        # test, because it exists for the whole of the agent's life.
        if self.running or (self._thread is not None and self._thread.is_alive()):
            return False
        self._thread = threading.Thread(target=self._run_agent, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> bool:
        """Ask the agent to stop. Returns whether the request could be made.

        Whether it was *obeyed* is a separate question, and the caller has to
        ask it — see the /api/stop handler. This used to return True on the
        strength of having scheduled a callback, which is how a dead stop
        button reported success four times in a row.
        """
        if not self.running:
            return False
        loop, ev = self._agent_loop, self._stop_event
        if loop is None or ev is None:
            self._log_both("[agent] stop: no agent loop or stop event — "
                           "nothing to signal")
            return False
        try:
            loop.call_soon_threadsafe(ev.set)
        except RuntimeError as e:
            # A closed or never-started loop. Silent before; the operator saw
            # a button that did nothing and no reason anywhere.
            self._log_both(f"[agent] stop: agent loop will not accept the "
                           f"stop signal: {type(e).__name__}: {e}")
            return False
        return True

    def _log_stop_diagnosis(self) -> None:
        """Say, from inside the agent loop, why a stop did not take.

        Runs only when a stop has already failed, so it costs nothing in the
        normal case. It answers the two questions that took a live process
        dump and a chain of deduction to answer on 2026-09-06: is the stop
        event actually set, and what is still alive.
        """
        loop, ev = self._agent_loop, self._stop_event

        def _inside() -> None:
            try:
                names = []
                for t in asyncio.all_tasks(loop):
                    coro = t.get_coro()
                    names.append(getattr(coro, "__qualname__", repr(coro)))
                self._log_both(
                    "[agent] stop diagnosis: stop_event.is_set=%s, "
                    "%d task(s) still alive: %s"
                    % (ev.is_set() if ev is not None else "?", len(names),
                       ", ".join(sorted(names)[:12])))
            except Exception as e:
                self._log_both(f"[agent] stop diagnosis failed: "
                               f"{type(e).__name__}: {e}")

        if loop is None:
            self._log_both("[agent] stop diagnosis: no agent loop at all")
            return
        try:
            loop.call_soon_threadsafe(_inside)
        except RuntimeError as e:
            self._log_both(f"[agent] stop diagnosis: the agent loop is not "
                           f"accepting work at all: {type(e).__name__}: {e}")

    def _run_agent(self) -> None:
        self._agent_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._agent_loop)
        self._stop_event = asyncio.Event()
        sys.stderr = _QueueWriter(self._log_queue, self._msg_lines)
        self._started_at = time.time()
        self._pkt_count = 0
        self._unique_count = 0
        self._unique_calls = 0
        self._ai_rx = 0
        self._ai_tx = 0
        self._err_count = 0
        self._stations.clear()
        self._seen_calls.clear()
        self._seen_base_calls.clear()
        # Station records are NOT reset on agent start any more: they are
        # persisted in SQLite so the beacon-cadence baseline (silence
        # detection) survives restarts.
        try:
            cfg = cfg_module.load_config(self.config_path)
            self._channel_map = self._build_channel_map(cfg)
            grids = cfg.get("monitor", {}).get("silence_grids", []) or []
            self._station_db.silence_grids = [
                str(g).strip().upper() for g in grids if str(g).strip()]
            if self._station_db.silence_grids:
                self._log_queue.put(
                    "[silence] Scoped to grids: "
                    + ", ".join(self._station_db.silence_grids) + "\n")
            # Tell silence detection what the feed can actually hear. After
            # narrowing from full feed to a prefix filter, the registry still
            # holds tens of thousands of foreign stations — all "silent" only
            # because we stopped listening, which painted the whole world red
            # for the 24 h baseline window. Out-of-scope stations must not be
            # silence sensors.
            if cfg.get("full_feed", False):
                self._station_db.feed_filter = []
            else:
                self._station_db.feed_filter = [
                    str(c).strip().upper()
                    for c in cfg.get("allowed_callsigns", []) if str(c).strip()]
            db_path = cfg.get("repeater_db_path", "").strip()
            if db_path:
                n = self._station_db.load_repeater_db(db_path)
                if n:
                    self._log_queue.put(f"[station-db] Loaded {n} repeater records from DB\n")
                else:
                    self._log_queue.put(f"[station-db] WARNING: repeater_db_path set but no records loaded from '{db_path}'\n")
        except Exception as e:
            self._log_queue.put(f"[station-db] Could not load repeater DB: {e}\n")
        self.running = True
        try:
            self._agent_loop.run_until_complete(self._agent_main())
        except Exception as e:
            self._log_queue.put(f"[agent] fatal: {e}\n")
        finally:
            sys.stderr = self._original_stderr
            self.running = False
            # Fold this session into the lifelong total before the clock resets
            if self._started_at:
                self._uptime_base += time.time() - self._started_at
                self._started_at = None
                self._save_uptime()
            self._agent_loop.close()
            self._agent_loop = None

    def lifelong_uptime(self) -> float:
        """Total seconds this station has been running, across all restarts."""
        total = self._uptime_base
        if self.running and self._started_at:
            total += time.time() - self._started_at
        return total

    def _save_uptime(self) -> None:
        try:
            station_db_module.save_meta(
                self._sta_db_path, "uptime_total", str(int(self.lifelong_uptime())))
            station_db_module.save_meta(
                self._sta_db_path, "ai_calls_total", str(self._ai_calls))
            # Episode checkpoint rides the same cadence (60 s + shutdown).
            station_db_module.save_meta(
                self._sta_db_path, "silence_episodes",
                json.dumps(self._silence_active))
            station_db_module.save_meta(
                self._sta_db_path, "prop_episodes",
                json.dumps(self._prop_active))
            # The notes ride with the episodes they belong to. Without this
            # the two halves were asymmetric: a restart restored the open
            # episodes but not their notes, and since an episode that is
            # already open never opens again, _assess_silence was never
            # reached for it — the note stayed empty for the rest of its
            # life. Measured live after a routine restart: 7 of 8 alerting
            # cells with no note and no way to ever get one
            # (F-2026-08-31-02).
            station_db_module.save_meta(
                self._sta_db_path, "silence_notes",
                json.dumps(self._silence_ai_notes))
            station_db_module.save_meta(
                self._sta_db_path, "episodes_checkpoint_ts", str(time.time()))
            station_db_module.save_meta(
                self._sta_db_path, "missing_stations",
                json.dumps(self._missing))
            # F-2026-10-07-05: when the feed was last really heard, and the
            # breaks in it. The newest stored last_seen cannot say either - our
            # own beacon refreshes it while nothing is heard.
            if self._station_db.last_ingest_ts:
                station_db_module.save_meta(
                    self._sta_db_path, "last_ingest_ts",
                    str(self._station_db.last_ingest_ts))
            station_db_module.save_meta(
                self._sta_db_path, "feed_breaks",
                json.dumps(self._station_db.export_breaks()))
            # Not on every 60 s checkpoint: this one grows with the gate
            # count (2,000+ on the worldwide feed) while the others are a
            # handful of keys. Five minutes of lost baseline movement is
            # nothing against a rewrite a minute.
            now_ck = time.time()
            if now_ck - self._gate_stats_saved_at >= 300:
                self._gate_stats_saved_at = now_ck
                station_db_module.save_meta(
                    self._sta_db_path, "prop_gate_stats",
                    json.dumps(self._station_db.export_gate_stats()))
        except Exception as e:
            print(f"[station-db] uptime save failed: {e}", file=sys.__stderr__)

    def _restore_feed_breaks(self) -> None:
        """Breaks in the feed survive a restart (F-2026-10-07-05).

        The last time anything was really heard comes from the checkpoint, not
        from the newest stored last_seen, which our own beacon keeps fresh.
        Known deaf periods count as breaks too.
        """
        db = self._station_db
        try:
            heard = float(station_db_module.load_meta(
                self._sta_db_path, "last_ingest_ts", "0") or 0)
            if heard:
                db.stored_newest_seen = heard
        except (ValueError, TypeError):
            pass
        try:
            for a, b in json.loads(station_db_module.load_meta(
                    self._sta_db_path, "feed_breaks", "[]")):
                db.add_break(a, b)
        except Exception:
            pass
        for gap_from, listen_from, _, _ in _DEAF_PERIODS:
            db.add_break(gap_from, listen_from)

    def _void_deaf_periods(self) -> None:
        """Take what a deaf process recorded out of the record (F-2026-10-07-02).

        Runs at every start and is idempotent: the periods are in the past and
        the deaf guard now keeps new ones from being recorded. Missing-list
        entries flagged inside a period are removed and kept under the
        `missing_voided` meta key; open episodes started inside one are
        dropped; history snapshots are moved to `silence_history_void`.
        """
        for start, _, end, reason in _DEAF_PERIODS:
            gone = {c: m for c, m in self._missing.items()
                    if start <= float(m.get("flagged", 0)) <= end}
            if gone:
                try:
                    kept = json.loads(station_db_module.load_meta(
                        self._sta_db_path, "missing_voided", "{}"))
                    kept.update(gone)
                    station_db_module.save_meta(
                        self._sta_db_path, "missing_voided", json.dumps(kept))
                except Exception as e:
                    print(f"[silence] could not keep voided missing entries, "
                          f"left in place: {e}", file=sys.stderr)
                    continue
                for c in gone:
                    del self._missing[c]
                station_db_module.save_meta(
                    self._sta_db_path, "missing_stations",
                    json.dumps(self._missing))
            eps = [c for c, t in self._silence_active.items()
                   if start <= float(t) <= end]
            for c in eps:
                self._silence_active.pop(c, None)
                self._silence_ai_notes.pop(c, None)
            try:
                n = station_db_module.void_silence_history(
                    self._sta_db_path, start, end, reason)
            except Exception as e:
                n = 0
                print(f"[silence] history void failed: {e}", file=sys.stderr)
            if gone or eps or n:
                print(f"[silence] {reason}: voided {len(gone)} missing-list "
                      f"entries, {len(eps)} episodes, {n} history rows "
                      f"recorded while deaf", file=sys.stderr)

    @staticmethod
    def _log_both(msg: str) -> None:
        """Write to both the web Live Log (sys.stderr, redirected to the
        browser's log queue while the agent is running) and the real
        process stderr (sys.__stderr__, always captured by journald).
        Without this, ops-relevant lines — new silence/propagation alerts,
        episodes clearing — were invisible to `journalctl` for the entire
        time the agent was running, which made auditing "why did the AI
        get called" impossible from the server side, only from the web UI.
        """
        print(msg, file=sys.stderr)
        if sys.stderr is not sys.__stderr__:
            print(msg, file=sys.__stderr__)

    def _supervise(self, task: "asyncio.Task", name: str) -> None:
        """Hold a background loop's reference, and make its death audible.

        `asyncio.create_task(...)` with the result thrown away is the shape
        this file used for every background loop. Two things follow from it,
        and both happened live (F-2026-08-31-01):

        1. The task is reachable from nothing, so CPython may collect it
           mid-flight. "Task exception was never retrieved" is emitted from
           the Task's __del__, so if that never runs, the exception is never
           reported at all.
        2. Even when it is reported, it goes out at GC time rather than at
           failure time, which is not when anyone is looking.

        `_silence_watch_loop` died on 2026-08-29 and nothing said so for 39
        hours. The map kept serving cells — they are computed per request —
        so from outside, the only symptom was that silence alerts had stopped
        carrying an AI note.

        A loop reaching here at all is a fault: none of them has a return
        path, so a clean exit is as wrong as a crash and is reported the same
        way.
        """
        self._loop_tasks.add(task)

        def _done(t: "asyncio.Task") -> None:
            self._loop_tasks.discard(t)
            if t.cancelled():
                return                       # shutdown, not a fault
            exc = t.exception()
            if exc is not None:
                self._log_both(f"[{name}] LOOP DIED: {type(exc).__name__}: {exc}")
                self._log_both("".join(traceback.format_exception(
                    type(exc), exc, exc.__traceback__)))
            else:
                self._log_both(f"[{name}] LOOP EXITED without an error — it "
                               f"has no return path, so this is a fault too")

        task.add_done_callback(_done)

    # A loop that dies is restarted after this long, doubling to the cap; a
    # run longer than _RESTART_RESET_S starts the next wait from the bottom.
    _RESTART_DELAY_S = 5.0
    _RESTART_CAP_S = 300.0
    _RESTART_RESET_S = 600.0

    async def _keep_alive(self, name: str, factory) -> None:
        """Run a loop forever: when it dies, say so and start it again.

        AUDIT-2026-10-08 F1. _supervise() made a death audible and left the
        loop dead, and it wrapped three loops of the six that matter. On
        2026-10-07 the unwrapped one - broadcast_logs, which feeds every packet
        to the registry - died seconds after each start, and the agent stayed
        connected and counted nothing for twelve hours (F-2026-10-07-04).
        """
        delay = self._RESTART_DELAY_S
        while True:
            started = time.time()
            try:
                await factory()
                self._log_both(f"[{name}] LOOP EXITED without an error - it has "
                               f"no return path; restarting in {delay:.0f}s")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._log_both(f"[{name}] LOOP DIED: {type(e).__name__}: {e}; "
                               f"restarting in {delay:.0f}s")
                self._log_both(traceback.format_exc())
            deaths = self._loop_deaths.setdefault(name, [])
            deaths.append(time.time())
            del deaths[:-20]
            if time.time() - started > self._RESTART_RESET_S:
                delay = self._RESTART_DELAY_S
            await asyncio.sleep(delay)
            self._log_both(f"[{name}] loop restarted")
            delay = min(delay * 2, self._RESTART_CAP_S)

    def keep_running(self, name: str, factory) -> "asyncio.Task":
        task = asyncio.create_task(self._keep_alive(name, factory))
        self._supervise(task, name)
        return task

    # Seconds without a turn of the log task before the process gives up
    # (F2). The task turns every 0.5 s; three minutes is not a slow turn.
    _STALL_EXIT_S = 180.0

    def start_watchdog(self) -> bool:
        """A thread that ends the process if the log task stops turning.

        AUDIT-2026-10-08 F2. A thread, because a hung event loop cannot notice
        that it is hung. Only under systemd (INVOCATION_ID set, Restart=always
        in the unit): on a desktop install nobody would start the app again,
        so there it never exits.
        """
        if not os.environ.get("INVOCATION_ID"):
            return False

        def _watch() -> None:
            while True:
                time.sleep(30)
                stalled = time.time() - self._beat
                if stalled > self._STALL_EXIT_S:
                    print(f"[health] log task has not turned for "
                          f"{stalled:.0f}s - exiting so systemd restarts us",
                          file=sys.__stderr__, flush=True)
                    os._exit(70)

        threading.Thread(target=_watch, name="watchdog", daemon=True).start()
        return True

    # Deaf this long, or a loop dead this often, and the operator is told.
    _HEALTH_DEAF_S = 900.0
    _HEALTH_DEATHS = 3
    _HEALTH_DEATHS_WINDOW_S = 1800.0

    async def _health_loop(self, config: dict) -> None:
        """Tell the operator when the agent itself is not well (F2).

        Its deafness was in the log only, and the outside check runs every
        few hours and mails. Sent on the monitor's notify channel; when the
        network is what failed this fails too, and says so in the log.
        """
        channel = config.get("monitor", {}).get("notify_channel", "")
        while True:
            await asyncio.sleep(60)
            for msg in self._health_notes(time.time()):
                self._log_both(f"[health] {msg}")
                if channel:
                    try:
                        await self._send_notification(msg, channel, config)
                    except Exception as e:
                        self._log_both(f"[health] notice not sent: {e}")

    def _health_notes(self, now: float) -> list:
        """The notices due now; each condition is told once, and its end."""
        notes = []
        deaf = self._station_db.deaf_since() if self.running else 0.0
        if deaf and now - deaf > self._HEALTH_DEAF_S:
            if "deaf" not in self._health_sent:
                self._health_sent["deaf"] = now
                notes.append(
                    "APRS-Agent: no packet heard since %s (%d min) - silence "
                    "detection is paused." % (
                        time.strftime("%H:%M", time.localtime(deaf)),
                        (now - deaf) // 60))
        elif "deaf" in self._health_sent and not deaf:
            gone = now - self._health_sent.pop("deaf")
            notes.append("APRS-Agent: hearing the feed again (the notice "
                         "went out %d min ago)." % (gone // 60))
        for name, deaths in self._loop_deaths.items():
            recent = [t for t in deaths
                      if now - t < self._HEALTH_DEATHS_WINDOW_S]
            key = "loop:" + name
            if (len(recent) >= self._HEALTH_DEATHS
                    and now - self._health_sent.get(key, 0) > 3600):
                self._health_sent[key] = now
                notes.append("APRS-Agent: the %s loop died %d times in 30 "
                             "min - see the journal." % (name, len(recent)))
        return notes

    # _deepseek_peak_hour() was removed in v3.2.98 — see F-2026-08-28-01.
    # It gated the silence and propagation AI notes on UTC 01:00-04:00 and
    # 06:00-10:00, and its docstring called itself dormant. It was not: 359
    # of 1,110 silence episode openings (32.3%) in the live database had
    # opened inside that window and carry no note because of it. The saving
    # it bought was cents a month against a $0.36 total.

    def _build_ext(self, name: str, cfg: dict):
        """One extension, wired to what it needs from this process.

        Used at Start and again by a live Save (live_apply.py), so both build
        the same thing. Reads the other sections from self._run_config, the
        config the agent runs on.
        """
        from extensions.logger_ext import Logger
        from extensions.twitter_ext import Twitter
        from extensions.bluesky_ext import Bluesky
        from extensions.whatsapp_ext import WhatsApp
        from extensions.telegram_ext import Telegram
        from extensions.ai_gateway_ext import AIGateway
        from extensions.imap_ext import ImapReceiver
        from extensions.smtp_ext import SmtpEmailer
        from extensions.fixed_beacon import FixedBeacon

        ext_cfg = self._run_config.get("extensions", {})
        if name == "ai_gateway":
            # The AI gateway alone gets the config path: it is the one
            # extension addressable by the whole world, so its whitelist has
            # to be closeable without a restart.
            ext = AIGateway(cfg, self.config_path)
            # Its own registry, for answering a sender about their own
            # callsign. Nothing else reads it.
            ext.set_station_db(self._station_db)
            # STATUS answers from the cells and quake watches the map shows,
            # which live here.
            ext.set_status_provider(self._grid_status)
            ext.set_delivery_recorder(self._record_delivery)
            # SERVICES answers which bridges run here from this, naming the
            # Telegram bot once it has learnt its name. The running
            # extensions dict itself, so a live Save is seen here too.
            ext.set_bridges(ext_cfg, lambda: getattr(self._tg_ext, "bot_username", ""))
            return ext
        if name == "telegram":
            ext = Telegram(cfg)
            # callsign <-> chat links, proven from the radio: person to
            # person between licensed amateurs. Off unless the operator
            # opens it (allow_links).
            if cfg.get("allow_links"):
                ext.set_links(self._bridge_links)
            ext.set_event_recorder(self._record_bridge_event)
            self._tg_ext = ext
            return ext
        if name == "smtp":
            ext = SmtpEmailer(cfg)
            # callsign <-> address links, the same file as Telegram's; off
            # unless allow_links
            if cfg.get("allow_links"):
                ext.set_links(self._bridge_links)
            # a reply to a person-to-person mail comes back on air when the
            # inbound side (imap maildir) is on
            im = ext_cfg.get("imap", {})
            if im.get("enabled") and im.get("allow_links") and im.get("maildir"):
                ext.set_reply_domain(im.get("mail_domain", ""))
            ext.set_event_recorder(self._record_bridge_event)
            return ext
        if name == "imap":
            ext = ImapReceiver(cfg)
            # mail from linked addresses, under their callsign; off unless
            # allow_links
            if cfg.get("allow_links"):
                ext.set_links(self._bridge_links)
            ext.set_event_recorder(self._record_bridge_event)
            return ext
        if name == "fixed_beacon":
            # the path, so a position edited in the file goes on air too
            return FixedBeacon(cfg, self.config_path)
        cls = {"twitter": Twitter, "bluesky": Bluesky, "whatsapp": WhatsApp,
               "logger": Logger}[name]
        return cls(cfg)

    def apply_live(self, timeout: float = 30.0) -> "Optional[dict]":
        """Apply the saved file to the running agent (live_apply.py).

        Called from the HTTP side; runs on the agent's own loop, where the
        extensions and their tasks live. None when no agent is running.
        """
        loop = self._agent_loop
        if not self.running or loop is None or getattr(self, "_run_config", None) is None:
            return None

        async def go():
            new = cfg_module.load_config(self.config_path)
            r = await live_apply.apply(self._ext_live, self._run_config, new,
                                       self._build_ext,
                                       aprs_connection._own_queue_now[0])
            self._ext_live = r.pop("current")
            if "telegram" not in self._ext_live:
                self._tg_ext = None
            for k in r["applied"]:
                self._log_both(f"[config] {k}: saved settings applied while running")
            for f in r["failed"]:
                self._log_both(f"[config] not applied, the previous settings run on: {f}")
            return r

        fut = asyncio.run_coroutine_threadsafe(go(), loop)
        return fut.result(timeout)

    async def _agent_main(self) -> None:
        try:
            config = cfg_module.load_config(self.config_path)
        except cfg_module.ConfigError as e:
            # Runs on the agent thread: raising here would kill it silently,
            # leaving the UI showing "Running" with nothing behind it.
            self._log_both(f"[config] {e}")
            self._log_both("[config] Agent not started — fix the config file "
                           "and press Start again.")
            return

        ExtensionRegistry.clear()

        if config["extension_server"]["enabled"]:
            ext_store = ext_server_module.start(config)
        else:
            ext_store = ext_server_module.ConStore()

        # Kept for a live Save (live_apply.py): the loops below hold
        # references into this dict, and the extensions are found by key.
        self._run_config = config
        self._ext_live = {}
        self._tg_ext = None
        for name in live_apply.ORDER:
            cfg = config.get("extensions", {}).get(name, {})
            if cfg.get("enabled"):
                try:
                    ext = self._build_ext(name, cfg)
                    ExtensionRegistry.register(ext)
                    self._ext_live[name] = ext
                except Exception as e:
                    print(f"[{name}] Init failed: {e}", file=sys.stderr)

        server_task = asyncio.create_task(
            aprs_connection.start_server(config, ext_store)
        )

        # Silence watch is always on: detection is cheap, and AI/notification
        # steps degrade gracefully when their configs are missing.
        self.keep_running("silence", lambda: self._silence_watch_loop(config))
        self.keep_running("health", lambda: self._health_loop(config))
        self._log_both("[silence] Silence watch started (first scan in 15m)")

        mon_cfg = config.get("monitor", {})
        if mon_cfg.get("enabled") and config.get("repeater_db_path", "").strip():
            self.keep_running("monitor", lambda: self._monitor_loop(config))
            print("[monitor] Repeater monitor started", file=sys.stderr)
        elif mon_cfg.get("enabled"):
            print("[monitor] WARNING: monitor enabled but repeater_db_path not set", file=sys.stderr)

        sai_cfg = config.get("station_ai", {})
        if sai_cfg.get("enabled"):
            ai_ext = config.get("extensions", {}).get("ai_gateway", {})
            # Station AI reuses the AI Gateway's credentials, so it must be
            # enabled too — matches the silence/propagation ai_ok fix
            # (same reasoning: a provider string alone is not "configured").
            if ai_ext.get("enabled") and (ai_ext.get("provider") or ai_ext.get("base_url")):
                self.keep_running("station-ai",
                                  lambda: self._ai_analysis_loop(config))
                hours = sai_cfg.get("interval_hours", 24)
                print(f"[station-ai] AI analysis started (every {hours}h, first run in 10m)", file=sys.stderr)
            else:
                print("[station-ai] WARNING: station_ai enabled but ai_gateway not configured/enabled", file=sys.stderr)

        await self._stop_event.wait()
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass

        current = asyncio.current_task()
        for task in asyncio.all_tasks():
            if task is not current and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

        print("[agent] stopped.", file=sys.stderr)

    # ── Silence watch: AI assessment + alerting (silence-map phase 4) ────────

    async def _silence_watch_loop(self, config: dict) -> None:
        """Scan for new silence-cell alerts every 5 minutes.

        Each cell alerts once per episode (until it recovers). If the AI
        Gateway is configured, an AI assessment is attached to the cell (shown
        in map popups and stored with history snapshots); if the monitor
        notify channel is configured, an alert message is sent there —
        immediately, or batched into one message every silence_digest_mins.
        """
        mon = config.get("monitor", {})
        channel = mon.get("notify_channel", "")
        digest_mins = max(0, int(mon.get("silence_digest_mins", 0) or 0))
        ai_cfg = config.get("extensions", {}).get("ai_gateway", {})
        # Silence/propagation assessment reuses the AI Gateway's provider
        # config (documented as such), so its "enabled" toggle must be the
        # one master switch that actually stops all auto-triggered AI calls.
        # Previously this only checked whether a provider string was set —
        # "puter" is always present in DEFAULTS, so disabling AI Gateway in
        # the UI silently did NOT stop these calls (confirmed live: 258
        # calls with enabled=false since last restart, burning a fresh
        # Puter key). ai_gateway.enabled is now required.
        ai_ok = bool(ai_cfg.get("enabled")
                    and (ai_cfg.get("provider") or ai_cfg.get("base_url")))

        await asyncio.sleep(900)   # let cadence baselines settle first
        while True:
            # One scan's failure must not end the watch. Before v3.2.99 this
            # body ran bare inside `while True:` with only two narrow try
            # blocks in it, and the task's reference was dropped at creation
            # - so a single exception anywhere else ended silence and
            # propagation watching for the life of the process, in complete
            # silence. It did: 39 hours of it, F-2026-08-31-01.
            try:
                # Each scan, not once: ai_cfg is the running section, which a
                # live Save updates in place (live_apply.py), so switching the
                # AI gateway off in the panel stops these notes without a
                # restart.
                ai_ok = bool(ai_cfg.get("enabled")
                             and (ai_cfg.get("provider") or ai_cfg.get("base_url")))
                # Warm the quake cache off the event loop; _quakes_near() only
                # ever reads it, so no request handler can block on USGS.
                try:
                    await asyncio.get_event_loop().run_in_executor(
                        None, _fetch_quakes)
                except Exception:
                    pass
                # The quake watch walks the registry once per scan while a
                # quake is inside its 3 h. Before the deaf branch below, so a
                # deaf scan can mark the watch interrupted.
                try:
                    await asyncio.get_running_loop().run_in_executor(
                        None, self._quake_watch_scan)
                except Exception as e:
                    self._log_both(f"[quake] watch scan failed: {e}")
                # Off the loop like everything else: this loop runs beside the
                # HTTP handlers, so a synchronous scan here stalls them too.
                cells = await silence_cells_cached(self._station_db, self._sta_db_path)

                # F-35: no feed, no judgement — and no announcements either.
                # Everything below this point either raises an alert or retracts
                # one, and while we cannot hear, a retraction is a false statement.
                # On 2026-08-14 twelve minutes of dead feed produced 28 "cleared",
                # two "[prop] cleared" and five "back on the air" in one second,
                # none of which had happened. Hold every episode exactly as it was.
                deaf_since = self._station_db.deaf_since()
                if deaf_since:
                    if not self._silence_deaf_at:
                        self._silence_deaf_at = deaf_since
                        self._log_both(
                            f"[silence] feed deaf since "
                            f"{time.strftime('%H:%M:%S', time.localtime(deaf_since))}"
                            f" — holding {len(self._silence_active)} episode(s), "
                            f"judging nothing")
                    await asyncio.sleep(300)
                    continue
                if self._silence_deaf_at:
                    self._log_both(
                        f"[silence] feed back after "
                        f"{int(time.time() - self._silence_deaf_at)}s — resuming")
                    self._silence_deaf_at = 0.0

                alerts = {c["cell"]: c for c in cells if c["alert"]}
                for cell, c in alerts.items():
                    self._silence_seen.setdefault(cell, set()).update(
                        c.get("silent_calls") or [])

                opened, cleared = self._silence_episodes(set(alerts), time.time())
                self._note_missing(alerts, time.time())
                for cell in opened:
                    # A copy: the cached cell is shared with the map's requests.
                    c = dict(alerts[cell])
                    c["hazards"] = self._station_db.hazards_in(
                        cell, c.get("since"))
                    note = ""
                    now_ts = time.time()
                    cached = self._silence_note_cache.get(cell)
                    if cached and now_ts - cached[1] < _AI_NOTE_COOLDOWN_S:
                        # Same cell recently assessed and recovered since — the
                        # verdict (power outage / igate failure) is unlikely to
                        # have changed in the meantime, so reuse it instead of
                        # spending another AI call on a cell that's just flapping.
                        note = cached[0]
                        self._log_both(f"[silence] {cell}: reusing cached AI "
                                       f"note (cooldown, "
                                       f"{int((_AI_NOTE_COOLDOWN_S - (now_ts - cached[1])) / 60)}m left)")
                    elif ai_ok:
                        note = await self._silence_note(cell, c, ai_cfg)
                    if note:
                        self._silence_ai_notes[cell] = note
                        self._silence_note_cache[cell] = (note, now_ts)
                    self._log_both(
                        f"[silence] ALERT {cell}: {c['silent']}/{c['baseline']}"
                        f" silent ({c['cause']})")
                    if channel:
                        if digest_mins > 0:
                            self._silence_pending.append((time.time(), c, note))
                        else:
                            try:
                                await self._send_notification(
                                    self._format_silence_msg(c, note),
                                    channel, config)
                            except Exception as e:
                                self._log_both(f"[silence] notification error: {e}")

                # Episode over: below the rule for longer than _SILENCE_HOLD_S
                for cell in cleared:
                    self._log_both(f"[silence] cleared: {cell}")

                if self._missing:
                    self._prune_missing()

                # Prune cooled-down cache entries regardless of alert state, so
                # the dict doesn't grow forever with cells that never re-alert.
                now_ts = time.time()
                for cell in list(self._silence_note_cache):
                    if now_ts - self._silence_note_cache[cell][1] >= _AI_NOTE_COOLDOWN_S:
                        del self._silence_note_cache[cell]

                # Digest mode: flush the queued alerts as one combined message
                if (digest_mins > 0 and self._silence_pending
                        and time.time() - self._silence_last_flush
                        >= digest_mins * 60):
                    msg = self._format_silence_digest(
                        self._silence_pending, digest_mins)
                    self._silence_pending = []
                    self._silence_last_flush = time.time()
                    try:
                        await self._send_notification(msg, channel, config)
                    except Exception as e:
                        self._log_both(f"[silence] digest notification error: {e}")

                # ── Propagation openings (same 5-min cadence) ──
                try:
                    await self._prop_watch(channel, ai_ok, ai_cfg, config)
                except Exception as e:
                    self._log_both(f"[prop] watch error: {e}")
            except Exception as e:
                # Loud, with the traceback, because the whole point is that
                # this was invisible. The watch survives and tries again in
                # five minutes.
                self._log_both(f"[silence] scan failed, watch continues: "
                               f"{type(e).__name__}: {e}")
                self._log_both(traceback.format_exc())


            await asyncio.sleep(300)

    async def _prop_watch(self, channel: str, ai_ok: bool,
                          ai_cfg: dict, config: dict) -> None:
        """Group recent anomalous RF links into opening events.

        One long link is never an event — a single misconfigured GPS can
        fake any distance. An opening needs at least two DIFFERENT senders
        in the same Maidenhead field (of the link midpoints) within the
        last 30 minutes. Alerts once per episode; the episode ends when the
        region has produced no anomalous links for a scan.
        """
        from packet_parser import _latlon_to_locator
        now = time.time()
        recent = [l for l in list(self._station_db._prop_links)
                  if now - l["ts"] < 1800]
        # A link whose own position contradicts its own callsign is dropped
        # before the grouping, not after — the group IS the midpoint of the two
        # positions, so a wrong position does not merely weaken the evidence,
        # it files the link under the wrong field. Two such links could invent
        # an opening in a place neither station has ever been.
        #
        # Only a positive contradiction removes a link. `unknown` stays: it
        # means the prefix is not in the table or the identifier is an APRS
        # object name, and dropping those would silence real openings wherever
        # the table happens to be thin. Consistency is weak evidence, and
        # contradiction is the only direction worth acting on.
        #
        # Measured 2026-08-15: 17% of gate-judged anomalies carry a
        # contradicted position, against 2% of floor-only ones — wrong
        # positions concentrate in exactly the extreme tail that looks most
        # like a discovery.
        kept = []
        for l in recent:
            sp = station_db_module.position_corroboration(
                l.get("call"), l.get("s_lat"), l.get("s_lon"))
            gp = station_db_module.position_corroboration(
                l.get("gate"), l.get("g_lat"), l.get("g_lon"))
            if sp.get("consistent") is False or gp.get("consistent") is False:
                bad = l["call"] if sp.get("consistent") is False else l["gate"]
                self._log_both(
                    f"[prop] {l['call']}->{l['gate']} {l['km']:.0f}km excluded "
                    f"from opening grouping: {bad} reports a position outside "
                    f"its own callsign allocation")
                continue
            # A suspect link - a position jump or a balloon - stays on the map
            # and out of the grouping, as a contradicted position does
            # (F-2026-10-06-02).
            if l.get("suspect"):
                self._log_both(
                    f"[prop] {l['call']}->{l['gate']} {l['km']:.0f}km excluded "
                    f"from opening grouping: suspect ({l['suspect']})")
                continue
            # A gate that measures the same large distance every time is not
            # reporting propagation, it is reporting one fixed coordinate
            # error. Repeated, it supplies its own "second sender" and
            # manufactures an opening: 3 of 245 stored events over 14 days
            # existed only because of one, and one of those carried the same
            # pair three times (F-2026-08-26-03). The test is on the link
            # rather than the gate — a signature gate measuring a DIFFERENT
            # distance has made a real observation.
            if self._station_db.fixed_geometry_link(l.get("gate", ""),
                                                    l.get("km", 0)):
                self._log_both(
                    f"[prop] {l['call']}->{l['gate']} {l['km']:.0f}km excluded "
                    f"from opening grouping: this gate measures the same "
                    f"distance every time, so the link is its own geometry "
                    f"rather than evidence")
                continue
            kept.append(l)
        recent = kept
        groups: dict[str, list] = {}
        for l in recent:
            mid_lat = (l["s_lat"] + l["g_lat"]) / 2
            mid_lon = (l["s_lon"] + l["g_lon"]) / 2
            region = _latlon_to_locator(mid_lat, mid_lon)[:2]
            groups.setdefault(region, []).append(l)

        for region, ls in groups.items():
            # A link flagged only by the 300 km floor, because its gate had no
            # baseline yet, is a measurement — not evidence of a band opening.
            # It stays on the map under its own class; it does not put a
            # notification on somebody's phone. The operator's call, taken with
            # the numbers in F-43 attached: on a freshly restarted process
            # EVERY gate is young, so an opening built out of these would be
            # announcing the restart, not the ionosphere.
            ls = [l for l in ls
                  if (l.get("at_flag") or {}).get("established", True)]
            if not ls:
                continue
            senders = {l["call"].split("-")[0] for l in ls}
            if len(senders) < 2:
                continue                    # single sender = no event
            if region in self._prop_active:
                continue                    # already alerted this episode
            self._prop_active[region] = now
            note = ""
            cached = self._prop_note_cache.get(region)
            if cached and now - cached[1] < _AI_NOTE_COOLDOWN_S:
                # Same region opened, closed and reopened shortly after — the
                # propagation mode (tropo/sporadic-E) hasn't likely changed,
                # so reuse the verdict instead of spending another AI call.
                note = cached[0]
                self._log_both(f"[prop] {region}: reusing cached AI note "
                               f"(cooldown, "
                               f"{int((_AI_NOTE_COOLDOWN_S - (now - cached[1])) / 60)}m left)")
            elif ai_ok:
                try:
                    note = await self._assess_prop(region, ls, ai_cfg)
                except Exception as e:
                    self._log_both(f"[prop] AI assessment failed: {e}")
            if note:
                self._prop_note_cache[region] = (note, now)
                # Attach the note back onto the same dict objects living in
                # station_db's _prop_links deque, so /api/prop (live) shows
                # it too -- otherwise the AI call that generated it (real
                # tokens spent) only ever reached the Telegram/email
                # notification, never the map that prompted the question.
                for l in ls:
                    l["note"] = note
            max_km = max(l["km"] for l in ls)
            self._log_both(f"[prop] OPENING {region}: {len(ls)} links from "
                          f"{len(senders)} senders, max {max_km} km")
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, station_db_module.record_prop_event,
                    self._sta_db_path,
                    {"ts": int(now), "region": region, "note": note,
                     "links": ls})
            except Exception as e:
                self._log_both(f"[prop] history write failed: {e}")
            # Notification is scoped to a region of interest, independent of
            # detection: the map/timeline always show every worldwide
            # opening (already recorded above), but a US↔Western-Europe
            # event is not actionable for an operator who only watches
            # Turkey — pinging them for it just trains them to ignore the
            # channel. Relevant means EITHER end of ANY link in the group
            # falls in the configured grids, so e.g. a South-Africa-to-
            # Turkey opening still notifies (the Turkish gate matches) even
            # though the sender is on another continent.
            notify_grids = config.get("monitor", {}).get(
                "prop_notify_grids", []) or []
            relevant = not notify_grids or any(
                _latlon_to_locator(l["s_lat"], l["s_lon"])[:2] in notify_grids
                or _latlon_to_locator(l["g_lat"], l["g_lon"])[:2] in notify_grids
                for l in ls)
            if channel and relevant:
                try:
                    await self._send_notification(
                        self._format_prop_msg(region, ls, note),
                        channel, config)
                except Exception as e:
                    self._log_both(f"[prop] notification error: {e}")
            elif channel:
                self._log_both(f"[prop] {region} outside prop_notify_grids — "
                               "recorded, not notified")

        # Episode over: region quiet again — allow future re-alerts
        for region in list(self._prop_active):
            if region not in groups:
                del self._prop_active[region]
                self._log_both(f"[prop] cleared: {region}")

        # Prune cooled-down cache entries regardless of alert state
        for region in list(self._prop_note_cache):
            if now - self._prop_note_cache[region][1] >= _AI_NOTE_COOLDOWN_S:
                del self._prop_note_cache[region]

    async def _assess_prop(self, region: str, ls: list,
                           ai_cfg: dict) -> str:
        """Short AI read on an opening: tropo vs sporadic-E vs other."""
        provider = ai_cfg.get("provider", cfg_module.AI_DEFAULT_PROVIDER)
        api_key = cfg_module.resolve_ai_api_key(ai_cfg, provider)
        base_url = self._ai_base_url(provider, ai_cfg.get("base_url", ""))
        model = ai_cfg.get("model", "")
        pairs = "\n".join(
            f"- {l['call']} to {l['gate']}: {l['km']} km" for l in ls[:8])
        prompt = (
            "VHF/UHF radio propagation event on the APRS network.\n"
            f"Maidenhead field: {region}\n"
            f"{len(ls)} unusually long station-to-igate RF links in the last "
            f"30 minutes (normal is under ~150 km):\n{pairs}\n"
            f"UTC time: {time.strftime('%H:%M', time.gmtime())}, "
            f"month: {time.strftime('%B', time.gmtime())}.\n"
            "Assess the most likely mode. Return ONLY valid JSON, no prose:\n"
            '{"cause": "<tropo|sporadic_e|aurora|unknown>", '
            '"confidence": "<low|medium|high>", '
            '"summary": "<one short plain-language sentence>"}'
        )
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self._call_ai_api(provider, base_url, api_key, model,
                                      prompt))
        if not result:
            return ""
        cause = result.get("cause") or "unknown"
        conf = result.get("confidence") or "low"
        summary = (result.get("summary") or "").strip()
        return f"[{cause}/{conf}] {summary}" if summary else f"[{cause}/{conf}]"

    @staticmethod
    def _format_prop_msg(region: str, ls: list, note: str) -> str:
        max_km = max(l["km"] for l in ls)
        senders = len({l["call"].split("-")[0] for l in ls})
        msg = (f"📡 BAND OPENING — {region}\n"
               f"{len(ls)} long RF links from {senders} stations, "
               f"up to {int(max_km)} km\n")
        msg += "\n".join(
            f"{l['call']} ⇄ {l['gate']} · {int(l['km'])} km"
            for l in ls[:6])
        if note:
            msg += f"\nAI: {note}"
        return msg

    def _cell_context(self, c: dict) -> str:
        """Ground truth for the AI: what the silent stations were saying, and
        who in the same cell is still alive. Lets the model tell an expired
        event advisory or a service feed apart from a real infrastructure
        outage — without this it confidently guessed 'power outage' for a
        cluster of closed fire advisories."""
        cell = c["cell"]
        silent = set(c["silent_calls"])
        sil_lines: list[str] = []
        act_lines: list[str] = []
        act_n = 0
        now = time.time()
        for r in list(self._station_db._stations.values()):
            if not r.locator or r.locator[:4].upper() != cell:
                continue
            if r.callsign in silent:
                if len(sil_lines) < 6:
                    cm = (r.comment or "").strip()[:90]
                    sil_lines.append(
                        f"- {r.callsign} ({r.station_type})"
                        + (f": {cm}" if cm else ""))
            elif (now - r.last_seen) < 3600:
                act_n += 1
                if len(act_lines) < 3:
                    act_lines.append(f"- {r.callsign} ({r.station_type})")
        out = ""
        if sil_lines:
            out += ("Silent station details (type, last comment):\n"
                    + "\n".join(sil_lines) + "\n")
        if act_n:
            out += (f"Stations in the same cell still active: {act_n}, e.g.\n"
                    + "\n".join(act_lines) + "\n")
        return out

    def _record_delivery(self, parts: int, acked: int) -> None:
        """One answer settled: count it on today's line and keep 60 days."""
        if parts <= 0:
            return
        day = time.strftime("%Y-%m-%d", time.gmtime())
        row = self._delivery.setdefault(day, [0, 0, 0, 0])
        row[0] += 1
        row[1] += int(acked >= parts)
        row[2] += parts
        row[3] += acked
        for k in sorted(self._delivery)[:-60]:
            del self._delivery[k]
        try:
            station_db_module.save_meta(self._sta_db_path, "gateway_delivery",
                                        json.dumps(self._delivery))
        except Exception as e:
            print(f"[gateway] delivery counts not saved: {e}", file=sys.__stderr__)

    def _record_bridge_event(self, event: str, who: str = "") -> None:
        """One bridge event on today's line, 60 days kept. Saved at most
        every 30 s, so a flood of refused mail is not a flood of writes.
        A refusal also goes on the admin's in-memory list, with who."""
        if event not in _BRIDGE_CARRIED:
            self._bridge_recent.append((int(time.time()), event, str(who or "")[:40]))
        day = time.strftime("%Y-%m-%d", time.gmtime())
        row = self._bridge_events.setdefault(day, {})
        row[event] = row.get(event, 0) + 1
        for k in sorted(self._bridge_events)[:-60]:
            del self._bridge_events[k]
        if time.time() - self._bridge_saved_at >= 30:
            self._save_bridge_events()
        elif not self._bridge_save_due:
            self._bridge_save_due = True
            try:
                asyncio.get_running_loop().call_later(30, self._save_bridge_events)
            except RuntimeError:
                self._save_bridge_events()

    def _save_bridge_events(self) -> None:
        self._bridge_save_due = False
        self._bridge_saved_at = time.time()
        try:
            station_db_module.save_meta(self._sta_db_path, "bridge_events",
                                        json.dumps(self._bridge_events))
        except Exception as e:
            print(f"[bridges] event counts not saved: {e}", file=sys.__stderr__)

    def _bridge_admin(self, days: int = 30) -> dict:
        """The admin panel's view: every day's counts, and the recent
        refusals with who, newest first."""
        cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
        return {"days": {k: v for k, v in sorted(self._bridge_events.items()) if k > cutoff},
                "today": time.strftime("%Y-%m-%d", time.gmtime()),
                "recent": [{"t": t, "event": e, "who": w}
                           for t, e, w in reversed(self._bridge_recent)]}

    def _bridge_summary(self, days: int = 30) -> dict:
        """Event totals over the last `days` UTC days."""
        cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
        tot: dict = {}
        for k, v in self._bridge_events.items():
            if k > cutoff:
                for e, n in v.items():
                    tot[e] = tot.get(e, 0) + n
        return {"days": days, "events": dict(sorted(tot.items())),
                "since": min((k for k in self._bridge_events if k > cutoff), default="")}

    def _delivery_summary(self, days: int = 30) -> dict:
        """Totals over the last `days` UTC days."""
        cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
        rows = [v for k, v in self._delivery.items() if k > cutoff]
        tot = [sum(r[i] for r in rows) for i in range(4)]
        return {"days": days, "answers": tot[0], "acked": tot[1],
                "parts": tot[2], "parts_acked": tot[3],
                "since": min((k for k in self._delivery if k > cutoff), default="")}

    async def _grid_status(self, grid: str) -> dict:
        """What DMWGPT's STATUS answers from: the silence cell of a 4-char
        square (or the alerting cells of a 2-char field) and the quake rings
        near it - the same cached cells and watches the map is drawn from."""
        db = self._station_db
        if db is None:
            return {}
        if db.deaf_since():
            return {"deaf": True}
        cells = await silence_cells_cached(db, self._sta_db_path)
        out: dict = {}
        if len(grid) == 2:
            out["field_alerts"] = [{"cell": c["cell"]} for c in cells
                                   if c.get("alert") and c["cell"].startswith(grid)]
        else:
            c = next((c for c in cells if c["cell"] == grid), None)
            if c is not None:
                out["cell"] = {k: c.get(k) for k in
                               ("baseline", "silent", "alert", "cause")}
                if c.get("alert") and self._silence_active.get(grid):
                    out["cell"]["since"] = int(self._silence_active[grid])
        now = time.time()
        quakes = []
        # A snapshot: _quake_watch_scan adds and drops watches in the
        # executor (F-2026-10-31-04)
        for w in list(self._quake_watches.values()):
            if w.get("alert") not in _PAGER_SHOWN or not w.get("ts"):
                continue
            km = _quake_reaches(w, grid)
            if km is None:
                continue
            r = w.get("result") or {}
            quakes.append({"mag": float(w.get("mag") or 0), "km": km,
                           "hours": (now - w["ts"]) / 3600.0,
                           "measured": bool(r), "k": r.get("k", 0),
                           "n": r.get("n", 0), "unusual": bool(r.get("unusual"))})
        quakes.sort(key=lambda q: -q["mag"])
        out["quakes"] = quakes
        return out

    def _quake_watch_scan(self) -> None:
        """Open a watch for every recent M5.5+ quake, refresh what USGS now
        says about it (magnitude, place, PAGER level), drop it after 24 h, and
        let the registry count. BLOCKING - run in the executor."""
        now = time.time()
        for q in _quake_cache[1]:
            if (q["mag"] < _QUAKE_WATCH_MIN_MAG or not q.get("id")
                    or not (0 <= now - q["ts"] <= _QUAKE_WINDOW_S)):
                continue
            w = self._quake_watches.get(q["id"])
            if w is None:
                w = self._quake_watches[q["id"]] = {
                    "id": q["id"], "first_scan": now}
                if q["mag"] >= 6.5:
                    self._log_both(f"[quake] watching M{q['mag']} "
                                   f"{q['place']}")
            w.update(lat=q["lat"], lon=q["lon"], ts=q["ts"], mag=q["mag"],
                     place=q["place"], depth_km=q.get("depth_km"),
                     alert=q.get("alert"),
                     radius_km=_quake_watch_radius(q["mag"]))
        for k in [k for k, w in self._quake_watches.items()
                  if now - w["ts"] > _QUAKE_WINDOW_S]:
            del self._quake_watches[k]
        self._station_db.quake_watch_scan(list(self._quake_watches.values()),
                                          now)
        dump = _quake_watches_dump(self._quake_watches)
        if dump != self._qw_saved and self._sta_db_path:
            try:
                station_db_module.save_meta(self._sta_db_path,
                                            "quake_watches", dump)
                self._qw_saved = dump
            except Exception as e:
                self._log_both(f"[quake] could not save watches: {e}")

    def _quake_context(self, c: dict) -> str:
        """Earthquake candidates as a prompt fragment. Deliberately phrased
        as evidence, not a conclusion: a quake nearby does not prove it
        caused the silence, and the model should still be able to answer
        'event_expired' or 'igate_failure' when the rest of the picture
        says so.

        F-2026-10-10-01: the Panama M7.7 was matched to EJ88, 266 km away,
        and the note answered "[unknown/low]" from timing alone without
        naming it: the onset block's unknown rule comes first and nothing
        here asked for the quake to be weighed. So each quake now says how
        many of the silent stations had already stopped before it (it cannot
        explain those), and a strong or close one must be named.
        """
        qs = _alert_quakes(c)
        if not qs:
            return ""
        last = []
        db = getattr(self, "_station_db", None)
        for call in c.get("silent_calls") or []:
            r = db._stations.get(call) if db is not None else None
            if r is not None and r.last_seen:
                last.append(r.last_seen)
        lines = []
        strong = None
        for q in qs:
            before = int((c["since"] - q["ts"]) / 60) if c.get("since") else 0
            when = (f"{before} minutes before the silence began"
                    if before >= 0 else f"{-before} minutes after")
            line = f"  - {_fmt_quake(q)}, {when}"
            if last:
                pre = sum(1 for t in last if t < q["ts"])
                line += (f"; {pre} of {len(last)} silent stations had already "
                         f"stopped before it, {len(last) - pre} stopped after")
            lines.append(line)
            if strong is None and (q["mag"] >= _QUAKE_NAME_MAG
                                   or q["dist_km"] <= _QUAKE_NAME_KM):
                strong = q
        out = ("Recent seismic activity near this cell (USGS):\n"
               + "\n".join(lines) + "\n"
               "A quake can cut mains power or damage sites across a wide area, "
               "so it is a candidate cause for the stations that stopped after "
               "it - a power failure it caused is cause power_outage - and no "
               "cause for those that stopped before it.\n")
        if strong is not None:
            out += (f"Whatever cause you answer, name the quake in the summary "
                    f"(M{strong['mag']}, {strong['dist_km']} km) and say "
                    f"whether the timing fits it.\n")
        return out

    @staticmethod
    def _hazard_context(c: dict) -> str:
        """Weather-service warnings as a prompt fragment, phrased as evidence
        (F-2026-11-01-02). Measured, a warning beside a silence is above
        chance and still coincidence about half the time, and the square is
        the office's, not necessarily where the warning applies."""
        hz = c.get("hazards") or []
        if not hz:
            return ""
        lines = "\n".join(f"  - {_fmt_hazard(h, c.get('since'))}"
                          for h in hz[-5:])
        return ("US National Weather Service warnings issued from an office in "
                "this square around the silence:\n" + lines + "\n"
                "Severe storms and floods can cut mains power, so a warning is a "
                "candidate cause (power_outage) - not proof: measured, about half "
                "of such matches are coincidence, and the warned counties may lie "
                "outside this square. Name the warning in the summary if you "
                "give it weight.\n")

    def _silence_episodes(self, alerting: set, now: float
                          ) -> "tuple[list, list]":
        """Open and close alert episodes; returns (opened, cleared) cells.

        A cell meeting the rule waits _SILENCE_CONFIRM_S, alerting on every
        scan, before its episode opens - dated from when it first met the
        rule. An open episode outlives a dip below the rule for up to
        _SILENCE_HOLD_S; coming back within that continues it. Pure state, no
        I/O, so the rule can be driven with a fake clock
        (tools/check_silence_episodes.py).
        """
        opened, cleared = [], []
        for cell in list(self._silence_pending_since):
            if cell not in alerting:
                del self._silence_pending_since[cell]
                if cell not in self._silence_active:
                    self._silence_seen.pop(cell, None)
        for cell in alerting:
            self._silence_dip.pop(cell, None)
            if cell in self._silence_active:
                continue
            first = self._silence_pending_since.setdefault(cell, now)
            if now - first < _SILENCE_CONFIRM_S:
                continue
            del self._silence_pending_since[cell]
            self._silence_active[cell] = first
            opened.append(cell)
        for cell in list(self._silence_active):
            if cell in alerting:
                continue
            dip = self._silence_dip.setdefault(cell, now)
            if now - dip < _SILENCE_HOLD_S:
                continue
            del self._silence_active[cell]
            self._silence_dip.pop(cell, None)
            self._silence_ai_notes.pop(cell, None)
            self._silence_seen.pop(cell, None)
            cleared.append(cell)
        return opened, cleared

    def _onset_context(self, c: dict) -> str:
        """When the stations fell silent, stated as facts for the model.

        v3.2.12 measured the spread because the note claimed "simultaneously"
        without checking (F-2026-08-12-01). It then told the model that a wide
        spread rules out one power event, and 98.8 % of notes over two weeks
        repeated it. It does not rule it out: after a mains
        failure, stations on UPS, battery or solar stop later than the
        unprotected ones, minutes to hours apart (F-2026-10-05-03, corrected).
        So the spread, the opening and the returns are given as facts, with
        what each can and cannot show, and the verdict is left to the reading.
        Measured from last packets (onset_facts), not last packet + threshold.
        """
        calls = c.get("silent_calls") or []
        try:
            f = self._station_db.onset_facts(calls)
        except Exception:
            return ""
        if f["n"] < 2:
            return ""
        spread = f["spread_s"]
        if spread < 120:
            human, reading = f"{spread} seconds", (
                "essentially simultaneous - consistent with one shared path or "
                "supply failing at once")
        elif spread < 1800:
            human, reading = f"{spread // 60} minutes", (
                "close together - a shared cause is plausible")
        else:
            human = (f"{spread // 3600} hours {(spread % 3600) // 60} minutes"
                     if spread >= 3600 else f"{spread // 60} minutes")
            # Both readings, with equal weight. The first wording argued
            # against an outage and 98.8 % of notes said "unknown"; the
            # second listed backup devices one by one and 73 % said
            # "power_outage" (F-2026-10-06-04). Timing alone decides neither.
            reading = (
                "spread out. Timing alone fits two readings equally: stations "
                "dropping out one by one for their own reasons, or one mains "
                "failure where stations on backup power last longer than the "
                "rest")
        out = (f"Last packets of the silent stations span {human} from first "
               f"to last: {reading}.\n"
               f"{f['opening']} of {f['n']} stopped within "
               f"{max(1, f['window_s'] // 60)} minutes of the first. One mains "
               f"failure stops every station without backup power at once; a "
               f"lone first drop fits drop-outs, or a cell where every station "
               f"has backup power.\n")
        back = sorted(self._silence_seen.get(c.get("cell", ""), set()) - set(calls))
        if back:
            out += (f"{len(back)} station(s) came back while this alert ran "
                    f"({', '.join(back[:5])}): that fits drop-outs, but power "
                    f"coming back, or backup power recovering, does the same.\n")
        # F-2026-10-06-04, probed 2026-10-08: with 6 of 8 stopping inside 15
        # min, 2 trailing 3 h later and none back - one mains failure with
        # backup power trailing - the note still answered "unknown": the
        # model was asked to decide whether the facts "point the same way"
        # and read a 3 h spread as mixed. Whether they do is decided here.
        agree = (f["opening"] >= max(3, -(-2 * f["n"] // 3)) and not back)
        if spread >= 1800 and agree:
            out += (f"Here they point the same way: {f['opening']} of {f['n']} "
                    f"stopped together and none came back - the shape of one "
                    f"mains failure, with the stations on backup power "
                    f"trailing. That is not mixed timing.\n")
        elif spread >= 1800:
            out += ("Weigh the spread, the opening, the returns and the gates "
                    "together. Unless they point the same way, answer cause "
                    "\"unknown\" rather than choose power_outage or a drop-out "
                    "from timing alone.\n")
        return out

    def _history_context(self, c: dict) -> str:
        """What this cell has looked like before now.

        Without it the note diagnosed a fortnight-old condition as a fresh
        event, at high confidence, and sent that to the operator's phone.
        """
        try:
            h = station_db_module.cell_silence_history(
                self._sta_db_path, c["cell"], limit=1)
        except Exception:
            return ""
        snaps = h.get("snapshots") or 0
        if not snaps:
            return ("No earlier snapshots stored for this cell: as far as the "
                    "record goes, this is new.\n")
        alerting = h.get("alerting_snapshots") or 0
        seen = (h.get("per_station") or {})
        repeat = [k for k in (c.get("silent_calls") or [])
                  if seen.get(k, 0) >= max(3, snaps // 2)]
        line = (f"This cell has {snaps} stored snapshots, {alerting} of them "
                f"alerting.\n")
        if snaps and alerting == snaps:
            line += ("It has been alerting in EVERY stored snapshot, so this "
                     "state is its normal rather than a change.\n")
        if repeat:
            line += (f"These stations are silent in at least half of those "
                     f"snapshots and are chronically absent rather than newly "
                     f"lost: {', '.join(repeat[:8])}.\n")
        return line

    async def _silence_note(self, cell: str, c: dict, ai_cfg: dict) -> str:
        """One AI note for a silence alert, and how long it took, either way.

        The timeout is to be set from a measurement (AUDIT-2026-09-15 item
        10), and until v3.2.134 only failures reached the journal: 28 since
        2026-08-21, 27 of them inside three hours on the evening of
        2026-09-14. How close an ordinary answer comes to the 20 s limit was
        recorded nowhere, so there was nothing to set it from.

        The monitor loop awaits this, one alert after another, so every
        second spent here is a second the next alert in the same pass waits
        for its notification. A longer timeout is not free.
        """
        t0 = time.monotonic()
        try:
            note = await self._assess_silence(c, ai_cfg)
        except Exception as e:
            self._log_both(f"[silence] AI assessment failed after "
                           f"{time.monotonic() - t0:.1f} s: {e}")
            return ""
        self._log_both(f"[silence] AI note for {cell} in "
                       f"{time.monotonic() - t0:.1f} s"
                       + ("" if note else ", empty"))
        return note

    async def _assess_silence(self, c: dict, ai_cfg: dict) -> str:
        """Ask the AI Gateway to interpret a silence cluster. Returns a short
        note like "[power_outage/high] …summary…" or "" on failure."""
        provider = ai_cfg.get("provider", cfg_module.AI_DEFAULT_PROVIDER)
        api_key  = cfg_module.resolve_ai_api_key(ai_cfg, provider)
        base_url = self._ai_base_url(provider, ai_cfg.get("base_url", ""))
        model    = ai_cfg.get("model", "")

        mins = ""
        if c.get("since"):
            mins = f"Silence began ~{max(0, int(time.time() - c['since']) // 60)} minutes ago.\n"
        if c["cause"] == "igate":
            pre = "all silent stations shared one igate which is itself silent"
        elif c["cause"] == "shared_gate":
            pre = (f"all silent stations arrived through one gate "
                   f"({c.get('shared_gate') or 'unknown'}) that this agent "
                   f"cannot see — it never beacons, so its own silence cannot "
                   f"be confirmed. One shared path failing explains this "
                   f"better than a regional outage")
        else:
            pre = "multiple igates involved — infrastructure/power outage possible"
        # Off the loop: this reads silence_history, and a lock wait long
        # enough to outlast the registry flush would otherwise stall every
        # request while it waits (tools/check_db_lock.py).
        history = await asyncio.get_running_loop().run_in_executor(
            None, self._history_context, c)
        prompt = (
            "APRS network silence event.\n"
            f"Maidenhead grid cell: {c['cell']}\n"
            f"{c['silent']} of {c['baseline']} recently-active stations are "
            f"silent (ratio {c['ratio']}).\n"
            f"Preliminary signal: {pre}.\n"
            f"Silent stations: {', '.join(c['silent_calls'][:10])}\n"
            f"{mins}"
            f"{self._onset_context(c)}"
            f"{history}"
            f"{self._cell_context(c)}\n"
            f"{self._quake_context(c)}"
            f"{self._hazard_context(c)}"
            "Consider that some APRS 'stations' are event advisory objects "
            "(incidents, fire warnings, markers) published by services — "
            "those expire by design when the event closes, which is not an "
            "outage.\n"
            "Assess the most likely cause. Return ONLY valid JSON, no prose:\n"
            '{"cause": "<power_outage|igate_failure|maintenance|propagation'
            '|event_expired|unknown>", '
            '"confidence": "<low|medium|high>", '
            '"summary": "<one short plain-language sentence>"}'
        )
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self._call_ai_api(provider, base_url, api_key, model, prompt)
        )
        if not result:
            return ""
        cause = result.get("cause") or "unknown"
        conf = result.get("confidence") or "low"
        summary = (result.get("summary") or "").strip()
        return f"[{cause}/{conf}] {summary}" if summary else f"[{cause}/{conf}]"

    @staticmethod
    def _ai_base_url(provider: str, base_url: str) -> str:
        base_url = (base_url or "").rstrip("/")
        # Anthropic's entry is the host only: a different API shape, see
        # _call_ai_api, where "/v1/messages" is appended.
        return base_url or cfg_module.AI_PROVIDER_URLS.get(provider, "").rstrip("/")

    @staticmethod
    def _format_silence_msg(c: dict, note: str) -> str:
        # A shared gate is a yellow event, not a red one: it says one path
        # went away, which is a smaller claim than a region losing power and
        # is what the evidence usually supports.
        if c["cause"] == "igate":
            icon, cause = "🟡", "IGate failure"
        elif c["cause"] == "shared_gate":
            icon = "🟡"
            cause = (f"One shared gate ({c.get('shared_gate') or '?'}) — "
                     f"not visible to this agent, so its own state is unknown")
        else:
            icon, cause = "🔴", "Regional silence — possible outage"
        msg = (f"{icon} SILENCE ALERT — {c['cell']}\n"
               f"{c['silent']} of {c['baseline']} stations silent "
               f"({int(c['ratio'] * 100)}%)\n{cause}\n"
               f"Stations: {', '.join(c['silent_calls'][:8])}")
        for q in _alert_quakes(c):
            msg += f"\n🌍 {_fmt_quake(q)}"
        for h in (c.get("hazards") or [])[-3:]:
            msg += f"\n⛈ {_fmt_hazard(h, c.get('since'))}"
        if note:
            msg += f"\nAI: {note}"
        return msg

    @staticmethod
    def _format_silence_digest(pending: list, digest_mins: int) -> str:
        """One combined notification for all alerts queued since the last
        flush. Telegram caps messages at 4096 chars — stop adding lines
        before that and summarise the rest."""
        head = (f"🔕 SILENCE DIGEST — {len(pending)} new alert"
                f"{'s' if len(pending) != 1 else ''} in the last "
                f"{digest_mins} min")
        lines = []
        for ts, c, note in pending:
            shared = c["cause"] in ("igate", "shared_gate")
            icon = "🟡" if shared else "🔴"
            hhmm = time.strftime("%H:%M", time.localtime(ts))
            tag = (" (igate)" if c["cause"] == "igate"
                   else " (one shared gate)" if c["cause"] == "shared_gate"
                   else "")
            line = (f"{icon} {hhmm} {c['cell']} — {c['silent']}/"
                    f"{c['baseline']} silent{tag}")
            # The strongest candidate only: a digest can carry a dozen cells.
            # The host sends digests, and until F-2026-10-10-01 they carried
            # no quake at all - an M7.7 266 km from EJ88 reached the map
            # popup and nothing the operator's phone showed.
            qs = _alert_quakes(c)
            if qs:
                line += f"\n   🌍 {_fmt_quake(qs[0])}"
                if len(qs) > 1:
                    line += f" (+{len(qs) - 1} more)"
            hz = c.get("hazards") or []
            if hz:
                line += f"\n   ⛈ {_fmt_hazard(hz[-1], c.get('since'))}"
                if len(hz) > 1:
                    line += f" (+{len(hz) - 1} more)"
            if note:
                line += f"\n   AI: {note}"
            lines.append(line)
        msg = head
        shown = 0
        for line in lines:
            if len(msg) + len(line) + 1 > 3900:
                break
            msg += "\n" + line
            shown += 1
        if shown < len(lines):
            msg += f"\n… and {len(lines) - shown} more"
        return msg

    # ── Repeater monitor ──────────────────────────────────────────────────────

    async def _monitor_loop(self, config: dict) -> None:
        mon = config.get("monitor", {})
        interval = max(1, int(mon.get("check_interval_mins", 10))) * 60
        watch_raw = mon.get("watch_callsigns", [])
        watch = set(w.strip().upper().split("-")[0] for w in watch_raw if w.strip())
        channel = mon.get("notify_channel", "telegram")

        # First sleep lets the agent fill in some stations before first check
        await asyncio.sleep(min(interval, 120))

        while True:
            transitions = self._station_db.check_transitions(watch_filter=watch or None)
            for rec, event in transitions:
                msg = self._format_monitor_msg(rec, event)
                print(f"[monitor] {event.upper()} → {rec.callsign}", file=sys.stderr)
                try:
                    await self._send_notification(msg, channel, config)
                except Exception as e:
                    print(f"[monitor] notification error: {e}", file=sys.stderr)
            await asyncio.sleep(interval)

    @staticmethod
    def _format_monitor_msg(rec: "object", event: str) -> str:
        icon = "🟢" if event == "online" else "🔴"
        loc = ", ".join(p for p in [rec.city, rec.district, rec.ta_region] if p)
        freq = f"{rec.freq_mhz:.4f} MHz" if rec.freq_mhz else ""
        tone = f" T{rec.tone_hz}" if rec.tone_hz else ""
        parts = [p for p in [loc, freq + tone, rec.mode] if p]
        detail = " · ".join(parts) if parts else ""
        ago = ""
        if event == "offline" and rec.last_seen_ago_s is not None:
            h = rec.last_seen_ago_s // 3600
            m = (rec.last_seen_ago_s % 3600) // 60
            ago = f" (last heard {h}h {m:02d}m ago)" if h else f" (last heard {m}m ago)"
        return f"{icon} {rec.callsign} is now {event.upper()}{ago}\n{detail}"

    # ── AI station analysis ───────────────────────────────────────────────────

    async def _ai_analysis_loop(self, config: dict) -> None:
        sai = config.get("station_ai", {})
        interval = max(1, int(sai.get("interval_hours", 24))) * 3600
        max_batch = max(1, int(sai.get("max_batch", 20)))
        ai_cfg = config.get("extensions", {}).get("ai_gateway", {})

        # Initial delay: let the agent accumulate stations first
        await asyncio.sleep(600)

        while True:
            batch = self._station_db.get_unanalyzed(max_batch)
            if batch:
                print(f"[station-ai] Analysing {len(batch)} station(s)…", file=sys.stderr)
                for rec in batch:
                    try:
                        await self._analyze_one(rec, ai_cfg)
                    except Exception as e:
                        print(f"[station-ai] {rec.callsign}: {e}", file=sys.stderr)
                        rec.ai_analyzed = True  # don't retry on error this session
                    await asyncio.sleep(2)      # polite gap between requests
            await asyncio.sleep(interval)

    # Keywords that suggest the comment carries real station/operational info.
    _OPERATIONAL_RE = re.compile(
        r'(?i)(MHz|Hz|CTCSS|EchoLink|TRAC|dernek|club|kulüb|AKRAD|igate|digi'
        r'|echolink|gateway|beacon|aprs|relay|http|\.net|\.org|\.com)',
    )
    # Patterns that indicate a transient/greeting message — skip AI for these.
    _GREETING_RE = re.compile(
        r'(?i)(kutlu|kutlar|bayram|happy|merry|year|yılbaşı|yeni yıl'
        r'|sevgililer|anneler|babalar|eid|ramazan|merry|good luck)',
    )

    async def _analyze_one(self, rec: "object", ai_cfg: dict) -> None:
        comment = rec.comment.strip()
        # Skip transient greetings or comments with no operational content.
        if self._GREETING_RE.search(comment) and not self._OPERATIONAL_RE.search(comment):
            print(f"[station-ai] {rec.callsign}: skipped (greeting/seasonal)", file=sys.stderr)
            rec.ai_analyzed = True
            return

        provider  = ai_cfg.get("provider", cfg_module.AI_DEFAULT_PROVIDER)
        api_key   = cfg_module.resolve_ai_api_key(ai_cfg, provider)
        base_url  = self._ai_base_url(provider, ai_cfg.get("base_url", ""))
        model     = ai_cfg.get("model", "")

        prompt = (
            f"Station callsign: {rec.callsign}\n"
            f"APRS comment: {comment[:300]}\n\n"
            "Extract the following from the APRS comment above and return ONLY valid JSON "
            "with no prose or markdown:\n"
            '{"org": "<organization or club name, null if not found>", '
            '"description": "<one-sentence description of this station, null if not found>"}'
        )

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self._call_ai_api(provider, base_url, api_key, model, prompt)
        )
        rec.ai_analyzed = True
        if result:
            rec.ai_org = station_db_module.clean_ai_org(result.get("org"))
            rec.ai_description = station_db_module.clean_ai_description(
                result.get("description"))
            self._station_db.slim_mark(rec)     # ai_org is on the map row
            if rec.ai_org or rec.ai_description:
                print(
                    f"[station-ai] {rec.callsign}: org={rec.ai_org!r} desc={rec.ai_description!r}",
                    file=sys.stderr
                )

    def _call_ai_api(self, provider: str, base_url: str, api_key: str,
                     model: str, prompt: str) -> "dict | None":
        # Counts attempts, not successes: quota-wise a request that reaches
        # the provider is spent whether or not the JSON parses.
        self._ai_calls += 1
        import urllib.request, json as _json

        system_msg = ("You extract structured data from APRS beacon text. "
                      "Return ONLY valid JSON, no prose.")

        if provider == "anthropic":
            # Anthropic's Messages API is not OpenAI-compatible: different
            # endpoint, auth header, and request/response shape.
            url = base_url.rstrip("/") + "/v1/messages"
            payload = {
                "model": model or cfg_module.AI_PROVIDER_MODELS["anthropic"],
                "max_tokens": 120,
                "system": system_msg,
                "messages": [{"role": "user", "content": prompt}],
            }
            headers = {"Content-Type": "application/json",
                       "anthropic-version": "2023-06-01"}
            if api_key:
                headers["x-api-key"] = api_key
            req = urllib.request.Request(
                url, data=_json.dumps(payload).encode(), headers=headers)
            # 45 s: a free tier answers in 4-17 s and sometimes slower;
            # these notes run in the background, nobody is waiting
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = _json.loads(resp.read())
            text = "".join(
                block.get("text", "") for block in data.get("content", [])
                if block.get("type") == "text")
        else:
            model = model or cfg_module.AI_PROVIDER_MODELS.get(provider, "")
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0,
            }
            # The output limit under the provider's own name, and the switch
            # that keeps a reasoning model from spending it all on thinking
            # and returning no JSON - silently, an empty answer is no error.
            payload.update(cfg_module.ai_request_params(provider, model, 120))
            url = base_url.rstrip("/") + "/chat/completions"

            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            req = urllib.request.Request(
                url, data=_json.dumps(payload).encode(), headers=headers
            )
            # 45 s: a free tier answers in 4-17 s and sometimes slower;
            # these notes run in the background, nobody is waiting
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = _json.loads(resp.read())

            text = (data.get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", ""))

        text = text.strip()
        # Strip markdown code fences if present
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        try:
            return _json.loads(text)
        except Exception:
            return None

    def _note_missing(self, alerts: dict, now: float) -> None:
        """Every station silent in a cell whose episode is open goes on the
        missing list, kept with the date it was first put there.

        Only the cell's silent stations at the scan where the episode opened
        used to be added; one falling silent later in the same episode was
        never listed, and left the map with nothing anywhere when the cell
        dropped below the rule - 461 stations in the week to 2026-10-31
        (F-2026-10-31-05). A cell still waiting out _SILENCE_CONFIRM_S adds
        nobody, as before.
        """
        for cell, c in alerts.items():
            if cell not in self._silence_active:
                continue
            for call in c.get("silent_calls") or ():
                self._missing.setdefault(call, {"cell": cell, "flagged": now})

    def _prune_missing(self) -> None:
        """A station leaves the missing list only by being heard again -
        independent of whether its cell is still alerting."""
        try:
            state = self._station_db.silence_state(list(self._missing))
        except Exception as e:
            # Not knowing is not hearing: an empty answer here read as every
            # station gone from the registry, emptied the list and logged a
            # "back on the air" for each (F-2026-10-31-02)
            self._log_both(f"[silence] missing list not checked: {e}")
            return
        for call in list(self._missing):
            if _heard_again(state.get(call)):
                del self._missing[call]
                self._log_both(f"[silence] back on the air: {call}")

    @staticmethod
    async def _send_notification(msg: str, channel: str, config: dict) -> None:
        loop = asyncio.get_event_loop()
        if channel == "telegram":
            tg = config.get("extensions", {}).get("telegram", {})
            token = tg.get("bot_token", "")
            chat_id = str(tg.get("chat_id", ""))
            if not token or not chat_id:
                print("[monitor] Telegram not configured — cannot send notification", file=sys.stderr)
                return
            import urllib.request, urllib.parse, json as _json
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            payload = _json.dumps({"chat_id": chat_id, "text": msg}).encode()
            req = urllib.request.Request(url, data=payload,
                                         headers={"Content-Type": "application/json"})
            await loop.run_in_executor(None, lambda: urllib.request.urlopen(req, timeout=10))
            # AUDIT-2026-10-08 F7: a send that worked left no trace, so
            # whether an alert reached anyone could not be checked afterwards.
            print(f"[notify] telegram: sent, {len(msg)} chars: "
                  f"{msg.splitlines()[0][:70] if msg else ''}", file=sys.__stderr__)
        elif channel == "smtp":
            smtp_cfg = config.get("extensions", {}).get("smtp", {})
            server_port = smtp_cfg.get("smtp_server", "")
            username = smtp_cfg.get("smtp_username", "")
            password = smtp_cfg.get("smtp_password", "")
            from extensions.smtp_ext import sender_addresses
            from_email, envelope_from = sender_addresses(smtp_cfg)
            recipients = smtp_cfg.get("allowed_receiver_emails", [])
            if not server_port or not recipients:
                print("[monitor] SMTP not configured — cannot send notification", file=sys.stderr)
                return
            host, _, port_str = server_port.rpartition(":")
            if not host or not port_str.isdigit():
                # Without a port the host came out empty and smtplib failed
                # with "please run connect() first" (F-2026-10-31-04)
                print(f"[monitor] Invalid smtp_server '{server_port}'. "
                      f"Use 'host:port'", file=sys.stderr)
                return
            port = int(port_str)
            import smtplib, email.mime.text as _mt
            mime = _mt.MIMEText(msg, "plain", "utf-8")
            mime["Subject"] = f"APRS Monitor: {msg.splitlines()[0]}"
            mime["From"] = from_email
            mime["To"] = ", ".join(recipients)
            def _send():
                with smtplib.SMTP(host, port, timeout=10) as s:
                    s.starttls()
                    if username:
                        s.login(username, password)
                    s.sendmail(envelope_from, recipients, mime.as_string())
            await loop.run_in_executor(None, _send)
            print(f"[notify] smtp: sent to {len(recipients)} recipient(s), "
                  f"{len(msg)} chars: {msg.splitlines()[0][:70] if msg else ''}",
                  file=sys.__stderr__)

    def _build_channel_map(self, config: dict) -> dict[str, str]:
        """Map callsigns to the bridge they belong to, so each message can be
        labelled AI / Telegram / WhatsApp / Email / …

        Both sides are covered: the addressee that triggers an extension
        (incoming) and the callsign an extension sends from (outgoing).
        """
        ext = config.get("extensions", {})
        m: dict[str, str] = {}

        def add(names, label: str) -> None:
            for n in names or []:
                n = str(n).strip().upper()
                if n and n != "N0CALL":
                    m.setdefault(n, label)

        ai = ext.get("ai_gateway", {})
        add([ai.get("callsign", "")] + list(ai.get("trigger_aliases", [])), "AI")
        tg = ext.get("telegram", {})
        add([tg.get("from_callsign", "")] + list(tg.get("allowed_recepients", [])),
            "Telegram")
        wa = ext.get("whatsapp", {})
        add([wa.get("from_callsign", "")] + list(wa.get("allowed_recepients", [])),
            "WhatsApp")
        im = ext.get("imap", {})
        add([im.get("from_callsign", "")], "Email")
        sm = ext.get("smtp", {})
        # smtp spells it "recipients"; the other extensions use "recepients"
        add(list(sm.get("allowed_recipients", []))
            + list(sm.get("allowed_recepients", [])), "Email")
        add(list(ext.get("twitter", {}).get("allowed_recepients", [])), "Twitter")
        add(list(ext.get("bluesky", {}).get("allowed_recepients", [])), "Bluesky")
        return m

    def _msg_kept(self, msg: dict) -> bool:
        """Is this message worth storing past the ring's twelve minutes?

        Two scopes, and both were measured on the live feed before being
        chosen (2026-09-01, 400 messages spanning 12.0 minutes):

        - **the gateway's own conversation** — 0 of those 400, about 20 a day,
          140 KB over the retention window. It is the service's own record and
          is kept unconditionally.
        - **anything touching the operator's station filter** — 7 of those 400
          (1.75%), about 840 a day, 6 MB over the window.

        Everything else is other people's traffic: 48,000 messages a day, 336
        MB over the window, and a searchable archive of third parties'
        messages is a different object from a map of their positions. It is
        not stored, and that is a decision about more than disk.
        """
        # A bridge's traffic (Telegram, e-mail, ...) is the operator's own
        # service record, like the gateway's: kept whoever is on the other end
        if (msg.get("channel") or "APRS") not in ("APRS", "AI"):
            return True
        names, stems = self._msg_scope()
        who = ((msg.get("from") or "") + " " + (msg.get("to") or "")).upper()
        for n in names:
            if n in who:
                return True
        frm = (msg.get("from") or "").upper()
        to = (msg.get("to") or "").upper()
        for stem, wild in stems:
            for call in (frm, to):
                if not call.startswith(stem):
                    continue
                # A wildcard is a prefix, and a prefix catches things that are
                # not stations. "TA*" means Turkish stations and also matched
                # TACTICAL, an American group addressee — one row of it was
                # archived on the day this shipped (F-2026-09-06-02). An exact
                # entry is left alone: naming an identifier is meaning it.
                if wild and not looks_like_callsign(call):
                    continue
                return True
        return False

    # The scope is derived from the config, and this runs once per message on
    # a feed that carries 33 messages a minute. get_config() re-reads and
    # re-parses the 18 KB TOML from disk every call, so asking it per message
    # would put a file read on the ingest path — the one path F-35 is about.
    # Cached for five seconds, the same interval and the same reason as the
    # AI gateway's _live_config().
    _MSG_SCOPE_TTL_S = 5.0

    def _msg_scope(self) -> "tuple[set, list]":
        now = time.time()
        cached = getattr(self, "_msg_scope_cache", None)
        if cached is not None and now - cached[0] < self._MSG_SCOPE_TTL_S:
            return cached[1], cached[2]
        cfg = self.get_config()
        gw = cfg.get("extensions", {}).get("ai_gateway", {})
        names = {str(gw.get("callsign", "")).upper()}
        names.update(str(a).upper() for a in gw.get("trigger_aliases", []) or [])
        names.discard("")
        stems = []
        for pat in cfg.get("allowed_callsigns", []) or []:
            p = str(pat).upper().strip()
            # A bare "*" would keep the whole world feed. The row cap in
            # station_db bounds that anyway, but not wanting it is the point.
            if not p or p == "*":
                continue
            wild = p.endswith("*")
            stem = p[:-1] if wild else p
            if stem:
                stems.append((stem, wild))
        self._msg_scope_cache = (now, names, stems)
        return names, stems

    def _track_messages(self, text: str) -> list:
        """Pull APRS messages out of the log stream and store them.

        Incoming messages come from the logger lines; outgoing ones from the
        send loop's '-->' lines, because APRS-IS never echoes our own traffic
        back to us. Returns the newly stored messages (for the WebSocket push).
        """
        new = []
        for direction, raws in (("rx", _SRC_LINE_RE.findall(text)),
                                ("tx", _TX_LINE_RE.findall(text))):
            for raw in raws:
                msg = parse_message(raw)
                # ack/rej and telemetry definitions are machine chatter
                if not msg or msg["kind"] not in ("msg", "bulletin"):
                    continue
                key = (msg["from"], msg["to"], msg["text"], msg["msg_id"])
                last = self._msg_seen.get(key)
                if last is not None and msg["ts"] - last < _MSG_DEDUP_S:
                    continue          # same message gated via another igate
                self._msg_seen[key] = msg["ts"]
                if len(self._msg_seen) > 4 * _MSG_BUFFER:
                    cutoff = msg["ts"] - _MSG_DEDUP_S
                    self._msg_seen = {k: v for k, v in self._msg_seen.items()
                                      if v >= cutoff}
                msg["dir"] = direction
                who = msg["to"] if direction == "rx" else msg["from"]
                msg["channel"] = self._channel_map.get(who.upper(), "APRS")
                mark_unanswered(msg)
                self._messages.append(msg)
                if self._msg_kept(msg):
                    self._msg_pending.append(msg)
                new.append(msg)
        return new

    def _ingest_line(self, raw_line: str, own: bool = False) -> None:
        """One packet into the registry; its failure stays with that packet.

        F-2026-10-07-04: v3.2.158 raised on the first gated packet, and the
        exception ended broadcast_logs - the task that feeds every packet to
        the registry, the map and the stats - seconds after each start. The
        agent stayed connected and counted nothing for four hours. Each kind
        of failure goes to the journal with its traceback the first time,
        then is counted, so a fault is loud once and never fatal.
        """
        try:
            self._station_db.ingest(raw_line, own=own)
        except Exception as e:
            key = type(e).__name__
            n = self._ingest_errors.get(key, 0) + 1
            self._ingest_errors[key] = n
            if n == 1 or n % 10000 == 0:
                print(f"[station-db] ingest failed ({key} x{n}): {e} | "
                      f"{raw_line[:160]}\n{traceback.format_exc()}",
                      file=sys.__stderr__)

    def _track_stations(self, text: str) -> None:
        now = time.time()
        for raw_line in _SRC_LINE_RE.findall(text):
            self._ingest_line(raw_line)
        # The agent's own beacon never comes back through APRS-IS, so feed it
        # into the registry from the outbound log line (map-only, no counters).
        for raw_line in _OWN_BEACON_RE.findall(text):
            self._ingest_line(raw_line, own=True)
        for call in _SRC_CALL_RE.findall(text):
            self._pkt_count += 1
            if call not in self._seen_calls:
                self._seen_calls.add(call)
                self._unique_count += 1
            base = call.split("-")[0]
            if base not in self._seen_base_calls:
                self._seen_base_calls.add(base)
                self._unique_calls += 1
            entry = self._stations.get(call)
            if entry:
                entry[0] = now
                entry[1] += 1
                self._stations.move_to_end(call)
            else:
                if len(self._stations) >= _MAX_STATIONS:
                    self._stations.popitem(last=False)  # drop least recently heard chip
                self._stations[call] = [now, 1]

    def _count_log_lines(self, text: str) -> None:
        """Tally AI RX/TX and error log lines for the persistent stat counters."""
        for line in text.split("\n"):
            if not line:
                continue
            if "[ai-gateway] RX" in line:
                self._ai_rx += 1
            elif "[ai-gateway] TX" in line:
                self._ai_tx += 1
            elif _AIRESP_MARK in line:
                continue
            elif line.startswith(_PKT_MARK):
                # A packet is somebody else's text, not a log line about this
                # process. "error", "fail" and "fatal" appear in station
                # comments and messages, and every one of them was raising the
                # operator's error counter: 337 shown against 65 real log
                # lines over one uptime, measured 2026-09-07.
                continue
            elif _AIERR_RE.search(line) or _ERR_RE.search(line):
                self._err_count += 1

    def _stats_payload(self) -> dict:
        now = time.time()
        recent = list(self._stations.items())[-12:]  # 12 most recently heard
        recent.reverse()
        return {
            "type": "stats",
            "running": self.running,
            "uptime": int(now - self._started_at) if self.running and self._started_at else 0,
            "uptime_total": int(self.lifelong_uptime()),
            "packets": self._pkt_count,
            # Named for what it is. "unique" is this run; the registry is
            # what is on record, and the bar used to show only the first
            # under a label that read as the second.
            "unique": self._unique_count,
            "unique_calls": self._unique_calls,
            "registry": self._station_db.count(),
            # Every station ever tracked, pruned ones included: the number
            # the bar showed as "Registry" before stations unheard for 30
            # days started leaving it (F-2026-12-03-04).
            "stations_ever": self._station_db.count_ever(),
            "received": self._ai_rx,
            "sent": self._ai_tx,
            "errors": self._err_count,
            "stations": [
                {"c": call, "t": int(now - ts), "n": count}
                for call, (ts, count) in recent
            ],
        }

    def _drain_msg_lines(self) -> str:
        """Everything written to the message copy since the last call."""
        out = []
        dq = getattr(self, "_msg_lines", None)
        while dq:
            try:
                out.append(dq.popleft())
            except IndexError:
                break
        return re.sub(r"\x1b\[[0-9;]*m", "", "".join(out))

    async def broadcast_logs(self) -> None:
        while True:
            self._beat = time.time()
            messages = []
            try:
                while True:
                    messages.append(self._log_queue.get_nowait())
            except queue.Empty:
                pass

            payloads = []
            if messages:
                text = "".join(messages)
                text = re.sub(r"\x1b\[[0-9;]*m", "", text)
                # A failure here used to end this task for the life of the
                # process (F-2026-10-07-04). The log still goes out.
                try:
                    self._track_stations(text)
                    self._count_log_lines(text)
                except Exception:
                    print("[log] tracking failed, log stream continues\n"
                          + traceback.format_exc(), file=sys.__stderr__)
                payloads.append({"type": "log", "text": text})
            # From the lossless copy, not from `text` (see _QueueWriter)
            msg_text = self._drain_msg_lines()
            if msg_text:
                try:
                    new_msgs = self._track_messages(msg_text)
                except Exception:
                    new_msgs = []
                    print("[log] message tracking failed\n"
                          + traceback.format_exc(), file=sys.__stderr__)
                if new_msgs:
                    payloads.append({"type": "msgs", "msgs": new_msgs})

            now = time.time()
            if now - self._last_stats_sent >= _STATS_INTERVAL:
                self._last_stats_sent = now
                payloads.append(self._stats_payload())

            # Public viewers get only raw packet lines from the log — the
            # operational lines ([smtp], [telegram], …) may carry private
            # details (addresses, chat ids) and stay admin-only.
            pub_payloads = []
            for p in payloads:
                if p.get("type") == "msgs":
                    # Message bodies can carry private details (mail addresses,
                    # phone numbers, bridge traffic): public viewers get the
                    # filtered, masked copy the public /api/messages serves.
                    pm = public_messages(p["msgs"], _optout_calls(self))
                    if pm:
                        pub_payloads.append({"type": "msgs", "msgs": pm})
                    continue
                if p.get("type") != "log":
                    pub_payloads.append(p)
                    continue
                kept = "\n".join(l for l in p["text"].split("\n")
                                 if l.startswith("[logger] "))
                if kept:
                    pub_payloads.append({"type": "log", "text": kept + "\n"})

            for plist, clients in ((payloads, self._ws_clients),
                                   (pub_payloads, self._public_ws)):
                if not plist or not clients:
                    continue
                # Serialize each payload ONCE and send the same text frame to
                # every client, instead of ws.send_json() re-encoding it per
                # client — with many concurrent visitors that redundant
                # json.dumps() was the actual cost, not the network write.
                texts = [json.dumps(p) for p in plist]
                dead: Set[web.WebSocketResponse] = set()
                for ws in list(clients):
                    try:
                        for text in texts:
                            await ws.send_str(text)
                    except Exception:
                        dead.add(ws)
                clients -= dead

            # 500ms batches more log lines per WS frame under heavy traffic
            # (many concurrent visitors, or the full worldwide feed) — the
            # log panel already renders in bulk, so visitors do not
            # perceive the wider tick.
            await asyncio.sleep(0.5)

    def add_ws(self, ws: web.WebSocketResponse, public: bool = False) -> None:
        (self._public_ws if public else self._ws_clients).add(ws)

    def remove_ws(self, ws: web.WebSocketResponse) -> None:
        self._ws_clients.discard(ws)
        self._public_ws.discard(ws)


# ── Routes ──────────────────────────────────────────────────────────────────

routes = web.RouteTableDef()


def _index_response(request: web.Request, public: bool) -> web.Response:
    canonical = title = ""
    if public:
        try:
            cfg = request.app["manager"].get_config()
        except Exception:
            cfg = {}
        if str(cfg.get("public_base_url", "") or "").strip():
            canonical = _public_base(request, cfg)
        title = str(cfg.get("public_title", "") or "").strip()
    raw, gz_body, etag = _gzipped_index(public, canonical, title)
    if request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers={**_NO_CACHE, "ETag": etag})
    if "gzip" in request.headers.get("Accept-Encoding", ""):
        return web.Response(
            body=gz_body,
            content_type="text/html",
            charset="utf-8",
            headers={**_NO_CACHE, "ETag": etag, "Content-Encoding": "gzip"},
        )
    return web.Response(body=raw, content_type="text/html", charset="utf-8",
                        headers={**_NO_CACHE, "ETag": etag})


@routes.get("/")
async def index(request: web.Request) -> web.Response:
    return _index_response(request, public=False)


async def public_index(request: web.Request) -> web.Response:
    return _index_response(request, public=True)


# ── PWA (installable web app) ───────────────────────────────────────────────

@routes.get("/manifest.json")
async def manifest(request: web.Request) -> web.Response:
    return web.FileResponse(_STATIC_DIR / "manifest.json", headers=_DAY_CACHE)


@routes.get("/sw.js")
async def service_worker(request: web.Request) -> web.Response:
    # Service workers must revalidate so browsers pick up new versions
    return web.FileResponse(_STATIC_DIR / "sw.js", headers=_NO_CACHE)


@routes.get("/icon-{size}.png")
async def pwa_icon(request: web.Request) -> web.Response:
    size = request.match_info["size"]
    if size not in ("192", "512"):
        raise web.HTTPNotFound()
    return web.FileResponse(_STATIC_DIR / f"icon-{size}.png", headers=_REVALIDATE)


@routes.get(r"/{name:leaflet-1\.9\.4\.(?:js|css)}")
async def leaflet_asset(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    ctype = _LEAFLET.get(name)
    if not ctype or not (_STATIC_DIR / name).exists():
        raise web.HTTPNotFound()
    raw, gz_body = _gzipped_asset(name)
    if "gzip" in request.headers.get("Accept-Encoding", ""):
        return web.Response(body=gz_body, content_type=ctype, charset="utf-8",
                            headers={**_IMMUTABLE, "Content-Encoding": "gzip",
                                     "Vary": "Accept-Encoding"})
    return web.Response(body=raw, content_type=ctype, charset="utf-8",
                        headers={**_IMMUTABLE, "Vary": "Accept-Encoding"})


# ── What crawlers read on the public page ───────────────────────────────────
# Public app only: the admin page is nobody's to index.

async def public_robots(request: web.Request) -> web.Response:
    base = _public_base(request, request.app["manager"].get_config())
    # The API and the socket are the page's plumbing, not pages.
    body = ("User-agent: *\nDisallow: /api/\nDisallow: /ws\n\n"
            f"Sitemap: {base}sitemap.xml\n")
    return web.Response(text=body, content_type="text/plain",
                        headers=_DAY_CACHE)


async def public_sitemap(request: web.Request) -> web.Response:
    base = _public_base(request, request.app["manager"].get_config())
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{html.escape(base)}</loc>"
            "<changefreq>always</changefreq></url>\n"
            "</urlset>\n")
    return web.Response(text=body, content_type="application/xml",
                        headers=_DAY_CACHE)


async def public_llms(request: web.Request) -> web.Response:
    """llms.txt: what this page is, in plain text, for a language model."""
    cfg = request.app["manager"].get_config()
    title = str(cfg.get("public_title", "") or "").strip() or "APRS-Agent"
    lines = [
        f"# {title}",
        "",
        "> A live, read-only map of the APRS-IS feed: stations and their last",
        "> positions, regional silence that may mean a power or network outage,",
        "> and RF propagation openings between stations and igates.",
        "",
        "- Everything shown is what amateur radio stations already broadcast",
        "  publicly on APRS. Station records are kept until 30 days after a",
        "  station was last heard, then only its callsign, for the count of",
        "  stations ever tracked; messages and silence, propagation and hazard",
        "  history for 14 days.",
        "- Software: APRS-Agent, open source (MIT):"
        " https://github.com/TA3HRJ/aprs-agent",
        f"- Atom feed of silence alerts and quake rings: {_public_base(request, cfg)}"
        "feed/silence.atom (?grid=KM,KN41, ?lang=tr)",
        f"- Atom feed of propagation openings: {_public_base(request, cfg)}"
        "feed/prop.atom (?grid=KM,KN41, ?lang=tr)",
        f"- Embeddable cards (iframe): {_public_base(request, cfg)}"
        "embed/status?grid=KM38 (silence), embed/prop?grid=KM38 (openings); "
        "a builder for the code at embed/",
    ]
    for label, key in (("Home", "public_home_url"),
                       ("Privacy", "public_privacy_url")):
        v = str(cfg.get(key, "") or "").strip()
        if re.match(r"^https?://\S+$", v):
            lines.append(f"- {label}: {v}")
    mail = str(cfg.get("public_contact_email", "") or "").strip()
    if re.match(r"^[^\s@<>\"']+@[^\s@<>\"']+$", mail):
        lines.append(f"- Data contact: {mail}")
    return web.Response(text="\n".join(lines) + "\n", content_type="text/plain",
                        charset="utf-8", headers=_DAY_CACHE)


# ── Atom feed: silence alerts and quake rings (2026-10-20) ──────────────────
# For clubs and emergency-communication groups to plug into their own feed
# reader or bot: announced silence alerts (the ones the map lists) and the
# PAGER yellow+ quake rings, optionally limited to fields or squares
# (?grid=KM,KN41), in English or Turkish (?lang=tr). Same facts and wording
# as DMWGPT's STATUS.
_FEED_GRID = re.compile(r"^[A-R]{2}(?:[0-9]{2})?$", re.I)
_FEED_MAX = 50
_PAGER_TR = {"yellow": "sarı", "orange": "turuncu", "red": "kırmızı"}


def _atom_time(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


@routes.get("/feed/silence.atom")
async def silence_feed(request: web.Request) -> web.Response:
    from extensions.ai_gateway_ext import _latlon_to_grid4, _status_text
    mgr: AgentManager = request.app["manager"]
    base = _public_base(request, mgr.get_config())
    tr = request.query.get("lang", "").lower() == "tr"
    grids = _feed_grids(request)
    if grids is None:
        return web.Response(status=400, text="grid: Maidenhead fields or "
                            "squares, comma-separated, e.g. KM,KN41\n")
    db = mgr._station_db
    entries = []
    deaf = db.deaf_since()
    if deaf:
        entries.append(_deaf_entry(deaf, base, tr))
    else:
        for c in await silence_cells_cached(db, mgr._sta_db_path):
            since = mgr._silence_active.get(c["cell"]) if c.get("alert") else None
            if not since:
                continue        # not an announced alert (held 10 min first)
            if grids and not any(c["cell"].startswith(g[:4]) for g in grids):
                continue
            cell = {k: c.get(k) for k in ("baseline", "silent", "alert", "cause")}
            cell["since"] = int(since)
            entries.append({
                "id": "tag:aprsagent.com,2026:silence/%s/%d" % (c["cell"], int(since)),
                "updated": since,
                "title": (("%s: bölgesel sessizlik" if tr else
                           "%s: regional silence") % c["cell"]),
                "summary": _status_text(c["cell"], {"cell": cell}, tr),
                "link": base + "?q=" + c["cell"]})
    for w in list(mgr._quake_watches.values()):
        if w.get("alert") not in _PAGER_SHOWN or not w.get("ts"):
            continue
        if grids and not any(_quake_reaches(w, g) is not None for g in grids):
            continue
        r = w.get("result") or {}
        mag, place = float(w.get("mag") or 0), str(w.get("place") or "")
        radius = int(w.get("radius_km") or 150)
        level = _PAGER_TR.get(w["alert"], w["alert"]) if tr else w["alert"]
        if r:
            k, n = r.get("k", 0), r.get("n", 0)
            mark = ((" (olağandışı)" if tr else " (unusual)")
                    if r.get("unusual") else "")
            text = (f"{radius} km içinde {k}/{n} sabit istasyon sustu{mark}."
                    if tr else
                    f"{k} of {n} fixed stations within {radius} km went quiet{mark}.")
        else:
            text = ("Bu ajan ilk 3 saatte çalışmadığı için sayılmadı." if tr else
                    "Not counted: this agent was not running in its first 3 hours.")
        entries.append({
            "id": "tag:aprsagent.com,2026:quake/%s" % w.get("id"),
            "updated": r.get("measured_until") or w["ts"],
            "title": ("M%.1f %s (PAGER %s)" % (mag, place, level)),
            "summary": text,
            "link": base + "?q=" + _latlon_to_grid4(w["lat"], w["lon"])})
    title = ("APRS-Agent — sessizlik uyarıları ve deprem halkaları" if tr else
             "APRS-Agent — silence alerts and quake rings")
    return _atom_response(request, base, "feed/silence.atom", title, grids,
                          entries)


def _feed_grids(request: web.Request):
    """?grid= as a list, or None when one of them is not a field or square."""
    grids = [g.strip().upper() for g in request.query.get("grid", "").split(",")
             if g.strip()]
    return None if any(not _FEED_GRID.match(g) for g in grids) else grids


def _deaf_entry(deaf: float, base: str, tr: bool) -> dict:
    return {"id": "tag:aprsagent.com,2026:deaf/%d" % int(deaf),
            "updated": deaf,
            "title": ("Ajan APRS-IS'i duymuyor" if tr else
                      "This agent is not hearing APRS-IS"),
            "summary": ("Bu süre boyunca sessizlik değerlendirilmiyor." if tr
                        else "No silence is judged while it cannot hear."),
            "link": base}


def _atom_response(request: web.Request, base: str, path: str, title: str,
                   grids: list, entries: list) -> web.Response:
    """Both feeds, written the same way: newest first, at most _FEED_MAX."""
    entries = sorted(entries, key=lambda e: -e["updated"])[:_FEED_MAX]
    esc = html.escape
    self_url = str(request.url.with_scheme(
        request.headers.get("X-Forwarded-Proto", request.scheme)))
    if grids:
        title += " (" + ", ".join(grids) + ")"
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom">',
           "<title>%s</title>" % esc(title),
           "<id>%s</id>" % esc(base + path
                               + ("?grid=" + ",".join(grids) if grids else "")),
           "<updated>%s</updated>" % _atom_time(
               entries[0]["updated"] if entries else time.time()),
           '<link rel="self" href="%s"/>' % esc(self_url),
           '<link rel="alternate" href="%s"/>' % esc(base),
           "<author><name>APRS-Agent</name></author>"]
    for e in entries:
        out += ["<entry>",
                "<id>%s</id>" % esc(e["id"]),
                "<title>%s</title>" % esc(e["title"]),
                "<updated>%s</updated>" % _atom_time(e["updated"]),
                '<link href="%s"/>' % esc(e["link"]),
                "<summary>%s</summary>" % esc(e["summary"]),
                "</entry>"]
    out.append("</feed>")
    return web.Response(text="\n".join(out) + "\n",
                        content_type="application/atom+xml", charset="utf-8",
                        headers={"Cache-Control": "public, max-age=60"})


# ── Atom feed: propagation openings (2026-11-01) ────────────────────────────
# Asked for as a subscription. A reader polls this; nothing goes out on the
# air, which is why it came first (NEXT 6). One entry per announced opening -
# two or more senders in a field, never a single long link - from the stored
# history. ?grid=KM keeps openings with an end in that field, ?grid=KM38 those
# with an end within _PROP_FEED_KM of the square's centre: an opening rarely
# touches one 1x2 degree square, and 400 km is what STATUS and the embed card
# call near. Measured over 14 days that is 1-45 entries a week depending on
# where (Izmir 11.5, Vienna 45).
_PROP_FEED_S = 7 * 86400
_PROP_FEED_KM = 400.0


def _prop_event_near(ev: dict, grids: list) -> bool:
    for g in grids:
        if len(g) == 2:
            for l in ev["links"]:
                if g in (str(l.get("s_grid", "")), str(l.get("g_grid", ""))):
                    return True
            continue
        lat0, lon0, _ = _grid_center(g)
        for l in ev["links"]:
            for la, lo in ((l.get("s_lat"), l.get("s_lon")),
                           (l.get("g_lat"), l.get("g_lon"))):
                if la is not None and lo is not None and StationDB._haversine_km(
                        lat0, lon0, la, lo) <= _PROP_FEED_KM:
                    return True
    return False


def _prop_openings(events: list, grids: list) -> list:
    """Stored openings as the feed and the card show them, newest first: links
    with both ends placed, longest first, the distinct senders, the longest
    link and the square of its midpoint. ?grid= filters as _prop_event_near."""
    from packet_parser import _latlon_to_locator
    out = []
    for ev in events:
        links = [l for l in ev["links"]
                 if l.get("s_lat") is not None and l.get("g_lat") is not None]
        if not links:
            continue
        for l in links:
            l["s_grid"] = _latlon_to_locator(l["s_lat"], l["s_lon"])[:2]
            l["g_grid"] = _latlon_to_locator(l["g_lat"], l["g_lon"])[:2]
        ev = dict(ev, links=links)
        if grids and not _prop_event_near(ev, grids):
            continue
        links.sort(key=lambda l: -float(l.get("km") or 0))
        mid = links[0]
        out.append(dict(
            ev, senders=len({str(l.get("call", "")).split("-")[0] for l in links}),
            top=int(round(float(mid.get("km") or 0))),
            square=_latlon_to_locator((mid["s_lat"] + mid["g_lat"]) / 2,
                                      (mid["s_lon"] + mid["g_lon"]) / 2)[:4]))
    return out


@routes.get("/feed/prop.atom")
async def prop_feed(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    base = _public_base(request, mgr.get_config())
    tr = request.query.get("lang", "").lower() == "tr"
    grids = _feed_grids(request)
    if grids is None:
        return web.Response(status=400, text="grid: Maidenhead fields or "
                            "squares, comma-separated, e.g. KM,KN41\n")
    entries = []
    deaf = mgr._station_db.deaf_since()
    if deaf:
        # Openings are measured from what is heard; while deaf, none can be.
        e = _deaf_entry(deaf, base, tr)
        e["summary"] = ("Bu süre boyunca açılım ölçülmüyor." if tr else
                        "No opening is measured while it cannot hear.")
        entries.append(e)
    events = await asyncio.get_event_loop().run_in_executor(
        None, station_db_module.read_prop_events, mgr._sta_db_path,
        time.time() - _PROP_FEED_S)
    for ev in _prop_openings(events, grids):
        links = ev["links"]
        pairs = "; ".join("%s → %s %d km" % (l.get("call", "?"), l.get("gate", "?"),
                                             round(float(l.get("km") or 0)))
                          for l in links[:5])
        if len(links) > 5:
            pairs += (" (+%d daha)" if tr else " (+%d more)") % (len(links) - 5)
        summary = pairs + "."
        if ev["note"]:
            summary += (" Yapay zekâ yorumu (otomatik): " if tr else
                        " AI reading (automated): ") + ev["note"]
        entries.append({
            "id": "tag:aprsagent.com,2026:prop/%s/%d" % (ev["region"], ev["ts"]),
            "updated": ev["ts"],
            "title": (("%s üzerinde yayılım açılımı: %d gönderen, en uzun %d km"
                       if tr else
                       "Propagation opening over %s: %d senders, longest %d km")
                      % (ev["region"], ev["senders"], ev["top"])),
            "summary": summary,
            "link": base + "?q=" + ev["square"]})
    title = ("APRS-Agent — yayılım açılımları" if tr else
             "APRS-Agent — propagation openings")
    return _atom_response(request, base, "feed/prop.atom", title, grids, entries)


# ── Embeddable status card (2026-10-20) ─────────────────────────────────────
# One small self-contained page for a club's own website, in an iframe:
#   <iframe src="https://map.example.org/embed/status?grid=KM38&lang=tr"
#           width="320" height="210" style="border:0"></iframe>
# The square's silence state, a quake ring reaching it and the propagation
# openings near it in the last 3 h - the facts STATUS and the feed give -
# refreshing itself every 5 minutes. ?theme=dark, or the reader's own
# light/dark preference.
_EMBED_GRID = re.compile(r"^[A-R]{2}(?:[0-9]{2}(?:[A-X]{2})?)?$", re.I)
_EMBED_PROP_KM = 400.0
_EMBED_PROP_S = 3 * 3600.0
_EMBED_T = {
    "en": {"ok": "All on the air", "quiet_ok": "No regional silence",
           "silence": "Regional silence",
           "igate": "Igate fault", "gate": "One igate, state unknown",
           "unknown": "Status unknown", "none": "No fixed stations to judge by",
           "deaf": "This agent is not hearing APRS-IS right now.",
           "stations": "{n} fixed stations · {k} quiet", "since": "since {t}",
           "field_ok": "No regional silence in this field",
           "field_alert": "Regional silence in {n} square(s): {cells}",
           "quake": "M{m:.1f} quake {km:.0f} km away, {h:.0f} h ago",
           "quake_n": ": {k} of {n} stations quiet", "unusual": " (unusual)",
           "prop": "{n} propagation opening(s) nearby in 3 h, longest {km:.0f} km",
           "prop0": "No propagation openings nearby in 3 h",
           "open": "Open on the map", "updated": "Updated {t} UTC",
           "add": "Add to page"},
    "tr": {"ok": "Herkes yayında", "quiet_ok": "Bölgesel sessizlik yok",
           "silence": "Bölgesel sessizlik",
           "igate": "Igate arızası", "gate": "Tek igate, durumu bilinmiyor",
           "unknown": "Durum bilinmiyor", "none": "Değerlendirilecek sabit istasyon yok",
           "deaf": "Bu ajan şu an APRS-IS'i duymuyor.",
           "stations": "{n} sabit istasyon · {k} sessiz", "since": "{t}'den beri",
           "field_ok": "Bu alanda bölgesel sessizlik yok",
           "field_alert": "{n} karede bölgesel sessizlik: {cells}",
           "quake": "M{m:.1f} deprem, {km:.0f} km uzakta, {h:.0f} sa önce",
           "quake_n": ": {k}/{n} istasyon sustu", "unusual": " (olağandışı)",
           "prop": "Son 3 saatte yakında {n} propagasyon açılımı, en uzun {km:.0f} km",
           "prop0": "Son 3 saatte yakında propagasyon açılımı yok",
           "open": "Haritada aç", "updated": "Güncellendi {t} UTC",
           "add": "Sayfana ekle"},
}
_EMBED_CSS = """
:root{--bg:#fdfbf5;--fg:#22201a;--fg2:#635c50;--line:#d9d2c2;--ok:#2e7d4f;
--bad:#b0413e;--warn:#b57a18;--link:#24506e;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
:root[data-theme="dark"]{--bg:#211f1a;--fg:#ece6d8;--fg2:#b3aa98;--line:#3a362e;
--ok:#5fbf86;--bad:#d0605c;--warn:#d39a3a;--link:#8fb6d4}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#211f1a;
--fg:#ece6d8;--fg2:#b3aa98;--line:#3a362e;--ok:#5fbf86;--bad:#d0605c;--warn:#d39a3a;--link:#8fb6d4}}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--fg);font:14px/1.45 var(--sans);
border:1px solid var(--line);padding:12px 14px;display:flex;flex-direction:column;gap:6px}
body::before{content:"";position:fixed;left:0;right:0;top:0;height:3px;
background:repeating-linear-gradient(45deg,#b0413e 0 7px,var(--bg) 7px 14px,#24506e 14px 21px,var(--bg) 21px 28px)}
.hd{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin-top:2px}
.sq{font:700 15px var(--mono);letter-spacing:.06em}
.brand{font:11px var(--mono);letter-spacing:.08em;color:var(--fg2);text-transform:uppercase;text-decoration:none}
.st{display:flex;align-items:center;gap:8px;font-weight:700;font-size:16px}
.dot{width:10px;height:10px;border-radius:50%;flex:none}
.ok .dot{background:var(--ok)}.bad .dot{background:var(--bad)}.warn .dot{background:var(--warn)}
.unk .dot{background:var(--fg2)}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}.unk{color:var(--fg2)}
.l{color:var(--fg2);font-size:13px}
.ft{margin-top:auto;display:flex;justify-content:space-between;gap:8px;
font:11px var(--mono);color:var(--fg2)}
.ft a{color:var(--link);text-decoration:none;font-weight:600}
.hd{flex-wrap:wrap;row-gap:0}.bl{white-space:nowrap}.bl .brand{letter-spacing:.04em}
.bl .sep{margin:0 .35em;letter-spacing:0}.brand.add{color:var(--link)}
"""
# The top line beside the square has 169 px in a 244 px QRZ column; "APRS-Agent ·
# Sayfana ekle" takes 157 (Courier New 169), so the spacing is tighter there and
# the line wraps rather than overflow in a wider font.


def _embed_head(base: str, grid: str, card: str, lang: str, theme: str) -> str:
    """A card's top line: the square, the brand (the map) and a link to the
    builder filled in for this card. In the card, so it goes wherever the card
    is pasted - a line beside it on one page reaches only that page's readers."""
    esc = html.escape
    q = "grid=%s&card=%s%s&theme=%s" % (
        grid, card, "&lang=tr" if lang == "tr" else "",
        theme if theme in ("light", "dark") else "auto")
    return ('<div class="hd"><span class="sq">%s</span><span class="bl">'
            '<a class="brand" href="%s" target="_blank" rel="noopener">APRS-Agent</a>'
            '<span class="brand sep">·</span><a class="brand add" href="%sembed/?%s" '
            'target="_blank" rel="noopener">%s</a></span></div>'
            % (esc(grid), esc(base), esc(base), esc(q), esc(_EMBED_T[lang]["add"])))


@routes.get("/embed/status")
async def embed_status(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    base = _public_base(request, mgr.get_config())
    lang = "tr" if request.query.get("lang", "").lower() == "tr" else "en"
    T = _EMBED_T[lang]
    grid = request.query.get("grid", "").strip()
    if not _EMBED_GRID.match(grid):
        return web.Response(status=400, text="grid: a Maidenhead field or square, "
                            "e.g. ?grid=KM38\n")
    grid = grid[:4].upper()
    theme = request.query.get("theme", "").lower()
    st = await mgr._grid_status(grid)
    esc = html.escape
    lines = []
    if st.get("deaf"):
        cls, head = "unk", T["unknown"]
        lines.append(T["deaf"])
    elif len(grid) == 2:
        alerts = st.get("field_alerts") or []
        if alerts:
            cls, head = "bad", T["silence"]
            lines.append(T["field_alert"].format(
                n=len(alerts), cells=", ".join(a["cell"] for a in alerts[:6])))
        else:
            cls, head = "ok", T["field_ok"]
    else:
        c = st.get("cell") or {}
        n, k = c.get("baseline") or 0, c.get("silent") or 0
        if not n:
            cls, head = "unk", T["none"]
        elif c.get("alert"):
            cause = c.get("cause")
            cls, head = (("warn", T["igate"]) if cause == "igate" else
                         ("warn", T["gate"]) if cause == "shared_gate" else
                         ("bad", T["silence"]))
            since = c.get("since")
            line = T["stations"].format(n=n, k=k)
            if since:
                line += " · " + T["since"].format(
                    t=time.strftime("%H:%M UTC", time.gmtime(since)))
            lines.append(line)
        else:
            # a few quiet stations without an alert are this square's usual
            cls, head = "ok", (T["quiet_ok"] if k else T["ok"])
            lines.append(T["stations"].format(n=n, k=k))
    for q in (st.get("quakes") or [])[:1]:
        line = T["quake"].format(m=q["mag"], km=q["km"], h=q["hours"])
        if q.get("measured"):
            line += T["quake_n"].format(k=q["k"], n=q["n"]) + (
                T["unusual"] if q.get("unusual") else "")
        lines.append(line)
    # propagation openings with an end near the square, last 3 h, not suspect
    lat0, lon0, _ = _grid_center(grid)
    now = time.time()
    near = []
    try:
        summary = mgr._station_db.prop_summary(200)
    except Exception:
        summary = {}
    for ln in summary.get("links", []):
        if ln.get("suspect") or now - float(ln.get("ts") or 0) > _EMBED_PROP_S:
            continue
        for la, lo in ((ln.get("s_lat"), ln.get("s_lon")),
                       (ln.get("g_lat"), ln.get("g_lon"))):
            if la is not None and lo is not None and \
                    StationDB._haversine_km(lat0, lon0, la, lo) <= _EMBED_PROP_KM:
                near.append(float(ln.get("km") or 0))
                break
    if near:
        lines.append(T["prop"].format(n=len(near), km=max(near)))
    else:
        lines.append(T["prop0"])
    theme_attr = ' data-theme="%s"' % theme if theme in ("light", "dark") else ""
    body = ['<!doctype html>', '<html lang="%s"%s><head><meta charset="utf-8">'
            % (lang, theme_attr),
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta http-equiv="refresh" content="300">',
            '<meta name="robots" content="noindex">',
            '<title>%s · %s</title>' % (esc(grid), esc(head)),
            '<style>%s</style></head><body>' % _EMBED_CSS,
            _embed_head(base, grid, "status", lang, theme),
            '<div class="st %s"><span class="dot"></span>%s</div>' % (cls, esc(head))]
    body += ['<div class="l">%s</div>' % esc(x) for x in lines]
    body.append('<div class="ft"><span>%s</span><a href="%s?q=%s" target="_blank" '
                'rel="noopener">%s →</a></div></body></html>'
                % (esc(T["updated"].format(t=time.strftime("%H:%M", time.gmtime(now)))),
                   esc(base), esc(grid), esc(T["open"])))
    return web.Response(text="\n".join(body), content_type="text/html",
                        charset="utf-8", headers={"Cache-Control": "public, max-age=60"})


# ── Embeddable propagation card (2026-11-02) ────────────────────────────────
# The feed above as a card, for a page that cannot read Atom: a QRZ.com
# biography runs no script, so a feed link there shows nothing. The openings
# of the last 7 days with an end within 400 km of the square (or in the
# field), newest first, each linking to the map; the feed at the foot. The
# status card counts the last 3 h; this one keeps the week, where Izmir sees
# 11.5 a week.
#   <iframe src="https://map.example.org/embed/prop?grid=KM38&lang=tr"
#           width="320" height="230" style="border:0"></iframe>
# One pair of links is sometimes stored as several openings in a day and the
# feed lists each (left as is; the rules stay frozen, F-2026-10-05-06). In
# four rows that would crowd out the rest, so the card shows a repeat once:
# same day, same field, same links.
# The head names the band: an opening is measured on packets an igate heard
# straight over the air, mostly 2 m, some 70 cm LoRa; "propagation" alone
# reads as HF to an amateur. Short on the card - in a 244 px QRZ column
# "VHF/UHF propagation openings" takes two lines; the title says it in full.
_EMBED_PROP_ROWS = 4
_EMBED_PROP_T = {
    "en": {"head": "VHF/UHF openings",
           "title": "VHF/UHF propagation openings",
           "n": "{n} within 400 km in 7 days",
           "n_field": "{n} in this field in 7 days",
           "none": "No openings within 400 km in 7 days",
           "none_field": "No openings in this field in 7 days",
           "row": "{d} · {km} km, {n} senders",
           "feed": "Atom feed",
           "months": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec"},
    "tr": {"head": "VHF/UHF açılımları",
           "title": "VHF/UHF propagasyon açılımları",
           "n": "7 günde ucu 400 km içinde {n} açılım",
           "n_field": "7 günde bu alanda {n} açılım",
           "none": "7 günde 400 km içinde açılım yok",
           "none_field": "7 günde bu alanda açılım yok",
           "row": "{d} · {km} km, {n} gönderen",
           "feed": "Atom akışı",
           "months": "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara"},
}
_EMBED_PROP_CSS = """
.rs{display:flex;flex-direction:column;gap:2px}
.r{font:12px var(--mono);color:var(--link);text-decoration:none;white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}
"""


@routes.get("/embed/prop")
async def embed_prop(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    base = _public_base(request, mgr.get_config())
    lang = "tr" if request.query.get("lang", "").lower() == "tr" else "en"
    T, P = _EMBED_T[lang], _EMBED_PROP_T[lang]
    grid = request.query.get("grid", "").strip()
    if not _EMBED_GRID.match(grid):
        return web.Response(status=400, text="grid: a Maidenhead field or square, "
                            "e.g. ?grid=KM38\n")
    grid = grid[:4].upper()
    theme = request.query.get("theme", "").lower()
    now = time.time()
    events = await asyncio.get_event_loop().run_in_executor(
        None, station_db_module.read_prop_events, mgr._sta_db_path,
        now - _PROP_FEED_S)
    rows, seen = [], set()
    months = P["months"].split()
    for ev in _prop_openings(events, [grid]):
        tm = time.gmtime(ev["ts"])
        key = (tm.tm_yday, ev["region"],
               frozenset((l.get("call"), l.get("gate")) for l in ev["links"]))
        if key in seen:
            continue
        seen.add(key)
        rows.append((ev, "%d %s %02d:%02d" % (tm.tm_mday, months[tm.tm_mon - 1],
                                             tm.tm_hour, tm.tm_min)))
    field = len(grid) == 2
    esc = html.escape
    lines = []
    if mgr._station_db.deaf_since():
        # Openings are measured from what is heard; the stored ones stay.
        cls = "unk"
        lines.append(T["deaf"])
    else:
        cls = "ok" if rows else "unk"
    lines.append(P["n_field" if field else "n"].format(n=len(rows)) if rows else
                 P["none_field" if field else "none"])
    feed = base + "feed/prop.atom?grid=" + grid + ("&lang=tr" if lang == "tr" else "")
    theme_attr = ' data-theme="%s"' % theme if theme in ("light", "dark") else ""
    body = ['<!doctype html>', '<html lang="%s"%s><head><meta charset="utf-8">'
            % (lang, theme_attr),
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta http-equiv="refresh" content="300">',
            '<meta name="robots" content="noindex">',
            '<title>%s · %s</title>' % (esc(grid), esc(P["title"])),
            '<style>%s%s</style></head><body>' % (_EMBED_CSS, _EMBED_PROP_CSS),
            _embed_head(base, grid, "prop", lang, theme),
            '<div class="st %s"><span class="dot"></span>%s</div>' % (cls, esc(P["head"]))]
    body += ['<div class="l">%s</div>' % esc(x) for x in lines]
    if rows:
        body.append('<div class="rs">')
        for ev, d in rows[:_EMBED_PROP_ROWS]:
            body.append('<a class="r" href="%s?q=%s" target="_blank" rel="noopener">%s</a>'
                        % (esc(base), esc(ev["square"]),
                           esc(P["row"].format(d=d, km=ev["top"], n=ev["senders"]))))
        body.append('</div>')
    body.append('<div class="ft"><span>%s</span><a href="%s" target="_blank" '
                'rel="noopener">%s →</a></div></body></html>'
                % (esc(T["updated"].format(t=time.strftime("%H:%M", time.gmtime(now)))),
                   esc(feed), esc(P["feed"])))
    return web.Response(text="\n".join(body), content_type="text/html",
                        charset="utf-8", headers={"Cache-Control": "public, max-age=60"})


# ── Card builder (2026-11-02) ───────────────────────────────────────────────
# For someone who saw a card on another page and wants one of their own: their
# square, which cards, language and theme; a live preview and the iframe code
# to paste. A plain GET form, so it works without script; only the copy
# button uses one. The code points at this installation's public address.
_EMBED_SIZES = {"status": (320, 210), "prop": (320, 230)}
_EMBED_B = {
    "en": {"title": "Put a card on your page",
           "lede": "Cards for your website, blog or QRZ.com biography: the "
                   "silence state of your square and the VHF/UHF propagation "
                   "openings near it. They refresh themselves every 5 minutes, "
                   "run no "
                   "script and load nothing from another server.",
           "grid": "Your Maidenhead square", "card": "Cards",
           "both": "Both", "status": "Status", "prop": "VHF/UHF propagation openings",
           "lang": "Card language", "theme": "Theme", "light": "Light",
           "dark": "Dark", "auto": "The reader's device setting",
           "show": "Show", "bad": "Not a Maidenhead square or field: %s",
           "preview": "Preview", "code": "Code to paste", "copy": "Copy the code",
           "copied": "Copied",
           "qrz": "QRZ.com: switch the biography editor to its HTML (source) "
                  "view and paste the code there.",
           "other": "Türkçe", "map": "Live map"},
    "tr": {"title": "Sayfanıza kart koyun",
           "lede": "Web sitenize, blogunuza ya da QRZ.com biyografinize kart: "
                   "karenizin sessizlik durumu ve çevresindeki VHF/UHF propagasyon "
                   "açılımları. Kartlar 5 dakikada bir kendini yeniler, script "
                   "çalıştırmaz, başka bir sunucudan bir şey yüklemez.",
           "grid": "Maidenhead kareniz", "card": "Kartlar",
           "both": "İkisi de", "status": "Durum",
           "prop": "VHF/UHF propagasyon açılımları",
           "lang": "Kart dili", "theme": "Tema", "light": "Açık",
           "dark": "Koyu", "auto": "Okuyanın cihaz ayarı",
           "show": "Göster", "bad": "Maidenhead karesi ya da alanı değil: %s",
           "preview": "Önizleme", "code": "Yapıştırılacak kod", "copy": "Kodu kopyala",
           "copied": "Kopyalandı",
           "qrz": "QRZ.com: biyografi düzenleyicisinde HTML (kaynak) görünümüne "
                  "geçin ve kodu oraya yapıştırın.",
           "other": "English", "map": "Canlı harita"},
}
# The aprsagent.com family's theme rule (site standard 1.3), as the map page
# keeps it: light unless the visitor chose dark with the button, the choice in
# localStorage "theme" - the map's own key, so a page here follows the map. The
# device's dark setting is not read: from a light aprsagent.com the builder had
# opened dark. Set before first paint.
_FAMILY_THEME_HEAD = (
    '<meta name="theme-color" content="#f6f3ea">'
    '<script>(function(){var t=null;try{t=localStorage.getItem("theme")}catch(e){}'
    'document.documentElement.dataset.theme=t==="dark"?"dark":"light";'
    'if(t==="dark"){var m=document.querySelector(\'meta[name="theme-color"]\');'
    'if(m)m.content="#1b1a16"}})();</script>')
_FAMILY_THM_BTN = (
    '<button class="thm" type="button" data-thm title="Açık / koyu tema · Light / dark '
    'theme" aria-label="Açık / koyu tema · Light / dark theme"><svg class="i-moon" '
    'viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
    'aria-hidden="true"><path d="M13.5 9.6A5.8 5.8 0 0 1 6.4 2.5a5.8 5.8 0 1 0 7.1 7.1z"/>'
    '</svg><svg class="i-sun" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
    'stroke-width="1.5" aria-hidden="true"><circle cx="8" cy="8" r="3"/><path d="M8 '
    '.8v2M8 13.2v2M.8 8h2M13.2 8h2M2.9 2.9l1.4 1.4M11.7 11.7l1.4 1.4M2.9 13.1l1.4-1.4M11.7 '
    '4.3l1.4-1.4"/></svg></button>'
    '<script>document.querySelector("[data-thm]").addEventListener("click",function(){'
    'var r=document.documentElement,n=r.dataset.theme==="dark"?"light":"dark";'
    'r.dataset.theme=n;try{localStorage.setItem("theme",n)}catch(e){}'
    'var m=document.querySelector(\'meta[name="theme-color"]\');'
    'if(m)m.content=n==="dark"?"#1b1a16":"#f6f3ea"});</script>')
_FAMILY_THM_CSS = """
.thm{display:inline-flex;align-items:center;justify-content:center;width:32px;height:28px;
padding:0;border:1px solid var(--fg);background:transparent;color:var(--fg2);cursor:pointer;flex:none}
.thm:hover{color:var(--fg)}.thm svg{width:15px;height:15px;display:block}
:root[data-theme="dark"] .thm .i-moon,:root:not([data-theme="dark"]) .thm .i-sun{display:none}
"""
_EMBED_B_CSS = """
:root{--bg:#f6f3ea;--card:#fdfbf5;--fg:#22201a;--fg2:#635c50;--line:#d9d2c2;
--accent:#b0413e;--link:#24506e;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
:root[data-theme="dark"]{--bg:#1b1a16;--card:#211f1a;--fg:#ece6d8;
--fg2:#b3aa98;--line:#3a362e;--accent:#d0605c;--link:#8fb6d4}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 var(--sans);padding:24px 16px}
body::before{content:"";position:fixed;left:0;right:0;top:0;height:5px;
background:repeating-linear-gradient(45deg,#b0413e 0 9px,var(--bg) 9px 18px,#24506e 18px 27px,var(--bg) 27px 36px)}
main{max-width:46em;margin:0 auto}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;font:13px var(--mono)}
.top span{display:flex;align-items:center;gap:12px}
.top a{color:var(--link)}
h1{font-size:26px;margin:.6em 0 .2em}
p{color:var(--fg2);margin:.4em 0}
form{display:grid;grid-template-columns:repeat(auto-fit,minmax(10em,1fr));gap:12px;
background:var(--card);border:1px solid var(--line);padding:14px;margin:1em 0}
label{display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--fg2)}
input,select,button{font:15px var(--sans);padding:6px 8px;border:1px solid var(--line);
background:var(--bg);color:var(--fg);border-radius:4px}
input{font-family:var(--mono);text-transform:uppercase}
button{background:var(--link);border-color:var(--link);color:#fff;cursor:pointer;align-self:end}
.err{color:var(--accent);font-weight:600}
h2{font:600 13px var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--fg2);margin:1.4em 0 .5em}
.pv{display:flex;flex-wrap:wrap;gap:16px}
.pv iframe{border:0;max-width:100%}
textarea{width:100%;font:13px/1.5 var(--mono);padding:10px;border:1px solid var(--line);
background:var(--card);color:var(--fg);border-radius:4px;resize:vertical}
#cp{margin-top:8px}
"""


def _embed_snippets(base: str, grid: str, card: str, lang: str, theme: str) -> list:
    """(path, width, height, query) per chosen card, the code's own order."""
    q = "grid=" + grid + ("&lang=tr" if lang == "tr" else "") + \
        ("&theme=" + theme if theme in ("light", "dark") else "")
    return [("embed/" + c,) + _EMBED_SIZES[c] + (q,)
            for c in ("status", "prop") if card in (c, "both")]


@routes.get("/embed/")
async def embed_builder(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    base = _public_base(request, mgr.get_config())
    qy = request.query
    lang = "tr" if qy.get("lang", "").lower() == "tr" else "en"
    B = _EMBED_B[lang]
    card = qy.get("card", "both")
    card = card if card in ("both", "status", "prop") else "both"
    theme = qy.get("theme", "light")
    theme = theme if theme in ("light", "dark", "auto") else "light"
    raw = qy.get("grid", "").strip()
    grid = raw[:4].upper() if _EMBED_GRID.match(raw) else ""
    esc = html.escape

    def opt(name, value, cur):
        return '<option value="%s"%s>%s</option>' % (
            value, " selected" if value == cur else "", esc(B[name]))

    other = esc("?" + "&".join(
        "%s=%s" % (k, v) for k, v in (
            ("grid", grid), ("card", card), ("theme", theme),
            ("lang", "en" if lang == "tr" else "tr")) if v))
    out = ['<!doctype html>', '<html lang="%s"><head><meta charset="utf-8">' % lang,
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           _FAMILY_THEME_HEAD,
           '<title>%s · APRS-Agent</title>' % esc(B["title"]),
           '<style>%s%s</style></head><body><main>' % (_EMBED_B_CSS, _FAMILY_THM_CSS),
           '<div class="top"><a href="%s">APRS-Agent · %s</a>'
           '<span><a href="%s" lang="%s">%s</a>%s</span></div>'
           % (esc(base), esc(B["map"]), other, "en" if lang == "tr" else "tr",
              esc(B["other"]), _FAMILY_THM_BTN),
           '<h1>%s</h1><p>%s</p>' % (esc(B["title"]), esc(B["lede"])),
           '<form method="get" action="">',
           '<label>%s<input name="grid" value="%s" placeholder="KM38" maxlength="6" '
           'required autocomplete="off" spellcheck="false"></label>'
           % (esc(B["grid"]), esc(grid or raw)),
           '<label>%s<select name="card">%s%s%s</select></label>'
           % (esc(B["card"]), opt("both", "both", card), opt("status", "status", card),
              opt("prop", "prop", card)),
           '<label>%s<select name="lang">'
           '<option value="en"%s>English</option><option value="tr"%s>Türkçe</option>'
           '</select></label>' % (esc(B["lang"]), "" if lang == "tr" else " selected",
                                   " selected" if lang == "tr" else ""),
           '<label>%s<select name="theme">%s%s%s</select></label>'
           % (esc(B["theme"]), opt("light", "light", theme), opt("dark", "dark", theme),
              opt("auto", "auto", theme)),
           '<button type="submit">%s</button></form>' % esc(B["show"])]
    status = 200
    if raw and not grid:
        status = 400
        out.append('<p class="err">%s</p>' % esc(B["bad"] % raw))
    elif grid:
        parts = _embed_snippets(base, grid, card, lang, theme)
        code = "\n".join(
            '<iframe src="%s%s?%s"\n        width="%d" height="%d" style="border:0"'
            ' title="APRS-Agent %s"></iframe>' % (base, p, q, w, h, grid)
            for p, w, h, q in parts)
        out.append('<h2>%s</h2><div class="pv">' % esc(B["preview"]))
        out += ['<iframe src="/%s?%s" width="%d" height="%d" title="%s"></iframe>'
                % (esc(p), esc(q), w, h, esc(B["preview"])) for p, w, h, q in parts]
        out.append('</div><h2>%s</h2>' % esc(B["code"]))
        out.append('<textarea id="code" rows="%d" readonly>%s</textarea>'
                   % (3 * len(parts) + 1, esc(code)))
        out.append('<button id="cp" type="button" hidden>%s</button>' % esc(B["copy"]))
        out.append('<p>%s</p>' % esc(B["qrz"]))
        # Without this script the code is selected by hand.
        out.append('<script>(function(){var b=document.getElementById("cp"),'
                   't=document.getElementById("code");if(!navigator.clipboard)return;'
                   'b.hidden=false;b.onclick=function(){navigator.clipboard.writeText('
                   't.value).then(function(){b.textContent=%s;});};'
                   't.onfocus=function(){t.select();};})();</script>'
                   % json.dumps(B["copied"]))
    out.append('</main></body></html>')
    return web.Response(status=status, text="\n".join(out), content_type="text/html",
                        charset="utf-8", headers={"Cache-Control": "public, max-age=60"})


# A page, not "404: Not Found" in plain text, for a person who mistyped an
# address - in the family's paper colours, both languages, one link back.
_NOT_FOUND_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>404 - APRS-Agent</title>
""" + _FAMILY_THEME_HEAD + """
<style>
:root{--bg:#f6f3ea;--fg:#22201a;--fg2:#635c50;--accent:#b0413e;--link:#24506e;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
--sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
:root[data-theme="dark"]{--bg:#1b1a16;--fg:#ece6d8;--fg2:#b3aa98;
--accent:#d0605c;--link:#8fb6d4}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);
color:var(--fg);font:16px/1.6 var(--sans);padding:24px;box-sizing:border-box}
body::before{content:"";position:fixed;left:0;right:0;top:0;height:5px;
background:repeating-linear-gradient(45deg,#b0413e 0 9px,var(--bg) 9px 18px,
#24506e 18px 27px,var(--bg) 27px 36px)}
main{max-width:30em}
.code{font:700 64px/1 var(--mono);color:var(--accent);margin:0 0 12px}
p{margin:.3em 0;color:var(--fg2)} a{color:var(--link)}
</style></head><body><main>
<p class="code">404</p>
<p><b style="color:var(--fg)">Nothing here.</b> The address may be mistyped.</p>
<p lang="tr"><b style="color:var(--fg)">Burada bir şey yok.</b> Adres yanlış yazılmış olabilir.</p>
<p style="margin-top:1em"><a href="/">&larr; Live map / Canlı harita</a></p>
</main></body></html>
"""


@web.middleware
async def _public_not_found(request: web.Request, handler):
    """A person's mistyped address gets a page; the API keeps its plain 404."""
    try:
        return await handler(request)
    except web.HTTPNotFound:
        if request.method != "GET" or request.path.startswith(("/api/", "/ws")):
            raise
        return web.Response(status=404, text=_NOT_FOUND_HTML,
                            content_type="text/html", headers=_NO_CACHE)


@routes.get("/api/info")
async def info(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    try:
        cfg = mgr.get_config()
    except (Exception, SystemExit):
        cfg = {}
    ext_cfg = cfg.get("extensions", {})
    ai_cfg = ext_cfg.get("ai_gateway", {})
    mon_cfg = cfg.get("monitor", {})
    sai_cfg = cfg.get("station_ai", {})
    # Same "enabled AND configured" gate used by the silence/propagation/
    # station-AI loops — this is the one number that answers "is AI actually
    # able to be called right now", independent of any single feature toggle.
    ai_ok = bool(ai_cfg.get("enabled")
                and (ai_cfg.get("provider") or ai_cfg.get("base_url")))
    # "Switched on" and "working" are different claims, and reporting the
    # first as the second cost a day of silent failure (§F). ai_ok answers
    # the first; this answers the second, and answers "nothing has asked it
    # yet" rather than guessing.
    ai_health = {"state": "off", "note": "", "at": 0.0}
    if ai_ok:
        ai_health["state"] = "idle"
        try:
            from extensions import ExtensionRegistry
            for ext in ExtensionRegistry._extensions:
                if ext.name == "ai-gateway":
                    ai_health = dict(ext.health)
                    break
        except Exception:
            pass        # never let a status read break the status endpoint

    # The same question for email: switched on is not the same as able to
    # send, and the SMTP extension ran on template values for two months
    # while this endpoint called it active.
    smtp_on = bool(ext_cfg.get("smtp", {}).get("enabled"))
    smtp_state = "off"
    if smtp_on:
        smtp_state = "idle"
        try:
            from extensions import ExtensionRegistry
            for ext in ExtensionRegistry._extensions:
                if ext.name == "smtp":
                    smtp_state = ext.health["state"]
                    break
        except Exception:
            pass

    data = {
        "version": cfg_module.VERSION,
        "running": mgr.running,
        # Public page header identity (callsign is public by definition — it
        # is beaconed to APRS-IS)
        "callsign": cfg.get("callsign", ""),
        "public_title": cfg.get("public_title", ""),
        "public_subtitle": cfg.get("public_subtitle", ""),
        "public_home_url": cfg.get("public_home_url", ""),
        "public_contact_email": cfg.get("public_contact_email", ""),
        "public_privacy_url": cfg.get("public_privacy_url", ""),
        # Which modules are actually doing something right now — none of
        # this is sensitive (no keys/paths), so it's exposed on the public
        # app too. Kept separate from the "Running" action bar, which the
        # public page hides entirely (it carries Start/Stop/Save commands).
        # Left a plain bool: it means "configured", the loops below depend
        # on exactly that, and widening it here would change what four other
        # readers think they are being told.
        "health": {"ai": ai_health["state"], "smtp": smtp_state},
        "active": {
            "ai": ai_ok,
            "station_ai": bool(sai_cfg.get("enabled")) and ai_ok,
            "silence_ai": ai_ok,
            "prop_ai": ai_ok,
            "repeater_monitor": bool(mon_cfg.get("enabled")
                                      and cfg.get("repeater_db_path", "").strip()),
            "full_feed": bool(cfg.get("full_feed")),
            "extension_server": bool(cfg.get("extension_server", {}).get("enabled")),
            "telegram": bool(ext_cfg.get("telegram", {}).get("enabled")),
            "whatsapp": bool(ext_cfg.get("whatsapp", {}).get("enabled")),
            "twitter": bool(ext_cfg.get("twitter", {}).get("enabled")),
            "bluesky": bool(ext_cfg.get("bluesky", {}).get("enabled")),
            "smtp": smtp_on,
            "imap": bool(ext_cfg.get("imap", {}).get("enabled")),
        },
    }
    # How many people have used the gateway. Aggregates only: the
    # callsigns stay in the database, where the operator can look at them.
    if mgr._gw_stats:
        data["gateway"] = dict(mgr._gw_stats)

    if not request.app.get("public"):
        # The config file path is operator information — admin app only
        data["config_path"] = mgr.config_path
        # Lifetime AI analysis calls (quota watch) — operator info too
        data["ai_calls"] = mgr._ai_calls
        # The reason is written by whatever threw and can carry a request
        # URL, so it stops at the admin app. The state itself is public:
        # somebody messaging this gateway is entitled to know it is broken.
        data["health_note"] = {"ai": ai_health["note"],
                               "at": ai_health["at"]}
    return web.json_response(data)


def _evidence(request: web.Request, payload: dict) -> web.Response:
    """Send an evidence bundle, dropping our own reading when ?blind=1.

    The method these bundles exist for asks for a blind first pass: let an
    outside model reach its own conclusion before it sees ours. Doing that by
    hand meant editing JSON, so it got skipped — and a note read first anchors
    the reader rather than informing them. The whole block goes, not just the
    note: `provider` alone is enough of a fingerprint to tell a reader which
    family wrote the thing they are about to agree with.
    """
    if request.query.get("blind") in ("1", "true", "yes"):
        payload = dict(payload)
        payload.pop("assessment", None)
        payload["assessment_omitted"] = (
            "blind=1 — this station's own reading was removed before export")
    return web.json_response(payload)


@routes.get("/api/bridges")
async def bridge_events(request: web.Request) -> web.Response:
    """Admin only (not in the public app): the bridges' daily counts and the
    recent refusals with who - a callsign, or a masked address or chat."""
    mgr: AgentManager = request.app["manager"]
    return web.json_response(mgr._bridge_admin(30), headers=_NO_CACHE)


@routes.get("/api/counters")
async def counters(request: web.Request) -> web.Response:
    """The headline numbers, for a page that only wants them once.

    The stat bar receives these over the WebSocket, which is right for a page
    already open and watching. An outside page — a landing page, a status
    board — wants three numbers and then nothing, and holding a WebSocket
    open per visitor to deliver that would cost a connection each. Read-only
    counts, nothing here identifies anyone.
    """
    mgr: AgentManager = request.app["manager"]
    s = mgr._stats_payload()
    # "stations" is deliberately the registry, not this run's unique count.
    # The run counters start at zero on every restart, so a page showing one
    # of them says 1,600 a minute after a deploy and 40,000 an hour later
    # while looking like a description of the network. That is the same fault
    # the map's cluster badges had. The run counters are still here, named
    # for what they are, for anyone who wants them.
    #
    # Since v3.3.30 the registry drops stations unheard for 30 days, so
    # "stations" is every station ever tracked (what the registry held until
    # then) and "registry" is the stations on record now (F-2026-12-03-04).
    db = getattr(mgr, "_station_db", None)
    registry = db.count() if db is not None else None
    return web.json_response({
        "running":       s["running"],
        "stations":      db.count_ever() if db is not None else None,
        "registry":      registry,
        "packets":       s["packets"],
        "heard_this_run": s["unique"],
        "calls_this_run": s["unique_calls"],
        "uptime":        s["uptime"],
        "uptime_total":  s["uptime_total"],
        # DMWGPT answers over 30 days, and how many the recipient's station
        # acknowledged in full (every part acked).
        "gateway_delivery": mgr._delivery_summary(30),
        # The bridges' person-to-person events over 30 days: what was
        # carried and what was refused, by reason. Counts only.
        "bridge_events": mgr._bridge_summary(30),
    }, headers={"Cache-Control": "public, max-age=30"})


@routes.get("/api/config")
async def get_config(request: web.Request) -> web.Response:
    """The config with every credential masked.

    This endpoint used to hand out bot tokens, mail passwords and every AI key
    in clear text to anything that could reach the admin port — which made any
    foothold in the admin origin, however small, an immediate credential
    harvest. The masked fields round-trip: see save_config below.
    """
    mgr: AgentManager = request.app["manager"]
    return web.json_response(cfg_module.mask_secrets(mgr.get_config()))


@routes.post("/api/config")
async def save_config(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    try:
        data = await request.json()
        # Fields the operator did not retype come back as the mask; restore
        # them from the file instead of writing asterisks over real keys.
        current = mgr.get_config()
        data = cfg_module.unmask_secrets(data, current)
        # The form posts what it renders, not the whole file — see
        # config.apply_partial for what writing it straight out cost.
        data = cfg_module.apply_partial(current, data)
        mgr.save_config(data)
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)
    # Saved. Now the running agent, if any, takes it without Stop and Start
    # (live_apply.py, F-2026-11-29-05). A failure here is not a failed Save:
    # the file is written and Start will read it.
    try:
        r = await asyncio.get_running_loop().run_in_executor(None, mgr.apply_live)
    except Exception as e:
        mgr._log_both(f"[config] saved, but applying it while running failed: "
                      f"{type(e).__name__}: {e}")
        return web.json_response({"ok": True, "live": False,
                                  "error": f"{type(e).__name__}: {e}"})
    if r is None:
        return web.json_response({"ok": True, "live": None})
    return web.json_response({"ok": True, "live": True,
                              "applied": r["applied"], "failed": r["failed"],
                              "restart": r["restart"]})


@routes.post("/api/config-path")
async def set_config_path(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    try:
        data = await request.json()
        new_path = data.get("path", "").strip()
        if new_path:
            mgr.config_path = new_path
        return web.json_response({"ok": True, "config_path": mgr.config_path})
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)


@routes.post("/api/clientlog")
async def post_clientlog(request: web.Request) -> web.Response:
    """The page reporting its own failure, so nobody has to be asked to.

    Two days went into an export button that failed on the operator's machine
    and nowhere else. Every server-side measurement said the endpoint answered
    in milliseconds; the page could see which step it had stopped at and had no
    way to say so. Screenshots and DevTools instructions were the substitute,
    and they cost the operator far more than they cost me.

    Admin only (this app is behind the panel's auth, the public app never
    registers this route), same-origin enforced by the middleware, capped, and
    it writes to the journal — no storage, no identifiers, nothing but the
    trace the page already keeps in memory.
    """
    mgr: AgentManager = request.app["manager"]
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "bad json"}, status=400)
    what = str(body.get("what", ""))[:40]
    trace = body.get("trace") or []
    if not isinstance(trace, list):
        trace = []
    lines = []
    for e in trace[-25:]:
        if not isinstance(e, dict):
            continue
        lines.append("%s%s" % (str(e.get("step", ""))[:24],
                               ("=" + str(e.get("detail", ""))[:60])
                               if e.get("detail") else ""))
    mgr._log_both("[clientlog] %s | %s" % (what, " -> ".join(lines) or "(empty)"))
    return web.json_response({"ok": True})


@routes.post("/api/start")
async def start_agent(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    ok = mgr.start()
    return web.json_response({"ok": ok, "running": mgr.running})


# How long /api/stop waits to see the agent actually stop before calling it a
# failure. A healthy stop takes well under a second; the margin is for a task
# parked in an executor call that cannot be cancelled until it returns.
_STOP_CONFIRM_S = 8.0


@routes.post("/api/stop")
async def stop_agent(request: web.Request) -> web.Response:
    """Stop the agent, and answer with what actually happened.

    This used to answer `{"ok": true}` as soon as the stop event had been
    *scheduled*, which is not the same as the agent stopping. On 2026-09-06
    four stop requests were answered 200 while the agent ran on and the packet
    counter climbed: the button was working, the request arrived, and the
    reply was wrong (F-2026-09-06-01). So the reply is now a claim about the
    agent rather than about the callback.
    """
    mgr: AgentManager = request.app["manager"]
    ok = mgr.stop()
    if ok:
        deadline = time.time() + _STOP_CONFIRM_S
        while mgr.running and time.time() < deadline:
            await asyncio.sleep(0.2)     # the web loop stays responsive
        ok = not mgr.running
        if not ok:
            mgr._log_both(
                "[agent] STOP DID NOT TAKE — the stop event was set and the "
                f"agent was still running {_STOP_CONFIRM_S:.0f}s later")
            mgr._log_stop_diagnosis()
    return web.json_response({"ok": ok, "running": mgr.running})


@routes.get("/api/status")
async def get_status(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    return web.json_response({"running": mgr.running})


async def _ws_common(request: web.Request, public: bool) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    mgr: AgentManager = request.app["manager"]
    mgr.add_ws(ws, public=public)
    await ws.send_json({"type": "status", "running": mgr.running})
    await ws.send_json(mgr._stats_payload())
    try:
        async for _ in ws:
            pass
    finally:
        mgr.remove_ws(ws)
    return ws


@routes.get("/ws")
async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    return await _ws_common(request, public=False)


async def public_websocket_handler(request: web.Request) -> web.WebSocketResponse:
    return await _ws_common(request, public=True)


# ── WhatsApp webhook ────────────────────────────────────────────────────────

@routes.get("/webhook/whatsapp")
async def wa_webhook_verify(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    cfg = mgr.get_config()
    import hmac as _hmac
    verify_token = cfg.get("extensions", {}).get("whatsapp", {}).get("verify_token", "")
    mode = request.query.get("hub.mode", "")
    token = request.query.get("hub.verify_token", "")
    challenge = request.query.get("hub.challenge", "")
    if (mode == "subscribe" and verify_token
            and _hmac.compare_digest(token, verify_token)):
        return web.Response(text=challenge)
    raise web.HTTPForbidden()


@routes.post("/webhook/whatsapp")
async def wa_webhook_incoming(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    cfg = mgr.get_config()
    import hashlib, hmac as _hmac
    app_secret = cfg.get("extensions", {}).get("whatsapp", {}).get("app_secret", "")
    # An unset app_secret used to mean "accept anything", so whoever could
    # reach this URL could have a message transmitted under the operator's
    # callsign — on their licence. An unverifiable webhook is refused instead.
    if not app_secret:
        print("[whatsapp-webhook] refused: app_secret is not configured",
              file=sys.stderr)
        raise web.HTTPForbidden()
    raw_body = await request.read()
    sig_header = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + _hmac.new(
        app_secret.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    if not _hmac.compare_digest(expected, sig_header):
        print("[whatsapp-webhook] invalid signature", file=sys.stderr)
        raise web.HTTPForbidden()
    data = json.loads(raw_body)
    try:
        from extensions import ExtensionRegistry
        for ext in ExtensionRegistry._extensions:
            if ext.name == "whatsapp" and hasattr(ext, "process_webhook"):
                await ext.process_webhook(data)
                break
    except Exception as e:
        print(f"[whatsapp-webhook] error: {e}", file=sys.stderr)
    return web.json_response({"ok": True})


@routes.get("/api/stations")
async def get_stations(request: web.Request) -> web.Response:
    """Slim station list for the table and the map. Full records are served
    per-station by /api/stations/{callsign}. Capped so a worldwide feed
    (40k+ stations) cannot produce a 40 MB response every poll."""
    mgr: AgentManager = request.app["manager"]
    try:
        limit = max(0, min(int(request.query.get("limit", 4000)), 20000))
    except ValueError:
        limit = 4000
    bbox = None
    raw_bbox = request.query.get("bbox", "")
    if raw_bbox:
        try:
            s, w, n, e = (float(x) for x in raw_bbox.split(","))
            bbox = (s, w, n, e)
        except (ValueError, TypeError):
            bbox = None
    db = mgr._station_db
    # Rebuilding the slim list walks the whole registry, which on a
    # worldwide feed is seconds of pure CPU — never on the event loop, or
    # every other request (and the WebSocket log) stalls behind it, and
    # never in front of a request that already has rows to answer from
    # (_slim_ready).
    await _slim_ready(db)
    # Identical bbox/limit within the same cache window produce
    # byte-identical JSON — repeat pollers (several browser tabs open on
    # the same view, a visitor's map re-render) can skip the re-send.
    etag = f'"{db.slim_cache_token()}-{limit}-{raw_bbox}"'
    if request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers={"ETag": etag})
    # A bbox filter reads every row, which is not for the event loop either.
    stations, total = await asyncio.get_event_loop().run_in_executor(
        None, db.get_slim, limit, bbox)
    return web.json_response(
        {"stations": stations, "count": total,
         "capped": total > len(stations)},
        headers={"ETag": etag})


# The map's badges count the stations heard in the last 24 h (2026-10-10).
# Close up every station is drawn, by age - that part is the browser's.
_MAP_WINDOW_S = 86400


@routes.get("/api/clusters")
async def get_clusters(request: web.Request) -> web.Response:
    """Map badges below zoom 9: every station of the view heard within the
    window, bucketed on the client's grid, counted here rather than from a
    3,000-row sample (StationDB.slim_clusters). Not under /api/stations/:
    /api/stations/{callsign} would take "clusters" for a callsign."""
    mgr: AgentManager = request.app["manager"]
    try:
        s, w, n, e = (float(x) for x in
                      request.query.get("bbox", "").split(","))
        cell = float(request.query.get("cell", "1"))
        win = int(request.query.get("max_age", _MAP_WINDOW_S))
    except (ValueError, TypeError):
        return web.json_response(
            {"error": "bbox=south,west,north,east and cell are required"},
            status=400)
    # A grid of at most ~256 cells across the view whatever is asked for: the
    # answer is bounded by the cells, not by the stations in them.
    cell = min(max(cell, (n - s) / 256.0, (e - w) / 256.0, 0.01), 45.0)
    win = min(max(win, 60), 30 * 86400)
    # quake_obj=0: the map hides earthquake Objects, so its badges must not
    # count them either (F-2026-12-05-02). Absent means counted, as before.
    qo = request.query.get("quake_obj", "1") != "0"
    db = mgr._station_db
    await _slim_ready(db)
    etag = (f'"{db.slim_cache_token()}-c-{cell}-{win}-{int(qo)}'
            f'-{s},{w},{n},{e}"')
    if request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers={"ETag": etag})
    clusters, total = await asyncio.get_event_loop().run_in_executor(
        None, db.slim_clusters, (s, w, n, e), cell, win, qo)
    return web.json_response(
        {"clusters": clusters, "count": total, "window_s": win},
        headers={"ETag": etag})


@routes.get("/api/silence")
async def get_silence(request: web.Request) -> web.Response:
    """Maidenhead cells with recently-silent station clusters (map overlay)."""
    mgr: AgentManager = request.app["manager"]
    all_cells = await silence_cells_cached(mgr._station_db, mgr._sta_db_path)
    # Only what the map can draw. The client has always discarded the rest the
    # instant it arrived — it draws on `threshold_met && bounds` and lists on
    # `alert`, and nothing else in the page ever looks at a cell.
    #
    # Measured on the live feed 2026-08-14: 2,135 cells, 1,128,636 bytes, of
    # which 32 were drawn. 98.5% of a megabyte, thrown away on arrival, on a
    # poll that repeats every few seconds — beside /api/stations at 1.3 MB on
    # the same HTTP/2 connection. /api/config is 3 KB and was queueing behind
    # them, which is why the settings panel stayed empty; and `/` lost the
    # service worker's six-second race, so the browser fell back to its cached
    # shell and went on running the previous release's JavaScript. The copy
    # button that "still failed on 3.2.27" was 3.2.26 code, served from a cache
    # that could not be escaped with a hard reload.
    #
    # One filter, 38x smaller.
    cells = [c for c in all_cells if c.get("threshold_met") and c.get("bounds")]
    for c in cells:
        c["ai_note"] = mgr._silence_ai_notes.get(c["cell"], "")
        # "since" is the start of the current alert *episode*, not the
        # longest-silent individual station in the cluster — a cell that
        # recovered and re-alerted should show the new episode's start, not
        # get anchored to one station that never came back.
        episode_start = mgr._silence_active.get(c["cell"])
        if c["alert"] and episode_start:
            c["since"] = int(episode_start)
        # Only alerting cells: _cell_quakes is cheap (one shared cached feed)
        # but the payload is not, on a worldwide feed.
        c["quakes"] = _alert_quakes(c) if c["alert"] else []
        # Same square and window as the measurement (F-2026-11-01-02).
        c["hazards"] = (mgr._station_db.hazards_in(c["cell"], c.get("since"))
                        if c["alert"] else [])
        # When they stopped, as facts: spread and opening from the last
        # packets, and who has come back while the alert ran. Alerting cells
        # only - a handful, each a dict lookup per silent station.
        if c["alert"]:
            o = mgr._station_db.onset_facts(c.get("silent_calls") or [])
            now_silent = set(c.get("silent_calls") or [])
            o["returned"] = sorted(mgr._silence_seen.get(c["cell"], set())
                                   - now_silent)
            c["onset"] = o
    # F-35. An empty `cells` used to be the only thing the map was told, and it
    # drew the only conclusion available: nothing is silent anywhere. These two
    # fields let it say the true thing instead — that we cannot hear, since
    # when, and that whatever cells it is showing are the last ones we could
    # actually vouch for.
    deaf_since = mgr._station_db.deaf_since()
    awaiting = getattr(mgr._station_db, "silence_awaiting", (0, 0.0))
    return web.json_response({"cells": cells,
                              # How many were measured, so the filter above is
                              # visible rather than something a reader has to
                              # infer from a number that quietly got smaller.
                              "cells_measured": len(all_cells),
                              "deaf": bool(deaf_since),
                              "deaf_since": int(deaf_since),
                              # F-2026-10-07-06: after a break, stations not
                              # heard since are not judged until listened for
                              # one interval. Their number and the break's
                              # end, so the map can say so.
                              "awaiting": int(awaiting[0]),
                              "listening_since": int(awaiting[1]),
                              # F-2026-10-10-02: around a PAGER yellow+ quake,
                              # how many stations went quiet against the rest
                              # of the world. Not a cell, not an alert.
                              "quake_watch": _quake_watch_public(
                                  list(mgr._quake_watches.values()))})


@routes.get("/api/silence/evidence")
async def get_silence_evidence(request: web.Request) -> web.Response:
    """Everything behind one silence cell's map popup, as a portable bundle.

    The popup carries a one-line note from whatever cheap model can afford to
    run automatically over every alerting cell, while the detail that produced
    it exists nowhere but this server. That caps the quality of any reading of
    this data at what the server can pay for, at scale, unattended.

    Exporting the evidence lifts that cap: whoever cares about a given cell can
    re-run the analysis on their own model, on demand, at their cost — which is
    exactly what was done by hand for the Colombia M7.4 case. The bundle is
    self-describing (schema, provenance, detection parameters, generation time)
    so it stays judgeable once it has travelled away from here.
    """
    mgr: AgentManager = request.app["manager"]
    cell = (request.query.get("cell") or "").strip().upper()
    if not cell:
        return web.json_response({"error": "cell parameter required"},
                                 status=400)
    try:
        want_ts = int(request.query.get("ts", "0"))
    except ValueError:
        want_ts = 0

    loop = asyncio.get_event_loop()
    snapshot_ts = None
    if want_ts:
        # Scrubbed to a past moment on the timeline: the cell being looked at
        # is the one in that snapshot, not the one alerting now. Exporting the
        # live cell here would hand over a different event than the one on
        # screen — and refusing outright (the old behaviour) left the reader
        # with no evidence for exactly the moment they were investigating.
        snap = await loop.run_in_executor(
            None, station_db_module.load_silence_history,
            mgr._sta_db_path, want_ts)
        snapshot_ts = snap.get("ts")
        c = next((x for x in (snap.get("cells") or [])
                  if x["cell"] == cell), None)
        if c is None:
            return web.json_response(
                {"error": f"no stored snapshot for {cell} near that time"},
                status=404)
        state = {}          # per-station detail is live-only; see "live_state"
    else:
        cells = await silence_cells_cached(mgr._station_db, mgr._sta_db_path)
        c = next((x for x in cells if x["cell"] == cell), None)
        if c is None:
            # F-35. This 404 is the copy failure the operator kept reporting.
            # While the feed was deaf the cell list was empty, so every cell on
            # their screen answered "no current silence data" — a sentence that
            # blames the cell for a fault in our own input, and one the export
            # button then showed as the reason the copy failed. Say which it is.
            deaf_since = mgr._station_db.deaf_since()
            if deaf_since:
                return web.json_response(
                    {"error": f"no APRS-IS feed for "
                              f"{int(time.time() - deaf_since) // 60} min — "
                              f"cannot see {cell} right now",
                     "deaf": True, "deaf_since": int(deaf_since)},
                    status=503)
            return web.json_response(
                {"error": f"no current silence data for {cell}"}, status=404)
        episode_start = mgr._silence_active.get(cell)
        if c["alert"] and episode_start:
            c["since"] = int(episode_start)
        try:
            state = mgr._station_db.silence_state(c["silent_calls"])
        except Exception:
            state = {}
        # The same timing facts the popup and the note get (v3.2.148). Two
        # outside models read v3.2.147 bundles without them and called an
        # 8.9 h spread evidence against one outage (F-2026-10-05-03).
        o = mgr._station_db.onset_facts(c.get("silent_calls") or [])
        o["returned"] = sorted(mgr._silence_seen.get(cell, set())
                               - set(c.get("silent_calls") or []))
        c = dict(c)                  # the cached cell is shared; copy first
        c["onset"] = o
    # The cell's past. A single frame cannot answer "is this the last station
    # still down after the others came back", which is the first thing anyone
    # asks — and a reader who cannot answer it from the file will invent an
    # answer instead. Off the event loop: it scans this cell's whole history.
    loop = asyncio.get_event_loop()
    try:
        history = await loop.run_in_executor(
            None, station_db_module.cell_silence_history,
            mgr._sta_db_path, cell)
    except Exception:
        history = {}

    now = int(time.time())
    seen_silent = history.get("per_station", {}) if history else {}
    stations = []
    for call in c["silent_calls"]:
        st = state.get(call)
        if not st:
            stations.append({
                "call": call,
                "detail": ("historical snapshot — per-station timing is not "
                           "stored, only the callsign that was silent"
                           if snapshot_ts else "no longer tracked"),
                "silent_in_past_snapshots": seen_silent.get(call, 0),
                "on_still_missing_list": call in mgr._missing,
            })
            continue
        # Whether the station's gate fell silent before it. Gemini blamed
        # KM59 on YM2QB-10 failing as TA2QA's gate; TA2QA had stopped about
        # 7 h earlier. The gate map was in the bundle, its timing was not.
        gate = (c.get("gate_of") or {}).get(call)
        grec = mgr._station_db._stations.get(gate) if gate else None
        gate_seen = int(grec.last_seen) if grec and grec.last_seen else None
        stations.append({
            **st,
            "gate": gate,
            "gate_last_seen": gate_seen,
            # True only when the gate's last packet is older than the
            # station's: a gate still heard, or silent only later, did not
            # take this station down. None when the gate is not in the
            # registry (a backbone server, an unseen igate): unknown, not no.
            "gate_stopped_first": (None if gate_seen is None
                                   else gate_seen < st["last_seen"]),
            "silent_for_s": max(0, now - st["last_seen"]),
            # Counted across stored snapshots: distinguishes a station that
            # never came back from one that goes quiet regularly.
            "silent_in_past_snapshots": seen_silent.get(call, 0),
            # On the still-missing list = caught in an alert and never heard
            # since. Absent = it did come back, whatever it is doing now.
            "on_still_missing_list": call in mgr._missing,
        })

    try:
        cfg = mgr.get_config()
    except (Exception, SystemExit):
        cfg = {}
    ai_cfg = cfg.get("extensions", {}).get("ai_gateway", {})
    note = mgr._silence_ai_notes.get(cell, "")

    return _evidence(request, {
        "schema": "aprs-agent.silence-evidence/1",
        "generated_at": now,
        # Present when the timeline was scrubbed: this bundle describes the
        # stored snapshot at that moment, not the live cell.
        "snapshot_ts": snapshot_ts,
        "is_historical": bool(snapshot_ts),
        "generated_by": {
            "app": "APRS-Agent", "version": cfg_module.VERSION,
            "station": cfg.get("callsign", ""),
        },
        "cell": c,
        "stations": stations,
        # Sparse by design: only cells with at least one silent station are
        # snapshotted, so a gap means "nothing was silent here", not "not
        # recorded". Stated in the caveats too.
        "cell_history": history,
        # Where the current state sits in this cell's own past, so "is this
        # unusual for here" does not require reading every snapshot row.
        "context": _cell_context_stats(c, history),
        # Which gate each silent station arrived through, and what we know
        # about those gates. When one gate carries all of them, that single
        # line decides the cell — and until now it was not in the file.
        "gates": _gate_evidence(mgr, c),
        "quakes": _quake_evidence(c),
        # None, not [], when the moment is older than the warnings kept in
        # memory: "none on record" and "none kept" are different answers.
        "hazards": (None if snapshot_ts and time.time() - snapshot_ts
                    > station_db_module.StationDB.HAZARD_RECENT_S
                    else _hazard_evidence(mgr._station_db.hazards_in(
                        cell, c.get("since"), snapshot_ts), c.get("since"))),
        "assessment": {
            "note": note,
            "automated": True,
            "provider": ai_cfg.get("provider", "") if note else "",
            "model": ai_cfg.get("model", "") if note else "",
        },
        # What selected this cell in the first place. Without it an outside
        # reader cannot tell a 3-of-3 cell (one igate, one power strip) from
        # a 40-of-60 one, and would weigh them the same.
        "detection": {
            "min_silent": 3, "min_ratio": 0.5,
            "station_silent_rule": "gap > 3x the station's own smoothed "
                                   "beacon interval, minimum 15 minutes",
            "quake_radius_km": _QUAKE_RADIUS_KM,
            "quake_window_s": _QUAKE_WINDOW_S,
            "hazard_window_s": station_db_module.StationDB.HAZARD_WINDOW_S,
            "hazard_match": "an NWS warning first seen in the same 4-character "
                            "square, from hazard_window_s before `since` on",
            # min_silent is applied to `sites` as well as to `silent`, which is
            # what demotes a cell whose callsigns all belong to one operator.
            "site_rule": "distinct operators (base callsign); a cell with "
                         "fewer than min_silent of them cannot alert",
            "site_radius_m": int(station_db_module._SITE_RADIUS_KM * 1000),
        },
        "since_means": "A station's `since` is the moment it crossed its "
                       "silence threshold - last_seen + 3x its own beacon "
                       "interval (at least 15 min) - not the moment it went "
                       "quiet. When it stopped is `last_seen`.",
        "caveats": [
            "Timing does not decide the cause by itself. cell.onset gives the "
            "spread of the silent stations' last packets, how many stopped "
            "within one interval of the first (opening) and who came back "
            "during the alert (returned). A wide spread fits two readings "
            "equally: stations dropping out one by one for their own "
            "reasons, or one mains failure where stations on backup power "
            "stop later than the rest, minutes to hours apart. A return fits "
            "drop-outs, but power coming back or backup power recovering "
            "does the same. Unless the facts point one way, the cause is "
            "unknown.",
            "Point-in-time snapshot: the cell may have recovered since "
            "generated_at. Use cell_history for what came before it, and do "
            "not infer a past outage the history does not show.",
            "cell_history is sparse by design: only cells with at least one "
            "silent station are snapshotted, so a gap means nothing was "
            "silent, not that nothing was recorded.",
            "station 'type' comes from the APRS symbol its operator chose. "
            "That symbol is a FIXED SETTING, picked once when the station was "
            "configured: it does not change with conditions and reports "
            "nothing about the weather now. A rain-cloud icon does not mean "
            "it is raining, and a D-Star gateway beaconing a weather symbol "
            "reads as a weather station here.",
            "A quake within the search radius is a candidate, not a cause. "
            "Weigh offset_s: a long gap between quake and silence is "
            "coincidence, not causation.",
            "hazards are US National Weather Service warnings filed under this "
            "square by the issuing office's own position; the warned counties "
            "(FIPS) may lie elsewhere. Measured over 33 days (2026-11-01): 13 of "
            "130 silence episodes in squares that carry warnings had one within "
            "2 h, against 4-7 with the window shifted by one to seven days - "
            "above chance, and about half of such matches are still "
            "coincidence. A candidate, not a cause. null means the moment is "
            "older than the week of warnings kept in memory.",
            "cell.suspect_position counts how many of the silent stations "
            "beacon a US callsign from an eastern longitude while running "
            "MMDVM/D-Star/Pi-Star firmware — the well-known case of a hotspot "
            "configured without the minus sign on its longitude, which places "
            "a US gateway on the far side of the planet. The packet really "
            "does say E, so this is the sender's error and not a decoding "
            "one, but if this number approaches 'silent' then the cell is not "
            "describing the region it is drawn on and its cause should not be "
            "read as a regional one.",
            "cell.silent counts CALLSIGNS, which are not witnesses. "
            "cell.sites is how many distinct operators those callsigns belong "
            "to — three SSIDs of one base callsign are three radios in one "
            "shack, on one aerial and one power strip, and cannot fail "
            "independently. A cell with sites below min_silent is demoted out "
            "of 'alert' for that reason alone (few_sites), and must not be "
            "read as evidence of a regional event however many callsigns it "
            "holds. cell.sites_colocated additionally merges stations within "
            "detection.site_radius_m of each other; it is REPORTED ONLY and "
            "changes no decision, because a position cannot distinguish one "
            "club site with two callsigns from two neighbours with separate "
            "power.",
            "cell.independent_gates counts gates belonging to somebody else. "
            "cell.self_gated counts silent stations that reached APRS-IS "
            "through their OWN uplink, which means nothing independent ever "
            "observed them. A cell with independent_gates = 0 has no "
            "corroboration at all, whatever its gate list looks like.",
            "No APRS signal is a weak welfare signal, not a confirmed "
            "emergency. Stations go quiet for ordinary reasons.",
            "The assessment note is machine-generated and unreviewed.",
        ],
    })


@routes.get("/api/missing")
async def get_missing(request: web.Request) -> web.Response:
    """Stations still off the air after being caught in a silence alert.

    Triage order is by wall-clock time since the station was actually last
    heard, longest first. The cadence-relative measure (how far past its own
    threshold it is) is the better *detection* signal and is what flags a
    station in the first place — but it makes a confusing triage list: a
    station beaconing hourly is not counted silent for three hours, so it
    can sort below one heard more recently. "Last heard 16 hours ago" is
    the number a human responder acts on, and the one that went into the
    Colombia report.
    """
    mgr: AgentManager = request.app["manager"]
    try:
        state = mgr._station_db.silence_state(list(mgr._missing))
    except Exception:
        state = {}
    out = []
    # A snapshot: the agent thread removes entries (F-2026-10-31-04)
    for call, meta in list(mgr._missing.items()):
        st = state.get(call)
        if not st or _heard_again(st):
            continue
        out.append({**st, "cell": meta.get("cell", ""),
                    "flagged": int(meta.get("flagged", 0))})
    out.sort(key=lambda s: s["last_seen"])
    # Measured 2026-08-15: 135 KB, seven times in two minutes, every one a full
    # body, because this endpoint had no validator at all while /api/stations
    # beside it answered 14 of 19 polls with a 304. The list changes only when
    # a station is flagged or comes back — minutes apart — so almost every poll
    # can be free. Hashing the built payload is the honest validator here: it
    # cannot go stale or claim a match that is not one, and at this size it
    # costs well under a millisecond.
    body = json.dumps({"missing": out}, separators=(",", ":"))
    etag = '"' + hashlib.sha1(body.encode("utf-8")).hexdigest()[:24] + '"'
    if request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers={"ETag": etag})
    return web.Response(body=body.encode("utf-8"),
                        content_type="application/json",
                        headers={"ETag": etag})


@routes.get("/api/prop")
async def get_prop(request: web.Request) -> web.Response:
    """RF propagation: recent anomalous links + calibration statistics."""
    mgr: AgentManager = request.app["manager"]
    try:
        data = mgr._station_db.prop_summary()
    except Exception:
        data = {"links": [], "total_links": 0, "anomalous": 0,
                "gates": 0, "deaf_gates": 0, "deaf": [], "hist": []}
    return web.json_response(data)


def _prop_position_corroboration(link: dict) -> dict:
    """The third question, which had no evidence at all until now.

    Six outside readings agreed the physical reality of a link could not be
    established, all at about 95% confidence, all for the same reason: both
    coordinates are self-reported and nothing corroborated them. That is a
    correct answer and a useless one, and it was the file's fault — the one
    independent fact available was never offered.

    A callsign prefix is allocated by country. The station's own transmitted
    position either falls inside that allocation or does not. The two
    directions are NOT symmetric and the reading below says so:

      consistent   weak corroboration. It rules out a position invented at
                   random; it does not rule out an error inside the right
                   country, which is most errors.
      inconsistent ambiguous. A wrong position and an operator transmitting
                   away from home look identical from here.
      0,0          not ambiguous at all: an unset GPS, and any distance
                   computed from it is meaningless.
    """
    sender = station_db_module.position_corroboration(
        link.get("call"), link.get("s_lat"), link.get("s_lon"))
    gate = station_db_module.position_corroboration(
        link.get("gate"), link.get("g_lat"), link.get("g_lon"))
    both = [sender.get("consistent"), gate.get("consistent")]
    if False in both:
        verdict = "contradicted"
        reading = (
            "At least one end reports a position outside the area its own "
            "callsign is allocated to, so the distance between them may not be "
            "a distance between those two places at all. This does not prove "
            "the link is bogus — an operator away from home looks exactly the "
            "same — but it is the one thing here that argues against taking "
            "the geometry at face value."
        )
    elif both == [True, True]:
        verdict = "both_consistent"
        reading = (
            "Both stations report positions inside the areas their own "
            "callsigns are allocated to. Two independent allocations agreeing "
            "with two self-reported positions is weak corroboration: it rules "
            "out coordinates invented at random, and it does not rule out an "
            "error inside the right country. Treat it as the difference "
            "between 'unverified' and 'unverified but not obviously wrong' — "
            "not as confirmation that RF crossed this path."
        )
    elif True in both:
        verdict = "one_consistent"
        reading = (
            "One end agrees with its own callsign's allocation and the other "
            "cannot be checked — an unrecognised prefix, or an APRS object "
            "name rather than a callsign. Half of the geometry has weak "
            "corroboration and half has none."
        )
    else:
        verdict = "unknown"
        reading = (
            "Neither end can be checked against a callsign allocation, so this "
            "adds nothing to the physical question: the distance rests "
            "entirely on what the two stations said about themselves."
        )
    return {"sender": sender, "gate": gate, "verdict": verdict,
            "reading": reading,
            "method": "callsign prefix allocation vs the station's own "
                      "reported position; weak evidence in the positive "
                      "direction, ambiguous in the negative"}


def _prop_opening_status(event: dict | None, ctx: dict) -> dict:
    """Which of the three situations `opening: null` used to cover (F-09).

    Six outside readings treated a null `opening` as "this was not an
    opening". Two of those three states do not support that: the rule can be
    met right now with nothing written — the episode was already active, or
    the link was excluded from the grouping — and a link older than the ring
    simply cannot be answered either way. Only the third is the absence a
    reader was inferring.
    """
    if event:
        return {
            "state": "recorded",
            "reading": ("this link belongs to a stored opening event: two or "
                        "more distinct senders in one field within 30 "
                        "minutes. The event travels in `opening`"),
        }
    fld = ctx.get("in_field") or {}
    if fld.get("rule_met"):
        return {
            "state": "rule_met_not_recorded",
            "reading": ("two or more distinct senders are in this field "
                        "inside the window, but no event was written. That "
                        "happens when the episode was already open, or when "
                        "a link was excluded from the grouping — a "
                        "contradicted position, or a gate's own repeated "
                        "geometry. This is NOT evidence that nothing "
                        "happened here"),
        }
    if not ctx.get("field"):
        return {
            "state": "unknown",
            "reading": ("this link carries no usable pair of positions, so "
                        "no field could be computed and the rule could not "
                        "be evaluated either way"),
        }
    # `<= 1`, not `== 0`. Caught on the first live bundle after v3.2.91: ten
    # minutes past a restart the ring held exactly one link — the one being
    # asked about — and the state read `single_sender`. "No second sender
    # appeared here" from a buffer whose only entry is the subject is the
    # false absence this whole finding is about, arriving one notch up.
    #
    # The bar is not a tuned threshold: it is "the buffer contains nothing
    # besides the link in question", which is the point at which the process
    # has made no other observation at all.
    if (ctx.get("buffer") or {}).get("anomalous_links_held", 0) <= 1:
        return {
            "state": "unknown",
            "reading": ("the anomalous-link buffer holds nothing besides this "
                        "link — usually a recent restart, which empties it — "
                        "so the absence of other senders here is a fact about "
                        "this process and not about the band"),
        }
    return {
        "state": "single_sender",
        "reading": ("no second distinct sender appears in this field inside "
                    "the window, in what this process still holds. One long "
                    "link is not an opening: a single misconfigured GPS can "
                    "fake any distance"),
    }


def _prop_vs_baseline(link: dict, base: dict, params: dict) -> dict:
    """Put the link's distance and the gate's own figure in one statement.

    This changes no detection. It reports what the numbers already say — most
    importantly, whether the link would still have been flagged had the gate
    been established, because on the live feed 78% of "anomalously long" links
    do not reach twice their own gate's average and 7% are shorter than it.
    """
    km = link.get("km")
    # Flag-time first (F-16). The current baseline has moved since, sometimes
    # all the way back to zero via a restart, and reading it produced two
    # confident opposite verdicts on one physical link an hour apart.
    at = link.get("at_flag") or {}
    ema = at.get("ema_km") or base.get("ema_km", base.get("mean_km"))
    base = dict(base)
    if at.get("ema_km"):
        base["samples"] = at.get("samples", base.get("samples", 0))
        base["established"] = at.get("established", base.get("established"))
    if not km or not ema:
        return {"comparable": False,
                "note": "no baseline figure for this gate, so the distance "
                        "cannot be placed against anything it has heard "
                        "before — see gate_baseline for why"}
    ratio = km / ema
    # The counterfactual, and it belongs to YOUNG gates only: what this gate's
    # own figures would have said had they been trusted. An established gate
    # is held to max(3*mean, mean + 4*sigma) (station_db._ingest_prop_link);
    # 3x the mean alone said "would still be flagged" of links a spread-out
    # young gate would not have flagged (F-2026-10-31-03).
    sigma = (at.get("sigma_km") if at.get("ema_km")
             else base.get("sigma_km")) or 0.0
    est_threshold = max(3.0 * ema, ema + 4.0 * sigma)
    would_survive = km >= est_threshold
    # The bar the decision actually used, off the link. Unlike the figures
    # above it cannot approach zero — the floor is folded into it — so
    # it is the ratio this bundle and the popup quote.
    thr = at.get("threshold_km")
    bar = at.get("gate_bar_km")
    times_thr = at.get("times_threshold")
    established = bool(base.get("established"))
    floor = float(params.get("min_km", 250.0))
    # Three cases, because two of them were being read out in one sentence and
    # that sentence was false in the third. A gate can be established by sample
    # count while the bar its own history sets sits UNDER the floor — then
    # "would it still be flagged if the gate were established" is not a
    # hypothetical at all, it is arithmetic against a near-zero number, and it
    # printed as corroboration: "3x that figure, which here would be 0 km, so
    # this link clears that bar". Measured on the live feed, this is not the
    # rare case (F-2026-08-16-01b).
    # Off the link when it is there; recomputed only for links recorded
    # before the flag existed.
    gate_decided = at.get("gate_decided")
    if gate_decided is None:
        gate_decided = established and bar is not None and float(bar) >= floor
    if gate_decided:
        reading = (
            "this gate has {n} samples and its own history set the bar at "
            "{b:.0f} km. The link cleared it by {x}x — {km:.0f} km against "
            "{b:.0f} km. That is the comparison the decision actually made."
        ).format(n=base.get("samples", 0), b=float(bar), x=times_thr, km=km)
    elif established:
        reading = (
            "this gate has {n} samples, so it counts as established — but the "
            "bar its own history sets is {b}, below the {f:.0f} km floor, so "
            "the floor is what this link had to clear, and it did by {x}x. "
            "The gate's history decided nothing here. Its average is {e:.1f} "
            "km, and the {r:.0f}x that average this link represents measures "
            "how near zero that average is, not how far the signal went — the "
            "gate next door would have produced a different number for the "
            "same distance."
        ).format(n=base.get("samples", 0),
                 b=("%.1f km" % float(bar)) if bar is not None
                   else "not recorded for this link",
                 f=floor, x=times_thr, e=ema, r=ratio)
    else:
        reading = (
            "{bar}this link is {r:.2f}x the figure this gate has produced so "
            "far ({e:.0f} km). An established gate is only flagged at or "
            "beyond 3x that figure or that figure plus 4 sigma, whichever is "
            "higher, which here would be {t:.0f} km, so this "
            "link {verdict}. The gate is NOT established ({n} of {need} "
            "samples), so the figure is itself weak — but it is the only "
            "thing measured about this gate, and reading it as no information "
            "at all is how a 12x outlier and a link shorter than its own gate "
            "average come to be described identically."
        ).format(
            bar=("it cleared the {f:.0f} km floor, which is what judged it, "
                 "by {x}x. Against the gate's own figure instead, ".format(
                     f=floor, x=times_thr) if times_thr else ""),
            r=ratio, e=ema, t=est_threshold,
            verdict=("clears that bar and would still be flagged"
                     if would_survive else
                     "does NOT reach it and would not have been flagged"),
            n=base.get("samples", 0),
            need=params.get("gate_min_samples", 20))
    return {
        "comparable": True,
        # What judged it.
        "threshold_km": thr,
        "times_threshold": times_thr,
        "gate_bar_km": bar,
        "gate_history_decided": gate_decided,
        "link_km": km,
        "gate_established": established,
        # The gate's own average, and the ratio to it. Present because it is
        # the only thing measured about a young gate — NOT as a headline.
        "gate_figure_km": round(ema, 1),
        "times_gate_figure": round(ratio, 2),
        # The counterfactual applies to a young gate and nothing else. On an
        # established one the real bar is known, so the question is not open
        # and a number here would only be read as a second opinion.
        "established_threshold_km": (None if established
                                     else round(est_threshold, 1)),
        "would_flag_if_gate_established": (None if established
                                           else would_survive),
        "ratio_note": (
            "quote times_threshold, not times_gate_figure. They answer "
            "different questions and can differ by three orders of magnitude: "
            "the first is how far past the bar the decision used this link "
            "sits, and its denominator can never fall below the {f:.0f} km "
            "floor. The second divides by what this gate usually hears, which "
            "on a gate that mostly hears its neighbours is a number near zero "
            "— one measured link read 5382x that way, and 2696x against the "
            "gate next door for the same distance."
        ).format(f=floor),
        "reading": reading,
    }


@routes.get("/api/prop/evidence")
async def get_prop_evidence(request: web.Request) -> web.Response:
    """Everything behind one propagation link's popup, as a portable bundle.

    The popup shows a distance. On its own that number means nothing: 400 km
    is an ordinary day for a mountain-top gate and a genuine opening for a
    rooftop one. What makes it a finding is the gate's own baseline and the
    fact that a second, unrelated sender did the same thing in the same field
    — and neither of those is on the map. So both travel with the link.
    """
    mgr: AgentManager = request.app["manager"]
    call = (request.query.get("call") or "").strip().upper()
    gate = (request.query.get("gate") or "").strip().upper()
    if not call or not gate:
        return web.json_response(
            {"error": "call and gate parameters required"}, status=400)
    try:
        want_ts = int(request.query.get("ts", "0"))
    except ValueError:
        want_ts = 0

    db = mgr._station_db
    link = None
    ring = [l for l in list(db._prop_links)
            if l.get("call") == call and l.get("gate") == gate]

    # The exact link asked for, before anything else. A sender beaconing every
    # 15 s puts twenty records for the same pair inside the 300 s tolerance
    # below, and the ring was walked newest-first — so a tolerance match
    # answered with a LATER link than the one requested, carrying a later
    # baseline, and every assertion the reader made compared two different
    # events. That is the circle this bundle exists to close, arriving through
    # the door the fix was not applied to: v3.2.81 taught check_prop_bundle to
    # send the timestamp and refuse on a mismatch, and stopped there. Measured
    # on the live feed 2026-08-25: SV6QAA-9 -> SV1QAA-10 answered ts+289 s for
    # six consecutive requests.
    if want_ts:
        link = next((dict(l) for l in reversed(ring)
                     if int(l.get("ts", 0) or 0) == want_ts), None)

    # Fallback, for a ts that came from a stored event rather than from the
    # ring: those are rounded to the event, not to the link. NEAREST within the
    # tolerance, never newest — newest is what produced the bug above.
    if link is None and ring:
        if not want_ts:
            link = dict(ring[-1])
        else:
            near = min(ring, key=lambda l: abs(int(l.get("ts", 0) or 0) - want_ts))
            if abs(int(near.get("ts", 0) or 0) - want_ts) <= 300:
                link = dict(near)

    loop = asyncio.get_event_loop()
    event = await loop.run_in_executor(
        None, station_db_module.find_prop_event,
        mgr._sta_db_path, call, gate, want_ts or int(time.time()))

    if link is None and event:
        # Scrubbed to a past opening: the link is no longer in the live ring
        # buffer, but the stored event still carries it. Same rule as the ring,
        # because this is the second door: an event's link list can hold the
        # same pair more than once — the ±3600 s event window is twelve times
        # the ring's tolerance — and taking the first match is the newest-wins
        # bug wearing a different hat.
        stored = [l for l in event["links"]
                  if l.get("call") == call and l.get("gate") == gate]
        if stored:
            if want_ts:
                stored.sort(key=lambda l: abs(int(l.get("ts", 0) or 0) - want_ts))
            link = dict(stored[0])
    if link is None:
        return web.json_response(
            {"error": f"no propagation link found for {call} via {gate}"},
            status=404)

    try:
        summary = db.prop_summary(max_links=0)
    except Exception:
        summary = {}
    # The counts F-09, F-22 and F-23 all want, read once. A failure here must
    # not cost the reader the rest of the bundle, so it degrades to empty and
    # _prop_opening_status reports "unknown" rather than inventing an absence.
    try:
        ctx = db.prop_link_context(link)
    except Exception as e:
        ctx = {"error": f"context unavailable: {e}"}
    try:
        cfg = mgr.get_config()
    except (Exception, SystemExit):
        cfg = {}
    ai_cfg = cfg.get("extensions", {}).get("ai_gateway", {})
    note = (event or {}).get("note", "") or link.get("note", "")

    return _evidence(request, {
        "schema": "aprs-agent.propagation-evidence/1",
        "generated_at": int(time.time()),
        "generated_by": {
            "app": "APRS-Agent", "version": cfg_module.VERSION,
            "station": cfg.get("callsign", ""),
        },
        "link": link,
        # The number the distance was judged against, AS IT STOOD AT THE FLAG.
        # This name carried the live figure until now, and the live figure
        # includes the event being judged plus everything that arrived after
        # it — 1 to 29 samples on the measured feed (F-2026-08-16-01).
        "gate_baseline": db.gate_baseline_at_flag(link),
        # The same gate as of this export, named for what it is. Both are
        # published because the pair is the finding: a baseline that has moved
        # a long way since the flag is itself worth seeing, and hiding it would
        # trade one silent substitution for another (F-16).
        "gate_baseline_now": db.gate_baseline(gate),
        # The two numbers above, RELATED. They were both already in this file
        # and never in the same sentence, and five independent readings proved
        # what that costs: a link at 0.7x its gate's own average and one at
        # 11.9x drew word-for-word the same verdict at the same confidence.
        # `established: false` was doing all the work in the reader's mind
        # while the figure that separates a real outlier from a non-event sat
        # two lines away, unrelated. So the relation is computed here rather
        # than left as arithmetic the reader is trusted to do — four of four,
        # then five of five, did not do it.
        "vs_gate_baseline": _prop_vs_baseline(link, db.gate_baseline_at_flag(link),
                                              db.prop_detection_params()),
        # The third question every outside reading has had to answer with
        # "unverified": whether the two stations are really where they say.
        "position_corroboration": _prop_position_corroboration(link),
        # The opening this link belongs to, if it was part of one. Absent
        # means the link was anomalous on its own but never met the
        # two-distinct-senders rule — which is not an opening.
        "opening": event,
        # `opening: null` was one word for three different situations, and a
        # reader could not tell them apart: nothing else was heard here, or
        # the rule is met right now and no event was written, or the link
        # simply predates what this process still holds. `state` names which
        # (F-09), and `context` carries the counts it was decided from —
        # including the same question asked of the receiving gate (F-22) and
        # the gate's own anomalous share (F-23).
        "opening_status": _prop_opening_status(event, ctx),
        "context": ctx,
        "detection": db.prop_detection_params(),
        "calibration": {
            "links_measured": summary.get("total_links", 0),
            "anomalous": summary.get("anomalous", 0),
            "gates_with_baselines": summary.get("gates", 0),
            # How many of those can no longer raise a flag at all: their own
            # bar has climbed past the ceiling, so nothing clears it. A reader
            # weighing "no opening was reported here" needs to know some of
            # the gates were incapable of reporting one (F-2026-08-26-01).
            "gates_that_can_no_longer_flag": summary.get("deaf_gates", 0),
            "distance_histogram": summary.get("hist", []),
        },
        "assessment": {
            "note": note, "automated": True,
            "provider": ai_cfg.get("provider", "") if note else "",
            "model": ai_cfg.get("model", "") if note else "",
        },
        "caveats": [
            "One long link is not an opening. The opening rule needs two or "
            "more distinct senders in the same field within 30 minutes, "
            "because a single misconfigured GPS can fake any distance.",
            "An absent `opening` is not the same as a negative finding. Read "
            "`opening_status.state`: only `single_sender` is the absence it "
            "looks like. `rule_met_not_recorded` means the rule IS met and no "
            "event was written, and `unknown` means this process cannot "
            "answer — usually a restart emptied the buffer these counts come "
            "from.",
            "`context.at_this_gate` groups by the receiving gate instead of "
            "by the midpoint field. One gate hearing several unrelated "
            "distant senders is stronger evidence than two links sharing a "
            "midpoint, and the field rule cannot see it. It is reported here "
            "and acted on nowhere: a gate that is not where it says it is "
            "would otherwise manufacture openings out of everything it "
            "hears.",
            "Distance is computed from positions the stations transmitted "
            "themselves. A wrong position produces a wrong distance, and the "
            "station will not know it. position_corroboration checks each "
            "position against the area its own callsign prefix is allocated "
            "to — the only independent fact available here. Read its two "
            "directions differently: agreement is weak evidence, because most "
            "errors land inside the right country anyway, while disagreement "
            "is ambiguous between a wrong position and an operator "
            "transmitting away from home.",
            "The gate baseline is a smoothed average that the link itself "
            "then updates, so a permanently unusual gate slowly becomes its "
            "own normal and stops being flagged. gate_baseline is the figure "
            "as it stood when the flag was raised; gate_baseline_now is the "
            "same gate at export time and will usually differ, because the "
            "judged event and everything after it are folded into it. Judge "
            "the link by the first and read the second as what happened next.",
            "Read vs_gate_baseline before concluding from `established: "
            "false` that nothing is known. On the live feed 78% of flagged "
            "links do not reach twice their own gate's figure and 7% are "
            "SHORTER than it, while a small tail runs to 12x and 19x. Those "
            "are not the same finding, and an unestablished baseline is weak "
            "evidence rather than no evidence.",
            "The assessment note is machine-generated and unreviewed.",
        ],
    })


@routes.get("/api/prop/history")
async def get_prop_history(request: web.Request) -> web.Response:
    """Links of propagation events near ?ts= (map timeline scrubbing)."""
    mgr: AgentManager = request.app["manager"]
    try:
        ts = int(request.query.get("ts", "0"))
    except ValueError:
        ts = 0
    loop = asyncio.get_event_loop()
    links = await loop.run_in_executor(
        None, station_db_module.load_prop_history, mgr._sta_db_path, ts)
    return web.json_response({"links": links})


# Fourteen days of the kept view in one read: ~15,000 rows after fan-out
# folding (F-2026-12-05-08). Until v3.3.44 the page asked for 2,000, about
# 36 hours, under a label that said fourteen days.
_KEPT_READ_MAX = 20000


def _kept_query(request: web.Request) -> "tuple[int, Optional[int]]":
    """(limit, since) of a kept read; `since` asks only for what is new."""
    try:
        limit = max(1, min(_KEPT_READ_MAX, int(request.query.get("limit", 1000))))
    except (TypeError, ValueError):
        limit = 1000
    try:
        since = int(request.query.get("since") or 0) or None
    except (TypeError, ValueError):
        since = None
    return limit, since


def _json_gz(request: web.Request, data: dict) -> web.Response:
    """A JSON response compressed when the client takes it: fourteen days of
    messages is ~2 MB of JSON and a fifth of that gzipped."""
    resp = web.json_response(data)
    if "gzip" in request.headers.get("Accept-Encoding", ""):
        resp.enable_compression()
    return resp


def mark_unanswered(m: dict) -> dict:
    """Tag a message to the gateway that the gateway acks and does not answer.

    A sign-off on its own (73, tnx, QRT) or an automatic reply is acked and
    left unanswered on purpose (F-2026-11-25-01). The ack is not a message,
    so the Messages tab showed such a row with nothing after it, which reads
    as a gateway that missed it (F-2026-12-07-01). `noans` names why:
    "signoff" or "auto". The gateway's own test decides, so the label and
    the behaviour cannot drift apart.
    """
    if m.get("dir") == "rx" and m.get("channel") == "AI" and "noans" not in m:
        from extensions.ai_gateway_ext import _not_for_answer
        why = _not_for_answer(m.get("text") or "")
        if why:
            m["noans"] = "signoff" if why == "a sign-off" else "auto"
    return m


async def _read_kept(mgr: "AgentManager", limit: int, channel: Optional[str],
                     services: bool = False,
                     since: Optional[int] = None) -> list:
    """The stored message history plus the batch still waiting for the next
    persistence tick, oldest first."""
    msgs = await asyncio.get_event_loop().run_in_executor(
        None, station_db_module.read_messages, mgr._sta_db_path, limit,
        channel, services, since)
    # A row's channel is the label its alias had when it was stored. An alias
    # dropped since keeps the old label for the rest of the 14 days: `EMAIL`,
    # the public APRS e-mail service's address, was this install's e-mail
    # alias until 2026-11-29 (F-2026-11-29-01), and its 404 stored rows showed
    # in the DMW services view as this service's traffic (F-2026-12-05-06).
    # The live map decides, as it does for every new message.
    cmap = getattr(mgr, "_channel_map", None)
    if cmap:
        fixed = []
        for m in msgs:
            ch = m.get("channel") or "APRS"
            if ch != "APRS":
                who = m.get("to") if m.get("dir") == "rx" else m.get("from")
                now_ch = cmap.get((who or "").upper(), "APRS")
                if now_ch != ch:
                    m = dict(m, channel=now_ch)
                    if (channel and now_ch != channel) or (services and now_ch == "APRS"):
                        continue
            fixed.append(m)
        msgs = fixed
    # Anything still waiting for the next persistence tick would otherwise
    # be missing from a view whose whole promise is that nothing is lost.
    seen = {(m["ts"], m["from"], m["to"], m["text"]) for m in msgs}
    for m in mgr._msg_pending:
        # The pending batch is whatever the last minute heard, so it has to
        # obey the same channel the query asked for - without this, asking
        # for the gateway's conversation came back with world traffic
        # mixed into the last sixty seconds of it.
        if channel and (m.get("channel") or "") != channel:
            continue
        if services and (m.get("channel") or "APRS") == "APRS":
            continue
        if since and (m.get("ts") or 0) < since:
            continue
        if (m.get("ts"), (m.get("from") or "").upper(),
                (m.get("to") or "").upper(), m.get("text")) not in seen:
            msgs.append(m)
    msgs.sort(key=lambda m: m.get("ts") or 0)
    # Stored rows carry no label; the channel is the one fixed above
    for m in msgs:
        mark_unanswered(m)
    return msgs


@routes.get("/api/messages")
async def get_messages(request: web.Request) -> web.Response:
    """Recent APRS messages (newest last), everything, for the operator.

    The public app has its own handler on the same path, get_public_messages,
    which serves a filtered copy.

    `?kept=1` serves the stored history instead of the live ring: the
    gateway's own conversation and anything touching the station filter, up to
    fourteen days. The ring is twelve minutes of world feed and survives no
    restart, which is the whole reason the table exists.
    """
    mgr: AgentManager = request.app["manager"]
    if request.query.get("kept") in ("1", "true", "yes"):
        limit, since = _kept_query(request)
        # `channel=AI` reads the gateway's own conversation on its own. Without
        # it the newest rows win and the operator-scope traffic this table also
        # keeps buries it: measured 2026-09-23, the newest 2000 rows carried 29
        # of the 257 gateway messages stored.
        channel = (request.query.get("channel") or "").strip() or None
        # `services=1`: everything but APRS, i.e. what reached DMWGPT and the
        # bridge aliases and what they sent, without the station-filter
        # traffic that buries it in the newest rows
        services = (not channel
                    and request.query.get("services") in ("1", "true", "yes"))
        msgs = await _read_kept(mgr, limit, channel, services, since)
        return _json_gz(request, {"msgs": msgs, "kept": True})
    return web.json_response({"msgs": list(mgr._messages)})


# ── Messages on the public page (2026-12-05, F-2026-12-05-05) ──
# Until v3.3.42 the Messages tab was admin-only, on the reasoning that message
# bodies can carry private details. Measured that day over the 14-day store:
# the APRS and gateway channels held 49 messages with an e-mail address and
# 30 with a phone number (WhatsApp/SMS gateway traffic, "@+90..."), and the
# bridge channels (Email 404, Telegram 2) are the operator's service record.
# What the public page gets is therefore narrower than the admin view:
#   - APRS and AI (DMWGPT) channels only; bridge traffic never
#   - e-mail addresses and phone-like numbers masked in the text
#   - nothing to or from a station that sent NOLOOKUP to the gateway, which
#     the Data note promises is left out of other people's lookups
_PUBLIC_MSG_CHANNELS = ("APRS", "AI")
_MSG_EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
# Ten digits or more, written with spaces, dashes or brackets; not glued to a
# word or a decimal point, so frequencies (144.800 144800), coordinates and
# packet counts stay as they are. A date with a time (2026-12-05 10:00) has
# ten digits too and is left alone by name.
_MSG_PHONE_RE = re.compile(r"(?<![\w.])\+?\d[\d \-()]{8,}\d(?![\w.])")
_MSG_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _mask_phone(m: "re.Match") -> str:
    s = m.group(0)
    n = sum(c.isdigit() for c in s)
    if n < 10 or _MSG_DATE_RE.match(s):
        return s
    out, i = [], 0
    for c in s:
        if c.isdigit():
            i += 1
            c = c if i > n - 2 else "\u2022"
        out.append(c)
    return "".join(out)


def mask_message_text(text: str) -> str:
    """E-mail addresses keep their domain, numbers their last two digits."""
    text = _MSG_EMAIL_RE.sub(lambda m: "\u2022\u2022\u2022@" + m.group(1),
                             text or "")
    return _MSG_PHONE_RE.sub(_mask_phone, text)


def _base_call(call: Optional[str]) -> str:
    return (call or "").split("-")[0].strip().upper()


def public_messages(msgs: list, optout: "frozenset | set") -> list:
    """The copy of `msgs` a public visitor may see (see above)."""
    out = []
    for m in msgs:
        if (m.get("channel") or "APRS") not in _PUBLIC_MSG_CHANNELS:
            continue
        if _base_call(m.get("from")) in optout or _base_call(m.get("to")) in optout:
            continue
        p = dict(m)
        p["text"] = mask_message_text(m.get("text") or "")
        out.append(p)
    return out


_optout_cache: tuple = ("", -1.0, frozenset())


def _optout_calls(mgr: "AgentManager") -> frozenset:
    """Base callsigns that sent NOLOOKUP to the gateway, re-read when the
    file changes. Shared by the search and the public messages."""
    global _optout_cache
    from extensions.ai_gateway_ext import _OPTOUT_FILE
    if not mgr.config_path:
        return frozenset()
    path = Path(mgr.config_path).with_name(_OPTOUT_FILE)
    try:
        mtime = path.stat().st_mtime
        if _optout_cache[0] == str(path) and _optout_cache[1] == mtime:
            return _optout_cache[2]
        calls = frozenset(ln.strip().upper() for ln in
                          path.read_text(encoding="ascii").split() if ln.strip())
    except OSError:
        return frozenset()
    _optout_cache = (str(path), mtime, calls)
    return calls


# A visitor opening a kept view reads fourteen days; one read per query
# shape per 15 s serves all of them. Refreshes ask with `since` and are not
# cached.
_PUB_KEPT_TTL = 15.0
_pub_kept_cache: "dict[tuple, tuple[float, list]]" = {}


async def get_public_messages(request: web.Request) -> web.Response:
    """/api/messages on the public app: APRS and DMWGPT messages, filtered
    and masked (public_messages). `kept=1` and `channel=AI` as on the admin
    app; `services` is not offered - it is bridge traffic."""
    mgr: AgentManager = request.app["manager"]
    optout = _optout_calls(mgr)
    if request.query.get("kept") not in ("1", "true", "yes"):
        return web.json_response(
            {"msgs": public_messages(list(mgr._messages), optout)})
    limit, since = _kept_query(request)
    channel = "AI" if request.query.get("channel") == "AI" else None
    if since:
        # a refresh: small, and its key is per visitor - not cached
        msgs = await _read_kept(mgr, limit, channel, since=since)
    else:
        key = (limit, channel)
        now = time.monotonic()
        hit = _pub_kept_cache.get(key)
        if hit and now - hit[0] < _PUB_KEPT_TTL:
            msgs = hit[1]
        else:
            msgs = await _read_kept(mgr, limit, channel)
            _pub_kept_cache[key] = (now, msgs)
    return _json_gz(request, {"msgs": public_messages(msgs, optout),
                              "kept": True})


@routes.get("/api/silence/range")
async def get_silence_range(request: web.Request) -> web.Response:
    """Time range of stored silence snapshots (map timeline slider bounds)."""
    mgr: AgentManager = request.app["manager"]
    rng = await asyncio.get_running_loop().run_in_executor(
        None, station_db_module.silence_history_range, mgr._sta_db_path)
    return web.json_response({"range": rng})


@routes.get("/api/silence/history")
async def get_silence_history(request: web.Request) -> web.Response:
    """Silence-cell snapshot nearest to ?ts= (map timeline scrubbing)."""
    mgr: AgentManager = request.app["manager"]
    try:
        ts = int(request.query.get("ts", "0"))
    except ValueError:
        ts = 0
    snap = await asyncio.get_running_loop().run_in_executor(
        None, station_db_module.load_silence_history, mgr._sta_db_path, ts)
    return web.json_response(snap)


@routes.get("/api/stations/{callsign}")
async def get_station(request: web.Request) -> web.Response:
    mgr: AgentManager = request.app["manager"]
    callsign = request.match_info["callsign"].upper()
    rec = mgr._station_db.get_one(callsign)
    if rec is None:
        raise web.HTTPNotFound()
    return web.json_response(rec)


@routes.get("/api/search")
async def search_stations(request: web.Request) -> web.Response:
    """The map's callsign search, aprs.fi style: TA3HX* for every SSID.

    Not under /api/stations/, where the {callsign} route would take "search"
    for a station. Stations that sent NOLOOKUP to the gateway are left out:
    the Data note promises they are left out of other people's lookups, and
    a search is one. The scan walks ~300,000 calls, so it runs off the loop.
    """
    mgr: AgentManager = request.app["manager"]
    q = request.query.get("q", "")
    optout = _optout_calls(mgr)
    ok = station_db_module.callsign_query(q) is not None
    total, results = (0, [])
    if ok:
        total, results = await asyncio.get_running_loop().run_in_executor(
            None, mgr._station_db.search, q, optout, 20)
    return web.json_response({"q": q, "ok": ok, "total": total,
                              "results": results})


@routes.get("/logo.svg")
async def logo_svg(request: web.Request) -> web.Response:
    """The project mark, square-cropped and transparent — one file for the
    dark app header and the light project site alike."""
    svg = _STATIC_DIR / "logo.svg"
    if svg.exists():
        return web.FileResponse(svg, headers=_REVALIDATE)
    raise web.HTTPNotFound()


@routes.get("/favicon.ico")
async def favicon(request: web.Request) -> web.Response:
    ico = _resolve_path("aprs-agent.ico")
    if ico.exists():
        return web.FileResponse(ico, headers=_REVALIDATE)
    raise web.HTTPNotFound()


@routes.get("/aprs-symbols-24-{table}.png")
async def symbols(request: web.Request) -> web.Response:
    table = request.match_info["table"]
    if table not in ("0", "1", "2"):
        raise web.HTTPNotFound()
    img = _resolve_path(f"aprs-symbols-24-{table}.png")
    if img.exists():
        return web.FileResponse(img, headers=_DAY_CACHE)
    raise web.HTTPNotFound()


# ── App lifecycle ───────────────────────────────────────────────────────────

@web.middleware
async def _same_origin_only(request: web.Request, handler):
    """Refuse cross-site state changes.

    The admin panel is protected by a session cookie, and a cookie is attached
    by the browser no matter which site caused the request — so any page the
    operator happens to visit could POST to /api/config or /api/stop. aiohttp
    reads the body as JSON without consulting Content-Type, so such a request
    does not even need a preflight to be accepted.

    Browsers default to SameSite=Lax, which already blocks most of this, but
    that is the browser's policy and not ours. When a request carries an Origin
    that is not ours, it is refused here.

    Server-to-server callers (the WhatsApp webhook) send no Origin at all and
    are unaffected; they authenticate by HMAC instead.
    """
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin")
        if origin:
            from urllib.parse import urlsplit
            src = urlsplit(origin).netloc.lower()
            # ProxyPreserveHost is the norm, but fall back to the forwarded
            # host so a proxy that rewrites Host cannot lock the operator out
            # of their own admin panel.
            allowed = {h.lower() for h in (
                request.headers.get("Host", ""),
                request.headers.get("X-Forwarded-Host", ""),
            ) if h}
            # A sandboxed frame sends "Origin: null", whose netloc is empty:
            # a header that is there but names no host is foreign too
            # (F-2026-10-31-01)
            if not src or src not in allowed:
                print(f"[web] cross-origin {request.method} {request.path} "
                      f"from {origin} refused", file=sys.stderr)
                raise web.HTTPForbidden(text="cross-origin request refused")
    return await handler(request)


def _build_public_app(mgr: "AgentManager") -> web.Application:
    """Read-only public app: monitoring page + whitelisted GET endpoints.

    Admin endpoints (config read/write, start/stop, webhooks) are simply not
    registered here — this port can be exposed to the internet while the main
    admin port stays on the local network.
    """
    papp = web.Application(middlewares=[_public_not_found])
    papp["manager"] = mgr
    papp["public"] = True
    papp.add_routes([
        web.get("/", public_index),
        web.get("/ws", public_websocket_handler),
        web.get("/manifest.json", manifest),
        web.get("/sw.js", service_worker),
        web.get("/icon-{size}.png", pwa_icon),
        web.get("/favicon.ico", favicon),
        web.get("/logo.svg", logo_svg),
        web.get(r"/{name:leaflet-1\.9\.4\.(?:js|css)}", leaflet_asset),
        web.get("/robots.txt", public_robots),
        web.get("/sitemap.xml", public_sitemap),
        web.get("/llms.txt", public_llms),
        web.get("/feed/silence.atom", silence_feed),
        web.get("/feed/prop.atom", prop_feed),
        web.get("/embed/status", embed_status),
        web.get("/embed/prop", embed_prop),
        web.get("/embed/", embed_builder),
        web.get("/embed", embed_builder),
        web.get("/aprs-symbols-24-{table}.png", symbols),
        web.get("/api/info", info),
        web.get("/api/counters", counters),
        web.get("/api/status", get_status),
        web.get("/api/stations", get_stations),
        web.get("/api/stations/{callsign}", get_station),
        web.get("/api/clusters", get_clusters),
        web.get("/api/search", search_stations),
        # APRS and DMWGPT messages, bridges left out, addresses and numbers
        # masked, NOLOOKUP stations excluded (get_public_messages)
        web.get("/api/messages", get_public_messages),
        web.get("/api/silence", get_silence),
        # The evidence behind a popup, for re-analysis elsewhere. Built from
        # the same facts /api/silence and /api/missing already serve, plus the
        # detection parameters and the provider/model name behind the shown
        # note — no keys, no paths, no config.
        web.get("/api/silence/evidence", get_silence_evidence),
        # Same facts /api/silence already exposes (callsigns, positions,
        # silence times), just organised for triage — nothing new is revealed.
        web.get("/api/missing", get_missing),
        web.get("/api/silence/range", get_silence_range),
        web.get("/api/silence/history", get_silence_history),
        web.get("/api/prop", get_prop),
        web.get("/api/prop/evidence", get_prop_evidence),
        web.get("/api/prop/history", get_prop_history),
    ])
    return papp


def _rss_mb() -> Optional[float]:
    """Resident memory of this process in MB, or None where /proc is absent."""
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


async def _persist_loop(mgr: "AgentManager") -> None:
    """Flush station records to SQLite once a minute; every 10 minutes also
    record a silence-cell snapshot for the map timeline."""
    tick = 0
    while True:
        await asyncio.sleep(60)
        tick += 1
        # One line a day in the journal, five minutes after start and every
        # 24 h after. Two samples could not say whether memory grows over an
        # uptime (AUDIT-2026-09-15 §5); a daily series can.
        if tick % 1440 == 5:
            rss = _rss_mb()
            if rss is not None:
                print(f"[health] rss {rss:.0f} MB, up {tick // 60} h",
                      file=sys.__stderr__)
        try:
            # Only what was heard this minute; everything once an hour, so
            # a change made outside a packet is never more than an hour
            # from disk (F-2026-11-18-02).
            await asyncio.get_event_loop().run_in_executor(
                None, mgr._station_db.save_sqlite, mgr._sta_db_path,
                tick % 60 == 0)
        except Exception as e:
            print(f"[station-db] SQLite save failed: {e}", file=sys.__stderr__)
        # Two minutes after start, then hourly: stations not heard for 30
        # days leave the registry and the database (F-2026-12-03-03).
        if tick % 60 == 2:
            try:
                gone, rows = await asyncio.get_event_loop().run_in_executor(
                    None, mgr._station_db.prune_unheard, mgr._sta_db_path)
                if gone or rows:
                    print(f"[station-db] pruned {gone} stations ({rows} rows) "
                          f"not heard for 30 days", file=sys.__stderr__)
            except Exception as e:
                print(f"[station-db] prune failed: {e}", file=sys.__stderr__)
        if mgr.running:
            # Checkpoint the lifelong counter so a crash costs at most a minute
            await asyncio.get_event_loop().run_in_executor(None, mgr._save_uptime)
            # Messages worth keeping ride the same minute. Taken by swap so
            # the ingest path never waits on SQLite, and put back on failure
            # rather than dropped — a minute of the gateway's own conversation
            # is not something to lose quietly.
            if mgr._msg_pending:
                batch, mgr._msg_pending = mgr._msg_pending, []
                try:
                    await asyncio.get_event_loop().run_in_executor(
                        None, station_db_module.record_messages,
                        mgr._sta_db_path, batch)
                    # Who asked, tallied in the same tick. The message table
                    # keeps fourteen days; this keeps the count.
                    await asyncio.get_event_loop().run_in_executor(
                        None, station_db_module.record_gateway_users,
                        mgr._sta_db_path, batch)
                except Exception as e:
                    mgr._msg_pending[0:0] = batch
                    print(f"[station-db] message history failed: {e}",
                          file=sys.__stderr__)
            # Read back off the loop and cached: /api/status is polled by
            # every open map, and a query per poll is the shape of fault
            # F-2026-09-15-01.
            try:
                mgr._gw_stats = await asyncio.get_event_loop().run_in_executor(
                    None, station_db_module.gateway_stats, mgr._sta_db_path)
            except Exception as e:
                print(f"[station-db] gateway stats failed: {e}",
                      file=sys.__stderr__)
        if tick % 10 == 0 and mgr.running:
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, mgr._station_db.record_silence_history,
                    mgr._sta_db_path, dict(mgr._silence_ai_notes),
                    dict(mgr._silence_active))
            except Exception as e:
                print(f"[station-db] history snapshot failed: {e}",
                      file=sys.__stderr__)
            # Weather-service warnings seen since the last flush. Recorded and
            # read by nothing: a silence cell can only be correlated against a
            # warning that was ACTIVE at the time, and the registry cannot say
            # that — an NWS callsign is reused for every product from that
            # office, so it holds one timestamp and no history. Fourteen days
            # of this table is what makes the question answerable
            # (F-2026-08-26-10). Off the event loop like its neighbour, and a
            # failure here must not cost the silence snapshot above.
            try:
                rows = mgr._station_db.take_hazards()
                if rows:
                    await asyncio.get_event_loop().run_in_executor(
                        None, station_db_module.record_hazards,
                        mgr._sta_db_path, rows)
            except Exception as e:
                print(f"[station-db] hazard record failed: {e}",
                      file=sys.__stderr__)


async def on_startup(app: web.Application) -> None:
    mgr: AgentManager = app["manager"]
    # Kept running, not merely started (AUDIT-2026-10-08 F1): the log task is
    # the one whose death cost twelve hours on 2026-10-07.
    app["log_task"] = mgr.keep_running("log", mgr.broadcast_logs)
    app["persist_task"] = mgr.keep_running("persist", lambda: _persist_loop(mgr))
    if mgr.start_watchdog():
        print("[health] watchdog on: a log task stalled for "
              f"{mgr._STALL_EXIT_S:.0f}s ends the process for systemd",
              file=sys.__stderr__)
    # Build the silence-cell cache once, in the background, so the first
    # operator request after a restart is not the one that pays for it. Cold,
    # that rebuild costs about a second on a large registry — long enough for
    # a browser to abandon a clipboard write, which is exactly how the first
    # click after a restart came to fail while every later one worked.
    app["cells_warm_task"] = asyncio.create_task(
        silence_cells_cached(mgr._station_db, mgr._sta_db_path))
    # The map's station rows likewise: the first map request after a start
    # waited for their first full build, 5.6 s on the server (F-2026-12-03-08).
    # A request that comes while this runs waits only for the rest of it.
    # And they are kept fresh from then on.
    app["slim_warm_task"] = mgr.keep_running(
        "map rows", lambda: _slim_keep_fresh(mgr._station_db))
    # Optional read-only public server on a separate port. A broken config
    # raises ConfigError; the admin app must still come up so the operator
    # can see the error and fix the file.
    try:
        pport = int(mgr.get_config().get("public_port", 0) or 0)
    except Exception:
        pport = 0
    if pport:
        prunner = web.AppRunner(_build_public_app(mgr))
        await prunner.setup()
        await web.TCPSite(prunner, "0.0.0.0", pport).start()
        app["public_runner"] = prunner
        print(f"[public] Read-only monitoring page → port {pport}",
              file=sys.__stderr__)
    try:
        cfg = mgr.get_config()
        if cfg.get("auto_start_agent", False):
            mgr.start()
    except (Exception, SystemExit):
        pass


async def on_shutdown(app: web.Application) -> None:
    app["log_task"].cancel()
    app["persist_task"].cancel()
    mgr: AgentManager = app["manager"]
    # Close live WebSockets first. Their handlers sit in `async for _ in ws`
    # until the client disconnects, and aiohttp's graceful shutdown waits for
    # them — with a browser attached that wait runs out systemd's stop timeout
    # and the process is SIGKILLed before it can save anything.
    for ws in list(mgr._ws_clients) + list(mgr._public_ws):
        try:
            await ws.close(code=WSCloseCode.GOING_AWAY,
                           message=b"server shutdown")
        except Exception:
            pass
    mgr._ws_clients.clear()
    mgr._public_ws.clear()
    if "public_runner" in app:
        try:
            await app["public_runner"].cleanup()
        except Exception:
            pass
    if mgr.running:
        mgr.stop()
    try:
        mgr._station_db.save_sqlite(mgr._sta_db_path)
        mgr._save_uptime()
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(
        description="APRS-Agent Web GUI — browser-based interface",
    )
    parser.add_argument(
        "-c", "--config", default=str(_DEFAULT_CFG),
        help="Path to config file (default: ./aprsconfig.toml)",
    )
    parser.add_argument(
        "-p", "--port", type=int, default=8080,
        help="Web server port (default: 8080)",
    )
    parser.add_argument(
        "--host", default="0.0.0.0",
        help="Listen address (default: 0.0.0.0 = all interfaces)",
    )
    parser.add_argument(
        "--no-browser", action="store_true",
        help="Don't auto-open browser on startup",
    )
    args = parser.parse_args()

    mgr = AgentManager(args.config)

    app = web.Application(middlewares=[_same_origin_only])
    app["manager"] = mgr
    app.add_routes(routes)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    url = f"http://{'localhost' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    print(f"APRS-Agent Web GUI → {url}", file=sys.__stderr__)

    if sys.platform == "win32" and not args.no_browser:
        def _open():
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    # Bound the graceful-shutdown wait well under systemd's stop timeout, so a
    # stuck connection can never turn a restart into a SIGKILL.
    web.run_app(app, host=args.host, port=args.port, print=None,
                shutdown_timeout=15)


if __name__ == "__main__":
    main()
