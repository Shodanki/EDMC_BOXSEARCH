# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3 (return points): pause a survey sphere and come back to it
(spherepause.py) - the panel's buttons.

* Pause keeps the sphere (centre, radius, mass codes, label, id) and stops
  the survey; Resume takes it up again unchanged; Stop while paused drops it.
* With a carrier, the carrier is the anchor of the pause.

    python tests/sphere_pause.py      (from the plugin folder)
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import cockpitinfo, overlay, panel, spherepause, state, uithread  # noqa: E402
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
    def __init__(self):
        self.shown = False

    def grid(self, **kw):
        self.shown = True

    def grid_remove(self):
        self.shown = False


class Button:
    def __init__(self):
        self.cfg = {}

    def config(self, **kw):
        self.cfg.update(kw)


class Client:
    """Records what the overlay sends."""

    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text, colour, x, y, ttl))

    def notices(self):
        return [s[1] for s in self.sent if s[0].startswith("shbox-notice-") and s[1]]


ST = state.ST
client = Client()
ST.overlay = overlay.CockpitOverlay(client=client)
cfg = {}
plugin_pkg.use_settings(cfg)
uithread._run_async = lambda fn, *a, label="", **kw: None      # no planning in this test
uithread._ui = lambda fn: fn()
statuses = []
panel._set_status = lambda txt: statuses.append(txt)
spherepause._btn, spherepause._v_line, spherepause._lbl_line = Button(), Var(), Label()
STATE = {"FID": "F42"}
CENTRE = (100.0, 0.0, 100.0)


def fresh():
    """A new database, no carrier, a running sphere of 50 ly at CENTRE."""
    ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
    ST.db.set_meta(CMDR_READY, "test")
    ST.carrier = None
    cockpitinfo.CARRIER = cockpitinfo.situation.CarrierWatch()
    spherepause._loaded_db = None
    spherepause._hint_armed = True
    spherepause._last_pos = None
    spherepause._dest_pos.clear()
    ST.active, ST.center, ST.radius, ST.start_system = True, CENTRE, 50.0, "Centre Sys"
    ST.sphere_id = ST.db.record_sphere(CENTRE, 50.0, "Centre Sys", "free")
    ST.db.save_survey(True, "Centre Sys", CENTRE, 50.0, [0, 1, 2, 3])
    client.sent.clear()
    statuses.clear()
    jump("Centre Sys", 1, CENTRE)


def ts(dt=0.0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + dt))


def ev(e):
    load.journal_entry("Cmdr", False, "", "", dict(e, timestamp=e.get("timestamp") or ts()), STATE)


def jump(name, id64, pos, event="FSDJump", **kw):
    ev(dict({"event": event, "StarSystem": name, "SystemAddress": id64, "StarPos": list(pos),
             "JumpDist": 10.0, "Population": 0}, **kw))


def own_carrier(name, id64, pos):
    """The own carrier parked at name (as CarrierLocation would leave it)."""
    ST.db.set_meta("carrier_market_id", "3700000001")
    ST.db.set_carrier(name, id64, pos, "ABC-123")
    ST.db.set_meta("carrier_updated", ts(-7200))      # seen there at the login, 2 h ago
    ST.carrier = ST.db.get_carrier()


INSIDE2 = ("Inside Two", 2, (120.0, 0.0, 100.0))
OUTSIDE = ("Far Away", 9, (400.0, 0.0, 100.0))
OUTSIDE2 = ("Further", 10, (500.0, 0.0, 100.0))

print("Pause and Resume through the panel's button")
fresh()
cfg[state.CFG["masscodes"]] = "0,1,2,3"
spherepause.on_button()
p = json.loads(ST.db.get_meta("sphere_paused"))
check(not ST.active and spherepause.paused() is not None, "paused: the survey stops")
check(p["center"] == list(CENTRE) and p["radius"] == 50.0 and p["label"] == "Centre Sys"
      and p["masscodes"] == [0, 1, 2, 3] and p["sphere_id"] == ST.sphere_id and p["anchor"] == "ship",
      "centre, radius, label, mass codes and id kept (%s)" % p)
check(not ST.db.load_survey()["active"], "the stored survey is no longer active (no restore at EDMC start)")
panel._refresh_buttons = lambda: None
spherepause.refresh_panel()
check(spherepause._btn.cfg.get("text") == "Resume", "the button reads Resume")
check(spherepause._lbl_line.shown and spherepause._v_line.get().startswith("PAUSED  Centre Sys r 50 ly"),
      "the paused line (%s)" % spherepause._v_line.get())
cfg[state.CFG["masscodes"]] = "4"                        # changed in the settings meanwhile
spherepause.on_button()
check(ST.active and ST.center == CENTRE and ST.radius == 50.0 and ST.start_system == "Centre Sys",
      "resumed with the old values, not re-centred")
check(cfg[state.CFG["masscodes"]] == "0,1,2,3", "the sphere's mass codes back")
check(spherepause.paused() is None and not ST.db.get_meta("sphere_paused"), "the pause is gone")
check(ST.db.load_survey()["active"] == 1, "the survey is stored as running again")
check(ST.sphere_id == p["sphere_id"], "the same sphere id")
spherepause.refresh_panel()
check(spherepause._btn.cfg.get("text") == "Pause" and not spherepause._lbl_line.shown, "button Pause, no line")

print("Stop while paused discards the pause")
spherepause.pause()
panel._on_start()
check(spherepause.paused() is None and not ST.active, "Stop: pause dropped, nothing running")
check(statuses[-1].startswith("paused sphere Centre Sys discarded"), statuses[-1])
check(not spherepause.pause(), "nothing running - nothing to pause")

print("Pure parts")
check(spherepause.inside(None, CENTRE, 50) is None, "unknown position: None")
check(spherepause.panel_line({"label": "X", "center": [0, 0, 0], "radius": 50.0}, (0, 0, 862)) ==
      "PAUSED  X r 50 ly · 812 ly away", "distance to the sphere's edge")

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
