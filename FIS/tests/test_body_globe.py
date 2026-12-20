# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SYSTEM -> 3D globe (user 20.12.2026): every planet and moon of the system
map opens as a globe in PLANET, with the way back to SYSTEM."""

import os
import tempfile
import unittest

from tests import fixtures as fx

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")


def _read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


class BodyGlobeTest(unittest.TestCase):
    def test_button_for_planets_not_stars(self):
        js = _read("views", "tactical.js")
        self.assertIn('b.kind !== "Star" && ctxRef.openBody ? el("button", { onclick: () => ctxRef.openBody(sys.id64, b.name || b.short)', js)

    def test_planet_shows_the_picked_body_and_the_way_back(self):
        js = _read("views", "surface.js")
        self.assertIn('if (!pick) return "/api/surface";', js)
        self.assertIn('const q = new URLSearchParams({ body: pick.body });', js)
        self.assertIn('choice = { mode: "3d", body };', js)                  # a globe, not the 2D map
        self.assertIn("if (asked !== pick) return;", js)                     # a late answer for another body is dropped
        self.assertIn('onclick: () => { unpick(); if (ctxRef) ctxRef.show("tactical"); } }),', js)

    def test_a_tab_click_shows_the_body_you_are_on(self):
        js = _read("app.js")
        self.assertIn("openBody: (sys, body) => surface.openBody(ctx, sys, body),", js)
        # tab click, address and keys 1-0 share goTab() since the audit of 20.12.2026 (W-10)
        self.assertEqual(js.count("surface.unpick();"), 1)
        self.assertIn('b.addEventListener("click", () => goTab(b.dataset.view));', js)
        self.assertIn("goTab(name);", js)

    def test_the_api_answers_a_body_you_are_not_on(self):
        from fis.config import Config
        from fis.data import Database
        from fis import model
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        with tempfile.TemporaryDirectory() as d:
            db = Database(fx.make_db(os.path.join(d, "db.sqlite")))
            row = db.one("SELECT b.sys_id64, b.name FROM bodies b WHERE b.star_type IS NULL LIMIT 1")
            if row is None:
                self.skipTest("fixture without a planet")
            out = model.build_surface(db, {}, row["sys_id64"], row["name"], archive=None, fid=None)
            self.assertEqual(out.get("body"), row["name"])
            self.assertFalse(out.get("here"))


if __name__ == "__main__":
    unittest.main()
