# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WF2 (5.2.0): the NAV panel sweep in the BRIEFING - the live tracker
counts the systems selected since the arrival, the row shows the range and
the last sweep the plugin learnt, and "Panel checked" writes
FIS/panel_sweep.json for the plugin (the FIS page only)."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from fis import panelsweep
from fis.live import LiveTracker
from fis.server import App, make_server
from tests.test_api import _Base


def _e(t, ev, **kw):
    return dict({"timestamp": "2026-12-05T%sZ" % t, "event": ev}, **kw)


def _region_events():
    """Arrival, then three panel picks without a route (the WAYFINDER region)."""
    return [_e("10:00:00", "FSDJump", StarSystem="Here", SystemAddress=4242, StarPos=[1458.69, 9.59, -991.25],
               JumpDist=12.0, FuelUsed=1.0, FuelLevel=30.0),
            _e("10:01:00", "FSDTarget", Name="A", SystemAddress=1, StarClass="M"),
            _e("10:01:10", "FSDTarget", Name="B", SystemAddress=2, StarClass="K"),
            _e("10:01:20", "FSDTarget", Name="A", SystemAddress=1, StarClass="M")]


class FakeDB:
    def __init__(self, meta, survey=None):
        self.meta = meta
        self.row = survey

    def has_table(self, name):
        return name == "meta" or (name == "survey" and self.row is not None)

    def survey(self):
        return self.row

    def query(self, sql, args):
        v = self.meta.get(args[0])
        return [{"v": v}] if v is not None else []


class TestBuild(unittest.TestCase):
    def test_live_counts_the_selections_here(self):
        lt = LiveTracker(".")
        for e in _region_events():
            lt.feed(e)
        self.assertEqual(lt.snapshot()["panel_marked"], ["A", "B"])         # once each
        lt.feed(_e("10:05:00", "FSDJump", StarSystem="Next", SystemAddress=4343, StarPos=[1460.0, 9.0, -990.0],
                   JumpDist=2.0, FuelUsed=0.2, FuelLevel=29.0))
        self.assertEqual(lt.snapshot()["panel_marked"], [])                 # a new place, a new sweep

    def test_build(self):
        lt = LiveTracker(".")
        for e in _region_events():
            lt.feed(e)
        live = lt.snapshot()
        self.assertEqual(panelsweep.build(live, FakeDB({})), {"active": False, "next": None})   # WF3: picks alone - off
        live["wayfinder"] = {"active": True}                                     # switched on in GALAXY
        last = {"ts": 1.0, "system": "Here", "selected": 5, "ruled_out": 3, "closed": 2, "range": 20.0}
        b = panelsweep.build(live, FakeDB({"panel_range_seen": "19.40", "panel_sweep_last": json.dumps(last)}))
        self.assertTrue(b["active"])
        self.assertEqual((b["selected"], b["range_seen"]), (2, 19.4))
        self.assertEqual((b["last"]["ruled_out"], b["last"]["here"]), (3, True))
        b = panelsweep.build(live, FakeDB({"panel_range_seen": "x", "panel_sweep_last": "{"}))
        self.assertEqual((b["range_seen"], b["last"]), (None, None))           # damaged meta: nothing
        self.assertEqual(panelsweep.build({"unrouted": 0}, FakeDB({})), {"active": False, "next": None})
        self.assertEqual(panelsweep.build(None, None), {"active": False, "next": None})

    def test_sphere_advice(self):
        """N4 (5.6.0): in a running sphere the sweep shows where it pays - for
        the current system only - and the next good point."""
        lt = LiveTracker(".")
        for e in _region_events():
            lt.feed(e)
        live = lt.snapshot()
        cur = live["system"]
        nxt = {"name": "Hop", "ly": 31.5, "candidates": 3}
        adv = {"system": cur["name"], "id64": cur.get("id64"), "due": 4, "next": nxt}
        meta = {"panel_sweep_advice": json.dumps(adv)}
        b = panelsweep.build(live, FakeDB(meta, survey={"active": 1}))
        self.assertTrue(b["active"] and b["sphere"])
        self.assertEqual((b["due"], b["next"]), (4, nxt))
        off = panelsweep.build(live, FakeDB(meta, survey={"active": 0}))
        self.assertEqual(off, {"active": False, "next": None})                  # no sphere: no advice
        other = dict(adv, system="Elsewhere", id64=123)
        b = panelsweep.build(live, FakeDB({"panel_sweep_advice": json.dumps(other)}, survey={"active": 1}))
        self.assertFalse(b["active"])                                            # meant for another system
        none_due = dict(adv, due=0)
        b = panelsweep.build(live, FakeDB({"panel_sweep_advice": json.dumps(none_due)}, survey={"active": 1}))
        self.assertEqual(b, {"active": False, "next": nxt})                     # GALAXY still names the next point
        for cov, idle in (({"system": "Near", "ly": 10.0}, "covered"), (None, "none")):     # why no button
            m = {"panel_sweep_advice": json.dumps(dict(none_due, covered=cov))}
            b = panelsweep.build(live, FakeDB(m, survey={"active": 1}))
            self.assertEqual(b, {"active": False, "next": nxt, "idle": idle, "covered": cov})
        from fis import flowfacts
        f = flowfacts.panel({}, panelsweep.build(live, FakeDB(meta, survey={"active": 1})))
        self.assertEqual((f["wayfinder"], f["sphere"], f["due"]), (False, True, 4))

    def test_write_close(self):
        d = tempfile.mkdtemp(prefix="fis-ps-")
        path = os.path.join(d, panelsweep.FILE_NAME)
        self.assertIn("error", panelsweep.write_close(path, {"system": {}}))
        self.assertFalse(os.path.exists(path))
        out = panelsweep.write_close(path, {"system": {"name": "Here", "id64": 4242}}, now=123.0)
        self.assertEqual(out, {"ok": True, "system": "Here"})
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"version": 1, "ts": 123.0, "id64": 4242, "system": "Here"})
        self.assertFalse(os.path.exists(path + ".tmp"))


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")      # the request goes next to it
        cls.cfg.lan, cls.cfg.token = False, ""
        lt = LiveTracker(cls.tmp)
        for e in _region_events():
            lt.feed(e)
        cls.app = App(cls.cfg, live=lt, db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _post(self, headers=None):
        req = urllib.request.Request(self.base + "/api/panelsweep/close", data=b"{}",
                                     headers=dict({"Content-Type": "application/json"}, **(headers or {})),
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def _switch(self, body, headers=None):
        req = urllib.request.Request(self.base + "/api/wayfinder", data=json.dumps(body).encode(),
                                     headers=dict({"Content-Type": "application/json"}, **(headers or {})),
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def test_close(self):
        # WF3: the sweep is offered while WAYFINDER is on - switched on in GALAXY
        self.assertEqual(self._switch({"action": "on", "goal": {"kind": "region"}})[0], 403)   # not the page
        code, st = self._switch({"action": "on", "goal": {"kind": "region"}}, {"X-FIS-Settings": "1"})
        self.assertEqual((code, st["active"]), (200, True))
        path = os.path.join(self.tmp, panelsweep.FILE_NAME)
        self.assertEqual(self._post()[0], 403)                          # not from the FIS page
        self.assertFalse(os.path.exists(path))
        code, out = self._post({"X-FIS-Settings": "1"})
        self.assertEqual((code, out["system"]), (200, "Here"))
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["id64"], 4242)
        with urllib.request.urlopen(self.base + "/api/briefing", timeout=10) as r:
            b = json.loads(r.read())
        self.assertEqual((b["panel_sweep"]["active"], b["panel_sweep"]["selected"]), (True, 2))

    def test_the_plugin_database_stays_untouched(self):
        cx = sqlite3.connect(self.db_path)
        try:
            n = cx.execute("SELECT COUNT(*) FROM meta WHERE k LIKE 'panel%'").fetchone()[0]
        finally:
            cx.close()
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
