# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SG2 (5.2.0): fuel safety - warning at 5 jumps, fuel stop at 2, the nearest
scoop star the fuel still reaches (plugin database only), the "~" share per
mass code, the overlay line that stands out only at its onset, and the
scoopable star classes (AeBe and MS are not)."""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import deepspace as ds  # noqa: E402
import fuelsafe as fsm  # noqa: E402
import sysdb  # noqa: E402

IN_SHIP, DOCKED = fsm.IN_SHIP, fsm.DOCKED


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return fh.read()


def _fuel(level):
    """A ship with 50 ly range and a 32 t tank; 5 t per full jump (prior power 2.75)."""
    fs = ds.FuelState(capacity=32.0, level=level, max_jump=50.0, jumps=[(50.0, 5.0)] * 5)
    return fs


def classes():
    for sc in ("K", "G", "B", "F", "O", "A", "M", "M_RedGiant", "K_OrangeGiant", "B_BlueWhiteSuperGiant"):
        assert ds.is_scoopable(sc), sc
    for sc in ("AeBe", "MS", "TTS", "DA", "N", "H", "L", "T", "Y", "W", "C", "S", "", None):
        assert not ds.is_scoopable(sc), sc


def levels():
    assert fsm.level_of(None) is None and fsm.level_of(6) is None
    assert fsm.level_of(5) == "low" and fsm.level_of(3) == "low"
    assert fsm.level_of(2) == "critical" and fsm.level_of(0) == "critical"
    assert _fuel(32.0).jumps_left == 6
    assert _fuel(22.0).jumps_left == 4 and fsm.level_of(_fuel(22.0).jumps_left) == "low"
    assert _fuel(9.0).jumps_left == 1
    # 22.12.2026: a full tank is never low - a Type-11's 32 t hold five full jumps, 30.8 t read "fuel low"
    big = ds.FuelState(capacity=32.0, level=30.8, max_jump=50.0, jumps=[(50.0, 6.0)] * 5)
    assert big.jumps_left == 5 and big.topped and big.warning() is None
    assert fsm.level_of(big.jumps_left, big.topped) is None and fsm.level_of(5, False) == "low"
    big.level = 25.9                            # one full jump is missing: low, as before
    assert not big.topped and "fuel low" in big.warning() and fsm.level_of(big.jumps_left, big.topped) == "low"
    tiny = ds.FuelState(capacity=8.0, level=8.0, max_jump=50.0, jumps=[(50.0, 5.0)] * 5)
    assert tiny.topped and fsm.level_of(tiny.jumps_left, tiny.topped) == "critical", "critical stays critical"
    assert fsm.safe_range(_fuel(22.0)) == 200.0
    r = fsm.one_jump_reach(_fuel(3.0))          # less than one full jump: 50 * 0.6 ** (1/2.75)
    assert abs(r - 50.0 * 0.6 ** (1 / 2.75)) < 0.05, r
    assert fsm.safe_range(_fuel(3.0)) == r


def _db():
    cx = sqlite3.connect(":memory:")
    cx.executescript(sysdb.SCHEMA)
    rows = [("Near Brown", 8, 0.0, 0.0, 10.0, "L"),         # nearest, not scoopable
            ("Herbig", 9, 0.0, 0.0, 12.0, "AeBe"),          # not scoopable either
            ("Kay", 10, 0.0, 0.0, 30.0, "K"),               # the one
            ("Far Gee", 11, 0.0, 0.0, 90.0, "G"),           # out of reach at 1 jump
            ("Unknown", 12, 0.0, 0.0, 5.0, None)]
    cx.executemany("INSERT INTO systems (name, id64, x, y, z, star_class) VALUES (?,?,?,?,?,?)", rows)
    # a system known only from its arrival star's scan
    cx.execute("INSERT INTO systems (name, id64, x, y, z) VALUES ('Scanned', 17, 0, 20, 0)")
    cx.execute("INSERT INTO bodies (sys_id64, body_id, name, kind, star_type, arrival_ls) "
               "VALUES (17, 0, 'Scanned', 'Star', 'M', 0)")
    return cx


def nearest():
    cx = _db()
    rows = fsm.scoop_rows(cx, (0.0, 0.0, 0.0), 100.0)
    assert {r["name"] for r in rows} == {"Near Brown", "Herbig", "Kay", "Far Gee", "Scanned"}, rows
    assert next(r for r in rows if r["name"] == "Scanned")["source"] == "scan"
    n = fsm.nearest_scoop(rows, (0.0, 0.0, 0.0), 50.0)
    assert n["name"] == "Scanned" and n["dist"] == 20.0, n       # M from the scan, 20 ly
    rows = [r for r in rows if r["name"] != "Scanned"]
    n = fsm.nearest_scoop(rows, (0.0, 0.0, 0.0), 50.0)
    assert n["name"] == "Kay" and n["dist"] == 30.0, n            # L and AeBe skipped
    assert fsm.nearest_scoop(rows, (0.0, 0.0, 0.0), 25.0) is None  # Kay out of reach
    here = fsm.nearest_scoop(rows, (0.0, 0.0, 30.0), 5.0)
    assert here["name"] == "Kay" and here["dist"] == 0.0
    # test 04.12.: in Kay, but at a far companion 405 428 ls out - a jump to the
    # next scoop star beats the supercruise back; with none in reach: Kay, far
    assert fsm.nearest_scoop(rows, (0.0, 0.0, 30.0), 5.0, here_ls=900.0)["dist"] == 0.0, "near the star: here"
    far = fsm.nearest_scoop(rows, (0.0, 0.0, 30.0), 5.0, here_ls=405428.0)
    assert far["name"] == "Kay" and far["dist"] == 0.0 and far["far_ls"] == 405428.0, far
    rows2 = rows + [{"name": "Next Em", "id64": 99, "x": 0.0, "y": 0.0, "z": 34.0, "star_class": "M"}]
    jump = fsm.nearest_scoop(rows2, (0.0, 0.0, 30.0), 5.0, here_ls=405428.0)
    assert jump["name"] == "Next Em" and jump["dist"] == 4.0 and "far_ls" not in jump, jump
    assert fsm.nearest_scoop(rows2, (0.0, 0.0, 30.0), 5.0)["name"] == "Kay", "position in the system unknown: here"
    # mass code share: id64 & 7 = 0..7
    share = fsm.masscode_share([(8, "L"), (9, "AeBe"), (10, "K"), (11, "G"), (12, None), (17, "M")])
    assert share == {0: (0, 1), 1: (1, 2), 2: (1, 1), 3: (1, 1)}, share   # 9 AeBe and 17 M: mass code 1
    est = fsm.estimate_here(share, 2)         # mass code c seen once: below 5 -> over all
    assert est["mc"] is None and est["n"] == 5 and abs(est["p"] - 3 / 5.0) < 1e-9, est
    big = fsm.estimate_here({2: (4, 8)}, 2)
    assert big == {"p": 0.5, "n": 8, "mc": 2}
    assert fsm.estimate_here({}, 2) is None


def stop_and_overlay():
    near = {"name": "Kay", "dist": 30.0, "star_class": "K"}
    assert fsm.fuel_stop(3, near) is None, "3 jumps: only the warning"
    s = fsm.fuel_stop(2, near)
    assert s["name"] == "Kay" and "2 full-range jumps left" in s["reason"] and "(K)" in s["reason"]
    assert fsm.fuel_stop(1, dict(near, dist=0.0)) is None, "at a scoop star already"
    far = dict(near, dist=0.0, far_ls=405428.0)
    assert fsm._where(far, None) == "SCOOP ARRIVAL STAR 405K LS", fsm._where(far, None)
    assert fsm.scoop_text(far) == "scoop: arrival star Kay 405428 ls away, no other in reach"
    assert fsm.scoop_text(dict(near, dist=0.0)) == "scoop here"
    assert fsm.scoop_text(near) == "scoop: Kay 30 ly"
    assert fsm.fuel_stop(1, None) is None
    w = fsm.FuelWatch()
    w.near = near
    ln = w.lines(4, IN_SHIP, 100.0)
    assert ln == [("FUEL LOW ~4 JUMPS - SCOOP Kay 30 LY", fsm.AMBER)], ln      # onset, second 0
    assert w.lines(4, IN_SHIP, 101.2)[0][1] == fsm.DIM, "second 1: the other colour"
    assert w.lines(4, IN_SHIP, 102.0)[0][1] == fsm.AMBER
    assert w.lines(4, IN_SHIP, 111.5)[0][1] == fsm.AMBER and w.lines(4, IN_SHIP, 113.5)[0][1] == fsm.AMBER, \
        "after the onset it stays steady"
    assert w.lines(3, IN_SHIP, 121.0)[0][1] == fsm.AMBER, "still low: no new onset"
    ln = w.lines(2, IN_SHIP, 131.0)                # worse: a new onset
    assert ln[0][0].startswith("FUEL CRITICAL 2 JUMPS - SCOOP Kay") and ln[0][1] == fsm.RED, ln
    assert w.lines(2, IN_SHIP, 132.1)[0][1] == fsm.DIM, "the new onset alternates again"
    assert w.lines(2, IN_SHIP | DOCKED, 140.0) == [], "docked: no line"
    assert w.lines(2, 0, 140.0) == [], "SRV / on foot: no line"
    assert w.lines(9, IN_SHIP, 150.0) == [] and w.level is None
    w.near = None
    w.est = {"p": 0.42, "n": 120, "mc": 2}
    assert w.lines(5, IN_SHIP, 160.0)[0][0] == "FUEL LOW ~5 JUMPS - NO KNOWN SCOOP STAR ~42%"[:44]
    for text, _ in [w.lines(1, IN_SHIP, 170.0)[0]]:
        assert len(text) <= 44


def wiring():
    j = read("journal.py")
    assert "fuelguard.lines(entry.get(\"Flags\"))" in j, "the overlay's left line asks the fuel watch"
    assert j.count("fuelguard.request()") == 4, "after a jump/location, a new loadout, WAYFINDER on and off"
    assert "fuelguard.stop_target()" in read("survey.py"), "the fuel stop comes first as flight target"
    pn = read("panel.py")
    assert "command=fuelguard.copy_scoop" in pn, "the scoop button copies, nothing else"
    sv = read("survey.py")
    assert "(fuelguard._guarded, " in sv, "EDMC started mid-flight: the lookup runs after the bootstrap"
    assert sv.index("(fuelguard._guarded, ") > sv.index("(_bootstrap_last_body, "), "after the last body is known"
    assert "fuelguard.request()" in read("routewin.py"), "another body, another distance to the arrival star"
    assert "here_ls=" in read("fuelguard.py"), "the lookup knows how far the arrival star is"
    # test 04.12.: the scoop button sits in the one row of buttons, right after "atlas"
    atlas = pn.index('tk.Button(bar, text="atlas"')
    scoop = pn.index('tk.Button(bar, text="scoop"')
    assert atlas < scoop < pn.index("# 5-7  optional lines"), "scoop comes right after atlas"
    assert "tk.Button(" not in pn[atlas + 10:scoop], "nothing between atlas and scoop"
    g = read("fuelguard.py")
    assert "_ui(" in g and "after(" not in g and "requests" not in g and "netgate" not in g


def test_scoop_classes():
    """Only the single letters K G B F O A M count in a route's star classes (journal spelling)."""
    for sc in ("K", "G", "B", "F", "O", "A", "M"):
        assert fsm.scoop_ahead([sc], 3) is True, sc
    for sc in ("DA", "MS", "S", "TTS", "N", "H", "L", "AeBe"):
        assert fsm.scoop_ahead([sc, sc, sc, sc, sc], 3) is False, sc


def test_scoop_ahead_route_shapes():
    """The current star first, then the next max(1, jumps_left - 1) hops."""
    assert fsm.scoop_ahead(["N", "H", "K"], 3) is True, "within 2 hops after the current star"
    assert fsm.scoop_ahead(["N", "H", "H", "K"], 3) is False, "the scoop star is the third hop, only 2 count"
    assert fsm.scoop_ahead(["N", "H", "H", "K"], 4) is True, "4 jumps left: 3 hops"
    assert fsm.scoop_ahead(["K"], 5) is True, "no route, but the star here is scoopable"
    assert fsm.scoop_ahead(["N"], 5) is None, "no route, not scoopable here"
    assert fsm.scoop_ahead([], 5) is None and fsm.scoop_ahead(None, 5) is None
    assert fsm.scoop_ahead(["N", "H"], 4) is None, "the route ends before the window: cannot tell"
    assert fsm.scoop_ahead(["N", None, "H"], 3) is None, "an unknown class in the window: cannot tell"
    assert fsm.scoop_ahead(["N", None, "K"], 3) is True
    assert fsm.scoop_ahead(["N", "H", "H"], 1) is False, "one jump left: still one hop is looked at"
    assert fsm.scoop_ahead(["N", "K", "H"], 1) is True


def test_calm_rules():
    assert fsm.calm("low", True, True) is True
    assert fsm.calm("critical", True, True) is False, "critical is never calm"
    assert fsm.calm("low", False, True) is False and fsm.calm("low", None, True) is False
    assert fsm.calm("low", True, False) is False and fsm.calm("low", True, None) is False
    assert fsm.calm(None, True, True) is False


def test_critical_never_calm():
    w = fsm.FuelWatch()
    w.scoop, w.ahead = True, True
    ln = w.lines(2, IN_SHIP, 100.0)
    assert ln[0][1] == fsm.RED and "SCOOP STAR AHEAD" not in ln[0][0].upper(), ln


def test_overlay_line_dim_when_calm():
    w = fsm.FuelWatch()
    w.scoop, w.ahead = True, True
    w.near = {"name": "Kay", "dist": 30.0, "star_class": "K"}
    ln = w.lines(4, IN_SHIP, 100.0)
    assert ln == [("FUEL LOW ~4 JUMPS - scoop star ahead", fsm.DIM)], ln
    assert w.lines(4, IN_SHIP, 101.2)[0][1] == fsm.DIM and w.lines(4, IN_SHIP, 102.0)[0][1] == fsm.DIM, "no flicker"
    w.ahead = False
    assert w.lines(4, IN_SHIP, 120.0) == [("FUEL LOW ~4 JUMPS - SCOOP Kay 30 LY", fsm.AMBER)]
    w.ahead, w.scoop = True, None
    assert w.lines(4, IN_SHIP, 140.0)[0][1] == fsm.AMBER, "scoop unknown: the plain warning"


def test_deepspace_warning_text_when_calm():
    fs = _fuel(25.0)
    assert "find a KGBFOAM star" in fs.warning()
    fs.scoop = True
    assert fs.warning(True).endswith("scoop star ahead"), fs.warning(True)
    assert "find a KGBFOAM star" in fs.warning(None) and "find a KGBFOAM star" in fs.warning(False)
    fs.unconfirmed = True
    assert "scoop star ahead" not in fs.warning(True), "an unconfirmed ship is never calm"


def main():
    classes()
    test_scoop_classes()
    test_scoop_ahead_route_shapes()
    test_calm_rules()
    test_critical_never_calm()
    test_overlay_line_dim_when_calm()
    test_deepspace_warning_text_when_calm()
    levels()
    nearest()
    stop_and_overlay()
    wiring()
    print("fuel safety (SG2): OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
