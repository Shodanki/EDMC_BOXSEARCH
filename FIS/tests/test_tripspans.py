# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PoC A5: the trip report offers the trips from sale to sale."""

import unittest

from fis import trip


def sale(ts, ev="MultiSellExplorationData", cr=1000):
    """One sale event at the given ISO time."""
    e = {"event": ev, "timestamp": ts}
    if ev == "SellOrganicData":
        e["BioData"] = [{"Value": cr, "Bonus": 0}]
    else:
        e["TotalEarnings"] = cr
    return e


class TestTripSpans(unittest.TestCase):
    def test_spans_newest_first(self):
        evs = [sale("2026-11-01T10:00:00Z"),
               {"event": "FSDJump", "timestamp": "2026-11-05T10:00:00Z"},
               sale("2026-11-10T20:00:00Z", cr=5_000_000),
               sale("2026-11-10T21:30:00Z", "SellOrganicData", cr=2_000_000),   # Vista next door
               sale("2026-11-24T08:00:00Z", cr=9_000_000)]
        spans = trip.sale_spans(evs)
        self.assertEqual(len(spans), 2)
        self.assertEqual(spans[0]["from"], "2026-11-10")
        self.assertEqual(spans[0]["to"], "2026-11-24")
        self.assertEqual(spans[0]["paid"], 9_000_000)
        self.assertEqual(spans[1]["paid"], 7_000_000, "UC and Vista within three hours are one homecoming")
        self.assertEqual(spans[1]["from"], "2026-11-01")

    def test_short_gaps_and_empty_sales(self):
        evs = [sale("2026-11-01T10:00:00Z"), sale("2026-11-01T20:00:00Z"),      # same day: no trip
               sale("2026-11-03T10:00:00Z", cr=0),                             # nothing paid
               {"event": "SellExplorationData", "timestamp": "2026-11-04T10:00:00Z",
                "BaseValue": 300, "Bonus": 200}]
        spans = trip.sale_spans(evs)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0]["paid"], 500)
        self.assertEqual(trip.sale_spans([]), [])
        self.assertEqual(trip.sale_spans([{"event": "SellOrganicData", "timestamp": "x"}]), [])

    def test_limit(self):
        evs = [sale("2026-%02d-01T10:00:00Z" % m) for m in range(1, 13)]
        self.assertEqual(len(trip.sale_spans(evs, limit=3)), 3)
        self.assertEqual(trip.sale_spans(evs, limit=3)[0]["to"], "2026-12-01")


if __name__ == "__main__":
    unittest.main()
