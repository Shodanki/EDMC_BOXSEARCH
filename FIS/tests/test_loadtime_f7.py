# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F7 (5.4): STATISTICS' last numbers while the new ones are built.

* Stale while rebuilding: when the cached part is of an older state of the
  same commander, the answer is that part with the live parts of now,
  marked ``"stale": true`` - the answer the old state had, the live parts
  current - and exactly one background rebuild runs, which publishes
  ``scan`` (source "statistics"); then the answer is a fresh FIS's.
* The saved last answer (FIS/stats_last.json): written after a complete
  answer, never while the archive loads; read while the archive loads (the
  F2 gate) or while the first build runs, marked stale and saved; ignored
  when broken, of another shape, commander or version, or too large.
* The file is a user file: git ignores it, the manifest never lists it.
* The "updating" mark in English and German (Node)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from fis import __version__, statslast
from fis.data import Database
from fis.server import App, Handler
from fis.statslast import StatsLastStore

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg
from tests.test_loadtime_f4 import FID, T0
from tests.test_loadtime_f6 import JOURNAL, JUMP, _StatsApp, append, dump

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _Live(Handler):
    """A request's handler without a socket (F7's own path: SYNC_BUILD off)."""

    def __init__(self, app):
        self.app = app
        self.client_address = ("127.0.0.1", 0)
        self.headers = {}
        self.out = None

    def _json(self, obj, code=200):
        self.out = obj

    def _error(self, code, msg):
        self.out = {"error": msg, "code": code}


class _Sync(_Live):
    SYNC_BUILD = True


def ask(app, cls=_Live, **qs):
    h = cls(app)
    h._api("/api/statistics", {k: [str(v)] for k, v in qs.items()})
    return h.out


def plain(out):
    """The answer without F7's marks (and the final review's stale_base)."""
    return {k: v for k, v in out.items() if k not in ("stale", "saved", "stale_base")}


def hourly(out):
    """The answer with RECORDS' build time left out: the journal parts are
    kept for the hour (OP3), so a FIS started later has a later one."""
    atlas = out.get("atlas")
    return dict(out, atlas=dict(atlas, generated=None)) if isinstance(atlas, dict) else out


class _F7App(_StatsApp):
    """The F6 FIS (October sessions, own carrier ...) with the legal state
    under the test's hand and the hub's events recorded."""

    def setUp(self):
        super().setUp()
        self.extra = {}
        real = self.app.live_state

        def live():
            out = real()
            out["status"] = dict(out.get("status") or {}, **self.extra)
            return out
        p = mock.patch.object(self.app, "live_state", live)
        p.start()
        self.addCleanup(p.stop)
        self.events = []
        self.published = threading.Event()
        real_pub = self.app.hub.publish

        def publish(kind, data):
            self.events.append((kind, dict(data)))
            if kind == "scan" and data.get("source") == "statistics":
                self.published.set()
            return real_pub(kind, data)
        p = mock.patch.object(self.app.hub, "publish", publish)
        p.start()
        self.addCleanup(p.stop)
        for days in (None, 30):                 # settled: the first builds may touch the database file
            for _ in range(2):
                ask(self.app, _Sync, **({"days": days} if days else {}))

    def gated_builds(self):
        """Handler._statistics counted, held until ``gate`` is set."""
        real = Handler._statistics
        self.gate = threading.Event()
        self.built = []

        def held(this, *a, **k):
            self.built.append(threading.current_thread().name)
            assert self.gate.wait(30), "the gate was never opened"
            return real(this, *a, **k)
        p = mock.patch.object(Handler, "_statistics", held)
        p.start()
        self.addCleanup(p.stop)

    def wait_started(self, n=1):
        deadline = time.time() + 30
        while len(self.built) < n and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(self.built), n)

    def wait_rebuilt(self):
        self.assertTrue(self.published.wait(30), "no scan event after the rebuild")
        deadline = time.time() + 30
        while self.app._rebuilding and time.time() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.app._rebuilding)

    def fresh_fis(self, days):
        """The answer of a FIS started now on the same folder (built in the request)."""
        app = App(self.app.cfg, live=fed_tracker(self.tmp), db=Database(self.app.cfg.db_path))
        app.archive.refresh(force=True)
        app.archive.ready()
        for name, fn in (("kepler_check", lambda *a, **k: self.kepler), ("orbit_check", lambda *a, **k: self.orbit)):
            setattr(app, name, fn)
        real = app.live_state

        def live():
            out = real()
            out["status"] = dict(out.get("status") or {}, **self.extra)
            return out
        app.live_state = live
        qs = {"days": days} if days else {}
        return ask(app, _Sync, **qs)


class StaleTest(_F7App):
    def test_fresh_answer_unchanged(self):
        """The same state: the answer F6 gave (no mark, no rebuild)."""
        for days in (None, 30):
            qs = {"days": days} if days else {}
            self.assertEqual(dump(ask(self.app, **qs)), dump(self.old(days)))
        self.assertEqual(self.app._rebuilding, set())

    def test_clock_past_the_cut_answers_the_old_part(self):
        """The 30-day cut passes an archive time: the answer is the one at
        T0 with today's legal state, marked stale; one rebuild; then the
        answer is a fresh FIS's."""
        self.now = T0
        before = ask(self.app, days=30)
        self.assertNotIn("stale", before)
        self.gated_builds()
        self.now, self.extra = T0 + 31, {"legal": "Wanted"}
        first = ask(self.app, days=30)
        self.wait_started()                           # the rebuild runs (held) ...
        second = ask(self.app, days=30)               # ... and no second one starts
        for out in (first, second):
            self.assertIs(out["stale"], True)
            self.assertNotIn("saved", out)
            self.assertEqual(out["crime"]["live"]["legal"], "Wanted", "the live parts are today's")
            want = dict(before, crime=dict(before["crime"], live=out["crime"]["live"]))
            self.assertEqual(dump(plain(out)), dump(want), "the old state's answer")
        self.gate.set()
        self.wait_rebuilt()
        self.assertEqual(len(self.built), 1, "exactly one rebuild")
        self.assertTrue(all(n == "fis-rebuild" for n in self.built), "never on the request's thread")
        self.assertEqual(len([e for e in self.events if e[0] == "scan" and e[1].get("source") == "statistics"]), 1)
        after = ask(self.app, days=30)
        self.assertNotIn("stale", after)
        self.assertEqual(dump(after), dump(self.old(30)))
        self.assertEqual(dump(hourly(after)), dump(hourly(self.fresh_fis(30))))
        self.assertNotEqual(after["since_ts"], before["since_ts"])

    def test_new_journal_line_answers_the_old_part(self):
        """A new jump: the cached part of the old state with the journal
        parts of now, marked stale; after the rebuild a fresh FIS's."""
        before = ask(self.app)
        append(self.tmp, JOURNAL, JUMP)
        self.app.archive.refresh(force=True)
        self.gated_builds()
        out = ask(self.app)
        self.assertIs(out["stale"], True)
        for k in ("ranks", "series", "sessions", "systime", "count", "derived"):
            self.assertEqual(dump(out.get(k)), dump(before.get(k)), k)
        self.wait_started()                           # started at once, held
        self.gate.set()
        self.wait_rebuilt()
        self.assertEqual(len(self.built), 1)
        after = ask(self.app)
        self.assertNotIn("stale", after)
        self.assertEqual(dump(after), dump(self.old(None)))
        self.assertEqual(dump(hourly(after)), dump(hourly(self.fresh_fis(None))))

    def test_another_commander_builds_in_the_request(self):
        """A cached part of another commander is never shown: miss, built now."""
        with self.app._cache_lock:
            sig, base = self.app._cache["statistics:None"]
            other = (sig[0], (sig[1][0], "SOMEONE", sig[1][2]), sig[2])
            self.app._cache["statistics:None"] = (other, base)
        self.app.stats_last = StatsLastStore(os.path.join(self.tmp, "none.json"), __version__)
        out = ask(self.app)
        self.assertNotIn("stale", out)
        self.assertEqual(dump(out), dump(self.old(None)))
        self.assertEqual(self.app._rebuilding, set())

    def test_warm_up_builds_in_its_thread(self):
        from fis.server import _WarmHandler
        self.assertTrue(_WarmHandler.SYNC_BUILD)
        self.assertFalse(Handler.SYNC_BUILD)

    def test_failed_rebuild_publishes_nothing(self):
        self.now = T0
        ask(self.app, days=30)
        self.now = T0 + 31
        with mock.patch.object(Handler, "_statistics", side_effect=ValueError("broken")), \
                self.assertLogs("fis.server", "ERROR"):
            self.assertIs(ask(self.app, days=30)["stale"], True)
            deadline = time.time() + 30
            while self.app._rebuilding and time.time() < deadline:
                time.sleep(0.01)
        self.assertFalse(self.published.is_set())

    # ---------------------------------------------------------- F7 review
    def idle(self):
        deadline = time.time() + 30
        while self.app._rebuilding and time.time() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.app._rebuilding)

    def cool_down(self, key="statistics:30"):
        """The pause after the last rebuild has passed."""
        with self.app._cache_lock:
            self.app._rebuild_end[key] -= self.app.REBUILD_COOLDOWN_S + 1

    def counted(self):
        real = Handler._statistics
        self.built = []

        def count(this, *a, **k):
            self.built.append(threading.current_thread().name)
            return real(this, *a, **k)
        p = mock.patch.object(Handler, "_statistics", count)
        p.start()
        self.addCleanup(p.stop)

    def test_no_chain_of_rebuilds(self):
        """I1: the rebuild's own scan, then the state moves again (as while
        playing): the page asks and gets the stale part, but no rebuild
        starts until the pause is over - then exactly one."""
        self.assertGreaterEqual(self.app.REBUILD_COOLDOWN_S, 30)
        self.counted()
        self.now = T0 + 31
        self.assertIs(ask(self.app, days=30)["stale"], True)
        self.assertTrue(self.published.wait(30))
        self.idle()
        self.assertEqual(len(self.built), 1)
        for step in range(5):                     # the state moves on every ask
            append(self.tmp, JOURNAL, JUMP.replace("10:01:00", "10:1%d:00" % step))
            self.app.archive.refresh(force=True)
            self.assertIs(ask(self.app, days=30)["stale"], True, step)
        self.idle()
        self.assertEqual(len(self.built), 1, "no rebuild within the pause")
        self.cool_down()
        self.published.clear()
        self.assertIs(ask(self.app, days=30)["stale"], True)
        self.assertTrue(self.published.wait(30))
        self.idle()
        self.assertEqual(len(self.built), 2, "one more after the pause")
        self.assertEqual(dump(ask(self.app, days=30)), dump(self.old(30)))

    def test_failure_tried_once_per_state(self):
        """I2: a failing rebuild is logged once and not tried again at the
        same state - the answer says so and the page stops asking; a new
        state (after the pause) tries once more. 18.12.2026: the failing
        build waits at a gate - on a fast machine (GitHub's Linux runner) it
        failed before the answer was made, which then rightly said failed."""
        self.now = T0 + 31
        gate = threading.Event()
        gate.set()

        def broken(*_a, **_k):
            gate.wait(30)
            raise ValueError("broken")
        with mock.patch.object(Handler, "_statistics", side_effect=broken) as b:
            with self.assertLogs("fis.server", "ERROR") as logs:
                first = ask(self.app, days=30)
                self.idle()
            self.assertIs(first["stale"], True)
            self.assertEqual(len([r for r in logs.records if "rebuild" in r.getMessage()]), 1)
            self.cool_down()
            with mock.patch.object(self.app.hub, "publish") as pub:
                for _ in range(3):
                    again = ask(self.app, days=30)
                    self.assertEqual((again["stale"], again.get("rebuild_failed")), (True, True))
                self.idle()
            self.assertEqual(b.call_count, 1, "not tried again at the same state")
            pub.assert_not_called()
            append(self.tmp, JOURNAL, JUMP)
            self.app.archive.refresh(force=True)
            gate.clear()                          # the new state's build fails only after the answer
            with self.assertLogs("fis.server", "ERROR"):
                self.assertNotIn("rebuild_failed", ask(self.app, days=30))
                gate.set()
                self.idle()
            self.assertEqual(b.call_count, 2, "a new state is tried once")
        self.cool_down()
        self.assertEqual(ask(self.app, days=30).get("rebuild_failed"), True, "the failed state stays failed")
        append(self.tmp, JOURNAL, JUMP.replace("10:01:00", "10:31:00"))     # the build works again, the state moves
        self.app.archive.refresh(force=True)
        ask(self.app, days=30)
        self.assertTrue(self.published.wait(30))
        self.idle()
        self.assertFalse(self.app.rebuild_failed("statistics:30", self.app.statistics_sig(30, self.now)))
        self.assertEqual(dump(ask(self.app, days=30)), dump(self.old(30)))

    def test_thread_start_failure_frees_the_key(self):
        """M3: no thread - the key is not left marked as rebuilding."""
        self.now = T0 + 31
        with mock.patch("threading.Thread.start", side_effect=RuntimeError("no thread")), \
                self.assertLogs("fis.server", "ERROR"):
            self.assertIs(ask(self.app, days=30)["stale"], True)
        self.assertEqual(self.app._rebuilding, set())
        ask(self.app, days=30)
        self.assertTrue(self.published.wait(30), "the next ask rebuilds")
        self.idle()


class SavedTest(_F7App):
    def path(self):
        return os.path.join(self.tmp, statslast.FILE)

    def saved_file(self):
        with open(self.path(), encoding="utf-8") as fh:
            return json.load(fh)

    def loading_app(self):
        """A FIS on the same folder whose start-up scan is announced, not done."""
        app = App(self.app.cfg, live=fed_tracker(self.tmp), db=Database(self.app.cfg.db_path))
        app.archive.begin_scan()
        for name, fn in (("kepler_check", lambda *a, **k: self.kepler), ("orbit_check", lambda *a, **k: self.orbit)):
            setattr(app, name, fn)
        self.assertTrue(app.archive_loading())
        return app

    def test_saved_after_a_complete_answer(self):
        out = ask(self.app, days=30)
        got = self.saved_file()
        self.assertEqual(got["version"], __version__)
        self.assertEqual(set(got["commanders"]), {FID})
        self.assertEqual(dump(got["commanders"][FID]["30"]["answer"]), dump(out))
        self.assertIn("all", got["commanders"][FID], "the set-up's all-time answer too")

    def test_round_trip_while_loading(self):
        out = ask(self.app, days=30)
        app = self.loading_app()
        before = os.path.getmtime(self.path())
        got = ask(app, days=30)
        self.assertIs(got["stale"], True)
        self.assertIs(got["saved"], True)
        self.assertEqual(dump(plain(got)), dump(json.loads(json.dumps(out))))
        self.assertEqual(ask(app, days=7), {"pending": True, "reason": "archive"}, "nothing saved for 7 days")
        self.assertEqual(os.path.getmtime(self.path()), before, "nothing written while loading")
        self.assertFalse(app.save_statistics(30, ("x",), out))
        self.assertEqual(app._rebuilding, set(), "no build while loading")

    def test_nothing_written_while_loading(self):
        os.remove(self.path())
        app = self.loading_app()
        self.assertEqual(ask(app), {"pending": True, "reason": "archive"})
        self.assertFalse(app.save_statistics(None, ("x",), {"ts": 1}))
        self.assertFalse(os.path.exists(self.path()))

    def test_first_build_runs_behind_the_saved_answer(self):
        """Loaded, nothing cached yet: the saved answer, one background build."""
        out = ask(self.app, days=30)
        app = App(self.app.cfg, live=fed_tracker(self.tmp), db=Database(self.app.cfg.db_path))
        app.archive.refresh(force=True)
        app.archive.ready()
        for name, fn in (("kepler_check", lambda *a, **k: self.kepler), ("orbit_check", lambda *a, **k: self.orbit)):
            setattr(app, name, fn)
        done = threading.Event()
        real = app.hub.publish

        def publish(kind, data):
            if data.get("source") == "statistics":
                done.set()
            return real(kind, data)
        app.hub.publish = publish
        self.gated_builds()
        got = ask(app, days=30)
        self.assertEqual((got["stale"], got["saved"]), (True, True))
        self.assertEqual(dump(plain(got)), dump(out))
        self.gate.set()
        self.assertTrue(done.wait(30))
        self.assertEqual(len(self.built), 1)
        self.assertEqual(dump(ask(app, days=30)), dump(out))

    def doctored(self):
        """The saved 30-day answer with old live parts written into the file."""
        ask(self.app, days=30)
        got = self.saved_file()
        ans = got["commanders"][FID]["30"]["answer"]
        ans["learning"]["models"] = {"old": True}
        ans["learning"]["forecast"]["jumps"] = "OLD"
        ans["carrier_money"] = {"frontier": "OLD", "journal": (ans.get("carrier_money") or {}).get("journal")}
        ans["atlas"] = "OLD"
        with open(self.path(), "w", encoding="utf-8") as fh:
            json.dump(got, fh)
        return ans

    def test_saved_after_load_gets_the_live_parts(self):
        """Controller ruling: after load a saved answer carries the live
        parts of now, as a stale one does; before load only the legal state."""
        ans = self.doctored()
        loading = ask(self.loading_app(), days=30)
        self.assertEqual(loading["learning"]["models"], {"old": True}, "before load: as saved")
        self.assertEqual(loading["atlas"], "OLD")
        app = App(self.app.cfg, live=fed_tracker(self.tmp), db=Database(self.app.cfg.db_path))
        app.archive.refresh(force=True)
        app.archive.ready()
        for name, fn in (("kepler_check", lambda *a, **k: self.kepler), ("orbit_check", lambda *a, **k: self.orbit)):
            setattr(app, name, fn)
        self.gated_builds()
        got = ask(app, days=30)
        self.assertEqual((got["stale"], got["saved"]), (True, True))
        fresh = ask(self.app, _Sync, days=30)
        self.assertEqual(dump(got["learning"]["models"]), dump(fresh["learning"]["models"]))
        self.assertEqual(dump(got["learning"]["forecast"]["jumps"]), dump(fresh["learning"]["forecast"]["jumps"]))
        self.assertEqual(dump(got["learning"]["reality"]), dump(fresh["learning"]["reality"]))
        self.assertEqual(dump(got["carrier_money"]), dump(fresh["carrier_money"]))
        self.assertEqual(dump(hourly(got)["atlas"]), dump(hourly(fresh)["atlas"]))
        self.assertEqual(dump(got["ranks"]), dump(ans["ranks"]))
        self.gate.set()
        deadline = time.time() + 30
        while (app._rebuilding or not self.built) and time.time() < deadline:
            time.sleep(0.01)

    def check_ignored(self, text):
        with open(self.path(), "w", encoding="utf-8") as fh:
            fh.write(text)
        app = self.loading_app()
        self.assertIsNone(app.saved_statistics(30))
        self.assertEqual(ask(app, days=30), {"pending": True, "reason": "archive"})

    def test_broken_file_ignored(self):
        ask(self.app, days=30)
        good = self.saved_file()
        entry = good["commanders"][FID]
        for label, text in (
                ("broken", "{not json"),
                ("empty", ""),
                ("list", "[]"),
                ("other version", json.dumps(dict(good, version="0.0.1"))),
                ("no version", json.dumps({"commanders": good["commanders"]})),
                ("other commander", json.dumps(dict(good, commanders={"F999": entry}))),
                ("commanders a list", json.dumps(dict(good, commanders=[entry]))),
                ("answer a list", json.dumps(dict(good, commanders={FID: {"30": {"answer": [1]}}}))),
                ("pending answer", json.dumps(dict(good, commanders={FID: {"30": {"answer": {"pending": True}}}}))),
                ("entry a string", json.dumps(dict(good, commanders={FID: "x"})))):
            with self.subTest(label):
                self.check_ignored(text)

    def test_too_large_ignored_and_not_written(self):
        ask(self.app, days=30)
        with mock.patch.object(statslast, "MAX_BYTES", 100):
            self.check_ignored(json.dumps(self.saved_file()))
            store = StatsLastStore(os.path.join(self.tmp, "small.json"), __version__)
            self.assertFalse(store.save(FID, 30, {"ts": 1, "pad": "x" * 200}))
            self.assertFalse(os.path.exists(store.path))

    def test_store_round_trip(self):
        store = StatsLastStore(os.path.join(self.tmp, "s.json"), "9.9.9")
        ans = {"ts": 5, "ranks": {"Explore": [1, 2]}, "series": [[1.5, None]]}
        self.assertTrue(store.save("F1", None, ans, now=7.0))
        self.assertTrue(store.save("F2", 30, {"ts": 6}))
        self.assertEqual(store.load("F1", None), ans)
        self.assertIsNone(store.load("F1", 30))
        self.assertEqual(store.load("F2", 30), {"ts": 6})
        self.assertIsNone(store.load(None, None))
        self.assertIsNone(StatsLastStore(store.path, "9.9.8").load("F1", None), "another version")
        self.assertFalse(os.path.exists(store.path + ".tmp"))
        self.assertFalse(store.save("F1", None, {"x": float("nan")}))
        self.assertFalse(store.save("../x", None, ans))

    def test_one_write_per_state(self):
        ask(self.app, days=30)
        with mock.patch.object(self.app.stats_last, "save", wraps=self.app.stats_last.save) as sv:
            ask(self.app, days=30)
            ask(self.app, days=30)
        self.assertEqual(sv.call_count, 0)

    def test_saved_answer_holds_no_secret(self):
        self.app.cfg.token = "SECRET-TOKEN-123"
        ask(self.app, days=30)
        with open(self.path(), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("SECRET-TOKEN-123", text)
        self.assertNotIn(self.tmp.replace("\\", "\\\\"), text)
        self.assertNotIn(self.tmp, text)


class UserFileTest(unittest.TestCase):
    def test_git_ignores_it(self):
        if not shutil.which("git"):
            self.skipTest("git not installed")
        for rel in ("FIS/stats_last.json", "FIS/stats_last.json.tmp"):
            res = subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", rel], capture_output=True)
            self.assertEqual(res.returncode, 0, rel)

    def test_manifest_never_lists_it(self):
        with open(os.path.join(ROOT, "SHBOXSEARCH.manifest"), encoding="utf-8") as fh:
            self.assertNotIn("stats_last", fh.read())

    def test_path_next_to_fis_ini(self):
        tmp = tempfile.mkdtemp(prefix="fis-f7p-")
        self.addCleanup(shutil.rmtree, tmp, True)
        db = fx.make_db(os.path.join(tmp, "db.sqlite"))
        cfg = make_cfg(db, tmp)
        cfg.ini_path = os.path.join(tmp, "fis.ini")
        app = App(cfg, live=fed_tracker(tmp), db=Database(db))
        self.assertEqual(app.stats_last.path, os.path.join(tmp, "stats_last.json"))
        self.assertEqual(app.stats_last.version, __version__)


class PageTest(unittest.TestCase):
    def read(self, *rel):
        with open(os.path.join(WEB, "js", *rel), encoding="utf-8") as fh:
            return fh.read()

    def test_statistics_shows_the_mark_and_reloads(self):
        s = self.read("views", "statistics.js")
        self.assertIn("staleMark(data)", s)
        self.assertRegex(s, r"if \(ms\) archiveRetry\([^;]*if \(shown\(\)\)")
        self.assertIn('!(root.closest(".view") || {}).hidden', s)
        app = self.read("app.js")
        i = app.index('if (data && data.source === "statistics") {')
        block = app[i:app.index("return;", i)]
        self.assertIn('store.view === "statistics" && statistics.waitsForRebuild()', block)
        self.assertLess(i, app.index('later("scan", 1200'), "returns before the generic refresh")

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_mark_en_and_de(self):
        """ui.staleMark under Node, in English and German."""
        from tests.test_i18n import german
        keys = ("updating …", "saved numbers – updating …", "could not update – older numbers")
        de = {k: german()[k] for k in keys}             # a KeyError: no German entry
        script = r"""
import fs from "fs";
class N { constructor(t) { this.tag = t; this.attrs = {}; this.kids = []; this.style = {}; this.className = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); } append(...k) { this.kids.push(...k); } addEventListener() {} }
globalThis.Node = N;
globalThis.document = { createElement: (t) => new N(t), createTextNode: (s) => ({ text: s }) };
globalThis.DE = JSON.parse(process.argv[4]);
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*i18n\.js";$/m,
  'const t = (s) => (globalThis.LANG === "de" && globalThis.DE[s]) || s, locale = () => "en", lang = () => "en";');
fs.writeFileSync(process.argv[3], code);
const ui = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
const text = (n) => n ? n.textContent : null;
const out = { none: [text(ui.staleMark(null)), text(ui.staleMark({ ts: 1 })), text(ui.staleMark({ stale: false }))] };
const all = () => [text(ui.staleMark({ stale: true })), text(ui.staleMark({ stale: true, saved: true })),
  text(ui.staleMark({ stale: true, saved: true, rebuild_failed: true }))];
out.waits = [ui.staleWaits({ stale: true }), ui.staleWaits({ stale: true, saved: true }),
  ui.staleWaits({ stale: true, rebuild_failed: true }), ui.staleWaits({ ts: 1 }), ui.staleWaits(null)];
out.en = all();
globalThis.LANG = "de";
out.de = all();
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as tmp:
            run, mod = os.path.join(tmp, "run.mjs"), os.path.join(WEB, "js", "_f7_test_ui.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(script)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "ui.js"), mod,
                                      json.dumps(de)], capture_output=True, text=True, encoding="utf-8",
                                     timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got["none"], [None, None, None])
        self.assertEqual(got["waits"], [True, True, False, False, False])
        self.assertEqual(got["en"], list(keys))
        self.assertEqual(got["de"], [de[k] for k in keys])
        self.assertFalse(any(re.search(r"updating", s) for s in got["de"]))

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_failed_rebuild_asks_again_slowly(self):
        """6.: a failed rebuild is asked again every 30 s, a waiting one every 4 s, a current one never."""
        script = r"""
import fs from "fs";
const code = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*i18n\.js";$/m,
  'const t = (s) => s, locale = () => "en", lang = () => "en";');
fs.writeFileSync(process.argv[3], code);
const ui = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
console.log(JSON.stringify([ui.staleRetryMs({ stale: true }), ui.staleRetryMs({ stale: true, rebuild_failed: true }),
  ui.staleRetryMs(null), ui.staleRetryMs({})]));
"""
        with tempfile.TemporaryDirectory() as tmp:
            run, mod = os.path.join(tmp, "run.mjs"), os.path.join(WEB, "js", "_f7b_test_ui.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(script)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "ui.js"), mod],
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), [4000, 30000, 0, 0])
        s = self.read("views", "statistics.js")
        self.assertEqual(s.count('archiveRetry("statistics-stale"'), 2)
        self.assertEqual(s.count("staleRetryMs(data)"), 2)
        self.assertNotIn("if (staleWaits(data))", s)


if __name__ == "__main__":
    unittest.main()
