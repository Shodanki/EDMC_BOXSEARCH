# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The page section of the target build (5.4, TARGET BUILD T8): source checks, like
test_returnpoints.TestPage - writes carry the settings header, the size is checked before
anything is sent, the Coriolis link only opens in the browser, every text has German."""

import glob
import json
import os
import re
import unittest

from tests import test_i18n

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
SECTION = os.path.join("js", "views", "targetbuild.js")


def _read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


def _texts(js):
    """Every literal text given to t(...) or N_(...) in a script."""
    keys = [json.loads('"%s"' % m.group(1)) for m in test_i18n._CALL.finditer(js)]
    for m in test_i18n._TERN.finditer(js):
        keys += [json.loads('"%s"' % m.group(1)), json.loads('"%s"' % m.group(2))]
    return keys


class TestTargetBuildPage(unittest.TestCase):
    def test_posts_carry_the_settings_header(self):
        js = _read(SECTION)
        self.assertNotIn("fetch(", js, "writes go through postJSON (the settings header), never fetch")
        self.assertIn('postJSON("/api/targetbuild"', js)
        self.assertIn('postJSON("/api/targetbuild/remove"', js)
        self.assertRegex(_read("js", "api.js"), r"export async function postJSON[\s\S]{0,400}X-FIS-Settings")
        self.assertRegex(_read("js", "api.js"), r"e\.data\s*=", "the error body travels on the Error as e.data")

    def test_size_checked_before_sending(self):
        js = _read(SECTION)
        self.assertIn("524288", js)
        self.assertIn("new Blob([", js)
        self.assertLess(js.index("524288"), js.index('postJSON("/api/targetbuild"'),
                        "the 512 KB check comes before the first send")

    def test_link_opens_in_browser_only(self):
        js = _read(SECTION)
        self.assertIn('rel: "noopener noreferrer"', js)
        self.assertIn('target: "_blank"', js)
        self.assertIn('startsWith("https://coriolis.io/")', js, "only the export's own Coriolis link")
        for word in ("inara", "spansh", "edsy.org/#"):
            self.assertNotIn(word, js.lower(), word)
        self.assertNotIn("innerHTML", js)
        self.assertNotRegex(js, r'\bhtml:\s', "DOM only through el() text, never markup built from data")

    def test_german(self):
        de = test_i18n.german()
        js = _read(SECTION) + _read("js", "views", "engineers.js")
        missing = [k for k in _texts(js) if k not in de]
        self.assertEqual(missing, [], "missing German entries:\n" + "\n".join(missing))
        keys = _texts(_read(SECTION))
        for en, de_text in (("Paste Coriolis export", "Coriolis-Export einfügen"),
                            ("estimate, without guarantee", "Schätzung, ohne Gewähr"),
                            ("not matched", "nicht zugeordnet"),
                            ("not checkable - compare yourself", "nicht prüfbar - vergleiche selbst"),
                            ("Saved target could not be read - paste it again or remove it",
                             "Gespeichertes Ziel nicht lesbar - füge es neu ein oder entferne es")):
            self.assertIn(en, keys)
            self.assertEqual(de.get(en), de_text)

    def test_wording_rulings(self):
        js = _read(SECTION)
        self.assertNotIn("does not exist", js)
        self.assertIn("from {n} rolls", js)
        self.assertIn("not known - look up in Coriolis/EDSY", js)
        self.assertIn("This export is for a {a}; you fly a {b}.", js)

    def test_plan_the_trip_and_engineers_view(self):
        js = _read(SECTION)
        self.assertIn('sessionStorage.setItem("fis.eng.target", "1")', js)
        self.assertIn('location.hash = "#engineers"', js)
        eng = _read("js", "views", "engineers.js")
        self.assertIn('sessionStorage.getItem("fis.eng.target") === "1"', eng)
        self.assertIn("/api/engineers?target=1", eng)
        self.assertIn("function legRows(", eng)
        self.assertGreaterEqual(eng.count("legRows(trip"), 2, "tripFrame and the target frame share the legs")

    def test_mounted_in_equipment(self):
        """T9 (user ruling): the section lives in CARRIER > EQUIPMENT only, also without a storage list."""
        eq = _read("js", "views", "equipment.js")
        self.assertIn('from "./targetbuild.js"', eq)
        self.assertGreaterEqual(eq.count("targetBuildSection()"), 2, "below the list and below the empty frame")
        self.assertIsNone(re.search(r"equip", _read("js", "views", "ship.js")), "no SHIP sub-tab")
        for path in glob.glob(os.path.join(WEB, "js", "**", "*.js"), recursive=True):
            if path.endswith(("targetbuild.js", "equipment.js")):
                continue
            with open(path, encoding="utf-8") as fh:
                self.assertIsNone(re.search(r"targetbuild\.js", fh.read()), path)

    def test_second_review_fixes(self):
        js = _read(SECTION)
        self.assertIn("The target build could not be loaded.", _texts(js), "a failed first fetch does not stay on loading")
        self.assertRegex(js, r"failed = true; return !!data")
        self.assertIn("FRESH_MS", js, "EQUIPMENT filter clicks do not fetch again within seconds")
        self.assertIn("if (!box.childNodes.length) draw();", js)
        self.assertRegex(js, r"if \(!pasting\) problem = \"\"", "a failed write's message goes with the next answer")
        self.assertIn("e.blueprint_name", js)
        self.assertIn("e.exp_name", js)

    def test_readme_bullet(self):
        with open(os.path.join(os.path.dirname(WEB), "..", "README.md"), encoding="utf-8") as fh:
            md = fh.read()
        sec = md[md.index("## What changed in 5.4"):]
        self.assertIn("**TARGET BUILD (FIS):**", sec)
        self.assertIn("FIS/target_builds.json", sec)
        self.assertIn("CARRIER \u203a EQUIPMENT", sec)

    def test_review_minors(self):
        js = _read(SECTION)
        self.assertIn('sessionStorage.removeItem("fis.eng.target")', js, "no target: ENGINEERS drops the visits frame")
        self.assertIn("target_unreadable", js)
        self.assertIn("Saved target could not be read - paste it again or remove it", _texts(js))
        self.assertIn("lastJSON", js, "an unchanged answer does not rebuild the paste box")
        rm = js[js.index("async function removeTarget"):js.index("// ---- compare")]
        self.assertNotIn("pasting = true", rm, "a failed remove does not open the paste box")
        mat = js[js.index("function matRow"):js.index("function foundText")]
        self.assertRegex(mat, r"unknown \|\| .*\? \"–\"|unknown \? \"–\"", "an unmatched material shows no need")
        self.assertIn("!unknown && m.samples", mat, "and no 'from N rolls'")


if __name__ == "__main__":
    unittest.main()
