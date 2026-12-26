# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F6 (5.4): fewer invalidations, no double work.

(a) The archive's revision rises only when the kept events change: a journal
    line the filter drops (``Music``) or half a line leaves it, a kept event
    (``FSDJump``) raises it by one, a crime event kept slim raises it too.
    Every answer built from the archive is that of a fresh archive.
(b) STATISTICS cuts its session and time-per-system cards from the whole
    lists forecast_inputs() keeps, instead of building both again: only the
    row lists depend on ``keep``, the counts and medians are over every row.
    Checked against the old ``_statistics`` (kept below as the reference) on
    journals with more sessions and systems than the cards show."""

import calendar
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from fis import fleet, stats, systime
from fis.data import Database
from fis.fleet import Archive
from fis.server import App, Handler

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg
from tests.test_loadtime_f4 import EXTRA, FID, T0

JOURNAL = "Journal.2026-11-04T200000.01.log"
NEXT = "Journal.2026-11-21T080000.01.log"


def _line(ts, event, **kw):
    return json.dumps(dict({"timestamp": ts, "event": event}, **kw))


MUSIC = _line("2026-11-20T10:00:00Z", "Music", MusicTrack="Exploration")
JUMP = _line("2026-11-20T10:01:00Z", "FSDJump", StarSystem="F6 Hop", SystemAddress=9600,
             StarPos=[1.0, 2.0, 3.0], JumpDist=9.0, FuelUsed=1.0, FuelLevel=20.0)
PRISON = _line("2026-11-20T10:02:00Z", "PrisonRelease", Fine=1000)       # kept slim (crime word)


def dump(obj):
    return json.dumps(obj, sort_keys=True, default=str)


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


def write_journal(tmp, extra=()):
    lines = [dict(e, FID=FID) if e["event"] == "LoadGame" else e for e in fx.journal_lines()]
    with open(os.path.join(tmp, JOURNAL), "w", encoding="utf-8") as fh:
        for e in lines + EXTRA + list(extra):
            fh.write(json.dumps(e) + "\r\n")


def append(tmp, name, *lines):
    with open(os.path.join(tmp, name), "a", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(ln + "\r\n")


# ---------------------------------------------------------------- (b)/(c): journals for STATISTICS
OCTOBER = "Journal.2026-10-01T080000.01.log"


def _ts(text):
    return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%S")))


def _stat_event(when, n):
    """A Statistics event; ``n`` grows the numbers."""
    return {"timestamp": when, "event": "Statistics",
            "Exploration": {"Systems_Visited": 100 + n, "Total_Hyperspace_Jumps": 50 + n,
                            "Total_Hyperspace_Distance": 1000 + 20 * n, "Planets_Scanned_To_Level_3": 10 + n},
            "Bank_Account": {"Current_Wealth": 1000000 * (n + 1)},
            "Crime": {"Fines": n, "Total_Fines": 100 * n, "Bounties_Received": 0},
            "Smuggling": {"Black_Markets_Traded_With": n}}


def october_lines():
    """16 sessions of 40 minutes with four worked systems each (64 systems:
    more than either card lists), Statistics events before, across and
    after the 30-day cut of T0, one 30 s after it."""
    out = []
    for d in range(16):
        day = "2026-10-%02d" % (d + 1)
        out.append({"timestamp": day + "T08:00:00Z", "event": "LoadGame", "Commander": "Test", "FID": FID,
                    "Credits": 1000000, "Ship": "python", "ShipID": 1})
        for j in range(4):
            n = 4 * d + j
            hh = "T08:%02d:00Z" % (10 * j)
            addr = 7700000 + n
            out.append({"timestamp": day + hh, "event": "FSDJump", "StarSystem": "F6 Sys %d" % n,
                        "SystemAddress": addr, "StarPos": [float(n), 0.0, 0.0], "JumpDist": 9.0,
                        "FuelUsed": 1.0, "FuelLevel": 20.0})
            out.append({"timestamp": day + "T08:%02d:30Z" % (10 * j), "event": "FSSDiscoveryScan",
                        "Progress": 1.0, "BodyCount": 2, "SystemName": "F6 Sys %d" % n, "SystemAddress": addr})
            out.append({"timestamp": day + "T08:%02d:00Z" % (10 * j + 2), "event": "Scan", "ScanType": "Detailed",
                        "BodyName": "F6 Sys %d 1" % n, "BodyID": 1, "StarSystem": "F6 Sys %d" % n,
                        "SystemAddress": addr, "PlanetClass": "High metal content body",
                        "WasDiscovered": n % 3 == 0, "WasMapped": False, "MassEM": 0.5, "TerraformState": ""})
            out.append({"timestamp": day + "T08:%02d:00Z" % (10 * j + 5), "event": "SAAScanComplete",
                        "BodyName": "F6 Sys %d 1" % n, "BodyID": 1, "SystemAddress": addr,
                        "ProbesUsed": 4 + n % 3, "EfficiencyTarget": 5})
        out.append({"timestamp": day + "T08:40:00Z", "event": "Music", "MusicTrack": "NoTrack"})
    for i, when in enumerate(("2026-10-02T09:00:00Z", "2026-10-15T09:00:00Z", "2026-10-21T12:00:30Z",
                              "2026-10-22T09:00:00Z", "2026-11-10T09:00:00Z", "2026-11-19T09:00:00Z")):
        out.append(_stat_event(when, i))
    return sorted(out, key=lambda e: e["timestamp"])


def old_statistics(h, days):
    """``Handler._statistics`` before F6, verbatim but for the time-per-system
    card, built here without its cache (the same call)."""
    import time as _time
    app = h.app
    out = stats.build_statistics(app.archive, days)
    try:
        out["crime"] = stats.crime_status(app.archive.events(), days)
    except Exception:
        out["crime"] = None
    try:
        from fis import capi, carriermoney
        out["carrier_money"] = carriermoney.build(capi.path_for(app.cfg.plugin_dir), app.archive.carrier(),
                                                  app.archive.events(),
                                                  _time.time() - days * 86400 if days else None)
    except Exception:
        out["carrier_money"] = None
    try:
        from fis import learn
        out["learning"] = learn.learning_status(app.archive, app.db)
        out["learning"]["models"] = learn.model_status(app.calib.info, app.live_state(), app.calib.model)
        un = app._unsold_now()
        out["learning"]["models"]["value"] = un["exploration"].get("calibration") if un else None
        out["learning"]["finds"] = learn.find_odds(app.db)
        out["learning"]["edsm_names"] = learn.edsm_names(app.db)
        out["learning"]["exist"] = learn.exist_status(app.db, app._learn_marks().get("exist"))
        out["learning"]["models"]["approach"] = learn.approach_status(app.db, app._learn_marks().get("approach"))
        out["learning"]["forecast"] = app.forecasts()
        out["learning"]["scoop"] = app.scoop()
        out["bio_rates"] = app.cached("bio_rates", (app.db.mtime(), app.archive.rev),
                                      lambda: learn.bio_rates(app.db, extra=app.archive_planets()))
        from fis.shipview import _bodyvalue
        out["sessions"] = stats.play_sessions(app.archive.events(), _bodyvalue(), app.archive.organic_values())
        evs = app.archive.events()
        out["systime"] = systime.build(evs, app.db, app.archive.commander()[0],
                                       since=app._learn_marks().get("route"))
        out["learning"]["reality"] = app.reality(out)
    except Exception:
        out["learning"] = None
    out.update(h._statistics_journal_parts())
    return h._with_crime_live(out)


class _Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f6-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_journal(self.tmp)

    def archive(self):
        ar = Archive(self.tmp)
        ar.refresh(force=True)
        return ar

    def fresh_events(self):
        return self.archive().events(fleet.ALL_COMMANDERS)


class RevisionTest(_Folder):
    def test_music_leaves_the_revision(self):
        for how in ("refresh", "refresh_newest"):
            with self.subTest(how=how):
                ar = self.archive()
                rev, evs = ar.rev, ar.events(fleet.ALL_COMMANDERS)
                append(self.tmp, JOURNAL, MUSIC)
                ar.refresh(force=True) if how == "refresh" else ar.refresh_newest()
                self.assertEqual(ar.rev, rev, "a dropped line: the same revision")
                self.assertEqual(ar.events(fleet.ALL_COMMANDERS), evs)
                self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())
                ar.refresh(force=True)
                ar.refresh_newest()
                self.assertEqual(ar.rev, rev, "read again: nothing new")

    def test_fsdjump_raises_it_by_one(self):
        for how in ("refresh", "refresh_newest"):
            with self.subTest(how=how):
                ar = self.archive()
                rev = ar.rev
                append(self.tmp, JOURNAL, JUMP)
                ar.refresh(force=True) if how == "refresh" else ar.refresh_newest()
                self.assertEqual(ar.rev, rev + 1)
                self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())
                self.assertEqual(ar.events()[-1]["StarSystem"], "F6 Hop")

    def test_music_and_jump_in_one_read(self):
        ar = self.archive()
        rev = ar.rev
        append(self.tmp, JOURNAL, MUSIC, JUMP, MUSIC)
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev + 1)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())

    def test_slim_crime_event_raises_it(self):
        """A crime event the FIS keeps slim (name and time) is a kept event:
        CMDR STATUS counts it as new crime data at once."""
        ar = self.archive()
        rev = ar.rev
        self.assertEqual(stats.crime_status(ar.events())["new_events"], {})
        append(self.tmp, JOURNAL, PRISON)
        ar.refresh_newest()
        self.assertEqual(ar.rev, rev + 1)
        self.assertEqual(ar.events()[-1], {"event": "PrisonRelease", "timestamp": "2026-11-20T10:02:00Z",
                                           "_fid": FID})
        self.assertEqual(stats.crime_status(ar.events())["new_events"], {"PrisonRelease": 1})

    def test_half_line_waits_for_its_end(self):
        ar = self.archive()
        rev = ar.rev
        with open(os.path.join(self.tmp, JOURNAL), "ab") as fh:
            fh.write(JUMP[:40].encode("utf-8"))
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev, "half a line: nothing kept yet")
        with open(os.path.join(self.tmp, JOURNAL), "ab") as fh:
            fh.write((JUMP[40:] + "\r\n").encode("utf-8"))
        ar.refresh_newest()
        self.assertEqual(ar.rev, rev + 1)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())

    def test_rewritten_file(self):
        """The game rewrote the journal (read whole again): the same kept
        events leave the revision, other ones raise it."""
        ar = self.archive()
        rev = ar.rev
        write_journal(self.tmp, extra=[{"timestamp": "2026-11-20T11:00:00Z", "event": "Music"}])
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev)
        write_journal(self.tmp, extra=[json.loads(JUMP)])
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev + 1)
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())

    def test_new_and_removed_files(self):
        ar = self.archive()
        rev = ar.rev
        append(self.tmp, NEXT, _line("2026-11-21T08:00:00Z", "Fileheader", gameversion="4.2"), MUSIC)
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev, "a new journal with nothing kept yet")
        append(self.tmp, NEXT, JUMP)
        ar.refresh_newest()
        self.assertEqual(ar.rev, rev + 1, "its first kept event")
        os.remove(os.path.join(self.tmp, NEXT))
        ar.refresh(force=True)
        self.assertEqual(ar.rev, rev + 2, "a journal removed")
        self.assertEqual(ar.events(fleet.ALL_COMMANDERS), self.fresh_events())

    def test_edd_switch_still_raises_it(self):
        ar = self.archive()
        rev = ar.rev
        with mock.patch.object(Archive, "_kick_edd"):
            ar.use_edd(os.path.join(self.tmp, "EDDUser.sqlite"))
        self.assertEqual(ar.rev, rev + 1)


class AnswersTest(_Folder):
    """The pages built from the archive: after a Music line the cached
    answers stay (nothing is rebuilt) and are those of a FIS started now."""

    PAGES = (("/api/statistics", {}), ("/api/statistics", {"days": 30}), ("/api/ledger", {}),
             ("/api/ledger/statement", {}), ("/api/dailypnl", {"view": "day", "at": "2026-11-19"}),
             ("/api/engineers", {}), ("/api/carriers/known", {}))

    def setUp(self):
        super().setUp()
        fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        p = mock.patch("time.time", return_value=T0)
        p.start()
        self.addCleanup(p.stop)

    def app(self):
        db = os.path.join(self.tmp, "db.sqlite")
        cfg = make_cfg(db, self.tmp)
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        app.archive.refresh(force=True)
        app.archive.ready()
        # the Kepler and orbit checks run in the background: settled values
        for name in ("kepler_check", "orbit_check"):
            p = mock.patch.object(app, name, lambda *a, **k: {"settled": True})
            p.start()
            self.addCleanup(p.stop)
        self.answers(app)           # the first build may touch the database file (its WAL)
        return app

    def answers(self, app):
        out = []
        for path, qs in self.PAGES:
            h = _Stub(app)
            h._api(path, {k: [str(v)] for k, v in qs.items()})
            out.append(dump(h.out))
        return out

    def test_music_changes_no_answer(self):
        app = self.app()
        before = self.answers(app)
        rev = app.archive.rev
        append(self.tmp, JOURNAL, MUSIC)
        app.archive.refresh(force=True)
        self.assertEqual(app.archive.rev, rev)
        with mock.patch.object(stats, "build_statistics", side_effect=AssertionError("rebuilt")):
            self.assertEqual(self.answers(app), before)
        self.assertEqual(self.answers(self.app()), before, "a FIS started now answers the same")

    def test_crime_event_reaches_cmdr_status(self):
        app = self.app()
        self.answers(app)
        append(self.tmp, JOURNAL, PRISON)
        app.archive.refresh(force=True)
        h = _Stub(app)
        h._api("/api/statistics", {})
        self.assertEqual(h.out["crime"]["new_events"], {"PrisonRelease": 1})
        self.assertEqual(self.answers(app), self.answers(self.app()))


class _StatsApp(unittest.TestCase):
    """A FIS over the October sessions and the F4 journal (an own carrier
    with its money, trade, a death ...), at a clock the test moves."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f6s-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_journal(self.tmp)
        with open(os.path.join(self.tmp, OCTOBER), "w", encoding="utf-8") as fh:
            for e in october_lines():
                fh.write(json.dumps(e) + "\r\n")
        db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        self.now = T0
        p = mock.patch("time.time", side_effect=lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        cfg = make_cfg(db, self.tmp)
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        self.app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        self.app.archive.refresh(force=True)
        self.app.archive.ready()
        self.kepler = {"pending": True}
        self.orbit = {"pending": True}
        for name, fn in (("kepler_check", lambda *a, **k: self.kepler), ("orbit_check", lambda *a, **k: self.orbit)):
            p = mock.patch.object(self.app, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.call("/api/statistics")          # the first build may touch the database file (its WAL)

    def call(self, path, **qs):
        h = _Stub(self.app)
        h._api(path, {k: [str(v)] for k, v in qs.items()})
        return h.out

    def old(self, days):
        return old_statistics(_Stub(self.app), days)

    def check(self, label=""):
        for days in (None, 7, 30, 90):
            qs = {"days": days} if days else {}
            self.assertEqual(dump(self.call("/api/statistics", **qs)), dump(self.old(days)),
                             "days=%s %s" % (days, label))


class PlayCardsTest(_StatsApp):
    def test_fixture_has_more_rows_than_the_cards(self):
        inp = self.app.forecast_inputs()
        self.assertGreater(len(inp["sessions"]["sessions"]), stats.SESSIONS_KEEP)
        self.assertGreater(len(inp["systime"]["systems"]), systime.KEEP)

    def test_cut_cards_equal_the_built_ones(self):
        from fis.shipview import _bodyvalue
        ar = self.app.archive
        ses, st = self.app.statistics_play()
        self.assertEqual(ses, stats.play_sessions(ar.events(), _bodyvalue(), ar.organic_values()))
        self.assertEqual(st, systime.build(ar.events(), self.app.db, ar.commander()[0]))
        self.assertEqual(len(ses["sessions"]), stats.SESSIONS_KEEP)
        self.assertEqual(len(st["systems"]), systime.KEEP)

    def test_each_built_once(self):
        with self.app._cache_lock:
            self.app._cache.clear()
        with mock.patch.object(stats, "play_sessions", wraps=stats.play_sessions) as ps, \
                mock.patch.object(systime, "build", wraps=systime.build) as sb:
            self.call("/api/statistics")
            self.call("/api/statistics", days=30)
        self.assertEqual((ps.call_count, sb.call_count), (1, 1))

    def test_statistics_as_before(self):
        self.check()


class MinuteTest(_StatsApp):
    """(c): the clock moves, the build stays."""

    def setUp(self):
        super().setUp()
        from fis import capi, carriermoney
        self.capi_path = os.path.join(self.tmp, capi.FILE)
        with open(self.capi_path, "w", encoding="utf-8") as fh:
            json.dump({"saved": T0 - 3600, "data": {"finance": {"bankBalance": 900000000, "maintenance": 27000000}}},
                      fh)
        p = mock.patch("fis.capi.path_for", return_value=self.capi_path)
        p.start()
        self.addCleanup(p.stop)
        self.extra = {}
        real = self.app.live_state

        def live():
            out = real()
            out["status"] = dict(out.get("status") or {}, **self.extra)
            return out
        p = mock.patch.object(self.app, "live_state", live)
        p.start()
        self.addCleanup(p.stop)
        self.assertIsNotNone(carriermoney.frontier(self.capi_path))

    def builds(self):
        """Count the builds of the cached part (the reference builds its own)."""
        real = Handler._statistics
        counter = mock.Mock()

        def counting(this, *a, **k):
            counter()
            return real(this, *a, **k)
        p = mock.patch.object(Handler, "_statistics", counting)

        class _Ctx:
            def __enter__(self_):
                p.start()
                return counter

            def __exit__(self_, *exc):
                p.stop()
        return _Ctx()

    def test_two_minutes_one_build(self):
        """All time and 90 days (no archive time near its start): ten
        minutes, a new legal state and an older Frontier file - the old
        answer at every clock, from one build."""
        for days in (None, 90):
            with self.subTest(days=days):
                qs = {"days": days} if days else {}
                self.now = T0
                self.call("/api/statistics", **qs)
                with self.builds() as bs:
                    for step, (dt, legal) in enumerate(((0, "Clean"), (61, "Wanted"), (601, "Clean"))):
                        self.now, self.extra = T0 + dt, {"legal": legal}
                        new = self.call("/api/statistics", **qs)
                        self.assertEqual(dump(new), dump(self.old(days)), "step %d" % step)
                        self.assertEqual(new["crime"]["live"]["legal"], legal)
                        self.assertEqual(new["carrier_money"]["frontier"]["age_s"], 3600 + dt, "the file's age now")
                self.assertEqual(bs.call_count, 0, "built once, before the clock moved")
        self.check("10 minutes on")

    def test_across_the_period_start(self):
        """A Statistics event 30 s after the 30-day cut of T0: before, at
        and after the cut passes it the answer is the old one; the cached
        part is rebuilt when it passes, not every minute."""
        self.assertIn(_ts("2026-10-21T12:00:30"), self.app.archive.timestamps())
        self.assertEqual(T0 - 30 * 86400, _ts("2026-10-21T12:00:00"))
        seen = []
        for dt in (0, 10, 30, 31, 60, 90):
            self.now = T0 + dt
            new = self.call("/api/statistics", days=30)
            self.assertEqual(dump(new), dump(self.old(30)), "T0 + %d s" % dt)
            seen.append(new["since_ts"])
            with self.app._cache_lock:
                seen.append(self.app._cache["statistics:30"][0][2])
        cuts = seen[1::2]
        self.assertEqual(len(set(cuts)), 3, "before, at and after the event: three cached parts")
        self.assertNotEqual(seen[0], seen[-2], "the baseline moved past the event")

    def test_kepler_and_orbit_without_rebuild(self):
        def row(out, key):
            return next(r for r in out["learning"]["reality"] if r["key"] == key)
        first = self.call("/api/statistics")
        self.assertIsNone(row(first, "kepler")["value"])
        with self.builds() as bs:
            self.kepler = {"ok_pct": 96.5, "systems": 12, "checked": 40, "moons_checked": 0}
            got = self.call("/api/statistics")
            self.assertIn("96.5", row(got, "kepler")["value"])
            self.assertEqual(dump(got), dump(self.old(None)))
            self.orbit = {"ok_pct": 91.0, "systems": 8, "days": 3.5, "n": 20}
            got = self.call("/api/statistics")
            self.assertEqual(row(got, "orbit")["pct"], 91.0)
            self.assertEqual(dump(got), dump(self.old(None)))
        self.assertEqual(bs.call_count, 0)

    def test_new_journal_state_rebuilds(self):
        self.call("/api/statistics")
        append(self.tmp, JOURNAL, JUMP)
        self.app.archive.refresh(force=True)
        with self.builds() as bs:
            self.assertEqual(dump(self.call("/api/statistics")), dump(self.old(None)))
        self.assertEqual(bs.call_count, 1)

    def test_failed_learning_step_as_before(self):
        """A LEARNING STATUS part that fails: learning None and the parts
        after it missing, as the old build had it."""
        for target in ("fis.learn.find_odds", "fis.learn.model_status", "fis.learn.exist_status"):
            with self.subTest(target=target), mock.patch(target, side_effect=ValueError("broken")):
                with self.app._cache_lock:
                    self.app._cache.clear()
                new = self.call("/api/statistics")
                self.assertIsNone(new["learning"])
                self.assertEqual(dump(new), dump(self.old(None)))

    def test_cached_part_untouched(self):
        self.call("/api/statistics", days=90)
        with self.app._cache_lock:
            before = dump(self.app._cache["statistics:90"][1])
        self.extra = {"legal": "Wanted"}
        self.now = T0 + 120
        self.call("/api/statistics", days=90)
        with self.app._cache_lock:
            self.assertEqual(dump(self.app._cache["statistics:90"][1]), before)


def _hms(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class ReviewClockTest(unittest.TestCase):
    """F6 review: Music line + clock moved = the answer of a fresh FIS."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-f6r-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.now = T0
        p = mock.patch("time.time", side_effect=lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        extra = [
            # a ship sent for, 10 minutes on the way
            {"timestamp": _hms(T0 - 60), "event": "StoredShips", "StationName": "Port Q", "StarSystem": "F4 Hop 2",
             "MarketID": 129, "ShipsHere": [],
             "ShipsRemote": [{"ShipID": 12, "ShipType": "eagle", "StarSystem": "Far", "Value": 1}]},
            {"timestamp": _hms(T0 - 30), "event": "ShipyardTransfer", "ShipType": "Eagle", "ShipID": 12,
             "System": "Far", "ShipMarketID": 9, "MarketID": 129, "TransferTime": 600},
            # the own carrier jumps: departure a minute from now
            {"timestamp": _hms(T0 - 600), "event": "CarrierJumpRequest", "CarrierType": "FleetCarrier",
             "CarrierID": 3700000004, "SystemName": "F4 Hop 3", "SystemAddress": 9003, "BodyID": 0,
             "DepartureTime": _hms(T0 + 60)},
        ]
        write_journal(self.tmp, extra=extra)
        self.db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))

    def app(self):
        cfg = make_cfg(self.db, self.tmp)
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        app = App(cfg, live=fed_tracker(self.tmp), db=Database(self.db))
        app.archive.refresh(force=True)
        app.archive.ready()
        p = mock.patch.object(app, "live_state", lambda: {"status": {"balance": 6400000}})
        p.start()
        self.addCleanup(p.stop)
        return app

    def call(self, app, path, **qs):
        h = _Stub(app)
        h._api(path, {k: [str(v)] for k, v in qs.items()})
        return h.out

    def music(self, app):
        rev = app.archive.rev
        append(self.tmp, JOURNAL, _line(_hms(self.now), "Music", MusicTrack="Exploration"))
        app.archive.refresh(force=True)
        self.assertEqual(app.archive.rev, rev, "a Music line: the same revision")

    def test_ship_transfer_arrives(self):
        app = self.app()
        ships = {s["id"]: s for s in app.archive.fleet()["ships"]}
        self.assertTrue(ships[12]["in_transit"])
        self.assertNotIn("_transit_until", ships[12])
        self.music(app)
        self.now = T0 + 600
        got = app.archive.fleet()
        self.assertFalse({s["id"]: s for s in got["ships"]}[12]["in_transit"], "arrived")
        self.assertEqual(dump(got), dump(self.app().archive.fleet()))
        self.now = T0 + 300
        self.assertEqual(dump(app.archive.fleet()), dump(self.app().archive.fleet()))
        self.assertEqual(dump(self.call(app, "/api/ledger/statement")),
                         dump(self.call(self.app(), "/api/ledger/statement")))

    def test_galaxy_carrier_and_period(self):
        app = self.app()
        for days in (None, 7):
            qs = {"days": days} if days else {}
            self.now = T0
            self.call(app, "/api/galaxy", **qs)          # the first build may touch the database (its WAL)
            first = self.call(app, "/api/galaxy", **qs)
            self.assertNotEqual((first["carrier_now"] or {}).get("system"), "F4 Hop 3")
            self.music(app)
            for dt in (61 + 300, 7 * 86400 - 3600, 7 * 86400 + 3600):   # past departure; around a jump on day 13
                self.now = T0 + dt
                got = self.call(app, "/api/galaxy", **qs)
                self.assertEqual(got["carrier_now"]["system"], "F4 Hop 3", "the carrier has jumped")
                self.assertEqual(dump(got), dump(self.call(self.app(), "/api/galaxy", **qs)),
                                 "days=%s +%d s" % (days, dt))

    def test_dailypnl_closes_at_the_minute(self):
        app = self.app()
        qs = {"view": "day", "at": "2026-11-20"}
        self.call(app, "/api/dailypnl", **qs)
        first = self.call(app, "/api/dailypnl", **qs)
        self.music(app)
        self.now = T0 + 120
        got = self.call(app, "/api/dailypnl", **qs)
        self.assertEqual(dump(got), dump(self.call(self.app(), "/api/dailypnl", **qs)))
        self.assertNotEqual(dump(got), dump(first), "the books close at the time asked")

    def test_rhino_rig_at_the_time_asked(self):
        from fis import displaysurface, mining
        app = self.app()
        last = T0 - 10

        def hold(live, cargo=None, evs=None, now=None):
            if "rhino" not in ((live or {}).get("vehicle") or ""):
                return None
            t = time.time() if now is None else now
            return {"used": 4, "rig": {"collecting": t - last <= 120}}
        live = {"vehicle": "rhino", "status": {"cargo": 4}, "system": {"id64": fx.SYS_ID}}
        with mock.patch.object(mining, "rhino_hold", hold):
            displaysurface.surface_answer(app, live, fx.SYS_ID, None)
            a = displaysurface.surface_answer(app, live, fx.SYS_ID, None)
            self.assertTrue(a["rhino"]["rig"]["collecting"])
            self.music(app)
            self.now = T0 + 600
            b = displaysurface.surface_answer(app, live, fx.SYS_ID, None)
            self.assertFalse(b["rhino"]["rig"]["collecting"], "off the rig by now")
            fresh = displaysurface.surface_answer(self.app(), live, fx.SYS_ID, None)
        self.assertEqual(dump(b), dump(fresh))


if __name__ == "__main__":
    unittest.main()
