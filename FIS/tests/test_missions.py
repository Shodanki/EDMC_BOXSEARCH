# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0: conflict missions name the sides before the first kill bond, and say when they are done
(war zone 19.12.2026, the commander's two "Kill Nova Paresa ships" missions for Amsitia Holdings)."""
import os
import unittest

from fis import displaytarget, fleet, missions
from fis.live import parse_ts

NOW = parse_ts("2026-12-19T10:00:00Z")


def _accept(mid, kills, expiry="2026-12-19T15:11:16Z"):
    return {"timestamp": "2026-12-18T18:27:01Z", "event": "MissionAccepted", "Faction": "Amsitia Holdings",
            "Name": "Mission_Massacre_Conflict_CivilWar", "LocalisedName": "Kill Nova Paresa ships",
            "TargetFaction": "Nova Paresa", "KillCount": kills, "DestinationSystem": "Muang",
            "DestinationStation": "Al-Khujandi Enterprise", "Expiry": expiry, "MissionID": mid}


REDIRECT = {"timestamp": "2026-12-19T08:15:24Z", "event": "MissionRedirected", "MissionID": 1074106437,
            "Name": "Mission_Massacre_Conflict_CivilWar", "LocalisedName": "Kill Nova Paresa ships",
            "NewDestinationStation": "Al-Khujandi Enterprise", "NewDestinationSystem": "Muang",
            "OldDestinationStation": "", "OldDestinationSystem": "ICZ HW-W b1-4"}
LOGIN = {"timestamp": "2026-12-19T07:18:19Z", "event": "Missions", "Failed": [], "Complete": [],
         "Active": [{"MissionID": 1074106437, "Name": "Mission_Massacre_Conflict_CivilWar_name"},
                    {"MissionID": 1074106454, "Name": "Mission_Massacre_Conflict_CivilWar_name"}]}


class TestConflictMissions(unittest.TestCase):
    def test_accepted_redirected_done(self):
        ms = missions.conflict_missions([_accept(1074106437, 20), _accept(1074106454, 45), LOGIN, REDIRECT], NOW)
        self.assertEqual([(m["id"], m["done"]) for m in ms], [(1074106437, True), (1074106454, False)])
        self.assertEqual((ms[0]["for"], ms[0]["against"], ms[0]["station"], ms[0]["system"]),
                         ("Amsitia Holdings", "Nova Paresa", "Al-Khujandi Enterprise", "Muang"))

    def test_ended_dropped_expired(self):
        gone = {"event": "MissionCompleted", "MissionID": 1074106437}
        self.assertEqual([m["id"] for m in missions.conflict_missions([_accept(1074106437, 20), gone], NOW)], [])
        login = dict(LOGIN, Active=[{"MissionID": 2}])
        self.assertEqual(missions.conflict_missions([_accept(1074106437, 20), login], NOW), [],
                         "the login no longer lists it")
        old = _accept(7, 5, expiry="2026-12-19T09:00:00Z")
        self.assertEqual(missions.conflict_missions([old], NOW), [], "expired")

    def test_a_done_mission_survives_the_relog(self):
        """Audit 20.12.2026, P-1: the login lists a done mission not yet handed in under "Complete";
        it vanished with its "hand in at" line. It stays, done."""
        relog = dict(LOGIN, Active=[{"MissionID": 1074106454}], Complete=[{"MissionID": 1074106437}])
        ms = missions.conflict_missions([_accept(1074106437, 20), _accept(1074106454, 45), REDIRECT, relog], NOW)
        self.assertEqual([(m["id"], m["done"]) for m in ms], [(1074106437, True), (1074106454, False)])
        self.assertEqual(ms[0]["station"], "Al-Khujandi Enterprise")
        no_redirect = missions.conflict_missions([_accept(1074106437, 20), relog], NOW)
        self.assertEqual([(m["id"], m["done"]) for m in no_redirect], [(1074106437, True)],
                         "listed as complete: done even without a redirect in the archive")

    def test_the_display_walks_the_archive_once_per_revision(self):
        """Audit 20.12.2026, P-4: every /api/display build walked every journal event for the missions."""
        from unittest import mock
        from tests.test_flow import FakeTargetApp
        evs = [_accept(1074106437, 20), _accept(7, 5, expiry="2026-12-19T09:30:00Z")]
        app = FakeTargetApp(evs)
        with mock.patch.object(missions, "conflict_missions", wraps=missions.conflict_missions) as walk:
            first = displaytarget._missions(app, evs, None, parse_ts("2026-12-19T09:00:00Z"))
            later = displaytarget._missions(app, evs, None, NOW)
            self.assertEqual(walk.call_count, 1, "same revision: walked once")
            app.archive.rev = 1
            displaytarget._missions(app, evs, None, NOW)
            self.assertEqual(walk.call_count, 2, "new revision: walked again")
        self.assertEqual([m["id"] for m in first], [1074106437, 7])
        self.assertEqual([m["id"] for m in later], [1074106437], "the expiry still counts each time")

    def test_only_conflict_missions_with_both_sides(self):
        courier = {"event": "MissionAccepted", "MissionID": 9, "Name": "Mission_Courier", "Faction": "X"}
        pirates = dict(_accept(8, 10), Name="Mission_Massacre")
        self.assertEqual(missions.conflict_missions([courier, pirates], NOW), [])

    def test_side_by_missions(self):
        ms = missions.conflict_missions([_accept(1, 20)], NOW)
        self.assertEqual(missions.side_by_missions("nova paresa", ms), "enemy")
        self.assertEqual(missions.side_by_missions("Amsitia Holdings", ms), "ally")
        self.assertIsNone(missions.side_by_missions("Alliance Outriders", ms))
        self.assertIsNone(missions.side_by_missions("", ms))

    def test_the_archive_keeps_the_mission_events(self):
        for ev in ("MissionAccepted", "MissionRedirected", "MissionCompleted", "MissionAbandoned",
                   "MissionFailed", "Missions"):
            self.assertIn(ev, fleet.EVENTS)


class TestTargetSides(unittest.TestCase):
    def test_side_before_the_first_bond(self):
        ms = missions.conflict_missions([_accept(1, 20)], NOW)
        live = {"system": {"name": "ICZ HW-W b1-4"}}
        self.assertEqual(displaytarget.side_of({"faction": "Nova Paresa"}, live, ms), "enemy")
        self.assertEqual(displaytarget.side_of({"faction": "Amsitia Holdings"}, live, ms), "ally")
        self.assertIsNone(displaytarget.side_of({"faction": "Nova Paresa"}, live))

    def test_the_bond_here_still_wins(self):
        ms = missions.conflict_missions([_accept(1, 20)], NOW)
        live = {"system": {"name": "Here"}, "side": {"system": "Here", "ally": "Nova Paresa", "enemy": "Amsitia Holdings"}}
        self.assertEqual(displaytarget.side_of({"faction": "Nova Paresa"}, live, ms), "ally")

    def test_plain_lines(self):
        ms = missions.conflict_missions([_accept(1074106437, 20), _accept(1074106454, 45), REDIRECT], NOW)
        lines = displaytarget.lines({"order": [], "missions": ms})
        self.assertEqual(lines[0], ("warn", "MISSION DONE · Kill Nova Paresa ships · "
                                            "hand in at Al-Khujandi Enterprise, Muang"))
        self.assertEqual(lines[1], ("open", "MISSION · Kill Nova Paresa ships · for Amsitia Holdings · against Nova Paresa"))

    def test_view_draws_them(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "views", "display.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("export function tgtMissions(ms)", js)
        self.assertIn("tgtMissions(page && page.missions)", js)


if __name__ == "__main__":
    unittest.main()
