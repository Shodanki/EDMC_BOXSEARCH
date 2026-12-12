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
import shutil
import subprocess
import tempfile
import threading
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
                 'fuel', 'fuel_route', 'generated', 'materials_found', 'navroute', 'panel_sweep', 'permit_mark',
                 'signals', 'sphere', 'sphere_paused', 'status', 'target', 'wayfinder']   # 5.3: + the return hint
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
        self.assertEqual(flowfacts.fss(rec), {"honk": True, "body_count": 3, "scanned": 3, "complete": False})

    def test_jump_target_first_then_route(self):
        live = {"target": {"name": "B", "id64": 2}, "navroute": [{"name": "A"}, {"name": "C", "pos": [3, 4, 0]}]}
        j = flowfacts.jump(live, [0, 0, 0], lambda i, n: [0, 0, 5])
        self.assertEqual((j["name"], j["ly"], j["source"]), ("B", 5.0, "target"))
        j = flowfacts.jump({"navroute": live["navroute"]}, [0, 0, 0])
        self.assertEqual((j["name"], j["ly"], j["source"]), ("C", 5.0, "route"))
        self.assertEqual(flowfacts.jump({}, None), {})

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
        self.assertEqual(f["panel"], {"wayfinder": True, "candidates": 1, "selected": 4, "checked": True})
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


class TestPrejump(unittest.TestCase):
    """E2 in the FIS: the same facts the plugin's taskstrip.prejump_facts builds."""

    def test_facts(self):
        from fis.model import plugin
        scoop = plugin().deepspace.is_scoopable
        jmp = {"name": "Next", "ly": 30.0, "star_class": "L", "pos": [30.0, 0, 0], "remaining": 3}
        fuel = {"jumps_left": 2, "capacity": 32, "pct": 60.0, "range_ly": 120.0}
        hops = [{"star_class": "K"}, {"star_class": "L"}, {"star_class": "T"}, {"star_class": "G"}]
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
        self.assertEqual((p["open"], p["hours"]), (14, 1.87))
        self.assertEqual(flowfacts.sphere({"active": False, "systems": {"known": 3}}), {"active": False})
        self.assertEqual(flowfacts.sphere(None), {"active": False})


class TestFuelState(unittest.TestCase):
    def test_thresholds(self):
        # the plugin's own: 2 full-range jumps or fewer critical, 5 or fewer low
        self.assertEqual([flowdisplay.fuel_state(n) for n in (0, 2, 3, 5, 6, None, "x")],
                         ["critical", "critical", "low", "low", None, None, None])
        self.assertEqual(flowdisplay.page_fuel({"fuel": {"jumps_left": 4}})["fuel"]["state"], "low")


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
        self.assertEqual(list(steps), ["fss", "dss", "panel", "bodies", "jump"])
        self.assertEqual(steps["fss"], "done")
        from fis.model import plugin
        templates = set(plugin().systasks.MSG.values())
        self.assertIn(d["tasks"]["next"]["text"]["t"], templates)
        self.assertEqual([p["id"] for p in d["pages"]], ["tasks", "jump", "fuel", "flightplan", "debrief", "nn"])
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

    def test_schema_v1(self):
        """E8c: /api/display follows schema v1 as FIS/README.md describes it."""
        self.cfg.displays = False
        off = self.get("/api/display")
        self.assertEqual(sorted(off), ["available", "enabled", "generated", "settings", "v"], "off: no data")
        self.cfg.displays = True
        try:
            d = self.get("/api/display")
        finally:
            self.cfg.displays = False
        self.assertEqual(sorted(d), ["available", "enabled", "generated", "pages", "recommended", "settings",
                                     "system", "tasks", "v"])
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
                self.assertEqual(sorted(ln), ["mark", "state", "text"])
                self.assertIn(ln["state"], flowdisplay.STATE_MARK)
                self.assertEqual(ln["mark"], flowdisplay.STATE_MARK[ln["state"]])
                self.assertIsInstance(ln["text"], str)
        self.assertTrue(d["pages"][0]["lines"], "TASKS as plain lines")
        self.assertTrue(d["pages"][1]["lines"][0]["text"].startswith(fx.NEXT), "NEXT JUMP: the target first")
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                  encoding="utf-8") as fh:
            doc = fh.read()
        for word in ["`%s`" % k for k in sorted(d) + ["causes", "lines", "title", "level"]] + ['"v": 1']:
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

    def test_settings_show_flow(self):
        d = self.get("/api/settings")
        self.assertIs(d["displays"], False)
        self.assertEqual(d["flow"]["profile"], "full")
        self.assertIs(d["flow"]["readable"], False)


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

    def test_flows_meaningful(self):
        """The flows reach every rule (a check of the table above)."""
        first = run_py(FLOWS[0])
        self.assertEqual([x["page"] for x in first], ["tasks", "fuel", "tasks", "nn", "tasks", "tasks", "fuel"])
        second = run_py(FLOWS[1])
        self.assertEqual([x["page"] for x in second], ["tasks", "jump", "jump", "tasks", "tasks", "tasks"],
                         "the data risk calls TASKS up, is acknowledged, and a new arrival still calls TASKS")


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
  n: m.DISPLAY_PRESETS.length,
};
process.stdout.write(JSON.stringify(out));
"""


class TestCockpitDisplay(unittest.TestCase):
    """5.3.0: the COCKPIT window list offers the cockpit display with its pages."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_display_window(self):
        import pathlib
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views" / "cockpit.js"
        r = subprocess.run(["node", "--input-type=module", "-e", COCKPIT_RUN % json.dumps(str(js))],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual((got["keep"]["view"], got["keep"]["preset"]), ("display", 1))
        self.assertEqual(got["bad"]["preset"], 0, "an unknown preset falls back to the main display")
        self.assertEqual(got["old"]["preset"], 0, "windows stored before 5.3 still load")
        self.assertEqual(got["q0"], "pages=tasks,jump,fuel,flightplan,debrief&role=main&size=M")
        self.assertEqual(got["q1"], "pages=jump,fuel,nn&role=side&size=M")
        self.assertEqual(got["qx"], got["q0"])
        self.assertEqual(got["n"], 7)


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

    def test_style_and_kiosk(self):
        css = self._read("css", "fis.css")
        self.assertIn(".disp-osb.disp-fs { flex: 0 0 auto;", css)
        # the reason for the key: kiosk still hides the window control
        self.assertIn("body.kiosk #solo-ctl", css)
        fs = self._read("js", "fullscreen.js")
        self.assertIn("if (!supported()) b.hidden = true;", fs, "no key where the browser cannot (iPhone)")

    def test_keys_within_visible_height(self):
        # FS2 (user 12.12., 10" Android tablet, Chrome): 100vh is the height without
        # the address bar, the body does not scroll - the bottom key row (gear, full
        # screen) lay under the screen edge, in landscape the whole row. The display
        # fills the body's grid row (the visible height) instead.
        css = self._read("css", "fis.css")
        self.assertNotIn("body.solo .disp-view { min-height: 100vh; }", css)
        self.assertIn("body.solo:has(.disp-view) { grid-template-rows: minmax(0, 1fr); overflow: auto; }", css)


if __name__ == "__main__":
    unittest.main()
