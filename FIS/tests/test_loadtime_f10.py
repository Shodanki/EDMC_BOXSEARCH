# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F10 (5.4): the commander from the newest journal while the
journals are still read.

Before F10 ``Archive.commander()`` (and so ``App.fid()``) was None during
the start-up scan, and SYSTEM, BRIEFING and EQUIPMENT were built for "no
commander". Now, until the journals were read once, it is the last login of
the newest journal alone - never remembered as the archive's answer
(``_cmdr``); once read it is the full scan, the same as the code before
(``old_commander`` of test_loadtime_f5, the pre-F5 scan verbatim). With no
login in the newest journal it stays None and the commander-keyed POSTs
still answer 409. The scan is held with an Event, as in test_loadtime_f9."""

import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import model
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg
from tests.test_loadtime_f5 import FILE_B, FILE_C, line, old_commander, old_scan, two_commanders, write
from tests.test_loadtime_f9 import _Held

HEADER_ONLY = [line("2026-12-03T10:00:00Z", "Fileheader", gameversion="4.2")]


def _variants():
    """Invented journal folders: (name, writer) - each on top of the two
    commanders (Alpha F1 on day 1, Beta F2 on day 2)."""
    return [
        ("two commanders", lambda d: None),
        ("newest without a login", lambda d: write(d, FILE_C, HEADER_ONLY)),
        ("newest back to Alpha", lambda d: write(d, FILE_C, [
            line("2026-12-03T10:00:00Z", "LoadGame", FID="F1", Commander="Alpha", Credits=1)])),
        ("newest login without FID only", lambda d: write(d, FILE_C, [
            line("2026-12-03T10:00:00Z", "Commander", Name="NoFid")])),
        ("half-written and broken lines", lambda d: write(d, FILE_C, [
            line("2026-12-03T10:00:00Z", "Commander", FID="F3", Name="Gamma"),
            '{"timestamp":"2026-12-03T10:00:01Z", "event":"Commander", "FID":"F4" BROKEN',
            line("2026-12-03T10:00:02Z", "Friends", Status="Online", Name="Commander"),
        ]) or _append_raw(d, FILE_C, b'{"timestamp":"2026-12-03T10:00:03Z","event":"LoadGame","FID":"F5"')),
    ]


def _append_raw(dirname, name, data):
    with open(os.path.join(dirname, name), "ab") as fh:
        fh.write(data)


class _Folder(unittest.TestCase):
    def folder(self, extra=None):
        d = tempfile.mkdtemp(prefix="fis-f10-")
        self.addCleanup(shutil.rmtree, d, True)
        two_commanders(d)
        if extra:
            extra(d)
        return d


class ArchiveTest(_Folder):
    def test_newest_journal_while_the_scan_runs(self):
        ar = Archive(self.folder())
        held = _Held(ar)
        try:
            self.assertEqual(ar.commander(), ("F2", "Beta"))
            self.assertIsNone(ar._cmdr, "the fallback is never the archive's remembered answer")
            self.assertEqual(ar.events(), [], "the events still wait for the scan (F9)")
            self.assertFalse(ar.loaded.is_set())
        finally:
            held.done()
        self.assertTrue(ar.loaded.is_set())
        self.assertEqual(ar.commander(), ("F2", "Beta"))
        self.assertEqual(ar._cmdr, (ar.rev, ("F2", "Beta")))

    def test_after_the_scan_as_the_old_code(self):
        """Loaded, commander() is the full scan - equal to the code before
        F5/F10 on every variant, the fallback's answer forgotten."""
        for name, extra in _variants():
            with self.subTest(variant=name):
                d = self.folder(extra)
                ar = Archive(d)
                held = _Held(ar)
                try:
                    ar.commander()
                finally:
                    held.done()
                self.assertTrue(ar.loaded.is_set())
                self.assertEqual(ar.commander(), old_commander(Archive(d)))

    def test_fallback_is_the_full_scan_of_that_file(self):
        """The newest file's login is the one the full scan finds in it."""
        want = {"two commanders": ("F2", "Beta"), "newest without a login": (None, None),
                "newest back to Alpha": ("F1", "Alpha"), "newest login without FID only": (None, None),
                "half-written and broken lines": ("F3", "Gamma")}
        for name, extra in _variants():
            with self.subTest(variant=name):
                d = self.folder(extra)
                newest = sorted(n for n in os.listdir(d) if n.startswith("Journal."))[-1]
                p = os.path.join(d, newest)
                self.assertEqual(Archive._login_in(p), old_scan([Archive._read(p)]))
                self.assertEqual(Archive._login_in(p), want[name])
                self.assertEqual(Archive(d)._early_commander(), want[name])

    def test_no_login_in_the_newest_journal(self):
        ar = Archive(self.folder(lambda d: write(d, FILE_C, HEADER_ONLY)))
        held = _Held(ar)
        try:
            self.assertEqual(ar.commander(), (None, None))
        finally:
            held.done()
        self.assertEqual(ar.commander(), ("F2", "Beta"), "loaded: the full scan finds Beta in an older file")

    def test_no_journals(self):
        d = tempfile.mkdtemp(prefix="fis-f10-empty-")
        self.addCleanup(shutil.rmtree, d, True)
        self.assertEqual(Archive(d)._early_commander(), (None, None))
        self.assertEqual(Archive(os.path.join(d, "missing"))._early_commander(), (None, None))

    def test_read_once_per_file_state(self):
        d = self.folder()
        ar = Archive(d)
        calls = []
        real = Archive._login_in

        def counting(path):
            calls.append(path)
            return real(path)
        held = _Held(ar)
        try:
            with mock.patch.object(Archive, "_login_in", staticmethod(counting)):
                for _ in range(5):
                    self.assertEqual(ar.commander(), ("F2", "Beta"))
                self.assertEqual(len(calls), 1)
                write(d, FILE_B, [line("2026-12-02T11:00:00Z", "LoadGame", FID="F1", Commander="Alpha")], mode="a")
                self.assertEqual(ar.commander(), ("F1", "Alpha"), "the file grew: read again")
                self.assertEqual(ar.commander(), ("F1", "Alpha"))
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls, [os.path.join(d, FILE_B)] * 2)
        finally:
            held.done()

    def test_no_warm_up_reads_the_journals_as_before(self):
        """Without a start-up scan the first ask reads every journal (F2) -
        the fallback is not asked."""
        ar = Archive(self.folder(lambda d: write(d, FILE_C, HEADER_ONLY)))
        with mock.patch.object(Archive, "_early_commander", side_effect=AssertionError("asked")):
            self.assertEqual(ar.commander(), ("F2", "Beta"))


class _Server:
    """A FIS over the two commanders' journals (EDDiscovery archive off),
    the live state of tests.fixtures, everything in a temp folder."""

    def __init__(self, extra=None):
        self.tmp = tempfile.mkdtemp(prefix="fis-f10-srv-")
        two_commanders(self.tmp)
        if extra:
            extra(self.tmp)
        db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        cfg = make_cfg(db, self.tmp)
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        self.app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        self.srv = make_server(self.app, host="127.0.0.1", port=0)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "X-FIS-Settings": "1"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"{}")

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)


RETURN_POINT = {"action": "add", "name": fx.SYS, "id64": fx.SYS_ID}


class AppTest(unittest.TestCase):
    def server(self, extra=None):
        s = _Server(extra)
        self.addCleanup(s.close)
        return s

    def fids(self):
        """Patch build_system / build_briefing to note the fid they are built for."""
        seen = {"system": [], "briefing": []}
        real_sys, real_brief = model.build_system, model.build_briefing

        def sys_(*a, **kw):
            seen["system"].append(kw.get("fid"))
            return real_sys(*a, **kw)

        def brief(*a, **kw):
            seen["briefing"].append(kw.get("fid"))
            return real_brief(*a, **kw)
        for name, f in (("build_system", sys_), ("build_briefing", brief)):
            p = mock.patch.object(model, name, f)
            p.start()
            self.addCleanup(p.stop)
        return seen

    def test_fid_and_pages_while_loading(self):
        s = self.server()
        app = s.app
        seen = self.fids()
        held = _Held(app.archive)
        try:
            self.assertTrue(app.archive_loading())
            self.assertEqual(app.fid(), "F2")
            self.assertIsNone(app.commander_pending())
            code, sysr = s.call("/api/system/current")
            self.assertEqual((code, sysr.get("archive")), (200, "loading"))
            code, brief = s.call("/api/briefing")
            self.assertEqual((code, brief.get("archive")), (200, "loading"))
            self.assertEqual(seen, {"system": ["F2"], "briefing": ["F2"]}, "built for Beta, not for nobody")
            # a commander-keyed write goes under Beta now - where it stays after loading
            code, _out = s.call("/api/returnpoints", RETURN_POINT)
            self.assertEqual(code, 200)
            self.assertIsNone(app.archive._cmdr)
        finally:
            held.done()
        self.assertTrue(app.archive.loaded.wait(10))
        self.assertEqual(app.fid(), "F2")
        self.assertEqual(app.fid(), old_commander(Archive(s.tmp))[0])
        self.assertEqual([p["name"] for p in app.return_points.get("F2")], [fx.SYS])
        self.assertEqual(app.return_points.get(None), [])
        seen["system"].clear()
        self.assertNotIn("archive", s.call("/api/system/current")[1])
        self.assertEqual(seen["system"], ["F2"])

    def test_no_login_in_the_newest_journal_still_409(self):
        s = self.server(lambda d: write(d, FILE_C, HEADER_ONLY))
        app = s.app
        held = _Held(app.archive)
        try:
            self.assertIsNone(app.fid())
            self.assertIsNotNone(app.commander_pending())
            code, out = s.call("/api/returnpoints", RETURN_POINT)
            self.assertEqual((code, out.get("pending"), out.get("reason")), (409, True, "archive"))
            self.assertFalse(os.path.exists(os.path.join(s.tmp, "return_points.json")))
        finally:
            held.done()
        self.assertTrue(app.archive.loaded.wait(10))
        self.assertEqual(app.fid(), "F2", "loaded: the full scan finds Beta in an older file")
        self.assertEqual(app.fid(), old_commander(Archive(s.tmp))[0])


if __name__ == "__main__":
    unittest.main()
