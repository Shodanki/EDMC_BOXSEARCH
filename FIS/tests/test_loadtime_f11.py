# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F11 (5.4): MINING LIVE reads only the newest journal.

Before F11 ``mining.build_live`` called ``archive.refresh(force=True)`` on
every poll (every 1.2 s while mining): a stat of every journal, the refresh
lock, MIN_RESCAN_S ignored - and during the start-up scan a wait for it.
Now it calls ``Archive.refresh_newest()``: the A5 tail read of the journal
written last only. The old call is kept here (``old_refresh_now``) as the
reference: on the same journals both give the same answer and the same
revision steps. A new journal file falls back to the full forced refresh."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from fis import fleet, mining
from fis.fleet import Archive
from fis.live import parse_ts

from tests.test_loadtime_f5 import line, write
from tests.test_loadtime_f9 import _Held

OLD = "Journal.2026-12-01T100000.01.log"
NOW = "Journal.2026-12-03T100000.01.log"
NEXT = "Journal.2026-12-03T180000.01.log"
MULTI = "int_multidronecontrol_miningv2_size5_class5"
ROCK = {"Materials": [{"Name": "Platinum", "Proportion": 31.5}, {"Name": "Water", "Proportion": 8.0}],
        "Content": "$AsteroidMaterialContent_High;", "Remaining": 100.0}


def ts(t):
    """An event time t seconds after 12:00 on day 3."""
    return "2026-12-03T12:%02d:%02dZ" % divmod(t, 60)


def old_refresh_now(archive):
    """``mining._refresh_now`` before F11, verbatim."""
    try:
        archive.refresh(force=True)
    except TypeError:
        archive.refresh()


def session_start():
    return [
        line("2026-12-03T10:00:00Z", "Fileheader", gameversion="4.2"),
        line("2026-12-03T10:00:01Z", "LoadGame", FID="F7", Commander="Miner", Credits=1000, Ship="type9"),
        line(ts(0), "Loadout", Ship="type9", ShipName="DIGGER", CargoCapacity=256,
             Modules=[{"Slot": "Slot01", "Item": MULTI}]),
        line(ts(5), "LaunchDrone", Type="Prospector"),
        line(ts(6), "ProspectedAsteroid", **ROCK),
        line(ts(10), "LaunchDrone", Type="Collection"),
        line(ts(60), "MiningRefined", Type="$platinum_name;", Type_Localised="Platinum"),
    ]


BATCHES = [
    [line(ts(130), "MiningRefined", Type="$platinum_name;", Type_Localised="Platinum")],
    [line(ts(200), "LaunchDrone", Type="Prospector"),
     line(ts(201), "ProspectedAsteroid", **dict(ROCK, Remaining=50.0)),
     line(ts(210), "Cargo", Vessel="Ship", Count=12),
     line(ts(240), "LaunchDrone", Type="Collection")],
    [line(ts(300), "MiningRefined", Type="$platinum_name;", Type_Localised="Platinum"),
     line(ts(301), "MiningRefined", Type="$water_name;", Type_Localised="Water")],
]


class _Folder(unittest.TestCase):
    def folder(self):
        d = tempfile.mkdtemp(prefix="fis-f11-")
        self.addCleanup(shutil.rmtree, d, True)
        write(d, OLD, [line("2026-12-01T10:00:00Z", "Fileheader", gameversion="4.2"),
                       line("2026-12-01T10:00:01Z", "LoadGame", FID="F7", Commander="Miner", Credits=5)])
        day = time.time() - 86400
        os.utime(os.path.join(d, OLD), (day, day))            # written yesterday
        write(d, NOW, session_start())
        with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "Ship", "Inventory": [{"Name": "drones", "Count": 20},
                                                       {"Name": "platinum", "Count": 3}]}, fh)
        return d

    def archive(self, d):
        """An archive after its start-up scan, with no unforced full rescan due."""
        ar = Archive(d)
        ar.refresh(force=True)
        ar.MIN_RESCAN_S = 1e9
        return ar

    def no_forced(self, ar):
        """Patch ``ar.refresh``: a forced call fails the test, an unforced one runs."""
        real = ar.refresh

        def guarded(force=False):
            if force:
                raise AssertionError("refresh(force=True) called")
            return real()
        ar.refresh = guarded


class EqualTest(_Folder):
    def test_appended_lines_as_the_forced_refresh(self):
        """Batch by batch: build_live over refresh_newest equals build_live
        over the old forced refresh, which is never called."""
        d = self.folder()
        ar = self.archive(d)
        ref = self.archive(d)
        self.no_forced(ar)
        now = parse_ts(ts(320))
        for i, batch in enumerate(BATCHES):
            with self.subTest(batch=i):
                write(d, NOW, batch, mode="a")
                got = mining.build_live(ar, {"loadout": None}, d, now)
                with mock.patch.object(mining, "_refresh_now", old_refresh_now):
                    want = mining.build_live(ref, {"loadout": None}, d, now)
                self.assertEqual(got, want)
                self.assertEqual(ar.events(fleet.ALL_COMMANDERS), ref.events(fleet.ALL_COMMANDERS))
                self.assertEqual(ar.rev, ref.rev, "the same revision steps")
        refined = [e for e in ar.events() if e["event"] == "MiningRefined"]
        self.assertEqual(len(refined), 4, "every appended MiningRefined is seen")
        self.assertEqual(got["session"]["total"], 4)

    def test_only_the_newest_journal_is_read(self):
        d = self.folder()
        ar = self.archive(d)
        self.no_forced(ar)
        seen = []
        real = Archive._fresh

        def counting(this, p, *a):
            seen.append(os.path.basename(p))
            return real(this, p, *a)
        write(d, NOW, BATCHES[0], mode="a")
        with mock.patch.object(Archive, "_fresh", counting):
            ar.refresh_newest()
        self.assertEqual(seen, [NOW])

    def test_same_answer_as_a_fresh_archive(self):
        d = self.folder()
        ar = self.archive(d)
        for batch in BATCHES:
            write(d, NOW, batch, mode="a")
            ar.refresh_newest()
        fresh = Archive(d)
        fresh.refresh(force=True)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), fresh.events(fleet.ALL_COMMANDERS))
        self.assertEqual(ar._tails, fresh._tails)
        self.assertEqual(ar._heads, fresh._heads)


class RevisionTest(_Folder):
    def test_once_per_batch_never_without_a_change(self):
        d = self.folder()
        ar = self.archive(d)
        rev = ar.rev
        for _ in range(3):
            ar.refresh_newest()
        self.assertEqual(ar.rev, rev, "nothing new: the revision stays")
        for batch in BATCHES:
            write(d, NOW, batch, mode="a")
            ar.refresh_newest()
            ar.refresh_newest()
            self.assertEqual(ar.rev, rev + 1, "one batch, one step")
            rev = ar.rev

    def test_half_written_line_as_refresh(self):
        """A line still being written: the revision steps as the full
        refresh's would, the event comes with its newline."""
        d = self.folder()
        ar, ref = self.archive(d), self.archive(d)
        whole = line(ts(400), "MiningRefined", Type="$platinum_name;", Type_Localised="Platinum")
        with open(os.path.join(d, NOW), "ab") as fh:
            fh.write(whole[:30].encode("utf-8"))
        ar.refresh_newest()
        ref.refresh(force=True)
        self.assertEqual((ar.rev, ar.events(fleet.ALL_COMMANDERS)), (ref.rev, ref.events(fleet.ALL_COMMANDERS)))
        with open(os.path.join(d, NOW), "ab") as fh:
            fh.write((whole[30:] + "\r\n").encode("utf-8"))
        ar.refresh_newest()
        ref.refresh(force=True)
        self.assertEqual((ar.rev, ar.events(fleet.ALL_COMMANDERS)), (ref.rev, ref.events(fleet.ALL_COMMANDERS)))
        self.assertEqual(sum(e["event"] == "MiningRefined" for e in ar.events()), 2)

    def test_commander_memo_follows(self):
        """F5's memo keys on the revision: a new login in the newest file is seen."""
        d = self.folder()
        ar = self.archive(d)
        self.assertEqual(ar.commander(), ("F7", "Miner"))
        write(d, NOW, [line(ts(500), "LoadGame", FID="F8", Commander="Other", Credits=1)], mode="a")
        ar.refresh_newest()
        self.assertEqual(ar.commander(), ("F8", "Other"))


class NewJournalTest(_Folder):
    def test_new_file_is_picked_up(self):
        """A new session's journal: one full forced refresh reads it (and the
        last lines of the one before); then its own lines by the tail read."""
        d = self.folder()
        ar = self.archive(d)
        write(d, NOW, BATCHES[0], mode="a")                   # the old session's last lines
        write(d, NEXT, [line("2026-12-03T18:00:00Z", "Fileheader", gameversion="4.2"),
                        line("2026-12-03T18:00:01Z", "LoadGame", FID="F7", Commander="Miner", Credits=9)])
        forced = []
        real = ar.refresh

        def counting(force=False):
            forced.append(force)
            return real(force=force)
        ar.refresh = counting
        ar.refresh_newest()
        self.assertEqual(forced, [True])
        fresh = Archive(d)
        fresh.refresh(force=True)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), fresh.events(fleet.ALL_COMMANDERS))
        self.assertEqual(sum(e["event"] == "MiningRefined" for e in ar.events()), 2)
        forced.clear()
        ar.MIN_RESCAN_S = 1e9
        write(d, NEXT, [line("2026-12-03T18:05:00Z", "MiningRefined", Type="$water_name;",
                             Type_Localised="Water")], mode="a")
        ar.refresh_newest()
        self.assertNotIn(True, forced, "the next lines need no full refresh")
        self.assertEqual(sum(e["event"] == "MiningRefined" for e in ar.events()), 3)

    def test_removed_file_as_refresh(self):
        d = self.folder()
        ar = self.archive(d)
        os.remove(os.path.join(d, OLD))
        rev = ar.rev
        ar.refresh_newest()
        self.assertEqual(ar.rev, rev + 1)
        self.assertNotIn(os.path.join(d, OLD), ar._files)


class StartUpTest(_Folder):
    def test_no_wait_for_the_start_up_scan(self):
        d = self.folder()
        ar = Archive(d)
        held = _Held(ar)
        try:
            t0 = time.time()
            ar.refresh_newest()
            out = mining.build_live(ar, {"loadout": None}, d, parse_ts(ts(320)), loading=True)
            self.assertLess(time.time() - t0, 5)
            self.assertEqual(ar.rev, 0, "nothing read beside the scan")
            self.assertEqual(out["archive"], "loading")
        finally:
            held.done()
        self.assertTrue(ar.loaded.is_set())
        fresh = Archive(d)
        fresh.refresh(force=True)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), fresh.events(fleet.ALL_COMMANDERS),
                         "no event read twice")

    def test_no_scan_begun_reads_everything(self):
        """Without a warm-up the first call reads every journal, as before."""
        d = self.folder()
        ar = Archive(d)
        ar.refresh_newest()
        self.assertTrue(ar._refreshed)
        self.assertEqual(sorted(ar._files), sorted(os.path.join(d, n) for n in (OLD, NOW)))


class ThreadTest(_Folder):
    def test_with_concurrent_full_refreshes(self):
        """refresh_newest and forced refreshes in two threads while lines are
        appended: no error, and the end state is that of a fresh archive."""
        d = self.folder()
        ar = self.archive(d)
        stop = threading.Event()
        errors = []

        def loop(f):
            try:
                while not stop.is_set():
                    f()
            except Exception as exc:         # noqa: BLE001 - reported below
                errors.append(exc)
        threads = [threading.Thread(target=loop, args=(ar.refresh_newest,), daemon=True),
                   threading.Thread(target=loop, args=(lambda: ar.refresh(force=True),), daemon=True)]
        for th in threads:
            th.start()
        try:
            for i in range(40):
                write(d, NOW, [line(ts(600 + i), "MiningRefined", Type="$platinum_name;",
                                    Type_Localised="Platinum")], mode="a")
                time.sleep(0.005)
        finally:
            stop.set()
            for th in threads:
                th.join(10)
        self.assertEqual(errors, [])
        ar.refresh_newest()
        fresh = Archive(d)
        fresh.refresh(force=True)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), fresh.events(fleet.ALL_COMMANDERS))
        self.assertEqual(sum(e["event"] == "MiningRefined" for e in ar.events()), 41)


class StandInTest(unittest.TestCase):
    def test_archive_without_refresh_newest(self):
        """A stand-in archive without refresh_newest is refreshed as before."""
        calls = []

        class A:
            def refresh(self, force=False):
                calls.append(force)

            def events(self):
                return []
        mining.build_live(A(), {"loadout": None}, None, 0.0)
        self.assertEqual(calls, [True])


if __name__ == "__main__":
    unittest.main()
