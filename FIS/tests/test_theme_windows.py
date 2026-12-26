# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""A theme picked in one FIS window reaches the other open ones.

User 26.12.2026: after a change back to the standard theme a page was not
loaded again. The window with the picker reloads itself (app.js); every other
window of the same browser - the cockpit displays above all, which have no
picker - kept the old theme until someone reloaded it by hand. theme-boot.js
now listens for the browser's "storage" event, which only the OTHER windows get.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "theme-boot.js")
_NODE = shutil.which("node")

_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const [file, store, change] = [process.argv[1], JSON.parse(process.argv[2]), JSON.parse(process.argv[3])];
const heard = {}; let reloads = 0;
const win = { addEventListener: (n, f) => { heard[n] = f; } };
const root = { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, style: { setProperty() {} } };
vm.runInNewContext(fs.readFileSync(file, "utf8"), {
  window: win, document: { documentElement: root }, location: { reload: () => { reloads++; } },
  localStorage: { getItem: (k) => (k in store ? store[k] : null) },
  parseInt, isNaN });
Object.assign(store, change.set || {});
for (const k of change.del || []) delete store[k];
if (heard.storage) heard.storage({ key: change.key });
console.log(JSON.stringify({ theme: root.attrs["data-theme"], listens: !!heard.storage, reloads }));
"""


@unittest.skipUnless(_NODE, "node is not installed")
class TestThemeReachesEveryWindow(unittest.TestCase):
    def run_boot(self, store, **change):
        out = subprocess.run([_NODE, "-e", _HARNESS, _JS, json.dumps(store), json.dumps(change)],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_back_to_standard_reloads_the_other_window(self):
        r = self.run_boot({"fis.theme": "station"}, key="fis.theme", set={"fis.theme": "standard"})
        self.assertEqual((r["theme"], r["reloads"]), ("station", 1))

    def test_every_other_theme_too(self):
        for theme in ("console", "bridge", "industrial", "station", "next"):
            with self.subTest(theme=theme):
                r = self.run_boot({}, key="fis.theme", set={"fis.theme": theme})
                self.assertEqual((r["theme"], r["reloads"]), ("standard", 1))

    def test_storage_emptied_means_standard(self):
        r = self.run_boot({"fis.theme": "bridge"}, key=None, **{"del": ["fis.theme"]})
        self.assertEqual(r["reloads"], 1)

    def test_a_window_that_already_looks_so_stays(self):
        """No reload without a visible change: other settings, the same theme, an unknown name."""
        r = self.run_boot({"fis.theme": "bridge"}, key="fis.motion", set={"fis.motion": "0"})
        self.assertTrue(r["listens"])
        self.assertEqual(r["reloads"], 0)
        self.assertEqual(self.run_boot({}, key="fis.theme", set={"fis.theme": "standard"})["reloads"], 0)
        self.assertEqual(self.run_boot({}, key="fis.theme", set={"fis.theme": "nonsense"})["reloads"], 0)

    def test_the_accent_counts_only_in_next(self):
        accent = {"fis.accent": "#112233"}
        self.assertEqual(self.run_boot({"fis.theme": "next"}, key="fis.accent", set=accent)["reloads"], 1)
        self.assertEqual(self.run_boot({"fis.theme": "bridge"}, key="fis.accent", set=accent)["reloads"], 0)


if __name__ == "__main__":
    unittest.main()
