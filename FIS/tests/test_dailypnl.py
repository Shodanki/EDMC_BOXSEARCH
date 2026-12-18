# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4 DAILY P&L: the carrier's upkeep per day - Frontier first, then the week's balance drift (PL2),
then the overall estimate, else unknown; it ends at a pending decommission's ScrapTime. And the books of
a day, a month (a calendar of days, a bridge to the income statement) and a year."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from fis import dailypnl, ledger, statement


def ts(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


def ev(name, when, **kw):
    return dict(event=name, timestamp=when + "Z", **kw)


BUY = ev("CarrierBuy", "2026-11-23T10:00:00", CarrierID=7)
NOW = ts("2026-12-09T12:00:00")


class CarrierDaily(unittest.TestCase):
    def test_frontier_value_first(self):
        fr = {"per_week": 4_683_000, "saved": ts("2026-12-08T09:00:00")}
        out = dailypnl.carrier_daily({}, [BUY], fr, now=NOW)
        self.assertEqual(out["2026-12-09"], {"cr": 669_000, "source": "frontier"})
        self.assertEqual(out["2026-12-07"]["source"], "frontier")        # the week it was saved on
        self.assertNotEqual(out["2026-12-06"]["source"], "frontier")     # earlier weeks: not Frontier's figure

    def test_older_week_uses_pl2_then_estimate(self):
        carrier = {"balances": [(ts("2026-11-23T00:00:00"), 100_000_000), (ts("2026-11-29T00:00:00"), 94_000_000),
                                (ts("2026-11-30T00:00:00"), 94_000_000), (ts("2026-12-06T00:00:00"), 95_000_000)],
                   "transfers": []}
        out = dailypnl.carrier_daily(carrier, [BUY], None, now=NOW)
        self.assertEqual(out["2026-11-25"], {"cr": 1_000_000, "source": "pl2"})     # 6 days apart, -6 M
        self.assertEqual(out["2026-12-02"]["source"], "estimate")                   # that week: no cost
        self.assertEqual(out["2026-12-02"]["cr"], 384_615)

    def test_no_source_is_unknown(self):
        out = dailypnl.carrier_daily({}, [BUY], None, now=NOW)
        self.assertEqual(out["2026-11-23"], {"cr": None, "source": "unknown"})
        self.assertIn("2026-12-09", out)
        self.assertNotIn("2026-11-22", out)
        self.assertEqual(dailypnl.carrier_daily({}, [], None, now=NOW), {})

    def test_start_without_buy_is_first_carrier_event(self):
        out = dailypnl.carrier_daily({}, [ev("CarrierStats", "2026-12-01T05:00:00")], None, now=NOW)
        self.assertEqual(min(out), "2026-12-01")

    def test_foreign_carrier_invents_no_upkeep(self):
        """I1: riding someone else's carrier writes a CarrierJump (and donating tritium a CarrierDepositFuel);
        neither makes a commander without a carrier pay upkeep."""
        ride = [jev("2026-12-05T08:00:00", "LoadGame", ShipID=1, Credits=1_000),
                jev("2026-12-05T08:10:00", "Docked", StationType="FleetCarrier", StationName="X1X-1X1", MarketID=99),
                jev("2026-12-05T08:20:00", "CarrierJump", StationType="FleetCarrier", StationName="X1X-1X1",
                    MarketID=99, Docked=True, StarSystem="Sol"),
                jev("2026-12-05T08:30:00", "CarrierDepositFuel", CarrierID=99, Amount=100, Total=500),
                jev("2026-12-05T08:40:00", "SellExplorationData", TotalEarnings=1_000)]
        self.assertEqual(dailypnl.carrier_daily({}, ride, None, now=NOW), {})
        self.assertEqual(dailypnl.carrier_daily(None, ride, {"per_week": 7_000, "saved": NOW}, now=NOW), {})
        parts = dailypnl.build_parts(ride, None, None, None, NOW)
        self.assertEqual(parts["carrier"], {})
        d = dailypnl.respond("day", "2026-12-05", parts)
        self.assertNotIn("carrier_upkeep", [i["key"] for i in d["costs"]])
        self.assertEqual(d["costs_sum"], 0)

    def test_own_carrier_events_start_the_upkeep(self):
        for name in ("CarrierBankTransfer", "CarrierJumpRequest", "CarrierFinance", "CarrierCrewServices",
                     "CarrierTradeOrder", "CarrierNameChange"):
            out = dailypnl.carrier_daily({}, [ev(name, "2026-12-03T05:00:00")], None, now=NOW)
            self.assertEqual(min(out), "2026-12-03", name)

    def test_upkeep_ends_at_scrap_time(self):
        dec = ev("CarrierDecommission", "2026-12-01T10:00:00", CarrierID=7, ScrapRefund=1,
                 ScrapTime=int(ts("2026-12-05T08:00:00")))
        out = dailypnl.carrier_daily({}, [BUY, dec], None, now=NOW)
        self.assertEqual(max(out), "2026-12-05")
        cancel = ev("CarrierCancelDecommission", "2026-12-02T10:00:00", CarrierID=7)
        out = dailypnl.carrier_daily({}, [BUY, dec, cancel], None, now=NOW)
        self.assertEqual(max(out), "2026-12-09")

    def test_day_key_utc(self):
        self.assertEqual(dailypnl.day_key(ts("2026-12-05T23:59:59")), "2026-12-05")
        self.assertEqual(dailypnl.day_key(ts("2026-12-06T00:00:00")), "2026-12-06")


def jev(when, name, **kw):
    return dict({"timestamp": when + "Z", "event": name}, **kw)


DAY5 = [
    jev("2026-12-05T08:00:00", "LoadGame", ShipID=1, Ship="mandalay", Credits=10_000_000),
    jev("2026-12-05T09:00:00", "MarketBuy", Type="gold", Count=100, TotalCost=1_000_000),
    jev("2026-12-05T09:10:00", "RepairAll", Cost=50_000),
    jev("2026-12-05T09:12:00", "RefuelAll", Cost=20_000),
    jev("2026-12-05T09:30:00", "MarketSell", Type="gold", Count=100, TotalSale=1_300_000, AvgPricePaid=10_000),
    jev("2026-12-05T09:40:00", "SellOrganicData", BioData=[{"Value": 2_000_000, "Bonus": 0}]),
    jev("2026-12-05T10:10:00", "ModuleBuy", BuyPrice=500_000, SellPrice=0, ShipID=1),
    jev("2026-12-05T10:20:00", "CarrierBankTransfer", Deposit=5_000_000),
]
CARR5 = {"2026-12-05": {"cr": 669_000, "source": "frontier"}}


def books(events, now=NOW):
    led = ledger.build_ledger(events, now=now, items=True)
    return led, led["items"], dailypnl.activity_by_day(events), statement.main_segments(events)


class DayTest(unittest.TestCase):
    def test_day_lists_and_net(self):
        _led, its, secs, mains = books(DAY5)
        d = dailypnl.day(its, "2026-12-05", CARR5, secs, mains)
        self.assertEqual(sorted(i["key"] for i in d["income"]), ["exobiology", "trade"])
        self.assertEqual([i["key"] for i in d["costs"]],
                         ["trade_buy", "repairs", "fuel", "carrier_upkeep"])
        self.assertNotIn("cogs", [i["key"] for i in d["costs"]])
        self.assertEqual(d["income_sum"], 3_300_000)
        self.assertEqual(d["costs_sum"], 1_000_000 + 50_000 + 20_000 + 669_000)
        self.assertEqual(d["net"], d["income_sum"] - d["costs_sum"])
        self.assertEqual([i["key"] for i in d["invest"]], ["modules"])
        self.assertEqual([i["key"] for i in d["carrier_moves"]], ["carrier_transfer"])
        up = d["costs"][-1]
        self.assertTrue(up["est"] is True and up["cr"] == 669_000 and up["side"] == "costs")
        self.assertTrue(d["flown"])
        self.assertGreater(d["active_s"], 0)

    def test_day_without_flying_has_carrier_only(self):
        d = dailypnl.day([], "2026-12-05", CARR5, {}, {})
        self.assertFalse(d["flown"])
        self.assertEqual([i["key"] for i in d["costs"]], ["carrier_upkeep"])
        self.assertEqual(d["net"], -669_000)
        self.assertEqual(d["income"], [])

    def test_unknown_carrier_cost_shows_but_does_not_sum(self):
        d = dailypnl.day([], "2026-12-05", {"2026-12-05": {"cr": None, "source": "unknown"}}, {}, {})
        self.assertEqual(len(d["costs"]), 1)
        self.assertIsNone(d["costs"][0]["cr"])
        self.assertEqual((d["costs_sum"], d["net"]), (0, 0))

    def test_invest_or_transfer_only_day_is_not_flown(self):
        for evs in ([jev("2026-12-05T09:00:00", "ModuleBuy", BuyPrice=500, SellPrice=0, ShipID=1)],
                    [jev("2026-12-05T09:00:00", "CarrierBankTransfer", Deposit=500)]):
            _led, its, secs, mains = books(evs)
            self.assertTrue(its)
            d = dailypnl.day(its, "2026-12-05", CARR5, secs, mains)
            self.assertFalse(d["flown"])
            m = dailypnl.month(its, "2026-12", CARR5, secs, mains)
            cell = m["days"][4]
            self.assertTrue(cell["carrier_only"] and not cell["flown"])
            self.assertEqual((cell["level"], m["flown_days"]), (-1, 0))

    def test_empty_day(self):
        d = dailypnl.day([], "2030-01-01", {}, {}, {})
        self.assertEqual((d["income"], d["costs"], d["invest"], d["carrier_moves"], d["activities"]),
                         ([], [], [], [], []))
        self.assertEqual((d["income_sum"], d["costs_sum"], d["net"], d["active_s"]), (0, 0, 0, 0))
        self.assertFalse(d["flown"])

    def test_balance_rest_last_in_its_list(self):
        evs = [jev("2026-12-05T08:00:00", "LoadGame", ShipID=1, Credits=1_000),
               jev("2026-12-05T09:00:00", "CarrierBankTransfer", PlayerBalance=9_000),
               jev("2026-12-05T10:00:00", "SellOrganicData", BioData=[{"Value": 100, "Bonus": 0}])]
        _led, its, secs, mains = books(evs)
        d = dailypnl.day(its, "2026-12-05", {}, secs, mains)
        self.assertEqual([i["key"] for i in d["income"]], ["exobiology", "from_balance"])

    def test_trade_activity_columns(self):
        _led, its, secs, mains = books(DAY5)
        d = dailypnl.day(its, "2026-12-05", CARR5, secs, mains)
        rows = {r["seg"]: r for r in d["activities"]}
        t = rows["trade"]
        self.assertEqual((t["buy"], t["sell"]), (1_000_000, 1_300_000))
        self.assertGreater(t["fuel"], 0)
        self.assertGreater(t["repairs"], 0)
        self.assertEqual(t["income"], 1_300_000)
        self.assertEqual(t["costs"], 1_000_000 + 20_000 + 50_000)      # cost of sales plus the allocated costs
        self.assertEqual(t["net"], t["income"] - t["costs"])
        self.assertEqual(rows["carrier"]["costs"], 669_000)
        self.assertEqual(rows["exobiology"]["income"], 2_000_000)
        self.assertIsNone(t["per_hour"])                               # under half an hour of time

    def test_cost_follows_the_activity_at_its_time(self):
        """R10: no main segment (trade and exploration almost equal), yet the trade row gets its fuel and repairs."""
        evs = [jev("2026-12-05T08:00:00", "LoadGame", ShipID=1, Ship="mandalay", Credits=10_000_000)]
        evs += [jev("2026-12-05T09:%02d:00" % m, "MarketBuy", Type="gold", Count=1, TotalCost=1_000) for m in range(0, 50, 3)]
        evs += [jev("2026-12-05T09:10:00", "RepairAll", Cost=50_000), jev("2026-12-05T09:12:30", "RefuelAll", Cost=20_000)]
        evs += [jev("2026-12-05T09:%02d:00" % m, "Scan") for m in range(51, 60, 3)]
        evs += [jev("2026-12-05T10:%02d:00" % m, "Scan") for m in range(0, 40, 3)]
        evs.append(jev("2026-12-05T10:42:00", "RefuelAll", Cost=7_000))
        evs.sort(key=lambda e: e["timestamp"])
        _led, its, secs, mains = books(evs)
        self.assertEqual(mains, {})                                    # the SEGMENTS rule finds no main segment
        d = dailypnl.day(its, "2026-12-05", {}, secs, dailypnl.activity_locator(evs, mains))
        rows = {r["seg"]: r for r in d["activities"]}
        self.assertEqual((rows["trade"]["fuel"], rows["trade"]["repairs"]), (20_000, 50_000))
        self.assertEqual(rows["exploration"]["costs"], 7_000)           # a cost after the last span: that last span
        self.assertNotIn(statement.UNALLOCATED, rows)
        old = dailypnl.day(its, "2026-12-05", {}, secs, mains)
        self.assertEqual({r["seg"]: r for r in old["activities"]}["trade"]["fuel"], 0)

    def test_per_hour_over_half_an_hour(self):
        evs = [jev("2026-12-05T08:00:00", "LoadGame", ShipID=1)]
        evs += [jev("2026-12-05T08:%02d:00" % m, "FSDJump") for m in range(0, 50, 10)]
        evs.append(jev("2026-12-05T08:50:00", "SellExplorationData", TotalEarnings=1_000_000))
        _led, its, secs, mains = books(evs)
        d = dailypnl.day(its, "2026-12-05", {}, secs, mains)
        r = [r for r in d["activities"] if r["seg"] == "exploration"][0]
        self.assertEqual(r["seconds"], 3000)
        self.assertEqual(r["per_hour"], 1_200_000)


class MidnightTest(unittest.TestCase):
    def test_midnight_split(self):
        evs = [jev("2026-12-05T23:50:00", "MarketBuy", Type="gold", Count=10, TotalCost=1_000),
               jev("2026-12-06T00:10:00", "RepairAll", Cost=10)]
        out = dailypnl.activity_by_day(evs, gap=1800)
        self.assertEqual(out, {"2026-12-05": {"trade": 600.0}, "2026-12-06": {"trade": 600.0}})

    def test_one_second_before_and_at_midnight_are_two_days(self):
        evs = [jev("2026-12-05T23:59:59", "FSDJump"), jev("2026-12-06T00:00:00", "FSDJump"),
               jev("2026-12-06T00:00:30", "FSDJump")]
        out = dailypnl.activity_by_day(evs)
        self.assertEqual(out["2026-12-05"]["exploration"], 1.0)
        self.assertEqual(out["2026-12-06"]["exploration"], 30.0)


def _sale_events(day, count=100, paid=10_000, total=1_300_000, hour=9):
    return [jev("2026-%s" % day + "T%02d:00:00" % hour, "MarketSell", Type="gold", Count=count,
                TotalSale=total, AvgPricePaid=paid)]


# a buy in November, its sale in December, a December buy lost with the ship
BRIDGE = ([jev("2026-11-20T08:00:00", "LoadGame", ShipID=1, Ship="mandalay", Credits=10_000_000),
           jev("2026-11-25T09:00:00", "MarketBuy", Type="gold", Count=100, TotalCost=1_000_000)]
          + _sale_events("12-02")
          + [jev("2026-12-03T09:00:00", "RepairAll", Cost=30_000),
             jev("2026-12-04T08:00:00", "LoadGame", ShipID=1, Ship="mandalay", Credits=50_000_000),   # a rise
             jev("2026-12-05T09:00:00", "ModuleBuy", BuyPrice=700_000, SellPrice=0, ShipID=1),
             jev("2026-12-06T09:00:00", "CarrierBankTransfer", Deposit=2_000_000),
             jev("2026-12-09T08:00:00", "LoadGame", ShipID=1, Ship="mandalay", Credits=1_000),        # a drop
             jev("2026-12-10T09:00:00", "MarketBuy", Type="gold", Count=50, TotalCost=500_000),
             jev("2026-12-10T09:30:00", "Died"),
             jev("2026-12-10T09:40:00", "Resurrect", Option="rebuy", Cost=100_000),
             jev("2026-12-11T09:00:00", "NpcCrewPaidWage", Amount=7_000)])
NOW2 = ts("2026-12-20T12:00:00")


class MonthTest(unittest.TestCase):
    def month(self, events, label, carrier=None, statement_carrier=None):
        _led, its, secs, mains = books(events, NOW2)
        return dailypnl.month(its, label, carrier or {}, secs, mains, statement_carrier)

    def test_month_is_sum_of_days(self):
        carr = {"2026-12-%02d" % d: {"cr": 100_000, "source": "estimate"} for d in range(1, 21)}
        m = self.month(BRIDGE, "2026-12", carr)
        self.assertEqual(m["days_in_month"], 31)
        self.assertEqual(len(m["days"]), 31)
        for k in ("income_sum", "costs_sum", "net"):
            self.assertEqual(m[k], sum(d[k] for d in m["days"]))
        self.assertEqual(m["net"], m["income_sum"] - m["costs_sum"])
        self.assertEqual(m["flown_days"], sum(1 for d in m["days"] if d["flown"]))
        self.assertEqual(m["flown_days"], 4)       # the investment and transfer days are not flown
        self.assertEqual(m["days"][0]["label"], "2026-12-01")
        carrier_only = [d for d in m["days"] if d["carrier_only"]]
        self.assertTrue(carrier_only and all(d["level"] == -1 for d in carrier_only))

    def test_levels(self):
        evs = [jev("2026-12-01T08:00:00", "LoadGame", ShipID=1)]
        for day, cr in ((1, 1_000_000), (2, 1_000_000), (3, 1_000_000), (4, 100_000), (5, 5_000_000)):
            evs.append(jev("2026-12-%02dT09:00:00" % day, "SellExplorationData", TotalEarnings=cr))
        evs.append(jev("2026-12-06T09:00:00", "Repair", Cost=3_000_000))
        m = self.month(evs, "2026-12")
        lv = {d["label"][-2:]: d["level"] for d in m["days"] if d["flown"]}
        self.assertEqual(lv, {"01": 2, "02": 2, "03": 2, "04": 1, "05": 3, "06": -3})
        self.assertEqual(self.month(evs, "2026-12")["days"][10]["level"], 0)

    def test_bridge_to_statement(self):
        led, _its, _s, _m = books(BRIDGE, NOW2)
        for lab, goods, cos in (("2026-11", 1_000_000, 0), ("2026-12", 500_000, 1_000_000)):
            m = self.month(BRIDGE, lab)
            if lab == "2026-12":
                kinds = {i["side"] for i in books(BRIDGE, NOW2)[1] if i["key"] == "from_balance"}
                self.assertEqual(kinds, {"income", "costs"})
                self.assertEqual(m["invest_sum"], 700_000)
            entry = {e["label"]: e for e in led["periods"]["month"]}.get(lab) or {"label": lab}
            result = statement.statement(entry)["result"]
            b = m["bridge"]
            self.assertEqual((b["goods_bought"], b["cost_of_sales"], b["carrier_vs_statement"]), (goods, cos, 0))
            self.assertEqual(m["net"] + b["goods_bought"] - b["cost_of_sales"] + b["carrier_vs_statement"], result)

    def test_bridge_with_carrier_and_statement_estimate(self):
        carr = {"2026-12-01": {"cr": 100, "source": "pl2"}, "2026-12-02": {"cr": None, "source": "unknown"},
                "2026-12-03": {"cr": 250, "source": "pl2"}}
        led, _its, _s, _m = books(BRIDGE, NOW2)
        entry = {e["label"]: e for e in led["periods"]["month"]}["2026-12"]
        up = {"cost": 400}
        result = statement.statement(entry, up)["result"]
        m = self.month(BRIDGE, "2026-12", carr, statement_carrier=400)
        b = m["bridge"]
        self.assertEqual(b["carrier_vs_statement"], 350 - 400)
        self.assertEqual(m["net"] + b["goods_bought"] - b["cost_of_sales"] + b["carrier_vs_statement"], result)

    def test_bridge_ends_with_the_statement_result(self):
        """I3a: the server closes the bridge with the income statement's result for the month."""
        carrier = {"balances": [(ts("2026-12-01T00:00:00"), 100_000_000), (ts("2026-12-08T00:00:00"), 93_000_000)],
                   "transfers": []}
        evs = sorted(BRIDGE + [BUY], key=lambda e: e["timestamp"])
        months = {e["label"]: e for e in ledger.build_ledger(evs, None, now=NOW2)["periods"]["month"]}
        for car in (None, carrier):
            parts = dailypnl.build_parts(evs, None, car, None, NOW2)
            for lab in ("2026-11", "2026-12"):
                m = dailypnl.respond("month", lab, parts)
                b = m["bridge"]
                self.assertEqual(b["statement_result"],
                                 m["net"] + b["goods_bought"] - b["cost_of_sales"] + b["carrier_vs_statement"], lab)
                a, z = statement.bounds("month", lab)
                up = dailypnl.upkeep_between(car["balances"], [], a, min_days=3.0, until=z) if car else None
                self.assertEqual(b["statement_result"], statement.statement(months.get(lab) or {"label": lab}, up)["result"], lab)
            self.assertEqual(b["est"], car is not None)              # without a carrier figure: nothing estimated

    def test_estimate_flags(self):
        """I3d: a figure is marked "~" when an estimated item (the carrier's upkeep) went into it."""
        _led, its, secs, mains = books(DAY5)
        d = dailypnl.day(its, "2026-12-05", CARR5, secs, mains)
        self.assertEqual((d["income_est"], d["costs_est"], d["est"]), (False, True, True))
        d = dailypnl.day(its, "2026-12-05", {}, secs, mains)
        self.assertEqual((d["income_est"], d["costs_est"], d["est"]), (False, False, False))
        d = dailypnl.day([], "2026-12-05", {"2026-12-05": {"cr": None, "source": "unknown"}}, {}, {})
        self.assertFalse(d["est"])                                     # nothing estimated went into the sums
        m = dailypnl.month(its, "2026-12", CARR5, secs, mains)
        self.assertEqual([c["label"] for c in m["days"] if c["est"]], ["2026-12-05"])
        self.assertEqual((m["costs_est"], m["est"], m["income_est"]), (True, True, False))
        self.assertFalse(dailypnl.month(its, "2026-12", {}, secs, mains)["est"])
        y = dailypnl.year(its, "2026", CARR5, secs, mains)
        self.assertEqual(([r["est"] for r in y["months"]], y["est"]), ([True], True))
        self.assertEqual((y["months"][0]["best"]["est"], y["months"][0]["worst"]["est"]), (True, True))
        self.assertFalse(dailypnl.year(its, "2026", {}, secs, mains)["est"])

    def test_trade_row_has_cost_of_goods(self):
        """I3c: the trade row names its cost of goods sold, so its result reads as sold - cogs - costs."""
        _led, its, secs, mains = books(DAY5)
        t = {r["seg"]: r for r in dailypnl.day(its, "2026-12-05", CARR5, secs, mains)["activities"]}["trade"]
        self.assertEqual((t["cogs"], t["fuel"], t["repairs"], t["other"]), (1_000_000, 20_000, 50_000, 0))
        self.assertEqual(t["net"], t["sell"] - t["cogs"] - t["fuel"] - t["repairs"] - t["other"])

    def test_invest_separate_and_month_activities(self):
        m = self.month(DAY5, "2026-12")
        self.assertEqual(m["invest_sum"], 500_000)
        self.assertEqual(m["income_sum"], 3_300_000)
        self.assertIn("trade", [r["seg"] for r in m["activities"]])


class YearTest(unittest.TestCase):
    def test_year_best_worst(self):
        evs = [jev("2026-11-20T08:00:00", "LoadGame", ShipID=1),
               jev("2026-11-21T09:00:00", "SellExplorationData", TotalEarnings=2_000_000),
               jev("2026-11-22T09:00:00", "RepairAll", Cost=400_000),
               jev("2026-12-02T09:00:00", "SellExplorationData", TotalEarnings=9_000_000),
               jev("2026-12-03T09:00:00", "SellExplorationData", TotalEarnings=1_000_000)]
        _led, its, secs, mains = books(evs, NOW2)
        y = dailypnl.year(its, "2026", {}, secs, mains)
        self.assertEqual([m["label"] for m in y["months"]], ["2026-11", "2026-12"])
        nov, dec = y["months"]
        self.assertEqual((nov["best"]["label"], nov["best"]["net"]), ("2026-11-21", 2_000_000))
        self.assertEqual((nov["worst"]["label"], nov["worst"]["net"]), ("2026-11-22", -400_000))
        self.assertEqual((dec["best"]["label"], dec["worst"]["label"]), ("2026-12-02", "2026-12-03"))
        self.assertEqual(nov["flown_days"], 2)
        self.assertEqual(y["net"], sum(m["net"] for m in y["months"]))
        self.assertEqual(y["income_sum"], 12_000_000)
        self.assertEqual(y["flown_days"], 4)

    def test_year_without_data(self):
        y = dailypnl.year([], "2026", {})
        self.assertEqual((y["months"], y["net"]), ([], 0))


class EndpointTest(unittest.TestCase):
    """Task 5: /api/dailypnl - the address check, the cut views and the handler."""

    def test_route_registered(self):
        from fis import server
        self.assertIn("/api/dailypnl", server._GET_ROUTES)

    def test_parse_at(self):
        now = ts("2026-12-10T12:00:00")
        self.assertEqual(dailypnl.parse_at("day", "2026-12-09", now), ("day", "2026-12-09"))
        self.assertIsNone(dailypnl.parse_at("day", "2026-13-40", now))
        self.assertIsNone(dailypnl.parse_at("day", "abc", now))
        self.assertIsNone(dailypnl.parse_at("day", "2026-1-5", now))
        self.assertIsNone(dailypnl.parse_at("month", "2026-W50", now))
        self.assertIsNone(dailypnl.parse_at("week", "2026-12", now))
        self.assertEqual(dailypnl.parse_at("month", "2026-12", now), ("month", "2026-12"))
        self.assertEqual(dailypnl.parse_at("year", None, now), ("year", "2026"))
        self.assertEqual(dailypnl.parse_at("month", None, now), ("month", "2026-12"))
        self.assertEqual(dailypnl.parse_at("day", None, now), ("day", "2026-12-10"))
        self.assertIsNone(dailypnl.parse_at("year", "26", now))

    def _parts(self):
        return dailypnl.build_parts(DAY5, None, None, None, NOW)

    def test_views_cut_from_the_parts(self):
        parts = self._parts()
        self.assertEqual(parts["first_day"], "2026-12-05")
        d = dailypnl.respond("day", "2026-12-05", parts)
        self.assertEqual((d["view"], d["label"], d["first_day"]), ("day", "2026-12-05", "2026-12-05"))
        self.assertEqual(d["income_sum"], 3_300_000)
        m = dailypnl.respond("month", "2026-12", parts)
        self.assertEqual((m["view"], len(m["days"])), ("month", 31))
        y = dailypnl.respond("year", "2026", parts)
        self.assertEqual((y["view"], y["flown_days"]), ("year", 1))

    def test_future_day_and_no_data(self):
        parts = self._parts()
        d = dailypnl.respond("day", "2030-01-01", parts)
        self.assertEqual((d["net"], d["income"], d["costs"], d["flown"]), (0, [], [], False))
        empty = dailypnl.build_parts([], None, None, None, NOW)
        self.assertIsNone(empty["first_day"])
        self.assertEqual(dailypnl.respond("month", "2026-12", empty)["net"], 0)

    def test_month_gets_the_statement_carrier(self):
        carrier = {"balances": [(ts("2026-12-01T00:00:00"), 100_000_000), (ts("2026-12-08T00:00:00"), 93_000_000)],
                   "transfers": []}
        parts = dailypnl.build_parts(DAY5 + [BUY], None, carrier, None, NOW)
        m = dailypnl.respond("month", "2026-12", parts)
        up = dailypnl.upkeep_between(carrier["balances"], [], *statement.bounds("month", "2026-12")[:1],
                                     min_days=3.0, until=statement.bounds("month", "2026-12")[1])
        shares = sum(v["cr"] or 0 for k, v in parts["carrier"].items() if k.startswith("2026-12-"))
        self.assertEqual(m["bridge"]["carrier_vs_statement"], shares - up["cost"])

    def _handler(self, evs):
        import tempfile
        from fis import server

        class Arch:
            rev = 3

            def refresh(self):
                pass

            def events(self):
                return evs

            def carrier(self):
                return None

        class App:
            archive = Arch()
            cfg = type("C", (), {"plugin_dir": tempfile.gettempdir() + "/no-such-plugin-dir"})()
            calls = 0

            def __init__(self):
                self._c = {}

            def live_state(self):
                return {"status": {}}

            def cached(self, key, sig, build):
                if key not in self._c or self._c[key][0] != sig:
                    self.calls += 1
                    self._c[key] = (sig, build())
                return self._c[key][1]

        h = server.Handler.__new__(server.Handler)
        h.app = App()
        h.out = []
        h._json = lambda obj, code=200: h.out.append((code, obj))
        return h

    def test_handler_400_and_200(self):
        h = self._handler(DAY5)
        h._get_dailypnl({"view": ["day"], "at": ["2026-13-40"]})
        h._get_dailypnl({"view": ["week"]})
        self.assertEqual(h.out, [(400, {"error": "bad view or date"})] * 2)
        h.out.clear()
        h._get_dailypnl({"view": ["day"], "at": ["2026-12-05"]})
        h._get_dailypnl({"view": ["month"], "at": ["2026-12"]})
        h._get_dailypnl({"view": ["year"], "at": ["2026"]})
        h._get_dailypnl({"view": ["day"], "at": ["2030-01-01"]})
        self.assertEqual([c for c, _ in h.out], [200] * 4)
        self.assertEqual([o["view"] for _, o in h.out], ["day", "month", "year", "day"])
        self.assertEqual(h.out[0][1]["label"], "2026-12-05")
        self.assertEqual(h.app.calls, 1)                 # the heavy parts were built once


class SpeedTest(unittest.TestCase):
    """I4: a year of journals - the timed spans are walked once per build, and parallel requests build once."""

    def test_spans_walked_once_per_build(self):
        real, calls = statement.timed_spans, []

        def counting(*a, **kw):
            calls.append(1)
            return real(*a, **kw)
        with mock.patch.object(statement, "timed_spans", counting):
            dailypnl.build_parts(DAY5, None, None, None, NOW)
        self.assertEqual(len(calls), 1)

    def test_precomputed_spans_give_the_same(self):
        evs = sorted(DAY5 + BRIDGE, key=lambda e: e["timestamp"])
        spans = list(statement.timed_spans(evs, None, statement.GAP_S))
        mains = statement.main_segments(evs)
        self.assertEqual(statement.main_segments(evs, spans=spans), mains)
        self.assertEqual(dailypnl.activity_by_day(evs, spans=spans), dailypnl.activity_by_day(evs))
        self.assertEqual(dailypnl.activity_locator(evs, mains, spans=spans).spans,
                         dailypnl.activity_locator(evs, mains).spans)

    def test_statement_names_are_public(self):
        """m3: dailypnl uses statement.label and statement.timed_spans; the old private names still work."""
        self.assertIs(statement._label, statement.label)
        self.assertIs(statement._timed_spans, statement.timed_spans)
        self.assertEqual(statement.label("week", ts("2026-12-09T12:00:00")), "2026-W50")

    def _app(self):
        from fis import server
        a = server.App.__new__(server.App)
        a._cache, a._cache_lock = {}, threading.Lock()
        return a

    def test_parallel_requests_build_once(self):
        app, calls, go = self._app(), [], threading.Barrier(2)

        def build():
            calls.append(1)
            time.sleep(0.3)
            return {"parts": len(calls)}
        out = []

        def request():
            go.wait(5)
            out.append(app.cached("dailypnl", ("rev", 1), build))
        ths = [threading.Thread(target=request) for _ in range(2)]
        for th in ths:
            th.start()
        for th in ths:
            th.join(5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(out, [{"parts": 1}] * 2)

    def test_other_keys_do_not_wait(self):
        app, other_done = self._app(), threading.Event()
        th = threading.Thread(target=app.cached, args=("slow", 1, lambda: other_done.wait(5)))
        th.start()
        time.sleep(0.05)
        t0 = time.monotonic()
        self.assertEqual(app.cached("quick", 1, lambda: other_done.set() or 7), 7)
        self.assertLess(time.monotonic() - t0, 2.0)
        th.join(5)


# I1 (5.4): the item texts of the page, run under Node with the imports stubbed
ITEM_SCRIPT = r"""
import fs from "fs";
const stubs = 'const getJSON = () => null, el = () => null, frame = () => null, fmt = (x) => String(x);\n' +
  'const t = (s) => "<" + s + ">", N_ = (s) => s, locale = () => "en", SEG = {};\n';
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*;$/gm, "");
fs.writeFileSync(process.argv[3], stubs + code + "\nexport { itemText };\n");
const { itemText } = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
console.log(JSON.stringify(JSON.parse(process.argv[4]).map(itemText)));
"""


@unittest.skipUnless(shutil.which("node"), "Node not installed")
class ItemTextTest(unittest.TestCase):
    """5.4: a carrier transfer of goods (a sale to or a buy at the own carrier's market) names the goods."""

    def texts(self, items):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "dailypnl.js")
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "run.mjs")
            with open(js, "w", encoding="utf-8") as fh:
                fh.write(ITEM_SCRIPT)
            res = subprocess.run([shutil.which("node"), js, web, os.path.join(d, "pnl.mjs"), json.dumps(items)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        return json.loads(res.stdout)

    def test_carrier_market_names_its_goods(self):
        got = self.texts([{"key": "carrier_market", "side": "carrier_in", "text": "475 Tritium"},
                          {"key": "carrier_market", "side": "carrier_out", "text": "10 Gold"},
                          {"key": "carrier_transfer", "side": "carrier_in", "text": "carrier"},
                          {"key": "carrier_transfer", "side": "carrier_out", "text": "carrier"}])
        self.assertEqual(got, ["<sold to own carrier> · 475 Tritium", "<bought from own carrier> · 10 Gold",
                               "<from carrier>", "<to carrier>"])


class CarrierMarketTest(unittest.TestCase):
    """5.4: a sale to or a buy at the own carrier's market is a carrier move - listed, never in the net."""

    def test_carrier_market_stays_out_of_the_net(self):
        evs = [ev("LoadGame", "2026-05-30T08:00:00", ShipID=1, Credits=1_000_000),
               ev("CarrierStats", "2026-05-30T08:01:00", CarrierID=9, Finance={"CarrierBalance": 1}),
               ev("MarketSell", "2026-05-30T10:00:00", MarketID=9, Type="tritium", Count=475, TotalSale=4_870_000,
                  AvgPricePaid=0),
               ev("MarketBuy", "2026-05-30T10:05:00", MarketID=9, Type="gold", Count=10, TotalCost=400_000),
               ev("LoadGame", "2026-05-31T08:00:00", ShipID=1, Credits=5_470_000)]
        its = ledger.build_ledger(evs, None, now=NOW, items=True)["items"]
        d = dailypnl.day(its, "2026-05-30", {}, {}, {})
        self.assertEqual([(i["key"], i["side"], i["cr"]) for i in d["carrier_moves"]],
                         [("carrier_market", "carrier_in", 4_870_000), ("carrier_market", "carrier_out", 400_000)])
        self.assertEqual((d["income_sum"], d["costs_sum"], d["net"], d["flown"]), (0, 0, 0, False))
        self.assertEqual(dailypnl.day(its, "2026-05-31", {}, {}, {})["income"], [])    # no balance rest
        m = dailypnl.month(its, "2026-05", {}, {}, {})
        b = m["bridge"]
        entry = {e["label"]: e for e in ledger.build_ledger(evs, None, now=NOW)["periods"]["month"]}.get("2026-05")
        result = statement.statement(entry or {"label": "2026-05"}, None)["result"]
        self.assertEqual(m["net"] + b["goods_bought"] - b["cost_of_sales"] + b["carrier_vs_statement"], result)


if __name__ == "__main__":
    unittest.main()
