# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.5 presentation checks on the stylesheet: rules every theme relies on."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def _css():
    with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as fh:
        return fh.read()


class FormFieldsTest(unittest.TestCase):
    """G1: text, number, date fields and selects are dark in every theme, not the browser's white."""

    def test_base_rule_for_form_fields(self):
        css = _css()
        m = re.search(r":where\((input[^{]*)\{([^}]*)\}", css)
        self.assertIsNotNone(m, "no :where() base rule for form fields")
        sel, body = m.group(1), m.group(2)
        for kind in ('input[type="text"]', 'input[type="search"]', 'input[type="number"]',
                     'input[type="date"]', "select", "textarea"):
            self.assertIn(kind, sel)
        self.assertIn("color-scheme: dark", body)
        self.assertIn("color: var(--text)", body)
        self.assertIn("background:", body)

    def test_base_rule_has_no_specificity(self):
        # the class rules (.at-search) and the theme rules in the settings must still win
        css = _css()
        start = css.index(":where(")
        self.assertLess(start, css.index(".at-pick, .at-search"))


def _rule(css, selector):
    """The body of the first rule whose selector list is exactly `selector`."""
    m = re.search(r"(?:^|\n)" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    return m.group(1) if m else ""


class StatisticsTest(unittest.TestCase):
    """ST1: growth on the baseline of its value; RECORDS names in their own case, the date never touches them."""

    def test_growth_sits_on_the_value_baseline(self):
        self.assertIn("align-items: baseline", _rule(_css(), ".st-row"))

    def test_record_links_keep_their_case(self):
        body = _rule(_css(), ".linkish, :root[data-theme] button.linkish")
        self.assertIn("text-transform: none", body)
        self.assertIn("letter-spacing: normal", body)

    def test_record_date_never_runs_into_the_name(self):
        body = _rule(_css(), ".st-records td:nth-child(4)")
        self.assertIn("white-space: nowrap", body)
        self.assertIn("padding-left", body)


class DailyPnlTest(unittest.TestCase):
    """L2: in the calendar the estimate mark comes before the sign - "~−3.8 M", never "−~3.8 M" (reads as "--")."""

    def test_short_figure_puts_the_mark_first(self):
        with open(os.path.join(WEB, "js", "dailypnl.js"), encoding="utf-8") as fh:
            js = fh.read()
        body = js[js.index("const short = "):js.index("function dur(")]
        self.assertIn('return (est ? "~" : "") + s + ', body)
        self.assertNotIn('s + (est ? "~" : "")', body)


if __name__ == "__main__":
    unittest.main()


class MiningPlacesTest(unittest.TestCase):
    """M1: PLACES fills both columns - without a hotspot ranking the ships move to the right."""

    def test_ships_take_the_empty_column(self):
        with open(os.path.join(WEB, "js", "views", "mining.js"), encoding="utf-8") as fh:
            js = fh.read()
        block = js[js.index('tab === "places"'):js.index("} else {", js.index('tab === "places"'))]
        self.assertIn("const rank = hotspotRank()", block)
        self.assertIn("rank || ships()", block)


class VehicleEmptyCardsTest(unittest.TestCase):
    """V1: TANK, POSITION and SWITCHES only as cards when they have something to show."""

    def test_empty_cards_are_left_out(self):
        with open(os.path.join(WEB, "js", "views", "vehicle.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('where.length ? frame(t("POSITION")', js)
        self.assertIn('switches.length || (live && v.on_foot) ? frame(t("SWITCHES")', js)
        self.assertIn('v.fuel !== null && v.fuel !== undefined || base\n      ? frame(t("TANK")', js)


class NavGroupsTest(unittest.TestCase):
    """5.5 navigation A: the tabs in five groups, the number keys follow the new order."""

    def test_groups_and_keys(self):
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
            html = f.read()
        nav = html[html.index('<nav id="tabs"'):html.index("</nav>")]
        groups = [re.findall(r'data-view="([a-z]+)"', g) for g in nav.split('class="tab-grp"')[1:]]
        self.assertEqual(groups, [["briefing", "tactical", "planet", "surface", "galaxy", "atlas"],
                                  ["ship", "engineers", "vehicle"], ["carrier", "mining"],
                                  ["ledger", "trade", "cg"], ["statistics"]])
        titles = dict(re.findall(r'data-view="([a-z]+)"[^>]*title="(\d)"', nav))
        with open(os.path.join(WEB, "js", "app.js"), encoding="utf-8") as f:
            js = f.read()
        keys = dict((v, k) for k, v in re.findall(r'"(\d)": "([a-z]+)"', js[js.index("const map = {"):]))
        self.assertEqual(titles, keys)
        self.assertEqual(titles["tactical"], "2")

    def test_phone_tabs_one_line(self):
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as f:
            self.assertIn(".lay-phone #tabs button { flex: none; white-space: nowrap; }", f.read())


class BriefingWideTest(unittest.TestCase):
    """5.5 BRIEFING A: target line over the full width, find and route cards, a narrow side column."""

    def test_layout(self):
        with open(os.path.join(WEB, "js", "views", "briefing.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn('card(t("WHAT YOU CAN FIND")', js)
        self.assertIn('card(t("ROUTE & PLACE"), rows.filter(r => has(r, "br-rt")).sort(', js)
        self.assertIn('mark(row(t("FUEL"), ...parts), "br-rt br-rt1")', js)
        self.assertIn('el("div", { class: "br-side" }, ...side)', js)
        self.assertNotIn("root.append(ap)", js)
        self.assertIn(".br-pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);", css)
        self.assertIn(".lay-phone .br-pair { grid-template-columns: 1fr; }", css)


class ShipLineTest(unittest.TestCase):
    """5.5 SHIP: annunciator as one line, hull/fuel/cargo as bars with numbers, a wireframe hull per size."""

    def test_size_class(self):
        from fis.shipview import ship_size
        self.assertEqual([ship_size(k) for k in ("Sidewinder", "krait_mkii", "Anaconda", "explorer_nx", None, "new_ship")],
                         ["S", "M", "L", "L", "M", "M"])

    def test_view(self):
        with open(os.path.join(WEB, "js", "views", "ship.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('let annAll = store("fis.ship.ann") === "all";', js)
        self.assertIn('el("div", { class: "ann-lit" }', js)
        self.assertIn('reading(t("Hull"), pct(s.hull) ?? 0, 100', js)
        self.assertIn('fmt(f.main, 1) + " / " + fmt(f.capacity, 0) + " t"', js)
        self.assertIn("hullWire(add, cx, data.ship.size);", js)
        for size in ("S:", "M:", "L:"):
            self.assertIn("  " + size + " [[0, ", js)


class HelpFoldTest(unittest.TestCase):
    """5.5 G3 + GALAXY A: long explanations behind "?", NEXT HOP at the top of the GALAXY column."""

    def read(self, *p):
        with open(os.path.join(WEB, *p), encoding="utf-8") as f:
            return f.read()

    def test_folded(self):
        self.assertIn("export function helpText(text, ...more)", self.read("js", "ui.js"))   # 5.6.0: + guide link
        for view, n in (("galaxy.js", 4), ("ledger.js", 3), ("mining.js", 4)):          # 5.6.0: + SURVEY SPHERE
            self.assertEqual(self.read("js", "views", view).count("helpText(t("), n, view)
        self.assertIn(".help-d > summary {", self.read("css", "fis.css"))

    def test_next_hop_first(self):
        js = self.read("js", "views", "galaxy.js")
        side = js[js.index("function renderSide()"):]
        self.assertLess(side.index('add(foldable("hop", hopFrame()))'), side.index('add(foldable("focus", focusFrame()))'))


class StatsHeadTest(unittest.TestCase):
    """5.5 STATISTICS A: title, sub-tabs and growth in the frame's title line, the explanation behind "?"."""

    def test_one_line(self):
        with open(os.path.join(WEB, "js", "views", "statistics.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('fr.querySelector(".frame-title").append(', js)
        self.assertIn('helpText(t("The game' + "'s own numbers", js)
        self.assertNotIn('class: "c-dim small", text: t("The game' + "'s own numbers", js)


class SubTabsFirstTest(unittest.TestCase):
    """5.5 G2: on every page with sub-tabs they are the first row, top left."""

    def read(self, view):
        with open(os.path.join(WEB, "js", "views", view), encoding="utf-8") as f:
            return f.read()

    def test_first_row(self):
        ship = self.read("ship.js")
        self.assertLess(ship.index('root.append(el("div", { class: "kc-tabs" }, tb("ship"'), ship.index("root.append(annunciator());"))
        self.assertIn('root.append(tabs, el("div", { class: "stat-wrap solo" }', self.read("statistics.js"))
        ledger = self.read("ledger.js")
        self.assertIn("root.append(tabs());", ledger)
        self.assertNotIn("sub === \"overview\" ? sel : null, tabs())", ledger)


class PhoneSystemTest(unittest.TestCase):
    """5.5 phone A: SYSTEM's report under the map is reachable (it was 0 px high) and starts in the first screen."""

    def test_rules(self):
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(".tac-view .tac-side { overflow: visible; min-height: auto; }", css)
        self.assertIn(".lay-phone .tac-view { grid-template-rows: 42vh auto; }", css)

    def test_atlas_map_flatter(self):
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(".lay-tablet .atlas-view .at-grid, .lay-phone .atlas-view .at-grid { display: flex; flex-direction: column; }", css)
        self.assertIn(".lay-phone .atlas-view .at-side .frame-in .at-map { flex: none; min-height: 140px; height: 26vh; }", css)


class GalaxyLayersTest(unittest.TestCase):
    """5.5 (user 16.12.): the REGIONS switch drew nothing in 3D and nothing when zoomed in inside one region;
    CORRIDOR looked dead while the plugin had no suggestion."""

    def _read(self, *parts):
        with open(os.path.join(WEB, *parts), encoding="utf-8") as f:
            return f.read()

    def test_regions_in_3d(self):
        g3 = self._read("js", "views", "galaxy3d.js")
        self.assertIn("setRegions(segs, labels, names)", g3)
        self.assertIn('"navroute", "corridor", "regions"]', g3)
        self.assertIn("layer.regions = rl", g3)
        gal = self._read("js", "views", "galaxy.js")
        self.assertIn("if (g3) g3.setRegions(regionSegs, regions.labels, regions.names);", gal)
        self.assertIn('if (k === "regions" && v) loadRegions();', gal)

    def test_region_name_and_corridor_hint(self):
        gal = self._read("js", "views", "galaxy.js")
        self.assertIn("function regionAt(x, z)", gal)
        self.assertIn('t("REGION") + " · " + here', gal)
        self.assertIn('k === "corridor" && data && !data.corridor', gal)   # 20.12.2026: on its switch under the map
        self.assertIn('"none now": "gerade keiner"', self._read("js", "i18n.js"))


class CmdrStatusLayoutTest(unittest.TestCase):
    """5.5 (user 16.12.): CMDR STATUS was left-heavy with rows of "–" - three columns by subject,
    rows without any figure folded into one line."""

    def test_columns_and_folded_rows(self):
        with open(os.path.join(WEB, "js", "views", "statistics.js"), encoding="utf-8") as f:
            self.assertIn('[[["cmdrNow", "crimeLog", "onFoot"], ["crimeRecord", "lawNotes"], ["smuggling"]]]', f.read())
        with open(os.path.join(WEB, "js", "views", "cmdrstatus.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("none((F[k] || {}).total) && none((F[k] || {}).period)", js)
        self.assertIn('el("details", { class: "st-blank small c-dim" }', js)
        with open(os.path.join(WEB, "js", "i18n.js"), encoding="utf-8") as f:
            self.assertIn("weitere ohne Zahlen in den Spieldaten", f.read())


class ShipTasksTest(unittest.TestCase):
    """5.5 (user 16.12., option "by task"): SHIP split into LIVE | FLIGHT ENGINEER | RISK | SYNTHESIS |
    MATERIALS | QRH; damage next to power and modules, the risk verdict next to its data, JUMPONIUM in
    SYNTHESIS, LOST DATA inside RISK; a sub-tab that needs a look is marked."""

    def test_tabs_and_sections(self):
        with open(os.path.join(WEB, "js", "views", "ship.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('tb("ship", t("LIVE")), markTab(tb("eng", t("FLIGHT ENGINEER")), engMark())', js)
        self.assertIn('markTab(tb("risk", t("RISK")), riskMark())', js)
        self.assertIn('let tab = store("fis.ship.tab") === "lost" ? "risk"', js)
        self.assertIn('el("div", { class: "sh-col sh-left" }, report()),\n      el("div", { class: "sh-col sh-right" }, engineer())', js)
        self.assertIn("many ? lostData() : hazards()", js)
        self.assertIn('el("div", { class: "sh-col sh-right" }, padFrame(), target(), logistics())', js)
        self.assertEqual(js.count('el("div", { class: "sh-grid" }, jumponium(), frame(t("SYNTHESIS")'), 2)
        self.assertNotIn('tb("lost"', js)
        with open(os.path.join(WEB, "js", "i18n.js"), encoding="utf-8") as f:
            i18n = f.read()
        self.assertIn('"FLIGHT ENGINEER": "MASCHINIST"', i18n)
        self.assertIn('"RISK": "RISIKO"', i18n)


class RevisitHintTest(unittest.TestCase):
    """5.5 (user 16.12.): your journals show that on a revisit the game writes a new Scan with the distance after
    a DSS map (152 of 311 sightings a day or more later), a nav beacon scan or an FSS rescan - SYSTEM says so when
    your own scans of the system are older than a week."""

    def test_hint(self):
        with open(os.path.join(WEB, "js", "views", "tactical.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("const REVISIT_DAYS = 7;", js)
        self.assertIn("Date.now() / 1000 - sys.scanned_ts > REVISIT_DAYS * 86400", js)
        with open(os.path.join(WEB, "js", "i18n.js"), encoding="utf-8") as f:
            self.assertIn("DSS-Kartierung, Nav-Bake oder FSS-Neuscan prüfen die Bahnen über diese Zeit", f.read())


class BriefingLabelNoteTest(unittest.TestCase):
    """5.5: "WAYFINDER (experimental)" ran into the value next to it - the bracket goes small under the label."""

    def test_note_under_label(self):
        with open(os.path.join(WEB, "js", "views", "briefing.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('el("span", { class: "br-k-note", text: k.slice(i + 1) })', js)
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as f:
            self.assertIn(".br-k-note { display: block;", f.read())
