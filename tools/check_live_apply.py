#!/usr/bin/env python3
"""Fail if a saved setting needs Stop and Start to reach the running agent.

2026-11-29: the operator saved the beacon's position, the panel answered
"saved", and the beacon went on sending the previous one, a square's centre
2.5 km away, until a restart. A Save wrote the file and nothing else; the
log line asking for Stop and Start went unseen, and Stop and Start drops the
APRS-IS connection and this run's counters (F-2026-11-29-05).

What must hold (real extensions, a temporary config file, no network):

  1. the beacon reads its section again when the file changes, and sends the
     new position at once; a locator-only change sends nothing; a section
     that does not validate is ignored and the old position stays
  2. live_apply.apply() over a running set:
     a. builds again only the extensions whose section changed, swaps them
        into the registry, closes the old ones (their tasks end) and starts
        the new ones (the beacon sends the new position at once)
     b. leaves the others as the same instances
     c. carries message numbers and the Telegram update offset over
     d. updates the running config's sections in place - the loops started
        at Start hold references into them
     e. names connection settings (callsign) as needing Stop and Start
     f. a section that fails keeps the old instance and the old section
  3. the AI gateway takes a new section in place (same instance), and the
     provider follows both a live Save and an edit of the file
  4. a replaced logger closes only its own file handler
  5. wiring: the Save handler applies, Start builds through the same
     factory, the silence loop reads ai_ok each scan, the page reports it

Usage:  python tools/check_live_apply.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config as cfg_module  # noqa: E402
from extensions import ExtensionRegistry  # noqa: E402
from extensions.fixed_beacon import FixedBeacon  # noqa: E402
from extensions.logger_ext import Logger  # noqa: E402
from extensions.telegram_ext import Telegram  # noqa: E402
from extensions.ai_gateway_ext import AIGateway  # noqa: E402

P: list = []


def need(cond, what):
    if not cond:
        P.append(what)


def drain(q) -> list:
    out = []
    while not q.empty():
        out.append(q.get_nowait().decode("utf-8").strip())
    return out


def write(path, cfg):
    cfg_module.sync_config_to_file(cfg, path)
    # a strictly later mtime, whatever the file system's resolution
    t = time.time() + 2 + write.n
    write.n += 2
    os.utime(path, (t, t))
write.n = 0


def base_cfg() -> dict:
    c = copy.deepcopy(cfg_module.DEFAULTS)
    c["callsign"] = "TA1ABC-10"
    b = c["extensions"]["fixed_beacon"]
    b.update(enabled=True, ssid="TA1ABC-5", lat="3827.70N", lon="02706.07E",
             symbol_table="/", symbol="-", comment="test",
             beacon_interval_mins=30, locator="KM38nl20dt")
    c["extensions"]["logger"]["enabled"] = True
    c["extensions"]["telegram"].update(enabled=True, bot_token="1:stub",
                                       chat_id="1", poll_enabled=False)
    return c


async def until(fn, secs=3.0):
    end = time.time() + secs
    while time.time() < end:
        r = fn()
        if r:
            return r
        await asyncio.sleep(0.02)
    return fn()


async def beacon_file(d):
    path = os.path.join(d, "b.toml")
    c = base_cfg()
    write(path, c)
    run = cfg_module.load_config(path)
    FixedBeacon._FILE_CHECK_S = 0.05
    fb = FixedBeacon(run["extensions"]["fixed_beacon"], path)
    q: asyncio.Queue = asyncio.Queue()
    fb.set_own_writer(q)
    first = await until(lambda: drain(q))
    need(first and "3827.70N" in first[0], f"1: first beacon {first}")
    c["extensions"]["fixed_beacon"]["locator"] = "KM38nl"
    write(path, c)
    await asyncio.sleep(0.4)
    got = drain(q)
    need(not got, f"1: a locator-only change sent {got}")
    c["extensions"]["fixed_beacon"]["lat"] = "3828.75N"
    write(path, c)
    got = await until(lambda: drain(q))
    need(got and "3828.75N" in got[0], f"1: edited file, beacon sent {got}")
    c["extensions"]["fixed_beacon"]["lat"] = "38.4N"
    write(path, c)
    await asyncio.sleep(0.4)
    got = drain(q)
    need(not got and fb._config.get("lat") == "3828.75N",
         f"1: an unusable section was taken: {got} {fb._config.get('lat')}")
    await fb.close()


def build(key, sec):
    if key == "fixed_beacon":
        return FixedBeacon(sec, "")
    if key == "logger":
        return Logger(sec)
    if key == "telegram":
        return Telegram(sec)
    raise ValueError(f"no builder for {key}")


async def live(d):
    import live_apply
    path = os.path.join(d, "l.toml")
    c = base_cfg()
    write(path, c)
    run = cfg_module.load_config(path)
    q: asyncio.Queue = asyncio.Queue()
    cur = {}
    for k in live_apply.ORDER:
        if run["extensions"].get(k, {}).get("enabled"):
            cur[k] = build(k, run["extensions"][k])
    ExtensionRegistry.replace([cur[k] for k in live_apply.ORDER if k in cur])
    ExtensionRegistry.set_own_writers(q)
    await until(lambda: not q.empty())
    drain(q)
    old_b, old_l, old_t = cur["fixed_beacon"], cur["logger"], cur["telegram"]
    old_t._msg_counter, old_t._last_update_id = 41, 777
    run_beacon_sec = run["extensions"]["fixed_beacon"]

    c["extensions"]["fixed_beacon"]["lat"] = "3828.75N"
    c["extensions"]["telegram"]["chat_id"] = "2"
    c["callsign"] = "TA1ABC-11"
    write(path, c)
    r = await live_apply.apply(cur, run, cfg_module.load_config(path), build, q)
    new = r["current"]
    need(sorted(r["applied"]) == ["fixed_beacon", "telegram"],
         f"2a: applied {r['applied']}")
    need(new["fixed_beacon"] is not old_b, "2a: beacon not rebuilt")
    need(old_b._beacon_task.done(), "2a: the old beacon's task still runs")
    reg = ExtensionRegistry._extensions
    need(new["fixed_beacon"] in reg and old_b not in reg,
         "2a: registry not swapped")
    got = await until(lambda: drain(q))
    need(got and "3828.75N" in got[0], f"2a: the new beacon sent {got}")
    need(new["logger"] is old_l, "2b: an unchanged logger was rebuilt")
    need(new["telegram"]._msg_counter == 41
         and new["telegram"]._last_update_id == 777,
         "2c: Telegram state not carried")
    need(run["extensions"]["fixed_beacon"] is run_beacon_sec
         and run_beacon_sec.get("lat") == "3828.75N",
         "2d: running section not updated in place")
    need(r["restart"] == ["callsign"], f"2e: restart {r['restart']}")

    cur = new
    keep = cur["fixed_beacon"]
    c["extensions"]["fixed_beacon"]["lat"] = "38.4N"
    write(path, c)
    r = await live_apply.apply(cur, run, cfg_module.load_config(path), build, q)
    need(r["failed"] and r["failed"][0].startswith("fixed_beacon"),
         f"2f: failed {r['failed']}")
    need(r["current"]["fixed_beacon"] is keep
         and run["extensions"]["fixed_beacon"].get("lat") == "3828.75N",
         "2f: a failed section replaced the running one")

    c["extensions"]["fixed_beacon"]["enabled"] = False
    c["extensions"]["fixed_beacon"]["lat"] = "3828.75N"
    write(path, c)
    r = await live_apply.apply(r["current"], run, cfg_module.load_config(path), build, q)
    need("fixed_beacon" not in r["current"] and keep._beacon_task.done()
         and keep not in ExtensionRegistry._extensions,
         "2: a beacon switched off still runs")
    for e in r["current"].values():
        await e.close()


async def ai(d):
    gw = AIGateway({"enabled": True, "callsign": "DMWGPT", "provider": "deepseek",
                    "api_keys": {"deepseek": "a", "groq": "b"}}, "")
    need(gw.reconfigure({"enabled": True, "callsign": "DMWGPT", "provider": "groq",
                         "api_keys": {"deepseek": "a", "groq": "b"}}) is True,
         "3: reconfigure did not take the section")
    need(gw._provider == "groq" and "groq" in gw._base_url,
         f"3: provider after a live Save {gw._provider} {gw._base_url}")
    path = os.path.join(d, "a.toml")
    c = copy.deepcopy(cfg_module.DEFAULTS)
    c["extensions"]["ai_gateway"].update(enabled=True, callsign="DMWGPT",
                                         provider="deepseek",
                                         api_keys={"deepseek": "a", "groq": "b"})
    write(path, c)
    gw2 = AIGateway(cfg_module.load_config(path)["extensions"]["ai_gateway"], path)
    c["extensions"]["ai_gateway"]["provider"] = "groq"
    write(path, c)
    gw2._cfg_read_at = 0
    gw2._live_config()
    need(gw2._provider == "groq",
         f"3: provider after a file edit stayed {gw2._provider}")


async def logger_close(d):
    a = Logger({"enabled": True, "log_file": os.path.join(d, "a.log")})
    b = Logger({"enabled": True, "log_file": os.path.join(d, "b.log")})
    lg = logging.getLogger("aprs.packetfeed")
    await a.close()
    need(lg.handlers and getattr(lg.handlers[0], "baseFilename", "").endswith("b.log"),
         f"4: handlers after closing the old logger {lg.handlers}")
    await b.close()
    # file logging switched off by the Save: the new logger adds no handler,
    # so the old one must take its own away, or the file stays open and fed
    c = Logger({"enabled": True, "log_file": os.path.join(d, "c.log")})
    hc = c._handler
    Logger({"enabled": True, "log_file": ""})
    await c.close()
    need(not lg.handlers and hc.stream is None,
         f"4: file logging switched off, handlers left {lg.handlers}")


def wiring():
    wg = (ROOT / "web_gui.py").read_text(encoding="utf-8")
    ix = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    for what, hay, needle in (
        ("Save applies to the running agent", wg, "run_in_executor(None, mgr.apply_live)"),
        ("Start builds through the same factory", wg, "ext = self._build_ext(name, cfg)"),
        ("the beacon gets the config path", wg, "FixedBeacon(cfg, self.config_path)"),
        ("ai_ok read each scan", wg,
         "            try:\n                # Each scan, not once: ai_cfg is the running section"),
        ("the page reports what was applied", ix, "if(r.ok)saveLiveLog(r);"),
        ("Turkish text", ix, 'save_live_applied:"Çalışan ajana uygulandı'),
    ):
        need(needle in hay, f"5: missing: {what}")


async def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        for name, fn in (("beacon file", beacon_file), ("live apply", live),
                         ("ai gateway", ai), ("logger", logger_close)):
            try:
                await fn(d)
            except Exception as e:
                P.append(f"{name}: {type(e).__name__}: {e}")
        logging.getLogger("aprs.packetfeed").handlers = []
    wiring()
    for p in P:
        print("  FAIL", p)
    if P:
        print(f"FAIL: {len(P)} problem(s)")
        return 1
    print("OK: a Save reaches the running agent without Stop and Start")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
