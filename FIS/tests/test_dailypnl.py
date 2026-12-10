# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4 DAILY P&L: the carrier's upkeep per day - Frontier first, then the week's balance drift (PL2),
then the overall estimate, else unknown; it ends at a pending decommission's ScrapTime."""

import unittest
from datetime import datetime, timezone

from fis import dailypnl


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


if __name__ == "__main__":
    unittest.main()
