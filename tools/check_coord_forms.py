#!/usr/bin/env python3
"""Fail if the beacon form cannot take a position the way other APRS programs write it.

2026-11-29: the operator set the same position in YAAC and in the web GUI.
YAAC writes degrees and decimal minutes in two boxes, with a decimal comma
(38° 27,70' N); the form took only APRS text (3827.70N) and decimal degrees.
"3827,70N" was refused by the server, "38 27,70" was not read at all. The
symbol's table character went on air as typed, so a lower-case overlay
("i" with "&") made a packet no map draws (F-2026-11-29-06).

What must hold (runs the page's own functions under node, and the beacon's
own validation):

  1. one field reads APRS text, decimal degrees, degrees and decimal minutes
     (YAAC, GPS: "38 27,70 N", "38°27,70'N", "N 38° 27.700") and degrees,
     minutes, seconds ("38°27'42\\"N"), with a decimal comma or point
  2. it refuses a hemisphere of the other axis, minutes or seconds of 60,
     a fraction before the last part, a minus with a hemisphere, nonsense
  3. a pair in one field splits at its hemisphere letters, latitude first;
     a locator and a longitude-first pair are not read as one
  4. the readout writes YAAC's degrees and minutes and DMS, decimal comma in
     Turkish, and never shows 60 minutes or seconds
  5. wiring: the form converts through these, shows both readouts, refreshes
     them on a language change, upper-cases the table, explains the overlay
  6. the beacon takes /, \\ and an overlay A-Z, 0-9 as the table and refuses
     a lower-case or second character, and needs one printable symbol

Usage:  python tools/check_coord_forms.py
Exit code 1 on failure.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NAMES = ("ddPair", "geo1", "geoPair", "fmtDM", "fmtDMS")

JS = r"""
const fail = [];
const near = (a, b) => a !== null && Math.abs(a - b) < 1e-9;
const LA = 38 + 27.7 / 60, LO = 27 + 6.07 / 60;
for (const [s, isLat, want] of [
    ["3827.70N", true, LA], ["3827,70N", true, LA], ["38 27,70 N", true, LA],
    ["38°27,70'N", true, LA], ["38° 27.70' N", true, LA], ["N 38° 27.700", true, LA],
    ["38 27 42 N", true, LA], ["38°27'42\"N", true, LA], ["38°27′42″N", true, LA],
    ["38.461731", true, 38.461731], ["38,461731", true, 38.461731],
    ["02706.07E", false, LO], ["2706.07E", false, LO], ["27 06,07 E", false, LO],
    ["E 027° 06.070", false, LO], ["S 33 52,13", true, -(33 + 52.13 / 60)],
    ["70 30 W", false, -70.5], ["-70.5", false, -70.5]])
  if (!near(geo1(s, isLat), want)) fail.push("1: geo1(" + s + ") = " + geo1(s, isLat));
for (const [s, isLat] of [["38 27,70 E", true], ["27 06,07 N", false], ["38 60", true],
    ["38 27 60", true], ["3860.00N", true], ["38.5 27", true], ["-38 27 N", true],
    ["91", true], ["181", false], ["abc", true], ["", true], ["38 27 42 1", true],
    ["KM38nl", true]])
  if (geo1(s, isLat) !== null) fail.push("2: geo1(" + s + ") should be null: " + geo1(s, isLat));
for (const [s, la, lo] of [["N 38° 27.700 E 027° 06.070", LA, LO],
    ["38°27'42\"N 27°06'04.2\"E", LA, LO], ["3827.70N 02706.07E", LA, LO],
    ["38 27,70 N, 27 06,07 E", LA, LO], ["38.461731, 27.101139", 38.461731, 27.101139]]) {
  const p = geoPair(s);
  if (!p || !near(p.lat, la) || !near(p.lon, lo)) fail.push("3: geoPair(" + s + ") = " + JSON.stringify(p));
}
for (const s of ["KM38NL20DT", "JN18EU", "02706.07E 3827.70N", "38 27,70 27 06,07"])
  if (geoPair(s) !== null) fail.push("3: geoPair(" + s + ") should be null: " + JSON.stringify(geoPair(s)));
for (const [got, want] of [[fmtDM(LA, true, true), "38° 27,70' N"], [fmtDM(LO, false, false), "27° 06.07' E"],
    [fmtDMS(LA, true, false), "38° 27' 42.0\" N"], [fmtDMS(-LO, false, true), "27° 06' 04,2\" W"],
    [fmtDM(38.9999999, true, false), "39° 00.00' N"], [fmtDMS(38.99999999, true, false), "39° 00' 00.0\" N"]])
  if (got !== want) fail.push("4: readout " + got + ", want " + want);
console.log(JSON.stringify(fail));
"""


def beacon() -> list:
    from extensions.fixed_beacon import FixedBeacon
    base = {"enabled": True, "ssid": "N0CALL-5", "lat": "3827.70N",
            "lon": "02706.07E", "symbol_table": "/", "symbol": "-",
            "beacon_interval_mins": 30}
    p = []
    fb = FixedBeacon(dict(base), "")
    for tbl, sym, ok in (("/", "-", True), ("\\", "&", True), ("I", "&", True),
                         ("2", "&", True), ("i", "&", False), ("II", "&", False),
                         ("", "&", False), ("/", "", False), ("/", "ab", False),
                         ("I\n", "&", False), ("/", " ", False)):
        try:
            fb._validate(dict(base, symbol_table=tbl, symbol=sym))
            took = True
        except ValueError:
            took = False
        if took != ok:
            p.append(f"6: table {tbl!r} symbol {sym!r} {'taken' if took else 'refused'}")
    return p


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("FAIL: node not found; this check runs the page's own JS")
        return 1
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    src, missing = [], []
    for n in NAMES:
        m = re.search(r"^function %s\(.*$" % n, html, re.M)
        if m:
            src.append(m.group(0))
        else:
            missing.append(n)
    p = [f"function {n} missing from static/index.html" for n in missing]
    for what, needle in (
        ("the form converts a pair through geoPair", "function bcnDD(el,isLat){const p=geoPair(el.value);"),
        ("one field through geo1", "const v=geo1(el.value,isLat);"),
        ("degrees-minutes readout", 'id="f-bcn-dm"'),
        ("DMS readout", 'id="f-bcn-dms"'),
        ("readouts follow the language", "function applyLang(){\n  if($('f-bcn-dm'))showDD();"),
        ("table upper-cased on Save", "symbol_table:($('f-bcn-sym-tbl').value.trim()||'/').toUpperCase()"),
        ("overlay hint in English", 'bcn_sym_hint:"Left: table'),
        ("overlay hint in Turkish", 'bcn_sym_hint:"Sol kutu tablo'),
    ):
        if needle not in html:
            p.append(f"5: missing: {what}")
    if not missing:
        r = subprocess.run([node, "-e", "\n".join(src) + JS], capture_output=True,
                           text=True, timeout=120, encoding="utf-8")
        if r.returncode != 0:
            p.append("node: " + r.stderr.strip()[:500])
        else:
            p += json.loads(r.stdout)
    p += beacon()
    for x in p[:20]:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: the beacon form reads positions as YAAC, GPS units and maps write them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
