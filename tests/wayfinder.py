# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WAYFINDER (NH2, 5.2.0): hops through the NAVIGATION panel where the galaxy map can
select nothing - the chain of hops <= min(jump range, 20 ly), the rating
of a panel selection, the "~" position of a system no database knows.
Fixture: the geometry of the 05.12. flight (rounded EDD positions, demo
names): 29.0 ly to the neutron star, no single system within 20 ly of
both ends, three hops through the systems known."""
import math
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
from SHBOXSEARCH import wayfinder as ph, procgen  # noqa: E402

FAILS = 0
START = (1458.69, 9.59, -991.25)
GOAL = (1438.69, -10.22, -998.16)       # the neutron star, 29.0 ly


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


def towards(a, b, d, side=(0.0, 0.0, 0.0)):
    v = [b[i] - a[i] for i in range(3)]
    n = math.hypot(*v)
    return tuple(a[i] + v[i] / n * d + side[i] for i in range(3))


def frame(px, py):
    """A point of the plane through START and GOAL: px ly along START->GOAL,
    py ly across it."""
    u = [GOAL[i] - START[i] for i in range(3)]
    n = math.hypot(*u)
    u = [c / n for c in u]
    v = [u[2], 0.0, -u[0]]
    m = math.hypot(*v)
    v = [c / m for c in v]
    return tuple(START[i] + u[i] * px + v[i] * py for i in range(3))


def systems():
    # W1: 14.3 ly out, 21.7 to go (as WE-W c3-0); W2: 18.7 from W1, 11.9 before the goal
    w1, w2 = frame(9.907, 10.312), frame(28.539, 11.889)
    away = towards(START, GOAL, -14.5)                     # leads away (as LS-V b5-3)
    return [{"name": "Demo W1", "x": w1[0], "y": w1[1], "z": w1[2], "star_class": "M"},
            {"name": "Demo W2", "x": w2[0], "y": w2[1], "z": w2[2], "star_class": "K"},
            {"name": "Demo Away", "x": away[0], "y": away[1], "z": away[2], "star_class": "L"},
            {"name": "Demo Goal", "x": GOAL[0], "y": GOAL[1], "z": GOAL[2], "star_class": "N"}]


def limits():
    print("panel range")
    check((ph.hop_limit(45.0), ph.hop_limit(12.5), ph.hop_limit(None)) == (20.0, 12.5, 20.0),
          "min(jump range, 20.0 ly)")


def chain():
    print("chain of panel hops")
    rows = systems()
    check(round(math.dist(START, GOAL), 1) == 29.0, "the goal is 29.0 ly away")
    one = [r for r in rows if math.dist(START, (r["x"], r["y"], r["z"])) <= ph.PANEL_LY
           and math.dist(GOAL, (r["x"], r["y"], r["z"])) <= ph.PANEL_LY and r["name"] != "Demo Goal"]
    check(one == [], "no single system within 20 ly of both ends")
    hops = ph.plan(START, GOAL, rows, ph.hop_limit(45.0))
    check([h["name"] for h in hops] == ["Demo W1", "Demo W2", "Demo Goal"], "three hops (%s)"
          % [(h["name"], h["dist"], h["left"]) for h in hops])
    check(all(h["dist"] <= ph.PANEL_LY for h in hops) and hops[-1]["left"] == 0.0, "every hop in the panel")
    check(abs(hops[0]["left"] - 21.7) < 0.1 and abs(hops[1]["dist"] - 18.7) < 0.1
          and abs(hops[1]["left"] - 11.9) < 0.1, "21.7 ly to go after the first, 18.7 + 11.9 after")
    check(ph.plan(START, GOAL, rows, 10.0) is None, "10 ly range: no chain")
    near = ph.plan(START, towards(START, GOAL, 5.0), rows, ph.PANEL_LY)
    check(len(near) == 1 and near[0]["name"] is None and near[0]["dist"] == 5.0, "goal in range: one hop")


def rating():
    print("a selection in the panel, rated")
    rows = {r["name"]: r for r in systems()}
    p = lambda n: (rows[n]["x"], rows[n]["y"], rows[n]["z"])  # noqa: E731
    r = ph.rate(START, p("Demo W1"), GOAL, "M")
    check(r["dist"] == 14.3 and r["closer"] == 7.3 and r["left"] == 21.7 and r["scoop"] and r["in_panel"],
          "brings you 7.3 ly closer, scoopable (%s)" % r)
    check(ph.rate_text("Demo W1", r) == "Demo W1 14.3 ly | 7.3 ly closer (21.7 to go) | class M, scoopable",
          ph.rate_text("Demo W1", r))
    a = ph.rate(START, p("Demo Away"), GOAL, "L")
    check(a["closer"] < 0 and "leads away" in ph.rate_text("Demo Away", a) and not a["scoop"], "leads away, L")
    far = ph.rate(START, GOAL, None, "N")
    check(not far["in_panel"] and "beyond the panel" in ph.rate_text("x", far) and far["closer"] is None,
          "29 ly is beyond the panel; no goal, no closer")


def approx():
    print("a system no database knows: centre of its boxel, '~'")
    d = procgen.decode_id64(procgen.id64_of_slot(3, (100, 50, 60), 7))
    c = ph.approx_pos(procgen.id64_of_slot(3, (100, 50, 60), 7))
    check(c == tuple(d["center"]) and procgen.id64_matches_position(procgen.id64_of_slot(3, (100, 50, 60), 7), c),
          "centre lies in the boxel")
    check(ph.approx_pos(None) is None and ph.approx_pos("x") is None, "no id64, no position")
    r = ph.rate(START, towards(START, GOAL, 9.0), GOAL, None, approx=True)
    check(ph.rate_text("Demo ?", r).startswith("Demo ? ~9.0 ly | ~9.0 ly closer"), ph.rate_text("Demo ?", r))


def main():
    limits()
    chain()
    rating()
    approx()
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
