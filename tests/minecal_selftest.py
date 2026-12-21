# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6.0 (user 21.12.2026: "the whole picture"): the mining calibration - the
limpets a tonne takes from the prospector's share, the commander's habit and
the field, per ship and mining tool.

    python tests/minecal_selftest.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH import minecal  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


T = [0]


def ev(name, **kw):
    T[0] += 5
    s = T[0]
    return dict({"timestamp": "2026-12-21T%02d:%02d:%02dZ" % (8 + s // 3600, s // 60 % 60, s % 60), "event": name},
                **kw)


VOLLEY = ev("Loadout", Ship="LakonMiner", Modules=[{"Item": "hpt_miningtoolv2_fixed_large"},
                                                   {"Item": "hpt_mininglaser_fixed_medium"}])
LASER = {"Ship": "Type9_Military", "Modules": [{"Item": "hpt_mininglaser_fixed_medium"}]}


def rock(share, collectors, tonnes, late=0):
    """A prospected rock, its collectors and its tonnes; `late` tonnes come
    only after the next prospector (the refinery is slow)."""
    out = [ev("LaunchDrone", Type="Prospector"),
           ev("ProspectedAsteroid", Materials=[{"Name": "Tritium", "Proportion": share}],
              Content="$AsteroidMaterialContent_Medium;")]
    out += [ev("LaunchDrone", Type="Collection") for _ in range(collectors)]
    out += [ev("MiningRefined", Type="$tritium_name;") for _ in range(tonnes - late)]
    return out, [ev("MiningRefined", Type="$tritium_name;") for _ in range(late)]


print("setup")
check(minecal.setup_of(VOLLEY) == "lakonminer|volley", "Type-11 with the Mk II tool: volley")
check(minecal.setup_of(LASER) == "type9_military|laser", "Type-10 with lasers: laser")
check(minecal.setup_of({"Ship": "Anaconda", "Modules": [{"Item": "int_refinery_size3_class5"}]}) is None,
      "no mining tool: no setup")

print("rocks")
ring = ev("SupercruiseExit", Body="Oochoxt CZ-J b56-0 3 B Ring", BodyType="PlanetaryRing")
a, a_late = rock(20.0, 3, 15, late=4)
b, _ = rock(5.0, 0, 0)                   # left alone - the late tonnes still belong to a
c, _ = rock(10.0, 2, 7)
events = [VOLLEY, ring] + a + b[:2] + a_late + b[2:] + c + [ev("Docked")]
rs = minecal.rocks(events)
check(len(rs) == 3 and all(r["setup"] == "lakonminer|volley" for r in rs), "three rocks, the setup flown")
check([r["tonnes"].get("tritium", 0) for r in rs] == [15, 0, 7],
      "tonnes refined after the next prospector belong to the rock collectors went to: %r"
      % [r["tonnes"] for r in rs])
check(rs[0]["ring"] == "Oochoxt CZ-J b56-0 3 B Ring" and rs[0]["share"]["tritium"] == 20.0, "ring and share")
more = minecal.rocks(events + [ev("Undocked")] + rock(12.0, 1, 5)[0])
check(more[-1]["run"] != more[0]["run"] and more[-1]["ring"] is None, "docking ends the run and the ring")

print("learn")
hist = [VOLLEY, ring]
for i in range(30):
    share = (6.0, 14.0, 22.0)[i % 3]
    r_, _ = rock(share, 3, int(share * 0.7))
    hist += r_
    if i % 5 == 0:
        hist += rock(2.0, 0, 0)[0]       # every fifth rock one prospected and left
hist.append(ev("Docked"))
cal = minecal.learn(minecal.rocks(hist))["lakonminer|volley"]
check(cal["mined"] == 30 and cal["learnt"], "30 rocks mined: learnt")
check(cal["pros"] == round(36 / 30, 2) and cal["col"] == 3.0, "habit: %r prospected and %r collectors per rock mined"
      % (cal["pros"], cal["col"]))
check(minecal.expect(cal, 14.0) == 9.0, "the band's mean: %r" % minecal.expect(cal, 14.0))
check(abs(minecal.expect(None, 10.0) - 6.8) < 1e-9 and minecal.expect(None, 40.0) == minecal.CAP_DEFAULT,
      "unlearnt: 0.68 t per % up to the cap")
thin = {"k": 1.0, "cap": 26.0, "bands": [{"lo": 8.0, "hi": 12.0, "n": 1, "t": 20.0}]}
check(minecal.expect(thin, 10.0) == 12.0, "a band of one rock is drawn to K t per %%: %r" % minecal.expect(thin, 10.0))
skew = [VOLLEY, ring]
for share, t in ((10.0, 4), (10.0, 4), (10.0, 5), (10.0, 20), (10.0, 22)) * 4:
    skew += rock(share, 2, t)[0]
k = minecal.learn(minecal.rocks(skew + [ev("Docked")]))["lakonminer|volley"]["k"]
check(abs(k - 1.1) < 1e-9, "K is tonnes over shares (1.1), not the median of t per %% (0.5): %r" % k)
r = minecal.ratio_for(cal, [22.0, 22.0])
check(abs(r - (1.2 + 3.0) / 15.0) < 1e-9, "ratio for rich rocks: (p + c) / t = %r" % r)
check(minecal.ratio_for(cal, [6.0]) > 2 * r, "poor rocks take more than twice as many limpets per tonne")
load = minecal.field_load(cal, "Oochoxt CZ-J b56-0 3 B Ring", 322)
check(load and load["rocks"] == 30 and load["limpets"] == round(load["ratio"] * 322), "the field's load: %r" % load)
check(minecal.field_load(cal, "elsewhere", 322) is None, "a field never mined: none")
check(minecal.field_here(cal, "Oochoxt CZ-J b56-0") == "Oochoxt CZ-J b56-0 3 B Ring", "the field mined in this system")
check(minecal.field_here(cal, "Oochoxt CZ-J b56") is None, "a system whose name only starts alike: none")
check(minecal.field_here(cal, "Sol", prefer="Oochoxt CZ-J b56-0 3 B Ring") == "Oochoxt CZ-J b56-0 3 B Ring",
      "the hotspot you target wins when it was mined")
laser = minecal.learn(minecal.rocks([dict(LASER, event="Loadout", timestamp="2026-12-21T07:00:00Z")] + hist[1:]))
check(set(laser) == {"type9_military|laser"}, "the same rocks from a Type-10 with lasers learn apart")

print("session")
check(minecal.session(cal, [], "tritium") is None, "no rock yet: nothing")
s1 = minecal.session(cal, minecal.rocks([VOLLEY] + rock(25.0, 2, 0)[0]), "tritium")
check(s1 and s1["mined"] == 0 and s1["prospected"] == 1 and s1["ratio"] == minecal.ratio_for(cal, [25.0]),
      "the first prospector already predicts, with the habit: %r" % s1)
run = minecal.rocks([VOLLEY] + rock(25.0, 2, 17)[0] + rock(3.0, 0, 0)[0] + rock(27.0, 2, 18)[0])
s3 = minecal.session(cal, run, "tritium")
check(s3["mined"] == 2 and s3["col"] == 2.0 and s3["pros"] == 1.5, "own habit from two rocks mined: %r" % s3)
check(s3["ratio"] < minecal.ratio_for(cal, [14.0]), "rich rocks: fewer limpets per tonne than the average")

print("fails = %d" % fails)
sys.exit(1 if fails else 0)
