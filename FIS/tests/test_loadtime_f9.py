# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F9 (5.4): the live pages answer at once, their archive parts "loading".

Before F9 a live page asked during the start-up scan of the journals built
its journal parts from an empty archive: SHIP without unsold data, hazards
or synthesis, SYSTEM without its places, BRIEFING without the carriers at
the target, GALAXY without your path - and some of it was cached. Now,
while the archive is not loaded, these endpoints answer with their live
and database core, the journal parts None and ``"archive": "loading"``,
and nothing built without the archive is cached; once it is loaded the
answers are the settled ones (the same as a FIS that was never held, and
as the code before F9 - ``python -m tests.test_loadtime_f9 dump <file>``
writes them for that comparison). The scan is held with an Event, as in
test_loadtime_f2."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import model, shipview, synthesis
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

FILE = "Journal.2026-12-01T090000.01.log"
SYS, SYS_ID, NEXT, NEXT_ID = fx.SYS, fx.SYS_ID, fx.NEXT, fx.NEXT_ID
BODY = fx.SYS + " 1"

# the spec's F9 table: endpoint -> the parts that wait for the archive
PARTS = {
    "/api/system/current": ("poi", "nav_beacon", "time_here", "carrier", "carrier_incoming", "bio_multi"),
    "/api/system/%d" % NEXT_ID: ("poi", "nav_beacon", "time_here", "carrier", "carrier_incoming", "bio_multi"),
    "/api/body/%d/1" % SYS_ID: ("dss", "ring_spots"),
    "/api/briefing": ("carriers_here", "dead_end", "bio_target"),
    "/api/display": (),
    "/api/shipstatus": ("unsold", "hazards", "jumponium", "synthesis", "emergency"),
    "/api/vehicle": ("synthesis",),
    "/api/surface?sys=%d&body=%s" % (SYS_ID, BODY.replace(" ", "%20")): (),
    "/api/survey": ("forecast",),
    "/api/mining/live": ("ratio", "advice", "room_t", "limpets_for_t", "full_in_min", "collectors", "odds",
                         "balance", "pending_t", "junk", "session_ratio", "calib"),
    "/api/galaxy": ("path", "carrier", "carrier_now", "stats", "fav_carriers"),
    "/api/returnpoints": ("carrier",),
    "/api/biotarget": (),
    "/api/nexthop": ("dead_end",),             # final review (5.4)
}
# the live and database core each answers with at once
CORE = {
    "/api/system/current": ("name", "bodies", "positions", "route"),
    "/api/system/%d" % NEXT_ID: ("name", "positions"),
    "/api/body/%d/1" % SYS_ID: ("name", "bio", "rings", "report"),
    "/api/briefing": ("target", "navroute", "wayfinder"),
    "/api/display": ("pages", "tasks", "situation"),
    "/api/shipstatus": ("ship", "modules", "panel", "logistics"),
    "/api/vehicle": ("generated",),
    "/api/surface?sys=%d&body=%s" % (SYS_ID, BODY.replace(" ", "%20")): ("body", "bio_all"),
    "/api/survey": ("systems",),
    "/api/mining/live": ("limpets", "goods", "capacity"),
    "/api/galaxy": ("systems", "spheres", "you", "boxels"),
    "/api/returnpoints": ("points", "paused"),
    "/api/biotarget": ("targets",),
    "/api/nexthop": ("from", "range_ly", "rows", "total"),
}
# what changes with the clock between two answers, not with the archive -
# and the database file's change time (each FIS here has its own copy)
VOLATILE = {"generated", "left_s", "age_s", "age_min", "ago", "last_wave_ago", "sig", "sys_sig"}
# the caches that hold what is built from the archive
ARCHIVE_KEYS = ("sys:", "galaxy:", "surface_answer", "display_stations", "debrief", "carriers_here",
                "forecast_inputs", "systime:visits")


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-12-%sZ" % ts, "event": ev}, **kw)


_BIO = [{"Genus": "$Codex_Ent_Bacterial_Genus_Name;", "Genus_Localised": "Bacterium",
         "Species": "$Codex_Ent_Bacterial_01_Name;", "Species_Localised": "Bacterium Aurasus",
         "Value": 1000000, "Bonus": 0}]
_CARRIER = dict(CarrierID=3700000001, CarrierType="FleetCarrier", Callsign="OWN-001", Name="MY OWN",
                FuelLevel=600, DockingAccess="all", AllowNotorious=False,
                Finance={"CarrierBalance": 1000000000, "ReserveBalance": 0, "AvailableBalance": 1000000000},
                SpaceUsage={"TotalCapacity": 25000, "Crew": 6000, "Cargo": 100, "CargoSpaceReserved": 0,
                            "ShipPacks": 0, "ModulePacks": 0, "FreeSpace": 18900})
# invented: one commander with a carrier parked at the jump target, a visit to
# the current system (a station, a carrier seen, a nav beacon), a bio sale,
# a synthesis, a heat warning and a mining run
EVS = [
    _e("01T09:00:00", "Fileheader", gameversion="4.2", part=1),
    _e("01T09:00:01", "Commander", FID="F9", Name="Tester"),
    _e("01T09:00:02", "Materials", Raw=[{"Name": n, "Count": 30} for n in
                                        ("carbon", "vanadium", "germanium", "cadmium", "niobium", "arsenic",
                                         "polonium", "yttrium", "iron", "nickel", "sulphur", "phosphorus")],
       Manufactured=[], Encoded=[]),
    _e("01T09:00:03", "LoadGame", FID="F9", Commander="Tester", Ship="cobramkiii", ShipID=1,
       ShipName="Probe", ShipIdent="PR-01", Credits=5000000, FuelLevel=10.0, FuelCapacity=16.0),
    _e("01T09:00:06", "Loadout", Ship="cobramkiii", ShipID=1, ShipName="Probe", ShipIdent="PR-01",
       HullValue=100000, ModulesValue=200000, Rebuy=15000, UnladenMass=300.0, CargoCapacity=16, MaxJumpRange=30.0,
       FuelCapacity={"Main": 16.0, "Reserve": 0.5},
       Modules=[{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size4_class5", "On": True, "Priority": 0,
                 "Health": 1.0}]),
    _e("01T09:00:07", "CarrierStats", **_CARRIER),
    _e("01T09:00:08", "CarrierLocation", CarrierType="FleetCarrier", CarrierID=3700000001,
       StarSystem=NEXT, SystemAddress=NEXT_ID, BodyID=0),
    _e("01T10:00:00", "FSDJump", StarSystem=SYS, SystemAddress=SYS_ID, StarPos=[100.0, -20.0, 50.0],
       JumpDist=5.0, FuelUsed=0.5, FuelLevel=10.0, Body=SYS + " A", BodyID=0, BodyType="Star"),
    _e("01T10:00:05", "FSSSignalDiscovered", SystemAddress=SYS_ID, SignalType="FleetCarrier",
       SignalName="SILVER WREN K4T-9PB", IsStation=True),
    _e("01T10:00:06", "FSSSignalDiscovered", SystemAddress=SYS_ID, SignalType="StationCoriolis",
       SignalName="Testia Port", IsStation=True),
    _e("01T10:00:07", "NavBeaconScan", SystemAddress=SYS_ID, NumBodies=4),
    _e("01T10:05:00", "Docked", StationName="Testia Port", StationType="Coriolis", MarketID=5001,
       StarSystem=SYS, SystemAddress=SYS_ID, DistFromStarLS=120.0,
       StationServices=["dock", "refuel", "repair"], LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("01T10:06:00", "SellOrganicData", MarketID=5001, BioData=_BIO),
    _e("01T10:10:00", "Undocked", StationName="Testia Port", MarketID=5001),
    _e("01T10:20:00", "HeatWarning"),
    _e("01T10:21:00", "Synthesis", Name="Limpet Basic",
       Materials=[{"Name": "iron", "Count": 10}, {"Name": "nickel", "Count": 10}]),
    _e("01T12:00:00", "LaunchDrone", Type="Prospector"),
    _e("01T12:00:10", "ProspectedAsteroid", Materials=[{"Name": "Gold", "Proportion": 20.0}],
       Content="$AsteroidMaterialContent_High;", Remaining=100.0),
    _e("01T12:01:00", "MiningRefined", Type="$gold_name;", Type_Localised="Gold"),
    _e("01T13:00:00", "FSDJump", StarSystem="Testia Far", SystemAddress=1000009, StarPos=[110.0, -20.0, 50.0],
       JumpDist=10.0, FuelUsed=0.8, FuelLevel=9.0),
]


def write_journal(dirname):
    with open(os.path.join(dirname, FILE), "w", encoding="utf-8") as fh:
        for e in EVS:
            fh.write(json.dumps(e) + "\r\n")


def strip(v):
    """An answer without what only the clock changes."""
    if isinstance(v, dict):
        return {k: strip(x) for k, x in v.items() if k not in VOLATILE}
    if isinstance(v, list):
        return [strip(x) for x in v]
    return v


class _Server:
    """A FIS over the invented journal (EDDiscovery archive off, cockpit
    displays on), the live state of tests.fixtures (in SYS, target NEXT)."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f9-")
        write_journal(self.tmp)
        db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        with sqlite3.connect(db) as cx:           # the bio planet's genus, for the value of the sale
            cx.execute("UPDATE bodies SET genuses = 'Bacterium' WHERE name = ?", (BODY,))
        cx.close()
        cfg = make_cfg(db, self.tmp)
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        cfg.displays = True
        self.app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        self.srv = make_server(self.app, host="127.0.0.1", port=0)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"{}")

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class _Held:
    """The start-up scan as server.main starts it (thread fis-archive),
    held inside the reading of the first journal until released."""

    def __init__(self, archive):
        self.entered, self.release = threading.Event(), threading.Event()
        real = Archive._fresh

        def held(this, *a):
            self.entered.set()
            self.release.wait(30)
            return real(this, *a)
        self.patch = mock.patch.object(Archive, "_fresh", held)
        self.patch.start()
        self.th = threading.Thread(target=lambda: archive.refresh(force=True), name="fis-archive", daemon=True)
        self.th.start()
        assert self.entered.wait(10), "the scan did not start"

    def done(self):
        self.release.set()
        self.th.join(30)
        self.patch.stop()


def _modules():
    """The module caches that keep what is built from the archive."""
    return (dict(shipview._UNSOLD_CACHE), dict(synthesis._cache), dict(model._PROSPECTS))


def _page(out, pid):
    return next(p for p in out["pages"] if p["id"] == pid)


def settled():
    """The settled answer of every F9 endpoint (a FIS that was never held)."""
    s = _Server()
    try:
        out = {}
        for path in PARTS:
            code, got = s.get(path)
            out[path] = {"code": code, "body": strip(got)}
        return out
    finally:
        s.close()


class LoadingTest(unittest.TestCase):
    def setUp(self):
        self.s = _Server()
        self.addCleanup(self.s.close)

    def test_settled_answers_carry_the_journal_parts(self):
        """The fixture is worth the test: settled, every named part is there."""
        for path, parts in PARTS.items():
            with self.subTest(path=path):
                code, out = self.s.get(path)
                self.assertEqual(code, 200)
                self.assertNotIn("archive", out)
                self.assertTrue(out.get("you") or path != "/api/galaxy")
        _c, sysr = self.s.get("/api/system/current")
        self.assertTrue([p for p in sysr["poi"] if p["kind"] == "carrier"], "a carrier seen here")
        self.assertEqual(sysr["nav_beacon"]["bodies"], 4)
        self.assertIsNotNone(sysr["time_here"])
        self.assertEqual(self.s.get("/api/system/%d" % NEXT_ID)[1]["carrier"]["callsign"], "OWN-001")
        _c, b = self.s.get("/api/briefing")
        self.assertEqual([c["callsign"] for c in b["carriers_here"]], ["OWN-001"])
        _c, sh = self.s.get("/api/shipstatus")
        for k in ("unsold", "hazards", "jumponium", "synthesis", "emergency"):
            self.assertIsNotNone(sh[k], k)
        self.assertTrue(sh["synthesis"]["recipes"], "the limpet recipe")
        self.assertTrue(sh["hazards"]["items"], "the heat warning")
        _c, g = self.s.get("/api/galaxy")
        self.assertTrue(g["path"] and g["carrier_now"] and g["stats"]["jumps"])
        _c, bt = self.s.get("/api/biotarget")
        self.assertEqual(next(x for x in bt["targets"] if x["name"] == "Bacterium Aurasus")["value"], 1000000)
        _c, rp = self.s.get("/api/returnpoints")
        self.assertEqual(rp["carrier"], {"system": NEXT})
        _c, sf = self.s.get(next(p for p in PARTS if p.startswith("/api/surface")))
        self.assertTrue(any(r.get("value") for r in sf["bio_all"]["rows"]), "a value from the sale")
        _c, d = self.s.get("/api/display")
        self.assertIsNotNone(_page(d, "debrief")["debrief"])
        self.assertIsNotNone(self.s.get("/api/nexthop")[1]["dead_end"])

    def test_loading_while_the_scan_runs(self):
        app = self.s.app
        held = _Held(app.archive)
        try:
            cache, mods = set(app._cache), _modules()
            for path, parts in PARTS.items():
                with self.subTest(path=path):
                    code, out = self.s.get(path)
                    self.assertEqual(code, 200)
                    self.assertEqual(out.get("archive"), "loading")
                    self.assertNotIn("pending", out)
                    for k in parts:
                        self.assertIn(k, out)
                        self.assertIsNone(out[k], k)
                    for k in CORE[path]:
                        self.assertIn(k, out)
            new = set(app._cache) - cache
            self.assertEqual([k for k in new if k.startswith(ARCHIVE_KEYS)], [],
                             "nothing built without the archive is cached")
            self.assertEqual(app.archive._memos, {}, "no archive memo from the empty archive")
            self.assertEqual(_modules(), mods, "no module cache from the empty archive")
            self.assertFalse(app.archive.loaded.is_set())
        finally:
            held.done()

    def test_no_empty_journal_answers(self):
        """Never an empty carrier list, unsold data, synthesis or path built
        from 0 events - and the pages' own parts say "loading"."""
        held = _Held(self.s.app.archive)
        try:
            _c, d = self.s.get("/api/display")
            deb, tgt = _page(d, "debrief"), _page(d, "target")
            self.assertEqual((deb["debrief"], deb.get("archive")), (None, "loading"))
            self.assertIsNone(tgt["station"])
            self.assertEqual(self.s.get("/api/briefing")[1]["carriers_here"], None)
            _c, b = self.s.get("/api/biotarget")
            self.assertTrue(all(x["value"] is None for x in b["targets"]), "no value from 0 sales")
            _c, sf = self.s.get(next(p for p in PARTS if p.startswith("/api/surface")))
            self.assertFalse(any("value" in r for r in sf["bio_all"]["rows"]))
            _c, rp = self.s.get("/api/returnpoints")
            self.assertTrue(all(p.get("dist_carrier") is None for p in rp["points"]))
        finally:
            held.done()

    def test_release_gives_the_settled_answer(self):
        # one wall clock for both answers: an "x min ago" or a day window must not cross a boundary
        # between them (the comparison stays strict); monotonic time and the waits run on
        clock = mock.patch("time.time", return_value=time.time())
        clock.start()
        self.addCleanup(clock.stop)
        app = self.s.app
        held = _Held(app.archive)
        for path in PARTS:
            self.assertEqual(self.s.get(path)[1].get("archive"), "loading", path)
        held.done()
        self.assertTrue(app.archive.loaded.wait(10))
        want = settled()
        for path in PARTS:
            with self.subTest(path=path):
                code, out = self.s.get(path)
                self.assertEqual(code, want[path]["code"])
                self.assertNotIn("archive", out)
                self.assertEqual(strip(out), want[path]["body"])


# F9 review: every POST that writes (or reads) a user file under the commander, with a body
CMDR_POSTS = {
    "/api/carriers/favourite": {"callsign": "K4T-9PB", "on": True},
    "/api/carriers/lookup": {"callsign": "K4T-9PB"},
    "/api/carriers/nearby": {},
    "/api/jumpplan/plan": {"name": NEXT},
    "/api/jumpplan/clear": {},
    "/api/jumpplan/import": {"text": "System Name,Distance\r\nA,1\r\n"},
    "/api/jumpplan/full": {"report": True},
    "/api/jumpplan/online": {},
    "/api/ship/lost_hidden": {"reset": True},
    "/api/unsold/sold": {"parts": ["explo", "bio"]},
    "/api/wayfinder": {"action": "off"},
    "/api/returnpoints": {"action": "add", "name": SYS, "id64": SYS_ID},
    "/api/targetbuild": {"text": "{}"},
    "/api/targetbuild/remove": {"ship_id": 7},
}
# after the release, these write under the commander now known (the rest asks online or needs a plan)
WRITES = {"/api/carriers/favourite": "favourites.json", "/api/ship/lost_hidden": None,
          "/api/unsold/sold": "learn_reset.json", "/api/wayfinder": "wayfinder_mode.json",
          "/api/returnpoints": "return_points.json"}


def _files(d):
    """The temp FIS folder's files with their size and change time."""
    return {n: (os.path.getsize(os.path.join(d, n)), os.path.getmtime(os.path.join(d, n))) for n in os.listdir(d)}


class CommanderWriteTest(unittest.TestCase):
    """F9 review: while the journals are read and the commander is not known,
    no POST writes a user file under "no commander" (it would vanish once the
    commander is known): 409 {"pending": true, "reason": "archive"}, nothing
    written. After the release the write goes under the commander. All in a
    temp folder - never a real user file."""

    def setUp(self):
        self.s = _Server()
        self.addCleanup(self.s.close)

    def post(self, path, body, page=True):
        req = urllib.request.Request(self.s.base + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers=dict({"Content-Type": "application/json"},
                                                  **({"X-FIS-Settings": "1"} if page else {})))
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"{}")

    def test_route_list_is_every_commander_post(self):
        from fis import server
        self.assertEqual(set(server._COMMANDER_POSTS), set(CMDR_POSTS))
        self.assertLessEqual(set(CMDR_POSTS), set(server._POST_ROUTES))

    def test_no_write_while_loading_then_under_the_commander(self):
        app = self.s.app
        # F10 (5.4): the commander comes from the newest journal while loading -
        # here the game has just begun a new one, no login in it yet
        with open(os.path.join(self.s.tmp, "Journal.2026-12-02T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(_e("02T09:00:00", "Fileheader", gameversion="4.2", part=1)) + "\r\n")
        held = _Held(app.archive)
        try:
            before = _files(self.s.tmp)
            for path, body in CMDR_POSTS.items():
                with self.subTest(path=path):
                    code, out = self.post(path, body)
                    self.assertEqual(code, 409)
                    self.assertEqual((out.get("pending"), out.get("reason")), (True, "archive"))
                    self.assertIn("error", out)
            self.assertEqual(_files(self.s.tmp), before, "no user file written while loading")
            self.assertEqual(self.post("/api/returnpoints", CMDR_POSTS["/api/returnpoints"], page=False)[0], 403,
                             "without the page's locks still 403")
            self.assertEqual(app.return_points.get(None), [])
        finally:
            held.done()
        self.assertTrue(app.archive.loaded.wait(10))
        self.assertEqual(app.fid(), "F9")
        for path, name in WRITES.items():
            with self.subTest(path=path):
                code, out = self.post(path, CMDR_POSTS[path])
                self.assertEqual(code, 200, out)
                if name:
                    with open(os.path.join(self.s.tmp, name), encoding="utf-8") as fh:
                        self.assertIn('"F9"', fh.read())
        self.assertEqual([p["name"] for p in app.return_points.get("F9")], [SYS])
        self.assertEqual(app.return_points.get(None), [])
        self.assertIn("K4T-9PB", app.favourites.get("F9")["favourites"])

    def test_loaded_commander_known_writes_at_once(self):
        """Loaded (no warm-up: the first ask reads the journals) - as before F9."""
        code, _out = self.post("/api/returnpoints", CMDR_POSTS["/api/returnpoints"])
        self.assertEqual(code, 200)
        self.assertEqual([p["name"] for p in self.s.app.return_points.get("F9")], [SYS])


class NoWaitTest(unittest.TestCase):
    """A reader never waits for the start-up scan (before F9 a scan longer
    than MIN_RESCAN_S held every live page up until it ended); once loaded,
    a plain refresh reads again as before."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f9-ar-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_journal(self.tmp)
        self.ar = Archive(self.tmp)

    def test_reader_takes_what_is_there(self):
        held = _Held(self.ar)
        try:
            self.ar._scanned = 0.0                     # the scan began more than MIN_RESCAN_S ago
            t0 = time.time()
            self.assertEqual(self.ar.events(), [])
            # F10 (5.4): the commander from the newest journal, not "none"
            self.assertEqual(self.ar.commander(), ("F9", "Tester"))
            self.assertLess(time.time() - t0, 5.0, "no wait for the scan")
        finally:
            held.done()
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.ar.commander()[0], "F9")

    def test_loaded_refresh_unchanged(self):
        self.assertTrue(self.ar.ready())
        rev = self.ar.rev
        with open(os.path.join(self.tmp, FILE), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(_e("01T14:00:00", "FSDJump", StarSystem="Testia Next", SystemAddress=1000010,
                                   StarPos=[111.0, -20.0, 50.0], JumpDist=1.0)) + "\r\n")
        self.ar.refresh()                              # within MIN_RESCAN_S: nothing read
        self.assertEqual(self.ar.rev, rev)
        self.ar._scanned = 0.0
        self.ar.refresh()
        self.assertEqual(self.ar.rev, rev + 1)
        self.assertEqual(self.ar.events()[-1]["StarSystem"], "Testia Next")


class TargetLoadingTest(unittest.TestCase):
    """Cockpit display TARGET: what you know of a station waits for the archive."""

    def page(self, ready):
        from fis import displaytarget
        docked = _e("01T10:05:00", "Docked", StationName="Testia Port", StationType="Coriolis", MarketID=5001,
                    StarSystem=SYS, SystemAddress=SYS_ID, DistFromStarLS=120.0)
        app = mock.Mock(db=None)
        app.archive.ready.return_value = ready
        app.archive.events.return_value = [docked]
        app.archive.rev = 1
        app.fid.return_value = "F9"
        app.cached.side_effect = lambda key, sig, build: build()
        dest = {"name": "Testia Port", "system": SYS_ID}
        live = {"system": {"id64": SYS_ID}, "status": {"destination": dest, "dest_ts": 5.0}}
        return displaytarget.page_target(app, live, None), app

    def test_station_waits(self):
        out, app = self.page(False)
        self.assertEqual((out["station"], out["order"], out.get("archive")), (None, [], "loading"))
        app.archive.events.assert_called()            # the page itself still answers
        out, _app = self.page(True)
        self.assertNotIn("archive", out)
        got = (out["station"]["name"], out["station"]["known"], out["order"])
        self.assertEqual(got, ("Testia Port", True, ["station"]))


class RefuelLoadingTest(unittest.TestCase):
    """BRIEFING of a ship without a fuel scoop: the refuel plan (NS6) waits."""

    def test_refuel_none_and_unmarked(self):
        from fis.server import Handler
        h = Handler.__new__(Handler)
        h.app = mock.Mock()
        h.app.model._fuel_state.return_value = mock.Mock(scoop=False)
        out = {"fuel_route": {"latest": [], "refuel": {"ok": True}},
               "navroute": [{"n": 0, "refuel_stop": True}, {"n": 1}]}
        h._refuel_loading(out, {})
        self.assertEqual(out["fuel_route"], {"latest": [], "refuel": None})
        self.assertEqual(out["navroute"], [{"n": 0}, {"n": 1}])
        h.app.model._fuel_state.return_value = mock.Mock(scoop=True)       # a scoop: nothing to wait for
        out = {"fuel_route": {"latest": []}, "navroute": []}
        h._refuel_loading(out, {})
        self.assertEqual(out["fuel_route"], {"latest": []})


WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


class ViewTest(unittest.TestCase):
    """The views show "Reading your journals …" in the boxes that wait and
    load again on the archive event."""

    def read(self, name):
        with open(os.path.join(WEB, "js", name), encoding="utf-8") as fh:
            return fh.read()

    def test_views_know_loading(self):
        for name in ("views/tactical.js", "views/planet.js", "views/briefing.js", "views/display.js",
                     "views/ship.js", "views/vehicle.js", "views/surface.js", "views/mining.js",
                     "views/galaxy.js", "views/returnpoints.js"):
            with self.subTest(view=name):
                self.assertIn("archiveLoading(", self.read(name))

    def test_app_reloads_the_live_pages(self):
        s = self.read("app.js")
        i = s.index('source === "archive"')
        part = s[i:i + 900]
        for v in ("vehicle", "surface", "galaxy"):
            self.assertIn('"%s"' % v, part)
        self.assertIn('refresh("briefing")', part)

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_archive_loading_helper(self):
        """ui.archiveLoading and ui.journalsLine under Node, in English and German."""
        from tests.test_i18n import german
        de = german()["Reading your journals …"]
        script = r"""
import fs from "fs";
class N { constructor(t) { this.tag = t; this.attrs = {}; this.kids = []; this.style = {}; this.className = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); } append(...k) { this.kids.push(...k); } addEventListener() {} }
globalThis.Node = N;
globalThis.document = { createElement: (t) => new N(t), createTextNode: (s) => ({ text: s }) };
globalThis.DE = process.argv[4];
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*i18n\.js";$/m,
  'const t = (s) => (globalThis.LANG === "de" && s === "Reading your journals …" ? globalThis.DE : s), locale = () => "en", lang = () => "en";');
fs.writeFileSync(process.argv[3], code);
const ui = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
const texts = (n) => !n ? [] : n.text !== undefined ? [n.text]
  : [...(n.textContent !== undefined ? [n.textContent] : []), ...(n.kids || []).flatMap(texts)];
const out = { p: [ui.archiveLoading({ archive: "loading" }), ui.archiveLoading({ archive: null }),
  ui.archiveLoading(null), ui.archiveLoading({ pending: true, reason: "archive" })] };
out.en = texts(ui.journalsLine());
globalThis.LANG = "de";
out.de = texts(ui.journalsLine("⛽ "));
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as tmp:
            run, mod = os.path.join(tmp, "run.mjs"), os.path.join(WEB, "js", "_f9_test_ui.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(script)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "ui.js"), mod, de],
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got["p"], [True, False, False, False])
        self.assertIn("Reading your journals …", "".join(got["en"]))
        self.assertIn("⛽ " + de, "".join(got["de"]))


class PostViewTest(unittest.TestCase):
    """F9 review: the pages say "Reading your journals …" for a write refused
    while the commander is not known, and keep what was typed."""

    def read(self, name):
        with open(os.path.join(WEB, "js", name), encoding="utf-8") as fh:
            return fh.read()

    def test_callers_use_the_text(self):
        for name in ("views/carrier.js", "views/galaxy.js", "views/returnpoints.js", "views/ship.js"):
            with self.subTest(view=name):
                self.assertIn("failText(e, ", self.read(name))
        self.assertEqual(self.read("views/jumpplan.js").count("journalsBusy(r.data)"), 5)

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_post_json_409(self):
        """api.postJSON under Node: a 409 archive answer throws e.archive with the
        text (EN and DE); any other error stays "HTTP <code>"; failText words both."""
        from tests.test_i18n import german
        de = german()["Reading your journals …"]
        script = r"""
import fs from "fs";
globalThis.location = { search: "" };
globalThis.DE = process.argv[4];
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*i18n\.js";$/m,
  'const t = (s, v) => ((globalThis.LANG === "de" && s === "Reading your journals …") ? globalThis.DE : s).replace("{e}", v ? v.e : "");');
fs.writeFileSync(process.argv[3], code);
const api = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
const answer = (status, body) => async () => ({ status, ok: status < 300, clone() { return this; },
  json: async () => body });
const out = {};
const tryPost = async () => { try { await api.postJSON("/x", {}); return null; } catch (e) { return [e.message, !!e.archive, api.failText(e, "not sent: {e}")]; } };
globalThis.fetch = answer(409, { error: "reading", pending: true, reason: "archive" });
out.en = await tryPost();
globalThis.LANG = "de";
out.de = await tryPost();
globalThis.fetch = answer(409, { error: "carrier position unknown" });
out.other = await tryPost();
globalThis.fetch = answer(500, {});
out.e500 = await tryPost();
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as tmp:
            run, mod = os.path.join(tmp, "run.mjs"), os.path.join(WEB, "js", "_f9_test_api.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(script)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "api.js"), mod, de],
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got["en"], ["Reading your journals …", True, "Reading your journals …"])
        self.assertEqual(got["de"], [de, True, de])
        self.assertEqual(got["other"], ["HTTP 409", False, "not sent: HTTP 409"])
        self.assertEqual(got["e500"][:2], ["HTTP 500", False])


def _dump(path):
    """Write the settled answers of the F9 endpoints (for the comparison
    with the code before F9: run this in both trees, compare the files)."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(settled(), fh, ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "dump":
        _dump(sys.argv[2])
    else:
        unittest.main()
