# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F2 (5.4): ``Archive.loaded`` and the "pending" answers.

Before F2 a request during the start-up scan of the journals read an empty
archive: STATISTICS came back ``empty``, CARRIER without a carrier, a carrier
visit as 404 - and the empty answer was cached. Now every endpoint whose
whole answer is archive data answers ``{"pending": true, "reason":
"archive"}`` until the journals are read and the EDDiscovery archive is
settled, caches nothing meanwhile, and one hub ``scan`` event with
``source: "archive"`` tells the browsers to load again. The scan is held
with an Event; the old path (no gate) is kept as the reference."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import equipment, mining
from fis.data import Database
from fis.fleet import Archive
from fis import server
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

FILE = "Journal.2026-12-01T090000.01.log"
CS = "K4T-9PB"
PENDING = {"pending": True, "reason": "archive"}

# the spec's list "Pending until Archive.loaded", with the parameters the views send
PATHS = ["/api/statistics", "/api/ledger", "/api/ledger/statement", "/api/dailypnl?view=day&at=2026-12-01",
         "/api/trip?from=2026-12-01&to=2026-12-02", "/api/trip/spans",
         "/api/carrier", "/api/carriers/known", "/api/carriers/visit?cs=" + CS, "/api/jumpplan",
         "/api/equipment", "/api/inventory", "/api/mining", "/api/trade", "/api/cgoals", "/api/engineers",
         "/api/targetbuild", "/api/rolecheck?ship=1"]
# never pending: live, database or files
AT_ONCE = ["/api/config", "/api/live", "/api/health", "/api/ship"]
# what changes with the clock between two answers, not with the archive
VOLATILE = {"generated", "left_s"}


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-12-%sZ" % ts, "event": ev}, **kw)


# invented: a commander with a carrier, a visited carrier, trade, a goal, an engineer and a mining run
EVS = [
    _e("01T09:00:00", "Fileheader", gameversion="4.2", part=1),
    _e("01T09:00:01", "Commander", FID="F7", Name="Tester"),
    _e("01T09:00:02", "Materials", Raw=[{"Name": "carbon", "Count": 30}], Manufactured=[], Encoded=[]),
    _e("01T09:00:03", "LoadGame", FID="F7", Commander="Tester", Ship="cobramkiii", ShipID=1,
       ShipName="Probe", ShipIdent="PR-01", Credits=5000000, FuelLevel=10.0, FuelCapacity=16.0),
    _e("01T09:00:04", "Statistics", Bank_Account={"Current_Wealth": 5000000, "Spent_On_Ships": 100},
       Exploration={"Systems_Visited": 12, "Total_Hyperspace_Distance": 500, "Total_Hyperspace_Jumps": 20}),
    _e("01T09:00:05", "EngineerProgress",
       Engineers=[{"Engineer": "Felicity Farseer", "EngineerID": 300100, "Progress": "Unlocked", "Rank": 5}]),
    _e("01T09:00:06", "Loadout", Ship="cobramkiii", ShipID=1, ShipName="Probe", ShipIdent="PR-01",
       HullValue=100000, ModulesValue=200000, Rebuy=15000, UnladenMass=300.0, CargoCapacity=16, MaxJumpRange=30.0,
       FuelCapacity={"Main": 16.0, "Reserve": 0.5},
       Modules=[{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size4_class5", "On": True, "Priority": 0,
                 "Health": 1.0, "Engineering": {"Engineer": "Felicity Farseer", "EngineerID": 300100,
                                                "BlueprintName": "FSD_LongRange", "Level": 5, "Quality": 1.0,
                                                "Modifiers": []}}]),
    _e("01T09:00:07", "CarrierStats", CarrierID=3700000001, CarrierType="FleetCarrier", Callsign="OWN-001",
       Name="MY OWN", FuelLevel=600, DockingAccess="all", AllowNotorious=False,
       Finance={"CarrierBalance": 1000000000, "ReserveBalance": 0, "AvailableBalance": 1000000000},
       SpaceUsage={"TotalCapacity": 25000, "Crew": 6000, "Cargo": 100, "CargoSpaceReserved": 0,
                   "ShipPacks": 0, "ModulePacks": 0, "FreeSpace": 18900}),
    _e("01T09:00:08", "CarrierLocation", CarrierType="FleetCarrier", CarrierID=3700000001,
       StarSystem="Test Alpha", SystemAddress=1, BodyID=0),
    _e("01T10:00:00", "FSDJump", StarSystem="Test Alpha", SystemAddress=1, StarPos=[0.0, 0.0, 0.0],
       JumpDist=5.0, FuelUsed=0.5, FuelLevel=10.0),
    _e("01T10:00:05", "FSSSignalDiscovered", SystemAddress=1, SignalType="FleetCarrier",
       SignalName="SILVER WREN " + CS, IsStation=True),
    _e("01T10:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
       StarSystem="Test Alpha", SystemAddress=1, DistFromStarLS=55.5,
       StationServices=["dock", "refuel", "repair"], LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("01T10:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
       StarSystem="Test Alpha", CarrierDockingAccess="all"),
    _e("01T10:07:00", "MarketSell", MarketID=4711, Type="gold", Type_Localised="Gold", Count=10,
       SellPrice=50000, TotalSale=500000, AvgPricePaid=45000),
    _e("01T10:09:00", "MarketBuy", MarketID=4711, Type="tritium", Type_Localised="Tritium", Count=5,
       BuyPrice=50000, TotalCost=250000),
    _e("01T10:10:00", "Undocked", StationName=CS, MarketID=4711),
    _e("01T11:00:00", "CommunityGoal", CurrentGoals=[{
        "CGID": 801, "Title": "Test goal", "SystemName": "Test Alpha", "MarketName": "Some Port",
        "Expiry": "2027-06-01T00:00:00Z", "IsComplete": False, "CurrentTotal": 1000, "PlayerContribution": 10,
        "NumContributors": 50, "TopTier": {"Name": "Tier 5", "Bonus": ""}, "TierReached": "Tier 2",
        "PlayerPercentileBand": 50, "Bonus": 0, "TopRankSize": 10, "PlayerInTopRank": False}]),
    _e("01T12:00:00", "LaunchDrone", Type="Prospector"),
    _e("01T12:00:10", "ProspectedAsteroid", Materials=[{"Name": "Gold", "Proportion": 20.0}],
       Content="$AsteroidMaterialContent_High;", Remaining=100.0),
    _e("01T12:01:00", "MiningRefined", Type="$gold_name;", Type_Localised="Gold"),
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
    """A FIS over the invented journal (EDDiscovery archive off), with the
    hub's events recorded."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f2-")
        write_journal(self.tmp)
        db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        cfg = make_cfg(db, self.tmp)
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        self.app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        self.events = []
        real = self.app.hub.publish
        self.app.hub.publish = lambda ev, data: (self.events.append((ev, data)), real(ev, data))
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

    def archive_events(self):
        return [d for ev, d in self.events if ev == "scan" and (d or {}).get("source") == "archive"]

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


def _memos():
    return dict(equipment._cache), dict(mining._MEMO)


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.s = _Server()
        self.addCleanup(self.s.close)

    def test_route_list_is_the_spec_list(self):
        self.assertEqual(set(server._ARCHIVE_ROUTES), {p.split("?")[0] for p in PATHS})

    def test_old_path_served_the_empty_archive(self):
        """The reference: without the gate (the code before F2) a request
        during the scan gets an empty answer, a 404 for a known carrier, and
        the empty STATISTICS is cached."""
        held = _Held(self.s.app.archive)
        try:
            with mock.patch.object(App, "archive_pending", lambda self: None, create=True):
                code, st = self.s.get("/api/statistics")
                self.assertEqual((code, st.get("empty")), (200, True))
                self.assertIn("statistics:None", self.s.app._cache)
                self.assertEqual(self.s.get("/api/carriers/visit?cs=" + CS)[0], 404)
                self.assertTrue(self.s.get("/api/carrier")[1].get("empty"))
                self.assertEqual(self.s.get("/api/engineers")[1]["engineers"], [])
        finally:
            held.done()

    def test_pending_while_the_scan_runs(self):
        app = self.s.app
        held = _Held(app.archive)
        try:
            cache, memos = set(app._cache), _memos()
            for path in PATHS:
                with self.subTest(path=path):
                    self.assertEqual(self.s.get(path), (200, PENDING))
            self.assertEqual(set(app._cache), cache, "nothing cached from the empty archive")
            self.assertEqual(app.archive._memos, {}, "no archive memo from the empty archive")
            self.assertEqual(_memos(), memos, "no module memo from the empty archive")
            for path in AT_ONCE:
                with self.subTest(path=path):
                    code, out = self.s.get(path)
                    self.assertEqual(code, 200)
                    self.assertNotIn("pending", out)
            self.assertFalse(app.archive.loaded.is_set())
            self.assertEqual(self.s.archive_events(), [])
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
        self.assertEqual(self.s.get("/api/statistics"), (200, PENDING))
        held.done()
        self.assertTrue(app.archive.loaded.wait(10))
        self.assertEqual(len(self.s.archive_events()), 1, "one scan event with source archive")
        settled = _Server()                        # never held: its first answers are the settled ones
        self.addCleanup(settled.close)
        for path in PATHS:
            with self.subTest(path=path):
                code, out = self.s.get(path)
                code2, want = settled.get(path)
                self.assertEqual((code, code2), (200, 200))
                self.assertNotIn("pending", want)
                self.assertEqual(strip(out), strip(want))
        self.assertFalse(self.s.get("/api/statistics")[1].get("empty"))
        self.assertEqual(len(self.s.archive_events()), 1, "loaded is published once")


class _EddStub:
    """eddarchive.read / signature for one invented EDDiscovery archive."""

    def __init__(self, fail=False):
        out = []
        fid = Archive._take({"timestamp": "2020-01-01T00:00:00Z", "event": "LoadGame",
                             "FID": "F9", "Commander": "Old"}, None, out)
        Archive._take({"timestamp": "2020-01-01T00:01:00Z", "event": "Docked", "StationName": "X"}, fid, out)
        got = {"events": out, "rows": 2, "commanders": {"Old": "F9"}}
        self.patches = [mock.patch("fis.eddarchive.read", side_effect=OSError("broken") if fail else None,
                                   return_value=got),
                        mock.patch("fis.eddarchive.signature", return_value=("sig",)),
                        mock.patch.object(Archive, "_kick_edd")]

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


class LoadedTest(unittest.TestCase):
    """When ``loaded`` is set: journals read and the EDDiscovery archive done,
    failed or off - and without a server (tests, a single request) the
    first ask reads the journals at once, as before F2."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f2-ar-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_journal(self.tmp)
        self.ar = Archive(self.tmp)
        self.calls = []
        self.ar.on_loaded = lambda: self.calls.append(1)

    def test_without_a_warm_up_the_first_ask_reads(self):
        self.assertFalse(self.ar.loaded.is_set())
        self.assertTrue(self.ar.ready())
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.ar.commander(), ("F7", "Tester"))
        self.ar.refresh(force=True)
        self.assertTrue(self.ar.ready())
        self.assertEqual(self.calls, [1], "on_loaded once")

    def test_plain_refresh_sets_loaded(self):
        self.ar.refresh(force=True)
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.calls, [1])

    def test_edd_ready_needed(self):
        with _EddStub():
            self.ar.use_edd("edd.sqlite")
            self.ar.refresh(force=True)
            self.assertFalse(self.ar.loaded.is_set(), "journals read, EDDiscovery archive still waiting")
            self.assertFalse(self.ar.ready())
            self.ar._load_edd("edd.sqlite")
        self.assertEqual(self.ar.edd_state["state"], "ready")
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.calls, [1])

    def test_edd_first_then_journals(self):
        with _EddStub():
            self.ar.use_edd("edd.sqlite")
            self.ar._load_edd("edd.sqlite")
            self.assertFalse(self.ar.loaded.is_set(), "EDDiscovery done, journals not read yet")
            self.ar.refresh(force=True)
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.calls, [1])

    def test_edd_error_settles(self):
        with _EddStub(fail=True):
            self.ar.use_edd("edd.sqlite")
            self.ar.refresh(force=True)
            self.ar._load_edd("edd.sqlite")
        self.assertEqual(self.ar.edd_state["state"], "error")
        self.assertTrue(self.ar.loaded.is_set())

    def test_edd_switched_off_settles(self):
        with _EddStub():
            self.ar.use_edd("edd.sqlite")
            self.ar.refresh(force=True)
            self.assertFalse(self.ar.loaded.is_set())
            self.ar.use_edd(None)
        self.assertTrue(self.ar.loaded.is_set())
        self.assertEqual(self.calls, [1])

    def test_loaded_stays_set(self):
        """A later EDDiscovery read (hourly, or switched on in the settings)
        does not take the pages back to "pending"."""
        self.ar.refresh(force=True)
        with _EddStub():
            self.ar.use_edd("edd.sqlite")
            self.assertTrue(self.ar.ready())
        self.assertEqual(self.calls, [1])


WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
# the views that read a pending endpoint, and app.js that reloads them on the archive event
VIEWS = ["views/statistics.js", "views/ledger.js", "dailypnl.js", "views/carrier.js", "views/jumpplan.js",
         "views/equipment.js", "views/inventory.js", "views/mining.js", "views/trade.js", "views/cg.js",
         "views/engineers.js"]


class ViewTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(WEB, "js", name), encoding="utf-8") as fh:
            return fh.read()

    def test_every_view_shows_the_wait(self):
        for name in VIEWS:
            with self.subTest(view=name):
                self.assertIn("archivePending(", self.read(name))

    def test_app_reloads_on_the_archive_event(self):
        s = self.read("app.js")
        self.assertRegex(s, r'source === "archive"')
        for v in ("statistics", "ledger", "carrier", "trade", "cg", "engineers", "mining", "ship"):
            self.assertRegex(s, r"\[[^\]]*\"%s\"[^\]]*\]" % v, v)

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_wait_text_en_and_de(self):
        """ui.archivePending and ui.journalsWait under Node, in English and German."""
        from tests.test_i18n import german
        keys = ("Reading your journals …", "This page fills in by itself once they are read.")
        de = {k: german()[k] for k in keys}             # a KeyError: no German entry
        script = r"""
import fs from "fs";
class N { constructor(t) { this.tag = t; this.attrs = {}; this.kids = []; this.style = {}; this.className = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); } append(...k) { this.kids.push(...k); } addEventListener() {} }
globalThis.Node = N;
globalThis.document = { createElement: (t) => new N(t), createTextNode: (s) => ({ text: s }) };
globalThis.DE = JSON.parse(process.argv[4]);
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*i18n\.js";$/m,
  'const t = (s) => (globalThis.LANG === "de" && globalThis.DE[s]) || s, locale = () => "en", lang = () => "en";');
fs.writeFileSync(process.argv[3], code);
const ui = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
const texts = (n) => !n ? [] : n.text !== undefined ? [n.text]
  : [...(n.textContent !== undefined ? [n.textContent] : []), ...(n.kids || []).flatMap(texts)];
const out = { p: [ui.archivePending({ pending: true, reason: "archive" }), ui.archivePending({ pending: true }),
  ui.archivePending(null), ui.archivePending({ empty: true })] };
out.en = texts(ui.journalsWait("STATISTICS"));
globalThis.LANG = "de";
out.de = texts(ui.journalsWait("STATISTIK"));
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as tmp:
            run, mod = os.path.join(tmp, "run.mjs"), os.path.join(WEB, "js", "_f2_test_ui.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(script)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "ui.js"), mod,
                                      json.dumps(de)], capture_output=True, text=True, encoding="utf-8",
                                     timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got["p"], [True, False, False, False])
        self.assertIn("Reading your journals …", got["en"])
        self.assertIn("STATISTICS", got["en"])
        self.assertIn(de["Reading your journals …"], got["de"])
        self.assertIn(de["This page fills in by itself once they are read."], got["de"])
        self.assertFalse(any(re.search(r"Reading", s) for s in got["de"]))


if __name__ == "__main__":
    unittest.main()
