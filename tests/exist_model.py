# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
LN1 (5.2.0): the learnt existence model (existmodel) - every piece of
existence evidence counted per mass code and region, with "~", range and
"learned from n":

  * slot tests (exist_log) count both ways, "not there" names from before
    as misses, phantoms not at all, a candidate EDSM knew as a miss;
  * a route system or a free pick is no slot test (only "met"), but raises
    the highest number known;
  * a cell leans on its parent; a reset leaves out what came before;
  * the planner gives every probe target its chance (deeper probes less, a
    gap below the galaxy map's list end 1);
  * the plugin keeps every slot test: "not there", a phantom, a candidate
    confirmed (pick) or found in a database, a panel sweep;
  * replay of the NAV panel sweep of 05.12.2026 (tests/panel_sweep_2026-12-05.json):
    the picked candidates are hits, the ones inside the swept range not
    picked are misses, the free picks count for nothing;
  * the reality check sets the chance against the outcome;
  * S1+ (5.6.0): mass code a only in its learnt height band - a miss
    outside it is no miss, the planner leaves such boxels out; a cell
    leans on the outcomes OUTSIDE it (no double counting).

    python tests/exist_model.py      (from the plugin folder; no network)
"""
import json
import math
import os
import sys
import tempfile
import time
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import (existmodel as em, learnreset, panel, panelsweep as ps, procgen, survey,  # noqa: E402
                         uithread, wayfinderlive)
from SHBOXSEARCH.boxelplan import K_EMPTY, K_GAP, K_PROBE, Planner, Target, log_test  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import Q_CONFIRMED, Q_JOURNAL, SystemDB  # noqa: E402

FAILS = 0
FIXTURE = os.path.join(HERE, "tests", "panel_sweep_2026-12-05.json")


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    FAILS += 0 if ok else 1


def query(db):
    return lambda q, a: db.cx.execute(q, a).fetchall()


def slot(mc, point, n2):
    g = procgen.boxel_index_of_coords(point[0], point[1], point[2], mc)
    per = 128 >> mc
    name = procgen.make_name(procgen.computed_sector_name(tuple(v // per for v in g)), mc,
                             tuple(v % per for v in g), n2)
    return name, procgen.id64_of_slot(mc, g, n2)


def target(kind, mc, point, n2, p=None):
    name, id64 = slot(mc, point, n2)
    t = Target(name, kind, 0.0, mc=mc, boxel_key=procgen.parse_name(name).boxel_key, n2=n2,
               pos=procgen.decode_id64(id64)["center"], id64=id64)
    t.p = p
    return t


P0 = (1499.53125, -23.3125, -1000.25)       # where the sweep of 05.12. was made


def part_model(d):
    print("the model counts slot tests, not what a route or a pick showed")
    db = SystemDB(os.path.join(d, "m.sqlite"))
    q = query(db)
    m = em.build(q)
    check(m.outcomes() == 0 and abs(m.p("next", 0)["p"] - em.PRIOR["next"][0]) < 1e-9
          and m.p("next", 0)["from"] == "prior", "nothing counted: the prior (%.3f)" % m.p("next", 0)["p"])
    # the galaxy map's "not there" for three next slots of mass code a, a phantom
    for n2 in (1, 2, 3):
        db.mark_absent(slot(0, P0, n2)[0])
    db.mark_phantom(slot(0, P0, 7)[0], "EDSM")
    # a free pick and a route system no database knew: no slot test
    pick, pid = slot(0, (P0[0] + 30, P0[1], P0[2]), 0)
    db.upsert(pick, None, None, None, id64=pid, quality=Q_CONFIRMED, source="fsdtarget")
    route, rid = slot(1, (P0[0] + 60, P0[1], P0[2]), 4)
    db.upsert(route, P0[0] + 60, P0[1], P0[2], id64=rid, quality=Q_JOURNAL, source="navroute")
    db.cx.execute("INSERT INTO absence_proofs(id64, name, service, ts) VALUES (?,?,?,?)", (rid, route, "edd", time.time()))
    known, kid = slot(1, (P0[0] + 90, P0[1], P0[2]), 0)
    db.upsert(known, P0[0] + 90, P0[1], P0[2], id64=kid, quality=Q_JOURNAL, source="navroute")
    db.upsert(known, P0[0] + 90, P0[1], P0[2], id64=kid, source="EDDiscovery")
    db.cx.commit()
    m = em.build(q)
    a = m.p("next", 0)
    check(m.cells.get(("next", 0, "*")) == [0.0, 3.0], "three misses of mass code a, the phantom not: %r"
          % m.cells.get(("next", 0, "*")))
    check(a["p"] < em.PRIOR["next"][0] and a["n"] == 3 and a["from"] == "mc", "misses pull the chance down: %r" % a)
    check(m.outcomes() == 3, "the pick and the route are no slot tests (%d outcomes)" % m.outcomes())
    check(m.met == [1, 2], "met: the route system no database knew, of two the client met (%r)" % m.met)
    check(m.p("next", 3)["n"] == 0 and m.p("next", 3)["from"] == "all", "a mass code without tests: its parent, n 0")
    # slot tests: two hits and a miss of mass code b; an absent name already logged counts once
    for i, (n2, hit) in enumerate(((1, True), (2, True), (3, False))):
        nm = slot(1, P0, n2)[0]
        db.log_exist(nm, 1, "next", 0.1, hit, "pick" if hit else "map", now=time.time() + i)
        if not hit:
            db.mark_absent(nm)
    m = em.build(q)
    check(m.cells.get(("next", 1, "*")) == [2.0, 3.0], "b: two of three slot tests found a system")
    check(m.p("next", 1)["p"] > m.p("next", 0)["p"], "b now pays better than a")
    lo, hi = m.p("next", 1)["low"], m.p("next", 1)["high"]
    check(lo <= m.p("next", 1)["p"] <= hi, "every value with its range (%.3f-%.3f)" % (lo, hi))
    # EN1: a candidate EDSM knew by name exists - but is no find
    db.edsm_names_mark([slot(2, P0, 5)[0], slot(2, P0, 6)[0]], 86400,
                       results={slot(2, P0, 5)[0]: "pos", slot(2, P0, 6)[0]: "no"})
    m = em.build(q)
    check(m.edsm == [1, 2] and m.cells.get(("next", 2, "*")) == [0.0, 1.0], "EDSM knew 1 of 2: one miss for c")
    # region cells lean on the mass code
    m2 = em.build(q, region_of=lambda x, y, z: (7, "R") if x > 0 else None)
    check(("next", 1, 7) not in m2.cells or m2.p("next", 1, 7)["from"] in ("mc", "region"),
          "a region without a positioned system falls back to its mass code")
    m2.add("next", 1, 9, True)
    check(m2.p("next", 1, 9)["from"] == "region" and m2.p("next", 1, 9)["p"] > m2.p("next", 1)["p"],
          "one hit in region 9 lifts it a little above its mass code")
    # the chance of a deeper probe and of a boxel
    p1 = m.p_slot("next", 1)
    check(abs(m.p_slot("next", 1, depth=2) - p1 * p1) < 1e-12, "a probe two above the top needs both slots")
    check(abs(m.p_boxel(1, None, 3) - p1) < 1e-12 and m.p_boxel(1, None, 3, gaps=2) > p1, "a boxel: next slot and gaps")
    # a reset leaves out what came before
    m3 = em.build(q, since=time.time() + 3600)
    check(m3.outcomes() == 0 and m3.met == [0, 0] and m3.edsm == [0, 0], "after a reset: nothing counted")
    # the reality check
    r = m.reality()
    check(r["n"] == 3 and r["gap_pp"] is not None and abs(r["gap_pp"] - 100 * abs(0.1 - 2 / 3)) < 0.1,
          "reality: 3 tests at ~10 %%, 2 found - %.1f points off" % r["gap_pp"])
    s = m.summary()
    check(any(row["mc"] == "b" and row["next"]["n"] == 3 for row in s["rows"]) and s["met"]["n"] == 2,
          "summary per mass code for LEARNING STATUS")
    db.cx.close()


def part_band(d):
    print("S1+: mass code a only in its learnt height band (P-5: per sector layer, a few probes outside)")
    check(procgen.height_band([-30.0] * (procgen.A_BAND_MIN_N - 1)) is None, "too few heights: no band")
    ys = [-45.0 + 10.0 * i / 29 for i in range(30)]          # y -45 .. -35: all in sector layer 31
    band = procgen.height_band(ys)
    check(band == (-45.0 - procgen.A_BAND_MARGIN_LY, -35.0 + procgen.A_BAND_MARGIN_LY), "band with margin %r" % (band,))
    check(procgen.in_band(-500.0, None) and procgen.in_band(-42.0, band) and not procgen.in_band(-200.0, band),
          "no band: everything inside; with it: only the band")
    # P-5: y = -25 is a sector-layer boundary (GALAXY_ORIGIN y -40985 + 32 x 1280)
    check(procgen.sector_layer(-25.1) == 31 and procgen.sector_layer(-25.0) == 32 and procgen.sector_layer(300.0) == 32,
          "sector layers meet at y -25")
    split = [-30.0 + 10.0 * i / 29 for i in range(30)]       # -30 .. -20: 15 below the boundary, 15 above
    check(procgen.height_bands(split) == {}, "a band across two layers: neither has enough heights")
    bands = procgen.height_bands(ys)
    check(bands == {31: band}, "the band belongs to its own layer %r" % (bands,))
    check(not procgen.in_bands(-200.0, bands) and procgen.in_bands(-42.0, bands)
          and procgen.in_bands(-22.0, bands) and procgen.in_bands(300.0, bands) and procgen.in_bands(-200.0, None),
          "only the layer that learnt a band is limited by it")
    keys = ["Synuefe AB-C a%d" % i for i in range(2000)]
    kept = [k for k in keys if procgen.band_probe(k)]
    check(kept == [k for k in keys if procgen.band_probe(k)]
          and 0.07 < len(kept) / len(keys) < 0.13, "about one in %d boxels kept as a probe, the same every run (%d)"
          % (procgen.A_BAND_PROBE_EVERY, len(kept)))
    name, id64 = slot(0, P0, 3)
    _, g, _ = procgen.id64_slot(id64)
    check(procgen.slot_y(name) == procgen.boxel_center(g, 0)[1], "slot_y: the boxel centre's height")
    db = SystemDB(os.path.join(d, "b.sqlite"))
    for i, y in enumerate(ys):           # 30 known a-systems at y -45 .. -35
        nm, i64 = slot(0, (P0[0] + 40 * i, y, P0[2]), 0)
        db.upsert(nm, P0[0] + 40 * i, y, P0[2], id64=i64, source="navroute")
    low = (P0[0], -200.0, P0[2])
    for n2 in (0, 1, 2):                 # the old Synuefe misses: a-slots far below the band
        db.mark_absent(slot(0, low, n2)[0])
    db.log_exist(slot(0, (P0[0], -210.0, P0[2] + 40), 0)[0], 0, "empty", 0.05, True, "pick")
    db.cx.commit()
    m = em.build(query(db))
    check(list(m.a_bands) == [31] and m.a_bands[31][0] < -45 < -35 < m.a_bands[31][1],
          "the model learns the band of layer 31 %r" % (m.a_bands,))
    check(m.cells.get(("empty", 0, "*")) == [1.0, 1.0] and m.cells.get(("next", 0, "*")) is None,
          "misses below the band left out, the find kept: %r" % m.cells)
    check(m.impossible_n == 3, "three impossible misses counted aside (%d)" % m.impossible_n)
    rows = {r["mc"]: r for r in m.summary()["rows"]}
    ba = (rows.get("a") or {}).get("band")
    check(ba is not None and ba["used"] and ba["n"] == 30 and (ba["low"], ba["high"]) == (-45.0, -35.0)
          and ba["margin"] == procgen.A_BAND_MARGIN_LY and ba["layers"] == 1
          and ba["probe_every"] == procgen.A_BAND_PROBE_EVERY,
          "N3 (5.6.0): LEARNING STATUS shows the a band the plan uses (%r)" % (ba,))
    m.bands[1] = (-700.0, 500.0, 12)
    bb = m._band_row(1)
    check(bb is not None and not bb["used"] and bb["margin"] is None and bb["n"] == 12 and bb["layers"] == 0,
          "another mass code: where it was seen, not used by the plan (%r)" % (bb,))
    check(m._band_row(5) is None and m._band_row("*") is None, "no systems seen: no band")
    # no double counting: the mass-code cell leans on the outcomes outside it
    m = em.ExistModel()
    for _ in range(8):
        m.add("empty", 0, None, True)
    base, wt = em.PRIOR["empty"]
    want = (8 + em.W * base) / (8 + em.W)
    check(abs(m.p("empty", 0)["p"] - want) < 1e-9,
          "8 of 8: %.3f, not pulled to the prior twice (%.3f)" % (m.p("empty", 0)["p"], want))
    # the planner leaves out a-boxels outside the band - all but the few kept as probes
    plan = Planner(db).build(low, 40.0, masscodes=(0,), origin=low, probe_depth=1)
    a_slots = [t for t in plan["targets"] if t.mc == 0 and t.kind in (K_EMPTY, K_PROBE)]
    kept = {t.boxel_key for t in a_slots}
    check(plan["boxel_offband"] > 10 * len(kept) / 2 and kept and all(procgen.band_probe(k) for k in kept)
          and plan["boxel_offband_probe"] == len(kept),
          "%d a-boxels below the band, only the %d kept as probes are targets"
          % (plan["boxel_offband"], plan["boxel_offband_probe"]))
    mid = (P0[0], -45.0, P0[2])
    plan = Planner(db).build(mid, 15.0, masscodes=(0,), origin=mid, probe_depth=1)
    empties = {round(t.y) for t in plan["targets"] if t.kind == K_EMPTY and not procgen.band_probe(t.boxel_key)}
    check(empties == {-50, -40, -30} and plan["boxel_offband"] > 0,
          "at the band's edge: the boxels inside it are targets (%r), the ones below not" % empties)
    high = (P0[0], 300.0, P0[2])          # P-5: another sector layer - no a-system known there yet
    plan = Planner(db).build(high, 15.0, masscodes=(0,), origin=high, probe_depth=1)
    check(plan["boxel_offband"] == 0 and any(t.kind == K_EMPTY for t in plan["targets"]),
          "a layer without its own band is not limited by another layer's (%d off band)" % plan["boxel_offband"])
    db.cx.close()


def part_planner(d):
    print("the planner gives every probe target its chance")
    db = SystemDB(os.path.join(d, "p.sqlite"))
    key, mc = "Synuefe RH-U c19", 2
    center = (550.0, -165.0, -205.0)
    for n2 in (1, 2, 4, 5):
        p = procgen.parse_name("%s-%d" % (key, n2))
        g = procgen.boxel_index_of_coords(*center, mc)
        db.upsert("%s-%d" % (key, n2), center[0] + n2 * 0.1, center[1], center[2],
                  id64=procgen.id64_of_slot(mc, g, n2), source="navroute")
        assert p is not None
    model = em.build(query(db))
    plan = Planner(db).build(center, 10.0, masscodes=(mc,), origin=center, probe_depth=2, exist=model)
    probes = {t.n2: t for t in plan["targets"] if t.boxel_key == key and t.kind == K_PROBE}
    gaps = {t.n2: t for t in plan["targets"] if t.boxel_key == key and t.kind == K_GAP}
    pn, pg = model.p_slot("next", mc), model.p_slot("gap", mc)
    check(sorted(probes) == [6, 7] and abs(probes[6].p - pn) < 1e-12 and abs(probes[7].p - pn * pn) < 1e-12,
          "probes 6 and 7: p and p^2 (%.4f, %.4f)" % (probes[6].p, probes[7].p))
    check(sorted(gaps) == [0, 3] and all(abs(t.p - pg) < 1e-12 for t in gaps.values()), "gaps 0 and 3: the gap chance")
    db.close_boxel(key, 8)
    plan = Planner(db).build(center, 10.0, masscodes=(mc,), origin=center, probe_depth=2, exist=model)
    gaps = {t.n2: t.p for t in plan["targets"] if t.boxel_key == key and t.kind == K_GAP}
    check(gaps.get(6) == 1.0 and gaps.get(7) == 1.0 and gaps.get(3) == 1.0,
          "below the galaxy map's list end every gap exists: chance 1 (%r)" % gaps)
    plan = Planner(db).build(center, 10.0, masscodes=(mc,), origin=center, probe_depth=2)
    check(all(t.p is None for t in plan["targets"]), "without a model: no chance, the order of before")
    db.cx.close()


def part_hooks(d):
    print("the plugin keeps every slot test")
    ST.db = SystemDB(os.path.join(d, "h.sqlite"))
    status = []
    panel._set_status = status.append
    panel._refresh = lambda: None
    panel._frame = None
    uithread.config.shutting_down = False
    a = target(K_PROBE, 0, P0, 1, p=0.02)
    b = target(K_EMPTY, 1, P0, 0, p=0.3)
    c = target(K_GAP, 2, P0, 0, p=0.8)
    e = target(K_PROBE, 3, P0, 9, p=0.05)
    ST.probe = [a, b, c, e]
    survey._probe_absent()                                      # "not there" for the head (a)
    row = ST.db.cx.execute("SELECT kind, p, outcome, source FROM exist_log WHERE name=?", (a.name,)).fetchone()
    check(row is not None and tuple(row) == ("next", 0.02, 0, "map"), "not there: a miss with its chance %r"
          % (tuple(row) if row else None,))
    with mock.patch.object(ST.db, "known_elsewhere", return_value="EDSM"):
        survey._probe_absent()                                  # a phantom (b): it exists - no find
    row = ST.db.cx.execute("SELECT kind, outcome, source FROM exist_log WHERE name=?", (b.name,)).fetchone()
    check(row is not None and tuple(row) == ("empty", 0, "known"), "a phantom: no find")
    ST.db.upsert(c.name, *c_pos(c), id64=c.id64, quality=Q_CONFIRMED, source="fsdtarget")
    ST.db.upsert(e.name, *c_pos(e), id64=e.id64, source="EDDiscovery")
    survey._prune_known_probes()
    rows = {r[0]: tuple(r[1:]) for r in ST.db.cx.execute("SELECT name, outcome, source FROM exist_log")}
    check(rows.get(c.name) == (1, "pick") and rows.get(e.name) == (0, "db"),
          "confirmed by a pick: a find; found in a database: none (%r)" % ([rows.get(c.name), rows.get(e.name)],))
    check(not ST.probe, "both left the queue")
    check(not log_test(ST.db, c, False, "map"), "a name counts once (its first outcome)")
    ST.db.cx.close()
    ST.db = None


def c_pos(t):
    return (t.x, t.y, t.z)


class FakeEDD:
    def lookup_id64(self, ids):
        return [dict(zip(("x", "y", "z"), procgen.decode_id64(i)["center"]), id64=i) for i in ids]


def part_replay(d):
    print("replay: the NAV panel sweep of 05.12.2026")
    with open(FIXTURE, encoding="utf-8") as fh:
        events = json.load(fh)["events"]
    ST.db = SystemDB(os.path.join(d, "r.sqlite"))
    ST.active = True
    picks = [e for e in events if e["event"] == "FSDTarget"]
    jump = next(e for e in events if e["event"] == "FSDJump")
    here = tuple(jump["StarPos"])
    check(len(picks) >= 40 and jump["StarSystem"] == "Col 132 Sector VT-X c2-1", "%d picks after the jump to %s"
          % (len(picks), jump["StarSystem"]))
    # the plan before: three picked a-boxel slots were candidates, and one a slot
    # of a boxel wholly inside the swept range that nobody picked
    names = {e["Name"] for e in picks}
    cand = []
    for e in picks:
        p = procgen.parse_name(e["Name"])
        if p is not None and p.mc == 0 and len(cand) < 3:
            t = Target(e["Name"], K_PROBE, 0.0, mc=0, boxel_key=p.boxel_key, n2=p.n2,
                       pos=procgen.decode_id64(e["SystemAddress"])["center"], id64=e["SystemAddress"])
            t.p = 0.02
            cand.append(t)
    free = None
    for n2 in range(0, 6):
        t = target(K_PROBE, 0, here, n2, p=0.02)
        if t.name not in names and ps.fully_inside(t, here, ps.panel_ly()):
            free = t
            break
    check(len(cand) == 3 and free is not None, "candidates: %s; not picked: %s"
          % ([t.name for t in cand], free and free.name))
    ST.probe = cand + [free]
    ps.on_arrival(jump)
    with mock.patch.object(wayfinderlive.eddcheck, "_edd", return_value=FakeEDD()):
        for e in picks:
            ps.note_target(e)
            ps._confirm(e["Name"], int(e["SystemAddress"]), e.get("StarClass"), True)
    uithread._ui_drain()
    ps._close("plugin")
    uithread._ui_drain()
    rows = {r[0]: tuple(r[1:]) for r in ST.db.cx.execute("SELECT name, outcome, source FROM exist_log")}
    check(all(rows.get(t.name) == (1, "pick") for t in cand), "the three picked candidates: finds")
    check(rows.get(free.name) == (0, "panel"), "inside the range, not picked: a miss of the sweep")
    check(len(rows) == 4, "the %d other picks are no slot tests (%d kept)" % (len(picks) - 3, len(rows)))
    m = em.build(query(ST.db))
    check(m.cells.get(("next", 0, "*")) == [3.0, 4.0], "the model: 3 of 4 slot tests of mass code a")
    s = m.summary()
    rng = s["panel"]["range"]
    check(rng is not None and rng <= ps.panel_ly() + 5 and s["panel"]["n"] >= 30,
          "panel range seen ~%.1f ly from %d picks (boxel centres here)" % (rng or 0, s["panel"]["n"]))
    far = max((math.dist(here, procgen.decode_id64(int(e["SystemAddress"]))["center"]) for e in picks))
    check(far > rng, "a pick farther than the panel's range plus 5 is not learnt (%.1f ly)" % far)
    ST.db.cx.close()
    ST.db = None
    ST.active = False


def part_reset(d):
    print("the reset part")
    path = os.path.join(d, learnreset.FILE_NAME)
    check("exist" in learnreset.PARTS and learnreset.load(path)["exist"] is None, "exist: a model that can be reset")
    learnreset.mark(path, "exist", 1234.0)
    check(learnreset.since(learnreset.load(path), "exist") == 1234.0, "its mark is kept")


def main():
    with tempfile.TemporaryDirectory() as d:
        part_model(d)
        part_planner(d)
        part_band(d)
        part_hooks(d)
        part_replay(d)
        part_reset(d)
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
