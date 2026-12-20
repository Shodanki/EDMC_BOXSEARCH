# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Web findings of the audit of 20.12.2026, each pinned in the source it fixed."""

import os
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def src(rel):
    with open(os.path.join(WEB, rel), encoding="utf-8") as fh:
        return fh.read()


class StaleSystemAnswer(unittest.TestCase):
    """W-1: refresh("system") stored the answer before checking that the pin had not changed."""

    def test_the_answer_is_stored_only_after_the_pin_check(self):
        js = src("js/app.js")
        body = js[js.index("async function refresh(what)"):]
        body = body[:body.index('if (what === "briefing"')]
        self.assertNotRegex(body, r"store\.system = await getJSON")
        check, store = body.index("if (pid !== pinnedId()) return;"), body.index("store.system = sys;")
        self.assertLess(check, store)


class SpinGlobeRingLabels(unittest.TestCase):
    """W-7: the ring names were drawn on the small PLANET INFO scan globe and cut off at its edge."""

    def test_no_ring_names_on_the_spinning_globe(self):
        js = src("js/views/planet3d.js")
        self.assertIn("if (!opts.spin) ringLabels();", js)
        self.assertEqual(js.count("ringLabels();"), 1)


class RoomFollowsTheJump(unittest.TestCase):
    """W-3: in the STAR CHART room the camera stayed at the old ship position after a jump."""

    def test_set_chart_moves_the_room_camera_when_you_moved(self):
        js = src("js/views/galaxy3d.js")
        body = js[js.index("    setChart(c) {"):js.index("    room(enter) {")]
        self.assertIn("const was = chart ? chart.you.clone() : null;", body)
        self.assertIn("else if (room && (!was || was.distanceToSquared(chart.you) > 1e-6)) roomLook(chart.centroid);",
                      body)


class ThemeButtonsKeepSmallButtons(unittest.TestCase):
    """W-6: ':root[data-theme=...] button' (0,2,1) beat .fold and .chip.src - Bridge made the
    source chip a full pill and padded the 24 px fold button past its size."""

    def test_rules_strong_enough_for_every_theme(self):
        css = src("css/fis.css")
        self.assertIn(":root[data-theme] button.fold { clip-path: none; border: 0; border-radius: 0; padding: 0;", css)
        self.assertIn(":root[data-theme] button.chip.src { clip-path: none; border: 1px solid currentColor;", css)
        for kind in ("live", "events", "journal", "db", "file", "capi"):
            self.assertIn(":root[data-theme] button.chip.src-" + kind, css)
        themes = css.index(':root[data-theme="bridge"] button {')
        self.assertGreater(css.index(":root[data-theme] button.fold {"), themes)


class DoubleClickOpensWhatItHit(unittest.TestCase):
    """W-4: a click that missed kept the earlier lastPick, so a double click opened the earlier star."""

    def test_every_click_sets_the_last_pick(self):
        js = src("js/views/galaxy3d.js")
        self.assertNotIn("if (p) { lastPick = p;", js)
        self.assertIn("    lastPick = p; lastPickAt = performance.now();", js)


class FoldButtonName(unittest.TestCase):
    """W-8: the fold button's accessible name was its glyph."""

    def test_the_fold_button_names_its_frame(self):
        js = src("js/views/galaxy.js")
        self.assertIn('"aria-label": name ? what + " – " + name : what', js)


class KeysEndAPinLikeTheTabs(unittest.TestCase):
    """W-10: the keys 1-0 called show() directly - a pinned system or a picked body stayed."""

    def test_tab_click_address_and_keys_share_one_way(self):
        js = src("js/app.js")
        self.assertIn('b.addEventListener("click", () => goTab(b.dataset.view));', js)
        self.assertIn("if (!SOLO && VIEWS[name] && name !== store.view) goTab(name);", js)
        self.assertIn("if (map[e.key]) goTab(map[e.key]);", js)
        self.assertEqual(js.count("unpin(false);\n  surface.unpick();"), 1)


class PinnedSystemWayBack(unittest.TestCase):
    """W-11: while a pinned system loaded (or failed) SYSTEM said "reading the journal" with no way back."""

    def test_the_back_row_stands_before_the_system_arrives(self):
        js = src("js/views/tactical.js")
        body = js[js.index("function renderSide() {"):]
        body = body[:body.index("const head = [")]
        self.assertIn("const back = backToCurrent();", body)
        self.assertIn('t(back ? "loading …" : "No system known yet – reading the journal …")', body)


class StarChartOnlyIn3D(unittest.TestCase):
    """W-5: /api/cartography was asked and the chart rebuilt on every GALAXY update, in 2D too."""

    def test_asked_in_3d_and_rebuilt_only_when_changed(self):
        js = src("js/views/galaxy.js")
        self.assertIn("if (on.cartography && view3d()) await loadChart();", js)
        self.assertIn('if (k === "cartography" && v && view3d()) loadChart().then(renderSide);', js)
        self.assertIn("if (g3 && text !== chartText) { chartText = text; g3.setChart(chartData); }", js)
        self.assertNotIn("if (on.cartography) await loadChart();", js)


if __name__ == "__main__":
    unittest.main()
