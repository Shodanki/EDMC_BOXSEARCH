# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF2 (5.2.0): the NAV panel as an existence oracle. A selected system exists
(stored at EDD's position or its boxel centre, source "panel"); a finished
sweep rules out the unselected candidates whose whole boxel lies inside the
panel range minus the margin - reason "panel", expiring like "not there";
the panel's real range is learnt in the WAYFINDER region; the FIS's
"panel checked" counts once, for this system, while fresh.

Geometry: the 05.12. flight (tests/wayfinder.py); names: procgen, demo.

    python tests/panel_sweep.py      (from the plugin folder; no network)
"""
import json
import math
import os
import sys
import tempfile
import time
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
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
from SHBOXSEARCH import panel, panelsweep as ps, procgen, uithread, wayfinderlive  # noqa: E402
from SHBOXSEARCH.boxelplan import K_PROBE, Target  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import Q_CONFIRMED, SystemDB  # noqa: E402

START = (1458.69, 9.59, -991.25)          # the 05.12. flight
FAILS = 0


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


def slot(mc, point, n2):
    """(name, id64) of slot n2 in the boxel of mass code mc around point."""
    g = procgen.boxel_index_of_coords(point[0], point[1], point[2], mc)
    per = 128 >> mc
    name = procgen.make_name(procgen.computed_sector_name(tuple(v // per for v in g)), mc,
                             tuple(v % per for v in g), n2)
    return name, procgen.id64_of_slot(mc, g, n2)


def target(mc, point, n2):
    name, id64 = slot(mc, point, n2)
    c = procgen.decode_id64(id64)["center"]
    t = Target(name, K_PROBE, 0.0, mc=mc, boxel_key=procgen.parse_name(name).boxel_key, n2=n2, pos=c, id64=id64)
    return t


class FakeEDD:
    def __init__(self, rows):
        self.rows = rows

    def lookup_id64(self, ids):
        return [r for r in self.rows if r["id64"] in ids]


def drain():
    uithread._ui_drain()


def main():
    status = []
    panel._set_status = status.append
    panel._refresh = lambda: None
    panel._frame = None                      # _ui queues; drain() runs it here
    uithread.config.shutting_down = False
    with tempfile.TemporaryDirectory() as d:
        ST.db = SystemDB(os.path.join(d, "t.sqlite"))
        ST.active = False
        ps.on_arrival({"StarPos": list(START), "SystemAddress": 4242})
        check(ps.SWEEP.here == START and ps.SWEEP.marked == {}, "arrival: a new sweep here")

        print("a) a selection proves the system exists")
        name, id64 = slot(0, START, 3)
        with mock.patch.object(wayfinderlive.eddcheck, "_edd", return_value=None):
            ps.note_target({"Name": name, "SystemAddress": id64, "StarClass": "M"})
            ps._confirm(name, id64, "M", False)
        row = ST.db.system(name)
        c = procgen.decode_id64(id64)["center"]
        check(row is not None and row["quality"] == Q_CONFIRMED and "panel" in (row["sources"] or "")
              and math.dist((row["x"], row["y"], row["z"]), c) < 1e-6,
              "unknown to EDD: stored at its boxel centre, source panel, existence confirmed")
        check(ST.db.boxel_known_max(procgen.parse_name(name).boxel_key) == 3, "the boxel's known maximum goes up")

        print("the panel's range is learnt in the region, from exact positions only")
        near = (START[0] + 19.4, START[1], START[2])
        n2_name, n2_id = slot(0, near, 1)
        edd = FakeEDD([{"id64": n2_id, "x": near[0], "y": near[1], "z": near[2]}])
        with mock.patch.object(wayfinderlive.eddcheck, "_edd", return_value=edd):
            ps.note_target({"Name": n2_name, "SystemAddress": n2_id, "StarClass": "K"})
            ps._confirm(n2_name, n2_id, "K", True)
        check(ST.db.get_meta(ps.META_RANGE) == "19.40", "farthest exact selection: 19.40 ly")
        row = ST.db.system(n2_name)
        check(row is not None and abs(row["x"] - near[0]) < 1e-6, "known to EDD: stored at EDD's position")
        far = (START[0] + 60.0, START[1], START[2])
        f_name, f_id = slot(0, far, 0)
        with mock.patch.object(wayfinderlive.eddcheck, "_edd",
                               return_value=FakeEDD([{"id64": f_id, "x": far[0], "y": far[1], "z": far[2]}])):
            ps._confirm(f_name, f_id, "G", True)
        check(ST.db.get_meta(ps.META_RANGE) == "19.40", "a 60 ly selection is no panel distance - not learnt")

        print("b) the sweep: whole boxels inside the range minus the margin")
        inside = target(0, START, 7)                       # the 10 ly boxel around us
        picked = target(0, START, 3)                       # selected above
        big = target(1, START, 2)                          # a 20 ly boxel: never wholly inside 18 ly
        out = target(0, (START[0], START[1], START[2] + 15.0), 0)
        check(ps.fully_inside(inside, START, 20.0) and not ps.fully_inside(big, START, 20.0)
              and not ps.fully_inside(out, START, 20.0), "inside: the 10 ly boxel here; not a 20 ly one, not 15 ly off")
        check(not ps.fully_inside(inside, START, 20.0, margin=12.0), "the margin is the guard")
        ST.probe = [inside, picked, big, out]
        check(ps.progress_text().startswith("PANEL SWEEP: 2 selected · 1 candidate inside 20 ly"),
              "progress: %s" % ps.progress_text())
        ps._close("plugin")
        drain()
        r = ST.db.cx.execute("SELECT reason FROM absent WHERE name=?", (inside.name,)).fetchone()
        check(r is not None and r["reason"] == "panel", "not selected, boxel inside: absent, reason panel")
        check(ST.db.cx.execute("SELECT COUNT(*) FROM absent").fetchone()[0] == 1,
              "the selected one, the 20 ly boxel and the far one stay")
        check([t.name for t in ST.probe] == [picked.name, big.name, out.name], "the ruled-out candidate leaves")
        last = json.loads(ST.db.get_meta(ps.META_LAST))
        check((last["selected"], last["ruled_out"], last["from"]) == (2, 1, "plugin"), "the result is kept: %r" % last)
        check(any(s.startswith("panel checked: 2 selected, 1 candidate ruled out") for s in status), status[-1:])
        check(inside.name in ST.db.absent_set(), "absent like the galaxy map's 'not there'")
        ST.db.set_meta("game_version", "4.3")
        ST.db.cx.execute("UPDATE absent SET game_version='4.2'")
        ST.db.cx.commit()
        check(ST.db.expire_absent() == 1 and inside.name not in ST.db.absent_set(), "and expires after a patch (F2)")

        print("the FIS's 'panel checked'")
        fis = os.path.join(d, ps.FILE_NAME)
        closed = []
        with mock.patch.object(ps, "close", lambda source="plugin": closed.append(source)):
            with open(fis, "w", encoding="utf-8") as fh:
                json.dump({"ts": time.time(), "id64": 9999}, fh)
            with mock.patch.object(ps.logger, "info") as said:
                check(not ps.check_fis_file(fis) and not closed, "for another system: nothing")
            check(said.call_count == 1 and "not used" in said.call_args[0][0]
                  and "another system (9999" in said.call_args[0][1],
                  "review 20.12.2026: and the log says why the mark was left: %r" % (said.call_args,))
            time.sleep(0.05)
            with open(fis, "w", encoding="utf-8") as fh:
                json.dump({"ts": time.time() + 1, "id64": 4242}, fh)
            check(ps.check_fis_file(fis) and closed == ["FIS"], "for this system: the sweep closes")
            check(not ps.check_fis_file(fis) and closed == ["FIS"], "once")
            time.sleep(0.05)
            with open(fis, "w", encoding="utf-8") as fh:
                json.dump({"ts": time.time() - 2 * ps.FIS_FRESH_S, "id64": 4242}, fh)
            check(not ps.check_fis_file(fis), "an old click: nothing")

        print("N4 (5.6.0): does a sweep pay here, and where next")
        here = (1000.0, -30.0, 2000.0)
        near = target(0, here, 7)                          # an a-boxel around here: inside the range
        far_pt = (here[0] + 60.0, here[1], here[2])
        far = target(0, far_pt, 3)
        big = target(2, here, 1)                           # a c-boxel (40 ly) never lies inside 18 ly
        r = 20.0
        check(ps.sweep_due(here, [near, far, big], [], r) == 1, "one own a-candidate inside: due 1")
        sw = [{"x": here[0] + 5.0, "y": here[1], "z": here[2]}]
        check(ps.swept_near(here, sw, r) and ps.sweep_due(here, [near], sw, r) == 0,
              "a valid sweep 5 ly away: not due")
        far_sw = {"x": here[0] + 12.0, "y": here[1], "z": here[2], "system": "FAR"}
        check(ps.covered_by(here, [far_sw, dict(sw[0], system="NEAR")], r) == {"system": "NEAR", "ly": 5.0},
              "covered: the nearest sweep in range is named")
        check(ps.covered_by(here, [dict(far_sw, x=here[0] + 25.0)], r) is None and ps.covered_by(None, sw, r) is None,
              "a sweep out of range or no position: not covered")
        check(ps.sweep_due(None, [near], [], r) == 0 and ps.sweep_due(here, [], [], r) == 0,
              "no position or no candidates: not due")
        hop = Target("HOP", K_PROBE, 0.0, pos=far_pt)
        none = Target("NOPOS", K_PROBE, 0.0)
        nx = ps.next_point(here, [none, hop], [near, far], [], r)
        check(nx is not None and nx["name"] == "HOP" and nx["candidates"] == 1 and abs(nx["ly"] - 60.0) < 0.1,
              "next point: the flight target with a candidate inside (%r)" % (nx,))
        sw2 = [{"x": far_pt[0], "y": far_pt[1], "z": far_pt[2] + 3.0}]
        check(ps.next_point(here, [hop], [near, far], sw2, r) is None, "swept there already: no next point")
        check(ps.next_point(here, [hop], [near], [], r) is None, "no candidate there: no next point")

        print("hooks")
        src = {n: open(os.path.join(HERE, n), encoding="utf-8").read() for n in ("journal.py", "probewin.py")}
        check("panelsweep.on_arrival(entry)" in src["journal.py"] and "panelsweep.note_target(entry)" in src["journal.py"]
              and "panelsweep.check_fis_file()" in src["journal.py"], "journal: arrival, FSDTarget, Status.json")
        check("panelsweep.close" not in src["probewin.py"], "WF3: no 'panel checked' in the probe window - FIS only")
        ST.db.cx.close()
        ST.db = None
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
