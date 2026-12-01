# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""BZ3 (5.2.0): the planets and systems with the most biological signals,
with the value at the commander's own sale price and the first footfall x5."""

import unittest

from fis import biotop

BIO = "$SAA_SignalType_Biological;"


def _sig(a, b, n, name, ev="SAASignalsFound"):
    return {"event": ev, "SystemAddress": a, "BodyID": b, "BodyName": name,
            "Signals": [{"Type": "$SAA_SignalType_Geological;", "Count": 2}, {"Type": BIO, "Count": n}]}


EVS = [
    {"event": "FSDJump", "StarSystem": "Alpha", "SystemAddress": 1},
    _sig(1, 3, 2, "Alpha 3", "FSSBodySignals"),
    _sig(1, 3, 4, "Alpha 3"),                                    # the DSS count wins
    _sig(1, 5, 1, "Alpha 5"),
    {"event": "Scan", "SystemAddress": 1, "BodyID": 3, "WasFootfalled": False},
    {"event": "Touchdown", "SystemAddress": 1, "BodyID": 3, "PlayerControlled": True},
    {"event": "ScanOrganic", "ScanType": "Log", "SystemAddress": 1, "Body": 3, "Species_Localised": "Stratum Tectonicas"},
    {"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 1, "Body": 3, "Species_Localised": "Stratum Tectonicas"},
    {"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 1, "Body": 3, "Species_Localised": "Bacterium Nebulus"},
    {"event": "FSDJump", "StarSystem": "Beta", "SystemAddress": 2},
    _sig(2, 7, 3, "Beta 7"),
    {"event": "Scan", "SystemAddress": 2, "BodyID": 7, "WasFootfalled": True},
    {"event": "Touchdown", "SystemAddress": 2, "BodyID": 7, "PlayerControlled": True},
    {"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 2, "Body": 7, "Species_Localised": "Stratum Tectonicas"},
    _sig(2, 8, 3, "Beta 8"),
]
VALUES = {"Stratum Tectonicas": {"value": 19_010_800, "bonus": 0}}


class BioTopTest(unittest.TestCase):
    def test_per_planet(self):
        out = biotop.build(EVS, VALUES)
        self.assertEqual(out["planets_total"], 4)
        p = out["planets"]
        self.assertEqual([x["body"] for x in p], ["Alpha 3", "Beta 7", "Beta 8", "Alpha 5"])
        a3 = p[0]
        self.assertEqual((a3["signals"], a3["analysed"], a3["first_footfall"]), (4, 2, True))
        self.assertEqual(a3["value"], 5 * 19_010_800)                # first footfall: x5
        self.assertEqual(a3["unknown"], 1)                           # Bacterium Nebulus never sold
        b7 = p[1]
        self.assertEqual((b7["value"], b7["first_footfall"]), (19_010_800, False))    # someone was there
        self.assertIsNone(p[2]["value"])

    def test_per_system(self):
        out = biotop.build(EVS, VALUES)
        s = out["systems"]
        self.assertEqual([x["system"] for x in s], ["Beta", "Alpha"])     # 6 signals beat 5
        self.assertEqual((s[0]["signals"], s[0]["planets"], s[0]["value"]), (6, 2, 19_010_800))
        self.assertEqual((s[1]["signals"], s[1]["first_footfall"]), (5, 1))
        self.assertEqual(biotop.build([], {}), {"planets": [], "systems": [], "planets_total": 0, "systems_total": 0})

    def test_top_limit(self):
        evs = [_sig(9, i, i + 1, "Many %d" % i) for i in range(15)]
        out = biotop.build(evs, {}, top=10)
        self.assertEqual(len(out["planets"]), 10)
        self.assertEqual(out["planets"][0]["signals"], 15)

    def test_analysed_without_a_signal_scan(self):
        evs = [{"event": "FSDJump", "StarSystem": "Gamma", "SystemAddress": 4},
               {"event": "Scan", "SystemAddress": 4, "BodyID": 2, "BodyName": "Gamma 1 a"},
               {"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 4, "Body": 2, "Species_Localised": "Osseus Spiralis"}]
        p = biotop.build(evs, {})["planets"][0]
        self.assertEqual((p["body"], p["signals"], p["at_least"]), ("Gamma 1 a", 1, True))


if __name__ == "__main__":
    unittest.main()
