# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""STATISTICS > CMDR STATUS (5.3.0): the own crime record after game 4.5 -
the Statistics event's Crime and Smuggling sections over the period, the
crimes and payments in the journals, the legal state, and new crime data
the game starts to write. Invented numbers."""

import json
import os
import tempfile
import unittest

from fis import fleet as fl, stats
from fis.live import LiveTracker, parse_ts

# a Statistics event from before game 4.5: the old Crime fields only
OLD_CRIME = {"Notoriety": 0, "Fines": 3, "Total_Fines": 1200, "Bounties_Received": 1, "Total_Bounties": 800,
             "Highest_Bounty": 800, "Total_Murders": 0, "Data_Stolen": 0, "Goods_Stolen": 0}
NEW_CRIME = {"Fines": 5, "Total_Fines": 2000, "Bounties_Received": 1, "Total_Bounties": 800, "Highest_Bounty": 800,
             "PP2_Fines": 0, "PP2_Total_Fines": 0, "PP2_Bounties_Received": 0, "PP2_Total_Bounties": 0,
             "PP2_Highest_Bounty": 0, "pfb_received": 0, "pfb_total": 0, "pfb_highest": 0,
             "Total_Cleared_Unclaimed_Bounties": 2, "Total_Cleared_Unclaimed_Crimes": 1,
             "Payoff_shipscan_Count": 1, "Payoff_shipscan_Total": 350, "Payoff_contact_Count": 0,
             "Payoff_contact_Total": 0, "Payoff_underworld_Count": 0, "Payoff_underworld_Total": 0,
             "Piracy_Demands_Total": 0, "Piracy_Demands_Trustworthy": 0,
             "Malware_Uploaded": 0, "Settlements_State_Shutdown": 0, "Production_Sabotage": 0,
             "Production_Theft": 0, "Total_Murders": 0, "Citizens_Murdered": 0, "Omnipol_Murdered": 0,
             "Guards_Murdered": 0, "Data_Stolen": 0, "Goods_Stolen": 0, "Sample_Stolen": 0, "Total_Stolen": 0,
             "Turrets_Destroyed": 0, "Turrets_Overloaded": 0, "Turrets_Total": 0, "Value_Stolen_StateChange": 0,
             "Profiles_Cloned": 0}
SMUGGLING = {"Black_Markets_Traded_With": 2, "Black_Markets_Profits": 90000, "Resources_Smuggled": 12,
             "Average_Profit": 7500, "Highest_Single_Transaction": 40000}
NEW_SMUGGLING = dict(SMUGGLING, stolenGoods_Profits=0, stolenGoods_Qty=0, stolenGoods_Highest_Single_Transaction=0,
                     stolenGoods_Highest_ProfitPerItem=0, stolenGoods_Average_Profit=0, illegalGoods_Profits=5000,
                     illegalGoods_Qty=4, illegalGoods_Highest_Single_Transaction=5000,
                     illegalGoods_Highest_ProfitPerItem=1250, illegalGoods_Average_Profit=1250)


def _stat(ts, crime, smuggling=None):
    e = {"timestamp": ts, "event": "Statistics", "Crime": dict(crime)}
    if smuggling is not None:
        e["Smuggling"] = dict(smuggling)
    return e


def _ev(ts, ev, **kw):
    return dict({"timestamp": ts, "event": ev}, **kw)


NOW = parse_ts("2026-12-12T12:00:00Z")


class CrimeFiguresTest(unittest.TestCase):
    def test_period_and_total(self):
        evs = [_stat("2026-11-01T10:00:00Z", dict(NEW_CRIME, Fines=2, Total_Fines=500), SMUGGLING),
               _stat("2026-12-10T10:00:00Z", NEW_CRIME, NEW_SMUGGLING)]
        c = stats.crime_status(evs, days=30, now=NOW)
        self.assertEqual(c["crime"]["Fines"], {"total": 5, "period": 3})
        self.assertEqual(c["crime"]["Total_Fines"], {"total": 2000, "period": 1500})
        self.assertEqual(c["crime"]["Payoff_shipscan_Total"], {"total": 350, "period": 0})
        # a highest value is no sum: no "in the period" for it
        self.assertEqual(c["crime"]["Highest_Bounty"], {"total": 800, "period": None})
        self.assertEqual(c["smuggling"]["Black_Markets_Traded_With"], {"total": 2, "period": 0})
        self.assertEqual(c["since_ts"], parse_ts("2026-11-01T10:00:00Z"))
        self.assertTrue(c["has_stats"])

    def test_period_is_the_statistics_baseline(self):
        """The same baseline as the other STATISTICS sections: the last
        Statistics event at or before the start of the period."""
        evs = [_stat("2026-11-01T10:00:00Z", dict(NEW_CRIME, Fines=1)),
               _stat("2026-12-01T10:00:00Z", dict(NEW_CRIME, Fines=4)),
               _stat("2026-12-10T10:00:00Z", NEW_CRIME)]
        self.assertEqual(stats.crime_status(evs, days=30, now=NOW)["crime"]["Fines"]["period"], 4)
        self.assertEqual(stats.crime_status(evs, days=7, now=NOW)["crime"]["Fines"]["period"], 1)
        self.assertEqual(stats.crime_status(evs, now=NOW)["crime"]["Fines"]["period"], 4)     # all time

    def test_missing_fields_are_none(self):
        """An older Statistics event lacks the 4.5 fields: "–", not 0; a
        baseline from before 4.5 gives no "in the period" for them."""
        old_only = stats.crime_status([_stat("2026-11-01T10:00:00Z", OLD_CRIME, SMUGGLING)], now=NOW)
        self.assertEqual(old_only["crime"]["PP2_Fines"], {"total": None, "period": None})
        self.assertEqual(old_only["crime"]["Fines"], {"total": 3, "period": 0})
        self.assertEqual(old_only["smuggling"]["illegalGoods_Profits"], {"total": None, "period": None})
        evs = [_stat("2026-11-01T10:00:00Z", OLD_CRIME, SMUGGLING), _stat("2026-12-10T10:00:00Z", NEW_CRIME, NEW_SMUGGLING)]
        c = stats.crime_status(evs, days=90, now=NOW)
        self.assertEqual(c["crime"]["Total_Cleared_Unclaimed_Bounties"], {"total": 2, "period": None})
        self.assertEqual(c["crime"]["Fines"], {"total": 5, "period": 2})
        self.assertEqual(c["smuggling"]["illegalGoods_Profits"], {"total": 5000, "period": None})
        # the older smuggling fields only when the game writes them
        self.assertEqual(c["smuggling"]["Resources_Smuggled"], {"total": 12, "period": 0})
        no_old = stats.crime_status([_stat("2026-12-10T10:00:00Z", NEW_CRIME, {"Black_Markets_Traded_With": 0})],
                                    now=NOW)
        self.assertNotIn("Resources_Smuggled", no_old["smuggling"])
        self.assertIn("stolenGoods_Qty", no_old["smuggling"])

    def test_on_foot_all_zero_is_one_line(self):
        c = stats.crime_status([_stat("2026-12-10T10:00:00Z", NEW_CRIME)], now=NOW)
        self.assertTrue(c["on_foot_clean"])
        self.assertEqual(c["on_foot"]["Total_Murders"], {"total": 0, "period": 0})
        c = stats.crime_status([_stat("2026-12-10T10:00:00Z", dict(NEW_CRIME, Data_Stolen=2))], now=NOW)
        self.assertFalse(c["on_foot_clean"])
        # no on-foot field at all: nothing to say, not "no offences"
        c = stats.crime_status([_stat("2026-12-10T10:00:00Z", {"Fines": 0})], now=NOW)
        self.assertFalse(c["on_foot_clean"])

    def test_no_statistics(self):
        c = stats.crime_status([_ev("2026-12-10T10:00:00Z", "PayFines", Amount=100)], now=NOW)
        self.assertFalse(c["has_stats"])
        self.assertEqual(c["crime"]["Fines"], {"total": None, "period": None})
        self.assertFalse(c["on_foot_clean"])
        self.assertEqual(len(c["history"]), 1)


class CrimeHistoryTest(unittest.TestCase):
    def test_order_rows_and_bounty_left_out(self):
        evs = [_ev("2026-12-09T10:00:00Z", "FSDJump", StarSystem="Alpha"),
               _ev("2026-12-09T10:01:00Z", "CommitCrime", CrimeType="collidedAtSpeedInNoFireZone",
                   Faction="Alpha Group", Fine=400),
               _ev("2026-12-09T10:02:00Z", "Bounty", Rewards=[{"Faction": "X", "Reward": 9000}], TotalReward=9000),
               _ev("2026-12-09T10:03:00Z", "CommitCrime", CrimeType="assault", Faction="Alpha Group", Bounty=800),
               _ev("2026-12-09T11:00:00Z", "Location", StarSystem="Beta"),
               _ev("2026-12-09T11:01:00Z", "PayFines", Amount=400, AllFines=True, Faction="Alpha Group"),
               _ev("2026-12-09T11:02:00Z", "PayBounties", Amount=800, Faction="Alpha Group",
                   Faction_Localised="Alpha Group (loc)", BrokerPercentage=25.0),
               _ev("2026-12-09T11:03:00Z", "PayLegacyFines", Amount=50)]
        h = stats.crime_status(evs, now=NOW)["history"]
        self.assertEqual([r["event"] for r in h], ["PayLegacyFines", "PayBounties", "PayFines", "CommitCrime",
                                                   "CommitCrime"])
        self.assertEqual(h[-1], {"ts": parse_ts("2026-12-09T10:01:00Z"), "event": "CommitCrime",
                                 "crime": "collidedAtSpeedInNoFireZone", "faction": "Alpha Group", "fine": 400,
                                 "bounty": None, "amount": None, "system": "Alpha"})
        self.assertEqual(h[-2]["bounty"], 800)
        self.assertEqual(h[1]["faction"], "Alpha Group (loc)")
        self.assertEqual((h[1]["amount"], h[1]["system"]), (800, "Beta"))

    def test_fifty_newest(self):
        evs = [_ev("2026-12-%02dT10:%02d:00Z" % (1 + i // 60, i % 60), "CommitCrime", CrimeType="fireInNoFireZone",
                   Faction="F", Fine=i) for i in range(70)]
        h = stats.crime_status(evs, now=NOW)["history"]
        self.assertEqual(len(h), 50)
        self.assertEqual((h[0]["fine"], h[-1]["fine"]), (69, 20))
        self.assertEqual(stats.crime_status([], now=NOW)["history"], [])


class CrimeDiscoveryTest(unittest.TestCase):
    """New crime data the game starts to write (crime tier, notoriety):
    counted from the journals, so 5.4 knows when they appear."""

    def test_unknown_crime_event_counted_from_the_archive(self):
        lines = [_ev("2026-12-09T10:00:00Z", "Commander", FID="F1", Name="X"),
                 _ev("2026-12-09T10:00:01Z", "CommitCrime", CrimeType="assault", Faction="A", Bounty=200),
                 _ev("2026-12-09T10:00:02Z", "CrimeTierChanged", Tier=2),
                 _ev("2026-12-09T10:00:03Z", "Bounty", TotalReward=100),
                 _ev("2026-12-09T10:00:04Z", "CrimeVictim", Offender="Y", CrimeType="assault", Fine=100),
                 _ev("2026-12-09T10:00:05Z", "MiningRefined", Type="gold"),
                 _ev("2026-12-09T10:00:06Z", "Music", MusicTrack="Combat"),
                 _ev("2026-12-09T10:00:07Z", "CrimeTierChanged", Tier=0)]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Journal.2026-12-09T100000.01.log"), "w", encoding="utf-8") as fh:
                for e in lines:
                    fh.write(json.dumps(e) + "\n")
            evs = fl.Archive(d).events()
        names = [e["event"] for e in evs]
        self.assertIn("CommitCrime", names)                    # fleet.EVENTS keeps it
        self.assertNotIn("Music", names)
        seen = [e for e in evs if e["event"] == "CrimeTierChanged"]
        self.assertEqual(len(seen), 2)
        self.assertNotIn("Tier", seen[0])                     # kept slim: name and time only
        c = stats.crime_status(evs, now=NOW)
        self.assertEqual(c["new_events"], {"CrimeTierChanged": 2})
        self.assertEqual([r["event"] for r in c["history"]], ["CommitCrime"])

    def test_known_events_are_not_new(self):
        known = ("CommitCrime", "PayFines", "PayBounties", "PayLegacyFines", "Bounty", "CrimeVictim", "MiningRefined")
        evs = [_ev("2026-12-09T10:00:00Z", e) for e in known]
        self.assertEqual(stats.crime_status(evs, now=NOW)["new_events"], {})


class CrimeLiveTest(unittest.TestCase):
    def test_live_legal_security_and_new_status_keys(self):
        lt = LiveTracker("unused")
        lt.feed({"timestamp": "2026-12-09T10:00:00Z", "event": "FSDJump", "StarSystem": "Alpha",
                 "SystemAddress": 7, "StarPos": [0, 0, 0], "SystemSecurity": "$SYSTEM_SECURITY_high;",
                 "SystemSecurity_Localised": "High Security", "SystemGovernment": "$government_Democracy;",
                 "SystemGovernment_Localised": "Democracy"})
        lt.feed_status({"timestamp": "2026-12-09T10:00:05Z", "event": "Status", "Flags": 0,
                        "LegalState": "Speeding", "Notoriety": 2, "CrimeTier": 1, "Fuel": {}})
        c = stats.crime_live(lt.snapshot())
        self.assertEqual(c["legal"], "Speeding")
        self.assertEqual((c["security"], c["government"], c["system"]), ("High Security", "Democracy", "Alpha"))
        self.assertEqual(c["status_keys"], {"Notoriety": 2, "CrimeTier": 1})

    def test_security_falls_back_to_the_game_code(self):
        lt = LiveTracker("unused")
        lt.feed({"timestamp": "2026-12-09T10:00:00Z", "event": "Location", "StarSystem": "Beta",
                 "SystemAddress": 8, "StarPos": [0, 0, 0], "SystemSecurity": "$SYSTEM_SECURITY_anarchy;"})
        c = stats.crime_live(lt.snapshot())
        self.assertEqual((c["security"], c["government"], c["legal"], c["status_keys"]),
                         ("$SYSTEM_SECURITY_anarchy;", None, None, {}))
        self.assertEqual(stats.crime_live({}), {"legal": None, "security": None, "government": None,
                                                "system": None, "status_keys": {}})


class CrimeViewTest(unittest.TestCase):
    """The sub-tab in STATISTICS: its pane, frames and the 4.5 source."""

    def test_pane_and_frames(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "views", "statistics.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('["cmdrstatus", N_("CMDR STATUS"), ', js)
        self.assertLess(js.index('["trip", N_("TRIP REPORT")'), js.index('["cmdrstatus"'))
        self.assertLess(js.index('["cmdrstatus"'), js.index('["colony", N_("COLONISATION")'))
        with open(os.path.join(root, "web", "js", "views", "cmdrstatus.js"), encoding="utf-8") as fh:
            view = fh.read()
        self.assertIn("https://www.elitedangerous.com/news/updates/4-5-0-0", view)
        self.assertIn('rel: "noopener noreferrer"', view)
        for f in ("cmdrNow", "crimeRecord", "onFoot", "smuggling", "crimeLog", "lawNotes"):
            self.assertIn(f + ": () => ", js)

    def _read(self, *parts):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", *parts), encoding="utf-8") as fh:
            return fh.read()

    def test_reachable_without_statistics(self):
        """Review 11.12.: with no Statistics event STATISTICS stops at "NO
        STATISTICS YET" - CMDR STATUS still shows (history, live, the 4.5
        note); the Statistics frames say there is none yet."""
        js = self._read("js", "views", "statistics.js")
        start = js.index("if (!data || data.empty) {")
        empty = js[start:js.index("    return;\n  }", start)]
        self.assertIn('pane("cmdrstatus")', empty)
        self.assertIn("data.crime", empty)
        view = self._read("js", "views", "cmdrstatus.js")
        for f in ("crimeRecord", "smuggling"):
            body = view[view.index("export function " + f + "("):]
            body = body[:body.index("\n}\n")]
            self.assertIn("!C.has_stats", body)
            self.assertIn("noStats(", body)
        self.assertIn('t("NO STATISTICS YET")', view)

    def test_wording(self):
        """Review 11.12.: bounties ON the commander, not rewards; the credits
        column is "paid" ("amount" is a quantity in German); German says
        Strafen, as the older texts do."""
        from tests.test_i18n import german
        view = self._read("js", "views", "cmdrstatus.js")
        de = german()
        for en, want in (("bounties on you", "Kopfgelder auf dich"),
                         ("highest bounty on you", "höchstes Kopfgeld auf dich"),
                         ("Powerplay bounties on you", "Powerplay-Kopfgelder auf dich"),
                         ("highest Powerplay bounty on you", "höchstes Powerplay-Kopfgeld auf dich"),
                         ("Pilots' Federation bounties on you", "Kopfgelder der Pilots' Federation auf dich"),
                         ("highest Pilots' Federation bounty on you", "höchstes Kopfgeld der Pilots' Federation auf dich"),
                         ("paid", "Betrag"), ("CRIME RECORD", "STRAFEN & KOPFGELDER")):
            self.assertIn('"%s"' % en, view)
            self.assertEqual(de[en], want)
        for old in ('N_("bounties")', 'N_("highest bounty")', 'N_("Powerplay bounties")', 't("amount")'):
            self.assertNotIn(old, view)
        self.assertEqual(de["amount"], "Menge")                 # the other tables keep it
        self.assertNotIn("Bußgeld", " ".join(de.values()))
        self.assertIn("1 Strafen", de["Crime tiers: 0 clean · 1 fines · 2 low: pay at once when scanned · 3 medium: "
                                      "surrender and prison, or a fight · 4 high: combat at once · 5 extreme: combat "
                                      "and reinforcements."])


if __name__ == "__main__":
    unittest.main()
