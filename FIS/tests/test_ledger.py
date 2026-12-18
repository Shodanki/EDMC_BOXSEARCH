# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.0 GAIN / LOSS: income, running costs and investment per ship and for
the commander, and the rest the credit balance shows."""

import unittest

from fis import fleet, ledger
from fis.live import parse_ts


def ev(day, hm, name, **kw):
    return dict({"timestamp": "2026-11-%02dT%s:00Z" % (day, hm), "event": name}, **kw)


def rows(acc):
    return {r["key"]: r["cr"] for r in acc}


TRIP = [
    ev(10, "08:00", "LoadGame", ShipID=1, Ship="explorer_nx", ShipName="SCOUT", Credits=1_000_000),
    ev(10, "08:10", "RefuelAll", Cost=500),
    ev(10, "09:00", "SellOrganicData", BioData=[{"Value": 2_000_000, "Bonus": 0}, {"Value": 1_000_000, "Bonus": 4_000_000}]),
    ev(10, "09:05", "MultiSellExplorationData", TotalEarnings=300_000),
    ev(10, "09:10", "RepairAll", Cost=1_500),
    # a new ship: its price belongs to the ship the shipyard names next
    ev(10, "10:00", "ShipyardBuy", ShipType="mandalay", ShipPrice=15_000_000, StoreOldShip="explorer_nx", StoreShipID=1),
    ev(10, "10:00", "ShipyardNew", ShipType="mandalay", NewShipID=2),
    ev(10, "10:05", "ModuleBuy", BuyPrice=1_200_000, SellPrice=200_000, Ship="mandalay", ShipID=2),
    ev(10, "10:30", "MarketBuy", Type="gold", Count=10, BuyPrice=40_000, TotalCost=400_000),
    ev(10, "11:00", "MarketSell", Type="gold", Count=10, SellPrice=50_000, TotalSale=500_000, AvgPricePaid=40_000),
    ev(10, "11:10", "MarketSell", Type="tritium", Count=100, SellPrice=50_000, TotalSale=5_000_000, AvgPricePaid=0),
    ev(10, "11:20", "CommunityGoalReward", Reward=10_000_000),
    ev(10, "11:30", "CarrierBankTransfer", Deposit=1_000_000, PlayerBalance=0),
    ev(10, "12:00", "Resurrect", Option="rebuy", Cost=750_000, Bankrupt=False),
]


class TestLedger(unittest.TestCase):
    def test_income_costs_and_investment_apart(self):
        r = ledger.build_ledger(TRIP, now=1e10)
        T = r["totals"]
        inc = rows(T["income_rows"])
        self.assertEqual(inc["exobiology"], 7_000_000)               # value + first-footfall bonus
        self.assertEqual(inc["exploration"], 300_000)
        self.assertEqual(inc["trade"], 500_000)                       # GV2: the full sale price
        self.assertEqual(inc["mining"], 5_000_000)                    # AvgPricePaid 0: mined
        self.assertEqual(inc["community_goals"], 10_000_000)
        costs = rows(T["cost_rows"])
        costs.pop("from_balance")                                     # see the balance test
        self.assertEqual(costs, {"cogs": 400_000, "fuel": 500, "repairs": 1_500, "ship_loss": 750_000})
        self.assertEqual(rows(T["invest_rows"]), {"ships": 15_000_000, "modules": 1_000_000})
        self.assertEqual(T["net"], T["income"] - T["costs"])
        self.assertEqual(r["carrier"], {"deposit": 1_000_000, "withdraw": 0})   # a transfer, no gain or loss
        self.assertEqual(r["deaths"][0]["cost"], 750_000)
        self.assertEqual(r["deaths"][0]["type"], "mandalay")

    def test_per_ship_and_the_commander(self):
        r = ledger.build_ledger(TRIP, now=1e10)
        by = {s["id"]: s for s in r["ships"]}
        self.assertEqual(by[1]["income"], 7_300_000)                  # bio and data sold in the explorer
        self.assertEqual(by[1]["costs"], 2_000)
        self.assertEqual((by[2]["invest"], by[2]["costs"]), (16_000_000, 750_000 + 400_000))   # rebuy, the gold's cost
        self.assertTrue(by[2]["current"])
        self.assertEqual(r["cmdr"]["income"], 10_000_000 + r["rest"]["plus"])   # the CG and the balance rest

    def test_the_balance_shows_what_was_not_booked(self):
        # 1 M at login; booked: -500 +7 M +0.3 M -1500 -15 M -1 M -0.4 M +0.5 M +5 M +10 M -1 M transfer
        booked = -500 + 7_000_000 + 300_000 - 1_500 - 15_000_000 - 1_000_000 - 400_000 + 500_000 + 5_000_000 \
            + 10_000_000 - 1_000_000
        r = ledger.build_ledger(TRIP, now=1e10)
        # the transfer says the commander kept 0: a mission reward or the like is missing
        self.assertEqual(r["rest"]["minus"], 1_000_000 + booked)
        self.assertEqual(r["rest"]["gaps"], 1)
        missions = TRIP[:-2] + [ev(10, "11:25", "MissionCompleted", Reward=-(1_000_000 + booked))] + TRIP[-2:]
        self.assertEqual(ledger.build_ledger(missions, now=1e10)["rest"]["gaps"], 0)

    def test_each_unexplained_move_listed(self):
        # ST12 (5.1.0): the moves behind "from the balance", largest first kept, newest first shown
        booked = -500 + 7_000_000 + 300_000 - 1_500 - 15_000_000 - 1_000_000 - 400_000 + 500_000
        booked += 5_000_000 + 10_000_000 - 1_000_000
        r = ledger.build_ledger(TRIP + [ev(11, "08:00", "LoadGame", ShipID=2, Ship="mandalay", Credits=250_000)],
                                now=1e10)
        # after the transfer 0 Cr, the rebuy booked (-750 k): 250 k at the next login is 1 M unexplained
        self.assertEqual([j["cr"] for j in r["jumps"]], [1_000_000, -(1_000_000 + booked)])
        self.assertEqual(r["jumps"][0]["ts"], parse_ts("2026-11-11T08:00:00Z"))
        many = [(float(i), float(i * 1000 - 5000)) for i in range(20)]
        top = ledger._jumps(many)
        self.assertEqual(len(top), ledger.JUMPS_TOP)
        self.assertEqual(top[0]["ts"], 19.0, "newest first")
        self.assertNotIn(5.0, [j["ts"] for j in top], "the small ones left out")
        self.assertEqual(ledger._jumps([(1.0, 999.0), (2.0, -450.0)]), [], "below 1000 Cr: no story")

    def test_codex_vouchers_kept_slim(self):
        # ST13: a codex entry that paid a voucher stays in the archive - as a
        # CodexVoucher when it is no biology (the bio counts read CodexEntry)
        geo = fleet.Archive._slim({"event": "CodexEntry", "timestamp": "t", "Category": "$Codex_Category_Geology;",
                                   "VoucherAmount": 2500, "Region_Localised": "Inner Orion Spur", "SystemAddress": 9})
        self.assertEqual(geo, {"event": "CodexVoucher", "timestamp": "t", "VoucherAmount": 2500,
                               "Region_Localised": "Inner Orion Spur"})
        self.assertIsNone(fleet.Archive._slim({"event": "CodexEntry", "Category": "$Codex_Category_Geology;"}))
        bio = fleet.Archive._slim({"event": "CodexEntry", "timestamp": "t", "Category": "$Codex_Category_Biology;",
                                   "VoucherAmount": 50000, "Name_Localised": "Osseus", "SystemAddress": 9})
        self.assertEqual((bio["event"], bio["VoucherAmount"], bio["Name_Localised"]), ("CodexEntry", 50000, "Osseus"))

    def test_power_share_named_in_open(self):
        """14.12.2026: a Powerplay power's share of a bounty (1,000 Cr Li
        Yong-Rui) stays held when redeemed under another power - LEDGER >
        OPEN names it and where it is paid, in English and German."""
        import os
        import re
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "views", "ledger.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        body = js[js.index("function voucherRows(V)"):js.index("// ST12 (5.1.0)")]
        self.assertIn("V.power", body)
        key = "Of it {c} for {p} (Powerplay): paid only in a system {p} controls."
        self.assertIn('t("' + key + '"', body)
        self.assertRegex(de, re.escape('"' + key + '": "') + r"Davon \{c\} für \{p\}")

    def test_trade_gross_keeps_the_net(self):
        """GV2: trade at its full sale with the goods' cost beside it - the
        net, the cash flow and the balance rest stay what they were; the
        purchase is no cost, mined goods have no cost of goods."""
        r = ledger.build_ledger(TRIP, now=1e10)
        T = r["totals"]
        self.assertEqual(rows(T["income_rows"])["trade"] - rows(T["cost_rows"])["cogs"], 100_000)
        self.assertEqual(T["net"], 7_300_000 + 100_000 + 5_000_000 + 10_000_000 - 2_000 - 750_000
                         + r["rest"]["plus"] - r["rest"]["minus"])
        bought = [ev(10, "08:00", "MarketBuy", Type="gold", Count=10, TotalCost=400_000)]
        self.assertEqual(ledger.build_ledger(bought)["totals"]["costs"], 0)
        mined = [ev(10, "08:00", "MarketSell", Type="painite", Count=5, TotalSale=1_000_000, AvgPricePaid=0)]
        self.assertNotIn("cogs", rows(ledger.build_ledger(mined)["totals"]["cost_rows"]))

    def test_ship_costs_per_session(self):
        """GV2: the running costs booked to a ship, per session (LoadGame),
        ship and week - for the segments; the cost of goods is not among
        them, it belongs to trade."""
        r = ledger.build_ledger(TRIP, now=1e10)
        by = {(x["ship"], x["week"]): x for x in r["ship_costs"]}
        self.assertEqual(by[(1, "2026-W46")]["costs"], {"fuel": 500, "repairs": 1_500})
        self.assertEqual(by[(2, "2026-W46")]["costs"], {"ship_loss": 750_000})     # no cogs
        self.assertEqual({x["session"] for x in r["ship_costs"]}, {parse_ts("2026-11-10T08:00:00Z")})
        total = sum(sum(x["costs"].values()) for x in r["ship_costs"])
        self.assertEqual(total, 500 + 1_500 + 750_000)

    def test_period(self):
        late = TRIP + [ev(20, "08:00", "RepairAll", Cost=99)]
        now = 1795161600 + 3600                                      # 2026-11-20 09:00 UTC
        r = ledger.build_ledger(late, days=1, now=now)
        self.assertEqual(rows(r["totals"]["cost_rows"]), {"repairs": 99})
        self.assertFalse(r["totals"]["income_rows"])

    def test_the_archive_keeps_every_money_event(self):
        self.assertEqual([e for e in ledger.EVENTS if e not in fleet.EVENTS], [])

    def test_the_archive_keeps_the_login_balance(self):
        """AU1 (18.11.): the archive slimmed LoadGame to its time, so the
        ledger never saw the balance or the ship at login - the balance
        check only had the carrier transfers. Through the archive the books
        must come out as from the raw journal."""
        out, fid = [], None
        for e in TRIP:
            fid = fleet.Archive._take(e, fid, out)
        lg = next(e for e in out if e["event"] == "LoadGame")
        self.assertEqual((lg["Credits"], lg["ShipID"], lg["ShipName"]), (1_000_000, 1, "SCOUT"))
        raw, archived = ledger.build_ledger(TRIP), ledger.build_ledger(out)
        self.assertEqual(archived["totals"], raw["totals"])
        self.assertEqual(archived["rest"], raw["rest"])
        self.assertEqual([s["id"] for s in archived["ships"]], [s["id"] for s in raw["ships"]])


if __name__ == "__main__":
    unittest.main()
