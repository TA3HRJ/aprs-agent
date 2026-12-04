#!/usr/bin/env python3
"""Fail if the map rows are not kept up to date record by record, or if
what is kept differs from building every row anew.

2026-12-03 (F-2026-12-03-06): every refresh of the map's station rows built
all ~227k of them, 1.5 s on the server, while a few hundred had changed
(65 stations heard a second). Since v3.3.34 a refresh rebuilds only the
stations queued by StationDB.slim_mark() and those whose online time ran
out; a full build runs at start, on an error, and every 15 minutes as a
safety net that compares the two.

What must hold (no network):

  1. after the first build, a refresh rebuilds the rows of the stations
     that changed, not every row
  2. over random rounds of packets (new stations, moves across cells, type
     changes), AI notes, prunes and time passing (stations going offline),
     the rows, their order (newest first) and the grid index are what a
     full build of every row gives, and each grid cell lists its rows in
     the rows' own order; the safety net finds 0 differences
  3. a change the queue never heard of is found by the safety net, and the
     full build it triggers puts it right
  4. the queue holds each station once however often it changes, and the
     offline schedule stays bounded
  5. a failing refresh falls back to the full build and is counted; a
     clock that goes back is counted and rebuilt in full; neither raises
  6. packets, prunes, refreshes and map reads on separate threads at once
     raise nothing, every row a box read returns lies in the box, and the
     rows end up equal to a full build
  7. every assignment to a field the map row carries is in a function that
     queues the station (or only runs from one), so no change is missed
     silently; the audit's findings reach the journal
  8. renumbering the rows (the holes moved rows leave behind) keeps all of
     the above; items 2 and 6 renumber often
  9. a packet that lands during a full build, after the order is read and
     before its station's row is built, does not leave that row out of
     order (live 2026-12-03, F-2026-12-03-09)
  10. a station whose name holds a space (objects, "HB9QAA A") changed
     while the safety net runs is skipped like any other, not counted as
     a difference (live 2026-12-03, F-2026-12-03-10)
  11. packets that keep arriving while rows are built do not turn the next
     refreshes into full builds (live 2026-12-04, F-2026-12-04-01)

Usage:  python tools/check_slim_live.py
Exit code 1 on failure.
"""
from __future__ import annotations

import ast
import inspect
import random
import sys
import threading
import time as real_time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import packet_parser  # noqa: E402
import station_db  # noqa: E402
from station_db import StationDB  # noqa: E402

SLIM_FIELDS = {"station_type", "icon", "symbol", "symbol_table",
               "symbol_overlay", "city", "district", "locator", "lat", "lon",
               "freq_mhz", "ai_org", "packet_count", "last_seen",
               "self_beacon", "callsign"}


class Clock:
    """time, with time() under the check's control."""

    def __init__(self, t: float) -> None:
        self.t = t

    def time(self) -> float:
        return self.t

    def __getattr__(self, name):
        return getattr(real_time, name)


def ref_rows(db: StationDB, now: float) -> dict:
    """Every row as v3.3.33 built it, by callsign: written out here, not
    taken from StationDB, so the comparison is with something else."""
    out = {}
    for r in list(db._stations.values()):
        row = {}
        for k, a in StationDB._SLIM_ATTRS:
            v = getattr(r, a)
            if v is None or v == "":
                continue
            row[k] = v
        if r.packet_count != 0:
            row["online"] = (now - r.last_seen) < station_db.OFFLINE_THRESHOLD \
                .get(r.station_type, 4 * 3600)
        row["last_seen"] = int(r.last_seen)
        if r.self_beacon:
            row["self_beacon"] = r.self_beacon
        out[r.callsign] = row
    return out


def compare(db: StationDB, now: float) -> list[str]:
    """What differs between the published rows and grid and a full build."""
    want = ref_rows(db, now)
    rows, grid, byseq = db._slim_state
    bad = []
    place = {id(r): i for i, r in enumerate(rows)}
    got = {r["callsign"]: r for r in rows}
    if len(got) != len(rows):
        bad.append("a callsign appears twice in the rows")
    diff = [cs for cs in set(want) | set(got) if want.get(cs) != got.get(cs)]
    if diff:
        bad.append(f"{len(diff)} rows differ, e.g. {sorted(diff)[:3]}")
    seen = [r["last_seen"] for r in rows]
    if seen != sorted(seen, reverse=True):
        bad.append("rows are not newest first")
    cells: dict = {}
    for r in rows:
        k = station_db._row_cell(r)
        if k is not None:
            cells.setdefault(k, set()).add(r["callsign"])
    if len(byseq) - byseq.count(None) != len(rows):
        bad.append("rows by number hold rows that left, or miss some")
    try:
        grid = {k: [byseq[i] for i in v] for k, v in grid.items()}
    except (IndexError, TypeError):
        return bad + ["the grid holds a number with no row"]
    have = {k: {r["callsign"] for r in v if r} for k, v in grid.items()}
    if have != cells:
        bad.append("the grid does not hold each row in its cell")
    for k, v in grid.items():
        if any(r is None or got.get(r["callsign"]) is not r for r in v):
            bad.append(f"grid cell {k} holds a row the list does not")
            break
        s = [place[id(r)] for r in v]
        if s != sorted(s):
            bad.append(f"grid cell {k} is not in the rows' order")
            break
    return bad


def line(cs: str, lat: float, lon: float, sym: str = ">") -> str:
    ns, ew = "N" if lat >= 0 else "S", "E" if lon >= 0 else "W"
    lat, lon = abs(lat), abs(lon)
    return ("%s>APRS,TCPIP*,qAC,T2TEST:!%02d%05.2f%s/%03d%05.2f%s%s"
            % (cs, int(lat), (lat - int(lat)) * 60, ns,
               int(lon), (lon - int(lon)) * 60, ew, sym))


def refresh(db: StationDB) -> None:
    db._slim_cache_ts = 0.0
    db._slim_all()


def main() -> int:
    p = []
    if not hasattr(StationDB, "slim_mark"):
        p.append("1: StationDB has no slim_mark(); every refresh builds "
                 "every row")
    else:
        rng = random.Random(20261203)
        clock = Clock(1_800_000_000.0)
        saved = station_db.time, packet_parser.time
        station_db.time = packet_parser.time = clock
        try:
            run(p, rng, clock)
            busy(p, clock)
        finally:
            station_db.time, packet_parser.time = saved
        concurrent(p)
    static(p)
    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: map rows are kept record by record and match a full build")
    return 0


def run(p: list, rng: random.Random, clock: Clock) -> None:
    db = StationDB()
    # Audits only where called below: the timed one would repair a fault
    # before compare() could see it.
    db._SLIM_AUDIT_S = float("inf")
    calls = [f"TA{rng.randrange(10)}{chr(65 + i % 26)}{i:04d}-{i % 16}"
             for i in range(3000)]
    syms = [">", "#", "r", "_", "-", "&"]

    def spot():
        if rng.random() < 0.5:
            return rng.uniform(36, 42), rng.uniform(26, 45)
        return rng.uniform(-80, 80), rng.uniform(-179, 179)

    for cs in calls:
        clock.t += rng.uniform(0, 3)
        db.ingest(line(cs, *spot(), rng.choice(syms)))
    refresh(db)
    p += [f"2: first build: {b}" for b in compare(db, clock.t)]

    # 1 ---------------------------------------------------------------
    built = []
    real_row = db._slim_row
    db._slim_row = lambda r, now: (built.append(1), real_row(r, now))[1]
    for cs in rng.sample(calls, 20):
        clock.t += 1
        db.ingest(line(cs, *spot()))
    refresh(db)
    if len(built) > 200:
        p.append(f"1: 20 changed stations rebuilt {len(built)} rows")
    del db._slim_row

    # 2a: a station heard long ago, with no position, gets one from the
    # repeater database: its row joins a cell of newer rows, by when it was
    # heard, not at the newest end.
    bare = [f"TA9Z{i:03d}-{i % 9 + 1}" for i in range(60)]
    for cs in bare:
        clock.t += 1
        db.ingest(f"{cs}>APRS,TCPIP*,qAC,T2TEST:>status only")
    for _ in range(300):
        clock.t += 0.5
        db.ingest(line(rng.choice(calls), rng.uniform(37, 41),
                       rng.uniform(27, 44)))
    refresh(db)
    import json as _json
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "rep.json"
        path.write_text(_json.dumps([
            {"callsign": cs, "lat": rng.uniform(37, 41),
             "lon": rng.uniform(27, 44), "city": "Test", "frequency": 145.6}
            for cs in bare]), encoding="utf-8")
        db.load_repeater_db(str(path))
    clock.t += 1
    refresh(db)
    p += [f"2: after the repeater database: {b}"
          for b in compare(db, clock.t)]
    if not any(r.get("city") == "Test" and r.get("lat") is not None
               for r in db._slim_cache):
        p.append("2: the repeater database gave no station a position; "
                 "item 2a tests nothing")

    # 2 ---------------------------------------------------------------
    audits = 0
    states = set()
    renumber = [False]                                # 8: every other round
    db._slim_holes_max = lambda rows: 50 if renumber[0] else 10 ** 9
    for rnd in range(60):
        renumber[0] = rnd % 2 == 1
        for _ in range(rng.randrange(1, 80)):
            clock.t += rng.uniform(0, 2)
            cs = rng.choice(calls) if rng.random() < 0.9 else \
                f"NEW{rnd}X{rng.randrange(10**6)}"
            if rng.random() < 0.7 and cs in db._stations and \
                    db._stations[cs].lat is not None:
                r = db._stations[cs]             # a small move, often
                lat = max(-80, min(80, r.lat + rng.uniform(-1.5, 1.5)))
                lon = max(-179, min(179, r.lon + rng.uniform(-1.5, 1.5)))
            else:
                lat, lon = spot()
            db.ingest(line(cs, lat, lon, rng.choice(syms)))
        r = db._stations.get(rng.choice(calls))
        if r is not None and rng.random() < 0.3:
            r.ai_org = rng.choice(["", "Club %d" % rng.randrange(5)])
            db.slim_mark(r)
        if rng.random() < 0.1:
            db.prune_unheard(None, rng.uniform(600, 7200))
        clock.t += rng.choice([1, 5, 60, 700, 2000, 8000])
        refresh(db)
        states |= {r.get("online") for r in db._slim_cache}
        bad = compare(db, clock.t)
        if bad:
            p += [f"2: round {rnd}: {b}" for b in bad]
            break
        if rnd % 10 == 9:
            audits += 1
            n = db._slim_audit(clock.t)
            if n:
                p.append(f"2: round {rnd}: the safety net found {n} "
                         f"differences: {db.slim_audit_last[3]}")
                break
    if db.slim_errors or db.slim_resorts:
        p.append(f"2: {db.slim_errors} errors, {db.slim_resorts} re-sorts "
                 f"on the way: {db.slim_last_error}")
    if not {True, False} <= states:
        p.append("2: the rounds never had both online and offline rows")
    if db.slim_renumbers < 3:
        p.append(f"8: the rounds renumbered {db.slim_renumbers} times; "
                 "item 8 tests nothing")
    del db._slim_holes_max

    # 9 ---------------------------------------------------------------
    target = min(list(db._stations.values())[1:], key=lambda r: r.last_seen)
    real_row = db._slim_row
    fired = []

    def racing(r, now):
        if not fired:                   # as ingest on the other thread does
            fired.append(1)
            target.last_seen = int(clock.t)
            db.slim_mark(target)
        return real_row(r, now)
    db._slim_row = racing
    db._slim_full(clock.t)
    del db._slim_row
    refresh(db)
    p += [f"9: a packet during a full build: {b}"
          for b in compare(db, clock.t)]

    # 10 --------------------------------------------------------------
    obj = station_db.StationRecord("HB9TST A")
    obj.lat, obj.lon, obj.packet_count = 46.5, 7.5, 1
    obj.last_seen = int(clock.t)
    db._stations[obj.callsign] = obj
    db.slim_mark(obj)
    clock.t += 1
    refresh(db)
    obj.ai_org = "Changed meanwhile"            # as the other thread does
    db.slim_mark(obj)
    n = db._slim_audit(clock.t)
    if n:
        p.append(f"10: a change during the safety net counted as {n} "
                 f"difference(s): {db.slim_audit_last[3]}")
    refresh(db)

    # 3 ---------------------------------------------------------------
    r = next(r for r in db._stations.values() if r.lat is not None)
    r.lat = -r.lat if abs(r.lat) > 2 else r.lat + 10   # no slim_mark
    refresh(db)
    if not compare(db, clock.t):
        p.append("3: an unqueued change showed up anyway; item 3 tests "
                 "nothing")
    n = db._slim_audit(clock.t)
    if n < 1:
        p.append("3: the safety net missed an unqueued change")
    bad = compare(db, clock.t)
    if bad:
        p.append(f"3: after the safety net: {bad}")

    # 3b: the timed safety net runs by itself after _SLIM_AUDIT_S
    db._SLIM_AUDIT_S = 900.0
    r = next(r for r in db._stations.values() if r.lat is not None)
    r.lat = -r.lat if abs(r.lat) > 2 else r.lat + 10   # no slim_mark
    clock.t += 901
    refresh(db)
    a = db.slim_audit_last
    if a is None or a[0] != clock.t or a[1] < 1:
        p.append(f"3: the timed safety net did not run or found nothing: {a}")
    bad = compare(db, clock.t)
    if bad:
        p.append(f"3: after the timed safety net: {bad}")
    db._SLIM_AUDIT_S = float("inf")

    # 4 ---------------------------------------------------------------
    some = rng.sample(calls, 50)
    for _ in range(20):
        for cs in some:
            clock.t += 0.01
            db.ingest(line(cs, *spot()))
    if len(db._slim_q) > 50:
        p.append(f"4: 50 stations, 20 packets each, queued "
                 f"{len(db._slim_q)} times")
    refresh(db)
    if len(db._slim_flips) > 2 * len(db._slim_flip_at) + 1024:
        p.append(f"4: the offline schedule holds {len(db._slim_flips)} "
                 f"for {len(db._slim_flip_at)} stations")

    # 5 ---------------------------------------------------------------
    def boom(now):
        raise ValueError("injected")
    db._slim_update = boom
    errs = db.slim_errors
    try:
        db.ingest(line(calls[0], 41.0, 29.0))
        clock.t += 1
        refresh(db)
        if db.slim_errors != errs + 1:
            p.append("5: a failing refresh was not counted")
    except Exception as e:  # noqa: BLE001
        p.append(f"5: a failing refresh raised {e!r}")
    del db._slim_update
    p += [f"5: after the fallback: {b}" for b in compare(db, clock.t)]
    resorts = db.slim_resorts
    clock.t -= 3600                              # the clock goes back
    db.ingest(line(calls[1], 40.0, 30.0))
    try:
        refresh(db)
    except Exception as e:  # noqa: BLE001
        p.append(f"5: a clock going back raised {e!r}")
    if db.slim_resorts != resorts + 1:
        p.append("5: a row out of order was not rebuilt in full")
    p += [f"5: after the clock went back: {b}" for b in compare(db, clock.t)]


def busy(p: list, clock: Clock) -> None:
    """11: 60 packets a second during a 3 s build, then ten refreshes."""
    rng = random.Random(11)
    db = StationDB()
    db._SLIM_AUDIT_S = float("inf")
    calls = [f"TC{i:05d}" for i in range(3000)]

    def hear(n):
        for _ in range(n):
            db.ingest(line(rng.choice(calls), rng.uniform(36, 42),
                           rng.uniform(26, 45)))
    for cs in calls:
        clock.t += 0.1
        db.ingest(line(cs, 39.0, 33.0))
    real_row = db._slim_row
    built = [0]

    def slow(r, now):
        built[0] += 1
        if built[0] % 50 == 0:
            clock.t += 0.05
            hear(3)
        return real_row(r, now)
    db._slim_row = slow
    refresh(db)
    for _ in range(10):
        clock.t += 5
        hear(300)
        refresh(db)
    if db.slim_resorts or db.slim_errors:
        p.append(f"11: {db.slim_resorts} of 10 refreshes on a busy feed were "
                 f"full builds ({db.slim_errors} errors)")
    del db._slim_row
    clock.t += 1
    refresh(db)
    p += [f"11: on a busy feed: {b}" for b in compare(db, clock.t)]


def concurrent(p: list) -> None:
    db = StationDB()
    rng = random.Random(7)
    calls = [f"TB{i:05d}-{i % 16}" for i in range(4000)]
    for cs in calls:
        db.ingest(line(cs, rng.uniform(-60, 60), rng.uniform(-170, 170)))
    db._slim_all()
    db._slim_holes_max = lambda rows: 200
    stop = threading.Event()
    errors = []

    def guard(f):
        def run():
            try:
                while not stop.is_set():
                    f()
            except Exception as e:  # noqa: BLE001
                errors.append(f"{f.__name__}: {e!r}")
        return run

    def packets():
        cs = rng.choice(calls)
        db.ingest(line(cs, rng.uniform(-60, 60), rng.uniform(-170, 170)))

    def refresher():
        refresh(db)

    def reader():
        s = rng.uniform(-60, 50)
        w = rng.uniform(-170, 150)
        box = (s, w, s + rng.uniform(1, 30), w + rng.uniform(1, 60))
        for r in db.get_slim(0, box)[0]:
            if not (box[0] <= r["lat"] <= box[2]
                    and box[1] <= r["lon"] <= box[3]):
                raise AssertionError(f"{r['callsign']} is outside {box}")
        db.slim_clusters(box, 1.0, 3600)
        db.get_slim(100)

    def pruner():
        db.prune_unheard(None, 0.5)
        real_time.sleep(0.05)

    ts = [threading.Thread(target=guard(f)) for f in
          (packets, packets, refresher, reader, reader, pruner)]
    for t in ts:
        t.start()
    real_time.sleep(3.0)
    stop.set()
    for t in ts:
        t.join()
    if errors:
        p.append(f"6: at the same time: {errors[:3]}")
    if not db.slim_renumbers:
        p.append("8: the threads never renumbered")
    if db.slim_errors:
        p.append(f"6: {db.slim_errors} refreshes failed: "
                 f"{db.slim_last_error}")
    refresh(db)
    bad = compare(db, real_time.time())
    # A row may turn offline between the refresh and the comparison.
    bad = [b for b in bad if "rows differ" not in b] + [
        b for b in bad if "rows differ" in b
        and compare(db, db._slim_cache_ts)]
    if bad:
        p.append(f"6: after the threads: {bad}")


def assigned_fields(fn: ast.AST, in_record: bool) -> set:
    out = set()
    for node in ast.walk(fn):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for t in targets:
            for e in ast.walk(t):
                if isinstance(e, ast.Attribute) and e.attr in SLIM_FIELDS \
                        and isinstance(e.ctx, ast.Store):
                    own = isinstance(e.value, ast.Name) and e.value.id == "self"
                    if not own or in_record:
                        out.add(e.attr)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "setattr" and node.args:
            a0 = node.args[0]
            own = isinstance(a0, ast.Name) and a0.id == "self"
            if not own or in_record:
                out.add("setattr")
    return out


# Where a map-row field may be assigned, and why the change cannot be missed
ALLOWED = {
    ("station_db.py", "StationRecord.__init__"): "a new record",
    ("station_db.py", "StationRecord.update_from_parsed"): "only from ingest",
    ("station_db.py", "StationRecord.update_from_db"):
        "only from ingest and load_repeater_db",
    ("station_db.py", "StationDB.ingest"): "queues",
    ("station_db.py", "StationDB.load_sqlite"): "full build after",
    ("web_gui.py", "AgentManager._analyze_one"): "queues",
}
QUEUES = {"StationDB.ingest", "StationDB.load_repeater_db",
          "StationDB.prune_unheard", "AgentManager._analyze_one"}


def static(p: list) -> None:
    files = [f for f in ROOT.glob("*.py")
             if f.name != "gui.py" and not f.name.startswith("test")]
    found = {}
    calls = []
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for cls in [None] + [n for n in tree.body
                             if isinstance(n, ast.ClassDef)]:
            body = tree.body if cls is None else cls.body
            for fn in body:
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                name = fn.name if cls is None else f"{cls.name}.{fn.name}"
                in_rec = cls is not None and cls.name == "StationRecord"
                fields = assigned_fields(fn, in_rec)
                if fields:
                    found[(f.name, name)] = fields
                src = ast.get_source_segment(f.read_text(encoding="utf-8"), fn) \
                    or ""
                for m in ("update_from_parsed(", "update_from_db("):
                    if "." + m in src:
                        calls.append((name, m))
    for key in ALLOWED:
        if key not in found:
            p.append(f"7: the scan no longer sees {key[0]} {key[1]} assign "
                     "a map field; update ALLOWED or the scan")
    for key, fields in sorted(found.items()):
        if key not in ALLOWED:
            p.append(f"7: {key[0]} {key[1]} assigns {sorted(fields)} "
                     "without queuing the station (slim_mark)")
    for name, m in calls:
        if name not in ("StationDB.ingest", "StationDB.load_repeater_db"):
            p.append(f"7: {name} calls {m} - its change is never queued")
    sources = {}
    for f in ("station_db.py", "web_gui.py"):
        tree = ast.parse((ROOT / f).read_text(encoding="utf-8"))
        text = (ROOT / f).read_text(encoding="utf-8")
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            for fn in cls.body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    sources[f"{cls.name}.{fn.name}"] = \
                        ast.get_source_segment(text, fn) or ""
    for name in QUEUES:
        if "slim_mark(" not in sources.get(name, ""):
            p.append(f"7: {name} changes map rows and does not queue them")
    if "_slim_order = None" not in sources.get("StationDB.load_sqlite", ""):
        p.append("7: load_sqlite does not ask for a full build")
    import web_gui
    reb = getattr(web_gui, "_slim_rebuild", None)
    if reb is None or "_slim_report(" not in inspect.getsource(reb):
        p.append("7: the safety net's findings never reach the journal")


if __name__ == "__main__":
    sys.exit(main())
