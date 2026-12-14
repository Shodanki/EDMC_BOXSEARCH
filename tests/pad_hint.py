# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
B3, phase 2 (experimental) - where the granted landing pad lies, once, in the overlay and
the panel: starports by clock and row, carriers by size, side and row;
outposts and damaged lines stay quiet, and so does the switch when off. A
docking approach is also played through the EDMC hook (journal_replay).

    python tests/pad_hint.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
import journal_replay as jr  # noqa: E402
from SHBOXSEARCH import overlay, padhint, panel, state  # noqa: E402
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

    def __getattr__(self, name):          # every other overlay call: nothing
        return lambda *a, **k: None


def grant(pad, kind, name="Station", mid=1):
    return {"event": "DockingGranted", "LandingPad": pad, "StationType": kind, "StationName": name, "MarketID": mid}


print("the line")
T = padhint.hint_text
check(T(grant(23, "Orbis", "Jameson Memorial", 128666762)) == "Pad 23 · 11 o'clock, back", "Orbis pad 23")
check(T(grant(1, "Coriolis")) == "Pad 1 · 6 o'clock, front", "Coriolis pad 1")
check(T(grant(7, "FleetCarrier", "V2L-07J")) == "Pad 7 · large · fleet carrier, left, row 1 of 4", "carrier pad 7")
check(T(grant(9, "FleetCarrier", "V2L-07J")) == "Pad 9 · medium · fleet carrier, left, row 2 of 2", "carrier pad 9")
smalls = [T(grant(p, "FleetCarrier", "V2L-07J")).split(", ", 1)[1] for p in (13, 14, 15, 16)]
check(smalls == ["left, outer", "right, inner", "right, outer", "left, inner"], "small pads apart: %s" % smalls)
check(len({T(grant(p, "FleetCarrier", "V2L-07J")) for p in range(1, 17)}) == 16, "every carrier pad its own line")
check(T(grant(20, "FleetCarrier", "ABCD")) == "Pad 20 · large · squadron carrier, left deck, right, row 3 of 4",
      "squadron carrier pad 20")
check(T(grant(3, "SurfaceStation", "Trailblazer Dream", 129032183)).startswith("Pad 3 · large · colonisation ship"),
      "colonisation ship")
# 14.12.2026 (user: no reliable info when docking at an outpost or settlement): where the
# layout is not known, the number alone and that the position is not known
for st in ("Outpost", "CraterOutpost", "SurfaceStation", "OnFootSettlement", "MegaShip", None):
    check(T(grant(3, st, "Demolition Unlimited")) == "Pad 3 · position not known", "number alone at %r" % st)
for bad in (grant(17, "FleetCarrier", "V2L-07J"), grant("7", "Orbis"),
            grant(True, "Orbis"), grant(None, "Orbis"), {"event": "DockingGranted"}, grant(3, ["x"], 5, "?")):
    if T(bad) is not None:
        check(False, "quiet for %r" % bad)
check(True, "pads that do not exist and damaged lines: no line")

print("overlay and panel")
ST = state.ST
cfg = {}
plugin_pkg.use_settings(cfg)
status = []
panel._set_status = status.append
ST.overlay = FakeOverlay()
padhint.journal("DockingGranted", grant(23, "Orbis"))
check(len(ST.overlay.notes) == 1 and status == ["Pad 23 · 11 o'clock, back"], "once, in overlay and panel")
lines, secs = ST.overlay.notes[0]
check(lines == [("SHBOX · Pad 23 · 11 o'clock, back", overlay.COL["data"])] and secs == padhint.NOTICE_S,
      "one line for %d s" % padhint.NOTICE_S)
padhint.journal("DockingRequested", grant(23, "Orbis"))
padhint.journal("DockingGranted", grant(17, "FleetCarrier", "V2L-07J"))
check(len(ST.overlay.notes) == 1, "other events and pads that do not exist: quiet")
padhint.journal("DockingGranted", grant(2, "CraterOutpost"))
check(len(ST.overlay.notes) == 2 and ST.overlay.notes[-1][0][0][0] == "SHBOX · Pad 2 · position not known",
      "an outpost: the number in the overlay")
cfg[state.CFG["pad_hint"]] = False
padhint.journal("DockingGranted", grant(23, "Orbis"))
check(len(ST.overlay.notes) == 2, "switched off: quiet")
cfg[state.CFG["pad_hint"]] = True
ST.overlay = None
padhint.journal("DockingGranted", grant(7, "FleetCarrier", "V2L-07J"))
check(status[-1].startswith("Pad 7 · large"), "without an overlay: the panel alone")

print("an approach, played through the hook")
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
ST.db.set_commander("F1", "Cmdr")
ST.overlay = FakeOverlay()
status.clear()
APPROACH = jr.sequence([
    {"event": "SupercruiseExit", "StarSystem": "Shinrarta Dezhra", "SystemAddress": 3932277478106,
     "Body": "Jameson Memorial", "BodyID": 13, "BodyType": "Station"},
    {"dt": 40, "event": "DockingRequested", "MarketID": 128666762, "StationName": "Jameson Memorial",
     "StationType": "Orbis", "LandingPads": {"Small": 17, "Medium": 18, "Large": 9}},
    {"dt": 2, "event": "DockingGranted", "LandingPad": 23, "MarketID": 128666762,
     "StationName": "Jameson Memorial", "StationType": "Orbis"},
    {"dt": 50, "event": "Docked", "StationName": "Jameson Memorial", "StationType": "Orbis",
     "MarketID": 128666762, "StarSystem": "Shinrarta Dezhra", "SystemAddress": 3932277478106},
])
with jr.Trouble() as trouble:
    jr.play(APPROACH)
check(not trouble.found, "nothing went wrong on the way %s" % (trouble.found[:3] or ""))
check("Pad 23 · 11 o'clock, back" in status, "the pad, said through the hook")
check(sum(1 for n in ST.overlay.notes if "Pad 23" in n[0][0][0]) == 1, "once")

print("marked experimental (user 09.12.2026)")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


check('"landing pad (experimental): ' in read("prefs.py"), "the setting says experimental")
check('"pad (experimental) | %s"' in read("padhint.py"), "the log line says experimental")
check("**landing pad (experimental)**" in read("README.md") and "**Experimental:**" in read("README.md"),
      "the README says experimental")
check('t("LANDING PAD (experimental)")' in read("FIS", "web", "js", "views", "ship.js")
      and '"LANDING PAD (experimental)": "LANDEPLATZ (experimentell)"' in read("FIS", "web", "js", "i18n.js"),
      "the FIS frame says experimental, in English and German")
check("**LANDING PAD (experimental)**" in read("FIS", "README.md"), "the FIS README says experimental")

print("pad hint: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
