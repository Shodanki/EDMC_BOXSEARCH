# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""COMMUNITY GOALS (Z1): the joined goals from the journal - none, one
expired, several, joined / rewarded / left, and the route."""

import json
import os
import unittest

from fis import cgoals
from fis.live import parse_ts

NOW = parse_ts("2026-12-06T12:00:00Z")


def _goal(cid, title, expiry, total=1000, mine=10, tier="Tier 2", top="Tier 5", complete=False, band=50):
    return {"CGID": cid, "Title": title, "SystemName": "Test Alpha", "MarketName": "Test Port",
            "Expiry": expiry, "IsComplete": complete, "CurrentTotal": total, "PlayerContribution": mine,
            "NumContributors": 300, "TopTier": {"Name": top, "Bonus": ""}, "TopRankSize": 10,
            "PlayerInTopRank": False, "TierReached": tier, "PlayerPercentileBand": band, "Bonus": 5000}


def _cg(ts, *goals):
    return {"timestamp": ts, "event": "CommunityGoal", "CurrentGoals": list(goals)}


class CommunityGoalTest(unittest.TestCase):
    def test_no_event(self):
        out = cgoals.build([{"timestamp": "2026-12-01T10:00:00Z", "event": "FSDJump"}], now=NOW)
        self.assertEqual((out["goals"], out["active"], out["ended"]), ([], 0, 0))

    def test_newest_entry_counts(self):
        evs = [_cg("2026-12-01T10:00:00Z", _goal(1, "Build", "2026-12-10T07:00:00Z", mine=10, tier="Tier 1")),
               _cg("2026-12-03T10:00:00Z", _goal(1, "Build", "2026-12-10T07:00:00Z", mine=250, tier="Tier 3"))]
        g, = cgoals.build(evs, now=NOW)["goals"]
        self.assertEqual((g["state"], g["contribution"], g["tier"], g["top_tier"], g["percentile"]),
                         ("active", 250, 3, 5, 50))
        self.assertEqual(g["seen"], parse_ts("2026-12-03T10:00:00Z"))
        self.assertEqual(g["left_s"], round(parse_ts("2026-12-10T07:00:00Z") - NOW))

    def test_expired_and_complete(self):
        evs = [_cg("2026-11-20T10:00:00Z", _goal(2, "Old", "2026-11-25T07:00:00Z")),
               _cg("2026-11-28T10:00:00Z", _goal(3, "Done", "2026-11-30T07:00:00Z", complete=True)),
               _cg("2026-09-01T10:00:00Z", _goal(4, "Ancient", "2026-09-05T07:00:00Z", complete=True))]
        out = cgoals.build(evs, now=NOW)
        self.assertEqual([(g["id"], g["state"]) for g in out["goals"]], [(3, "complete"), (2, "expired")])
        self.assertEqual((out["active"], out["ended"]), (0, 2))          # 4 ended > KEEP_DAYS ago

    def test_several_goals_soonest_first(self):
        evs = [_cg("2026-12-05T10:00:00Z",
                   _goal(5, "Late", "2026-12-20T07:00:00Z"), _goal(6, "Soon", "2026-12-08T07:00:00Z")),
               _cg("2026-11-20T10:00:00Z", _goal(7, "Past", "2026-11-26T07:00:00Z", complete=True))]
        out = cgoals.build(evs, now=NOW)
        self.assertEqual([g["title"] for g in out["goals"]], ["Soon", "Late", "Past"])
        self.assertEqual(out["active"], 2)

    def test_join_reward_discard(self):
        evs = [{"timestamp": "2026-11-01T10:00:00Z", "event": "CommunityGoalJoin", "CGID": 8, "Name": "Joined only",
                "System": "Test Beta"},
               _cg("2026-11-02T10:00:00Z", _goal(9, "Paid", "2026-11-20T07:00:00Z", complete=True)),
               {"timestamp": "2026-11-21T10:00:00Z", "event": "CommunityGoalReward", "CGID": 9, "Name": "Paid",
                "System": "Test Alpha", "Reward": 1200000},
               {"timestamp": "2026-12-02T10:00:00Z", "event": "CommunityGoalJoin", "CGID": 10, "Name": "Left",
                "System": "Test Gamma"},
               {"timestamp": "2026-12-03T10:00:00Z", "event": "CommunityGoalDiscard", "CGID": 10, "Name": "Left",
                "System": "Test Gamma"}]
        out = cgoals.build(evs, now=NOW)
        by = {g["id"]: g for g in out["goals"]}
        self.assertEqual(by[8]["state"], "active")                       # no expiry known yet
        self.assertEqual((by[8]["title"], by[8]["system"]), ("Joined only", "Test Beta"))
        self.assertEqual((by[9]["state"], by[9]["reward"]), ("complete", 1200000))
        self.assertEqual(by[10]["state"], "left")

    def test_at_most_max_ended(self):
        evs = [_cg("2026-12-01T10:00:00Z", _goal(100 + i, "E%d" % i, "2026-12-0%dT07:00:00Z" % (i + 1), complete=True))
               for i in range(cgoals.MAX_ENDED + 2)]
        out = cgoals.build(evs, now=NOW)
        self.assertEqual(len(out["goals"]), cgoals.MAX_ENDED)
        self.assertEqual(out["ended"], cgoals.MAX_ENDED + 2)

    def test_broken_entries(self):
        evs = [_cg("2026-12-01T10:00:00Z", {"Title": "no id"}, "junk"),
               {"event": "CommunityGoal"}, {"event": "CommunityGoalReward"}]
        self.assertEqual(cgoals.build(evs, now=NOW)["goals"], [])
        self.assertIsNone(cgoals.tier_no(None))
        self.assertEqual(cgoals.tier_no("Tier 12"), 12)

    def test_archive_keeps_the_events(self):
        from fis import fleet
        for ev in ("CommunityGoal", "CommunityGoalJoin", "CommunityGoalReward", "CommunityGoalDiscard"):
            self.assertIn(ev, fleet.EVENTS)

    def test_route(self):
        from fis import server
        self.assertIn("/api/cgoals", server._GET_ROUTES)

    def test_api_over_http(self):
        """/api/cgoals answers from the journal folder the FIS reads."""
        import json
        import os
        import shutil
        import tempfile
        import threading
        import urllib.request
        from fis.data import Database
        from fis.server import App, make_server
        from tests import fixtures as fx
        from tests.test_api import fed_tracker, make_cfg
        tmp = tempfile.mkdtemp(prefix="fis-cg-")
        self.addCleanup(shutil.rmtree, tmp, True)
        lines = [{"timestamp": "2026-11-04T19:59:59Z", "event": "Commander", "FID": "F1", "Name": "Test"},
                 _cg("2099-01-01T10:00:00Z", _goal(11, "Far future", "2099-02-01T07:00:00Z"))]
        with open(os.path.join(tmp, "Journal.2026-11-04T200000.01.log"), "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(e) + chr(10) for e in lines)
        db = Database(fx.make_db(os.path.join(tmp, "db.sqlite")))
        srv = make_server(App(make_cfg(db.path, tmp), live=fed_tracker(tmp), db=db), host="127.0.0.1", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with urllib.request.urlopen("http://127.0.0.1:%d/api/cgoals" % srv.server_address[1], timeout=5) as r:
            js = json.loads(r.read())
        self.assertEqual(([g["title"] for g in js["goals"]], js["active"]), (["Far future"], 1))


WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def _src(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


class CgTabTest(unittest.TestCase):
    """User 06.12.: a goal can be trade, combat, data ... - CG is its own tab, not part of TRADE."""

    def test_own_tab_and_view(self):
        html = _src("index.html")
        self.assertIn('data-view="cg" data-i18n="CG"', html)
        self.assertIn('<section id="view-cg" class="view" data-view="cg"', html)
        app = _src("js", "app.js")
        self.assertIn('import * as cg from "./views/cg.js";', app)
        self.assertRegex(app, r"const VIEWS = \{[^}]*\bcg\b")

    def test_trade_no_longer_shows_goals(self):
        self.assertNotIn("cgcard", _src("js", "views", "trade.js"))
        self.assertIn("cgFrame", _src("js", "views", "cg.js"))

    def test_time_left_does_not_wrap(self):
        # browser check 06.12.: "3 d 23 h left" broke after "23" on a phone
        self.assertIn('.replace(/ /g, "\\u00a0")', _src("js", "views", "cgcard.js"))

    def test_note_says_journal_only_and_joined_only(self):
        # user 11.12.: say on the CG page when data appears - only from the
        # journal, and only for a goal you signed up for (a running goal you
        # have not joined is not in the journal) - with goals shown or not
        card, view = _src("js", "views", "cgcard.js"), _src("js", "views", "cg.js")
        self.assertIn("export function cgNote(", card)
        self.assertIn("cgNote(data)", card)
        self.assertIn("cgNote(data)", view)
        note = "Only from your journal: a goal appears here once you have signed up for it at a station."
        self.assertIn(note, card)
        # framed like the SYSTEM map note (tac-note), readable in every theme
        self.assertIn('class: "cg-note small"', card)
        self.assertIn(".cg-note { color: var(--amber); border: 1px dashed", _src("css", "fis.css"))
        i18n = _src("js", "i18n.js")
        for key in (note, "Goals you have not joined are not in the journal, so a running goal only shows here "
                          "after you join it.",
                    "The game then updates it when you log in or open its panel at a station; \"as of\" says when. "
                    "Ended goals stay {d} days."):
            self.assertIn(json.dumps(key) + ":", i18n)

    def test_full_width_and_tab_bar_wraps(self):
        # browser check 06.12. at 1024 px: CG sat in a narrow column, and the
        # tab bar made the page wider than the tablet (last tab cut off)
        self.assertIn("stat-grid scroll cg-grid", _src("js", "views", "cg.js"))
        css = _src("css", "fis.css")
        self.assertIn(".cg-grid { grid-template-columns: minmax(0, 1fr); }", css)
        self.assertIn("#tabs { display: flex; flex-wrap: wrap;", css)
        self.assertIn(".lay-phone #tabs { overflow-x: auto; flex-wrap: nowrap; }", css)


if __name__ == "__main__":
    unittest.main()
