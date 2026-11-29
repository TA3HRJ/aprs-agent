#!/usr/bin/env python3
"""Fail if the web GUI's beacon locator does not survive Save and reload.

2026-11-29: the operator typed KM38NL20DT, saved, reloaded and got
KM38nl10. The locator is not stored; the form turns it into lat/lon on
input and back into a locator from the saved lat/lon on load. m2ll() took
the square's south-west corner, so the saved point sat on the line between
two squares, and latlon2m() read it back into the neighbour (KM38nl10). It
also read only eight characters, so a ten-character locator lost its last
two (F-2026-11-29-02).

What must hold (runs the page's own functions under node):

  1. a locator of 4, 6, 8 or 10 characters, turned into the lat/lon the
     form saves (APRS text, 0.01 minute) and back, gives the same square:
     the result starts with what was typed, whatever the case
  2. that holds for KM38NL20DT and for 20,000 random ten-character locators
  3. m2ll() returns the centre of the square typed, not a corner
  4. a half-typed locator (7 or 9 characters, a bad letter) changes nothing:
     m2ll() returns null
  5. the locator is saved as typed, and on reload it is shown at the length
     typed (KM38nl stays KM38nl, not KM38nl55aa) while the saved position is
     inside it; a position edited elsewhere shows its own ten characters
     (F-2026-11-29-04)

Usage:  python tools/check_locator_roundtrip.py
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
NAMES = ("latlon2m", "m2ll", "aprsLat", "aprsLon", "pLat", "pLon", "bcnLocShown")

JS = r"""
const out = {fail: [], checked: 0};
function rt(g) {
  const ll = m2ll(g);
  if (!ll) return null;
  const la = pLat(aprsLat(ll.lat)), lo = pLon(aprsLon(ll.lon));
  return latlon2m(la, lo);
}
function ok(g) {
  const r = rt(g);
  out.checked++;
  if (r === null || !r.toUpperCase().startsWith(g.toUpperCase()))
    out.fail.push(g + " -> " + r);
}
for (const g of ["KM38NL20DT", "KM38nl20dt", "KM38NL20", "KM38NL", "KM38",
                 "JO65", "AA00aa00aa", "RR99xx99xx", "FN31pr", "QF56od51"]) ok(g);
let seed = 12345;
function rnd(n) { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % n; }
const L = s => String.fromCharCode(s);
for (let i = 0; i < 20000; i++) {
  ok(L(65 + rnd(18)) + L(65 + rnd(18)) + rnd(10) + rnd(10) + L(97 + rnd(24)) +
     L(97 + rnd(24)) + rnd(10) + rnd(10) + L(97 + rnd(24)) + L(97 + rnd(24)));
}
const c = m2ll("KM38");
out.centre = c;
if (!c || Math.abs(c.lat - 38.5) > 1e-9 || Math.abs(c.lon - 27) > 1e-9)
  out.fail.push("m2ll(KM38) is not the centre 38.5, 27: " + JSON.stringify(c));
for (const g of ["KM38NL2", "KM38NL20D", "KM38ZZ", "K", "ZZ00"])
  if (m2ll(g) !== null) out.fail.push("half-typed " + g + " gave " + JSON.stringify(m2ll(g)));
function shown(typed, saveAs) {
  const ll = m2ll(saveAs || typed);
  return bcnLocShown(typed, pLat(aprsLat(ll.lat)), pLon(aprsLon(ll.lon)));
}
for (const [typed, want] of [["KM38nl", "KM38nl"], ["KM38", "KM38"], ["km38NL20", "KM38nl20"],
                             ["KM38NL20DT", "KM38nl20dt"], ["JO65", "JO65"]])
  if (shown(typed) !== want) out.fail.push("typed " + typed + " shown back as " + shown(typed));
const moved = shown("KM38nl", "JO65ab12cd");
if (!moved.startsWith("JO65ab12") || moved.length !== 10)
  out.fail.push("saved locator KM38nl kept for a position in JO65: " + moved);
if (bcnLocShown("", pLat("3827.70N"), pLon("02706.07E")) !== "KM38nl20dt")
  out.fail.push("no saved locator: " + bcnLocShown("", pLat("3827.70N"), pLon("02706.07E")));
console.log(JSON.stringify(out));
"""


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("FAIL: node not found; this check runs the page's own JS")
        return 1
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    src = []
    for n in NAMES:
        m = re.search(r"^function %s\(.*$" % n, html, re.M)
        if not m:
            print(f"FAIL: function {n} not found in static/index.html")
            return 1
        src.append(m.group(0))
    for what, needle in (("Save sends the locator", "locator:$('f-bcn-locator').value.trim()"),
                         ("load shows the saved locator", "bcnLocShown(b.locator,bla,blo)")):
        if needle not in html:
            print(f"FAIL: missing: {what}")
            return 1
    r = subprocess.run([node, "-e", "\n".join(src) + JS], capture_output=True,
                       text=True, timeout=120)
    if r.returncode != 0:
        print("FAIL: node:", r.stderr.strip()[:500])
        return 1
    out = json.loads(r.stdout)
    print(f"  checked {out['checked']} locators, m2ll(KM38) = {out['centre']}")
    for f in out["fail"][:12]:
        print("  FAIL", f)
    if out["fail"]:
        print(f"FAIL: {len(out['fail'])} problem(s)")
        return 1
    print("OK: every locator survives Save and reload")
    return 0


if __name__ == "__main__":
    sys.exit(main())
