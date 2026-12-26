# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""L3/L4: rates per ring and hotspot, rigs per planet class, learning status."""

import json
import os
import sqlite3
import tempfile
import unittest

from tests import fixtures as fx

from fis import fleet as fl
from fis import learn
from fis.config import Config
from fis.data import Database


def _ev(t, name, **kw):
    return dict({"timestamp": "2026-11-%sZ" % t, "event": name}, **kw)


def _run(day, ring, mat, tonnes, minutes, other=None):
    """A laser-mining run in `ring`: one prospector report, `tonnes` refined
    over `minutes`, optionally one tonne of `other`."""
    out = [_ev("%sT10:00:00" % day, "SupercruiseExit", Body=ring, BodyType="PlanetaryRing"),
           _ev("%sT10:01:00" % day, "ProspectedAsteroid",
               Materials=[{"Name": mat, "Proportion": 20.0}], Content="$AsteroidMaterialContent_High;")]
    step = minutes * 60 / max(1, tonnes)
    for i in range(tonnes):
        s = 60 + int((i + 1) * step)
        out.append(_ev("%sT%02d:%02d:%02d" % (day, 10 + s // 3600, (s // 60) % 60, s % 60), "MiningRefined",
                       Type="$%s_name;" % mat, Type_Localised=mat.capitalize()))
    if other:
        out.append(_ev("%sT%02d:%02d:30" % (day, 10 + (60 + minutes * 60) // 3600, ((60 + minutes * 60) // 60) % 60),
                       "MiningRefined", Type="$%s_name;" % other, Type_Localised=other.capitalize()))
    out.append(_ev("%sT12:30:00" % day, "SupercruiseEntry"))
    return out


EVENTS = (_run("01", "Alpha 1 A Ring", "tritium", 30, 60)
          + _run("02", "Alpha 1 A Ring", "tritium", 20, 60, other="bromellite")
          + _run("03", "Beta 2 A Ring", "tritium", 10, 60)
          + _run("04", "Beta 2 A Ring", "platinum", 3, 30)            # too few tonnes: no rate
          + [_ev("05T10:00:00", "SupercruiseExit", Body="Gamma 3", BodyType="Planet"),
             _ev("05T10:01:00", "MiningRefined", Type="$gold_name;"),  # not in a ring
             _ev("05T10:40:00", "MiningRefined", Type="$gold_name;")])


class TestRingRates(unittest.TestCase):
    def test_runs_get_their_ring(self):
        runs = learn.ring_runs(EVENTS)
        self.assertEqual([(r["ring"], r["mat"], r["t"]) for r in runs],
                         [("Alpha 1 A Ring", "tritium", 30), ("Alpha 1 A Ring", "tritium", 20),
                          ("Beta 2 A Ring", "tritium", 10)])
        self.assertEqual(runs[1]["all_t"], 21)                  # the main material counts

    def test_rates_and_expectation(self):
        rates = learn.ring_rates(learn.ring_runs(EVENTS), {"Alpha 1 A Ring": "Icy", "Beta 2 A Ring": "Icy"})
        a = rates["ring"][("Alpha 1 A Ring", "tritium")]
        self.assertEqual((a["runs"], a["tonnes"], a["thin"]), (2, 50, True))
        self.assertAlmostEqual(a["t_h"], 50 / (a["hours"]), delta=0.2)
        self.assertLess(a["lo"], a["hi"])
        c = rates["class"][("Icy", "tritium")]
        self.assertEqual((c["runs"], c["rings"], c["thin"]), (3, 2, False))
        # this ring -> its class -> any ring -> nothing
        self.assertEqual(learn.expected_rate(rates, "Alpha 1 A Ring", "Icy", "tritium")["level"], "ring")
        self.assertEqual(learn.expected_rate(rates, "Delta 4 A Ring", "Icy", "tritium")["level"], "class")
        self.assertEqual(learn.expected_rate(rates, "Delta 4 A Ring", "Rocky", "tritium")["level"], "all")
        self.assertIsNone(learn.expected_rate(rates, "Alpha 1 A Ring", "Icy", "painite"))


class TestRigs(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import model
        self.nav = model.plugin().surfacenav

    def test_rigs_per_class(self):
        marks = [{"ts": "2026-11-05T10:00:00Z", "body_name": "B 1", "kind": "srv_out", "label": "SRV Rhino",
                  "lat": 0.0, "lon": 0.0}]
        # three rigs of 12 t over 20 minutes, far apart in time
        for r in range(3):
            for i in range(12):
                marks.append({"ts": "2026-11-05T10:%02d:%02dZ" % (r * 10, i), "body_name": "B 1",
                              "kind": "refined", "label": "Bauxite#%d" % (r * 12 + i), "lat": 0.0, "lon": 0.0})
        marks.append({"ts": "2026-11-06T10:00:00Z", "body_name": "B 2", "kind": "refined",
                      "label": "Gold#1", "lat": 1.0, "lon": 1.0})
        cls = {"B 1": "Rocky body", "B 2": "Rocky body"}
        out = learn.rig_rates(marks, cls.get, self.nav.body_state)
        r = out["Rocky body"]
        self.assertEqual((r["rigs"], r["tonnes"], r["bodies"], r["thin"]), (4, 37, 2, True))
        self.assertEqual(r["t_per_rig"], 9.2)
        # 3 rigs in the 20-minute outing on B 1 (the single tonne on B 2 is too short)
        self.assertAlmostEqual(r["rigs_h"], 3 / ((20 * 60 + 11) / 3600.0), delta=0.2)


class TestLearningStatus(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(fx.make_db(os.path.join(self.tmp.name, "t.sqlite")))
        cx = sqlite3.connect(self.db.path)
        cx.execute("INSERT INTO hotspots VALUES (1,1,'Alpha 1 A Ring','Tritium','Tritium',2,'eRingClass_Icy',NULL)")
        cx.commit()
        cx.close()
        d = os.path.join(self.tmp.name, "j")
        os.mkdir(d)
        lines = [_ev("01T09:00:00", "Commander", FID="F1", Name="T")] + EVENTS
        with open(os.path.join(d, "Journal.2026-11-01T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(x) + chr(10) for x in lines))
        self.arc = fl.Archive(d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_status(self):
        st = learn.learning_status(self.arc, self.db)
        rocks = {(r["cls"], r["hotspot"]): r for r in st["rocks"]}
        self.assertEqual(rocks[("Icy", "Tritium")]["rocks"], 2)       # Alpha: 2 runs, 1 report each
        self.assertTrue(rocks[("Icy", "Tritium")]["thin"])
        runs = {(r["cls"], r["mat"]): r for r in st["runs"]}
        self.assertEqual(runs[("Icy", "tritium")]["runs"], 2)        # Beta's class is unknown here
        self.assertEqual(runs[("?", "tritium")]["runs"], 1)
        self.assertIn("bio", st)
        self.assertGreaterEqual(st["thin"]["rocks"], 1)

    def test_approach_status(self):
        """20.12.2026: LEARNING STATUS shows the approach aid's glide end and sink rates per ship;
        a reset newer than the one the plugin applied shows nothing learnt."""
        cx = sqlite3.connect(self.db.path)
        cx.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        cx.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", [
            ("approach_glide_ends", "[3100, 4300]"), ("approach_sinks", json.dumps({"anaconda": {"low": [83.9]}}))])
        cx.commit()
        a = learn.approach_status(self.db)
        self.assertEqual((a["glide_n"], a["glide_end_m"]), (2, 3700.0))
        self.assertEqual([(x["ship"], x["n"], x["thin"]) for x in a["sinks"]], [("anaconda", 1, True)])
        self.assertEqual(a["sinks"][0]["ship_name"], "Anaconda")
        self.assertTrue(learn.approach_status(self.db, 1000.0)["pending"])
        cx.execute("INSERT OR REPLACE INTO meta VALUES ('approach_reset_applied', '1000.0')")
        cx.commit()
        cx.close()
        self.assertFalse(learn.approach_status(self.db, 1000.0)["pending"])


class BioRatesTest(unittest.TestCase):
    """BQ1: bio rates by atmosphere, planet class and main star, with n and
    the 95 % interval - and the bio model's leave-one-out check."""

    def test_wilson(self):
        from fis.learn import wilson
        self.assertEqual(wilson(0, 0), (None, None))
        lo, hi = wilson(16, 19)
        self.assertTrue(60 < lo < 65 and 93 < hi < 96)          # Argon on the developer's data: 62.4-94.5
        self.assertEqual(wilson(0, 10)[0], 0.0)

    def test_groups(self):
        import os
        import sqlite3
        import tempfile
        from tests import fixtures as fx
        from tests.test_api import make_cfg
        from fis.data import Database
        from fis import learn
        tmp = tempfile.mkdtemp(prefix="fis-bq1-")
        path = fx.make_db(os.path.join(tmp, "db.sqlite"))
        cx = sqlite3.connect(path)
        cx.execute("DELETE FROM bodies")
        rows = [(i, "Planet", 1, "Icy body", "Argon" if i < 6 else None, 1 if i < 4 else 0) for i in range(12)]
        cx.executemany("INSERT INTO bodies (sys_id64, body_id, kind, landable, planet_class, atmo_type, sig_bio)"
                       " VALUES (%d,?,?,?,?,?,?)" % fx.SYS_ID, rows)
        cx.commit()
        cx.close()
        make_cfg(path, tmp)
        out = learn.bio_rates(Database(path))
        self.assertEqual((out["planets"], out["with_bio"]), (12, 4))
        by = {g["key"]: g for g in out["atmo"]}
        self.assertEqual((by["Argon"]["n"], by["Argon"]["bio"], by["Argon"]["pct"]), (6, 4, 66.7))
        self.assertEqual((by["none"]["n"], by["none"]["bio"]), (6, 0))
        self.assertEqual(out["pclass"][0]["key"], "Icy body")
        self.assertIsNotNone(out["v0"])                          # nothing sampled: the check says so
        # EA2: planets only the archive knows count in the rates (not twice, not in the check)
        from fis import fleet
        raw = [{"event": "Scan", "timestamp": "2022-05-01T10:00:00Z", "SystemAddress": 7, "BodyID": 0,
                "StarType": "M", "DistanceFromArrivalLS": 0.0},
               {"event": "Scan", "timestamp": "2022-05-01T10:01:00Z", "SystemAddress": 7, "BodyID": 3,
                "PlanetClass": "Icy body", "Landable": True, "AtmosphereType": "Argon", "Atmosphere": "thin argon"},
               {"event": "Scan", "timestamp": "2022-05-01T10:01:00Z", "SystemAddress": 7, "BodyID": 4,
                "PlanetClass": "Icy body", "Landable": True, "AtmosphereType": ""},
               {"event": "FSSBodySignals", "timestamp": "2022-05-01T10:02:00Z", "SystemAddress": 7, "BodyID": 3,
                "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 2},
                            {"Type": "$SAA_SignalType_Geological;", "Count": 5}]},
               {"event": "Scan", "timestamp": "2022-05-01T10:03:00Z", "SystemAddress": fx.SYS_ID, "BodyID": 1,
                "PlanetClass": "Icy body", "Landable": True, "AtmosphereType": "Argon"}]       # known to the DB
        evs = [fleet.Archive._slim(e) for e in raw]
        self.assertEqual(evs[3]["bio"], 2)
        self.assertNotIn("Atmosphere", evs[1])
        extra = learn.archive_planets(evs, {(fx.SYS_ID, i) for i in range(12)})
        self.assertEqual(sorted((p["atmo_type"], p["sig_bio"], p["sys_star"])
                                for p in extra), [("Argon", 2, "M"), ("None", 0, "M")])
        old = dict(raw[2], timestamp="2020-05-01T10:01:00Z", BodyID=8)       # before FSSBodySignals: left out
        self.assertEqual(len(learn.archive_planets(evs + [fleet.Archive._slim(old)], set())), 3)
        out = learn.bio_rates(Database(path), extra=extra)
        by = {g["key"]: g for g in out["atmo"]}
        self.assertEqual((out["planets"], out["with_bio"], out["from_archive"]), (14, 5, 2))
        self.assertEqual((by["Argon"]["n"], by["Argon"]["bio"]), (7, 5))


if __name__ == "__main__":
    unittest.main()
