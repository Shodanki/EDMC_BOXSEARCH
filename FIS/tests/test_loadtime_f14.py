# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F14 (5.4): /api/display and /api/shipstatus kept for a few
hundred ms per live signature (fis/pollcache.py), so two devices or tabs
asking after the same change share one build.

The answers must stay those of the old code: the old handlers built
``flowdisplay.build(app, settings)`` and the SHIP answer (now
``Handler._shipstatus``, the same lines) on every call - here each is built
anew with every memo off and compared with the kept answer, on invented
journals (tests/test_loadtime_f8.py's)."""

import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from fis import flowdisplay, pollcache, shipview
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, Handler

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg
from tests.test_loadtime_f8 import EXTRA, FID, SETTLED, T0, _no_memo, _Stub, settle, write

PAGES = ("/api/display", "/api/shipstatus")


class _Clock:
    """A clock the test moves by hand (PollCache's TTL)."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _status(flags, ts="2026-11-04T21:00:00Z"):
    return {"timestamp": ts, "event": "Status", "Flags": flags, "Flags2": 0,
            "Fuel": {"FuelMain": 16.0, "FuelReservoir": 0.5}, "GuiFocus": 0}


class F14Test(unittest.TestCase):
    JOURNAL = "Journal.2026-11-04T200000.01.log"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-f14-")
        lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
        write(cls.tmp, cls.JOURNAL, lines + EXTRA)
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cfg = make_cfg(cls.db_path, cls.tmp)
        cfg.ini_path = os.path.join(cls.tmp, "fis.ini")
        cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cfg.displays = True
        cls.app = App(cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))
        cls.app.archive.refresh(force=True)
        settle(cls.app)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.clock = _Clock()
        self.app.polls = pollcache.PollCache(clock=self.clock)
        p = mock.patch("time.time", return_value=T0)
        p.start()
        self.addCleanup(p.stop)

    # ------------------------------------------------------------ helpers
    def call(self, path, qs=None):
        h = _Stub(self.app)
        h._api(path, qs or {})
        return h.out

    def forget(self):
        with self.app._cache_lock:
            for k in [k for k in self.app._cache if k not in SETTLED]:
                del self.app._cache[k]
        shipview._UNSOLD_CACHE.update(key=None, val=None)

    def old(self, path):
        """The old handler's answer: built anew, every memo off."""
        self.forget()
        h = _Stub(self.app)
        with mock.patch.object(Archive, "memo", _no_memo):
            if path == "/api/display":
                return flowdisplay.build(self.app, h._flow_settings())
            return h._shipstatus()

    def counted(self):
        """Patches that count the builds of both pages."""
        disp = mock.patch("fis.flowdisplay.build", wraps=flowdisplay.build)
        ship = mock.patch.object(Handler, "_shipstatus", autospec=True, side_effect=Handler._shipstatus)
        d, s = disp.start(), ship.start()
        self.addCleanup(disp.stop)
        self.addCleanup(ship.stop)
        return {"/api/display": d, "/api/shipstatus": s}

    @staticmethod
    def dump(obj):
        return json.dumps(obj, sort_keys=True, default=str)

    # ------------------------------------------------------------ builds
    def test_same_signature_one_build(self):
        """Two devices at one live state within TTL_S: one build, the same answer."""
        n = self.counted()
        for p in PAGES:
            a, b = self.call(p), self.call(p)
            self.assertEqual(n[p].call_count, 1, p)
            self.assertIs(a, b, p)
            self.assertNotIn("error", a, p)

    def test_status_flags_new_build(self):
        """Status.json's flags change: a new build at once (within TTL_S)."""
        n = self.counted()
        self.app.live.feed_status(_status(0x01000008))
        for p in PAGES:
            self.call(p)
        self.app.live.feed_status(_status(0x01000008 | 0x00010000))        # mass locked as well
        for p in PAGES:
            self.call(p)
            self.assertEqual(n[p].call_count, 2, p)

    def test_ttl_expiry_new_build(self):
        n = self.counted()
        for p in PAGES:
            self.call(p)
        self.clock.t += pollcache.TTL_S - 0.01
        for p in PAGES:
            self.call(p)
            self.assertEqual(n[p].call_count, 1, p + " inside TTL_S")
        self.clock.t += 0.02
        for p in PAGES:
            self.call(p)
            self.assertEqual(n[p].call_count, 2, p + " after TTL_S")

    def test_other_inputs_new_build(self):
        """The archive revision, the database, a user file, a FIS setting, the
        query: each one a new build."""
        n = self.counted()
        ar = self.app.archive

        def again(what):
            before = {p: n[p].call_count for p in PAGES}
            for p in PAGES:
                self.call(p)
            for p in PAGES:
                self.assertEqual(n[p].call_count, before[p] + 1, "%s: %s" % (p, what))

        again("first")
        with ar._lock:
            ar.rev += 1
        again("revision")
        with mock.patch.object(Database, "mtime", return_value=12345.0):
            again("database")
        lh = os.path.join(self.tmp, "lost_hidden.json")
        with open(lh, "w", encoding="utf-8") as fh:
            fh.write("{}")
        for f in (lh, lh + ".bad"):          # the store puts a file it cannot read aside
            self.addCleanup(lambda f=f: os.path.exists(f) and os.remove(f))
        again("user file")
        self.app.cfg.hint_off.append("Icy body")
        self.addCleanup(self.app.cfg.hint_off.remove, "Icy body")
        again("setting changed in place")
        before = {p: n[p].call_count for p in PAGES}
        for p in PAGES:
            self.call(p, {"x": ["1"]})
            self.assertEqual(n[p].call_count, before[p] + 1, p + ": query")

    def test_write_drops_kept(self):
        """A POST's answer drops every kept answer before it is sent."""
        n = self.counted()
        for p in PAGES:
            self.call(p)
        h = _Stub(self.app)
        h.command = "POST"
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        h.wfile = io.BytesIO()
        h.close_connection = False
        Handler._send(h, 200, b"{}", "application/json")
        for p in PAGES:
            self.call(p)
            self.assertEqual(n[p].call_count, 2, p)

    def test_waiter_takes_the_build_running(self):
        """A request arriving during a build (longer than TTL_S) takes its
        result: one build for two devices."""
        pc = pollcache.PollCache(clock=self.clock)
        started, release, builds = threading.Event(), threading.Event(), []

        def build():
            builds.append(1)
            started.set()
            release.wait(5)
            self.clock.t += 2 * pollcache.TTL_S
            return {"n": len(builds)}
        out = []
        t1 = threading.Thread(target=lambda: out.append(pc.get("display", ("s",), build)))
        t1.start()
        self.assertTrue(started.wait(5))
        t2 = threading.Thread(target=lambda: out.append(pc.get("display", ("s",), build)))
        t2.start()
        threading.Event().wait(0.05)            # t2 waits on the build lock
        release.set()
        t1.join(5)
        t2.join(5)
        self.assertEqual(len(builds), 1)
        self.assertEqual(out, [{"n": 1}, {"n": 1}])
        # later, past TTL_S: a new build
        pc.get("display", ("s",), build)
        self.assertEqual(len(builds), 2)

    def test_invalidate_during_build_not_kept(self):
        pc = pollcache.PollCache(clock=self.clock)
        builds = []

        def build():
            builds.append(1)
            pc.invalidate()          # a write while it is built
            return len(builds)
        pc.get("shipstatus", 1, build)
        pc.get("shipstatus", 1, build)
        self.assertEqual(len(builds), 2)

    # ------------------------------------------------------------ answers
    def test_answers_equal_old(self):
        """The kept answer is the old handler's, the second time too (the
        serializer and the callers left it as it was)."""
        for p in PAGES:
            ref = self.dump(self.old(p))
            self.app.polls.invalidate()
            first = self.call(p)
            self.assertEqual(self.dump(first), ref, p)
            self.assertNotIn('"error"', ref[:20], p)
            _Stub(self.app)._json(first)
            self.assertEqual(self.dump(self.call(p)), ref, p + " (kept)")
        disp = self.call("/api/display")
        self.assertTrue(disp.get("enabled"))
        self.assertIn("pages", disp)

    def test_answers_equal_old_live(self):
        """At another live state (supercruise, then docked): equal again."""
        for flags in (0x01000018, 0x01000001):
            self.app.live.feed_status(_status(flags))
            for p in PAGES:
                ref = self.dump(self.old(p))
                self.assertEqual(self.dump(self.call(p)), ref, "%s %x" % (p, flags))

    def test_loading_not_kept_after_load(self):
        """An answer built while the archive loads is not given once it is loaded."""
        ar = self.app.archive
        with mock.patch.object(ar, "ready", return_value=False, create=True):
            held = {p: self.call(p) for p in PAGES}
        for p in PAGES:
            self.assertEqual(held[p].get("archive"), "loading", p)
            now = self.call(p)                     # same clock: inside TTL_S
            self.assertNotIn("archive", now, p)
            self.assertEqual(self.dump(now), self.dump(self.old(p)), p)


class SignatureTest(unittest.TestCase):
    def test_missing_files_and_folders(self):
        cfg = mock.Mock(journal_dir=None, plugin_dir=None, ini_path=None, edmc_config=None)
        self.assertEqual(pollcache.files_sig(cfg), ((None,) * len(pollcache.JOURNAL_FILES), None, None, None, ()))

    def test_file_change_shows(self):
        d = tempfile.mkdtemp(prefix="fis-f14-sig-")
        self.addCleanup(shutil.rmtree, d, True)
        cfg = mock.Mock(journal_dir=d, plugin_dir=d, ini_path=os.path.join(d, "fis.ini"),
                        edmc_config=os.path.join(d, "config.toml"))
        a = pollcache.files_sig(cfg)
        for name in ("Market.json", "capi_fleetcarrier.json", "config.toml", "fis.ini", "permit_marks.json"):
            with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                fh.write("{}")
            b = pollcache.files_sig(cfg)
            self.assertNotEqual(a, b, name)
            a = b


if __name__ == "__main__":
    unittest.main()
