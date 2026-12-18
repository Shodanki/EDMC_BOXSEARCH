# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
B3, phase 2 (experimental) - where the granted landing pad lies, in the overlay (on top of
the "still out" lines until you are down, 17.12.2026) and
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
    """Records the lead line of the state block (set_lead) - since 17.12.2026 the pad
    stays on screen until you are down; notices are recorded to show none is used."""
    def __init__(self):
        self.leads = []
        self.notes = []

    def set_lead(self, line, seconds=0):
        self.leads.append((line, seconds))

    def show_notice(self, lines, seconds=20):
        self.notes.append((lines, seconds))
        return True

    @property
    def lead(self):
        return self.leads[-1][0] if self.leads else None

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
for st in ("Outpost", "MegaShip", None):
    check(T(grant(3, st, "Demolition Unlimited")) == "Pad 3 · position not known", "number alone at %r" % st)
# 18.12.2026 (user): on the ground the approach leads - no "not known" line there
for st in ("CraterOutpost", "CraterPort", "SurfaceStation", "OnFootSettlement", "PlanetaryConstructionDepot"):
    check(T(grant(3, st, "Demolition Unlimited")) is None
          and padhint.surface_note(grant(3, st, "Demolition Unlimited")) == "Pad 3 · no fixed layout - the approach leads",
          "on the ground at %r: no overlay line, the panel says the approach leads" % st)
check(padhint.surface_note(grant(3, "SurfaceStation", "Trailblazer Dream", 129032183)) is None
      and padhint.surface_note(grant(3, "Outpost")) is None, "a colonisation ship's deck and an outpost: no note")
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
check(len(ST.overlay.leads) == 1 and status == ["Pad 23 · 11 o'clock, back"], "once, in overlay and panel")
line, secs = ST.overlay.leads[0]
check(line == ("SHBOX · Pad 23 · 11 o'clock, back", overlay.COL["data"]) and secs == padhint.HOLD_S,
      "the first line of the state block, held up to %d s" % padhint.HOLD_S)
check(ST.overlay.notes == [], "no short notice any more (17.12.2026: it was gone 15 s before touchdown)")
padhint.journal("DockingRequested", grant(23, "Orbis"))
padhint.journal("DockingGranted", grant(17, "FleetCarrier", "V2L-07J"))
check(len(ST.overlay.leads) == 1, "other events and pads that do not exist: quiet")
padhint.journal("DockingGranted", grant(2, "Outpost"))
check(ST.overlay.lead == ("SHBOX · Pad 2 · position not known", overlay.COL["data"]),
      "an outpost: the number in the overlay")
padhint.journal("DockingGranted", grant(23, "Orbis"))
padhint.journal("Docked", {"event": "Docked"})
n = len(ST.overlay.leads)
padhint.journal("DockingGranted", grant(2, "CraterOutpost"))
check(len(ST.overlay.leads) == n and ST.overlay.lead is None
      and status[-1] == "Pad 2 · no fixed layout - the approach leads",
      "18.12.: a crater outpost - no overlay line (the approach's pad block leads), the panel says so")
for ev in padhint.END_EVENTS:
    padhint.journal("DockingGranted", grant(23, "Orbis"))
    padhint.journal(ev, {"event": ev})
    check(ST.overlay.lead is None, "%s takes the pad line away" % ev)
n = len(ST.overlay.leads)
cfg[state.CFG["pad_hint"]] = False
padhint.journal("DockingGranted", grant(23, "Orbis"))
check(len(ST.overlay.leads) == n, "switched off: quiet")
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
check(sum(1 for ln, _s in ST.overlay.leads if ln and "Pad 23" in ln[0]) == 1, "once")
check(ST.overlay.lead is None, "docked: the pad line is gone")

print("the real overlay: the pad line heads the state block until it is taken away")


class Client:
    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text, y))

    def shown(self, group):
        last = {}
        for mid, text, y in self.sent:
            if mid.startswith("shbox-%s-" % group):
                last[mid] = (text, y)
        return [v for _k, v in sorted(last.items()) if v[0]]


c = Client()
ov = overlay.CockpitOverlay(client=c)
ov.enabled = True
FUEL = ("FUEL LOW ~5 JUMPS - REFUEL HERE", overlay.COL["warn"])
PAD = ("SHBOX · Pad 2 · position not known", overlay.COL["data"])
ov.show_state([FUEL], now=1000.0)
ov.set_lead(PAD, seconds=300, now=1001.0)
shown = c.shown("state")
check([t for t, _y in shown] == [PAD[0], FUEL[0]], "drawn at once: the pad first, the fuel line below")
check(shown[0][1] < shown[1][1], "the pad line above the fuel line")
check(c.shown("notice") == [], "nothing in the notice place")
ov.show_state([FUEL], now=1010.0)
check([t for t, _y in c.shown("state")] == [PAD[0], FUEL[0]], "the next Status keeps the pad on top")
ov.show_state([], now=1020.0)
check([t for t, _y in c.shown("state")] == [PAD[0]], "nothing else to say: the pad alone")
ov.show_state([FUEL], now=1302.0)
check([t for t, _y in c.shown("state")] == [FUEL[0]], "after its time the pad line goes by itself")
ov.set_lead(PAD, seconds=300, now=2000.0)
ov.set_lead(None, now=2010.0)
check([t for t, _y in c.shown("state")] == [FUEL[0]], "taken away: the fuel line alone again")
ov.set_lead(PAD, seconds=300, now=3000.0)
ov.set_focus(6)
ov.set_focus(0)
ov.show_state([FUEL], now=3005.0)
check([t for t, _y in c.shown("state")][:1] == [PAD[0]], "back from a game screen: the pad is still on top")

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
