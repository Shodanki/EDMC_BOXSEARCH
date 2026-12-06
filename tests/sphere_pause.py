# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3 (return points): pause a survey sphere and come back to it
(spherepause.py) - journal events in, panel and overlay out.

* Pause keeps the sphere (centre, radius, mass codes, label, id) and stops
  the survey; Resume takes it up again unchanged; Stop while paused drops it.
* The return message: without a carrier the first system inside the
  sphere, with a carrier the carrier back inside (with you aboard, or alone
  after its departure) or the ship back to a carrier that stayed. Never
  resumed by itself.
* The control hint: out of the sphere by ship, carrier stays inside, no
  carrier jump announced - once, with the real state, again only after the
  ship was back inside.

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
    with ST.lock:                          # the plugin's own threads (fuel, odds) use the database too
        ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
        ST.db.set_meta(CMDR_READY, "test")
    ST.carrier = None
    cockpitinfo.CARRIER = cockpitinfo.situation.CarrierWatch()
    spherepause._loaded_db = None
    spherepause._hint_armed = True
    spherepause._last_pos = None
    spherepause._dest_pos.clear()
    ST.active, ST.center, ST.radius, ST.start_system = True, CENTRE, 50.0, "Centre Sys"
    with ST.lock:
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
    with ST.lock:
        ST.db.set_meta("carrier_market_id", "3700000001")
        ST.db.set_carrier(name, id64, pos, "ABC-123")
        ST.db.set_meta("carrier_updated", ts(-7200))      # seen there at the login, 2 h ago
        ST.carrier = ST.db.get_carrier()


def meta(k):
    with ST.lock:
        return ST.db.get_meta(k)


def survey_row():
    with ST.lock:
        return ST.db.load_survey()


INSIDE2 = ("Inside Two", 2, (120.0, 0.0, 100.0))
OUTSIDE = ("Far Away", 9, (400.0, 0.0, 100.0))
OUTSIDE2 = ("Further", 10, (500.0, 0.0, 100.0))

print("Pause and Resume through the panel's button")
fresh()
cfg[state.CFG["masscodes"]] = "0,1,2,3"
spherepause.on_button()
p = json.loads(meta("sphere_paused"))
check(not ST.active and spherepause.paused() is not None, "paused: the survey stops")
check(p["center"] == list(CENTRE) and p["radius"] == 50.0 and p["label"] == "Centre Sys"
      and p["masscodes"] == [0, 1, 2, 3] and p["sphere_id"] == ST.sphere_id and p["anchor"] == "ship",
      "centre, radius, label, mass codes and id kept (%s)" % p)
check(not survey_row()["active"], "the stored survey is no longer active (no restore at EDMC start)")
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
check(spherepause.paused() is None and not meta("sphere_paused"), "the pause is gone")
check(survey_row()["active"] == 1, "the survey is stored as running again")
check(ST.sphere_id == p["sphere_id"], "the same sphere id")
spherepause.refresh_panel()
check(spherepause._btn.cfg.get("text") == "Pause" and not spherepause._lbl_line.shown, "button Pause, no line")

print("Stop while paused discards the pause")
spherepause.pause()
panel._on_start()
check(spherepause.paused() is None and not ST.active, "Stop: pause dropped, nothing running")
check(statuses[-1].startswith("paused sphere Centre Sys discarded"), statuses[-1])
check(not spherepause.pause(), "nothing running - nothing to pause")

print("Return without a carrier: the first system inside the sphere")
fresh()
spherepause.pause()
jump(*OUTSIDE)
check(not client.notices(), "out of the sphere: no message, no hint (no carrier)")
jump(*OUTSIDE2)
jump(*INSIDE2)
check(client.notices() and "Paused sphere reached" in client.notices()[-1], "back inside: the message in the overlay")
check(statuses[-1] == spherepause.RETURN_TEXT, "... and in the panel")
check(not ST.active, "never resumed by itself")
check(spherepause.paused()["returned_via"] == "ship" and spherepause.paused()["returned_at"], "stored for the FIS")
n = len(client.notices())
jump("Inside Three", 3, (110.0, 5.0, 90.0))
check(len(client.notices()) == n, "a second system inside: no repeat")

print("Return with a carrier that stayed: the ship back to it")
fresh()
own_carrier("Centre Sys", 1, CENTRE)
spherepause.pause()
check(spherepause.paused()["anchor"] == "carrier" and spherepause.paused()["carrier_system_at_pause"] == "Centre Sys",
      "the carrier is the anchor")
jump(*OUTSIDE)
check(any("exploration paused · carrier stays at Centre Sys" in s for s in client.notices()),
      "control hint while paused (%s)" % client.notices())
client.sent.clear()
jump(*INSIDE2)
check(client.notices() and "Paused sphere reached" in client.notices()[-1], "ship back, carrier there: the message")
check(spherepause.paused()["returned_via"] == "ship", "via the ship")

print("Return with the carrier: it jumps back with you aboard")
fresh()
own_carrier("Centre Sys", 1, CENTRE)
spherepause.pause()
jump(*OUTSIDE, event="CarrierJump", MarketID=3700000001, StationName="ABC-123", StationType="FleetCarrier", Docked=True)
with ST.lock:
    ST.carrier = ST.db.get_carrier()
check(ST.carrier["system"] == "Far Away", "the carrier went with you (%s)" % ST.carrier["system"])
check(not client.notices(), "the carrier moved with you: no control hint")
jump(*INSIDE2, event="CarrierJump", MarketID=3700000001, StationName="ABC-123", StationType="FleetCarrier", Docked=True)
check(client.notices() and "Paused sphere reached" in client.notices()[-1], "carrier back inside: the message")
check(spherepause.paused()["returned_via"] == "carrier", "via the carrier")

print("Return with the carrier alone: its jump's departure has passed")
fresh()
own_carrier("Centre Sys", 1, CENTRE)
spherepause.pause()
ev({"event": "CarrierJumpRequest", "CarrierID": 3700000001, "SystemName": OUTSIDE[0], "SystemAddress": 9,
    "DepartureTime": ts(-3600), "timestamp": ts(-4500)})
jump(*OUTSIDE)                         # you went by ship; the carrier is out there too now
check(spherepause.paused()["carrier_in"] is False, "the carrier counts as out (departure passed)")
jump(*OUTSIDE2)
with ST.lock:
    ST.db.upsert(INSIDE2[0], *INSIDE2[2], id64=2)   # a system of the sphere, known to the plugin
ev({"event": "CarrierJumpRequest", "CarrierID": 3700000001, "SystemName": INSIDE2[0], "SystemAddress": 2,
    "DepartureTime": ts(-600), "timestamp": ts(-1500)})
ev({"event": "Music", "MusicTrack": "Exploration"})
check(client.notices() and "Paused sphere reached" in client.notices()[-1],
      "the carrier back inside without you: the message (%s)" % client.notices())

print("Control hint while the sphere runs")
fresh()
own_carrier("Inside Two", 2, INSIDE2[2])
jump(*OUTSIDE)
hints = [s for s in client.notices() if "Sphere left" in s]
check(len(hints) == 1 and "exploration still running · carrier stays at Inside Two" in hints[0], hints)
check(statuses[-1] == spherepause.hint_text(False, "Inside Two"), "... and in the panel status")
jump(*OUTSIDE2)
jump(*OUTSIDE)
check(len([s for s in client.notices() if "Sphere left" in s]) == 1, "only once while out")
jump(*INSIDE2)
jump(*OUTSIDE)
check(len([s for s in client.notices() if "Sphere left" in s]) == 2, "again after being back inside")
check(not any(s[1] for s in client.sent if s[0].startswith("shbox-notice-") and "?" in s[1] and "Resume" in s[1]),
      "no answer button anywhere (a line only)")

print("No control hint with a carrier jump announced")
fresh()
own_carrier("Inside Two", 2, INSIDE2[2])
ev({"event": "CarrierJumpRequest", "CarrierID": 3700000001, "SystemName": OUTSIDE[0], "SystemAddress": 9,
    "DepartureTime": ts(900)})
jump(*OUTSIDE)
check(not [s for s in client.notices() if "Sphere left" in s], "jump announced: no hint")
ev({"event": "CarrierJumpCancelled", "CarrierID": 3700000001})
jump(*INSIDE2)
jump(*OUTSIDE)
check([s for s in client.notices() if "Sphere left" in s], "cancelled: the hint again")

print("No control hint without a carrier, or with the carrier outside the sphere")
fresh()
jump(*OUTSIDE)
check(not client.notices(), "no carrier: nothing")
fresh()
own_carrier(*OUTSIDE2)
jump(*OUTSIDE)
check(not client.notices(), "carrier outside the sphere anyway: nothing")

print("The overlay holds the notice back while a game screen is in front")
fresh()
own_carrier("Inside Two", 2, INSIDE2[2])
ST.overlay.set_focus(6)                         # galaxy map
jump(*OUTSIDE)
check(not client.notices(), "held back behind the galaxy map")
ST.overlay.set_focus(0)
check([s for s in client.notices() if "Sphere left" in s], "drawn on the way back to the cockpit")
x, y = [s for s in client.sent if s[0] == "shbox-notice-0" and s[1]][-1][3:5]
check((x, y) == (16, 440 - 32), "left middle, above the state block (%s, %s)" % (x, y))

print("Pure parts")
check(spherepause.inside(None, CENTRE, 50) is None, "unknown position: None")
check(spherepause.returned({"anchor": "ship", "ship_in": True}, True, None) is None, "paused inside: no report")
check(spherepause.panel_line({"label": "X", "center": [0, 0, 0], "radius": 50.0}, (0, 0, 862)) ==
      "PAUSED  X r 50 ly · 812 ly away", "distance to the sphere's edge")

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
