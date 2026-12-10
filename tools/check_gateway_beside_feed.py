#!/usr/bin/env python3
"""Fail if an answer from the gateway can stop the packet feed, or if a burst
of packets can take a message out of the history.

2026-12-09 (F-2026-12-11-03): the gateway was a blocking extension, so the
feed waited for every answer - the model call and the 5 s between parts,
13 s that time. The 1,114 packets that piled up came through in one second,
the panel's log queue (2,000 writes) dropped the oldest, and the question
never reached the message history: the Messages tab showed an answer with
no question. Every question to the gateway was also stored with the time
the answer had finished, so it showed after its own answer.

  1. the gateway runs beside the feed: ExtensionRegistry.broadcast returns
     at once while its handle() is still working
  2. its own packets still go through one at a time, in arrival order
  3. a failure inside it is logged and marks it broken, as before
  4. a message line survives a burst that overflows the display queue

Usage:  python tools/check_gateway_beside_feed.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import queue
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import web_gui                                   # noqa: E402
from extensions import ExtensionRegistry         # noqa: E402
from extensions.ai_gateway_ext import AIGateway  # noqa: E402

FAIL = 0


def fail(label: str, why: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  FAIL  {label}: {why}")


def ok(label: str) -> None:
    print(f"  ok    {label}")


def gateway(work):
    """An AIGateway without config whose packet work is `work`."""
    g = object.__new__(AIGateway)
    g._handle_lock = asyncio.Lock()
    g._handle = work
    g.logged, g.broken = [], []
    g.error = lambda m: g.logged.append(m)
    g.mark_broken = lambda m: g.broken.append(m)
    return g


# ── 1: the feed does not wait ─────────────────────────────────────────
async def feed_not_blocked():
    async def slow(line):
        await asyncio.sleep(1.0)
    g = gateway(slow)
    saved = ExtensionRegistry._extensions
    ExtensionRegistry._extensions = [g]
    try:
        t0 = time.monotonic()
        await ExtensionRegistry.broadcast("A>B::DMWGPT   :hi{1", None)
        took = time.monotonic() - t0
        await asyncio.sleep(1.2)
    finally:
        ExtensionRegistry._extensions = saved
    return took

if not AIGateway.is_spawnable.fget(object.__new__(AIGateway)):
    fail("beside the feed", "AIGateway.is_spawnable is False: the feed waits for every answer")
else:
    took = asyncio.run(feed_not_blocked())
    if took > 0.2:
        fail("beside the feed", f"broadcast waited {took:.2f} s for the gateway")
    else:
        ok(f"broadcast returns in {took * 1000:.0f} ms while an answer takes 1 s")


# ── 2-3: one at a time, in order; a failure is caught ─────────────────
async def ordering():
    seen, active, overlap = [], [0], [False]

    async def work(line):
        active[0] += 1
        if active[0] > 1:
            overlap[0] = True
        await asyncio.sleep(0.05 if line == "p0" else 0.01)
        seen.append(line)
        active[0] -= 1
        if line == "boom":
            raise RuntimeError("boom")
    g = gateway(work)
    lines = ["p0", "p1", "boom", "p3"]
    results = await asyncio.gather(*(AIGateway.handle(g, x) for x in lines),
                                   return_exceptions=True)
    return g, seen, overlap[0], results

if not hasattr(AIGateway, "_handle"):
    fail("order", "AIGateway has no _handle behind a lock")
else:
    g, seen, overlap, results = asyncio.run(ordering())
    if overlap or seen != ["p0", "p1", "boom", "p3"]:
        fail("order", f"overlap={overlap}, order={seen}")
    else:
        ok("the gateway's packets run one at a time, in arrival order")
    if any(isinstance(r, Exception) for r in results) or not g.broken:
        fail("failure", f"results={results}, broken={g.broken}")
    else:
        ok("a failure is logged and marks the gateway broken; the rest go on")


# ── 4: the record survives a burst ────────────────────────────────────
q = queue.Queue(maxsize=2000)
msgs = deque(maxlen=20000)
try:
    w = web_gui._QueueWriter(q, msgs)
except TypeError:
    w = None
    fail("burst", "_QueueWriter keeps no separate copy of message lines")
if w is not None:
    question = "[logger] VE7QAA>APFII0,TCPIP*,qAC,APRSFI::DMWGPT   :Who is President of USA?{BF5AA"
    print(question, file=w)
    for i in range(1113):
        print(f"[logger] N0QAA-{i % 9}>APRS,TCPIP*,qAC,T2X:!4000.00N/07400.00W-", file=w)
    print("--> DMWGPT>APRAGT,TCPIP*::VE7QAA   :needed for that. 73{60070", file=w)
    display = []
    while True:
        try:
            display.append(q.get_nowait())
        except queue.Empty:
            break
    lost = not any("Who is President" in x for x in display)

    class _Probe(web_gui.AgentManager):
        def __init__(self):
            self._msg_seen, self._messages, self._msg_pending = {}, [], []
            self._channel_map = {"DMWGPT": "AI"}
            self._msg_lines = msgs

        def _msg_kept(self, msg):
            return True

    p = _Probe()
    got = p._track_messages(p._drain_msg_lines())
    texts = [(m["dir"], m["text"]) for m in got]
    want = [("rx", "Who is President of USA?"), ("tx", "needed for that. 73")]
    if texts != want:
        fail("burst", f"history got {texts}")
    else:
        ok("a message in a 1,114-line burst reaches the history"
           + (" (the display queue lost it)" if lost else ""))

print()
if FAIL:
    print(f"{FAIL} failure(s)")
    sys.exit(1)
print("all passed")
