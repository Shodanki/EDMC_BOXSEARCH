# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""DAILY P&L: the ledger hands out every booking as an item on request,
leaves its other results untouched, names the span of a balance rest."""

import unittest

from fis import ledger

from .test_statement import JOURNAL, NOW, ev, ts

TRADE = [
    ev("2026-11-02T08:00:00Z", "LoadGame", ShipID=1, Ship="mandalay", Credits=10_000_000),
    ev("2026-11-02T09:00:00Z", "MarketBuy", Type="gold", Count=100, TotalCost=1_000_000),
    ev("2026-11-02T10:00:00Z", "MarketSell", Type="gold", Count=100, TotalSale=1_300_000, AvgPricePaid=10_000),
]


def items(events, **kw):
    return ledger.build_ledger(events, now=NOW, items=True, **kw)["items"]


def find(its, side, key):
    return [i for i in its if i["side"] == side and i["key"] == key]


class LedgerItemsTest(unittest.TestCase):
    def test_without_items_unchanged(self):
        plain = ledger.build_ledger(JOURNAL, now=NOW)
        self.assertNotIn("items", plain)
        self.assertNotIn("items", ledger.build_ledger(JOURNAL, items=False, now=NOW))
        full = ledger.build_ledger(JOURNAL, now=NOW, items=True)
        self.assertIn("items", full)
        self.assertEqual({k: v for k, v in full.items() if k != "items"}, plain)

    def test_buy_and_sell_items(self):
        its = items(TRADE)
        buy = find(its, "cash_out", "trade_buy")
        self.assertEqual([b["cr"] for b in buy], [1_000_000])
        self.assertIn("100", buy[0]["text"])
        self.assertIn("Gold", buy[0]["text"])
        self.assertEqual([i["cr"] for i in find(its, "income", "trade")], [1_300_000])
        self.assertEqual([i["cr"] for i in find(its, "costs", "cogs")], [1_000_000])
        self.assertEqual(buy[0]["day"], "2026-11-02")
        self.assertEqual(buy[0]["ts"], ts("2026-11-02T09:00:00Z"))

    def test_tritium_buy_is_a_cost(self):
        its = items([ev("2026-11-02T09:00:00Z", "MarketBuy", Type="tritium", Count=10, TotalCost=50_000)])
        self.assertEqual([i["cr"] for i in find(its, "costs", "tritium")], [50_000])
        self.assertEqual(find(its, "cash_out", "trade_buy"), [])

    def test_carrier_transfer_items(self):
        its = items([ev("2026-11-02T09:00:00Z", "CarrierBankTransfer", Deposit=50_000_000, PlayerBalance=5_000),
                     ev("2026-11-02T09:05:00Z", "CarrierBankTransfer", Withdraw=7_000_000, PlayerBalance=7_005_000)])
        self.assertEqual([i["cr"] for i in find(its, "carrier_out", "carrier_transfer")], [50_000_000])
        self.assertEqual([i["cr"] for i in find(its, "carrier_in", "carrier_transfer")], [7_000_000])

    def test_rest_names_its_span(self):
        first = ev("2026-12-03T10:00:00Z", "LoadGame", ShipID=1, Ship="mandalay", Credits=1_000_000)
        second = ev("2026-12-06T10:00:00Z", "LoadGame", ShipID=1, Ship="mandalay", Credits=4_000_000)
        its = items([first, second])
        rest = find(its, "income", "from_balance")
        self.assertEqual([(i["cr"], i["day"]) for i in rest], [(3_000_000, "2026-12-06")])
        self.assertEqual(rest[0]["since"], ts("2026-12-03T10:00:00Z"))

    def test_items_carry_session(self):
        its = items(TRADE)
        self.assertTrue(its)
        for i in its:
            self.assertEqual(i["session"], ts("2026-11-02T08:00:00Z"))

    def test_sold_investment_and_zero_and_no_timestamp(self):
        its = items([ev("2026-11-02T09:00:00Z", "ShipyardSell", SellShipID=2, ShipPrice=4_000_000),
                     ev("2026-11-02T09:01:00Z", "Repair", Cost=0),
                     {"event": "RepairAll", "Cost": 500}])
        self.assertEqual(len(its), 1)
        sold = its[0]
        self.assertEqual((sold["side"], sold["key"], sold["cr"], sold.get("sold")), ("invest", "ships", 4_000_000, True))
        self.assertTrue(all(i["cr"] >= 0 and isinstance(i["cr"], int) for i in its))

    def test_texts_name_mission_and_systems(self):
        its = items([ev("2026-11-02T09:00:00Z", "MissionCompleted", LocalisedName="Courier run", Reward=900_000),
                     ev("2026-11-02T09:01:00Z", "MultiSellExplorationData", Discovered=[{}, {}, {}],
                        TotalEarnings=300_000)])
        self.assertEqual(find(its, "income", "missions")[0]["text"], "Courier run")
        self.assertIn("3", find(its, "income", "exploration")[0]["text"])


if __name__ == "__main__":
    unittest.main()
