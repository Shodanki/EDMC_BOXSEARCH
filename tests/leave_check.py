# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC A2 - don't leave it behind: a hyperspace jump that starts while stops of
the in-system route still want a DSS or biology says so once, in the panel
and the overlay; a stop ticked off by hand counts as done; a supercruise
jump, a finished system and the setting switched off stay quiet.

    python tests/leave_check.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import leavecheck, panel, routewin, state, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class FakeOverlay:
    """Records show_notice calls."""
    def __init__(self):
        self.notes = []

    def show_notice(self, lines, seconds=20):
        self.notes.append((lines, seconds))
        return True


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
ST.db.set_commander("F1", "Cmdr")
cfg = {}
plugin_pkg.use_settings(cfg)
uithread._ui = lambda fn: None
status = []
panel._set_status = status.append
ST.overlay = FakeOverlay()

SYS, ID = "Leave Sys", 4711
T = "2027-01-15T09:%02d:00Z"
ST.cur_id64, ST.cur_system = ID, SYS
ST.db.ingest_journal_event({"event": "FSDJump", "timestamp": T % 0, "StarSystem": SYS,
                            "SystemAddress": ID, "StarPos": [1.0, 2.0, 3.0]})
ST.db.ingest_journal_event({"event": "Scan", "timestamp": T % 1, "ScanType": "AutoScan", "StarSystem": SYS,
                            "SystemAddress": ID, "BodyID": 0, "BodyName": SYS, "StarType": "G",
                            "DistanceFromArrivalLS": 0.0, "WasDiscovered": True})
ST.db.ingest_journal_event({"event": "Scan", "timestamp": T % 2, "ScanType": "Detailed", "StarSystem": SYS,
                            "SystemAddress": ID, "BodyID": 1, "BodyName": SYS + " 1",
                            "PlanetClass": "Water world", "Landable": False, "DistanceFromArrivalLS": 500.0,
                            "WasDiscovered": False, "WasMapped": False, "Parents": [{"Star": 0}]})
ST.db.ingest_journal_event({"event": "Scan", "timestamp": T % 3, "ScanType": "Detailed", "StarSystem": SYS,
                            "SystemAddress": ID, "BodyID": 2, "BodyName": SYS + " 2",
                            "PlanetClass": "Rocky body", "Landable": True, "DistanceFromArrivalLS": 900.0,
                            "WasDiscovered": True, "WasMapped": False, "Parents": [{"Star": 0}]})
ST.db.ingest_journal_event({"event": "FSSBodySignals", "timestamp": T % 4, "SystemAddress": ID,
                            "BodyName": SYS + " 2", "BodyID": 2,
                            "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 2}]})
ST.db.ingest_journal_event({"event": "FSSAllBodiesFound", "timestamp": T % 5, "SystemName": SYS,
                            "SystemAddress": ID, "Count": 3})
routewin._rebuild_route()

print("the pure part")
work = leavecheck.open_work(ST.route.stops, set())
check(sorted(work["dss"]) == ["1", "2"],
      "both planets want a DSS: %s" % work["dss"])
check(len(work["bio"]) == 1, "one body with bio: %s" % work["bio"])
text = leavecheck.hint_text(work)
check(text.startswith("Leaving work behind: 2 DSS, bio on 1 body"), "the line: %s" % text)
check(leavecheck.hint_text({"dss": [], "bio": []}) == "", "nothing open: no line")
many = leavecheck.hint_text({"dss": ["a", "b", "c", "d", "e", "f"], "bio": []})
check(many.endswith("a, b, c, d +2"), "long lists are cut: %s" % many)

print("the jump")
start_sc = {"event": "StartJump", "timestamp": T % 10, "JumpType": "Supercruise"}
start_hs = {"event": "StartJump", "timestamp": T % 11, "JumpType": "Hyperspace",
            "StarSystem": "Next Sys", "SystemAddress": 99, "StarClass": "K"}
leavecheck.journal("StartJump", start_sc)
check(not ST.overlay.notes, "supercruise: quiet")
leavecheck.journal("StartJump", start_hs)
check(len(ST.overlay.notes) == 1 and status and status[-1].startswith("Leaving work behind"),
      "hyperspace with work open: overlay and panel (%s)" % (status[-1] if status else None))
check(ST.overlay.notes and ST.overlay.notes[0][1] == leavecheck.NOTICE_S, "a short notice")
leavecheck.journal("StartJump", start_hs)
check(len(ST.overlay.notes) == 1, "a cancelled and restarted jump: not again in the same system")

print("a new visit, ticks by hand, the setting")
leavecheck.journal("FSDJump", {"event": "FSDJump", "SystemAddress": 99})
leavecheck.journal("FSDJump", {"event": "FSDJump", "SystemAddress": ID})
ST.route_done = {s.body.body_id for s in ST.route.stops}
leavecheck.journal("StartJump", start_hs)
check(len(ST.overlay.notes) == 1, "every stop ticked off (by hand or by the journal): quiet")
ST.route_done = set()
cfg[state.CFG["leave_hint"]] = False
leavecheck.journal("StartJump", start_hs)
check(len(ST.overlay.notes) == 1, "switched off: quiet")
cfg[state.CFG["leave_hint"]] = True
leavecheck.journal("StartJump", start_hs)
check(len(ST.overlay.notes) == 2, "switched on again: the line once more")

print("wired into the plugin's journal hook")
leavecheck.reset()
leavecheck.journal("FSDJump", {"event": "FSDJump", "SystemAddress": 1})
before = len(ST.overlay.notes)
from SHBOXSEARCH import journal  # noqa: E402
journal.journal_entry("Cmdr", False, SYS, None, dict(start_hs), {})
check(len(ST.overlay.notes) == before + 1, "journal_entry(StartJump) reaches leavecheck")

print("the switch is on the settings page and is saved")
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prefs.py"), encoding="utf-8") as fh:
    prefs_src = fh.read()
check('("leave_hint", "work left behind at a jump' in prefs_src and 'cfg_bool(CFG[key], True)' in prefs_src,
      "the overlay tab offers the switch, on by default")
check('"pad_hint", "leave_hint",' in prefs_src, "prefs_changed saves it")

print("leave check: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
