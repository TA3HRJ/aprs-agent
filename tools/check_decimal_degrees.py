#!/usr/bin/env python3
"""Fail if the web GUI's beacon form cannot take decimal degrees from a map.

2026-11-29: the operator compared the beacon's 3827.70N 02706.07E with a
map that showed 38.461731, 27.101139 and asked what our coordinates are.
Both are WGS84. APRS writes degrees and decimal minutes, while maps
write decimal degrees. The form took only the APRS form, so a position
copied from a map had to be converted by hand (F-2026-11-29-03). The same
look found that aprsLat()/aprsLon() rounded only the minutes, so
38.9999999 came out as 3860.00N.

What must hold (runs the page's own functions under node):

  1. a pair as maps give it - "38.461731, 27.101139", "38.461731 27.101139",
     "38.461731N 27.101139E", "-33.8688, 151.2093", with a degree sign -
     reads as that latitude and longitude
  2. APRS text (3827.70N, 02706.07E) and nonsense are not read as degrees
  3. one value on its own reads as degrees for its own field only, and
     APRS text in one field is read as APRS (geo1, v3.3.22)
  4. the operator's map point becomes 3827.70N 02706.07E
  5. minutes never reach 60: 38.9999999 is 3900.00N, 27.9999999 is
     02800.00E, -0.0000001 is 0000.00S
  6. the form hands a pasted pair to both fields and shows decimal degrees

Usage:  python tools/check_decimal_degrees.py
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
NAMES = ("aprsLat", "aprsLon", "pLat", "pLon", "ddPair", "geo1")

JS = r"""
const fail = [];
const near = (a, b) => Math.abs(a - b) < 1e-9;
for (const [s, la, lo] of [["38.461731, 27.101139", 38.461731, 27.101139],
                           ["38.461731 27.101139", 38.461731, 27.101139],
                           ["38.461731N 27.101139E", 38.461731, 27.101139],
                           ["38.461731° N, 27.101139° E", 38.461731, 27.101139],
                           ["-33.8688, 151.2093", -33.8688, 151.2093],
                           ["33.8688S 70.5W", -33.8688, -70.5],
                           [" 41.0082,28.9784 ", 41.0082, 28.9784]]) {
  const p = ddPair(s);
  if (!p || !near(p.lat, la) || !near(p.lon, lo)) fail.push("ddPair(" + s + ") = " + JSON.stringify(p));
}
for (const s of ["3827.70N 02706.07E", "3827.70N", "02706.07E", "KM38nl20dt", "", "abc",
                 "91, 10", "10, 181", "38.4.6, 27.1"])
  if (ddPair(s) !== null) fail.push("ddPair(" + s + ") should be null: " + JSON.stringify(ddPair(s)));
if (!near(geo1("38.461731", true), 38.461731)) fail.push("geo1 lat");
if (!near(geo1("27.101139", false), 27.101139)) fail.push("geo1 lon");
if (!near(geo1("70.5W", false), -70.5)) fail.push("geo1 70.5W");
// APRS text is read as APRS (since v3.3.22), never as 3827 degrees
if (!near(geo1("3827.70N", true), 38 + 27.7 / 60)) fail.push("geo1 APRS lat " + geo1("3827.70N", true));
if (!near(geo1("02706.07E", false), 27 + 6.07 / 60)) fail.push("geo1 APRS lon " + geo1("02706.07E", false));
if (geo1("127.5", true) !== null) fail.push("geo1 took 127.5 as a latitude");
const op = ddPair("38.461731, 27.101139");
const got = op && (aprsLat(op.lat) + " " + aprsLon(op.lon));
if (got !== "3827.70N 02706.07E") fail.push("operator's point -> " + got);
for (const [v, want, f] of [[38.9999999, "3900.00N", aprsLat], [27.9999999, "02800.00E", aprsLon],
                            [-0.0000001, "0000.00S", aprsLat], [-122.9999999, "12300.00W", aprsLon]])
  if (f(v) !== want) fail.push(f.name + "(" + v + ") = " + f(v) + ", want " + want);
console.log(JSON.stringify(fail));
"""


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
    wiring = [
        ("lat, lon and locator fields read a pasted pair on change",
         "['f-bcn-lat','f-bcn-lon','f-bcn-locator'].forEach(id=>{$(id).addEventListener('change',function(){bcnDD(this,id==='f-bcn-lat')})"),
        ("decimal-degree readout in the form", 'id="f-bcn-dd"'),
        ("readout filled on load", "bcnLocShown(b.locator,bla,blo);showDD();"),
        ("hint in English", 'bcn_lat_hint:"APRS form, or paste decimal degrees'),
        ("hint in Turkish", 'bcn_lat_hint:"APRS biçimi, ya da haritadan ondalık dereceyi'),
    ]
    p = [f"function {n} missing from static/index.html" for n in missing]
    p += [f"missing: {what}" for what, needle in wiring if needle not in html]
    if not missing:
        r = subprocess.run([node, "-e", "\n".join(src) + JS], capture_output=True,
                           text=True, timeout=120, encoding="utf-8")
        if r.returncode != 0:
            p.append("node: " + r.stderr.strip()[:500])
        else:
            p += json.loads(r.stdout)
    for x in p[:15]:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: decimal degrees from a map go into the beacon form")
    return 0


if __name__ == "__main__":
    sys.exit(main())
