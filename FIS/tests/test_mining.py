# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""MINING: sessions from the journal; tritium in carrier jumps."""

import copy
import os
import unittest
from unittest import mock

from fis import fleet as fl, mining
from fis.live import parse_ts


def ev(ts, name, **kw):
    return dict({"timestamp": "2026-05-30T%s:00Z" % ts, "event": name}, **kw)


ROCK = {"Materials": [{"Name": "Tritium", "Proportion": 31.5}, {"Name": "Water", "Proportion": 8.0}],
        "Content": "$AsteroidMaterialContent_High;", "Remaining": 100.0}

EVENTS = [
    ev("05:00", "LaunchDrone", Type="Prospector"),            # an older session
    ev("05:01", "MiningRefined", Type="$water_name;", Type_Localised="Water"),
    ev("07:00", "LaunchDrone", Type="Prospector"),
    ev("07:01", "ProspectedAsteroid", **dict(ROCK, Materials=[{"Name": "Tritium", "Proportion": 12.0}],
                                             Content="$AsteroidMaterialContent_Low;")),
    ev("07:02", "LaunchDrone", Type="Prospector"),
    ev("07:03", "ProspectedAsteroid", **ROCK),
    ev("07:04", "LaunchDrone", Type="Collection"),
    ev("07:05", "MiningRefined", Type="$tritium_name;", Type_Localised="Tritium"),
    ev("07:06", "MiningRefined", Type="$tritium_name;", Type_Localised="Tritium"),
    ev("07:07", "MiningRefined", Type="$tritium_name;", Type_Localised="Tritium"),
    ev("07:30", "LaunchDrone", Type="Repair"),                # no mining
]


def _mining_js():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "views",
                           "mining.js"), encoding="utf-8") as fh:
        return fh.read()


class MiningTest(unittest.TestCase):
    def test_last_session(self):
        now = parse_ts("2026-05-30T07:20:00Z")
        s = mining.session(EVENTS, now)
        self.assertEqual(s["start"], parse_ts("2026-05-30T07:00:00Z"))   # 05:01 is two hours earlier
        self.assertTrue(s["active"])
        self.assertEqual(s["tritium"], 3)
        self.assertEqual(s["main"], "tritium")
        self.assertEqual(s["drones"], {"prospector": 2, "collection": 1})
        self.assertEqual(s["asteroids"], 2)
        self.assertEqual(s["best"]["share"], 31.5)
        self.assertEqual(s["best"]["content"], "high")
        self.assertEqual(s["last"]["materials"][0]["key"], "tritium")
        self.assertEqual(s["per_hour"], 9.0)            # 3 t in 20 minutes

    def test_ground_mining_with_the_rhino(self):
        """M2: refining while out in the SRV is a ground session of its own."""
        evs = EVENTS[:-1] + [
            ev("07:10", "LaunchSRV", SRVType="mev_rhino", SRVType_Localised="SRV Rhino"),
            ev("07:12", "MiningRefined", Type="$tantalum_name;", Type_Localised="Tantalum"),
            ev("07:13", "MiningRefined", Type="$tantalum_name;", Type_Localised="Tantalum"),
            ev("07:20", "DockSRV", SRVType="mev_rhino", SRVType_Localised="SRV Rhino"),
            ev("07:25", "MiningRefined", Type="$tritium_name;", Type_Localised="Tritium")]
        hs = mining.sessions(evs, parse_ts("2026-05-30T08:00:00Z"))
        kinds = [(h["kind"], h["vehicle"], h["main"], h["total"]) for h in hs]
        self.assertEqual(kinds, [("space", None, "water", 1), ("space", None, "tritium", 3),
                                 ("ground", "SRV Rhino", "tantalum", 2), ("space", None, "tritium", 1)])
        # the Nomad (LaunchVessel) counts as a vehicle too
        hs2 = mining.sessions([ev("09:00", "LaunchVessel", VesselType="lander01", VesselType_Localised="Nomad"),
                               ev("09:01", "MiningRefined", Type="$gold_name;")])
        self.assertEqual((hs2[0]["kind"], hs2[0]["vehicle"]), ("ground", "Nomad"))

    def test_limpet_ratio_skips_ground(self):
        space = {"total": 100, "kind": "space", "asteroids": 10,
                 "drones": {"prospector": 10, "collection": 30}}
        ground = {"total": 100, "kind": "ground", "asteroids": 0,
                  "drones": {"prospector": 0, "collection": 1}}
        r = mining.limpet_ratio([space, ground])["all"]
        self.assertEqual((r["sessions"], r["ratio"]), (1, 0.4))

    def test_the_refinerys_last_tonnes(self):
        """22.12.2026: 6 t came out 22 s after docking - they belong to the run
        just flown, no new session of 6 t."""
        evs = [{"timestamp": _sec(0), "event": "ProspectedAsteroid", "Materials": []},
               {"timestamp": _sec(10), "event": "MiningRefined", "Type": "$tritium_name;"},
               {"timestamp": _sec(20), "event": "Docked"},
               {"timestamp": _sec(42), "event": "MiningRefined", "Type": "$tritium_name;"},
               {"timestamp": _sec(43), "event": "MiningRefined", "Type": "$tritium_name;"}]
        now = parse_ts(_sec(60))
        ss = mining.sessions(evs, now)
        self.assertEqual([(s["total"], s["active"]) for s in ss], [(3, False)])
        evs += [{"timestamp": _sec(50), "event": "Undocked"},
                {"timestamp": _sec(55), "event": "MiningRefined", "Type": "$tritium_name;"}]
        self.assertEqual([s["total"] for s in mining.sessions(evs, now)], [3, 1], "undocked: a new one")

    def test_the_whole_window_of_the_rate(self):
        """22.12.2026: the last 40 tonnes capped the rate at 240 t/h."""
        evs = [{"timestamp": _sec(0), "event": "ProspectedAsteroid", "Materials": []}]
        evs += [{"timestamp": _sec(1 + 3 * i), "event": "MiningRefined", "Type": "$tritium_name;"} for i in range(150)]
        self.assertEqual(len(mining.session(evs, parse_ts(_sec(460)))["ticks"]), 150)

    def test_ship_hold_out_in_the_srv(self):
        evs = [{"event": "Cargo", "Vessel": "Ship", "Count": 3, "Inventory": [{"Name": "drones", "Count": 2}]},
               {"event": "Cargo", "Vessel": "Ship", "Count": 9}]
        self.assertEqual(mining.ship_hold({"Vessel": "SRV", "Inventory": [{"Name": "gold", "Count": 1}]}, evs),
                         ([{"Name": "drones", "Count": 2}], 9))
        self.assertEqual(mining.ship_hold({"Vessel": "Ship", "Inventory": [{"Name": "gold", "Count": 1}]}, evs),
                         ([{"Name": "gold", "Count": 1}], None))
        self.assertEqual(mining.ship_hold({}, []), ([], None))

    def test_ended_and_none(self):
        s = mining.session(EVENTS, parse_ts("2026-05-30T12:00:00Z"))
        self.assertFalse(s["active"])
        self.assertIsNone(mining.session([ev("07:30", "LaunchDrone", Type="Repair")]))

    def test_sessions_and_hotspots(self):
        hist = mining.sessions(EVENTS, parse_ts("2026-05-30T12:00:00Z"))
        self.assertEqual([h["main"] for h in hist], ["water", "tritium"])     # oldest first

        class FakeDb:
            def query(self, sql, args=()):
                row = lambda m, name, x: {"material": m, "label": None, "count": 1, "body_name": name + " A Ring",
                                          "ring_class": None, "system": name, "id64": 1, "x": x, "y": 0, "z": 0}
                return [row("Platinum", "Far", 50), row("Tritium", "Near", 3), row("Tritium", "Unknown", None)]
        hs = mining.hotspots_near(FakeDb(), (0, 0, 0))
        self.assertEqual([h["system"] for h in hs], ["Near", "Far", "Unknown"])
        self.assertEqual(hs[0]["key"], "tritium")
        self.assertIsNone(hs[2]["ly"])

    def test_limpet_load(self):
        # 0.42 limpets per tonne, 322 t: launched limpets free their space, so
        # 322 * 0.42 = 135.2 -> +5 % = 143 (21.12.2026; 149 with 10 %); at the
        # end ~7 spare, 315 t ore
        self.assertEqual(mining.limpet_load(322, 0.42), {"limpets": 143, "ore": 315})
        self.assertEqual(mining.room_for(120, 0.42), 206)        # 120 t free hold 206 t more ore
        self.assertEqual(mining.limpet_load(0, 0.42), {"limpets": 0, "ore": 0})
        runs = [{"total": 200, "asteroids": 30, "drones": {"prospector": 33, "collection": 55}, "ship_type": "lakonminer"},
                {"total": 5, "asteroids": 1, "drones": {"prospector": 9, "collection": 9}, "ship_type": "lakonminer"}]
        r = mining.limpet_ratio(runs)
        self.assertEqual(r["all"]["ratio"], 0.44)          # the 5 t session tells nothing
        self.assertEqual(r["by_type"]["lakonminer"]["sessions"], 1)
        self.assertEqual(r["all"]["per_rock_prospector"], 1.1)

    def test_limpet_learning(self):
        """MO2 (5.1.0): recent sessions weigh more; once five sessions of the
        hull are in, the plan is their median and no reserve (21.12.2026
        evening, user: "run 155 through"); before that the flat
        LIMPET_RESERVE (5 % since 21.12.2026)."""
        def run(i, lim, t):
            return {"start": 1000.0 * i, "total": t, "kind": "space", "asteroids": 30, "ship_type": "lakonminer",
                    "drones": {"prospector": lim // 3, "collection": lim - lim // 3}}
        # the developer's seven sessions, oldest first (17.11. measure: 0.37-0.47)
        seven = [run(i, lim, t) for i, (lim, t) in enumerate(
            [(89, 241), (97, 208), (89, 197), (105, 244), (126, 272), (112, 279), (103, 275)])]
        r = mining.limpet_ratio(seven)["by_type"]["lakonminer"]
        self.assertEqual(r["ratio"], 0.42)
        self.assertLess(r["recent"], r["ratio"], "the better recent sessions count more")
        self.assertTrue(r["learnt"])
        self.assertEqual(r["need"], 0)
        self.assertEqual((r["median"], r["reserve"]), (0.43, 0.0))
        self.assertEqual(r["spread_of"], 7)
        three = mining.limpet_ratio(seven[:3])["by_type"]["lakonminer"]
        self.assertFalse(three["learnt"])
        self.assertEqual((three["need"], three["reserve"]), (2, mining.LIMPET_RESERVE))
        steady = [run(i, 100, 250) for i in range(6)]
        self.assertEqual(mining.limpet_ratio(steady)["all"]["median"], 0.4)
        rat = mining.limpet_ratio(seven)
        plans = mining._limpet_plans(rat, [{"name": "MINER", "type": "Type-11", "type_key": "lakonminer",
                                            "cargo": 322, "current": False},
                                           {"name": "OTHER", "type": "Type-9", "type_key": "type9",
                                            "cargo": 256, "current": False}], 0)
        self.assertTrue(plans[0]["learnt"] and plans[0]["own"] and plans[0]["sessions"] == 7)
        self.assertEqual(plans[0]["limpets"], 139)          # median 0.43 x 322; 143 with the plain mean and 5 %
        self.assertFalse(plans[1]["learnt"] or plans[1]["own"])
        self.assertEqual(plans[1]["reserve"], mining.LIMPET_RESERVE)

    def test_limpet_spread_robust(self):
        """MO2b (user's test 24.11.): 38 sessions from the EDD history gave
        "spread ±59 %" - one 23 t session with 55 limpets and old technique.
        The spread is the median deviation of the last ten sessions."""
        def run(i, lim, t):
            return {"start": 1000.0 * i, "total": t, "kind": "space", "asteroids": 30, "ship_type": "lakonminer",
                    "drones": {"prospector": lim // 3, "collection": lim - lim // 3}}
        old = [run(i, 180, 260) for i in range(20)]                  # r 0.69, a year ago
        odd = [run(20, 55, 23)]                                      # r 2.4
        new = [run(21 + i, lim, t) for i, (lim, t) in enumerate(
            [(89, 241), (97, 208), (89, 197), (105, 244), (126, 272), (112, 279), (103, 275), (118, 244)])]
        r = mining.limpet_ratio(old + odd + new)["by_type"]["lakonminer"]
        self.assertEqual(r["spread_of"], mining.SPREAD_WINDOW)
        self.assertLess(r["spread"], 0.2, "one odd session and old technique do not blow it up")
        self.assertLessEqual(r["reserve"], mining.LIMPET_RESERVE)
        plans = mining._limpet_plans(mining.limpet_ratio(old + odd + new),
                                     [{"name": "MINER", "type": "Type-11", "type_key": "lakonminer",
                                       "cargo": 322, "current": False}], 0)
        self.assertEqual(plans[0]["spread_of"], mining.SPREAD_WINDOW)

    def test_session_ratio(self):
        """21.12.2026 evening: rocks twice as rich took 0.35 limpets per tonne
        where the plan said 0.49 - the balance takes this session's own rate
        over its finished rocks, drawn to the plan by PRIOR_T tonnes."""
        def rock(n_col, tonnes, t0):
            out = [{"timestamp": _sec(t0), "event": "LaunchDrone", "Type": "Prospector"}]
            out += [{"timestamp": _sec(t0 + 1 + i), "event": "LaunchDrone", "Type": "Collection"} for i in range(n_col)]
            out += [{"timestamp": _sec(t0 + 20 + i), "event": "MiningRefined", "Type": "$tritium_name;"}
                    for i in range(tonnes)]
            return out
        run = rock(3, 12, 0) + rock(3, 12, 100) + rock(3, 12, 200) + rock(3, 0, 300)
        r, rocks = mining.session_ratio(run, 0.49)
        self.assertEqual(rocks, 3, "the rock under the last prospector is not finished")
        self.assertAlmostEqual(r, (12 + 0.49 * mining.PRIOR_T) / (36 + mining.PRIOR_T), places=6)
        self.assertLess(r, 0.49)
        r, rocks = mining.session_ratio([], 0.49)
        self.assertEqual((round(r, 6), rocks), (0.49, 0))

    def test_balance_per_rock(self):
        """While mining you fly on until the hold is full (user, 21.12.2026
        evening) - the balance says how many collectors per rock you mine use
        the limpets up: 125 limpets, 87 t free, 0.331 limpets per tonne at 3.6
        collectors per rock and 0.1 prospectors per tonne (the live session)."""
        b = mining.limpet_balance(125, 87, 0.331, 0, 322, {"c": 3.6, "p": 0.1})
        self.assertEqual((b["state"], b["n"], b["per_rock"], b["now"]), ("over", 82, 7.6, 3.6))
        b = mining.limpet_balance(20, 100, 0.5, 0, 322, {"c": 3.0, "p": 0.1})
        self.assertEqual((b["state"], b["n"], b["per_rock"]), ("short", -80, 0.5))           # 3 x (20/120 - 0.1) / 0.4
        self.assertIsNone(mining.limpet_balance(20, 100, 0.5, 0, 322)["per_rock"], "no rock finished: no target")
        self.assertNotIn("carrier", b, "you do not fly back to the carrier while mining")

    def test_rock_mix(self):
        """Collectors per rock you mine (rocks left alone do not count) and
        prospectors per kept tonne, over the finished rocks."""
        def at(i):
            return _sec(i)
        run = [{"timestamp": at(0), "event": "LaunchDrone", "Type": "Prospector"}]
        run += [{"timestamp": at(1 + i), "event": "LaunchDrone", "Type": "Collection"} for i in range(4)]
        run += [{"timestamp": at(10 + i), "event": "MiningRefined", "Type": "$tritium_name;"} for i in range(10)]
        run += [{"timestamp": at(30), "event": "LaunchDrone", "Type": "Prospector"}]       # left alone
        run += [{"timestamp": at(40), "event": "LaunchDrone", "Type": "Prospector"}]
        run += [{"timestamp": at(41 + i), "event": "LaunchDrone", "Type": "Collection"} for i in range(2)]
        run += [{"timestamp": at(50 + i), "event": "MiningRefined", "Type": "$tritium_name;"} for i in range(10)]
        self.assertIsNone(mining.rock_mix(run[:5]))
        self.assertEqual(mining.rock_mix(run), {"c": 4.0, "p": 0.2})
        run += [{"timestamp": at(70), "event": "LaunchDrone", "Type": "Prospector"}]
        self.assertEqual(mining.rock_mix(run), {"c": 3.0, "p": 0.15})

    def test_plan_counts_ore_aboard(self):
        """Docked at the carrier with ore still aboard: "take N more" counts the
        room left, not the empty hold."""
        def run(i, lim, t):
            return {"start": 1000.0 * i, "total": t, "kind": "space", "asteroids": 30, "ship_type": "lakonminer",
                    "drones": {"prospector": lim // 3, "collection": lim - lim // 3}}
        rat = mining.limpet_ratio([run(i, 100, 250) for i in range(6)])
        ship = [{"name": "MINER", "type": "Type-11", "type_key": "lakonminer", "cargo": 322, "current": True}]
        self.assertEqual(mining._limpet_plans(rat, ship, 60, 0)[0]["diff"], 129 - 60)
        p = mining._limpet_plans(rat, ship, 60, 200)[0]
        self.assertEqual((p["ore_aboard"], p["diff"]), (200, 49 - 60))

    def test_kept_tonnes_and_ejects(self):
        """21.12.2026 (user: full hold, no limpet left, nothing dumped): a
        session counts the ore thrown out and the limpets ejected; the ratio
        is limpets per tonne kept - collecting junk costs limpets."""
        run = EVENTS[2:-1] + [ev("07:08", "MiningRefined", Type="$bromellite_name;", Type_Localised="Bromellite"),
                              ev("07:09", "EjectCargo", Type="bromellite", Count=1, Abandoned=True),
                              ev("07:10", "EjectCargo", Type="drones", Type_Localised="Limpet", Count=8)]
        s = mining.session(run, now=parse_ts("2026-05-30T07:20:00Z"))
        self.assertEqual((s["total"], s["kept"], s["ejected"], s["ejected_limpets"]), (4, 3, {"bromellite": 1}, 8))

        def sess(lim, total, kept):
            return {"total": total, "kept": kept, "asteroids": 10, "drones": {"prospector": 0, "collection": lim}}
        r = mining.limpet_ratio([sess(150, 320, 300)])["all"]
        self.assertEqual((r["ratio"], r["tonnes"], r["collectors"]), (0.5, 300, 150))

    def test_limpet_balance(self):
        """Over or short of a hold that ends full with no limpet left:
        launching x limpets frees x t and brings x/r t - full when
        F + x = x / r."""
        self.assertEqual(mining.limpet_balance(158, 164, 0.49, 0, 322)["n"], 0)     # 0.49 x 322 loaded
        self.assertEqual(mining.limpet_balance(158, 164, 0.49, 0, 322)["state"], "ok")
        b = mining.limpet_balance(28, 4, 0.49, 0, 322)                              # 13:22 today: 28 aboard
        self.assertEqual((b["n"], b["state"]), (24, "over"))
        self.assertEqual(mining.limpet_balance(28, 0, 0.49, 0, 322)["state"], "full")
        b = mining.limpet_balance(10, 60, 0.49, 0, 322)
        self.assertEqual((b["n"], b["state"]), (-48, "short"))
        # collectors out still bring 20 t: they fill part of the 60 t
        self.assertEqual(mining.limpet_balance(10, 60, 0.49, 20, 322)["n"], -28)
        self.assertIsNone(mining.limpet_balance(10, None, 0.49))
        self.assertEqual(mining.limpet_balance(10, 5, 2.0)["n"], -85, "a ratio of 1 or more is capped")

    def test_pending_ore(self):
        now = parse_ts("2026-05-30T07:10:00Z")
        run = [ev("07:09", "LaunchDrone", Type="Collection"), ev("07:08", "LaunchDrone", Type="Collection"),
               ev("07:00", "LaunchDrone", Type="Collection"), ev("07:09", "LaunchDrone", Type="Prospector")]
        # 60 s and 120 s of 240 s working time gone: 3 t x (0.75 + 0.5); the 10-min-old one is done
        self.assertAlmostEqual(mining.pending_ore(run, now, 3.0, 240.0), 3.75)
        self.assertEqual(mining.pending_ore([], now, 3.0, 240.0), 0.0)

    def test_junk(self):
        """A material thrown out in a mining session before is named while it is refined again."""
        before = [{"ejected": {"bromellite": 17}}, {"ejected": {}}]
        now = {"active": True, "main": "tritium", "ejected": {},
               "refined": [{"key": "tritium", "name": "Tritium", "count": 90},
                           {"key": "bromellite", "name": "Bromellite", "count": 4},
                           {"key": "lowtemperaturediamond", "name": "Low Temp. Diamonds", "count": 2}]}
        self.assertEqual(mining._junk(before, now), [{"key": "bromellite", "name": "Bromellite", "refined": 4}])
        self.assertEqual(mining._junk(before, dict(now, active=False)), [])
        self.assertEqual(mining._junk([], dict(now, ejected={"lowtemperaturediamond": 1}))[0]["key"],
                         "lowtemperaturediamond")

    def test_collector_wave_singular(self):
        js = _mining_js()
        self.assertIn("({n} wave)", js)                         # singular, not "1 waves"

    def test_load_line_not_while_mining(self):
        """21.12.2026: mining, LIMPET LOAD said "take 43 more" (plan rate + 5 %)
        beside the balance's "take 15 more at the carrier" (this session's
        rate) - while a session runs only the balance counts."""
        js = _mining_js()
        i = js.index("function limpets()")
        body = js[i:js.index("\nfunction ", i + 1)]
        self.assertIn("(data.sessions || []).some(s => s.active) ? null", body)
        self.assertIn("the balance in MINING STATUS", body)

    def test_tritium_only_under_live(self):
        """User's test 24.11.: TRITIUM -> CARRIER stood under LIVE and HISTORY."""
        js = _mining_js()
        i = js.index('if (tab === "history") {')
        j = js.index('} else if (tab === "places") {', i)
        self.assertNotIn("tritium()", js[i:j])
        self.assertIn("limpets(), tritium()", js)

    def test_type_key(self):
        self.assertEqual(mining.type_key("$tritium_name;"), "tritium")
        self.assertEqual(mining.type_key("LowTemperatureDiamond"), "lowtemperaturediamond")
        self.assertEqual(mining.content_level("$AsteroidMaterialContent_Medium;"), "medium")

    def test_carrier_trip(self):
        trip = fl.carrier_trip(1200, 5000, 1000)
        self.assertEqual(trip["jumps"], 3)
        self.assertTrue(trip["enough"])
        short = fl.carrier_trip(4000, 5000, 100)
        self.assertFalse(short["enough"])
        self.assertEqual(short["short"], short["need"] - 100)
        # the need is worked out for a carrier that carries it: starting with it, it is enough
        self.assertLessEqual(abs(fl.carrier_trip(4000, 5000, short["need"])["need"] - short["need"]), 1)


def _sec(t):
    """An event time t seconds after 08:00."""
    return "2026-05-30T08:%02d:%02dZ" % divmod(t, 60)


MULTI = "int_multidronecontrol_miningv2_size5_class5"


class OncePerJournalState(unittest.TestCase):
    """22.12.2026: archive.events() hands out a new list each time - the memo
    keyed on the list's address never held from one answer to the next, so
    every /api/mining/live cut and summed up all sessions again (0.2 s)."""

    NOW = parse_ts("2026-05-30T07:20:00Z")

    def setUp(self):
        mining._MEMO.clear()
        mining._RUN_MEMO.clear()
        mining._CUT.update(seen=[], cutter=None, runs=[])

    def test_a_copy_of_the_same_events_is_no_new_state(self):
        with mock.patch.object(mining._Cutter, "feed", autospec=True, side_effect=mining._Cutter.feed) as cut:
            first = mining.sessions(list(EVENTS), self.NOW)
            self.assertEqual(mining.sessions(list(EVENTS), self.NOW), first)
            self.assertEqual(cut.call_count, len(EVENTS))
            more = list(EVENTS) + [ev("07:31", "MiningRefined", Type="$tritium_name;")]
            self.assertEqual(mining.sessions(more, self.NOW)[-1]["tritium"], 4)
            self.assertEqual(cut.call_count, len(EVENTS) + 1)     # 5.6: the new line alone

    def test_cut_line_by_line_as_cut_at_once(self):
        """Docking, the refinery's last tonnes after it, a pause and the vehicle - at every step the
        same runs as from the start, and none handed out before changes afterwards."""
        evs = list(EVENTS) + [
            ev("07:31", "MiningRefined", Type="$tritium_name;"), ev("07:40", "Docked"),
            ev("07:41", "MiningRefined", Type="$tritium_name;"), ev("07:41", "MiningRefined", Type="$water_name;"),
            ev("07:50", "Undocked"), ev("07:55", "LaunchDrone", Type="Prospector"),
            ev("07:56", "ProspectedAsteroid", Materials=[]), ev("07:57", "LaunchSRV", SRVType="testbuggy"),
            ev("07:58", "MiningRefined", Type="$gold_name;"), ev("07:59", "DockSRV"),
            ev("09:58", "MiningRefined", Type="$tritium_name;")]
        kept = []
        for n in range(len(evs) + 1):
            got = mining._runs(evs[:n])
            self.assertEqual(got, mining._cut_runs(evs[:n]), n)
            kept.append((got, copy.deepcopy(got)))
        self.assertGreaterEqual(len(got), 4)
        for got, then in kept:
            self.assertEqual(got, then)

    def test_same_length_and_ends_but_another_middle(self):
        """What the old key (length, first and last time) could not tell apart."""
        evs = list(EVENTS)
        mining.sessions(evs, self.NOW)
        evs[7] = ev("07:05", "MiningRefined", Type="$water_name;", Type_Localised="Water")
        self.assertEqual(mining.sessions(evs, self.NOW)[-1]["tritium"], 2)

    def test_only_the_running_session_is_summed_up_again(self):
        mining.sessions(list(EVENTS), self.NOW)
        more = list(EVENTS) + [ev("07:31", "MiningRefined", Type="$tritium_name;")]
        with mock.patch.object(mining, "_asteroid", wraps=mining._asteroid) as rock, \
                mock.patch.object(mining, "_sum_up", wraps=mining._sum_up) as summed:
            out = mining.sessions(more, self.NOW)
        self.assertEqual((len(out), summed.call_count, rock.call_count), (2, 1, 2))

    def test_mining_rates_the_fields_once(self):
        from fis import fieldrating

        class Journal:
            def events(self, fid=None):
                return list(EVENTS)

            def carrier(self):
                return None

            def fleet(self):
                return {"ships": []}

        with mock.patch.object(fieldrating, "rate_fields", wraps=fieldrating.rate_fields) as rate, \
                mock.patch.object(mining, "_field_odds", return_value={}):       # rates fields of its own
            a = mining.build_mining(Journal(), None, {}, None, self.NOW)
            b = mining.build_mining(Journal(), None, {}, None, self.NOW)
        self.assertEqual(rate.call_count, 1)
        self.assertEqual(a["fields"], b["fields"])

    def test_callers_cannot_change_the_kept_session(self):
        late = self.NOW + 86400
        s = mining.sessions(list(EVENTS), late)[0]
        s["ship_name"] = "X"
        s["refined"][0]["count"] = 99
        again = mining.sessions(list(EVENTS), late)[0]
        self.assertNotIn("ship_name", again)
        self.assertEqual(again["refined"][0]["count"], 1)


class CollectorLife(unittest.TestCase):
    """ML1: collector waves seen working - the journal writes no expiry."""

    def _events(self):
        def e(t, name, **kw):
            return dict({"timestamp": _sec(t), "event": name}, **kw)
        return [e(0, "Loadout", Ship="type9", Modules=[{"Slot": "Slot01", "Item": MULTI}]),
                e(5, "LaunchDrone", Type="Prospector"),
                e(10, "LaunchDrone", Type="Collection"), e(40, "LaunchDrone", Type="Collection"),   # one wave
                e(60, "MiningRefined", Type_Localised="Tritium"), e(130, "MiningRefined", Type_Localised="Tritium"),
                e(300, "LaunchDrone", Type="Collection"),                                       # the next wave
                e(400, "MiningRefined", Type_Localised="Tritium"),
                e(500, "LaunchDrone", Type="Collection")]                                        # nothing refined yet

    def test_waves_per_controller(self):
        life = mining.collector_life(self._events())
        self.assertEqual(list(life), [MULTI])
        c = life[MULTI]
        self.assertEqual((c["n"], c["median_s"], c["p90_s"], c["max_s"]), (2, 110, 120, 120))
        self.assertEqual(c["label"], {"kind": "mining", "grade": "5A"})
        self.assertEqual(mining.controller_label("int_dronecontrol_collection_size3_class2"),
                         {"kind": "collector", "grade": "3D"})
        self.assertIsNone(mining.controller_of({"Modules": [{"Item": "int_dronecontrol_prospector_size1_class5"}]}))

    def test_no_controller_no_waves(self):
        evs = [dict(x) for x in self._events() if x["event"] != "Loadout"]
        self.assertEqual(mining.collector_life(evs), {})

    def test_live_advice_is_the_ships_plan(self):
        """21.12.2026 (user: the advice is too high): the hold bar's mark took
        every hull's plain ratio (a Panther's 0.7 in a Type-11's advice, 186
        limpets) while LIMPET LOAD gave 175 - now both are the plan of the
        ship flown: its hull's recent ratio and its reserve."""
        import datetime

        def at(day, s):
            t = datetime.datetime(2026, 12, day, 8, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=s)
            return t.strftime("%Y-%m-%dT%H:%M:%SZ")

        def run(day, ship, limpets, tonnes):
            out = [{"timestamp": at(day, 0), "event": "Loadout", "Ship": ship, "CargoCapacity": 322, "Modules": []}]
            out += [{"timestamp": at(day, 10 + 5 * i), "event": "LaunchDrone", "Type": "Collection"}
                    for i in range(limpets)]
            out += [{"timestamp": at(day, 10 + 5 * i), "event": "MiningRefined", "Type": "$tritium_name;"}
                    for i in range(tonnes)]
            return sorted(out, key=lambda e: e["timestamp"])
        evs = run(1, "PantherMkII", 30, 30) + run(2, "LakonMiner", 40, 100)

        class A:
            def refresh(self, force=False):
                pass

            def events(self):
                return evs
        out = mining.build_live(A(), {"loadout": None}, None, parse_ts(at(2, 3600)))
        self.assertEqual(out["ratio"], 0.4, "the Type-11's own sessions, not the Panther's")
        self.assertEqual(out["advice"]["limpets"], 136)            # 0.4 x 322 + 5 %; every hull: 183
        self.assertEqual(out["limpets_for_t"], 0)
        self.assertIsNone(out["balance"], "no session running: LIMPET LOAD says what to load")
        self.assertEqual((out["pending_t"], out["junk"]), (0, []))
        out = mining.build_live(A(), {"loadout": None}, None, parse_ts(at(2, 1000)))
        self.assertEqual(out["balance"], {"state": "learning", "rocks": 0, "need": mining.BALANCE_ROCKS},
                         "no rock finished yet: no balance (one rock read 139 short for a session 92 over)")

    def test_live_line(self):
        class A:
            def refresh(self, force=False):
                pass

            def events(self):
                return evs
        evs = self._events()
        now = parse_ts(_sec(560))
        out = mining.build_live(A(), {"loadout": None}, None, now)
        cl = out["collectors"]
        self.assertEqual((cl["last_wave_ago"], cl["life"]["max_s"], cl["label"]["grade"]), (60, 120, "5A"))


if __name__ == "__main__":
    unittest.main()
