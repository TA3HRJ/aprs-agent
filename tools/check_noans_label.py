#!/usr/bin/env python3
"""Fail if a message the gateway acks and leaves unanswered on purpose shows
in the Messages tab as if it had been missed.

Since v3.3.17 a sign-off on its own (73, tnx, QRT) and an automatic reply
are acked and not answered (F-2026-11-25-01). The ack is not a message, so
the row stood there with nothing after it. 2026-12-06: a station's "73" was
acked twice and the operator read it as unanswered (F-2026-12-07-01).

  1. mark_unanswered tags a received gateway message "signoff" or "auto"
     with the gateway's own test, and leaves a question, a sent message
     and plain APRS traffic alone
  2. a message tracked from the live stream carries the tag
  3. a stored message read back for the kept views carries it too
  4. the Messages tab draws it, with its text in English and Turkish

Usage:  python tools/check_noans_label.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import station_db as sdb   # noqa: E402
import web_gui             # noqa: E402

FAIL = 0


def fail(label: str, why: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  FAIL  {label}: {why}")


def ok(label: str) -> None:
    print(f"  ok    {label}")


def row(text, direction="rx", channel="AI", frm="TA6QAA", to="DMWGPT"):
    return {"from": frm, "to": to, "text": text, "ts": int(time.time()),
            "msg_id": "92", "channel": channel, "kind": "msg",
            "dir": direction, "fanout": 1}


# ── 1: the decision ───────────────────────────────────────────────────
mark = getattr(web_gui, "mark_unanswered", None)
CASES = [
    ("73",                                   row("73"),                 "signoff"),
    ("tnx 73",                               row("tnx 73"),             "signoff"),
    ("QRT",                                  row("QRT"),                "signoff"),
    ("an auto-reply",                        row("Auto-reply: I am away from the radio"), "auto"),
    ("a question",                           row("what does 73 mean?"), None),
    ("the gateway's own 73",                 row("73", "tx", frm="DMWGPT", to="TA6QAA"), None),
    ("73 between two stations",              row("73", channel="APRS", to="TA1QAA"), None),
]
if mark is None:
    fail("mark_unanswered", "web_gui has no mark_unanswered")
else:
    for label, m, want in CASES:
        got = mark(dict(m)).get("noans")
        if got != want:
            fail(label, f"expected noans={want!r}, got {got!r}")
        else:
            ok(f"{label} -> {want or 'no label'}")


# ── 2: the live stream ────────────────────────────────────────────────
class _Probe(web_gui.AgentManager):
    def __init__(self):
        self._msg_seen = {}
        self._messages = []
        self._msg_pending = []
        self._channel_map = {"DMWGPT": "AI"}

    def _msg_kept(self, msg):
        return True


p = _Probe()
new = p._track_messages(
    "[logger] TA6QAA>APDR16,TCPIP*,qAC,T2TURKIYE::DMWGPT   :73{92\n"
    "[logger] TA6QAA>APDR16,TCPIP*,qAC,T2TURKIYE::DMWGPT   :what is qrt{93\n")
tags = [(m.get("text"), m.get("noans")) for m in new]
if tags != [("73", "signoff"), ("what is qrt", None)]:
    fail("live stream", f"tracked messages carry {tags}")
else:
    ok("a 73 from the live stream is tagged, a question is not")

# ── 3: the stored history ─────────────────────────────────────────────
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "t.db")
    sdb.record_messages(path, [row("73"), row("what is qrt")])

    class _Mgr:
        _sta_db_path = path
        _channel_map = {"DMWGPT": "AI"}
        _msg_pending: list = []

    back = asyncio.run(web_gui._read_kept(_Mgr(), 100, "AI"))
    tags = sorted((m.get("text"), m.get("noans") or "") for m in back)
    if tags != [("73", "signoff"), ("what is qrt", "")]:
        fail("stored history", f"read back as {tags}")
    else:
        ok("a stored 73 is tagged when the kept view reads it")

# ── 4: the Messages tab ───────────────────────────────────────────────
html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
m = re.search(r"function renderMsgs\(\)\{(.*?)\n\}", html, re.S)
body = m.group(1) if m else ""
if "m.noans" not in body or "msg_noans" not in body:
    fail("Messages tab", "renderMsgs does not draw m.noans")
else:
    ok("renderMsgs draws the label")
for key in ("msg_noans", "msg_noans_signoff", "msg_noans_auto"):
    n = len(re.findall(r"[{,]\s*" + key + r":\"", html))
    if n != 2:
        fail("text " + key, f"found {n} times, want 2 (English and Turkish)")
    else:
        ok(f"{key} in English and Turkish")

print()
if FAIL:
    print(f"{FAIL} failure(s)")
    sys.exit(1)
print("all passed")
