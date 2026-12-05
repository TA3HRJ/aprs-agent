#!/usr/bin/env python3
"""Fail if the map's OpenStreetMap tiles can again be asked for without a
Referer, or go back to the deprecated a/b/c tile hosts.

F-2026-12-05-01: tile.openstreetmap.org answers a tile request that carries
no Referer with HTTP 200 and its "Access blocked" picture (header x-blocked:
"No referer sent"). The map then showed that picture in every square. The
server's own Referrer-Policy sends the origin, but a browser or privacy
setting whose default is no-referrer overrides a response header; a policy
set on the tile element itself overrides that default.

What must hold in static/index.html:

  1. there is exactly one L.tileLayer and it points at tile.openstreetmap.org
     without a {s} subdomain
  2. its options set referrerPolicy to a policy that sends the origin to a
     cross-origin https host

Usage:  python tools/check_map_tiles.py
Exit code 1 on failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Policies that send at least the origin from an https page to another https
# origin. no-referrer, same-origin and an absent attribute do not.
SENDS = {"origin", "strict-origin", "origin-when-cross-origin",
         "strict-origin-when-cross-origin", "unsafe-url"}


def main() -> int:
    page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    fails = []
    calls = list(re.finditer(r"L\.tileLayer\(\s*'([^']+)'\s*,\s*\{(.*?)\}\s*\)",
                             page, re.S))
    if len(calls) != 1:
        fails.append(f"1: expected one L.tileLayer, found {len(calls)}")
    for m in calls:
        url, opts = m.group(1), m.group(2)
        if "{s}" in url or not url.startswith("https://tile.openstreetmap.org/"):
            fails.append(f"1: tile URL is {url!r}, want https://tile.openstreetmap.org/...")
        p = re.search(r"referrerPolicy\s*:\s*'([^']*)'", opts)
        if not p:
            fails.append("2: tileLayer sets no referrerPolicy; a no-referrer "
                         "browser default gets OSM's Access blocked tiles")
        elif p.group(1) not in SENDS:
            fails.append(f"2: referrerPolicy {p.group(1)!r} sends no Referer to OSM")
    for f in fails:
        print("FAIL", f)
    if not fails:
        print("OK  map tiles: one OSM host, referrerPolicy sends the origin")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
