# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF4 (5.2.0, user 05.12.2026): the commander's own permit marks.

The galaxy map shows Col 132 Sector as permit-locked; EDDiscovery's real
permits do not list it. The commander marks a system or its whole sector in
the FIS (FIS/permit_marks.json); the plugin reads the file: the probe queue
puts marked probes last (a probe is a galaxy map search), and the overlay's
one-time hint points to WAYFINDER where the current system or the target is
marked. Undo, the text for a bug report (nothing sent).

    python tests/permit_marks.py      (from the plugin folder; no network)
"""
import builtins
import glob
import json
import os
import sys
import tempfile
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
from SHBOXSEARCH import boxelplan, permitmarks as pm, wayfindermode as wm  # noqa: E402
from SHBOXSEARCH.boxelplan import K_DSS, K_NEW, K_PROBE, Target  # noqa: E402

FAILS = 0
COL = "Col 132 Sector QS-I b10-3"


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


def marks(d):
    print("marks: a system, a sector, undo, the text")
    path = os.path.join(d, pm.FILE_NAME)
    check(pm.read(path) == [] and pm.marked(COL, path=path) is None, "no file: nothing marked")
    check(pm.sector_of(COL) == "Col 132 Sector" and pm.sector_of("Sol") is None, "the sector of a procgen name")
    pm.add(path, "system", COL, 1234, [1.0, 2.0, 3.0], now=86400.0)
    check(pm.marked(COL, path=path) == "system" and pm.marked("x", 1234, path=path) == "system",
          "the system: by name and by id64")
    check(pm.marked("Col 132 Sector QS-I b10-4", path=path) is None, "its neighbour: not marked")
    pm.add(path, "system", COL.upper(), 1234, now=86401.0)
    check(len(pm.read(path)) == 1, "the same system again: kept once")
    pm.add(path, "sector", "Col 132 Sector AB-C d1-5", now=2 * 86400.0)
    check(pm.marked("Col 132 Sector QS-I b10-4", path=path) == "sector", "the whole sector")
    check(pm.marked("Synuefe AB-C d13", path=path) is None, "another sector: not marked")
    for bad in (("planet", COL), ("system", ""), ("sector", "Sol")):
        try:
            pm.add(path, *bad)
            check(False, "refused: %s" % (bad,))
        except ValueError:
            check(True, "refused: %s" % (bad,))
    text = pm.export_text(pm.read(path))
    check("1970-01-02  Col 132 Sector QS-I b10-3  [1234]" in text and "sector Col 132 Sector" in text,
          "the text for a bug report: date, name, system address")
    check(pm.remove(path, "Col 132 Sector QS-I b10-4") == 1 and pm.marked(COL, path=path) == "system",
          "undo at a sector system: the sector mark goes, the system's stays")
    check(pm.remove(path, COL, 1234) == 1 and pm.read(path) == [], "undo the system")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{broken")
    check(pm.read(path) == [] and pm.marked(COL, path=path) is None, "a broken file: nothing marked")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"marks": [{"scope": "system", "name": COL}, {"scope": "x", "name": "y"}, "z"]}, fh)
    os.utime(path, (1, 1))
    check(len(pm.read(path)) == 1, "bad entries left out")


def probes(d):
    print("probes: a marked one goes last (a galaxy map search finds nothing there)")
    path = os.path.join(d, "p_" + pm.FILE_NAME)
    pm.add(path, "sector", COL)
    near = Target(COL, K_PROBE, 0.0, mc=1, boxel_key="col-b", n2=3, id64=1)
    near.dist_origin = 5.0
    far = Target("Synuefe AB-C d13", K_PROBE, 0.0, mc=3, boxel_key="syn-d", n2=13, id64=2)
    far.dist_origin = 80.0
    q = [near, far]
    boxelplan.order_probes(q)
    check(q[0] is near, "without marks: the near one first")
    boxelplan.order_probes(q, marked=lambda n, i=None: pm.marked(n, i, path=path))
    check(q[0] is far and q[1] is near, "marked: last, however near")
    src = open(os.path.join(HERE, "boxelplan.py"), encoding="utf-8").read()
    sv = open(os.path.join(HERE, "survey.py"), encoding="utf-8").read()
    check("order_probes(probe, mc_factor, permitmarks.index().match)" in src
          and "order_probes(ST.probe, marked=permitmarks.index().match)" in sv, "both orderings use the marks")
    # audit addendum 05.12.: the main thread stats the file once per ordering, not once per probe
    many = [Target("Col 132 Sector QS-I b10-%d" % i, K_PROBE, 0.0, mc=1, boxel_key="col-b", n2=i, id64=i)
            for i in range(200)]
    for t in many:
        t.dist_origin = 5.0
    with mock.patch.object(pm.os, "stat", wraps=pm.os.stat) as st:
        boxelplan.order_probes(many, marked=pm.index(path).match)
    check(st.call_count == 1, "200 probes: one stat (%d)" % st.call_count)


def flight(d):
    print("WF4b (5.6.0): no jump planned to an own permit mark")
    path = os.path.join(d, "f_" + pm.FILE_NAME)
    pm.add(path, "system", "Synuefe AB-C d13", 77)
    pm.add(path, "sector", COL)
    here = Target("Col 132 Sector QS-I b10-1", K_DSS, 0.0, id64=5)      # you are in a marked sector: its DSS stays
    here.dist_origin = 0.0
    col = Target("Col 132 Sector QS-I b10-2", K_NEW, 0.0, id64=6)
    col.dist_origin = 8.0
    syn = Target("Synuefe AB-C d13", K_NEW, 0.0, id64=77)
    syn.dist_origin = 12.0
    ok = Target("Synuefe XY-Z d1", K_NEW, 0.0, id64=78)
    ok.dist_origin = 15.0
    kept, held = boxelplan.without_marked([here, col, syn, ok], pm.index(path).match)
    check(kept == [here, ok], "kept: the system you are in and the unmarked one")
    check(held == [col, syn], "held back: the marked sector's and the marked system")
    kept, held = boxelplan.without_marked([col, ok], None)
    check(kept == [col, ok] and held == [], "without marks: nothing held back")
    # the planner's queues and the resort after every jump both apply it
    src = open(os.path.join(HERE, "boxelplan.py"), encoding="utf-8").read()
    sv = open(os.path.join(HERE, "survey.py"), encoding="utf-8").read()
    check("without_marked([t for t in targets if t.kind in FLIGHT_KINDS], permitmarks.index().match)" in src
          and "boxelplan.without_marked(ST.flight, permitmarks.index().match)" in sv, "plan and resort use the marks")


def hint(d):
    print("the hint where the system or the target is marked")
    path = os.path.join(d, "h_" + pm.FILE_NAME)
    pm.add(path, "system", COL, 1234)
    check(pm.here_or_target(COL, path=path), "here")
    check(not pm.here_or_target("Sol", 10, path=path), "elsewhere, no target: no")
    pm.note_target({"Name": COL, "SystemAddress": 1234})
    check(pm.here_or_target("Sol", 10, path=path), "the target is marked")
    pm.note_target({"Name": "Sol", "SystemAddress": 10})
    wm.MODE.__init__()
    line = wm.state_lines(True, 20.0, now=100.0, marked=True)
    check(line and line[0][0] == "permit mark here - WAYFINDER (experimental): FIS > GALAXY", line)
    check(wm.state_lines(True, 20.0, now=100.0 + wm.HINT_S + 1, marked=True) == [], "once, then gone")
    j = open(os.path.join(HERE, "journal.py"), encoding="utf-8").read()
    check("permitmarks.note_target(entry)" in j and "permitmarks.here_or_target(ST.cur_system, ST.cur_id64)" in j,
          "journal: the target and the state line")


_REAL_OPEN = builtins.open


def _locked(path):
    """open() of `path` fails like a file held by a virus scanner; other files work."""
    def fake(file, *a, **kw):
        if os.path.abspath(str(file)) == os.path.abspath(path):
            raise PermissionError(13, "locked")
        return _REAL_OPEN(file, *a, **kw)
    return mock.patch("builtins.open", side_effect=fake)


def _bytes(path):
    with _REAL_OPEN(path, "rb") as fh:
        return fh.read()


def kept_safe(d):
    print("audit 5.6 S-1: a busy or broken file is never saved over")
    path = os.path.join(d, "s1", pm.FILE_NAME)
    os.makedirs(os.path.dirname(path))
    pm.add(path, "system", COL, 1234, now=86400.0)
    pm.add(path, "sector", "Col 132 Sector AB-C d1-5", now=86401.0)
    before = _bytes(path)
    for what, call in (("add", lambda: pm.add(path, "system", "Col 132 Sector QS-I b10-9", now=86402.0)),
                       ("remove", lambda: pm.remove(path, COL, 1234))):
        raised = None
        with _locked(path):
            try:
                call()
            except OSError as e:
                raised = e
        check(_bytes(path) == before, "%s while the file cannot be read: the file byte for byte as it was" % what)
        check(type(raised).__name__ == "FileBusy" and isinstance(raised, OSError),
              "%s refused with FileBusy, an OSError (the FIS: nothing written) - %r" % (what, raised))
    check(len(pm.read(path)) == 2, "both marks still there")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"marks": [{"scope": "system", "name": "Mine"')     # cut off
    pm.add(path, "system", COL, 1234, now=86403.0)
    bad = glob.glob(path + ".bad-*")
    check(len(bad) == 1 and _bytes(bad[0]).startswith(b'{"marks": [{"scope": "system", "name": "Mine"'),
          "a broken file is set aside as .bad-<UTC> with its old content")
    check([m["name"] for m in pm.read(path)] == [COL], "then the new mark is written")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([1, 2], fh)                                        # wrong layout
    pm.remove(path, COL, 1234)
    check(len(glob.glob(path + ".bad-*")) == 2, "a wrong layout too, the earlier .bad file kept")
    nowhere = os.path.join(d, "s1", "missing", pm.FILE_NAME)
    try:
        pm.add(nowhere, "system", COL, 1234)
        check(False, "no folder: the write fails")
    except OSError as e:
        check(not isinstance(e, pm.FileBusy), "a missing file is no busy file (only the write fails here)")


def apart():
    print("own marks and real permits stay apart; nothing goes out")
    m = open(os.path.join(HERE, "permitmarks.py"), encoding="utf-8").read()
    check("requests" not in m and "netgate" not in m and "FROM PermitSystems" not in m, "no network, not EDD's table")
    s = open(os.path.join(HERE, "FIS", "fis", "server.py"), encoding="utf-8").read()
    check("a real permit (EDDiscovery) - not an own mark" in s, "the FIS refuses to mark a real permit")


def main():
    with tempfile.TemporaryDirectory() as d:
        marks(d)
        probes(d)
        flight(d)
        hint(d)
        kept_safe(d)
        apart()
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
