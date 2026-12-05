# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
LN2 (5.2.0): the sphere search ordered by the learnt chances (existmodel).

  * probes by distance per expected find, boxel by boxel - a likely boxel
    farther away beats an unlikely one nearby; without chances the order
    of before (distance / neighbourhood / mass code factor);
  * after every jump the same order from the new place (before: distance
    alone);
  * a finished NAV panel sweep is stored; the planner asks no slot of a
    boxel it showed whole (replay of the sweep of 05.12.2026), and plans
    again; a sweep expires like "not there" (F2).

    python tests/probe_order.py      (from the plugin folder; no network)
"""
import json
import math
import os
import sys
import tempfile
import time
from unittest import mock

HERE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE_DIR)
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import boxelplan, existmodel as em, panel, panelsweep as ps, planning, procgen  # noqa: E402
from SHBOXSEARCH import survey, uithread  # noqa: E402
from SHBOXSEARCH.boxelplan import K_EMPTY, K_GAP, K_PROBE, Planner, Target  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

FAILS = 0
FIXTURE = os.path.join(HERE_DIR, "tests", "panel_sweep_2026-12-05.json")
HERE = (1499.53125, -23.3125, -1000.25)          # Col 132 Sector VT-X c2-1, the sweep of 05.12.


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    FAILS += 0 if ok else 1


def tgt(name, kind, dist, mc, key, n2, p=None, score=0.0):
    t = Target(name, kind, dist, mc=mc, boxel_key=key, n2=n2, pos=(dist, 0.0, 0.0))
    t.dist_origin, t.p, t.score = dist, p, score
    return t


def old_cost_order(probe, mcf):
    """The order before LN2 (boxelplan._queues of 5.1/5.2.0 up to LN1)."""
    rank = {}
    for t in probe:
        k = t.boxel_key or t.name
        rank[k] = min(rank.get(k, t.dist_origin), t.dist_origin)
    return sorted(probe, key=lambda t: (rank[t.boxel_key or t.name] / (1.0 + t.score) / mcf.get(t.mc, 1.0),
                                        t.boxel_key or "", t.n2 if t.n2 is not None else 0))


def part_order():
    print("probes by distance per expected find")
    near = tgt("Near AA-A a1-1", K_PROBE, 5.0, 0, "Near AA-A a1", 1, p=0.001)
    far1 = tgt("Far AA-A b1-3", K_PROBE, 30.0, 1, "Far AA-A b1", 3, p=0.10)
    far2 = tgt("Far AA-A b1-4", K_PROBE, 30.0, 1, "Far AA-A b1", 4, p=0.01)
    gap = tgt("Gap AA-A c1-0", K_GAP, 60.0, 2, "Gap AA-A c1", 0, p=0.8)
    q = [near, far2, far1, gap]
    boxelplan.order_probes(q)
    check([t.name for t in q] == [gap.name, far1.name, far2.name, near.name],
          "a likely gap at 60 ly, then the 30 ly boxel, the unlikely one at 5 ly last: %s" % [t.name for t in q])
    f = boxelplan.boxel_finds(q)
    check(abs(f["Far AA-A b1"] - (1 - 0.9 * 0.99)) < 1e-12, "one look shows the whole boxel: 1 - (1-p1)(1-p2)")
    check(q.index(far1) + 1 == q.index(far2), "a boxel's candidates stay together, by number")
    # without chances: exactly the order of before
    olds = [tgt("O%d AA-A a1-%d" % (i, i), K_PROBE, 3.0 * i + 1, i % 3, "O%d AA-A a1" % (i % 4), i, score=i % 5 * 0.7)
            for i in range(12)]
    mcf = {0: 0.3, 1: 2.0}
    want = [t.name for t in old_cost_order(list(olds), mcf)]
    boxelplan.order_probes(olds, mcf)
    check([t.name for t in olds] == want, "no learnt chance: the order of before, unchanged")


def part_resort():
    print("after a jump: the learnt order from the new place")
    ST.cur_pos = (0.0, 0.0, 0.0)
    a = tgt("A AA-A a1-1", K_PROBE, 0.0, 0, "A AA-A a1", 1, p=0.001)
    b = tgt("B AA-A b1-1", K_PROBE, 0.0, 1, "B AA-A b1", 1, p=0.2)
    a.x, a.y, a.z = 4.0, 0.0, 0.0
    b.x, b.y, b.z = 12.0, 0.0, 0.0
    ST.probe, ST.flight = [a, b], []
    survey._resort_queues()
    check([t.name for t in ST.probe] == [b.name, a.name] and abs(a.dist_origin - 4.0) < 1e-9,
          "12 ly at 20 % before 4 ly at 0.1 % (before LN2: distance alone)")
    ST.probe, ST.cur_pos = [], None


def part_sweeps(d):
    print("a finished panel sweep: the planner asks nothing it showed")
    db = SystemDB(os.path.join(d, "s.sqlite"))
    model = em.build(lambda q, a: db.cx.execute(q, a).fetchall())
    before = Planner(db).build(HERE, 30.0, masscodes=(0, 1), origin=HERE, exist=model)
    inside = [t for t in before["targets"] if t.kind in (K_EMPTY, K_GAP, K_PROBE)
              and boxelplan.swept(procgen.boxel_center(procgen.boxel_index_of_coords(t.x, t.y, t.z, t.mc), t.mc), t.mc,
                                  [{"x": HERE[0], "y": HERE[1], "z": HERE[2], "radius": 20.0, "margin": 2.0}])]
    check(before["boxel_swept"] == 0 and inside, "before: %d candidates in boxels a sweep at VT-X c2-1 shows whole"
          % len(inside))
    db.add_panel_sweep(HERE, 20.0, 2.0, "Col 132 Sector VT-X c2-1")
    after = Planner(db).build(HERE, 30.0, masscodes=(0, 1), origin=HERE, exist=model)
    names = {t.name for t in after["targets"]}
    check(after["boxel_swept"] > 0 and not any(t.name in names for t in inside),
          "after: %d boxels swept, none of their candidates asked" % after["boxel_swept"])
    check(len(after["probe"]) == len(before["probe"]) - len(inside), "every other candidate stays (%d -> %d)"
          % (len(before["probe"]), len(after["probe"])))
    check("swept by NAV panel" in Planner.summary(after), "the plan says so")
    db.set_meta("game_version", "4.3")
    db.cx.execute("UPDATE panel_sweeps SET game_version='4.2'")
    db.cx.commit()
    check(db.panel_sweeps() == [], "after a game patch the sweep counts no more (F2)")
    db.cx.execute("UPDATE panel_sweeps SET game_version='4.3', ts=?", (time.time() - 91 * 86400,))
    check(db.panel_sweeps() == [], "nor after 90 days")
    db.cx.close()


def part_replay(d):
    print("replay: the sweep of 05.12.2026 is stored and the plan is made again")
    with open(FIXTURE, encoding="utf-8") as fh:
        events = json.load(fh)["events"]
    ST.db = SystemDB(os.path.join(d, "r.sqlite"))
    ST.active = True
    panel._set_status = lambda s: None
    panel._refresh = lambda: None
    panel._frame = None
    uithread.config.shutting_down = False
    jump = next(e for e in events if e["event"] == "FSDJump")
    ps.on_arrival(jump)
    ST.cur_system = jump["StarSystem"]
    with ps.SWEEP.lock:                       # the picks as note_target keeps them (no worker here)
        for e in events:
            if e["event"] == "FSDTarget":
                ps.SWEEP.marked[e["Name"]] = {"id64": int(e["SystemAddress"])}
    ST.probe = []
    runs = []
    with mock.patch.object(uithread, "_run_async", lambda fn, *a, **kw: runs.append(fn)):
        ps._close("FIS")
        uithread._ui_drain()
    sw = ST.db.panel_sweeps()
    check(len(sw) == 1 and math.dist((sw[0]["x"], sw[0]["y"], sw[0]["z"]), HERE) < 1e-6
          and sw[0]["radius"] == ps.panel_ly() and sw[0]["margin"] == ps.MARGIN_LY
          and sw[0]["system"] == "Col 132 Sector VT-X c2-1", "the sweep is kept with its place and range")
    check(runs == [planning._rebuild_plan], "and the plan is made again")
    plan = Planner(ST.db).build(HERE, 30.0, masscodes=(0,), origin=HERE)
    check(plan["boxel_swept"] > 0, "the next plan skips %d a boxels the panel showed" % plan["boxel_swept"])
    ST.cur_system = None
    ST.db.cx.close()
    ST.db = None
    ST.active = False


def main():
    part_order()
    part_resort()
    with tempfile.TemporaryDirectory() as d:
        part_sweeps(d)
        part_replay(d)
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
