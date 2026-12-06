#!/usr/bin/env python3
"""Fail if earthquake Objects are back on the map by default, or if the test
that picks them out takes in something that is not one.

F-2026-12-05-02: several stations turn the same national and USGS
catalogues into APRS Objects, each quake under a new name that is never
killed. 295 were heard in 24 h on 2026-12-05 from at least four sources,
many below M2.5, and the map drew every one, on top of its own USGS layer.

What must hold (no network):

  1. is_quake_object() takes the stored formats of real quake objects and
     refuses a Winlink object with the \\Q symbol, an air-quality object, a
     road warning, and stations (not objects) that beacon quake text
  2. the map row of a quake object carries quake_obj, any other row lacks
     the key
  3. slim_clusters(quake_obj=False) neither counts nor returns them;
     the default still does
  4. /api/clusters reads quake_obj, passes it on, and puts it in the ETag
  5. static/index.html: a legend checkbox, off unless remembered on; the
     clusters request carries quake_obj; renderMap and drawViewport skip
     hidden rows
  6. the legend's checkboxes take clicks: the legend itself lets them
     through to the map, and the suspect-links box could not be ticked on a
     desktop from v3.2.165 to v3.3.40
  7. F-2026-12-06-01, from M4.0 a quake object is on the map unasked, drawn
     with the quake symbol: quake_magnitude() reads every stored format, a
     year is not a magnitude; the row carries quake_mag; slim_clusters
     (quake_obj=False) counts an M5.4 and still not an M2.9; the page shows
     quake_mag >= QUAKE_MAP_MIN_MAG (the same number as station_db's) and
     mapIcon() draws a quake object as \\Q

Usage:  python tools/check_map_quake_objects.py
Exit code 1 on failure.
"""
from __future__ import annotations

import inspect
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import station_db  # noqa: E402
from station_db import StationDB, StationRecord  # noqa: E402

# Stored comments as found in the registry on 2026-12-05 (object name,
# symbol, comment). For an object the comment is its whole information field.
QUAKES = [
    ("EQ5DEB6BB", "!", ";EQ5DEB6BB*041033z3801.51N\\03739.72E!M2.9 "
     "KUCUKLU-DOGANSEHIR (MALATYA) D:6.2"),
    ("050504-01", "Q", ";050504-01*050504z4052.27N\\03144.74EQM=3.4 "
     "BOLU BAGISLAR-"),
    ("6000ufap", "!", ";6000ufap *021620z4054.89N\\03415.55E!Earthquake 5.4 "
     "| 21 km ESE of Tosya, Turkey | depth 1"),
    ("030102q44", "Q", ";030102q44*030102z1442.48N\\09239.29WQ 4.4 69.317km "
     "Dec03 25W of Puerto Madero"),
    ("040449q30", "Q", ";040449q30*040449z5520.00N\\16030.00WQ 3 35km Nov04 "
     "203S of Sand Point"),
    ("47886272", "Q", ";47886272 *081658z3900.00N\\01624.00EQSisma MAG:3.5 "
     "3 km SE Serrastretta (CZ)"),
    ("EQ-1.1M", "Q", ";EQ-1.1M  *101010z3800.00N\\02300.00EQSeismos 1.1R "
     "Vathos 11km (NOA)"),
    ("EQ0AC9CEE", "Q", ";EQ0AC9CEE*101717z2800.00N\\01500.00WQIGN TERREMOTO "
     "| Magnitud 3 | Profundidad 30km"),
]
NOT_OBJECTS = [   # stations: beacon quake text, are not quake reports
    ("TA4QA-3", ">", "!3632.93N/03159.65E>EQ M2.0 SERIK ANTALYA 98KM"),
    ("BV3QA-14", "Q", "!2454.60N\\12148.00EQ2026-07-26T20:36:17+08:00 "
     "earthquake No. 051"),
]
OTHER_OBJECTS = [
    ("KH6Q", "Q", ";KH6Q     *181150z2213.  NW15927.  Wa145.030MHz Winlink "
     "VARA FM Wide Gateway"),
    ("AIR-QUAL", "{", ";AIR-QUAL *101000z1000.00N\\07500.00W{AQI-ICA: 44 "
     "(Buena) (O3: 56.9ug)"),
    ("F578", "!", ";F578     *171845z6449.10N\\02038.23W!ROAD WARNING"),
    ("D238EE994", "!", ";D238EE994*050900z4803.68N\\01025.21E!DWD L2 FROST "
     "ENDE 05.12"),
    # the first version of the test took the town for a quake
    ("TRAFB6216", "'", ";TRAFB6216*161602z4025.77N\\07521.00W'TRAFFIC "
     "ACCIDENT 600 BLOCK S WEST END BLVD (QUAKERTOWN)"),
]


def rec(cs: str, sym: str, comment: str, obj: bool, lat=39.0, lon=33.0,
        age=60.0) -> StationRecord:
    r = StationRecord(cs)
    r.symbol, r.symbol_table = sym, "\\"
    r.comment, r.is_object = comment, obj
    r.station_type = "quake" if sym == "Q" else "unknown"
    r.packet_count, r.last_seen = 1, time.time() - age
    r.first_seen = r.last_seen - 10
    r.lat, r.lon = lat, lon
    return r


def main() -> int:
    p: list[str] = []
    f = getattr(station_db, "is_quake_object", None)

    # 1 ---------------------------------------------------------------
    if f is None:
        p.append("1: station_db has no is_quake_object()")
    else:
        for cs, sym, c in QUAKES:
            if not f(rec(cs, sym, c, True)):
                p.append(f"1: quake object {cs} not recognised")
        for cs, sym, c in NOT_OBJECTS:
            if f(rec(cs, sym, c, False)):
                p.append(f"1: station {cs} taken for a quake object")
        for cs, sym, c in OTHER_OBJECTS:
            if f(rec(cs, sym, c, True)):
                p.append(f"1: object {cs} taken for a quake")

    # 2-3 -------------------------------------------------------------
    db = StationDB()
    q = rec(*QUAKES[0], True, lat=38.0, lon=37.6)
    s = rec("TA1AAA", "#", "!3800.00N/03760.00E#digi", False,
            lat=38.0, lon=37.7)
    for r in (q, s):
        db._stations[r.callsign] = r
    db._slim_cache = None
    rows = {r["callsign"]: r for r in db._slim_all()}
    if rows.get(q.callsign, {}).get("quake_obj") is not True:
        p.append("2: the quake object's map row has no quake_obj")
    if "quake_obj" in rows.get("TA1AAA", {}):
        p.append("2: a station's map row carries quake_obj")
    box = (37.0, 37.0, 39.0, 38.0)
    try:
        _, all_n = db.slim_clusters(box, 0.01, 86400)
        cl, hid_n = db.slim_clusters(box, 0.01, 86400, quake_obj=False)
    except TypeError:
        p.append("3: slim_clusters() takes no quake_obj")
    else:
        if all_n != 2:
            p.append(f"3: default count {all_n}, want 2")
        if hid_n != 1 or any(c.get("quake_obj") for c in cl):
            p.append(f"3: quake_obj=False counted {hid_n}, want 1")

    # 4 ---------------------------------------------------------------
    import web_gui
    src = inspect.getsource(web_gui.get_clusters)
    if 'query.get("quake_obj"' not in src:
        p.append("4: /api/clusters does not read quake_obj")
    if not re.search(r"slim_clusters,.*\bqo\)", src):
        p.append("4: /api/clusters does not pass quake_obj on")
    if not re.search(r"etag = \(?f'[^\n]*\{int\(qo\)\}", src):
        p.append("4: the clusters ETag does not carry quake_obj")

    # 5 ---------------------------------------------------------------
    page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<input type="checkbox" id="leg-quakeobj"([^>]*)>', page)
    if not m:
        p.append("5: no leg-quakeobj checkbox in the legend")
    elif "checked" in m.group(1):
        p.append("5: the checkbox starts checked")
    if not re.search(r"let mapShowQuakeObj=false;", page):
        p.append("5: quake objects are not hidden by default")
    if "&quake_obj='+(mapShowQuakeObj?1:0)" not in page:
        p.append("5: the clusters request does not carry quake_obj")
    rm = re.search(r"function renderMap\(\)\{(.*?)\n\}", page, re.S)
    if not rm or "mapShown(r)" not in rm.group(1):
        p.append("5: renderMap draws hidden quake objects")
    dv = re.search(r"function drawViewport\(\)\{(.*?)\n\}", page, re.S)
    if not dv or "mapShown(r)" not in dv.group(1):
        p.append("5: drawViewport draws hidden quake objects")

    # 6: the legend passes clicks to the map (pointer-events:none); its
    # checkboxes must take them back, or they cannot be ticked on a desktop
    opt = re.search(r"\.map-legend \.leg-opt\{([^}]*)\}", page)
    if not opt or "pointer-events:auto" not in opt.group(1):
        p.append("6: the legend's checkboxes cannot be clicked on a desktop")

    # 7 ---------------------------------------------------------------
    want = {"EQ5DEB6BB": 2.9, "050504-01": 3.4, "6000ufap": 5.4,
            "030102q44": 4.4, "040449q30": 3.0, "47886272": 3.5,
            "EQ-1.1M": 1.1, "EQ0AC9CEE": 3.0}
    extra = [   # formats met in the registry on 2026-12-06
        ("EQ-CAT2.6", "n", ";EQ-CAT2.6*190533z2735.40S\\06728.20Wn Magnitud "
         "2.6 CATAMARCA | Hs Evento:02:33", 2.6),
        ("E020053z", "Q", ";E020053z *020053z0658.42S\\12956.18EQ[WARNING] "
         "9M2QAA Earthquake M5.1 Banda Sea Depth:85.692km", 5.1),
        ("300047q35", "Q", ";300047q35*300047z3350.71N\\11828.84WQ 3.55 "
         "10.42km Nov30 8WSW of Hermosa Beach", 3.55),
        ("YEAR", "Q", ";YEAR     *010000z3800.00N\\02300.00EQTerremoto 2026 "
         "report", None),
    ]
    qm = getattr(station_db, "quake_magnitude", None)
    if qm is None:
        p.append("7: station_db has no quake_magnitude()")
    else:
        for cs, sym, c in QUAKES:
            got = qm(rec(cs, sym, c, True))
            if got != want[cs]:
                p.append(f"7: {cs} read as M{got}, want M{want[cs]}")
        for cs, sym, c, w in extra:
            got = qm(rec(cs, sym, c, True))
            if got != w:
                p.append(f"7: {cs} read as M{got}, want M{w}")
    minmag = getattr(station_db, "QUAKE_MAP_MIN_MAG", None)
    if minmag != 4.0:
        p.append(f"7: QUAKE_MAP_MIN_MAG is {minmag}, want 4.0")
    db = StationDB()
    big = rec(*QUAKES[2], True, lat=38.0, lon=37.65)
    for r in (q, s, big):
        db._stations[r.callsign] = r
    db._slim_cache = None
    rows = {r["callsign"]: r for r in db._slim_all()}
    if rows.get(big.callsign, {}).get("quake_mag") != 5.4:
        p.append("7: the M5.4 quake object's map row has no quake_mag 5.4")
    if "quake_mag" in rows.get("TA1AAA", {}):
        p.append("7: a station's map row carries quake_mag")
    try:
        _, n = db.slim_clusters(box, 0.01, 86400, quake_obj=False)
    except TypeError:
        n = None
    if n != 2:
        p.append(f"7: quake_obj=False counted {n}, want 2 (station + M5.4)")
    if f"const QUAKE_MAP_MIN_MAG={minmag}" not in page:
        p.append("7: the page has no QUAKE_MAP_MIN_MAG equal to station_db's")
    ms = re.search(r"function mapShown\(r\)\{([^\n]*)\}", page)
    if not ms or "quake_mag" not in ms.group(1) \
            or "QUAKE_MAP_MIN_MAG" not in ms.group(1):
        p.append("7: mapShown() hides quake objects from M4 too")
    mi = re.search(r"function mapIcon\(r\)\{(.*?)\n\}", page, re.S)
    if not mi or not re.search(r"if\(r\.quake_obj\)[^\n]*symbol:'Q'", mi.group(1)):
        p.append("7: mapIcon() draws a quake object with the symbol it came "
                 "with (\\! is EMERGENCY)")

    for x in p:
        print("FAIL", x)
    if not p:
        print("OK  quake objects: recognised, hidden below M4 and left out "
              "of the badges, shown with the quake symbol from M4")
    return 1 if p else 0


if __name__ == "__main__":
    sys.exit(main())
