#!/usr/bin/env python3
"""Fail if a map box reads every station row, or answers differently than
reading every row would.

2026-12-03 (F-2026-12-03-05): after the prune the registry held ~227k
stations, and /api/stations?bbox= and /api/clusters still walked all of
them on every request: 1-2.4 s on the server whenever a rebuild ran beside
them, about one Turkey-view request in twenty.

What must hold (no network):

  1. get_slim(limit, bbox) and slim_clusters(bbox, cell, max_age) give the
     same answer as the old walk of every row on random registries and
     boxes: the same rows, newest first, the same count, the same badges.
     Stations heard in the same second may come in another order (since
     v3.3.34, F-2026-12-03-06), so the order is compared by last_seen.
     The boxes: edges at whole degrees, the poles and the
     antimeridian, a box with west > east, a box the size of the world,
     NaN and infinite bounds, stations without a position
  2. a box holding a small share of the stations does not iterate the rows
     at all: it reaches them through the grid index built with them. (A
     box over most of the world, or a box with a time cut over 20% of the
     stations, walks the rows as before: there the walk is cheaper,
     StationDB._GRID_CUT_SHARE. Item 1 checks both ways give the same
     answer.)

Usage:  python tools/check_slim_index.py
Exit code 1 on failure.
"""
from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from station_db import StationDB, StationRecord  # noqa: E402


def old_get_slim(rows, limit, bbox):
    """get_slim() up to v3.3.31."""
    if bbox is not None:
        s, w, n, e = bbox
        rows = [r for r in rows
                if r.get("lat") is not None and r.get("lon") is not None
                and s <= r["lat"] <= n and w <= r["lon"] <= e]
    total = len(rows)
    if limit > 0:
        rows = rows[:limit]
    return rows, total


def old_clusters(rows, bbox, cell_deg, cut):
    """slim_clusters() up to v3.3.31, with the cut given."""
    s, w, n, e = bbox
    cell = max(float(cell_deg), 1e-4)
    buckets: dict = {}
    total = 0
    for r in rows:
        if (r.get("last_seen") or 0) < cut:
            break
        lat, lon = r.get("lat"), r.get("lon")
        if (lat is None or lon is None
                or not (s <= lat <= n and w <= lon <= e)):
            continue
        total += 1
        k = (math.floor(lat / cell), math.floor(lon / cell))
        b = buckets.get(k)
        if b is None:
            buckets[k] = [1, lat, lon, r]
        else:
            b[0] += 1
            b[1] += lat
            b[2] += lon
    out = []
    for cnt, slat, slon, first in buckets.values():
        if cnt == 1:
            out.append(dict(first, n=1))
        else:
            out.append({"n": cnt, "lat": round(slat / cnt, 5),
                        "lon": round(slon / cnt, 5)})
    return out, total


def registry(rng: random.Random, n: int, now: float) -> StationDB:
    db = StationDB()
    edges_lat = [-90.0, 90.0, 0.0, 39.0, 41.0, -0.0]
    edges_lon = [-180.0, 180.0, 0.0, 26.0, 45.0, 179.999]
    for i in range(n):
        r = StationRecord("S%d" % i)
        r.packet_count = 1
        r.last_seen = now - rng.uniform(0, 3 * 86400)
        r.first_seen = r.last_seen - 10
        roll = rng.random()
        if roll < 0.08:
            pass                                  # no position
        elif roll < 0.2:
            r.lat, r.lon = rng.choice(edges_lat), rng.choice(edges_lon)
        elif roll < 0.6:                          # dense: Turkey
            r.lat, r.lon = rng.uniform(36, 42), rng.uniform(26, 45)
        else:
            r.lat, r.lon = rng.uniform(-90, 90), rng.uniform(-180, 180)
        db._stations[r.callsign] = r
    return db


def boxes(rng: random.Random):
    yield (36, 26, 42, 45)
    yield (39, 26, 41, 45)                        # whole-degree edges
    yield (-90, -180, 90, 180)                    # the world
    yield (-1000, -1000, 1000, 1000)
    yield (30, 170, 50, -170)                     # west > east
    yield (float("nan"), 0, 10, 10)
    yield (float("-inf"), float("-inf"), float("inf"), float("inf"))
    yield (89.5, 179.5, 90, 180)                  # the corner
    yield (0, 0, 0, 0)
    for _ in range(300):
        s, n = sorted(rng.uniform(-95, 95) for _ in range(2))
        w, e = sorted(rng.uniform(-185, 185) for _ in range(2))
        if rng.random() < 0.3:
            s, n, w, e = (round(v) for v in (s, n, w, e))
        yield (s, w, n, e)


def same_slim(got, want) -> bool:
    (g, gt), (w, wt) = got, want
    if gt != wt or len(g) != len(w):
        return False
    if [r["last_seen"] for r in g] != [r["last_seen"] for r in w]:
        return False
    if len(w) == wt:                    # all of them: the same rows
        key = lambda r: r["callsign"]   # noqa: E731
        return sorted(g, key=key) == sorted(w, key=key)
    # Capped: rows of the walk's answer, up to ties at the cap
    full = {r["callsign"]: r for r in old_get_slim(ROWS, 0, BOX)[0]}
    return all(full.get(r["callsign"]) == r for r in g)


def same_clusters(got, want) -> bool:
    (g, gt), (w, wt) = got, want
    if gt != wt or len(g) != len(w):
        return False

    def canon(bs):
        return sorted(json.dumps(b, sort_keys=True) if b["n"] == 1
                      else "%d %.4f %.4f" % (b["n"], b["lat"], b["lon"])
                      for b in bs)
    return canon(g) == canon(w)


ROWS: list = []
BOX: tuple = ()


class NoWalk(list):
    def __iter__(self):
        raise RuntimeError("walked every row")


def main() -> int:
    p = []
    rng = random.Random(20261203)
    now = time.time()
    db = registry(rng, 6000, now)
    db._slim_cache = None
    rows = db._slim_all()

    # 1 ---------------------------------------------------------------
    bad = 0
    global ROWS, BOX
    ROWS = rows
    for bbox in boxes(rng):
        BOX = bbox
        for limit in (0, 50):
            got = db.get_slim(limit, bbox)
            want = old_get_slim(rows, limit, bbox)
            if not same_slim(got, want):
                bad += 1
                if bad <= 3:
                    p.append(f"1: get_slim({limit}, {bbox}) differs: "
                             f"{got[1]} rows, the walk gives {want[1]}")
        for cell, age in ((1.0, 86400), (0.25, 3600), (5.0, 3 * 86400)):
            cut = now - age
            got = db.slim_clusters(bbox, cell, age)
            want = old_clusters(rows, bbox, cell, time.time() - age)
            if not same_clusters(got, want) and not same_clusters(
                    got, old_clusters(rows, bbox, cell, cut)):
                bad += 1
                if bad <= 3:
                    p.append(f"1: slim_clusters({bbox}, {cell}, {age}) "
                             f"differs: {got[1]} counted, the walk "
                             f"gives {want[1]}")
    if bad > 3:
        p.append(f"1: ... {bad} differences in all")

    # 2 ---------------------------------------------------------------
    guarded = NoWalk(rows)
    db._slim_cache = guarded
    grid = getattr(db, "_slim_state", None)
    if isinstance(grid, tuple) and len(grid) == 2:
        db._slim_state = (guarded, grid[1])
    try:
        got, total = db.get_slim(3000, (36, 26, 42, 45))
        if total == 0:
            p.append("2: the Turkey box found nothing")
    except RuntimeError:
        p.append("2: a Turkey-sized box walks every row; it should go "
                 "through a grid index")
    try:
        got, total = db.slim_clusters((39, 32, 41, 34), 0.25, 86400)
        if total == 0:
            p.append("2: the clusters of a four-cell box found nothing")
    except RuntimeError:
        p.append("2: the clusters of a four-cell box walk every row; they "
                 "should go through a grid index")

    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print("OK: map boxes go through the grid index and answer as the full "
          "walk does")
    return 0


if __name__ == "__main__":
    sys.exit(main())
