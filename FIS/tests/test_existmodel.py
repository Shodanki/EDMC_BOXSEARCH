# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""LN1 (5.2.0): STATISTICS > LEARNING STATUS shows the learnt existence
model (plugin existmodel) per mass code, its reality check row, and it can
be reset like the other models."""

import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.request

from fis import learn, realitycheck
from fis.data import Database
from fis.server import App, make_server
from tests.test_api import _Base


def _db_with_tests(path):
    """A plugin database with three slot tests and a "not there" name."""
    from tests import fixtures as fx
    if not os.path.exists(path):
        fx.make_db(path)
    cx = sqlite3.connect(path)
    cx.executescript("""
        CREATE TABLE IF NOT EXISTS exist_log (name TEXT PRIMARY KEY, mc INTEGER NOT NULL, kind TEXT NOT NULL,
            p REAL, outcome INTEGER NOT NULL, source TEXT, ts REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS absent (name TEXT PRIMARY KEY, boxel TEXT, n2 INTEGER, ts TEXT,
            game_version TEXT, reason TEXT);""")
    now = time.time()
    for name, mc, outcome in (("Pro Eurl AA-A b1-3", 1, 1), ("Pro Eurl AA-A b1-4", 1, 0), ("Pro Eurl AA-A b2-1", 1, 0)):
        cx.execute("INSERT INTO exist_log VALUES (?,?,?,?,?,?,?)", (name, mc, "next", 0.05, outcome, "map", now))
    cx.execute("INSERT INTO absent(name, boxel, n2, ts) VALUES ('Pro Eurl AA-A a1-0', 'Pro Eurl AA-A a1', 0, "
               "'2026-12-05T10:00:00Z')")       # the FIS fixture's table is from before F2: no reason
    cx.execute("INSERT OR REPLACE INTO meta VALUES ('panel_range_seen', '19.40')")
    cx.execute("INSERT OR REPLACE INTO meta VALUES ('panel_range_n', '12')")
    cx.execute("INSERT OR REPLACE INTO meta VALUES ('panel_range_ts', ?)", ("%.0f" % now,))
    cx.commit()
    cx.close()


class TestExistStatus(_Base):               # _Base: the config puts the plugin on the path
    def setUp(self):
        learn._exist_cache.update(m=None, db=None, t=0.0)
        self.tmp = tempfile.mkdtemp(prefix="fis-ex-")
        self.path = os.path.join(self.tmp, "db.sqlite")
        _db_with_tests(self.path)
        self.db = Database(self.path)

    def test_status(self):
        s = learn.exist_status(self.db)
        self.assertIsNotNone(s)
        b = next(r for r in s["rows"] if r["mc"] == "b")
        self.assertEqual((b["next"]["n"], b["next"]["from"]), (3, "mc"))
        self.assertTrue(b["next"]["low"] <= b["next"]["p"] <= b["next"]["high"])
        self.assertEqual(s["panel"], {"range": 19.4, "n": 12})
        self.assertEqual(s["reality"]["n"], 3)
        self.assertEqual(s["outcomes"], 5)      # three tests, our "not there" and the fixture's

    def test_reset_leaves_out_the_past(self):
        s = learn.exist_status(self.db, since=time.time() + 60)
        self.assertEqual((s["outcomes"], s["panel"]["range"]), (0, None))

    def test_reality_row(self):
        s = learn.exist_status(self.db)
        rows = realitycheck.build({"exist": s["reality"]})
        row = next(r for r in rows if r["key"] == "exist")
        self.assertEqual(row["n"], 3)
        self.assertIsNone(row["good"])                     # thin below 30
        self.assertIn("points off per band", row["value"])
        rows = realitycheck.build({"exist": {"n": 0, "gap_pp": None, "bands": []}})
        self.assertIsNone(next(r for r in rows if r["key"] == "exist")["value"])

    def test_older_database(self):
        p = os.path.join(self.tmp, "old.sqlite")
        from tests import fixtures as fx
        fx.make_db(p)
        learn._exist_cache.update(m=None, db=None, t=0.0)
        s = learn.exist_status(Database(p))
        self.assertIsNotNone(s)                             # no exist_log yet: nothing counted
        self.assertEqual(s["reality"]["n"], 0)


class TestStatisticsAndReset(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _db_with_tests(cls.db_path)
        learn._exist_cache.update(m=None, db=None, t=0.0)
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")
        cls.cfg.lan, cls.cfg.token = False, ""
        cls.app = App(cls.cfg, db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_statistics_and_reset(self):
        with urllib.request.urlopen(self.base + "/api/statistics", timeout=20) as r:
            st = json.loads(r.read())
        ex = st["learning"]["exist"]
        self.assertEqual(ex["reality"]["n"], 3)
        self.assertIn("exist", [r["key"] for r in st["learning"]["reality"]])
        req = urllib.request.Request(self.base + "/api/learning/reset", data=b'{"part": "exist"}',
                                     headers={"Content-Type": "application/json", "X-FIS-Settings": "1"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(json.loads(r.read())["part"], "exist")
        learn._exist_cache.update(m=None, db=None, t=0.0)
        with urllib.request.urlopen(self.base + "/api/statistics", timeout=20) as r:
            st = json.loads(r.read())
        self.assertEqual(st["learning"]["exist"]["outcomes"], 0)
        self.assertIsNotNone(st["learning"]["exist"]["since"])


if __name__ == "__main__":
    unittest.main()
