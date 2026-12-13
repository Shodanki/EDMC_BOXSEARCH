# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Threat warning (5.4): the live tracker follows threats with the plugin's Watch -
fed live, fed silently on prime(), absent without the plugin module."""

import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from fis import live
from fis.live import LiveTracker

from tests.test_api import fed_tracker, make_cfg


def setUpModule():
    """The plugin's pure modules (threatwarn) importable, whichever test runs first."""
    make_cfg(os.devnull, ".")


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pirate(t, symbol="$Pirate_StartInterdiction07;"):
    return {"timestamp": _iso(t), "event": "ReceiveText", "Channel": "npc",
            "From": "$npc_name_decorate:#name=Peter Fernow;", "From_Localised": "Peter Fernow",
            "Message": symbol, "Message_Localised": "Invented text"}


def _fight(t0):
    """The shape of a damaged-and-repaired fight, with invented names; times are t0 + offset."""
    return [
        {"timestamp": _iso(t0), "event": "FSDJump", "StarSystem": "Invented Gap",
         "SystemSecurity": "$SYSTEM_SECURITY_low;"},
        _pirate(t0 + 5),
        {"timestamp": _iso(t0 + 20), "event": "Interdicted", "Submitted": False,
         "Interdictor": "Peter Fernow", "IsPlayer": False},
        {"timestamp": _iso(t0 + 22), "event": "UnderAttack", "Target": "You"},
        {"timestamp": _iso(t0 + 25), "event": "HullDamage", "Health": 0.7, "PlayerPilot": True, "Fighter": False},
        {"timestamp": _iso(t0 + 40), "event": "UnderAttack", "Target": "You"},
        {"timestamp": _iso(t0 + 400), "event": "RepairAll", "Cost": 46350},
    ]


class TestThreat(unittest.TestCase):
    def test_live_feed(self):
        import threatwarn
        lt = fed_tracker()
        now = time.time()
        lt.feed(_pirate(now - 5))
        lt.feed({"timestamp": _iso(now - 4), "event": "UnderAttack", "Target": "You"})
        snap = lt.snapshot()["threat"]
        self.assertEqual(threatwarn.view(snap, now)["level"], 3)

    def test_prime_old_attack(self):
        import threatwarn
        tmp = tempfile.mkdtemp(prefix="fis-threat-")
        try:
            now = time.time()
            with open(os.path.join(tmp, "Journal.2026-12-10T180000.01.log"), "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(e) for e in _fight(now - 7200)) + "\n")
            lt = LiveTracker(tmp)
            q = lt.hub.subscribe()
            lt.prime()
            snap = lt.snapshot()["threat"]
            self.assertIsNone(threatwarn.view(snap, now))
            line = threatwarn.history(snap, now)[0]
            self.assertEqual(line["outcome"], "damaged")
            self.assertEqual(line["cost"], 46350)
            self.assertTrue(q.empty(), "priming publishes nothing")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_plugin(self):
        with mock.patch.object(live, "_threat_watch", return_value=None):
            lt = LiveTracker(".")
            now = time.time()
            lt.feed(_pirate(now - 5))
            lt.feed({"timestamp": _iso(now - 4), "event": "UnderAttack", "Target": "You"})
            lt.feed_status({"event": "Status", "timestamp": _iso(now), "Flags": 8})
            self.assertIsNone(lt.threat)
            self.assertIsNone(lt.snapshot()["threat"])


if __name__ == "__main__":
    unittest.main()
