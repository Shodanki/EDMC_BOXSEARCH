# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""19.12.2026 (war zone): in a fight TARGET shows the locked ship first, with its side in the conflict
(from the commander's own kill bonds in this system), a rough danger (threatwarn's attacker rule) and the
age of its scan - the game writes shield and hull only when the lock or the scan stage changes."""

import os
import types
import unittest

from fis import displaytarget as dt
from fis.live import LiveTracker, parse_ts
from fis.model import plugin
from tests.test_api import make_cfg

T0 = parse_ts("2026-12-19T08:30:00Z")


def setUpModule():
    """The plugin's pure modules (threatwarn) importable, whichever test runs first."""
    make_cfg(os.devnull, ".")


def _lock(**kw):
    st = {"ship": "Python Mk II", "ship_key": "python_nx", "rank": "Deadly", "faction": "Nova Paresa",
          "pilot_key": "$npc_name_decorate:#name=X;", "shield": 0.6, "hull": 1.0, "stage": 3, "ts": T0}
    st.update(kw)
    return st


def _live(**kw):
    live = {"system": {"name": "ICZ HW-W b1-4", "id64": 9467315365289}, "status": {}, "music": None,
            "side": {"system": "ICZ HW-W b1-4", "ally": "Amsitia Holdings", "enemy": "Nova Paresa", "ts": T0 - 60},
            "ship_target": _lock(), "combat_hits": {}}
    live.update(kw)
    return live


class TestLiveSide(unittest.TestCase):
    def test_bond_tells_the_side_in_this_system(self):
        lt = LiveTracker(".")
        lt.feed({"timestamp": "2026-12-19T08:00:00Z", "event": "FSDJump", "StarSystem": "ICZ HW-W b1-4",
                 "SystemAddress": 9467315365289, "StarPos": [21.2, -176.7, -0.7]})
        lt.feed({"timestamp": "2026-12-19T08:03:31Z", "event": "FactionKillBond", "Reward": 1039939,
                 "AwardingFaction": "Amsitia Holdings", "VictimFaction": "Nova Paresa"})
        side = lt.snapshot()["side"]
        self.assertEqual((side["system"], side["ally"], side["enemy"]),
                         ("ICZ HW-W b1-4", "Amsitia Holdings", "Nova Paresa"))
        self.assertEqual(lt.snapshot()["ship"]["fire_ts"], parse_ts("2026-12-19T08:03:31Z"), "a bond is a shot too")


class TestCombatZone(unittest.TestCase):
    """19.12.2026 (user: in a combat zone the cockpit displays change nothing by themselves): the drop
    into a combat zone counts as a fight until supercruise - also in the quiet minutes between waves."""

    DROP = {"timestamp": "2026-12-19T11:03:55Z", "event": "SupercruiseDestinationDrop",
            "Type": "$Warzone_PointRace_Low:#index=1;", "Type_Localised": "Conflict Zone [Low Intensity]",
            "Threat": 0}

    def test_drop_starts_supercruise_ends(self):
        lt = LiveTracker(".")
        self.assertEqual(lt.feed(self.DROP), "status")
        zone = lt.snapshot()["combat_zone"]
        self.assertEqual(zone["type"], "Conflict Zone [Low Intensity]")
        self.assertTrue(dt.in_combat(lt.snapshot(), parse_ts("2026-12-19T11:30:00Z")), "quiet minutes count too")
        lt.feed({"timestamp": "2026-12-19T11:09:41Z", "event": "SupercruiseEntry", "StarSystem": "ICZ HW-W b1-4",
                 "SystemAddress": 9467315365289})
        self.assertIsNone(lt.snapshot()["combat_zone"])

    def test_other_drops_are_no_zone(self):
        lt = LiveTracker(".")
        lt.feed(dict(self.DROP, Type="$USS_Type_Salvage;", Type_Localised="Degraded Emissions"))
        self.assertIsNone(lt.snapshot()["combat_zone"])
        self.assertFalse(dt.in_combat(lt.snapshot(), parse_ts("2026-12-19T11:30:00Z")))

    def test_death_ends_the_zone(self):
        lt = LiveTracker(".")
        lt.feed(self.DROP)
        lt.feed({"timestamp": "2026-12-19T11:05:00Z", "event": "Died"})
        self.assertIsNone(lt.snapshot()["combat_zone"])


class TestSideAndCombat(unittest.TestCase):
    def test_side_of(self):
        live = _live()
        self.assertEqual(dt.side_of(_lock(), live), "enemy")
        self.assertEqual(dt.side_of(_lock(faction="amsitia holdings"), live), "ally", "Frontier's case varies")
        self.assertIsNone(dt.side_of(_lock(faction="Pilots Federation"), live))
        live["system"] = {"name": "Muang"}
        self.assertIsNone(dt.side_of(_lock(), live), "the side of another system's conflict does not count")

    def test_in_combat(self):
        self.assertTrue(dt.in_combat(_live(music="Combat_Dogfight"), T0))
        self.assertFalse(dt.in_combat(_live(music="Exploration"), T0))
        self.assertTrue(dt.in_combat(_live(combat_hits={"attacked": T0 - 10}), T0), "shot at 10 s ago")
        self.assertFalse(dt.in_combat(_live(combat_hits={"attacked": T0 - 600}), T0))


class TestShipBlockInAFight(unittest.TestCase):
    def test_danger_side_and_age(self):
        tw = plugin().threatwarn
        b = dt.ship_block(_lock(), _live(), tw, T0 + 25)
        self.assertEqual(b["side"], "enemy")
        self.assertEqual(b["age_s"], 25)
        self.assertEqual(b["danger"]["level"], "high", "Deadly and a large ship")
        self.assertIn("why_rank", b["danger"]["why"])
        self.assertEqual(b["danger"]["args"][b["danger"]["why"].index("why_rank")], {"rank": "Deadly"})

    def test_without_the_plugin_no_danger(self):
        b = dt.ship_block(_lock(), _live(), None, T0)
        self.assertIsNone(b["danger"])
        self.assertEqual(b["side"], "enemy")

    def test_ship_named_when_the_game_does_not(self):
        """War zone 19.12.: python_nx came without Ship_Localised and showed as "Python Nx"."""
        self.assertEqual(dt.ship_block(_lock(ship="Python Nx"))["ship"], "Python Mk II")
        self.assertEqual(dt.ship_block(_lock(ship="Python Mk II"))["ship"], "Python Mk II")
        self.assertEqual(dt.ship_block(_lock(ship="Odd", ship_key="odd_ship"))["ship"], "Odd")

    def test_old_callers_unchanged(self):
        b = dt.ship_block(_lock())
        self.assertNotIn("danger", b)

    def test_fight_puts_the_ship_first(self):
        app = types.SimpleNamespace(archive=types.SimpleNamespace(events=lambda: [], rev=0), db=None,
                                    fid=lambda: None, cached=lambda k, sig, build: build(),
                                    model=types.SimpleNamespace(plugin=plugin))
        live = _live(target={"name": "Muang", "ts": T0 + 5}, music="Combat_Dogfight")
        page = dt.page_target(app, live, {"name": "Muang"})
        self.assertEqual(page["order"][0], "ship", "a newer jump target does not push the locked ship down in a fight")
        self.assertTrue(page["combat"])
        live["music"] = "Supercruise"
        page = dt.page_target(app, live, {"name": "Muang"})
        self.assertEqual(page["order"][0], "jump", "out of the fight: newest first again")
        self.assertFalse(page["combat"])


class TestTargetJs(unittest.TestCase):
    def test_display_words_side_danger_and_age(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "views", "display.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(root, "web", "js", "i18n.js"), encoding="utf-8") as f:
            i18n = f.read()
        for text in ("ENEMY", "ALLY – hold fire", "your shields down", "why: {w}", "scan {n}/3 · {s} s ago",
                     "shield and hull as of the scan {s} s ago"):
            self.assertIn('N_("%s")' % text if text in ("ENEMY", "ALLY – hold fire", "your shields down") else text, js)
            self.assertIn('"%s":' % text, i18n, "German for " + text)
        self.assertIn('sh.side === "ally" ? null : dangerLine', js, "no danger line for an ally")


if __name__ == "__main__":
    unittest.main()
