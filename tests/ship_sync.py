# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
EDMC loses the ship's Loadout (5.3, shipsync.py: S1, S3, H1).

07.12.2026: EDMC's "Ship Loadout" export was on without a folder; EDMC
failed writing that file on every Loadout and passed none on. The overlay
kept the Panther's fuel and range while an Eagle, an Asp and a Type-9 were
flown. This test pins down that

  * Sync: a look only when EDMC's ShipID is not the plugin's ship, once per
    RETRY_S; a Loadout read from the journal counts as lost only when it is
    newer than EDMC's first event and the plugin does not have it; a
    Loadout EDMC passes on ends the run of lost ones;
  * newest_loadout: only a Loadout since the journal's last change of ship;
  * through the EDMC hooks, the morning of 07.12.: the Loadout never
    arrives, the plugin takes the Eagle's from the journal (tank, range,
    drive), warns in the panel, on the overlay and for the FIS (meta), and
    all of it goes when EDMC passes a Loadout on again; a working EDMC
    gives no warning; an Eagle jump while the plugin thinks Panther is not
    learnt and brings the Eagle's Loadout (S3).

    python tests/ship_sync.py      (from the plugin folder)
"""
import json
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
from SHBOXSEARCH import cockpitinfo, maintenance, panel, planning, cockpit, routewin, shipsync, situation, state  # noqa: E402
from SHBOXSEARCH import journal as journal_mod  # noqa: E402
from SHBOXSEARCH import deepspace, eddcheck, findlog, survey, taskstrip, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

plugin_pkg.use_settings({})
panel._set_status = lambda m: None
panel._refresh = lambda: None
PENDING = []
uithread._run_async = lambda fn, *a, label="", **kw: PENDING.append((label, fn, a, kw))
uithread._ui = lambda fn, *a, **k: fn()
uithread._shutting_down = lambda: False          # config is a MagicMock here: truthy
for mod, name in ((planning, "_request_route"), (planning, "_maybe_extend"), (planning, "_update_route_targets"),
                  (cockpit, "_maybe_route_check"), (survey, "_recheck_route"), (routewin, "_route_auto_tick")):
    setattr(mod, name, lambda *a, **k: None)
cockpit._overlay_briefing = lambda *a, **k: None
eddcheck._edd = lambda: None                      # no EDDiscovery lookups (as tests/journal_gap.py)
shipsync.WAIT_S = 0.0
ST = state.ST
ST.overlay = None

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def settle(only=("ship sync", "ship note")):
    """Run the workers the hooks started (the plugin's own; others dropped)."""
    while PENDING:
        label, fn, a, kw = PENDING.pop(0)
        if label in only:
            fn(*a, **kw)


def panther(ts):
    """The Panther Mk II's Loadout: SCO 7A, engineered, booster 5."""
    return {"timestamp": ts, "event": "Loadout", "Ship": "panthermkii", "ShipID": 30, "ShipName": "Hauler",
            "UnladenMass": 1756.699951, "MaxJumpRange": 44.103043, "FuelCapacity": {"Main": 128.0, "Reserve": 1.11},
            "CargoCapacity": 1104,
            "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5",
                         "Engineering": {"Modifiers": [{"Label": "FSDOptimalMass", "Value": 4650.0},
                                                       {"Label": "MaxFuelPerJump", "Value": 14.410001}]}},
                        {"Slot": "Slot06_Size5", "Item": "int_guardianfsdbooster_size5"}]}


def eagle(ts):
    """The Eagle's Loadout of 07.12.2026: 3C, optimal mass 135 t."""
    return {"timestamp": ts, "event": "Loadout", "Ship": "eagle", "ShipID": 29, "ShipName": "",
            "UnladenMass": 82.900002, "MaxJumpRange": 16.507193, "FuelCapacity": {"Main": 6.0, "Reserve": 0.34},
            "CargoCapacity": 4,
            "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size3_class3",
                         "Engineering": {"Modifiers": [{"Label": "FSDOptimalMass", "Value": 135.0}]}}]}


def ev(ts, name, **kw):
    return dict({"timestamp": ts, "event": name}, **kw)


def write(path, events):
    with open(path, "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")


def je(entry, ship_id):
    load.journal_entry("Tester", False, "", "", entry, {"FID": "F1", "ShipID": ship_id})


def meta():
    with ST.lock:
        return ST.db.get_meta(shipsync.META_KEY, None)


# -- Sync on its own -----------------------------------------------------
s = shipsync.Sync()
check(s.wants(30, 0.0, plugin_sid=30) is None, "EDMC's ship is the plugin's: no look")
check(s.wants(None, 0.0, plugin_sid=30) is None, "EDMC knows no ship: no look")
check(s.wants(29, 0.0, plugin_sid=30) == 29, "EDMC's ship is another: look for its Loadout")
check(s.wants(29, 10.0, plugin_sid=30) is None and s.wants(29, 31.0, plugin_sid=30) == 29,
      "one look per ship every RETRY_S")
check(s.wants(None, 40.0, plugin_sid=30, force=True) == shipsync.ANY, "a foreign jump: the newest of any ship")
s.nothing(29, 100.0)
check(s.wants(29, 104.0, plugin_sid=30) is None and s.wants(29, 105.5, plugin_sid=30) == 29,
      "a look that found nothing (the Loadout not written yet): the next after NOFIND_S")
s.event(ev("2026-12-07T07:21:00Z", "Music"))
s.event(ev("2026-12-07T07:22:00Z", "Music"))
check(s.first_ts == "2026-12-07T07:21:00Z", "the time of EDMC's first event is kept")
check(s.accept(eagle("2026-12-07T07:24:22Z"), plugin_sid=30) == "lost" and s.lost == 1, "a newer Loadout: lost")
check(s.accept(eagle("2026-12-07T07:24:22Z")) is None, "the same one again: nothing")
check(s.accept(panther("2026-12-07T07:00:00Z")) == "start" and s.lost == 1,
      "a Loadout from before EDMC's first event: taken, not lost")
check(s.delivered(panther("2026-12-07T07:53:27Z")) and s.lost == 0, "EDMC passes one on: the lost run ends")
check(not s.delivered(panther("2026-12-07T07:55:00Z")), "and the next one is just a Loadout")
s2 = shipsync.Sync()
check(s2.accept(panther("2026-12-07T07:00:00Z"), plugin_sid=30) is None,
      "the plugin has the ship from its start (bootstrap): nothing")

# -- newest_loadout --------------------------------------------------------
log = [eagle("2026-12-07T07:24:22Z"), ev("2026-12-07T07:50:00Z", "ShipyardSwap"), panther("2026-12-07T07:50:02Z"),
       ev("2026-12-07T07:53:00Z", "ShipyardSwap")]
check(shipsync.newest_loadout(log, 29) is None, "an Eagle flown earlier is not the Loadout EDMC lost")
check(shipsync.newest_loadout(log + [eagle("2026-12-07T07:53:27Z")], 29)["timestamp"] == "2026-12-07T07:53:27Z",
      "the Eagle's since the last swap is")
check(shipsync.newest_loadout(log[:3], shipsync.ANY)["Ship"] == "panthermkii", "ANY: the newest of any ship")
check(shipsync.note_text(0, "x") == "" and "Ship Loadout" in shipsync.note_text(2, "Eagle"),
      "the panel line names EDMC's setting")

# -- through the hooks ------------------------------------------------------
was_offline = ST.net.offline
ST.net.offline = True                  # the scoopless Panther runs low: nothing may go online (NS4)
try:
    with tempfile.TemporaryDirectory() as d:
        ST.db = SystemDB(os.path.join(d, "t.sqlite"))
        ST.active = False
        jf = os.path.join(d, "Journal.2026-12-07T082000.01.log")
        maintenance._journal_dir = lambda: d
        shipsync.SYNC = shipsync.Sync()

        morning = [ev("2026-12-07T07:21:00Z", "Music", MusicTrack="NoTrack"), panther("2026-12-07T07:21:01Z"),
                   ev("2026-12-07T07:24:20Z", "ShipyardSwap", ShipType="eagle", ShipID=29),
                   ev("2026-12-07T07:24:20Z", "ShipLocker"), eagle("2026-12-07T07:24:22Z"),
                   ev("2026-12-07T07:24:22Z", "Music", MusicTrack="Starport")]
        write(jf, morning)
        je(morning[0], 30)
        je(morning[1], 30)
        settle()
        check(ST.fuel.capacity == 128.0 and ST.max_jump == 44.103043, "start: the Panther")

        # 1) EDMC fails on the Eagle's Loadout: it passes on the swap, the
        #    ship locker and the music - never the Loadout
        for e in (morning[2], morning[3], morning[5]):
            je(e, 29)
        settle()
        check(ST.fuel.capacity == 6.0 and ST.max_jump == 16.507193, "the Eagle's tank and range, from the journal")
        check(ST.fuel.drive is not None and ST.fuel.drive.label() == "3C", "and its drive (%s)"
              % (ST.fuel.drive.label() if ST.fuel.drive else None))
        check("Ship Loadout" in ST.ship_note and "eagle" in ST.ship_note, "the panel says what to fix: %r"
              % ST.ship_note)
        check(cockpitinfo.BOARD.items.get("ship") is not None, "the overlay warns")
        note = json.loads(meta() or "{}")
        check(note.get("n") == 1 and note.get("ship") == "eagle", "the FIS gets the note: %r" % note)
        check("ship" in cockpitinfo.GROUPS["warn"], "the overlay item belongs to the warnings")

        # 2) an Eagle jump: priced by the Eagle's drive, learnt
        je(ev("2026-12-07T07:30:00Z", "FSDJump", StarSystem="B", SystemAddress=2, StarPos=[1, 0, 0],
              JumpDist=14.016, FuelUsed=0.939311, FuelLevel=4.545458), 29)
        settle()
        check(len(ST.fuel.jumps) == 1 and ST.fuel.suspect is None, "the Eagle's jump is the Eagle's")

        # 3) EDMC works again (restarted with the setting fixed): the swap back
        #    to the Panther and its Loadout arrive - the warning goes, and no
        #    look of the meantime counts as lost
        back = [ev("2026-12-07T07:53:20Z", "ShipyardSwap", ShipType="panthermkii", ShipID=30),
                ev("2026-12-07T07:53:20Z", "ShipLocker"), panther("2026-12-07T07:53:27Z")]
        write(jf, morning + back)
        je(back[0], 30)
        je(back[1], 30)
        je(back[2], 30)
        settle()
        check(ST.ship_note == "" and meta() == "" and shipsync.SYNC.lost == 0,
              "EDMC passes the Loadout on: no warning left")
        check(ST.fuel.capacity == 128.0, "the Panther again")

        # 4) S3: the plugin thinks Panther (the game rewrote its journal, no
        #    LoadGame), EDMC knows no ship, an Eagle jump arrives
        write(jf, morning + back + [ev("2026-12-07T08:10:00Z", "LoadGame", Ship="Eagle", ShipID=29),
                                    eagle("2026-12-07T08:10:05Z")])
        n = len(ST.fuel.jumps)
        je(ev("2026-12-07T08:13:44Z", "FSDJump", StarSystem="C", SystemAddress=3, StarPos=[2, 0, 0],
              JumpDist=14.016, FuelUsed=0.939311, FuelLevel=4.545458), None)
        check(len(ST.fuel.jumps) == n, "the Eagle's jump is not learnt as the Panther's")
        settle()
        check(ST.fuel.capacity == 6.0, "the foreign jump brought the Eagle's Loadout from the journal")
        with ST.lock:
            ST.db.cx.close()
            ST.db = None
except Exception:
    import traceback
    traceback.print_exc()
    fails += 1
finally:
    ST.net.offline = was_offline

# -- S2: the ship unconfirmed ------------------------------------------------
print("S2 ship unconfirmed")
T0 = "2026-12-07T06:00:00Z"
jump = ev("2026-12-07T06:05:00Z", "FSDJump", JumpDist=14.016, FuelUsed=0.939311, FuelLevel=4.545458)
check(shipsync.unconfirmed_since([jump], ("C", 7), T0) == T0, "no LoadGame or Loadout in the newest journal: unconfirmed")
check(shipsync.unconfirmed_since([jump, ev(T0, "LoadGame")], ("C", 7), T0) is None, "a LoadGame there: confirmed")
check(shipsync.unconfirmed_since([jump, eagle(T0)], ("C", 7), T0) is None, "a Loadout there: confirmed")
check(shipsync.unconfirmed_since([jump], None, T0) is None, "no ship known: nothing to confirm")
check("ship unconfirmed" in shipsync.note_text(0, "", T0) and "relog" in shipsync.note_text(0, "", T0),
      "the note names it and says relog")
fs = deepspace.FuelState()
fs.capacity, fs.level, fs.max_jump, fs.jumps = 10.0, 0.5, 20.0, [(10.0, 1.0)] * 4
fs.unconfirmed = True
w = fs.warning() or ""
check(w.startswith("? ") and w.endswith(" (ship unconfirmed)"), "the fuel warning carries the ?: %r" % w)
fs.unconfirmed = False
check(not (fs.warning() or "").startswith("?"), "confirmed: the plain warning")

was_offline = ST.net.offline
ST.net.offline = True
_stubs = (taskstrip.request, findlog.keep_prediction)
taskstrip.request = lambda: None                  # their threads would race the closing database
findlog.keep_prediction = lambda *a, **k: None
try:
    with tempfile.TemporaryDirectory() as d:
        ST.db = SystemDB(os.path.join(d, "t.sqlite"))
        ST.active = False
        maintenance._journal_dir = lambda: d
        shipsync.SYNC = shipsync.Sync()
        write(os.path.join(d, "Journal.2026-12-07T060000.01.log"),
              [ev("2026-12-07T06:00:00Z", "Commander", Name="Tester", FID="F1"),
               ev("2026-12-07T06:00:01Z", "LoadGame", Ship="Eagle", ShipID=29, FuelLevel=6.0), eagle("2026-12-07T06:00:02Z"),
               ev("2026-12-07T06:05:00Z", "FSDJump", StarSystem="A", SystemAddress=1, StarPos=[0, 0, 0],
                  JumpDist=14.016, FuelUsed=0.939311, FuelLevel=5.0)])
        newest = os.path.join(d, "Journal.2026-12-07T080000.01.log")
        write(newest, [ev("2026-12-07T08:00:00Z", "Music", MusicTrack="NoTrack")])    # the game rewrote it: no LoadGame
        ST.cmdr = "Tester"
        ST.fuel = deepspace.FuelState()
        survey._replay_fuel()
        settle()
        check(len(ST.fuel.jumps) == 1, "the replay itself learns the older file's jump")
        check(ST.fuel.ship is not None and ST.fuel.unconfirmed is True,
              "boot: the ship came from an older file - unconfirmed (%s)" % (ST.fuel.ship,))
        check("ship unconfirmed" in ST.ship_note and ST.fuel.ship_ts in ST.ship_note, "the panel note: %r" % ST.ship_note)
        board = cockpitinfo.BOARD.items.get("ship")
        check(board is not None and board[1] == situation.unconfirmed_lines(ST.fuel.ship_ts),
              "the overlay board holds the unconfirmed lines")
        n = len(ST.fuel.jumps)
        j1 = ev("2026-12-07T08:05:00Z", "FSDJump", StarSystem="B", SystemAddress=2, StarPos=[1, 0, 0],
                JumpDist=14.016, FuelUsed=0.939311, FuelLevel=4.545458)
        je(j1, 29)
        settle()
        check(len(ST.fuel.jumps) == n, "an unconfirmed ship: the jump is not learnt")
        je(ev("2026-12-07T08:10:00Z", "LoadGame", Ship="Eagle", ShipID=29, FuelLevel=4.5), 29)
        settle()
        check(ST.fuel.unconfirmed is False and "unconfirmed" not in ST.ship_note
              and cockpitinfo.BOARD.items.get("ship") is None,
              "a LoadGame EDMC passes on confirms: flag, note and board line gone")
        je(ev("2026-12-07T08:15:00Z", "FSDJump", StarSystem="C", SystemAddress=3, StarPos=[2, 0, 0],
              JumpDist=14.016, FuelUsed=0.939311, FuelLevel=3.6), 29)
        settle()
        check(len(ST.fuel.jumps) == n + 1, "confirmed: the next jump is learnt")

        # a Loadout shipsync reads from the journal confirms too
        shipsync.mark_unconfirmed(ST.fuel.ship_ts)
        check(ST.fuel.unconfirmed is True, "marked again")
        shipsync._take(eagle("2026-12-07T09:00:00Z"), lambda lo: None, False)
        check(ST.fuel.unconfirmed is False and shipsync.SYNC.unconfirmed == "", "a Loadout read by _take confirms")

        # H3 publish: every Loadout the plugin applies names its ship for the FIS (meta plugin_ship)
        def ship_meta():
            with ST.lock:
                return json.loads(ST.db.get_meta(shipsync.SHIP_KEY, "null"))
        PENDING.clear()
        je(panther("2026-12-07T10:00:00Z"), 30)
        check(any(p[0] == "ship note" for p in PENDING), "H3: the ship is stored by a worker, not on the main thread")
        check(ship_meta() is None, "H3: nothing written before the worker runs")
        settle()
        got = ship_meta()
        check(got and got["id"] == 30 and got["type"] == "panthermkii" and got["name"] == "Hauler"
              and isinstance(got["ts"], float), "H3: a Loadout from EDMC: id, type, name, time (%s)" % got)
        shipsync._take(eagle("2026-12-07T10:05:00Z"), journal_mod._resynced_loadout, False)
        settle()
        got = ship_meta()
        check(got and got["id"] == 29 and got["type"] == "eagle" and got["name"] == "",
              "H3: a Loadout read from the journal by _take: the Eagle (%s)" % got)

        shipsync.mark_unconfirmed(ST.fuel.ship_ts)
        applied = []
        shipsync._take(panther("2026-12-07T09:30:00Z"), applied.append, False)     # another ship: applied
        check(len(applied) == 1 and ST.fuel.unconfirmed is False and shipsync.SYNC.unconfirmed == "",
              "a Loadout of another ship, applied from the journal, confirms")

        # MINOR 3: a newer LoadGame/Loadout was fed meanwhile - the late mark is dropped
        shipsync.mark_unconfirmed("2020-01-01T00:00:00Z")
        check(ST.fuel.unconfirmed is False and shipsync.SYNC.unconfirmed == "", "a stale mark is ignored")

        # a session continued in a part file: LoadGame lives in part 1 only - not unconfirmed
        for f in os.listdir(d):
            os.remove(os.path.join(d, f)) if f.startswith("Journal") else None
        p1 = os.path.join(d, "Journal.2026-12-08T090000.01.log")
        p2 = os.path.join(d, "Journal.2026-12-08T090000.02.log")
        write(p1, [ev("2026-12-08T09:00:01Z", "LoadGame", Ship="Eagle", ShipID=29, FuelLevel=6.0),
                   eagle("2026-12-08T09:00:02Z"), ev("2026-12-08T10:00:00Z", "Continued", Part=2)])
        write(p2, [ev("2026-12-08T10:00:00Z", "Fileheader", part=2), ev("2026-12-08T10:01:00Z", "Music")])
        shipsync.SYNC = shipsync.Sync()
        ST.fuel = deepspace.FuelState()
        survey._replay_fuel()
        settle()
        check(ST.fuel.ship is not None and ST.fuel.unconfirmed is False and shipsync.SYNC.unconfirmed == "",
              "part 2 of the same session without LoadGame: the ship stays confirmed")
        with ST.lock:
            ST.db.cx.close()
            ST.db = None
except Exception:
    import traceback
    traceback.print_exc()
    fails += 1
finally:
    ST.net.offline = was_offline
    taskstrip.request, findlog.keep_prediction = _stubs

print("deepspace logs into EDMC's log")
check(deepspace.logger is state.logger, "deepspace uses the plugin's EDMC logger (its S4 INFO line)")

print("ship sync: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
