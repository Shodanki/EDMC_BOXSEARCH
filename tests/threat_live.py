# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 threat warning in the plugin (threatlive.py): journal events in, the
situation column and the task flow's emergency list out. Hidden while
threatwarn.SHOW is False. Journal replays must not raise a live warning,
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
    cockpitinfo.BOARD.drop("threat")


ATTACK = {"event": "Interdicted", "Submitted": False, "Interdictor": "Jon Olof", "IsPlayer": True, "CombatRank": 6}
JUMP = {"event": "FSDJump", "StarSystem": "Test Sys", "SystemAddress": 99, "StarPos": [1.0, 2.0, 3.0],
        "JumpDist": 12.5, "Population": 0}

ev({"event": "LoadGame", "Commander": "Cmdr", "FID": "F42"})
threatwarn.SHOW = True
try:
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

    print("check_hidden_while_off")
    reset()
    threatwarn.SHOW = False
    ev(ATTACK)
    check(not cockpitinfo.BOARD.has("threat"), "SHOW off: no threat item")
    check(threatlive.facts() is None, "SHOW off: facts() is None")
    threatwarn.SHOW = True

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
    time.sleep(2.2)
    check(threatlive.dashboard({"Flags": 0}) is True, "Status.json after 60 s: the change is reported")
    check(not cockpitinfo.BOARD.has("threat") and threatlive.facts() is None, "the item is gone")
    check(threatlive.dashboard({"Flags": 0}) is False, "nothing changes the second time")

    print("check_tasks_gets_threat")
    reset()
    cfg[state.CFG["flow_panel"]] = True
    taskstrip.settings_changed()
    ev(ATTACK)
    nn = (taskstrip.RESULT or {}).get("nn") or []
    check(bool(nn) and nn[0]["key"] == "threat", "the emergency list leads with the threat (%s)" % [x["key"] for x in nn])
    cfg[state.CFG["flow_panel"]] = False
    taskstrip.settings_changed()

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
finally:
    threatwarn.SHOW = False

print("fails = %d" % fails)
sys.exit(1 if fails else 0)
