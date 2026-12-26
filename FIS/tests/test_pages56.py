# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (user 22.12.2026): what the walk through every page found - a ring
shown as a planet without air, raw names, clipped or squeezed texts."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fis import craftstats, science  # noqa: E402


def web(*parts):
    return ROOT.joinpath("web", *parts).read_text(encoding="utf-8")


class RingSheet(unittest.TestCase):
    """PLANET INFO of a ring: no "none" for an air it cannot have, no empty globe."""

    @staticmethod
    def air(kind):
        return [f["id"] for f in science._body_surface({"kind": kind, "atmo_type": None}, None, {})]

    def test_only_a_planet_can_lack_air(self):
        self.assertEqual(self.air("Planet"), ["no_atmosphere"])
        self.assertEqual(self.air("Other"), [])

    def test_the_sheet_leaves_out_what_a_ring_has_not(self):
        js = web("js", "views", "planet.js")
        self.assertIn('if (noGround(b)) for (const n of [...tiles.children])', js)
        self.assertIn('if (scan) put("atmo",', js)
        self.assertIn('? t("Ring") : t("Belt cluster")', js)

    def test_the_material_kind_is_translated(self):
        self.assertIn("t(MATKIND[m.category] || m.category", web("js", "views", "planet.js"))


class CraftNames(unittest.TestCase):
    def test_an_effect_never_shows_its_key(self):
        ev = {"event": "EngineerCraft", "timestamp": "2026-12-19T10:00:00Z", "Engineer": "A", "BlueprintName": "Weapon_Efficient",
              "Level": 2, "ApplyExperimentalEffect": "special_weapon_damage"}
        last = craftstats.engineering([ev, dict(ev, ApplyExperimentalEffect=None)])["last"]
        self.assertEqual(sorted(str(c["effect"]) for c in last), ["None", "Weapon Damage"])


class Texts(unittest.TestCase):
    """Places where a text was cut, squeezed or ran into its neighbour."""

    def test_old_rocks_are_not_counted_in_minutes(self):
        js = web("js", "views", "mining.js")
        self.assertIn(': age(r.ago))', js)
        self.assertIn('text: age(x.ago) + " · "', js)

    def test_the_flight_plan_head_is_short(self):
        js = web("js", "views", "tactical.js")
        self.assertIn('const tag = "~" + fmt(r.total_min, 0) + " min";', js)

    def test_the_ledger_charts_have_room_for_their_numbers(self):
        js = web("js", "ledgerbook.js")
        self.assertIn("(W - lab) / 2 - 104 : W - lab - 104", js)
        self.assertIn('svg("text", { x: L, y: T + 14, class: "gv-val" }, crBook(v1))', js)

    def test_the_styles(self):
        css = web("css", "fis.css")
        for rule in (".gv-tab td.num { white-space: nowrap; }", ".qrh-list .frame-title { flex-wrap: wrap; }",
                     ".st-mats { grid-template-columns: minmax(0, 1fr) 68px 72px 76px; }", ".st-regions.lbar { display: block;",
                     ".st-stars .hbar { grid-template-columns: 15ch", ".lg-bar > .frame-in { display: flex;",
                     "repeat(auto-fill, minmax(max(320px, calc((100% - 30px) / var(--n, 1))), 1fr))"):
            self.assertIn(rule, css)


if __name__ == "__main__":
    unittest.main()
