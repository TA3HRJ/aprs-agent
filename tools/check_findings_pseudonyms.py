#!/usr/bin/env python3
"""Fail if docs/FINDINGS.md names another station by its callsign.

FINDINGS.md says it: other stations are not named; their callsigns appear as
STNnnn pseudonyms. The rule was written on 2026-10-19 and nothing enforced
it. By 2026-12-05 thirty more stations had been named in new entries, one of
them on the day itself, and the history had to be rewritten to take them out.

What must hold: every callsign-shaped token in FINDINGS.md is

  - a pseudonym (STNnnn),
  - one of this project's own callsigns, or
  - in KEEP below: public services and sources cited by name (the FINDINGS
    rule allows those), example and placeholder calls, and tokens that only
    look like callsigns (locators, NWS codes, tocalls, hash prefixes).

A new name that is none of these fails. Either it is another station, which
gets the next STNnnn (the table is kept outside the repository), or it is a
public source, which goes into KEEP with the reason.

Usage:  python tools/check_findings_pseudonyms.py
Exit code 1 on failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OWN = {"TA3HX", "TA3HRJ", "TA3PKS", "TA3EKM"}
KEEP = {
    # APRS-IS core servers, named in gate paths
    "T2HK", "T2CS", "T2FZ", "T2JKTP", "T2LT", "T2PRT", "T2KA",
    # public sources cited by name (FINDINGS rule): propagation sites and
    # their authors, the public e-mail service, the APRS spec's maintainer
    "EA6VQ", "F5LEN", "G7IZU", "G7RAU", "NG0E", "ON4KST", "VE7ZIO", "WB2OSZ",
    # examples and placeholders
    "MM0ABC", "XX1YYY", "TA1ABC", "YM1ABC", "N0CALL", "W1AW",
    # a check's own fixture name (check_slim_live item 10)
    "HB9TST",
    # not callsigns: NWS codes, a tocall, a radio model, locators
    "G30AA", "R00AA", "AP4GNT", "FT1DR", "KM38N", "KM38NK", "KM38OK",
    "IO76BV", "C4FM",
}
# The same shape the 2026-12-05 rewrite used to find them
CALL = re.compile(r"(?<![A-Za-z0-9/_.$-])((?:[A-Z]{1,2}|\d[A-Z]|[A-Z]\d)"
                  r"\d{1,2}[A-Z]{1,4})(?![a-z0-9])")
# T2 servers are named in full (T2YANTAI); the shape above takes a prefix
T2 = re.compile(r"^T2[A-Z]+$")


def unknown(text: str) -> dict[str, int]:
    seen: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        for m in CALL.finditer(line):
            c = m.group(1)
            if (c.startswith("STN") or c in OWN or c in KEEP
                    or T2.match(c) or not re.search(r"[A-Z]$", c)):
                continue
            # hex: a sha256 or commit prefix in a release line
            if re.fullmatch(r"[0-9A-F]+", c):
                continue
            seen.setdefault(c, n)
    return seen


def main() -> int:
    text = (ROOT / "docs" / "FINDINGS.md").read_text(encoding="utf-8")
    bad = unknown(text)
    for c, n in sorted(bad.items(), key=lambda x: x[1]):
        print(f"FAIL FINDINGS.md:{n}: {c} - another station? use its STNnnn "
              f"pseudonym, or add it to KEEP with the reason")
    if not bad:
        print("OK  FINDINGS names no other station")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
