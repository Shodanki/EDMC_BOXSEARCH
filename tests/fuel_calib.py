# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
CAL1 (5.3, user 11.12.2026): the overlay says when the fuel figures stand on
assumptions. A new ship, a new or refitted drive: the state line reads
CALIBRATING FUEL USE - k of 2 jumps in flight; the jump that calibrates the
drive shows FUEL USE CALIBRATED once, for 20 s, and then nothing until
another ship or a refit. EDMC's start (the journal replay, survey's
bootstrap) shows no notice. Journal-shaped events of a Kestrel Mk II with an
SCO 4A drive without engineering; the overlay client is a recorder.

    python tests/fuel_calib.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import deepspace, fuelguard, journal, journalscan, overlay, overlayscene, state, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Client:
    """Records what the overlay sends: (id, text, ttl)."""

    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text, ttl))

    def shown(self, group):
        last = {}
        for mid, text, _ttl in self.sent:
            if mid.startswith("shbox-%s-" % group):
                last[mid] = text
        return [t for t in last.values() if t]

    def notices(self):
        """Every notice line drawn, with its time on screen."""
        return [(text, ttl) for mid, text, ttl in self.sent if mid.startswith("shbox-notice-") and text]


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
plugin_pkg.use_settings({})
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = lambda fn: fn()
fuelguard.request = lambda: None             # no scoop-star lookup thread here
REAL_FUEL_LINES = fuelguard.lines
fuelguard.lines = lambda flags, now=None: []  # the 16 t tank is "low" after a jump: checked on its own below

CMDR = "Cmdr"
IN_SHIP, SUPERCRUISE, DOCKED = 1 << 24, 1 << 4, 1 << 0
SCO4A = "int_hyperdrive_overcharge_size4_class5"
# (dist, fuel used, mass before the jump): SCO 4A, no engineering, full tank 16 t
JUMPS = [(20.61, 2.926, 372.4), (21.12, 3.048, 369.9), (19.82, 2.675, 372.4)]


def kestrel(ship_id=7, unladen=356.4, max_jump=17.82):
    return {"event": "Loadout", "timestamp": "2026-12-11T10:00:00Z", "Ship": "kestrel_mkii", "ShipID": ship_id,
            "UnladenMass": unladen, "MaxJumpRange": max_jump, "FuelCapacity": {"Main": 16.0, "Reserve": 0.5},
            "Modules": [{"Slot": "FrameShiftDrive", "Item": SCO4A}]}


def jump(i, minute, unladen=356.4):
    d, u, m = JUMPS[i]
    return {"event": "FSDJump", "timestamp": "2026-12-11T10:%02d:00Z" % minute, "StarSystem": "Sys %d" % minute,
            "JumpDist": d, "FuelUsed": u, "FuelLevel": round(m - unladen - u, 3)}


def fresh():
    c = Client()
    ov = overlay.CockpitOverlay(client=c)
    ST.overlay = ov
    ST.fuel = deepspace.FuelState()
    overlayscene.SCENE.__init__()
    fuelguard._ANNOUNCED.clear()
    return ov, c


def status(flags):
    load.dashboard_entry(CMDR, False, {"event": "Status", "Flags": flags, "Flags2": 0})


def fly(entry):
    """One live journal event through the plugin's fuel handlers."""
    if entry["event"] == "Loadout":
        journal._on_loadout("Loadout", entry, CMDR, {})
    else:
        journal._fuel_on_jump(entry["event"], entry, {})


print("a live calibration: the state line, then the notice once")
ov, c = fresh()
fly(kestrel())
status(IN_SHIP | SUPERCRUISE)
check(c.shown("state") == ["CALIBRATING FUEL USE - 0 of 2 jumps"], "new drive, in flight: %s" % c.shown("state"))
status(IN_SHIP | DOCKED)
check(not c.shown("state"), "docked: no calibrating line")
status(IN_SHIP | SUPERCRUISE)
fly(jump(0, 1))
status(IN_SHIP | SUPERCRUISE | 1 << 3)
check(c.shown("state") == ["CALIBRATING FUEL USE - 1 of 2 jumps"], "one jump: %s" % c.shown("state"))
check(not c.notices(), "no notice yet")
fly(jump(1, 2))
check(c.notices() == [("FUEL USE CALIBRATED", 20)], "the second jump calibrates: one notice, 20 s (%s)" % c.notices())
status(IN_SHIP | SUPERCRUISE)
check(not c.shown("state"), "calibrated: the state line is gone")
fly(jump(2, 3))
status(IN_SHIP)
check(len(c.notices()) == 1, "a third jump: no second notice")

print("another ship, a swap back, a refit")
fly(kestrel(ship_id=8))
status(IN_SHIP | SUPERCRUISE)
check(c.shown("state") == ["CALIBRATING FUEL USE - 0 of 2 jumps"], "a ship never flown: calibrating")
fly(kestrel())
status(IN_SHIP | SUPERCRUISE | 1 << 3)
check(not c.shown("state"), "back in the calibrated ship: no line")
fly(jump(0, 4))
check(len(c.notices()) == 1, "back in the calibrated ship: no new notice")
fly(kestrel(unladen=362.1, max_jump=17.31))
status(IN_SHIP | SUPERCRUISE)
check(c.shown("state") == ["CALIBRATING FUEL USE - 0 of 2 jumps"], "a refit: calibrating again")
fly(jump(0, 5, unladen=362.1))
fly(jump(1, 6, unladen=362.1))
check(len(c.notices()) == 2 and c.notices()[-1] == ("FUEL USE CALIBRATED", 20), "the refit calibrated: its notice")

print("EDMC's start: calibrated by the replay - no notice")
ov, c = fresh()
journalscan.replay_fuel_events([kestrel(), jump(0, 1), jump(1, 2)], ST.fuel)      # as survey._bootstrap_fuel
check(ST.fuel.calibration()["state"] == "calibrated", "the replay calibrated the drive")
status(IN_SHIP | SUPERCRUISE)
check(not c.shown("state") and not c.notices(), "no line, no notice at the start")
fly(jump(2, 30))
check(not c.notices(), "the next live jump: still no notice")

print("a drive the model does not know: the learnt curve, k of 4 jumps, one notice")
ov, c = fresh()
mk2 = kestrel(ship_id=9)
mk2["Modules"] = [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size4_class5_overchargebooster_mkii"}]
fly(mk2)
need = deepspace.FuelState.MIN_FIT
status(IN_SHIP | SUPERCRUISE)
check(c.shown("state") == ["CALIBRATING FUEL USE - 0 of %d jumps" % need], "unknown drive: %s" % c.shown("state"))
for i, d in enumerate((16.0, 19.0, 22.0, 25.0, 18.0)):
    used = 2.926 * (d / 20.61) ** 2.3
    fly({"event": "FSDJump", "timestamp": "2026-12-11T11:%02d:00Z" % i, "StarSystem": "U %d" % i,
         "JumpDist": d, "FuelUsed": round(used, 3), "FuelLevel": round(16.0 - used, 3)})
    if i == need - 2:
        status(IN_SHIP | SUPERCRUISE | (1 << 3 if i % 2 else 0))
        check(c.shown("state") == ["CALIBRATING FUEL USE - %d of %d jumps" % (need - 1, need)],
              "one jump short: %s" % c.shown("state"))
status(IN_SHIP | SUPERCRUISE)
check(c.notices() == [("FUEL USE CALIBRATED", 20)], "fitted: exactly one notice (%s)" % c.notices())
check(not c.shown("state"), "fitted: no calibrating line")

print("a fuel warning goes first")
ov, c = fresh()
fly(kestrel())
fly(jump(0, 1))
fuelguard.lines = REAL_FUEL_LINES
try:
    status(IN_SHIP | SUPERCRUISE)
    check(c.shown("state")[0].startswith("FUEL LOW"), "low fuel: the warning, not the calibration (%s)" % c.shown("state"))
finally:
    fuelguard.lines = lambda flags, now=None: []

print("a game screen in front: the notice waits, then shows")
ov, c = fresh()
fly(kestrel())
fly(jump(0, 1))
ov.set_focus(6)                                    # galaxy map
fly(jump(1, 2))
check(not c.notices(), "held back behind the galaxy map")
ov.set_focus(0)
check(c.notices() == [("FUEL USE CALIBRATED", 20)], "drawn back in the cockpit")

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
