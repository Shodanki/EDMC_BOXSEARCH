# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""FL (5.3.0): the task flow in the FIS - facts from the records it serves,
/api/display (off by default, schema v1), the settings, and the tabs'
payloads unchanged by the add-on."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from fis import flowdisplay, flowfacts
from fis.data import Database
from fis.server import App, make_server

from tests import fixtures as fx
from tests.test_api import fed_tracker, make_cfg

# the tabs stay as they are (Grundsatz 05.12.): their payloads keep these keys
BRIEFING_KEYS = ['approach', 'bio_target', 'boxel', 'carriers_here', 'carriers_where', 'dead_end', 'expectation',
                 'factions', 'fuel', 'fuel_route', 'generated', 'materials_found', 'navroute', 'panel_sweep', 'permit_mark',
                 'security', 'signals', 'sphere', 'sphere_paused', 'status', 'target', 'wayfinder', 'wayfinder_offer']   # 5.3: + the return hint; 5.4: + the switch offer; 5.6 R1: + factions
# map_note (5.3, 06.12.): why the SYSTEM map is empty - a key added on purpose
SYSTEM_KEYS = ['also_by', 'bio', 'bio_multi', 'bodies', 'body_count', 'fav_here', 'fix', 'fss_complete', 'generated',
               'id64', 'info_level', 'kepler', 'known', 'known_sources', 'known_updated', 'map_note', 'name', 'nav_beacon',
               'poi', 'pos', 'positions', 'report', 'route', 'scanned_ts', 'star_class', 'time_here', 'visited']


def setUpModule():
    """The plugin's pure modules (systasks) importable, whichever test runs first."""
    make_cfg(os.devnull, ".")


class TestFacts(unittest.TestCase):
    def test_planets_and_stops(self):
        rec = {"bodies": [{"kind": "Star", "short": "A", "arrival_ls": 0},
                          {"kind": "Planet", "short": "1", "arrival_ls": 500, "body_id": 1,
                           "flags": {"bio": 2, "valuable": False, "first": True, "mapped": False}},
                          {"kind": "Planet", "short": "2", "arrival_ls": 900, "body_id": 2, "terraform": "Terraformable",
                           "flags": {"mapped": True}}],
               "body_count": 3, "fss_complete": False,
               "route": {"legs": [{"body_id": 0, "short": "A", "work": "", "done": False},
                                  {"body_id": 1, "short": "1", "work": "DSS, bio x2", "done": False}]}}
        p = flowfacts.planets(rec)
        self.assertEqual([(x["short"], x["bio"], x["first"], x["mapped"]) for x in p],
                         [("1", 2, True, False), ("2", 0, False, True)])
        self.assertEqual(p[1]["terraform"], "Terraformable")
        self.assertEqual(flowfacts.stops(rec), [{"short": "1", "ls": 500, "work": "DSS, bio x2", "done": False}],
                         "the arrival star the route starts at is a waypoint, not a task")
        rec["route"]["full_tour"] = True
        self.assertTrue(flowfacts.stops(rec)[0]["done"], "22.12.2026: the tour of a finished system is no task")
        self.assertEqual(flowfacts.fss(rec), {"honk": True, "body_count": 3, "scanned": 3, "complete": False})

    def test_jump_target_first_then_route(self):
        live = {"target": {"name": "B", "id64": 2}, "navroute": [{"name": "A"}, {"name": "C", "pos": [3, 4, 0]}]}
        j = flowfacts.jump(live, [0, 0, 0], lambda i, n: [0, 0, 5])
        self.assertEqual((j["name"], j["ly"], j["source"]), ("B", 5.0, "target"))
        j = flowfacts.jump({"navroute": live["navroute"]}, [0, 0, 0])
        self.assertEqual((j["name"], j["ly"], j["source"]), ("C", 5.0, "route"))
        self.assertEqual(flowfacts.jump({}, None), {})

    def test_the_spheres_next_target_before_the_route(self):
        """22.12.2026: as in the plugin - the head of the flight list once nothing is selected."""
        live = {"navroute": [{"name": "A"}, {"name": "C", "pos": [3, 4, 0]}]}
        j = flowfacts.jump(live, [0, 0, 0], None, None, {"name": "S", "pos": [0, 0, 9], "star_class": "K"})
        self.assertEqual((j["name"], j["ly"], j["source"]), ("S", 9.0, "sphere"))
        j = flowfacts.jump(dict(live, target={"name": "B"}), [0, 0, 0], None, None, {"name": "S"})
        self.assertEqual(j["name"], "B", "your own selection first")

    def test_the_route_from_where_you_are(self):
        """22.12.2026: the route keeps its start - in D the next stop is E, not B."""
        from fis.model import plugin
        st = plugin().systasks
        live = {"system": {"name": "D"}, "navroute": [{"name": n, "pos": [i, 0, 0]} for i, n in enumerate("ABCDE")]}
        j = flowfacts.jump(live, [3, 0, 0], None, st)
        self.assertEqual((j["name"], j["remaining"]), ("E", 1))
        self.assertEqual(flowfacts.ahead(dict(live, system={"name": "E"}), st), [], "arrived: nothing ahead")
        self.assertEqual([h["name"] for h in flowfacts.ahead(
            dict(live, system={"name": "Off"}, target={"remaining_jumps": 2}), st)], ["D", "E"])

    def test_settings_default_off(self):
        s = flowfacts.plugin_settings(None)
        self.assertEqual((s["panel"], s["overlay"], s["profile"], s["readable"]), (False, False, "full", False))
        s = flowfacts.plugin_settings({"shboxsearch_flow_panel": True, "shboxsearch_flow_profile": "bio"},
                                      ("full", "bio"))
        self.assertEqual((s["panel"], s["overlay"], s["profile"]), (True, False, "bio"))
        self.assertEqual(flowfacts.plugin_settings({"shboxsearch_flow_profile": "evil"})["profile"], "full")
        from fis.model import plugin
        st = plugin().systasks
        s = flowfacts.plugin_settings({"shboxsearch_flow_profile": "custom", "shboxsearch_flow_honk": "true",
                                       "shboxsearch_flow_dss": "first"}, tuple(st.PROFILES), st)
        self.assertEqual(s["custom"], {"name": "custom", "fss": "honk", "dss": ("first",), "bodies": True},
                         "the same custom profile the plugin builds")
        f = flowfacts.build_facts({"name": "X"}, {}, settings=s)
        self.assertEqual(f["profile"]["name"], "custom")

    def test_docked_and_panel(self):
        f = flowfacts.build_facts(None, {"status": {"flags": 1}, "wayfinder": {"active": True}},
                                  sweep={"active": True, "selected": 4, "last": {"here": True}})
        self.assertTrue(f["docked"])
        self.assertEqual(f["panel"], {"wayfinder": True, "candidates": 1, "selected": 4, "checked": True,
                                      "sphere": False, "due": 0})
        self.assertNotIn("fss", f, "no SYSTEM record: no FSS facts, no guess")


class TestModes(unittest.TestCase):
    def test_session(self):
        evs = [{"event": "FSDJump", "JumpDist": 99}, {"event": "LoadGame"},
               {"event": "FSDJump", "JumpDist": 10.5}, {"event": "FSDJump", "JumpDist": 4}]
        self.assertEqual(flowfacts.session_from(evs), {"systems": 2, "ly": 14.5}, "only since the last login")

    def test_prospect_and_mining(self):
        from fis.live import parse_ts
        evs = [{"event": "ProspectedAsteroid", "timestamp": "2027-01-01T10:00:00Z",
                "Materials": [{"Name": "Platinum", "Proportion": 50.0}]},
               {"event": "ProspectedAsteroid", "timestamp": "2027-01-01T10:20:00Z",
                "Materials": [{"Name_Localised": "Tritium", "Proportion": 28.4}]}]
        now = parse_ts("2027-01-01T10:21:00Z")
        p = flowfacts.recent_prospect(evs, now, parse_ts)
        self.assertEqual(p, {"prospected": 1, "best": "Tritium 28 %"}, "only the last ten minutes")
        m = flowfacts.mining(p, {"target_name": "Tritium Hotspot", "target": "tritium", "used": 20, "capacity": 64},
                             carrier=True)
        self.assertEqual((m["hotspot"], m["cargo"], m["capacity"], m["tritium"]), ("Tritium Hotspot", 20, 64, True))
        f = flowfacts.build_facts({"name": "X"}, {}, mine=m)
        from fis.model import plugin
        res = plugin().systasks.build(f)
        self.assertEqual(res["mode"], "mining")
        self.assertEqual([s["key"] for s in res["steps"]], ["hotspot", "prospector", "cargo", "carrier"])

    def test_bubble(self):
        f = flowfacts.build_facts({"name": "Sol"}, {"system": {"populated": True}},
                                  session={"systems": 3, "ly": 40.0})
        from fis.model import plugin
        res = plugin().systasks.build(f)
        self.assertEqual((res["mode"], res["next"]["text"]["a"]), ("bubble", {"n": 3, "ly": "40"}))


class TestAlerts(unittest.TestCase):
    """E1 in the FIS: the plugin's fold over this session's journal."""

    def test_session_and_status(self):
        from fis.live import parse_ts
        from fis.model import plugin
        st = plugin().systasks
        evs = [{"event": "HullDamage", "Health": 0.3, "timestamp": "2027-01-15T07:00:00Z"},
               {"event": "LoadGame", "timestamp": "2027-01-15T08:00:00Z"},
               {"event": "JetConeDamage", "timestamp": "2027-01-15T08:01:00Z"},
               {"event": "HeatWarning", "timestamp": "2027-01-15T08:02:00Z"}]
        now = parse_ts("2027-01-15T08:02:30Z")
        al = flowfacts.alerts_from(st, evs, 1 << 19, now, parse_ts).facts(4)
        self.assertEqual(sorted(al), ["fsd", "fuel", "heat"], "the hull of an earlier session does not count")
        res = st.build(flowfacts.build_facts(None, {}, alerts=al), now)
        self.assertEqual([x["key"] for x in res["nn"]], ["fsd", "heat", "fuel"],
                         "danger first, then by time (the flag is read now, after the heat)")
        al = flowfacts.alerts_from(st, evs, 0, now + 60, parse_ts).facts(4)
        self.assertEqual(sorted(al), ["fsd"], "flag gone, heat 60 s old: only the FSD stays")
        evs.append({"event": "Loadout", "HullHealth": 0.32, "timestamp": "2027-01-15T08:02:10Z"})
        al = flowfacts.alerts_from(st, evs, 0, now, parse_ts).facts(4)
        self.assertEqual(al["hull"]["health"], 0.32, "22.12.2026: a login with a damaged hull")


class TestPrejump(unittest.TestCase):
    """E2 in the FIS: the same facts the plugin's taskstrip.prejump_facts builds."""

    def test_facts(self):
        from fis.model import plugin
        scoop = plugin().deepspace.is_scoopable
        jmp = {"name": "Next", "ly": 30.0, "star_class": "L", "pos": [30.0, 0, 0], "remaining": 3}
        fuel = {"jumps_left": 2, "capacity": 32, "pct": 60.0, "range_ly": 120.0}
        hops = [{"star_class": "L"}, {"star_class": "T"}, {"star_class": "G"}]
        pj = flowfacts.prejump(jmp, fuel, hops, (90.0, 0, 0), scoop,
                               tritium={"need": 900, "have": 400, "short": True})
        self.assertEqual(pj["fuel"], {"jumps_left": 2, "need": 3})
        self.assertEqual(pj["scoop"], {"full": False, "target": False, "route": True, "n": 3})
        self.assertEqual((round(pj["carrier"]["after_ly"]), round(pj["carrier"]["reach_ly"])), (60, 90))
        res = plugin().systasks.build({"jump": jmp, "prejump": pj, "fss": {"complete": True}})
        self.assertTrue(plugin().systasks.strip_text(res).endswith("Jump ✓2/4"))
        self.assertEqual(flowfacts.prejump({}, fuel, hops, None, scoop), {}, "no next system: no checks")


class TestValues(unittest.TestCase):
    """E4 in the FIS: the plugin's bodyvalue per body."""

    def test_values(self):
        from fis.model import plugin
        rows = [{"body_id": 1, "kind": "Planet", "planet_class": "Earthlike body", "mass_em": 1.0, "terraform": "",
                 "was_discovered": 0, "was_mapped": 0, "mapped": 0},
                {"body_id": 0, "kind": "Star", "star_type": "K", "stellar_mass": 0.7, "was_discovered": 1}]
        vals = flowfacts.body_values(rows, plugin().bodyvalue)
        self.assertGreater(vals[1][0], 0, "the scan pays")
        self.assertGreater(vals[1][1], vals[1][0], "mapped pays more than the scan")
        rec = {"bodies": [{"kind": "Planet", "body_id": 1, "short": "1", "flags": {"valuable": True}}], "body_count": 2}
        f = flowfacts.build_facts(rec, {}, values=vals)
        self.assertEqual(f["fss"]["value"], vals[0][0] + vals[1][0])
        dss = [s for s in plugin().systasks.build(f)["steps"] if s["key"] == "dss"][0]
        self.assertEqual(dss["value"], vals[1][1] - vals[1][0])


class TestRisk(unittest.TestCase):
    """E5 in the FIS: unsold.py's total, the carrier, the plugin's threshold."""

    def test_risk(self):
        from fis.model import plugin
        st = flowfacts.plugin_settings({"shboxsearch_flow_risk_mcr": "40"})
        self.assertEqual(st["risk_mcr"], 40)
        self.assertEqual(flowfacts.plugin_settings({})["risk_mcr"], 50, "unset: 50 M Cr")
        self.assertEqual(flowfacts.plugin_settings({"shboxsearch_flow_low_kcr": "8"})["low_kcr"], 8, "E4 option")
        self.assertEqual(flowfacts.build_facts(None, {}, settings={"low_kcr": 8})["value_low"], 8_000)
        self.assertEqual(flowfacts.build_facts(None, {})["value_low"], 50_000, "unset: 50 k Cr")
        rf = flowfacts.risk({"total": 45_000_000}, [0, 0, 0], (0, 0, 900.0), st)
        self.assertEqual(rf, {"unsold": 45_000_000, "threshold": 40_000_000, "carrier_ly": 900.0})
        res = plugin().systasks.build(flowfacts.build_facts(None, {}, risk_=rf))
        self.assertEqual(res["chips"], [{"key": "risk", "text": res["risk"]["text"], "warn": True}])


class TestPlan(unittest.TestCase):
    """E3 in the FIS: build_survey's count, the minutes per system."""

    def test_sphere(self):
        from fis.model import plugin
        sv = {"active": True, "systems": {"known": 37, "visited": 23}}
        f = flowfacts.build_facts({"name": "X"}, {}, survey=sv, minutes=[6, 8, 7, 9, 8])
        self.assertEqual(f["sphere"], {"active": True, "done": 23, "total": 37, "minutes": [6, 8, 7, 9, 8]})
        p = plugin().systasks.build(f)["plan"]
        self.assertEqual((p["open"], p["hours"]), (14, 1.77))
        self.assertEqual(flowfacts.sphere({"active": False, "systems": {"known": 3}}), {"active": False})
        self.assertEqual(flowfacts.sphere(None), {"active": False})


class TestFuelState(unittest.TestCase):
    def test_thresholds(self):
        # the plugin's own: 2 full-range jumps or fewer critical, 5 or fewer low
        self.assertEqual([flowdisplay.fuel_state(n) for n in (0, 2, 3, 5, 6, None, "x")],
                         ["critical", "critical", "low", "low", None, None, None])
        self.assertEqual(flowdisplay.page_fuel({"fuel": {"jumps_left": 4}})["fuel"]["state"], "low")


def _panel(on=(), probable=()):
    """A SHIP annunciator (shipview.PANEL) with the lamps `on` lit."""
    from fis import shipview
    out = []
    for k, lv in shipview.PANEL:
        p = {"key": k, "level": lv, "on": k in on}
        if k in probable:
            p["probable"] = True
        out.append(p)
    return out


class TestLampsPage(unittest.TestCase):
    """5.4.0: LAMPS - the SHIP annunciator on a cockpit display: all alarms,
    all warnings, and only the advisories that count in flight."""

    WARN = ["hull_crit", "life_support", "overheat", "fuel_crit", "danger", "interdicted", "canopy", "shutdown", "oxygen"]
    CAUT = ["shields_down", "hull", "module_dmg", "module_off", "ammo", "low_fuel", "heat", "silent", "fa_off"]
    INFO = ["gear", "hardpoints", "scoop", "mass_locked", "fsd_charging", "scooping", "autodock", "sc_assist"]

    def test_fixed_places(self):
        self.assertEqual(flowdisplay.LAMPS_INFO, tuple(self.INFO), "the advisories the user confirmed (11.12.)")
        p = flowdisplay.page_lamps({"panel": _panel(on={"overheat", "gear", "lights", "supercruise", "life_support"},
                                                    probable={"life_support"}), "live": True})
        self.assertEqual((p["id"], p["level"], p["live"]), ("lamps", 0, True))
        self.assertEqual([x["key"] for x in p["lamps"]], self.WARN + self.CAUT + self.INFO, "a fixed place each")
        self.assertEqual({x["level"] for x in p["lamps"][:9]}, {"warning"})
        self.assertEqual({x["level"] for x in p["lamps"][9:18]}, {"caution"})
        self.assertEqual({x["level"] for x in p["lamps"][18:]}, {"advisory"})
        self.assertEqual(sorted(p["lamps"][0]), ["key", "level", "on", "probable"])
        lit = [(x["key"], x["probable"]) for x in p["lamps"] if x["on"]]
        self.assertEqual(lit, [("life_support", True), ("overheat", False), ("gear", False)],
                         "lights and supercruise are not on this page")

    def test_no_status_all_dark(self):
        p = flowdisplay.page_lamps({"panel": _panel(on={"hull_crit", "gear"}), "live": False})
        self.assertFalse(any(x["on"] for x in p["lamps"]), "no Status.json yet: all dark")
        self.assertIs(p["live"], False)
        for ship in (None, {}, {"panel": None}, {"panel": [None, "x", {"key": "gear"}]}):
            p = flowdisplay.page_lamps(ship)
            self.assertEqual(len(p["lamps"]), 26)
            self.assertFalse(any(x["on"] for x in p["lamps"]))

    def test_lines(self):
        st = None
        p = flowdisplay.page_lamps({"panel": _panel(on={"life_support", "heat", "gear"}, probable={"life_support"}),
                                    "live": True})
        self.assertEqual([(ln["state"], ln["text"]) for ln in flowdisplay.lines(st, p)],
                         [("warn", "ALARM · LIFE SUPPORT?"), ("warn", "WARNING · HEAT"),
                          ("active", "INFORMATION · GEAR DOWN")])
        quiet = flowdisplay.page_lamps({"panel": _panel(on={"lights"}), "live": True})
        self.assertEqual([(ln["state"], ln["text"]) for ln in flowdisplay.lines(st, quiet)], [("done", "All clear.")])
        none = flowdisplay.page_lamps(None)
        self.assertEqual([(ln["state"], ln["text"]) for ln in flowdisplay.lines(st, none)],
                         [("na", "No ship status yet.")])
        self.assertEqual(flowdisplay.TITLES["lamps"], ("LAMPS", "LAMPEN"))

    def test_names_as_ship_js(self):
        """The plain lines name each lamp as SHIP does (ship.js LAMP)."""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "web", "js", "views", "ship.js"), encoding="utf-8") as fh:
            js = fh.read()
        names = dict(re.findall(r'(\w+): N_\("([^"]+)"\)', js[js.index("LAMP = {"):js.index("};", js.index("LAMP = {"))]))
        self.assertEqual({k: names[k] for k in self.WARN + self.CAUT + self.INFO}, flowdisplay.LAMP_NAMES)
        i = js.index("LAMP_DETAIL = {")
        self.assertEqual(dict(re.findall(r'(\w+): N_\("([^"]+)"\)', js[i:js.index("};", i)])), flowdisplay.LAMP_DETAIL)

    def test_fsd_charging_detail(self):
        """5.4.0: FSD CHARGING says what it charges for - a jump or supercruise;
        AUTODOCK and SC ASSIST are information lamps on this page."""
        panel = _panel(on={"fsd_charging", "autodock", "sc_assist"})
        next(p for p in panel if p["key"] == "fsd_charging")["detail"] = "jump"
        p = flowdisplay.page_lamps({"panel": panel, "live": True})
        self.assertEqual([x.get("detail") for x in p["lamps"] if x["key"] == "fsd_charging"], ["jump"])
        self.assertEqual([(ln["state"], ln["text"]) for ln in flowdisplay.lines(None, p)],
                         [("active", "INFORMATION · FSD CHARGING · JUMP"), ("active", "INFORMATION · AUTODOCK"),
                          ("active", "INFORMATION · SC ASSIST")])
        next(x for x in panel if x["key"] == "fsd_charging")["detail"] = "sc"
        p = flowdisplay.page_lamps({"panel": panel, "live": True})
        self.assertEqual(flowdisplay.lines(None, p)[0]["text"], "INFORMATION · FSD CHARGING · SUPERCRUISE")
        dark = flowdisplay.page_lamps({"panel": panel, "live": False})
        self.assertNotIn("detail", [x for x in dark["lamps"] if x["key"] == "fsd_charging"][0], "dark: no detail")

    def _lamps_app(self, archive):
        import types
        tmp = tempfile.mkdtemp(prefix="fis-lamps-")
        app = FakeTargetApp([])
        app.archive = archive
        app.cfg = types.SimpleNamespace(journal_dir=tmp)
        return app

    def test_panel_cached(self):
        """Review 11.12.: a Status.json burst does not walk the archive again."""
        import types
        calls = []
        lo = {"timestamp": "2026-12-11T10:00:00Z", "Modules": [{"Slot": "Slot01_Size2", "Item": "hpt_x", "AmmoInClip": 1}]}

        def events(fid=None):
            calls.append(1)
            return [dict(lo, event="Loadout")]
        archive = types.SimpleNamespace(events=events, rev=4, current_loadout=lambda: lo)
        app = self._lamps_app(archive)
        live = {"status": {"ts": 5.0, "flags": (1 << 24) | (1 << 2) | (1 << 3)}, "loadout": lo}
        first = flowdisplay._ship_lamps(app, live, {}, 100.0)
        n = len(calls)
        self.assertGreater(n, 0)
        self.assertEqual(flowdisplay._ship_lamps(app, live, {}, 101.0), first)
        self.assertEqual(len(calls), n, "unchanged: not built again")
        moved = dict(live, status={"ts": 6.0, "flags": (1 << 24) | (1 << 3)})
        self.assertNotIn("gear", [p["key"] for p in flowdisplay._ship_lamps(app, moved, {}, 102.0)["panel"] if p["on"]])

    def test_hardpoints_dark_in_supercruise(self):
        """L1 (live flight 11.12.): in supercruise bit 6 is the DSS or another
        analysis tool, not weapons - LAMPS keeps HARDPOINTS dark, as SHIP does."""
        import types
        lo = {"timestamp": "2026-12-11T10:00:00Z", "Modules": []}
        app = self._lamps_app(types.SimpleNamespace(events=lambda fid=None: [], rev=1, current_loadout=lambda: lo))
        ship, hp, sc = 1 << 24, 1 << 6, 1 << 4

        def lit(flags):
            live = {"status": {"ts": float(flags), "flags": flags}, "loadout": lo}
            return [x["key"] for x in flowdisplay.page_lamps(flowdisplay._ship_lamps(app, live, {}, 100.0))["lamps"]
                    if x["on"]]
        self.assertNotIn("hardpoints", lit(ship | sc | hp), "supercruise and bit 6: dark")
        self.assertIn("hardpoints", lit(ship | hp), "normal space: weapons out")

    def test_errors_logged(self):
        """Review 11.12.: a failing panel is logged, not passed off as "no ship status"."""
        import types

        def broken(fid=None):
            raise RuntimeError("archive broken")
        app = self._lamps_app(types.SimpleNamespace(events=broken, rev=1, current_loadout=broken))
        with self.assertLogs("fis.display", "ERROR") as cm:
            self.assertEqual(flowdisplay._ship_lamps(app, {"status": {"ts": 1.0, "flags": 4}}, {}, 1.0), {})
        self.assertIn("archive broken", "\n".join(cm.output))

    def test_rings_equal(self):
        """displayer.js, display.js, the server and the plugin know the same pages in the same order."""
        from fis.model import plugin
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "displayer.js"), encoding="utf-8") as fh:
            ring = json.loads(re.search(r"export const DISPLAY_PAGES = (\[[^\]]*\]);", fh.read()).group(1))
        with open(os.path.join(web, "views", "display.js"), encoding="utf-8") as fh:
            js = fh.read()
        i = js.index("const PAGE_TITLE = {")
        titles = re.findall(r"(\w+): N_\(", js[i:js.index("};", i)])
        self.assertEqual(ring, list(flowdisplay.PAGES))
        self.assertEqual(titles, list(flowdisplay.PAGES))
        self.assertEqual(list(plugin().systasks.DISPLAY_PAGES), list(flowdisplay.PAGES))

    def test_small_screen_fits(self):
        """Browser check 11.12.: at S (480x320) the lamps page ran 62 px over - S
        packs the page tighter and the lamps in six columns."""
        css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "css", "fis.css")
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        self.assertRegex(css, r"\.disp-S \.disp-page \{[^}]*padding: \.5em \.7em")
        self.assertRegex(css, r"\.disp-S \.disp-lamps \{[^}]*repeat\(6,")

    def test_german_lamps_break_at_the_joint(self):
        """Browser check (review 1): at S the long German lamp names broke mid-word -
        a soft hyphen marks where they may break (LEBENS-/ERHALTUNG)."""
        from tests.test_i18n import german
        de = german()
        self.assertEqual([de[k] for k in ("LIFE SUPPORT", "INTERDICTION", "SYSTEMS SHUTDOWN", "MODULE DAMAGE",
                                          "SILENT RUNNING")],
                         ["LEBENS\u00adERHALTUNG", "ABFANG\u00adVERSUCH", "SYSTEM\u00adAUSFALL", "MODUL\u00adSCHADEN",
                          "SCHLEICH\u00adFAHRT"])

    def test_solo_bar_fits(self):
        """Browser check 11.12.: in a display window the solo bar (30 px) pushed
        the page 30 px below the screen - the view now fills the window below it."""
        css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "css", "fis.css")
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        self.assertRegex(css, r"body\.solo \.disp-view \{[^}]*position: fixed; inset: var\(--solo-top\) 0 0 0;")
        self.assertNotRegex(css, r"body\.solo \.disp-view \{[^}]*min-height: 100vh")
        self.assertRegex(css, r"body\.solo \{ --solo-top: 30px; \}")
        self.assertRegex(css, r"body\.solo #views \{ padding-top: var\(--solo-top\); \}")

    def test_readme_one_page_links(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            self.assertIn("A display with one page has no page buttons", fh.read())

    def test_never_called_up(self):
        """No cause raises LAMPS; a WARNING still raises EMERGENCY (E8)."""
        from fis.model import plugin
        st = plugin().systasks
        self.assertEqual(tuple(st.DISPLAY_PAGES), flowdisplay.PAGES, "the plugin and the FIS know the same pages")
        res = st.build({"system": {"id64": 7, "name": "A"}, "jump": {"name": "B", "source": "target"},
                        "alerts": {"hull": {"health": 0.3, "at": 1.0}, "fuel": {"jumps_left": 1, "at": 2.0}},
                        "risk": {"unsold": 90_000_000}}, 3.0)
        pages = [{"id": i} for i in flowdisplay.PAGES]
        flowdisplay._levels(st, pages, res, {"system": {"id64": 7}, "jump": {"name": "B", "source": "target"}},
                            {"debrief": {"session": {"closed": True, "last": 99}}}, True)
        lv = {p["id"]: p["level"] for p in pages}
        self.assertEqual(lv["nn"], 3)
        self.assertEqual((lv["lamps"], pages[6]["causes"]), (0, []))
        self.assertEqual((lv["target"], pages[7]["causes"]), (0, []), "nothing calls TARGET up")
        self.assertEqual((lv["surface"], pages[8]["causes"]), (0, []), "nothing calls PLANET CLOSE up")
        self.assertEqual(max(pages, key=lambda p: p["level"])["id"], "nn", "the recommended page stays EMERGENCY")


T0 = "2026-11-01T10:00:00Z"
TARGET_EVS = [
    {"event": "Location", "timestamp": T0, "StarSystem": "Alpha", "SystemAddress": 11},
    {"event": "FSSSignalDiscovered", "timestamp": "2026-11-01T10:01:00Z", "SystemAddress": 11,
     "SignalName": "$USS;", "USSType": "$USS_Type_Salvage;", "USSType_Localised": "Degraded Emissions", "ThreatLevel": 9},
    {"event": "Docked", "timestamp": "2026-11-01T10:05:00Z", "StarSystem": "Alpha", "SystemAddress": 11,
     "MarketID": 101, "StationName": "Ray Port", "StationType": "Coriolis", "DistFromStarLS": 500.0},
    {"event": "Docked", "timestamp": "2026-11-03T08:00:00Z", "StarSystem": "Alpha", "SystemAddress": 11,
     "MarketID": 101, "StationName": "Ray Port", "StationType": "Coriolis",
     "StationFaction": {"Name": "Alpha Inc", "FactionState": "Boom"},
     "StationGovernment": "$government_Corporate;", "StationGovernment_Localised": "Corporate",
     "StationEconomy": "$economy_HighTech;", "StationEconomy_Localised": "High Tech",
     "StationServices": ["dock", "refuel", "repair", "rearm", "commodities", "techBroker", "facilitator", "blackmarket"],
     "LandingPads": {"Small": 4, "Medium": 6, "Large": 2}, "DistFromStarLS": 512.3, "StationState": "UnderRepairs"},
    {"event": "Docked", "timestamp": "2026-11-02T09:00:00Z", "StarSystem": "Alpha", "SystemAddress": 11,
     "MarketID": 909, "StationName": "K7Q-1XZ", "StationType": "FleetCarrier"},
    {"event": "ApproachSettlement", "timestamp": "2026-11-04T12:00:00Z", "Name": "Hollow Ridge", "MarketID": 303,
     "SystemAddress": 11, "BodyID": 4, "BodyName": "Alpha 4", "StationFaction": {"Name": "Ridge Co"},
     "StationGovernment_Localised": "Democracy", "StationEconomy_Localised": "Industrial",
     "StationServices": ["dock", "refuel"], "Latitude": 1.0, "Longitude": 2.0},
    {"event": "FSDJump", "timestamp": "2026-11-05T10:00:00Z", "StarSystem": "Beta", "SystemAddress": 22},
    {"event": "DockingGranted", "timestamp": "2026-11-05T10:10:00Z", "MarketID": 909, "StationName": "K7Q-1XZ",
     "StationType": "FleetCarrier", "LandingPad": 7},
    {"event": "FSSSignalDiscovered", "timestamp": "2026-11-05T10:11:00Z", "SystemAddress": 22,
     "SignalName": "$USS;", "USSType": "$USS_Type_Salvage;", "USSType_Localised": "Degraded Emissions", "ThreatLevel": 2},
    {"event": "SupercruiseDestinationDrop", "timestamp": "2026-11-05T10:12:00Z", "Type": "$USS_Type_Salvage;",
     "Type_Localised": "Degraded Emissions", "Threat": 3},
]


class FakeTargetDb:
    """The few database reads of the TARGET page (counted)."""

    reads = 0

    def mtime(self):
        return 1.0

    def system_by_id64(self, id64):
        FakeTargetDb.reads += 1
        return {"name": "Gamma", "id64": 33, "visited": 1, "visited_ts": "2026-10-01T00:00:00Z", "body_count": 12} \
            if id64 == 33 else None

    def system_by_name(self, name):
        return None

    def system_for(self, row, fid):
        return row

    def bodies_for(self, id64, fid):
        return [{"kind": "Star", "scanned": 1, "was_discovered": 0}, {"kind": "Planet", "scanned": 1, "was_discovered": 1},
                {"kind": "Ring", "scanned": 1, "was_discovered": 0}, {"kind": "Planet", "scanned": 0}] if id64 == 33 else []

    def body(self, id64, body_id):
        return {"name": "Beta 3", "arrival_ls": 40.0} if (id64, body_id) == (22, 3) else None


class FakeTargetApp:
    """The App's archive, database and cache, as the TARGET page uses them."""

    def __init__(self, evs):
        import types
        self.db = FakeTargetDb()
        self.archive = types.SimpleNamespace(events=lambda: evs, rev=0)

    def cached(self, key, sig, build):
        """As App.cached: rebuilt only when the signature moved."""
        hit = self.__dict__.setdefault("_cache", {}).get(key)
        if hit is None or hit[0] != sig:
            hit = self._cache[key] = (sig, build())
        return hit[1]

    def fid(self):
        return None


def _target_app(evs=TARGET_EVS):
    return FakeTargetApp(evs)


class TestTargetPage(unittest.TestCase):
    """5.4.0: TARGET - the jump target, the locked ship, the station or
    destination from the own docking history; newest first."""

    def setUp(self):
        from fis import displaytarget
        self.dt = displaytarget
        self.idx = displaytarget.station_index(TARGET_EVS)

    def station(self, sys_, dest=None, pad=None):
        live = {"system": {"id64": sys_}, "status": {"destination": dest}, "pad": pad}
        return self.dt.station_block(self.idx, TARGET_EVS, live, FakeTargetDb())

    def test_pilot_kind(self):
        k = self.dt.pilot_kind
        self.assertEqual([k("$cmdr_decorate:#name=Jameson;"), k("$npc_name_decorate:#name=Ray;"), k("Ray"), k(None)],
                         ["cmdr", "npc", None, None])

    def test_ship(self):
        self.assertIsNone(self.dt.ship_block(None), "no lock: no block")
        sh = self.dt.ship_block({"ship": "Python", "pilot": "CMDR Jameson", "pilot_key": "$cmdr_decorate:#name=Jameson;",
                                 "stage": 3, "legal": "Wanted", "global_bounty": 5000, "global_fine": 0,
                                 "unconfirmed_faction_bounty": 0, "unconfirmed_power_fine": 300, "ts": 5.0})
        self.assertEqual((sh["ship"], sh["kind"], sh["legal"]), ("Python", "cmdr", "Wanted"))
        self.assertEqual(sh["fines"], [{"key": "global_bounty", "value": 5000},
                                       {"key": "unconfirmed_power_fine", "value": 300}], "the zero ones left out")
        self.assertEqual(self.dt.ship_block({"ship": "Cobra", "pilot_key": "$npc_name_decorate:#name=Ray;"})["kind"],
                         "npc")
        self.assertEqual([k for k, _ in self.dt.FINES],
                         ["global_bounty", "global_fine", "unconfirmed_faction_bounty", "unconfirmed_faction_fine",
                          "unconfirmed_power_bounty", "unconfirmed_power_fine"])

    def test_an_event_read_in_between_is_not_lost(self):
        """Audit 24.12.2026: the cache key was taken after the events. A docking another thread read
        in between was then kept out of TARGET until the next event that is no mining line."""
        app = FakeTargetApp(TARGET_EVS[:-1])
        keys = []
        app.cached = lambda key, sig, build: keys.append((key, sig[0])) or build()

        def events():
            app.archive.rev += 1          # the reader thread stores an event right after the list was handed out
            return TARGET_EVS[:-1]
        app.archive.events = events
        self.dt.page_target(app, {"system": {"name": "Alpha", "id64": 11}})
        self.assertEqual({k: r for k, r in keys if k in ("display_missions", "display_stations")},
                         {"display_missions": 0, "display_stations": 0}, "the revision of before the events were read")

    def test_station_by_name_in_its_system(self):
        from fis.live import parse_ts
        st = self.station(11, {"system": 11, "body": 9, "name": "Ray Port"})
        self.assertEqual((st["kind"], st["known"], st["name"], st["type"], st["market_id"]),
                         ("station", True, "Ray Port", "Coriolis", 101))
        self.assertEqual((st["faction"], st["faction_state"], st["government"], st["economy"]),
                         ("Alpha Inc", "Boom", "Corporate", "High Tech"))
        self.assertEqual(st["services"], ["refuel", "repair", "rearm", "commodities", "blackmarket", "techbroker"])
        self.assertEqual((st["pads"], st["dist_ls"], st["state"]), ({"S": 4, "M": 6, "L": 2}, 512.3, "UnderRepairs"))
        self.assertEqual(st["last_docked"], parse_ts("2026-11-03T08:00:00Z"), "the newest Docked")
        other = self.station(22, {"system": 22, "body": 9, "name": "Ray Port"})
        self.assertEqual((other["kind"], other["known"], other["name"]), ("place", False, "Ray Port"),
                         "the same name in another system is another station: never docked there")

    def test_station_by_market_id(self):
        """A carrier moves: its MarketID (DockingGranted here) finds the Docked of elsewhere."""
        from fis.live import parse_ts
        pad = {"pad": 7, "station": "K7Q-1XZ", "type": "FleetCarrier", "ts": 9.0, "where": None}
        st = self.station(22, {"system": 22, "body": 30, "name": "K7Q-1XZ"}, pad)
        self.assertEqual((st["known"], st["type"], st["market_id"]), (True, "FleetCarrier", 909))
        self.assertEqual(st["last_docked"], parse_ts("2026-11-02T09:00:00Z"))
        self.assertEqual(st["pad"]["pad"], 7)
        page = {"order": ["station"], "station": st}
        self.assertTrue(self.dt.lines(page)[0][1].startswith("STATION · K7Q-1XZ · fleet carrier"), "plain words")
        self.assertIn("surface port", dict(self.dt.STATION_TYPES).values())
        self.assertEqual(self.station(22, None, pad)["name"], "K7Q-1XZ", "the pad alone names the station")

    def test_settlement_signal_body_system(self):
        st = self.station(11, {"system": 11, "body": 4, "name": "Hollow Ridge"})
        self.assertEqual((st["kind"], st["known"], st["body"], st["faction"], st["last_docked"]),
                         ("settlement", True, "Alpha 4", "Ridge Co", None), "ApproachSettlement: known, not docked")
        sig = self.station(22, {"system": 22, "body": 40, "name": "Degraded Emissions"})
        self.assertEqual((sig["kind"], sig["threat"]), ("signal", 3), "the drop at the destination")
        body = self.station(22, {"system": 22, "body": 3, "name": "Beta 3"})
        self.assertEqual((body["kind"], body["dist_ls"]), ("body", 40.0))
        self.assertIsNone(self.station(22, {"system": 33, "body": 0, "name": "Gamma"}), "a system: the jump block")
        self.assertIsNone(self.station(22), "nothing selected")

    def test_threat_only_from_the_drop_at_the_destination(self):
        """Review 11.12.: the drop after the pick says the threat; else one
        known signal of the type; several of different threat say nothing."""
        from fis.live import parse_ts
        arrive = {"event": "FSDJump", "timestamp": "2026-11-05T10:00:00Z", "SystemAddress": 22}

        def fss(ts, thr):
            return {"event": "FSSSignalDiscovered", "timestamp": ts, "SystemAddress": 22,
                    "USSType_Localised": "Degraded Emissions", "ThreatLevel": thr}
        drop = {"event": "SupercruiseDestinationDrop", "timestamp": "2026-11-05T10:12:00Z",
                "Type_Localised": "Degraded Emissions", "Threat": 4}
        f = self.dt.signal_threat
        two = [arrive, fss("2026-11-05T10:01:00Z", 0), fss("2026-11-05T10:02:00Z", 4)]
        self.assertIsNone(f(two, 22, "Degraded Emissions", parse_ts("2026-11-05T10:05:00Z")),
                          "two signals of the type, different threat: none")
        old = [arrive, fss("2026-11-05T10:01:00Z", 0), drop]
        self.assertEqual(f(old, 22, "Degraded Emissions", parse_ts("2026-11-05T10:20:00Z")), 0,
                         "a dangerous drop before a newer pick does not count; the one signal does")
        self.assertEqual(f(old, 22, "Degraded Emissions", parse_ts("2026-11-05T10:10:00Z")), 4, "the drop after the pick")
        self.assertIsNone(f([fss("2026-11-05T09:00:00Z", 2), arrive], 22, "Degraded Emissions", 0.0),
                          "signals before the arrival do not count")

    def test_index_by_archive_revision(self):
        """Review 11.12.: the station index is rebuilt when the archive's revision moves."""
        import types
        evs = list(TARGET_EVS)
        app = _target_app()
        app.archive = types.SimpleNamespace(events=lambda: evs, rev=1)
        live = {"system": {"id64": 11}, "status": {"destination": {"system": 11, "body": 9, "name": "Ray Port"}}}
        self.assertTrue(self.dt.page_target(app, live, {})["station"]["known"])
        evs[:] = [e for e in evs if e["event"] != "Docked"]
        self.assertTrue(self.dt.page_target(app, live, {})["station"]["known"], "same revision: the index kept")
        app.archive.rev = 2
        self.assertFalse(self.dt.page_target(app, live, {})["station"]["known"], "new revision: built again")

    def test_newest_by_time(self):
        """Review 11.12.: an older Docked further down the list does not win."""
        from fis.live import parse_ts
        late = [{"event": "Docked", "timestamp": "2026-10-01T08:00:00Z", "SystemAddress": 11, "MarketID": 101,
                 "StationName": "Ray Port", "StationType": "Coriolis", "StationFaction": {"Name": "Old Co"}},
                {"event": "Docked", "timestamp": "2026-09-01T08:00:00Z", "SystemAddress": 11, "MarketID": 555,
                 "StationName": "Ray Port", "StationType": "Outpost"}]
        evs = TARGET_EVS + late
        st = self.dt.station_block(self.dt.station_index(evs), evs, {"system": {"id64": 11}, "status": {
            "destination": {"system": 11, "body": 9, "name": "Ray Port"}}})
        self.assertEqual((st["market_id"], st["faction"], st["type"]), (101, "Alpha Inc", "Coriolis"))
        self.assertEqual(st["last_docked"], parse_ts("2026-11-03T08:00:00Z"))

    def test_location_docked(self):
        """Loading the game on a pad writes Location (Docked: true), no Docked."""
        from fis.live import parse_ts
        evs = [{"event": "Docked", "timestamp": "2026-08-01T08:00:00Z", "SystemAddress": 44, "MarketID": 444,
                "StationName": "Low Port", "StationType": "Outpost", "StationFaction": {"Name": "Low Co"}},
               {"event": "Location", "timestamp": "2026-12-01T08:00:00Z", "StarSystem": "Delta", "SystemAddress": 44,
                "Docked": True, "StationName": "Low Port", "StationType": "Outpost", "MarketID": 444}]
        live = {"system": {"id64": 44}, "status": {"destination": {"system": 44, "body": 5, "name": "Low Port"}}}
        st = self.dt.station_block(self.dt.station_index(evs), evs, live)
        self.assertEqual((st["kind"], st["known"], st["type"], st["faction"]), ("station", True, "Outpost", "Low Co"))
        self.assertEqual(st["last_docked"], parse_ts("2026-12-01T08:00:00Z"), "the login on the pad counts")
        only = self.dt.station_block(self.dt.station_index(evs[1:]), evs[1:], live)
        self.assertEqual((only["known"], only["market_id"]), (True, 444))

    def test_station_drop_is_no_signal(self):
        """T1 (live flight 11.12.): the drop at a station has Threat 0, a
        MarketID and the station's name as its Type - a station, not a signal
        source; its type from the FSS, or the history by MarketID."""
        arrive = {"event": "FSDJump", "timestamp": "2026-12-11T10:00:00Z", "SystemAddress": 55}
        fss = {"event": "FSSSignalDiscovered", "timestamp": "2026-12-11T10:00:01Z", "SystemAddress": 55,
               "SignalName": "Vega Hub", "SignalType": "StationBernalSphere", "IsStation": True}
        drop = {"event": "SupercruiseDestinationDrop", "timestamp": "2026-12-11T10:05:00Z", "Type": "Vega Hub",
                "Threat": 0, "MarketID": 777}
        live = {"system": {"id64": 55}, "status": {"destination": {"system": 55, "body": 23, "name": "Vega Hub"},
                                                   "dest_ts": 1.0}}
        evs = [arrive, fss, drop]
        self.assertIsNone(self.dt.signal_threat(evs, 55, "Vega Hub", 0.0), "a drop with a MarketID is no signal")
        st = self.dt.station_block(self.dt.station_index(evs), evs, live, FakeTargetDb())
        self.assertEqual((st["kind"], st["known"], st["market_id"], st["type"]), ("station", False, 777, "Ocellus"))
        self.assertNotIn("threat", st)
        got = self.dt.lines({"order": ["station"], "station": st})
        self.assertEqual(got[0][1], "STATION · Vega Hub · Ocellus starport")
        self.assertIn(("na", "Details after the first docking."), got)
        docked = {"event": "Docked", "timestamp": "2026-11-01T10:00:00Z", "SystemAddress": 55, "MarketID": 777,
                  "StationName": "Old Vega", "StationType": "Ocellus", "StationFaction": {"Name": "Vega Co"}}
        evs = [docked] + evs
        st = self.dt.station_block(self.dt.station_index(evs), evs, live, FakeTargetDb())
        self.assertEqual((st["kind"], st["known"], st["faction"]), ("station", True, "Vega Co"), "by MarketID")
        typ = self.dt.fss_station
        self.assertEqual([typ([arrive, dict(fss, SignalType=s)], 55, "Vega Hub") for s in
                          ("StationCoriolis", "StationDodec", "StationONeilOrbis", "Weird")],
                         ["Coriolis", "Dodec", "Orbis", "Weird"])
        self.assertIsNone(typ([fss, arrive], 55, "Vega Hub"), "before the arrival: not here now")

    def test_uss_by_its_key(self):
        """T3 (live flight 11.12.): every USS is "Unidentified signal source";
        its type is only in the key "$USS_<Type>;" - worded by the table, and
        its threat found by the key and the USSType the FSS saw under it."""
        arrive = {"event": "FSDJump", "timestamp": "2026-12-11T10:00:00Z", "SystemAddress": 66}

        def fss(key, typ, loc, thr):
            return {"event": "FSSSignalDiscovered", "timestamp": "2026-12-11T10:00:01Z", "SystemAddress": 66,
                    "SignalName": key, "SignalName_Localised": "Unidentified signal source", "SignalType": "USS",
                    "USSType": typ, "USSType_Localised": loc, "ThreatLevel": thr}
        hge = fss("$USS_HighGradeEmissions;", "$USS_Type_ValuableSalvage;", "High grade emissions", 0)
        weap = fss("$USS_WeaponsFire;", "$USS_Type_WeaponsFire;", "Weapons fire", 4)
        drop = {"event": "SupercruiseDestinationDrop", "timestamp": "2026-12-11T10:09:00Z",
                "Type": "$USS_Type_ValuableSalvage;", "Type_Localised": "High grade emissions", "Threat": 2}

        def pick(evs, key, name="Unidentified signal source"):
            live = {"system": {"id64": 66}, "status": {"destination": {"system": 66, "body": 2, "name": name,
                                                                       "name_key": key}, "dest_ts": 5.0}}
            return self.dt.station_block(self.dt.station_index(evs), evs, live, FakeTargetDb())
        st = pick([arrive, hge, weap], "$USS_HighGradeEmissions;")
        self.assertEqual((st["kind"], st["uss"], st["threat"]), ("signal", "HighGradeEmissions", 0),
                         "the weapons fire signal is another USS, not this one")
        self.assertEqual(self.dt.lines({"order": ["station"], "station": st})[0][1],
                         "DESTINATION · High grade emissions · threat 0")
        self.assertEqual(pick([arrive, hge, weap, drop], "$USS_HighGradeEmissions;")["threat"], 2, "the drop's Type")
        bare = pick([arrive], "$USS_WeaponsFire;")
        self.assertEqual((bare["kind"], bare["uss"], bare["threat"]), ("signal", "WeaponsFire", None),
                         "a USS without a threat known yet")
        odd = pick([arrive], "$USS_Strange;")
        self.assertEqual((odd["kind"], odd.get("uss"), odd["name"]), ("signal", None, "Unidentified signal source"),
                         "an unknown type keeps the localised name")
        self.assertEqual(dict(self.dt.USS_TYPES)["DistressSignal"], dict(self.dt.USS_TYPES)["Distress"])

    def test_fss_threat_level(self):
        """Review 1 #1: FSSSignalDiscovered writes ThreatLevel (USSThreat is the
        old USSDrop's field, kept as a fallback) - the threat before the drop."""
        arrive = {"event": "FSDJump", "timestamp": "2026-12-11T10:00:00Z", "SystemAddress": 66}
        real = {"timestamp": "2026-12-11T10:00:01Z", "event": "FSSSignalDiscovered", "SystemAddress": 66,
                "SignalName": "$USS_DegradedEmissions;", "SignalName_Localised": "Unidentified signal source",
                "SignalType": "USS", "USSType": "$USS_Type_Salvage;", "USSType_Localised": "Degraded emissions",
                "SpawningState": "$FactionState_None;", "SpawningState_Localised": "None",
                "SpawningFaction": "$faction_none;", "SpawningFaction_Localised": "None",
                "ThreatLevel": 3, "TimeRemaining": 1200.0}
        self.assertEqual(self.dt.signal_threat([arrive, real], 66, "Unidentified signal source", 0,
                                               "$USS_DegradedEmissions;"), 3)
        old = {k: v for k, v in real.items() if k != "ThreatLevel"}
        self.assertEqual(self.dt.signal_threat([arrive, dict(old, USSThreat=1)], 66, "Unidentified signal source", 0,
                                               "$USS_DegradedEmissions;"), 1, "USSThreat as a fallback")

    def test_body_is_the_parent(self):
        """T2 (live flight 11.12.): Status.json's Body of a site, beacon, RES,
        USS or carrier is its PARENT body - "body" only when the names agree."""
        beacon = self.station(22, {"system": 22, "body": 3, "name": "Nav Beacon"})
        self.assertEqual((beacon["kind"], beacon["body"]), ("place", "Beta 3"))
        self.assertNotIn("dist_ls", beacon, "the body's distance is not the place's")
        self.assertEqual(self.dt.lines({"order": ["station"], "station": beacon})[0][1],
                         "DESTINATION · Nav Beacon · place at Beta 3")
        self.assertEqual(self.station(22, {"system": 22, "body": 3, "name": "beta 3"})["kind"], "body")
        for name in ("$EXT_PANEL_ColonisationShip:#index=1;", "Orbital Construction Site: Vega Ring"):
            site = self.station(22, {"system": 22, "body": 3, "name": name})
            self.assertEqual((site["kind"], site["body"]), ("construction", "Beta 3"), name)
        got = self.dt.lines({"order": ["station"], "station": site})
        self.assertEqual(got, [("active", "DESTINATION · Orbital Construction Site: Vega Ring · construction site · "
                                          "place at Beta 3"), ("na", "Details after the first docking.")])
        # review 1 #2: live.py keeps Name_Localised as the name - the key is in name_key
        loc = self.station(22, {"system": 22, "body": 3, "name": "System Colonisation Ship",
                                "name_key": "$EXT_PANEL_ColonisationShip:#index=1;"})
        self.assertEqual((loc["kind"], loc["name"]), ("construction", "System Colonisation Ship"), "by its key")
        far = self.station(22, {"system": 22, "body": 77, "name": "$EXT_PANEL_ColonisationShip:#index=2;"})
        self.assertEqual((far["kind"], far["body_id"]), ("construction", 77), "no body in the database: its id")

    def test_review1_minor(self):
        """Review 1: a body row without a name keeps the body id; an O'Neil
        cylinder is worded like Orbis; a PowerEmissions USS matches the English
        game's "Power Wreckage Signature" drop without an FSS signal."""
        class NoName(FakeTargetDb):
            def body(self, id64, body_id):
                return {"name": None, "arrival_ls": None}
        live = {"system": {"id64": 22}, "status": {"destination": {"system": 22, "body": 8, "name": "Nav Beacon"}}}
        st = self.dt.station_block(self.idx, TARGET_EVS, live, NoName())
        self.assertEqual((st["kind"], st.get("body"), st["body_id"]), ("place", None, 8))
        self.assertIn("body 8", self.dt.lines({"order": ["station"], "station": st})[0][1])
        arrive = {"event": "FSDJump", "timestamp": "2026-12-11T10:00:00Z", "SystemAddress": 22}
        cyl = {"event": "FSSSignalDiscovered", "timestamp": "2026-12-11T10:00:01Z", "SystemAddress": 22,
               "SignalName": "Tall Hub", "SignalType": "StationONeilCylinder", "IsStation": True}
        self.assertEqual(self.dt.fss_station([arrive, cyl], 22, "Tall Hub"), "Orbis")
        drop = {"event": "SupercruiseDestinationDrop", "timestamp": "2026-12-11T10:05:00Z",
                "Type": "$USS_Type_PowerEmissions;", "Type_Localised": "Power Wreckage Signature", "Threat": 1}
        self.assertEqual(self.dt.signal_threat([arrive, drop], 22, "Unidentified signal source", 0,
                                               "$USS_PowerEmissions;"), 1)

    def test_carriers(self):
        """T6 (live flight 11.12.): a carrier's name ("NAME XXX-XXX", "NAME | TAG")
        has no type - found by exact name among the signals of this system;
        without one a callsign says "carrier?"."""
        arrive = {"event": "FSDJump", "timestamp": "2026-12-11T10:00:00Z", "SystemAddress": 22}

        def sig(name, typ, **kw):
            return dict({"event": "FSSSignalDiscovered", "timestamp": "2026-12-11T10:00:01Z", "SystemAddress": 22,
                         "SignalName": name, "SignalType": typ}, **kw)
        evs = [arrive, sig("Night Owl Q2X-7KD", "FleetCarrier", IsStation=True),
               sig("Ember Hall | EMBR", "SquadronCarrier", IsStation=True),
               sig("Vega Ring", "StationBernalSphere", IsStation=True), sig("Nav Beacon", "NavBeacon")]

        def pick(name):
            live = {"system": {"id64": 22}, "status": {"destination": {"system": 22, "body": 3, "name": name}}}
            st = self.dt.station_block(self.dt.station_index(evs), evs, live, FakeTargetDb())
            return st, self.dt.lines({"order": ["station"], "station": st})[0][1]
        st, line = pick("Night Owl Q2X-7KD")
        self.assertEqual((st["kind"], st["type"], line), ("station", "FleetCarrier", "STATION · Night Owl Q2X-7KD · fleet carrier"))
        self.assertEqual(pick("Ember Hall | EMBR")[1], "STATION · Ember Hall | EMBR · squadron carrier")
        self.assertEqual(pick("Vega Ring")[1], "STATION · Vega Ring · Ocellus starport")
        st, line = pick("Lone Wolf Z9Z-0AA")
        self.assertEqual((st["kind"], st["type"], line),
                         ("place", "carrier", "DESTINATION · Lone Wolf Z9Z-0AA · carrier? · place at Beta 3"))
        self.assertEqual(pick("Nav Beacon")[0]["kind"], "place", "a beacon is no station")
        self.assertNotIn("type", pick("Quiet | TAG")[0], "no match, no callsign: no type")
        self.assertNotIn("type", pick("Ray Port")[0], "Ray Port is no carrier")

    def test_bernal_is_ocellus(self):
        """T5: Location (and Market.json) say "Bernal" where Docked says "Ocellus" - worded alike."""
        evs = [{"event": "Location", "timestamp": "2026-12-11T08:00:00Z", "StarSystem": "Delta", "SystemAddress": 44,
                "Docked": True, "StationName": "Ring Hub", "StationType": "Bernal", "MarketID": 445}]
        live = {"system": {"id64": 44}, "status": {"destination": {"system": 44, "body": 5, "name": "Ring Hub"}}}
        st = self.dt.station_block(self.dt.station_index(evs), evs, live)
        self.assertEqual(st["type"], "Bernal")
        self.assertEqual(self.dt.lines({"order": ["station"], "station": st})[0][1], "STATION · Ring Hub · Ocellus starport")
        words = dict(self.dt.STATION_TYPES)
        self.assertEqual(words["Bernal"], words["Ocellus"])

    def test_place_with_body(self):
        st = self.station(22, {"system": 22, "body": 12, "name": "Nowhere"})
        self.assertEqual((st["kind"], st["body_id"]), ("place", 12))
        self.assertIn("body 12", self.dt.lines({"order": ["station"], "station": st})[0][1])

    def test_readme_restart(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            self.assertIn("after a FIS restart the destination counts as just picked", " ".join(fh.read().split()))

    def test_events_kept(self):
        from fis import fleet
        self.assertIn("ApproachSettlement", fleet.EVENTS, "settlements known later too")
        self.assertIn("SupercruiseDestinationDrop", fleet.EVENTS, "the threat of a signal source")

    def test_page_newest_first(self):
        live = {"system": {"id64": 22, "pos": [0, 0, 0], "name": "Beta"},
                "target": {"name": "Gamma", "id64": 33, "ts": 100.0},
                "navroute": [{"name": "Beta", "pos": [0, 0, 0]}, {"name": "Gamma", "id64": 33, "pos": [3, 4, 0]}],
                "ship_target": {"ship": "Python", "pilot_key": "$npc_name_decorate:#name=Ray;", "pilot": "Ray",
                                "stage": 2, "shield": 0.8, "hull": 0.55, "ts": 300.0},
                "status": {"destination": {"system": 22, "body": 30, "name": "K7Q-1XZ"}, "dest_ts": 200.0}}
        jump = {"name": "Gamma", "ly": None, "star_class": "M", "scoop": True, "remaining": 1, "source": "target"}
        p = self.dt.page_target(_target_app(), live, jump)
        self.assertEqual((p["id"], p["level"], p["order"]), ("target", 0, ["ship", "station", "jump"]))
        j = p["jump"]
        self.assertEqual((j["name"], j["ly"], j["star_class"], j["scoop"], j["remaining"]), ("Gamma", 5.0, "M", True, 1),
                         "the distance from the route's StarPos")
        self.assertEqual((j["visited"], j["bodies"], j["body_count"], j["first"]), (True, 3, 12, 1))
        self.assertIsNotNone(j["visited_ts"])
        self.assertEqual(p["station"]["market_id"], 909)
        empty = self.dt.page_target(_target_app([]), {}, {})
        self.assertEqual((empty["jump"], empty["ship"], empty["station"], empty["order"]), (None, None, None, []))

    def test_lines(self):
        live = {"system": {"id64": 22}, "ship_target": {"ship": "Python", "pilot": "CMDR Jameson", "stage": 3,
                                                        "pilot_key": "$cmdr_decorate:#name=Jameson;", "legal": "Wanted",
                                                        "global_bounty": 5000, "ts": 3.0},
                "status": {"destination": {"system": 22, "body": 9, "name": "Ray Port"}, "dest_ts": 2.0}}
        p = self.dt.page_target(_target_app(), live, {})
        got = [(ln["state"], ln["text"]) for ln in flowdisplay.lines(None, p)]
        self.assertTrue(got[0][1].startswith("SHIP · Python · CMDR Jameson (CMDR)"), got)
        self.assertEqual(got[0][0], "warn", "Wanted: the caution mark")
        self.assertIn(("open", "reward on kill 5,000 Cr"), got, "no alarm for a bounty (N1: the GlobalBounty)")
        self.assertIn(("na", "Details after the first docking."), got)
        self.assertTrue(any(x[1].startswith("DESTINATION · Ray Port") for x in got), got)
        none = self.dt.page_target(_target_app([]), {}, {})
        self.assertEqual([(ln["state"], ln["text"]) for ln in flowdisplay.lines(None, none)],
                         [("na", "Nothing selected.")])
        self.assertEqual(flowdisplay.TITLES["target"], ("TARGET", "ZIEL"))

    def test_js_words_match(self):
        """display.js words every service and fine the server sends."""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "web", "js", "views", "display.js"), encoding="utf-8") as fh:
            js = fh.read()

        def keys(name):
            i = js.index("const %s = {" % name)
            return re.findall(r'(\w+): N_\(', js[i:js.index("};", i)])
        self.assertEqual(keys("SERVICE"), [k for k, _ in self.dt.SERVICES])
        self.assertEqual(keys("FINE"), [k for k, _ in self.dt.FINES])
        self.assertEqual(keys("STATION_TYPE"), [k for k, _ in self.dt.STATION_TYPES])
        self.assertEqual(keys("USS_TYPE"), [k for k, _ in self.dt.USS_TYPES])
        self.assertEqual([k for k, _ in self.dt.STATION_TYPES],
                         ["Coriolis", "Orbis", "Ocellus", "Bernal", "Outpost", "AsteroidBase", "MegaShip", "FleetCarrier",
                          "CraterOutpost", "CraterPort", "OnFootSettlement", "SurfaceStation",
                          "PlanetaryConstructionDepot", "SpaceConstructionDepot", "Dodec", "SquadronCarrier", "carrier"])

    def test_knowledge_cached(self):
        """Review 11.12.: the jump target's database reads once per database state."""
        live = {"system": {"id64": 22, "pos": [0, 0, 0]}, "target": {"name": "Gamma", "id64": 33, "ts": 1.0}}
        jump = {"name": "Gamma", "ly": 7.0, "star_class": "M", "scoop": True, "remaining": 1, "source": "target"}
        app = _target_app()
        FakeTargetDb.reads = 0
        a = self.dt.page_target(app, live, jump)
        b = self.dt.page_target(app, live, jump)
        self.assertEqual((a["jump"], FakeTargetDb.reads), (b["jump"], 1))


class TestTemplates(unittest.TestCase):
    def test_every_template_translated(self):
        """Each text of the task model is marked in display.js - so test_i18n
        finds its German entry."""
        from fis.model import plugin
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "web", "js", "views", "display.js"), encoding="utf-8") as fh:
            js = fh.read()
        missing = [m for m in plugin().systasks.MSG.values() if 'N_(%s)' % json.dumps(m, ensure_ascii=False) not in js]
        self.assertEqual(missing, [])


class TestSituation(unittest.TestCase):
    """MFD 5.4: flowdisplay.situation() - the facts for the browser's situation layer."""

    def test_situation_surface_and_focus(self):
        sit = flowdisplay.situation({"status": {"gui_focus": 10, "flags": 2, "flags2": 0, "lat": 1.0}},
                                    [{"id": "surface", "here": True}], False, "s")
        self.assertIs(sit["surface"], True)
        self.assertEqual(sit["gui_focus"], 10)
        self.assertEqual(sit["sys_sig"], "s")

    def test_situation_surface_is_on_the_ground(self):
        """Spec 12.1: landed, in the SRV or Nomad, on foot - not the PLANET CLOSE page's orbital cruise or glide."""
        here = [{"id": "surface", "here": True}]

        def surf(flags, flags2=0, lat=12.5):
            return flowdisplay.situation({"status": {"flags": flags, "flags2": flags2, "lat": lat}}, here, False, "")["surface"]
        self.assertEqual([surf(2), surf(1 << 26), surf(0, 1), surf(1 << 24), surf(0), surf(2, lat=None)],
                         [True, True, True, False, False, False], "landed, SRV, on foot | glide, orbital cruise, no position")

    def test_situation_destination_key(self):
        dest = {"system": 1, "body": 5, "name": "Ring A", "name_key": "$x;"}
        sit = flowdisplay.situation({"system": {"id64": 1, "name": "Sol"}, "status": {"destination": dest}}, [], False, "")
        self.assertEqual(sit["destination"], {"name": "Ring A", "key": "1:5:$x;"})
        self.assertIsNone(flowdisplay.situation({"status": {}}, [], False, "")["destination"])

    def test_situation_destination_only_here(self):
        """Spec 12.1: the destination is a body or station in this system - Status.json also names a system
        picked in the galaxy map (Body 0 under the system's name), and on a route the next system."""
        here = {"id64": 10, "name": "Sol"}

        def dest(**d):
            return flowdisplay.situation({"system": here, "status": {"destination": d}}, [], False, "")["destination"]
        self.assertIsNone(dest(system=10, body=0, name="Sol", name_key="Sol"), "this system itself")
        self.assertIsNone(dest(system=11, body=0, name="Alpha", name_key="Alpha"), "the next system of a route")
        self.assertIsNone(dest(system=11, body=3, name="Alpha 2", name_key="Alpha 2"), "a body elsewhere")
        self.assertEqual(dest(system=10, body=3, name="Earth", name_key="Earth")["name"], "Earth")
        self.assertEqual(dest(system=10, body=0, name="Daedalus", name_key="Daedalus")["name"], "Daedalus",
                         "a station around the star (Body 0) is a station")
        self.assertIsNone(flowdisplay.situation({"status": {"destination": {"system": 10, "body": 3, "name": "Earth"}}},
                                                [], False, "")["destination"], "no current system known: none")

    def test_readme_situation_fields(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            row = next(ln for ln in fh if ln.startswith("| `situation` |"))
        self.assertIn("a body or station in the current system", row)
        self.assertIn("unix seconds", row)

    def test_situation_lamps_level(self):
        lamps = {"id": "lamps", "lamps": [{"level": 2, "on": True}, {"level": 3, "on": False}]}
        self.assertEqual(flowdisplay.situation({}, [lamps], False, "")["lamps_level"], 2)
        self.assertEqual(flowdisplay.situation({}, [], False, "")["lamps_level"], 0)

    def test_situation_lock_and_fsd_target(self):
        live = {"ship_target": {"pilot": "Bob", "ship_key": "viper"},
                "target": {"name": "Col 1", "ts": 12.5}}
        sit = flowdisplay.situation(live, [], True, "")
        self.assertEqual(sit["ship_locked"], "Bob|viper")
        self.assertEqual(sit["fsd_target"], {"system": "Col 1", "ts": 12.5})
        self.assertIs(sit["mining"], True)
        empty = flowdisplay.situation({}, [], False, "")
        self.assertEqual((empty["ship_locked"], empty["fsd_target"]), (None, None))

    def test_situation_pad(self):
        """LANDING PAD (5.4): docking granted with a pad known - the live pad state (fis/pads.py), until it ends."""
        pad = {"pad": 7, "station": "X1X-11X", "type": "FleetCarrier", "ts": 1.0, "where": None}
        self.assertIs(flowdisplay.situation({"pad": pad}, [], False, "")["pad"], True)
        self.assertIs(flowdisplay.situation({"pad": None}, [], False, "")["pad"], False)
        self.assertIs(flowdisplay.situation({}, [], False, "")["pad"], False)
        self.assertIs(flowdisplay.SITUATION_NONE["pad"], False)

    def test_situation_mining_follows_the_gate_not_the_page(self):
        self.assertIs(flowdisplay.situation({}, [{"id": "mining", "mining": None}], False, "")["mining"], False)
        self.assertIs(flowdisplay.situation({}, [{"id": "mining", "mining": {}}], True, "")["mining"], True)


class TestMiningPage(unittest.TestCase):
    """MFD 5.4: the MINING page (flowdisplay.page_mining) and the pages' list."""

    HOLD = {"limpets": 40, "goods": [{"key": "platinum", "name": "Platinum", "count": 12},
                                     {"key": "gold", "name": "Gold", "count": 8}],
            "used": 60, "free": 4, "capacity": 64, "rate_h": 120, "key": "platinum", "ticks": [5, 70, "x"],
            "balance": {"n": 36, "state": "over", "tol": 2},
            "rocks": [{"materials": [{"key": "gold", "name": "Gold", "pct": 11.0},
                                     {"key": "platinum", "name": "Platinum", "pct": 32.5}],
                       "content": "high", "t": 1.0, "remaining": 80.0, "motherlode": None}]}

    def test_mining_page_fields(self):
        page = flowdisplay.page_mining(self.HOLD)
        self.assertEqual((page["id"], page["level"]), ("mining", 0))
        m = page["mining"]
        self.assertEqual(sorted(m), ["balance", "capacity", "free", "last", "limpets", "ore", "per_hour", "ticks"])
        self.assertEqual(m["ticks"], [5, 70])          # 21.12.2026: the REFINED bar, seconds ago
        self.assertEqual(m["balance"]["state"], "over")  # 21.12.2026: steer to full with none left
        self.assertEqual((m["limpets"], m["ore"], m["free"], m["capacity"], m["per_hour"]), (40, 20, 4, 64, 120))
        self.assertEqual(m["last"], {"name": "Platinum", "content": "high", "best": "Platinum", "pct": 32.5,
                                     "mats": [{"name": "Platinum", "pct": 32.5, "key": True},
                                              {"name": "Gold", "pct": 11.0, "key": False}],
                                     "remaining": 80.0, "motherlode": None})
        flat = flowdisplay.page_mining({"limpets": 1, "goods": 7, "free": 2, "per_hour": 9, "last": None})
        self.assertEqual((flat["mining"]["ore"], flat["mining"]["per_hour"], flat["mining"]["last"]), (7, 9, None))
        self.assertEqual(flat["mining"]["ticks"], [])
        self.assertIsNone(flat["mining"]["balance"])

    def test_mining_page_without_hold(self):
        page = flowdisplay.page_mining(None)
        self.assertEqual((page["id"], page["level"], page["mining"]), ("mining", 0, None))
        self.assertEqual(flowdisplay.lines(None, dict(page, title={})), [])
        self.assertTrue(flowdisplay.lines(None, flowdisplay.page_mining(self.HOLD)))
        self.assertEqual(flowdisplay.page_system("a:1"), {"id": "system", "level": 0, "sig": "a:1"})
        self.assertEqual(flowdisplay.TITLES["mining"], ("MINING", "MINING"))
        self.assertEqual(flowdisplay.TITLES["system"], ("SYSTEM", "SYSTEM"))

    def test_display_pages_parity_list(self):
        from fis.model import plugin
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "displayer.js"), encoding="utf-8") as fh:
            ring = json.loads(re.search(r"export const DISPLAY_PAGES = (\[[^\]]*\]);", fh.read()).group(1))
        self.assertEqual(list(plugin().systasks.DISPLAY_PAGES), ring)
        self.assertEqual(tuple(ring), flowdisplay.PAGES)
        self.assertEqual(ring[-5:], ["surface", "mining", "system", "pad", "approach"])


class TestDisplayApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-flow-")
        cls.db_path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cls.cfg = make_cfg(cls.db_path, cls.tmp)
        cls.cfg.edmc_config = os.path.join(cls.tmp, "no-config.toml")
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=Database(cls.db_path))
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.load(r)

    def test_off_by_default(self):
        self.cfg.displays = False
        d = self.get("/api/display")
        self.assertEqual((d["v"], d["enabled"], d["available"]), (1, False, True))
        self.assertNotIn("tasks", d, "switched off: no data")

    def test_on_tasks(self):
        self.cfg.displays = True
        try:
            d = self.get("/api/display")
        finally:
            self.cfg.displays = False
        self.assertEqual(d["system"], fx.SYS)
        steps = {s["key"]: s["state"] for s in d["tasks"]["steps"]}
        self.assertEqual(list(steps), ["fss", "dss", "bodies", "panel", "jump"])
        self.assertEqual(steps["fss"], "done")
        from fis.model import plugin
        templates = set(plugin().systasks.MSG.values())
        self.assertIn(d["tasks"]["next"]["text"]["t"], templates)
        self.assertEqual([p["id"] for p in d["pages"]],
                         ["tasks", "jump", "fuel", "flightplan", "debrief", "nn", "lamps", "target", "surface", "mining",
                          "system", "pad", "approach"])
        for p in d["pages"]:
            self.assertEqual(p["level"], max([c["level"] for c in p["causes"]] or [0]), "E8: each page its level")
        self.assertIn("arrive:%s" % fx.SYS_ID, [c["key"] for c in d["pages"][0]["causes"]], "the arrival raises TASKS")
        self.assertIn("systems", d["pages"][4]["debrief"])
        self.assertEqual(d["pages"][1]["jump"]["star_class"], "M")
        self.assertTrue(d["pages"][1]["jump"]["scoop"], "an M star is scoopable")
        self.assertIn("jumps_left", d["pages"][2]["fuel"])
        self.assertIn("state", d["pages"][2]["fuel"], "the fuel level as a word the display translates")
        jump = next(s for s in d["tasks"]["steps"] if s["key"] == "jump")
        self.assertEqual(jump["act"]["a"]["name"], fx.NEXT, "the FSDTarget is the next jump")
        lamps = d["pages"][6]
        self.assertEqual((lamps["level"], lamps["causes"]), (0, []), "5.4.0: LAMPS never calls itself up")
        self.assertEqual(len(lamps["lamps"]), 26)
        self.assertEqual(lamps["title"], {"en": "LAMPS", "de": "LAMPEN"})
        tgt = d["pages"][7]
        self.assertEqual((tgt["level"], tgt["causes"], tgt["title"]), (0, [], {"en": "TARGET", "de": "ZIEL"}))
        self.assertEqual(tgt["jump"]["name"], fx.NEXT, "the FSDTarget is the jump target")
        self.assertIn("jump", tgt["order"])
        self.assertTrue(set(tgt["order"]) <= {"jump", "ship", "station"})
        sf = d["pages"][8]
        self.assertEqual((sf["level"], sf["causes"], sf["title"]), (0, [], {"en": "PLANET CLOSE", "de": "PLANET NAH"}))
        self.assertIn("here", sf)

    def _calm_display(self, hops):
        """/api/display with a scoop-fitted ship, 4 full jumps of fuel and 5 jumps to go (K11)."""
        from unittest import mock
        base = self.app.live_state()
        here = base["system"]["name"]
        nav = [{"name": here, "id64": base["system"]["id64"], "pos": base["system"].get("pos"), "star_class": "T"}] + \
              [{"name": "Qux %d" % i, "id64": 900 + i, "pos": [float(i), 0.0, 0.0], "star_class": c}
               for i, c in enumerate(hops)]
        live = dict(base, system=dict(base["system"], star_class="T"), navroute=nav, fuel={"main": 20.0}, jumps=[[50.0, 5.0]] * 5, ship=dict(
            base.get("ship") or {}, max_jump=50.0, fuel_capacity=32.0), loadout={
            "event": "Loadout", "Ship": "quxship", "Modules": [{"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}]},
            target=dict(base.get("target") or {}, name=fx.NEXT, remaining_jumps=5))
        self.cfg.displays = True
        try:
            with mock.patch.object(self.app, "live_state", lambda: live):
                return flowdisplay.build(self.app, {})
        finally:
            self.cfg.displays = False

    def test_calm_fuel_raises_no_display(self):
        """KOMFORT K11: a tank short for the route but with a scoop star ahead calls up nothing."""
        d = self._calm_display(["T", "K", "T", "T", "T"])
        fuel = next(p for p in d["pages"] if p["id"] == "fuel")
        self.assertIs(fuel["fuel"]["calm"], True)
        chk = next(c for s in d["tasks"]["steps"] if s["key"] == "jump" for c in s.get("checks") or [] if c["key"] == "fuel")
        self.assertEqual((chk["state"], chk["warn"]), ("open", False), "short, but quiet")
        self.assertEqual(fuel["causes"], [])
        self.assertNotEqual(d["recommended"], "fuel")

    def test_not_calm_fuel_still_raises(self):
        d = self._calm_display(["T", "T", "T", "T", "T"])
        fuel = next(p for p in d["pages"] if p["id"] == "fuel")
        self.assertIs(fuel["fuel"]["calm"], False)
        self.assertEqual(fuel["level"], 2)
        self.assertEqual(d["recommended"], "fuel")

    def _build_with(self, events, calls):
        """One /api/display answer with the journal `events` and a counting mining.build_live."""
        from unittest import mock
        from fis import mining

        def fake(*args, **kw):
            calls.append(1)
            return dict(TestMiningPage.HOLD)
        self.cfg.displays = True
        try:
            with mock.patch.object(flowdisplay, "_events", lambda app: events), \
                    mock.patch.object(mining, "build_live", fake):
                return flowdisplay.build(self.app, {})
        finally:
            self.cfg.displays = False

    def test_build_live_once(self):
        """The hold _mining reads is the one the page shows: one build_live per answer, none with the gate shut."""
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        calls = []
        d = self._build_with([{"event": "ProspectedAsteroid", "timestamp": stamp,
                               "Materials": [{"Name": "Platinum", "Proportion": 30.0}]}], calls)
        self.assertEqual(len(calls), 1)
        page = next(p for p in d["pages"] if p["id"] == "mining")
        self.assertEqual(page["mining"]["limpets"], 40)
        self.assertIs(d["situation"]["mining"], True)
        calls.clear()
        d = self._build_with([], calls)
        self.assertEqual(calls, [], "gate shut: build_live does not run")
        page = next(p for p in d["pages"] if p["id"] == "mining")
        self.assertIsNone(page["mining"])
        self.assertIs(d["situation"]["mining"], False, "the situation follows the gate, not the page")

    def test_build_live_raises(self):
        """A failing build_live: the answer stands, the page shows no values."""
        from unittest import mock
        from fis import mining
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.cfg.displays = True
        try:
            with mock.patch.object(flowdisplay, "_events", lambda app: [{"event": "ProspectedAsteroid", "timestamp": stamp}]), \
                    mock.patch.object(mining, "build_live", side_effect=RuntimeError("boom")):
                d = flowdisplay.build(self.app, {})
        finally:
            self.cfg.displays = False
        self.assertIsNone(next(p for p in d["pages"] if p["id"] == "mining")["mining"])
        self.assertIs(d["situation"]["mining"], True)

    def test_lines_carry_msg(self):
        """5.4.0: the fixture's /api/display - every line of every page has its message."""
        self.cfg.displays = True
        try:
            d = self.get("/api/display")
        finally:
            self.cfg.displays = False
        lines = [ln for p in d["pages"] for ln in p["lines"]]
        self.assertGreater(len(lines), 5)
        for ln in lines:
            _check_line(self, ln)

    def test_display_answer_has_situation(self):
        self.cfg.displays = True
        try:
            d = self.get("/api/display")
        finally:
            self.cfg.displays = False
        keys = ["approach", "combat", "destination", "fsd_target", "gui_focus", "lamps_level", "mining", "pad", "ship_locked",
                "surface", "sys_sig"]
        self.assertEqual(sorted(d["situation"]), keys)
        self.assertIs(d["auto_external"], False)
        self.assertIs(d["situation"]["mining"], False)

    def test_pad_page_in_answer(self):
        """LANDING PAD (5.4): /api/display carries the live pad (fis/pads.py) on the page `pad`, and the
        situation says so; without a grant the page has `pad` null and one line asking to request docking."""
        from unittest import mock
        pad = {"pad": 7, "station": "X1X-11X", "type": "FleetCarrier", "ts": 1_800_000_000.0,
               "where": {"kind": "fleet", "index": 6, "box": [48, 76], "deck": [[-12, 22, -2, 38, "L"]] * 16}}
        orig = self.app.live_state
        self.cfg.displays = True
        try:
            with mock.patch.object(self.app, "live_state", lambda: dict(orig(), pad=pad)):
                on = flowdisplay.build(self.app, {}, 1_800_000_000.0)
            off = flowdisplay.build(self.app, {}, 1_800_000_000.0)
        finally:
            self.cfg.displays = False
        page = next(p for p in on["pages"] if p["id"] == "pad")
        self.assertEqual((page["level"], page["causes"], page["title"]), (0, [], {"en": "LANDING PAD", "de": "LANDEPLATZ"}))
        self.assertEqual(page["pad"], pad, "the live pad dict as SHIP has it")
        self.assertEqual(page["lines"][0]["text"], "Pad 7 · X1X-11X · fleet carrier")
        self.assertIs(on["situation"]["pad"], True)
        empty = next(p for p in off["pages"] if p["id"] == "pad")
        self.assertIsNone(empty["pad"])
        self.assertEqual([ln["text"] for ln in empty["lines"]], ["No landing pad granted - request docking."])
        self.assertIs(off["situation"]["pad"], False)
        self.assertEqual(on["v"], 1, "a page and a situation key added: the schema stays v1")

    def _build_patched(self, **patch):
        from unittest import mock
        self.cfg.displays = True
        try:
            with mock.patch.multiple(flowdisplay, **patch):
                return flowdisplay.build(self.app, {}, 1_800_000_000.0)
        finally:
            self.cfg.displays = False

    def test_build_with_lamps_on(self):
        """lamp levels are words ("warning", "caution") - a lit lamp must not take /api/display down."""
        both = self._build_patched(_ship_lamps=lambda *a: {"panel": _panel(on={"overheat", "heat"}), "live": True})
        self.assertEqual(both["situation"]["lamps_level"], 3)
        caution = self._build_patched(_ship_lamps=lambda *a: {"panel": _panel(on={"heat"}), "live": True})
        self.assertEqual(caution["situation"]["lamps_level"], 2)
        self.assertEqual(flowdisplay.situation({}, [{"id": "lamps", "lamps": [{"level": "advisory", "on": True}]}],
                                               False, "")["lamps_level"], 1)

    def test_build_survives_a_failing_situation(self):
        def boom(*a, **k):
            raise RuntimeError("situation broke")
        d = self._build_patched(situation=boom)
        keys = ["approach", "combat", "destination", "fsd_target", "gui_focus", "lamps_level", "mining", "pad", "ship_locked",
                "surface", "sys_sig"]
        self.assertEqual(sorted(d["situation"]), keys)
        self.assertEqual((d["situation"]["lamps_level"], d["situation"]["surface"], d["situation"]["mining"]),
                         (0, False, False))
        self.assertIn("pages", d)

    def test_build_survives_a_failing_database(self):
        """The current system comes from the database when the journal has none (db.last_visited) - a locked
        or broken database must not take /api/display down (500); the SYSTEM page's sig then has no id64."""
        import sqlite3
        from unittest import mock

        def locked():
            raise sqlite3.OperationalError("database is locked")
        self.cfg.displays = True
        try:
            with mock.patch.object(self.app, "current_id64", side_effect=locked):
                d = flowdisplay.build(self.app, {}, 1_800_000_000.0)
        finally:
            self.cfg.displays = False
        self.assertIn("pages", d)
        self.assertTrue(d["situation"]["sys_sig"].startswith("None:"), d["situation"]["sys_sig"])

    def test_schema_v1(self):
        """E8c: /api/display follows schema v1 as FIS/README.md describes it."""
        self.cfg.displays = False
        off = self.get("/api/display")
        self.assertEqual(sorted(off), ["auto_external", "available", "enabled", "generated", "settings", "v"],
                         "off: no data")
        self.cfg.displays = True
        try:
            d = self.get("/api/display")
        finally:
            self.cfg.displays = False
        self.assertEqual(sorted(d), ["auto_external", "available", "enabled", "generated", "pages",
                                     "recommended", "settings", "situation", "system", "tasks", "v"])
        self.assertEqual(d["v"], 1)
        ids = [p["id"] for p in d["pages"]]
        self.assertEqual(ids, list(flowdisplay.PAGES))
        self.assertIn(d["recommended"], ids)
        for p in d["pages"]:
            for k in ("id", "level", "causes", "title", "lines"):
                self.assertIn(k, p, p["id"])
            self.assertIn(p["level"], (0, 1, 2, 3))
            self.assertEqual(sorted(p["title"]), ["de", "en"])
            for c in p["causes"]:
                self.assertEqual(sorted(c), ["key", "level"])
            for ln in p["lines"]:
                self.assertIn(sorted(ln), (["mark", "state", "text"], ["mark", "msg", "state", "text"]))
                if "msg" in ln:
                    self.assertTrue(set(ln["msg"]) <= {"t", "a", "d", "raw"}, ln["msg"])
                self.assertIn(ln["state"], flowdisplay.STATE_MARK)
                self.assertEqual(ln["mark"], flowdisplay.STATE_MARK[ln["state"]])
                self.assertIsInstance(ln["text"], str)
        self.assertTrue(d["pages"][0]["lines"], "TASKS as plain lines")
        self.assertTrue(d["pages"][1]["lines"][0]["text"].startswith(fx.NEXT), "NEXT JUMP: the target first")
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            doc = fh.read()
        names = ["causes", "lines", "title", "level", "lamps", "probable", "target", "station", "order", "surface", "near"]
        for word in ["`%s`" % k for k in sorted(d) + names] + ['"v": 1']:
            self.assertIn(word, doc, "the schema in FIS/README.md names %s" % word)

    def test_tabs_unchanged(self):
        self.assertEqual(sorted(self.get("/api/briefing")), BRIEFING_KEYS)
        self.assertEqual(sorted(self.get("/api/system/current")), SYSTEM_KEYS)

    def post(self, path, body, headers=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers=dict({"Content-Type": "application/json"}, **(headers or {})))
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def test_hint_off(self):
        """E7: "don't ask again" - the FIS page only, kept in fis.ini, the profile untouched."""
        from fis.config import Config
        self.cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        code, _ = self.post("/api/display/hint_off", {"cls": "Icy body"})
        self.assertEqual(code, 403, "without the page's header: refused")
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}
        code, _ = self.post("/api/display/hint_off", {"cls": ""}, hdr)
        self.assertEqual(code, 400)
        code, d = self.post("/api/display/hint_off", {"cls": "Icy|body"}, hdr)
        self.assertEqual((code, d["hint_off"]), (200, ["Icybody"]), "the list separator never gets in")
        self.assertEqual(self.get("/api/settings")["hint_off"], ["Icybody"])
        back = Config().load(self.cfg.ini_path)
        self.assertEqual(back.hint_off, ["Icybody"])
        self.assertEqual(self.get("/api/settings")["flow"]["profile"], "full")
        self.cfg.hint_off = []

    def test_hint_off_refuses_control_characters(self):
        """Audit 5.4 S-B1: a carriage return in a planet class wrote new keys into fis.ini
        (plugin_dir = a share: code loaded at the next start) - refused on both routes."""
        import configparser
        from fis.config import Config
        self.cfg.ini_path = os.path.join(self.tmp, "fis-sb1.ini")
        self.cfg.hint_off = []
        page = {"X-FIS-Settings": "1", "Origin": self.base}
        hdr = {"X-FIS-Settings": "1"}   # settings: no Origin, the test server's port is not cfg.port
        try:
            for path, field, h in (("/api/display/hint_off", "cls", page), ("/api/settings", "hint_off", hdr)):
                for bad in ("a\rplugin_dir = X", "a\nplugin_dir = X", "a\x00b", "a\u2028b"):
                    code, _ = self.post(path, {field: bad}, h)
                    self.assertEqual(code, 400, "%s %r" % (path, bad))
                    self.assertEqual(self.cfg.hint_off, [], "nothing kept: %s %r" % (path, bad))
            code, d = self.post("/api/settings", {"hint_off": "Icy body"}, hdr)
            self.assertEqual((code, d["hint_off"]), (200, ["Icy body"]), "a plain class still goes in")
            cp = configparser.ConfigParser(interpolation=None)
            cp.read(self.cfg.ini_path, encoding="utf-8")
            self.assertNotIn("plugin_dir", cp["fis"])
            self.assertEqual(Config().load(self.cfg.ini_path).hint_off, ["Icy body"])
        finally:
            self.cfg.hint_off = []

    def test_settings_show_flow(self):
        d = self.get("/api/settings")
        self.assertIs(d["displays"], False)
        self.assertEqual(d["flow"]["profile"], "full")
        self.assertIs(d["flow"]["readable"], False)

    def test_settings_post_auto_external(self):
        hdr = {"X-FIS-Settings": "1"}   # no Origin: the test server's port is not cfg.port
        self.cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        try:
            self.assertIs(self.get("/api/settings")["display_auto_external"], False)
            code, d = self.post("/api/settings", {"display_auto_external": True}, hdr)
            self.assertEqual(code, 200)
            self.assertIs(self.cfg.display_auto_external, True)
            self.assertIs(d["display_auto_external"], True)
            self.assertIs(self.get("/api/display")["auto_external"], True)
            code, d = self.post("/api/settings", {"displays": False}, hdr)
            self.assertIs(self.cfg.display_auto_external, True, "a missing field keeps its value")
        finally:
            self.cfg.display_auto_external = False


# E8: the same flows through the Python reference and the browser's rules
FLOWS = [
    {"ring": ["tasks", "jump", "fuel"], "ops": [
        ["tick", {}, 0], ["tick", {"nn": [["fuel", 2]], "fuel": [["fuel", 2]]}, 1], ["go", "tasks", 2],
        ["tick", {"nn": [["fuel", 2]], "fuel": [["fuel", 2]]}, 3],
        ["tick", {"nn": [["hull", 3], ["fuel", 2]], "fuel": [["fuel", 2]]}, 4],
        ["tick", {"nn": [["fuel", 2]], "fuel": [["fuel", 2]]}, 5], ["tick", {}, 6],
        ["tick", {"nn": [["fuel", 3]], "fuel": [["fuel", 3]]}, 7]]},
    {"ring": ["tasks", "jump"], "ops": [
        ["touch", 0], ["tick", {"tasks": [["arrive:1", 1]], "jump": [["target:B", 1]]}, 5],
        ["tick", {"tasks": [["arrive:1", 1]], "jump": [["target:B", 1]]}, 11],
        ["tick", {"tasks": [["arrive:1", 1]], "jump": [["target:B", 1]]}, 40], ["tick", {"tasks": [["arrive:2", 1]]}, 60],
        ["go", "jump", 61], ["tick", {"tasks": [["arrive:2", 1], ["risk", 2]]}, 62], ["go", "jump", 63],
        ["tick", {"tasks": [["arrive:3", 1], ["risk", 2]]}, 90]]},
    {"ring": ["tasks"], "side": True, "ops": [["tick", {"fuel": [["fuel", 2]]}, 1], ["tick", {"nn": [["hull", 3]]}, 2]]},
    {"ring": ["jump", "fuel"], "role": "side", "ops": [["tick", {"fuel": [["fuel", 2]]}, 1], ["tick", {"nn": [["hull", 3]]}, 2]]},
    {"ring": ["jump"], "role": "fixed", "ops": [["tick", {"nn": [["hull", 3], ["fuel", 2]], "fuel": [["fuel", 2]]}, 1]]},
    {"ring": ["tasks", "jump"], "auto": False, "ops": [["tick", {"jump": [["target:B", 1]]}, 100]]},
    {"ring": [], "role": "odd", "ops": [["tick", "junk", 0], ["tick", {"debrief": [["session_end:9", 1]]}, 30]]},
    # 5.4.0: LAMPS - fixed, it stays; on a main display a warning still calls EMERGENCY
    {"ring": ["lamps"], "role": "fixed", "ops": [["tick", {"nn": [["hull", 3]], "fuel": [["fuel", 2]]}, 1],
                                                 ["tick", {"tasks": [["arrive:4", 1]]}, 60]]},
    {"ring": ["lamps", "tasks"], "ops": [["tick", {"nn": [["hull", 3]]}, 1], ["tick", {}, 2],
                                         ["tick", {"tasks": [["arrive:5", 1]]}, 30]]},
    # TARGET: the same - fixed it stays, a main display still goes to EMERGENCY
    {"ring": ["target"], "role": "fixed", "ops": [["tick", {"nn": [["hull", 3]]}, 1]]},
    {"ring": ["target", "lamps"], "ops": [["tick", {"nn": [["hull", 3]]}, 1], ["tick", {}, 2]]},
    # PLANET CLOSE: the same; the set of the three is fixed - switched by hand only (user 11.12.)
    {"ring": ["surface"], "role": "fixed", "ops": [["tick", {"nn": [["hull", 3]], "fuel": [["fuel", 2]]}, 1]]},
    {"ring": ["target", "lamps", "surface"], "role": "fixed", "ops": [
        ["go", "surface", 0], ["tick", {"debrief": [["session_end:9", 1]], "jump": [["target:C", 1]]}, 1],
        ["tick", {"debrief": [["session_end:9", 1]], "nn": [["hull", 3]]}, 30], ["tick", {}, 31]]},
]


def _causes(c):
    if not isinstance(c, dict):
        return c
    return {p: [{"key": k, "level": lv} for k, lv in v] for p, v in c.items()}


def run_py(flow):
    from fis.model import plugin
    d = plugin().systasks.Displayer(flow["ring"], flow.get("role", "main"), flow.get("auto", True), flow.get("side", False))
    out = []
    for op in flow["ops"]:
        if op[0] == "tick":
            out.append(d.tick(_causes(op[1]), op[2]))
        elif op[0] == "go":
            d.go(op[1], op[2])
        else:
            d.touch(op[1])
    return out


JS_RUN = """
import { readFileSync } from "node:fs";
const src = readFileSync(%s, "utf8");          // an ES module without package.json: load it as one
const { Displayer } = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
let raw = "";
process.stdin.on("data", (c) => { raw += c; });
process.stdin.on("end", () => {
  const res = [];
  for (const f of JSON.parse(raw)) {
    const d = new Displayer(f.ring, f.role || "main", f.auto !== false, !!f.side);
    const out = [];
    for (const op of f.ops) {
      if (op[0] === "tick") out.push(d.tick(op[1], op[2]));
      else if (op[0] === "go") d.go(op[1], op[2]);
      else d.touch(op[1]);
    }
    res.push(out);
  }
  process.stdout.write(JSON.stringify(res));
});
"""


class TestDisplayerParity(unittest.TestCase):
    """displayer.js does what systasks.Displayer does (rules 1-4)."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_same_flows(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "displayer.js"
        flows = [dict(f, ops=[[o[0], _causes(o[1])] + o[2:] if o[0] == "tick" else o for o in f["ops"]]) for f in FLOWS]
        r = subprocess.run(["node", "--input-type=module", "-e", JS_RUN % json.dumps(str(js))],
                           input=json.dumps(flows), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        for f, js_out in zip(FLOWS, got):
            self.assertEqual(json.loads(json.dumps(run_py(f))), js_out, f)

    def test_set_of_three_stays(self):
        """Browser check 11.12.: the set target · lamps · planet close is fixed - DEBRIEF
        (advisory) and EMERGENCY (warning) only show as chips, the page stays."""
        flow = FLOWS[-1]
        self.assertEqual((flow["ring"], flow["role"]), (["target", "lamps", "surface"], "fixed"))
        self.assertEqual([x["page"] for x in run_py(flow)], ["surface"] * 3)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            self.assertIn("target · lamps · planet close (switch by hand)", " ".join(fh.read().split()))

    def test_flows_meaningful(self):
        """The flows reach every rule (a check of the table above)."""
        first = run_py(FLOWS[0])
        self.assertEqual([x["page"] for x in first], ["tasks", "fuel", "tasks", "nn", "tasks", "tasks", "fuel"])
        second = run_py(FLOWS[1])
        self.assertEqual([x["page"] for x in second], ["tasks", "jump", "jump", "tasks", "tasks", "tasks"],
                         "the data risk calls TASKS up, is acknowledged, and a new arrival still calls TASKS")
        self.assertEqual([x["page"] for x in run_py(FLOWS[7])], ["lamps", "lamps"], "a fixed LAMPS display stays")
        self.assertEqual([x["page"] for x in run_py(FLOWS[8])], ["nn", "lamps", "tasks"],
                         "LAMPS on a main display: EMERGENCY on a warning, then back")
        self.assertEqual([x["page"] for x in run_py(FLOWS[9])], ["target"], "a fixed TARGET display stays")
        self.assertEqual([x["page"] for x in run_py(FLOWS[10])], ["nn", "target"])


THREAT_FLOWS = [
    {"ring": ["tasks"], "role": "main", "side": True,
     "ops": [["tick", {"nn": [["threat", 3]]}, 1]]},
    {"ring": ["tasks"], "role": "side", "ops": [["tick", {"nn": [["threat", 2]]}, 1]]},
    {"ring": ["tasks"], "role": "fixed", "ops": [["tick", {"nn": [["threat", 3]]}, 1]]},
    {"ring": ["tasks"], "ops": [["tick", {"nn": [["threat", 2]]}, 1], ["go", "tasks", 2],
                                ["tick", {"nn": [["threat", 2]]}, 3], ["tick", {"nn": [["threat", 3]]}, 4]]},
]


class TestThreatLevels(unittest.TestCase):
    """Threat warning: the NN list `threat` calls the page up on the existing levels (3 main, 2 side)."""

    def test_level3_calls_main_level2_calls_side(self):
        out = run_py(THREAT_FLOWS[0])
        self.assertEqual(out[0]["page"], "nn", "level 3 calls a main display")
        out = run_py(THREAT_FLOWS[1])
        self.assertEqual(out[0]["page"], "nn", "level 2 calls a side display")
        out = run_py(THREAT_FLOWS[2])
        self.assertEqual(out[0]["page"], "tasks", "a fixed display stays")
        self.assertEqual([c["key"] for c in out[0]["chips"]], ["threat"], "with a chip")

    def test_clr_then_rise(self):
        out = run_py(THREAT_FLOWS[3])
        self.assertEqual([x["page"] for x in out], ["nn", "tasks", "nn"],
                         "level 2 calls, CLR keeps it quiet, level 3 calls again")

    def test_page_causes_from_a_real_view(self):
        """The causes come from systasks.page_causes over a list built from threatwarn's own view."""
        import threatwarn
        from fis.model import plugin
        st = plugin().systasks
        w = threatwarn.Watch()
        w.feed("UnderAttack", {"event": "UnderAttack", "Target": "You"}, 1000.0)
        f = {"alerts": {"threat": threatwarn.nn_facts(threatwarn.view(w.snapshot(), 1001.0))}}
        c = st.page_causes(st.build(f, 1001.0), f)["nn"]
        self.assertIn({"key": "threat", "level": 3}, c)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_same_flows_in_js(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "displayer.js"
        flows = [dict(f, ops=[[o[0], _causes(o[1])] + o[2:] if o[0] == "tick" else o for o in f["ops"]])
                 for f in THREAT_FLOWS]
        r = subprocess.run(["node", "--input-type=module", "-e", JS_RUN % json.dumps(str(js))],
                           input=json.dumps(flows), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        for f, js_out in zip(THREAT_FLOWS, json.loads(r.stdout)):
            self.assertEqual(json.loads(json.dumps(run_py(f))), js_out, f)


# 5.4.0: the situation layer - the same flows through systasks.SituationLayer and situation.js
def _sit(**kw):
    base = {"surface": False, "gui_focus": None, "destination": None, "ship_locked": None, "fsd_target": None,
            "mining": False, "lamps_level": 0, "sys_sig": "", "pad": False, "approach": False}
    base.update(kw)
    return base


def _dest(key):
    return {"name": key, "key": key}


ALL_PAGES = ["tasks", "jump", "fuel", "flightplan", "debrief", "nn", "lamps", "target", "surface", "mining", "system",
             "pad", "approach"]


def _route_hop(k):
    """flowdisplay.situation() in system k of a plotted route: Status.json's destination is the next system."""
    live = {"system": {"id64": 100 + k, "name": "S%d" % k}, "target": {"name": "S%d" % (k + 1), "ts": 1000.0 + k},
            "status": {"destination": {"system": 101 + k, "body": 0, "name": "S%d" % (k + 1), "name_key": "S%d" % (k + 1)}}}
    return flowdisplay.situation(live, [], False, "")


# an op: ["step", sit, t, cur, pushed, touched]; touched -1000 = long untouched
SIT_FLOWS = {
    # a route flight: NEXT JUMP after each FSDTarget, then the base page - the next system is no TARGET
    "route_flight": {"ops": [
        ["step", _route_hop(0), 0, "system", False, -1000], ["step", _route_hop(1), 40, "system", False, -1000],
        ["step", _route_hop(1), 49, "jump", False, -1000], ["step", _route_hop(2), 80, "system", False, -1000],
        ["step", _route_hop(2), 89, "jump", False, -1000]]},
    "target_needs_stable_selection": {"ops": [
        ["step", _sit(destination=_dest("A")), 0, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 1, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 2, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 3.5, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 4.1, "system", False, -1000]]},
    "no_target_in_fss": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(ship_locked="Ship X", gui_focus=9), 1, "system", False, -1000],
        ["step", _sit(ship_locked="Ship X", gui_focus=9), 11, "system", False, -1000],
        ["step", _sit(ship_locked="Ship X", gui_focus=10), 12, "system", False, -1000],
        ["step", _sit(ship_locked="Ship X", gui_focus=None), 13, "system", False, -1000]]},
    "never_over_pushed": {"ops": [
        ["step", _sit(), 0, "nn", True, -1000],
        ["step", _sit(surface=True), 1, "nn", True, -1000],
        ["step", _sit(surface=True), 2, "nn", False, -1000]]},
    "dwell": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}), 0, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 4, "jump", False, -1000],
        ["step", _sit(destination=_dest("A")), 7.5, "jump", False, -1000],
        ["step", _sit(destination=_dest("A")), 8, "jump", False, -1000]]},
    "dwell_blocks_target": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(mining=True), 0, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 1, "mining", False, -1000],
        ["step", _sit(destination=_dest("A")), 5, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 8, "system", False, -1000]]},
    "surface_beats_dwell": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(mining=True), 0, "system", False, -1000],
        ["step", _sit(surface=True), 1, "mining", False, -1000]]},
    "lamps_switchable": {"lamps": False, "ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(lamps_level=3), 1, "mining", False, -1000]]},
    "lamps_on_beats_surface": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(lamps_level=2, surface=True), 1, "system", False, -1000],
        ["step", _sit(lamps_level=1, surface=True), 2, "lamps", False, -1000]]},
    "back_to_base": {"ops": [
        ["step", _sit(surface=True), -1, "system", False, -1000],
        ["step", _sit(surface=True), 0, "system", False, -1000],
        ["step", _sit(), 5, "surface", False, -1000],
        ["step", _sit(), 8, "surface", False, -1000]]},
    "base_tasks_without_3d": {"avail": ["tasks", "surface"], "tablet3d": False, "ops": [
        ["step", _sit(), 0, "tasks", False, -1000],
        ["step", _sit(surface=True), 1, "tasks", False, -1000],
        ["step", _sit(), 20, "surface", False, -1000],
        ["step", _sit(), 30, "tasks", False, -1000]]},
    "first_call_only_records": {"ops": [
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}, destination=_dest("A")), 0, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}, destination=_dest("A")), 20, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Y", "ts": "t2"}, destination=_dest("A")), 21, "system", False, -1000]]},
    "idle_gate": {"ops": [
        ["step", _sit(), 0, "system", False, 0],
        ["step", _sit(surface=True), 5, "system", False, 0],
        ["step", _sit(surface=True), 10, "system", False, 0]]},
    "not_on_device_no_fall_through": {"avail": ["tasks", "system"], "ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(surface=True, mining=True), 1, "system", False, -1000],
        ["step", _sit(mining=True), 2, "system", False, -1000]]},
    # LANDING PAD (5.4): docking granted -> the pad at once; when the pad state ends, the base after the dwell
    "pad_granted_then_ends": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(pad=True), 1, "system", False, -1000],
        ["step", _sit(pad=True), 5, "pad", False, -1000],
        ["step", _sit(), 6, "pad", False, -1000],
        ["step", _sit(), 9, "pad", False, -1000]]},
    # on approach the gear and lights lamps come on: the pad is what the pilot needs then
    "pad_beats_lamps": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(pad=True, lamps_level=3, surface=True, mining=True), 1, "system", False, -1000],
        ["step", _sit(lamps_level=3), 2, "pad", False, -1000]]},
    # docking granted right after a new jump target: no dwell for the pad (like lamps and surface)
    "pad_beats_dwell": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}), 0, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}, pad=True), 1, "jump", False, -1000]]},
    "pad_never_over_pushed": {"ops": [
        ["step", _sit(), 0, "nn", True, -1000],
        ["step", _sit(pad=True), 1, "nn", True, -1000],
        ["step", _sit(pad=True), 2, "nn", False, -1000]]},
    # APPROACH (18.12.2026): an approach to a known settlement -> at once, over PLANET CLOSE and the dwell;
    # the lamps (gear, lights) and a granted pad rank above it; once it ends PLANET CLOSE comes at once
    "approach_over_surface": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}), 0, "system", False, -1000],
        ["step", _sit(fsd_target={"system": "Z", "ts": "t1"}, surface=True, approach=True), 1, "jump", False, -1000],
        ["step", _sit(surface=True, approach=True, lamps_level=3), 2, "approach", False, -1000],
        ["step", _sit(surface=True, approach=True), 3, "lamps", False, -1000],
        ["step", _sit(surface=True, approach=True, pad=True), 4, "approach", False, -1000],
        ["step", _sit(surface=True), 5, "pad", False, -1000]]},
    "approach_never_over_pushed": {"ops": [
        ["step", _sit(), 0, "nn", True, -1000],
        ["step", _sit(approach=True), 1, "nn", True, -1000],
        ["step", _sit(approach=True), 2, "nn", False, -1000]]},
    # 19.12.2026: in a fight the locked ship comes up at once - no 3 s hold, no dwell; nothing else turns
    # the page then (user: no lamps, no surface, no new jump target - the pilot fights)
    "combat_target_at_once": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(ship_locked="A|python", combat=True), 1, "system", False, -1000],
        ["step", _sit(ship_locked="B|viper", combat=True), 2, "target", False, -1000],
        ["step", _sit(ship_locked="B|viper", combat=True, lamps_level=2), 3, "target", False, -1000],
        ["step", _sit(ship_locked="C|cobra", combat=True), 4, "lamps", False, -1000]]},
    "combat_no_lock_holds_still": {"ops": [
        ["step", _sit(), -1, "system", False, -1000],
        ["step", _sit(combat=True, lamps_level=3), 0, "tasks", False, -1000],
        ["step", _sit(combat=True, surface=True, mining=True, fsd_target={"system": "Z", "ts": "t1"},
                      destination=_dest("A")), 5, "tasks", False, -1000],
        ["step", _sit(combat=True, destination=_dest("A")), 30, "tasks", False, -1000],
        ["step", _sit(lamps_level=3), 31, "tasks", False, -1000]]},
    "target_stays_then_no_repeat": {"ops": [
        ["step", _sit(), 0, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 1, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 4, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 20, "target", False, -1000],
        ["step", _sit(), 21, "target", False, -1000],
        ["step", _sit(), 30, "target", False, -1000],
        ["step", _sit(destination=_dest("A")), 31, "system", False, -1000],
        ["step", _sit(destination=_dest("A")), 40, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 41, "system", False, -1000],
        ["step", _sit(destination=_dest("B")), 45, "system", False, -1000]]},
}


def _sit_layer(flow):
    from fis.model import plugin
    return plugin().systasks.SituationLayer(flow.get("avail", ALL_PAGES), flow.get("lamps", True),
                                            flow.get("tablet3d", True))


def run_sit_py(flow):
    layer = _sit_layer(flow)
    return [layer.step(op[1], op[2], op[3], op[4], op[5]) for op in flow["ops"]]


SIT_JS_RUN = """
import { readFileSync } from "node:fs";
const a = readFileSync(%s, "utf8");
const b = readFileSync(%s, "utf8").replace(/^import .*$/gm, "");   // one module: the two files side by side
const { SituationLayer } = await import("data:text/javascript;base64," + Buffer.from(a + "\\n" + b).toString("base64"));
let raw = "";
process.stdin.on("data", (c) => { raw += c; });
process.stdin.on("end", () => {
  const res = [];
  for (const f of JSON.parse(raw)) {
    const l = new SituationLayer(f.avail, f.lamps !== false, f.tablet3d !== false);
    res.push(f.ops.map((o) => l.step(o[1], o[2], o[3], o[4], o[5])));
  }
  process.stdout.write(JSON.stringify(res));
});
"""


class TestSituationLayer(unittest.TestCase):
    """5.4.0: SituationLayer picks the page below the Displayer; flapping is the failure to avoid."""

    def out(self, name):
        return run_sit_py(dict({"avail": ALL_PAGES}, **SIT_FLOWS[name]))

    def test_target_needs_stable_selection(self):
        self.assertEqual(self.out("target_needs_stable_selection"), [None, None, None, None, "target"])

    def test_no_target_in_fss(self):
        self.assertEqual(self.out("no_target_in_fss"), [None, None, None, None, "target"],
                         "held 10 s in FSS or DSS: nothing; out of it the selection counts as stable")

    def test_layer_never_over_pushed(self):
        self.assertEqual(self.out("never_over_pushed"), [None, None, "surface"])

    def test_dwell(self):
        self.assertEqual(self.out("dwell"), [None, "jump", None, None, "target"])

    def test_dwell_blocks_target(self):
        self.assertEqual(self.out("dwell_blocks_target"), [None, "mining", None, None, "target"],
                         "stable from 4 s, but the dwell holds it back until 8 s")

    def test_surface_beats_dwell(self):
        self.assertEqual(self.out("surface_beats_dwell"), [None, "mining", "surface"])

    def test_lamps_switchable(self):
        flow = dict({"avail": ALL_PAGES}, **SIT_FLOWS["lamps_switchable"])
        self.assertEqual(run_sit_py(flow), [None, "system"], "lamps off: the base page")
        self.assertEqual(_sit_layer(flow).base(), "system")
        self.assertEqual(self.out("lamps_on_beats_surface"), [None, "lamps", "surface"])

    def test_back_to_base(self):
        self.assertEqual(self.out("back_to_base"), [None, "surface", None, "system"])

    def test_base_without_3d(self):
        flow = SIT_FLOWS["base_tasks_without_3d"]
        self.assertEqual(_sit_layer(flow).base(), "tasks")
        self.assertEqual(run_sit_py(flow), [None, "surface", "tasks", None])

    def test_first_call_only_records(self):
        self.assertEqual(self.out("first_call_only_records"), [None, None, "jump"])

    def test_idle_gate(self):
        self.assertEqual(self.out("idle_gate"), [None, None, "surface"])

    def test_route_flight(self):
        self.assertEqual(self.out("route_flight"), [None, "jump", "system", "jump", "system"],
                         "each hop: NEXT JUMP, then SYSTEM - never TARGET for the next system")

    def test_no_fall_through(self):
        self.assertEqual(self.out("not_on_device_no_fall_through"), [None, None, None],
                         "a wanted page not on the device gives None, never a lower rule")

    def test_combat_target_at_once(self):
        self.assertEqual(self.out("combat_target_at_once"), [None, "target", None, None, "target"],
                         "a lock in a fight: TARGET at once; a lamp warning does not take it over")

    def test_combat_no_lock_holds_still(self):
        self.assertEqual(self.out("combat_no_lock_holds_still"), [None, None, None, None, "lamps"],
                         "a fight without a lock: the page shown stays - no lamps, surface, jump or target; "
                         "after the fight the lamps come")

    def test_target_stays_no_repeat(self):
        self.assertEqual(self.out("target_stays_then_no_repeat"),
                         [None, None, "target", None, "system", "system", None, None, None, "target"],
                         "stays while selected; re-selecting the same key does not switch again; a new key does")

    def test_pad_granted_then_ends(self):
        self.assertEqual(self.out("pad_granted_then_ends"), [None, "pad", None, None, "system"],
                         "the pad at once; its end gives the base page after the dwell, no lock-in beyond it")

    def test_pad_beats_lamps(self):
        self.assertEqual(self.out("pad_beats_lamps"), [None, "pad", "lamps"],
                         "the pad over lamps, surface and mining; once it ends the lamps come at once")

    def test_pad_beats_dwell(self):
        self.assertEqual(self.out("pad_beats_dwell"), [None, "jump", "pad"])

    def test_pad_never_over_pushed(self):
        self.assertEqual(self.out("pad_never_over_pushed"), [None, None, "pad"])

    def test_approach_over_surface(self):
        self.assertEqual(self.out("approach_over_surface"), [None, "jump", "approach", "lamps", "approach", "pad",
                                                             "surface"],
                         "APPROACH at once over the dwell and PLANET CLOSE; lamps and the pad rank above it")

    def test_approach_never_over_pushed(self):
        self.assertEqual(self.out("approach_never_over_pushed"), [None, None, "approach"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_same_flows_js(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
        names = sorted(SIT_FLOWS)
        flows = [dict({"avail": ALL_PAGES}, **SIT_FLOWS[n]) for n in names]
        r = subprocess.run(["node", "--input-type=module", "-e",
                            SIT_JS_RUN % (json.dumps(str(js / "displayer.js")), json.dumps(str(js / "situation.js")))],
                           input=json.dumps(flows), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        for n, f, got in zip(names, flows, json.loads(r.stdout)):
            self.assertEqual(run_sit_py(f), got, n)


# Spec 5: one display tick as display.js runs it - systasks.tick_display / situation.js tickDisplay:
# the Displayer and the situation layer in their order. A flow is a list of ops, or
# {"ops", "prof" (sit/role/cycle/auto), "ring", "overview" (the view starts with it)}. An op:
# ["poll", causes, sit, t] (a fetch) | ["clock", causes, sit, t] (the 1 s clock: the page turning too) |
# ["touch", t] | ["clr", t] | ["panel", open?]; out per tick: [cur, pushed (sorted) or None, acked keys, overview]
MFD_FLOWS = {
    "surface_beats_advisory": [["touch", 0], ["poll", {"debrief": [["s:1", 1]]}, {}, 1],
                               ["poll", {"debrief": [["s:1", 1]]}, {"surface": True}, 5],
                               ["poll", {"debrief": [["s:1", 1]]}, {"surface": True}, 11]],
    "lamps_beat_advisory": [["touch", 0], ["poll", {"debrief": [["s:1", 1]]}, {}, 1],
                            ["poll", {"debrief": [["s:1", 1]]}, {"lamps_level": 3}, 5],
                            ["poll", {"debrief": [["s:1", 1]]}, {"lamps_level": 3}, 11]],
    "advisory_push_released": [["touch", 0], ["poll", {"debrief": [["s:1", 1]]}, {}, 1],
                               ["poll", {"debrief": [["s:1", 1]]}, {}, 11],
                               ["poll", {"debrief": [["s:1", 1]]}, {"lamps_level": 3}, 12],
                               ["poll", {"debrief": [["s:1", 1]]}, {"lamps_level": 3}, 13]],
    "base_advisory_still_comes": [["touch", 0], ["poll", {"debrief": [["s:1", 1]]}, {}, 1],
                                  ["poll", {"debrief": [["s:1", 1]]}, {}, 11]],
    # the same data again (the 1 s clock, no fetch) - a touch, then 10 s later the layer turns
    "clock_after_touch": [["poll", {}, {"surface": True, "lamps_level": 3}, 1], ["touch", 2],
                          ["poll", {}, {"surface": True, "lamps_level": 3}, 3],
                          ["poll", {}, {"surface": True, "lamps_level": 3}, 11],
                          ["poll", {}, {"surface": True, "lamps_level": 3}, 12]],
    "caution_blocks_until_clr": [["touch", 0], ["poll", {}, {}, 1], ["poll", {}, {"surface": True}, 5],
                                 ["poll", {"fuel": [["fuel", 2]]}, {"surface": True}, 11],
                                 ["poll", {"fuel": [["fuel", 2]]}, {"surface": True}, 12], ["clr", 13],
                                 ["poll", {"fuel": [["fuel", 2]]}, {"surface": True}, 24]],
    # the overview: the base page alone leaves it alone; a page that calls itself up closes it
    "overview_stays_then_pushed": {"overview": True, "ops": [
        ["poll", {}, {}, 1], ["poll", {}, {}, 2], ["poll", {}, {}, 30], ["poll", {"fuel": [["fuel", 3]]}, {}, 31]]},
    # spec 5: a touch pauses the layer IDLE_S - then a situation page closes the overview and shows
    "overview_closes_after_idle": {"overview": True, "ops": [
        ["touch", 0], ["poll", {}, {"surface": True}, 1], ["poll", {}, {"surface": True}, 5],
        ["clock", {}, {"surface": True}, 9], ["clock", {}, {"surface": True}, 10]]},
    # the gear panel open: nothing ticks, nothing turns; closed: the layer turns
    "panel_holds_everything": [["poll", {}, {}, 1], ["panel", True], ["poll", {"fuel": [["fuel", 3]]}, {"surface": True}, 2],
                               ["panel", False], ["poll", {}, {"surface": True}, 3]],
    # an arrival (advisory) and a new FSD target in the same poll: NEXT JUMP at once, the advisory waits
    # (not seen) and comes up once the layer is back at its base page
    "arrival_with_new_target": [["poll", {}, {}, 1], ["poll", {}, {}, 11],
                                ["poll", {"tasks": [["arrive:X", 1]]}, {"fsd_target": {"system": "Y", "ts": 2}}, 40],
                                ["poll", {"tasks": [["arrive:X", 1]]}, {"fsd_target": {"system": "Y", "ts": 2}}, 41],
                                ["poll", {"tasks": [["arrive:X", 1]]}, {"fsd_target": {"system": "Y", "ts": 2}}, 49]],
    # the overview open: the layer still observes, so an advisory is held while a situation page is due
    "overview_holds_advisory": {"overview": True, "ops": [["touch", 0],
                                                          ["poll", {"debrief": [["s:1", 1]]}, {"surface": True}, 11]]},
    # a fixed display (COCKPIT "lamps only", "target · lamps · planet close"): the layer never turns it
    "fixed_never_taken_over": {"prof": {"role": "fixed"}, "ring": ["lamps"], "ops": [
        ["poll", {}, {}, 1], ["poll", {}, {"surface": True}, 2], ["clock", {}, {"surface": True}, 20],
        ["clock", {}, {"mining": True}, 40], ["clock", {}, {}, 60]]},
    "fixed_three_by_hand": {"prof": {"role": "fixed"}, "ring": ["target", "lamps", "surface"], "ops": [
        ["poll", {}, {}, 1], ["clock", {}, {}, 20], ["clock", {}, {"lamps_level": 3}, 40]]},
    # the page turning and the situation layer: the turning wins, the layer pauses
    "cycle_wins": {"prof": {"cycle": 10}, "ops": [
        ["poll", {}, {}, 1], ["clock", {}, {}, 10], ["clock", {}, {"surface": True}, 11], ["clock", {}, {}, 20]]},
    # LANDING PAD (5.4): a warning that calls its page up beats the pad; after CLR (and IDLE_S) the pad comes
    "warning_beats_pad": [["poll", {}, {}, 1], ["poll", {"nn": [["hull", 3]]}, {"pad": True}, 2],
                          ["poll", {"nn": [["hull", 3]]}, {"pad": True}, 20], ["clr", 21],
                          ["poll", {"nn": [["hull", 3]]}, {"pad": True}, 25],
                          ["poll", {"nn": [["hull", 3]]}, {"pad": True}, 32]],
    "pad_waits_for_touch": [["touch", 0], ["poll", {}, {"pad": True}, 1], ["poll", {}, {"pad": True}, 10],
                            ["poll", {}, {}, 15], ["poll", {}, {}, 18]],
    "fixed_never_pad": {"prof": {"role": "fixed"}, "ring": ["lamps"], "ops": [
        ["poll", {}, {}, 1], ["poll", {}, {"pad": True}, 2], ["clock", {}, {"pad": True}, 20]]},
    "cycle_no_pad": {"prof": {"cycle": 10}, "ops": [["poll", {}, {}, 1], ["clock", {}, {"pad": True}, 5]]},
    "overview_closes_for_pad": {"overview": True, "ops": [
        ["touch", 0], ["poll", {}, {"pad": True}, 1], ["clock", {}, {"pad": True}, 10]]},
    # 19.12.2026 (user: in a fight the display changes nothing by itself): a warning does not call its page
    # up in a fight, a lock shows TARGET, after the fight the warning comes up
    "combat_holds_warning": [["poll", {}, {}, 1], ["poll", {"nn": [["hull", 3]]}, {"combat": True}, 2],
                             ["poll", {"nn": [["hull", 3]]}, {"combat": True, "ship_locked": "A|x"}, 3],
                             ["poll", {"nn": [["hull", 3]]}, {}, 20]],
    # a page called up before the fight is released (not acknowledged) when a lock comes
    "combat_releases_pushed": [["poll", {"nn": [["hull", 3]]}, {}, 1],
                               ["poll", {"nn": [["hull", 3]]}, {"combat": True, "ship_locked": "A|x"}, 20]],
    "combat_no_cycle": {"prof": {"sit": False, "cycle": 10}, "ops": [
        ["poll", {}, {}, 1], ["clock", {}, {"combat": True}, 15], ["clock", {}, {}, 30]]},
    # the page turning (cycle 10 s) on the clock only, not on a fetch
    "cycle_on_the_clock": {"prof": {"sit": False, "cycle": 10}, "ops": [
        ["poll", {}, {}, 1], ["clock", {}, {}, 10], ["poll", {}, {}, 15], ["clock", {}, {}, 15], ["clock", {}, {}, 20]]},
}


def _mfd_setup(flow):
    """A flow as a dict: its ops, the profile, the ring, the view's overview."""
    flow = flow if isinstance(flow, dict) else {"ops": flow}
    prof = dict({"sit": True, "role": "main", "cycle": 0, "auto": True}, **flow.get("prof", {}))
    return flow, prof, flow.get("ring") or ["tasks", "jump", "fuel"]


def run_mfd_py(flow):
    from fis.model import plugin
    st = plugin().systasks
    flow, prof, ring = _mfd_setup(flow)
    d = st.Displayer(ring, prof["role"], prof["auto"], False)
    layer, view, out = st.SituationLayer(ALL_PAGES, True, True), st.new_view(flow.get("overview", False)), []
    for op in flow["ops"]:
        if op[0] == "touch":
            d.touch(op[1])
        elif op[0] == "clr":
            d.go(d.back or d.ring[0], op[1])
        elif op[0] == "panel":
            view["panel"] = op[1]
        else:
            st.tick_display(d, layer, prof, view, op[2], _causes(op[1]), op[3], op[0] == "clock")
            out.append([d.cur, sorted(d.pushed) if d.pushed is not None else None, sorted(d.acked), view["overview"]])
    return out


MFD_JS_RUN = """
import { readFileSync } from "node:fs";
const a = readFileSync(%s, "utf8");
const b = readFileSync(%s, "utf8").replace(/^import .*$/gm, "");
const { Displayer, SituationLayer, tickDisplay, newView } = await import("data:text/javascript;base64,"
  + Buffer.from(a + "\\n" + b).toString("base64"));
const all = %s;
const causes = (c) => Object.fromEntries(Object.entries(c).map(([p, v]) => [p, v.map(([key, level]) => ({ key, level }))]));
let raw = "";
process.stdin.on("data", (c) => { raw += c; });
process.stdin.on("end", () => {
  const res = [];
  for (let flow of JSON.parse(raw)) {
    if (Array.isArray(flow)) flow = { ops: flow };
    const prof = Object.assign({ sit: true, role: "main", cycle: 0, auto: true }, flow.prof || {});
    const d = new Displayer(flow.ring || ["tasks", "jump", "fuel"], prof.role, prof.auto, false);
    const layer = new SituationLayer(all, true, true), view = newView(flow.overview), out = [];
    for (const op of flow.ops) {
      if (op[0] === "touch") d.touch(op[1]);
      else if (op[0] === "clr") d.go(d.back || d.ring[0], op[1]);
      else if (op[0] === "panel") view.panel = op[1];
      else {
        tickDisplay(d, layer, prof, view, op[2], causes(op[1]), op[3], op[0] === "clock");
        out.push([d.cur, d.pushed !== null ? [...d.pushed].sort() : null, [...d.acked.keys()].sort(), view.overview]);
      }
    }
    res.push(out);
  }
  process.stdout.write(JSON.stringify(res));
});
"""


class TestAdvisoriesYield(unittest.TestCase):
    """Spec 5: only warnings and cautions outrank the situation layer; an advisory comes up by itself
    only while the layer has nothing situational to show. The display's tick runs as tick_display."""

    def out(self, name):
        return run_mfd_py(MFD_FLOWS[name])

    def test_surface_beats_advisory(self):
        self.assertEqual(self.out("surface_beats_advisory")[-1], ["surface", None, [], False])

    def test_lamps_beat_advisory(self):
        self.assertEqual(self.out("lamps_beat_advisory")[-1], ["lamps", None, [], False])

    def test_advisory_push_released_without_ack(self):
        got = self.out("advisory_push_released")
        self.assertEqual(got[1], ["debrief", ["s:1"], [], False], "nothing situational: the advisory came up")
        self.assertEqual(got[-1], ["lamps", None, [], False], "released, not acknowledged, and the layer turned")

    def test_base_advisory_still_comes(self):
        self.assertEqual(self.out("base_advisory_still_comes")[-1], ["debrief", ["s:1"], [], False])

    def test_caution_blocks_until_clr(self):
        got = self.out("caution_blocks_until_clr")
        self.assertEqual(got[2], ["fuel", ["fuel"], [], False], "a caution still calls up its page")
        self.assertEqual(got[3], ["fuel", ["fuel"], [], False], "and the layer waits")
        self.assertEqual(got[4], ["surface", None, ["fuel"], False], "after CLR (and IDLE_S) the layer turns")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_same_flows_js(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
        names = sorted(MFD_FLOWS)
        r = subprocess.run(["node", "--input-type=module", "-e",
                            MFD_JS_RUN % (json.dumps(str(js / "displayer.js")), json.dumps(str(js / "situation.js")),
                                          json.dumps(ALL_PAGES))],
                           input=json.dumps([MFD_FLOWS[n] for n in names]), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        for n, got in zip(names, json.loads(r.stdout)):
            self.assertEqual(run_mfd_py(MFD_FLOWS[n]), got, n)

    def test_combat_holds_warning(self):
        self.assertEqual(self.out("combat_holds_warning"), [
            ["tasks", None, [], False], ["tasks", None, [], False], ["target", None, [], False],
            ["nn", ["hull"], [], False]], "in a fight no EMERGENCY - TARGET for the lock; after it the warning")

    def test_combat_releases_pushed(self):
        self.assertEqual(self.out("combat_releases_pushed"), [["nn", ["hull"], [], False], ["target", None, [], False]],
                         "EMERGENCY from before the fight gives way to TARGET, nothing acknowledged")

    def test_combat_no_cycle(self):
        self.assertEqual([g[0] for g in self.out("combat_no_cycle")], ["tasks", "tasks", "jump"],
                         "no page turning in a fight")

    def test_combat_warning_as_chip(self):
        from fis.model import plugin
        st = plugin().systasks
        d = st.Displayer(["tasks"], "main", True, False)
        st.tick_display(d, st.SituationLayer(ALL_PAGES, True, True), {"sit": True, "role": "main", "cycle": 0},
                        st.new_view(), {"combat": True}, _causes({"nn": [["hull", 3]]}), 1)
        self.assertEqual(d.cur, "tasks")
        self.assertEqual(d.chips(d._causes), [{"key": "hull", "page": "nn", "level": 3}],
                         "the warning stays visible at the edge")

    def test_clock_after_touch(self):
        got = self.out("clock_after_touch")
        self.assertEqual([g[0] for g in got], ["tasks", "tasks", "tasks", "lamps"],
                         "touched at 2: nothing before 12, then LAMPS with unchanged data")

    def test_overview_stays_then_pushed(self):
        got = self.out("overview_stays_then_pushed")
        self.assertEqual([g[3] for g in got], [True, True, True, False], "a page that calls itself up leaves the overview")
        self.assertEqual(got[2][0], "tasks", "the base page alone does not close the overview")
        self.assertEqual(got[3][:2], ["fuel", ["fuel"]])

    def test_overview_closes_after_idle(self):
        got = self.out("overview_closes_after_idle")
        self.assertEqual([g[3] for g in got], [True, True, True, False], "open while touched, closed after IDLE_S")
        self.assertEqual(got[-1][0], "surface")

    def test_panel_holds_everything(self):
        got = self.out("panel_holds_everything")
        self.assertEqual(len(got), 3, "no tick while the gear panel is open")
        self.assertEqual(got[-1][:2], ["surface", None], "closed: the layer turns")

    def test_cycle_on_the_clock(self):
        self.assertEqual([g[0] for g in self.out("cycle_on_the_clock")], ["tasks", "jump", "jump", "jump", "fuel"],
                         "the page turning on the clock only, every 10 s")

    def test_arrival_with_new_target(self):
        got = self.out("arrival_with_new_target")
        self.assertEqual([g[:2] for g in got[2:]], [["jump", None], ["jump", None], ["tasks", ["arrive:X"]]],
                         "NEXT JUMP in the same poll; the arrival comes up after the dwell, not lost")

    def test_overview_holds_advisory(self):
        self.assertIsNone(self.out("overview_holds_advisory")[-1][1], "busy is fresh while the overview is open")

    def test_fixed_never_taken_over(self):
        """User 11.12. / COCKPIT: a fixed display is never taken over - not by the situation layer either."""
        self.assertEqual({g[0] for g in self.out("fixed_never_taken_over")}, {"lamps"})
        self.assertEqual({g[0] for g in self.out("fixed_three_by_hand")}, {"target"})
        from fis.model import plugin
        st = plugin().systasks
        d, layer = st.Displayer(["lamps"], "fixed"), st.SituationLayer(ALL_PAGES, True, True)
        layer.busy = True
        st.tick_display(d, layer, {"sit": True, "role": "fixed", "cycle": 0}, st.new_view(), {"surface": True}, {}, 1)
        self.assertIs(d.hold_advisories, False, "nothing held on a fixed display")
        profs = ({"sit": True, "role": "fixed"}, {"sit": True, "role": "main"}, {"sit": False, "role": "side"})
        self.assertEqual([st.layer_on(p) for p in profs], [False, True, False])

    def test_warning_beats_pad(self):
        got = self.out("warning_beats_pad")
        self.assertEqual([g[:2] for g in got], [["tasks", None], ["nn", ["hull"]], ["nn", ["hull"]], ["tasks", None],
                                                ["pad", None]],
                         "the warning wins; CLR pauses the layer IDLE_S, then the pad")

    def test_pad_waits_for_touch(self):
        self.assertEqual([g[0] for g in self.out("pad_waits_for_touch")], ["tasks", "pad", "pad", "system"],
                         "touched at 0: the pad at 10; its end gives the base page after the dwell")

    def test_pad_never_on_fixed_or_cycling(self):
        self.assertEqual({g[0] for g in self.out("fixed_never_pad")}, {"lamps"}, "a fixed display is untouched")
        self.assertEqual([g[0] for g in self.out("cycle_no_pad")], ["tasks", "tasks"], "no layer while cycle > 0")

    def test_overview_closes_for_pad(self):
        got = self.out("overview_closes_for_pad")
        self.assertEqual([g[3] for g in got], [True, False], "a busy layer closes the overview after IDLE_S")
        self.assertEqual(got[-1][0], "pad")

    def test_cycle_wins(self):
        self.assertEqual([g[0] for g in self.out("cycle_wins")], ["tasks", "jump", "jump", "fuel"],
                         "the page turning pauses the situation layer - each turned page stays its 10 s")
        from fis.model import plugin
        self.assertIs(plugin().systasks.layer_on({"sit": True, "role": "main", "cycle": 10}), False)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "i18n.js"),
                  encoding="utf-8") as fh:
            self.assertIn('"(the situation pages pause meanwhile)": "', fh.read(), "the gear says so, EN + DE")

    def test_display_ticks_through_tick_display(self):
        """display.js runs each tick - a fetch and the 1 s clock - through tickDisplay (the flows above)."""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "views",
                               "display.js"), encoding="utf-8") as fh:
            js = fh.read()
        body = js[js.index("function render(fresh, clock = false)"):]
        self.assertIn("tickDisplay(disp, layer, prof, view, data.situation,", body[:body.index("\n}\n")])
        sec = js[js.index("function second()"):]
        sec = sec[:sec.index("\n}\n")]
        self.assertIn("render(false, true);", sec)
        self.assertNotIn("getJSON", sec, "no fetch on the clock")
        for gone in ("situationStep", "disp.holdAdvisories", "layer.step("):
            self.assertNotIn(gone, js, "the tick lives in situation.js")


COCKPIT_RUN = r"""
import fs from "node:fs";
let src = fs.readFileSync(%s, "utf8").replace(/^import .*$/gm, "");
src = "const el = () => null; const t = (s) => s; const N_ = (s) => s;" + String.fromCharCode(10) + src;
const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const out = {
  keep: m.clampWin({ view: "display", preset: 1 }),
  bad: m.clampWin({ view: "display", preset: 99 }),
  old: m.clampWin({ view: "galaxy" }),
  q0: m.presetQuery(0), q1: m.presetQuery(1), qx: m.presetQuery(-3),
  n: m.DISPLAY_PRESETS.length, presets: m.DISPLAY_PRESETS,
};
process.stdout.write(JSON.stringify(out));
"""


OLD_PRESETS = [
    ["tasks,jump,fuel,flightplan,debrief", "M", "main display: tasks · next jump · fuel · plan · debrief (tablet)", "main"],
    ["jump,fuel,nn", "M", "side display: next jump · fuel · emergency", "side"],
    ["tasks", "S", "tasks only (small screen)", "fixed"], ["jump", "S", "next jump only", "fixed"],
    ["fuel", "S", "fuel only", "fixed"], ["flightplan", "S", "flight plan of the sphere only", "fixed"],
    ["debrief", "M", "debrief: the last systems and the session", "fixed"]]


class TestCockpitDisplay(unittest.TestCase):
    """5.3.0: the COCKPIT window list offers the cockpit display with its pages."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_display_window(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "cockpit.js"
        r = subprocess.run(["node", "--input-type=module", "-e", COCKPIT_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual((got["keep"]["view"], got["keep"]["preset"]), ("display", 1))
        self.assertEqual(got["bad"]["preset"], 0, "an unknown preset falls back to the main display")
        self.assertEqual(got["old"]["preset"], 0, "windows stored before 5.3 still load")
        self.assertEqual(got["q0"], "pages=tasks,jump,fuel,flightplan,debrief&role=main&size=M")
        self.assertEqual(got["q1"], "pages=jump,fuel,nn&role=side&size=M")
        self.assertEqual(got["qx"], got["q0"])
        self.assertEqual(got["presets"][:7], OLD_PRESETS, "the presets of 5.3 stay as they were")
        self.assertIn(["lamps", "S", "lamps only (small screen)", "fixed"], got["presets"], "5.4.0: LAMPS, own link")
        self.assertIn(["target", "M", "target only (tablet)", "fixed"], got["presets"], "5.4.0: TARGET, own link")
        self.assertIn(["surface", "S", "planet close only (small screen)", "fixed"], got["presets"],
                      "5.4.0: PLANET CLOSE, own link")
        self.assertEqual(got["presets"][-1], ["target,lamps,surface", "M",
                                              "target · lamps · planet close (switch by hand)", "fixed"],
                         "5.4.0: the three, switched by hand - nothing takes them over")
        self.assertEqual(got["n"], 11)


# the cockpit display's own logic (display.js), without the page around it
DISPLAY_RUN = r"""
import fs from "node:fs";
let src = fs.readFileSync(%s, "utf8").replace(/^import .*$/gm, "");
src = "const el = () => null; const t = (s, a) => (a && 'x' in a ? s.replace('{x}', a.x) : s); const N_ = (s) => s; const LAMP = {}; const LEGAL_BAD = new Set();"
  + " const PAD_DEPTH = {}; const PAD_DECK = {}; const locale = () => 'en-GB'; const drawMap = () => null;"
  + " const fmt = (v, d) => Number(v).toFixed(d);" + String.fromCharCode(10) + src;
const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const lamps = [{ key: "overheat", level: "warning", on: true }, { key: "heat", level: "caution", on: false },
  { key: "gear", level: "advisory", on: true }, { key: "hull", level: "caution", on: false }];
const out = {
  money: ["~6.8M", "~650k", "1,204", "2,345,678", "M8"].map((x) => m.tm({ t: "{x}", a: { x } })),
  ids: m.PAGE_IDS, url: m.pagesFromUrl("?pages=lamps&role=fixed&size=S"), turl: m.pagesFromUrl("?pages=target"),
  torder: m.targetOrder({ order: ["ship", "station", "jump", "junk"], ship: {}, station: null, jump: {} }),
  tnone: m.targetOrder({}),
  prof: m.profileFrom("?pages=lamps&role=fixed&size=S", null),
  rows: m.lampRows(lamps).map(([lv, label, ps]) => [lv, label, ps.map((p) => p.key)]),
  empty: m.lampRows(null).map(([lv, label, ps]) => [lv, label, ps.length]),
  one: m.osbPages(["lamps"]), two: m.osbPages(["tasks", "jump"]),
  span: ["S", "M", "L", "XL", "?"].map(m.surfaceSpan),
  near: m.nearText({ species: "Bacterium Cerbrus", samples: 1, dist_m: 588, bearing: 270, range_m: 500, ok: true }),
  close: m.nearText({ species: "Stratum", samples: 2, dist_m: 40.4, bearing: 5, range_m: 500, ok: false }),
  nonear: m.nearText(null),
  rel: [[270, 90], [90, 90], [10, 350], [180, 0], [0, null]].map(([b, h]) => m.relBearing(b, h)),
  relnear: m.nearText({ species: "Bacterium Cerbrus", samples: 1, dist_m: 588, bearing: 270, range_m: 500, ok: true }, 0),
  due: [m.surfaceDue({ sig: null, at: 0 }, [1, "a"], 10000), m.surfaceDue({ sig: [1, "a"], at: 9000 }, [1, "a"], 10000),
    m.surfaceDue({ sig: [1, "a"], at: 9000 }, [1, "b"], 10000), m.surfaceDue({ sig: [1, "a"], at: 8000 }, [1, "b"], 10000),
    m.surfaceDue({ sig: [1, "a"], at: 0 }, [1, "a"], 10000), m.surfaceDue({ sig: [1, "a"], at: 0 }, null, 10000)],
  steps: [["surface", 1], ["surface", -1], ["jump", -1], ["tasks", -1], ["fuel", 1]].map(([c, d]) =>
    typeof m.ringStep === "function" ? m.ringStep(["tasks", "jump", "fuel"], c, d) : null),
  ov: [[{ role: "main" }, ["tasks"]], [{ role: "fixed" }, ["target", "lamps", "surface"]], [{ role: "main" }, ["tasks", "jump"]],
    [{ role: "side" }, ["jump", "fuel"]]].map(([p, r]) => (typeof m.hasOverview === "function" ? m.hasOverview(p, r) : null)),
};
process.stdout.write(JSON.stringify(out));
"""


class TestDisplayView(unittest.TestCase):
    """display.js: the LAMPS page in its rows; a one-page link has no page buttons."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_lamps(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "display.js"
        r = subprocess.run(["node", "--input-type=module", "-e", DISPLAY_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got["money"], ["~{v} Mcr", "~650k", "1204", "2345678", "M8"],
                         "the plugin's English numbers become the display's own")
        self.assertIn("lamps", got["ids"])
        self.assertIn("target", got["ids"])
        self.assertEqual(got["turl"], ["target"])
        self.assertEqual(got["torder"], ["ship", "jump"], "the server's order, only the blocks present")
        self.assertEqual(got["tnone"], [])
        self.assertEqual(got["url"], ["lamps"])
        self.assertEqual((got["prof"]["pages"], got["prof"]["role"]), (["lamps"], "fixed"))
        self.assertEqual(got["rows"], [["warning", "ALARM", ["overheat"]], ["caution", "WARNING", ["heat", "hull"]],
                                       ["advisory", "INFORMATION", ["gear"]]], "three rows, the server's order kept")
        self.assertEqual(got["empty"], [["warning", "ALARM", 0], ["caution", "WARNING", 0],
                                        ["advisory", "INFORMATION", 0]])
        self.assertEqual(got["one"], [], "a one-page link: no buttons to switch pages")
        self.assertEqual(got["two"], ["tasks", "jump"])
        self.assertEqual(got["span"], [1000, 3000, 10000, 10000, 3000], "PLANET CLOSE: S 1 km, M 3 km, L 10 km")
        self.assertEqual(got["near"], "BIO · Bacterium Cerbrus 1/3 · 588 m · 270° · far enough")
        self.assertEqual(got["close"], "BIO · Stratum 2/3 · 40 m · 5° · too close ({m} m)")
        self.assertEqual(got["nonear"], "no open bio mark")
        self.assertEqual([[r["arrow"], r["side"], r["rel"]] for r in got["rel"][:4]],
                         [["↓", "behind", 180], ["↑", "ahead", 0], ["↑", "ahead", 20], ["↓", "behind", 180]])
        self.assertIsNone(got["rel"][4], "no heading: no side")
        self.assertEqual(got["relnear"], "BIO · Bacterium Cerbrus 1/3 · 588 m · ← left (270°) · far enough",
                         "heading up: the side and the bearing")
        self.assertEqual(got["due"], [True, False, False, True, False, False],
                         "the map again only when the place moved, at most every 2 s")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_step_from_a_page_outside_the_ring(self):
        """A situation page (PLANET CLOSE) is not in the ring: forward goes to the ring's first, back to its last."""
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "display.js"
        r = subprocess.run(["node", "--input-type=module", "-e", DISPLAY_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["steps"], ["tasks", "fuel", "tasks", "fuel", "tasks"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_no_overview_on_one_page_or_fixed(self):
        """FIS/README: a one-page display has no page buttons - nor the overview key; a fixed display neither."""
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "display.js"
        r = subprocess.run(["node", "--input-type=module", "-e", DISPLAY_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["ov"], [False, False, True, True])
        src = js.read_text(encoding="utf-8")
        self.assertIn("const keys = hasOverview(prof, ring()) ? [overviewKey()] : [];", src)
        self.assertIn('view.overview = prof.start === "overview" && hasOverview(prof, ring());', src)


class TestDisplayFullscreen(unittest.TestCase):
    """FS1 (5.3.0, user 11.12.): display links run with kiosk=1, which hides
    the window control with its full-screen button - the page's soft keys
    carry their own, made once, next to the gear."""

    def _read(self, *parts):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", *parts),
                  encoding="utf-8") as fh:
            return fh.read()

    def test_key_next_to_gear(self):
        js = self._read("js", "views", "display.js")
        self.assertIn('import * as fullscreen from "../fullscreen.js";', js)
        body = js[js.index("function osb(id)"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('if (!fsKey) fsKey = fullscreen.button("disp-osb disp-fs");', body, "made once, reused")
        self.assertLess(body.index("keys.push(fsKey)"), body.index("disp-gear"), "the key sits before the gear")
        self.assertIn("let fsKey = null;", js)

    def test_overview_key_first(self):
        """5.4.0 (Task 5): the overview key is the first key of osb(), before the page keys."""
        js = self._read("js", "views", "display.js")
        body = js[js.index("function osb(id)"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("const keys = hasOverview(prof, ring()) ? [overviewKey()] : [];", body)
        self.assertLess(body.index("overviewKey()"), body.index("pages.map"))
        key = js[js.index("function overviewKey()"):]
        self.assertIn('t("◂ OVERVIEW")', key[:key.index("\n}\n")])
        self.assertIn("const view = { overview: false,", js)
        self.assertNotIn("overview", js[js.index("const PAGE_TITLE"):js.index("export const PAGE_IDS")])
        self.assertNotIn("(takes effect with the overview)", js)

    def test_overview_start(self):
        """The profile's start page; a page that calls itself up leaving the overview is a flow (TestAdvisoriesYield)."""
        js = self._read("js", "views", "display.js")
        self.assertIn('prof.start === "overview"', js)

    def test_overview_texts_i18n(self):
        i18n = self._read("js", "i18n.js")
        for key, de in (("◂ OVERVIEW", "◂ ÜBERSICHT"), ("ALL PAGES", "ALLE SEITEN"),
                        ("Start with the overview", "Mit der Übersicht starten")):
            self.assertIn('"%s": "%s' % (key, de), i18n)

    def test_tile_lines_translated(self):
        """Tile lines show the line's message (msg) in the display language - through tileLine(l), never tm(l.text)."""
        js = self._read("js", "views", "display.js")
        body = js[js.index("function tile(id, page)"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("tileLine(l)", body)
        self.assertNotIn("tm(l.text", body)

    def test_tile_text_not_smaller_than_pages(self):
        """Spec 10: tile text is at least as large as the cockpit pages' (title like .disp-title, lines >= 1em)."""
        import re
        css = self._read("css", "fis.css")
        sizes = {}
        for sel, decl in re.findall(r"^(\.disp-tile[\w.-]*)\s*\{([^}]*)\}", css, re.M):
            m = re.search(r"font-size:\s*([\d.]+)(\w+)", decl)
            if m:
                sizes[sel] = (float(m.group(1)), m.group(2))
        for sel, (v, unit) in sizes.items():
            self.assertEqual(unit, "em", sel)
            self.assertGreaterEqual(v, 1.0, sel + " is smaller than the cockpit body size")
        self.assertGreaterEqual(sizes[".disp-tile-title"][0], 1.25, "title like .disp-title")
        # the global `button { font: 600 12px ... }` would pin a tile (a <button>) to 12px: it must say so itself
        rule = re.search(r"^\.disp-tile\s*\{([^}]*)\}", css, re.M).group(1)
        self.assertRegex(rule, r"font-size:\s*(inherit|1(\.\d+)?em)\b", ".disp-tile keeps the button's 12px")

    def test_auto_external_before_save(self):
        """5.4.0: one Save covers both boxes - the checkbox sits above the frame's Save button."""
        js = self._read("js", "views", "settings.js")
        body = js[js.index("function flowRows()"):]
        body = body[:body.index("\n}\n")]
        i_ext = body.index('t("Situation pages on devices over the home network")')
        self.assertLess(body.index('t("Cockpit displays (tablet, own screen)")'), i_ext)
        self.assertLess(body.index('t("Warnings always come up")'), body.index("onclick: save"))
        self.assertLess(i_ext, body.index("onclick: save"), "ticking it must be followed by the Save button")

    def test_style_and_kiosk(self):
        css = self._read("css", "fis.css")
        self.assertIn(".disp-osb.disp-fs { flex: 0 0 auto;", css)
        # the reason for the key: kiosk still hides the window control
        self.assertIn("body.kiosk #solo-ctl", css)
        fs = self._read("js", "fullscreen.js")
        self.assertIn("if (!supported()) b.hidden = true;", fs, "no key where the browser cannot (iPhone)")

    def test_keys_never_cut_nor_pushed_out(self):
        """22.12.2026: with 14 pages the keys read "AUFGA", "NAECHS SPRUN"; a long DEBRIEF pushed
        the whole key row under the screen edge."""
        css = self._read("css", "fis.css")
        self.assertRegex(re.search(r"^\.disp-osb\s*\{([^}]*)\}", css, re.M).group(1), r"min-width: min-content;")
        self.assertRegex(re.search(r"^\.disp-page\s*\{([^}]*)\}", css, re.M).group(1), r"min-height: 0;")
        self.assertRegex(re.search(r"^\.disp-body\s*\{([^}]*)\}", css, re.M).group(1), r"overflow: auto;")
        js, de = self._read("js", "views", "display.js"), self._read("js", "i18n.js")
        code = js[js.index("const PAGE_CODE = {"):]
        code = dict(re.findall(r'(\w+): N_\("([^"]+)"\)', code[:code.index("};")]))
        title = js[js.index("const PAGE_TITLE = {"):]
        self.assertEqual(set(code), set(re.findall(r'(\w+): N_\(', title[:title.index("};")])), "every page has a code")
        for c in code.values():
            german = re.search(r'^  "%s": "([^"]+)"' % c, de, re.M).group(1)
            self.assertLessEqual(max(len(c), len(german)), 6, (c, german))
        self.assertEqual(len(set(code.values())), len(code))

    def test_keys_within_visible_height(self):
        # FS2 (user 12.12., 10" Android tablet, Chrome): 100vh is the height without
        # the address bar, the body does not scroll - the bottom key row (gear, full
        # screen) lay under the screen edge, in landscape the whole row. 5.4 pins the
        # display to the visible edges (position: fixed) and lets it scroll instead.
        css = self._read("css", "fis.css")
        self.assertNotIn("body.solo .disp-view { min-height: 100vh; }", css)
        self.assertIn("body.solo .disp-view { position: fixed; inset: var(--solo-top) 0 0 0; height: auto; overflow: auto; }",
                      css)


PROFILE_RUN = DISPLAY_RUN.split("const lamps =")[0] + r"""
const L = { local: true, autoExternal: false }, X = { local: false, autoExternal: false };
const out = {
  local: ["localhost", "127.0.0.1", "[::1]", "::1", "192.168.1.5", "pc.local", ""].map(m.isLocal),
  tablet: [[601, 962], [962, 600], [375, 812], [962, 530], [599, 900]].map(([w, h]) => m.isTablet(w, h)),
  ext: m.profileFrom("", null, X), extAuto: m.profileFrom("", { auto: true }, X),
  loc: m.profileFrom("", null, L), extOpt: m.profileFrom("", null, { local: false, autoExternal: true }),
  oldLocal: m.profileFrom("", { auto: false }, L), storedSit: m.profileFrom("", { sit: true, auto: false }, X),
  url: m.profileFrom("?sit=1&auto=1&no3d=1&start=overview", null, X), url0: m.profileFrom("?sit=0&no3d=0&start=x", { sit: true, no3d: true }, L),
  dflt: m.profileFrom("", null), stored: m.profileFrom("", { lampsAuto: false, no3d: true, start: "overview" }, X),
  fixed: [m.profileFrom("?pages=lamps&role=fixed&size=S", null, L), m.profileFrom("?card=lamps", null, L),
    m.profileFrom("", { role: "fixed", pages: ["target"] }, L), m.profileFrom("?role=fixed&sit=1", null, L)].map((p) => p.sit),
};
process.stdout.write(JSON.stringify(out));
"""


class TestDisplayProfile(unittest.TestCase):
    """5.4.0 (user 12.12.): advisories and situation pages are on at the game PC, off on other devices."""

    def run_js(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "display.js"
        r = subprocess.run(["node", "--input-type=module", "-e", PROFILE_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_is_local(self):
        self.assertEqual(self.run_js()["local"], [True, True, True, True, False, False, False])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_is_tablet(self):
        self.assertEqual(self.run_js()["tablet"], [True, True, False, False, False],
                         "the shorter side decides: 600 is a tablet, 530 and 599 are not")

    @staticmethod
    def pick(p):
        return (p["sit"], p["auto"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_profile_defaults_by_host(self):
        g = self.run_js()
        self.assertEqual(self.pick(g["ext"]), (False, False), "external, nothing stored: both off")
        self.assertEqual(self.pick(g["extAuto"]), (False, True), "a profile of 5.3 keeps its auto, sit is not stored")
        self.assertEqual(self.pick(g["loc"]), (True, True), "the game PC: both on")
        self.assertEqual(self.pick(g["extOpt"]), (True, True), "external, switched on in SETTINGS")
        self.assertEqual(self.pick(g["oldLocal"]), (True, False), "stored auto wins; no stored sit: the default")
        self.assertEqual(self.pick(g["storedSit"]), (True, False), "a stored sit wins over the host")
        self.assertEqual(self.pick(g["url"]), (True, True), "the URL wins")
        self.assertEqual((g["url0"]["sit"], g["url0"]["no3d"], g["url0"]["start"]), (False, False, "page"))
        self.assertEqual((g["ext"]["lampsAuto"], g["ext"]["no3d"], g["ext"]["start"]), (True, False, "page"))
        self.assertEqual((g["url"]["no3d"], g["url"]["start"]), (True, "overview"))
        self.assertEqual((g["stored"]["lampsAuto"], g["stored"]["no3d"], g["stored"]["start"]), (False, True, "overview"))
        self.assertEqual(self.pick(g["dflt"]), (True, True), "no env given: the game PC")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_fixed_display_without_situation_pages(self):
        """A fixed display (COCKPIT presets, the old card=x) gets no situation pages by default, even on the game PC."""
        self.assertEqual(self.run_js()["fixed"], [False, False, False, True], "only an explicit sit=1 sets it")


class TestDisplayAutoExternal(unittest.TestCase):
    """5.4.0: the setting display_auto_external - config file, settings API."""

    def test_config_display_auto_external_roundtrip(self):
        from fis.config import Config
        tmp = tempfile.mkdtemp(prefix="fis-cfg-")
        ini = os.path.join(tmp, "fis.ini")
        cfg = Config()
        self.assertIs(cfg.display_auto_external, False)
        cfg.ini_path = ini
        cfg.display_auto_external = True
        cfg.save()
        self.assertIs(Config().load(ini).display_auto_external, True)
        cfg.display_auto_external = False
        cfg.save()
        self.assertIs(Config().load(ini).display_auto_external, False)
        shutil.rmtree(tmp, ignore_errors=True)


# --- 5.4.0 (Task 5 fix): every plain line carries a translatable message ----------------------------------


def _dummy_args(tpl):
    return {k: "x" for k in re.findall(r"\{(\w+)\}", tpl)}


def _sample_pages():
    """Every branch of the display's plain lines (E8c) as pages - with what each line builder may meet."""
    from fis.model import plugin
    S = plugin().systasks
    M = S.msg
    steps = [{"label": M("fss"), "state": "open", "count": [2, 5]}, {"label": M("dss"), "state": "done", "count": [3, 3]},
             {"label": M("jump"), "state": "active"}, {"label": M("panel"), "state": "open", "count": [0, 4]}]
    pages = [{"id": "tasks", "tasks": {"nn": [{"title": M("nn_fuel")}], "steps": steps, "next": {"text": M("do_honk")}}}]
    pages += [{"id": "tasks", "tasks": {"next": {"text": {"t": v, "a": _dummy_args(v)}}}}
              for k, v in S.MSG.items() if k.startswith(("do_", "bubble"))]
    checks = [{"state": "done", "text": M("pj_fuel_ok", n=4)}, {"state": "open", "warn": True, "text": M("pj_fuel_one")},
              {"state": "open", "text": M("pj_scoop_route", n=3)}]
    pages += [{"id": "jump", "jump": {}},
              {"id": "jump", "jump": {"name": "Col 285 Sector AB-C d1-2", "ly": 12.35, "star_class": "K", "scoop": True,
                                      "checks": checks}},
              {"id": "jump", "jump": {"name": "Sol", "ly": None}}, {"id": "jump", "jump": {"name": "Sol", "ly": 7}},
              {"id": "fuel", "fuel": {}},
              {"id": "fuel", "fuel": {"main": 140.04, "capacity": 176.0, "jumps_left": 1, "state": "critical"}},
              {"id": "fuel", "fuel": {"main": 30, "capacity": 32, "jumps_left": 4, "state": "low"}},
              {"id": "fuel", "fuel": {"main": 30.0, "jumps_left": None}},
              {"id": "flightplan", "plan": None}, {"id": "flightplan", "plan": {"done": 3, "total": 37, "hours": 1.83}},
              {"id": "flightplan", "plan": {"done": 37, "total": 37, "hours": None}},
              {"id": "debrief", "debrief": {"session": {"systems": 12, "ly": 345.67, "minutes": 81, "first": 2,
                                                        "closed": True},
                                            "systems": [{"name": "Sol", "fss": True, "dss": [1, 3], "bio": 2, "open": True},
                                                        {"name": "X", "fss": False}]}},
              {"id": "debrief", "debrief": {"session": {"minutes": None}}},
              {"id": "nn", "nn": [{"title": M("nn_hull"), "items": [M("hull_pct", pct=55), M("hull_no_afmu")]},
                                  {"title": M("nn_fuel"), "items": [M("fuel_scoop_at", name="Sol", ly="4.2")]}]},
              flowdisplay.page_lamps(None), flowdisplay.page_lamps({"panel": _panel(on={"lights"}), "live": True})]
    panel = _panel(on={"life_support", "heat", "gear", "fsd_charging"}, probable={"life_support"})
    next(p for p in panel if p["key"] == "fsd_charging")["detail"] = "jump"
    pages.append(flowdisplay.page_lamps({"panel": panel, "live": True}))
    jump = {"name": "Gamma", "ly": 7.04, "star_class": "M", "scoop": True, "remaining": 1, "visited": True,
            "visited_ts": 1.7e9, "bodies": 12, "first": 3}
    jump2 = {"name": "Delta", "ly": None, "remaining": 4, "visited": False}
    ship = {"ship": "Anaconda", "pilot": "Bob", "kind": "npc", "rank": "Elite", "legal": "Wanted", "faction": "F",
            "power": "P", "shield": 0.5, "hull": 0.873, "stage": 3, "bounty": 125000,
            "fines": [{"key": "global_fine", "value": 5000}, {"key": "unconfirmed_power_bounty", "value": 7}]}
    station = {"name": "Ring Hub", "type": "Ocellus", "kind": "station", "body": "Foo 1", "body_id": 8,
               "dist_ls": 123.6, "threat": 2, "pad": {"pad": 12}, "last_docked": 1.7e9}
    pages += [{"id": "target", "order": ["jump", "ship", "station"], "jump": jump, "ship": ship, "station": station},
              {"id": "target", "order": []},
              {"id": "target", "order": ["jump", "ship", "station"], "jump": jump2, "ship": {"ship": "Cobra"},
               "station": {"name": "Site", "kind": "construction", "body": "Foo 2", "known": False}},
              {"id": "target", "order": ["station"], "station": {"uss": "Distress", "kind": "uss"}},
              {"id": "target", "order": ["station"], "station": {"name": "P", "kind": "place", "body": "B 3"}},
              {"id": "surface", "here": False}, {"id": "surface", "here": True, "body": "A 1", "heading": 271.6},
              {"id": "surface", "here": True, "body": "A 1",
               "near": {"species": "Stratum", "samples": 2, "dist_m": 40.6, "bearing": 5.2, "ok": False, "range_m": 500}},
              {"id": "surface", "here": True, "near": {"species": "Bacterium", "dist_m": 588, "bearing": 270, "ok": True}},
              {"id": "mining", "mining": {"limpets": 40, "ore": 12.5, "free": 100, "per_hour": 33.3,
                                          "last": {"name": "Platinum", "pct": 30.0, "content": "high"}}},
              {"id": "mining", "mining": {"limpets": None}}]
    return S, pages


def _check_line(tc, ln):
    """A line's msg: template + arguments that give exactly its text (Python format semantics)."""
    tc.assertIn("msg", ln, ln)
    m = ln["msg"]
    tc.assertIsInstance(m["t"], str, ln)
    tc.assertIsInstance(m["a"], dict, ln)
    tc.assertEqual(m["t"].format(**m["a"]), ln["text"], "text and msg drift apart")
    for k, d in (m.get("d") or {}).items():
        tc.assertIsInstance(m["a"][k], float)
        tc.assertEqual(len(str(m["a"][k]).split(".")[1]), d)


def _all_lines():
    S, pages = _sample_pages()
    out = []
    for p in pages:
        got = flowdisplay.lines(S, p)
        assert got, "no lines (a builder raised?): %r" % (p,)
        out += got
    return out


class TestDisplayLineMsg(unittest.TestCase):
    """5.4.0: a plain line keeps its English `text` (EDMC panels, overlays, text-only devices) and carries
    the same text as a message (`msg`: template + arguments) - the tiles show it in the display language."""

    def test_every_branch_has_msg(self):
        for ln in _all_lines():
            _check_line(self, ln)

    def test_texts_unchanged(self):
        S, pages = _sample_pages()
        texts = {ln["text"] for p in pages for ln in flowdisplay.lines(S, p)}
        for want in ("FSS 2/5", "DSS", "Next: Honk: discovery scan", "Col 285 Sector AB-C d1-2 · 12.3 ly · star K · scoopable",
                     "Sol · – ly · star ?", "Sol · 7.0 ly · star ?", "140.0 t of 176.0 t · 1 full jumps", "Fuel critical",
                     "Sphere 3/37 · ~1h50", "Session: 12 systems · 345.7 ly · 81 min · 2 first",
                     "Sol · FSS ✓ · DSS 1/3 · bio 2", "X · FSS – · DSS 0/0 · bio 0",
                     "Session: 0 systems · 0.0 ly · – min · 0 first",
                     "JUMP TARGET · Gamma · 7.0 ly · star M · scoopable · 1 jump left",
                     "Visited 2023-11-14 · 12 bodies known · 3 discovered by you",
                     "JUMP TARGET · Delta · – ly · star ? · 4 jumps left", "Not visited yet · 0 bodies known · 0 discovered by you",
                     "SHIP · Anaconda · Bob (NPC) · Elite · Wanted · F · P", "Shield 50 % · hull 87 % · scan 3/3",
                     "bounty 125,000 Cr", "global fine 5,000 Cr",
                     "STATION · Ring Hub · Ocellus starport · Foo 1 · body 8 · 124 LS · threat 2", "Pad 12",
                     "Last docked 2023-11-14", "DESTINATION · Site · construction site · place at Foo 2",
                     "Details after the first docking.", "Nothing selected.", "SHIP · Cobra · ?",
                     "A 1 · heading 272°", "No open bio mark.", "BIO · Stratum 2/3 · 40 m · 5° · too close (500 m)",
                     "BIO · Bacterium 0/3 · 588 m · 270° · far enough",
                     "Hold: 40 limpets · 12.5 t ore · 100 t free", "Rate: 33.3 t/h", "Last rock: Platinum 30.0 % · high",
                     "Hold: – limpets · – t ore · – t free", "Rate: – t/h", "ALARM · LIFE SUPPORT?",
                     "INFORMATION · FSD CHARGING · JUMP", "All clear.", "No ship status yet."):
            self.assertIn(want, texts)

    def test_floats_keep_their_digits(self):
        """A float argument says its decimals ("d"), so the display shows 140,0 in German, not 140."""
        S, pages = _sample_pages()
        fuel = flowdisplay.lines(S, pages[[p.get("id") for p in pages].index("fuel") + 1])[0]["msg"]
        self.assertEqual(fuel["a"]["main"], 140.0)
        self.assertEqual(fuel["d"]["main"], 1)

    def test_templates_translated(self):
        """Every template (or, joined by " · ", each of its parts) and every word argument has a German entry."""
        from tests.test_i18n import german
        from fis import displaytarget
        de = german()
        missing = set()
        for ln in _all_lines():
            m = ln["msg"]
            if m.get("raw") or m["t"] in de:
                continue
            for seg in m["t"].split(" · "):
                if re.search(r"[A-Za-z]", re.sub(r"\{\w+\}", "", seg)) and seg not in de:
                    missing.add(seg)
        words = (list(flowdisplay.LAMP_ROW.values()) + list(flowdisplay.LAMP_NAMES.values())
                 + list(flowdisplay.LAMP_DETAIL.values()) + [w for _, w in displaytarget.FINES] + ["bounty"])
        missing |= {w for w in words if w not in de}
        self.assertEqual(sorted(missing), [])


TILE_RUN = r"""
import fs from "node:fs";
const [i18nPath, dispPath] = %s;
const i18n = fs.readFileSync(i18nPath, "utf8").replace(/^export /gm, "");
let src = fs.readFileSync(dispPath, "utf8").replace(/^import .*$/gm, "");
src = i18n + String.fromCharCode(10) + "const el = () => null; const LAMP = {}; const LEGAL_BAD = new Set();"
  + " const PAD_DEPTH = {}; const PAD_DECK = {}; const drawMap = () => null;"
  + " const fmt = (v, d = 0) => (v === null || v === undefined || Number.isNaN(v) ? '–'"
  + " : Number(v).toLocaleString(locale(), { minimumFractionDigits: d, maximumFractionDigits: d }));"
  + String.fromCharCode(10) + src + String.fromCharCode(10) + "export function __lang(l) { current = l; }";
const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
const lines = [{ text: "x" }, {}, null, { text: "Fuel critical" }, { msg: {} }, { msg: { t: 5 }, text: "y" },
  { text: "140.0 t of 176.0 t · 1 full jumps", msg: { t: "{main} t of {cap} t · {jumps} full jumps",
    a: { main: 140, cap: 176, jumps: 1 }, d: { main: 1, cap: 1 } } },
  { text: "Next: Fill the hold: 3 t free", msg: { t: "Next: Fill the hold: {n} t free", a: { n: 3 } } },
  { text: "ALARM · HEAT", msg: { t: "{row} · {lamp}{prob}", a: { row: "ALARM", lamp: "HEAT", prob: "" } } },
  { text: "FSS 2/5", msg: { t: "{msg} {have}/{of}", a: { msg: "FSS", have: 2, of: 5 } } }];
const out = {};
for (const l of ["en", "de"]) {
  m.__lang(l);
  out[l] = lines.map((x) => { try { return m.tileLine(x); } catch (e) { return "THROW " + e.message; } });
}
process.stdout.write(JSON.stringify(out));
"""


class TestTileLine(unittest.TestCase):
    """The overview's tile line runs in a real browser language (the static checks missed a crash)."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_tile_line_never_throws(self):
        import pathlib
        web = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
        paths = [str(web / "i18n.js"), str(web / "views" / "display.js")]
        r = subprocess.run(["node", "--input-type=module", "-e", TILE_RUN % json.dumps(paths)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got["en"], ["x", "", "", "Fuel critical", "", "y", "140.0 t of 176.0 t · 1 full jumps",
                                     "Next: Fill the hold: 3 t free", "ALARM · HEAT", "FSS 2/5"])
        de = got["de"]
        self.assertEqual(de[:3], ["x", "", ""])
        self.assertFalse([x for x in de if x.startswith("THROW")], de)
        self.assertTrue(de[6].startswith("140,0 t"), de[6])
        self.assertIn("176,0", de[6])
        self.assertNotIn("full jumps", de[6])
        self.assertNotEqual(de[7], "Next: Fill the hold: 3 t free")
        self.assertIn("3", de[7])


# Task 6 (5.4.0): the SYSTEM 3D page and the situation layer's wiring, without a browser
SYSTEM_RUN = r"""
import fs from "node:fs";
const [dispPath, sitPath, sysPath, dispViewPath] = %s;
const strip = (p) => fs.readFileSync(p, "utf8").replace(/^import .*$/gm, "");
const layer = await import("data:text/javascript;base64,"
  + Buffer.from(fs.readFileSync(dispPath, "utf8") + "\n" + strip(sitPath)).toString("base64"));
const stubs = "const el = () => null; const t = (s) => s; const N_ = (s) => s; const getJSON = async () => null;"
  + " const buildScene = () => null; const LAMP = {}; const LEGAL_BAD = new Set(); const PAD_DEPTH = {};"
  + " const PAD_DECK = {}; const locale = () => 'en-GB'; const drawMap = () => null; const drawOverlay = () => null;"
  + " const fmt = (v, d) => Number(v).toFixed(d);" + String.fromCharCode(10);
// scene.js itself for the camera's fit
const scenePath = sysPath.replace(/displaysystem\.js$/, "scene.js");
const { overviewDistance } = await import("data:text/javascript;base64," + Buffer.from(
  "const fixLabel = (x) => x, C = {}, alpha = () => '';" + strip(scenePath)).toString("base64"));
globalThis.__fit = overviewDistance;
const sys = await import("data:text/javascript;base64," + Buffer.from(stubs + "const overviewDistance = globalThis.__fit;" + strip(sysPath)).toString("base64"));
const view = await import("data:text/javascript;base64," + Buffer.from(stubs
  + "const systemAvailable = () => true;" + String.fromCharCode(10) + strip(dispViewPath)).toString("base64"));
const all = ["tasks", "jump", "fuel", "system", "surface", "mining", "target", "lamps"];
const avail = (o) => sys.systemAvailable(o);
const base = (o) => new layer.SituationLayer(view.devicePages(all, avail(o)), true, avail(o)).base();
const out = {
  avail: [{ tablet: true, no3d: false, webgl: false }, { tablet: false, no3d: false, webgl: true },
    { tablet: true, no3d: true, webgl: true }, { tablet: true, no3d: false, webgl: true }, {}, undefined].map(avail),
  base: [{ tablet: true, no3d: false, webgl: true }, { tablet: true, no3d: false, webgl: false },
    { tablet: false, no3d: false, webgl: true }, { tablet: true, no3d: true, webgl: true }].map(base),
  pages: [view.devicePages(["tasks", "system", "jump"], true), view.devicePages(["tasks", "system", "jump"], false),
    view.devicePages(null, false)],
  // §12.6: the layer may show every page the device can, not only the ring (the default ring is tasks,jump,fuel)
  ring: view.profileFrom("", null).pages,
  layer: [true, false].map((ok) => {
    const l = new layer.SituationLayer(view.layerAvail(ok), true, ok);
    return ["surface", "mining", "target", "system", "lamps", "jump"].map((p) => l.has(p));
  }),
  frame: [
    sys.frameView({ extent: 50, fix: { p: [10, 0, 0] }, route: [{ b: [30, 0, 0], isNext: false, done: true },
      { b: [-10, 0, 0], isNext: true }] }),
    sys.frameView({ extent: 50, fix: null, route: [{ b: [30, 0, 0], isNext: true }] }),
    sys.frameView({ extent: 50, fix: { p: [10, 0, 0] }, route: [] }),
    sys.frameView(null)],
  // audit 24.12.2026: the whole system fitted by its bodies, in every shape of the stage
  whole: [0.6, 1, 1.6].map((aspect) => {
    const p = [[0, 0, 0], [200, 5, 300], [-250, 0, -40], [90, -8, 420]];
    const s = { extent: 430, fix: null, route: [], bodies: p.map((x) => ({ p: x, size: 4 })), whole: { c: [-10, 0, 180], r: 260 } };
    const f = sys.frameView(s, aspect), tv = Math.tan(22.5 * Math.PI / 180), n = Math.hypot(0.545, 0.839);
    const e = [0, 0.545 / n, 0.839 / n];                      // to the camera; right = x, up = (0, e2, -e1)
    return Math.max(...p.map((x) => {
      const q = x.map((v, i) => v - f.c[i]), z = f.d * n - (q[1] * e[1] + q[2] * e[2]);
      return z <= 0 ? 99 : Math.max(Math.abs(q[0]) / (z * tv * aspect), Math.abs(q[1] * e[2] - q[2] * e[1]) / (z * tv));
    }));
  }),
  // portrait (601x962): the fix and the stop side by side must fit the narrower horizontal field
  portrait: [0.625, 1.6].map((aspect) => {
    const f = sys.frameView({ extent: 500, fix: { p: [-20, 0, 0] }, route: [{ b: [20, 0, 0], isNext: true }] }, aspect);
    const halfH = f.d * Math.tan(22.5 * Math.PI / 180);       // the vertical half-field at distance d (fov 45)
    return { d: f.d, halfW: halfH * Math.min(1, aspect) };
  }),
  // a phone with pages=system,tasks,jump - the Displayer pages the device's ring, so its own
  // fallbacks (CLR, a cause over) land on TASKS, not on the SYSTEM hint
  fit: (() => {
    const d = new layer.Displayer(["system", "tasks", "jump"], "main", true, false);
    const r = view.fitRing(d, view.devicePages(["system", "tasks", "jump"], false), false);
    const start = d.cur;
    d.tick({ fuel: [{ key: "fuel-low", level: 3 }] }, 100);
    const called = [d.cur, d.back];
    d.go(d.back || r[0], 101);                                    // CLR, as clr() does
    const clr = d.cur;
    d.tick({ fuel: [{ key: "fuel-low", level: 3 }, { key: "fuel-out", level: 3 }] }, 102);
    d.tick({}, 103);                                              // the cause over: back to the page before
    return { ring: d.ring, start, called, clr, over: d.cur };
  })(),
  // WebGL fails (or 3D off) while SYSTEM is shown: the first page of the ring, nothing acknowledged
  lost: (() => {
    const d = new layer.Displayer(["tasks", "system"], "main", true, false);
    d.turn("system");
    view.fitRing(d, ["tasks"], false);
    return { cur: d.cur, ring: d.ring, acked: d.acked.size, seen: d.seen.size, touched: d.touched };
  })(),
  kept: (() => {
    const d = new layer.Displayer(["tasks", "system"], "main", true, false);
    d.turn("system");
    view.fitRing(d, ["tasks", "system"], true);
    return d.cur;
  })(),
  // the SETTINGS default for home-network devices changes: auto and sit follow, a CLR given stays
  env: (() => {
    const d = new layer.Displayer(["tasks", "jump", "fuel"], "main", false, false);
    d.tick({ fuel: [{ key: "fuel", level: 3 }] }, 1);
    d.go("tasks", 2);                                             // CLR
    const prof = { pages: ["tasks", "jump", "fuel"], auto: false, sit: false };
    if (typeof view.applyEnv === "function") view.applyEnv(prof, d, { pages: ["tasks"], auto: true, sit: true });
    d.tick({ fuel: [{ key: "fuel", level: 3 }] }, 3);
    return { acked: [...d.acked.keys()], auto: d.auto, cur: d.cur, prof };
  })(),
};
process.stdout.write(JSON.stringify(out));
"""


class TestSystemPage(unittest.TestCase):
    """Task 6 (5.4.0): SYSTEM 3D on tablets with WebGL; otherwise no SYSTEM and the base page is TASKS."""

    def _read(self, *parts):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", *parts),
                  encoding="utf-8") as fh:
            return fh.read()

    def run_js(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
        paths = [str(js / "displayer.js"), str(js / "situation.js"), str(js / "views" / "displaysystem.js"),
                 str(js / "views" / "display.js")]
        r = subprocess.run(["node", "--input-type=module", "-e", SYSTEM_RUN % json.dumps(paths)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_create3d_controls_off(self):
        """create3D(container, {controls: false}): no OrbitControls, no pointer handlers - the page places the camera."""
        js = self._read("js", "views", "render3d.js")
        self.assertIn("export function create3D(container, opts = { controls: true })", js)
        made = [ln for ln in js.splitlines() if "new OrbitControls(" in ln]
        self.assertEqual(len(made), 1, made)
        self.assertIn("opts.controls !== false ?", made[0], "OrbitControls only when controls are on")
        pointer = js[js.index("if (controls) {\n    controls.addEventListener"):]
        pointer = pointer[:pointer.index("\n  }\n")]
        self.assertIn('addEventListener("pointerdown"', pointer, "the pointer handlers only with controls")
        self.assertEqual(js.count('addEventListener("pointer'), pointer.count('addEventListener("pointer'))
        sysjs = self._read("js", "views", "displaysystem.js")
        self.assertIn("create3D(", sysjs)
        self.assertIn("{ controls: false }", sysjs)
        self.assertIn("/api/system/current", sysjs)
        self.assertEqual(sysjs.splitlines()[:5], self._read("js", "displayer.js").splitlines()[:5], "the MPL header")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_system_base_without_webgl(self):
        g = self.run_js()
        self.assertEqual(g["avail"], [False, False, False, True, False, False],
                         "SYSTEM needs a tablet, WebGL and 3D not switched off")
        self.assertEqual(g["base"], ["system", "tasks", "tasks", "tasks"], "without SYSTEM the base page is TASKS")
        self.assertEqual(g["pages"], [["tasks", "system", "jump"], ["tasks", "jump"], []])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_layer_reaches_pages_beyond_the_ring(self):
        """Spec 12.6: the situation layer shows every page the device can - the ring is for paging by hand."""
        g = self.run_js()
        self.assertEqual(g["ring"], ["tasks", "jump", "fuel"], "the default ring")
        self.assertEqual(g["layer"][0], [True, True, True, True, True, True], "SYSTEM shown: every page")
        self.assertEqual(g["layer"][1], [True, True, True, False, True, True], "no SYSTEM on this device")
        js = self._read("js", "views", "display.js")
        body = js[js.index("function setLayer()"):]
        body = body[:body.index("\n}\n")]
        self.assertNotIn("prof.pages", body, "not the ring")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_system_camera_frames_fix_and_next_stop(self):
        f = self.run_js()["frame"]
        self.assertEqual(f[0]["c"], [0, 0, 0], "the midpoint of the fix and the next stop")
        self.assertGreater(f[0]["d"], 10, "far enough to frame both")
        self.assertLess(f[0]["d"], 110, "closer than the whole system")
        for g, why in ((f[1], "no fix: the whole extent"), (f[2], "no route stop: the whole extent")):
            self.assertEqual((g["c"], round(g["d"], 6)), ([0, 0, 0], 110), why)
        self.assertIsNone(f[3])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_whole_system_fits_the_stage(self):
        for x in self.run_js()["whole"]:
            self.assertLessEqual(x, 0.9, "every body inside the picture")
            self.assertGreater(x, 0.6, "and not lost in the middle")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_system_camera_fits_portrait(self):
        """the framing counts the stage's aspect - in portrait the horizontal half-extent (20) fits."""
        portrait, landscape = self.run_js()["portrait"]
        self.assertGreater(portrait["halfW"], 20)
        self.assertGreater(landscape["halfW"], 20)
        self.assertGreater(portrait["d"], landscape["d"], "portrait steps back further")

    def test_display_wires_the_layer(self):
        js = self._read("js", "views", "display.js")
        self.assertIn("new SituationLayer(layerAvail(sysOk), prof.lampsAuto, sysOk)", js)
        self.assertIn("isTablet(screen.width, screen.height)", js, "the device size, not the viewport")
        over = js[js.index("function overviewBody(pages)"):]
        self.assertIn("devicePages(PAGE_IDS", over[:over.index("\n}\n")], "ALL PAGES drops SYSTEM where it cannot show")

    def test_disp_selectors_defined_once(self):
        """the SYSTEM map's host once reused .disp-sys (the system name in the legend) - blank page."""
        css = self._read("css", "fis.css")
        seen = {}
        for sel in re.findall(r"^(\.disp-[\w-]+)\s*\{", css, re.M):
            seen[sel] = seen.get(sel, 0) + 1
        self.assertEqual(seen.get(".disp-sys"), 1)
        # .disp-page keeps its transition in a rule of its own, beside the reduced-motion switch (5.3)
        self.assertEqual([k for k, n in seen.items() if n > 1 and k != ".disp-page"], [], "each top-level .disp-* rule once")
        for js in (self._read("js", "views", "display.js"), self._read("js", "views", "displaysystem.js")):
            self.assertNotIn('"disp-sys-', js)
        self.assertIn('"disp-sysmap"', self._read("js", "views", "display.js"))

    def test_render3d_releases_the_context(self):
        js = self._read("js", "views", "render3d.js")
        d = js[js.index("api.destroy"):]
        d = d[:d.index("\n")]
        self.assertIn("forceContextLoss()", d)
        self.assertIn("ro.disconnect()", d)
        self.assertIn("WEBGL_lose_context", self._read("js", "views", "displaysystem.js"))

    def test_ring_buttons_without_system(self):
        """a ring with SYSTEM shows no SYSTEM button (nor key, tile) where SYSTEM cannot show."""
        js = self._read("js", "views", "display.js")
        ring = js[js.index("function ring()"):]
        self.assertIn("devicePages(prof.pages, sysOk)", ring[:ring.index("\n}\n")])
        body = js[js.index("function osb(id)"):]
        self.assertIn("osbPages(ring())", body[:body.index("\n}\n")])
        for fn in ("function step(dir)", "function overviewBody(pages)", "function onKey(e)"):
            body = js[js.index(fn):]
            body = body[:body.index("\n}\n")]
            self.assertIn("ring()", body, fn)
            self.assertNotIn("prof.pages", body, fn)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_displayer_ring_without_system(self):
        """a phone with pages=system,tasks,jump - the Displayer's ring starts
        with TASKS, so a called-up page and CLR (or its cause over) land on TASKS, not on the SYSTEM hint."""
        g = self.run_js()
        f = g["fit"]
        self.assertEqual(f["ring"], ["tasks", "jump"])
        self.assertEqual(f["start"], "tasks", "the first page shown")
        self.assertEqual(f["called"], ["fuel", "tasks"])
        self.assertEqual(f["clr"], "tasks", "CLR goes back to TASKS")
        self.assertEqual(f["over"], "tasks", "the cause over: back to TASKS")
        self.assertEqual(g["lost"], {"cur": "tasks", "ring": ["tasks"], "acked": 0, "seen": 0, "touched": None},
                         "SYSTEM lost while shown: TASKS, nothing acknowledged, no touch")
        self.assertEqual(g["kept"], "system", "SYSTEM still shown where it can")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_auto_external_keeps_the_displayer(self):
        """A change of the SETTINGS default updates auto and sit in place - acknowledged causes stay acknowledged."""
        self.assertEqual(self.run_js()["env"], {"acked": ["fuel"], "auto": True, "cur": "tasks",
                                                "prof": {"pages": ["tasks", "jump", "fuel"], "auto": True, "sit": True}})
        js = self._read("js", "views", "display.js")
        upd = js[js.index("export async function update("):]
        upd = upd[:upd.index("\n}\n")]
        self.assertIn("applyEnv(prof, disp, profileFrom(", upd)
        self.assertNotIn("setProfile(", upd, "no new Displayer")

    def test_display_gives_the_displayer_the_device_ring(self):
        """display.js builds and fits the Displayer with ring(), and CLR falls back to ring()[0]."""
        js = self._read("js", "views", "display.js")

        def body(fn):
            b = js[js.index(fn):]
            return b[:b.index("\n}\n")]
        self.assertIn("new Displayer(ring(),", body("function setProfile(p)"))
        self.assertNotIn("new Displayer(p.pages", js)
        self.assertIn("fitRing(disp, ring(), sysOk)", body("function setLayer()"), "WebGL failure and 3D off go through here")
        self.assertIn("setLayer();", body("function webglFailed()"))
        clr = body("function clr()")
        self.assertIn("ring()[0]", clr)
        self.assertNotIn("prof.pages", clr)

    def test_no_process_words_in_shipped_files(self):
        """Comments in shipped files describe behaviour, not how the work was reviewed."""
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        files = [os.path.join(root, "FIS", "web", "js", *p) for p in (
            ("views", "display.js"), ("views", "displaysystem.js"), ("situation.js",), ("displayer.js",))]
        files += [os.path.join(root, "FIS", "web", "css", "fis.css"), os.path.join(root, "systasks.py")]
        files += [os.path.join(root, "FIS", "fis", f) for f in ("flowdisplay.py", "linemsg.py", "displaysurface.py",
                                                                "displaytarget.py")]
        for f in files:
            with open(f, encoding="utf-8") as fh:
                hits = re.findall(r"(?i)fix round|review focus|\bTask \d\b", fh.read())
            self.assertEqual(hits, [], f)

    def test_system_texts_i18n(self):
        i18n = self._read("js", "i18n.js")
        sysjs = self._read("js", "views", "displaysystem.js")
        for key in re.findall(r'\bt\("([^"]+)"', sysjs):
            self.assertIn('"%s": "' % key, i18n, key)
        self.assertIn('t("No map yet: no body scanned.', sysjs, "the SYSTEM tab's empty-map hint")

    def test_readme_54_mfd(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
            doc = fh.read()
        sec = doc.split("## What changed in 5.4", 1)[1].split("\n## ", 1)[0]
        for word in ("situation", "SYSTEM", "MINING", "overview"):
            self.assertIn(word, sec)
        self.assertNotIn("only after a scan or a jump", sec, "SYSTEM reads again whenever the database changed")
        self.assertIn("Advisories no longer switch the page by default on devices over the home network", sec,
                      "a 5.3 tablet without a saved profile changes behaviour - say so")
        self.assertIn("A fixed display is never switched", sec)


if __name__ == "__main__":
    unittest.main()
