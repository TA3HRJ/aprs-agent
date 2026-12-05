#!/usr/bin/env python3
"""Fail if docs/FINDINGS.md, or the code, names another station by its callsign.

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

The code (every tracked file outside docs/) is held to the same rule since
2026-12-05, when its history was rewritten too: 99 stations were named in
checks' fixtures and in comments. There a pseudonym has to stay a callsign -
fixtures are parsed, and packet fields are fixed-width - so it keeps the
station's prefix and the length of its suffix, and the suffix starts with Q
(TA1XYZ -> TA1QAA), which licensing authorities do not issue. Accepted in code:
those, our own, KEEP, and EXAMPLE (made-up calls and grid locators the
fixtures use).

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
# Made-up calls the code's fixtures and examples use, grid locators, and
# EQ5DE, the head of an earthquake Object's name (EQ5DEB6BB) the shape takes
EXAMPLE = set("""
DL1ABC K1ABC KC9ABC N0XYZ N4XYZ OE1AAA OE3BBB PU2XYZ SR2ABC TA0OWN TA0XYZ TA1A
TA1AAA TA1ABD TA1GAT TA1L TA1NEW TA1X TA1XYZ TA2AAA TA2ABC TA2BBB TA2GW TA2MOV
TA2X TA2XYZ TA2Y TA2ZZ TA3ABC TA3B TA3BBB TA3CCC TA3FAR TA3HXA TA3OP TA3TX TA4AA
TA4ABC TA4BB TA4CC TA4DD TA4DDD TA4EE TA4MOV TA5ABC TA5EEE TA5QQ TA6ABC TA6RR
TA7AA TA7AAA TA9XYZ TA9Z TA9ZZZ TB3ALL VK2AAA VK2ZZZ W1A W1AAA W1ABC W1BBB W4ABC
W4ABD W4ABE W4ABF W4ABG XX0NOR XX0SEA XX1A XX1F YM2ABC HP0AA HP0AB HP0AC HP1AA
HP1AB HP1DEAD HP1MOB HP1N HP1NEW K2GATE K2GB K2GW OK1GATE EQ0A H31AA GA1TE PT2VHF
KM38IJ KM38NL KM38ZZ JN18EU
EQ5DE
""".split())
# A code pseudonym: prefix, digit, a suffix that starts with Q
CODE_PSEUDO = re.compile(r"^(?:[A-Z]{1,2}|\d[A-Z]|[A-Z]\d)\d{1,2}Q[A-Z]{0,3}$")
CODE_EXT = re.compile(r"\.(py|html|md|txt|json|toml|template|yml|sh|js|mjs|css)$")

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


def code_files() -> "list[Path]":
    import subprocess
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.splitlines()
        names = [n for n in out if n]
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(ROOT)).replace("\\", "/")
                 for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [ROOT / n for n in names
            if not n.startswith(("docs/", "_archive/")) and CODE_EXT.search(n)]


def main() -> int:
    text = (ROOT / "docs" / "FINDINGS.md").read_text(encoding="utf-8")
    bad = unknown(text)
    for c, n in sorted(bad.items(), key=lambda x: x[1]):
        print(f"FAIL FINDINGS.md:{n}: {c} - another station? use its STNnnn "
              f"pseudonym, or add it to KEEP with the reason")
    if not bad:
        print("OK  FINDINGS names no other station")
    code_bad = 0
    for f in code_files():
        try:
            t = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for c, n in unknown(t).items():
            if c in EXAMPLE or CODE_PSEUDO.match(c):
                continue
            code_bad += 1
            print(f"FAIL {f.relative_to(ROOT).as_posix()}:{n}: {c} - another "
                  f"station? use its code pseudonym (prefix + Q suffix), or "
                  f"EXAMPLE for a made-up call")
    if not code_bad:
        print("OK  the code names no other station")
    return 1 if bad or code_bad else 0


if __name__ == "__main__":
    sys.exit(main())
