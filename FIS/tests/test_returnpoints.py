# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.3 RETURN POINTS: the store, the paused sphere read from the plugin's
database, the API and its locks, the briefing's hint (invented names)."""

import glob
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
from unittest import mock
import urllib.request

from fis import returnpoints, userfile
from fis.live import LiveTracker
from fis.returnpoints import MAX_NOTE, ReturnPointStore
from fis.server import App, make_server
from tests import fixtures as fx
from tests.test_api import _Base
from tests.test_userfile import busy, snapshot

PAUSED = {"sphere_id": 3, "label": fx.SYS, "center": [100.0, -20.0, 50.0], "radius": 50.0,
          "masscodes": [0, 1, 2, 3], "origin": "carrier", "paused_at": 1796500000.0, "anchor": "carrier",
          "carrier_system_at_pause": fx.SYS, "returned_at": None, "returned_via": None,
          "ship_in": True, "carrier_in": True}


class TestStore(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "return_points.json")

    def test_add_again_remove_per_commander(self):
        st = ReturnPointStore(self.path)
        p = st.add("F1", "Test Alpha", 11, [1, 2, 3], note="bio\nlater " + "x" * 300, now=100.0)
        self.assertEqual((p["name"], p["id64"], p["pos"], p["added"]), ("Test Alpha", 11, [1.0, 2.0, 3.0], 100.0))
        self.assertEqual(len(p["note"]), MAX_NOTE)
        self.assertNotIn("\n", p["note"])
        st.add("F1", "Test Beta", None, None, now=200.0)
        again = st.add("F1", "test alpha", None, None, note="new note", now=300.0)
        self.assertEqual((again["added"], again["note"], again["pos"]), (100.0, "new note", [1.0, 2.0, 3.0]),
                         "remembered again: time and position kept, the note updated")
        got = ReturnPointStore(self.path).get("F1")
        self.assertEqual([x["name"] for x in got], ["Test Beta", "Test Alpha"], "newest first, read from the file")
        self.assertEqual(ReturnPointStore(self.path).get("F2"), [], "another commander has their own list")
        self.assertTrue(st.remove("F1", "", 11))
        self.assertTrue(st.remove("F1", "TEST BETA"))
        self.assertFalse(st.remove("F1", "nothing"))
        self.assertEqual(ReturnPointStore(self.path).get("F1"), [])
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_bad_input_and_limits(self):
        st = ReturnPointStore(self.path)
        with self.assertRaises(ValueError):
            st.add("F1", "  ")
        p = st.add("F1", "X", None, [float("nan"), 1, 2])
        self.assertIsNone(p["pos"], "no NaN in the file")
        with open(self.path, encoding="utf-8") as fh:
            json.loads(fh.read(), parse_constant=lambda c: self.fail("not strict JSON: " + c))
        for i in range(returnpoints.MAX_POINTS - 1):
            st.add("F1", "S%d" % i)
        with self.assertRaises(ValueError):
            st.add("F1", "one too many")

    def test_broken_file_is_kept_aside(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(ReturnPointStore(self.path).get("F1"), [])
        self.assertEqual(len(glob.glob(self.path + ".bad-*")), 1)
        self.assertFalse(os.path.exists(self.path))

    def test_broken_file_that_cannot_be_set_aside_is_never_overwritten(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        before = snapshot(self.path)
        st = ReturnPointStore(self.path)
        with mock.patch("os.replace", side_effect=PermissionError):
            with self.assertRaises(userfile.FileBusy):
                st.add("F1", "New")
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["return_points.json"])

    def test_busy_file_untouched_and_nothing_written(self):
        st = ReturnPointStore(self.path)
        st.add("F1", "Keep")
        before = snapshot(self.path)
        fresh = ReturnPointStore(self.path)
        with busy(self.path):
            with self.assertRaises(userfile.FileBusy):
                fresh.get("F1")
            with self.assertRaises(userfile.FileBusy):
                fresh.add("F1", "New")
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["return_points.json"], "no .tmp, no .bad")
        self.assertEqual([p["name"] for p in fresh.get("F1")], ["Keep"], "nothing was cached as empty")

    def test_build_distances(self):
        out = returnpoints.build([{"name": "P", "pos": [3.0, 4.0, 0.0]}, {"name": "Q", "pos": None}],
                                 dict(PAUSED, center=[0, 0, 0], radius=10.0), [0, 0, 6], {"system": "C", "pos": [3, 4, 12]})
        self.assertEqual((out["points"][0]["dist_you"], out["points"][0]["dist_carrier"]), (7.8, 12.0))
        self.assertIsNone(out["points"][1]["dist_you"], "unknown position: no distance")
        self.assertEqual((out["paused"]["dist_you"], out["paused"]["inside"]), (6.0, True))
        self.assertEqual(out["carrier"], {"system": "C"})
        self.assertIsNone(returnpoints.build([], None, None, None)["carrier"], "no carrier: no jump plan button")


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")      # the points go next to it
        cls.cfg.lan, cls.cfg.token = False, ""
        lt = LiveTracker(cls.tmp)
        lt.feed({"timestamp": "2026-12-06T10:00:00Z", "event": "FSDJump", "StarSystem": fx.NEXT,
                 "SystemAddress": fx.NEXT_ID, "StarPos": [103.0, -20.0, 54.0], "JumpDist": 5.0,
                 "FuelUsed": 1.0, "FuelLevel": 30.0})
        cls.app = App(cls.cfg, live=lt, db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _post(self, body, page=True):
        h = {"Content-Type": "application/json"}
        if page:
            h["X-FIS-Settings"] = "1"
        req = urllib.request.Request(self.base + "/api/returnpoints", data=json.dumps(body).encode(),
                                     headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return json.loads(r.read())

    def _pause(self, value):
        cx = sqlite3.connect(self.db_path)
        cx.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('sphere_paused', ?)", (value,))
        cx.commit()
        cx.close()

    def test_remember_and_forget(self):
        self.assertEqual(self._post({"action": "add", "name": fx.SYS}, page=False)[0], 403)
        self.assertFalse(os.path.exists(self.app.return_points.path), "nothing written when refused")
        self.assertEqual(self._post({"action": "fly", "name": fx.SYS})[0], 400)
        self.assertEqual(self._post({"action": "add", "name": ""})[0], 400)
        code, out = self._post({"action": "add", "name": fx.SYS, "note": "bio later"})
        self.assertEqual(code, 200)
        p = out["points"][0]
        self.assertEqual((p["name"], p["id64"], p["pos"], p["note"]), (fx.SYS, fx.SYS_ID, [100.0, -20.0, 50.0], "bio later"),
                         "id64 and position from the plugin database")
        self.assertEqual(p["dist_you"], 5.0, "5 ly from where you are")
        code, out = self._post({"action": "remove", "name": fx.SYS, "id64": fx.SYS_ID})
        self.assertEqual((code, out["points"]), (200, []))
        self.assertEqual(self._get("/api/returnpoints")["points"], [])

    def test_busy_file_answers_503_and_stays_untouched(self):
        self.assertEqual(self._post({"action": "add", "name": fx.SYS})[0], 200)
        path = self.app.return_points.path
        try:
            before = snapshot(path)
            self.app.return_points._data = None              # as after a restart
            with busy(path):
                with self.assertRaises(urllib.error.HTTPError) as got:
                    self._get("/api/returnpoints")
                got.exception.close()
                self.assertEqual(got.exception.code, 503)
                self.assertEqual(self._post({"action": "add", "name": "Other"})[0], 503)
            self.assertEqual(snapshot(path), before)
            self.assertEqual(len(self._get("/api/returnpoints")["points"]), 1)
        finally:
            os.remove(path)                                  # the next test starts without a file
            self.app.return_points._data = None

    def test_paused_sphere_and_briefing_hint(self):
        self._pause("")
        self.assertIsNone(self._get("/api/returnpoints")["paused"])
        self.assertIsNone(self._get("/api/briefing")["sphere_paused"])
        self._pause(json.dumps(dict(PAUSED, returned_at=1796600000.0, returned_via="carrier")))
        sp = self._get("/api/returnpoints")["paused"]
        self.assertEqual((sp["label"], sp["radius"], sp["returned_via"], sp["inside"]), (fx.SYS, 50.0, "carrier", True))
        self.assertEqual(self._get("/api/briefing")["sphere_paused"]["returned_via"], "carrier")
        self._pause("{broken")
        self.assertIsNone(self._get("/api/returnpoints")["paused"], "an unreadable key is no pause")
        self._pause("")


class TestPage(unittest.TestCase):
    """The page side: GALAXY, BRIEFING and SYSTEM use the one module; the
    page only plans and posts with the settings header; texts in German."""
    WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

    def _read(self, *parts):
        with open(os.path.join(self.WEB, *parts), encoding="utf-8") as fh:
            return fh.read()

    def test_views_use_the_module(self):
        js = self._read("js", "views", "returnpoints.js")
        for sig in ("export async function loadReturnPoints(", "export function rememberButton(",
                    "export function pausedHint(", "export function returnFrame("):
            self.assertIn(sig, js)
        self.assertIn('getJSON("/api/returnpoints")', js)
        self.assertIn('postJSON("/api/returnpoints"', js)
        self.assertIn('handOver({ id64: id64 || null, name }); ctx.show("carrier");', js,
                      "the jump plan is the JUMP PLAN's own planning, nothing goes to the game")
        self.assertIn("if (rp.carrier)", js, "no carrier: no jump plan button")
        self.assertIn("returnFrame(gctx", self._read("js", "views", "galaxy.js"))
        self.assertIn("returnRow(b, here, tg)", self._read("js", "views", "briefing.js"))
        self.assertIn("rememberButton(rpName, sys.id64)", self._read("js", "views", "tactical.js"))

    def test_posts_carry_the_settings_header(self):
        api = self._read("js", "api.js")
        self.assertRegex(api, r"export async function postJSON[\s\S]{0,400}X-FIS-Settings")

    def test_german(self):
        i18n = self._read("js", "i18n.js")
        for en, de in (("RETURN POINTS", "RÜCKKEHRPUNKTE"), ("Carrier jump plan to here", "Träger-Sprungplan hierhin"),
                       ("Remove", "Entfernen")):
            self.assertIn('"%s": "%s"' % (en, de), i18n)


if __name__ == "__main__":
    unittest.main()
