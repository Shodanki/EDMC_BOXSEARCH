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
        out["learning"]["forecast"] = app.forecasts()
        out["learning"]["scoop"] = app.scoop()
        out["bio_rates"] = app.cached("bio_rates", (app.db.mtime(), app.archive.rev),
                                      lambda: learn.bio_rates(app.db, extra=app.archive_planets()))
        from fis.shipview import _bodyvalue
        out["sessions"] = stats.play_sessions(app.archive.events(), _bodyvalue(), app.archive.organic_values())
        evs = app.archive.events()
        out["systime"] = systime.build(evs, app.db, app.archive.commander()[0])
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


if __name__ == "__main__":
    unittest.main()
