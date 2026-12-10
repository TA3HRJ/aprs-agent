#!/usr/bin/env python3
"""Fail if the APRS-IS connections cannot be kept off IPv6.

2026-12-11 (F-2026-12-11-05): on the VPS the full feed reconnected about
110 times a day, every nine or ten minutes. Each time the connection was
over IPv6, the server stopped sending for about a minute and then dropped
it, and the packets in between were lost. An IPv6 ping from the host lost
17 s at that moment and an IPv4 ping lost nothing. The two daily runs that
landed on IPv4 held one connection for 24 hours each. What must hold
(no network):

  1. `ip_family` maps "any"/"ipv4"/"ipv6" (any case, spaces) to the socket
     family, and anything else to "any"; the default is "any"
  2. the main feed connects with that family
  3. the side feed resolves with that family
  4. the key is in the defaults and the template, and a change to it is
     reported as needing Stop and Start, like the other connection keys

Usage:  python tools/check_ip_family.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import io
import socket
import sys
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import aprs_connection as ac  # noqa: E402
import config as cfgmod  # noqa: E402
import live_apply  # noqa: E402


class Stop(BaseException):
    """Ends a connection loop from inside the fake connect."""


fails: list = []


def fail(msg: str) -> None:
    fails.append(msg)
    print("  FAIL  " + msg)


def ok(msg: str) -> None:
    print("  ok    " + msg)


def main() -> int:
    # 1
    fam = getattr(ac, "ip_family", None)
    if fam is None:
        fail("aprs_connection has no ip_family()")
    else:
        cases = [({}, socket.AF_UNSPEC), ({"ip_family": "any"}, socket.AF_UNSPEC),
                 ({"ip_family": "ipv4"}, socket.AF_INET),
                 ({"ip_family": " IPv6 "}, socket.AF_INET6),
                 ({"ip_family": "v4"}, socket.AF_UNSPEC),
                 ({"ip_family": None}, socket.AF_UNSPEC)]
        bad = [(c, fam(c)) for c, want in cases if fam(c) != want]
        if bad:
            fail(f"ip_family() maps wrongly: {bad}")
        else:
            ok("ip_family() maps any/ipv4/ipv6, unknown -> any")

    # 2
    seen: list = []

    async def fake_open(host, port, **kw):
        seen.append(kw.get("family", socket.AF_UNSPEC))
        raise Stop

    real_open = asyncio.open_connection
    cfg = {"server": "rotate.example", "port": 14580, "callsign": "N0CALL-5",
           "allowed_callsigns": ["N0CALL"], "ip_family": "ipv4"}
    asyncio.open_connection = fake_open
    try:
        with redirect_stderr(io.StringIO()):
            asyncio.run(ac.start_server(cfg, ac.ConStore()))
    except Stop:
        pass
    finally:
        asyncio.open_connection = real_open
    if seen[:1] != [socket.AF_INET]:
        fail(f"main feed connected with family {seen[:1]}, expected AF_INET")
    else:
        ok("main feed connects over the configured family")

    # 3
    resolved: list = []

    async def fake_resolve(server, port, family=socket.AF_UNSPEC):
        resolved.append(family)
        raise Stop

    real_resolve, real_stagger = ac._resolve, ac.CONNECT_STAGGER_S
    ac._resolve, ac.CONNECT_STAGGER_S = fake_resolve, 0
    try:
        with redirect_stderr(io.StringIO()):
            asyncio.run(ac._side_feed(dict(cfg, full_feed=True), ac.ConStore(),
                                      frozenset({"DMWGPT"})))
    except Stop:
        pass
    finally:
        ac._resolve, ac.CONNECT_STAGGER_S = real_resolve, real_stagger
    if resolved[:1] != [socket.AF_INET]:
        fail(f"side feed resolved with family {resolved[:1]}, expected AF_INET")
    else:
        ok("side feed resolves with the configured family")

    # 4
    tmpl = (ROOT / "aprsconfig.toml.template").read_text(encoding="utf-8")
    if cfgmod.DEFAULTS.get("ip_family") != "any":
        fail("DEFAULTS has no ip_family = \"any\"")
    if "\nip_family = " not in tmpl:
        fail("the template does not show ip_family")
    _, restart = live_apply.plan({"ip_family": "any"}, {"ip_family": "ipv4"})
    if "ip_family" not in restart:
        fail("a change to ip_family is not reported as needing Stop and Start")
    if not [f for f in fails if "DEFAULTS" in f or "template" in f
            or "Stop and Start" in f]:
        ok("key in defaults and template; a change needs Stop and Start")

    if fails:
        print(f"\n{len(fails)} failure(s)")
        return 1
    print("\nall clear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
