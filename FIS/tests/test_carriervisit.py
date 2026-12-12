# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4: the trade page of someone else's carrier - profile, last market,
your trade there (invented carriers, callsigns and systems only)."""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from fis import carriervisit as cv
from fis.favourites import FavouriteStore
from fis.server import App, make_server
from tests.test_api import _Base, fed_tracker
from tests.test_i18n import german, used_keys

OWN = {"market_id": 900, "callsign": "OWN-001"}
CS = "K4T-9PB"


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-12-%sZ" % ts, "event": ev}, **kw)


def _sell(ts, mid, typ, n, price, avg=0, loc=None):
    e = _e(ts, "MarketSell", MarketID=mid, Type=typ, Count=n, SellPrice=price, TotalSale=n * price,
           AvgPricePaid=avg)
    if loc:
        e["Type_Localised"] = loc
    return e


EVS = [
    _e("01T09:00:00", "Commander", FID="F9", Name="Tester"),
    _e("01T09:00:01", "CarrierStats", CarrierID=900, CarrierType="FleetCarrier", Callsign="OWN-001",
       Name="MY OWN"),
    _e("01T10:00:00", "FSDJump", StarSystem="Test Alpha", SystemAddress=1, StarPos=[0, 0, 0]),
    _e("01T10:00:05", "FSSSignalDiscovered", SystemAddress=1, SignalType="FleetCarrier",
       SignalName="SILVER WREN K4T-9PB", IsStation=True),
    _e("01T10:02:00", "SupercruiseDestinationDrop", Type="SILVER WREN MK2 K4T-9PB", Threat=0),
    _e("01T10:03:00", "SupercruiseDestinationDrop", Type="QUIET LANTERN M2D-7RA", Threat=0),
    _e("01T10:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
       StarSystem="Test Alpha", SystemAddress=1, DistFromStarLS=55.5,
       StationServices=["dock", "refuel", "repair"], LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("01T10:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
       StarSystem="Test Alpha", CarrierDockingAccess="squadron"),
    _sell("01T10:07:00", 4711, "gold", 10, 50000, avg=45000, loc="Gold"),
    _sell("01T10:08:00", 4711, "bauxite", 20, 4000),
    _e("01T10:09:00", "MarketBuy", MarketID=4711, Type="tritium", Type_Localised="Tritium", Count=5,
       BuyPrice=50000, TotalCost=250000),
    _e("01T10:10:00", "Undocked", StationName=CS, MarketID=4711),
    # your own carrier and a station: their trade is not this carrier's
    _e("01T11:00:00", "Docked", StationName="OWN-001", StationType="FleetCarrier", MarketID=900,
       StarSystem="Test Alpha", SystemAddress=1),
    _sell("01T11:01:00", 900, "gold", 3, 60000, avg=45000),
    _e("01T11:02:00", "Undocked", StationName="OWN-001", MarketID=900),
    _e("01T11:10:00", "Docked", StationName="Some Port", StationType="Coriolis", MarketID=12,
       StarSystem="Test Alpha", SystemAddress=1),
    _sell("01T11:11:00", 12, "gold", 2, 40000, avg=45000),
    _e("01T11:12:00", "Undocked", StationName="Some Port", MarketID=12),
    # the second visit, after the carrier jumped
    _e("02T08:00:00", "FSDJump", StarSystem="Test Beta", SystemAddress=2, StarPos=[10, 0, 0]),
    _e("02T08:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
       StarSystem="Test Beta", SystemAddress=2, DistFromStarLS=120.25,
       StationServices=["dock", "refuel", "commodities", "bartender"],
       LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("02T08:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
       StarSystem="Test Beta", CarrierDockingAccess="all"),
    _e("02T08:20:00", "Undocked", StationName=CS, MarketID=4711),
]

STORE = {
    "favourites": {},
    "markets": {CS: {"ts": "2026-12-02T08:06:30Z", "system": "Test Beta", "access": "all",
                     "buys": [{"key": "gold", "name": "Gold", "price": 50000, "demand": 100},
                              {"key": "bauxite", "name": "Bauxite", "price": 4000, "demand": 5000}],
                     "sells": [{"key": "silver", "name": "Silver", "price": 30000, "stock": 10},
                               {"key": "tritium", "name": "Tritium", "price": 50000, "stock": 1000}]}},
    "online": {"S5P-0NL": {"system": "Test Far", "id64": 77, "pos": [500, 0, 0],
                           "ts": "2026-12-01T12:00:00Z", "access": "all", "services": []}},
}


class TestName(unittest.TestCase):
    def test_name_strips_the_callsign_newest_wins(self):
        self.assertEqual(cv.carrier_name(EVS[:4], CS), "SILVER WREN")          # FSS
        self.assertEqual(cv.carrier_name(EVS, CS), "SILVER WREN MK2")           # the later drop
        self.assertEqual(cv.carrier_name(EVS, "M2D-7RA"), "QUIET LANTERN")      # a drop only
        self.assertIsNone(cv.carrier_name(EVS, "OWN-001"))
        # a squadron carrier or a station is no fleet carrier name
        squad = [_e("01T10:00:00", "FSSSignalDiscovered", SignalType="SquadronCarrier",
                    SignalName="WING HOME X1X-2Y2")]
        self.assertIsNone(cv.carrier_name(squad, "X1X-2Y2"))


class TestBuild(unittest.TestCase):
    def visit(self, cs=CS, evs=EVS, store=STORE, cargo=None, own=OWN):
        return cv.build_visit(evs, own, store, cargo if cargo is not None else {"gold": 7}, cs)

    def test_profile_from_docked_and_market(self):
        v = self.visit()
        self.assertEqual((v["callsign"], v["name"], v["market_id"]), (CS, "SILVER WREN MK2", 4711))
        p = v["profile"]
        # the newest Docked and the newest Market event
        self.assertEqual(p["services"], ["dock", "refuel", "commodities", "bartender"])
        self.assertEqual(p["pads"], {"small": 4, "medium": 4, "large": 8})
        self.assertEqual(p["dist_ls"], 120.25)
        self.assertEqual((p["access"], p["access_ts"]), ("all", "2026-12-02T08:06:00Z"))
        self.assertEqual(v["visits"], {"n": 2, "first": "2026-12-01T10:05:00Z", "last": "2026-12-02T08:05:00Z"})
        self.assertEqual((v["position"]["system"], v["position"]["how"]), ("Test Beta", "docked"))

    def test_a_field_never_logged_stays_out(self):
        evs = [_e("01T10:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
                  StarSystem="Test Alpha", SystemAddress=1)]
        v = self.visit(evs=evs, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertEqual(v["profile"], {})
        self.assertIsNone(v["market"])
        self.assertIsNone(v["trade"])
        self.assertIsNone(v["name"])

    def test_market_split_by_value_with_cargo(self):
        m = self.visit()["market"]
        self.assertEqual((m["ts"], m["system"]), ("2026-12-02T08:06:30Z", "Test Beta"))
        # demand x price: bauxite 20 M before gold 5 M; what you carry is marked
        self.assertEqual([(b["key"], b["carry"], b["value"]) for b in m["buys"]],
                         [("bauxite", 0, 20000000), ("gold", 7, 5000000)])
        self.assertEqual([(s["key"], s["value"]) for s in m["sells"]], [("tritium", 50000000), ("silver", 300000)])

    def test_trade_rows_and_totals(self):
        tr = self.visit()["trade"]
        self.assertEqual([(r["kind"], r["name"], r["count"], r["price"], r["total"], r["profit"]) for r in tr["rows"]],
                         [("buy", "Tritium", 5, 50000, 250000, None),
                          ("sell", "Bauxite", 20, 4000, 80000, None),            # AvgPricePaid 0: no profit
                          ("sell", "Gold", 10, 50000, 500000, 50000)])
        self.assertEqual(tr["rows"][0]["ts"], "2026-12-01T10:09:00Z")
        self.assertEqual(tr["totals"], {"n": 3, "sold_t": 30, "sold_cr": 580000, "bought_t": 5,
                                        "bought_cr": 250000, "profit": 50000, "profit_n": 1})

    def test_match_by_market_id_then_callsign(self):
        # MarketID known: the own carrier's and the station's sales are left out (above);
        # a Docked without MarketID still counts by its callsign
        evs = [_e("01T10:05:00", "Docked", StationName="M2D-7RA", StationType="FleetCarrier",
                  StarSystem="Test Alpha", SystemAddress=1, DistFromStarLS=9.0),
               _e("01T10:06:00", "MarketSell", Type="gold", Count=1, SellPrice=100, TotalSale=100, AvgPricePaid=0),
               _e("01T10:07:00", "Undocked", StationName="M2D-7RA"),
               _e("01T10:08:00", "MarketSell", Type="gold", Count=9, SellPrice=100, TotalSale=900, AvgPricePaid=0)]
        v = self.visit("M2D-7RA", evs=evs, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertIsNone(v["market_id"])
        self.assertEqual(v["profile"]["dist_ls"], 9.0)
        self.assertEqual([r["count"] for r in v["trade"]["rows"]], [1])        # only while docked there
        # with a MarketID, a sale elsewhere under the same callsign's dock does not count
        evs2 = [dict(evs[0], MarketID=31), dict(evs[1], MarketID=32)]
        v2 = self.visit("M2D-7RA", evs=evs2, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertEqual(v2["market_id"], 31)
        self.assertIsNone(v2["trade"])

    def test_own_carrier_refused(self):
        self.assertIsNone(self.visit("OWN-001"))
        # a carrier you owned before (CarrierBuy / CarrierStats id): its MarketID is yours
        self.assertIsNone(self.visit(CS, own=dict(OWN, market_ids={900, 4711})))

    def test_spansh_only_carrier(self):
        v = self.visit("S5P-0NL")
        self.assertEqual((v["position"]["system"], v["position"]["how"], v["position"]["ts"]),
                         ("Test Far", "online", "2026-12-01T12:00:00Z"))
        self.assertEqual((v["profile"], v["visits"], v["market"], v["trade"]), ({}, None, None, None))

    def test_unknown_carrier(self):
        self.assertIsNone(self.visit("ZZZ-999"))
        self.assertIsNone(self.visit("not a callsign"))

    def test_lower_case_callsign(self):
        self.assertEqual(self.visit(CS.lower())["callsign"], CS)

    def test_fifty_rows_at_most(self):
        evs = EVS[:7] + [_sell("01T10:%02d:%02d" % (10 + i // 60, i % 60), 4711, "gold", 1, 100) for i in range(60)]
        tr = self.visit(evs=evs)["trade"]
        self.assertEqual(len(tr["rows"]), cv.MAX_ROWS)
        self.assertEqual(cv.MAX_ROWS, 50)
        self.assertEqual(tr["rows"][0]["ts"], "2026-12-01T10:10:59Z")             # newest first
        self.assertEqual((tr["totals"]["n"], tr["totals"]["sold_t"]), (60, 60))     # totals over all

    def test_carry_map(self):
        d = tempfile.mkdtemp()
        self.assertEqual(cv.carry_map(d), {})
        self.assertEqual(cv.carry_map(None), {})
        with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "Ship", "Inventory": [{"Name": "Gold", "Count": 7}, {"Name": "gold", "Count": 1}]}, fh)
        self.assertEqual(cv.carry_map(d), {"gold": 8})
        with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "SRV", "Inventory": [{"Name": "gold", "Count": 2}]}, fh)
        self.assertEqual(cv.carry_map(d), {})


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jd = tempfile.mkdtemp()
        with open(os.path.join(cls.jd, "Journal.2026-12-01T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(x) + "\n" for x in EVS))
        cls.cfg.journal_dir = cls.jd
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=cls.db)
        cls.app.favourites = FavouriteStore(os.path.join(cls.jd, "favourites.json"))
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, q):
        try:
            with urllib.request.urlopen(self.base + "/api/carriers/visit" + q, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def test_answers(self):
        st, v = self.get("?cs=" + CS)
        self.assertEqual(st, 200)
        self.assertEqual((v["callsign"], v["name"], v["visits"]["n"], v["trade"]["totals"]["n"]),
                         (CS, "SILVER WREN MK2", 2, 3))
        self.assertIsNone(v["market"])                       # no snapshot in this store
        self.assertEqual(self.get("?cs=nope")[0], 400)
        self.assertEqual(self.get("")[0], 400)
        self.assertEqual(self.get("?cs=OWN-001")[0], 404)    # your own carrier has CARRIER TRADE
        self.assertEqual(self.get("?cs=ZZZ-999")[0], 404)


class TestTexts(unittest.TestCase):
    KEYS = ("CARRIER TRADE · {cs}", "back to KNOWN CARRIERS", "open the trade page of this carrier",
            "PROFILE", "Last known", "Landing pads", "From the arrival star", "Visits",
            "{n}× docked · first {a} · last {b}",
            "Market of {d} - open it again in the game for fresh figures.",
            "No market seen yet - open the commodity market there once.",
            "It traded nothing then.",
            "YOUR TRADE WITH THIS CARRIER", "sale", "purchase", "profit", "No trade with this carrier in your journals.",
            "Sold: {t} t · {cr}", "Bought: {t} t · {cr}", "Profit: {cr}",
            "the newest {n} of {m} trades", "{n} trades",
            "Orders, finances, bar, shipyard and outfitting are only known for your own carrier.",
            "This carrier is no longer known - back to KNOWN CARRIERS.")

    def test_new_texts_have_german(self):
        used, de = set(used_keys()), german()
        for k in self.KEYS:
            self.assertIn(k, used, k)
            self.assertIn(k, de, k)


if __name__ == "__main__":
    unittest.main()
