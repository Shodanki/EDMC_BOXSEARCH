# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""19.12.2026 (user: say in the FIS what is live and what only follows events, and which): every
block that names a source has one in web/js/sources.js, every page and every cockpit display page
has its line, and the gaps the review found stay closed - the hull says how old it is whatever wrote
it, SHIP's "live" says when Status.json last changed, CMDR STATUS no longer claims "now"."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
KINDS = {"live", "events", "journal", "db", "file", "capi", "note"}


def _read(*rel):
    with open(os.path.join(WEB, *rel), encoding="utf-8") as fh:
        return fh.read()


def _table(src, name):
    """The entries of `export const NAME = { key: { ... }, ... };` in sources.js: {key: entry text}."""
    start = src.index("export const %s = {" % name)
    body = src[start:src.index("\n};", start)]
    out = {}
    # an entry may run over several lines: take everything up to the next key
    keys = [(m.start(), m.group(1)) for m in re.finditer(r'^\s{2}"?([\w.]+)"?: \{', body, re.M)]
    for i, (pos, key) in enumerate(keys):
        end = keys[i + 1][0] if i + 1 < len(keys) else len(body)
        out[key] = body[pos:end]
    return out


class SourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = _read("js", "sources.js")
        cls.blocks = _table(cls.src, "SOURCES")
        cls.views = _table(cls.src, "VIEW_SOURCES")
        cls.pages = _table(cls.src, "PAGE_SOURCES")

    def test_every_named_block_has_an_entry(self):
        used = set()
        for name in os.listdir(os.path.join(WEB, "js", "views")):
            if name.endswith(".js"):
                used |= set(re.findall(r'\bsrc: "([\w.]+)"', _read("js", "views", name)))
        self.assertGreater(len(used), 25)
        self.assertEqual(sorted(used - set(self.blocks)), [])
        self.assertEqual(sorted(set(self.blocks) - used - {"bar.system", "bar.fuel", "bar.target", "bar.focus",
                                                           "bar.combat"}), [], "entries nobody uses")

    def test_entries_use_known_kinds_only(self):
        for table in (self.blocks, self.views, self.pages):
            for key, body in table.items():
                kinds = set(re.findall(r"\b(\w+):", body.split("{", 1)[1]))
                self.assertTrue(kinds, key)
                self.assertLessEqual(kinds, KINDS, key)
                self.assertTrue(kinds - {"note"}, key + ": a source, not only a note")

    def test_every_page_and_display_page_has_its_line(self):
        views = set(re.findall(r'<section id="view-(\w+)"', _read("index.html"))) - {"settings", "display"}
        self.assertEqual(sorted(views - set(self.views)), [])
        disp = _read("js", "views", "display.js")
        titles = disp[disp.index("const PAGE_TITLE = {"):]
        titles = set(re.findall(r"(\w+): N_\(", titles[:titles.index("};")]))
        self.assertEqual(sorted(titles - set(self.pages)), [])
        self.assertIn("srcLine(id)", disp)

    def test_hull_never_called_live(self):
        """the hull comes from events only: its entries say so, and none of them claims Status.json"""
        for table, key in ((self.blocks, "ship.status"), (self.blocks, "ship.report"), (self.pages, "nn"),
                           (self.pages, "lamps"), (self.views, "ship")):
            self.assertIn("HULL_NOTE", table[key], key)
        self.assertIn("The hull is never live", self.src)

    def test_hull_age_whatever_wrote_it(self):
        ship = _read("js", "views", "ship.js")
        body = ship[ship.index("function hullAge(s)"):]
        body = body[:body.index("\n}\n")]
        for src in ('"loadout"', '"damage"', '"repair"'):
            self.assertIn("s.hull_src === " + src, body)

    def test_ship_live_says_when_status_changed(self):
        ship = _read("js", "views", "ship.js")
        self.assertIn('t("Status.json live · last change {t}"', ship)
        self.assertIn("data.status_ts", ship)

    def test_cmdr_status_not_now(self):
        cmdr = _read("js", "views", "cmdrstatus.js")
        self.assertNotIn('frame(t("CMDR STATUS"), t("now")', cmdr)
        self.assertIn('t("as of opening")', cmdr)

    def test_ui_has_no_import_but_i18n(self):
        """the node tests load ui.js alone, with only its i18n import replaced"""
        imports = re.findall(r"^import .*$", _read("js", "ui.js"), re.M)
        self.assertEqual(len(imports), 1, imports)
        self.assertIn("i18n.js", imports[0])
        self.assertIn("setSrcMaker(srcParts);", self.src)


if __name__ == "__main__":
    unittest.main()
