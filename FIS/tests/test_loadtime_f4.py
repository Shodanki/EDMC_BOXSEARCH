# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F4 (5.4): GAIN / LOSS, its statement and DAILY P&L.

- The ledger's replay runs once per journal state and period (the period's
  start counted in archive times); the balance now and the time now close a
  copy on every call. The page's other journal parts (ship names, vouchers,
  the carrier's upkeep and money in the journal) are kept the same way.
- The activity spans (statement.timed_spans) are walked once per journal
  state and shared by the statement and DAILY P&L.

The answers must stay those of the old code: the old handlers are kept
below as the reference and asked with the same clock, balance, marks and
Frontier file, on invented journals with an own carrier, trade, mining,
exploration, vouchers, a ship bought, a death and unexplained balance moves."""

import calendar
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from fis import capi, carriermoney, dailypnl, ledger, shipview, statement
from fis.data import Database
from fis.server import App, Handler

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

FID = "F4"
OWN = 3700000004


def _ts(text):
    return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%S")))


T0 = _ts("2026-11-20T12:00:00")


def _e(day, hms, ev, **kw):
    return dict({"timestamp": "2026-11-%02dT%sZ" % (day, hms), "event": ev}, **kw)


def _load(day, hms, credits, ship_id=1, ship="python"):
    return _e(day, hms, "LoadGame", Commander="Test", FID=FID, Credits=credits, ShipID=ship_id, Ship=ship)


def _jump(day, hms, n):
    return _e(day, hms, "FSDJump", StarSystem="F4 Hop %d" % n, SystemAddress=9000 + n,
              StarPos=[10.0 + n, 0.0, 0.0], JumpDist=10.0, FuelUsed=1.0, FuelLevel=20.0)


def _stats(day, hms, balance):
    return _e(day, hms, "CarrierStats", CarrierID=OWN, CarrierType="FleetCarrier", Callsign="F4F-004",
              Name="LEDGER", FuelLevel=700, SpaceUsage={"TotalCapacity": 25000, "Cargo": 100},
              Finance={"CarrierBalance": balance, "AvailableBalance": balance - 10000000})


EXTRA = [
    _load(5, "10:00:00", 5000000),
    _e(5, "10:00:01", "Loadout", Ship="python", ShipID=1, ShipName="BOOK", HullValue=50000000,
       ModulesValue=20000000),
    _e(5, "10:05:00", "MarketBuy", MarketID=128, Type="gold", Count=10, BuyPrice=9000, TotalCost=90000),
    _e(5, "10:30:00", "MarketSell", MarketID=129, Type="gold", Count=10, SellPrice=10000, TotalSale=100000,
       AvgPricePaid=9000),
    _jump(6, "09:00:00", 1), _jump(6, "09:05:00", 2),
    _e(6, "09:06:00", "FSSDiscoveryScan", Progress=1.0, BodyCount=3, SystemName="F4 Hop 2"),
    _e(6, "09:20:00", "Scan", BodyName="F4 Hop 2 A", StarSystem="F4 Hop 2", SystemAddress=9002),
    _e(6, "11:00:00", "MultiSellExplorationData", TotalEarnings=2000000, BaseValue=1800000, Bonus=200000,
       Discovered=[{"SystemName": "F4 Hop 2", "NumBodies": 3}]),
    _stats(8, "08:00:00", 1000000000),
    _e(9, "08:00:00", "CarrierBankTransfer", CarrierID=OWN, Deposit=50000000, PlayerBalance=4000000,
       CarrierBalance=1050000000),
    _e(10, "14:00:00", "Bounty", Rewards=[{"Faction": "Feds", "Reward": 50000}], TotalReward=50000),
    _e(10, "14:10:00", "Bounty", Rewards=[{"Faction": "Alliance", "Reward": 30000}], TotalReward=30000),
    _e(12, "15:00:00", "RedeemVoucher", Type="bounty", Amount=50000,
       Factions=[{"Faction": "Feds", "Amount": 50000}]),
    _stats(13, "08:00:00", 950000000),
    _load(13, "12:00:00", 7000000),
    _e(14, "10:00:00", "ShipyardBuy", ShipType="cobramkiii", ShipPrice=300000, StoreOldShip="python",
       StoreShipID=1),
    _e(14, "10:01:00", "ShipyardNew", ShipType="cobramkiii", NewShipID=2),
    _e(15, "10:00:00", "Repair", Cost=1000),
    _e(15, "10:01:00", "RefuelAll", Cost=500, Amount=10.0),
    _e(16, "10:00:00", "ScanOrganic", ScanType="Analyse", Species="$Codex_Ent_Bacterial_04_Name;",
       SystemAddress=9002, Body=3),
    _e(16, "11:00:00", "SellOrganicData", MarketID=129, BioData=[
        {"Genus": "$Codex_Ent_Bacterial_Genus_Name;", "Species": "$Codex_Ent_Bacterial_04_Name;",
         "Species_Localised": "Bacterium Acies", "Value": 1000000, "Bonus": 0}]),
    _e(16, "12:00:00", "CarrierJumpRequest", CarrierType="FleetCarrier", CarrierID=OWN,
       SystemName="F4 Hop 1", SystemAddress=9001, BodyID=0, DepartureTime="2026-11-16T12:15:00Z"),
    _e(16, "12:05:00", "CarrierCrewServices", CarrierID=OWN, CrewRole="Bartender", Operation="Pause"),
    _stats(17, "08:00:00", 900000000),
    _e(18, "09:00:00", "Died", KillerName="Pirate"),
    _e(18, "09:01:00", "Resurrect", Option="rebuy", Cost=100000, Bankrupt=False),
    _load(19, "08:00:00", 6500000, 2, "cobramkiii"),
    _e(19, "08:10:00", "LaunchDrone", Type="Prospector"),
    _e(19, "08:20:00", "MiningRefined", Type="$painite_name;", Type_Localised="Painite"),
    _e(19, "08:21:00", "MiningRefined", Type="$painite_name;", Type_Localised="Painite"),
    _e(19, "09:00:00", "MarketSell", MarketID=129, Type="painite", Count=2, SellPrice=300000, TotalSale=600000,
       AvgPricePaid=0),
    _e(20, "08:00:00", "MissionAccepted", Name="Mission_Courier", MissionID=1),
    _e(20, "08:30:00", "MissionCompleted", Name="Mission_Courier", MissionID=1, Reward=200000),
    _jump(20, "09:00:00", 3),
    _e(20, "09:30:00", "Bounty", Rewards=[{"Faction": "Feds", "Reward": 40000}], TotalReward=40000),
    # a fight's window and a mission's expiry end inside a stretch: it is cut in pieces
    _e(20, "09:40:00", "UnderAttack", Target="You"),
    _e(20, "09:41:00", "MissionAccepted", Name="Mission_Courier", MissionID=2, Expiry="2026-11-20T09:44:00Z"),
    _jump(20, "09:46:00", 4),
]

FRONTIER = {"finance": {"bankBalance": 900000000, "bankReservedBalance": 0, "maintenance": 27000000,
                        "maintenanceToDate": 9000000, "coreCost": 5000000, "servicesCost": 22000000,
                        "servicesCostToDate": 7000000, "numJumps": 1, "jumpsCost": 0},
            "marketFinances": {"allTimeProfit": 5000, "cargoTotalValue": 3000000},
            "blackmarketFinances": {"allTimeProfit": 0}}


# ---------------------------------------------------------------- the old code (the reference)
def old_ledger(app, qs):
    """Handler._get_ledger before F4."""
    from fis.fleet import type_label, upkeep_between
    from fis.model import _optional
    from fis.server import _days
    days = _days(qs)
    app.archive.refresh()
    evs = app.archive.events()
    bal = ((app.live_state() or {}).get("status") or {}).get("balance")
    out = ledger.build_ledger(evs, days, balance_now=bal)
    un = app._unsold_now()
    out["open"] = ({"bio": un["bio"]["value"], "bio_count": un["bio"]["count"],
                    "systems": un["exploration"]["systems"], "explo": un["exploration"].get("value")}
                   if un else None)
    vb = _optional("vouchers")
    out["vouchers"] = vb.VoucherBook().feed_all(evs).totals() if vb else None
    names = app.archive.ship_names(evs)
    for s in out["ships"]:
        s["type_name"] = type_label(names, s.get("type"))
    for d in out["deaths"]:
        d["type_name"] = type_label(names, d.get("type"))
    car = app.archive.carrier()
    if car:
        out["carrier"]["upkeep"] = upkeep_between(car.get("balances") or [], car.get("transfers") or [],
                                                  out.get("since"))
    out["carrier"]["money"] = carriermoney.build(capi.path_for(app.cfg.plugin_dir), car, evs, out.get("since"))
    return out


def old_statement(app):
    """Handler._get_statement before F4."""
    app.archive.refresh()
    evs = app.archive.events()
    bal = ((app.live_state() or {}).get("status") or {}).get("balance")
    led = ledger.build_ledger(evs, None, balance_now=bal)
    un = app._unsold_now()
    open_ = {"bio": un["bio"]["value"], "explo": un["exploration"].get("value")} if un else None
    return statement.build(led, app.archive.carrier(), carriermoney.frontier(capi.path_for(app.cfg.plugin_dir)),
                           app.archive.fleet()["ships"], evs, bal, open_)


def old_dailypnl(app, qs):
    """Handler._get_dailypnl before F4, built anew (no cache)."""
    now = time.time()
    want = dailypnl.parse_at((qs.get("view") or ["day"])[0], (qs.get("at") or [""])[0] or None, now)
    app.archive.refresh()
    evs = app.archive.events()
    bal = ((app.live_state() or {}).get("status") or {}).get("balance")
    fr = carriermoney.frontier(capi.path_for(app.cfg.plugin_dir))
    parts = dailypnl.build_parts(evs, bal, app.archive.carrier(), fr, now)
    return dailypnl.respond(want[0], want[1], parts)


def dump(obj):
    return json.dumps(obj, sort_keys=True, default=str)


class _Stub(Handler):
    """The handler without a socket: the answer is kept, not sent."""

    def __init__(self, app):
        self.app = app
        self.client_address = ("127.0.0.1", 0)
        self.headers = {}
        self.out = None

    def _json(self, obj, code=200):
        self.out = obj

    def _error(self, code, msg):
        self.out = {"error": msg, "code": code}


class F4Test(unittest.TestCase):
    JOURNAL = "Journal.2026-11-04T200000.01.log"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-f4-")
        lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
        with open(os.path.join(cls.tmp, cls.JOURNAL), "w", encoding="utf-8") as fh:
            for e in lines + EXTRA:
                fh.write(json.dumps(e) + "\r\n")
        cls.capi_path = os.path.join(cls.tmp, capi.FILE)
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")
        cls.cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))
        cls.app.archive.refresh(force=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.now = T0
        self.balance = 6400000
        self.marks = {}
        self.write_capi(T0 - 3600)
        for target, kw in (("time.time", {"side_effect": lambda: self.now}),
                           ("fis.capi.path_for", {"return_value": self.capi_path})):
            p = mock.patch(target, **kw)
            p.start()
            self.addCleanup(p.stop)
        for name, fn in (("live_state", lambda: {"status": {"balance": self.balance}}),
                         ("_sold_marks", lambda: dict(self.marks))):
            p = mock.patch.object(self.app, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.forget()

    def write_capi(self, saved):
        with open(self.capi_path, "w", encoding="utf-8") as fh:
            json.dump({"saved": saved, "data": FRONTIER}, fh)

    def forget(self):
        with self.app._cache_lock:
            self.app._cache.clear()
        with self.app.archive._lock:
            self.app.archive._memos.clear()
        shipview._UNSOLD_CACHE.update(key=None, val=None)

    def bump(self):
        with self.app.archive._lock:
            self.app.archive.rev += 1

    def call(self, path, **qs):
        h = _Stub(self.app)
        h._api(path, {k: [str(v)] for k, v in qs.items()})
        return h.out

    def check(self, label="", statement_too=True):
        """Every page, new and old, at this clock, balance, marks and file."""
        for days in (None, 1, 7, 30, 90):
            qs = {"days": days} if days else {}
            self.assertEqual(dump(self.call("/api/ledger", **qs)),
                             dump(old_ledger(self.app, {k: [str(v)] for k, v in qs.items()})),
                             "ledger days=%s %s" % (days, label))
        if not statement_too:
            return
        self.assertEqual(dump(self.call("/api/ledger/statement")), dump(old_statement(self.app)),
                         "statement " + label)
        for view, at in (("day", "2026-11-19"), ("month", "2026-11"), ("year", "2026")):
            qs = {"view": [view], "at": [at]}
            self.assertEqual(dump(self.call("/api/dailypnl", view=view, at=at)), dump(old_dailypnl(self.app, qs)),
                             "dailypnl %s %s" % (view, label))

    # ---------------------------------------------------------------- the answers stay the same
    def test_fixture_has_the_parts(self):
        """The journals give what the comparison needs: ships, a death, a
        carrier with upkeep and money, vouchers, unexplained moves, items."""
        out = self.call("/api/ledger")
        self.assertGreaterEqual(len(out["ships"]), 2)
        self.assertTrue(out["deaths"])
        self.assertTrue(out["jumps"])
        self.assertIsNotNone(out["carrier"]["upkeep"])
        self.assertEqual(out["carrier"]["money"]["frontier"]["age_s"], 3600)
        self.assertEqual(out["carrier"]["money"]["journal"]["transfers"], 1)
        self.assertEqual(out["vouchers"]["bounty"], 40000)
        self.assertEqual(out["vouchers"]["lost"]["bounty"], 30000)
        st = self.call("/api/ledger/statement")
        self.assertTrue(st["segments"]["all"])
        self.assertEqual(st["generated"], T0)

    def test_equal_to_the_old_code(self):
        """Cold, warm, and after every input moved: the old answers."""
        self.check("cold")
        self.check("warm")
        self.balance = 6900000
        self.check("new balance")
        self.balance = None
        self.check("no balance")
        self.balance = "broken"                  # the old statement fails on it too (a sum with a text)
        self.check("broken balance", statement_too=False)
        self.balance = 6400000
        self.now = T0 + 7 * 3600 + 0.25          # same UTC day, later: since, closing point, ages
        self.check("later the same day")
        self.now = T0 + 86400 * 1.5               # next UTC day: 1-day period has emptied
        self.check("next day")
        self.now = T0 + 86400 * 31                # the 30-day view, run rate and outlook move
        self.check("a month later")
        self.now = T0
        self.write_capi(T0 - 60)
        self.check("new Frontier file")
        os.remove(self.capi_path)
        self.check("no Frontier file")
        self.write_capi(T0 - 3600)
        self.marks = {"explo": _ts("2026-11-07T00:00:00"), "bio": _ts("2026-11-17T00:00:00")}
        self.check("sold marks")

    def test_every_minute_of_a_week(self):
        """The period's start moves past event after event: at every step
        of 37 minutes over eight days the cached replay answers as the old
        code (the key's count of archive times before the start)."""
        start = _ts("2026-11-19T00:00:00")
        for i in range(0, 8 * 24 * 60, 37):
            self.now = start + i * 60 + 0.5
            for days in (1, 7):
                self.assertEqual(dump(self.call("/api/ledger", days=days)),
                                 dump(old_ledger(self.app, {"days": [str(days)]})), "%s %s" % (days, i))

    # ---------------------------------------------------------------- builds
    def test_one_replay_per_state_and_period(self):
        """Same journal state and period: one replay, however the balance,
        the time within the period's cut, the Frontier file or the marks
        moved (they close the copy). A new revision or a cut that moved:
        one more."""
        with mock.patch("fis.ledger.replay", wraps=ledger.replay) as rep:
            self.call("/api/ledger")
            self.call("/api/ledger")
            self.call("/api/ledger/statement")
            self.assertEqual(rep.call_count, 1, "ledger and statement share the all-time replay")
            self.balance += 1000
            self.now += 60
            self.write_capi(T0 - 10)
            self.marks = {"bio": T0 - 86400}
            self.call("/api/ledger")
            self.call("/api/ledger/statement")
            self.assertEqual(rep.call_count, 1, "the live inputs close a copy, no replay")
            self.call("/api/ledger", days=7)
            self.call("/api/ledger", days=7)
            self.assertEqual(rep.call_count, 2, "a period: its own replay")
            self.now += 30                             # no archive time passes the start
            self.call("/api/ledger", days=7)
            self.assertEqual(rep.call_count, 2)
            self.now = _ts("2026-11-22T08:30:00")        # the start passes 15.11. 10:00-10:01
            self.call("/api/ledger", days=7)
            self.assertEqual(rep.call_count, 3, "the start passed archive times")
            self.bump()
            self.call("/api/ledger")
            self.call("/api/ledger/statement")
            self.assertEqual(rep.call_count, 4, "a new revision")

    def test_cached_state_is_not_changed(self):
        """The cached replay is closed on a copy: the first answer and a
        later one at the same inputs are the same, and the cached ledger
        keeps no closing point."""
        first = dump(self.call("/api/ledger"))
        self.balance += 5000
        self.call("/api/ledger")
        self.balance -= 5000
        self.assertEqual(dump(self.call("/api/ledger")), first)
        book = self.app._cache["ledger_state:None"][1][0]
        self.assertNotIn(T0, [t for t, _b in book.balances])

    def test_activity_once_per_state(self):
        """The statement and DAILY P&L share one walk of the spans per
        journal state; a new revision walks once more."""
        real = statement.timed_spans
        walks = []

        def counting(*a, **k):
            walks.append(1)
            return real(*a, **k)
        with mock.patch.object(statement, "timed_spans", counting):
            self.call("/api/ledger/statement")
            self.call("/api/dailypnl", view="day", at="2026-11-19")
            self.call("/api/ledger/statement")
            self.assertEqual(len(walks), 1)
            self.bump()
            self.call("/api/dailypnl", view="month", at="2026-11")
            self.call("/api/ledger/statement")
            self.assertEqual(len(walks), 2)

    def test_activity_since_is_activity_time(self):
        """activity_since over the shared spans gives activity_time's very
        sums for every start - also inside a stretch cut in pieces."""
        evs = self.app.archive.events()
        table = statement.activity_table(evs)
        self.assertEqual(table["all"], statement.activity_time(evs))
        self.assertEqual(table["mains"], statement.main_segments(evs))
        self.assertEqual(list(table["spans"]), list(statement.timed_spans(evs, None, statement.GAP_S)))
        self.assertTrue(any(b < end for (_s, _a, b, _se, _sh), end in zip(table["spans"], table["ends"])),
                        "a stretch in pieces")
        times = sorted({statement.parse_ts(e["timestamp"]) for e in evs})
        bounds = [x for _s, a, b, _se, _sh in table["spans"] for x in (a, b, (a + b) / 2)]
        for t in times + [t + 0.5 for t in times] + [t - 0.5 for t in times] + bounds:
            self.assertEqual(statement.activity_since(table["spans"], table["ends"], t),
                             statement.activity_time(evs, t), t)


if __name__ == "__main__":
    unittest.main()
