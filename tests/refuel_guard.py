# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS3 (5.4.0): a ship without a fuel scoop is sent to its own refuel points
first - stations and carriers it docked at (the plugin database), the own
carrier and the FIS favourites' known carriers - with a pad it fits.

The 10.12.2026 Panther sequence (tests/fixture_1012.py): a Panther Mk II
(L pad, no scoop) with 5 jumps of fuel left, an outpost 10 ly away (M pad
only), a rock 31 ly away (L pad) and a carrier seen 10 days ago. Offline:
nothing is asked online here.

    python tests/refuel_guard.py      (from the plugin folder)
"""
import json
import os
import re
import shutil
import sys
import tempfile

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import fuelguard, fuelsafe as fsm, maintenance, panel, refuel, survey, systasks, uithread  # noqa: E402
from SHBOXSEARCH import refuelguard, taskstrip  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
import fixture_1012 as fx  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


TMP = tempfile.mkdtemp(prefix="shbox-refuel-")
UI = []
uithread._ui = UI.append                   # record; no Tk
REQ = []
taskstrip.request = lambda: REQ.append(1)  # record; the task flow is not built here
refuelguard._now = lambda: fx.NOW
refuelguard.FAV_FILE = os.path.join(TMP, "favourites.json")
ST.net.offline = True
ST.carrier = None


def fresh_db(name, events=()):
    db = SystemDB(os.path.join(TMP, name))
    for e in events:
        db.ingest_journal_event(e)
    return db


def setup(level=75.0, db=None):
    ST.db = db
    ST.fuel = fx.panther_fs(level)
    ST.cur_pos = fx.HERE
    fuelguard.WATCH.refuel = None


def line():
    out = fuelguard.lines(fsm.IN_SHIP)
    return out[0][0] if out else ""


try:
    print("NS3: Docked events into the plugin database")
    evs = fx.docked_events()
    db = fresh_db("rock.sqlite", evs + evs)
    rows = refuel.local_rows(db.cx, fx.HERE, 100.0)
    check(sorted(r["pad"] for r in rows) == ["L", "L", "M"], "3 points, pads L, M, L: %s" % [r["pad"] for r in rows])
    check(len({r["market_id"] for r in rows}) == 3, "no duplicates after two ingests")
    rock = next((r for r in rows if r["name"] == "Fixture Rock"), {})
    check(rock.get("system") == "Fixture A" and rock.get("x") == 31.0 and rock.get("refuel") is True
          and rock.get("source") == "journal" and "repair" in rock.get("services", []),
          "the rock: system, position from systems, refuel, source journal")
    db.keep_refuel_point(dict(refuel.point_from_docked(fx.ROCK, None), market_id=None, name="No Market"))
    check(not any(r["name"] == "No Market" for r in refuel.local_rows(db.cx, fx.HERE, 100.0)),
          "a point without MarketID is not kept")
    check(refuel.local_rows(db.cx, (500.0, 0.0, 0.0), 50.0) == [], "the cube: nothing 500 ly away")

    class Broken:
        def execute(self, *a):
            raise __import__("sqlite3").OperationalError("no such table: refuel_points")
    check(refuel.local_rows(Broken(), fx.HERE, 100.0) == [], "an older database: []")
    check("upgrade_54_refuel" in maintenance.REPLAY_TAGS, "replay tag upgrade_54_refuel")

    print("NS3: local first - the Panther goes to the rock, never to the outpost")
    setup(75.0, db)
    check(ST.fuel.jumps_left == 5, "5 jumps left")
    fuelguard.refresh()
    best = refuelguard.best() or {}
    check(best.get("name") == "Fixture Rock", "best: %s" % best.get("name"))
    check((fuelguard.WATCH.refuel or {}).get("name") == "Fixture Rock", "WATCH.refuel is the rock")
    check(UI == [panel._refresh], "one panel update through uithread._ui")
    check(fuelguard.WATCH.pos == refuelguard.STATE["pos"] == fx.HERE, "M1: WATCH.pos is the position of the check")
    check(REQ == [1], "M3: a changed result builds the task flow again: %s" % REQ)
    fuelguard.refresh()
    check(REQ == [1], "M3: the same result again - no new build: %s" % REQ)
    ln = line()
    check(ln == "FUEL LOW ~5 JUMPS - REFUEL Fixture A 31 LY" and len(ln) == 42, "overlay: %r" % ln)
    check("SCOOP HERE" not in ln and "KGBFOAM" not in ln and "NO SCOOP" not in ln, "no scoop advice in the line")
    check(all(p.get("name") != "Fixture Post" for p in refuelguard.STATE["near"]), "the outpost (M) is never listed")
    check(all(p.get("name") != "X1X-11X" for p in refuelguard.STATE["near"]), "the 10-day-old carrier is not listed")
    ST.cur_pos = (1.0, 0.0, 0.0)
    check(refuelguard.best() is None, "best() only for the position it was found at")
    ST.cur_pos = fx.HERE

    print("NS3: critical - the name is cut, the distance stays")
    setup(30.0, db)
    fuelguard.refresh()
    ln = line()
    check(ln == "FUEL CRITICAL 2 JUMPS - REFUEL Fixture 31 LY" and len(ln) == 44, "overlay: %r" % ln)
    text = panel._fuel_text()
    check("no fuel scoop" in text and "refuel: Fixture Rock in Fixture A 31 ly (L pad)" in text, "panel: %s" % text)
    p = {"name": "Far", "system": fx.LONG, "dist": 123.4, "pad": "L"}
    lo = fsm.overlay_lines("critical", 2, None, None, fsm.IN_SHIP, 99.0, scoop=False, refuel=p)[0][0]
    check(len(lo) <= 44 and lo.endswith(" 123 LY") and lo.startswith("FUEL CRITICAL 2 JUMPS - REFUEL Fixtur "),
          "a 30-character name: %r" % lo)
    lo = fsm.overlay_lines("low", 5, None, None, fsm.IN_SHIP, 99.0, scoop=False, refuel=dict(p, dist=0.0))[0][0]
    check(lo == "FUEL LOW ~5 JUMPS - REFUEL HERE", "at the point: %r" % lo)
    lo = fsm.overlay_lines("low", 5, None, None, fsm.IN_SHIP, 99.0, scoop=True, refuel=p)[0][0]
    check(lo == "FUEL LOW ~5 JUMPS - NO KNOWN SCOOP STAR", "with a scoop the refuel point changes nothing: %r" % lo)

    print("NS3: the fuel stop at 2 jumps")
    t = fuelguard.stop_target()
    check(t is not None and t.kind == fuelguard.K_FUEL and t.name == "Fixture A" and "L pad" in t.detail
          and t.x == 31.0, "flight target: %r" % ((t.name, t.detail, t.x) if t else None,))
    ST.cur_pos = rock_pos = (31.0, 0.0, 0.0)
    fuelguard.refresh()
    t = fuelguard.stop_target()
    check(t is not None and t.name == "Fixture A" and t.dist_origin == 0.0 and fuelguard.WATCH.pos == rock_pos,
          "M2: in the refuel system (distance 0) the flight target stays: %r"
          % ((t.name, t.dist_origin) if t else None,))
    setup(75.0, db)
    fuelguard.refresh()
    check(fuelguard.stop_target() is None, "at 5 jumps: no flight target yet")

    print("NS3: the panel's button copies the refuel system")
    copied, said = [], []
    orig_copy, orig_status = survey._copy, panel._set_status
    survey._copy, panel._set_status = copied.append, said.append
    try:
        fuelguard.copy_scoop()
    finally:
        survey._copy, panel._set_status = orig_copy, orig_status
    check(copied == ["Fixture A"] and not said, "copied: %s %s" % (copied, said))

    print("NS3: the button's text follows the fuel scoop (M4)")

    class Btn:
        def __init__(self):
            self.calls = []

        def config(self, **kw):
            self.calls.append(kw)
    btn, orig_btn, orig_fuel = Btn(), panel._btn_scoop, ST.fuel
    panel._btn_scoop = btn
    try:
        for scoop in (False, True, None):
            ST.fuel = fx.panther_fs(75.0)
            ST.fuel.scoop = scoop
            panel._refresh_scoop_button()
        ST.fuel = None
        panel._refresh_scoop_button()
    finally:
        panel._btn_scoop, ST.fuel = orig_btn, orig_fuel
    check(btn.calls == [{"text": "refuel"}, {"text": "scoop"}, {"text": "scoop"}, {"text": "scoop"}],
          "scoop False -> refuel, True / None / no fuel data -> scoop: %s" % btn.calls)

    print("NS3: the favourites' known carriers")
    with open(refuelguard.FAV_FILE, "w", encoding="utf-8") as fh:
        json.dump(fx.FAVS, fh)
    db.fid = "F1"
    setup(75.0, db)
    fuelguard.refresh()
    best = refuelguard.best() or {}
    check(best.get("name") == "Y2Y-22Y" and best.get("dist") == 25.0,
          "best: %s %s" % (best.get("name"), best.get("dist")))
    check(all(p.get("name") != "Z3Z-33Z" for p in refuelguard.STATE["near"]), "Z3Z (squadron) never listed")
    dup = fresh_db("dup.sqlite", fx.docked_events() + fx._pair(
        "Fixture E", 1005, (25.0, 0.0, 0.0), fx.NOW - 86400,
        fx._docked("Y2Y-22Y", "FleetCarrier", "Fixture E", 1005, 3005, None, fx.NOW - 86400)))
    dup.fid = "F1"
    setup(75.0, dup)
    fuelguard.refresh()
    y2y = [p.get("source") for p in refuelguard.STATE["near"] if p.get("name") == "Y2Y-22Y"]
    check(y2y == ["journal"], "final review M11: docked at and a favourite - listed once, the journal's (%s)" % y2y)
    dup.cx.close()
    setup(75.0, db)
    with open(refuelguard.FAV_FILE, "w", encoding="utf-8") as fh:
        fh.write("{broken")
    fuelguard.refresh()
    check((refuelguard.best() or {}).get("name") == "Fixture Rock", "a broken favourites file counts as empty")
    os.remove(refuelguard.FAV_FILE)
    db.fid = None

    print("NS3: the own carrier counts where it is now")
    with db.cx:
        db.cx.execute("UPDATE refuel_points SET ts = ? WHERE name = 'X1X-11X'", (fx.NOW - 60 * 86400,))
    ST.carrier = {"system": "Fixture Z", "coords": (5.0, 0.0, 0.0), "id64": 1999, "callsign": "X1X-11X"}
    fuelguard.refresh()
    best = refuelguard.best() or {}
    check(best.get("name") == "X1X-11X" and best.get("dist") == 5.0 and best.get("system") == "Fixture Z",
          "own carrier at its current position: %s" % best)
    check(sum(1 for p in refuelguard.STATE["near"] if p.get("name") == "X1X-11X") == 1, "listed once")

    print("final review I2: the own carrier's favourites entry (an old spot) never counts")
    stale = {"commanders": {"F1": {"favourites": {}, "markets": {}, "online": {
        "X1X-11X": {"system": "Old Spot", "pos": [8.0, 0.0, 0.0], "ts": fx.iso(fx.NOW - 60 * 86400),
                    "access": "none", "services": ["refuel"]}}}}}
    with open(refuelguard.FAV_FILE, "w", encoding="utf-8") as fh:
        json.dump(stale, fh)
    db.fid = "F1"
    ST.carrier = {"system": "Far Away", "coords": (150.0, 0.0, 0.0), "id64": 1998, "callsign": "X1X-11X"}
    fuelguard.refresh()
    best = refuelguard.best() or {}
    own = [p.get("dist") for p in refuelguard.STATE["near"] if p.get("name") == "X1X-11X"]
    check(best.get("name") == "Fixture Rock" and own == [150.0],
          "60 days old, access none, 8 ly: not listed; the own carrier only where it is now (150 ly: %s); "
          "the rock is best (%s %s)" % (own, best.get("name"), best.get("dist")))
    os.remove(refuelguard.FAV_FILE)
    db.fid = None
    ST.carrier = None

    print("NS3: source - no import cycle")
    with open(os.path.join(os.path.dirname(HERE_DIR), "refuelguard.py"), encoding="utf-8") as fh:
        src = fh.read()
    imports = [ln for ln in src.splitlines() if re.match(r"\s*(from|import)\s", ln)]
    check(not any(re.search(r"\b(fuelguard|panel|wayfinder\w*)\b", ln) for ln in imports),
          "refuelguard imports neither fuelguard, panel nor wayfinder (final review I3: the caller cuts the reach): %s"
          % imports)

    print("NS3: nothing known - the NS1 text, nothing asked online")
    setup(75.0, fresh_db("empty.sqlite"))
    fuelguard.refresh()
    ln = line()
    check("NO SCOOP: DOCK TO REFUEL" in ln, "overlay: %r" % ln)
    check(refuelguard.best() is None and fuelguard.WATCH.refuel is None, "no point")
    check(ST.net.calls == {}, "no network call: %s" % ST.net.calls)
    check(fuelguard.stop_target() is None, "no flight target")
    said = []
    panel._set_status, orig_status = said.append, panel._set_status
    try:
        fuelguard.copy_scoop()
    finally:
        panel._set_status = orig_status
    check(said and "no fuel scoop" in said[0], "button: %s" % said)

    print("NS3: the task flow")
    al = systasks.Alerts()
    al.low_fuel = True
    pt = {"name": "Fixture Rock", "system": "Fixture A", "dist": 31.0, "pad": "L", "services": ["refuel"]}
    lvl, items = systasks._nn_fuel(al.facts(5, False, refuel=pt)["fuel"])
    want = systasks.msg("fuel_refuel_at", name="Fixture Rock", system="Fixture A", ly="31.0")
    check(want in items and systasks.msg("fuel_scoop_any") not in items, "refuel at the rock: %s" % items)
    check(systasks.render(want) == "Refuel: Fixture Rock · Fixture A · 31.0 ly", systasks.render(want))
    lvl, items = systasks._nn_fuel(al.facts(5, False, refuel=False)["fuel"])
    check(systasks.msg("fuel_refuel_none") in items and systasks.msg("fuel_no_scoop") in items,
          "searched, none: %s" % items)
    lvl, items = systasks._nn_fuel(al.facts(5, False)["fuel"])
    check(systasks.msg("fuel_no_scoop") in items and systasks.msg("fuel_refuel_none") not in items,
          "not searched: as NS1")
    check("refuel" not in al.facts(5, True, refuel=pt)["fuel"], "with a scoop: no refuel fact")
    lvl, items = systasks._nn_fuel(al.facts(5, False, refuel=dict(pt, system=None))["fuel"])
    text = [systasks.render(i) for i in items if i["t"] == systasks.MSG["fuel_refuel_at"]]
    check(text and "None" not in text[0], "M5: a point without a system never says None: %s" % text)
finally:
    for d in (ST.db, globals().get("db")):
        try:
            d.cx.close()
        except Exception:
            pass
    ST.db = None
    shutil.rmtree(TMP, ignore_errors=True)

print("refuel guard: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
