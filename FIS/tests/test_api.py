# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Data layer, model and HTTP API (MVP item 1)."""

import atexit
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from fis.config import Config
from fis.data import Database
from fis.live import LiveTracker
from fis.server import App, make_server

from tests import fixtures as fx


_INI_DIRS = []


def _drop_ini_dirs():
    for d in _INI_DIRS:
        shutil.rmtree(d, True)


atexit.register(_drop_ini_dirs)


def make_cfg(db_path, journal_dir):
    cfg = Config()
    # F7 review (5.4): a folder of its own per call - the FIS files next to
    # fis.ini (stats_last.json, favourites ...) never leak between tests
    _INI_DIRS.append(tempfile.mkdtemp(prefix="fis-test-ini-"))
    cfg.ini_path = os.path.join(_INI_DIRS[-1], "fis-test-none.ini")
    cfg.db_path = db_path
    cfg.journal_dir = journal_dir
    cfg.plugin_dir = fx.PLUGIN_DIR
    cfg.use_plugin_path()
    return cfg


def fed_tracker(journal_dir="."):
    lt = LiveTracker(journal_dir)
    lt._replaying = True
    for e in fx.journal_lines():
        lt.feed(e)
    lt._replaying = False
    return lt


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-test-")
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.db = Database(cls.db_path)
        from fis import model
        cls.model = model


class TestData(_Base):
    def test_read_only(self):
        cx = self.db.connect()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                cx.execute("INSERT INTO meta VALUES ('x','y')")
        finally:
            cx.close()

    def test_missing_db_is_empty(self):
        d = Database(os.path.join(self.tmp, "nope.sqlite"))
        self.assertFalse(d.exists)
        self.assertIsNone(d.system_by_id64(1))
        self.assertEqual(d.health()["exists"], False)

    def test_lookup(self):
        self.assertEqual(self.db.system_by_name(fx.SYS.lower())["id64"], fx.SYS_ID)
        self.assertEqual(len(self.db.bodies_of(fx.SYS_ID)), 4)
        self.assertEqual(Database.known_sources(self.db.system_by_id64(fx.NEXT_ID)), ["EDSM"])

    def test_health(self):
        h = self.db.health()
        self.assertTrue(h["ok"])
        self.assertEqual(h["systems"], 2)


class TestDbPath(unittest.TestCase):
    def test_hash_in_the_folder_name(self):
        """M7 (audit 21.11.): the read-only URI took '#' in a folder name for
        the start of a fragment and opened a different, missing file. Audit 5.6
        (H-3): a '%' too ("100%41" was read as "100A")."""
        for name in ("Elite #1 & co", "Elite 100%41 co"):
            d = os.path.join(tempfile.mkdtemp(), name)
            os.makedirs(d)
            path = os.path.join(d, "shboxsearch.sqlite")
            cx = sqlite3.connect(path)
            cx.execute("CREATE TABLE t (x)")
            cx.execute("INSERT INTO t VALUES (42)")
            cx.commit()
            cx.close()
            ro = Database(path).connect()
            try:
                self.assertEqual(ro.execute("SELECT x FROM t").fetchone()[0], 42, name)
            finally:
                ro.close()


class TestModel(_Base):
    def test_system_positions_and_route(self):
        live = fed_tracker().snapshot()
        s = self.model.build_system(self.db, fx.SYS_ID, live, ["todo"])
        self.assertEqual(s["name"], fx.SYS)
        by = {b["body_id"]: b for b in s["bodies"]}
        self.assertEqual(by[0]["pos"], [0.0, 0.0, 0.0])
        r1 = sum(v * v for v in by[1]["pos"]) ** 0.5
        self.assertAlmostEqual(r1, 500.0, delta=10.0)       # Kepler, ~a(1-e cos E)
        moon = by[2]
        dm = sum((moon["pos"][i] - by[1]["pos"][i]) ** 2 for i in range(3)) ** 0.5
        self.assertAlmostEqual(dm, 1.0, delta=0.05)
        self.assertTrue(moon["moon"])
        self.assertEqual(len(by[1]["orbit"]), 73)
        # the equator the rings are drawn in (K2): a unit vector; none for the main star
        self.assertAlmostEqual(sum(v * v for v in by[1]["pole"]), 1.0, delta=1e-3)
        self.assertIsNone(by[0]["pole"])
        # SK1: the Kepler watch is in the record (fixture rows carry no scan
        # time, so nothing is checkable and nothing is moved)
        self.assertEqual(s["kepler"]["checked"], sum(1 for b in s["bodies"] if b["kepler"]))
        self.assertEqual(s["kepler"]["trusted"], 0)
        self.assertTrue(by[1]["flags"]["first"])
        self.assertEqual(by[1]["flags"]["bio"], 2)
        self.assertEqual(by[3]["rings"][0]["cls"], "Icy")
        route = s["route"]
        self.assertEqual([leg["body_id"] for leg in route["legs"]], [1])   # DSS+bio open
        self.assertRegex(route["legs"][0]["label"], r"^LEG 1 · 49\d LS · ~\d+ min$")
        self.assertEqual(route["next"], 1)

    def test_fix_after_jump_is_arrival_star(self):
        live = fed_tracker().snapshot()
        s = self.model.build_system(self.db, fx.SYS_ID, live, ["todo"])
        self.assertEqual(s["fix"]["body_id"], 0)
        self.assertFalse(s["fix"]["exact"])
        self.assertIn("LAST FIX", s["fix"]["label"])

    def test_fix_from_approach(self):
        lt = fed_tracker()
        lt.feed({"timestamp": "2026-11-04T20:20:00Z", "event": "ApproachBody",
                 "StarSystem": fx.SYS, "SystemAddress": fx.SYS_ID,
                 "Body": fx.SYS + " 1", "BodyID": 1})
        s = self.model.build_system(self.db, fx.SYS_ID, lt.snapshot(), ["todo"])
        self.assertEqual(s["fix"]["short"], "1")
        self.assertEqual(s["fix"]["event"], "ApproachBody")

    def test_fix_from_status_by_name(self):
        lt = fed_tracker()
        lt.feed_status({"timestamp": "2026-11-04T20:30:00Z", "event": "Status", "Flags": 1 << 21,
                        "Latitude": 3.0, "Longitude": 4.0, "Altitude": 1000.0,
                        "BodyName": fx.SYS + " 1 a"})
        s = self.model.build_system(self.db, fx.SYS_ID, lt.snapshot(), ["todo"])
        self.assertEqual((s["fix"]["body_id"], s["fix"]["event"]), (2, "Status"))
        self.assertEqual(s["fix"]["lat"], 3.0)

    def test_unknown_system(self):
        s = self.model.build_system(self.db, 42, None)
        self.assertEqual(s["bodies"], [])
        self.assertFalse(s["known"])

    def test_body_sheet(self):
        b = self.model.build_body(self.db, fx.SYS_ID, 1)
        self.assertAlmostEqual(b["gravity_g"], 2.5 / 9.80665, places=3)
        self.assertAlmostEqual(b["pressure_atm"], 1500.0 / 101325.0, places=4)
        self.assertEqual(b["atmo_comp"][0][0], "CarbonDioxide")
        self.assertEqual(b["composition"][0], ["Rock", 90.0])
        self.assertEqual(b["rotation_d"], 3.0)
        self.assertTrue(b["tidal_lock"])
        self.assertEqual(b["short"], "1")
        self.assertEqual(b["bio"]["signals"], 2)
        self.assertEqual([p["genus"] for p in b["bio"]["prediction"]], ["Bacterium"])
        self.assertIsNone(self.model.build_body(self.db, fx.SYS_ID, 77))
        star = self.model.build_body(self.db, fx.SYS_ID, 0)
        self.assertTrue(star["star"]["scoopable"])

    def test_no_forecast_without_a_signal(self):
        """24.12.2026: an airless ice world with 0 bio signals was given
        "Brain Trees 50 %". Genera only where a signal was reported; no signal
        known yet: the chance of life; looked at and nothing found: neither."""
        path = fx.make_db(os.path.join(self.tmp, "nobio.sqlite"))

        def body(fss, scanned, mapped, sig):
            cx = sqlite3.connect(path)
            cx.execute("UPDATE systems SET fss_complete=? WHERE id64=?", (fss, fx.SYS_ID))
            cx.execute("UPDATE bodies SET landable=1, scanned=?, mapped=?, sig_bio=?, genuses=NULL WHERE sys_id64=? "
                       "AND body_id=1", (scanned, mapped, sig, fx.SYS_ID))
            cx.commit()
            cx.close()
            b = self.model.build_body(Database(path), fx.SYS_ID, 1)
            return bool(b["bio"]["prediction"]), "chance" in b["bio"]
        self.assertEqual(body(1, 1, 0, 2), (True, False))       # signals: which genera
        self.assertEqual(body(0, 1, 0, 0), (False, True))       # none known yet: the chance
        self.assertEqual(body(1, 1, 0, 0), (False, False))      # FSS complete, none reported
        self.assertEqual(body(0, 1, 1, 0), (False, False))      # mapped, none reported

    def test_briefing(self):
        live = fed_tracker().snapshot()
        br = self.model.build_briefing(self.db, live)
        t = br["target"]
        self.assertEqual(t["name"], fx.NEXT)
        self.assertEqual(t["star_class"], "M")
        self.assertTrue(t["scoopable"])
        self.assertAlmostEqual(t["distance_ly"], 5.0, places=2)
        self.assertEqual(br["status"], "known")
        self.assertEqual(br["boxel"]["key"], "Testia AB-C d1")
        self.assertEqual(br["boxel"]["candidates_open"], 7)   # 0..9 minus 5, 6, 7
        self.assertIn("after_t", br["fuel"])
        self.assertLess(br["fuel"]["after_t"], 140.0)
        sp = br["sphere"]
        self.assertIsNotNone(sp)
        self.assertTrue(sp["inside"])
        self.assertLessEqual(sp["from_centre_ly"], 30.0)

    def test_briefing_unknown_target(self):
        lt = fed_tracker()
        lt.feed({"timestamp": "2026-11-04T20:12:00Z", "event": "FSDTarget",
                 "Name": "Testia AB-C d1-8", "SystemAddress": 77,
                 "StarClass": "Y", "RemainingJumpsInRoute": 1})
        br = self.model.build_briefing(self.db, lt.snapshot())
        # I1: never in our database, nobody asked -> "not checked", not "unknown"
        self.assertEqual(br["status"], "unchecked")
        self.assertFalse(br["target"]["in_no_database"])
        self.assertFalse(br["target"]["scoopable"])

    def test_nav_beacon_hint(self):
        import json as _json
        import tempfile as _tf
        from fis import fleet as _fl
        d = _tf.mkdtemp()
        lines = [{"timestamp": "2026-11-11T09:00:00Z", "event": "Commander", "FID": "F1", "Name": "T"},
                 {"timestamp": "2026-11-11T09:30:00Z", "event": "NavBeaconScan",
                  "SystemAddress": fx.SYS_ID, "NumBodies": 4},
                 {"timestamp": "2026-11-11T09:31:00Z", "event": "NavBeaconScan",
                  "SystemAddress": 999, "NumBodies": 30}]
        with open(os.path.join(d, "Journal.2026-11-11T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.write("".join(_json.dumps(x) + chr(10) for x in lines))
        arc = _fl.Archive(d)
        self.assertEqual(self.model.nav_beacon(arc, fx.SYS_ID),
                         {"ts": "2026-11-11T09:30:00Z", "bodies": 4})
        self.assertIsNone(self.model.nav_beacon(arc, 12345))
        sysv = self.model.build_system(self.db, fx.SYS_ID, None, archive=arc)
        self.assertEqual(sysv["nav_beacon"]["bodies"], 4)

    def test_briefing_info_levels(self):
        import sqlite3
        cx = sqlite3.connect(self.db.path)
        rows = [("Inside", 501, 110.0, -20.0, 50.0, 40, "navroute"),
                ("Outside", 502, 900.0, -20.0, 50.0, 40, "navroute"),
                ("Town", 503, 900.0, -20.0, 60.0, 40, "journal,inhabited"),
                ("Guess", 504, 101.0, -20.0, 50.0, 10, "fsdtarget")]
        cx.executemany("INSERT INTO systems (name,id64,x,y,z,quality,sources) VALUES (?,?,?,?,?,?,?)", rows)
        cx.commit()
        cx.close()
        want = {"Inside": "unknown", "Outside": "unchecked", "Town": "inhabited", "Guess": "unchecked"}
        try:
            for name, id64, *_ in rows:
                lt = fed_tracker()
                lt.feed({"timestamp": "2026-11-04T20:12:00Z", "event": "FSDTarget",
                         "Name": name, "SystemAddress": id64, "StarClass": "K"})
                br = self.model.build_briefing(self.db, lt.snapshot())
                self.assertEqual(br["status"], want[name], name)
                self.assertEqual(br["target"]["in_no_database"], name == "Inside", name)
            self.assertEqual(br["target"]["level"], "unchecked")      # estimate only
            sysv = self.model.build_system(self.db, 502, None)
            self.assertEqual(sysv["info_level"], "unchecked")
        finally:
            cx = sqlite3.connect(self.db.path)
            cx.execute("DELETE FROM systems WHERE id64 BETWEEN 501 AND 504")
            cx.commit()
            cx.close()

    def test_briefing_only_us_and_range(self):
        lt = fed_tracker()
        # the visited system itself, which no public database knows, far away
        lt.feed({"timestamp": "2026-11-04T20:12:00Z", "event": "Location",
                 "StarSystem": "Far", "SystemAddress": 3, "StarPos": [500.0, -20.0, 50.0]})
        lt.feed({"timestamp": "2026-11-04T20:13:00Z", "event": "FSDTarget",
                 "Name": fx.SYS, "SystemAddress": fx.SYS_ID, "StarClass": "K"})
        br = self.model.build_briefing(self.db, lt.snapshot())
        self.assertEqual(br["status"], "only_us")
        self.assertTrue(br["fuel"]["beyond_range"])        # 400 ly > 68.3 ly
        self.assertNotIn("after_t", br["fuel"])

    def test_briefing_status_stub(self):
        """5.6.0 (user 20.12.2026): Spansh knows the name only - NAME ONLY,
        until you were there; NEXT HOP ranks it after "in no database"."""
        f = self.model._briefing_status
        self.assertEqual(f(["Spansh"], "stub", {"visited": 0}), "stub")
        self.assertEqual(f(["Spansh"], "stub", {"visited": 1}), "visited")
        self.assertEqual(f(["Spansh"], "known", {"visited": 0}), "known")
        from fis import nexthop
        r = nexthop.LEVEL_RANK
        self.assertTrue(r["checked"] < r["stub"] < r["known"])

    def test_navroute_target_fallback(self):
        live = fed_tracker().snapshot()
        live["target"] = None
        hops = [{"name": "Start", "id64": 1}, {"name": fx.SYS, "id64": fx.SYS_ID},
                {"name": fx.NEXT, "id64": fx.NEXT_ID}]
        live["navroute"] = hops
        self.assertEqual(self.model.current_target(live)["name"], fx.NEXT)
        live["navroute"] = hops[:2]                       # we are at the end
        self.assertIsNone(self.model.current_target(live))
        live["navroute"] = [{"name": "Elsewhere", "id64": 9}, {"name": "Far", "id64": 8}]
        self.assertIsNone(self.model.current_target(live))  # not on this route

    def test_ship(self):
        sh = self.model.build_ship(fed_tracker().snapshot())
        self.assertEqual(sh["ship"]["name"], "TESTHAWK")
        self.assertEqual(sh["fuel"]["main"], 140.0)
        self.assertIsNotNone(sh["fuel"]["jumps_left"])

    def test_survey(self):
        sv = self.model.build_survey(self.db)
        self.assertTrue(sv["active"])
        self.assertEqual(sv["systems"]["known"], 2)
        self.assertEqual(sv["systems"]["visited"], 1)
        self.assertEqual(sv["systems"]["only_us"], 1)

    def test_system_poi(self):
        # M10: stations, carriers (latest first), beacons; USS are left out
        class Ar:
            def refresh(self):
                pass

            def events(self):
                a = fx.SYS_ID
                return [
                    {"event": "FSSSignalDiscovered", "SystemAddress": a, "SignalName": "Old Carrier X1Y-2Z3",
                     "SignalType": "FleetCarrier", "IsStation": True, "timestamp": "2026-11-01T10:00:00Z"},
                    {"event": "FSSSignalDiscovered", "SystemAddress": a, "SignalName": "New Carrier A1B-2C3",
                     "SignalType": "FleetCarrier", "IsStation": True, "timestamp": "2026-11-09T10:00:00Z"},
                    {"event": "FSSSignalDiscovered", "SystemAddress": a, "SignalName": "Test Port",
                     "SignalType": "Outpost", "IsStation": True, "timestamp": "2026-11-02T10:00:00Z"},
                    {"event": "Docked", "SystemAddress": a, "StationName": "Test Port", "StationType": "Outpost",
                     "DistFromStarLS": 512.3, "timestamp": "2026-11-03T10:00:00Z"},
                    {"event": "FSSSignalDiscovered", "SystemAddress": a, "SignalName": "$USS_Type_Salvage;",
                     "SignalType": "USS", "timestamp": "2026-11-03T10:00:00Z"},
                    {"event": "FSSSignalDiscovered", "SystemAddress": a, "SignalName": "Beacon",
                     "SignalType": "NavBeacon", "timestamp": "2026-11-03T10:00:00Z"},
                    {"event": "FSSSignalDiscovered", "SystemAddress": 42, "SignalName": "Elsewhere",
                     "SignalType": "Outpost", "timestamp": "2026-11-03T10:00:00Z"},
                    # 11.11.: docked at the carrier seen in the FSS - one line, name and callsign
                    {"event": "Docked", "SystemAddress": a, "StationName": "X1Y-2Z3",
                     "StationType": "FleetCarrier", "timestamp": "2026-11-02T10:00:00Z"},
                ]
        poi = self.model.system_poi(self.db, fx.SYS_ID, Ar())
        self.assertEqual([(p["kind"], p["name"]) for p in poi],
                         [("station", "Test Port"), ("carrier", "New Carrier A1B-2C3"),
                          ("carrier", "Old Carrier X1Y-2Z3"), ("beacon", "Beacon")])
        self.assertTrue(poi[2]["docked"])
        self.assertEqual(poi[2]["seen"], "2026-11-02T10:00:00Z")
        port = poi[0]
        self.assertTrue(port["docked"])
        self.assertEqual(port["dist_ls"], 512)
        self.assertEqual(self.model.system_poi(self.db, fx.SYS_ID, None), [])

    def test_atlas_systems_and_export(self):
        # M6: the survey sphere's systems by state, M14: the same as a file
        at = self.model.build_atlas(self.db, "systems", None, None, 50)
        states = sorted(it["key"] for it in at["items"])
        self.assertIn("absent", states)
        self.assertEqual(len([s for s in states if s != "absent"]), 2)
        kinds = {k["key"]: k["count"] for k in self.model.build_atlas_kinds(self.db, "systems")}
        self.assertEqual((kinds.get("absent"), kinds.get("only_us")), (1, 1))
        only = self.model.build_atlas(self.db, "systems", "only_us", None, 50)["items"]
        self.assertTrue(only and all(it["only_us"] for it in only))
        csv_text = self.model.survey_export(self.db, "csv")
        lines = csv_text.strip().splitlines()
        self.assertEqual(lines[0].split(",")[:3], ["name", "id64", "x"])
        self.assertEqual(len(lines), 1 + 3)
        js = self.model.survey_export(self.db, "json")
        self.assertEqual(js["survey"]["radius"], 30.0)


@unittest.skipUnless(os.path.exists(fx.REAL_DB), "no copy of a real database in tests/data")
class TestRealData(unittest.TestCase):
    """Smoke tests against the copy of the commander's database."""

    @classmethod
    def setUpClass(cls):
        make_cfg(fx.REAL_DB, ".")
        from fis import model
        cls.model = model
        cls.db = Database(fx.REAL_DB)

    def test_hip_31189(self):
        row = self.db.system_by_name("HIP 31189")
        s = self.model.build_system(self.db, row["id64"], None)
        self.assertGreater(len(s["bodies"]), 10)
        self.assertTrue(s["route"]["legs"])
        for b in s["bodies"]:
            self.assertEqual(len(b["pos"]), 3)

    def test_order_model_keeps_order_times_use_measured(self):
        """Order planned with the plugin's model, times with the measured one."""
        sr = self.model.plugin().sysroute
        row = self.db.system_by_name("HIP 31189")
        now = 1.8e9
        base = self.model.build_system(self.db, row["id64"], None, ["all"], now=now)
        fast = sr.CostModel(entry=80.0, k=4.0)
        s = self.model.build_system(self.db, row["id64"], None, ["all"], now=now,
                                    cost_model=fast, order_model=sr.DEFAULT_MODEL)
        self.assertEqual([leg["body_id"] for leg in s["route"]["legs"]],
                         [leg["body_id"] for leg in base["route"]["legs"]])
        self.assertLess(s["route"]["total_min"], base["route"]["total_min"])
        self.assertTrue(s["route"]["calibrated"])
        self.assertFalse(base["route"]["calibrated"])

    def test_full_tour_only_when_nothing_is_open(self):
        """22.12.2026: with a measured time model every route read "all done · full tour"."""
        sr = self.model.plugin().sysroute
        row = self.db.system_by_name("HIP 31189")
        cm = sr.CostModel(entry=80.0, k=4.0)

        def tour(filters, **kw):
            return self.model.build_system(self.db, row["id64"], None, filters, now=1.8e9, **kw)["route"]["full_tour"]
        self.assertFalse(tour(["all"], cost_model=cm, order_model=sr.DEFAULT_MODEL))
        for kw in ({}, {"cost_model": cm, "order_model": sr.DEFAULT_MODEL}):
            self.assertEqual(tour(["todo"], **kw), tour(["todo"]))
        self.assertTrue(tour(["elw"], cost_model=cm, order_model=sr.DEFAULT_MODEL), "no such body: the whole system")

    def test_synuefe_body_sheets(self):
        row = self.db.system_by_name("Synuefe MQ-M b40-0")
        s = self.model.build_system(self.db, row["id64"], None)
        for b in s["bodies"]:
            sheet = self.model.build_body(self.db, row["id64"], b["body_id"])
            self.assertIsNotNone(sheet)
            json.dumps(sheet)


class TestServer(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lt = fed_tracker(cls.tmp)
        cls.app = App(cls.cfg, live=cls.lt, db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_silent_connection_is_dropped(self):
        """Audit 5.6 (S-2): a connection that sends nothing (or a header announcing a body it never sends)
        gives its thread back after Handler.timeout instead of holding it for ever."""
        import socket
        from fis import server
        self.assertTrue(0 < server.Handler.timeout <= 60)
        old = server.Handler.timeout
        server.Handler.timeout = 0.5
        try:
            for opening in (b"", b"POST /api/settings HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 50\r\n\r\n"):
                with socket.create_connection(self.srv.server_address[:2], timeout=5) as sk:
                    if opening:
                        sk.sendall(opening)
                    t0 = time.monotonic()
                    while sk.recv(4096):       # an error answer may come first; then the server closes
                        pass
                    self.assertLess(time.monotonic() - t0, 4.0, "closed by the server, not by the test's 5 s")
        finally:
            server.Handler.timeout = old

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.headers, r.read()

    def getj(self, path):
        st, _h, body = self.get(path)
        return st, json.loads(body)

    def test_endpoints(self):
        for p in ("/api/health", "/api/system/current", "/api/system/%d" % fx.SYS_ID,
                  "/api/body/%d/1" % fx.SYS_ID, "/api/briefing", "/api/ship",
                  "/api/survey", "/api/live", "/api/vehicle"):
            st, js = self.getj(p)
            self.assertEqual(st, 200, p)
            self.assertIsInstance(js, dict, p)
        st, js = self.getj("/api/vehicle")                     # V1c
        self.assertIn("kinds", js["synthesis"])
        st, js = self.getj("/api/system/current")
        self.assertEqual(js["id64"], fx.SYS_ID)
        self.assertIn("time_here", js)                          # own-4 (None without visits or estimate)
        st, js = self.getj("/api/statistics")
        self.assertIn("systime", js)                            # own-4
        self.assertTrue(js["empty"])                            # the fixture has no Statistics event ...
        self.assertIn("history", js["crime"])                   # ... CMDR STATUS (5.3.0) is there all the same
        self.assertIn("legal", js["crime"]["live"])
        st, js = self.getj("/api/health")
        self.assertFalse(js["ai_at_runtime"])

    def test_positions_switch(self):
        """Z3a (5.3): ?pos=scan|now chooses where the bodies stand; without
        a choice the FIS decides (scan time until the orbit check holds)."""
        _s, auto = self.getj("/api/system/current")
        self.assertEqual(sorted(auto["positions"]), ["auto", "default", "mode", "orbit"])
        self.assertTrue(auto["positions"]["auto"])
        _s, scan = self.getj("/api/system/current?pos=scan")
        _s, now = self.getj("/api/system/%d?pos=now" % fx.SYS_ID)
        self.assertEqual((scan["positions"]["mode"], scan["positions"]["auto"]), ("scan", False))
        self.assertEqual((now["positions"]["mode"], now["positions"]["auto"]), ("now", False))
        _s, odd = self.getj("/api/system/current?pos=later")
        self.assertTrue(odd["positions"]["auto"])                # anything else: the FIS decides
        m, seen = self.app.model, []
        orig = m._system_bodies
        m._system_bodies = lambda p, db, rows, name, now: seen.append(now) or orig(p, db, rows, name, now)
        try:
            for pos in ("scan", "now"):
                with self.app._cache_lock:
                    self.app._cache.clear()
                self.getj("/api/system/current?pos=" + pos)
        finally:
            m._system_bodies = orig
        self.assertIsNone(seen[0])                               # scan time: not moved on
        self.assertIsInstance(seen[1], float)                    # now: moved to the present

    def test_json_gzip_when_asked(self):
        """R1: a JSON answer of 2 KB or more goes out gzip-compressed when the
        browser says it takes gzip; without that header it is plain."""
        import gzip as gz
        st, h, body = self.get("/api/statistics", {"Accept-Encoding": "gzip, deflate"})
        self.assertEqual(st, 200)
        self.assertEqual(h.get("Content-Encoding"), "gzip")
        self.assertEqual(h.get("Vary"), "Accept-Encoding")
        self.assertEqual(int(h.get("Content-Length")), len(body))
        data = json.loads(gz.decompress(body))
        self.assertIn("systime", data)
        st, h, plain = self.get("/api/statistics")
        self.assertIsNone(h.get("Content-Encoding"))
        self.assertEqual(json.loads(plain).keys(), data.keys())
        st, h, small = self.get("/api/health", {"Accept-Encoding": "gzip"})
        self.assertIsNone(h.get("Content-Encoding"), "small answers stay plain")

    def test_calls_today_with_own_requests(self):
        """A4: the cap counts the plugin's call log plus fis_calls.json."""
        import callcount
        base = self.app._calls_today().get("spansh", 0)
        try:
            self.app._note_own_calls({"spansh": 2})
            self.assertEqual(self.app._calls_today().get("spansh", 0), base + 2)
            self.assertEqual(callcount.today(self.app.own_calls_path).get("spansh"), 2)
        finally:
            try:
                os.remove(self.app.own_calls_path)
            except OSError:
                pass

    def test_brake_memory_is_bounded(self):
        """M12: addresses with nothing in their window are forgotten once more
        than TRACK_MAX are tracked."""
        from fis.server import Handler
        with Handler._brake_lock:
            saved = (dict(Handler._hits), dict(Handler._fails), dict(Handler._blocked))
            try:
                now = 1000.0
                for i in range(300):
                    Handler._hits["10.0.%d.%d" % (i // 250, i % 250)] = [now - 60]        # long ago
                Handler._hits["10.9.9.9"] = [now - 1]                                       # still counting
                Handler._blocked["10.8.8.8"] = now + 30
                Handler._blocked["10.7.7.7"] = now - 1
                Handler._prune(now)
                self.assertEqual(set(Handler._hits), {"10.9.9.9"})
                self.assertEqual(set(Handler._blocked), {"10.8.8.8"})
            finally:
                Handler._hits.clear(); Handler._hits.update(saved[0])        # noqa: E702
                Handler._fails.clear(); Handler._fails.update(saved[1])      # noqa: E702
                Handler._blocked.clear(); Handler._blocked.update(saved[2])  # noqa: E702

    def test_statistics_cached_and_days_whitelisted(self):
        """M2: ?days= only as a span the pages offer; M3: STATISTICS is built
        once while the database and the journals stay as they are."""
        from fis import server, stats
        self.assertEqual([server._days({"days": [v]}) for v in ("7", "30.0", "0", "3.5", "1e400", "x", "90")],
                         [7, 30, None, None, None, None, 90])
        calls = []
        real = stats.build_statistics
        stats.build_statistics = lambda *a, **k: calls.append(a[1:]) or real(*a, **k)
        try:
            for q in ("", "?days=7", "?days=7", "?days=7.0", "?days=3.14159"):
                self.assertEqual(self.getj("/api/statistics" + q)[0], 200)
        finally:
            stats.build_statistics = real
        # all time, 7 days - the repeats and 3.14159 (= all time) come from the cache
        self.assertLessEqual(len(calls), 2 + 1, calls)              # +1: a minute may turn over
        self.assertNotIn(("3.14159",), calls)

    def test_config_language(self):
        st, js = self.getj("/api/config")
        self.assertEqual(st, 200)
        self.assertIn(js["language"], ("en", "de"))
        self.assertNotIn("token", js)
        # 4.12: the file check for the banner - names only, never a path
        self.assertIn("ok", js["files"])
        self.assertNotIn(":\\", str(js["files"]))

    def test_404(self):
        for p in ("/api/body/%d/99" % fx.SYS_ID, "/api/nope", "/../fis/config.py"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(p)
            self.assertEqual(cm.exception.code, 404, p)
            cm.exception.close()

    def test_static_stays_in_the_web_folder(self):
        # S1 (CodeQL path-injection): raw paths, not cleaned up by urllib
        import http.client
        port = self.srv.server_address[1]
        for p in ("/../fis/config.py", "/%2e%2e/fis/config.py", "/js/../../fis/server.py",
                  "/..%5Cfis%5Cconfig.py", "/C:/Windows/win.ini", "//etc/passwd"):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", p)
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 404, p)
            c.close()

    def test_reads_need_a_localhost_host_without_lan(self):
        # 4.10.1: DNS rebinding - another site's page re-points its own name at
        # 127.0.0.1 and reads the API; its Host header gives it away
        import http.client
        port = self.srv.server_address[1]
        for host, want in (("127.0.0.1:%d" % port, 200), ("localhost:%d" % port, 200),
                           ("LOCALHOST:%d" % port, 200), ("[::1]:%d" % port, 200),
                           ("evil.example:%d" % port, 403), ("evil.example", 403),
                           ("127.0.0.1.evil.example:%d" % port, 403)) * 3:
            for path in ("/api/briefing", "/"):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.putrequest("GET", path, skip_host=True)
                c.putheader("Host", host)
                c.endheaders()
                r = c.getresponse()
                r.read()
                c.close()
                self.assertEqual(r.status, want, "%s %s" % (host, path))
        # refused hosts do not feed the brake: the own browser still gets in
        st, _js = self.getj("/api/briefing")
        self.assertEqual(st, 200)

    def test_survey_export(self):
        # M14: the survey sphere as a file
        st, h, body = self.get("/api/survey/export?format=csv")
        self.assertEqual(st, 200)
        self.assertIn('attachment; filename="shbox-survey-', h.get("Content-Disposition"))
        self.assertTrue(body.startswith(b"\xef\xbb\xbf"))           # BOM for Excel
        st, h, body = self.get("/api/survey/export?format=json")
        self.assertEqual(json.loads(body)["survey"]["start_system"], fx.SYS)

    def test_static_types(self):
        for p, want in (("/", "text/html; charset=utf-8"), ("/js/i18n.js", "text/javascript; charset=utf-8"),
                        ("/vendor/three/LICENSE", "application/octet-stream")):
            st, h, _b = self.get(p)
            self.assertEqual((st, h.get("Content-Type")), (200, want), p)

    def test_carriers_at_the_jump_target(self):
        # 11.11.: with a jump target the briefing names the carriers THERE
        from fis import carriers
        seen = []
        orig = carriers.carriers_here
        carriers.carriers_here = lambda id64, name, own, favs, now=None: seen.append((id64, name)) or []
        try:
            live = {"system": {"id64": 1, "name": "Here"}}
            self.app._cache.clear()
            self.app.carriers_here(dict(live, target={"name": "There", "id64": 2}))
            self.app._cache.clear()
            self.app.carriers_here(live)
        finally:
            carriers.carriers_here = orig
        self.assertEqual(seen, [(2, "There"), (1, "Here")])
        st, js = self.getj("/api/briefing")
        self.assertIn(js["carriers_where"], ("target", "here"))

    def test_static_revalidated_not_refetched(self):
        # 11.11.: a tablet fetched Three.js (1.3 MB) on every load - now 304
        import http.client
        port = self.srv.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/vendor/three/three.module.js")
        r = c.getresponse()
        r.read()
        etag = r.getheader("ETag")
        self.assertEqual((r.status, r.getheader("Cache-Control")), (200, "no-cache"))
        self.assertTrue(etag)
        c.request("GET", "/vendor/three/three.module.js", headers={"If-None-Match": etag})
        r = c.getresponse()
        self.assertEqual((r.status, r.read()), (304, b""))
        c.close()
        st, h, _b = self.get("/api/health")
        self.assertEqual(h.get("Cache-Control"), "no-store")            # data never cached

    def test_id64_beyond_range_is_400(self):
        """Audit 5.4 S-B6: an id64 beyond SQLite's INTEGER (or "²") overflowed in sqlite3 - a 500 with a
        stack trace in the console per request. Every route that takes an id64 answers 400."""
        from unittest import mock
        from fis import jsonsafe
        big, huge = str(2 ** 63), "1" + "0" * 30
        for path in ("/api/system/" + big, "/api/system/" + huge, "/api/body/%s/1" % huge, "/api/body/%d/%s"
                     % (fx.SYS_ID, huge), "/api/surface?sys=" + huge, "/api/surface?sys=%C2%B2"):
            with self.assertRaises(urllib.error.HTTPError, msg=path) as cm:
                self.get(path)
            self.assertEqual(cm.exception.code, 400, path)
            cm.exception.close()
        hdr = {"X-FIS-Settings": "1", "Origin": self.base, "Content-Type": "application/json"}

        def post(path, body):
            req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                         headers=hdr)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                e.close()
                return e.code
        with mock.patch.object(self.app, "carrier_now", return_value={"pos": [0.0, 0.0, 0.0], "system": "X"}):
            for path, body in (("/api/returnpoints", {"action": "add", "id64": huge}),
                               ("/api/returnpoints", {"action": "add", "id64": int(huge)}),
                               ("/api/returnpoints", {"action": "remove", "name": "x", "id64": 2 ** 63}),
                               ("/api/permitmarks", {"action": "add", "scope": "system", "name": "x",
                                                     "id64": int(huge)}),
                               ("/api/jumpplan/plan", {"id64": int(huge)}),
                               ("/api/wayfinder", {"action": "on", "goal": {"kind": "system", "id64": int(huge)}})):
                self.assertEqual(post(path, body), 400, "%s %s" % (path, body))
        self.assertEqual(self.getj("/api/system/%d" % fx.SYS_ID)[0], 200, "a real id64 as before")
        self.assertEqual((jsonsafe.to_id64(fx.SYS_ID), jsonsafe.to_id64(str(fx.SYS_ID)), jsonsafe.to_id64(5.0)),
                         (fx.SYS_ID, fx.SYS_ID, 5))
        for bad in (2 ** 63, -1, "²", "١٢", "12a", "", 1.5, True, None, [1], "9" * 20):
            self.assertIsNone(jsonsafe.to_id64(bad), repr(bad))
        self.assertEqual(jsonsafe.to_id64(2 ** 63 - 1), 2 ** 63 - 1)

    def test_no_framing_on_any_response(self):
        """Audit 5.4 S-B3: another site could show the FIS in a hidden frame and lure clicks on its own
        buttons (the frame is same-origin). Every response forbids framing - the 304 and errors too."""
        import http.client
        port = self.srv.server_address[1]
        want = ("DENY", "frame-ancestors 'none'")

        def ask(method, path, headers=None, body=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request(method, path, body=body, headers=headers or {})
            r = c.getresponse()
            r.read()
            c.close()
            return r.status, (r.getheader("X-Frame-Options"), r.getheader("Content-Security-Policy"))
        st, h = ask("GET", "/")
        self.assertEqual((st, h), (200, want))
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/js/i18n.js")
        r = c.getresponse()
        r.read()
        etag = r.getheader("ETag")
        c.close()
        for method, path, hdr, body, code in (("GET", "/api/health", None, None, 200),
                                              ("GET", "/js/i18n.js", {"If-None-Match": etag}, None, 304),
                                              ("GET", "/nope.html", None, None, 404),
                                              ("HEAD", "/", None, None, 200),
                                              ("POST", "/api/settings", {"Content-Type": "application/json"},
                                               b"{}", 403),
                                              ("BREW", "/", None, None, 501)):
            st, h = ask(method, path, hdr, body)
            self.assertEqual((st, h), (code, want), "%s %s" % (method, path))

    def test_sse(self):
        req = urllib.request.Request(self.base + "/api/events")
        r = urllib.request.urlopen(req, timeout=5)
        try:
            self.assertEqual(r.headers.get_content_type(), "text/event-stream")
            first = r.readline().decode()
            self.assertEqual(first.strip(), "event: snapshot")
            r.readline()
            r.readline()
            self.app.hub.publish("jump", {"x": 1})
            ev = r.readline().decode().strip()
            data = r.readline().decode().strip()
            self.assertEqual(ev, "event: jump")
            self.assertEqual(json.loads(data[len("data: "):]), {"x": 1})
        finally:
            r.close()


class TestDbWatch(_Base):
    def test_db_change_publishes_scan(self):
        import time
        app = App(self.cfg, live=fed_tracker(self.tmp), db=self.db)
        q = app.hub.subscribe()
        app.watch_db(interval=0.05)
        try:
            time.sleep(0.15)
            future = time.time() + 10
            os.utime(self.db_path, (future, future))
            ev = q.get(timeout=2)
            self.assertEqual(ev[0], "scan")
            self.assertEqual(ev[1]["source"], "db")
        finally:
            app.stop()


class TestPing(_Base):
    """A quiet game: the event stream still sends a named ping with the
    watchdog state - the page's watchdog can see it (SSE comments it cannot)."""
    def test_ping_when_quiet(self):
        from fis.server import Handler
        app = App(self.cfg, live=fed_tracker(self.tmp), db=self.db)
        old = Handler.PING_S
        Handler.PING_S = 0.3
        srv = make_server(app, host="127.0.0.1", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/events" % srv.server_address[1], timeout=5)
            seen = []
            for _ in range(40):
                ln = r.readline().decode("utf-8").strip()
                seen.append(ln)
                if ln == "event: ping":
                    data = json.loads(r.readline().decode("utf-8")[len("data: "):])
                    self.assertIn("journal_rewrites", data)
                    self.assertIn("poll_age_s", data)
                    break
            else:
                self.fail("no ping: %r" % seen[-5:])
            r.close()
        finally:
            Handler.PING_S = old
            srv.shutdown()
            srv.server_close()


class TestSettings(_Base):
    """The settings page: game PC only, FIS page only (custom header, origin)."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.cfg.port = cls.srv.server_address[1]
        cls.base = "http://127.0.0.1:%d" % cls.cfg.port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _post(self, body, headers):
        req = urllib.request.Request(self.base + "/api/settings", data=json.dumps(body).encode(),
                                     headers=dict({"Content-Type": "application/json"}, **headers), method="POST")
        return urllib.request.urlopen(req, timeout=5)

    def test_read(self):
        with urllib.request.urlopen(self.base + "/api/settings", timeout=5) as r:
            d = json.loads(r.read())
        self.assertIn(d["language"], ("en", "de"))
        self.assertFalse(d["lan"])

    def test_post_from_a_rebound_name_is_refused(self):
        """Audit 5.6 (H-1): a name re-pointed at 127.0.0.1 (DNS rebinding) is refused by the settings POST
        like by the other write paths - by its Host, not only by the Origin list (which a request without
        an Origin header passed)."""
        port = self.srv.server_address[1]
        for headers in ({"X-FIS-Settings": "1", "Host": "evil.example:%d" % port, "Origin": "http://evil.example:%d" % port},
                        {"X-FIS-Settings": "1", "Host": "evil.example:%d" % port}):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self._post({"language": "de"}, headers)
            self.assertEqual(cm.exception.code, 403, headers)
            cm.exception.close()

    def test_post_needs_header_and_own_origin(self):
        for headers in ({}, {"X-FIS-Settings": "1", "Origin": "http://evil.example"}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self._post({"language": "de"}, headers)
            self.assertEqual(e.exception.code, 403)
            e.exception.close()

    def test_post_saves(self):
        with self._post({"language": "de", "open_browser": False, "lan": False},
                        {"X-FIS-Settings": "1", "Origin": self.base}) as r:
            d = json.loads(r.read())
        self.assertTrue(d["saved"])
        self.assertEqual(d["language"], "de")
        with open(self.cfg.ini_path, encoding="utf-8") as fh:
            ini = fh.read()
        self.assertIn("language = de", ini)
        self.assertIn("open_browser = false", ini)

    def test_post_odd_numbers_and_failures_answer(self):
        """A2 (audit 21.11.): {"sell_mcr": 1e400} is inf after json.loads,
        int(inf) raised OverflowError and do_POST had no guard - the
        connection broke instead of an answer. Now 400 for the bad limit and
        500 for any other failure of a writing call."""
        from unittest import mock
        from fis import server
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}
        before = dict(self.cfg.unsold)
        for bad in (1e400, -1e400, "nan", [1], {"a": 1}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self._post({"unsold": {"sell_mcr": bad}}, hdr)
            self.assertEqual(e.exception.code, 400, bad)
            e.exception.close()
        self.assertEqual(self.cfg.unsold, before)
        boom = mock.Mock(side_effect=RuntimeError("boom"))
        with mock.patch.dict(server._POST_ROUTES, {"/api/settings": boom}),                 mock.patch("traceback.print_exc"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self._post({"language": "en"}, hdr)
        self.assertEqual(e.exception.code, 500)
        self.assertNotIn(b"boom", e.exception.read())
        e.exception.close()

    def test_controls_only_when_switched_on(self):
        """FG1: off by default - then the Bindings folder is not even read;
        on (saved in fis.ini), the bindings and the active fire group."""
        from unittest import mock
        from fis import bindings
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}

        def get():
            with urllib.request.urlopen(self.base + "/api/controls", timeout=5) as r:
                return json.loads(r.read())
        self.cfg.show_controls = False
        with mock.patch.object(bindings, "read", side_effect=AssertionError("read while off")):
            self.assertEqual(get(), {"enabled": False})
        with self._post({"show_controls": True}, hdr) as r:
            self.assertTrue(json.loads(r.read())["show_controls"])
        with open(self.cfg.ini_path, encoding="utf-8") as fh:
            self.assertIn("show_controls = true", fh.read())
        fake = {"presets": {"ship": "Custom"}, "files": ["Custom.4.2.binds"], "builtin": [],
                "parts": {"ship": [{"action": "LandingGearToggle", "label": "Landing gear", "keys": ["L"]}]}}
        with mock.patch.object(bindings, "read", return_value=fake), \
                mock.patch.object(self.app, "live_state", lambda: {"status": {"fire_group": 1}}):
            d = get()
        self.assertTrue(d["enabled"])
        self.assertEqual((d["fire_group"], d["parts"]["ship"][0]["keys"]), (1, ["L"]))
        with self._post({"show_controls": False}, hdr) as r:
            self.assertFalse(json.loads(r.read())["show_controls"])

    def test_carriers_nearby_endpoint(self):
        """H2: only from the FIS page, only with a position, offline says so."""
        from unittest import mock
        asked, deeps = [], []

        class FakeLookup:
            def nearby(self, pos, deep=False):
                asked.append(pos)
                deeps.append(deep)
                return {"checked": "2026-11-13T21:00:00Z", "ref": pos, "cached": False,
                        "carriers": [{"callsign": "JFM-21Z", "distance": 5.0}]}
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}

        def post(headers):
            req = urllib.request.Request(self.base + "/api/carriers/nearby", data=b"{}", method="POST",
                                         headers=dict({"Content-Type": "application/json"}, **headers))
            return urllib.request.urlopen(req, timeout=5)

        def answer():
            # Befund 6 (5.2.0): the handler answers 202 at once, a worker asks Spansh
            with post(hdr) as r:
                self.assertEqual(r.status, 202)
                self.assertEqual(json.loads(r.read()), {"job": "nearby", "pending": True})
            for _ in range(100):
                with urllib.request.urlopen(self.base + "/api/jobs?key=nearby", timeout=5) as r:
                    j = json.loads(r.read())
                if not j["pending"]:
                    return j
                time.sleep(0.02)
            self.fail("the job never finished")
        with mock.patch.object(self.app, "lookup", FakeLookup()):
            with self.assertRaises(urllib.error.HTTPError) as e:
                post({})
            self.assertEqual(e.exception.code, 403)
            e.exception.close()
            self.assertEqual(asked, [])
            with mock.patch.object(self.app, "live_state", lambda: {"system": {"pos": [1, 2, 3]}}):
                j = answer()
            d = j["result"]
            self.assertEqual((j["code"], d["carriers"][0]["callsign"], asked), (200, "JFM-21Z", [[1.0, 2.0, 3.0]]))
            with mock.patch.object(self.app, "live_state", lambda: {"system": {"pos": [9000.0, 0.0, 9000.0]}}):
                answer()
            self.assertEqual(deeps, [True, True])           # always up to 5000 ly: the rescue list needs no border
            with mock.patch.object(self.app, "live_state", lambda: {"system": {"pos": "garbage"}}):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    post(hdr)
                self.assertEqual(e.exception.code, 409)
                e.exception.close()
        with mock.patch.object(self.app.lookup, "nearby", lambda pos, deep=False: {"error": "offline"}), \
                mock.patch.object(self.app, "live_state", lambda: {"system": {"pos": [1, 2, 3]}}):
            j = answer()
            self.assertEqual((j["code"], j["result"]["error"]), (409, "offline"))
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/api/jobs?key=nothing", timeout=5)
        self.assertEqual(e.exception.code, 404)
        e.exception.close()

    def test_internal_error_tells_no_details(self):
        """N10: a failure answers 500 without the exception's text (paths,
        names) - that stays in the FIS console."""
        from unittest import mock
        from fis import server
        boom = RuntimeError(r"C:\Users\Someone\secret.sqlite is locked")
        with mock.patch.object(server.Handler, "_api", side_effect=boom), \
                mock.patch("traceback.print_exc"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.base + "/api/health", timeout=5)
        body = e.exception.read().decode("utf-8", "replace")
        e.exception.close()
        self.assertEqual(e.exception.code, 500)
        self.assertIn("internal error", body)
        self.assertNotIn("secret", body)
        self.assertNotIn("RuntimeError", body)

    def test_unsold_limits(self):
        """4.11: the UNSOLD DATA limits are read, saved, clamped; a bad value
        changes nothing at all, not even the other fields of the request."""
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}
        with urllib.request.urlopen(self.base + "/api/settings", timeout=5) as r:
            d = json.loads(r.read())
        self.assertEqual(d["unsold_defaults"], {"sell_mcr": 50, "sell_systems": 100,
                                                "moderate_mcr": 50, "high_mcr": 100})
        with self._post({"unsold": {"moderate_mcr": "200", "high_mcr": 150, "sell_mcr": 300,
                                    "sell_systems": 0}}, hdr) as r:
            d = json.loads(r.read())
        # high never below moderate, at least 1 system
        self.assertEqual(d["unsold"], {"sell_mcr": 300, "sell_systems": 1, "moderate_mcr": 200, "high_mcr": 200})
        with open(self.cfg.ini_path, encoding="utf-8") as fh:
            ini = fh.read()
        self.assertIn("unsold_moderate_mcr = 200", ini)
        lang = self.cfg.language
        with self.assertRaises(urllib.error.HTTPError) as e:
            self._post({"language": "en" if lang == "de" else "de", "unsold": {"high_mcr": "lots"}}, hdr)
        self.assertEqual(e.exception.code, 400)
        e.exception.close()
        self.assertEqual((self.cfg.unsold["high_mcr"], self.cfg.language), (200, lang))


class TestLanToken(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.lan = True
        cls.cfg.token = "secret-token"
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.cfg.lan = False

    def _lan(self, path, **headers):
        """A request as from the tablet: addressed to this PC's LAN address."""
        headers.setdefault("Host", "192.168.0.10:%d" % self.srv.server_address[1])
        return urllib.request.Request(self.base + path, headers=headers)

    def test_token(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self._lan("/api/health"), timeout=5)
        self.assertEqual(cm.exception.code, 401)
        cm.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self._lan("/api/health?token=wrong"), timeout=5)
        cm.exception.close()
        with urllib.request.urlopen(self._lan("/api/health?token=secret-token"), timeout=5) as r:
            self.assertEqual(r.status, 200)
        with urllib.request.urlopen(self._lan("/api/ship", **{"X-FIS-Token": "secret-token"}), timeout=5) as r:
            self.assertEqual(r.status, 200)

    def test_non_ascii_token_is_a_plain_401(self):
        """A1 (audit 21.11.): a token with non-ASCII characters got no answer
        at all (TypeError in compare_digest) and was never counted as a try."""
        from unittest import mock
        from fis.server import Handler
        counted = []
        with mock.patch.object(Handler, "_note_fail", lambda h: counted.append(1)):
            for q in ("token=%C3%BC", "token=secret-t%C3%B6ken", "token=%FF"):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(self._lan("/api/health?" + q), timeout=5)
                self.assertEqual(cm.exception.code, 401, q)
                cm.exception.close()
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(self._lan("/api/health", **{"X-FIS-Token": "ü"}), timeout=5)
            self.assertEqual(cm.exception.code, 401)
            cm.exception.close()
        self.assertEqual(len(counted), 4, "every wrong token counts for the brake")

    def test_this_pc_needs_no_token(self):
        """5.0.1 (user 20.11.): with LAN on, the app and Chrome on the game PC
        got 'token required' or a bare page - the PC itself passes now."""
        for path in ("/", "/api/health", "/css/fis.css"):
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                self.assertEqual(r.status, 200, path)
                self.assertIsNone(r.headers.get("Set-Cookie"), path)   # no token given, none set
        req = urllib.request.Request(self.base + "/api/health", headers={"Host": "evil.example:80"})
        with self.assertRaises(urllib.error.HTTPError) as cm:      # another site's name: not this PC
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 401)
        cm.exception.close()

    def test_page_cookie_with_a_non_ascii_token(self):
        # S-02 (audit 05.12.): the cookie check compares as bytes too - a
        # non-ASCII ?token= is a plain 401, never a TypeError in the handler
        from fis import server as server_mod
        self.assertFalse(server_mod.same_token("ü", "secret-token"))
        self.assertTrue(server_mod.same_token("secret-token", "secret-token"))
        h = server_mod.Handler.__new__(server_mod.Handler)
        h.app = self.app
        self.assertEqual(h._token_cookie({"token": ["ü"]}), "")
        self.assertIn("fis_token=secret-token;", h._token_cookie({"token": ["secret-token"]}))

    def test_page_cookie_is_the_stored_token(self):
        # the cookie carries the stored token - nothing a request sends ends
        # up in a header (S1: CodeQL http-response-splitting)
        with urllib.request.urlopen(self._lan("/?token=secret-token"), timeout=5) as r:
            cookie = r.headers.get("Set-Cookie", "")
            etag = r.headers.get("ETag")
        self.assertIn("fis_token=secret-token;", cookie)
        self.assertIn("Max-Age=%d" % (30 * 86400), cookie)       # kept across browser restarts
        # 5.0.1: the page from the browser's cache (304) sets it too
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        c.request("GET", "/?token=secret-token", headers={"If-None-Match": etag,
                                                          "Host": "192.168.0.10"})
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 304)
        self.assertIn("fis_token=secret-token;", r.getheader("Set-Cookie") or "")
        c.request("GET", "/?token=secret-token%0d%0aX-Evil:%201", headers={"Host": "192.168.0.10"})
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 401)               # not the stored token
        self.assertIsNone(r.getheader("X-Evil"))
        c.request("GET", "/?token=wrong")             # this PC too: a wrong token given is wrong
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 401)
        self.assertIsNone(r.getheader("Set-Cookie"))
        c.close()


if __name__ == "__main__":
    unittest.main()


class TestPortBusy(unittest.TestCase):
    """Second double-click: port taken -> clear message, exit code 2, no traceback."""

    def test_port_busy(self):
        import contextlib
        import io
        import socket
        from fis import server as srv_mod
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        ini = os.path.join(tempfile.gettempdir(), "fis-test-none.ini")
        out = io.StringIO()
        try:
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
                rc = srv_mod.main(["--ini", ini, "--no-setup", "--port", str(port),
                                   "--db", os.path.join(tmp, "none.sqlite"), "--journal", tmp])
        finally:
            sock.close()
        self.assertEqual(rc, 2)
        self.assertIn("in use", out.getvalue())
