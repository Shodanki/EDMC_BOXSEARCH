# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Keep the screen awake (25.12.2026, user: "Chrome does not leave the screen on"): a tablet in the
home network gets no wake lock (http), so a small silent picture stream keeps its screen on."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

SHIM = r"""
export const log = [];
export function world({ native = false, stream = true, blocked = 0 }) {
  const on = {}, body = [];
  const video = () => ({ attrs: {}, style: {}, setAttribute(k, v) { this.attrs[k] = v; },
    async play() { if (blocked-- > 0) throw new Error("gesture needed"); log.push("play"); this.on = true; },
    pause() { this.on = false; log.push("pause"); }, remove() { body.splice(body.indexOf(this), 1); log.push("gone"); } });
  const canvas = () => { const c = { getContext: () => ({ fillRect() { log.push("frame"); } }) };
    if (stream) c.captureStream = () => ({ getTracks: () => [{ stop() { log.push("stop"); } }] });
    return c; };
  globalThis.document = { createElement: (n) => n === "video" ? video() : canvas(), body: { append: (v) => body.push(v) },
    addEventListener: (n, f) => { on[n] = f; }, removeEventListener: (n) => { delete on[n]; } };
  const lock = { released: false, async release() { this.released = true; log.push("release"); } };
  Object.defineProperty(globalThis, "navigator", { configurable: true,
    value: native ? { wakeLock: { async request(k) { log.push("lock " + k); lock.released = false; return lock; } } } : {} });
  globalThis.setInterval = () => { log.push("timer"); return 7; };
  globalThis.clearInterval = () => log.push("timer off");
  return { body, lock, on, tap: async () => { if (on.pointerdown) on.pointerdown(); await new Promise((r) => setTimeout(r, 5)); } };
}
"""


def _read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


@unittest.skipUnless(shutil.which("node"), "Node.js not installed")
class TestKeepAwake(unittest.TestCase):
    def _run(self, body):
        with tempfile.TemporaryDirectory() as d:
            for name, text in (("shim.mjs", SHIM), ("i18n.js", "export const t = (s) => s;\n"),
                               ("package.json", '{"type": "module"}'), ("keepawake.js", _read("js", "keepawake.js")),
                               ("run.mjs", 'import { world, log } from "./shim.mjs";\n'
                                           'import * as awake from "./keepawake.js";\n' + body)):
                with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                    fh.write(text)
            r = subprocess.run(["node", os.path.join(d, "run.mjs")], capture_output=True, text=True, encoding="utf-8",
                               timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            return json.loads(r.stdout)

    def test_home_network_plays_a_silent_stream(self):
        got = self._run("""const w = world({});
await awake.set(true); await awake.set(true);
const v = w.body[0], n = w.body.length;
const at = { n, muted: v.muted, inline: v.playsInline, on: v.on, stream: !!v.srcObject, note: awake.why() };
await awake.set(false);
console.log(JSON.stringify({ at, left: w.body.length, log }));""")
        self.assertEqual(got["at"], {"n": 1, "muted": True, "inline": True, "on": True, "stream": True, "note": ""})
        self.assertEqual(got["left"], 0, "switched off: nothing stays behind")
        for word in ("frame", "timer", "pause", "stop", "timer off", "gone"):
            self.assertIn(word, got["log"])
        self.assertEqual(got["log"].count("timer"), 1, "asked twice, one stream")

    def test_a_blocked_start_waits_for_a_tap(self):
        got = self._run("""const w = world({ blocked: 1 });
await awake.set(true);
const before = [awake.why(), !!w.on.pointerdown];
await w.tap();
console.log(JSON.stringify({ before, after: [awake.why(), !!w.on.pointerdown, w.body[0].on] }));""")
        self.assertEqual(got["before"], ["Tap the display once - then the screen stays awake.", True])
        self.assertEqual(got["after"], ["", False, True])

    def test_this_pc_takes_the_wake_lock(self):
        got = self._run("""const w = world({ native: true });
await awake.set(true); await awake.set(true);
const once = [...log]; w.lock.released = true;      // the browser lets go of it while the page is hidden
await awake.set(true); const again = log.length;
await awake.set(false);
console.log(JSON.stringify({ once, again, end: log, body: w.body.length }));""")
        self.assertEqual(got["once"], ["lock screen"])
        self.assertEqual(got["again"], 2)
        self.assertEqual(got["end"][-1], "release")
        self.assertEqual(got["body"], 0, "no stream where the lock works")

    def test_switched_off_while_the_lock_is_on_its_way(self):
        got = self._run("""const w = world({ native: true });
const p = awake.set(true); await awake.set(false); await p;
console.log(JSON.stringify([w.lock.released, log]));""")
        self.assertEqual(got, [True, ["lock screen", "release"]])

    def test_a_browser_that_can_do_neither_says_so(self):
        got = self._run("""const w = world({ stream: false });
await awake.set(true);
console.log(JSON.stringify([awake.why(), w.body.length]));""")
        self.assertEqual(got, ["The browser did not keep the screen awake.", 0])


class TestDisplayUsesIt(unittest.TestCase):
    def test_the_option_no_longer_asks_for_https(self):
        js = _read("js", "views", "display.js")
        self.assertIn('import * as keepawake from "../keepawake.js";', js)
        self.assertNotIn("isSecureContext", js)
        self.assertNotIn("wakeLock", js)

    def test_the_stream_is_out_of_the_way_but_on_the_page(self):
        css = _read("css", "fis.css")
        rule = css[css.index(".keep-awake {"):].split("}")[0]
        self.assertIn("pointer-events: none", rule)
        for word in ("display: none", "visibility: hidden"):
            self.assertNotIn(word, rule, "a hidden video does not count as playing")


if __name__ == "__main__":
    unittest.main()
