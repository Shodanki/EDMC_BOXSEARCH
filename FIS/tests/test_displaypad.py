# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""LANDING PAD (5.4): the cockpit display page `pad` - the pad granted, as SHIP's
B3 frame shows it, from one renderer (web/js/views/padmap.js)."""

import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

from fis import displaypad, flowdisplay, pads

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"


def setUpModule():
    if PLUGIN_DIR not in sys.path:          # as Config.use_plugin_path does: the landingpad folder
        sys.path.append(PLUGIN_DIR)
    pads._layouts = None


def _cases():
    """A starport, a fleet carrier, a squadron carrier's second deck, an outpost, a grant without names, none."""
    return [
        {"pad": 23, "station": "Testa Port", "type": "Orbis", "ts": 1.0, "where": pads.where("Orbis", "Testa Port", 1, 23)},
        {"pad": 7, "station": "X1X-11X", "type": "FleetCarrier", "ts": 1.0,
         "where": pads.where("FleetCarrier", "X1X-11X", 3700000001, 7)},
        {"pad": 20, "station": "QZ2Q", "type": "FleetCarrier", "ts": 1.0,
         "where": pads.where("FleetCarrier", "QZ2Q", 5, 20)},
        {"pad": 2, "station": "Nowhere Depot", "type": "Outpost", "ts": 1.0, "where": None},
        {"pad": 3, "station": None, "type": None, "ts": 1.0, "where": None},
        None]


class TestPadPage(unittest.TestCase):
    def test_page_carries_the_live_pad(self):
        pad = _cases()[0]
        page = displaypad.page_pad({"pad": pad})
        self.assertEqual(page, {"id": "pad", "level": 0, "pad": pad})
        self.assertIsNot(page["pad"], pad, "a copy: the page never changes the live state")
        self.assertEqual(displaypad.page_pad({"pad": None}), {"id": "pad", "level": 0, "pad": None})
        self.assertEqual(displaypad.page_pad({}), {"id": "pad", "level": 0, "pad": None})
        self.assertEqual(displaypad.page_pad({"pad": "junk"})["pad"], None)
        self.assertEqual(displaypad.page_pad(None)["pad"], None)

    def test_title_and_place(self):
        self.assertEqual(flowdisplay.TITLES["pad"], ("LANDING PAD", "LANDEPLATZ"))
        self.assertEqual(flowdisplay.PAGES[-2:], ("pad", "approach"))     # 18.12.2026: + APPROACH

    def test_lines(self):
        text = [[ln[1] for ln in displaypad.msg_lines(displaypad.page_pad({"pad": c}))] for c in _cases()]
        self.assertEqual(text, [
            ["Pad 23 · Testa Port · Orbis starport", "11 o'clock, back"],
            ["Pad 7 · X1X-11X · fleet carrier", "Fleet carrier deck"],
            ["Pad 20 · QZ2Q · fleet carrier", "Squadron carrier deck"],
            ["Pad 2 · Nowhere Depot · outpost", "Outpost - pad position not known for this station type"],
            ["Pad 3", "? - pad position not known for this station type"],
            ["No landing pad granted - request docking."]])
        states = [[ln[0] for ln in displaypad.msg_lines(displaypad.page_pad({"pad": c}))] for c in _cases()]
        self.assertEqual(states, [["active", "active"], ["active", "active"], ["active", "active"],
                                  ["active", "na"], ["active", "na"], ["na"]])

    def test_lines_through_flowdisplay(self):
        """The text lines with their messages (E8c) - text and msg agree."""
        page = dict(displaypad.page_pad({"pad": _cases()[0]}), title={})
        got = flowdisplay.lines(None, page)
        self.assertEqual([ln["text"] for ln in got], ["Pad 23 · Testa Port · Orbis starport", "11 o'clock, back"])
        for ln in got:
            self.assertEqual(ln["msg"]["t"].format(**ln["msg"]["a"]), ln["text"])

    def test_lines_in_german(self):
        """Every template part and every word argument has a German entry (the tiles show the lines)."""
        from tests.test_i18n import german
        de = german()
        missing = set()
        for c in _cases():
            for _state, _text, m in displaypad.msg_lines(displaypad.page_pad({"pad": c})):
                for seg in m["t"].split(" · "):
                    if re.search(r"[A-Za-z]", re.sub(r"\{\w+\}", "", seg)) and seg not in de:
                        missing.add(seg)
                for k, v in m["a"].items():
                    if k in ("kind", "d", "deck") and v not in de:
                        missing.add(v)
        self.assertEqual(sorted(missing), [])


class TestPadEnds(unittest.TestCase):
    """Review fix 1: a relog or a crash ends the permission - a stale pad must not pin the displays."""

    GRANT = {"event": "DockingGranted", "timestamp": "2026-12-12T18:12:31Z", "LandingPad": 23,
             "MarketID": 3228000001, "StationName": "Fixture Hub", "StationType": "Coriolis"}

    def _after(self, ev):
        import tempfile
        from fis.live import LiveTracker
        with tempfile.TemporaryDirectory() as d:
            lt = LiveTracker(d)
            lt.feed(self.GRANT)
            granted = lt.snapshot().get("pad")
            lt.feed(dict({"event": ev, "timestamp": "2026-12-12T18:13:00Z"},
                         **({"Commander": "Test", "Ship": "explorer_nx"} if ev == "LoadGame" else {})))
            return granted, lt.snapshot()

    def test_loadgame_and_shutdown_end_the_pad(self):
        for ev in ("LoadGame", "Shutdown"):
            granted, live = self._after(ev)
            self.assertEqual((granted or {}).get("pad"), 23, ev)
            self.assertIsNone(live.get("pad"), ev)
            self.assertIs(flowdisplay.situation(live, [], False, "")["pad"], False, ev)
            self.assertIsNone(displaypad.page_pad(live)["pad"], ev)
        self.assertTrue({"LoadGame", "Shutdown"} <= set(pads.END))

    def test_surface_pad_does_not_switch_the_display(self):
        """18.12.2026: on the ground the approach leads - no LANDING PAD by itself; opened by
        hand, the page says who leads instead of "not known"."""
        pad = {"pad": 3, "station": "Demolition Unlimited", "type": "CraterOutpost", "ts": 1.0,
               "where": None, "surface": True}
        self.assertIs(flowdisplay.situation({"pad": pad}, [], False, "")["pad"], False)
        self.assertIs(flowdisplay.situation({"pad": dict(pad, surface=False)}, [], False, "")["pad"], True)
        got = displaypad.msg_lines(displaypad.page_pad({"pad": pad}))
        self.assertEqual([ln[1] for ln in got], ["Pad 3 · Demolition Unlimited · surface outpost",
                                                 "No fixed pad layout here - the approach leads (PLANET, overlay)"])
        from tests.test_i18n import german
        self.assertIn("No fixed pad layout here - the approach leads (PLANET, overlay)", german())
        js = (WEB / "views" / "padmap.js").read_text(encoding="utf-8")
        self.assertIn('t("No fixed pad layout here - the approach leads (PLANET, overlay)")', js)

    def test_situation_ignores_a_damaged_pad(self):
        for junk in ("junk", 7, [], {"pad": None}):
            self.assertIs(flowdisplay.situation({"pad": junk}, [], False, "")["pad"], False, junk)


class TestPadWording(unittest.TestCase):
    def test_one_german_term_per_carrier(self):
        """Review fix 3: the deck line names the carrier as the station type does ("Flottenträger")."""
        from tests.test_i18n import german
        de = german()
        self.assertIn(de["fleet carrier"], de["Fleet carrier deck"])
        self.assertIn(de["squadron carrier"], de["Squadron carrier deck"])
        for k in ("Fleet carrier deck", "Squadron carrier deck", "Colonisation ship deck"):
            self.assertNotRegex(de[k], r"Fleet Carrier|Squadron Carrier", k)

    def test_readmes(self):
        root = pathlib.Path(__file__).resolve().parent.parent.parent
        main = (root / "README.md").read_text(encoding="utf-8")
        sit = next(ln for ln in main.splitlines() if ln.startswith("  * **Situation pages:**"))
        self.assertIn("LANDING PAD", sit)
        self.assertIn("a pad", sit)
        fis = " ".join((root / "FIS" / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("`near` on `surface`, `pad` on `pad`", fis)


class TestPadLayout(unittest.TestCase):
    """Review fix 2: the picture takes the free height (flex, min-height 0), no fixed vh - the keys stay on a
    phone; the right column is kept only when there is a picture (not for an outpost)."""

    def _block(self):
        css = (WEB.parent / "css" / "fis.css").read_text(encoding="utf-8")
        return css[css.index("/* LANDING PAD (5.4.0)"):css.index("/* ENGINEERS")]

    def test_picture_takes_the_free_height(self):
        css = self._block()
        self.assertNotIn("vh", css)
        port = css[css.index("@media (orientation: portrait)"):]
        port = port[:port.index("\n}\n")]
        self.assertRegex(port, r"\.disp-pad-pic > svg \{[^}]*flex: 1 1 0;[^}]*min-height: 0;")
        self.assertRegex(css, r"\.disp-pad-pic \{[^}]*flex: 1 1 0;[^}]*min-height: 0;")

    def test_no_right_column_without_a_picture(self):
        css = self._block()
        self.assertRegex(css, r"\.disp-pad-pic\.disp-pad-map \{[^}]*padding-right: 62%")
        self.assertNotRegex(css, r"\.disp-pad-pic \{[^}]*padding-right")


# SHIP's B3 frame and the display page, run in node with a recording el()/frame()/SVG document:
# the pad picture as a tree of {el|svg, attributes, children}
PAD_RUN = r"""
import fs from "node:fs";
const [files, extra] = %s;
const stub = [
  "const N_ = (s) => s;",
  "const t = (s, v) => (v ? s.replace(/\\{(\\w+)\\}/g, (m, k) => (v[k] !== undefined && v[k] !== null ? String(v[k]) : m)) : s);",
  "const kids = (a) => a.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false).map((x) => (typeof x === 'object' ? x : { txt: String(x) }));",
  "const el = (tag, attrs, ...ch) => ({ el: tag, a: attrs || {}, k: kids(ch) });",
  "const frame = (title, sub, rows, opts) => ({ frame: title, sub, opts, k: kids([rows]) });",
  "const document = { createElementNS: (ns, tag) => ({ svg: tag, ns, a: {}, k: [], setAttribute(k, v) { this.a[k] = String(v); }, append(c) { this.k.push(c); } }) };",
].join(String.fromCharCode(10));
const src = stub + String.fromCharCode(10) + files.map((f) => fs.readFileSync(f, "utf8").replace(/^import .*$/gm, "")).join(String.fromCharCode(10))
  + String.fromCharCode(10) + extra;
const m = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
let raw = "";
process.stdin.on("data", (c) => { raw += c; });
process.stdin.on("end", () => { process.stdout.write(JSON.stringify(m.__run(JSON.parse(raw)))); });
"""
# SHIP before the shared module (5.4 HEAD cf6e7a5, ship.js padFrame/padClock/padDeck): the same
# cases gave this output - sha256 of its JSON, 15187 bytes
SHIP_GOLDEN = "f3c81791b0d06d9ac8e51ca663061af8eb424f31d31029a253567cead39f6d54"


def _node(files, extra, cases):
    r = subprocess.run(["node", "--input-type=module", "-e", PAD_RUN % json.dumps([[str(f) for f in files], extra])],
                       input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return r.stdout


class TestPadRenderer(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_ship_output_unchanged(self):
        """The refactor check: SHIP's B3 frame is the same tree as before the move to padmap.js."""
        out = _node([WEB / "views" / "padmap.js", WEB / "views" / "ship.js"],
                    # 19.12.2026: the frame names its source (src, sources.js - test_sources); the golden is
                    # the tree before that, so the key is taken out here and checked on its own
                    "export function __run(cs) { return cs.map((P) => { data = { pad: P }; const f = padFrame();"
                    " if (f && f.opts) { if (f.opts.src !== 'ship.pad') throw new Error('src ' + f.opts.src);"
                    " delete f.opts.src; } return f; }); }",
                    _cases())
        got = json.loads(out)
        self.assertEqual((got[0]["frame"], got[0]["sub"], got[0]["k"][0]["a"]["text"], got[0]["k"][1]["a"]["text"]),
                         ("LANDING PAD (experimental)", "Testa Port", "23", "11 o'clock, back"))
        self.assertEqual(got[-1], None)
        self.assertEqual(hashlib.sha256(out.encode("utf-8")).hexdigest(), SHIP_GOLDEN, out[:3000])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_display_page_is_ships_picture(self):
        """The display page shows the rows SHIP's frame shows (padRows, one renderer - ship.js builds its
        frame from it, test_one_renderer), with the station's name and type above; without a grant the
        sentence to request docking."""
        out = _node([WEB / "views" / "padmap.js", WEB / "views" / "display.js"],
                    "export function __run(cs) { return cs.map((P) => [P ? { k: padRows(P) } : null, "
                    "padPage({ id: 'pad', pad: P })]); }",
                    _cases())
        got = json.loads(out)
        for (ship, disp), c in zip(got, _cases()):
            if c is None:
                self.assertIsNone(ship)
                self.assertEqual(disp["a"]["text"], "No landing pad granted - request docking.")
                continue
            self.assertIn("disp-pad", disp["a"]["class"])
            head, rows = disp["k"][0], disp["k"][1]
            self.assertEqual(rows["k"], ship["k"], "the same rows as SHIP's frame (padRows)")
            words = [k["a"].get("text") for k in head["k"]]
            self.assertEqual(words[0], c["station"] or "")
        maps = [g[1]["k"][1]["a"]["class"] for g in got[:5]]
        self.assertEqual(maps, ["disp-pad-pic disp-pad-map"] * 3 + ["disp-pad-pic"] * 2,
                         "the right column only with a picture")
        heads = [[k["a"].get("text") for k in g[1]["k"][0]["k"]] for g in got[:4]]
        self.assertEqual(heads, [["Testa Port", "Orbis starport"], ["X1X-11X", "fleet carrier"],
                                 ["QZ2Q", "fleet carrier"], ["Nowhere Depot", "outpost"]])

    def test_one_renderer(self):
        """SHIP and the display import the pad picture from padmap.js; ship.js has no copy of it."""
        ship = (WEB / "views" / "ship.js").read_text(encoding="utf-8")
        disp = (WEB / "views" / "display.js").read_text(encoding="utf-8")
        pm = (WEB / "views" / "padmap.js").read_text(encoding="utf-8")
        for fn in ("function padClock(", "function padDeck(", "function svgOf(", "PAD_RING", "PAD_DEPTH =", "PAD_DECK ="):
            self.assertIn(fn, pm)
            self.assertNotIn(fn, ship, fn)
            self.assertNotIn(fn, disp, fn)
        self.assertIn('from "./padmap.js";', ship)
        self.assertIn("padRows(P)", ship, "SHIP's frame is built from padRows")
        self.assertIn('from "./padmap.js";', disp)
        self.assertIn('pad: N_("LANDING PAD")', disp)
        self.assertIn("function padPage(", disp)


if __name__ == "__main__":
    unittest.main()
