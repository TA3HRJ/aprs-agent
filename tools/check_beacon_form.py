#!/usr/bin/env python3
"""Fail if a fixed-beacon setting has no field in the web panel.

2026-11-30: the operator went to change the beacon's status text and found
no field for it. `status_text` had been read by the beacon since it was
added, but only the config file could set it; the panel showed the comment
and nothing else (F-2026-11-30-01).

What must hold:

  1. every key of the fixed_beacon section in config.DEFAULTS is posted by
     the panel's Save
  2. each of them is filled from the stored section when the panel loads
  3. the status field is limited to the 62 characters the beacon sends, and
     says so in both languages

Usage:  python tools/check_beacon_form.py
Exit code 1 on failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402


def main() -> int:
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    p = []
    m = re.search(r"fixed_beacon:\{enabled:(.*?)\},\n", html)
    save = m.group(0) if m else ""
    if not save:
        p.append("the panel's Save has no fixed_beacon:{...} payload")
    keys = list(config.DEFAULTS["extensions"]["fixed_beacon"])
    for k in keys:
        if save and not re.search(r"[{,]%s:" % re.escape(k), save):
            p.append(f"1: Save does not post fixed_beacon.{k}")
        # the loader reads the stored section as b.<key>
        if k != "enabled" and not re.search(r"\bb\.%s\b" % re.escape(k), html):
            p.append(f"2: the panel never fills fixed_beacon.{k}")
    for what, needle in (
        ("status field limited to 62", '<input id="f-bcn-status" type="text" maxlength="62">'),
        ("status hint in English", 'bcn_status_hint:"A separate status packet'),
        ("status hint in Turkish", 'bcn_status_hint:"Her beacon\'dan sonra'),
    ):
        if needle not in html:
            p.append(f"3: missing: {what}")
    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print(f"OK: all {len(keys)} fixed-beacon settings have a field in the web panel")
    return 0


if __name__ == "__main__":
    sys.exit(main())
