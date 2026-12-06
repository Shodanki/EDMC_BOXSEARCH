# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Z3c (5.3): the orbit model against later sightings - "Orbit model hits"
in STATISTICS > LEARNING STATUS."""
import threading
import unittest

from fis import orbitnow
from fis import realitycheck as rc
from fis import server


def scan(sa, bid, ts, arrival, event="Scan"):
    return {"event": event, "timestamp": ts, "SystemAddress": sa, "BodyID": bid,
            "DistanceFromArrivalLS": arrival}


class SightingsTest(unittest.TestCase):
    def test_every_scan_with_a_distance_once(self):
        evs = [scan(1, 3, "2026-12-01T10:00:00Z", 120.5), scan(1, 3, "2026-12-01T10:00:00Z", 120.5),
               scan(1, 4, "2026-12-03T10:00:00Z", 300.0), scan(2, 0, "2026-12-01T10:00:00Z", 0.0),
               scan(2, 5, "not a time", 10.0), scan(2, 6, "2026-12-01T10:00:00Z", 9.0, "FSSBodySignals"),
               {"event": "Scan", "timestamp": "2026-12-01T10:00:00Z", "SystemAddress": 2, "BodyID": 7}]
        seen = orbitnow.sightings(evs)
        self.assertEqual(list(seen), [1])
        self.assertEqual(seen[1], [(3, 1796119200.0, 120.5), (4, 1796292000.0, 300.0)])

    def test_check_counts_hits_systems_and_days(self):
        seen = {1: [(3, 0.0, 1.0)], 2: [(4, 0.0, 1.0)], 3: [(5, 0.0, 1.0)]}
        rows = {1: [{"body_id": 3}], 2: [{"body_id": 4}], 3: []}
        got = {1: [(3, 86400.0, 0.002), (3, 3 * 86400.0, 0.004)], 2: [(4, 10 * 86400.0, 0.2)]}

        def recheck(rs, obs):
            return got[rs[0]["body_id"] - 2]
        out = orbitnow.check(seen, lambda sa: rows[sa], recheck)
        self.assertEqual(out, {"ok_pct": 66.7, "n": 3, "systems": 2, "days": 3.0})
        self.assertIsNone(orbitnow.check({}, lambda sa: [], recheck))
        self.assertIsNone(orbitnow.check(seen, lambda sa: rows[sa], lambda r, o: 1 / 0))


class OrbitRowTest(unittest.TestCase):
    def test_row_good_thin_and_pending(self):
        def row(o):
            return {r["key"]: r for r in rc.build({"orbit": o})}["orbit"]
        good = row({"ok_pct": 95.7, "n": 832, "systems": 268, "days": 0.6})
        self.assertIs(good["good"], True)
        self.assertEqual((good["pct"], good["systems"], good["days"], good["n"]), (95.7, 268, 0.6, 832))
        self.assertIn("95.7 % within 1 % of the orbit", good["value"])
        self.assertIs(row({"ok_pct": 80.0, "n": 40, "systems": 9, "days": 2.0})["good"], False)
        self.assertIsNone(row({"ok_pct": 100.0, "n": 3, "systems": 1, "days": 2.0})["good"])     # thin
        wait = row({"pending": True})
        self.assertTrue(wait["pending"])
        self.assertIsNone(wait["value"])
        self.assertIsNone(row(None)["value"])


class ModeTest(unittest.TestCase):
    def test_choice_wins_else_the_check_decides(self):
        good = {"ok_pct": 95.7, "n": 832}
        self.assertEqual(orbitnow.mode("scan", good), ("scan", False))
        self.assertEqual(orbitnow.mode("now", None), ("now", False))
        self.assertEqual(orbitnow.mode(None, good), ("now", True))
        self.assertEqual(orbitnow.mode("later", good), ("now", True))
        for thin in (None, {"pending": True}, {"ok_pct": 89.9, "n": 832}, {"ok_pct": 100.0, "n": 9}):
            with self.subTest(check=thin):
                self.assertEqual(orbitnow.mode(None, thin), ("scan", True))


class _Archive:
    rev, edd_state = 1, {"state": "off"}

    def events(self, fid=None):
        return [scan(1, 3, "2026-12-01T10:00:00Z", 120.5)]


class _Hub:
    def __init__(self):
        self.events = []

    def publish(self, kind, data):
        self.events.append(kind)


class _SR:
    CHECK_BAR = 0.01

    @staticmethod
    def orbit_recheck(rows, obs):
        return [(3, 7 * 86400.0, 0.001)] * 12


class _Model:
    @staticmethod
    def plugin():
        class P:
            sysroute = _SR
        return P


class _DB:
    @staticmethod
    def bodies_of(sa):
        return [{"body_id": 3}]


class BackgroundTest(unittest.TestCase):
    """Like the Kepler watch: a request never waits for the check."""

    def _app(self):
        a = server.App.__new__(server.App)
        a.archive, a.hub, a.model, a.db = _Archive(), _Hub(), _Model(), _DB()
        a._cache, a._cache_lock = {}, threading.Lock()
        a._orbit_busy, a._orbit_last = False, None
        return a

    def test_request_does_not_wait(self):
        a = self._app()
        self.assertIn(a.orbit_check(), ({"pending": True}, {"ok_pct": 100.0, "n": 12, "systems": 1, "days": 7.0}))
        for th in threading.enumerate():
            if th.name == "fis-orbit":
                th.join(5)
        self.assertEqual(a.orbit_check(), {"ok_pct": 100.0, "n": 12, "systems": 1, "days": 7.0})
        self.assertEqual(a.hub.events, ["scan"])

    def test_wait(self):
        self.assertEqual(self._app().orbit_check(wait=True)["n"], 12)


if __name__ == "__main__":
    unittest.main()
