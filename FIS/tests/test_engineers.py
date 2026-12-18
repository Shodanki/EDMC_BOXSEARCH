# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""ENGINEERS (5.4, experimental): own journal only - remote crafts reveal the
pin, a craft with an experimental effect the workshop; the trip is the
cheapest cover of the visits, checked against brute force."""

import itertools
import math
import random
import unittest

from fis import engineers as en


def _e(t, ev, **kw):
    return dict({"timestamp": "2026-12-10T%sZ" % t, "event": ev}, **kw)


def _jump(t, system, pos):
    return _e(t, "FSDJump", StarSystem=system, StarPos=pos)


def _dock(t, system, station, kind="Coriolis", market=1):
    return _e(t, "Docked", StarSystem=system, StationName=station, StationType=kind, MarketID=market)


def _craft(t, eid, name, bp, level, module, exp=None):
    e = _e(t, "EngineerCraft", EngineerID=eid, Engineer=name, BlueprintName=bp, Level=level, Module=module,
           Slot="FrameShiftDrive")
    if exp:
        e["ApplyExperimentalEffect"] = exp
    return e


FSD = "int_hyperdrive_overcharge_size7_class5"
PROGRESS = _e("09:00:00", "EngineerProgress", Engineers=[
    {"Engineer": "Felicity Farseer", "EngineerID": 300100, "Progress": "Unlocked", "Rank": 5},
    {"Engineer": "Elvira Martuuk", "EngineerID": 300160, "Progress": "Unlocked", "Rank": 4},
    {"Engineer": "Marco Qwent", "EngineerID": 300200, "Progress": "Known"},
    {"Engineer": "Domino Green", "EngineerID": 400001, "Progress": "Unlocked", "Rank": 5}])


def _loadout(t, fsd_level, exp=None, extra=()):
    g = {"Engineer": "Felicity Farseer", "EngineerID": 300100, "BlueprintName": "FSD_LongRange", "Level": fsd_level}
    if exp:
        g["ExperimentalEffect"] = exp
    mods = [{"Slot": "FrameShiftDrive", "Item": FSD, "Engineering": g},
            {"Slot": "Slot05_Size6", "Item": "int_cargorack_size6_class1",
             "Engineering": {"EngineerID": 399999, "BlueprintName": "CargoRack_IncreasedCapacity", "Level": 5}}]
    return _e(t, "Loadout", Ship="panthermkii", ShipName="Test", Modules=mods + list(extra))


BASE = [PROGRESS,
        _jump("09:01:00", "Deciat", [6.6, -60.0, 50.0]),
        _dock("09:02:00", "Deciat", "Farseer Inc", "CraterOutpost", 10),
        _craft("09:03:00", 300100, "Felicity Farseer", "FSD_LongRange", 5, FSD, exp="special_fsd_heavy"),
        _e("09:04:00", "Undocked", StationName="Farseer Inc"),
        _jump("09:10:00", "Home", [0.0, 0.0, 0.0]),
        _dock("09:11:00", "Home", "My Carrier", "FleetCarrier", 20),
        _craft("09:12:00", 300100, "Felicity Farseer", "FSD_LongRange", 4, FSD),
        _craft("09:13:00", 300160, "Elvira Martuuk", "ShieldGenerator_Optimised", 3, "int_shieldgenerator_size6_class5"),
        _e("09:14:00", "Undocked", StationName="My Carrier")]


class TestJournal(unittest.TestCase):
    def test_module_key(self):
        self.assertEqual(en.module_key(FSD), "int_hyperdrive")
        self.assertEqual(en.module_key("int_detailedsurfacescanner_tiny"), "int_detailedsurfacescanner")
        self.assertEqual(en.module_key("hpt_multicannon_gimbal_large"), "hpt_multicannon")
        self.assertEqual(en.module_key("anaconda_armour_grade1"), "armour")
        self.assertIsNone(en.module_key(None))
        self.assertIsNone(en.module_key("paintjob_explorer_nx_01"))

    def test_workshop_pin_and_progress(self):
        out = en.build(BASE + [_loadout("09:20:00", 3)])
        by = {e["id"]: e for e in out["engineers"]}
        self.assertNotIn(400001, by)                     # on-foot engineers are not ship engineers
        self.assertNotIn(399999, by)                     # pre-engineered: nobody to visit
        far = by[300100]
        self.assertEqual(far["base"]["system"], "Deciat")    # the experimental was made there
        self.assertEqual(far["pinned"]["blueprint"], "FSD_LongRange")   # and the carrier craft is remote
        self.assertEqual((far["crafts"], far["remote"]), (2, 1))
        self.assertIsNone(by[300160]["base"])            # never seen at the workshop: no position
        self.assertEqual(by[300160]["remote"], 1)
        self.assertEqual(by[300200]["progress"], "Known")

    def test_login_on_foot_gets_the_dock_from_undocked(self):
        evs = [PROGRESS, _jump("10:00:00", "Far", [1.0, 2.0, 3.0]),
               _craft("10:01:00", 300160, "Elvira Martuuk", "ShieldGenerator_Optimised", 2,
                      "int_shieldgenerator_size6_class5"),
               _e("10:02:00", "Undocked", StationName="My Carrier", StationType="FleetCarrier", MarketID=20)]
        by = {e["id"]: e for e in en.build(evs)["engineers"]}
        self.assertEqual(by[300160]["remote"], 1)
        self.assertEqual(by[300160]["pinned"]["blueprint"], "ShieldGenerator_Optimised")

    def test_unlocked_at_the_workshop(self):
        evs = [PROGRESS, _jump("10:00:00", "Laksak", [-21.5, -9.3, 52.0]),
               _dock("10:01:00", "Laksak", "Trader's Rest", "CraterPort", 30),
               _e("10:02:00", "EngineerProgress", Engineer="Marco Qwent", EngineerID=300200,
                  Progress="Unlocked", Rank=1)]
        by = {e["id"]: e for e in en.build(evs)["engineers"]}
        self.assertEqual(by[300200]["base"]["station"], "Trader's Rest")

    def test_everything_each_engineer_did(self):
        """14.12.2026: not only the pin - every blueprint an engineer did, its
        highest grade and the rolls, the experimental effects, the last craft;
        a grade seen only on a fitted module counts with no roll."""
        exp = _craft("09:05:00", 300100, "Felicity Farseer", "Sensor_WideAngle", 2, "int_sensors_size5_class2",
                     exp="special_sensor_lightweight")
        exp["ExperimentalEffect_Localised"] = "Lightweight"
        hera = {"Slot": "PowerPlant", "Item": "int_powerplant_size6_class5",
                "Engineering": {"Engineer": "Hera Tani", "EngineerID": 300090, "BlueprintName": "PowerPlant_Boosted",
                                "Level": 5, "ExperimentalEffect": "special_powerplant_lightweight",
                                "ExperimentalEffect_Localised": "Stripped Down"}}
        out = en.build(BASE + [exp, _loadout("09:20:00", 5, extra=[hera])])
        by = {e["id"]: e for e in out["engineers"]}
        self.assertEqual(by[300100]["done"], [{"blueprint": "FSD_LongRange", "grade": 5, "rolls": 2},
                                              {"blueprint": "Sensor_WideAngle", "grade": 2, "rolls": 1}])
        self.assertEqual(by[300100]["effects"], ["Fsd Heavy", "Lightweight"],
                         "the effects this engineer applied (no localised name: made from the key)")
        self.assertEqual(by[300100]["last"], "2026-12-10T09:12:00Z")
        self.assertEqual(by[300160]["done"], [{"blueprint": "ShieldGenerator_Optimised", "grade": 3, "rolls": 1}])
        self.assertEqual((by[300090]["done"], by[300090]["effects"], by[300090]["last"]),
                         ([{"blueprint": "PowerPlant_Boosted", "grade": 5, "rolls": 0}], ["Stripped Down"], None),
                         "seen only on the fitted module: grade and effect, no roll, no date")
        self.assertNotIn("rolls", by[300100], "the counts are in done, not twice")

    def test_effect_named_once_and_readable(self):
        """A journal in another language names an effect once; a missing
        localised name is made from the key."""
        a = _craft("09:05:00", 300100, "Felicity Farseer", "FSD_LongRange", 5, FSD, exp="special_fsd_heavy")
        a["ExperimentalEffect_Localised"] = "Tieflader"
        b = _craft("09:06:00", 300100, "Felicity Farseer", "FSD_LongRange", 5, FSD, exp="special_fsd_heavy")
        b["ExperimentalEffect_Localised"] = "Mass Manager"
        c = _craft("09:07:00", 300260, "Tod 'The Blaster' McQuinn", "Weapon_Efficient", 5, "hpt_pulselaser_fixed_small",
                   exp="special_feedback_cascade")
        c["ExperimentalEffect_Localised"] = "$special_feedback_cascade_name;"
        by = {e["id"]: e for e in en.build([PROGRESS, a, b, c])["engineers"]}
        self.assertEqual(by[300100]["effects"], ["Mass Manager"], "one per key, the newest name")
        self.assertEqual(by[300260]["effects"], ["Feedback Cascade"])
        self.assertEqual(en.effect_name("special_fsd_heavy"), "Fsd Heavy")

    def test_cards_in_the_tab(self):
        """14.12.2026 (user: "not really readable"): one card per engineer with
        every blueprint, a grade bar and the rolls; ship and visits on top."""
        import os
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
        with open(os.path.join(web, "js", "views", "engineers.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(web, "js", "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        with open(os.path.join(web, "css", "fis.css"), encoding="utf-8") as fh:
            css = fh.read()
        frame = js[js.index("function engineersFrame()"):js.index("function howFrame()")]
        self.assertIn("cards.map(card)", frame)
        self.assertIn('class: "eng-top"', js)
        self.assertNotIn("doneLine", js)
        for key in ("rolled {n} times", "seen only on a fitted module", "nothing done for you yet",
                    "last craft {d}", "Not unlocked yet: {s}", "{n} unlocked", "pinned"):
            self.assertIn('t("%s"' % key, js)
            self.assertIn('"%s": "' % key, de)
        for rule in (".eng-cards {", ".eng-card {", ".eng-bp {", ".eng-top {"):
            self.assertIn(rule, css)

    def test_broken_values(self):
        evs = [{"event": "EngineerProgress", "Engineers": [{"EngineerID": "x"}, {"Engineer": "No id"}]},
               {"event": "EngineerCraft", "EngineerID": 300100, "Level": "high", "BlueprintName": "FSD_LongRange"},
               {"event": "Loadout", "Modules": [{"Slot": "x", "Engineering": "broken"}, {"Slot": "y"}]},
               {"event": "FSDJump", "StarPos": "nowhere"}]
        out = en.build(evs)
        self.assertEqual([e["id"] for e in out["engineers"]], [300100])
        self.assertEqual(out["ship"]["modules"], [])


class TestShip(unittest.TestCase):
    def _mods(self, level, exp=None):
        return {m["slot"]: m for m in en.build(BASE + [_loadout("09:20:00", level, exp)])["ship"]["modules"]}

    def test_below_g5_with_a_pin_is_remote(self):
        m = self._mods(3)["FrameShiftDrive"]
        self.assertEqual((m["state"], m["engineers"]), ("remote", [300100]))

    def test_g5_without_effect_needs_the_workshop(self):
        m = self._mods(5)["FrameShiftDrive"]
        self.assertEqual((m["state"], m["engineers"]), ("experimental", [300100]))

    def test_g5_with_effect_is_done_and_pre_engineered_is_skipped(self):
        mods = self._mods(5, exp="special_fsd_heavy")
        self.assertEqual(mods["FrameShiftDrive"]["state"], "done")
        self.assertNotIn("Slot05_Size6", mods)

    def test_no_effect_ever_seen_on_that_module_kind(self):
        dss = {"Slot": "Slot12_Size1", "Item": "int_detailedsurfacescanner_tiny",
               "Engineering": {"Engineer": "Felicity Farseer", "EngineerID": 300100,
                               "BlueprintName": "Sensor_Expanded", "Level": 5}}
        mods = {m["slot"]: m for m in en.build(BASE + [_loadout("09:20:00", 5, extra=[dss])])["ship"]["modules"]}
        self.assertEqual(mods["Slot12_Size1"]["state"], "done")

    def test_trip_to_the_known_workshop(self):
        out = en.build(BASE + [_loadout("09:20:00", 5)])
        trip = out["trip"]
        self.assertEqual(trip["stops"], [300100])
        self.assertEqual(trip["legs"][0]["system"], "Deciat")
        self.assertEqual(trip["legs"][0]["work"], ["FSD (SCO) 7A"])
        self.assertAlmostEqual(trip["ly"], math.dist([0, 0, 0], [6.6, -60.0, 50.0]), places=1)
        self.assertTrue(trip["exact"])


def _brute(needs, pos, start, back, stop_ly):
    best = None
    ids = sorted(set().union(*needs)) if needs else []
    for k in range(1, len(ids) + 1):
        for picks in itertools.combinations(ids, k):
            if not all(n & set(picks) for n in needs):
                continue
            for order in itertools.permutations(picks):
                pts = [start] + [pos[i] for i in order] + ([start] if back else [])
                cost = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) + k * stop_ly
                best = cost if best is None else min(best, cost)
    return best


class TestTrip(unittest.TestCase):
    def test_against_brute_force(self):
        rnd = random.Random(54)
        for case in range(300):
            n = rnd.randint(1, 6)
            pos = {300000 + i: [rnd.uniform(-500, 500) for _ in range(3)] for i in range(n)}
            needs = [set(rnd.sample(sorted(pos), rnd.randint(1, n))) for _ in range(rnd.randint(1, 5))]
            stop = rnd.choice([0.0, 100.0, 1000.0, 10000.0])
            back = bool(case % 2)
            got = en.plan_visits(needs, pos, [0.0, 0.0, 0.0], back=back, stop_ly=stop)
            pts = [[0.0, 0.0, 0.0]] + [pos[i] for i in got["stops"]] + ([[0.0, 0.0, 0.0]] if back else [])
            cost = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) + len(got["stops"]) * stop
            self.assertAlmostEqual(cost, _brute(needs, pos, [0.0, 0.0, 0.0], back, stop), places=6, msg=case)
            self.assertTrue(got["exact"])
            self.assertTrue(all(n & set(got["stops"]) for n in needs))

    def test_unlocated_needs_stay_open(self):
        got = en.plan_visits([{1}, {2, 3}], {3: [1.0, 0.0, 0.0]}, [0.0, 0.0, 0.0])
        self.assertEqual((got["stops"], got["open"]), ([3], [0]))

    def test_many_candidates_stay_bounded(self):
        pos = {i: [float(i), 0.0, 0.0] for i in range(30)}
        got = en.plan_visits([{i} for i in range(0, 30, 2)], pos, [0.0, 0.0, 0.0], stop_ly=0.0)
        self.assertFalse(got["exact"])
        self.assertTrue(got["stops"])
        # what the nearest ten cannot do is reported, never dropped
        covered = {i for i in range(0, 30, 2) if i in got["stops"]}
        self.assertEqual(len(covered) + len(got["open"]), 15)
        self.assertTrue(got["open"])


class TestApiAndTab(unittest.TestCase):
    def test_route_and_tab(self):
        import os
        from fis import server
        self.assertIn("/api/engineers", server._GET_ROUTES)
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
        with open(os.path.join(web, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn('data-view="engineers" data-i18n="ENGINEERS"', html)
        self.assertIn('<section id="view-engineers" class="view" data-view="engineers"', html)
        with open(os.path.join(web, "js", "app.js"), encoding="utf-8") as fh:
            self.assertIn("cg, engineers, mining", fh.read())

    def test_api_over_http(self):
        """/api/engineers answers from the journal folder the FIS reads."""
        import json
        import os
        import shutil
        import tempfile
        import threading
        import urllib.request
        from fis.data import Database
        from fis.server import App, make_server
        from tests import fixtures as fx
        from tests.test_api import fed_tracker, make_cfg
        tmp = tempfile.mkdtemp(prefix="fis-eng-")
        self.addCleanup(shutil.rmtree, tmp, True)
        lines = [{"timestamp": "2026-12-10T08:59:59Z", "event": "Commander", "FID": "F1", "Name": "Test"}]
        lines += BASE + [_loadout("09:20:00", 5)]
        with open(os.path.join(tmp, "Journal.2026-12-10T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(e) + chr(10) for e in lines)
        db = Database(fx.make_db(os.path.join(tmp, "db.sqlite")))
        srv = make_server(App(make_cfg(db.path, tmp), live=fed_tracker(tmp), db=db), host="127.0.0.1", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with urllib.request.urlopen("http://127.0.0.1:%d/api/engineers" % srv.server_address[1], timeout=5) as r:
            js = json.loads(r.read())
        self.assertEqual(js["trip"]["stops"], [300100])
        self.assertEqual(js["ship"]["modules"][0]["state"], "experimental")


if __name__ == "__main__":
    unittest.main()
