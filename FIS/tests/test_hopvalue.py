# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""LN3 (5.2.0): NEXT HOP and WAYFINDER by expected value - the chance of at
least one find at a hop: its body odds and the unswept boxels that come
wholly into the NAV panel's range there; dead ends last, at low fuel the
scoopable first; a stored panel sweep (the one of 05.12.2026) takes its
boxels out of the value."""

import math
import os
import sqlite3
import tempfile
import time
import unittest

from fis import hopvalue, nexthop
from fis.config import Config
from fis.data import Database
from fis.model import plugin
from tests import fixtures as fx

HERE = (1499.53125, -23.3125, -1000.25)      # Col 132 Sector VT-X c2-1, the sweep of 05.12.2026


class FakeModel:
    """p_boxel 10 % for every boxel; outcomes n as given; panel range seen."""

    def __init__(self, n=12, rng=19.4):
        self.n, self.rng, self.asked = n, rng, []

    def p(self, kind, mc, region=None):
        return {"p": 0.1, "n": self.n}

    def p_boxel(self, mc, region, top, gaps=0):
        self.asked.append((mc, top))
        return 0.1

    def summary(self):
        return {"panel": {"range": self.rng, "n": 40}}


def _cfg():
    cfg = Config()
    cfg.plugin_dir = fx.PLUGIN_DIR
    cfg.use_plugin_path()


def _hop(name, pos, p=8.0, star="M"):
    return {"name": name, "ly": round(math.dist(HERE, pos), 2), "odds": {"p": p, "n": 3}, "star_class": star,
            "_pos": pos, "_rank": 1}


def _rank(rows, **kw):
    args = dict(pg=plugin().procgen, model=FakeModel(), region_of=None, here=HERE, rng=20.0, panel=20.0,
                wide=[], done=set(), sw=[])
    args.update(kw)
    return hopvalue.rank(rows, **args)


class RankTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _cfg()

    def test_boxels_outside_the_height_band_do_not_count(self):
        """22.12.2026: the plan leaves out mass-code-a boxels at heights where no such system exists;
        NEXT HOP promised a find there (0.97 where 0.15 was right)."""
        def value(bands):
            m = FakeModel()
            m.a_bands = bands
            hop = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
            _rank([hop], model=m)
            return hop["gain"]["boxels"], {mc for mc, _ in m.asked}
        pg = plugin().procgen
        layers = {pg.sector_layer(HERE[1] + d) for d in range(-60, 61, 5)}
        n_all, asked = value({})
        self.assertIn(0, asked)
        n_none, asked = value({layer: (5000.0, 5001.0) for layer in layers})
        self.assertNotIn(0, asked, "no mass-code-a boxel lies inside such a band")
        self.assertLess(n_none, n_all)
        self.assertEqual(value({layer: (-9000.0, 9000.0) for layer in layers})[0], n_all)

    def test_new_boxels_in_panel_range_win(self):
        # the same body odds: the hop 18 ly out brings boxels the panel does not show here
        near = _hop("Near", (HERE[0] + 1.0, HERE[1], HERE[2]))
        far = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
        info = _rank([near, far])
        self.assertEqual(info["valued"], 2)
        self.assertGreater(far["gain"]["boxels"], near["gain"]["boxels"])
        self.assertEqual([far["name"], near["name"]], [h["name"] for h in [far, near]])
        k = far["gain"]["boxels"]
        self.assertAlmostEqual(far["value"], round(1 - 0.92 * 0.9 ** k, 4), places=4)   # at least one find
        self.assertEqual(far["gain"]["n"], 12)                     # learnt, not assumed

    def test_sorted_by_value(self):
        rows = [_hop("Near", (HERE[0] + 1.0, HERE[1], HERE[2])), _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))]
        _rank(rows)
        self.assertEqual([h["name"] for h in rows], ["Far", "Near"])

    def test_a_sweep_takes_its_boxels_out(self):
        far = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
        _rank([far])
        before = far["gain"]["boxels"]
        far2 = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
        sweep = {"x": far2["_pos"][0], "y": far2["_pos"][1], "z": far2["_pos"][2], "radius": 20.0, "margin": 2.0}
        _rank([far2], sw=[sweep])                     # swept there already: nothing new to see
        self.assertGreater(before, 0)
        self.assertEqual(far2["gain"]["boxels"], 0)
        self.assertAlmostEqual(far2["value"], 0.08, places=4)

    def test_complete_boxels_and_assumed(self):
        far = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
        _rank([far], model=FakeModel(n=0))
        self.assertEqual(far["gain"]["n"], 0)                      # the browser says "(assumed)"
        pg = plugin().procgen
        keys = set()
        for mc in hopvalue.GAIN_MCS:
            for g in pg.boxels_in_sphere(mc, far["_pos"], 18.0):
                keys |= {pg.boxel_key_of(n, mc, rel) for n, rel in pg.boxel_labels(g, mc)}
        far2 = _hop("Far", (HERE[0] + 18.0, HERE[1], HERE[2]))
        _rank([far2], done=keys)
        self.assertEqual(far2["gain"]["boxels"], 0)

    def test_dead_end_last(self):
        a = _hop("Lonely", (HERE[0] + 18.0, HERE[1], HERE[2]), p=30.0)
        b = _hop("Linked", (HERE[0] - 5.0, HERE[1], HERE[2]), p=1.0)
        # systems known around: three beyond Linked, none within 20 ly of Lonely but the way back
        wide = [{"name": "W%d" % i, "x": HERE[0] - 20.0 - i, "y": HERE[1], "z": HERE[2]} for i in range(3)]
        wide += [{"name": "Here", "x": HERE[0], "y": HERE[1], "z": HERE[2]}]
        rows = [a, b]
        _rank(rows, wide=wide, cur_name="Here")
        self.assertTrue(a["dead_end"])
        self.assertFalse(b["dead_end"])
        self.assertEqual([h["name"] for h in rows], ["Linked", "Lonely"])

    def test_no_dead_end_where_nothing_is_known(self):
        a = _hop("Lonely", (HERE[0] + 18.0, HERE[1], HERE[2]))
        _rank([a], wide=[])
        self.assertFalse(a["dead_end"])                            # nothing known: no verdict

    def test_low_fuel_scoopable_first(self):
        a = _hop("Rich", (HERE[0] + 18.0, HERE[1], HERE[2]), p=40.0, star="DA")
        b = _hop("Scoop", (HERE[0] + 3.0, HERE[1], HERE[2]), p=1.0, star="K")
        ds = plugin().deepspace
        rows = [a, b]
        _rank(rows, fuel_level="low", scoopable=ds.is_scoopable)
        self.assertEqual([h["name"] for h in rows], ["Scoop", "Rich"])
        self.assertEqual((rows[0]["scoop"], rows[1]["scoop"]), (True, False))
        rows = [_hop("Rich", a["_pos"], p=40.0, star="DA"), _hop("Scoop", b["_pos"], p=1.0, star="K")]
        _rank(rows, fuel_level=None, scoopable=ds.is_scoopable)
        self.assertEqual(rows[0]["name"], "Rich")                  # enough fuel: the value decides

    def test_without_model_the_old_order(self):
        rows = [_hop("A", (HERE[0] + 1.0, HERE[1], HERE[2]), p=9.0), _hop("B", (HERE[0] + 18.0, HERE[1], HERE[2]), p=3.0)]
        info = _rank(rows, model=None)
        self.assertEqual((info["valued"], [h["name"] for h in rows]), (0, ["A", "B"]))
        self.assertIsNone(rows[0]["value"])

    def test_panel_range(self):
        self.assertEqual(hopvalue.panel_range(FakeModel(rng=19.4), 20.0), 19.4)
        self.assertEqual(hopvalue.panel_range(FakeModel(rng=60.0), 20.0), 20.0)     # not a panel pick
        self.assertEqual(hopvalue.panel_range(None, 20.0), 20.0)


class DbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _cfg()
        cls.tmp = tempfile.mkdtemp(prefix="fis-hv-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cx = sqlite3.connect(path)
        cx.execute("CREATE TABLE IF NOT EXISTS panel_sweeps (ts REAL, x REAL, y REAL, z REAL, radius REAL, "
                   "margin REAL, system TEXT, game_version TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        cx.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('game_version', '4.3')")
        now = time.time()
        cx.executemany("INSERT INTO panel_sweeps VALUES (?,?,?,?,?,?,?,?)",
                       [(now - 60, HERE[0], HERE[1], HERE[2], 20.0, 2.0, "Col 132 Sector VT-X c2-1", "4.3"),
                        (now - 91 * 86400, 0.0, 0.0, 0.0, 20.0, 2.0, "old", "4.3"),
                        (now - 60, 5.0, 5.0, 5.0, 20.0, 2.0, "patch", "4.2")])
        cx.executemany("INSERT INTO systems (name,id64,x,y,z,quality,star_class,visited,sources) VALUES "
                       "(?,?,?,?,?,?,?,?,?)",
                       [("Testia AB-C d1-9", 1000009, 110.0, -20.0, 50.0, 30, "K", 0, "spansh")])
        cx.commit()
        cx.close()
        cls.db = Database(path)

    def test_sweeps_expire_like_not_there(self):
        sw = hopvalue.sweeps(self.db)
        self.assertEqual([round(s["x"], 2) for s in sw], [round(HERE[0], 2)])   # 90 days and a patch: gone

    def test_nexthop_rows_carry_value_and_reason(self):
        live = {"system": {"name": fx.SYS, "pos": [100.0, -20.0, 50.0]}, "ship": {"max_jump": 30.0}}
        out = nexthop.build_nexthop(self.db, live)
        self.assertTrue(out["rows"])
        for h in out["rows"]:
            self.assertNotIn("_pos", h)
            self.assertIn("dead_end", h)
            self.assertEqual(h["id"], self.db.system_by_name(h["name"])["id64"], "a pick on the map finds its facts by it")
            if out["value"] and out["value"]["valued"]:
                self.assertIn("gain", h)
        if out["best"] is not None:
            self.assertEqual(out["best"]["name"], out["rows"][0]["name"])

    def test_best_for_wayfinder_cached(self):
        live = {"system": {"name": fx.SYS, "pos": [100.0, -20.0, 50.0]}, "ship": {"max_jump": 30.0}, "unrouted": 2}
        a = nexthop.best_for_wayfinder(self.db, live, now=1000.0)
        calls = []
        keep = nexthop.build_nexthop
        nexthop.build_nexthop = lambda *x, **k: calls.append(1) or {"best": None}
        try:
            self.assertEqual(nexthop.best_for_wayfinder(self.db, live, now=1005.0), a)     # within 10 s: kept
            nexthop.best_for_wayfinder(self.db, live, now=1011.0)
        finally:
            nexthop.build_nexthop = keep
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
