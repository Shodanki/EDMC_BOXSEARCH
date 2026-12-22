# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F8 (5.4): the replays several pages share - the known carriers,
the own carrier's events, the positions of the journal, the organic values,
the unsold data, the community goals, the engineers and the ship's
materials - run once per archive state, not once per page and poll.

The answers must stay those of the uncached code: every endpoint is asked
with the memos switched off (each build runs anew, the reference) and on,
on invented journals with an own carrier, foreign carriers, a favourite,
organic sales, a community goal, engineers and materials."""

import calendar
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from fis import carriers, shipview, unsold
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, Handler

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

T0 = float(calendar.timegm(time.strptime("2026-11-04T21:00:00", "%Y-%m-%dT%H:%M:%S")))
FID = "F7"


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-11-04T%sZ" % ts, "event": ev}, **kw)


EXTRA = [
    # the own carrier: stats, where it is, a jump requested to the next system
    _e("20:12:00", "CarrierStats", CarrierID=3700000001, CarrierType="FleetCarrier", Callsign="OWN-001",
       Name="MY OWN", FuelLevel=800, SpaceUsage={"TotalCapacity": 25000, "FreeSpace": 20000}),
    _e("20:12:30", "CarrierLocation", CarrierType="FleetCarrier", CarrierID=3700000001, StarSystem=fx.SYS,
       SystemAddress=fx.SYS_ID, BodyID=0),
    _e("20:13:00", "CarrierJumpRequest", CarrierType="FleetCarrier", CarrierID=3700000001,
       SystemName=fx.NEXT, SystemAddress=fx.NEXT_ID, Body=fx.NEXT + " A", BodyID=0,
       DepartureTime="2026-11-04T21:10:00Z"),
    # foreign carriers: one seen in the FSS (a favourite), one docked at
    _e("20:14:00", "FSSSignalDiscovered", SystemAddress=fx.SYS_ID, SignalType="FleetCarrier",
       SignalName="BLUE HERON Q2W-3ER", IsStation=True),
    _e("20:15:00", "DockingGranted", StationName="Z9Z-9ZZ", StationType="FleetCarrier", MarketID=4711,
       LandingPad=4),
    _e("20:15:30", "Docked", StationName="Z9Z-9ZZ", StationType="FleetCarrier", MarketID=4711,
       StarSystem=fx.SYS, SystemAddress=fx.SYS_ID, StationServices=["dock", "refuel", "repair"]),
    _e("20:16:00", "MissionAccepted", Name="Mission_Delivery", LocalisedName="Deliver 40 units of Gold",
       Commodity="$Gold_Name;", Commodity_Localised="Gold", Count=40, DestinationSystem=fx.NEXT),
    _e("20:16:30", "SellOrganicData", MarketID=4711, BioData=[
        {"Genus": "$Codex_Ent_Bacterial_Genus_Name;", "Species": "$Codex_Ent_Bacterial_04_Name;",
         "Species_Localised": "Bacterium Acies", "Value": 1000000, "Bonus": 0}]),
    _e("20:17:00", "Undocked", StationName="Z9Z-9ZZ", StationType="FleetCarrier", MarketID=4711),
    _e("20:17:30", "CommunityGoal", CurrentGoals=[
        {"CGID": 7, "Title": "Build a test", "SystemName": "Test Gamma", "MarketName": "Port",
         "Expiry": "2026-11-20T00:00:00Z", "IsComplete": False, "CurrentTotal": 100,
         "PlayerContribution": 10, "NumContributors": 5, "TopTier": {"Name": "Tier 5", "Bonus": ""},
         "TierReached": "Tier 2", "PlayerPercentileBand": 50, "TopRankSize": 10, "PlayerInTopRank": False}]),
    _e("20:18:00", "EngineerProgress", Engineers=[
        {"Engineer": "Felicity Farseer", "EngineerID": 300100, "Progress": "Unlocked", "RankProgress": 0,
         "Rank": 5}]),
    _e("20:18:30", "Materials", Raw=[{"Name": "carbon", "Count": 30}, {"Name": "arsenic", "Count": 4}],
       Manufactured=[], Encoded=[]),
    _e("20:19:00", "MaterialCollected", Category="Raw", Name="carbon", Count=3),
]

# every page that reads a shared replay (the polled three first)
PATHS = ("/api/system/current", "/api/display", "/api/shipstatus", "/api/system/%d" % fx.SYS_ID,
         "/api/galaxy", "/api/carrier", "/api/carriers/known", "/api/jumpplan", "/api/briefing",
         "/api/cgoals", "/api/engineers", "/api/inventory", "/api/biotarget", "/api/ledger",
         "/api/statistics")


SETTLED = ("kepler_check", "orbit_check")


def settle(app):
    """The Kepler and orbit checks done, as after the FIS's warm-up."""
    app.kepler_check(wait=True)
    app.orbit_check(wait=True)


def write(dirname, name, events, mode="w"):
    with open(os.path.join(dirname, name), mode, encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\r\n")


class _Stub(Handler):
    """The handler without a socket: the answer is kept, not sent."""

    # F7: these compare built answers - STATISTICS builds in the request here
    # (its stale and saved answers: test_loadtime_f7)
    SYNC_BUILD = True

    def __init__(self, app):
        self.app = app
        self.client_address = ("127.0.0.1", 0)
        self.headers = {}
        self.out = None

    def _json(self, obj, code=200):
        self.out = obj

    def _error(self, code, msg):
        self.out = {"error": msg, "code": code}

    def _send(self, *a, **k):
        pass


def _no_memo(self, name, build, clone=None, calm=False):
    """Archive.memo switched off: every caller builds anew (the old code)."""
    return build()


class F8Test(unittest.TestCase):
    JOURNAL = "Journal.2026-11-04T200000.01.log"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-f8-")
        lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
        write(cls.tmp, cls.JOURNAL, lines + EXTRA)
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")       # favourites & co. in the test folder
        cls.cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cls.cfg.displays = True
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))
        cls.app.archive.refresh(force=True)
        cls.app.favourites.set_favourite(FID, "Q2W-3ER", True, note="the heron")
        settle(cls.app)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.clock = mock.patch("time.time", return_value=T0)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def forget(self):
        """Nothing kept from an earlier answer: the app's caches (but the
        Kepler and orbit checks, settled once: else a background run makes
        STATISTICS "pending") and the unsold memo."""
        with self.app._cache_lock:
            for k in [k for k in self.app._cache if k not in SETTLED]:
                del self.app._cache[k]
        shipview._UNSOLD_CACHE.update(key=None, val=None)

    def call(self, path):
        h = _Stub(self.app)
        q = path.split("?", 1)
        h._api(q[0], {})
        return json.dumps(h.out, sort_keys=True, default=str)

    def answers(self, uncached=False):
        out = {}
        for p in PATHS:
            if uncached:
                self.forget()
                with mock.patch.object(Archive, "memo", _no_memo):
                    out[p] = self.call(p)
            else:
                out[p] = self.call(p)
        return out

    def bump(self):
        with self.app.archive._lock:
            self.app.archive._bump()

    # ------------------------------------------------------------ builds
    def test_one_build_per_revision(self):
        """SYSTEM + DISPLAY + SHIP, twice, at one revision: the known carriers
        and the unsold data are built once; a new revision: once more."""
        self.forget()
        self.bump()
        with mock.patch("fis.carriers.known_carriers", wraps=carriers.known_carriers) as known, \
                mock.patch("fis.unsold.build_unsold", wraps=unsold.build_unsold) as uns:
            for _ in range(2):
                for p in PATHS[:3]:
                    self.call(p)
            self.assertEqual(known.call_count, 1, "known carriers at one revision")
            self.assertEqual(uns.call_count, 1, "unsold data at one revision")
            self.bump()
            for _ in range(2):
                for p in PATHS[:3]:
                    self.call(p)
            self.assertEqual(known.call_count, 2, "a new revision: one more build")
            self.assertEqual(uns.call_count, 2, "a new revision: one more build")

    def test_shared_replays_once(self):
        """The other shared replays: once per revision however many pages ask."""
        self.forget()
        self.bump()
        ar = self.app.archive
        names = {"own_jump_flags": "fis.carriers.own_jump_flags", "cgoals": "fis.cgoals.collect",
                 "engineers": "fis.engineers.build", "materials": "fis.inventory.ship_materials"}
        import fis.cgoals
        import fis.engineers
        import fis.inventory
        real = {"own_jump_flags": carriers.own_jump_flags, "cgoals": fis.cgoals.collect,
                "engineers": fis.engineers.build, "materials": fis.inventory.ship_materials}
        patches = {k: mock.patch(v, wraps=real[k]) for k, v in names.items()}
        mocks = {k: p.start() for k, p in patches.items()}
        for p in patches.values():
            self.addCleanup(p.stop)
        organic = []
        real_org = Archive._organic_values

        def org(this):
            organic.append(1)
            return real_org(this)
        with mock.patch.object(Archive, "_organic_values", org):
            for _ in range(2):
                for p in PATHS:
                    self.call(p)
                ar.organic_values()
                ar.own_carrier_events()
        for k, m in mocks.items():
            self.assertLessEqual(m.call_count, 1, k)
        self.assertEqual(mocks["own_jump_flags"].call_count, 1)
        self.assertEqual(len(organic), 1, "organic values")

    # ------------------------------------------------------------ answers
    def test_answers_equal_uncached(self):
        """Every page: the answer with the memos is the one without, also the
        second time (no caller changed a remembered value)."""
        ref = self.answers(uncached=True)
        self.forget()
        self.bump()
        first = self.answers()
        second = self.answers()
        for p in PATHS:
            self.assertNotIn('"error"', ref[p][:20], p)
            self.assertEqual(first[p], ref[p], p)
            self.assertEqual(second[p], ref[p], p + " (from the memo)")
        self.assertIn("Q2W-3ER", first["/api/carriers/known"])
        self.assertIn("Z9Z-9ZZ", first["/api/carriers/known"])
        self.assertIn("Build a test", first["/api/cgoals"])

    def test_new_line_follows(self):
        """A journal line that changes a replay: the memo follows at once and
        stays equal to the uncached answer."""
        tmp = tempfile.mkdtemp(prefix="fis-f8-more-")
        self.addCleanup(shutil.rmtree, tmp, True)
        lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
        write(tmp, self.JOURNAL, lines + EXTRA)
        cfg = make_cfg(self.db_path, tmp)
        cfg.ini_path = os.path.join(tmp, "fis.ini")
        cfg.edmc_config = os.path.join(tmp, "no-config.toml")
        cfg.displays = True
        app = App(cfg, live=fed_tracker(tmp), db=Database(self.db_path))
        app.archive.refresh(force=True)
        app.favourites.set_favourite(FID, "Q2W-3ER", True, note="the heron")
        settle(app)
        old_app, self.app = self.app, app
        self.addCleanup(setattr, self, "app", old_app)
        before = self.answers()
        self.assertNotIn("N3W-0NE", before["/api/carriers/known"])
        write(tmp, self.JOURNAL, [
            _e("20:20:00", "FSSSignalDiscovered", SystemAddress=fx.SYS_ID, SignalType="FleetCarrier",
               SignalName="NEW ONE N3W-0NE", IsStation=True),
            _e("20:21:00", "SellOrganicData", MarketID=4711, BioData=[
                {"Species": "$Codex_Ent_Stratum_07_Name;", "Species_Localised": "Stratum Tectonicas",
                 "Value": 19000000, "Bonus": 0}]),
            _e("20:22:00", "CommunityGoalDiscard", CGID=7, Name="Build a test", System="Test Gamma"),
        ], mode="a")
        rev = app.archive.rev
        app.archive.refresh(force=True)
        self.assertGreater(app.archive.rev, rev)
        after = self.answers()
        self.assertIn("N3W-0NE", after["/api/carriers/known"])
        self.assertIn('"left"', after["/api/cgoals"])
        self.assertEqual(after, self.answers(uncached=True))

    # ------------------------------------------------------------ copies
    def test_callers_get_their_own_copy(self):
        """A caller that changes what it got changes nobody else's answer."""
        ar = self.app.archive
        k = ar.known_carriers()
        k["Q2W-3ER"]["pos"] = [1.0, 2.0, 3.0]
        k["Q2W-3ER"]["started"].append({"kind": "x"})
        k.pop("Z9Z-9ZZ")
        again = ar.known_carriers()
        self.assertIn("Z9Z-9ZZ", again)
        self.assertEqual(again, carriers.known_carriers(ar.events()))
        ov = ar.organic_values()
        ov["Bacterium Acies"]["value"] = 0
        ov.clear()
        self.assertEqual(ar.organic_values()["Bacterium Acies"]["value"], 1000000)
        oce = ar.own_carrier_events()
        n = len(oce)
        oce.clear()
        self.assertEqual(len(ar.own_carrier_events()), n)
        pos = ar.positions()
        pos.clear()
        self.assertTrue(ar.positions())


if __name__ == "__main__":
    unittest.main()
