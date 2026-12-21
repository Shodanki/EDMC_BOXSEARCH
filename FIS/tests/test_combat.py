# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""M8: combat mode from Status.json flags and journal events."""

import os
import time
import unittest
from datetime import datetime, timezone

from fis import combat
from fis.live import LiveTracker, parse_ts
from fis.model import build_ship, plugin

from tests.test_api import make_cfg

HP = 1 << combat.HARDPOINTS
NOW = 1_800_000_000.0


def setUpModule():
    """The plugin's pure modules (threatwarn) importable, whichever test runs first."""
    make_cfg(os.devnull, ".")


def _live(flags=0, hits=None):
    return {"status": {"flags": flags}, "combat_hits": hits or {}}


class TestCombat(unittest.TestCase):
    def test_quiet(self):
        self.assertEqual(combat.combat_state(_live(), NOW), {"level": None, "reasons": [], "until": None, "threat": None})

    def test_hardpoints_combat_hud(self):
        c = combat.combat_state(_live(HP, {"target": NOW - 10}), NOW)
        self.assertEqual((c["level"], c["reasons"], c["until"]),
                         ("combat", ["hardpoints", "combat_hud", "target"], NOW + 50))
        # a lock long ago is just hardpoints
        self.assertEqual(combat.combat_state(_live(HP, {"target": NOW - 100}), NOW)["reasons"],
                         ["hardpoints", "combat_hud"])

    def test_hardpoints_analysis_hud_is_only_ready(self):
        # the user's rule: hardpoints in analysis mode = ready, combat HUD = combat mode
        c = combat.combat_state(_live(HP | 1 << combat.ANALYSIS), NOW)
        self.assertEqual((c["level"], c["reasons"]), ("ready", ["hardpoints", "analysis_hud"]))
        # being shot at is combat whatever the HUD
        c = combat.combat_state(_live(HP | 1 << combat.ANALYSIS, {"attacked": NOW - 2}), NOW)
        self.assertEqual(c["level"], "alert")
        # analysis HUD without hardpoints: nothing
        self.assertIsNone(combat.combat_state(_live(1 << combat.ANALYSIS), NOW)["level"])

    def test_supercruise_scanner_is_no_hardpoints(self):
        # L1 (live flight 11.12.): the DSS selected in supercruise sets bit 6
        sc = 1 << combat.SUPERCRUISE
        self.assertIsNone(combat.combat_state(_live(HP | sc), NOW)["level"])
        self.assertIsNone(combat.combat_state(_live(HP | sc | 1 << combat.ANALYSIS), NOW)["level"])
        # danger in supercruise still counts
        c = combat.combat_state(_live(HP | sc | 1 << combat.DANGER), NOW)
        self.assertEqual((c["level"], c["reasons"]), ("alert", ["danger"]))

    def test_mining_is_no_combat(self):
        """21.12.2026: mining tools fire in either HUD mode - while the journal shows mining no COMBAT MODE or READY;
        a locked ship, an attack or a stale mining event still make it one."""
        hits = {}
        self.assertTrue(combat.note_event(hits, {"event": "LaunchDrone", "Type": "Collection"}, NOW - 20))
        self.assertFalse(combat.note_event(hits, {"event": "LaunchDrone", "Type": "Repair"}, NOW - 10))
        self.assertEqual(hits, {"mining": NOW - 20})
        c = combat.combat_state(_live(HP, {"mining": NOW - 20}), NOW)
        self.assertIsNone(c["level"])
        self.assertEqual(c["reasons"], ["hardpoints", "mining"])
        self.assertEqual(c["until"], NOW - 20 + combat.MINING_S)
        for ev in ("ProspectedAsteroid", "MiningRefined", "AsteroidCracked"):
            self.assertTrue(combat.note_event({}, {"event": ev}, NOW))
        self.assertEqual(combat.combat_state(_live(HP, {"mining": NOW - combat.MINING_S - 1}), NOW)["level"],
                         "combat")
        self.assertEqual(combat.combat_state(_live(HP, {"mining": NOW - 20, "target": NOW - 5}), NOW)["level"],
                         "combat")
        self.assertEqual(combat.combat_state(_live(HP, {"mining": NOW - 20, "attacked": NOW - 5}), NOW)["level"],
                         "alert")
        self.assertIsNone(combat.combat_state(_live(HP | 1 << combat.ANALYSIS, {"mining": NOW - 20}), NOW)["level"])

    def test_alert_and_decay(self):
        c = combat.combat_state(_live(0, {"attacked": NOW - 5, "shields_down": NOW - 20}), NOW)
        self.assertEqual((c["level"], c["reasons"], c["until"]), ("alert", ["attacked", "shields_down"], NOW + 25))
        self.assertIsNone(combat.combat_state(_live(0, {"attacked": NOW - 31}), NOW)["level"])
        self.assertEqual(combat.combat_state(_live(1 << combat.INTERDICTED), NOW)["level"], "alert")

    def test_docked_is_never_combat(self):
        flags = HP | 1 << combat.DOCKED | 1 << combat.DANGER
        self.assertIsNone(combat.combat_state(_live(flags, {"attacked": NOW - 1}), NOW)["level"])

    def test_events_through_the_live_tracker(self):
        lt = LiveTracker(".")
        lt._replaying = True              # no hub needed
        for e in ({"event": "UnderAttack", "Target": "Fighter", "timestamp": "2027-01-15T08:00:00Z"},
                  {"event": "HullDamage", "Health": 0.9, "PlayerPilot": True, "Fighter": False,
                   "timestamp": "2027-01-15T08:00:01Z"},
                  {"event": "ShipTargeted", "TargetLocked": True, "Ship": "anaconda",
                   "timestamp": "2027-01-15T08:00:02Z"}):
            lt.feed(e)
        hits = lt.snapshot()["combat_hits"]
        self.assertEqual(sorted(hits), ["hull_hit", "target"])       # the fighter's attack is not yours
        lt.feed({"event": "Docked", "StationName": "Test Port", "timestamp": "2027-01-15T08:05:00Z"})
        self.assertEqual(lt.snapshot()["combat_hits"], {})

    def test_authority_stop_is_no_fight(self):
        """19.12.2026: the System Defence Force stopped the ship for a cargo scan - no combat alert."""
        hits = {}
        stop = {"event": "Interdicted", "Submitted": True, "Interdictor": "$ShipName_Military_Independent;",
                "IsPlayer": False}
        self.assertFalse(combat.note_event(hits, stop, 100.0))
        self.assertNotIn("interdicted", hits)
        self.assertTrue(combat.note_event(hits, dict(stop, Interdictor="Pirate Pete"), 101.0))
        self.assertEqual(hits["interdicted"], 101.0)

    def test_build_ship_carries_it(self):
        self.assertEqual(build_ship(_live(HP))["combat"]["level"], "combat")
        self.assertEqual(build_ship(_live(HP | 1 << combat.ANALYSIS))["combat"]["level"], "ready")


if __name__ == "__main__":
    unittest.main()


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tw():
    """The plugin's threatwarn module (a stub config makes the plugin importable)."""
    make_cfg(os.devnull, ".")
    return plugin().threatwarn


def _snap(tw, events):
    w = tw.Watch()
    for e in events:
        w.feed(e["event"], e, parse_ts(e["timestamp"]))
    return w.snapshot()


def _pirate(t, symbol="$Pirate_StartInterdiction07;"):
    return {"timestamp": _iso(t), "event": "ReceiveText", "Channel": "npc",
            "From": "$npc_name_decorate:#name=Peter Fernow;", "From_Localised": "Peter Fernow",
            "Message": symbol, "Message_Localised": "x"}


class TestThreatStatus(unittest.TestCase):
    """Task 8 (5.4): the threat beside COMBAT in the status bar."""

    def setUp(self):
        self.tw = _tw()
        self.now = time.time()
        self.hit = self.now - 5
        self.attack = _snap(self.tw, [_pirate(self.now - 8), {
            "timestamp": _iso(self.hit), "event": "UnderAttack", "Target": "You"}])
        self.warn = _snap(self.tw, [_pirate(self.now - 5, "$Pirate_OnStartScanCargo08;")])

    def _state(self, snap, tw="default"):
        tw = self.tw if tw == "default" else tw
        return combat.combat_state({"status": {"flags": 0}, "threat": snap}, self.now, tw)

    def test_threat_raises_alert(self):
        c = self._state(self.attack)
        self.assertEqual(c["level"], "alert")
        self.assertIn("threat", c["reasons"])
        self.assertEqual(c["threat"]["level"], 3)
        last = self.attack["open"]["last"]
        self.assertEqual(c["until"], last + 60)

    def test_threat_level2_no_alert(self):
        c = self._state(self.warn)
        self.assertIsNone(c["level"])
        self.assertEqual(c["reasons"], [])
        self.assertEqual(c["threat"]["level"], 2)
        self.assertEqual(c["until"], self.warn["open"]["last"] + 60)

    def test_no_module(self):
        c = self._state(self.attack, tw=None)
        self.assertEqual(c, {"level": None, "reasons": [], "until": None, "threat": None})
        self.assertIsNone(combat.threat_view(None, {"threat": self.attack}, self.now))

    def test_never_raises(self):
        class Broken:
            @staticmethod
            def view(snap, now):
                raise ValueError("bad")
        self.assertIsNone(combat.threat_view(Broken, {"threat": {}}, self.now))

    def test_build_ship_carries_it(self):
        ship = build_ship({"status": {"flags": 0}, "threat": self.attack})
        self.assertEqual(ship["combat"]["level"], "alert")
        self.assertEqual(ship["combat"]["threat"]["level"], 3)

    def test_banner_markup(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
        with open(os.path.join(root, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with open(os.path.join(root, "js", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertRegex(html, r'id="threat-banner"[^>]*\bhidden\b')
        self.assertIn("c.threat", js)
        self.assertIn("threat-banner", js)
        self.assertIn("COMBAT_WHY", js)
