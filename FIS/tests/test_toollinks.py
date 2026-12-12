# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Z5 (5.3): the "works well with" links at the foot of TRADE, MATERIALS,
COLONISATION and SYSTEM are plain links - fixed https addresses without any
parameter (no name, no position), opened in a new tab without referrer or
opener, nothing loaded before a click."""
import os
import re
import unittest
from urllib.parse import urlsplit

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def _read(*p):
    with open(os.path.join(WEB, *p), encoding="utf-8") as fh:
        return fh.read()


class ToolLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = _read("js", "toollinks.js")
        cls.tools = dict(re.findall(r'^\s+(\w+): \["[^"]+", "([^"]+)"\],$', cls.src.split("PLACES")[0], re.M))
        cls.places = {k: re.findall(r'"(\w+)"', v)
                      for k, v in re.findall(r'^\s+(\w+): \[([^\]]*)\],$', cls.src.split("PLACES")[1], re.M)}

    def test_addresses_carry_no_user_data(self):
        self.assertEqual(len(self.tools), 6)
        for key, url in self.tools.items():
            with self.subTest(tool=key):
                u = urlsplit(url)
                self.assertEqual(u.scheme, "https")
                self.assertFalse(u.query or u.fragment, url)
                self.assertNotRegex(url, r"[{}$<>]|cmdr|commander|system=|pos", url)
        # the address goes in as it stands: nothing is added to it
        self.assertIn('el("a", { href, target: "_blank", rel: "noopener noreferrer", text: name })', self.src)
        code = re.sub(r"^\s*//.*$", "", self.src, flags=re.M)
        self.assertNotRegex(code, r"href\s*\+|prefetch|preconnect|favicon|fetch\(|new Image")

    def test_every_place_is_mounted(self):
        self.assertEqual(sorted(self.places), ["colony", "materials", "system", "trade"])
        for keys in self.places.values():
            self.assertTrue(keys and all(k in self.tools for k in keys), keys)
        for view, place in (("trade.js", "trade"), ("inventory.js", "materials"),
                            ("colony.js", "colony"), ("tactical.js", "system")):
            with self.subTest(view=view):
                self.assertIn('toolLinks("%s")' % place, _read("js", "views", view))

    def test_label_in_german(self):
        self.assertIn('"Works well with:": "Passt gut dazu:"', _read("js", "i18n.js"))

    def test_no_prefetch_in_the_page(self):
        self.assertNotRegex(_read("index.html"), r'rel="(prefetch|preconnect|dns-prefetch)"')


if __name__ == "__main__":
    unittest.main()
