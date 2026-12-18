# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD (5.4): materials per roll, the roll estimate, stock, names, where to find them.
Invented journal events only."""

import unittest

from fis import craftstats
from fis import targetbuild as tb
from fis.live import parse_ts


def _e(t, ev, **kw):
    return dict({"timestamp": "2026-12-11T%sZ" % t, "event": ev}, **kw)


def _reference_materials(evs, now=None):
    """The ST10 answer exactly as it was before material_rows was split out (4.x/5.3 code, kept here)."""
    mats = {}
    in_srv = ring = False
    stamps = []
    recent = 0
    last_ts = None
    for e in evs:
        ev, ts = e.get("event"), parse_ts(e.get("timestamp"))
        if ts is not None:
            last_ts = ts
        in_srv = True if ev == "LaunchSRV" else False if ev in ("DockSRV", "SRVDestroyed") else in_srv
        if ev == "SupercruiseExit":
            ring = e.get("BodyType") == "PlanetaryRing"
        elif ev in ("SupercruiseEntry", "FSDJump", "Docked"):
            ring = False
        if ts is not None:
            stamps.append(ts)
        if ev == "MaterialCollected":
            name = e.get("Name_Localised") or str(e.get("Name") or "?").capitalize()
            m = mats.setdefault(str(e.get("Name") or "").lower(), {
                "name": name, "cat": e.get("Category"), "got": 0, "used": 0, "from": {}, "out": {}, "last": None})
            n = int(e.get("Count") or 0)
            m["got"] += n
            m["last"] = e.get("timestamp")
            src = craftstats._source(e, in_srv, ring)
            m["from"][src] = m["from"].get(src, 0) + n
            recent += n if ts is not None and ts >= (now or last_ts or ts) - craftstats.RECENT_S else 0
        for name, n, why in craftstats._out_of(e):
            m = mats.get(name)
            if m is not None:
                m["used"] += n
                m["out"][why] = m["out"].get(why, 0) + n
    now = now or last_ts or 0.0
    hours = craftstats._active_hours([t for t in stamps if t >= now - craftstats.RECENT_S])
    rows = sorted(mats.values(), key=lambda m: -m["got"])
    for m in rows:
        m["from"] = max(m["from"], key=m["from"].get) if m["from"] else None
    return {"kinds": len(rows), "collected": sum(m["got"] for m in rows), "used": sum(m["used"] for m in rows),
            "recent": recent, "recent_hours": round(hours, 1),
            "per_hour": round(recent / hours, 1) if hours >= 1 else None, "rows": rows[:craftstats.TOP_MATERIALS]}


def _twenty():
    evs = []
    for i in range(20):
        evs.append(_e("10:%02d:00" % i, "MaterialCollected", Category="Raw" if i % 2 else "Encoded",
                      Name="testmat%02d" % i, Name_Localised="Test Mat %02d" % i, Count=i + 1))
    evs.insert(5, _e("10:04:30", "LaunchSRV"))
    evs.insert(9, _e("10:08:30", "DockSRV"))
    evs.append(_e("11:00:00", "EngineerCraft", Engineer="Test Engineer A", BlueprintName="X_Y", Level=1,
                  Ingredients=[{"Name": "testmat19", "Count": 4}, {"Name": "testmat00", "Count": 1}]))
    evs.append(_e("11:05:00", "MaterialDiscarded", Name="testmat18", Count=2))
    return evs


class CraftstatsPinTest(unittest.TestCase):
    def test_craftstats_materials_unchanged(self):
        evs = _twenty()
        for now in (None, parse_ts("2026-12-11T12:00:00Z")):
            self.assertEqual(craftstats.materials(evs, now), _reference_materials(evs, now))
        rows = craftstats.material_rows(evs, None)
        self.assertEqual(len(rows), 20)
        self.assertGreater(len(rows), craftstats.TOP_MATERIALS)
        self.assertEqual(rows[:craftstats.TOP_MATERIALS], craftstats.materials(evs)["rows"])
        self.assertEqual(craftstats.materials(iter(evs)), _reference_materials(evs), "a generator works too")


A, B, C, D, E, X = ("Test Alloy", "Test Brace", "Test Coil", "Test Drum", "Test Etch", "Test Extra")
KNOWN = {"testalloy": "alloy", "testbrace": "brace", "testcoil": "coil", "testdrum": "drum", "testetch": "etch",
         "testextra": "extra"}
GRADES = {1: {A: 1}, 2: {B: 2}, 3: {C: 4}, 4: {D: 8}, 5: {E: 16}}


def _step(frm=0, to=5, q=None, exp=None, label="Test Part 5A"):
    return {"blueprint": "Test_Bp", "from_grade": frm, "quality": q, "to_grade": to, "exp": exp,
            "grades": GRADES, "exp_components": {X: 3} if exp else {}, "label": label}


def _kinds(lines):
    return [(x["grade"], x["kind"]) for x in lines]


def _craft(t, q, level=1, slot="PowerPlant", bp="PowerPlant_Boosted"):
    return _e(t, "EngineerCraft", Engineer="Test Engineer A", BlueprintName=bp, Level=level, Quality=q, Slot=slot,
              Module="int_powerplant_size5_class5")


class RollsTest(unittest.TestCase):
    def test_grade_ranges(self):
        h = {1: {"rolls": 3, "samples": 3}, 2: {"rolls": 2, "samples": 2}, 3: {"rolls": 4, "samples": 1}}
        self.assertEqual(_kinds(tb.step_lines(_step(3, 5, 1.0), h)), [(4, "grade"), (5, "target")])
        self.assertEqual(_kinds(tb.step_lines(_step(0, 2), h)), [(1, "grade"), (2, "target")])
        self.assertEqual(_kinds(tb.step_lines(_step(2, 4, 0.5), h)), [(2, "finish"), (3, "grade"), (4, "target")])
        self.assertEqual(_kinds(tb.step_lines(_step(2, 4, 1.0), h)), [(3, "grade"), (4, "target")])
        self.assertEqual(_kinds(tb.step_lines(_step(2, 4, None), h)), [(3, "grade"), (4, "target")],
                         "an unknown quality finishes nothing")
        self.assertEqual(_kinds(tb.step_lines(_step(4, 4, 0.5), h)), [], "no grade left, no finish line")
        self.assertEqual(_kinds(tb.step_lines(_step(3, 5, 1.0, exp="x"), h)),
                         [(4, "grade"), (5, "target"), (0, "exp")], "the experimental once")
        fin = tb.step_lines(_step(2, 4, 0.5), h)[0]
        self.assertEqual((fin["rolls"], fin["components"]), (1, {B: 2}), "half of 2 rolls")
        self.assertEqual(tb.step_lines(_step(2, 4, 0.25), h)[0]["rolls"], 2, "three quarters of 2 rolls, rounded up")
        self.assertEqual([x["rolls"] for x in tb.step_lines(_step(0, 3), h)], [3, 2, 1], "the target grade: 1 roll")

    def test_roll_estimate_with_and_without_history(self):
        evs = [_craft("10:00:00", 0.4), _craft("10:01:00", 0.8), _craft("10:02:00", 1.0)]
        hist = tb.roll_estimates(evs)
        self.assertEqual(hist, {1: {"rolls": 3, "samples": 3}}, "float guard: 3, not 4")
        rows = tb.materials([_step(0, 2)], {}, hist, KNOWN)
        by = {r["name"]: r for r in rows}
        self.assertEqual((by[A]["per_roll"], by[A]["need_est"]), (1, 3))
        self.assertEqual(by[B]["per_roll"], 2)
        self.assertEqual(by[B]["need_est"], 2, "the target grade is 1 roll, so the estimate needs no history")
        rows = tb.materials([_step(0, 3)], {}, hist, KNOWN)
        by = {r["name"]: r for r in rows}
        self.assertEqual((by[B]["per_roll"], by[B]["need_est"]), (2, None), "no G2 history")
        self.assertEqual(by[C]["need_est"], 4)

    def test_roll_estimate_gains(self):
        evs = [_craft("10:00:00", 0.5), _craft("10:01:00", 1.0),                    # gains 0.5, 0.5
               _craft("10:02:00", 0.3), _craft("10:03:00", 0.3),                    # new module: -0.7, 0 ignored
               _craft("10:04:00", 0.6, slot="Armour", bp="Armour_Heavy"),           # own series
               _craft("10:05:00", 0.2, level=2), _craft("10:06:00", 0.3, level=2),
               _e("10:07:00", "EngineerCraft", Level=3, BlueprintName="X", Slot="S"),   # no quality: skipped
               _e("10:08:00", "Docked", StationName="Test Station")]
        hist = tb.roll_estimates(evs)
        self.assertEqual(hist[1], {"rolls": 2, "samples": 3}, "gains 0.5 0.5 0.6 -> mean 0.533 -> 1.9 -> 2 rolls")
        self.assertEqual(hist[2], {"rolls": 7, "samples": 2}, "gains 0.2 0.1 -> mean 0.15 -> 6.67 -> 7")
        self.assertNotIn(3, hist)
        self.assertEqual(tb.roll_estimates([]), {})

    def test_material_names_resolve_or_unknown(self):
        have = {"conductivecomponents": 4}
        self.assertEqual(tb.material_key("Conductive Components", {}, have), "conductivecomponents")
        self.assertEqual(tb.material_key("Conductive Components", {"conductivecomponents": "conductivecomponents"}),
                         "conductivecomponents", "a key in the commander's names counts as known")
        self.assertEqual(tb.material_key("Untypical Shield Scans", {}), "shielddensityreports")
        self.assertEqual(tb.material_key("Test Encoded Thing", {"testencodedthing": "tet"}), "tet")
        self.assertIsNone(tb.material_key("Unobtainium Sample", {}, have))
        self.assertIsNone(tb.material_key("", {}))
        step = {"blueprint": "B", "from_grade": 0, "quality": None, "to_grade": 1, "exp": None, "label": "L",
                "grades": {1: {"Unobtainium Sample": 2, "Conductive Components": 1}}, "exp_components": {}}
        rows = {r["name"]: r for r in tb.materials([step], have, {}, {})}
        un = rows["Unobtainium Sample"]
        self.assertEqual((un["key"], un["unknown"], un["short"], un["have"]), (None, True, None, 0))
        ok = rows["Conductive Components"]
        self.assertEqual((ok["key"], ok["unknown"], ok["have"], ok["short"]), ("conductivecomponents", False, 4, 0))

    def test_shortfall(self):
        step = {"blueprint": "B", "from_grade": 0, "quality": None, "to_grade": 1, "exp": None, "label": "L",
                "grades": {1: {A: 3}}, "exp_components": {}}
        r = tb.materials([step], {"alloy": 1}, {}, KNOWN)[0]
        self.assertEqual((r["have"], r["per_roll"], r["need_est"], r["short"]), (1, 3, 3, 2))
        self.assertEqual(tb.materials([step], {"alloy": 5}, {}, KNOWN)[0]["short"], 0)
        self.assertEqual(tb.materials([step], {}, {}, KNOWN)[0]["short"], 3)

    def test_materials_add_up_over_steps(self):
        a, b = _step(0, 1, label="Part One"), _step(0, 1, label="Part Two")
        r = tb.materials([a, b, a], {"alloy": 1}, {}, KNOWN)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["per_roll"], r[0]["short"], r[0]["for"]), (3, 2, ["Part One", "Part Two"]))

    def test_stock_from_the_materials_event(self):
        evs = [_e("09:00:00", "Materials", Raw=[{"Name": "carbon", "Count": 5}],
                  Manufactured=[{"Name": "conductivecomponents", "Name_Localised": "Conductive Components",
                                 "Count": 2}],
                  Encoded=[{"Name": "shielddensityreports", "Name_Localised": "Untypical Shield Scans", "Count": 3}]),
               _e("09:30:00", "MaterialCollected", Category="Raw", Name="carbon", Count=2)]
        have, known = tb.stock(evs)
        self.assertEqual((have["carbon"], have["conductivecomponents"], have["shielddensityreports"]), (7, 2, 3))
        self.assertEqual(known["untypicalshieldscans"], "shielddensityreports")
        step = {"blueprint": "B", "from_grade": 0, "quality": None, "to_grade": 1, "exp": None, "label": "L",
                "grades": {1: {"Untypical Shield Scans": 5}}, "exp_components": {}}
        r = tb.materials([step], have, {}, known)[0]
        self.assertEqual((r["key"], r["have"], r["short"]), ("shielddensityreports", 3, 2))

    def test_zero_stock_material_resolves_from_any_event(self):
        evs = [_e("09:00:00", "Materials", Raw=[], Manufactured=[], Encoded=[]),
               _e("09:10:00", "MaterialCollected", Category="Manufactured", Name="zerothing",
                  Name_Localised="Zero Thing", Count=2),
               _e("09:15:00", "MaterialDiscarded", Category="Manufactured", Name="zerothing", Count=2),
               _e("09:20:00", "EngineerCraft", Engineer="Test Engineer A", BlueprintName="X", Level=1,
                  Ingredients=[{"Name": "craftedaway", "Name_Localised": "Crafted Away", "Count": 2}]),
               _e("09:30:00", "MaterialTrade", TraderType="raw", Paid={
                   "Material": "tradedaway", "Material_Localised": "Traded Away", "Category": "Raw", "Quantity": 6},
                  Received={"Material": "carbon", "Category": "Raw", "Quantity": 1}),
               _e("09:40:00", "Synthesis", Name="Limpet", Materials=[{"Name": "synthbit", "Count": 1}]),
               _e("09:50:00", "MissionCompleted", MaterialsReward=[
                   {"Name": "rewardbit", "Name_Localised": "Reward Bit", "Category": "Raw", "Count": 1}])]
        have, known = tb.stock(evs)
        self.assertEqual(have.get("zerothing", 0), 0)
        step = {"blueprint": "B", "from_grade": 0, "quality": None, "to_grade": 1, "exp": None, "label": "L",
                "grades": {1: {"Zero Thing": 3, "Crafted Away": 1, "Traded Away": 2, "synthbit": 1, "Reward Bit": 1,
                               "Never Seen Thing": 1}}, "exp_components": {}}
        rows = {r["name"]: r for r in tb.materials([step], have, {}, known)}
        z = rows["Zero Thing"]
        self.assertEqual((z["key"], z["unknown"], z["have"], z["per_roll"], z["short"]), ("zerothing", False, 0, 3, 3))
        for name, key in (("Crafted Away", "craftedaway"), ("Traded Away", "tradedaway"), ("synthbit", "synthbit"),
                          ("Reward Bit", "rewardbit")):
            self.assertEqual((rows[name]["key"], rows[name]["short"]),
                             (key, rows[name]["per_roll"] - rows[name]["have"]), name)
        n = rows["Never Seen Thing"]
        self.assertEqual((n["key"], n["unknown"], n["short"]), (None, True, None), "never seen: not guessed")
        self.assertEqual(tb.known_names([_e("09:00:00", "Docked", Name="x", StationName="s")]), {})

    def test_only_open_lines_with_missing(self):
        h = {1: {"rolls": 3, "samples": 3}, 2: {"rolls": 2, "samples": 2}, 3: {"rolls": 4, "samples": 1}}
        st = dict(_step(2, 4, 1.0, exp="x"), missing=["experimental"])
        self.assertEqual(_kinds(tb.step_lines(st, h)), [(0, "exp")], "grade done, only the experimental is open")
        st = dict(_step(2, 4, 1.0, exp="x"), missing=["grade"])
        self.assertEqual(_kinds(tb.step_lines(st, h)), [(3, "grade"), (4, "target")], "the exp is fitted")
        st = dict(_step(0, 2, None, exp="x"), missing=["blueprint", "grade", "experimental"])
        self.assertEqual(_kinds(tb.step_lines(st, h)), [(1, "grade"), (2, "target"), (0, "exp")])
        self.assertEqual(tb.step_lines(dict(_step(4, 4, 0.5), missing=[]), h), [])

    def test_samples_behind_the_estimate(self):
        h = {1: {"rolls": 3, "samples": 7}, 2: {"rolls": 2, "samples": 2}}
        rows = {r["name"]: r for r in tb.materials([_step(0, 3)], {}, h, KNOWN)}
        self.assertEqual((rows[A]["need_est"], rows[A]["samples"]), (3, 7))
        self.assertEqual((rows[B]["need_est"], rows[B]["samples"]), (4, 2))
        self.assertEqual((rows[C]["need_est"], rows[C]["samples"]), (4, None), "one fixed roll needs no history")
        rows = {r["name"]: r for r in tb.materials([_step(0, 3)], {}, {1: h[1]}, KNOWN)}
        self.assertEqual((rows[B]["need_est"], rows[B]["samples"]), (None, None))
        both = {r["name"]: r for r in tb.materials([_step(0, 2), _step(0, 2)], {}, h, KNOWN)}
        self.assertEqual(both[A]["samples"], 7)

    def test_bad_values_are_skipped_not_raised(self):
        st = _step(0, 2)
        st["grades"] = {"x": {A: 1}, "1": {A: 2, B: -1, C: "3", D: True, E: 10 ** 9, 7: 1}, None: {A: 1}, 2: "bad"}
        st["from_grade"], st["to_grade"] = "2", 10 ** 9
        lines = tb.step_lines(st, {})
        self.assertEqual(_kinds(lines), [(g, "grade") for g in range(1, 5)] + [(5, "target")], "grades clamp to 5")
        self.assertEqual([x["components"] for x in lines], [{A: 2}, {}, {}, {}, {}])
        self.assertEqual(tb.materials([dict(_step(0, 1), exp_components=None, grades=None)], {}, {}, {}), [])

    def test_damaged_journal_lines_never_raise(self):
        odd = ["junk", 5, None, {"event": ["x"]}, {"event": {"a": 1}}, {"event": None},
               {"event": "EngineerCraft", "Ingredients": 5}, {"event": "Materials", "Raw": True},
               {"event": "EngineerCraft", "Ingredients": {"Name": "dictform", "Count": 1}},
               {"event": "Synthesis", "Materials": ["str", 3, None, {"Name": 7}, {"Name": "  "}, {"Name": ["a"]}]},
               {"event": "MaterialTrade", "Paid": "x", "Received": 4},
               {"event": "MaterialCollected", "Name": {"a": 1}}, {"event": "MaterialCollected", "Name": ""},
               {"event": "MaterialCollected", "Name": "goodone", "Name_Localised": ["x"]},
               {"event": "MaterialCollected", "Name": "Other", "Name_Localised": "Other Thing"}]
        known = tb.known_names(odd)
        self.assertEqual(known, {"goodone": "goodone", "other": "other", "otherthing": "other"},
                         "dict-form Ingredients stay skipped, never guessed")
        h = {1: {"rolls": 3}}
        for bad in (5, "grade", True, {"grade": 1}, 1.5):
            ln = tb.step_lines(dict(_step(1, 3, 0.5, exp="x"), missing=bad), h)
            self.assertEqual(_kinds(ln), [(1, "finish"), (2, "grade"), (3, "target"), (0, "exp")], repr(bad))
            self.assertIsNone(ln[0]["samples"], "no samples key in the history: None, no KeyError")
        for k in (10 ** 400, float("inf"), float("nan")):
            self.assertEqual(tb.step_lines(dict(_step(0, 1), grades={k: {A: 1}}), {})[0]["components"], {})
        junk = [None, "x", 5, {"Name": "x"}, {"event": ["x"]}, {"event": None},
                {"event": "Materials", "Raw": [{"Name": "a", "Count": 2}]}]
        self.assertEqual(tb.stock(junk)[0], {"a": 2}, "never raises, the good line counts")
        self.assertEqual(tb.stock([None, "x"]), ({}, {}))
        tiny = [_e("10:00:00", "EngineerCraft", Quality=1e-310, Level=2, BlueprintName="b", Slot="s"),
                _e("10:01:00", "EngineerCraft", Quality=0.5, Level=3, BlueprintName="b", Slot="s")]
        self.assertEqual(tb.roll_estimates(junk + tiny), {3: {"rolls": 2, "samples": 1}},
                         "non-dict events and a gain with no finite 1/gain are skipped")
        for bad in (None, "x", 5, [1]):
            self.assertEqual(tb.step_lines(bad, {}), [], repr(bad))
        for bad in (5, "x", None, [1]):
            ln = tb.step_lines(_step(1, 3, 0.5), {1: bad, 2: bad})
            self.assertEqual([(x["grade"], x["rolls"]) for x in ln], [(1, None), (2, None), (3, 1)], repr(bad))


class WhereFoundTest(unittest.TestCase):
    EVS = [_e("10:00:00", "LaunchSRV"),
           _e("10:01:00", "MaterialCollected", Category="Manufactured", Name="srvthing", Count=2),
           _e("10:02:00", "DockSRV"),
           _e("10:03:00", "MaterialCollected", Category="Raw", Name="rawthing", Count=2),
           _e("10:03:30", "SupercruiseExit", Body="X 1 A Ring", BodyType="PlanetaryRing"),
           _e("10:04:00", "MaterialCollected", Category="Raw", Name="ringthing", Count=2),
           _e("10:05:00", "Docked", StationName="Test Station", StarSystem="Test System"),
           _e("10:06:00", "MaterialTrade", TraderType="encoded", Paid={
               "Material": "oldencoded", "Category": "Encoded", "Quantity": 6},
              Received={"Material": "newencoded", "Category": "Encoded", "Quantity": 1}),
           _e("10:07:00", "Docked", StationName="Test Port", StarSystem="Test Other"),
           _e("10:08:00", "MaterialTrade", TraderType="encoded", Paid={
               "Material": "oldencoded2", "Category": "Encoded", "Quantity": 6},
              Received={"Material": "newencoded2", "Category": "Encoded", "Quantity": 1}),
           _e("10:09:00", "MaterialCollected", Category="Encoded", Name="scanthing", Count=1)]

    def test_where_found_and_trader(self):
        w = tb.where_found(["srvthing", "rawthing", "ringthing", "scanthing", "newencoded", "never"], self.EVS)
        self.assertEqual(w["srvthing"]["from"], "srv")
        self.assertEqual(w["rawthing"]["from"], "raw")
        self.assertEqual(w["ringthing"]["from"], "mining")
        self.assertEqual(w["scanthing"]["from"], "encoded")
        self.assertIsNone(w["srvthing"]["trader"], "a manufactured trader was never used")
        self.assertEqual(w["scanthing"]["trader"],
                         {"station": "Test Port", "system": "Test Other", "ts": "2026-12-11T10:08:00Z"},
                         "the last encoded trade, at the station docked before it")
        self.assertEqual(w["newencoded"]["trader"]["station"], "Test Port")
        self.assertIsNone(w["newencoded"]["from"], "got by trade only")
        self.assertEqual(w["never"], {"from": None, "trader": None})

    def test_first_trade_uses_its_own_station(self):
        w = tb.where_found(["x"], self.EVS[:8] + [_e("10:09:30", "Docked", StationName="Late", StarSystem="L")])
        self.assertIsNone(w["x"]["trader"])
        w = tb.where_found(["newencoded"], self.EVS[:8])
        self.assertEqual(w["newencoded"]["trader"]["station"], "Test Station")


if __name__ == "__main__":
    unittest.main()
