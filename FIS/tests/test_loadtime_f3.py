# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F3 (5.4): one ordered warm-up instead of four start-up threads,
with F12 (TRADE's EDD market means) and F13 (orbit after the journals, the
busy flags of the Kepler and orbit checks, edd_stars() asks again).

- App.warm_up() runs its steps in WARM_STEPS order; the orbit check only
  once the archive is loaded, never on a half-read one.
- It fills the caches the pages use, under their own keys: a request after
  it builds nothing again (STATISTICS, the ledger's replay, the EDD means).
- The answers after the warm-up are those of a FIS without it, settled in
  the old way (calibration, Kepler and orbit checks run, then the request).
- A request between main()'s start of the warm-up and the worker taking the
  refresh lock neither reads the journals itself nor waits.
- main() starts the one thread fis-warmup and none of the four old ones."""

import contextlib
import io
import json
import logging
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from fis import config as config_mod
from fis import eddarchive, jumpplan, ledger, server, shipview, stats, trade
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, Handler

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

FID = "F3"
NOW = 1795000000.0          # frozen clock: the STATISTICS minute stays the same
MEANS = {"gold": {"mean": 9500, "station": "F3 Market", "iso": "2026-11-10T10:00:00Z"}}


class _Stub(Handler):
    """The handler without a socket: the answer is kept, not sent."""

    # F7: these compare built answers - STATISTICS builds in the request here
    # (its stale and saved answers: test_loadtime_f7)
    SYNC_BUILD = True

    def __init__(self, app):
        self.app = app
        self.client_address = ("127.0.0.1", 0)
        self.headers = {}
        self.out = None

    def _json(self, obj, code=200):
        self.out = obj

    def _error(self, code, msg):
        self.out = {"error": msg, "code": code}


def dump(obj):
    return json.dumps(obj, sort_keys=True, default=str)


def make_app(tmp, edd=None):
    """A FIS over the invented journal and database, EDDiscovery's archive
    at ``edd`` (None: off)."""
    if not os.path.exists(os.path.join(tmp, "db.sqlite")):
        lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
        with open(os.path.join(tmp, "Journal.2026-11-04T200000.01.log"), "w", encoding="utf-8") as fh:
            for e in lines:
                fh.write(json.dumps(e) + "\r\n")
        fx.make_db(os.path.join(tmp, "db.sqlite"))
    db = os.path.join(tmp, "db.sqlite")
    cfg = make_cfg(db, tmp)
    cfg.ini_path = os.path.join(tmp, "fis.ini")
    cfg.edmc_config = os.path.join(tmp, "no-config.toml")
    app = App(cfg, live=fed_tracker(tmp), db=Database(db))
    if edd:
        app.archive.use_edd(edd)
    return app


def forget_modules():
    """The module caches the pages share across apps."""
    shipview._UNSOLD_CACHE.update(key=None, val=None)
    trade._EDD_MEANS.update(path=None, t=0.0, means={})


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f3-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        forget_modules()
        self.addCleanup(forget_modules)
        self.edd = os.path.join(self.tmp, "EDDUser.sqlite")      # not there: read as "error"
        p = mock.patch("time.time", return_value=NOW)
        p.start()
        self.addCleanup(p.stop)
        self.means_calls = []
        p = mock.patch.object(eddarchive, "market_means",
                              lambda path: self.means_calls.append(path) or dict(MEANS))
        p.start()
        self.addCleanup(p.stop)

    def call(self, app, path, **qs):
        h = _Stub(app)
        h._api(path, {k: [str(v)] for k, v in qs.items()})
        return h.out

    def wait_loaded(self, app):
        self.assertTrue(app.archive.loaded.wait(30), "the archive did not load")


class OrderTest(_Base):
    def recorder(self, app):
        """Every step's own call, in order; the orbit check with the
        archive's loaded flag at the time."""
        seen = []

        def wrap(obj, name, label):
            real = getattr(obj, name)

            def rec(*a, **k):
                seen.append((label, app.archive.loaded.is_set()) if label == "orbit" else label)
                return real(*a, **k)
            p = mock.patch.object(obj, name, rec)
            p.start()
            self.addCleanup(p.stop)
        wrap(app.archive, "refresh", "journals")
        wrap(app.calib, "run_once", "calibration")
        wrap(app, "kepler_check", "kepler")
        wrap(app, "orbit_check", "orbit")
        wrap(trade, "edd_means", "trade_means")
        real_api = server._WarmHandler._api

        def api(this, path, qs):
            seen.append(path)
            return real_api(this, path, qs)
        p = mock.patch.object(server._WarmHandler, "_api", api)
        p.start()
        self.addCleanup(p.stop)
        return seen

    def test_order(self):
        """journals -> calibration -> Kepler -> (loaded) -> orbit on the
        loaded archive -> the pages -> TRADE's EDD means; each once."""
        app = make_app(self.tmp, edd=self.edd)
        seen = self.recorder(app)
        app.warm_up()
        top = [s for s in seen if s in ("journals", "calibration", "kepler", "trade_means")
               or isinstance(s, tuple) or s.startswith("/api/")]
        # the pages ask refresh() and the checks again (cache hits): the first call of each counts
        first = []
        for s in top:
            if s not in first:
                first.append(s)
        self.assertEqual(first, ["journals", "calibration", "kepler", ("orbit", True),
                                 "/api/statistics", "/api/ledger", "/api/ledger/statement", "/api/dailypnl",
                                 "trade_means"])
        self.assertEqual(seen.count("calibration"), 1)
        self.assertEqual(self.means_calls, [self.edd])

    def test_orbit_waits_for_the_archive(self):
        """EDDiscovery's archive held: the warm-up reads the journals, runs
        calibration and Kepler, then waits - no orbit check before loaded."""
        gate = threading.Event()
        real = Archive._load_edd

        def held(this, path):
            gate.wait(30)
            return real(this, path)
        p = mock.patch.object(Archive, "_load_edd", held)
        p.start()
        self.addCleanup(p.stop)
        app = make_app(self.tmp, edd=self.edd)
        seen = self.recorder(app)
        th = threading.Thread(target=app.warm_up, daemon=True)
        th.start()
        for _ in range(400):
            if "kepler" in seen:
                break
            time_sleep(0.025)
        time_sleep(0.3)                           # well inside the wait for loaded
        self.assertFalse(app.archive.loaded.is_set())
        self.assertNotIn("orbit", [s[0] if isinstance(s, tuple) else s for s in seen])
        gate.set()
        th.join(30)
        self.assertFalse(th.is_alive())
        self.assertIn(("orbit", True), seen)

    def test_a_failed_step_is_logged_and_the_rest_runs(self):
        app = make_app(self.tmp)
        seen = self.recorder(app)
        with mock.patch.object(app.calib, "run_once", side_effect=RuntimeError("broken")):
            with self.assertLogs("fis.server", logging.ERROR) as logs:
                app.warm_up()
        self.assertIn("calibration", logs.output[0])
        self.assertIn("kepler", seen)
        self.assertIn(("orbit", True), seen)
        self.assertIn("/api/dailypnl", seen)

    def test_stops_with_the_fis(self):
        app = make_app(self.tmp)
        seen = self.recorder(app)
        app.stop()
        app.warm_up()
        self.assertEqual(seen, [])

    def test_failed_scan_hands_the_journals_back(self):
        """The journal step failed: requests read the journals themselves
        again (as before the warm-up was announced)."""
        app = make_app(self.tmp)
        app.archive.begin_scan()
        self.assertFalse(app.archive.ready())
        with mock.patch.object(Archive, "refresh", side_effect=OSError("gone")), \
                mock.patch.object(app, "WARM_STEPS", ("journals",)):
            with self.assertLogs("fis.server", logging.ERROR) as logs:
                app.warm_up()
        self.assertIn("journals", logs.output[0])
        self.assertTrue(app.archive.ready())
        self.assertTrue(app.archive.events())


class CachesTest(_Base):
    def test_cache_keys_and_nothing_twice(self):
        """After the warm-up the pages' keys are there; the requests that
        follow build nothing again."""
        app = make_app(self.tmp, edd=self.edd)
        with mock.patch.object(stats, "build_statistics", wraps=stats.build_statistics) as bs, \
                mock.patch.object(ledger, "replay", wraps=ledger.replay) as rep:
            app.warm_up()
            for key in ("statistics:30", "ledger_state:None", "ledger_extras:None", "dailypnl",
                        "kepler_check", "orbit_check"):
                self.assertIn(key, app._cache, key)
            self.assertEqual(bs.call_count, 1)
            replays = rep.call_count             # the ledger's, and DAILY P&L's own (items)
            self.assertEqual(replays, 2)
            self.call(app, "/api/statistics", days=30)
            self.call(app, "/api/ledger")
            self.call(app, "/api/ledger/statement")
            self.call(app, "/api/dailypnl", view="day", at="")
            self.assertEqual(bs.call_count, 1, "STATISTICS built again")
            self.assertEqual(rep.call_count, replays, "the ledger replayed again")
        self.assertEqual(self.means_calls, [self.edd])
        with mock.patch.object(app, "live_state", return_value={}):
            out = self.call(app, "/api/trade")
        self.assertNotIn("pending", out)
        self.assertEqual(self.means_calls, [self.edd], "TRADE read EDD's market means again")

    def test_answers_equal_a_settled_fis_without_warm_up(self):
        """The warm-up only fills caches earlier: every page answers as a
        FIS that settled the old way (scan, calibration, Kepler, orbit,
        then the request)."""
        warm = make_app(self.tmp, edd=self.edd)
        warm.warm_up()
        got = {p: dump(self.call(warm, p, **q)) for p, q in PAGES}
        forget_modules()
        old = make_app(self.tmp, edd=self.edd)
        old.archive.refresh(force=True)
        self.wait_loaded(old)
        old.calib.run_once()
        old.kepler_check(wait=True)
        old.orbit_check(wait=True)
        for p, q in PAGES:
            self.assertEqual(got[p], dump(self.call(old, p, **q)), p)
        self.assertNotIn('"pending"', got["/api/statistics"][:40])


PAGES = (("/api/statistics", {"days": 30}), ("/api/statistics", {}), ("/api/ledger", {}),
         ("/api/ledger/statement", {}), ("/api/dailypnl", {"view": "day", "at": ""}), ("/api/trade", {}))


def time_sleep(s):
    """A real sleep (time.time is frozen in these tests, time.sleep is not)."""
    threading.Event().wait(s)


class BusyTest(_Base):
    def count_threads(self):
        started = []
        real = threading.Thread

        class Counting(real):
            def start(this):
                started.append(this.name)
                return super().start()
        p = mock.patch.object(server.threading, "Thread", Counting)
        p.start()
        self.addCleanup(p.stop)
        return started

    def published(self, app):
        """The scan events of the hub, as (source, keys)."""
        seen = []
        real = app.hub.publish

        def rec(kind, data):
            if kind == "scan":
                seen.append((data.get("source"), sorted(data)))
            return real(kind, data)
        p = mock.patch.object(app.hub, "publish", rec)
        p.start()
        self.addCleanup(p.stop)
        return seen

    def test_kepler_no_second_build(self):
        """A non-wait kepler_check() while a waiting build runs starts no
        thread; after it the flag is down again and the pages are told once
        (scan, source kepler - the background build's event)."""
        app = make_app(self.tmp)
        pub = self.published(app)
        inside, release = threading.Event(), threading.Event()
        real = app._kepler_compute

        def slow(sig):
            inside.set()
            release.wait(30)
            return real(sig)
        app._kepler_compute = slow
        th = threading.Thread(target=lambda: app.kepler_check(wait=True), daemon=True)
        th.start()
        self.assertTrue(inside.wait(10))
        started = self.count_threads()
        self.assertEqual(app.kepler_check(), {"pending": True})
        self.assertEqual(started, [])
        self.assertEqual(pub, [])
        release.set()
        th.join(30)
        self.assertFalse(app._kepler_busy)
        self.assertIn("kepler_check", app._cache)
        self.assertEqual(pub, [("kepler", ["source", "ts"])])
        app.kepler_check(wait=True)                    # a cache hit: nothing new to tell
        self.assertEqual(len(pub), 1)

    def test_kepler_wait_keeps_a_running_threads_flag(self):
        """A waiting call while a background build runs leaves its flag to it."""
        app = make_app(self.tmp)
        pub = self.published(app)
        app._kepler_busy = True
        with mock.patch.object(app, "_kepler_compute", return_value={"n": 1}):
            app.kepler_check(wait=True)
        self.assertTrue(app._kepler_busy)
        self.assertEqual(pub, [], "the running build publishes itself")

    def test_orbit_no_second_build(self):
        app = make_app(self.tmp)
        app.archive.refresh(force=True)
        self.wait_loaded(app)
        pub = self.published(app)
        inside, release = threading.Event(), threading.Event()
        from fis import orbitnow
        real = orbitnow.check

        def slow(*a, **k):
            inside.set()
            release.wait(30)
            return real(*a, **k)
        p = mock.patch.object(orbitnow, "check", slow)
        p.start()
        self.addCleanup(p.stop)
        th = threading.Thread(target=lambda: app.orbit_check(wait=True), daemon=True)
        th.start()
        self.assertTrue(inside.wait(10))
        started = self.count_threads()
        app.orbit_check()
        self.assertEqual(started, [])
        self.assertEqual(pub, [])
        release.set()
        th.join(30)
        self.assertFalse(app._orbit_busy)
        self.assertEqual(pub, [("orbit", ["source", "ts"])])

    def test_no_orbit_result_from_a_loading_archive(self):
        """While the archive loads the orbit check computes and keeps
        nothing; once loaded it is computed on the full archive."""
        gate = threading.Event()
        real = Archive._load_edd

        def held(this, path):
            gate.wait(30)
            return real(this, path)
        p = mock.patch.object(Archive, "_load_edd", held)
        p.start()
        self.addCleanup(p.stop)
        app = make_app(self.tmp, edd=self.edd)
        app.archive.refresh(force=True)
        self.assertFalse(app.archive.loaded.is_set())
        from fis import orbitnow
        with mock.patch.object(orbitnow, "sightings", wraps=orbitnow.sightings) as si:
            self.assertEqual(app.orbit_check(wait=True), {"pending": True})
            self.assertEqual(app.orbit_check(), {"pending": True})
            self.assertEqual(si.call_count, 0)
        self.assertNotIn("orbit_check", app._cache)
        self.assertFalse(app._orbit_busy)
        self.assertIsNone(app._orbit_last)
        gate.set()
        self.wait_loaded(app)
        app.orbit_check(wait=True)
        self.assertIn("orbit_check", app._cache)


class EddStarsTest(_Base):
    def test_retry_after_unreadable_settings(self):
        app = make_app(self.tmp)
        asked = []
        settings = {"v": None}
        clock = {"t": NOW}
        found = mock.Mock(name="EddStars")
        with mock.patch.object(app.cfg, "_plugin_settings", lambda: settings["v"]), \
                mock.patch.object(jumpplan, "edd_stars", lambda path: asked.append(path) or None), \
                mock.patch("time.time", lambda: clock["t"]):
            self.assertIsNone(app.edd_stars())
            self.assertIsNone(app.edd_stars())
            self.assertEqual(len(asked), 1, "asked again before the minute")
            clock["t"] += App.EDD_STARS_RETRY_S + 1
            settings["v"] = {config_mod.PLUGIN_PREFIX + "edd_path": "X:/EDD"}
            self.assertIsNone(app.edd_stars())
            self.assertEqual(asked, [None, "X:/EDD"])
            clock["t"] += App.EDD_STARS_RETRY_S + 1
            self.assertIsNone(app.edd_stars())
            self.assertEqual(len(asked), 2, "readable settings: the answer is kept, as before")
        app2 = make_app(self.tmp)
        with mock.patch.object(app2.cfg, "_plugin_settings", lambda: None), \
                mock.patch.object(jumpplan, "edd_stars", lambda path: asked.append(path) or found):
            self.assertIs(app2.edd_stars(), found)       # found without settings: kept, as before
            self.assertIs(app2.edd_stars(), found)
        self.assertEqual(len(asked), 3)


class StartTest(_Base):
    def test_announced_scan_is_not_read_by_a_request(self):
        """Between start_warm_up() and the worker's lock: a request neither
        reads the journals itself nor waits."""
        app = make_app(self.tmp)
        app.archive.begin_scan()
        with mock.patch.object(Archive, "_fresh", side_effect=AssertionError("read in the request")):
            self.assertFalse(app.archive.ready())
            app.archive.refresh()
            app.archive.refresh_newest()
            self.assertEqual(app.archive.events(), [])
        self.assertEqual(self.call(app, "/api/statistics")["pending"], True)
        app.archive.refresh(force=True)
        self.assertTrue(app.archive.ready())

    def test_start_warm_up_one_thread(self):
        app = make_app(self.tmp)
        order = []
        with mock.patch.object(app.archive, "begin_scan", lambda: order.append("begin")), \
                mock.patch.object(app, "warm_up", lambda: order.append("warm")):
            th = app.start_warm_up()
            th.join(10)
        self.assertEqual(th.name, "fis-warmup")
        self.assertTrue(th.daemon)
        self.assertEqual(order, ["begin", "warm"])

    def test_main_starts_only_the_warm_up(self):
        """main(): the warm-up once, none of fis-calib, fis-kepler0,
        fis-orbit0, fis-archive."""
        names = []
        real = threading.Thread

        class Counting(real):
            def start(this):
                names.append(this.name)
                return super().start()

        class FakeApp:
            def __init__(self, cfg):
                self.db = mock.Mock(exists=True)
                self.live = mock.Mock()
                self.calib = mock.Mock()
                self.warm = 0

            def watch(self):
                pass

            def watch_db(self):
                pass

            def start_warm_up(self):
                self.warm += 1
                made.append(self)

            def stop(self):
                pass

        made = []
        srv = mock.Mock()
        srv.serve_forever.side_effect = KeyboardInterrupt
        with mock.patch.object(server, "App", FakeApp), \
                mock.patch.object(server, "make_server", return_value=srv), \
                mock.patch.object(server.threading, "Thread", Counting), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(server.main(["--no-setup", "--ini", os.path.join(self.tmp, "fis.ini"),
                                          "--journal", self.tmp, "--db", os.path.join(self.tmp, "db.sqlite")]), 0)
        self.assertEqual([a.warm for a in made], [1])
        for old in ("fis-calib", "fis-kepler0", "fis-orbit0", "fis-archive"):
            self.assertNotIn(old, names)


if __name__ == "__main__":
    unittest.main()
