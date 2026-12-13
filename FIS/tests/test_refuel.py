# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""NS6 (5.4.0): the QRH for a ship without a fuel scoop - the stations and
carriers with a fitting pad in reach (the plugin's refuel points, its stored
online answers, the FIS archive and the favourites' carriers), the fuel stop
at 2 jumps, the swapped QRH steps and the stranded rule.

The data copies the 10.12. Panther sequence (tests/fixture_1012.py of the
plugin): made-up names, a temp database, no user file."""

import calendar
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from fis import emergency as em
from fis import fuelsafety, model, nexthop
from fis.config import Config
from fis.data import Database
from fis.fuelsafety import fuel_safety
from tests import fixtures as fx

NOW = calendar.timegm((2026, 12, 10, 19, 0, 31))
HERE = [0.0, 0.0, 0.0]
PANTHER = {"event": "Loadout", "Ship": "panthermkii", "ShipID": 9, "UnladenMass": 1100.0, "MaxJumpRange": 44.1,
           "FuelCapacity": {"Main": 128.0, "Reserve": 1.11},
           "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5"},
                       {"Slot": "Slot01_Size8", "Item": "int_cargorack_size8_class1"}]}
SERVICES = ["dock", "autodock", "commodities", "refuel", "repair", "rearm"]


def _iso(ep):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ep))


# (market, station, type, system, id64, pos, largest pad, ts): ROCK, OUTPOST, CARRIER of the fixture
POINTS = [(3001, "Fixture Rock", "station", "Fixture A", 1001, (31.0, 0.0, 0.0), "L", NOW - 3 * 86400),
          (3002, "Fixture Post", "station", "Fixture B", 1002, (10.0, 0.0, 0.0), "M", NOW - 3 * 86400 + 60),
          (3003, "X1X-11X", "carrier", "Fixture C", 1003, (12.0, 0.0, 0.0), "L", NOW - 10 * 86400)]

FAVS = {"commanders": {"F1": {"favourites": {}, "markets": {}, "online": {
    "Y2Y-22Y": {"system": "Fixture E", "id64": 1005, "pos": [25.0, 0.0, 0.0], "ts": _iso(NOW - 2 * 86400),
                "access": "all", "services": ["refuel", "repair"], "checked": _iso(NOW - 86400)},
    "Z3Z-33Z": {"system": "Fixture F", "id64": 1006, "pos": [0.0, 20.0, 0.0], "ts": _iso(NOW - 2 * 86400),
                "access": "squadron", "services": ["refuel", "repair"], "checked": _iso(NOW - 86400)}}}}}


def _live(level=75.0, pos=HERE):
    """The Panther without a fuel scoop: 44 ly, 128 t, 14.4 t a full jump (level 75: 5 jumps, 30: 2)."""
    return {"system": {"name": "Fixture Here", "id64": 1000, "pos": list(pos)},
            "ship": {"max_jump": 44.0, "fuel_capacity": 128.0}, "fuel": {"main": level},
            "jumps": [[44.0, 14.4]] * 19, "loadout": PANTHER}


def _docked_evs(name, system, id64, pos, kind="Coriolis", pads=None, mid=None, services=SERVICES, ts=NOW - 3600):
    d = {"timestamp": _iso(ts), "event": "Docked", "StationName": name, "StationType": kind,
         "StarSystem": system, "SystemAddress": id64, "StationServices": list(services)}
    if pads is not None:
        d["LandingPads"] = pads
    if mid is not None:
        d["MarketID"] = mid
    return [{"timestamp": _iso(ts - 5), "event": "Location", "StarSystem": system, "SystemAddress": id64,
             "StarPos": list(pos)}, d]


EVS_PORT = _docked_evs("Archive Port", "Fixture Z", 1009, (5.0, 0.0, 0.0), pads={"Small": 4, "Medium": 4, "Large": 2},
                       mid=3009)


def _db(tmp, name, online=None, points=POINTS):
    path = fx.make_db(os.path.join(tmp, name))
    cx = sqlite3.connect(path)
    for mid, st, kind, system, id64, pos, pad, ts in points:
        cx.execute("INSERT INTO systems (name,id64,x,y,z,quality,visited,sources) VALUES (?,?,?,?,?,?,?,?)",
                   (system, id64, pos[0], pos[1], pos[2], 40, 1, "journal"))
        cx.execute("INSERT INTO refuel_points VALUES (?,?,?,?,?,?,?,?,?)",
                   (mid, st, kind, id64, system, pad, 1, json.dumps(SERVICES), ts))
    for row in online or []:
        cx.execute("INSERT INTO refuel_online VALUES (?,?,?,?,?,?,?)", row)
    cx.commit()
    cx.close()
    return Database(path)


def _own_db(tmp, name, docked_ts, now_pos):
    """The own carrier OWN-01X docked at "Old Spot" (12 ly from HERE) at
    `docked_ts`, now parked at `now_pos` in "New Spot" (sysdb.set_carrier's meta keys)."""
    db = _db(tmp, name)
    cx = sqlite3.connect(db.path)
    cx.execute("INSERT INTO systems (name,id64,x,y,z,quality,visited,sources) VALUES (?,?,?,?,?,?,?,?)",
               ("Old Spot", 2001, 12.0, 0.0, 0.0, 40, 1, "journal"))
    cx.execute("INSERT INTO refuel_points VALUES (?,?,?,?,?,?,?,?,?)",
               (9001, "OWN-01X", "carrier", 2001, "Old Spot", "L", 1, json.dumps(SERVICES), docked_ts))
    cx.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)",
                   [("carrier_pos", ",".join("%.5f" % c for c in now_pos)), ("carrier_callsign", "OWN-01X"),
                    ("carrier_system", "New Spot")])
    cx.commit()
    cx.close()
    return db


OWN_EVS = _docked_evs("OWN-01X", "Old Spot", 2001, (12.0, 0.0, 0.0), kind="FleetCarrier", mid=9001,
                      ts=NOW - 2 * 86400)


def _spansh_port(ts):
    return {"market_id": 4001, "name": "Spansh Port", "kind": "station", "system": "Fixture G", "id64": 1007,
            "x": 30.0, "y": 0.0, "z": 5.0, "pad": "L", "refuel": True, "services": ["refuel"], "ts": ts,
            "source": "Spansh", "access": None}


class TestQrhNoScoop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-refuel-")      # the open databases stay (Windows locks them)
        cls.db = _db(cls.tmp, "db.sqlite")

    def setUp(self):
        p = mock.patch.object(fuelsafety, "_now", lambda: float(NOW))
        p.start()
        self.addCleanup(p.stop)

    def test_fuel_safety_lists_refuel(self):
        fs = fuel_safety(self.db, _live())
        self.assertEqual((fs["level"], fs["jumps_left"]), ("low", 5))
        rf = fs["refuel"]
        self.assertEqual(rf["pad"], "L")
        self.assertEqual(rf["near"][0]["name"], "Fixture Rock")
        self.assertEqual(rf["near"][0]["system"], "Fixture A")
        self.assertEqual(rf["near"][0]["pad"], "L")
        self.assertEqual(set(rf["near"][0]), {"name", "system", "dist", "pad", "kind", "source", "age_s"})
        self.assertNotIn("Fixture Post", [p["name"] for p in rf["near"]])        # the outpost has no L pad
        self.assertNotIn("X1X-11X", [p["name"] for p in rf["near"]])             # the carrier is 10 days old
        self.assertLessEqual(len(rf["near"]), 10)
        self.assertIsNone(rf["online_checked"])
        self.assertIsNone(fs["stop"])                                            # 5 jumps: no stop yet

    def test_online_cache_with_age(self):
        """Nothing docked at in reach: the stored online answer, with the age
        of the answer (review M2: a station's data may be older)."""
        ts = NOW - 10800.0
        db = _db(self.tmp, "online.sqlite",
                 [("0:0:0", ts, 0.0, 0.0, 0.0, 250.0, json.dumps([_spansh_port(NOW - 36000.0)]))], points=())
        rf = fuel_safety(db, _live())["refuel"]
        sp = [p for p in rf["near"] if p["source"] == "Spansh"]
        self.assertEqual([p["name"] for p in sp], ["Spansh Port"])
        self.assertAlmostEqual(sp[0]["age_s"], 10800, delta=5)
        self.assertAlmostEqual(rf["online_checked"], ts, delta=1)
        ans = self._answer(rf)
        self.assertEqual(ans["text"], "Spansh Port in Fixture G 30 ly (L pad, Spansh 3 h ago)")

    def test_local_first(self):
        """Review M3, the plugin's order: the online answer only when nothing
        docked at (or a known carrier) is in reach - the rock at 31 ly wins over
        Spansh at 30.4, in the QRH and NEXT HOP alike."""
        ts = NOW - 10800.0
        db = _db(self.tmp, "online-local.sqlite",
                 [("0:0:0", ts, 0.0, 0.0, 0.0, 250.0, json.dumps([_spansh_port(ts)]))])
        rf = fuel_safety(db, _live())["refuel"]
        self.assertEqual(rf["near"][0]["name"], "Fixture Rock")
        self.assertEqual([p for p in rf["near"] if p["source"] == "Spansh"], [])
        live = _live(30.0)
        self.assertEqual(nexthop.build_nexthop(db, live)["fuel_stop"]["station"], "Fixture Rock")
        self.assertEqual(fuel_safety(db, live)["stop"]["station"], "Fixture Rock")

    def test_carrier_once_by_callsign(self):
        """Review M4: a carrier from the archive and the favourites is listed once (the journal's)."""
        evs = _docked_evs("Y2Y-22Y", "Fixture E", 1005, (25.0, 0.0, 0.0), kind="FleetCarrier", mid=6001,
                          ts=NOW - 86400)
        rf = fuel_safety(self.db, _live(), evs, FAVS)["refuel"]
        y2y = [p for p in rf["near"] if p["name"].upper() == "Y2Y-22Y"]
        self.assertEqual([p["source"] for p in y2y], ["journal"])

    def test_archive_points(self):
        rf = fuel_safety(self.db, _live(), EVS_PORT)["refuel"]
        self.assertEqual(rf["near"][0]["name"], "Archive Port")
        self.assertEqual(rf["near"][0]["source"], "journal")
        self.assertEqual([p["name"] for p in rf["near"]].count("Fixture Rock"), 1)

    def test_favourite_carrier(self):
        rf = fuel_safety(self.db, _live(), None, FAVS)["refuel"]
        self.assertEqual(rf["near"][0]["name"], "Y2Y-22Y")
        self.assertEqual(rf["near"][0]["kind"], "carrier")
        self.assertNotIn("Z3Z-33Z", [p["name"] for p in rf["near"]])             # squadron only

    def test_stop_at_two(self):
        fs = fuel_safety(self.db, _live(30.0))
        self.assertEqual(fs["jumps_left"], 2)
        stop = fs["stop"]
        self.assertEqual(stop["name"], "Fixture A")
        self.assertEqual(stop["station"], "Fixture Rock")
        self.assertEqual(stop["pad"], "L")
        self.assertIn("refuel", stop["reason"])

    def test_nexthop_same_points(self):
        live = _live(30.0)
        out = nexthop.build_nexthop(self.db, live, EVS_PORT, FAVS)
        self.assertEqual(out["fuel_stop"], fuel_safety(self.db, live, EVS_PORT, FAVS)["stop"])
        self.assertEqual(out["fuel_stop"]["station"], "Archive Port")          # known only from the archive

    def test_qrh_steps_swapped(self):
        fs = fuel_safety(self.db, _live())
        out = em.build({"ship": {"hull": 1.0}}, _live(), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
        lists = {x["key"]: x for x in out["lists"]}
        fuel = [s["id"] for s in lists["fuel"]["steps"]]
        self.assertEqual(fuel[:5], ["fuel.1", "fuel.2", "fuel.3n", "fuel.4n", "fuel.5"])
        stranded = [s["id"] for s in lists["stranded"]["steps"]]
        self.assertEqual(stranded, ["stranded.1", "stranded.2", "stranded.3n", "stranded.4n", "stranded.5",
                                    "stranded.6"])
        for key in ("fuel", "stranded"):
            for s in lists[key]["steps"]:
                self.assertNotIn("scoop", s["text"].lower(), s["id"])
        by = {s["id"]: s for s in lists["fuel"]["steps"]}
        self.assertEqual(by["fuel.3n"]["check"], "refuel")
        self.assertIsNone(by["fuel.4n"]["check"])
        self.assertEqual({s["id"]: s["check"] for s in lists["stranded"]["steps"]}["stranded.4n"], "synth")
        # with a scoop, the ids are unchanged
        out2 = em.build({"ship": {"hull": 1.0}}, _live(), dict(fs, scoop=True), PANTHER, [], {},
                        {"state": "bad", "text": "-"})
        for x in out2["lists"]:
            self.assertEqual([s[0] for s in em.STEPS[x["key"]]], [s["id"] for s in x["steps"]])

    def _answer(self, rf, scoop=False):
        fs = {"jumps_left": 3, "level": "low", "reach_ly": 132.0, "near": None, "scoop": scoop, "refuel": rf}
        out = em.build({"ship": {"hull": 1.0}}, _live(), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
        fuel = next(x for x in out["lists"] if x["key"] == "fuel")
        return {s["id"]: s for s in fuel["steps"]}["fuel.3n"]["answer"]

    def test_qrh_refuel_answer(self):
        rock = {"name": "Fixture Rock", "system": "Fixture A", "dist": 31.0, "pad": "L", "kind": "station",
                "source": "journal", "age_s": 3 * 86400}
        port = {"name": "Spansh Port", "system": "Fixture G", "dist": 30.41, "pad": "L", "kind": "station",
                "source": "Spansh", "age_s": 10800}
        self.assertEqual(self._answer({"pad": "L", "near": [rock], "online_checked": None}),
                         {"state": "ok", "text": "Fixture Rock in Fixture A 31 ly (L pad)"})
        self.assertEqual(self._answer({"pad": "L", "near": [port], "online_checked": NOW - 10800.0}),
                         {"state": "ok", "text": "Spansh Port in Fixture G 30 ly (L pad, Spansh 3 h ago)"})
        for pad in ("L", "M", "S"):
            self.assertEqual(self._answer({"pad": pad, "near": [], "online_checked": None}),
                             {"state": "bad", "text": "no station or carrier with an %s pad known in reach" % pad})
        self.assertEqual(self._answer({"pad": "L", "near": [], "online_checked": NOW - 7300.0}),
                         {"state": "bad", "text": "no fitting station in the online answer (Spansh, 2 h ago)"})

    def test_help_nearby_filters(self):
        evs = (_docked_evs("X9X-99X", "Carrier Sys", 7001, (3.0, 0.0, 0.0), kind="FleetCarrier", mid=5001)
               + _docked_evs("Repair Shack", "Shack Sys", 7002, (0.0, 40.0, 0.0), kind="Outpost",
                             services=["dock", "repair"])
               + _docked_evs("Far Port", "Far Sys", 7003, (0.0, 0.0, 90.0), mid=5003))
        h = em.help_nearby(evs, [0.0, 0.0, 0.0], None)
        self.assertEqual(h["station"], {"system": "Shack Sys", "ly": 40.0, "services": ["repair"]})
        self.assertEqual(set(h), {"carrier_ly", "station", "state", "text"})
        self.assertEqual(h["carrier_ly"], 3.0)
        self.assertEqual(h["text"], "carrier 3 ly · station in Shack Sys 40 ly (repair)")
        self.assertEqual(h["state"], "ok")
        # review M1: a Docked without a StationType counts as a station now (it is no carrier)
        untyped = _docked_evs("Untyped", "Untyped Sys", 7004, (0.0, 30.0, 0.0), kind=None)
        self.assertEqual(em.help_nearby(evs + untyped, [0.0, 0.0, 0.0], None)["station"]["system"], "Untyped Sys")
        # review M1: an older plugin folder (no refuel module) - the old reading of the journal
        with mock.patch.object(model.plugin(), "refuel", None):
            self.assertEqual(em.help_nearby(evs, [0.0, 0.0, 0.0], None), h)

    def test_rats_not_while_station_in_reach(self):
        fs = fuel_safety(self.db, _live(10.0))                 # one shorter jump of ~38 ly; the rock is at 31
        self.assertEqual(fs["jumps_left"], 0)
        out = em.build({"ship": {"hull": 1.0}}, _live(10.0), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
        self.assertFalse(out["stranded"])
        self.assertNotIn("rats", out)
        fs = fuel_safety(self.db, _live(5.0))                  # ~30 ly: nothing fitting in reach
        out = em.build({"ship": {"hull": 1.0}}, _live(5.0), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
        self.assertTrue(out["stranded"])
        self.assertIn("rats", out)

    def test_own_carrier_where_it_is_now(self):
        """I1: the own carrier counts where it is parked now, never at an old docking spot."""
        far = _own_db(self.tmp, "own-far.sqlite", NOW - 2 * 86400, (900.0, 0.0, 0.0))
        rf = fuel_safety(far, _live(), OWN_EVS)["refuel"]
        self.assertNotIn("OWN-01X", [p["name"] for p in rf["near"]])
        self.assertEqual(rf["near"][0]["name"], "Fixture Rock")
        near = _own_db(self.tmp, "own-near.sqlite", NOW - 10 * 86400, (20.0, 0.0, 0.0))
        rf = fuel_safety(near, _live(), OWN_EVS)["refuel"]
        own = [p for p in rf["near"] if p["name"] == "OWN-01X"]
        self.assertEqual(len(own), 1)                       # once, though in the database and the archive
        self.assertEqual((own[0]["system"], own[0]["dist"], own[0]["kind"]), ("New Spot", 20.0, "carrier"))
        self.assertEqual(rf["near"][0]["name"], "OWN-01X")  # 10 days old, but the own one: no stale rule

    def test_own_carrier_favourite_old_spot(self):
        """Final review I2: the own carrier's favourites entry (60 days old, access none) never counts."""
        far = _own_db(self.tmp, "own-fav.sqlite", NOW - 2 * 86400, (900.0, 0.0, 0.0))
        fav = {"commanders": {"F1": {"favourites": {}, "markets": {}, "online": {
            "OWN-01X": {"system": "Old Spot", "pos": [8.0, 0.0, 0.0], "ts": _iso(NOW - 60 * 86400),
                        "access": "none", "services": ["refuel"]}}}}}
        rf = fuel_safety(far, _live(), [], fav)["refuel"]
        self.assertNotIn("OWN-01X", [p["name"] for p in rf["near"]])
        self.assertEqual(rf["near"][0]["name"], "Fixture Rock")
        bare = _db(self.tmp, "own-fav-bare.sqlite")          # never docked at it: no refuel row, no own point
        cx = sqlite3.connect(bare.path)
        cx.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)",
                       [("carrier_pos", "900.0,0.0,0.0"), ("carrier_callsign", "OWN-01X")])
        cx.commit()
        cx.close()
        rf = fuel_safety(bare, _live(), [], fav)["refuel"]
        self.assertNotIn("OWN-01X", [p["name"] for p in rf["near"]])
        self.assertEqual(rf["near"][0]["name"], "Fixture Rock")

    def test_own_carrier_phantom_keeps_stranded(self):
        """I1: at 0 jumps an old docking spot of the own carrier does not hide the Fuel Rats card."""
        far = _own_db(self.tmp, "own-rats.sqlite", NOW - 2 * 86400, (900.0, 0.0, 0.0))
        fs = fuel_safety(far, _live(5.0), OWN_EVS)            # ~30 ly: only the old spot (12 ly) was in reach
        self.assertEqual(fs["refuel"]["near"], [])
        out = em.build({"ship": {"hull": 1.0}}, _live(5.0), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
        self.assertTrue(out["stranded"])
        self.assertIn("rats", out)

    def test_texts_in_both_languages(self):
        """The new step texts are in the SHIP view and every new text has German."""
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        with open(os.path.join(web, "views", "ship.js"), encoding="utf-8") as fh:
            ship = fh.read()
        for _sid, text, _check in em.STEPS_NO_SCOOP.values():
            self.assertIn('N_("%s")' % text, ship, text)
            self.assertIn('"%s":' % text, de, text)
        for key in ("{st} in {s} {d} ly ({p} pad)", "{st} in {s} {d} ly ({p} pad, Spansh {h} h ago)",
                    "no station or carrier with an {p} pad known in reach",
                    "no fitting station in the online answer (Spansh, {h} h ago)", "{p} pad"):
            self.assertIn('"%s":' % key, de, key)

    def test_old_plugin_degrades(self):
        with mock.patch.object(model.plugin(), "refuel", None):
            fs = fuel_safety(self.db, _live(30.0), EVS_PORT, FAVS)
            self.assertNotIn("refuel", fs)
            self.assertIsNone(fs["stop"])
            out = em.build({"ship": {"hull": 1.0}}, _live(30.0), fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
            fuel = next(x for x in out["lists"] if x["key"] == "fuel")
            self.assertEqual({s["id"]: s for s in fuel["steps"]}["fuel.3n"]["answer"]["text"], em.NO_SCOOP)


ROUTE = [("R%d" % i, (40.0 * i, 0.0, 0.0)) for i in range(1, 7)]
SCOOP = dict(PANTHER, Modules=PANTHER["Modules"] + [{"Slot": "Slot02_Size5", "Item": "int_fuelscoop_size5_class5"}])


def _route_live(level=75.0, loadout=PANTHER):
    """_live with a plotted route of 6 hops along ROUTE (NavRoute starts here)."""
    live = _live(level)
    live["loadout"] = loadout
    live["navroute"] = ([{"name": "Fixture Here", "id64": 1000, "star_class": "M", "pos": list(HERE)}]
                        + [{"name": n, "id64": 1100 + i, "star_class": "M", "pos": list(p)}
                           for i, (n, p) in enumerate(ROUTE)])
    return live


class TestRefuelOnlineSwitch(unittest.TestCase):
    """C-02 (5.4): the FIS follows the plugin's switch "fuel stops online"."""

    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-refuel-sw-")      # the open databases stay (Windows locks them)
        ts = NOW - 10800.0
        cls.db = _db(cls.tmp, "sw.sqlite",
                     [("0:0:0", ts, 0.0, 0.0, 0.0, 250.0, json.dumps([_spansh_port(NOW - 36000.0)]))], points=())

    def setUp(self):
        p = mock.patch.object(fuelsafety, "_now", lambda: float(NOW))
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(fuelsafety.use_settings, None)

    def _stored(self):
        rf = fuel_safety(self.db, _live())["refuel"]
        return [p["name"] for p in rf["near"] if p["source"] in ("online", "Spansh")]

    def test_switch_off_hides_stored_answers(self):
        rf = model.plugin().refuel
        for v in (False, "false", "0", 0):
            with self.subTest(value=v):
                fuelsafety.use_settings(lambda v=v: {"shboxsearch_refuel_online": v})
                self.assertEqual(fuelsafety._online(rf, self.db, HERE, float(NOW)), ([], None))
                self.assertEqual(self._stored(), [])

    def test_switch_on_or_unknown_as_before(self):
        rf = model.plugin().refuel
        for fn in (lambda: {"shboxsearch_refuel_online": True}, lambda: {}, lambda: None, None):
            with self.subTest(fn=fn):
                fuelsafety.use_settings(fn)
                points, checked = fuelsafety._online(rf, self.db, HERE, float(NOW))
                self.assertEqual(len(points), 1)
                self.assertAlmostEqual(checked, NOW - 10800.0, delta=1)
                self.assertEqual(self._stored(), ["Spansh Port"])

    def test_app_wires_the_settings(self):
        from fis.server import App
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.journal_dir = self.tmp
        App(cfg, db=self.db)
        self.assertEqual(fuelsafety._SETTINGS, cfg._plugin_settings)

    def test_docs_no_longer_say_the_fis_cannot_see_it(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for name in ("README.md", "CONTRIBUTING.md"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                text = f.read()
            for phrase in ("cannot see the switch", "cannot see that switch"):
                self.assertNotIn(phrase, text, name)


class TestRefuelRoute(unittest.TestCase):
    """NS6: the plotted route of a ship without a fuel scoop in the FIS -
    BRIEFING (fuel_route["refuel"]), the QRH step fuel.6n, the cockpit
    display's FUEL items, the README."""

    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-refuel-route-")
        cls.db = _db(cls.tmp, "db.sqlite")
        cls.empty = _db(cls.tmp, "empty.sqlite", points=())

    def setUp(self):
        p = mock.patch.object(fuelsafety, "_now", lambda: float(NOW))
        p.start()
        self.addCleanup(p.stop)

    def _k(self, live):
        """The critical jump as Task 4 computes it: the first jump that ends below 2 full jumps of fuel."""
        fs = model._fuel_state(live)
        c40 = fs.cost_of(40.0)
        return next(i for i in range(1, 7) if 75.0 - i * c40 < 2 * fs.full_jump_cost)

    def test_fuel_route_has_refuel_plan(self):
        live = _route_live()
        fr = model.fuel_route(live, self.db, [])
        rf = fr["refuel"]
        k = self._k(live)
        self.assertEqual(rf["critical"]["n"], k)
        self.assertEqual(rf["critical"]["idx"], k)                     # route index: here is 0, R1 is 1
        self.assertFalse(rf["ok"])
        s = rf["stops"][0]
        self.assertEqual((s["n"], s["idx"]), (1, 1))                   # beside R1 (route index 1)
        self.assertEqual((s["point"]["name"], s["point"]["system"], s["point"]["pad"]),
                         ("Fixture Rock", "Fixture A", "L"))
        self.assertEqual(set(s["point"]), set(fuelsafety.NEAR_KEYS))  # only what the browser shows
        self.assertEqual(s["detour_ly"], 18.0)
        self.assertFalse(rf["one_way"])
        # without points: one-way, the Fuel Rats
        rf = model.fuel_route(live, self.empty, [])["refuel"]
        self.assertTrue(rf["one_way"] and rf["rats"])
        self.assertEqual(rf["stops"], [])
        # an older plugin (no refuel module): the scoop plan as before, no "refuel"
        with mock.patch.object(model.plugin(), "refuel", None):
            self.assertNotIn("refuel", model.fuel_route(live, self.db, []))

    def test_fuel_route_scoop_unchanged(self):
        live = _route_live(loadout=SCOOP)
        old = model.fuel_route(live)
        fr = model.fuel_route(live, self.db, [])
        self.assertNotIn("refuel", fr)
        self.assertNotIn("refuel", old)
        self.assertEqual((fr["latest"], fr["stranded"]), (old["latest"], old["stranded"]))
        self.assertTrue(fr["scoop"])

    def _route_answer(self, route, scoop=False):
        fs = {"jumps_left": 5, "level": "low", "reach_ly": 220.0, "near": None, "scoop": scoop,
              "refuel": {"pad": "L", "near": [], "online_checked": None}}
        out = em.build({"ship": {"hull": 1.0}}, _live(), fs, PANTHER, [], {}, {"state": "bad", "text": "-"},
                       route=route)
        fuel = next(x for x in out["lists"] if x["key"] == "fuel")
        return fuel, {s["id"]: s for s in fuel["steps"]}

    def test_qrh_route_step(self):
        live = _route_live()
        k = self._k(live)
        fuel, by = self._route_answer(model.fuel_route(live, self.empty, [])["refuel"])
        self.assertEqual([s["id"] for s in fuel["steps"]], ["fuel.1", "fuel.2", "fuel.3n", "fuel.4n", "fuel.5",
                                                           "fuel.6n"])
        self.assertEqual(by["fuel.6n"]["check"], "route")
        ans = by["fuel.6n"]["answer"]
        self.assertEqual(ans["state"], "bad")
        self.assertEqual(ans["text"].split(" · ")[0], "ONE-WAY: fuel ends at jump %d" % k)
        self.assertEqual(ans["text"].split(" · ")[1], "No refuel stop known – the Fuel Rats help for free")
        _f, by = self._route_answer(None)
        self.assertEqual(by["fuel.6n"]["answer"], {"state": "open", "text": "no route plotted"})
        # a stop beside the route
        _f, by = self._route_answer(model.fuel_route(live, self.db, [])["refuel"])
        self.assertEqual(by["fuel.6n"]["answer"],
                         {"state": "ok", "text": "Refuel before jump 2: Fixture Rock, Fixture A, +18 ly detour, L pad"})
        # with a scoop: no route step
        fuel, _b = self._route_answer(None, scoop=True)
        self.assertNotIn("fuel.6n", [s["id"] for s in fuel["steps"]])

    def test_qrh_route_texts(self):
        """Every route answer, in the words the browser translates."""
        rock = {"name": "Fixture Rock", "system": "Fixture A", "dist": 31.0, "pad": "L", "kind": "station",
                "source": "journal", "age_s": 3 * 86400}
        port = dict(rock, name="Spansh Port", system="Fixture G", source="Spansh", age_s=10800)
        base = {"jumps": 6, "ok": False, "arrive_t": None, "jumps_left_end": None, "critical": {"n": 3, "idx": 3},
                "stops": [], "back": None, "one_way": False, "alt": None, "rats": False}
        cases = [
            (dict(base, ok=True, critical=None, arrive_t=52.4, jumps_left_end=3),
             ("ok", "Fuel enough – arrive with 52 t (3 jumps left)")),
            (dict(base, stops=[{"n": 1, "idx": 1, "point": port, "detour_ly": 18.0}]),
             ("ok", "Refuel before jump 2: Spansh Port, Fixture G, +18 ly detour, L pad · Spansh 3 h ago")),
            (dict(base, back=rock), ("ok", "Refuel first: Fixture Rock, Fixture A, 31 ly back")),
            (dict(base, one_way=True, alt=port),
             ("bad", "ONE-WAY: fuel ends at jump 3 · Best alternative: Spansh Port, Fixture G, 31 ly"
                     " · Spansh 3 h ago")),
        ]
        for route, (state, text) in cases:
            _f, by = self._route_answer(route)
            self.assertEqual(by["fuel.6n"]["answer"], {"state": state, "text": text})

    def test_route_texts_in_both_languages(self):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        with open(os.path.join(web, "views", "ship.js"), encoding="utf-8") as fh:
            ship = fh.read()
        with open(os.path.join(web, "views", "briefing.js"), encoding="utf-8") as fh:
            brief = fh.read()
        for _sid, text, _check in em.STEPS_NO_SCOOP_END["fuel"]:
            self.assertIn('N_("%s")' % text, ship, text)
            self.assertIn('"%s":' % text, de, text)
        for key in ("Fuel enough – arrive with {t} t ({n} jumps left)",
                    "Refuel before jump {k}: {station}, {system}, +{d} ly detour, {p} pad",
                    "Refuel first: {station}, {system}, {d} ly back", "ONE-WAY: fuel ends at jump {k}",
                    "Best alternative: {station}, {system}, {d} ly",
                    "No refuel stop known – the Fuel Rats help for free", "Spansh {h} h ago", "no route plotted"):
            self.assertIn('"%s":' % key, de, key)
            self.assertIn(key, ship + brief, key)

    def _display(self, db, live, **patch):
        """flowdisplay.build (the /api/display answer) with `db` and `live`."""
        from fis import flowdisplay
        from fis.server import App
        from tests.test_api import make_cfg
        cfg = make_cfg(db.path, self.tmp)
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        cfg.displays = True
        app = App(cfg, db=db)
        with mock.patch.object(app, "live_state", lambda: live), \
                mock.patch.object(app, "fuel_favourites", lambda: None), \
                mock.patch.object(flowdisplay, "_events", lambda a: []):
            for k, v in patch.items():
                stack = mock.patch.object(model.plugin(), k, v)
                stack.start()
                self.addCleanup(stack.stop)
            return flowdisplay.build(app, {}, float(NOW))

    @staticmethod
    def _fuel_items(d):
        nn = next(p for p in d["pages"] if p["id"] == "nn")["nn"]
        return [i.get("t") for x in nn if x["key"] == "fuel" for i in x["items"]]

    def test_display_fuel_refuel_item(self):
        d = self._display(self.db, _live(10.0))                    # 0 jumps; the rock at 31 ly is in reach
        self.assertIn("Refuel: {name} · {system} · {ly} ly", self._fuel_items(d))

    def test_display_no_refuel_no_crash(self):
        d = self._display(self.empty, _live(10.0))                 # near == []
        items = self._fuel_items(d)
        self.assertIn("No fuel scoop: refuel at a station or carrier", items)
        self.assertNotIn("Refuel: {name} · {system} · {ly} ly", items)
        d = self._display(self.db, _live(10.0), refuel=None)       # a plugin older than 5.4
        self.assertIn("No fuel scoop: refuel at a station or carrier", self._fuel_items(d))
        self.assertNotIn("No refuel stop known in reach", self._fuel_items(d))

    def test_display_says_none_in_reach(self):
        """Final review M7: searched and nothing in reach - the display says so, as the plugin's task flow does."""
        items = self._fuel_items(self._display(self.empty, _live(10.0)))
        self.assertIn("No refuel stop known in reach", items)
        self.assertIn("No fuel scoop: refuel at a station or carrier", items)

    def test_collect_route_step(self):
        """Review I2: emergency.collect computes the route plan and answers fuel.6n."""
        class Archive:
            def events(self):
                return []

            def current_loadout(self):
                return None

            def commander(self):
                return ("F1", "Cmdr Fixture")

        def fuel_steps(live):
            out = em.collect(self.db, Archive(), live, {"ship": {"hull": 1.0}}, None)
            return {s["id"]: s for s in next(x for x in out["lists"] if x["key"] == "fuel")["steps"]}
        by = fuel_steps(_route_live())
        self.assertEqual(by["fuel.6n"]["answer"],
                         {"state": "ok", "text": "Refuel before jump 2: Fixture Rock, Fixture A, +18 ly detour, L pad"})
        self.assertNotIn("fuel.6n", fuel_steps(_route_live(loadout=SCOOP)))

    def test_briefing_marks_refuel_stop(self):
        """Review I2: build_briefing passes db, evs and fav on; the navpoint beside the stop is marked."""
        b = model.build_briefing(self.db, _route_live(), evs=[], fav=None)
        self.assertIn("refuel", b["fuel_route"])
        marked = [p["n"] for p in b["navroute"] if p.get("refuel_stop")]
        self.assertEqual(marked, [1])

    def test_briefing_inputs_only_without_scoop(self):
        """Review I2: /api/briefing reads the archive and the favourites for a ship without a scoop only."""
        from types import SimpleNamespace
        from fis.server import Handler
        evs, fav = [{"event": "Docked"}], {"commanders": {}}
        app = SimpleNamespace(model=model, archive=SimpleNamespace(events=lambda: evs),
                              fuel_favourites=lambda: fav)
        h = SimpleNamespace(app=app)
        self.assertEqual(Handler._no_scoop_inputs(h, _route_live()), (evs, fav))
        self.assertEqual(Handler._no_scoop_inputs(h, _route_live(loadout=SCOOP)), (None, None))

    def test_nexthop_inputs_only_without_scoop(self):
        """Final review M8: /api/nexthop reads the archive and the favourites for a ship without a scoop only."""
        from types import SimpleNamespace
        from fis import nexthop as nh
        from fis.server import Handler
        reads, got = [], []
        evs, fav = [{"event": "Docked"}], {"commanders": {}}
        for loadout, want in ((SCOOP, (None, None)), (PANTHER, (evs, fav))):
            live = _route_live(loadout=loadout)
            app = SimpleNamespace(model=model, db=self.db, live_state=lambda live=live: live,
                                  archive=SimpleNamespace(events=lambda: reads.append("evs") or evs),
                                  fuel_favourites=lambda: reads.append("fav") or fav,
                                  _learn_marks=lambda: {}, permit_marked=lambda: None,
                                  archive_loading=lambda: False)      # loaded (final review 5.4)
            h = SimpleNamespace(app=app, _dead_end=lambda live: None, _json=lambda out: out,
                                _no_scoop_inputs=lambda live, h_app=app: Handler._no_scoop_inputs(
                                    SimpleNamespace(app=h_app), live))
            del reads[:], got[:]
            with mock.patch.object(nh, "build_nexthop", lambda db, live, e=None, f=None, **kw: got.append((e, f)) or {}):
                Handler._get_nexthop(h, {})
            self.assertEqual(got, [want], loadout["Ship"])
            self.assertEqual(reads, [] if want == (None, None) else ["evs", "fav"], loadout["Ship"])

    def test_no_plan_off_the_route(self):
        """Review M3: while the current system is not on the plotted route, no refuel plan."""
        live = _route_live()
        live["system"] = dict(live["system"], name="Fixture Elsewhere", pos=[0.0, 100.0, 0.0])
        fr = model.fuel_route(live, self.db, [])
        self.assertNotIn("refuel", fr or {})

    def test_qrh_route_why_none(self):
        """Review M4: without a plan the answer says why."""
        def answer(live):
            fs = {"jumps_left": 5, "level": "low", "reach_ly": 220.0, "near": None, "scoop": False,
                  "refuel": {"pad": "L", "near": [], "online_checked": None}}
            out = em.build({"ship": {"hull": 1.0}}, live, fs, PANTHER, [], {}, {"state": "bad", "text": "-"})
            fuel = next(x for x in out["lists"] if x["key"] == "fuel")
            return {s["id"]: s for s in fuel["steps"]}["fuel.6n"]["answer"]
        self.assertEqual(answer(_live()), {"state": "open", "text": "no route plotted"})
        one = _route_live()
        one["navroute"] = one["navroute"][:2]
        self.assertEqual(answer(one), {"state": "open", "text": "no route of 2 or more jumps ahead"})
        off = _route_live()
        off["system"] = dict(off["system"], name="Fixture Elsewhere")
        self.assertEqual(answer(off), {"state": "open", "text": "not on the plotted route"})
        self.assertEqual(answer(_route_live()), {"state": "open", "text": "no fuel curve yet"})
        with mock.patch.object(model.plugin(), "refuel", None):
            self.assertEqual(answer(_route_live()), {"state": "open", "text": "no route plan (plugin older than 5.4)"})
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        with open(os.path.join(web, "views", "ship.js"), encoding="utf-8") as fh:
            ship = fh.read()
        for key in ("no route of 2 or more jumps ahead", "not on the plotted route", "no fuel curve yet",
                    "no route plan (plugin older than 5.4)"):
            self.assertIn('"%s":' % key, de, key)
            self.assertIn('N_("%s")' % key, ship, key)

    def test_route_de_uses_ly(self):
        """Review M5: the German QRH route answers say "ly", as step 3n does."""
        from tests.test_i18n import german
        de = german()
        for key in ("Refuel before jump {k}: {station}, {system}, +{d} ly detour, {p} pad",
                    "Refuel first: {station}, {system}, {d} ly back", "Best alternative: {station}, {system}, {d} ly"):
            self.assertIn(" ly", de[key], key)
            self.assertNotIn("Lj", de[key], key)

    def test_readme_route_point_dist(self):
        """Review M6: FIS/README says where a stop's dist is measured from."""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            self.assertIn("`point.dist` is measured from that stop's route point", " ".join(fh.read().split()))

    def test_readme_54_refuel(self):
        with open(os.path.join(fx.PLUGIN_DIR, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        part = text.split("## What changed in 5.4", 1)[1].split("\n## ", 1)[0]
        self.assertIn("without a fuel scoop", part)
        self.assertIn("Spansh", part)
        self.assertIn("ONE-WAY", part)


# final review M12: the QRH answers through ship.js's qrhAnswer, in Node, EN and DE
QRH_RUN = r"""
import fs from "node:fs";
const [i18nPath, shipPath, texts] = JSON.parse(process.argv[1]);
const i18n = fs.readFileSync(i18nPath, "utf8").replace(/^export /gm, "");
const ship = fs.readFileSync(shipPath, "utf8");
const a = ship.indexOf("const QRH_PAT = [");
const f = ship.indexOf("function qrhAnswer(");
const b = ship.indexOf(String.fromCharCode(10) + "}" + String.fromCharCode(10), f);
const qrh = ship.slice(a, b + 3).replace(/^const QRH_MARK.*$/m, "");
const src = i18n + String.fromCharCode(10) + qrh + String.fromCharCode(10)
  + "export function __lang(l) { current = l; }" + String.fromCharCode(10)
  + "export function __matched(s) { return s.split(' · ').every((p) => QRH_PAT.some(([re]) => re.test(p))"
  + " || QRH_FIXED.includes(p)); }" + String.fromCharCode(10) + "export { qrhAnswer };";
const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const out = { matched: texts.map((x) => m.__matched(x)) };
for (const l of ["en", "de"]) { m.__lang(l); out[l] = texts.map((x) => m.qrhAnswer(x)); }
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestQrhAnswersInBrowser(unittest.TestCase):
    """Final review M12: the emergency answers of a ship without a fuel scoop -
    a Spansh station, "Refuel first", ONE-WAY with the best alternative and
    the no-fit forms - are worded by ship.js (qrhAnswer / QRH_PAT) in
    English and German; none falls through untranslated."""

    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()

    def setUp(self):
        p = mock.patch.object(fuelsafety, "_now", lambda: float(NOW))
        p.start()
        self.addCleanup(p.stop)

    def _texts(self):
        rock = {"name": "Fixture Rock", "system": "Fixture A", "dist": 31.0, "pad": "L", "kind": "station",
                "source": "journal", "age_s": 3 * 86400}
        port = dict(rock, name="Spansh Port", system="Fixture G", dist=30.41, source="Spansh", age_s=10800)
        texts = [TestQrhNoScoop._answer(None, {"pad": "L", "near": [port], "online_checked": NOW - 10800.0})["text"],
                 TestQrhNoScoop._answer(None, {"pad": "L", "near": [rock], "online_checked": None})["text"],
                 TestQrhNoScoop._answer(None, {"pad": "M", "near": [], "online_checked": None})["text"],
                 TestQrhNoScoop._answer(None, {"pad": "L", "near": [], "online_checked": NOW - 7300.0})["text"]]
        base = {"jumps": 6, "ok": False, "arrive_t": None, "jumps_left_end": None, "critical": {"n": 3, "idx": 3},
                "stops": [], "back": None, "one_way": False, "alt": None, "rats": False}
        for route in (dict(base, ok=True, critical=None, arrive_t=52.4, jumps_left_end=3),
                      dict(base, stops=[{"n": 1, "idx": 1, "point": port, "detour_ly": 18.0}]),
                      dict(base, back=rock), dict(base, one_way=True, alt=port),
                      dict(base, one_way=True, rats=True)):
            _f, by = TestRefuelRoute._route_answer(None, route)
            texts.append(by["fuel.6n"]["answer"]["text"])
        return texts

    def test_qrh_answers_en_de(self):
        texts = self._texts()
        self.assertEqual(texts[0], "Spansh Port in Fixture G 30 ly (L pad, Spansh 3 h ago)")
        self.assertIn("Refuel first: Fixture Rock, Fixture A, 31 ly back", texts)
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        arg = json.dumps([os.path.join(web, "i18n.js"), os.path.join(web, "views", "ship.js"), texts])
        r = subprocess.run(["node", "--input-type=module", "-e", QRH_RUN, arg], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got["matched"], [True] * len(texts), texts)     # every part has its pattern
        self.assertEqual(got["en"], texts)                                # English: the server's words
        de = dict(zip(texts, got["de"]))
        self.assertEqual(de[texts[0]], "Spansh Port in Fixture G 30 ly (L-Pad, Spansh vor 3 h)")
        self.assertEqual(de[texts[2]], "keine Station und kein Träger mit M-Pad in Reichweite bekannt")
        self.assertEqual(de[texts[3]], "keine passende Station in der Online-Antwort (Spansh, vor 2 h)")
        self.assertEqual(de["Refuel first: Fixture Rock, Fixture A, 31 ly back"],
                         "Erst tanken: Fixture Rock, Fixture A, 31 ly zurück")
        one_way = next(x for x in texts if x.startswith("ONE-WAY") and "Best alternative" in x)
        self.assertEqual(de[one_way], "EINBAHNSTRASSE: Treibstoff endet bei Sprung 3 · Beste Alternative: "
                                      "Spansh Port, Fixture G, 30 ly · Spansh vor 3 h")
        rats = next(x for x in texts if x.startswith("ONE-WAY") and "Fuel Rats" in x)
        self.assertEqual(de[rats], "EINBAHNSTRASSE: Treibstoff endet bei Sprung 3 · "
                                   "Kein Tankstopp bekannt – die Fuel Rats helfen kostenlos")
        for en, ger in de.items():
            for part_en, part_de in zip(en.split(" · "), ger.split(" · ")):
                self.assertNotEqual(part_en, part_de, "untranslated: %r" % part_en)


if __name__ == "__main__":
    unittest.main()
