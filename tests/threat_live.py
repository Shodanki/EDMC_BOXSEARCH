# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 threat warning in the plugin (threatlive.py): journal events in, the
situation column and the task flow's emergency list out. Journal replays must not raise a live warning,
and with the overlay off nothing is drawn and no Tk object is touched.

    python tests/threat_live.py      (from the plugin folder)
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import cockpitinfo, overlay, situation, state, taskstrip, threatlive, threatwarn, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Var:
    def __init__(self):
        self.v = ""

    def set(self, v):
        self.v = v

    def get(self):
        return self.v


class Label:
    def grid(self, **kw):
        pass

    def grid_remove(self):
        pass


class SyncThread:
    def __init__(self, target, daemon=None, name=None, args=()):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class Client:
    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text))


class Overlay:
    """Stand-in for ST.overlay: records show_info."""

    def __init__(self, enabled):
        self.enabled = enabled
        self.shown = []

    def show_info(self, lines, seconds=0):
        self.shown.append(lines)
        return True

    def clear(self, what):
        pass


ST = state.ST
ST.overlay = overlay.CockpitOverlay(client=Client())
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
cfg = {}
plugin_pkg.use_settings(cfg)
tk_calls = []                                  # what the worker thread would hand to Tk
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = tk_calls.append
taskstrip.threading.Thread = SyncThread
taskstrip._v_tasks, taskstrip._v_next = Var(), Var()
taskstrip._lbl_tasks, taskstrip._lbl_next = Label(), Label()
STATE = {"FID": "F42"}


def stamp(ago=0.0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))


def ev(e, ago=0.0):
    load.journal_entry("Cmdr", False, "", "", dict(e, timestamp=stamp(ago)), STATE)


def column():
    return cockpitinfo.BOARD.lines(time.time(), cockpitinfo.enabled_keys())


def reset():
    threatlive.WATCH = threatwarn.Watch()
    threatlive._logged.update(start=None, level=0, closed=[], shut=False)
    cockpitinfo.BOARD.drop("threat")


ATTACK = {"event": "Interdicted", "Submitted": False, "Interdictor": "Jon Olof", "IsPlayer": True, "CombatRank": 6}
JUMP = {"event": "FSDJump", "StarSystem": "Test Sys", "SystemAddress": 99, "StarPos": [1.0, 2.0, 3.0],
        "JumpDist": 12.5, "Population": 0}

ev({"event": "LoadGame", "Commander": "Cmdr", "FID": "F42"})
print("check_attack_reaches_column")
reset()
ev(ATTACK)
col = column()
check(bool(col) and col[0][1] == situation.COL["alert"] and "UNDER ATTACK" in col[0][0],
      "an interdiction: the red alert line leads the column (%s)" % (col[:1],))
f = threatlive.facts()
check(f is not None and f["level"] == "danger", "facts(): the danger list for the task flow")
ev(JUMP)
check(not cockpitinfo.BOARD.has("threat"), "FSDJump: the threat item is gone")
check(threatlive.facts() is None, "and facts() is None")

print("check_overlay_off")
reset()
ev(ATTACK)
off = Overlay(False)
ST.overlay = off
del tk_calls[:]
check(cockpitinfo.draw() is False and not off.shown, "overlay off: draw() False, show_info never called")
ST.overlay = None
check(cockpitinfo.draw() is False, "no overlay at all: no error")
check(not tk_calls, "no Tk object touched (%d hand-overs to uithread)" % len(tk_calls))
on = Overlay(True)
ST.overlay = on
check(cockpitinfo.draw() is True and on.shown, "overlay on: the column is drawn")
reset()
on = Overlay(True)
ST.overlay = on
ev(ATTACK)
check(bool(on.shown), "check_draw_at_once: overlay on, show_info called without a tick")
ST.overlay = overlay.CockpitOverlay(client=Client())

print("check_replay_no_warning")
reset()
ev({"event": "UnderAttack", "Target": "You"}, ago=600)
check(not cockpitinfo.BOARD.has("threat"), "an attack 10 min old: no board item")
check(threatlive.facts() is None, "and facts() is None")

print("check_expiry_by_dashboard")
reset()
ev({"event": "UnderAttack", "Target": "You"}, ago=58)
check(cockpitinfo.BOARD.has("threat"), "an attack 58 s ago is on the board")
real = threatlive._clock
threatlive._clock = lambda: real() + 2.5          # the clock moves on, no sleeping
check(threatlive.dashboard({"Flags": 0}) is True, "Status.json after 60 s: the change is reported")
check(not cockpitinfo.BOARD.has("threat") and threatlive.facts() is None, "the item is gone")
check(threatlive.dashboard({"Flags": 0}) is False, "nothing changes the second time")
threatlive._clock = real

print("check_tasks_gets_threat")
reset()
cfg[state.CFG["flow_panel"]] = True
taskstrip.settings_changed()
ev(ATTACK)
nn = (taskstrip.RESULT or {}).get("nn") or []
check(bool(nn) and nn[0]["key"] == "threat", "the emergency list leads with the threat (%s)" % [x["key"] for x in nn])
cfg[state.CFG["flow_panel"]] = False
taskstrip.settings_changed()

print("check_close_and_resume_logged")
reset()
logs = []
real_info = threatlive.logger.info
threatlive.logger.info = lambda m, *a: logs.append(m % a)
base = time.time()
clock = [base]
threatlive._clock = lambda: clock[0]


def at(e, t):
    clock[0] = t
    threatlive.journal(e["event"], dict(e, timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))))


loc = {"event": "Location", "StarSystem": "Log Sys", "SystemSecurity": "$SYSTEM_SECURITY_low;"}
at(loc, base)
at({"event": "UnderAttack", "Target": "You"}, base + 1)                      # encounter A opens
at({"event": "FSDJump", "StarSystem": "Other"}, base + 5)                      # A closes
at({"event": "UnderAttack", "Target": "You"}, base + 400)                     # encounter B opens
at({"event": "ReceiveText", "Message": "x", "Channel": "npc"}, base + 470)     # B closes quietly
at({"event": "UnderAttack", "Target": "You"}, base + 500)                     # B rejoins
at({"event": "ReceiveText", "Message": "x", "Channel": "npc"}, base + 580)     # B closes again
closes = [m for m in logs if "closed" in m]
check(len(closes) == 3, "A closes once, B closes, resumes and closes again (%s)" % closes)
check(sum("resumes" in m for m in logs) == 1 and sum("opens" in m for m in logs) == 2,
      "19.12.2026: a rejoin is logged as such, not silent after the first close (%s)" % logs)
threatlive.logger.info = real_info
threatlive._clock = real

print("check_chat_does_not_rebuild")
reset()
cfg[state.CFG["flow_panel"]] = True
taskstrip.settings_changed()
asked = []
real_req = taskstrip.request
taskstrip.request = lambda: asked.append(1)
ev({"event": "ReceiveText", "Message": "hello", "Channel": "local", "From": "Bob"})
ev({"event": "ShipTargeted", "TargetLocked": True, "Ship": "vulture"})
check(not asked, "chat and a target lock outside an encounter: no rebuild")
ev(ATTACK)
check(len(asked) == 1, "an interdiction: one rebuild request (%d)" % len(asked))
taskstrip.request = real_req
cfg[state.CFG["flow_panel"]] = False
taskstrip.settings_changed()

print("check_dashboard_expiry_rebuilds")
reset()
cfg[state.CFG["flow_panel"]] = True
taskstrip.settings_changed()
ev(ATTACK)
check([x["key"] for x in (taskstrip.RESULT or {}).get("nn") or []][:1] == ["threat"], "the list leads with the threat")
built = []
real_req = taskstrip.request
taskstrip.request = lambda: built.append(1) or real_req()
threatlive._clock = lambda: real() + 61
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": 0})
check(len(built) == 1, "the quiet close asks for a rebuild (%d)" % len(built))
check(not [x for x in (taskstrip.RESULT or {}).get("nn") or [] if x["key"] == "threat"], "and the list ends empty")
taskstrip.request = real_req
threatlive._clock = real
cfg[state.CFG["flow_panel"]] = False
taskstrip.settings_changed()

print("check_gather_survives_threat_error")


def _boom(now=None):
    raise RuntimeError("attackers changed size during iteration")


real_facts = threatlive.facts
threatlive.facts = _boom
try:
    g = taskstrip.gather()
    ok = "threat" not in (g.get("alerts") or {})
except Exception as exc:
    ok = False
    print(exc)
threatlive.facts = real_facts
check(ok, "a failing threat snapshot on the worker: gather goes on without the threat")

print("check_journal_never_raises")
reset()
try:
    threatlive.journal("ReceiveText", {"Message": 5})
    threatlive.journal("UnderAttack", {})
    threatlive.journal("Interdicted", None)
    ok = True
except Exception as exc:
    ok = False
    print(exc)
check(ok, "malformed events never raise")

print("check_system_from_edmc (19.12.2026: EDMC started mid-session, the log said 'in None')")
reset()
threatlive.journal("UnderAttack", {"event": "UnderAttack", "Target": "You", "timestamp": stamp(5)},
                   "ICZ HW-W b1-4")
snap = threatlive.WATCH.snapshot()
check(snap["system"] == "ICZ HW-W b1-4" and snap["open"] and snap["open"]["system"] == "ICZ HW-W b1-4",
      "no jump seen yet: the encounter is in EDMC's system: %s" % (snap["open"] or {}).get("system"))
reset()
threatlive.journal("UnderAttack", {"event": "UnderAttack", "Target": "You", "timestamp": stamp(5)})
threatlive.WATCH.note_system("Late Sys")
check(threatlive.WATCH.snapshot()["open"]["system"] == "Late Sys", "an encounter opened without a system gets it")
reset()
threatlive.journal("FSDJump", dict(JUMP, timestamp=stamp(9)), "Stale Sys")
check(threatlive.WATCH.snapshot()["system"] == "Test Sys", "the journal's own jump wins over EDMC's name")
check(not threatlive.WATCH.note_system("Other") and not threatlive.WATCH.note_system(None),
      "once known, EDMC's name changes nothing")
reset()
load.journal_entry("Cmdr", False, "", "", {"event": "UnderAttack", "Target": "You", "timestamp": stamp(3)},
                   dict(STATE, SystemName="Hook Sys"))
check(threatlive.WATCH.snapshot()["system"] == "Hook Sys", "the EDMC hook hands its state's SystemName on")

print("J2 (5.6.0): a scan of our ship - a hint, a warning with stolen cargo aboard")
reset()
cockpitinfo.BOARD.drop("scan")
check(threatwarn.stolen_aboard({"Vessel": "SRV", "Inventory": []}) is None
      and threatwarn.stolen_aboard({"Vessel": "Ship"}) is None, "an SRV or a Cargo without its list says nothing")
threatlive.journal("Cargo", {"event": "Cargo", "Vessel": "Ship", "Count": 7, "Inventory": [
    {"Name": "gold", "Count": 4, "Stolen": 0}, {"Name": "slaves", "Count": 3, "Stolen": 3}], "timestamp": stamp(1)})
check(threatlive._cargo["stolen"] == 3, "the Cargo list: 3 t stolen")
changed = threatlive.journal("Scanned", {"event": "Scanned", "ScanType": "Cargo", "timestamp": stamp(2)})
got = [t for t, _ in cockpitinfo.BOARD.lines(time.time(), cockpitinfo.enabled_keys())]
check(not changed and any("CARGO SCAN" in t and "3 t stolen" in t for t in got)
      and not cockpitinfo.BOARD.has("threat"), "a cargo scan with stolen goods: a warning of its own: %s" % got)
check(all(len(t) <= situation.LINE_MAX for t, _ in threatwarn.scan_lines({"ScanType": "Cargo"}, 999)),
      "the lines fit the column")
threatlive.journal("Cargo", {"event": "Cargo", "Vessel": "Ship", "Count": 4, "Inventory": [
    {"Name": "gold", "Count": 4, "Stolen": 0}], "timestamp": stamp(3)})
check(threatwarn.scan_lines({"ScanType": "Cargo"}, threatlive._cargo["stolen"])
      == [("Cargo scan \u2013 nothing stolen aboard", "data")], "clean cargo: a plain note")
check(threatwarn.scan_lines({"ScanType": "Unknown"}, None) == [("You are being scanned (unknown)", "data")],
      "an unknown scan: a plain note")

print("RISK while mining (21.12.2026: 'in danger' in a ring, no attack in the journal)")
raised = []
real_risk, cockpitinfo._risk = cockpitinfo._risk, raised.append
cockpitinfo._danger = None
mine = state.ST.mine
mine.reset()
mine.feed({"event": "Loadout", "CargoCapacity": 322, "Modules": [{"Item": "hpt_mininglaser_fixed_small"}]})
mine.feed({"timestamp": stamp(), "event": "LaunchDrone", "Type": "Prospector"})
cockpitinfo.dashboard({"Flags": 1 << 22})
check(raised == [] and cockpitinfo._danger is None, "mining: the in-danger flag alone raises no RISK: %s" % raised)
cockpitinfo._on_risk_event({"event": "UnderAttack", "Target": "You"})
check(raised == ["under attack"], "mining: an attack still does: %s" % raised)
mine.reset()
cockpitinfo.dashboard({"Flags": 1 << 22})
check(raised[-1:] == ["in danger"], "no mining: the flag raises RISK: %s" % raised)
cockpitinfo._risk = real_risk
cockpitinfo._danger = None
print("fails = %d" % fails)
sys.exit(1 if fails else 0)
