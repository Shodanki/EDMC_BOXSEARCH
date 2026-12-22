# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (T11 session, 22.12.2026): the lines that stream in while you mine
(fleet.DRIP) raise the archive's revision, not its calm one - the replays
that read none of them stay, or /api/display took 3-13 s beside the game."""
import json
import os
import tempfile
import unittest
from unittest import mock

from fis import carriers, displaytarget, fieldodds, fleet, mining, missions, orbitnow


def line(t, event, **k):
    return dict({"timestamp": "2026-12-22T18:%02d:%02dZ" % divmod(t, 60), "event": event}, **k)


START = [line(0, "Commander", FID="F1", Name="X"), line(1, "LoadGame", FID="F1"),
         line(2, "FSDJump", StarSystem="Sol", SystemAddress=1, StarPos=[0, 0, 0]),
         line(3, "Docked", StationName="A2B-3CD", StationType="FleetCarrier", MarketID=7, SystemAddress=1),
         line(4, "Undocked", StationName="A2B-3CD")]
MINING = [line(10, "LaunchDrone", Type="Prospector"), line(11, "Cargo", Vessel="Ship", Count=5),
          line(12, "ProspectedAsteroid", Materials=[]), line(13, "MiningRefined", Type="$tritium_name;"),
          line(14, "MaterialCollected", Name="iron", Category="Raw", Count=3)]


class Calm(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "Journal.2026-12-22T180000.01.log")
        self.write(START)
        self.a = fleet.Archive(self.dir.name)
        self.a.refresh(force=True)

    def write(self, rows, path=None):
        with open(path or self.path, "a", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in rows))

    def test_mining_lines_raise_the_revision_not_the_calm_one(self):
        for read in (self.a.refresh_newest, lambda: self.a.refresh(force=True)):
            rev, calm = self.a.rev, self.a.calm
            self.write(MINING)
            read()
            self.assertEqual((self.a.rev, self.a.calm), (rev + 1, calm))
        self.assertEqual(len([e for e in self.a.events() if e["event"] == "MiningRefined"]), 2)

    def test_anything_else_among_them_does(self):
        calm = self.a.calm
        self.write(MINING + [line(20, "HullDamage", Health=0.9)])
        self.a.refresh_newest()
        self.assertGreater(self.a.calm, calm)

    def test_a_journal_read_whole_again_does(self):
        """The game rewrote it (06.11.2026): the same events are new objects, nothing kept by them may stay."""
        jump = line(5, "CarrierJump", Docked=True, StationName="X9Z-9ZZ", StationType="FleetCarrier", MarketID=9)
        self.write([line(4, "Docked", StationName="X9Z-9ZZ", StationType="FleetCarrier", MarketID=9), jump])
        self.a.refresh_newest()
        own = self.a.own_carrier_events()
        self.assertNotIn("CarrierJump", [e["event"] for e in own])
        calm = self.a.calm
        self.a._tails.clear()                       # as after a rewrite: read from its start
        self.write(MINING)
        self.a.refresh_newest()
        self.assertGreater(self.a.calm, calm)
        self.a._evcache.clear()
        self.assertEqual(self.a.own_carrier_events()[:len(own)], own)
        self.assertNotIn("CarrierJump", [e["event"] for e in self.a.own_carrier_events()])

    def test_a_new_journal_or_one_removed_does(self):
        other = os.path.join(self.dir.name, "Journal.2026-12-22T190000.01.log")
        calm = self.a.calm
        self.write(MINING, other)
        self.a.refresh_newest()
        self.assertGreater(self.a.calm, calm)
        calm = self.a.calm
        os.remove(other)
        self.a.refresh(force=True)
        self.assertGreater(self.a.calm, calm)

    def test_the_lists_carried_on_are_those_made_anew(self):
        """Own and every commander's list, with an older archive beside the journals: the same as read afresh."""
        edd = [dict(START[2], timestamp="2020-01-01T00:00:00Z", _fid="F1"),
               dict(START[2], timestamp="2020-01-02T00:00:00Z", _fid="F2")]

        def with_edd(a):
            a._edd_raw, a.edd_state = list(edd), {"state": "ready"}
            with a._lock:
                a._merge_edd()
                a._bump()
            return a
        a, both = with_edd(self.a), (None, fleet.ALL_COMMANDERS)
        for step in (MINING, MINING[2:], [line(50, "Docked", StationName="X")], MINING[:1]):
            for who in both:
                a.events(who)
            self.write(step)
            with mock.patch.object(fleet, "_owned", wraps=fleet._owned) as anew, \
                    mock.patch.object(a, "_merge_edd", wraps=a._merge_edd) as merge:
                a.refresh_newest()
                got = [a.events(who) for who in both] + [a.commander()]
                calls = (anew.call_count, merge.call_count)
            b = fleet.Archive(self.dir.name)
            b.refresh(force=True)
            with_edd(b)
            self.assertEqual(got, [b.events(who) for who in both] + [b.commander()])
            # nothing sorted or merged again for mining lines - unless they carry an older time
            self.assertEqual(calls, (0, 0) if step is MINING else (2, 1))

    def test_the_carriers_are_replayed_once_through_a_session(self):
        with mock.patch.object(carriers, "known_carriers", wraps=carriers.known_carriers) as replay:
            first = self.a.known_carriers()
            self.write(MINING)
            self.a.refresh_newest()
            self.assertEqual(self.a.known_carriers(), first)
            self.assertEqual(replay.call_count, 1)
            self.write([line(30, "Docked", StationName="X9Z-9ZZ", StationType="FleetCarrier", MarketID=9)])
            self.a.refresh_newest()
            self.assertIn("X9Z-9ZZ", self.a.known_carriers())

    def test_what_stays_calm_reads_no_mining_line(self):
        """The same answer with and without the mining lines."""
        self.write([dict(e, timestamp=e["timestamp"].replace("T18:", "T19:")) for e in MINING])
        self.a.refresh_newest()
        with_them = self.a.events()
        b = fleet.Archive(self.dir.name)
        with mock.patch.object(b, "events", return_value=[e for e in with_them if e["event"] not in fleet.DRIP]):
            for name in ("_positions", "_fleet", "_organic_values", "_carrier", "access_events", "ammo_full",
                         "known_carriers"):
                self.assertEqual(getattr(self.a, name)(), getattr(b, name)(), name)
            for build in (displaytarget.station_index, lambda evs: missions.conflict_missions(evs, 0.0),
                          orbitnow.sightings):
                self.assertEqual(build(with_them), build(b.events()))

    def test_own_carrier_events_follow_every_line(self):
        """The list itself is not calm: it holds the mining lines too."""
        self.assertEqual(len(self.a.own_carrier_events()), len(self.a.events()))
        self.write(MINING)
        self.a.refresh_newest()
        self.assertEqual(self.a.own_carrier_events(), self.a.events())
        self.assertEqual(self.a.own_carrier_events()[-1]["event"], "MaterialCollected")

    def test_access_from_its_few_events_is_that_of_all(self):
        self.write([line(30, "DockingGranted", StationName="X9Z-9ZZ", StationType="FleetCarrier"),
                    line(31, "DockingDenied", StationName="A2B-3CD", StationType="FleetCarrier",
                         Reason="RestrictedAccess"),
                    line(32, "DockingDenied", StationName="Jameson", StationType="Orbis", Reason="Distance")])
        self.a.refresh_newest()
        few = carriers.access_events(self.a)
        self.assertEqual(len(few), 2)
        self.assertEqual(carriers.docking_access(few), carriers.docking_access(self.a.events()))

    def test_the_fields_are_rated_when_the_session_is_flown(self):
        evs = START + MINING
        mining._MEMO.clear()
        calls = []
        for more in ([], MINING, [line(40, "Docked")]):
            evs = evs + more
            mining._settled("fields", evs, lambda e: calls.append(len(e)))
        self.assertEqual(calls, [len(START + MINING), len(START + MINING + MINING) + 1])

    def test_the_odds_are_not_relearnt_while_you_mine(self):
        evs = START + MINING
        db = object()
        self.assertEqual(fieldodds._sig(evs, db), fieldodds._sig(evs + MINING, db))
        self.assertNotEqual(fieldodds._sig(evs, db), fieldodds._sig(evs + [line(40, "Docked")], db))
        self.assertEqual(fieldodds._sig(MINING, db)[0], len(MINING))


if __name__ == "__main__":
    unittest.main()
