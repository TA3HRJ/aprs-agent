#!/usr/bin/env python3
"""Fail if stations not heard for 30 days stay in the registry or database.

2026-12-03 (F-2026-12-03-03): the registry only grew. It held 459,288
stations, 51% of them last heard more than 30 days before, and every map
rebuild, the hourly full flush and every start walked them all. The
operator chose 30 days.

What must hold (no network):

  1. StationDB.prune_unheard() drops, from memory and from the database,
     every station whose last packet is more than 30 days older than the
     newest packet heard; it keeps the rest, and it keeps records that
     never had a packet (repeater database only)
  2. the age is counted from the newest packet, not the clock: a registry
     restored after a long downtime is not emptied
  3. the persist loop runs it (two minutes after start, then hourly)
  4. ingest() and search() read the registry with one lookup, so a station
     pruned from another thread between "in" and [] cannot raise KeyError
  5. the count of stations ever tracked survives the prune, a restart, and
     a pruned station coming back, without counting it twice
     (StationDB.count_ever, F-2026-12-03-04)
  6. /api/counters "stations", the stats push and the stats bar's Registry
     cell show that count

Usage:  python tools/check_registry_prune.py
Exit code 1 on failure.
"""
from __future__ import annotations

import inspect
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from station_db import StationDB, StationRecord  # noqa: E402

DAY = 86400


def rec(db: StationDB, cs: str, seen: float, packets: int = 3) -> None:
    r = StationRecord(cs)
    r.packet_count = packets
    r.first_seen = r.last_seen = seen
    db._stations[cs] = r


def rows(path: str) -> set:
    con = sqlite3.connect(path)
    try:
        return {c for (c,) in con.execute("SELECT callsign FROM stations")}
    finally:
        con.close()


def main() -> int:
    p = []
    if not hasattr(StationDB, "prune_unheard"):
        p.append("1: StationDB has no prune_unheard(); the registry only grows")
    else:
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            # 1 -------------------------------------------------------
            path = str(Path(td) / "a.db")
            db = StationDB()
            db.last_ingest_ts = now
            rec(db, "KEEP-1", now - 10 * DAY)
            rec(db, "KEEP-2", now - 29 * DAY)
            rec(db, "OLD-1", now - 31 * DAY)
            rec(db, "OLD-2", now - 90 * DAY)
            rec(db, "DBONLY", now - 90 * DAY, packets=0)
            db.save_sqlite(path, True)
            gone, n = db.prune_unheard(path)
            want = {"KEEP-1", "KEEP-2", "DBONLY"}
            if set(db._stations) != want:
                p.append(f"1: registry after prune is {sorted(db._stations)}")
            if rows(path) != want:
                p.append(f"1: database after prune is {sorted(rows(path))}")
            if (gone, n) != (2, 2):
                p.append(f"1: prune_unheard() returned {(gone, n)}, "
                         "not (2, 2)")

            # 5 -------------------------------------------------------
            ever = getattr(db, "count_ever", None)
            if ever is None:
                p.append("5: StationDB has no count_ever(); the station "
                         "count halves with the prune")
            else:
                if ever() != 5:
                    p.append(f"5: count_ever() is {ever()} after the prune, "
                             "not the 5 ever tracked")
                rec(db, "OLD-1", now)             # it comes back
                db.save_sqlite(path, True)
                db.prune_unheard(path)
                if ever() != 5:
                    p.append(f"5: a returning station is counted twice: "
                             f"count_ever() is {ever()}, not 5")
                again = StationDB()
                again.load_sqlite(path)
                if again.count_ever() != 5:
                    p.append(f"5: after a restart count_ever() is "
                             f"{again.count_ever()}, not 5")

            # 2 -------------------------------------------------------
            path = str(Path(td) / "b.db")
            db = StationDB()
            newest = now - 60 * DAY             # down for two months
            db.stored_newest_seen = newest
            rec(db, "LAST-HEARD", newest)
            rec(db, "WEEK-BEFORE", newest - 7 * DAY)
            rec(db, "LONG-GONE", newest - 40 * DAY)
            db.save_sqlite(path, True)
            db.prune_unheard(path)
            if set(db._stations) != {"LAST-HEARD", "WEEK-BEFORE"}:
                p.append("2: after a downtime the cut followed the clock: "
                         f"{sorted(db._stations)} left")

    # 3 ---------------------------------------------------------------
    import web_gui
    if "prune_unheard" not in inspect.getsource(web_gui._persist_loop):
        p.append("3: the persist loop never prunes")

    # 4 ---------------------------------------------------------------
    for name in ("ingest", "search"):
        src = inspect.getsource(getattr(StationDB, name))
        # a read by [] (an assignment into the dict is fine)
        if re.search(r"self\._stations\[\s*\w+\s*\](?!\s*=[^=])", src):
            p.append(f"4: StationDB.{name} reads the registry with [] after "
                     "an 'in' test")

    # 6 ---------------------------------------------------------------
    if "count_ever()" not in inspect.getsource(web_gui.counters):
        p.append("6: /api/counters 'stations' is not the count ever tracked")
    if '"stations_ever"' not in inspect.getsource(web_gui.AgentManager):
        p.append("6: the stats push carries no stations_ever")
    page = (Path(__file__).resolve().parent.parent / "static" /
            "index.html").read_text(encoding="utf-8")
    m = re.search(r"const _reg=([^;]*);", page)
    if not m or "stations_ever" not in m.group(1) or \
            "$('xRG').textContent=_reg" not in page:
        p.append("6: the stats bar's Registry cell does not show "
                 "stations_ever")

    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: stations unheard for 30 days leave the registry and the "
          "database")
    return 0


if __name__ == "__main__":
    sys.exit(main())
