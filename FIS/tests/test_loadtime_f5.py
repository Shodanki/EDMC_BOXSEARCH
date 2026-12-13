# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F5 (5.4): ``Archive.commander()`` scans the events once per
archive revision instead of on every call (22-27 times per /api/display).
The answer must stay the one of the old full scan, kept here as the
reference, on invented journals with two commanders."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

from fis.data import Database
from fis.fleet import Archive
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

FILE_A = "Journal.2026-12-01T100000.01.log"
FILE_B = "Journal.2026-12-02T100000.01.log"
FILE_C = "Journal.2026-12-03T100000.01.log"


def old_scan(lists):
    """The scan of ``commander()`` before F5, verbatim: the last login with a FID."""
    last = None
    for lst in lists:
        for e in lst:
            if e["event"] == "Commander" and e.get("_fid"):
                last = e
    return (last["_fid"], last.get("Name")) if last else (None, None)


def old_commander(ar):
    """``Archive.commander()`` before F5: refresh, then a full scan under the lock."""
    ar.refresh()
    with ar._lock:
        return old_scan(ar._lists())


def line(ts, event, **kw):
    return json.dumps(dict({"timestamp": ts, "event": event}, **kw))


def write(dirname, name, lines, mode="w"):
    with open(os.path.join(dirname, name), mode, encoding="utf-8") as fh:
        for ln in lines:
            fh.write(ln + "\r\n")


def two_commanders(dirname):
    """Alpha (F1) flies on day 1, Beta (F2) on day 2; day 2 starts with a
    login line that has no FID (the commander before stays)."""
    write(dirname, FILE_A, [
        line("2026-12-01T10:00:00Z", "Fileheader", gameversion="4.2"),
        line("2026-12-01T10:00:01Z", "Commander", FID="F1", Name="Alpha"),
        line("2026-12-01T10:00:02Z", "LoadGame", FID="F1", Commander="Alpha", Credits=100, Ship="cobramkiii"),
        line("2026-12-01T10:05:00Z", "FSDJump", StarSystem="Sol", SystemAddress=10477373803,
             StarPos=[0.0, 0.0, 0.0], JumpDist=5.0, FuelUsed=0.5, FuelLevel=10.0),
        line("2026-12-01T10:06:00Z", "Music", MusicTrack="Exploration"),
    ])
    write(dirname, FILE_B, [
        line("2026-12-02T10:00:00Z", "Commander", Name="NoFid"),
        line("2026-12-02T10:00:01Z", "Commander", FID="F2", Name="Beta"),
        line("2026-12-02T10:00:02Z", "LoadGame", FID="F2", Commander="Beta", Credits=900, Ship="anaconda"),
        line("2026-12-02T10:05:00Z", "FSDJump", StarSystem="Achenar", SystemAddress=164098653,
             StarPos=[67.5, -119.47, 24.84], JumpDist=9.0, FuelUsed=1.0, FuelLevel=20.0),
    ])


class _Counting:
    """Counts the full event scans: each one walks ``Archive._lists()``."""

    def __init__(self, ar):
        self.n = 0
        real = ar._lists

        def counted():
            self.n += 1
            return real()
        ar._lists = counted


class CommanderMemoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f5-")
        two_commanders(self.tmp)
        self.ar = Archive(self.tmp)
        self.ar.refresh(force=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def append(self, name, lines, kept=True):
        """Append lines; a kept event raises the revision by one, a line
        the filter drops (F6a) leaves it."""
        write(self.tmp, name, lines, mode="a")
        rev = self.ar.rev
        self.ar.refresh(force=True)
        self.assertEqual(self.ar.rev, rev + (1 if kept else 0), "the revision after the journals moved")

    def test_one_scan_per_revision(self):
        count = _Counting(self.ar)
        answers = {self.ar.commander() for _ in range(25)}
        self.assertEqual(answers, {("F2", "Beta")})
        self.assertEqual(count.n, 1, "25 calls at one revision: one scan")
        self.ar.rev += 1
        for _ in range(10):
            self.ar.commander()
        self.assertEqual(count.n, 2, "a new revision: one more scan, then the memo")

    def test_new_login_gives_new_fid(self):
        self.assertEqual(self.ar.commander(), ("F2", "Beta"))
        self.append(FILE_B, [line("2026-12-02T11:00:00Z", "LoadGame", FID="F3", Commander="Gamma")])
        self.assertEqual(self.ar.commander(), ("F3", "Gamma"), "LoadGame raised the revision")
        self.append(FILE_B, [line("2026-12-02T12:00:00Z", "Commander", FID="F1", Name="Alpha")])
        self.assertEqual(self.ar.commander(), ("F1", "Alpha"), "Commander raised the revision")

    def test_equal_to_old_scan(self):
        """Every journal state on the way: the memo answers as the old full scan."""
        states = [lambda: None,
                  lambda: self.append(FILE_B, [line("2026-12-02T11:00:00Z", "Music", MusicTrack="x")], kept=False),
                  lambda: self.append(FILE_C, [line("2026-12-03T10:00:00Z", "Commander", FID="F1",
                                                    Name="Alpha")]),
                  lambda: self.append(FILE_C, [line("2026-12-03T10:00:01Z", "Commander", Name="NoFid")]),
                  lambda: os.remove(os.path.join(self.tmp, FILE_C)),
                  lambda: os.remove(os.path.join(self.tmp, FILE_B)),
                  lambda: os.remove(os.path.join(self.tmp, FILE_A))]
        for i, step in enumerate(states):
            step()
            self.ar.refresh(force=True)
            new = self.ar.commander()
            self.assertEqual(new, old_commander(self.ar), "state %d" % i)
            self.assertEqual(self.ar.commander(), new, "state %d, from the memo" % i)
        self.assertEqual(self.ar.commander(), (None, None), "no journals left")

    def test_edd_merge_counts(self):
        """The EDDiscovery archive adds a login: its merge raises the revision,
        the memo follows; switching it off drops it again."""
        empty = tempfile.mkdtemp(prefix="fis-f5-empty-")
        self.addCleanup(shutil.rmtree, empty, True)
        ar = Archive(empty)
        ar.refresh(force=True)
        self.assertEqual(ar.commander(), (None, None))
        out = []
        fid = Archive._take({"timestamp": "2020-01-01T00:00:00Z", "event": "LoadGame",
                             "FID": "F9", "Commander": "Old"}, None, out)
        Archive._take({"timestamp": "2020-01-01T00:01:00Z", "event": "Docked", "StationName": "X"}, fid, out)
        got = {"events": out, "rows": 2, "commanders": {"Old": "F9"}}
        with mock.patch("fis.eddarchive.read", return_value=got), \
                mock.patch("fis.eddarchive.signature", return_value=("sig",)), \
                mock.patch.object(Archive, "_kick_edd"):
            ar.use_edd("edd.sqlite")
            self.assertEqual(ar.commander(), (None, None), "waiting: nothing merged yet")
            ar._load_edd("edd.sqlite")
            self.assertEqual(ar.commander(), ("F9", "Old"))
            self.assertEqual(ar.commander(), old_commander(ar))
            ar.use_edd(None)
            self.assertEqual(ar.commander(), (None, None), "archive off: its login is gone")

    def test_threads_never_see_an_older_list(self):
        """Readers in threads while the journals grow: an answer kept for the
        current revision is always the scan of the current event lists."""
        stop = threading.Event()
        bad = []

        def reader():
            while not stop.is_set():
                self.ar.commander()
                with self.ar._lock:
                    memo = self.ar._cmdr
                    if memo is not None and memo[0] == self.ar.rev and memo[1] != old_scan(self.ar._lists()):
                        bad.append((memo, self.ar.rev))
                time.sleep(0.001)              # let the writer in now and then
        threads = [threading.Thread(target=reader, daemon=True) for _ in range(4)]
        for t in threads:
            t.start()
        try:
            for i in range(30):
                fid = "F%d" % (10 + i)
                write(self.tmp, FILE_B, [line("2026-12-02T13:%02d:00Z" % i, "Commander", FID=fid, Name=fid)], "a")
                self.ar.refresh(force=True)
        finally:
            stop.set()
            for t in threads:
                t.join(5)
        self.assertEqual(bad, [])
        self.assertEqual(self.ar.commander(), ("F39", "F39"))


class HandlerScanTest(unittest.TestCase):
    """Extra fix 1: a cockpit display, SHIP or SYSTEM answer scans the events
    for the commander at most once, however often its parts ask."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-f5-api-")
        lines = [json.dumps(dict(e, FID="F7") if e["event"] == "LoadGame" else e) for e in fx.journal_lines()]
        write(cls.tmp, "Journal.2026-11-04T200000.01.log", lines)
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.load(r)

    def test_one_scan_per_handler(self):
        ar = self.app.archive
        ar.refresh(force=True)
        self.cfg.displays = True
        scans, calls = [], []
        real_scan, real_cmdr = Archive._last_commander, Archive.commander

        def scan(this):
            scans.append(1)
            return real_scan(this)

        def cmdr(this):
            calls.append(1)
            return real_cmdr(this)
        try:
            with mock.patch.object(Archive, "_last_commander", scan), mock.patch.object(Archive, "commander", cmdr):
                for path in ("/api/display", "/api/shipstatus", "/api/system/current"):
                    with ar._lock:
                        ar.rev += 1                    # a new revision: the memo must scan once
                    scans.clear()
                    calls.clear()
                    self.get(path)
                    self.assertEqual(len(scans), 1, path)
                    self.assertGreaterEqual(len(calls), 1, path)
                    scans.clear()
                    self.get(path)
                    self.assertEqual(scans, [], path + ": same revision, no scan")
        finally:
            self.cfg.displays = False
        self.assertEqual(ar.commander(), ("F7", "Test"))
        self.assertEqual(ar.commander(), old_commander(ar))
        self.assertEqual(ar.commander(), old_commander(ar))


if __name__ == "__main__":
    unittest.main()
