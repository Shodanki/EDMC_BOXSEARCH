# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WF3 (5.2.0, user 05.12.2026): the WAYFINDER switch, FIS side - off by
default, switched only in GALAXY (POST /api/wayfinder, the FIS page only),
one entry per commander in FIS/wayfinder_mode.json; off by hand or by
itself at the goal (arrival; "out of the region": a plotted route), with
the note "reached"; picks without a route are only "blocked"."""

import glob
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import userfile
from fis import wayfindmode as wm
from fis.live import LiveTracker
from fis.server import App, make_server
from tests.test_api import _Base
from tests.test_userfile import busy, snapshot

GOAL = {"kind": "system", "name": "Demo Goal", "id64": 4242, "pos": [1.0, 2.0, 3.0]}


def _live(system=None, unrouted=0, route_ts=None):
    return {"system": system or {"name": "Here", "id64": 1}, "unrouted": unrouted, "route_ts": route_ts}


class FakeDB:
    def __init__(self, meta=None, rows=None):
        self.meta = meta or {}
        self.rows = rows or {}

    def has_table(self, name):
        return name == "meta"

    def query(self, sql, args):
        v = self.meta.get(args[0])
        return [{"v": v}] if v is not None else []

    def system_by_id64(self, id64):
        return self.rows.get(id64)

    def system_by_name(self, name):
        return next((r for r in self.rows.values() if r["name"].lower() == name.lower()), None)


class TestFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, wm.FILE_NAME)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_off(self):
        st = wm.state(self.path, "Cmdr A", _live())
        self.assertEqual((st["active"], st["note"], st["blocked"]), (False, None, False))
        self.assertFalse(os.path.exists(self.path))                          # reading writes nothing

    def test_write_keeps_the_other_commanders(self):
        wm.write(self.path, "Cmdr B", True, GOAL, now=50.0)
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        wm.write(self.path, "Cmdr A", False, now=200.0)
        with open(self.path, encoding="utf-8") as fh:
            got = json.load(fh)["cmdrs"]
        self.assertTrue(got["Cmdr B"]["active"])
        self.assertEqual((got["Cmdr A"]["active"], got["Cmdr A"]["off_reason"], got["Cmdr A"]["goal"]["name"]),
                         (False, "manual", "Demo Goal"))
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_busy_file_is_not_saved_over(self):
        """Audit 5.6 S-1: a file that cannot be read now is left alone - the
        switch is refused (FileBusy, the server answers 503), never written
        with only this commander in it."""
        wm.write(self.path, "Cmdr B", True, GOAL, now=50.0)
        before = snapshot(self.path)
        with busy(self.path):
            with self.assertRaises(userfile.FileBusy):
                wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        self.assertEqual(snapshot(self.path), before)

    def test_reached_while_busy_keeps_the_file(self):
        """The auto-off at the goal while the file cannot be written: the
        state still says off, the file stays as it was."""
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        before = snapshot(self.path)
        here = _live(system={"name": "Demo Goal", "id64": 4242})
        real_open = open
        calls = []

        def second_read_busy(file, *a, **kw):   # state() reads, then write() finds the file busy
            if os.path.abspath(str(file)) == os.path.abspath(self.path):
                calls.append(1)
                if len(calls) > 1:
                    raise PermissionError("locked")
            return real_open(file, *a, **kw)
        with mock.patch("builtins.open", side_effect=second_read_busy):
            st = wm.state(self.path, "Cmdr A", here, now=200.0)
        self.assertEqual((st["active"], st["note"]), (False, "reached"))
        self.assertEqual(snapshot(self.path), before)

    def test_broken_file_is_set_aside(self):
        """Audit 5.6 S-1: a broken file is kept as .bad-<UTC>, then written anew."""
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write('{"version": 1, "cmdrs": {"Cmdr B": {"active": tr')       # cut off
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        bad = glob.glob(self.path + ".bad-*")
        self.assertEqual(len(bad), 1)
        with open(bad[0], encoding="utf-8") as fh:
            self.assertEqual(fh.read(), '{"version": 1, "cmdrs": {"Cmdr B": {"active": tr')
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(list(json.load(fh)["cmdrs"]), ["Cmdr A"])
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"cmdrs": ["wrong"]}, fh)                               # wrong layout
        wm.write(self.path, "Cmdr A", False, now=200.0)
        self.assertEqual(len(glob.glob(self.path + ".bad-*")), 2, "the earlier .bad file is kept")

    def test_manual_off_has_no_note(self):
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        self.assertTrue(wm.state(self.path, "Cmdr A", _live(), now=110.0)["active"])
        wm.write(self.path, "Cmdr A", False, now=120.0)
        st = wm.state(self.path, "Cmdr A", _live(), now=130.0)
        self.assertEqual((st["active"], st["note"]), (False, None))

    def test_auto_off_on_arrival(self):
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        self.assertTrue(wm.state(self.path, "Cmdr A", _live({"name": "Demo Goal", "id64": 9}), now=110.0)["active"],
                        "the same name, another id64: not there")
        st = wm.state(self.path, "Cmdr A", _live({"name": "x", "id64": 4242}), now=120.0)
        self.assertEqual((st["active"], st["note"]), (False, "reached"))
        self.assertEqual(wm._entry(self.path, "Cmdr A")["off_reason"], "reached")   # the file agrees
        st = wm.state(self.path, "Cmdr A", _live(), now=120.0 + wm.NOTE_S + 1)
        self.assertEqual((st["active"], st["note"]), (False, None))                # the note goes after a while

    def test_auto_off_out_of_the_region(self):
        wm.write(self.path, "Cmdr A", True, {"kind": "region"}, now=100.0)
        self.assertTrue(wm.state(self.path, "Cmdr A", _live(route_ts=90.0), now=110.0)["active"],
                        "a route from before the switch does not count")
        st = wm.state(self.path, "Cmdr A", _live(route_ts=105.0), now=110.0)
        self.assertEqual((st["active"], st["note"]), (False, "reached"))

    def test_auto_off_by_the_plugins_record(self):
        wm.write(self.path, "Cmdr A", True, GOAL, now=100.0)
        db = FakeDB({"wayfinder_reached": json.dumps({"Cmdr A": 150.0})})
        self.assertFalse(wm.state(self.path, "Cmdr A", _live(), db, now=160.0)["active"])
        wm.write(self.path, "Cmdr A", True, GOAL, now=200.0)                     # switched on again later
        self.assertTrue(wm.state(self.path, "Cmdr A", _live(), db, now=210.0)["active"])

    def test_blocked_is_only_a_hint(self):
        st = wm.state(self.path, "Cmdr A", _live(unrouted=3))
        self.assertEqual((st["active"], st["blocked"]), (False, True))
        self.assertFalse(wm.blocked(_live(unrouted=1)))

    def test_offer(self):
        """5.4: BRIEFING offers the switch once a pick got no route, or the
        system is marked by hand - never while it is on."""
        self.assertIs(wm.offer({"unrouted": 0}, False, False), False)
        self.assertIs(wm.offer({"unrouted": 1}, False, False), True)
        self.assertIs(wm.offer({}, False, True), True)
        self.assertIs(wm.offer(None, False, False), False)
        self.assertIs(wm.offer({"unrouted": 3}, True, False), False)
        self.assertIs(wm.offer({}, True, True), False)

    def test_goal_from(self):
        self.assertEqual(wm.goal_from({"kind": "planet"}), {"error": "kind"})
        self.assertEqual(wm.goal_from("x"), {"error": "kind"})
        self.assertEqual(wm.goal_from({"kind": "system"}), {"error": "no system"})
        self.assertEqual(wm.goal_from({"kind": "region", "name": "ignored"})["name"], None)
        g = wm.goal_from({"kind": "system", "name": "Demo Goal", "pos": [1, "nan", 3]})
        self.assertIsNone(g["pos"])                                               # not finite: dropped
        db = FakeDB(rows={4242: {"id64": 4242, "name": "Demo Goal", "x": 1.0, "y": 2.0, "z": 3.0}})
        g = wm.goal_from({"kind": "carrier", "name": "demo goal"}, db)
        self.assertEqual((g["kind"], g["id64"], g["pos"]), ("carrier", 4242, [1.0, 2.0, 3.0]))
        g = wm.goal_from({"kind": "system", "id64": "4242"}, db)
        self.assertEqual((g["name"], g["pos"]), ("Demo Goal", [1.0, 2.0, 3.0]))
        self.assertEqual(len(wm.goal_from({"kind": "system", "name": "x" * 200})["name"]), 80)


class TestPage(unittest.TestCase):
    def test_header_follows_the_switch(self):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
        with open(os.path.join(web, "js", "views", "galaxy.js"), encoding="utf-8") as fh:
            g = fh.read()
        with open(os.path.join(web, "css", "fis.css"), encoding="utf-8") as fh:
            css = fh.read()
        sw = g[g.index("async function setWayfinder"):g.index("function focusGoal")]
        self.assertIn('gctx.refresh("ship")', sw, "the header shows the switch at once")
        self.assertIn(".sb-cell[hidden] { display: none; }", css, "a hidden header cell takes no room")

    def test_marked_experimental(self):
        """User 05.12.: WAYFINDER is an experimental feature - said in GALAXY,
        the BRIEFING, the header, with the tooltip, in EN and DE, and in the
        READMEs."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = os.path.join(root, "web", "js")
        read = lambda *p: open(os.path.join(*p), encoding="utf-8").read()  # noqa: E731
        tip = "experimental - relies on the cockpit NAV panel; galaxy map blocked regions"
        for f in (("views", "galaxy.js"), ("views", "briefing.js"), ("app.js",)):
            src = read(js, *f)
            self.assertIn('t("WAYFINDER (experimental)")', src, f)
            self.assertTrue(tip in src or "WAY_TIP" in src, f)
        i18n = read(js, "i18n.js")
        self.assertIn('"WAYFINDER (experimental)": "WAYFINDER (experimentell)"', i18n)
        self.assertIn('"%s": "experimentell' % tip, i18n)
        self.assertIn("WAYFINDER (experimental)", read(root, "README.md"))
        self.assertIn("WAYFINDER (experimental)", read(os.path.dirname(root), "README.md"))


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.ini_path = os.path.join(cls.tmp, "fis.ini")      # the switch goes next to it
        cls.cfg.lan, cls.cfg.token = False, ""
        lt = LiveTracker(cls.tmp)
        lt.feed({"timestamp": "2026-12-05T10:00:00Z", "event": "FSDJump", "StarSystem": "Here",
                 "SystemAddress": 77, "StarPos": [1458.69, 9.59, -991.25], "JumpDist": 12.0,
                 "FuelUsed": 1.0, "FuelLevel": 30.0})
        cls.live = lt
        cls.app = App(cls.cfg, live=lt, db=cls.db)
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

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

    def _get(self):
        with urllib.request.urlopen(self.base + "/api/wayfinder", timeout=5) as r:
            return json.loads(r.read())

    def test_switch_on_off_and_at_the_goal(self):
        page = {"X-FIS-Settings": "1"}
        self.assertFalse(self._get()["active"], "off by default")
        self.assertEqual(self._switch({"action": "on", "goal": GOAL})[0], 403)          # not the FIS page
        self.assertFalse(os.path.exists(self.app.wayfinder_path))
        self.assertEqual(self._switch({"action": "on", "goal": {"kind": "moon"}}, page)[0], 400)
        self.assertEqual(self._switch({"action": "toggle"}, page)[0], 400)
        code, st = self._switch({"action": "on", "goal": GOAL}, page)
        self.assertEqual((code, st["active"], st["goal"]["name"]), (200, True, "Demo Goal"))
        self.assertTrue(self.app.live_state()["wayfinder"]["active"], "in the live state (header, views)")
        code, st = self._switch({"action": "off"}, page)
        self.assertEqual((code, st["active"], st["note"]), (200, False, None))          # by hand: no note
        self._switch({"action": "on", "goal": GOAL}, page)
        self.live.feed({"timestamp": "2026-12-05T10:10:00Z", "event": "FSDJump", "StarSystem": "Demo Goal",
                        "SystemAddress": 4242, "StarPos": [1.0, 2.0, 3.0], "JumpDist": 10.0,
                        "FuelUsed": 1.0, "FuelLevel": 29.0})
        st = self._get()
        self.assertEqual((st["active"], st["note"]), (False, "reached"))               # auto-off at the goal

    def _briefing(self):
        with urllib.request.urlopen(self.base + "/api/briefing", timeout=5) as r:
            return json.loads(r.read())

    def test_briefing_offers_the_switch(self):
        page = {"X-FIS-Settings": "1"}
        self._switch({"action": "off"}, page)
        self.live.feed({"timestamp": "2026-12-05T11:00:00Z", "event": "FSDTarget", "Name": "Target One",
                        "SystemAddress": 555, "StarClass": "K", "RemainingJumpsInRoute": 1})
        b = self._briefing()
        self.assertIs(b["wayfinder_offer"], True)
        self.assertFalse((b.get("wayfinder") or {}).get("active"))
        code, st = self._switch({"action": "on", "goal": {"kind": "region"}}, page)
        self.assertEqual((code, st["active"]), (200, True))
        b = self._briefing()
        self.assertIs(b["wayfinder"]["active"], True)
        self.assertIs(b["wayfinder_offer"], False)
        with open(self.app.wayfinder_path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertTrue(self.app.wayfinder_path.startswith(self.tmp), "the temp FIS dir, never the real one")
        self.assertEqual([e["goal"]["kind"] for e in saved["cmdrs"].values()], ["region"])
        self._switch({"action": "off"}, page)
        self.assertIs(self._briefing()["wayfinder_offer"], True)
        os.remove(self.app.wayfinder_path)           # the next test starts from "no file"

    def test_busy_file_answers_503(self):
        """Audit 5.6 S-1: POST /api/wayfinder while the file cannot be read:
        503, the file byte for byte as it was."""
        page = {"X-FIS-Settings": "1"}
        self.addCleanup(lambda: os.path.exists(self.app.wayfinder_path) and os.remove(self.app.wayfinder_path))
        self.assertEqual(self._switch({"action": "on", "goal": {"kind": "region"}}, page)[0], 200)
        before = snapshot(self.app.wayfinder_path)
        with busy(self.app.wayfinder_path):
            self.assertEqual(self._switch({"action": "off"}, page)[0], 503)
        self.assertEqual(snapshot(self.app.wayfinder_path), before)
        self.assertEqual(self._switch({"action": "off"}, page)[0], 200)


class TestBriefingButtons(unittest.TestCase):
    def test_briefing_buttons(self):
        """The BRIEFING button posts the region goal and the active row has Deactivate."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "views", "briefing.js"), encoding="utf-8") as fh:
            src = fh.read()
        i = src.index("function wayfinderSwitch")
        fn = src[i:src.index("// LN3 (5.2.0): why a hop is worth it", i)]
        self.assertIn('{ action: "on", goal: { kind: "region" } }', fn)
        self.assertIn('t("Activate Wayfinder navigation → {n}", { n: t("out of the region") })', fn)
        self.assertIn('postJSON("/api/wayfinder", body)', fn)
        self.assertIn('t("Deactivate Wayfinder navigation")', fn)
        self.assertIn('{ action: "off" }', fn)
        self.assertIn('ctx.refresh("briefing")', fn)
        self.assertIn('ctx.refresh("ship")', fn)
        self.assertIn('failText(e, "not sent: {e}")', fn)
        self.assertIn("wayfinderRow(b.wayfinder, b.wayfinder_offer, ctx)", src)


if __name__ == "__main__":
    unittest.main()
