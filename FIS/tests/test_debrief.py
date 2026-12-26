# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""E6/E7 (5.3.0): the debrief of the cockpit displays - one log line per
system, the session's tally, and the profile hint (fis/debrief.py)."""

import os
import unittest

from fis import debrief
from fis.live import parse_ts

from tests.test_api import make_cfg


def setUpModule():
    make_cfg(os.devnull, ".")


def _plugin():
    from fis.model import plugin
    return plugin()


def ts(m):
    """Minutes after 08:00 as a journal timestamp."""
    return "2027-01-15T%02d:%02d:00Z" % (8 + m // 60, m % 60)


def system(m, name, addr, planets, mapped=(), fss=True, bio=0, ly=20.0):
    """A system worked from minute m: jump in, scans, maps, then StartJump at m+5."""
    evs = [{"event": "FSDJump", "timestamp": ts(m), "StarSystem": name, "SystemAddress": addr, "JumpDist": ly},
           {"event": "Scan", "timestamp": ts(m), "SystemAddress": addr, "BodyID": 0, "StarType": "K",
            "StellarMass": 0.8, "WasDiscovered": True, "WasMapped": False}]
    for bid, cls, first in planets:
        evs.append({"event": "Scan", "timestamp": ts(m + 1), "SystemAddress": addr, "BodyID": bid,
                    "PlanetClass": cls, "TerraformState": "", "MassEM": 0.5, "WasDiscovered": not first,
                    "WasMapped": False})
    if fss:
        evs.append({"event": "FSSAllBodiesFound", "timestamp": ts(m + 1), "SystemAddress": addr})
    for bid in mapped:
        evs.append({"event": "SAAScanComplete", "timestamp": ts(m + 2), "SystemAddress": addr, "BodyID": bid})
    for _ in range(bio):
        evs.append({"event": "ScanOrganic", "timestamp": ts(m + 3), "ScanType": "Analyse",
                    "Species_Localised": "Bacterium Aurasus"})
    evs.append({"event": "StartJump", "timestamp": ts(m + 5), "JumpType": "Hyperspace"})
    return evs


class TestDebrief(unittest.TestCase):
    def build(self, evs, off=(), now=None, prices=None):
        p = _plugin()
        st = p.systasks
        return debrief.build(evs, st, st.profile_of({"profile": "full"}), parse_ts, p.bodyvalue,
                             p.sysroute.VALUABLE, prices or {}, {"HullDamage": "danger", "HeatWarning": "warn"},
                             off, now)

    def test_signals_before_the_scan(self):
        """22.12.2026: the FSS names the bio signals before the body's Scan - they were lost (246 planets)."""
        evs = [{"event": "LoadGame", "timestamp": ts(0)}] + system(0, "Bio", 7, [(1, "Icy body", True)])
        evs.insert(2, {"event": "FSSBodySignals", "timestamp": ts(0), "SystemAddress": 7, "BodyID": 1,
                       "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 2}]})
        s = self.build(evs)["systems"][0]
        self.assertEqual((s["dss"], s["skipped"]), ([0, 1], 1), "a bio planet left unmapped")
        evs[2]["SystemAddress"] = 8
        self.assertEqual(self.build(evs)["systems"][0]["dss"], [0, 0], "signals of another system")

    def test_known_system_no_first(self):
        """19.12.2026 (Muang): a body others mapped but nobody "discovered" says the game knew the
        system before the discovery tags - no first discovery there, also not on the star scanned before."""
        evs = [{"event": "LoadGame", "timestamp": ts(0)}]
        evs += system(0, "Muang", 7, [(1, "Rocky body", True), (2, "High metal content body", True)])
        evs[2]["WasDiscovered"] = False                                       # the star: "undiscovered" too
        known = system(0, "Muang", 7, [(1, "Rocky body", True), (2, "High metal content body", True)])
        evs[3]["WasMapped"] = True                                            # body 1: mapped by others
        muang = self.build(evs)["systems"][0]
        self.assertEqual(muang["first"], 0, "no first discovery in a known system")
        plain = self.build([{"event": "LoadGame", "timestamp": ts(0)}] + known)["systems"][0]
        self.assertEqual(plain["first"], 2, "an untagged system keeps its first discoveries")
        self.assertGreater(plain["value"], muang["value"], "the first discovery bonus only where it is paid")

    def test_the_archive_keeps_what_the_debrief_reads(self):
        """22.12.2026: FSSAllBodiesFound was not kept - every system read "FSS –" on real journals."""
        from fis import fleet
        self.assertEqual(set(debrief._HANDLERS) - set(fleet.EVENTS), set())

    def test_fss_done_on_an_earlier_visit(self):
        evs = [{"event": "LoadGame", "timestamp": ts(0)}] + system(0, "Again", 9, [], fss=False)
        self.assertFalse(self.build(evs)["systems"][0]["fss"])
        honk = {"event": "FSSDiscoveryScan", "timestamp": ts(1), "SystemAddress": 9, "Progress": 0.4}
        self.assertFalse(self.build(evs[:3] + [honk] + evs[3:])["systems"][0]["fss"], "a honk alone is no FSS")
        self.assertTrue(self.build(evs[:3] + [dict(honk, Progress=1.0)] + evs[3:])["systems"][0]["fss"])

    def test_system_line(self):
        evs = [{"event": "LoadGame", "timestamp": ts(0)}]
        evs += system(0, "Alpha", 1, [(1, "Water world", True), (2, "Icy body", False), (3, "Metal rich body", False)],
                      mapped=(1,), bio=2)
        evs += system(10, "Beta", 2, [], fss=False)[:-1]                # still here
        d = self.build(evs, prices={"Bacterium Aurasus": {"value": 1000000}})
        beta, alpha = d["systems"]
        self.assertEqual((beta["name"], beta["open"]), ("Beta", True), "newest first; no StartJump yet: open")
        self.assertEqual(alpha["name"], "Alpha")
        self.assertTrue(alpha["fss"])
        self.assertEqual(alpha["dss"], [1, 2], "water world and metal rich count, the icy body does not")
        self.assertEqual(alpha["skipped"], 1)
        self.assertEqual((alpha["bio"], alpha["first"], alpha["minutes"]), (2, 1, 5.0))
        self.assertGreater(alpha["value"], 2000000, "two analysed species at the own price, plus the bodies")
        self.assertFalse(beta["fss"])

    def test_session_and_pause(self):
        evs = system(0, "Old", 9, [])                                   # a session before
        evs += [{"event": "LoadGame", "timestamp": ts(100)}]
        evs += system(100, "A", 1, [], ly=10.0) + system(106, "B", 2, [], ly=12.5)
        evs += [{"event": "HullDamage", "timestamp": ts(111)}, {"event": "HullDamage", "timestamp": ts(111)},
                {"event": "HeatWarning", "timestamp": ts(111)}]
        s = self.build(evs, now=parse_ts(ts(111)))["session"]
        self.assertEqual((s["systems"], s["ly"]), (2, 22.5), "only since the LoadGame")
        self.assertEqual(s["dangers"], 1, "a repeat folds into one; a warning is no emergency")
        self.assertFalse(s["closed"])
        self.assertEqual(s["minutes"], 11)
        late = evs + [{"event": "HullDamage", "timestamp": "2027-03-01T08:00:00Z"}]
        self.assertEqual(self.build(late)["session"]["minutes"], 11, "a gap of weeks is a pause, not time played")
        # a jump after a pause longer than PAUSE_S starts a new session
        evs += system(111 + 31, "C", 3, [], ly=5.0)
        s = self.build(evs)["session"]
        self.assertEqual((s["systems"], s["ly"], s["dangers"]), (1, 5.0, 0))
        s = self.build(evs, now=parse_ts(ts(111 + 31 + 60)))["session"]
        self.assertTrue(s["closed"], "no event for longer than the pause: the session is over")

    def test_hint(self):
        evs = []
        for i in range(20):
            evs += system(i * 6, "S%d" % i, 100 + i, [(1, "High metal content body", False)],
                          mapped=(1,) if i < 3 else ())
        h = self.build(evs)["hints"]
        self.assertEqual(h, [{"cls": "High metal content body", "cases": 20, "skipped": 17, "mapped": 3}])
        self.assertEqual(self.build(evs, off=["High metal content body"])["hints"], [], "don't ask again")
        self.assertEqual(self.build(evs[:-12])["hints"], [], "19 cases: too few")
        evs2 = []
        for i in range(20):
            evs2 += system(i * 6, "S%d" % i, 100 + i, [(1, "Water world", False)], mapped=(1,) if i < 5 else ())
        self.assertEqual(self.build(evs2)["hints"], [], "75 % skipped: under the share")

    def test_empty_and_junk(self):
        d = self.build([])
        self.assertEqual((d["systems"], d["session"], d["hints"]), ([], None, []))
        d = self.build([None, {"event": "Scan"}, {"event": "FSDJump", "timestamp": "junk", "JumpDist": "x"}, 7])
        self.assertEqual(len(d["systems"]), 1)
        self.assertEqual(d["systems"][0]["ly"], 0.0)


if __name__ == "__main__":
    unittest.main()
