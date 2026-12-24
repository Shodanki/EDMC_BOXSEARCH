# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
17.12.2026 - the approach aid to the targeted settlement whose place an
earlier ApproachSettlement recorded (approach.py); since 18.12. a descent
profile: 30 degrees through the game's glide gate to the final approach fix,
then 20 degrees, the next gate and the dive to it, ground speed and sink rate
from successive fixes, the glide logged. The numbers, the overlay lines, the pale line for a settlement whose
place is not known yet, quiet when landed, docked, far or targeting the body
itself; then a descent played through the EDMC hooks into the overlay's
compass block.

    python tests/approach_aid.py      (from the plugin folder)
"""
import math
import os
import sys
import calendar
import tempfile
import time
import json
import logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import approach, journal, overlay, state, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


R = 4363548.5                       # Makalu, Eurybia
SET = {"kind": "settlement", "label": "Demolition Unlimited", "lat": 9.09208, "lon": -148.890732,
       "ts": "2026-12-14T19:59:00Z"}
M_PER_DEG = math.radians(1) * R     # metres per degree of latitude
COL = overlay.COL


def south(m, alt, heading=0.0, **kw):
    """A fix `m` metres due south of the settlement."""
    return dict({"body": "Makalu", "lat": SET["lat"] - m / M_PER_DEG, "lon": SET["lon"], "alt": alt,
                 "heading": heading, "mode": "ship", "landed": False}, **kw)


print("the target")
marks = [{"kind": "touchdown", "label": "Demolition Unlimited", "lat": 1.0, "lon": 1.0},
         dict(SET, ts="2026-12-10T10:00:00Z", lat=9.0),
         SET, {"kind": "settlement", "label": "Other Place", "lat": 2.0, "lon": 2.0},
         {"kind": "settlement", "label": "Demolition Unlimited", "lat": None, "lon": None, "ts": "2026-12-20"}]
t = approach.find_target(marks, "  demolition   unlimited ")
check(t is not None and t["lat"] == SET["lat"], "the newest settlement mark with a place, name case and spaces ignored")
check(approach.find_target(marks, "Nowhere") is None and approach.find_target(marks, None) is None,
      "no mark of that name, no name: none")

print("the profile (18.12.2026, after the Trophy Camp approaches)")
tan = lambda deg: math.tan(math.radians(deg))  # noqa: E731
check(abs(approach.GATE_M - 43301) < 2 and approach.GLIDE_END_ALT_M == 3500 and abs(approach.FAF_M - 6062) < 2,
      "one 30-degree line: glide gate 25 km at ~43.3 km, glide end 3.5 km at ~6.1 km until learnt")
check(abs(approach.profile_alt(approach.GATE_M) - 25000) < 1 and abs(approach.profile_alt(5000) - 5000 * tan(30)) < 1
      and abs(approach.profile_alt(200000) - 115470) < 5 and approach.profile_alt(-5) == 0,
      "30 degrees all the way, ~115 km at 200 km")
res = approach.solve(south(50000, approach.profile_alt(50000, R)), t, R)
check(res is not None and abs(res["dist_m"] - 50000) < 5, "distance 50 km (%.0f)" % (res or {}).get("dist_m", -1))
check(abs(res["bearing"]) < 0.5 or abs(res["bearing"] - 360) < 0.5, "course north")
check(res["state"] == "on" and res["phase"] == "orbit" and res["slope_deg"] == 30 and res["gate"] == "glide"
      and abs(res["gs_dots"]) < 0.01, "50 km at 28.9 km: on the path, orbital cruise, 30 degrees, centred")
check(abs(res["need_deg"] - 30) < 0.1 and abs(res["turn"]) < 0.5, "on the path the dive to the gate is the path's 30")
at_gate = approach.solve(south(43400, approach.profile_alt(43400, R)), t, R)
check(at_gate["gate"] == "faf" and abs(at_gate["need_deg"] - 30) < 0.5,
      "right at the glide gate the glide end is the aim - the dive never drops to 0 (%.1f)" % at_gate["need_deg"])
glide = approach.solve(south(20000, 15000), t, R)
check(glide["phase"] == "glide" and glide["gate"] == "faf" and glide["state"] == "high"
      and abs(glide["gs_dots"] - (approach.dive_deg(20000, 15000, R) - 30) / 3) < 0.01
      and abs(glide["need_deg"] - approach.dive_deg(20000 - glide["gate_dist_m"], 15000, R, approach.FAF_ALT_M)) < 0.01,
      "20 km at 15 km: high in the glide (%.1f dots), dive %.0f to the glide end"
      % (glide["gs_dots"], glide["need_deg"]))
steep = approach.solve(south(20000, 30000), t, R)
check(steep["state"] == "steep" and steep["need_deg"] > approach.MAX_DIVE_DEG, "20 km at 30 km: too high - extend")
low = approach.solve(south(20000, 5000), t, R)
check(low["state"] == "low" and low["dev_m"] < -6000, "20 km at 5 km: low")
check(approach.solve(south(20000, 20000 * tan(34)), t, R)["state"] == "on"
      and approach.solve(south(20000, 20000 * tan(35)), t, R)["state"] == "high",
      "in the glide on the path within 1.5 dots (4.5 degrees)")

print("after the glide: a direct line between 15 and 55 degrees")
fin = approach.solve(south(5000, 5000 * tan(45)), t, R)
check(fin["state"] == "on" and fin["phase"] == "approach" and fin["gate"] == "pads" and abs(fin["need_deg"] - 45) < 0.1
      and abs(fin["gs_dots"] - 1.2) < 0.01, "5 km at 45 degrees: inside the glide end, direct is fine (1.2 dots)")
check(approach.solve(south(5000, 5000 * tan(56)), t, R)["state"] == "steep"
      and approach.solve(south(5000, 5000 * tan(14)), t, R)["state"] == "low"
      and abs(approach.solve(south(5000, 5000 * tan(55)), t, R)["gs_dots"] - 2) < 0.01
      and abs(approach.solve(south(5000, 5000 * tan(15)), t, R)["gs_dots"] + 2) < 0.01,
      "above 55: too high, below 15: low - the band's edges are two dots")
check(approach.solve(south(900, 900), t, R)["state"] == "final", "the last kilometre: final")
ENDED = {"end": dict(south(7800, 4800), t=1.0)}
TROPHY_GOOD = ((7800, 4800), (6400, 4350), (3000, 2370), (1500, 1590))
check(all(approach.solve(south(d, h), t, R, leg=ENDED)["state"] == "on" for d, h in TROPHY_GOOD),
      "the good approach of 18.12. after its glide (7.8 km at 4.8 km): on all the way")
check(approach.solve(south(7800, 4800), t, R)["phase"] == "glide"
      and approach.solve(south(7800, 4800), t, R, leg=ENDED)["phase"] == "approach",
      "the glide's end near the target counts as after the glide, beyond the glide end point too")
check(approach.solve(south(7800, 4800), t, R, leg={"end": dict(south(60000, 4800), t=1.0)})["phase"] == "glide",
      "a glide that ended far away does not")

print("the body's size (18.12.2026)")
MOON = 500000.0
check(abs(approach.dive_deg(20000, 11547) - math.degrees(math.atan2(11547, 20000))) < 1e-9,
      "no radius: height over distance, flat")
check(approach.dive_deg(43300, 25000, MOON) < math.degrees(math.atan2(25000, 43300)) - 0.5,
      "on a small moon the same height over distance is a flatter dive (the horizon tilts on the way)")
check(abs(approach.profile_alt(43300, MOON) - 25640) < 20 and abs(approach.profile_alt(43300) - 25000) < 5
      and abs(approach.profile_alt(43300, R) - 25072) < 10,
      "the path asks 25.6 km at the glide gate on a 500 km moon, 25.0 flat, 25.07 on Makalu")
check(all(abs(approach.dive_deg(d, approach.profile_alt(d, rr), rr) - 30) < 1e-6
          for d in (2000.0, 43300.0, 200000.0) for rr in (MOON, R, None)),
      "on the path the dive is 30 degrees to the local horizon at every distance, on every size")
check(all(abs(approach.path_dist(approach.profile_alt(d, MOON), MOON) - d) < 1e-3 for d in (500.0, 6000.0, 150000.0)),
      "path_dist is the way back from the height")
moon = approach.solve(dict(south(20000, approach.profile_alt(20000, MOON)), lat=SET["lat"] - 20000 / (MOON * math.pi / 180)),
                      t, MOON)
check(moon["state"] == "on" and abs(moon["gs_dots"]) < 0.01 and abs(moon["gate_m"] - approach.path_dist(25000, MOON)) < 1
      and moon["radius_m"] == MOON, "on a small moon the path is on the path: centred, the gate a little nearer")

print("the gravity (18.12.2026)")
check(abs(approach.body_gravity_g(6.27) - 0.6394) < 1e-3 and abs(approach.body_gravity_g(None, 6371000, 1.0) - 1.0) < 0.01
      and abs(approach.body_gravity_g(None, 6371000) - 1.0) < 0.01 and approach.body_gravity_g(None, None) is None,
      "the gravity from the scan, else mass and radius, else the radius alone (Earth: 1 g)")
check([approach.g_band(x) for x in (None, 0.06, 0.99, 1.0, 1.99, 2.0, 6.7)] == ["low", "low", "low", "mid", "mid",
                                                                                "high", "high"], "the bands")
p0 = approach.sink_plan(None, "Python")
check(p0 == {"sink": 100.0, "g": None, "band": "low", "n": 0, "scaled": False}, "nothing learnt: 100 m/s %r" % p0)
book = {"python": {"low": [60.0, 70.0, 80.0], "mid": [50.0]}}
check(approach.sink_plan(book, "Python", 0.64)["sink"] == 70 and approach.sink_plan(book, "python", 0.06)["sink"] == 70,
      "below 1 g the median of the ship's own approaches, the gravity changes nothing (r = 0.06 on 20 descents)")
check(approach.sink_plan(book, "Python", 1.5) == {"sink": 50.0, "g": 1.5, "band": "mid", "n": 1, "scaled": False},
      "1-2 g with an own approach there: that one")
hi = approach.sink_plan(book, "Python", 2.3)
check(hi["scaled"] and abs(hi["sink"] - 70 / 2.3) < 0.01 and hi["n"] == 0,
      "above 2 g without one: the low band's divided by the gravity (an estimate) %r" % hi)
check(approach.sink_plan(book, "Python", 9.0)["sink"] == approach.SINK_FLOOR_MS
      and abs(approach.sink_plan(None, "Anaconda", 2.0)["sink"] - 50.0) < 1e-9,
      "never below 10 m/s; another ship starts from 100 m/s")
check(approach.learn_sink(book, "Python", [90, 100, 110, 95], 0.64) is None
      and approach.learn_sink(book, "Python", [5, 6, 7, 8, 9], 0.64) is None, "too few samples, or out of range: nothing")
nb = approach.learn_sink(book, "Python", [90, 100, 110, 95, 105], 0.64)
check(nb["python"]["low"] == [60.0, 70.0, 80.0, 100.0] and book["python"]["low"] == [60.0, 70.0, 80.0]
      and approach.learn_sink(None, "Cobra MkIII", [40] * 5, 2.4) == {"cobra mkiii": {"high": [40.0]}},
      "an approach's median joins its ship type and gravity band; the old book stays as it was")
kept = {"python": {"low": [float(x) for x in range(30, 39)]}}
check(approach.learn_sink(kept, "Python", [99] * 5)["python"]["low"][-2:] == [38.0, 99.0]
      and len(approach.learn_sink(kept, "Python", [99] * 5)["python"]["low"]) == approach.SINK_KEEP, "the last nine")
aft = {"phase": "approach", "state": "on", "sink_ms": 98.0, "alt_m": 3100.0}
check(approach.sink_samples(aft) == 98.0 and approach.sink_samples(dict(aft, phase="glide")) is None
      and approach.sink_samples(dict(aft, alt_m=200.0)) is None and approach.sink_samples(dict(aft, sink_ms=5.0)) is None
      and approach.sink_samples(dict(aft, state="final")) is None and approach.sink_samples(None) is None,
      "a fix teaches after the glide, 300 m - 6 km up, sinking, short of the final")

print("the speed after the glide (18.12.2026, Trophy Camp flown too fast)")
check(abs(approach.speed_target(4000, 3100, 100.0) - 129.0) < 0.5 and abs(approach.speed_target(2200, 2000, 100.0) - 110) < 0.5,
      "100 m/s sink: 129 m/s at 4 km / 3.1 km up, 110 at 2.2 km / 2 km (flown: 179 and 177)")
check(approach.speed_target(900, 900, 100.0) == 60 and approach.speed_target(5000, 1000, 100.0) == 250
      and approach.speed_target(100, 50, 100.0) == approach.SPEED_MIN_MS and approach.speed_target(5000, None, 100.0) is None,
      "never faster than the aim point in 15 s, at most 250 m/s, 15 m/s at the least; flat: only the caps")
tc = approach.solve(south(4000, 3100), t, R, {"gs": 179.0, "sink": 98.0}, None, None, None,
                    approach.sink_plan(None, None, 0.37))
check(tc["phase"] == "approach" and tc["speed"] == "slow" and abs(tc["speed_want_ms"] - 129) < 1
      and approach.speed_line(tc) == ("GS 179 m/s  SLOW TO ~129  SINK 98 m/s", "warn"),
      "Trophy Camp 4 km out: slow to ~129 %r" % (approach.speed_line(tc),))
ok_ = approach.solve(south(4000, 3100), t, R, {"gs": 140.0, "sink": 100.0})
slow_ = approach.solve(south(4000, 3100), t, R, {"gs": 40.0, "sink": 30.0})
check(ok_["speed"] == "ok" and approach.speed_line(ok_)[1] == "dim"
      and slow_["speed"] == "faster" and approach.speed_line(slow_)[0].startswith("GS 40 m/s  SPEED UP TO ~129"),
      "within 20 %: SPEED OK, pale; far too slow: SPEED UP")
hg = approach.solve(south(4000, 3100), t, R, {"gs": 179.0, "sink": 60.0}, None, None, None,
                    approach.sink_plan(book, "Python", 2.3))
check(approach.speed_line(hg) == ("GS 179 m/s  SLOW TO ~39  2.3G", "warn"),
      "above 1 g without own approaches there: the estimate carries the gravity %r" % (approach.speed_line(hg),))
glide_res = approach.solve(south(30000, approach.profile_alt(30000, R)), t, R, {"gs": 1500.0, "sink": 820.0})
check(glide_res["speed"] is None and approach.speed_line(glide_res) is None, "in the glide no speed target")

print("where the glide ends")
good = approach.solve(south(43600, 23480), t, R, {"gs": 2255.0, "sink": 1150.0})
bad = approach.solve(south(12300, 9860), t, R, {"gs": 3047.0, "sink": 1827.0})
check(good["glide_end"] is None and bad["glide_end"] == "steeper" and abs(bad["glide_end_m"] - 1693) < 2,
      "the bad approach of 18.12., 12 km out: the glide ends 1.7 km out - steeper")
mid = approach.solve(south(30000, 17000), t, R, {"gs": 2200.0, "sink": 1200.0})
check(mid["glide_end"] == "ok" and abs(mid["glide_end_m"] - (30000 - 13500 * 2200 / 1200)) < 1,
      "30 km at 17 km, 2.2 km/s and 1.2 km/s down: ends ~5.3 km out - fine")
past = approach.solve(south(9000, 8000), t, R, {"gs": 3000.0, "sink": 800.0})
check(past["glide_end"] == "steeper" and past["glide_end_m"] < 0, "ends past the settlement: steeper")
check(approach.solve(south(20000, 12000), t, R, {"gs": 500.0, "sink": 1500.0})["glide_end"] == "shallower",
      "ends far before it: shallower")
check(approach.solve(south(20000, 12000), t, R, {"gs": 500.0, "sink": 20.0})["glide_end"] is None,
      "hardly sinking: no prediction")

print("the glide end, learnt")
check(approach.glide_end_alt([]) == 3500 and approach.glide_end_alt([2100, 4800]) == 3450
      and approach.glide_end_alt([2100, 4800, 4000]) == 4000 and approach.glide_end_alt([500, 16700, "x"]) == 3500,
      "the median of the glide ends in range, 3.5 km without one")
nine = approach.learn_glide_end(list(range(2000, 2009)), 3000, 1000)
check(approach.learn_glide_end([2100], 4800, 7800) == [2100, 4800]
      and approach.learn_glide_end([], 4800, 60000) is None and approach.learn_glide_end([], 16700, 3000) is None
      and approach.learn_glide_end([], 4800, None) is None and nine[-1] == 3000 and len(nine) == 9,
      "a glide end counts near the target and between 1 and 12 km up, the last nine kept")
check(abs(approach.faf(4800)[0] - 4800 / tan(30)) < 1 and approach.faf(None)[1] == 3500,
      "the glide end point on the path")
learnt = approach.solve(south(7000, 7000 * tan(30)), t, R, end_alt=4800)
check(learnt["phase"] == "approach" and abs(learnt["faf_m"] - approach.path_dist(4800, R)) < 1 and abs(learnt["faf_m"] - 8314) < 10, "a learnt 4.8 km glide end moves the point out")

print("the localizer")
LEG = {"begin": dict(south(40000, 23000), t=0.0), "end": None}


def east(m, e, alt, **kw):
    """`m` metres south and `e` metres east of the settlement."""
    return dict(south(m, alt, **kw), lon=SET["lon"] + e / (M_PER_DEG * math.cos(math.radians(SET["lat"]))))


on_c = approach.solve(south(20000, 11000), t, R, leg=LEG, now=10.0)
right = approach.solve(east(20000, 1000, 11000), t, R, leg=LEG, now=10.0)
check(abs(on_c["loc_deg"]) < 0.01 and abs(right["loc_deg"] - math.degrees(math.atan2(1000, 20025))) < 0.2
      and on_c["course"]["lat"] == LEG["begin"]["lat"],
      "on the course 0; 1 km east of a course north: %.1f degrees right" % right["loc_deg"])
check(approach.solve(east(5000, 4000, 2000), t, R, leg=LEG, now=10.0)["loc_deg"] is None
      and approach.solve(south(20000, 11000), t, R, leg=LEG, now=11.0 + approach.LEG_MAX_S)["loc_deg"] is None
      and approach.solve(south(20000, 11000), t, R)["loc_deg"] is None
      and approach.solve(south(20000, 11000, body="Other"), t, R, leg=LEG, now=10.0)["loc_deg"] is None
      and approach.solve(south(900, 900), t, R, leg=LEG, now=10.0)["loc_deg"] is None,
      "no localizer far off the course, from an old or no glide, on another body, in the last kilometre")
e1 = approach.leg_edge({}, True, south(40000, 24000), 5.0)
e2 = approach.leg_edge(e1, False, south(7000, 4000), 50.0)
check(e1["begin"]["t"] == 5.0 and e1["end"] is None and e2["begin"] == e1["begin"] and e2["end"]["alt"] == 4000
      and approach.leg_edge(e2, True, south(30000, 20000), 60.0)["end"] is None
      and approach.leg_edge({}, False, None, 1.0)["end"] is None, "the leg: a glide's beginning starts it, its end ends it")

print("the scales")
check(approach.ils_text(on_c) == "G/S LO[---o|----]HI LOC L[----o----]R"
      and approach.ils_text(right) == "G/S LO[---o|----]HI LOC L[----|o---]R"
      and approach.ils_text(glide) == "G/S LO[----|---o]HI" and approach.ils_text(fin).startswith("G/S LO[----|-o")
      and approach.ils_text(approach.solve(south(900, 900), t, R)) is None and approach.ils_text(None) is None,
      "as text: the ship's place on each scale, LOC only with a course: %r" % approach.ils_text(right))
shapes, labels = overlay.ils_shapes(right, 400, 100)
byid = {sh[0]: sh for sh in shapes}
check(byid["gsb"][4] == 100 + 66 - 5 + round(right["gs_dots"] * overlay.ILS_DOT)
      and byid["locb"][3] == 470 - 5 - round(right["loc_deg"] / 5 * overlay.ILS_DOT)
      and byid["gsb"][1] == overlay.ILS_MAGENTA and [x[1] for x in labels] == ["G/S", "LOC"]
      and len(shapes) == 12, "the shapes: the glide path's box, the course box left of the middle when right of it")
hi, _l = overlay.ils_shapes(dict(right, gs_dots=9.0, loc_deg=None), 400, 100)
check({sh[0]: sh for sh in hi}["gsb"][4] == 166 - 5 + 48 and "locb" not in {sh[0] for sh in hi},
      "far off: the box stops at the scale's end; no course: no LOC box")
check(overlay.ils_shapes(None, 0, 0) == ([], []) and overlay.ils_shapes(dict(right, state="final"), 0, 0) == ([], []),
      "nothing, or the last kilometre: no scales")
check(approach.solve(south(50000, None), t, R)["state"] == "unknown", "no altitude: not known")
west = approach.solve(south(20000, 2000, heading=270.0), t, R)
check(abs(west["turn"] - 90) < 1, "flying west to a settlement in the north: turn right 90")
far = approach.solve(south(640000, 90000, heading=20.0), t, R)
check(far is not None and far["state"] == "coarse" and far["dev_m"] is None and far["need_deg"] is None,
      "640 km out: coarse, no judgement")
check(abs(far["target_alt_m"] - approach.profile_alt(200000, R)) < 1 and 117000 < far["target_alt_m"] < 117300
      and abs(far["turn"] + 20) < 1, "the profile begins at 200 km, ~117 km up on Makalu (115.5 km flat)")
cl = approach.lines(far, 20.0, COL)
check(cl[2] == ("PATH FROM 200 km AT ~117 km", COL["dim"]) and "640 km" in cl[1][0] and len(cl) == 3,
      "coarse lines: %r" % cl)
check(approach.solve(south(201000, 114000), t, R)["state"] == "coarse"
      and approach.solve(south(199000, 113000), t, R)["state"] == "on", "coarse beyond 200 km, fine within")
for pos, what in ((south(5100000, 300000), "farther than 5000 km"), (south(5000, 0, landed=True), "landed"),
                  (south(5000, 0, docked=True), "docked"), (south(500, 2, mode="srv"), "in the SRV"),
                  (south(5000, 500, lat=None), "no position")):
    check(approach.solve(pos, t, R) is None, "quiet: %s" % what)
check(approach.solve(south(5000, 500), None, R) is None and approach.solve(south(5000, 500), t, 0) is None,
      "quiet without target or radius")

print("ground speed and sink rate")
tr = approach.Track()
tr.feed(south(6000, 2300), R, 100.0)
check(tr.speed(100.0) is None, "one fix: no speed yet")
tr.feed(south(5990, 2295), R, 100.3)
check(tr.speed(100.3) is None, "a fix after 0.3 s waits for the next")
tr.feed(south(5600, 2200), R, 102.0)
sp = tr.speed(102.0)
check(sp is not None and abs(sp["gs"] - 200) < 1 and abs(sp["sink"] - 50) < 0.5,
      "400 m and 100 m down in 2 s: 200 m/s over ground, sinking 50 m/s (%r)" % sp)
tr.feed(south(5200, 2100), R, 104.0)
check(abs(tr.speed(104.0)["gs"] - 200) < 1, "steady: still 200 m/s")
check(tr.speed(104.0 + approach.Track.STALE_S + 1) is None, "an old value is not given")
tr.feed(south(5000, 2000), R, 120.0)
check(tr.speed(120.0) is None, "a gap over 10 s starts over")
tr.feed(dict(south(4800, 1900), body="Elsewhere"), R, 121.0)
check(tr.speed(121.0) is None and tr.last["body"] == "Elsewhere", "another body starts over")
tr.feed(south(4600, None), R, 122.0)
check(tr.last is None, "no altitude: nothing kept")
fs = approach.solve(south(5000, approach.profile_alt(5000, R)), t, R, {"gs": 200.0, "sink": 50.0})
check(abs(fs["sink_ask_ms"] - 200 * tan(30)) < 0.1 and fs["gs_ms"] == 200 and fs["sink_ms"] == 50,
      "direct at 30 degrees at 200 m/s the dive asks 115 m/s sink (ground speed x tan)")
check(approach.solve(south(20000, 5000), t, R, {"gs": 200.0, "sink": 0.0})["sink_ask_ms"] is None,
      "low: no sink asked - hold the altitude")

print("the overlay lines")
ls = approach.lines(glide, 300.0, COL)
check(len(ls) == 4 and all(len(text) <= approach.LINE_MAX for text, _c in ls), "four lines, 44 wide: %r" % ls)
check(ls[0] == ("APPROACH Demolition Unlimited", COL["head"]), "the name")
check(ls[1][0].startswith("GLIDE 30 DEG") and "20.0 km" in ls[1][0] and "brg 000" in ls[1][0], "phase, slope, distance")
check(ls[2] == ("ALT ~15.0 km / 11.6 km  HIGH +3.4 km", COL["warn"]), "high: altitude, asked altitude, amber")
check(ls[3] == ("NEXT GLIDE END 3.5 km AT 6.1 km  DIVE 39", COL["data"]),
      "the next gate and the dive to it (39.4: the horizon tilts on the way, flat 39.8)")
sl = approach.lines(steep, 0, COL)
check(sl[2][0].endswith("TOO HIGH - EXTEND") and sl[3][1] == COL["warn"], "too high: extend, amber %r" % sl[2:])
ll = approach.lines(low, 0, COL)
check(ll[2][0].endswith("LOW - HOLD ALT") and ll[3][0].endswith("HOLD ALT"), "low: hold the altitude %r" % ll[2:])
on = approach.lines(res, 0, COL)
check(on[1][0].startswith("ORBIT 30 DEG") and on[2][0].endswith("ON PATH") and on[2][1] == COL["data"]
      and on[3][0] == "NEXT GLIDE 25.0 km AT 43.2 km  DIVE 30", "on the path in orbital cruise: %r" % on[1:])
fl = approach.lines(fs, 0, COL)
check(fl[1][0].startswith("DIRECT 15-55") and fl[2] == ("ALT ~2.9 km  ANGLE 30  DIRECT OK", COL["data"])
      and fl[3][0] == "NEXT PADS  DIVE 30" and fl[4] == ("GS 200 m/s  SPEED OK ~173  SINK 50 m/s", COL["dim"]),
      "after the glide with speed: direct, the angle, the speed hint in place of the sink line %r" % fl[1:])
over = approach.lines(approach.solve(south(3000, 6000), t, R), 0, COL)
check(over[2] == ("ALT ~6.0 km  ANGLE 63  TOO HIGH - CIRCLE", COL["warn"]), "after the glide too high %r" % over[2:])
fast = approach.lines(approach.solve(south(30000, approach.profile_alt(30000, R)), t, R,
                                     {"gs": 1500.0, "sink": 820.0}), 0, COL)
check(fast[3] == ("GLIDE END ~4.7 km OUT  OK", COL["data"]) and fast[4][0] == "SINK 820 m/s ASK 868 m/s  GS 1.5 km/s",
      "fast in the glide: where it ends, km/s %r" % fast[3:])
bl = approach.lines(bad, 0, COL)
check(bl[3] == ("GLIDE END ~1.7 km OUT  STEEPER", COL["warn"])
      and approach.lines(past, 0, COL)[3][0].startswith("GLIDE END ") and "PAST  STEEPER" in approach.lines(past)[3][0],
      "the glide ends too close or past: amber, steeper")
fin = approach.lines(approach.solve(south(900, 900), t, R, {"gs": 80.0, "sink": 10.0}), 0, COL)
check(fin == fin[:2] + [("FINAL - DOWN OVER THE PADS", COL["head"]), ("GS 80 m/s  SLOW TO ~60  SINK 10 m/s", COL["warn"])],
      "final: no gate, no sink line; 80 m/s at 900 m out is too fast (the pads in 15 s: 60) %r" % fin[2:])
check(all(ord(ch) < 128 for text, _c in ls + fl + bl + over for ch in text), "plain characters only (overlay fonts differ)")
check(approach.lines(None) == [], "nothing to show: no lines")
u = approach.unknown_line("A Very Long Settlement Name Indeed", COL)
check(len(u) == 1 and len(u[0][0]) <= approach.LINE_MAX and u[0][0].endswith("not known yet") and u[0][1] == COL["dim"],
      "a place not known yet: one pale line %r" % u)
check(approach.glide_note(True, 24800, res).startswith("approach | glide began at 24.8 km altitude, 50.0 km from "
                                                       "Demolition Unlimited (profile: glide gate 25.0 km at 43.2 km, "
                                                       "glide end 3.5 km at 6.1 km)")
      and approach.glide_note(False, None, None) == "approach | glide ended at ? altitude", "the glide log lines")

print("when the approach shows (18.12.2026)")
A = approach.Arming()
A.target("Demolition Unlimited")
check(A.update(60000, 30000, False, 0) and A.update(12000, 4000, False, 1), "a new target: shown on the way in")
check(A.update(8000, 2900, False, 2) and not A.calling(2), "inside the area, not yet in docking reach")
check(A.update(7000, 2500, False, 3) and A.calling(3) and A.calling(17.9) and not A.calling(18.1),
      "7.5 km: the call to ask for docking, for 15 s")
A.update(6000, 2000, False, 20)
check(not A.calling(20), "the call comes once")
check(not A.update(300, 0, True, 30), "landed at the target: gone")
check(not A.update(500, 300, False, 40) and not A.update(15000, 8000, False, 50),
      "after the start: not back, also out of the area")
check(A.update(31000, 12000, False, 60), "30 km away once: back")
A.update(8000, 3000, False, 70)
check(not A.update(11000, 3000, False, 80), "an approach given up: out of the 10 km area - gone, whatever the height")
check(not A.update(20000, 12000, False, 90) and A.update(9000, 31000, False, 100), "back only 30 km up (or away)")
A.update(9000, 4000, False, 101)
A.update(9500, 4000, True, 110)
A.target("Other Place")
check(A.update(9000, 3000, False, 111), "another target: at once")
A.target(None)
A.target("Other Place")
check(A.update(9000, 3000, False, 112), "the target chosen anew: at once")
B = approach.Arming()
B.target("Demolition Unlimited")
B.update(9000, 3000, False, 0)
B.update(20000, 5000, True, 1)
check(B.update(9000, 3000, False, 2), "landed elsewhere, far from the target: not done")
B.granted(3, "Demolition Unlimited")
check(not B.update(7000, 2000, False, 3) and not B.calling(3), "a docking grant: no approach, no call - the pad block")
B.ended()
check(B.update(7000, 2000, False, 4), "the grant cancelled: the approach is back")

print("landing pads learnt from own dockings")
pm = [{"kind": "pad", "label": "Pad 3", "detail": "Demolition Unlimited", "lat": 9.080, "lon": -148.896, "ts": "a"},
      {"kind": "pad", "label": "Pad 3", "detail": "Demolition Unlimited", "lat": 9.082, "lon": -148.898, "ts": "b"},
      {"kind": "pad", "label": "Pad 5", "detail": "Demolition Unlimited", "lat": 9.0998, "lon": -148.8896, "ts": "c"},
      {"kind": "pad", "label": "Pad 1", "detail": "Other Port", "lat": 1.0, "lon": 1.0, "ts": "d"},
      {"kind": "pad", "label": "Pad 2", "detail": "Demolition Unlimited", "lat": None, "lon": None, "ts": "e"},
      dict(SET)]
ps = approach.pads(pm, "demolition  unlimited")
check([(p["pad"], p["n"]) for p in ps] == [(3, 2), (5, 1)] and abs(ps[0]["lat"] - 9.081) < 1e-9
      and abs(ps[0]["lon"] + 148.897) < 1e-9, "one per pad, the mean of its dockings, without a place left out")
check(len(approach.pads(pm)) == 3 and approach.pad_place(pm, "Demolition Unlimited", 5)["lat"] == 9.0998
      and approach.pad_place(pm, "Demolition Unlimited", 8) is None, "every station; one pad; a pad not learnt")
grant = {"pad": 5, "station": "Demolition Unlimited"}
here = south(1200, 420, heading=0.0)
pl = approach.pad_lines(grant, here, R, approach.pad_place(pm, "Demolition Unlimited", 5), t, {"gs": 40.0, "sink": 5.0},
                        COL)
check(pl[0] == ("PAD 5 - Demolition Unlimited", COL["head"]) and pl[1] == ("ALT ~420 m  SINK 5 m/s", COL["data"])
      and pl[2][0].startswith("PAD ") and "brg" in pl[2][0] and len(pl) == 3, "a pad learnt: the way to it %r" % pl)
pu = approach.pad_lines({"pad": 8, "station": "Demolition Unlimited"}, here, R, None, t, None, COL)
ps = approach.pad_lines({"pad": 8, "station": "Demolition Unlimited"}, here, R, None, t, None, COL, tc)
check(ps[:len(pu)] == pu and ps[-1] == ("GS 179 m/s  SLOW TO ~129  SINK 98 m/s", COL["warn"]),
      "pad block: the speed hint as its last line %r" % ps[-1:])
check(pu[2][0].startswith("SETTLEMENT 1.2 km brg 000") and pu[3] == ("pad position not known yet", COL["dim"]),
      "a pad not learnt: the settlement's point, and say so %r" % pu)
check(approach.pad_lines({"pad": None, "station": None}, south(1200, None), R, None, None)
      == [("PAD ?", "#3EF2E0"), ("pad position not known yet", "#8FA3A6")], "nothing known: the bare block")
check(all(ord(ch) < 128 for text, _c in pl + pu for ch in text), "pad block: plain characters only")
far = [{"kind": "pad", "label": "Pad 7", "detail": "Median Base", "lat": x, "lon": y, "ts": "t"}
       for x, y in ((10.0, 20.0), (10.0002, 20.0002), (10.0001, 20.0001), (10.3, 20.4))]
mp = approach.pad_place(far, "Median Base", 7)
check(mp["n"] == 4 and abs(mp["lat"] - 10.00015) < 1e-9 and abs(mp["lon"] - 20.00015) < 1e-9,
      "review 20.12.2026: the median of the dockings - one far off does not pull the pad away: %r" % mp)

print("a descent through the EDMC hooks")


class Client:
    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text))

    def nav(self):
        last = {}
        for mid, text in self.sent:
            if mid.startswith("shbox-nav-"):
                last[mid] = text
        return [last[k] for k in sorted(last, key=lambda k: int(k.rsplit("-", 1)[1])) if last[k]]


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
plugin_pkg.use_settings({})
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = lambda fn: fn()
EURYBIA = 1458309141194
ST.cur_id64, ST.cur_system = EURYBIA, "Eurybia"
with ST.db.cx:
    ST.db.cx.execute("INSERT INTO surface_marks (ts, sys_id64, body_name, kind, label, detail, lat, lon) "
                     "VALUES (?,?,?,?,?,?,?,?)", (SET["ts"], EURYBIA, "Makalu", "settlement", SET["label"], "",
                                                  SET["lat"], SET["lon"]))
ST.db.marks_rev = getattr(ST.db, "marks_rev", 0) + 1
c = Client()
ov = overlay.CockpitOverlay(client=c)
ov.enabled = True
ST.overlay = ov
IN_SHIP = 1 << 24
DEST = {"System": EURYBIA, "Body": 6, "Name": "Demolition Unlimited"}


def status(m, alt, flags=IN_SHIP, dest=DEST, flags2=0):
    p = south(m, alt, heading=10.0)
    e = {"timestamp": "2026-12-17T19:17:00Z", "event": "Status", "Flags": flags, "Flags2": flags2,
         "Latitude": p["lat"], "Longitude": p["lon"], "Altitude": alt, "Heading": 10,
         "BodyName": "Makalu", "PlanetRadius": R}
    if dest:
        e["Destination"] = dest
    ST._nav_shown = 0.0
    journal._surface_status(e)
    return c.nav()


shown = status(30000, 30000)
check(shown[:1] == ["APPROACH Demolition Unlimited"] and " HIGH " in shown[2] + " ", "on the way down: %r" % shown[:4])
check(any(s == "PATH FROM 200 km AT ~117 km" for s in status(640000, 90000)), "640 km out: the coarse line")
ST.approach_track.reset()
ST.approach_track.feed(south(10400, 6000), R, time.time() - 2.0)
shown = status(10000, 5774)
check(shown[2].endswith("ON PATH") and shown[3] == "GLIDE END ~6.0 km OUT  OK"
      and shown[4].startswith("SINK 113 m/s ASK ") and shown[4].endswith("GS 200 m/s"),
      "10 km at 5.8 km after 400 m in 2 s: on the path, where the glide ends, the sink line %r" % shown[2:5])
ils = [text for mid, text in c.sent if mid == "shbox-ils-0"]
check(ils and ils[-1] == "G/S LO[----o----]HI", "an overlay without shapes: the scales as one line %r" % ils[-1:])


class ShapeClient(Client):
    def __init__(self):
        super().__init__()
        self.shapes = {}

    def send_shape(self, sid, shape, colour, fill, x, y, w, h, ttl=4):
        if colour:
            self.shapes[sid] = (colour, x, y, w, h)
        else:
            self.shapes.pop(sid, None)


sc = ShapeClient()
ov.use_client(sc)
status(10000, 6500)
labels = {mid: text for mid, text in sc.sent if mid.startswith("shbox-ils-")}
check(sc.shapes["shbox-ils-gsb"][0] == overlay.ILS_MAGENTA and sc.shapes["shbox-ils-gsb"][2] > 100 + 66 - 5
      and labels.get("shbox-ils-gs-l") == "G/S" and "shbox-ils-locb" not in sc.shapes,
      "an overlay with shapes: the G/S scale beside the compass, the box low (the ship is high), no course yet")
status(0, 0, flags=IN_SHIP | 2)
check(not sc.shapes and [t_ for m_, t_ in sc.sent if m_ == "shbox-ils-gs-l"][-1] == "",
      "landed: the scales are taken off")
ov.use_client(c)
BODY = {"System": EURYBIA, "Body": 6, "Name": "Makalu"}
check(not any(s.startswith("APPROACH") for s in status(5000, 500, dest=BODY)), "targeting the body itself: no approach")
check(not any(s.startswith("APPROACH") for s in status(5000, 500, dest=None)), "no target: no approach")
check(not any(s.startswith("APPROACH") for s in status(0, 0, flags=IN_SHIP | 1)), "docked: no approach")
other = {"System": EURYBIA, "Body": 6, "Name": "Fresh Camp"}
if ST.db.cx.execute("SELECT 1 FROM bodies WHERE sys_id64=? AND name=?", (EURYBIA, "Makalu")).fetchone() is None:
    ST.db.cx.execute("INSERT INTO bodies (sys_id64, body_id, name) VALUES (?,?,?)", (EURYBIA, 6, "Makalu"))
ST._nav_cache = None
shown = status(40000, 4000, dest=other)
check(any(s.startswith("APPROACH Fresh Camp") and s.endswith("not known yet") for s in shown),
      "a settlement on this body not visited yet: the pale line %r" % shown[:2])

print("the glide in the log")
seen = []


class Grab(logging.Handler):
    def emit(self, record):
        seen.append(record.getMessage())


journal.logger.addHandler(Grab())
journal.logger.setLevel(logging.DEBUG)
ST._glide = False
ST.sink_open = True
status(40000, 24000, flags=IN_SHIP | (1 << 4), flags2=approach.GLIDE_BIT)
check(not ST.sink_open, "the glide begins: no sink rates during the glide")
status(39000, 23000, flags2=approach.GLIDE_BIT)
status(9000, 3100)
check(ST.sink_open, "the glide ends: the sink rates from here on teach")
glides = [m for m in seen if m.startswith(("approach | glide began", "approach | glide ended"))]
check(len(glides) == 2 and glides[0].startswith("approach | glide began at 24.0 km altitude")
      and glides[1].startswith("approach | glide ended at 3.1 km altitude, 9.0 km from Demolition Unlimited"),
      "glide begins and ends logged once each: %r" % glides)
check("approach | glide end learnt: 3.1 km (was 3.5 km, from 1 glides)" in seen
      and ST.db.get_meta(approach.GLIDE_END_KEY) == "[3100]" and ST.glide_ends == [3100]
      and ST.approach_leg["begin"]["alt"] == 24000 and ST.approach_leg["end"]["alt"] == 3100,
      "the glide end near the target learnt and kept in the database; the leg has both ends")
ST.glide_ends = None
check(journal._glide_end_alt() == 3100, "read back from the database (the next EDMC start)")

print("20.12.2026: the approach learning reset in the FIS")
check(approach.reset_pending(200.0, None) and approach.reset_pending(300.0, "200.0")
      and not approach.reset_pending(200.0, "200.0") and not approach.reset_pending(None, None),
      "a reset mark counts once, when it is newer than the one applied")
book_json = json.dumps({"anaconda": {"low": [83.9]}, "eagle": {"low": [150, 152, 148], "mid": [400]}})
ls = approach.learnt_status("[3100, 4300, 50]", book_json)
check(ls["glide_n"] == 2 and ls["glide_end_m"] == 3700 and not ls["pending"]
      and [(x["ship"], x["band"], x["n"], x["thin"]) for x in ls["sinks"]] == [("anaconda", "low", 1, True), ("eagle", "low", 3, False)],
      "LEARNING STATUS: glide ends in range, sinks per ship and band, thin below 3, out of range left out: %r" % ls)
ls = approach.learnt_status("[3100]", book_json, reset_ts=500.0, applied=None)
check(ls["pending"] and ls["glide_n"] == 0 and ls["glide_end_m"] == approach.GLIDE_END_ALT_M and ls["sinks"] == [],
      "a pending reset shows nothing learnt")
check(approach.learnt_status("not json", None)["sinks"] == [], "a broken value is nothing learnt")
ST.db.set_meta(approach.SINK_KEY, book_json)
_marks = journal.survey._learn_marks
journal.survey._learn_marks = lambda: {"approach": 900.0}
ST.glide_ends = ST.sink_book = None
seen.clear()
check(journal._glide_end_alt() == approach.GLIDE_END_ALT_M and ST.sink_book == {}
      and ST.db.get_meta(approach.GLIDE_END_KEY) == "[]" and ST.db.get_meta(approach.SINK_KEY) == "{}"
      and ST.db.get_meta(approach.RESET_KEY) == "900.0"
      and "approach | learning reset in the FIS - glide ends and sink rates forgotten" in seen,
      "the plugin forgets glide ends and sink rates once, and keeps which reset it applied")
ST.db.set_meta(approach.GLIDE_END_KEY, "[3100]")
ST.glide_ends = None
check(journal._glide_end_alt() == 3100, "the same reset is not applied twice: later learning stays")
journal.survey._learn_marks = _marks

print("arming, the call and the pad block through the hooks")
ST.approach_arm = approach.Arming()
ST.approach_track.reset()
shown = status(9000, 3000)
check(shown[0] == "APPROACH Demolition Unlimited" and not any("REQUEST DOCKING" in x for x in shown), "9 km: approach")
shown = status(7000, 2500)
check(shown[1] == "IN RANGE - REQUEST DOCKING", "7 km: the call under the name %r" % shown[:2])
check(any("docking can be requested" in m for m in seen), "the call logged")
journal._approach_docking("DockingGranted", {"event": "DockingGranted", "LandingPad": 5,
                                             "StationName": "Demolition Unlimited", "StationType": "CraterOutpost"})
shown = status(5000, 1500)
check(shown[0] == "PAD 5 - Demolition Unlimited" and shown[1].startswith("ALT ~1.5 km")
      and shown[2].startswith("SETTLEMENT 5.0 km") and shown[3] == "pad position not known yet"
      and not any(x.startswith("APPROACH") for x in shown), "granted: the pad block instead %r" % shown[:4])
with ST.db.cx:
    ST.db.cx.execute("UPDATE bodies SET gravity=6.27 WHERE sys_id64=? AND name='Makalu'", (EURYBIA,))
ST._nav_cache = None
ST.approach_track.reset()
ST.approach_track.feed(south(5800, 2600), R, time.time() - 2.0)
ST.sink_samples = []
shown = status(5000, 2500)
check("GS 400 m/s  SLOW TO ~200  SINK 50 m/s" in shown and abs(ST.approach_g - 0.6394) < 1e-3
      and len(ST.sink_samples) == 1 and abs(ST.sink_samples[0] - 50) < 0.1,
      "pad block: the speed to the settlement, the body's gravity from the scan, the fix noted %r" % ((ST.approach_g, ST.sink_samples),))
ST.sink_samples = [60.0, 70.0, 80.0, 90.0, 100.0]
status(300, 0, flags=IN_SHIP | 2)
check(json.loads(ST.db.get_meta(approach.SINK_KEY)) == {"?": {"low": [80.0]}} and ST.sink_samples == []
      and "approach | sink rate learnt: 80 m/s for ?, gravity band low (0.64 g here, 1 approaches)" in seen,
      "down: the approach's median sink rate learnt for the ship and the gravity band, logged")
ST.sink_book = None
check(journal._sink_plan()["sink"] == 80.0, "read back from the database (the next EDMC start)")
ST.approach_track.reset()
ST.approach_track.feed(south(5800, 2600), R, time.time() - 2.0)
status(5000, 2500)
check(ST.sink_samples == [] and not ST.sink_open,
      "18.12. (Eagle and Lakon Miner at Trophy Camp): after touching down a hop to another pad, no glide, teaches"
      " nothing %r" % ST.sink_samples)
fix = {"phase": "approach", "state": "on", "sink_ms": 160.0, "alt_m": 3000.0}
ST.sink_open, ST.sink_samples = True, []
journal._sink_note(fix)
journal._sink_note(dict(fix, state="final"))
journal._sink_note(fix)
check(ST.sink_samples == [160.0] and not ST.sink_open,
      "over the station (the last km): the sink rates end there, the climb or the way down after teach nothing")
# 19.12.2026 (Broo's Legacy, Anaconda): the docking computer flew from 14 s after the glide's end to
# the pad, and its descent was learnt as the pilot's sink rate (84 m/s)
del seen[:]
ST.sink_open, ST.sink_samples = True, [150.0]
journal._approach_autodock("Music", {"event": "Music", "MusicTrack": "DockingComputer"})
journal._sink_note(fix)
check(ST.autodock and not ST.sink_open and ST.sink_samples == []
      and "approach | docking computer flies - this approach teaches no sink rate" in seen,
      "the docking computer takes over: this approach's sink rates dropped, none noted after, logged %r" % seen)
ST._glide = True
status(9000, 3100)
check(not ST.sink_open, "the glide ends while the docking computer flies: no window")
journal._approach_autodock("Music", {"event": "Music", "MusicTrack": "NoTrack"})
check(not ST.autodock, "another track: the docking computer no longer flies")
journal._approach_autodock("Music", {"event": "Music", "MusicTrack": "DockingComputer"})
journal._approach_docking("Docked", {"event": "Docked"})
check(not ST.autodock, "docked: the docking computer is done")
ST.sink_samples = []
journal._approach_docking("Docked", {"event": "Docked"})
status(300, 0, flags=IN_SHIP | 1)
check(not any(x.startswith(("APPROACH", "PAD ")) for x in status(800, 400)), "after docking and the start: quiet")
check(any(x.startswith("APPROACH") for x in status(32000, 15000)), "30 km out: the approach again")

print("a docking at a ground station teaches the pad")
db = ST.db
db.ingest_journal_event({"timestamp": "2026-12-18T07:04:00Z", "event": "ApproachSettlement", "SystemAddress": EURYBIA,
                         "Name": "Demolition Unlimited", "BodyName": "Makalu", "Latitude": SET["lat"],
                         "Longitude": SET["lon"]})
db.ingest_journal_event({"timestamp": "2026-12-18T07:04:10Z", "event": "DockingGranted", "LandingPad": 4,
                         "MarketID": 3700000001, "StationName": "Demolition Unlimited",
                         "StationType": "CraterOutpost"})
with db.cx:
    db.cx.execute("INSERT INTO surface_track(sys_id64,body_name,ts,lat,lon,alt,heading,mode) VALUES (?,?,?,?,?,?,?,?)",
                  (EURYBIA, "Makalu", calendar.timegm((2026, 12, 18, 7, 4, 28, 0, 0, 0)), 9.091333, -148.876099,
                   82.0, 272.0, "ship"))
db._pos = None
db.ingest_journal_event({"timestamp": "2026-12-18T07:04:33Z", "event": "Docked", "MarketID": 3700000001,
                         "StationName": "Demolition Unlimited", "StationType": "CraterOutpost",
                         "SystemAddress": EURYBIA, "StarSystem": "Eurybia"})
row = db.cx.execute("SELECT label, detail, lat, lon FROM surface_marks WHERE kind='pad'").fetchall()
check([tuple(r) for r in row] == [("Pad 4", "Demolition Unlimited", 9.091333, -148.876099)],
      "Docked after DockingGranted: a pad mark from the track %r" % [tuple(r) for r in row])
db.ingest_journal_event({"timestamp": "2026-12-18T08:00:00Z", "event": "DockingGranted", "LandingPad": 9,
                         "MarketID": 1, "StationName": "Jameson Memorial", "StationType": "Orbis"})
db.ingest_journal_event({"timestamp": "2026-12-18T08:01:00Z", "event": "Docked", "MarketID": 1,
                         "StationName": "Jameson Memorial", "StationType": "Orbis", "SystemAddress": EURYBIA})
db.ingest_journal_event({"timestamp": "2026-12-18T08:10:00Z", "event": "DockingGranted", "LandingPad": 2,
                         "MarketID": 3700000001, "StationName": "Demolition Unlimited",
                         "StationType": "CraterOutpost"})
db.ingest_journal_event({"timestamp": "2026-12-18T08:11:00Z", "event": "DockingCancelled", "MarketID": 3700000001})
db.ingest_journal_event({"timestamp": "2026-12-18T08:12:00Z", "event": "Docked", "MarketID": 3700000001,
                         "StationName": "Demolition Unlimited", "StationType": "CraterOutpost",
                         "SystemAddress": EURYBIA})
check(db.cx.execute("SELECT COUNT(*) FROM surface_marks WHERE kind='pad'").fetchone()[0] == 1,
      "an orbital station, or a docking after the grant was cancelled: no pad mark")

# audit 5.6 H-2 (E13): the glide bit comes from shipstate, the plugin's one list of Status.json flags
from SHBOXSEARCH import shipstate  # noqa: E402
check(approach.GLIDE_BIT == shipstate.GLIDE == 1 << 12, "the glide bit comes from shipstate (audit E13)")

print("approach aid: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
