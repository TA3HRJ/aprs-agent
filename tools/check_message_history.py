#!/usr/bin/env python3
"""Fail if the gateway's own conversation can be lost, or if the world feed
can be archived by accident.

Measured on the live feed 2026-09-01: the Messages panel's 400-entry ring
spans **12.0 minutes**, holds **0** messages involving the gateway, and 7 of
400 (1.75%) involving the operator's own prefixes. A restart empties it. So
the ring is not a record and was never going to be one.

What the stored half must get right:

  it must keep what matters
    1. a message to or from the gateway callsign is kept
    2. so is one to or from a trigger alias
    3. so is one matching the operator's station filter, either end
    4. and the round trip through SQLite returns it intact

  it must not keep everything
    5. unrelated world-feed traffic is not stored - 48,000 rows a day and an
       archive of third parties' messages, which is a different object from a
       map of their positions
    6. a station filter of "*" does not turn that decision inside out
    7. the table is bounded by row count as well as by age, so no filter
       however broad can grow it without limit

  and the bound must not take the one thing it exists to protect
    8. the gateway's conversation can be read back on its own
    9. a flood of other traffic past the row cap evicts none of it
       (2026-09-25: a bot loop of 6,102 messages did exactly that)

  and what reached the service's own names can be read as one list
   10. read_messages(services=True) gives every channel but APRS (DMWGPT
       and the bridge aliases), however much newer APRS traffic there is;
       /api/messages takes services=1, and the Messages tab's "DMW services"
       view asks for it and keeps the live world feed out of it

Usage:  python tools/check_message_history.py
Exit code 1 on failure.
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import station_db as sdb          # noqa: E402
from web_gui import AgentManager  # noqa: E402

FAIL = 0


def fail(label: str, why: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  FAIL  {label}: {why}")


def ok(label: str) -> None:
    print(f"  ok    {label}")


CFG = {
    "allowed_callsigns": ["TA*", "TB*", "YM*"],
    "extensions": {"ai_gateway": {"callsign": "DMWGPT",
                                  "trigger_aliases": ["APRSGPT"]}},
}


class _Probe(AgentManager):
    def __init__(self, cfg):
        self._cfg = cfg

    def get_config(self):
        return self._cfg


def msg(frm, to):
    return {"from": frm, "to": to, "text": "hello", "ts": int(time.time()),
            "msg_id": "1", "channel": "APRS", "kind": "msg", "dir": "rx"}


p = _Probe(CFG)

# ── 1-3, 5: the scope decision ────────────────────────────────────────
CASES = [
    ("to the gateway",        msg("KO6QAA", "DMWGPT"),  True),
    ("from the gateway",      msg("DMWGPT", "KO6QAA"),  True),
    ("to a trigger alias",    msg("KO6QAA", "APRSGPT"), True),
    ("station filter, sender", msg("TA3HRJ-7", "ANSRVR"), True),
    ("station filter, target", msg("ANSRVR", "YM3QA-8"), True),
    ("unrelated world feed",  msg("YD6QAA-10", "ANSRVR"), False),
    ("unrelated, both ends",  msg("KD3QAA-13", "WA4QAA-7"), False),
]
for label, m, want in CASES:
    got = p._msg_kept(m)
    if got != want:
        fail(label, f"expected kept={want}, got {got}")
    else:
        ok(label + (" -> kept" if want else " -> not stored"))

# ── 6: a bare "*" must not archive the world ──────────────────────────
star = _Probe({"allowed_callsigns": ["*"],
               "extensions": {"ai_gateway": {"callsign": "DMWGPT"}}})
if star._msg_kept(msg("YD6QAA-10", "ANSRVR")):
    fail("bare star filter", "a filter of '*' stored unrelated traffic")
else:
    ok("a station filter of '*' does not archive the world feed")
if not star._msg_kept(msg("KO6QAA", "DMWGPT")):
    fail("bare star filter", "the gateway's own traffic stopped being kept")
else:
    ok("the gateway is kept regardless of the filter")

# ── 4, 7: the round trip and the row cap ──────────────────────────────
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "t.db")
    kept = [m for _, m, want in CASES if want]
    for i, m in enumerate(kept):
        m["ts"] = int(time.time()) - i          # distinct timestamps
    n = sdb.record_messages(path, kept)
    back = sdb.read_messages(path, 100)
    if n != len(kept):
        fail("round trip", f"stored {n} of {len(kept)}")
    elif len(back) != len(kept):
        fail("round trip", f"read back {len(back)} of {len(kept)}")
    else:
        got = {(m["from"], m["to"], m["text"]) for m in back}
        want = {(m["from"].upper(), m["to"].upper(), m["text"]) for m in kept}
        if got != want:
            fail("round trip", f"content changed: {got ^ want}")
        elif [m["ts"] for m in back] != sorted(m["ts"] for m in back):
            fail("round trip", "rows are not oldest-first")
        else:
            ok("stored messages come back intact and oldest-first")

    # The same message arriving again via another igate must not duplicate.
    again = sdb.record_messages(path, kept)
    if again != 0:
        fail("duplicate suppressed", f"{again} duplicate row(s) stored")
    else:
        ok("the same message gated twice is stored once")

    cap = sdb._MSG_HISTORY_MAX_ROWS
    if not isinstance(cap, int) or cap <= 0 or cap > 200000:
        fail("row cap", f"implausible cap {cap!r}")
    else:
        base = int(time.time())
        flood = [{"from": "TA1X", "to": "TA2Y", "text": "x%d" % i,
                  "ts": base - i, "msg_id": str(i), "channel": "APRS",
                  "kind": "msg", "dir": "rx"} for i in range(cap + 50)]
        sdb.record_messages(path, flood)
        import sqlite3
        con = sqlite3.connect(path)
        total = con.execute("SELECT COUNT(*) FROM message_history").fetchone()[0]
        con.close()
        if total > cap:
            fail("row cap", f"{total} rows stored, cap is {cap}")
        else:
            ok(f"the table is bounded by row count ({total} <= {cap})")

# ── 8: the conversation stays reachable behind the world feed ─────────
# 2026-09-23: the panel asked for the newest 2000 rows of everything, and the
# operator saw 29 gateway messages out of the 257 the table held - the
# operator-scope traffic it also keeps had pushed the rest out of the window.
# Fourteen days is only true for the gateway's own conversation if it can be
# read back on its own.
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "c.db")
    base = int(time.time())
    mine = [{"ts": base - 5000 - i, "dir": "rx", "from": "TA1ABC-7",
             "to": "DMWGPT", "text": "q%d" % i, "msg_id": "",
             "channel": "AI", "kind": "msg"} for i in range(5)]
    newer = [{"ts": base - i, "dir": "rx", "from": "TA1X", "to": "TA2Y",
              "text": "x%d" % i, "msg_id": str(i), "channel": "APRS",
              "kind": "msg"} for i in range(50)]
    sdb.record_messages(path, mine + newer)
    window = sdb.read_messages(path, limit=20)
    if sum(1 for r in window if r["channel"] == "AI") == len(mine):
        ok("the newest-rows window happened to include the conversation")
    else:
        ok("the newest-rows window hides older gateway messages, as measured")
    try:
        only = sdb.read_messages(path, limit=20, channel="AI")
    except TypeError:
        only = None
    if only is None:
        fail("read by channel", "read_messages has no channel filter, so old "
                                "gateway messages cannot be reached at all")
    elif len(only) != len(mine):
        fail("read by channel", f"{len(only)} of {len(mine)} gateway messages")
    elif any(r["channel"] != "AI" for r in only):
        fail("read by channel", "other channels came back too")
    else:
        ok(f"the conversation reads back on its own ({len(only)} rows)")

# ── 9: a flood of other traffic cannot evict the conversation ─────────
# 2026-09-25 01:55-03:30 UTC: two automatic stations, YM2QAA and TI0QAA-15,
# answered each other 6,102 times. YM2QAA matches the station filter, so every
# message was kept, and the 20,000-row cap - written to bound the world feed -
# took the oldest rows of any channel with it. The live table's oldest row was
# then two days old, and three people's questions to DMWGPT were gone.
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "f.db")
    base = int(time.time())
    cap = sdb._MSG_HISTORY_MAX_ROWS
    mine = [{"ts": base - 86400 - i, "dir": "rx", "from": "TA1ABC-7",
             "to": "DMWGPT", "text": "q%d" % i, "msg_id": "",
             "channel": "AI", "kind": "msg"} for i in range(5)]
    bridge = [{"ts": base - 90000 - i, "dir": "rx", "from": "TA1ABC-7",
               "to": "TA1ABC-6", "text": "tg%d" % i, "msg_id": "",
               "channel": "Telegram", "kind": "msg"} for i in range(3)]
    sdb.record_messages(path, mine + bridge)
    loop = [{"ts": base - i, "dir": "rx", "from": "YM1ABC", "to": "TA1XYZ-15",
             "text": "loop%d" % i, "msg_id": str(i), "channel": "APRS",
             "kind": "msg"} for i in range(cap + 500)]
    sdb.record_messages(path, loop)
    import sqlite3
    con = sqlite3.connect(path)
    ai = con.execute("SELECT COUNT(*) FROM message_history "
                     "WHERE channel = 'AI'").fetchone()[0]
    tg = con.execute("SELECT COUNT(*) FROM message_history "
                     "WHERE channel = 'Telegram'").fetchone()[0]
    rest = con.execute("SELECT COUNT(*) FROM message_history "
                       "WHERE channel = 'APRS'").fetchone()[0]
    con.close()
    if ai != len(mine):
        fail("flood", f"{len(mine) - ai} of {len(mine)} gateway messages "
                      f"evicted by {len(loop)} newer rows of other traffic")
    elif tg != len(bridge):
        fail("flood", f"{len(bridge) - tg} of {len(bridge)} bridge messages evicted")
    elif rest > cap:
        fail("flood", f"{rest} rows of other traffic kept, cap is {cap}")
    else:
        ok(f"a flood of {len(loop)} rows leaves the gateway ({ai}) and the "
           f"bridges ({tg}) whole, and the rest bounded ({rest} <= {cap})")

# ── 10: the DMW services view ─────────────────────────────────────────
# 2026-12-05: the kept view's newest 2000 rows were station-filter traffic
# (20,000 rows held 1.9 days); messages to the bridge aliases were read for
# the AI channel only, so what reached DMWEM etc. could not be listed.
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "s.db")
    base = int(time.time())
    svc = ([{"ts": base - 9000 - i, "dir": "rx", "from": "TA1ABC-7",
             "to": "DMWGPT", "text": "q%d" % i, "msg_id": "", "channel": "AI",
             "kind": "msg"} for i in range(4)]
           + [{"ts": base - 8000 - i, "dir": "rx", "from": "TA1ABC-7",
               "to": "DMWEM", "text": "m%d" % i, "msg_id": "",
               "channel": "Email", "kind": "msg"} for i in range(3)]
           + [{"ts": base - 7000, "dir": "rx", "from": "TA1ABC-7",
               "to": "DMWTG", "text": "t", "msg_id": "",
               "channel": "Telegram", "kind": "msg"}])
    world = [{"ts": base - i, "dir": "rx", "from": "TA1X", "to": "TA2Y",
              "text": "x%d" % i, "msg_id": str(i), "channel": "APRS",
              "kind": "msg"} for i in range(50)]
    sdb.record_messages(path, svc + world)
    try:
        got = sdb.read_messages(path, limit=20, services=True)
    except TypeError:
        got = None
    if got is None:
        fail("services", "read_messages has no services read")
    elif len(got) != len(svc) or any(r["channel"] == "APRS" for r in got):
        fail("services", f"{len(got)} rows, want {len(svc)} and no APRS")
    else:
        ok(f"the service names' traffic reads back as one list ({len(got)})")
import inspect                    # noqa: E402
import web_gui                    # noqa: E402
_src = inspect.getsource(web_gui.get_messages)
if 'query.get("services")' not in _src or "channel, services)" not in _src:
    fail("services", "/api/messages does not take services=1")
_page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
if 'value="svc"' not in _page or "services=1" not in _page:
    fail("services", "the Messages tab has no DMW services view")
elif ("const kept=msgSrc()==='kept'||msgSrc()==='svc';" not in _page
      and "const kept=msgSrc()!=='live';" not in _page):
    # v3.3.43: every stored view (kept, DMWGPT, DMW services) is one
    fail("services", "the live world feed is appended to the DMW services view")
else:
    ok("the Messages tab's DMW services view asks for it, without the feed")

if FAIL:
    print(f"\n{FAIL} failure(s)")
    sys.exit(1)
print("\nall clear")
