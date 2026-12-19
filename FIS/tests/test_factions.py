# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""BRIEFING factions (R1, 5.6.0): your standing with each faction and what it gave you."""

import unittest

from fis import factions as fa

JUMP = {"timestamp": "2026-12-19T08:00:00Z", "event": "FSDJump", "StarSystem": "Muang", "SystemAddress": 42,
        "SystemFaction": {"Name": "Amsitia Holdings"},
        "Factions": [{"Name": "Nova Paresa", "Influence": 0.30, "MyReputation": -50.0, "FactionState": "War"},
                     {"Name": "Amsitia Holdings", "Influence": 0.45, "MyReputation": 62.5, "FactionState": "War"},
                     {"Name": "Pilots' Federation Local Branch", "Influence": 0.0, "MyReputation": 0.0},
                     {"Name": "Quiet Folk", "Influence": 0.25, "MyReputation": 0.0}]}
MISSION = {"timestamp": "2026-12-19T08:23:43Z", "event": "MissionCompleted", "Faction": "Amsitia Holdings",
           "Reward": 190339, "MaterialsReward": [{"Name": "ConductivePolymers", "Name_Localised": "Conductive Polymers",
                                                  "Count": 6}],
           "FactionEffects": [{"Faction": "Amsitia Holdings", "Reputation": "++"},
                              {"Faction": "Nova Paresa", "Reputation": "-"}]}
VOUCHER = {"timestamp": "2026-12-19T09:00:00Z", "event": "RedeemVoucher", "Type": "CombatBond",
           "Faction": "Amsitia Holdings", "Amount": 50000}


class FactionsTest(unittest.TestCase):
    """R1 (5.6.0): standing per faction in the BRIEFING, and what each gave you."""

    def test_bands(self):
        self.assertEqual(fa.band(95), ("Allied", "friendly"))
        self.assertEqual(fa.band(62.5), ("Friendly", "friendly"))
        self.assertEqual(fa.band(10), ("Cordial", "neutral"))
        self.assertEqual(fa.band(0.0), ("Neutral", "neutral"))
        self.assertEqual(fa.band(-50), ("Unfriendly", "unfriendly"))
        self.assertEqual(fa.band(-100), ("Hostile", "unfriendly"))
        self.assertIsNone(fa.band(None))
        self.assertIsNone(fa.band(True))

    def test_briefing(self):
        idx = fa.index([JUMP, MISSION, VOUCHER])
        b = fa.briefing(idx, 42, None)
        self.assertEqual(b["ts"], "2026-12-19T08:00:00Z")
        self.assertEqual([(r["name"], r["group"], r["controlling"]) for r in b["rows"]],
                         [("Amsitia Holdings", "friendly", True), ("Nova Paresa", "unfriendly", False),
                          ("Quiet Folk", "neutral", False)])
        g = b["rows"][0]["gain"]
        self.assertEqual((g["missions"], g["credits"], g["vouchers"], g["rep_up"]), (1, 190339, 50000, 2))
        self.assertEqual(g["materials"], [{"name": "Conductive Polymers", "count": 6}])
        self.assertIsNone(b["rows"][1]["gain"])
        self.assertEqual(fa.briefing(idx, None, "MUANG")["rows"][0]["name"], "Amsitia Holdings")
        self.assertIsNone(fa.briefing(idx, 7, "Elsewhere"))
        self.assertIsNone(fa.briefing(None, 42, None))

    def test_bounty_voucher_split(self):
        v = {"timestamp": "t", "event": "RedeemVoucher", "Type": "bounty", "Amount": 300,
             "Factions": [{"Faction": "A", "Amount": 100}, {"Faction": "B", "Amount": 200}, {"Faction": "", "Amount": 5}]}
        book = fa.index([v])["book"]
        self.assertEqual((book["A"]["vouchers"], book["B"]["vouchers"]), (100, 200))
        self.assertNotIn("", book)


if __name__ == "__main__":
    unittest.main()
