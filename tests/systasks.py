# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): the task flow of one system (systasks.py) - the steps of the
mockup's sphere scenarios 0-6, the modes without a sphere, the profiles,
the short forms for panel and overlay, and odd facts that must never raise.

    python tests/systasks.py      (from the plugin folder)
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import systasks  # noqa: E402

sys.stdout.reconfigure(errors="replace")    # the marks on a Windows console

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def states(res):
    return {s["key"]: s["state"] for s in res["steps"]}


PLANETS = [
    {"short": "A 3", "ls": 1240, "terraform": "Terraformable", "mapped": False},
    {"short": "A 4", "ls": 1250, "bio": 2, "mapped": False},
    {"short": "B 1", "ls": 3400, "valuable": True, "mapped": False},
    {"short": "B 2", "ls": 3500, "mapped": False},                       # icy, counts nowhere but "mapping"
]
STOPS = [{"short": "A 4", "ls": 1250, "work": "Bio 2", "done": False},
         {"short": "B 1", "ls": 3400, "work": "DSS", "done": False}]
JUMP = {"name": "DEMO SECTOR AB-C d1-43", "ly": 17.3, "star_class": "K", "scoop": True}


def sphere(**kw):
    f = {"system": {"name": "DEMO SECTOR AB-C d1-42"}, "sphere": {"active": True},
         "fss": {"honk": False}, "dss": {"planets": [dict(p) for p in PLANETS]},
         "bodies": {"stops": [dict(s) for s in STOPS]}}
    f.update(kw)
    return f


print("sphere scenario 0: just arrived, no honk")
r = systasks.build(sphere())
check(r["mode"] == "sphere", "mode sphere while a sphere is active")
check(states(r)["fss"] == "active", "FSS is the next action")
check(systasks.next_text(r) == "Honk: discovery scan", "next: the honk (%s)" % systasks.next_text(r))
check(states(r)["panel"] == "na", "no PANEL step without WAYFINDER")
check(states(r)["jump"] == "open", "no target yet: JUMP open")

print("scenario 1: honked, 5 of 12 bodies scanned")
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 7}))
check(systasks.next_text(r) == "Finish the FSS: 5 bodies open", systasks.next_text(r))
check(r["steps"][0]["count"] == [7, 12], "count 7/12")

print("scenario 2: FSS done - map the planet the route flies to first")
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 12}))
check(states(r)["fss"] == "done", "all bodies scanned: FSS done")
check(states(r)["dss"] == "active", "DSS next")
check(systasks.next_text(r) == "DSS: map A 4 · bio 2 · 1,250 LS", systasks.next_text(r))
check(systasks.next_text(systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 12}, bodies={})))
      == "DSS: map A 3 · terraformable · 1,240 LS", "without a route the nearest one")
check(r["steps"][1]["count"] == [0, 3], "3 planets count under 'full' (the icy one not)")

print("scenario 3: WAYFINDER on, candidates in reach")
pl = [dict(p, mapped=True) for p in PLANETS]
f = sphere(fss={"complete": True}, dss={"planets": pl}, bodies={"stops": [dict(s, done=True) for s in STOPS]},
           panel={"wayfinder": True, "candidates": 6, "selected": 0})
r = systasks.build(f)
check(systasks.STEP_KEYS.index("panel") == systasks.STEP_KEYS.index("jump") - 1,
      "5.6.0 (user 20.12.2026): PANEL is the last step before the jump")
check(states(r)["panel"] == "active" and r["steps"][3]["kind"] == "you", "PANEL is the commander's step")
check(systasks.next_text(r).startswith("Panel sweep:"), "next: the panel sweep")
check("Panel 6 cand." in systasks.strip_text(r), "strip shows the candidates (%s)" % systasks.strip_text(r))
f["panel"]["checked"] = True
check(states(systasks.build(f))["panel"] == "done", "PANEL CHECKED in GALAXY ticks it")
f["panel"] = {"wayfinder": True, "candidates": 0}
check(states(systasks.build(f))["panel"] == "na", "no candidates in reach: no PANEL step")

print("scenario 3b (N4, 5.6.0): the sweep as a standard step of the sphere, without WAYFINDER")
f["panel"] = {"wayfinder": False, "candidates": 0, "sphere": True, "due": 4, "selected": 0}
r = systasks.build(f)
check(states(r)["panel"] == "active" and "Panel 4 cand." in systasks.strip_text(r),
      "a sweep pays here: PANEL open with the candidates it can rule out (%s)" % systasks.strip_text(r))
f["panel"].update(due=0, checked=True, selected=9)
check(states(systasks.build(f))["panel"] == "done", "PANEL CHECKED in the FIS ticks it (no longer due)")
f["panel"] = {"wayfinder": False, "sphere": True, "due": 0}
check(states(systasks.build(f))["panel"] == "na", "a sweep near by already: no PANEL step")
f["panel"] = {"wayfinder": False, "sphere": False, "due": 4}
check(states(systasks.build(f))["panel"] == "na", "outside a sphere: no PANEL step")

print("scenario 4: bodies")
r = systasks.build(sphere(fss={"complete": True}, dss={"planets": pl}))
check(systasks.next_text(r) == "Fly to A 4: Bio 2 · 1,250 LS", systasks.next_text(r))

print("scenario 5: all done, a target known")
st = [dict(s, done=True) for s in STOPS]
r = systasks.build(sphere(fss={"complete": True}, dss={"planets": pl}, bodies={"stops": st}, jump=JUMP))
check(states(r) == {"fss": "done", "dss": "done", "panel": "na", "bodies": "done", "jump": "active"},
      "everything done, JUMP the next action (%s)" % states(r))
check(systasks.next_text(r) == "System done – jump: DEMO SECTOR AB-C d1-43 · 17.3 ly", systasks.next_text(r))
check(systasks.strip_text(r) == "✓FSS · ✓DSS · ✓Bodies · ✓Jump", systasks.strip_text(r))

print("scenario 6: all done, no target")
r = systasks.build(sphere(fss={"complete": True}, dss={"planets": pl}, bodies={"stops": st}))
check(systasks.next_text(r) == "System done – pick the next target", systasks.next_text(r))

print("profiles")
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 3}, profile="quick"))
check(states(r)["fss"] == "done" and states(r)["dss"] == "na" and states(r)["bodies"] == "na",
      "quick: the honk is enough, no DSS, no stops (%s)" % states(r))
r = systasks.build(sphere(fss={"complete": True}, profile="mapping"))
check(r["steps"][1]["count"] == [0, 4], "mapping: every planet counts")
r = systasks.build(sphere(fss={"complete": True}, profile="bio"))
check(r["steps"][1]["count"] == [0, 1], "bio: only the planet with signals")
r = systasks.build(sphere(fss={"complete": True}, profile={"name": "custom", "dss": ("first",)},
                          dss={"planets": [dict(PLANETS[3], first=True)]}))
check(r["steps"][1]["count"] == [0, 1] and "undiscovered" in systasks.next_text(r), "custom: undiscovered planets")
check(systasks.profile_of({"profile": "nonsense"})["name"] == "full", "an unknown profile falls back to 'full'")
cp = systasks.custom_profile(True, "bio, first,evil")
check(cp == {"name": "custom", "fss": "honk", "dss": ("bio", "first"), "bodies": True},
      "custom from its settings, unknown kinds dropped (%s)" % (cp,))
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 1}, profile=cp))
check(states(r)["fss"] == "done" and r["steps"][1]["count"] == [0, 1], "custom: honk enough, bio counts")
r = systasks.build(sphere(fss={"complete": True}, profile=systasks.custom_profile(False, "")))
check(states(r)["dss"] == "na", "custom with nothing ticked: no DSS step")

print("modes without a sphere")
check(systasks.detect_mode({}) == "free", "nothing known: free exploration")
check(systasks.detect_mode({"docked": True}) == "bubble", "docked: bubble")
check(systasks.detect_mode({"system": {"populated": True}}) == "bubble", "populated: bubble")
check(systasks.detect_mode({"mining_recent": True, "docked": True}) == "mining", "prospected lately: mining")
check(systasks.detect_mode({"profile": {"mode": "sphere"}}) == "free",
      "fixed 'sphere' without an active sphere: the exploration steps")
r = systasks.build({"system": {"populated": True}, "session": {"systems": 14, "ly": 612.4}})
check(r["steps"] == [] and systasks.next_text(r) == "Free flight – no task here · today: 14 systems, 612 ly",
      systasks.next_text(r))
check(systasks.next_text(systasks.build({"docked": True})) == "Free flight – no task here", "bubble without session")
r = systasks.build({"mining_recent": True, "mining": {"hotspot": "Platinum", "at_ring": True, "prospected": 3,
                                                      "best": "Platinum 38 %", "cargo": 40, "capacity": 64}})
check([s["key"] for s in r["steps"]] == ["hotspot", "prospector", "cargo"], "mining: three steps without tritium")
check(systasks.next_text(r) == "Fill the hold: 24 t free", systasks.next_text(r))
r = systasks.build({"mining_recent": True, "mining": {"cargo": 64, "capacity": 64, "at_ring": True,
                                                      "prospected": 1, "tritium": True}})
check(systasks.next_text(r) == "Bring the tritium to the carrier", systasks.next_text(r))

print("22.12.2026: a hold full of ore, not of limpets")
r = systasks.build({"mining_recent": True, "mining": {"cargo": 322, "limpets": 58, "capacity": 322, "at_ring": True,
                                                      "prospected": 9}})
check(systasks.next_text(r) == "No room left: launch the 58 limpets as collectors, the ore takes their place",
      "322/322 with 58 limpets is not done (%s)" % systasks.next_text(r))
check(r["steps"][-1]["count"] == [264, 322], "the count is the ore (%s)" % r["steps"][-1]["count"])
r = systasks.build({"mining_recent": True, "mining": {"cargo": 322, "limpets": 0, "capacity": 322, "at_ring": True,
                                                      "prospected": 9}})
check(systasks.next_text(r) == "Hold full – back to the carrier or a market", "full with none left: home")

print("22.12.2026: where you are on the plotted route")
hops = ["G", "K", "F", "L", "T", "Y", "T2"]
check(systasks.route_ahead(hops, "L", 3) == 4, "after the current system")
check(systasks.route_ahead(hops, "Elsewhere", 3) == 4, "off the route: the game's own count of jumps left")
check(systasks.route_ahead(hops, None) == 1, "nothing known: the second")
check(systasks.route_ahead(hops, "T2") == 7, "at the end: nothing ahead")

print("short forms")
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 12}))
lines = systasks.overlay_lines(r)
check(len(lines) <= systasks.OVERLAY_MAX and all(len(t) <= systasks.LINE_MAX for t, _c in lines),
      "overlay: at most 4 lines of 44 characters")
check(lines[0][1] == "head" and lines[-1][0].startswith("▸ DSS"), "head first, the next action last")
check(set(c for _t, c in lines) <= {"head", "data", "warn", "alert", "dim", "new"}, "only overlay colours")

print("E1: emergency lists - each trigger, and each closes by itself")
A = systasks.Alerts
T0 = 1000.0


def nn_of(al, now=T0, jumps_left=None, base=None):
    f = dict(base or sphere(fss={"honk": True, "body_count": 3, "scanned": 1}))
    f["alerts"] = al.facts(jumps_left)
    return systasks.build(f, now)


a = A()
check(nn_of(a)["nn"] == [] and nn_of(a)["chips"] == [], "no emergency: no list, no chip")
# fuel: Status.json Flags bit 19 (the journal has no event for it)
check(a.status(1 << 19, T0), "low-fuel flag: a change")
r = nn_of(a, jumps_left=3)
check([x["key"] for x in r["nn"]] == ["fuel"] and r["nn"][0]["level"] == "warn", "FUEL LOW, amber")
check(systasks.next_text(r) == "⚠ FUEL LOW – 3 full-range jumps left", systasks.next_text(r))
check(r["steps"] and systasks.strip_text(r).startswith("FSS"), "the normal list stays, folded into its strip")
a.status(0, T0)
check(nn_of(a, jumps_left=0)["nn"][0]["level"] == "danger", "less than one full jump: red even without the flag")
check(nn_of(a, jumps_left=3)["nn"] == [], "flag gone and fuel enough: the list closes")
f = {"alerts": {"fuel": {"low": True, "jumps_left": 2, "scoop": {"name": "Scoop Sys", "ly": 7.25}}}}
check(systasks.render(systasks.build(f)["nn"][0]["items"][1]) == "Scoop star: Scoop Sys · 7.2 ly",
      "the nearest scoop star when known")
# KOMFORT: a calm low-fuel list (a scoop star lies ahead) is not "warn" and calls no display up
a = A()
a.status(1 << 19, T0)
fc = a.facts(4, True, calm=True)
check(systasks._nn_fuel(fc["fuel"])[0] == "calm" and systasks.PRIO["calm"] == 0, "calm fuel list: level calm, PRIO 0")
check(systasks._nn_fuel(a.facts(4, True)["fuel"])[0] == "warn", "not calm: warn as before")
# heat: HeatWarning / HeatDamage (HeatDamage never occurred in the commander's
# journals - synthetic, after Frontier's journal manual)
a = A()
a.feed("HeatWarning", {"event": "HeatWarning"}, T0)
r = nn_of(a, now=T0 + 10)
check(r["nn"][0]["key"] == "heat" and r["nn"][0]["level"] == "warn", "HEAT after HeatWarning")
a.feed("HeatDamage", {"event": "HeatDamage"}, T0 + 20)
check(systasks.render(nn_of(a, now=T0 + 30)["nn"][0]["items"][0]) == "Heat damage taken", "HeatDamage named")
check(nn_of(a, now=T0 + 20 + systasks.HEAT_CLOSE_S)["nn"] == [], "60 s without heat: closed")
check(a.expired(T0 + 20 + systasks.HEAT_CLOSE_S) and a.facts() == {}, "and the fold forgets it")
a.status(1 << 20, T0 + 100)
check(nn_of(a, now=T0 + 101)["nn"][0]["key"] == "heat", "Status flag overheating opens it too")
# hull: HullDamage below HULL_LOW, a chip after the next jump, gone after Repair
a = A()
a.feed("HullDamage", {"Health": 0.8, "PlayerPilot": True}, T0)
check(nn_of(a)["nn"] == [], "hull 80 %: above HULL_LOW, no list")
a.feed("HullDamage", {"Health": 0.5, "PlayerPilot": False}, T0)
check(nn_of(a)["nn"] == [], "not the own ship (PlayerPilot false): no list")
a.feed("HullDamage", {"Health": 0.54, "PlayerPilot": True}, T0)
r = nn_of(a)
check(r["nn"][0]["key"] == "hull" and r["nn"][0]["level"] == "danger", "HULL DAMAGED, red")
check(systasks.render(r["nn"][0]["items"][0]) == "Hull 54 %", "hull in percent")
a.feed("FSDJump", {}, T0 + 60)
r = nn_of(a)
check(r["nn"] == [] and systasks.strip_text(r).endswith("Hull 54 %"), "after the jump: a quiet chip (%s)"
      % systasks.strip_text(r))
a.feed("Repair", {"Items": ["Wear", "Hull"]}, T0 + 90)
check(nn_of(a)["chips"] == [], "Repair of the hull: gone")
a.feed("HullDamage", {"Health": 0.3}, T0 + 100)
a.feed("RepairAll", {}, T0 + 110)
check(a.facts() == {}, "RepairAll: gone")
# 22.12.2026: the Loadout has the hull of the ship you sit in
a.feed("Loadout", {"HullHealth": 0.32}, T0 + 120)
check(systasks.render(nn_of(a)["nn"][0]["items"][0]) == "Hull 32 %", "after a login: the damage is still there")
a.feed("Loadout", {"HullHealth": 1.0}, T0 + 130)
check(a.facts() == {}, "another ship at 100 %: gone")
# FSD: JetConeDamage (never occurred - synthetic, after Frontier's manual)
a = A()
a.feed("JetConeDamage", {"event": "JetConeDamage", "Module": "$int_hyperdrive_size5_class5_name;"}, T0)
check(nn_of(a)["nn"][0]["key"] == "fsd", "FSD DAMAGED after JetConeDamage")
a.feed("FSDJump", {}, T0 + 30)
check(nn_of(a)["nn"] == [], "the next jump closes it")
# loss: Died, closed by the next Location / LoadGame
a = A()
a.feed("HullDamage", {"Health": 0.2}, T0)
a.feed("Died", {}, T0 + 5)
r = nn_of(a)
check([x["key"] for x in r["nn"]] == ["loss"], "SHIP LOST; the old ship's damage is gone")
a.feed("Resurrect", {"Option": "rejoin"}, T0 + 60)
check(nn_of(a)["nn"] == [], "Resurrect closes it")
# priority: danger before warn, then the oldest first
a = A()
a.feed("HeatWarning", {}, T0)
a.feed("JetConeDamage", {}, T0 + 2)
a.feed("HullDamage", {"Health": 0.4}, T0 + 1)
r = nn_of(a, now=T0 + 3)
check([x["key"] for x in r["nn"]] == ["hull", "fsd", "heat"], "danger first, then by time (%s)"
      % [x["key"] for x in r["nn"]])
lines = systasks.overlay_lines(r)
check(lines[0] == ("⚠ HULL DAMAGED  +FSD DAMAGED HEAT", "alert"), "overlay: the list replaces TASKS (%s)" % (lines[0],))
check(len(lines) <= systasks.OVERLAY_MAX and all(len(t) <= systasks.LINE_MAX for t, _c in lines),
      "at most 4 lines of 44 characters")
r = nn_of(a, now=T0 + 3, base={"docked": True})
check(r["mode"] == "bubble" and r["nn"], "an emergency shows in the bubble too")

print("E2: before the jump - each check ticks itself, none holds the jump")
DONE = dict(fss={"honk": True, "body_count": 2, "scanned": 2}, jump={"name": "Next Sys", "ly": 14.2},
            dss={"planets": [dict(p, mapped=True) for p in PLANETS]},
            bodies={"stops": [dict(s, done=True) for s in STOPS]})
r = systasks.build(sphere(**DONE))
check("checks" not in [s for s in r["steps"] if s["key"] == "jump"][0], "no facts: no checks")
check(systasks.strip_text(r) == "✓FSS · ✓DSS · ✓Bodies · ✓Jump", "and the strip as before (%s)"
      % systasks.strip_text(r))
pj = {"fuel": {"jumps_left": 2, "need": 3}, "scoop": {"full": False, "target": False, "route": True, "n": 3},
      "carrier": {"after_ly": 120.0, "reach_ly": 300.0}, "tritium": {"short": False, "need": 900, "have": 1200}}
r = systasks.build(sphere(prejump=pj, **DONE))
j = [s for s in r["steps"] if s["key"] == "jump"][0]
check([(c["key"], c["state"]) for c in j["checks"]] == [("fuel", "open"), ("scoop", "done"), ("carrier", "done"),
                                                        ("tritium", "done")], "FUEL open, the rest ticked")
check(j["checks"][0]["warn"] and not any(c["warn"] for c in j["checks"][1:]), "only fuel is amber")
check(systasks.strip_text(r).endswith("Jump ✓3/4"), "strip: 'Jump ✓3/4' (%s)" % systasks.strip_text(r))
check(r["next"]["key"] == "jump" and systasks.next_text(r) == "System done – jump: Next Sys · 14.2 ly · "
      "Fuel for 2 of 3 jumps", "the open check stands in Next: %s" % systasks.next_text(r))
lines = systasks.overlay_lines(r)
check(lines[-1] == ("○ Fuel for 2 of 3 jumps", "warn") and len(lines) <= systasks.OVERLAY_MAX,
      "overlay: the open check on its own line, amber (%s)" % (lines[-1],))
pj["fuel"]["jumps_left"] = 5
r = systasks.build(sphere(prejump=pj, **DONE))
check(systasks.strip_text(r).endswith("✓Jump") and "note" not in r["next"], "all ticked: ✓Jump, no note")
check(len([c for c in systasks.pre_checks({"prejump": dict(pj, scoop={"full": True})})]) == 3,
      "tank full: no SCOOP check")
c = systasks.pre_checks({"prejump": {"carrier": {"after_ly": 500, "reach_ly": 300}}})[0]
check(systasks.render(c["text"]) == "Carrier 500.0 ly after the jump – beyond the fuel reach of 300.0 ly"
      and not c["warn"], "carrier beyond reach: open, not amber")
c = systasks.pre_checks({"prejump": {"tritium": {"short": True, "need": 900, "have": 400}}})[0]
check(c["state"] == "open" and c["key"] == "tritium", "tritium short: open")
r = systasks.build(sphere(prejump=dict(pj, fuel={"jumps_left": 0, "need": 1}),
                          fss={"honk": True, "body_count": 3, "scanned": 1}, jump={"name": "Next Sys"}))
check(r["next"]["key"] == "fss" and "note" not in r["next"], "jump not the next action: no note in Next")

print("E3: the flight plan of the sphere")
sp = {"active": True, "done": 23, "total": 37, "minutes": [6, 8, 7, 9, 10]}
p = systasks.flightplan({"sphere": sp})
check(p == {"done": 23, "total": 37, "open": 14, "pct": 62.2, "hours": 1.87, "n": 5, "min_per_system": 8},
      "14 open x mean 8 min (%s)" % p)
check(systasks.eta_text(p["hours"]) == "~1h52" and systasks.eta_text(0.5) == "~30 min"
      and systasks.eta_text(None) == "–", "time left as ~1h52 / ~30 min / –")
check(systasks.flightplan({"sphere": dict(sp, minutes=[6, 8, 7, 9])})["hours"] is None,
      "fewer than 5 learnt systems: no time, '–'")
check(systasks.flightplan({"sphere": dict(sp, active=False)}) is None
      and systasks.flightplan({"sphere": {"active": True}}) is None, "no sphere or no count: no plan")
r = systasks.build(sphere(fss={"honk": True, "body_count": 12, "scanned": 12}, sphere=sp))
check(systasks.strip_text(r).endswith(" · Sphere 23/37 ~1h52"), "panel: appended to Tasks (%s)"
      % systasks.strip_text(r))
lines = systasks.overlay_lines(r)
check(lines[0][0].startswith("SPHERE 23/37 · ~1h52") and "Sphere" not in lines[1][0],
      "overlay: the head of the block, the strip without it (%s)" % [x[0] for x in lines[:2]])
check(all(len(t) <= systasks.LINE_MAX for t, _c in lines), "still 44 characters")
check(systasks.flightplan({"sphere": dict(sp, done=50)})["open"] == 0, "more visited than known: none open")

print("E4: the worth of each step")
pl = [{"short": "1", "ls": 400, "terraform": "Terraformable", "scan_cr": 300_000, "map_cr": 1_500_000},
      {"short": "2", "ls": 900, "valuable": True, "scan_cr": 500_000, "map_cr": 3_500_000},
      {"short": "3", "ls": 50, "scan_cr": 500, "map_cr": 2_000}]
r = systasks.build(sphere(fss={"honk": True, "body_count": 4, "scanned": 4, "value": 820_000},
                          dss={"planets": pl}))
st = {x["key"]: x for x in r["steps"]}
check(st["dss"]["value"] == 4_200_000 and not st["dss"]["low"], "DSS: what mapping the two adds, ~4.2M")
check(st["fss"]["value"] == 820_000, "FSS: the scans' worth")
check("DSS 0/2 ~4.2M" in systasks.strip_text(r), "strip: 'DSS 0/2 ~4.2M' (%s)" % systasks.strip_text(r))
pl[1]["mapped"] = True
r = systasks.build(sphere(fss={"honk": True, "body_count": 4, "scanned": 4}, dss={"planets": pl}))
check([x for x in r["steps"] if x["key"] == "dss"][0]["value"] == 1_200_000, "one mapped: only the rest ahead")
cheap = [{"short": "3", "ls": 50, "scan_cr": 500, "map_cr": 2_000}]
r = systasks.build(sphere(fss={"honk": True, "body_count": 2, "scanned": 2},
                          dss={"planets": cheap}, profile="mapping"))
d = [x for x in r["steps"] if x["key"] == "dss"][0]
check(d["low"] and d["state"] == "active" and "~" not in systasks.strip_text(r),
      "under 50 kcr: dim, still the next action, no value in the strip")
check(systasks.cr_text(4_210_000) == "~4.2M" and systasks.cr_text(48_000) == "~48k" and systasks.cr_text(None) == "",
      "credits short")
check("value" not in [x for x in systasks.build(sphere())["steps"] if x["key"] == "dss"][0],
      "no values in the facts: none shown (never a promise the data does not back)")
f = sphere(fss={"honk": True, "body_count": 2, "scanned": 2}, dss={"planets": cheap}, profile="mapping")
f["value_low"] = 1_000
d = [x for x in systasks.build(f)["steps"] if x["key"] == "dss"][0]
check(not d["low"] and d["value"] == 1_500, "the threshold is the plugin's option: 1 kcr - 1.5 kcr pays")
f["value_low"] = "junk"
check([x for x in systasks.build(f)["steps"] if x["key"] == "dss"][0]["low"], "an odd option: the 50 kcr default")

print("E5: unsold data at stake")
rk = systasks.risk({"risk": {"unsold": 48_000_000, "carrier_ly": 1200.4}})
check(rk["warn"] is False and systasks.render(rk["text"]) == "~48.0M unsold · 1,200 ly from the carrier",
      "under 50 Mcr: plain text (%s)" % systasks.render(rk["text"]))
check(systasks.risk({"risk": {"unsold": 60_000_000}})["warn"], "over 50 Mcr: amber")
check(not systasks.risk({"risk": {"unsold": 60_000_000, "threshold": 100_000_000}})["warn"], "the threshold is an option")
check(systasks.risk({"risk": {"unsold": 0}}) is None and systasks.risk({}) is None, "nothing unsold: nothing shown")
r = systasks.build(sphere(risk={"unsold": 60_000_000, "carrier_ly": 900}, **DONE))
check(r["chips"][-1]["key"] == "risk" and r["chips"][-1]["warn"], "a chip, amber")
check(systasks.strip_text(r).endswith("~60.0M unsold · 900 ly from the carrier"), systasks.strip_text(r))
j = [x for x in r["steps"] if x["key"] == "jump"][0]
check(j["checks"][-1]["key"] == "data" and j["checks"][-1]["state"] == "open", "E2: DATA, shown, never ticked")
a = A()
a.feed("HullDamage", {"Health": 0.4}, T0)
f = dict(sphere(risk={"unsold": 20_000_000}), alerts=a.facts())
check(systasks.render(systasks.build(f, T0)["nn"][0]["items"][-1]) == "~20.0M unsold",
      "E1: in the hull list, even under the threshold")

print("threat warning: the THREAT / UNDER ATTACK list on the warning levels")
import threatwarn  # noqa: E402


def threat_view(level):
    w = threatwarn.Watch()
    w.feed("FSDJump", {"event": "FSDJump", "StarSystem": "Test System", "SystemSecurity": "$SYSTEM_SECURITY_low;"},
           T0 - 100)
    if level == 3:
        w.feed("UnderAttack", {"event": "UnderAttack", "Target": "You"}, T0)
    else:
        w.feed("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "Message": "$Pirate_OnStartScanCargo08;",
                               "From": "$npc_name_decorate:#name=Test Pilot;"}, T0)
    return threatwarn.view(w.snapshot(), T0 + 1)


def check_threat_nn():
    f = dict(sphere(), alerts={"threat": threatwarn.nn_facts(threat_view(3))})
    r = systasks.build(f, T0 + 1)
    check([x["key"] for x in r["nn"]] == ["threat"] and r["nn"][0]["level"] == "danger", "threat list, danger")
    check(r["nn"][0]["title"] == threatwarn.msg("title_attack"), "the list's title is the threat's own: UNDER ATTACK")
    f["alerts"]["threat"] = threatwarn.nn_facts(threat_view(2))
    r = systasks.build(f, T0 + 1)
    check(r["nn"][0]["level"] == "warn" and r["nn"][0]["title"] == threatwarn.msg("title_warn"), "level 2: warn, THREAT")
    f["alerts"]["hull"] = {"health": 0.4, "at": T0 + 2}
    r = systasks.build(f, T0 + 3)
    check([x["key"] for x in r["nn"]] == ["hull", "threat"], "a danger hull list goes before a warn threat")
    f = dict(sphere(risk={"unsold": 20_000_000}), alerts={"threat": threatwarn.nn_facts(threat_view(3))})
    check(systasks.render(systasks.build(f, T0 + 1)["nn"][0]["items"][-1]) == "~20.0M unsold",
          "E5: unsold data at stake is added to the threat list")
    check(systasks._nn_threat({"level": "bogus", "items": None}) == ("warn", []), "odd facts: warn, no items")


def check_threat_causes():
    f = dict(sphere(), alerts={"threat": threatwarn.nn_facts(threat_view(3))})
    c = systasks.page_causes(systasks.build(f, T0 + 1), f)["nn"]
    check({"key": "threat", "level": 3} in c, "level 3 cause on nn")
    f["alerts"]["threat"] = threatwarn.nn_facts(threat_view(2))
    c = systasks.page_causes(systasks.build(f, T0 + 1), f)["nn"]
    check({"key": "threat", "level": 2} in c, "level 2 cause on nn")


def check_tasks_block_skips_threat():
    f = dict(sphere(), alerts={"threat": threatwarn.nn_facts(threat_view(3))})
    lines = systasks.overlay_lines(systasks.build(f, T0 + 1))
    check(lines[0][0].startswith("TASKS") or lines[0][0].startswith("SPHERE"), "only threat open: the normal block")
    check(not any("UNDER ATTACK" in t for t, _c in lines), "the column carries the threat line, not the block")
    f["alerts"]["fuel"] = {"low": True, "jumps_left": 2}
    lines = systasks.overlay_lines(systasks.build(f, T0 + 1))
    check(lines[0][0] == "⚠ FUEL LOW", "threat and fuel: FUEL LOW, no +UNDER ATTACK suffix: %r" % lines[0][0])


check_threat_nn()
check_threat_causes()
check_tasks_block_skips_threat()

print("every text is a template of MSG (the FIS translates them)")
seen = set()


def walk(m):
    if isinstance(m, dict) and "t" in m and not m.get("raw"):
        seen.add(m["t"])


for f in (sphere(), sphere(fss={"honk": True, "body_count": 3, "scanned": 1}), {"docked": True},
          {"mining_recent": True, "mining": {"capacity": 10}},
          {"alerts": {"fuel": {"low": True, "jumps_left": 2, "scoop": {"name": "S", "ly": 3}},
                      "heat": {"at": 1, "damage": True, "scooping": True}, "fsd": {"at": 1},
                      "hull": {"health": 0.5, "afmu": True, "carrier_ly": 40}, "loss": {"at": 1, "unsold": 5e6}}},
          {"alerts": {"fuel": {"low": True}, "heat": {"at": 1}, "hull": {"health": 0.5, "afmu": False}}},
          {"alerts": {"hull": {"health": 0.5, "jumped": True}}},
          sphere(prejump=pj, **DONE), sphere(prejump={"fuel": {"jumps_left": 9}, "scoop": {"target": True},
                                                      "carrier": {"after_ly": 9e3, "reach_ly": 1},
                                                      "tritium": {"short": True, "need": 5, "have": 1}}, **DONE),
          sphere(prejump={"scoop": {"n": 2}}, **DONE),
          sphere(risk={"unsold": 9e7, "carrier_ly": 5}, **DONE), {"risk": {"unsold": 5e6}}):
    rr = systasks.build(f)
    walk(rr["next"]["text"])
    for x in rr["nn"]:
        walk(x["title"])
        for it in x["items"]:
            walk(it)
    for c in rr["chips"]:
        walk(c["text"])
    walk(rr["next"].get("note"))
    for st in rr["steps"]:
        for c in st.get("checks") or []:
            walk(c["text"])
    for s in rr["steps"]:
        for k in ("label", "detail", "act"):
            walk(s.get(k))
check(seen <= set(systasks.MSG.values()), "no text outside MSG (%s)" % (seen - set(systasks.MSG.values())))


print("E8: page priority and the display rules 1-4")
check(systasks.PRIO["danger"] > systasks.PRIO["warn"] > systasks.PRIO["arrive"] > 0, "warning > caution > advisory")
import situation  # noqa: E402
check(situation.PRIORITY["hazard"] < situation.PRIORITY["risk"] < situation.PRIORITY["system"]
      and systasks.PRIO["risk"] > systasks.PRIO["arrive"], "the same order as SITUATION: warnings, then tasks")


def C(**pages):
    """causes per page: C(fuel=[("fuel", 2)])"""
    return {p: [{"key": k, "level": lv} for k, lv in v] for p, v in pages.items()}


FUEL, HULL = ("fuel", 2), ("hull", 3)
d = systasks.Displayer(["tasks", "jump", "fuel"])
check(d.tick(C(), 0)["page"] == "tasks", "start: the ring's first page")
r = d.tick(C(nn=[FUEL], fuel=[FUEL]), 1)
check(r["page"] == "fuel" and r["back"] == "tasks", "rule 1: fuel low calls up FUEL at once (the ring's page first)")
d.go("tasks", 2)
r = d.tick(C(nn=[FUEL], fuel=[FUEL]), 3)
check(r["page"] == "tasks", "rule 3: switched away = acknowledged, nothing comes back (%s)" % r["page"])
check([c["key"] for c in r["chips"]] == ["fuel"] and r["chips"][0]["page"] == "fuel", "a chip stays at the edge")
r = d.tick(C(nn=[HULL, FUEL], fuel=[FUEL]), 4)
check(r["page"] == "nn" and r["back"] == "tasks", "a warning (hull) still calls up its page")
r = d.tick(C(nn=[FUEL], fuel=[FUEL]), 5)
check(r["page"] == "tasks", "rule 2: hull over - back to the page before; fuel stays acknowledged")
r = d.tick(C(), 6)
check(r["page"] == "tasks" and r["chips"] == [] and d.acked == {}, "all over: no chips, the ack is forgotten")
r = d.tick(C(nn=[("fuel", 3)], fuel=[("fuel", 3)]), 7)
check(r["page"] == "fuel", "worse than acknowledged (below one jump): it calls up again")

d = systasks.Displayer(["tasks", "jump"])
d.touch(0)
r = d.tick(C(tasks=[("arrive:1", 1)], jump=[("target:B", 1)]), 5)
check(r["page"] == "tasks", "rule 4: an advisory waits while the display is in use")
r = d.tick(C(tasks=[("arrive:1", 1)], jump=[("target:B", 1)]), 11)
check(r["page"] == "jump", "rule 4: after 10 s alone the advisory comes (target set -> NEXT JUMP)")
r = d.tick(C(tasks=[("arrive:1", 1)], jump=[("target:B", 1)]), 40)
check(r["page"] == "jump", "an advisory shown once does not come again")
r = d.tick(C(tasks=[("arrive:2", 1)]), 60)
check(r["page"] == "tasks", "arrival elsewhere: back / TASKS")
d2 = systasks.Displayer(["tasks", "jump"], auto=False)
check(d2.tick(C(jump=[("target:B", 1)]), 100)["page"] == "tasks", "auto off: advisories never switch")

dm, ds = systasks.Displayer(["tasks"], side=True), systasks.Displayer(["jump", "fuel"], role="side")
check(dm.tick(C(fuel=[FUEL]), 1)["page"] == "tasks" and ds.tick(C(fuel=[FUEL]), 1)["page"] == "fuel",
      "caution goes to the side display when there is one")
check(dm.tick(C(nn=[HULL]), 2)["page"] == "nn" and ds.tick(C(nn=[HULL]), 2)["page"] != "nn",
      "a warning goes to the main display")
fx = systasks.Displayer(["jump"], role="fixed")
r = fx.tick(C(nn=[HULL, FUEL], fuel=[FUEL]), 1)
check(r["page"] == "jump" and [c["key"] for c in r["chips"]] == ["hull", "fuel"], "fixed: never taken over, only chips")
check(systasks.Displayer([]).cur == "tasks" and systasks.Displayer(["x"], role="odd").role == "main", "odd profile")
check(systasks.Displayer(["tasks"]).tick("junk", 0)["page"] == "tasks", "odd causes: no error")

res = systasks.build({"system": {"id64": 7, "name": "A"}, "jump": {"name": "B", "source": "target"},
                      "alerts": {"fuel": {"jumps_left": 2, "at": 1.0}, "hull": {"health": 0.4, "at": 2.0}},
                      "risk": {"unsold": 90_000_000}}, 3.0)
pc = systasks.page_causes(res, {"system": {"id64": 7}, "jump": {"name": "B", "source": "target"}}, 1234)
check({c["key"]: c["level"] for c in pc["nn"]} == {"hull": 3, "fuel": 2}, "nn: hull warning, fuel caution (%s)" % pc["nn"])
check(pc["fuel"] == [{"key": "fuel", "level": 2}], "the fuel cause also raises FUEL, under one key")
check({c["key"] for c in pc["tasks"]} == {"risk", "arrive:7"}, "TASKS: data at stake + the arrival")
check(pc["jump"] == [{"key": "target:B", "level": 1}] and pc["debrief"][0]["key"] == "session_end:1234",
      "JUMP: the target set; DEBRIEF: the session over")
check(systasks.page_level(pc["nn"]) == 3 and systasks.page_level([]) == 0, "a page's level: its strongest cause")
check(systasks.page_causes(None, None)["tasks"] == [], "no data: no causes")
check(systasks.page_causes({}, {}, fuel_low=True)["fuel"] == [{"key": "fuel", "level": 2}], "a low tank raises FUEL")
check(len(systasks.page_causes(res, {}, fuel_low=True)["fuel"]) == 1, "one fuel cause, however it is known")

# KOMFORT: a calm tank (a scoop star ahead) makes the "fuel for n jumps" check quiet - open, never amber
short = {"fuel": {"jumps_left": 4, "need": 5}}
c = systasks.pre_checks({"prejump": short})[0]
check(c["state"] == "open" and c["warn"] and systasks.render(c["text"]) == "Fuel for 4 of 5 jumps",
      "not calm: the short fuel check is amber as before")
c = systasks.pre_checks({"prejump": {"fuel": dict(short["fuel"], calm=True)}})[0]
check(c["state"] == "open" and not c["warn"]
      and systasks.render(c["text"]) == "Fuel for 4 of 5 jumps \u00b7 scoop star ahead", "calm: open, not amber (%s)" % c)
c = systasks.pre_checks({"prejump": {"fuel": {"jumps_left": 5, "need": 5, "calm": True}}})[0]
check(c["state"] == "done", "calm but enough fuel: ticked")
c = systasks.pre_checks({"prejump": {"fuel": {"jumps_left": 1, "need": 5, "calm": False}}})[0]
check(c["warn"], "critical is never calm (the caller says calm False): amber stays")
facts_calm = {"jump": {"name": "B", "source": "route"}, "prejump": {"fuel": dict(short["fuel"], calm=True)}}
res_c = systasks.build(dict(facts_calm, system={"id64": 7, "name": "A"}, sphere={"active": False}), 3.0)
check(systasks.page_causes(res_c, facts_calm)["fuel"] == [], "calm short fuel check: no fuel cause")
facts_amber = {"jump": {"name": "B", "source": "route"}, "prejump": short}
res_a = systasks.build(dict(facts_amber, system={"id64": 7, "name": "A"}, sphere={"active": False}), 3.0)
check(systasks.page_causes(res_a, facts_amber)["fuel"] == [{"key": "fuel", "level": 2}],
      "not calm: the short fuel check still raises FUEL")
# 5.4.0: LAMPS is a page of its own the commander switches to - nothing calls it up
check("lamps" in systasks.DISPLAY_PAGES and pc["lamps"] == [], "LAMPS: a page, never raised (%s)" % pc.get("lamps"))
fx = systasks.Displayer(["lamps"], role="fixed")
check(fx.ring == ["lamps"] and fx.tick(C(nn=[HULL]), 1)["page"] == "lamps", "a fixed LAMPS display stays")
check(systasks.Displayer(["lamps", "tasks"]).tick(C(nn=[HULL]), 1)["page"] == "nn",
      "a main display on LAMPS still calls EMERGENCY up on a warning")
# 5.4.0: TARGET the same way
check("target" in systasks.DISPLAY_PAGES and pc["target"] == [], "TARGET: a page, never raised (%s)" % pc.get("target"))
check(systasks.Displayer(["target"], role="fixed").tick(C(nn=[HULL]), 1)["page"] == "target", "a fixed TARGET stays")
# PLANET CLOSE the same way
check("surface" in systasks.DISPLAY_PAGES and pc["surface"] == [], "PLANET CLOSE: a page, never raised (%s)" % pc.get("surface"))
check(systasks.Displayer(["surface"], role="fixed").tick(C(nn=[HULL]), 1)["page"] == "surface", "a fixed PLANET CLOSE stays")
# LANDING PAD (5.4) the same way: no cause raises it, the situation layer shows it while a pad is granted
check("pad" in systasks.DISPLAY_PAGES and pc["pad"] == [], "LANDING PAD: a page, never raised (%s)" % pc.get("pad"))
check(systasks.Displayer(["pad"], role="fixed").tick(C(nn=[HULL]), 1)["page"] == "pad", "a fixed LANDING PAD stays")
lay = systasks.SituationLayer(systasks.DISPLAY_PAGES)
check([lay.step({"pad": p, "lamps_level": 3}, t, "system", False, -1000) for p, t in ((False, 0), (True, 1))]
      == [None, "pad"], "docking granted: the pad over the lamps")
# APPROACH (18.12.2026) the same way: the situation layer shows it while an approach is active
check("approach" in systasks.DISPLAY_PAGES and pc["approach"] == [], "APPROACH: a page, never raised (%s)"
      % pc.get("approach"))
check([lay.step({"approach": a, "surface": True}, t, "system", False, -1000) for a, t in ((False, 10), (True, 11))]
      == ["surface", "approach"], "an approach: APPROACH over PLANET CLOSE")
check(lay.step({"approach": True, "pad": True}, 12, "approach", False, -1000) == "pad", "a granted pad over APPROACH")
three = systasks.Displayer(["target", "lamps", "surface"], role="fixed")
three.go("surface", 0)
check(three.tick(C(debrief=[("session_end:9", 1)], nn=[HULL]), 1)["page"] == "surface",
      "the set of the three is switched by hand: DEBRIEF and EMERGENCY do not take it over")

print("odd facts never raise")
rnd = random.Random(53)
junk = [None, 0, -1, "x", [], {}, [None], {"a": 1}, 1e9, float("nan")]
bad = 0
for i in range(600):
    f = {}
    for k in ("system", "sphere", "fss", "dss", "panel", "bodies", "jump", "mining", "session", "profile",
              "docked", "mining_recent", "alerts", "prejump", "risk"):
        if rnd.random() < 0.6:
            f[k] = rnd.choice(junk)
    if rnd.random() < 0.5:
        f["dss"] = {"planets": [rnd.choice(junk), {"ls": rnd.choice(junk), "bio": rnd.choice(junk),
                                                   "scan_cr": rnd.choice(junk), "map_cr": rnd.choice(junk),
                                                   "valuable": True}]}
    if rnd.random() < 0.3:
        f["risk"] = {"unsold": rnd.choice(junk), "carrier_ly": rnd.choice(junk), "threshold": rnd.choice(junk)}
    if rnd.random() < 0.3:
        f["sphere"] = {"active": rnd.choice(junk + [True]), "done": rnd.choice(junk), "total": rnd.choice(junk),
                       "minutes": rnd.choice(junk + [[1, 2, "x", None, float("nan"), -3, 4, 5]])}
    if rnd.random() < 0.4:
        f["jump"] = {"name": "J", "ly": rnd.choice(junk)}
        f["prejump"] = {k: rnd.choice(junk + [{"jumps_left": rnd.choice(junk), "need": rnd.choice(junk),
                                               "after_ly": rnd.choice(junk), "reach_ly": rnd.choice(junk),
                                               "full": rnd.choice(junk), "n": rnd.choice(junk),
                                               "short": rnd.choice(junk), "have": rnd.choice(junk)}])
                        for k in ("fuel", "scoop", "carrier", "tritium") if rnd.random() < 0.6}
    if rnd.random() < 0.4:
        f["alerts"] = {k: rnd.choice(junk + [{"at": rnd.choice(junk), "health": rnd.choice(junk),
                                              "jumps_left": rnd.choice(junk), "scoop": rnd.choice(junk),
                                              "unsold": rnd.choice(junk), "jumped": rnd.choice(junk)}])
                       for k in systasks.NN_KEYS if rnd.random() < 0.5}
    if rnd.random() < 0.5:
        f["fss"] = {"honk": rnd.choice(junk), "body_count": rnd.choice(junk), "scanned": rnd.choice(junk)}
    try:
        r = systasks.build(f)
        systasks.overlay_lines(r)
        systasks.strip_text(r)
    except Exception as e:  # noqa: BLE001
        bad += 1
        if bad == 1:
            print("    first failure:", repr(f), repr(e))
check(bad == 0, "600 random fact sets: no exception (%d failed)" % bad)
check(systasks.build(None)["mode"] == "free", "no facts at all: free, no error")

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
