# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PB1 (5.6.0): building a plan does not hold ST.lock, so EDMC's window never
waits for it.

  - while a plan (or the carrier's next position) is worked out, another
    thread gets the lock and stores what it has;
  - the plan is the same as one built under the lock;
  - a probe ruled out or picked meanwhile does not come back; a sphere
    stopped meanwhile stays stopped; a jump meanwhile counts for the order;
  - one plan is built at a time;
  - the snapshot can only read; without one the plan is built all the same;
  - a system name is taken apart only once;
  - PB3: the search along a route counts the same boxels as its definition.

    python tests/plan_build.py      (from the plugin folder)
"""
import math
import os
import random
import sqlite3
import sys
import tempfile
import threading
import time

import plugin_pkg
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import existmodel, netgate, panel, planning, procgen, state, survey, uithread  # noqa: E402
from SHBOXSEARCH.boxelplan import Planner, corridor_targets  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

ST = state.ST
CENTER = (1551.0, -52.0, -1122.0)
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def names(plan):
    """What a plan asks for, in its order."""
    return [[(t.name, t.kind, t.p, t.dist) for t in plan[q]] for q in ("flight", "probe", "check")]


def fill(db):
    """Systems around the centre, named after the boxel they lie in; one in
    three of a boxel is left out (a gap)."""
    n = 0
    for mc in (1, 2, 3):
        for gidx in procgen.boxels_in_sphere(mc, CENTER, 30.0):
            pos = procgen.boxel_center(gidx, mc)
            per = 128 >> mc
            sector = procgen.computed_sector_name([g // per for g in gidx])
            if not sector:
                continue
            for n2 in (0, 2):
                name = procgen.make_name(sector, mc, [g % per for g in gidx], n2)
                db.upsert(name, *pos, id64=procgen.id64_of_slot(mc, gidx, n2), source="EDSM", commit=False)
                n += 1
    db.cx.commit()
    return n


def during_build(action, work=planning._rebuild_plan):
    """Run `work` on a worker and `action` while it counts the evidence.
    Returns (got the lock at once, the worker ended)."""
    inside, go = threading.Event(), threading.Event()
    real, first = existmodel.build, [True]
    real_plan = Planner.build

    def wait():
        if first[0]:
            first[0] = False
            inside.set()
            go.wait(60)

    def slow(*a, **kw):
        wait()
        return real(*a, **kw)

    def slow_plan(self, *a, **kw):
        wait()
        return real_plan(self, *a, **kw)

    existmodel.build, Planner.build = slow, slow_plan
    t = threading.Thread(target=work, daemon=True)
    try:
        t.start()
        started = inside.wait(60)               # False: the work never got to a plan
        got = started and ST.lock.acquire(timeout=10.0)
        if got:
            ST.lock.release()
            action()
        go.set()
        t.join(60)
    finally:
        go.set()
        existmodel.build, Planner.build = real, real_plan
    return got, not t.is_alive()


plugin_pkg.use_settings({state.CFG["src_edd"]: False, state.CFG["src_edsm"]: False, state.CFG["src_spansh"]: False})
netgate.MIN_INTERVAL = {"edsm": 0.0, "spansh": 0.0, "github": 0.0}
panel._set_status = lambda m: None
uithread._ui = lambda f, *a, **k: None
planning._update_route_targets = lambda: None
planning._maybe_extend = lambda: None

with tempfile.TemporaryDirectory() as d:
    db = ST.db = SystemDB(os.path.join(d, "t.sqlite"))
    ST.planner = Planner(db)
    ST.active, ST.center, ST.radius, ST.horizon, ST.start_system = True, CENTER, 30.0, 30.0, "Fake"
    ST.cur_pos = CENTER
    n = fill(db)
    planning._rebuild_plan()
    check(n > 20 and ST.flight and ST.probe, "a plan to work with (%d systems, %d targets, %d probes)"
          % (n, len(ST.flight), len(ST.probe)))

    # 1) the lock is free while the plan is built, and a write goes through
    got, ended = during_build(lambda: db.set_meta("pb1", "stored"))
    check(got, "another thread gets the lock while the plan is built")
    check(ended and db.get_meta("pb1") == "stored", "what it stored meanwhile is there")

    # 2) the same plan as under the lock
    with ST.lock:
        old = planning._plan_from(db)
    check(names(planning._plan_build()) == names(old), "the same plan as one built under the lock")

    # 3) a probe ruled out meanwhile does not come back
    gone = ST.probe[0]

    def rule_out():
        with ST.lock:
            db.mark_absent(gone.name)
        ST.probe = [q for q in ST.probe if q.name != gone.name]
    got, ended = during_build(rule_out)
    check(got and ended and ST.probe and gone.name not in {q.name for q in ST.probe},
          "a probe ruled out meanwhile does not come back")

    # 3a) nor one ruled out while it is built once more for that - this plan
    # counts, with what was marked meanwhile taken out (audit 26.12.2026)
    one, two = ST.probe[0], ST.probe[1]
    top = max((q for q in ST.probe if q.boxel_key not in (one.boxel_key, two.boxel_key)), key=lambda q: q.n2 or 0)
    todo, real_new = [one, two], planning._new_plan

    def marked_each_time():
        plan = real_new()
        with ST.lock:
            db.mark_absent(todo.pop(0).name)
            if not todo:
                db._touch_boxel(top.name, n2_end=top.n2)        # its boxel's list ends there
        return plan
    planning._new_plan = marked_each_time
    try:
        planning._rebuild_plan()
    finally:
        planning._new_plan = real_new
    left = {q.name for q in ST.probe}
    check(not todo and left and not left & {one.name, two.name, top.name},
          "nor one ruled out, or past a list's end, during the second build: %s"
          % sorted(left & {one.name, two.name, top.name}))

    # 3b) nor does a probe picked in the galaxy map meanwhile (it exists now)
    pick = ST.probe[0]

    def picked():
        with ST.lock:
            db.upsert(pick.name, id64=pick.id64, source="fsdtarget")
        survey._prune_known_probes()
    got, ended = during_build(picked)
    check(got and ended and ST.probe and pick.name not in {q.name for q in ST.probe},
          "a probe picked in the galaxy map meanwhile does not come back")

    # 3c) a jump meanwhile: the queues are in their order from the new place
    def jump():
        ST.cur_pos = (CENTER[0] + 25.0, CENTER[1], CENTER[2])
    got, ended = during_build(jump)
    now = [t.name for t in ST.flight]
    survey._resort_queues()
    first = ST.flight[0]
    check(got and ended and now == [t.name for t in ST.flight]
          and abs(first.dist_origin - math.dist(ST.cur_pos, (first.x, first.y, first.z))) < 0.01,
          "after a jump meanwhile the order is the one from the new place")
    ST.cur_pos = CENTER

    # 3c2) the next shell was read meanwhile: this plan counts until the next one is built
    was, ST.flight, ST.probe = ST.horizon, [], []

    def shell():
        ST.horizon = was - 1.0
    got, ended = during_build(shell)
    ST.horizon = was
    check(got and ended and ST.flight and ST.probe, "a horizon that moved meanwhile does not throw the plan away")

    # 3d) one build at a time; who asks while somebody waits needs none of his own
    # (the first build ends only when all six have asked - no clock in it)
    running, most, count, begun, asked = [0], [0], [0], threading.Event(), threading.Event()
    real_now = planning._rebuild_now

    def one_build():
        running[0] += 1
        most[0], count[0] = max(most[0], running[0]), count[0] + 1
        begun.set()
        asked.wait(60)
        running[0] -= 1
    planning._rebuild_now = one_build
    ts = [threading.Thread(target=planning._rebuild_plan) for _ in range(6)]
    ts[0].start()
    begun.wait(60)
    for t in ts[1:]:
        t.start()
    end = time.monotonic() + 60             # one of the five waits, four have nothing to do
    while sum(t.is_alive() for t in ts[1:]) > 1 and time.monotonic() < end:
        time.sleep(0.01)
    asked.set()
    for t in ts:
        t.join(60)
    planning._rebuild_now = real_now
    check(most[0] == 1 and count[0] == 2, "six requests in a row: one build at a time, two in all (%d, %d)"
          % (most[0], count[0]))

    # 3e) the statistics are not counted under the lock either
    free, real_stats = [], Planner.statistics

    def stats(self, plan):
        t = threading.Thread(target=lambda: free.append(ST.lock.acquire(timeout=10.0) and not ST.lock.release()))
        t.start()
        t.join(60)
        return real_stats(self, plan)
    Planner.statistics = stats
    planning._rebuild_plan()
    Planner.statistics = real_stats
    check(free == [True] and ST.stats, "the lock is free while the statistics are counted")

    # 4) stopped meanwhile: the plan is not used
    def stop():
        ST.active = False
        ST.flight, ST.probe = [], []
    got, ended = during_build(stop)
    check(got and ended and not ST.flight and not ST.probe, "a sphere stopped meanwhile stays empty")
    ST.active = True

    # 5) the carrier's next position: one plan per candidate, none under the lock
    survey.best_staging = lambda db, planner, *a, **kw: planner.build(CENTER, 30.0) and []
    got, ended = during_build(lambda: None, survey._plan_staging)
    check(got and ended, "the lock is free while the carrier's next position is worked out")

    # 6) a snapshot reads the state it was taken at, and only reads
    with ST.lock:
        snap = db.snapshot()
    db.set_meta("pb1", "later")
    try:
        snap.cx.execute("INSERT INTO meta(k,v) VALUES ('x','y')")
        wrote = True
    except sqlite3.OperationalError:
        wrote = False
    check(snap.get_meta("pb1") == "stored" and not wrote, "a snapshot keeps its moment and cannot write")
    snap.end_snapshot()
    check(db.get_meta("pb1") == "later", "the database itself goes on after a snapshot ended")

    # 7) no snapshot: built under the lock, as before
    def none():
        raise sqlite3.OperationalError("unable to open database file")
    usual = names(planning._plan_build())
    db.snapshot = none
    check(names(planning._plan_build()) == usual, "without a snapshot the plan is built all the same")
    del db.snapshot
    db.close()

# 8) one name is taken apart once
check(procgen.parse_name("Oochoxt GF-I b57-1") is procgen.parse_name("Oochoxt GF-I b57-1"),
      "a name taken apart is kept")

# 9) PB3: the boxels along a line, against the plain definition (distance to
# the nearest point of the line, 2 % at both ends left out)
rnd = random.Random(5)
boxels = [tuple(rnd.uniform(-90, 90) for _ in range(3)) + (rnd.uniform(0, 4),) for _ in range(400)]
goals = [{"name": "Goal %d" % i, "x": rnd.uniform(-80, 80), "y": rnd.uniform(-80, 80), "z": rnd.uniform(-80, 80)}
         for i in range(60)]
start, want = (3.0, -7.0, 11.0), {}
for g in goals:
    p = (g["x"], g["y"], g["z"])
    if math.dist(start, p) < 30.0:
        continue
    near = []
    for e in boxels:
        t = sum((e[k] - start[k]) * (p[k] - start[k]) for k in range(3)) / math.dist(start, p) ** 2
        if 0.02 < t < 0.98 and math.dist(e[:3], [start[k] + t * (p[k] - start[k]) for k in range(3)]) <= 16.0:
            near.append(1.0 + e[3])
    if near:
        want[g["name"]] = (len(near), round(sum(near), 6))
# one goal at a time: together only one per direction is offered
got = {r["name"]: (r["boxels"], round(r["score"], 6)) for g in goals for r in corridor_targets(start, [g], boxels, 32.0)}
check(len(want) > 30 and got == want, "the boxels along a route: %d goals as by the plain definition" % len(want))

print("\nplan build: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
