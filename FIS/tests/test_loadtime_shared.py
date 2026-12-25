# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""25.12.2026: one database connection per request, not one per query.

Opening the plugin database costs about 5 ms (SQLite reads the whole schema
again), a query on an open connection 0.04 ms - and one answer for the
cockpit displays asked about 30 times."""

import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.request

from fis.data import Database
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg


class _Cx:
    """A connection that notes its close (never asked from another thread)."""

    def __init__(self, cx):
        self._cx = cx
        self.closed = False

    def __getattr__(self, name):
        return getattr(self._cx, name)

    def close(self):
        self._cx.close()
        self.closed = True


class _Counting(Database):
    """The database, counting the connections it opens and what is left open."""

    def __init__(self, path):
        super().__init__(path)
        self.opened = []

    def connect(self):
        cx = _Cx(super().connect())
        self.opened.append((threading.get_ident(), cx))
        return cx

    def left_open(self, wait=0.0):
        end = time.monotonic() + wait           # the answer arrives before the request ends
        while any(not cx.closed for _, cx in self.opened) and time.monotonic() < end:
            time.sleep(0.01)
        return sum(not cx.closed for _, cx in self.opened)


class TestShared(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-shared-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        self.db = _Counting(self.path)

    def test_one_connection_inside_and_none_left(self):
        with self.db.shared():
            for _ in range(5):
                self.assertEqual(self.db.system_by_name(fx.SYS)["id64"], fx.SYS_ID)
            with self.db.shared():                      # nested: the outer one is used
                self.db.meta()
            self.db.meta()
        self.assertEqual(len(self.db.opened), 1)
        self.assertEqual(self.db.left_open(), 0)
        self.db.meta()                                  # outside: a connection of its own
        self.assertEqual(len(self.db.opened), 2)
        self.assertEqual(self.db.left_open(), 0)

    def test_no_query_no_connection(self):
        with self.db.shared():
            pass
        self.assertEqual(self.db.opened, [])

    def test_a_write_in_between_is_seen(self):
        with self.db.shared():
            self.assertNotIn("shared_test", self.db.meta())
            cx = sqlite3.connect(self.path)
            cx.execute("INSERT INTO meta (k, v) VALUES ('shared_test', '1')")
            cx.execute("CREATE TABLE later (x)")
            cx.commit()
            cx.close()
            self.assertEqual(self.db.meta().get("shared_test"), "1")
            self.assertTrue(self.db.has_table("later"))
        self.assertEqual(len(self.db.opened), 1)

    def test_a_failed_query_leaves_nothing_open_and_the_next_one_works(self):
        with self.db.shared():
            with self.assertRaises(sqlite3.Error):
                self.db.query("SELECT nope FROM nowhere")
            self.assertTrue(self.db.meta() is not None)
        with self.assertRaises(ValueError):
            with self.db.shared():
                self.db.meta()
                raise ValueError("the page failed")
        self.assertEqual(self.db.left_open(), 0)

    def test_each_thread_has_its_own(self):
        with self.db.shared():
            self.db.meta()
            th = threading.Thread(target=self.db.meta)
            th.start()
            th.join()
            self.db.meta()
        self.assertEqual(len(self.db.opened), 2)
        self.assertEqual(len({t for t, _ in self.db.opened}), 2)
        self.assertEqual(self.db.left_open(), 0)

    def test_missing_database(self):
        db = _Counting(os.path.join(self.tmp, "nope.sqlite"))
        with db.shared():
            self.assertEqual(db.query("SELECT 1"), [])
        self.assertEqual(db.opened, [])


class TestRequests(unittest.TestCase):
    """The real pages: each answer from one shared connection."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-shared-api-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cfg = make_cfg(path, cls.tmp)
        cfg.port = 0
        cfg.displays = True
        cls.app = App(cfg, live=fed_tracker(cls.tmp))
        cls.db = _Counting(path)
        cls.db.main_setting = cls.app.db.main_setting
        cls.app.db = cls.db
        cls.httpd = make_server(cls.app)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.tmp, True)

    def _get(self, path):
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.port, path), timeout=20) as r:
            return json.loads(r.read())

    def test_pages(self):
        for path in ("/api/display", "/api/briefing", "/api/system/current", "/api/system/%d" % fx.SYS_ID):
            with self.subTest(path=path):
                self.app.polls.invalidate()
                self.app._cache.clear()
                self.db.opened.clear()
                self._get(path)
                by_thread = {}
                for t, _ in self.db.opened:
                    by_thread[t] = by_thread.get(t, 0) + 1
                self.assertTrue(by_thread, "the page read the database")
                # nearest_scoop and the no-scoop list keep their own connection for a scan
                self.assertLessEqual(max(by_thread.values()), 3, by_thread)
                self.assertEqual(self.db.left_open(wait=5.0), 0)


if __name__ == "__main__":
    unittest.main()
