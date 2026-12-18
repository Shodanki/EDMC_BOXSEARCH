# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PoC B4: the activity of the last minutes picks the OBS source's view."""

import tempfile
import unittest

from fis import activity, live


class TestActivity(unittest.TestCase):
    def test_exploring_then_mining(self):
        a = activity.Activity()
        t = 1000.0
        self.assertEqual(a.feed("FSDJump", {}, t), "exploration")
        a.feed("FSSDiscoveryScan", {}, t + 10)
        self.assertIsNone(a.feed("ProspectedAsteroid", {}, t + 20), "one rock does not flip the picture")
        for i in range(4):
            a.feed("MiningRefined", {}, t + 30 + i)
        self.assertEqual(a.current, "mining")
        self.assertEqual(a.state(t + 40)["view"], "mining")

    def test_window(self):
        a = activity.Activity()
        a.feed("Bounty", {}, 0.0)
        self.assertEqual(a.current, "combat")
        self.assertEqual(a.scores(activity.WINDOW_S + 1), {}, "old events fade out")
        self.assertEqual(a.feed("FSDJump", {}, activity.WINDOW_S + 2), "exploration")

    def test_mined_haul_sold(self):
        a = activity.Activity()
        a.feed("MiningRefined", {}, 0.0)
        a.feed("MarketSell", {"Type": "Painite"}, 10.0)
        a.feed("MarketSell", {"Type": "painite"}, 20.0)
        self.assertEqual(a.current, "mining", "selling the haul keeps the miner a miner")
        self.assertIsNone(a.feed("Music", {}, 30.0))

    def test_damaged_lines(self):
        a = activity.Activity()
        self.assertEqual(a.feed("MarketSell", {"Type": None}, 1.0), "trade")
        a.feed("MarketSell", {"Type": 5}, 2.0)
        self.assertIsNone(a.feed("FSDJump", {}, "soon"))

    def test_live_state(self):
        lt = live.LiveTracker(tempfile.mkdtemp())
        lt._emit = lambda *a, **k: None
        lt.feed({"event": "MarketBuy", "timestamp": "2026-12-09T10:00:00Z", "Type": "gold"})
        self.assertEqual(lt.state["activity"]["activity"], "trade")
        self.assertEqual(lt.state["activity"]["view"], "trade")


if __name__ == "__main__":
    unittest.main()
