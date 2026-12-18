# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Threat warning (5.4): the live tracker follows threats with the plugin's Watch -
fed live, fed silently on prime(), absent without the plugin module."""

import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from fis import live
from fis.live import LiveTracker

from fis import flowdisplay
from fis.data import Database
from fis.server import App

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg


def setUpModule():
    """The plugin's pure modules (threatwarn) importable, whichever test runs first."""
    make_cfg(os.devnull, ".")


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pirate(t, symbol="$Pirate_StartInterdiction07;"):
    return {"timestamp": _iso(t), "event": "ReceiveText", "Channel": "npc",
            "From": "$npc_name_decorate:#name=Peter Fernow;", "From_Localised": "Peter Fernow",
            "Message": symbol, "Message_Localised": "Invented text"}


def _fight(t0):
    """The shape of a damaged-and-repaired fight, with invented names; times are t0 + offset."""
    return [
        {"timestamp": _iso(t0), "event": "FSDJump", "StarSystem": "Invented Gap",
         "SystemSecurity": "$SYSTEM_SECURITY_low;"},
        _pirate(t0 + 5),
        {"timestamp": _iso(t0 + 20), "event": "Interdicted", "Submitted": False,
         "Interdictor": "Peter Fernow", "IsPlayer": False},
        {"timestamp": _iso(t0 + 22), "event": "UnderAttack", "Target": "You"},
        {"timestamp": _iso(t0 + 25), "event": "HullDamage", "Health": 0.7, "PlayerPilot": True, "Fighter": False},
        {"timestamp": _iso(t0 + 40), "event": "UnderAttack", "Target": "You"},
        {"timestamp": _iso(t0 + 400), "event": "RepairAll", "Cost": 46350},
    ]


class TestThreat(unittest.TestCase):
    def test_live_feed(self):
        import threatwarn
        lt = fed_tracker()
        now = time.time()
        lt.feed(_pirate(now - 5))
        lt.feed({"timestamp": _iso(now - 4), "event": "UnderAttack", "Target": "You"})
        snap = lt.snapshot()["threat"]
        self.assertEqual(threatwarn.view(snap, now)["level"], 3)

    def test_prime_old_attack(self):
        import threatwarn
        tmp = tempfile.mkdtemp(prefix="fis-threat-")
        try:
            now = time.time()
            with open(os.path.join(tmp, "Journal.2026-12-10T180000.01.log"), "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(e) for e in _fight(now - 7200)) + "\n")
            lt = LiveTracker(tmp)
            q = lt.hub.subscribe()
            lt.prime()
            snap = lt.snapshot()["threat"]
            self.assertIsNone(threatwarn.view(snap, now))
            line = threatwarn.history(snap, now)[0]
            self.assertEqual(line["outcome"], "damaged")
            self.assertEqual(line["cost"], 46350)
            self.assertTrue(q.empty(), "priming publishes nothing")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _fight_file(self, tmp, now):
        path = os.path.join(tmp, "Journal.2026-12-10T180000.01.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e) for e in _fight(now - 7200)) + "\n")
        return path

    def test_rewrite_reread_keeps_history(self):
        import threatwarn
        tmp = tempfile.mkdtemp(prefix="fis-threat-")
        try:
            now = time.time()
            self._fight_file(tmp, now)
            lt = LiveTracker(tmp)
            lt.prime()
            before = threatwarn.history(lt.snapshot()["threat"], now)
            self.assertEqual(len(before), 1)
            with mock.patch.object(lt, "_rewritten", return_value=True):
                lt.poll_once()               # the game rewrote the journal: the same lines again
            self.assertEqual(threatwarn.history(lt.snapshot()["threat"], now), before)
            lt.feed(_pirate(now - 5))
            lt.feed({"timestamp": _iso(now - 4), "event": "UnderAttack", "Target": "You"})
            self.assertEqual(threatwarn.view(lt.snapshot()["threat"], now)["level"], 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_rewrite_with_loadgame_keeps_history(self):
        import threatwarn
        tmp = tempfile.mkdtemp(prefix="fis-threat-")
        try:
            now = time.time()
            t0 = now - 7200
            head = [{"timestamp": _iso(t0 - 30), "event": "Fileheader", "part": 1},
                    {"timestamp": _iso(t0 - 20), "event": "Commander", "Name": "A", "FID": "F1"},
                    {"timestamp": _iso(t0 - 10), "event": "LoadGame", "FID": "F1", "Commander": "A"}]
            path = os.path.join(tmp, "Journal.2026-12-10T180000.01.log")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(e) for e in head + _fight(t0)) + "\n")
            lt = LiveTracker(tmp)
            lt.poll_once()
            before = threatwarn.history(lt.snapshot()["threat"], now)
            self.assertEqual(len(before), 1)
            with mock.patch.object(lt, "_rewritten", return_value=True):
                lt.poll_once()               # the rewrite path: read again from the start
            self.assertEqual(threatwarn.history(lt.snapshot()["threat"], now), before)
            self.assertIsNone(lt._threat_mark)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_clock_step_back_still_warns(self):
        import threatwarn
        lt = LiveTracker(".")
        now = time.time()
        lt.feed({"timestamp": _iso(now - 3), "event": "Docked", "StationName": "Invented Port"})
        lt.feed(_pirate(now - 3600 - 2))
        lt.feed({"timestamp": _iso(now - 3600 - 1), "event": "UnderAttack", "Target": "You"})
        view = threatwarn.view(lt.snapshot()["threat"], now - 3600)
        self.assertEqual(view["level"], 3)

    def _loaded(self, fid):
        import threatwarn
        lt = LiveTracker(".")
        t0 = time.time() - 7200
        lt.feed({"timestamp": _iso(t0 - 10), "event": "LoadGame", "FID": "F1", "Commander": "A"})
        for e in _fight(t0):
            lt.feed(e)
        self.assertEqual(len(threatwarn.history(lt.snapshot()["threat"], time.time())), 1)
        lt.feed({"timestamp": _iso(t0 + 500), "event": "Loadout", "HullHealth": 0.5})
        lt.feed({"timestamp": _iso(t0 + 600), "event": "LoadGame", "FID": fid, "Commander": "B"})
        return lt.snapshot()["threat"]

    def test_other_commander_starts_fresh(self):
        import threatwarn
        snap = self._loaded("F2")
        self.assertEqual(threatwarn.history(snap, time.time()), [])
        self.assertIsNone(snap["hull"])

    def test_same_commander_keeps_history(self):
        import threatwarn
        snap = self._loaded("F1")
        self.assertEqual(len(threatwarn.history(snap, time.time())), 1)
        self.assertIsNone(snap["hull"])
        self.assertIsNone(snap["shields_up"])

    def test_no_plugin(self):
        with mock.patch.object(live, "_threat_watch", return_value=None):
            lt = LiveTracker(".")
            now = time.time()
            lt.feed(_pirate(now - 5))
            lt.feed({"timestamp": _iso(now - 4), "event": "UnderAttack", "Target": "You"})
            lt.feed_status({"event": "Status", "timestamp": _iso(now), "Flags": 8})
            self.assertIsNone(lt.threat)
            self.assertIsNone(lt.snapshot()["threat"])


def _snap(events, t0):
    """A threatwarn.Watch snapshot after `events` (each fed at its own timestamp)."""
    from fis.model import plugin
    w = plugin().threatwarn.Watch()
    for e in events:
        w.feed(e["event"], e, live.parse_ts(e["timestamp"]))
    return w.snapshot()


class TestThreatDisplay(unittest.TestCase):
    """Task 7: /api/display carries the threat as the NN list `threat` on the warning levels."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-threat-disp-")
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cls.cfg.displays = True
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _build(self, snap):
        base = self.app.live_state()
        with mock.patch.object(self.app, "live_state", lambda: dict(base, threat=snap)):
            return flowdisplay.build(self.app, {})

    @staticmethod
    def _nn(d):
        return next(p for p in d["pages"] if p["id"] == "nn")

    def _attack(self, now):
        return _snap([_pirate(now - 5), {"timestamp": _iso(now - 3), "event": "UnderAttack", "Target": "You"}], now)

    def test_display_level3(self):
        d = self._build(self._attack(time.time()))
        nn = self._nn(d)
        self.assertEqual(nn["causes"], [{"key": "threat", "level": 3}])
        self.assertEqual(nn["level"], 3)
        self.assertEqual(d["recommended"], "nn")
        self.assertIs(d["tasks"]["nn"][0]["items"][0].get("big"), True)

    def test_display_level2(self):
        now = time.time()
        d = self._build(_snap([_pirate(now - 5, "$Pirate_OnStartScanCargo08;")], now))
        nn = self._nn(d)
        self.assertEqual(nn["causes"], [{"key": "threat", "level": 2}])
        self.assertEqual(nn["level"], 2)

    def test_display_old_attack_nothing(self):
        """Review 3: an attack 2 h old (a primed journal) raises nothing on any page."""
        d = self._build(self._attack(time.time() - 7200))
        for p in d["pages"]:
            self.assertNotIn("threat", [c["key"] for c in p["causes"]], p["id"])
        self.assertEqual(d["tasks"]["nn"], [])

    def test_every_template_marked(self):
        """Each threatwarn.MSG text, the argument words and the reason parts are N_() in display.js."""
        from fis.model import plugin
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "web", "js", "views", "display.js")
        with open(path, encoding="utf-8") as fh:
            js = fh.read()
        words = list(plugin().threatwarn.MSG.values()) + ["NPC", "PLAYER", "THREAT"]
        missing = [m for m in words if "N_(%s)" % json.dumps(m, ensure_ascii=False) not in js]
        self.assertEqual(missing, [])

    def _fuel_build(self, hops, snap):
        """/api/display with the fuel fixture of test_flow's _calm_display (K11) and a threat snapshot."""
        base = self.app.live_state()
        here = base["system"]["name"]
        nav = [{"name": here, "id64": base["system"]["id64"], "pos": base["system"].get("pos"), "star_class": "T"}] + \
              [{"name": "Qux %d" % i, "id64": 900 + i, "pos": [float(i), 0.0, 0.0], "star_class": c}
               for i, c in enumerate(hops)]
        lv = dict(base, system=dict(base["system"], star_class="T"), navroute=nav, fuel={"main": 20.0},
                  jumps=[[50.0, 5.0]] * 5, ship=dict(base.get("ship") or {}, max_jump=50.0, fuel_capacity=32.0),
                  loadout={"event": "Loadout", "Ship": "quxship",
                           "Modules": [{"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}]},
                  target=dict(base.get("target") or {}, name=fx.NEXT, remaining_jumps=5), threat=snap)
        with mock.patch.object(self.app, "live_state", lambda: lv):
            return flowdisplay.build(self.app, {})

    def test_threat_with_fuel_cause(self):
        """A level-3 threat and a fuel level 2 together: the threat leads and the display recommends nn."""
        d = self._fuel_build(["T", "T", "T", "T", "T"], self._attack(time.time()))
        fuel = next(p for p in d["pages"] if p["id"] == "fuel")
        self.assertEqual(fuel["level"], 2)
        self.assertEqual(self._nn(d)["causes"][0], {"key": "threat", "level": 3})
        self.assertEqual(d["tasks"]["nn"][0]["key"], "threat")
        self.assertEqual((self._nn(d)["level"], d["recommended"]), (3, "nn"))

    def test_threat_with_calm_fuel(self):
        """A level-2 threat with a calm tank: the threat cause stands, the fuel page raises nothing."""
        now = time.time()
        d = self._fuel_build(["T", "K", "T", "T", "T"], _snap([_pirate(now - 5, "$Pirate_OnStartScanCargo08;")], now))
        self.assertEqual(self._nn(d)["causes"], [{"key": "threat", "level": 2}])
        self.assertEqual(next(p for p in d["pages"] if p["id"] == "fuel")["causes"], [])


class TestThreatHazards(unittest.TestCase):
    """Task 9: SHIP > HAZARD LOG gets one line per level-3 attack, with outcome and repair cost."""

    def setUp(self):
        from fis import fleet as fl
        self.tmp = tempfile.TemporaryDirectory()
        self.ar = fl.Archive(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _haz(self, snap, now):
        from fis import shipview
        live = {"threat": snap, "loadout": {"event": "Loadout", "Ship": "quxship", "Modules": []}}
        return shipview.build_shipstatus(live, self.ar, self.tmp.name, now=now)["hazards"]

    @staticmethod
    def _lines(h):
        return [i for i in h["items"] if i["kind"] == "Encounter"]

    def test_hazard_line_damaged(self):
        now = time.time()
        snap = _snap(_fight(now - 7200), now)
        base = self._haz(None, now)
        h = self._haz(snap, now)
        lines = self._lines(h)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["v"], {"by": "Peter Fernow", "player": False, "outcome": "damaged", "cost": 46350,
                                         "attackers": [{"name": "Peter Fernow", "kind": "npc"}]})
        self.assertEqual(lines[0]["level"], "warn")
        self.assertEqual(lines[0]["system"], "Invented Gap")
        self.assertEqual(h["counts"].get("warn", 0), base["counts"].get("warn", 0) + 1)

    def test_hazard_level2_no_line(self):
        now = time.time()
        t0 = now - 3600
        ev = []
        for i in range(6):
            nm = "Invented Pirate %d" % i
            for dt, sym in ((i * 0.5, "$Pirate_OnStartScanCargo08;"), (10 + i, "$Pirate_OnNoCargoFound02;")):
                e = _pirate(t0 + dt, sym)
                e["From"] = "$npc_name_decorate:#name=%s;" % nm
                e["From_Localised"] = nm
                ev.append(e)
        self.assertEqual(self._lines(self._haz(_snap(ev, now), now)), [])

    def test_hazard_destroyed(self):
        now = time.time()
        t0 = now - 7200
        ev = [_pirate(t0), {"timestamp": _iso(t0 + 5), "event": "Interdicted", "Submitted": False,
                            "Interdictor": "Peter Fernow", "IsPlayer": False},
              {"timestamp": _iso(t0 + 30), "event": "Died"}]
        lines = self._lines(self._haz(_snap(ev, now), now))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["level"], "danger")
        self.assertEqual(lines[0]["v"]["outcome"], "destroyed")
        self.assertIsNone(lines[0]["v"]["cost"])

    def test_hazard_won(self):
        """Log 16.12.: an attack without a name, closed quietly, then the bounty for the attacker - won, by its pilot."""
        now = time.time()
        t0 = now - 7200
        ev = [{"timestamp": _iso(t0), "event": "UnderAttack", "Target": "You"},
              {"timestamp": _iso(t0 + 86), "event": "Bounty", "PilotName": "$npc_name_decorate:#name=Errolyn;",
               "PilotName_Localised": "Errolyn", "Target": "empire_courier", "Target_Localised": "Imperial Courier",
               "TotalReward": 166550}]
        lines = self._lines(self._haz(_snap(ev, now), now))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["level"], "info")
        self.assertEqual((lines[0]["v"]["outcome"], lines[0]["v"]["by"]), ("won", "Errolyn"))
        self.assertEqual(lines[0]["v"]["attackers"], [{"name": "Errolyn", "kind": "npc"}])

    def test_hazard_line_kind_per_attacker(self):
        """F1: an NPC pirate and a player in one attack - each attacker with its own kind."""
        now = time.time()
        t0 = now - 7200
        ev = [_pirate(t0), {"timestamp": _iso(t0 + 5), "event": "Interdicted", "Submitted": False,
                            "Interdictor": "Cmdr Foo", "IsPlayer": True},
              {"timestamp": _iso(t0 + 8), "event": "UnderAttack", "Target": "You"}]
        lines = self._lines(self._haz(_snap(ev, now), now))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["v"]["attackers"], [{"name": "Peter Fernow", "kind": "npc"},
                                                      {"name": "Cmdr Foo", "kind": "player"}])
        self.assertEqual((lines[0]["v"]["by"], lines[0]["v"]["player"]), ("Peter Fernow, Cmdr Foo", True))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_ship_js_kind_per_name(self):
        """F1: HAZARD LOG renders "name (KIND)" per attacker; one attacker and none read as before."""
        from pathlib import Path
        from tests.test_displaypad import _node
        web = Path(__file__).resolve().parents[1] / "web" / "js" / "views"
        cases = [
            {"kind": "Encounter", "v": {"by": "Peter Fernow, Cmdr Foo", "player": True, "outcome": "escaped",
                                        "cost": None, "attackers": [{"name": "Peter Fernow", "kind": "npc"},
                                                                    {"name": "Cmdr Foo", "kind": "player"}]}},
            {"kind": "Encounter", "v": {"by": "Cmdr Foo, Lise Yarrow", "player": True, "outcome": "destroyed",
                                        "cost": None, "attackers": [{"name": "Cmdr Foo", "kind": "player"},
                                                                    {"name": "Lise Yarrow", "kind": None}]}},
            {"kind": "Encounter", "v": {"by": "Peter Fernow", "player": False, "outcome": "damaged", "cost": 46350,
                                        "attackers": [{"name": "Peter Fernow", "kind": "npc"}]}},
            {"kind": "Encounter", "v": {"by": "?", "player": False, "outcome": "escaped", "cost": None,
                                        "attackers": []}},
            {"kind": "Encounter", "v": {"by": "Errolyn", "player": False, "outcome": "won", "cost": None,
                                        "attackers": [{"name": "Errolyn", "kind": "npc"}]}},
            {"kind": "Encounter", "v": {"by": "Errolyn", "player": False, "outcome": "won", "cost": 5000,
                                        "attackers": [{"name": "Errolyn", "kind": "npc"}]}},
            {"kind": "Interdicted", "v": {"by": "Cmdr Foo", "player": True, "submitted": False}},
        ]
        out = json.loads(_node([web / "padmap.js", web / "ship.js"],
                               "const fmt = (v) => String(v);\n"
                               "export function __run(cs) { return cs.map((it) => t(HAZ[hazKey(it)] || it.kind, "
                               "hazArgs(it))); }", cases))
        self.assertEqual(out, ["Attack by Peter Fernow (NPC), Cmdr Foo (PLAYER): escaped",
                               "Attack by Cmdr Foo (PLAYER), Lise Yarrow (NPC): ship destroyed",
                               "Attack by Peter Fernow (NPC): damage · repair 46350 cr",
                               "Attack by ? (NPC): escaped",
                               "Attack by Errolyn (NPC): attacker destroyed",
                               "Attack by Errolyn (NPC): attacker destroyed · repair 5000 cr",
                               "interdicted by Cmdr Foo"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_display_big_only_when_true(self):
        """C-m8: only big === true makes an emergency line big."""
        from pathlib import Path
        from tests.test_displaypad import _node
        web = Path(__file__).resolve().parents[1] / "web" / "js" / "views"
        nn = {"level": "danger", "title": {"t": "UNDER ATTACK", "a": {}},
              "items": [{"t": "a", "a": {}, "big": True}, {"t": "b", "a": {}, "big": "yes"},
                        {"t": "c", "a": {}, "big": 1}, {"t": "d", "a": {}}]}
        out = json.loads(_node([web / "padmap.js", web / "display.js"],
                               "export function __run(cs) { return cs.map((nn) => nnBlock(nn)); }", [nn]))
        self.assertEqual([k["a"]["class"] for k in out[0]["k"][1:]],
                         ["disp-nn-item disp-nn-big", "disp-nn-item", "disp-nn-item", "disp-nn-item"])

    def test_ship_js_templates(self):
        """Each out_* template is used in ship.js and has a German entry."""
        from fis.model import plugin
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(base, "views", "ship.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(base, "i18n.js"), encoding="utf-8") as fh:
            i18n = fh.read()
        for k, text in plugin().threatwarn.MSG.items():
            if k.startswith("out_"):
                self.assertIn("N_(%s)" % json.dumps(text, ensure_ascii=False), js, k)
                self.assertIn(json.dumps(text, ensure_ascii=False) + ":", i18n, k)
        for key in ("EncounterEscaped", "EncounterDamaged", "EncounterRepaired", "EncounterDestroyed", "EncounterWon",
                    "EncounterWonRepaired"):
            self.assertIn(key, js)


if __name__ == "__main__":
    unittest.main()
