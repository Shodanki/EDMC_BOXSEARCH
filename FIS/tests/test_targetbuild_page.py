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
                            ("not checkable - compare yourself", "nicht prüfbar - vergleiche selbst")):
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

    def test_not_mounted_yet(self):
        """Deleted in Task 9: no other script imports the section."""
        for path in glob.glob(os.path.join(WEB, "js", "**", "*.js"), recursive=True):
            if path.endswith("targetbuild.js"):
                continue
            with open(path, encoding="utf-8") as fh:
                self.assertIsNone(re.search(r"targetbuild\.js", fh.read()), path)


if __name__ == "__main__":
    unittest.main()
