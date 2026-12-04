#!/usr/bin/env python3
"""Fail if a map request can wait for the station list to be rebuilt.

2026-12-03 (F-2026-12-03-02): with 459k stations in the registry, a probe
of /api/stations every 2 s on the server saw 10 of 227 answers take 7-18 s,
about once a minute. Every map request (/api/stations, its bbox form, and
/api/clusters) waited for StationDB._slim_all() whenever its cache window
had run out, and that rebuild built a 45-key to_dict() per station to keep
16 keys.

What must hold (no network):

  1. _slim_all() rows are exactly what the to_dict() path gave: same keys,
     same order, same values, false `online` kept, empty values dropped
  2. once rows exist, web_gui._slim_ready() returns at once when they are
     stale, starts one rebuild in the background, and the rows are fresh
     when it finishes; with no rows at all it waits for the first build
  3. get_stations and get_clusters go through _slim_ready() and do not
     await _slim_all() themselves; get_slim() and slim_clusters() read the
     rows through _slim_rows() (bbox reads via _slim_snapshot(), which
     uses it), never rebuilding on the caller's thread
  4. the app's startup builds the rows in the background, so the first
     map request after a start does not wait for the whole first build:
     5.6 s on the server for v3.3.35 (F-2026-12-03-08)
  5. the rows stay fresh with nobody looking at the map: the first visitor
     after a quiet day got a 27-hour-old one (F-2026-12-04-01)

Usage:  python tools/check_slim_rebuild.py
Exit code 1 on failure.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from station_db import StationDB, StationRecord  # noqa: E402


def reference_rows(db: StationDB) -> list:
    """The rows as _slim_all() built them up to v3.3.28, via to_dict()."""
    recs = sorted(list(db._stations.values()),
                  key=lambda r: r.last_seen or 0, reverse=True)
    out = []
    for r in recs:
        d = r.to_dict()
        row = {}
        for k in db._SLIM_FIELDS:
            v = d[k]
            if v is None or v == "" or (k == "self_beacon" and not v):
                continue
            row[k] = v
        out.append(row)
    return out


def sample_db() -> StationDB:
    db = StationDB()
    now = time.time()
    cases = [
        # callsign, type, packets, age s, lat, lon, extra
        ("TA1AAA", "digi", 5, 60, 39.9, 32.8, {"self_beacon": True}),
        ("TA2BBB", "mobile", 3, 3 * 86400, 41.0, 29.0, {}),    # offline
        ("TA3CCC", "igate", 0, 400, None, None, {}),             # DB only
        ("TA4DDD", "wx", 9, 30, 0.0, 0.0, {"city": "", "ai_org": "Org"}),
        ("TA5EEE", "repeater", 2, 90, 38.4, 27.1,
         {"freq_mhz": 145.6, "symbol_overlay": "", "district": "Konak"}),
    ]
    for cs, typ, pk, age, lat, lon, extra in cases:
        r = StationRecord(cs)
        r.station_type = typ
        r.packet_count = pk
        r.last_seen = now - age
        r.first_seen = now - age - 100
        r.lat, r.lon = lat, lon
        for k, v in extra.items():
            setattr(r, k, v)
        db._stations[cs] = r
    return db


def main() -> int:
    p = []

    # 1 ---------------------------------------------------------------
    db = sample_db()
    db._slim_cache = None
    got = db._slim_all()
    want = reference_rows(db)
    if json.dumps(got) != json.dumps(want):
        p.append("1: _slim_all() rows differ from the to_dict() rows")
    if not any(r.get("online") is False for r in got):
        p.append("1: an offline station lost its online=false")

    # 2 ---------------------------------------------------------------
    import web_gui
    ready = getattr(web_gui, "_slim_ready", None)
    if ready is None:
        p.append("2: web_gui has no _slim_ready(); map requests wait "
                 "for the rebuild")
    else:
        db = sample_db()
        real = db._slim_all

        def slow():
            time.sleep(1.0)
            return real()

        async def run() -> None:
            db._slim_cache = None
            db._slim_all = slow
            t = time.time()
            await ready(db)
            if db._slim_cache is None or time.time() - t < 0.9:
                p.append("2: the first request did not wait for rows")
            old_ts = db._slim_cache_ts
            db._slim_cache_ts = 0.0             # stale
            t = time.time()
            await ready(db)
            took = time.time() - t
            if took > 0.3:
                p.append(f"2: with stale rows a request waited {took:.1f} s "
                         "for the rebuild")
            task = web_gui._slim_refresh
            if task is None:
                p.append("2: stale rows did not start a rebuild")
            else:
                await ready(db)                   # no second rebuild
                if web_gui._slim_refresh is not task:
                    p.append("2: a second rebuild started while one ran")
                await task
                if db._slim_cache_ts <= old_ts:
                    p.append("2: the background rebuild left the rows stale")

        asyncio.run(run())

    # 3 ---------------------------------------------------------------
    for name in ("get_stations", "get_clusters"):
        src = inspect.getsource(getattr(web_gui, name))
        if "_slim_ready(" not in src:
            p.append(f"3: {name} does not use _slim_ready()")
        if re.search(r"run_in_executor\(\s*None\s*,\s*db\._slim_all", src):
            p.append(f"3: {name} awaits _slim_all() itself")
    # Since v3.3.32 the bbox reads go through _slim_snapshot(), which pairs
    # the rows with their grid index (F-2026-12-03-05); it must read them
    # through _slim_rows() in turn.
    snap = inspect.getsource(StationDB._slim_snapshot) \
        if hasattr(StationDB, "_slim_snapshot") else ""
    if snap and ("_slim_all(" in snap or "_slim_rows(" not in snap):
        p.append("3: StationDB._slim_snapshot can rebuild on the caller's "
                 "thread")
    for name in ("get_slim", "slim_clusters"):
        src = inspect.getsource(getattr(StationDB, name))
        reads = "_slim_rows(" in src or (snap and "_slim_snapshot(" in src)
        if "_slim_all(" in src or not reads:
            p.append(f"3: StationDB.{name} can rebuild on the caller's "
                     "thread")

    # 4 ---------------------------------------------------------------
    src = inspect.getsource(web_gui.on_startup)
    if not re.search(r"keep_running\([^)]*_slim_keep_fresh\(\s*mgr\._station_db",
                     src):
        p.append("4: startup does not build the map rows; the first map "
                 "request after a start waits for the first build")

    # 5 ---------------------------------------------------------------
    keep = getattr(web_gui, "_slim_keep_fresh", None)
    if keep is None:
        p.append("5: nothing refreshes the map rows unless someone looks")
    else:
        db = sample_db()
        db._SLIM_CACHE_TTL = 0.05
        web_gui._SLIM_KEEP_S = 0.1
        web_gui._slim_lock = web_gui._slim_refresh = None

        async def idle() -> None:
            task = asyncio.create_task(keep(db))
            await asyncio.sleep(0.5)
            db.ingest("TA1NEW>APRS,TCPIP*,qAC,T2TEST:!3900.00N/03300.00E>")
            await asyncio.sleep(1.0)                # no request in between
            task.cancel()
            if not any(r["callsign"] == "TA1NEW" for r in db._slim_cache or []):
                p.append("5: a station heard while nobody looked at the map "
                         "is not on it")

        asyncio.run(idle())

    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: map requests answer from the rows they have; one rebuild "
          "runs behind them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
