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
bootstrap) shows no notice and no line before it has ended. Round 3: a
ship + drive once calibrated stays so (short hops, a refit back, a swap
back), and the plugin's database keeps it over a restart. Journal-shaped
events of a Kestrel Mk II with an SCO 4A drive without engineering; the
overlay client is a recorder, the database a temporary one.

    python tests/fuel_calib.py      (from the plugin folder)
"""
import json
import sqlite3
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import deepspace, fuelguard, journal, maintenance, overlay, overlayscene, state, survey, uithread  # noqa: E402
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
fuelguard._spawn = lambda fn, *a: fn(*a)     # the database write at once, not in a worker
REAL_FUEL_LINES = fuelguard.lines
fuelguard.lines = lambda flags, now=None: []  # the 16 t tank is "low" after a jump: checked on its own below

CMDR = "Cmdr"
IN_SHIP, SUPERCRUISE, DOCKED, FSD_CHARGE = 1 << 24, 1 << 4, 1 << 0, 1 << 17
SCO4A = "int_hyperdrive_overcharge_size4_class5"
MK2_4 = "int_hyperdrive_overcharge_size4_class5_overchargebooster_mkii"     # no formula in fsdmodel
# (dist, fuel used, mass before the jump): SCO 4A, no engineering, full tank 16 t
JUMPS = [(20.61, 2.926, 372.4), (21.12, 3.048, 369.9), (19.82, 2.675, 372.4)]
_flags = [IN_SHIP | SUPERCRUISE]


def kestrel(ship_id=7, unladen=356.4, max_jump=17.82, item=SCO4A, minute=0):
    return {"event": "Loadout", "timestamp": "2026-12-11T10:%02d:00Z" % minute, "Ship": "kestrel_mkii",
            "ShipID": ship_id, "UnladenMass": unladen, "MaxJumpRange": max_jump,
            "FuelCapacity": {"Main": 16.0, "Reserve": 0.5}, "Modules": [{"Slot": "FrameShiftDrive", "Item": item}]}


def jump(i, minute, unladen=356.4, hour=10):
    d, u, m = JUMPS[i % len(JUMPS)]
    return {"event": "FSDJump", "timestamp": "2026-12-11T%02d:%02d:00Z" % (hour, minute),
            "StarSystem": "Sys %d" % minute, "JumpDist": d, "FuelUsed": u, "FuelLevel": round(m - unladen - u, 3)}


def hop(minute, used=0.31):
    """A short hop of a survey: 7.6 ly, under 0.5 t."""
    return {"event": "FSDJump", "timestamp": "2026-12-11T12:%02d:00Z" % minute, "StarSystem": "Hop %d" % minute,
            "JumpDist": 7.6, "FuelUsed": used, "FuelLevel": 12.0}


def fresh(booted=True, db=True):
    c = Client()
    ov = overlay.CockpitOverlay(client=c)
    ST.overlay = ov
    ST.fuel = deepspace.FuelState()
    overlayscene.SCENE.__init__()
    if db:
        ST.db.cx.execute("DELETE FROM fuel_calibrations")
        ST.db.cx.commit()
    (fuelguard.BOOT.set if booted else fuelguard.BOOT.clear)()
    return ov, c


def status(flags=None):
    """A Status.json update; a different one each time, so the line is redrawn."""
    toggle = 0 if _flags[0] & FSD_CHARGE else FSD_CHARGE
    _flags[0] = (flags if flags is not None else IN_SHIP | SUPERCRUISE) | toggle
    load.dashboard_entry(CMDR, False, {"event": "Status", "Flags": _flags[0], "Flags2": 0})


def fly(entry):
    """One live journal event through the plugin's fuel handlers."""
    if entry["event"] == "Loadout":
        journal._on_loadout("Loadout", entry, CMDR, {})
    else:
        journal._fuel_on_jump(entry["event"], entry, {})


def line(c):
    status()
    return c.shown("state")


def calibrating(k, need=2):
    return ["CALIBRATING FUEL USE - %d of %d jumps" % (k, need)]


print("a live calibration: the state line, then the notice once")
ov, c = fresh()
fly(kestrel())
check(line(c) == calibrating(0), "new drive, in flight: %s" % c.shown("state"))
status(IN_SHIP | DOCKED)
check(not c.shown("state"), "docked: no calibrating line")
fly(jump(0, 1))
check(line(c) == calibrating(1), "one jump: %s" % c.shown("state"))
check(not c.notices(), "no notice yet")
fly(jump(1, 2))
check(c.notices() == [("FUEL USE CALIBRATED", 20)], "the second jump calibrates: one notice, 20 s (%s)" % c.notices())
check(not line(c), "calibrated: the state line is gone")
key_a = ST.fuel.calibration_key()
check(ST.db.fuel_calibrations() == {key_a: 1796983320.0}, "kept in the plugin's database with its jump's time")
fly(jump(2, 3))
check(len(c.notices()) == 1, "a third jump: no second notice")

print("C-1: a survey of short hops keeps it calibrated")
for m in range(25):
    fly(hop(m, 0.31 if m % 4 else 0.0024))
check(not line(c) and len(c.notices()) == 1, "25 hops under 0.5 t: no line, no second notice")

print("another ship, a swap back, a refit, a refit back (I-1)")
fly(kestrel(ship_id=8))
check(line(c) == calibrating(0), "a ship never flown: calibrating")
fly(kestrel())
check(not line(c), "back in the calibrated ship: no line")
fly(jump(0, 4))
check(len(c.notices()) == 1, "back in the calibrated ship: no new notice")
fly(kestrel(unladen=362.1, max_jump=17.31))
check(line(c) == calibrating(0), "a refit: calibrating again")
fly(jump(0, 5, unladen=362.1))
fly(jump(1, 6, unladen=362.1))
check(len(c.notices()) == 2 and c.notices()[-1] == ("FUEL USE CALIBRATED", 20), "the refit calibrated: its notice")
fly(kestrel())
check(not line(c), "a refit back to the morning's fit: calibrated at once, no line")
fly(jump(0, 7))
fly(jump(1, 8))
check(len(c.notices()) == 2, "and no notice")

print("I-2: a refit to a drive the model does not know counts only its own jumps")
fly(kestrel(item=MK2_4))
check(line(c) == calibrating(0, 4), "known -> unknown: 0 of 4 (%s)" % c.shown("state"))
for m in range(3):
    fly(jump(m, 20 + m))
check(line(c) == calibrating(3, 4), "3 of 4")
fly(jump(0, 23))
check(len(c.notices()) == 3 and not line(c), "the 4th jump: its notice, no line")

print("M-2: no line before the fuel bootstrap has ended")
ov, c = fresh(booted=False)
fly(kestrel())
check(not line(c), "EDMC just started, bootstrap still running: nothing")
fuelguard.calib_booted()
check(line(c) == calibrating(0), "bootstrap done: the line")

jd = tempfile.mkdtemp()
maintenance._journal_dir = lambda: jd
survey._archive_lines = lambda names, files, what: []


def journal_file(name, events):
    with open(os.path.join(jd, name), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"timestamp": "2026-12-11T09:00:00Z", "event": "Commander", "Name": CMDR}) + "\n")
        for e in events:
            fh.write(json.dumps(e) + "\n")


print("EDMC's start: the replay calibrates and stores - no notice, no line")
journal_file("Journal.2026-12-11T090000.01.log", [kestrel(), jump(0, 1), jump(1, 2)])
ov, c = fresh(booted=False)
survey._bootstrap_fuel()
check(fuelguard.BOOT.is_set(), "the bootstrap ended")
check(ST.fuel.calibration()["state"] == "calibrated", "the replay calibrated the drive")
check(ST.db.fuel_calibrations() == {ST.fuel.calibration_key(): 1796983320.0}, "and stored it, with its time")
check(not line(c) and not c.notices(), "no line, no notice at the start")
fly(jump(2, 30))
check(not c.notices(), "the next live jump: still no notice")

print("review 3: a failed read of the stored calibrations still replays the journals")
ov, c = fresh(booted=False)
_real_read = ST.db.fuel_calibrations
ST.db.fuel_calibrations = lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked"))
try:
    survey._bootstrap_fuel()
finally:
    ST.db.fuel_calibrations = _real_read
check(fuelguard.BOOT.is_set(), "the bootstrap ended")
check(ST.fuel.calibration()["state"] == "calibrated", "the replay still ran and calibrated the drive")

print("I-3: a restart with only newer journals - the database knows the drive")
for f in os.listdir(jd):
    os.remove(os.path.join(jd, f))
journal_file("Journal.2026-12-12T090000.01.log", [kestrel()])        # back in the Kestrel, no jump yet
ov, c = fresh(booted=False, db=False)
survey._bootstrap_fuel()
check(ST.fuel.calibration() == {"state": "calibrated", "k": 2, "need": 2, "since": 1796983320.0},
      "calibrated from the database: %s" % ST.fuel.calibration())
fly(jump(0, 31, hour=11))
fly(jump(1, 32, hour=11))
check(not line(c) and not c.notices(), "flying on: no line, no notice")

print("the 11.12. day: one notice per first calibration")
ov, c = fresh()
day = [kestrel(ship_id=30, item=SCO4A, unladen=1756.7, max_jump=44.1),       # a big ship, then the Kestrel
       kestrel(), jump(0, 1), jump(1, 2), jump(2, 3),
       kestrel(unladen=362.1, max_jump=17.31), jump(0, 4, 362.1), jump(1, 5, 362.1),
       kestrel(unladen=359.0, max_jump=17.6), jump(0, 6, 359.0), jump(1, 7, 359.0), jump(2, 8, 359.0),
       kestrel(unladen=362.1, max_jump=17.31), jump(0, 9, 362.1),
       kestrel(), jump(0, 10), jump(1, 11)]
for e in day:
    fly(e)
check(len(c.notices()) == 3, "three fits, three notices (%d)" % len(c.notices()))
check(len(ST.db.fuel_calibrations()) == 3, "three keys stored")

print("a fuel warning goes first")
ov, c = fresh()
fly(kestrel())
fly(jump(0, 1))
fuelguard.lines = REAL_FUEL_LINES
try:
    check(line(c)[0].startswith("FUEL LOW"), "low fuel: the warning, not the calibration (%s)" % c.shown("state"))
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
