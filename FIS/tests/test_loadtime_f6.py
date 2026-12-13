# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F6 (5.4): fewer invalidations, no double work.

(a) The archive's revision rises only when the kept events change: a journal
    line the filter drops (``Music``) or half a line leaves it, a kept event
    (``FSDJump``) raises it by one, a crime event kept slim raises it too.
    Every answer built from the archive is that of a fresh archive."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from fis import fleet, stats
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


if __name__ == "__main__":
    unittest.main()
