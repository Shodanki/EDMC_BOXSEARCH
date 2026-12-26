# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WF4 (5.2.0, user 05.12.2026): own permit marks in the FIS - one click in
GALAXY marks "the galaxy map shows permit here" for a system or its sector
(FIS/permit_marks.json, the FIS page only), undo with one click, a real
permit (EDDiscovery) is refused; NEXT HOP puts a marked hop beyond the NAV
panel last; the list as text for a bug report. WF4b: the same mark from
the BRIEFING, "Report as permit locked", for the target just selected -
never the current system (you are in it, so it is not locked)."""

import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import hopvalue, nexthop
from fis.live import LiveTracker
from fis.server import App, make_server
from tests.test_api import _Base

COL = "Col 132 Sector QS-I b10-3"


class TestRank(unittest.TestCase):
    def _rows(self):
        return [{"name": COL, "ly": 30.0, "odds": {"p": 40}, "_pos": None},
                {"name": "Col 132 Sector QS-I b10-4", "ly": 12.0, "odds": {"p": 30}, "_pos": None},
                {"name": "Synuefe AB-C d13", "ly": 35.0, "odds": {"p": 10}, "_pos": None}]

    def test_marked_beyond_the_panel_goes_last(self):
        marked = {COL: "system", "Col 132 Sector QS-I b10-4": "sector"}
        rows = self._rows()
        hopvalue.rank(rows, pg=None, model=None, region_of=None, here=(0, 0, 0), rng=45.0, panel=20.0,
                      wide=[], done=set(), sw=[], marked=lambda n, i=None: marked.get(n))
        self.assertEqual([h["name"] for h in rows], ["Col 132 Sector QS-I b10-4", "Synuefe AB-C d13", COL])
        self.assertEqual((rows[0]["permit_mark"], rows[0]["beyond_panel"]), ("sector", False))   # in the panel
        self.assertEqual((rows[2]["permit_mark"], rows[2]["beyond_panel"]), ("system", True))
        self.assertIsNone(rows[1]["permit_mark"])

    def test_without_marks_as_before(self):
        rows = self._rows()
        hopvalue.rank(rows, pg=None, model=None, region_of=None, here=(0, 0, 0), rng=45.0, panel=20.0,
                      wide=[], done=set(), sw=[])
        self.assertEqual(rows[0]["name"], COL)
        self.assertFalse(any(h["beyond_panel"] for h in rows))

    def test_best_never_a_hop_beyond_the_panel(self):
        self.assertIsNone(nexthop._best([{"name": COL, "value": .5, "beyond_panel": True}]))


class TestPage(unittest.TestCase):
    def test_galaxy_and_reasons(self):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "views", "galaxy.js"), encoding="utf-8") as fh:
            g = fh.read()
        with open(os.path.join(web, "views", "briefing.js"), encoding="utf-8") as fh:
            b = fh.read()
        self.assertIn('"/api/permitmarks"', g)
        self.assertIn("permitMark(s.n, s.id)", g, "the map shades marked systems")
        self.assertIn("Own permit mark here - switch WAYFINDER on?", g, "the hint")
        self.assertIn("copyText(pm.text", g, "the list copied - nothing sent")
        self.assertIn("h.beyond_panel", b, "NEXT HOP says why")
        self.assertIn('t("Report as permit locked")', b, "WF4b: the BRIEFING's button")
        self.assertIn("permitRow(b.permit_mark, ctx)", b, "with a target")
        self.assertNotIn("permitRow(b && b.permit_mark, ctx)", b, "without a target: nothing (never the current system)")
        self.assertIn("focus.id === data.you.id", g, "GALAXY never offers the system you are in")
        self.assertNotIn("fetch(", b[b.index("function permitRow"):b.index("// WF2 (5.2.0)")], "only the local store")


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")      # the marks go next to it
        cls.cfg.lan, cls.cfg.token = False, ""
        lt = LiveTracker(cls.tmp)
        lt.feed({"timestamp": "2026-12-05T10:00:00Z", "event": "FSDJump", "StarSystem": COL, "SystemAddress": 1234,
                 "StarPos": [1458.69, 9.59, -991.25], "JumpDist": 12.0, "FuelUsed": 1.0, "FuelLevel": 30.0})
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
        req = urllib.request.Request(self.base + "/api/permitmarks", data=json.dumps(body).encode(),
                                     headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def test_busy_file_is_503(self):
        """Review 20.12.2026: a marks file that is busy right now is a 503, nothing written."""
        pm = self.model.plugin().permitmarks
        with mock.patch.object(pm, "add", side_effect=pm.FileBusy("permit_marks.json")):
            code, _ = self._post({"action": "add", "scope": "system", "name": "Busy Sys", "id64": 5})
        self.assertEqual(code, 503)

    def test_mark_undo_and_real_permits(self):
        real = mock.Mock()
        real.permits.return_value = {999}
        with mock.patch.object(self.app, "edd_stars", return_value=real):
            self.assertEqual(self._post({"action": "add", "scope": "system", "name": COL}, page=False)[0], 403)
            self.assertFalse(os.path.exists(self.app.permit_path))
            self.assertEqual(self._post({"action": "add", "scope": "system", "name": "Real", "id64": 999})[0], 409)
            self.assertEqual(self._post({"action": "add", "scope": "moon", "name": COL})[0], 400)
            self.assertEqual(self._post({"action": "add", "scope": "sector", "name": "Sol"})[0], 400)
            code, out = self._post({"action": "add", "scope": "sector", "name": COL, "id64": 1234})
            self.assertEqual((code, out["marks"][0]["sector"]), (200, "Col 132 Sector"))
            self.assertIn("sector Col 132 Sector", out["text"])
            self.assertIsNotNone(self.app.permit_marked(), "NEXT HOP gets the marks")
            self.assertEqual(self.app.permit_marked()("Col 132 Sector ZZ-Y a1"), "sector")
            code, out = self._post({"action": "remove", "name": "Col 132 Sector ZZ-Y a1"})
            self.assertEqual((code, out["marks"], out["text"]), (200, [], ""))
            self.assertIsNone(self.app.permit_marked())
            # audit addendum 05.12.: NaN / Infinity never get into the file (strict JSON for the page)
            req = urllib.request.Request(self.base + "/api/permitmarks", method="POST",
                                         data=b'{"action": "add", "scope": "system", "name": "X", "pos": [NaN, 1, Infinity]}',
                                         headers={"Content-Type": "application/json", "X-FIS-Settings": "1"})
            with urllib.request.urlopen(req, timeout=5) as r:
                body = r.read().decode("utf-8")
            self.assertNotIn("NaN", body)
            self.assertIsNone(json.loads(body)["marks"][0]["pos"])
            with open(self.app.permit_path, encoding="utf-8") as fh:
                json.loads(fh.read(), parse_constant=lambda c: self.fail("not strict JSON: " + c))
            self._post({"action": "remove", "name": "X"})
        with urllib.request.urlopen(self.base + "/api/permitmarks", timeout=5) as r:
            self.assertEqual(json.loads(r.read())["marks"], [])

    def _briefing(self):
        with urllib.request.urlopen(self.base + "/api/briefing", timeout=10) as r:
            return json.loads(r.read())["permit_mark"]

    def test_report_from_the_briefing(self):
        self.assertIsNone(self._briefing(), "the current system is never offered - you are in it")
        self.app.live.feed({"timestamp": "2026-12-05T10:01:00Z", "event": "FSDTarget", "Name": COL,
                            "SystemAddress": 1234, "StarClass": "M"})
        self.assertIsNone(self._briefing(), "not even as the target")
        self.app.live.feed({"timestamp": "2026-12-05T10:02:00Z", "event": "FSDTarget", "Name": "Col 132 Sector QS-I b10-4",
                            "SystemAddress": 5678, "StarClass": "M"})
        p = self._briefing()
        self.assertEqual((p["name"], p["mark"], p["real"]), ("Col 132 Sector QS-I b10-4", None, False))
        code, _ = self._post({"action": "add", "scope": "system", "name": p["name"], "id64": p["id64"]})
        self.assertEqual(code, 200)
        self.assertEqual(self._briefing()["mark"], "system", "the BRIEFING shows the mark")
        self._post({"action": "remove", "name": p["name"], "id64": p["id64"]})
        self.assertIsNone(self._briefing()["mark"], "undo")
        real = mock.Mock()
        real.permits.return_value = {5678}
        with mock.patch.object(self.app, "edd_stars", return_value=real):
            self.assertTrue(self._briefing()["real"], "a real permit is named, not offered")

    def test_the_plugin_database_stays_untouched(self):
        import sqlite3
        cx = sqlite3.connect(self.db_path)
        try:
            n = cx.execute("SELECT COUNT(*) FROM meta WHERE k LIKE 'permit%'").fetchone()[0]
        finally:
            cx.close()
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
