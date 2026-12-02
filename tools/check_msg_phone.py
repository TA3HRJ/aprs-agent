#!/usr/bin/env python3
"""Fail if the Messages tab hides the message text on a phone.

2026-12-03: the operator, on an iPhone, saw TIME, FROM, TO and CHANNEL and
no message at all. The table's six columns are wider than the screen; the
Message column sat off to the right, and its text, wrapping in a cell no one
could see, made every visible row three lines tall.

What must hold in static/index.html:

  1. renderMsgs gives each cell its role as a class (m-time, m-dir, m-from,
     m-to, m-chan, m-text), so the phone layout can place them
  2. below the 700 px breakpoint the Messages table is not a table: the
     header row is hidden, each message is one block, and the text cell
     takes the full width on a line of its own and wraps
  3. the wide layout is untouched: the m-* rules live only inside that
     breakpoint

Usage:  python tools/check_msg_phone.py
Exit code 1 on failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "static" / "index.html"
ROLES = ("m-time", "m-dir", "m-from", "m-to", "m-chan", "m-text")


def body_of(src: str, name: str) -> str:
    m = re.search(r"function\s+%s\s*\([^)]*\)\s*\{" % re.escape(name), src)
    if not m:
        return ""
    i, depth = m.end(), 1
    while i < len(src) and depth:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.start():i]


def media_blocks(src: str, query: str) -> list[str]:
    out = []
    for m in re.finditer(r"@media\s*\(%s\)\s*\{" % re.escape(query), src):
        i, depth = m.end(), 1
        while i < len(src) and depth:
            depth += {"{": 1, "}": -1}.get(src[i], 0)
            i += 1
        out.append(src[m.end():i - 1])
    return out


def rule(css: str, selector_re: str) -> str:
    m = re.search(selector_re + r"\s*\{([^}]*)\}", css)
    return m.group(1) if m else ""


def main() -> int:
    src = PAGE.read_text(encoding="utf-8")
    p = []
    r = body_of(src, "renderMsgs")
    if not r:
        p.append("renderMsgs not found")
    for role in ROLES:
        if not re.search(r"<td class=\"%s\"" % role, r):
            p.append(f"1: renderMsgs does not mark a cell as {role}")
    phone = "\n".join(media_blocks(src, "max-width:700px"))
    if not re.search(r"#msg-tbl\s+thead\s*\{[^}]*display:\s*none", phone):
        p.append("2: on a phone the Messages header row is still shown")
    tr = rule(phone, r"#msg-tbl\s+tr")
    if not re.search(r"display:\s*(flex|grid|block)", tr):
        p.append("2: on a phone a message is still a table row")
    txt = rule(phone, r"#msg-tbl\s+td\.m-text")
    if not (re.search(r"flex-basis:\s*100%|grid-column:\s*1\s*/\s*-1|width:\s*100%", txt)
            and "white-space:normal" in txt.replace(" ", "")):
        p.append("2: on a phone the message text does not get a full, wrapping line")
    outside = src
    for b in media_blocks(src, "max-width:700px"):
        outside = outside.replace(b, "")
    style = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", outside, re.S))
    if re.search(r"#msg-tbl[^{]*\.m-(time|dir|from|to|chan|text)", style):
        p.append("3: an m-* rule for the Messages table sits outside the phone breakpoint")
    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: on a phone each message is a block with its text on a full line")
    return 0


if __name__ == "__main__":
    sys.exit(main())
