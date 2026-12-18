# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""KOMFORT (5.4.0): the calmer low-fuel warning in the FIS - the plugin's rule
(fuelsafe.scoop_ahead / calm) through the FIS's own data: the plotted route
(NavRoute.json), the current star (StartJump + FSDJump, else the database) and
the ship. A calm warning is dim, never calls up a display, and critical never
is calm."""

import os
import tempfile
import types
import unittest

from fis import flowdisplay, model
from fis.fuelsafety import scoop_ahead
from fis.live import LiveTracker

from . import fixtures as fx
from .test_api import make_cfg

SCOOP = {"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}
NO_SCOOP = {"event": "Loadout", "Ship": "quxship", "Modules": []}
WITH_SCOOP = {"event": "Loadout", "Ship": "quxship", "Modules": [SCOOP]}
LOW = 1 << 19          # Status.json flag LowFuel


def hop(name, cls, n):
    return {"name": name, "id64": n, "pos": [float(n), 0.0, 0.0], "star_class": cls}


def route(*classes):
    """A plotted route Qux 0 (the current system) ... with these star classes."""
    return [hop("Qux %d" % i, c, 100 + i) for i, c in enumerate(classes)]


def live(level=20.0, cls=None, nav=None, loadout=WITH_SCOOP):
    """5 t per full jump: 20 t -> 4 jumps (low), 9 t -> 1 (critical), 32 t -> 6 (fine)."""
    lv = {"system": {"name": "Qux 0", "id64": 100, "pos": [0.0, 0.0, 0.0], "star_class": cls},
          "ship": {"max_jump": 50.0, "fuel_capacity": 32.0}, "fuel": {"main": level},
          "jumps": [[50.0, 5.0]] * 5, "navroute": nav or []}
    if loadout is not None:
        lv["loadout"] = loadout
    return lv


class _Db:
    """What the star-class fallback reads: system_by_id64 -> a row with star_class."""
    def __init__(self, cls):
        self.cls = cls

    def system_by_id64(self, id64):
        return {"star_class": self.cls} if self.cls else None


class CalmBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-calm-")
        make_cfg(fx.make_db(os.path.join(cls.tmp, "db.sqlite")), cls.tmp)


class ScoopAheadTest(CalmBase):
    def test_route_shapes(self):
        # 4 jumps left: the current star and the next 3 hops count
        self.assertTrue(scoop_ahead(live(nav=route("T", "T", "K", "T", "T")), None))      # a K two hops on
        self.assertFalse(scoop_ahead(live(nav=route("T", "T", "T", "T", "T")), None))     # none within 3 hops
        self.assertIs(scoop_ahead(live(nav=route("T", "T", "T", "T", "K")), None), False)   # the 4th hop is too far
        self.assertIsNone(scoop_ahead(live(nav=route("T", "T")), None))                  # too short to tell
        self.assertIsNone(scoop_ahead(live(nav=[]), None))                               # no route, T star unknown
        self.assertTrue(scoop_ahead(live(cls="G", nav=[]), None))                        # a scoopable current star counts

    def test_current_system_counted_once_and_passed_route(self):
        # the route's first entry is the current system: its class is read once
        self.assertIs(scoop_ahead(live(nav=route("T", "T", "T", "T")), None), False)     # exactly 3 hops after it
        self.assertIsNone(scoop_ahead(live(nav=route("T", "T", "T")), None))             # one hop short: unknown
        # a route already passed (the current system is not on it) says nothing
        passed = [hop("Qux Old", "K", 900), hop("Qux Older", "K", 901)]
        self.assertIsNone(scoop_ahead(live(nav=passed), None))

    def test_scoop_classes(self):
        for c in "KGBFOAM":
            self.assertIs(scoop_ahead(live(nav=route("T", c, "T", "T", "T")), None), True)
        for c in ("DA", "MS", "S", "TTS", "N", "H", "L", "T"):
            self.assertIs(scoop_ahead(live(nav=route(c, c, c, c, c)), None), False)

    def test_database_gives_the_arrival_star(self):
        self.assertTrue(scoop_ahead(live(nav=[]), _Db("K")))
        self.assertIsNone(scoop_ahead(live(nav=[]), _Db("T")))
        self.assertIsNone(scoop_ahead(live(nav=[]), _Db(None)))
        # the live class wins over the database
        self.assertIsNone(scoop_ahead(live(cls="T", nav=[]), _Db("K")))
        self.assertIsNone(scoop_ahead(live(cls="T", nav=[]), _Db("T")))

    def test_no_fuel_data_or_failing_database(self):
        self.assertIsNone(scoop_ahead({"system": {}, "ship": {}}, None))
        bad = types.SimpleNamespace(system_by_id64=lambda i: 1 / 0)
        self.assertIsNone(scoop_ahead(live(nav=[]), bad))


class ArrivalStarTest(CalmBase):
    def _feed(self, *events):
        lt = LiveTracker(".")
        for e in events:
            lt.feed(dict({"timestamp": "2026-12-13T20:00:00Z"}, **e))
        return lt.snapshot()

    def test_start_jump_class_lands_on_the_fsd_jump(self):
        s = self._feed({"event": "StartJump", "JumpType": "Hyperspace", "StarSystem": "Qux 1",
                        "SystemAddress": 101, "StarClass": "K"},
                       {"event": "FSDJump", "StarSystem": "Qux 1", "SystemAddress": 101,
                        "StarPos": [1.0, 0.0, 0.0]})
        self.assertEqual(s["system"]["star_class"], "K")

    def test_another_address_or_event_takes_no_class(self):
        jump = {"event": "StartJump", "JumpType": "Hyperspace", "StarSystem": "Qux 2", "SystemAddress": 102,
                "StarClass": "G"}
        self.assertIsNone(self._feed(jump, {"event": "FSDJump", "StarSystem": "Qux 3", "SystemAddress": 103,
                                            "StarPos": [1.0, 0.0, 0.0]})["system"]["star_class"])
        self.assertIsNone(self._feed(jump, {"event": "Location", "StarSystem": "Qux 2", "SystemAddress": 102,
                                            "StarPos": [1.0, 0.0, 0.0]})["system"]["star_class"])
        self.assertIsNone(self._feed(dict(jump, JumpType="Supercruise"),
                                     {"event": "FSDJump", "StarSystem": "Qux 2", "SystemAddress": 102,
                                      "StarPos": [1.0, 0.0, 0.0]})["system"]["star_class"])

    def test_location_in_the_same_system_keeps_the_class(self):
        jump = {"event": "StartJump", "JumpType": "Hyperspace", "StarSystem": "Qux 1", "SystemAddress": 101,
                "StarClass": "K"}
        arrive = {"event": "FSDJump", "StarSystem": "Qux 1", "SystemAddress": 101, "StarPos": [1.0, 0.0, 0.0]}
        loc = {"event": "Location", "StarSystem": "Qux 1", "SystemAddress": 101, "StarPos": [1.0, 0.0, 0.0]}
        self.assertEqual(self._feed(jump, arrive, loc)["system"]["star_class"], "K")
        other = dict(loc, StarSystem="Qux 9", SystemAddress=109)
        self.assertIsNone(self._feed(jump, arrive, other)["system"]["star_class"])


class CalmWarningTest(CalmBase):
    def ship(self, **kw):
        return model.build_ship(live(**kw))["fuel"]

    def test_calm_with_a_scoop_star_ahead(self):
        f = self.ship(nav=route("T", "K", "T", "T", "T"))
        self.assertIs(f["calm"], True)
        self.assertEqual(f["jumps_left"], 4)
        self.assertIn("scoop star ahead", f["warning"])
        self.assertNotIn("KGBFOAM", f["warning"])

    def test_not_calm_without_one(self):
        f = self.ship(nav=route("T", "T", "T", "T", "T"))
        self.assertIs(f["calm"], False)
        self.assertIn("KGBFOAM", f["warning"])

    def test_critical_is_never_calm(self):
        f = self.ship(level=9.0, nav=route("K", "K", "K", "K"))
        self.assertEqual(f["jumps_left"], 1)
        self.assertIs(f["calm"], False)
        self.assertNotIn("scoop star ahead", f["warning"])

    def test_no_or_unknown_scoop_is_never_calm(self):
        nav = route("K", "K", "K", "K", "K")
        self.assertIs(self.ship(nav=nav, loadout=NO_SCOOP)["calm"], False)      # no scoop fitted
        self.assertIs(self.ship(nav=nav, loadout=None)["calm"], False)          # unknown

    def test_fine_tank_has_no_warning_and_no_calm(self):
        f = self.ship(level=32.0, nav=route("K", "K", "K", "K", "K"))
        self.assertIsNone(f["warning"])
        self.assertIs(f["calm"], False)

    def test_no_lookup_with_a_full_tank(self):
        from unittest import mock
        with mock.patch("fis.fuelsafety.scoop_ahead", side_effect=AssertionError("looked up")):
            f = self.ship(level=32.0, nav=route("K", "K", "K", "K", "K"))
            self.assertIs(f["calm"], False)
            self.assertIs(self.ship(level=9.0, nav=[])["calm"], False)         # critical: none either

    def test_prejump_fuel_facts_carry_calm(self):
        from fis import flowfacts
        jmp = {"name": "Qux Far", "remaining": 5, "star_class": "T"}
        fuel = {"jumps_left": 4, "capacity": 32.0, "pct": 60.0, "calm": True}
        self.assertIs(flowfacts.prejump(jmp, fuel, [], None, lambda c: False)["fuel"]["calm"], True)
        self.assertIs(flowfacts.prejump(jmp, dict(fuel, calm=False), [], None, lambda c: False)["fuel"].get("calm"), None)

    def test_computed_fresh(self):
        # the same ship, the route cleared: the answer follows at once
        self.assertIs(self.ship(nav=route("K", "K", "K", "K", "K"))["calm"], True)
        self.assertIs(self.ship(nav=[])["calm"], False)


class CalmPagesTest(CalmBase):
    def setUp(self):
        self.st = model.plugin().systasks

    def test_page_fuel_keeps_the_state_and_carries_calm(self):
        p = flowdisplay.page_fuel({"fuel": {"jumps_left": 4, "calm": True}})["fuel"]
        self.assertEqual((p["state"], p["calm"]), ("low", True))
        self.assertFalse(flowdisplay.page_fuel({"fuel": {"jumps_left": 4}})["fuel"]["calm"])

    def test_fuel_low_cause_is_not_raised_when_calm(self):
        page = flowdisplay.page_fuel({"fuel": {"jumps_left": 4, "calm": True}})
        self.assertFalse(flowdisplay.fuel_low(page))
        self.assertTrue(flowdisplay.fuel_low(flowdisplay.page_fuel({"fuel": {"jumps_left": 4}})))
        self.assertTrue(flowdisplay.fuel_low(flowdisplay.page_fuel({"fuel": {"jumps_left": 1, "calm": True}})))

    def test_alerts_facts_and_no_cause_level(self):
        app = types.SimpleNamespace(model=model, archive=None)
        lv = dict(live(nav=route("K", "K", "K", "K", "K")), status={"flags": LOW})
        ship = model.build_ship(lv)
        out = flowdisplay._alerts(app, lv, [], ship)
        self.assertIs(out["fuel"].get("calm"), True)
        res = self.st.build({"alerts": out}, 1000.0)
        self.assertEqual([x["level"] for x in res["nn"]], ["calm"])
        causes = self.st.page_causes(res, {"alerts": out}, None, flowdisplay.fuel_low(flowdisplay.page_fuel(ship)))
        self.assertEqual([c["level"] for c in causes["nn"] + causes["fuel"]], [0, 0])

    def test_alerts_stay_a_warning_when_not_calm(self):
        app = types.SimpleNamespace(model=model, archive=None)
        lv = dict(live(nav=route("T", "T", "T", "T", "T")), status={"flags": LOW})
        out = flowdisplay._alerts(app, lv, [], model.build_ship(lv))
        self.assertNotIn("calm", out["fuel"])
        self.assertEqual([x["level"] for x in self.st.build({"alerts": out}, 1000.0)["nn"]], ["warn"])

    def test_lines_say_it_quietly(self):
        page = flowdisplay.page_fuel({"fuel": {"main": 20.0, "capacity": 32, "jumps_left": 4, "calm": True}})
        ln = flowdisplay.lines(self.st, page)
        self.assertEqual(ln[-1]["text"], "Fuel low, a scoop star lies ahead")
        self.assertNotEqual(ln[-1]["state"], "warn")
        page = flowdisplay.page_fuel({"fuel": {"main": 20.0, "capacity": 32, "jumps_left": 4}})
        self.assertEqual(flowdisplay.lines(self.st, page)[-1]["state"], "warn")
        self.assertEqual(flowdisplay.lines(self.st, page)[-1]["text"], "Fuel low")


class TextsTest(unittest.TestCase):
    def test_new_texts_in_both_languages_and_views(self):
        from .test_i18n import german, used_keys
        key = "Fuel low - a scoop star lies ahead"
        self.assertIn(key, german())
        self.assertIn(key, used_keys())
        self.assertIn("Fuel low, a scoop star lies ahead", german())


if __name__ == "__main__":
    unittest.main()
