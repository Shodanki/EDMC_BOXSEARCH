# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4: mined goods are credited to the ship that mined them, also when
another ship sells them (first in, first out per commodity); selling to or
buying from the own carrier's market is a transfer, not income or a cost;
deposits, ejects and own-carrier sales use up the mined stock."""

import json
import os
import tempfile
import unittest

from fis import carriermoney, dailypnl, fleet, ledger
from fis.live import parse_ts

from .test_statement import ev

NOW = 2e9
MINER, PANTHER, NX = 11, 22, 33          # the Lakon miner, the Panther, the Explorer NX
OWN, FOREIGN, ORBIS = 3_700_000_001, 3_700_000_002, 128_000_001


def at(day, hm, name, **kw):
    return ev("2026-05-%02dT%s:00Z" % (day, hm), name, **kw)


def refined(day, hm, typ, n):
    """n MiningRefined of one commodity, a minute apart from hm."""
    h, m = (int(x) for x in hm.split(":"))
    return [at(day, "%02d:%02d" % (h + (m + i) // 60, (m + i) % 60), "MiningRefined",
               Type="$%s_name;" % typ, Type_Localised=typ.title()) for i in range(n)]


def sell(day, hm, typ, n, sale, paid=0, market=ORBIS):
    return at(day, hm, "MarketSell", MarketID=market, Type=typ, Type_Localised=typ.title(), Count=n,
              SellPrice=sale // n, TotalSale=sale, AvgPricePaid=paid)


def fly(day, hm, sid, credits=None):
    if credits is None:
        return at(day, hm, "Loadout", ShipID=sid, Ship="ship%d" % sid)
    return at(day, hm, "LoadGame", ShipID=sid, Ship="ship%d" % sid, Credits=credits)


def stats(day, hm, cid=OWN):
    return at(day, hm, "CarrierStats", CarrierID=cid, CarrierType="FleetCarrier", Callsign="ABC-123",
              Finance={"CarrierBalance": 1_000_000_000})


def build(events):
    return ledger.build_ledger(events, now=NOW, items=True)


def mining_by_ship(res):
    """{ship id: mining income} from the per-ship accounts."""
    out = {}
    for s in res["ships"]:
        cr = {r["key"]: r["cr"] for r in s["income_rows"]}.get("mining")
        if cr:
            out[s["id"]] = cr
    return out


def mining_items(res):
    return [(i["ship"], i["cr"], i["text"]) for i in res["items"] if i["side"] == "income" and i["key"] == "mining"]


class MinedGoodsTest(unittest.TestCase):
    def test_mined_goods_credit_the_miner(self):
        evs = ([fly(20, "10:00", MINER, 1_000_000)] + refined(20, "10:01", "bromellite", 58)
               + [fly(21, "09:00", PANTHER), sell(21, "10:00", "bromellite", 58, 5_800_000)])
        res = build(evs)
        self.assertEqual(mining_by_ship(res), {MINER: 5_800_000})
        self.assertEqual(mining_items(res), [(MINER, 5_800_000, "58 Bromellite")])

    def test_sale_split_over_two_miners(self):
        evs = ([fly(14, "10:00", MINER, 1_000_000)] + refined(14, "10:01", "tritium", 20)
               + refined(14, "10:30", "tritium", 10)              # the same ship again: one entry
               + [fly(14, "11:00", NX)] + refined(14, "11:01", "tritium", 10)
               + [fly(15, "09:00", PANTHER), sell(15, "10:00", "tritium", 40, 1_000_001)])
        res = build(evs)
        got = mining_items(res)
        self.assertEqual(got, [(MINER, 750_001, "30 Tritium"), (NX, 250_000, "10 Tritium")])
        self.assertEqual(sum(cr for _s, cr, _t in got), 1_000_001)
        self.assertEqual(mining_by_ship(res), {MINER: 750_001, NX: 250_000})
        self.assertEqual(res["totals"]["income"], 1_000_001)

    def test_sale_takes_the_oldest_tons_first(self):
        evs = ([fly(14, "10:00", MINER, 1_000_000)] + refined(14, "10:01", "tritium", 30)
               + [fly(14, "11:00", NX)] + refined(14, "11:01", "tritium", 10)
               + [fly(15, "09:00", PANTHER), sell(15, "10:00", "tritium", 20, 200_000),
                  sell(15, "10:05", "tritium", 20, 200_000)])
        got = mining_items(build(evs))
        self.assertEqual(got, [(MINER, 200_000, "20 Tritium"),
                               (MINER, 100_000, "10 Tritium"), (NX, 100_000, "10 Tritium")])

    def test_unknown_stock_goes_to_seller(self):
        evs = [fly(21, "09:00", PANTHER, 1_000_000), sell(21, "10:00", "painite", 10, 5_000_000)]
        res = build(evs)
        self.assertEqual(mining_by_ship(res), {PANTHER: 5_000_000})
        self.assertEqual(mining_items(res), [(PANTHER, 5_000_000, "10 Painite")])
        # partly known: the miner's tons to the miner, the rest to the seller
        evs = ([fly(20, "10:00", MINER, 1_000_000)] + refined(20, "10:01", "painite", 10)
               + [fly(21, "09:00", PANTHER), sell(21, "10:00", "painite", 25, 2_500_000)])
        self.assertEqual(mining_by_ship(build(evs)), {MINER: 1_000_000, PANTHER: 1_500_000})

    def test_cash_flow_and_rest_unchanged(self):
        evs = ([fly(14, "10:00", MINER, 1_000_000)] + refined(14, "10:01", "tritium", 30)
               + [fly(14, "11:00", NX)] + refined(14, "11:01", "tritium", 10)
               + [fly(15, "09:00", PANTHER), sell(15, "10:00", "tritium", 40, 1_000_001),
                  fly(16, "09:00", PANTHER, 2_000_001)])
        res = build(evs)
        self.assertEqual(res["rest"], {"plus": 0, "minus": 0, "gaps": 0})

    def test_sale_to_own_carrier_is_a_transfer(self):
        evs = ([fly(30, "08:00", MINER, 1_000_000), stats(30, "08:01")] + refined(30, "09:00", "tritium", 5)
               + [sell(30, "10:00", "tritium", 5, 50_000, market=OWN),
                  fly(30, "11:00", PANTHER),
                  sell(30, "12:00", "tritium", 5, 60_000),        # the queue is empty: the seller's
                  fly(31, "09:00", PANTHER, 1_110_000)])
        res = build(evs)
        self.assertEqual(res["rest"], {"plus": 0, "minus": 0, "gaps": 0})    # the stated balances agree
        moves = [(i["side"], i["key"], i["cr"], i["text"]) for i in res["items"] if i["side"].startswith("carrier")]
        self.assertEqual(moves, [("carrier_in", "carrier_market", 50_000, "5 Tritium")])
        self.assertEqual(mining_by_ship(res), {PANTHER: 60_000})
        self.assertEqual(res["totals"]["income"], 60_000)
        self.assertEqual(res["carrier"], {"deposit": 0, "withdraw": 0})       # bank transfers only, as the card
        # bought tritium sold to the own carrier: no trade income, no cost of goods either
        bought = [fly(30, "08:00", MINER, 1_000_000), stats(30, "08:01"),
                  sell(30, "10:00", "tritium", 5, 50_000, paid=9_000, market=OWN)]
        res = build(bought)
        self.assertEqual((res["totals"]["income"], res["totals"]["costs"]), (0, 0))
        self.assertEqual([i["side"] for i in res["items"]], ["carrier_in"])

    def test_buy_at_own_carrier_is_a_transfer(self):
        evs = [fly(30, "08:00", MINER, 1_000_000), stats(30, "08:01"),
               at(30, "09:00", "MarketBuy", MarketID=OWN, Type="tritium", Count=100, TotalCost=500_000),
               at(30, "09:01", "MarketBuy", MarketID=OWN, Type="gold", Count=10, TotalCost=400_000),
               fly(31, "09:00", MINER, 100_000)]
        res = build(evs)
        self.assertEqual(res["rest"], {"plus": 0, "minus": 0, "gaps": 0})
        self.assertEqual([(i["side"], i["key"], i["cr"], i["text"]) for i in res["items"]],
                         [("carrier_out", "carrier_market", 500_000, "100 Tritium"),
                          ("carrier_out", "carrier_market", 400_000, "10 Gold")])
        self.assertEqual(res["totals"]["costs"], 0)
        self.assertEqual(res["carrier"], {"deposit": 0, "withdraw": 0})

    def test_only_own_carrier_ids_count(self):
        # a carrier seen only by a jump, a dock or a fuel donation is someone else's
        evs = [fly(30, "08:00", MINER, 1_000_000),
               at(30, "08:01", "CarrierJump", MarketID=FOREIGN, StationType="FleetCarrier"),
               at(30, "08:02", "Docked", MarketID=FOREIGN, StationType="FleetCarrier"),
               at(30, "08:03", "CarrierDepositFuel", CarrierID=FOREIGN, Amount=1, Total=500),
               sell(30, "10:00", "tritium", 5, 50_000, market=FOREIGN),
               at(30, "10:01", "MarketBuy", MarketID=FOREIGN, Type="tritium", Count=10, TotalCost=100_000)]
        res = build(evs)
        self.assertEqual(mining_by_ship(res), {MINER: 50_000})
        self.assertEqual([i["key"] for i in res["items"] if i["side"] == "costs"], ["tritium"])
        # bought or bought into: CarrierBuy names the carrier as well
        own = [at(29, "08:00", "CarrierBuy", CarrierID=FOREIGN, Price=5_000_000_000)] + evs
        self.assertEqual(mining_by_ship(build(own)), {})

    def test_deposit_and_eject_reduce_stock(self):
        evs = ([fly(14, "10:00", MINER, 1_000_000), stats(14, "10:00")] + refined(14, "10:01", "tritium", 10)
               + [fly(14, "11:00", NX)] + refined(14, "11:01", "tritium", 10)
               + [at(14, "12:00", "CarrierDepositFuel", CarrierID=OWN, Amount=6, Total=1000),
                  at(14, "12:01", "EjectCargo", Type="tritium", Count=4, Abandoned=True),
                  fly(15, "09:00", PANTHER), sell(15, "10:00", "tritium", 10, 100_000)])
        res = build(evs)
        self.assertEqual(mining_by_ship(res), {NX: 100_000})
        # a cargo transfer moves the rock, it does not use it up
        moved = evs[:-1] + [at(15, "09:30", "CargoTransfer", Transfers=[
            {"Type": "tritium", "Count": 10, "Direction": "toship"}]), evs[-1]]
        self.assertEqual(mining_by_ship(build(moved)), {NX: 100_000})

    def test_foreign_carrier_donation_books_nothing(self):
        base = ([fly(14, "10:00", MINER, 1_000_000), stats(14, "10:00")] + refined(14, "10:01", "tritium", 10)
                + [at(14, "11:00", "MarketBuy", MarketID=ORBIS, Type="tritium", Count=10, TotalCost=50_000)])
        gift = [at(14, "12:00", "CarrierDepositFuel", CarrierID=FOREIGN, Amount=10, Total=900)]
        later = [fly(15, "09:00", PANTHER), sell(15, "10:00", "tritium", 10, 100_000)]
        without, res = build(base + later), build(base + gift + later)
        self.assertEqual(mining_by_ship(without), {MINER: 100_000})
        self.assertEqual(mining_by_ship(res), {PANTHER: 100_000})         # the mined tons went to the gift
        strip = (lambda r: [(i["side"], i["key"], i["cr"]) for i in r["items"]])
        self.assertEqual(strip(res), strip(without))                       # no new booking
        self.assertEqual(res["totals"]["costs"], 50_000)                   # the bought tritium stays a cost

    def test_the_archive_keeps_the_stock_events(self):
        from fis import fleet
        for name in ("MiningRefined", "CargoTransfer", "CarrierDepositFuel", "EjectCargo", "CarrierBuy",
                     "CarrierStats"):
            self.assertIn(name, fleet.EVENTS)
        self.assertEqual([e for e in ledger.EVENTS if e not in fleet.EVENTS], [])


class CarrierMarketUpkeepTest(unittest.TestCase):
    """The own carrier's market moves money between its bank and the commander, like a bank transfer: the
    upkeep estimate (PL2) leaves it out; the CARRIER card's paid in / taken out stays bank transfers."""

    def carrier(self, events):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Journal.2026-04-30T090000.01.log"), "w", encoding="utf-8") as fh:
                for e in events:
                    fh.write(json.dumps(e) + "\n")
            return fleet.Archive(d).carrier()

    def trip(self, extra=(), first=1, last=8):
        """Readings `first` and `last` (days of May), 10 M less; between them 4 M sold to the own carrier."""
        def bal(day, cr):
            return dict(stats(day, "10:00"), Finance={"CarrierBalance": cr})
        return sorted([
            at(first, "09:00", "MarketBuy", MarketID=OWN, Type="tritium", Count=1, TotalCost=1_000_000),  # not own yet
            bal(first, 100_000_000),
            sell(first + 2, "10:00", "tritium", 400, 4_000_000, market=OWN),
            sell(first + 2, "11:00", "tritium", 100, 1_000_000, market=FOREIGN),
            bal(last, 90_000_000)] + list(extra), key=lambda e: e["timestamp"])

    def test_own_market_sale_is_no_upkeep(self):
        c = self.carrier(self.trip())
        self.assertEqual(fleet.upkeep_between(c["balances"], c["transfers"], None)["cost"], 6_000_000)
        self.assertEqual([(t["deposit"], t["withdraw"]) for t in c["transfers"]], [(0, 4_000_000)])
        # DAILY P&L: readings Monday and Saturday of one ISO week - its daily share is 6 M over 5 days
        week = self.trip(first=4, last=9)
        days = dailypnl.carrier_daily(self.carrier(week), week, None, parse_ts("2026-05-09T12:00:00Z"))
        self.assertEqual((days["2026-05-05"]["cr"], days["2026-05-05"]["source"]), (1_200_000, "pl2"))
        # the CARRIER card's journal figures: bank transfers only, as the ledger's
        j = carriermoney.journal(c, self.trip(), OWN, None)
        self.assertEqual((j["deposit"], j["withdraw"], j["transfers"]), (0, 0, 0))
        self.assertEqual(j["upkeep"]["cost"], 6_000_000)

    def test_own_market_buy_is_no_upkeep(self):
        buy = at(5, "10:00", "MarketBuy", MarketID=OWN, Type="gold", Count=10, TotalCost=2_000_000)
        c = self.carrier(self.trip([buy]))
        self.assertEqual([(t["deposit"], t["withdraw"]) for t in c["transfers"]], [(0, 4_000_000), (2_000_000, 0)])
        self.assertEqual(fleet.upkeep_between(c["balances"], c["transfers"], None)["cost"], 8_000_000)

    def test_the_archive_keeps_the_market_events(self):
        self.assertIn("MarketSell", fleet.EVENTS)
        self.assertIn("MarketBuy", fleet.EVENTS)


if __name__ == "__main__":
    unittest.main()
