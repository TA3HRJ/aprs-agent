"""
Apply a saved config to the running agent, without Stop and Start.

Until v3.3.21 a Save in the web GUI wrote the file and nothing else; the
running agent kept what it had read at Start, and the log said to press
Stop and Start. That dropped the APRS-IS connection and this run's counters
to change one beacon field, and the reminder went to the log, where it was
not seen: on 2026-11-29 the operator saved the station's position, the
panel said "saved", and the beacon would have gone on sending a square's
centre 2.5 km away until the next restart (F-2026-11-29-05).

Now an extension whose section changed is applied on the agent's own event
loop: taken in place when it can (the AI gateway, which holds conversations
and resends waiting for an ack), otherwise built again beside the running
one, given what must not restart from zero, swapped into the registry in one
step, and the old instance closed. Extensions whose section did not change
are not touched.

What this cannot apply is the connection itself and the loops started with
it: the APRS-IS login and filter, the feed mode, and the monitor and station
AI loops. Those are named back to the operator as needing Stop and Start,
so nobody is told a change took when it did not.

Developed by TA3HX, TA3PKS & TA3EKM
"""
from __future__ import annotations

import copy
from typing import Callable

from extensions import Extension, ExtensionRegistry

# Config keys of the extensions, in the order they are registered at Start
# (and so the order a packet reaches them).
ORDER = ("twitter", "bluesky", "whatsapp", "telegram", "ai_gateway", "imap",
         "logger", "smtp", "fixed_beacon")

# An extension that reads another one's section when it is built.
DEPENDS = {"smtp": ("imap",)}

# Top-level settings read once, at Start, by the connection or by a loop
# started with it. A change to one of these is reported, not applied.
AT_START = ("server", "port", "callsign", "allowed_callsigns", "full_feed",
            "rate_limit_pps", "ip_family", "repeater_db_path", "monitor", "station_ai",
            "extension_server")


def plan(running: dict, new: dict) -> "tuple[list, list]":
    """(extension keys to apply, top-level keys that need Stop and Start)."""
    re_, ne = running.get("extensions", {}), new.get("extensions", {})

    def moved(k):
        return re_.get(k, {}) != ne.get(k, {})

    exts = [k for k in ORDER
            if moved(k) or any(moved(d) for d in DEPENDS.get(k, ()))]
    restart = [k for k in AT_START if running.get(k) != new.get(k)]
    return exts, restart


async def apply(current: "dict[str, Extension]", running: dict, new: dict,
                build: Callable[[str, dict], Extension],
                queue) -> dict:
    """Apply `new` over `running`. Runs on the agent's event loop.

    current: config key -> the live instance, for the extensions running now
    running: the config the agent runs on; its extension sections are
             updated in place, because the loops started at Start hold
             references into it (the AI section is read by the silence and
             propagation notes, the Telegram section by the notifier)
    build:   (key, section) -> a new, wired instance; raises if unusable
    queue:   the APRS-IS outbound queue now, or None between connections

    Returns {"applied": [...], "failed": [...], "restart": [...],
    "current": {key: instance}}. A section that fails leaves its old
    instance running and its running section as it was, so the next Save
    tries again.
    """
    keys, restart = plan(running, new)
    new_ext = new.get("extensions", {})
    run_ext = running.setdefault("extensions", {})
    applied, failed = [], []
    out: "dict[str, Extension]" = {}
    started, retired = [], []

    for key in ORDER:
        old = current.get(key)
        if key not in keys:
            if old is not None:
                out[key] = old
            continue
        sec = copy.deepcopy(new_ext.get(key, {}))
        try:
            if not sec.get("enabled"):
                ext = None
            elif old is not None and old.reconfigure(sec):
                ext = old
            else:
                ext = build(key, sec)
                if old is not None and type(old) is type(ext):
                    ext.adopt(old)
                started.append(ext)
        except Exception as e:
            failed.append(f"{key}: {e}")
            if old is not None:
                out[key] = old
            continue
        if ext is not None:
            out[key] = ext
        if old is not None and old is not ext:
            retired.append(old)
        applied.append(key)
        # In place, never replaced: see `running` above.
        run_ext.setdefault(key, {})
        run_ext[key].clear()
        run_ext[key].update(sec)

    ExtensionRegistry.replace([out[k] for k in ORDER if k in out])
    for old in retired:
        try:
            await old.close()
        except Exception as e:
            old.error(f"closing after a live Save failed: {e}")
    if queue is not None:
        for ext in started:
            ext.set_own_writer(queue)
    for ext in started:
        ext.log("started with the saved settings, without a restart")
    return {"applied": applied, "failed": failed, "restart": restart,
            "current": out}
