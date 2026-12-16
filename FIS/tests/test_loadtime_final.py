# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time, final review (5.4).

* STATISTICS while stale: the answer names the cached part it stands on
  (``stale_base``); the page draws a stale answer on the same part only
  once and never redraws under an open list or a field being typed in
  (Node), so the "Growth over" list and the TRIP REPORT dates stay usable.
* ``FIS/stats_last.json`` is named where the rule book and the README list
  the files the FIS writes and an update never overwrites.
* The EDDiscovery archive switched to another file while the old one is
  still read: the new read starts when the old one ends, and ``loaded`` is
  set without any page asking (the 16 archive pages stopped at "Reading
  your journals").
* NEXT HOP while the journals are read: no ONE-WAY? (dead end) and, for a
  ship without a fuel scoop, no refuel stop from the half-read archive -
  ``"archive": "loading"`` as BRIEFING; the cockpit display's refuel point
  likewise; afterwards the answer of the code before."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from fis import flowdisplay, nexthop
from fis.fleet import Archive

from tests.test_loadtime_f2 import _EddStub, write_journal
from tests.test_loadtime_f6 import JOURNAL, JUMP, _line, append
from tests.test_loadtime_f7 import _F7App, _Live, ask
from tests.test_loadtime_f9 import _Held, _Server, strip

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class StaleBaseTest(_F7App):
    def test_fresh_answer_has_no_mark(self):
        self.assertNotIn("stale_base", ask(self.app))

    def test_same_part_same_name_new_part_new_name(self):
        """Stale twice on one cached part: one name; stale on the next part
        (rebuilt, then a new jump): another name."""
        append(self.tmp, JOURNAL, JUMP)
        self.app.archive.refresh(force=True)
        self.gated_builds()
        first, second = ask(self.app), ask(self.app)
        self.assertIs(first["stale"], True)
        self.assertRegex(first["stale_base"], r"^[0-9a-f]{12}$")
        self.assertEqual(first["stale_base"], second["stale_base"])
        self.wait_started()
        self.gate.set()
        self.wait_rebuilt()
        self.assertNotIn("stale_base", ask(self.app))
        append(self.tmp, JOURNAL, _line("2026-11-20T10:05:00Z", "FSDJump", StarSystem="F6 Hop 2", SystemAddress=9601,
                                        StarPos=[2.0, 2.0, 3.0], JumpDist=1.0, FuelUsed=1.0, FuelLevel=19.0))
        self.app.archive.refresh(force=True)
        third = ask(self.app)
        self.assertIs(third["stale"], True)
        self.assertRegex(third["stale_base"], r"^[0-9a-f]{12}$")
        self.assertNotEqual(third["stale_base"], first["stale_base"])
        self.gate.set()
        self.wait_rebuilt()

    def test_other_part_in_the_cache_no_name(self):
        """The cache moved on since the hit: no name, the page draws as before."""
        with self.app._cache_lock:
            sig, base = self.app._cache["statistics:None"]
        self.assertRegex(self.app.statistics_base("statistics:None", base), r"^[0-9a-f]{12}$")
        self.assertIsNone(self.app.statistics_base("statistics:None", dict(base)))
        self.assertIsNone(self.app.statistics_base("statistics:nothing", base))
        self.assertNotEqual(self.app.statistics_base("statistics:None", base),
                            self.app.statistics_base("statistics:30", self.app._cache["statistics:30"][1]))


_STATS_RUN = r"""
import fs from "fs";
const stubs = `
const getJSON = async () => globalThis.NEXT.shift(), postJSON = async () => ({});
const archivePending = (d) => !!(d && d.pending === true), archiveRetry = (k, fn) => globalThis.RETRIES.push(k);
const el = () => ({}), frame = () => ({ querySelector: () => ({ append() {} }) }), helpText = () => ({}), fmt = String, hbar = () => ({}), journalsWait = () => ({}), meter = () => ({});
const staleMark = () => null, withPopout = (x) => x;
const staleWaits = (d) => !!(d && d.stale === true && d.rebuild_failed !== true);
const staleRetryMs = (d) => (staleWaits(d) ? 4000 : d && d.stale === true && d.rebuild_failed === true ? 30000 : 0);
const t = (s) => s, N_ = (s) => s, lang = () => "en", locale = () => "en";
const carrierMoneyRows = () => [], colonyFrame = () => null, forgetColony = () => {}, cmdr = {};
`;
globalThis.localStorage = { getItem: (k) => (k === "fis.stat.sub" ? "learning" : null), setItem() {} };
globalThis.document = { activeElement: null };
globalThis.RETRIES = [];
const code = stubs + fs.readFileSync(process.argv[2], "utf8").replace(/^import .*;$/gm, "");
fs.writeFileSync(process.argv[3], code);
const st = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
let drawn = 0;
const inside = new Set();
const root = { classList: { add() {} }, isConnected: true, closest: () => ({ hidden: false }),
  replaceChildren() { drawn++; }, append() {}, contains: (n) => inside.has(n) };
st.mount(root);
const focus = (tag) => { if (!tag) { document.activeElement = null; return; }
  const n = { tagName: tag }; inside.add(n); document.activeElement = n; };
const stale = (base, more) => Object.assign({ ts: 1, first_ts: 1, stale: true, stale_base: base, n: Math.random() }, more || {});
const out = [];
const step = async (label, answer, reason) => {
  globalThis.NEXT = [answer]; globalThis.RETRIES = [];
  await st.update(null, reason || "data");
  out.push([label, drawn, globalThis.RETRIES.includes("statistics-stale"), st.waitsForRebuild()]);
};
await step("show", stale("b1"), "show");
await step("same part", stale("b1"));
await step("same part again", stale("b1"));
await step("new part", stale("b2"));
await step("rebuild failed", stale("b2", { rebuild_failed: true }));
await step("fresh", { ts: 1, first_ts: 1 });
await step("stale, no name", stale(undefined));
await step("stale, no name again", stale(undefined));
await step("saved while loading", stale("saved:loading", { saved: true }));
await step("saved, journals read", stale("saved", { saved: true }));
focus("SELECT");
await step("list open, new part", stale("b3"));
await step("list open, fresh", { ts: 1, first_ts: 1 });
await step("list open, new days", stale("b4"), "days");
focus("INPUT");
await step("date field, fresh", { ts: 1, first_ts: 1 });
focus("BUTTON");
await step("sub-tab button, fresh", { ts: 1, first_ts: 1 });
const outside = { tagName: "INPUT" }; document.activeElement = outside;
await step("field elsewhere, new part", stale("b5"));
focus(null);
await step("no focus, same part", stale("b5"));
await step("show, same part", stale("b5"), "show");
focus("SELECT");
await step("list open, part b6", stale("b6"));
focus(null);
await step("list closed, b6 again", stale("b6"));
await step("b6 once more", stale("b6"));
focus("INPUT");
await step("field, saved while loading", stale("saved:loading", { saved: true }));
await step("field, saved", stale("saved", { saved: true }));
focus(null);
await step("field left, saved again", stale("saved", { saved: true }));
console.log(JSON.stringify(out));
"""


class StatisticsViewTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_redraw_only_for_new_numbers(self):
        """statistics.update under Node: [label, pages drawn so far, asked
        again, waits for the rebuild] per answer."""
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "run.mjs")
            mod = os.path.join(WEB, "js", "views", "_final_test_statistics.mjs")
            with open(run, "w", encoding="utf-8") as fh:
                fh.write(_STATS_RUN)
            try:
                res = subprocess.run([shutil.which("node"), run, os.path.join(WEB, "js", "views", "statistics.js"), mod],
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
            finally:
                if os.path.exists(mod):
                    os.remove(mod)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(got, [
            ["show", 1, True, True],                       # drawn; asks again while stale (as before)
            ["same part", 1, True, True],                  # kept, not drawn, asks again
            ["same part again", 1, True, True],
            ["new part", 2, True, True],                   # new numbers: drawn
            ["rebuild failed", 3, True, False],            # the "could not update" mark is drawn, asked again every 30 s
            ["fresh", 4, False, False],
            ["stale, no name", 5, True, True],             # without a name: drawn as before
            ["stale, no name again", 6, True, True],
            ["saved while loading", 7, True, True],
            ["saved, journals read", 8, True, True],       # the live parts of now
            ["list open, new part", 8, True, True],        # never under an open list ...
            ["list open, fresh", 8, True, False],          # ... asked again, drawn once it is closed
            ["list open, new days", 9, True, True],        # the list's own choice is drawn at once
            ["date field, fresh", 9, True, False],
            ["sub-tab button, fresh", 10, False, False],   # a button is no field
            ["field elsewhere, new part", 11, True, True],
            ["no focus, same part", 11, True, True],
            ["show, same part", 12, True, True],           # opening the page always draws
            ["list open, part b6", 12, True, True],        # fetched, not drawn
            ["list closed, b6 again", 13, True, True],     # compared with the numbers on screen (b5): drawn
            ["b6 once more", 13, True, True],
            ["field, saved while loading", 13, True, True],
            ["field, saved", 13, True, True],
            ["field left, saved again", 14, True, True],   # on screen still b6: drawn
        ])


class EddMovedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-final-edd-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_journal(self.tmp)
        self.ar = Archive(self.tmp)
        self.calls = []
        self.ar.on_loaded = lambda: self.calls.append(1)
        stub = _EddStub()
        got = stub.patches[0].kwargs["return_value"]
        self.gate, self.read = threading.Event(), []

        def read(path, *a, **k):
            self.read.append(path)
            if path == "old.sqlite":
                assert self.gate.wait(30), "the gate was never opened"
            return got
        for p in (mock.patch("fis.eddarchive.read", side_effect=read),
                  mock.patch("fis.eddarchive.signature", return_value=("sig",))):
            p.start()
            self.addCleanup(p.stop)

    def wait_reading(self, n):
        for _ in range(3000):
            if len(self.read) >= n:
                return
            threading.Event().wait(0.01)
        self.fail("the read did not start")

    def test_moved_during_the_read(self):
        self.ar.use_edd("old.sqlite")                 # its read starts, held
        self.wait_reading(1)
        self.ar.refresh(force=True)                   # the journals are read
        self.ar.use_edd("new.sqlite")                 # turned away: the old read is still busy
        self.assertEqual(self.ar.edd_state["state"], "waiting")
        self.assertFalse(self.ar.loaded.is_set())
        self.gate.set()                               # the old read ends - nothing else is asked
        self.assertTrue(self.ar.loaded.wait(30), "loaded never set")
        self.assertEqual(self.read, ["old.sqlite", "new.sqlite"])
        self.assertEqual(self.ar.edd_state["state"], "ready")
        self.assertEqual(self.ar.edd_state["path"], "new.sqlite")
        self.assertEqual(self.calls, [1])

    def test_switched_off_during_the_read(self):
        self.ar.use_edd("old.sqlite")
        self.wait_reading(1)
        self.ar.refresh(force=True)
        self.ar.use_edd(None)                         # settled at once (as before)
        self.assertTrue(self.ar.loaded.is_set())
        self.gate.set()
        for _ in range(3000):
            if not self.ar._edd_busy:
                break
            threading.Event().wait(0.01)
        self.assertFalse(self.ar._edd_busy)
        self.assertEqual(self.read, ["old.sqlite"], "no read after switching off")
        self.assertEqual(self.ar.edd_state, {"state": "off"})
        self.assertEqual(self.calls, [1])


def _old_nexthop(app):
    """``Handler._get_nexthop`` before the final review, verbatim."""
    h = _Live(app)
    live = app.live_state()
    evs, fav = h._no_scoop_inputs(live)
    out = nexthop.build_nexthop(app.db, live, evs, fav, since=app._learn_marks().get("exist"),
                                marked=app.permit_marked())
    out["dead_end"] = h._dead_end(live)
    return json.loads(json.dumps(out))


class NextHopLoadingTest(unittest.TestCase):
    def setUp(self):
        self.s = _Server()
        self.addCleanup(self.s.close)

    def test_loading_then_the_old_answer(self):
        # one wall clock for both answers: an "x min ago" or a day window must not cross a boundary
        # between them (the comparison stays strict); monotonic time and the waits run on
        clock = mock.patch("time.time", return_value=time.time())
        clock.start()
        self.addCleanup(clock.stop)
        app = self.s.app
        held = _Held(app.archive)
        try:
            code, out = self.s.get("/api/nexthop")
            old = _old_nexthop(app)
        finally:
            held.done()
        self.assertEqual(code, 200)
        self.assertEqual(out["archive"], "loading")
        self.assertIsNone(out["dead_end"])
        self.assertIsNotNone(old["dead_end"], "the old code answered ONE-WAY? from 0 events")
        core = {k: v for k, v in out.items() if k not in ("archive", "dead_end")}
        self.assertEqual(strip(core), strip({k: v for k, v in old.items() if k != "dead_end"}), "the core as before")
        self.assertTrue(app.archive.loaded.wait(10))
        code, out = self.s.get("/api/nexthop")
        self.assertNotIn("archive", out)
        self.assertIsNotNone(out["dead_end"])
        self.assertEqual(strip(out), strip(_old_nexthop(app)))

    def scoop(self, scoop):
        p = mock.patch.object(self.s.app.model, "_fuel_state", return_value=types.SimpleNamespace(scoop=scoop))
        p.start()
        self.addCleanup(p.stop)
        self.calls = []

        def build(db, live, evs=None, fav=None, **k):
            self.calls.append((evs, fav))
            return {"rows": [], "total": 0, "fuel_stop": {"name": "Stop", "dist": 3.0}}
        p = mock.patch("fis.nexthop.build_nexthop", side_effect=build)
        p.start()
        self.addCleanup(p.stop)

    def test_no_refuel_stop_without_a_scoop_while_loading(self):
        self.scoop(False)
        held = _Held(self.s.app.archive)
        try:
            out = self.s.get("/api/nexthop")[1]
        finally:
            held.done()
        self.assertIsNone(out["fuel_stop"], "no station or carrier from 0 events")
        self.assertEqual(self.calls, [(None, None)], "the archive is not read")
        self.assertTrue(self.s.app.archive.loaded.wait(10))
        out = self.s.get("/api/nexthop")[1]
        self.assertEqual(out["fuel_stop"], {"name": "Stop", "dist": 3.0})
        self.assertIsInstance(self.calls[-1][0], list)
        self.assertTrue(self.calls[-1][0], "the archive's events once loaded")

    def test_scoop_star_stop_stays_while_loading(self):
        """A ship with a fuel scoop: its scoop star comes from the database."""
        self.scoop(None)
        held = _Held(self.s.app.archive)
        try:
            out = self.s.get("/api/nexthop")[1]
        finally:
            held.done()
        self.assertEqual(out["fuel_stop"], {"name": "Stop", "dist": 3.0})
        self.assertEqual(out["archive"], "loading")


class DisplayRefuelTest(unittest.TestCase):
    def test_no_refuel_point_while_loading(self):
        app = types.SimpleNamespace(db=None, fuel_favourites=lambda: None)
        live = {"system": {"pos": [0.0, 0.0, 0.0]}}
        fs = {"refuel": {"near": []}}
        with mock.patch("fis.fuelsafety.fuel_safety", return_value=fs) as fsafe:
            with mock.patch.object(flowdisplay, "_loading", return_value=True):
                self.assertIsNone(flowdisplay._refuel(app, live, []))
            self.assertEqual(fsafe.call_count, 0)
            with mock.patch.object(flowdisplay, "_loading", return_value=False):
                self.assertIs(flowdisplay._refuel(app, live, []), False, "loaded: searched, none in reach (as before)")
            self.assertEqual(fsafe.call_count, 1)


class GalaxyHopViewTest(unittest.TestCase):
    def test_hop_box_says_reading(self):
        with open(os.path.join(WEB, "js", "views", "galaxy.js"), encoding="utf-8") as fh:
            s = fh.read()
        frame = s[s.index("function hopFrame()"):s.index("// BZ1 (5.2.0)")]
        self.assertIn("if (archiveLoading(hop)) fuel.push(journalsLine());", frame)
        self.assertIn("archiveLoading(data) || archiveLoading(hop)", s, "asked again until loaded")


class UserFileDocsTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
            return fh.read()

    def test_rule_book_lists_it(self):
        s = self.read("CONTRIBUTING.md")
        block = s[s.index("The user's data is never overwritten by an update"):s.index("## 8.")]
        for name in ("`return_points.json`", "`stats_last.json`"):
            self.assertIn(name, block)

    def test_readme_keep_list_names_it(self):
        s = self.read("README.md")
        i = s.index("Keep\n`FIS/fis.ini`")
        block = s[i:s.index("\n\n", i)]
        for name in ("`FIS/return_points.json`", "`FIS/stats_last.json`"):
            self.assertIn(name, block)
        self.assertIn("STATISTICS numbers", block)


if __name__ == "__main__":
    unittest.main()
