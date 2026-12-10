#!/usr/bin/env python3
"""Fail if the public Messages tab shows what it must not, or stops showing
what it should.

2026-12-05: the Messages tab opened on the public page (v3.3.43). It had been
admin-only since it existed, because message bodies carry private details.
Measured that day over the 14-day store: on the APRS and gateway channels 49
messages held an e-mail address and 30 a phone number (WhatsApp and SMS
gateway traffic). The same day it came out that the 404 stored rows labelled
"Email" were all messages to `EMAIL`, the public APRS e-mail service's
address, which stopped being this install's alias on 2026-11-29
(F-2026-11-29-01): the stored label outlived the alias, and the DMW services
view showed someone else's service as this one.

What must hold:

  1. the public app serves /api/messages, and from get_public_messages
  2. e-mail addresses and numbers of ten or more digits are masked; dates,
     frequencies, coordinates and short numbers are not
  3. bridge channels are left out, and so is anything to or from a station
     that sent NOLOOKUP (any SSID); the caller's list is not changed
  4. the kept read relabels a row whose alias the live channel map no longer
     names: the old EMAIL rows come back as APRS, on the public page (masked)
     and out of the admin DMW services view
  5. the public WebSocket pushes the same filtered copy, not nothing and not
     everything
  6. the page shows the tab on the public page, offers a DMWGPT view, removes
     the two bridge views there and says what is masked, in both languages
     and the About panel's link to the messages is not hidden there

Usage:  python tools/check_public_messages.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import re
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import station_db as sdb   # noqa: E402
import web_gui             # noqa: E402

fails: list[str] = []


def fail(item: str, why: str) -> None:
    fails.append(f"{item}: {why}")
    print(f"  FAIL  {item}: {why}")


def ok(why: str) -> None:
    print(f"  ok    {why}")


# 1 ─ the route
mgr0 = types.SimpleNamespace()
papp = web_gui._build_public_app(mgr0)
h = [r.handler for r in papp.router.routes()
     if r.method == "GET" and r.resource.canonical == "/api/messages"]
if not h:
    fail("route", "the public app has no /api/messages")
elif getattr(h[0], "__name__", "") != "get_public_messages":
    fail("route", f"public /api/messages is served by {h[0].__name__}")
else:
    ok("public /api/messages -> get_public_messages")

# 2 ─ masking. Shapes from the live store, digits made up.
mask = getattr(web_gui, "mask_message_text", None)
if mask is None:
    fail("mask", "web_gui has no mask_message_text")
else:
    must_hide = {
        "@+905551112233 test": "905551112233",
        "From:+905551112233: Tamam": "905551112233",
        "SMSGTE @5551112233 hi": "5551112233",
        "0555 111 22 33 ara": "0555 111 22",
        "mail me ali.veli@example.com now": "ali.veli@",
    }
    must_keep = ["Inicia el 2026-12-05 10:00 UTC",
                 "PKT 144.800 144800 UTC", "41.01234 29.01234",
                 "QSL 73 de 5 W", "@APRSAgent_bot (/link)"]
    bad = 0
    for t, secret in must_hide.items():
        if secret in mask(t):
            fail("mask", f"{t!r} -> {mask(t)!r}")
            bad += 1
    for t in must_keep:
        if mask(t) != t:
            fail("mask", f"changed a non-address: {t!r} -> {mask(t)!r}")
            bad += 1
    if "@example.com" not in mask("x a.b@example.com"):
        fail("mask", "the e-mail domain is gone too")
        bad += 1
    if not bad:
        ok(f"{len(must_hide)} addresses/numbers masked, "
           f"{len(must_keep)} look-alikes left alone")


def row(ts, d, f, t, text, ch):
    return {"ts": ts, "dir": d, "from": f, "to": t, "text": text,
            "msg_id": "", "channel": ch, "kind": "msg"}


# 3 ─ the filter
pm = getattr(web_gui, "public_messages", None)
if pm is None:
    fail("filter", "web_gui has no public_messages")
else:
    src = [row(1, "rx", "TA1AAA", "DMWGPT", "hi", "AI"),
           row(2, "rx", "TA1AAA-7", "DMWEM", "x@example.com hi", "Email"),
           row(3, "tx", "DMWTG", "TA1AAA", "t", "Telegram"),
           row(4, "rx", "TA2BBB-9", "TA1AAA", "hidden", "APRS"),
           row(5, "rx", "TA1AAA", "TA2BBB", "also hidden", "APRS"),
           row(6, "rx", "TA1AAA", "WTSAPP", "@+905551112233 test", "APRS")]
    before = json.dumps(src)
    got = pm(src, frozenset({"TA2BBB"}))
    ts = [m["ts"] for m in got]
    if ts != [1, 6]:
        fail("filter", f"kept rows {ts}, want [1, 6]")
    elif "905551112233" in got[1]["text"]:
        fail("filter", "the phone number reached the public copy")
    elif json.dumps(src) != before:
        fail("filter", "the caller's list was changed (the admin ring!)")
    else:
        ok("bridges and NOLOOKUP (any SSID) left out, text masked, "
           "input untouched")


# 4 ─ the kept read: stale labels, public and admin
T = int(time.time()) - 1000    # inside the 14 days, or it is pruned


async def kept_reads() -> None:
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "s.db")
        sdb.record_messages(db, [
            row(T + 0, "rx", "TA1AAA", "EMAIL", "@+905551112233 x", "Email"),
            row(T + 1, "rx", "TA1AAA", "DMWEM", "hi", "Email"),
            row(T + 2, "rx", "TA1AAA", "DMWGPT", "q", "AI"),
            row(T + 3, "rx", "TA2BBB", "DMWGPT", "q2", "AI")])
        cfg = Path(d) / "aprsconfig.toml"
        from extensions.ai_gateway_ext import _OPTOUT_FILE
        (Path(d) / _OPTOUT_FILE).write_text("TA2BBB\n", encoding="ascii")
        mgr = types.SimpleNamespace(
            _sta_db_path=db, _msg_pending=[], _messages=[],
            config_path=str(cfg),
            _channel_map={"DMWGPT": "AI", "DMWEM": "Email", "DMWEM-5": "Email"})
        from aiohttp import web
        from aiohttp.test_utils import make_mocked_request

        async def call(handler, qs, app_public):
            app = web.Application()
            app["manager"] = mgr
            app["public"] = app_public
            req = make_mocked_request("GET", "/api/messages?" + qs, app=app)
            getattr(web_gui, "_pub_kept_cache", {}).clear()
            r = await handler(req)
            return json.loads(r.text)["msgs"]

        pub = getattr(web_gui, "get_public_messages", None)
        if pub is None:
            fail("kept", "no get_public_messages")
            return
        got = await call(pub, "kept=1&limit=100", True)
        by = {m["ts"]: m for m in got}
        if T + 1 in by:
            fail("kept", "the e-mail bridge's row reached the public page")
        elif T + 3 in by:
            fail("kept", "a NOLOOKUP station's row reached the public page")
        elif T + 0 not in by or by[T + 0]["channel"] != "APRS":
            fail("kept", "the old EMAIL row is not served as APRS: "
                 f"{by.get(T + 0)}")
        elif "905551112233" in by[T + 0]["text"]:
            fail("kept", "the number in the old EMAIL row is not masked")
        else:
            ok("public kept read: old EMAIL rows as APRS and masked, "
               "DMWEM and NOLOOKUP out")
        ai = await call(pub, "kept=1&limit=100&channel=AI", True)
        if [m["ts"] - T for m in ai] != [2]:
            fail("kept", f"public DMWGPT view has {[m['ts'] - T for m in ai]} (T+), want [2]")
        leak = await call(pub, "kept=1&limit=100&channel=Email", True)
        if any(m["channel"] == "Email" for m in leak):
            fail("kept", "channel=Email reads the bridge on the public app")
        svc = await call(web_gui.get_messages, "kept=1&limit=100&services=1",
                         False)
        st = sorted(m["ts"] - T for m in svc)
        if 0 in st:
            fail("kept", "the DMW services view still shows the old EMAIL "
                 "rows as this service's")
        elif st != [1, 2, 3]:
            fail("kept", f"admin DMW services view has {st}, want "
                 "[1, 2, 3] (T+)")
        else:
            ok("admin DMW services view: own aliases only (EMAIL out)")

asyncio.run(kept_reads())

# 5 ─ the WebSocket
bsrc = inspect.getsource(web_gui.AgentManager)
m = re.search(r'if p\.get\("type"\) == "msgs":(.*?)continue', bsrc, re.S)
if not m:
    fail("ws", "the broadcast has no msgs branch")
elif "public_messages(" not in m.group(1) or "pub_payloads.append" not in m.group(1):
    fail("ws", "public viewers do not get the filtered msgs push")
else:
    ok("public WebSocket pushes the filtered copy")

# 6 ─ the page
page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
if re.search(r"body\.public\s+#tab-msg\{display:none", page):
    fail("page", "the Messages tab is still hidden on the public page")
if "if(tab==='msg'&&window.PUBLIC)" in page:
    fail("page", "a saved Messages tab still sends a visitor to the map")
if 'value="ai"' not in page or "channel=AI" not in page:
    fail("page", "no DMWGPT view")
init = page[page.find("document.body.classList.add('public')"):]
init = init[:init.find("\n  }")]
if not re.search(r"\['svc','bridges'\][\s\S]*?\.remove\(\)", init):
    fail("page", "the public page keeps the DMW services / Bridge events views")
# 2026-12-11 (F-2026-12-11-04): the About panel's "see the messages" link
# was hidden on the public page by a rule from v3.2.128, when the tab was
# admin-only; v3.3.43 opened the tab and left the rule
if re.search(r"body\.public\s+#about-gw-link\s*\{\s*display:\s*none", page):
    fail("page", "the About panel's link to the messages is hidden on the public page")
for k in ("msg_ai", "msg_pubnote"):
    if len(re.findall(r"\b%s:\"" % k, page)) != 2:
        fail("page", f"{k} is not in both languages")
for lang, word in (("en", "masked"), ("tr", "maskelen")):
    blk = re.findall(r'about_data_txt:"([^"]*)"', page)
    if len(blk) != 2 or not any(word in b for b in blk):
        fail("page", f"{lang}: the data note does not say what is masked")
if not [f for f in fails if f.startswith("page")]:
    ok("page: tab on the public page, DMWGPT view, bridge views removed, "
       "masking stated in EN and TR")

if fails:
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1)
print("\nall clear")
