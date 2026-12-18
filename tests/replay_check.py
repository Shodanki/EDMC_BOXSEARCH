# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC B6 - a whole arrival played through the EDMC hook with journal_replay:
jump in, scan the star and two planets, find biology, jump on. On the way
the habitable zones (A4) and the work left behind (A2) speak up, and no
worker thread, queued UI update or logged error goes wrong. The helper's
own checks: relative times, filled names, a thread error is caught.

    python tests/replay_check.py      (from the plugin folder)
"""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
import journal_replay as jr  # noqa: E402
from SHBOXSEARCH import panel, state  # noqa: E402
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
        self.notes.append(lines)
        return True

    def __getattr__(self, name):          # every other overlay call: nothing
        return lambda *a, **k: None


print("the helper")
seq = jr.sequence([{"event": "A", "Name": "{sys} 1"}, {"dt": 90, "event": "B"}, {"event": "C"}],
                  start="2027-01-15T09:00:00Z", sys="Alpha")
check([e["timestamp"] for e in seq] == ["2027-01-15T09:00:00Z", "2027-01-15T09:01:30Z",
                                        "2027-01-15T09:01:31Z"], "relative times")
check(seq[0]["Name"] == "Alpha 1" and "dt" not in seq[1], "names filled, dt gone")
with jr.Trouble() as t:
    th = threading.Thread(target=lambda: 1 / 0, name="SHBOX-boom")
    th.start()
    th.join()
check(len(t.found) == 1 and "ZeroDivisionError" in t.found[0], "an uncaught thread error is caught")
with jr.Trouble() as t:
    state.logger.error("something broke")
check(t.found == ["log: something broke"], "a logged error is caught")

print("an arrival, played through the hook")
ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
ST.db.set_commander("F1", "Cmdr")
plugin_pkg.use_settings({})
status = []
panel._set_status = status.append
ST.overlay = FakeOverlay()

SYS, ID = "Replay Sys", 90210
ARRIVAL = jr.sequence([
    {"event": "FSDJump", "StarSystem": "{sys}", "SystemAddress": ID, "StarPos": [10.0, 0.0, 20.0],
     "JumpDist": 42.0, "FuelUsed": 3.0, "FuelLevel": 20.0},
    {"dt": 5, "event": "Scan", "ScanType": "AutoScan", "StarSystem": "{sys}", "SystemAddress": ID,
     "BodyID": 0, "BodyName": "{sys}", "StarType": "G", "Radius": 696340000.0, "SurfaceTemperature": 5772.0,
     "DistanceFromArrivalLS": 0.0, "WasDiscovered": True},
    {"dt": 20, "event": "FSSDiscoveryScan", "SystemName": "{sys}", "SystemAddress": ID, "BodyCount": 3,
     "NonBodyCount": 0, "Progress": 0.3},
    {"dt": 10, "event": "Scan", "ScanType": "Detailed", "StarSystem": "{sys}", "SystemAddress": ID,
     "BodyID": 1, "BodyName": "{sys} 1", "PlanetClass": "Water world", "Landable": False,
     "DistanceFromArrivalLS": 600.0, "WasDiscovered": False, "WasMapped": False, "Parents": [{"Star": 0}]},
    {"dt": 10, "event": "Scan", "ScanType": "Detailed", "StarSystem": "{sys}", "SystemAddress": ID,
     "BodyID": 2, "BodyName": "{sys} 2", "PlanetClass": "Rocky body", "Landable": True,
     "DistanceFromArrivalLS": 900.0, "WasDiscovered": True, "WasMapped": False, "Parents": [{"Star": 0}]},
    {"dt": 5, "event": "FSSBodySignals", "SystemAddress": ID, "BodyName": "{sys} 2", "BodyID": 2,
     "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 2}]},
    {"dt": 5, "event": "FSSAllBodiesFound", "SystemName": "{sys}", "SystemAddress": ID, "Count": 3},
    {"dt": 60, "event": "StartJump", "JumpType": "Hyperspace", "StarSystem": "Next Sys",
     "SystemAddress": 90211, "StarClass": "K"},
], sys=SYS)

with jr.Trouble() as trouble:
    jr.play(ARRIVAL)
check(not trouble.found, "nothing went wrong on the way %s" % (trouble.found[:3] or ""))
check(any(s.startswith("Hab zones") for s in status), "A4: the habitable zones of the arrival star")
check(any("Leaving work behind" in s for s in status), "A2: the work left behind, at the jump")
check(any("Leaving work behind" in ln[0][0] for ln in ST.overlay.notes), "A2: in the overlay too")

print("replay check: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
