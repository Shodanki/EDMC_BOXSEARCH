# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Self test of miningstat.py (moved from the module in 4.12, N7 - verbatim).

    python tests/miningstat_selftest.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH.miningstat import (PRIOR_T, BALANCE_ROCKS, MiningTracker, RockYield, _ts, rock_verdict, until)  # noqa: E402


def _prospected_ahead() -> tuple:
    """22.12.2026: rocks are prospected ahead while the one before still gives -
    a tonne counts for the rock the collectors went to, not the last one seen."""
    late = RockYield()

    def rock(share):
        return {"event": "ProspectedAsteroid", "Materials": [{"Name": "Tritium", "Proportion": share}]}
    ore = {"event": "MiningRefined", "Type": "$tritium_name;"}
    for _ in range(5):
        for e in [rock(22.0), {"event": "LaunchDrone", "Type": "Collection"}] + [ore] * 9 + [rock(3.0)] + [ore] * 9:
            late.feed(e)
    late.feed({"event": "Docked"})
    return late.expect(22.0), late.expect(3.0)


def _selftest() -> int:
    """python miningstat.py - checks the lines with a short session."""
    m = MiningTracker()
    m.feed({"event": "Loadout", "CargoCapacity": 322})
    t0 = "2026-11-06T10:00:%02dZ"
    m.feed({"timestamp": t0 % 0, "event": "LaunchDrone", "Type": "Prospector"})
    m.feed({"timestamp": t0 % 5, "event": "ProspectedAsteroid", "Content": "$AsteroidMaterialContent_High;",
            "Materials": [{"Name": "Tritium", "Proportion": 31.5}, {"Name": "Water", "Proportion": 8}],
            "Remaining": 100})
    for i in range(10, 40, 3):
        m.feed({"timestamp": t0 % i, "event": "MiningRefined", "Type": "$tritium_name;", "Type_Localised": "Tritium"},
               cargo={"tritium": (i - 10) // 3 + 1, "drones": 120})
    m.status({"Flags": 1, "Destination": {"Name": "$SAA_RingHotspot:#type=$Tritium_name;;",
                                          "Name_Localised": "Tritium Hotspot"}})
    now = _ts({"timestamp": t0 % 59})
    lines = m.lines(now)
    # in the ring: the session line becomes the hotspot line
    m.feed({"timestamp": t0 % 50, "event": "SupercruiseExit", "Body": "X 4 B Ring", "BodyType": "PlanetaryRing"})
    ring_lines = m.lines(now)
    targeted = m.target
    m.status({"Flags": 1})                    # target dropped
    lost = m.lines(now)
    was_active = m.active(now)
    m.feed({"timestamp": t0 % 58, "event": "Docked", "StationType": "FleetCarrier"})
    docked_active = m.active(now)
    # refining without a limpet (Rhino SRV, the refinery's last tonnes) starts nothing
    rhino = MiningTracker()
    rhino.feed({"timestamp": t0 % 1, "event": "MiningRefined", "Type": "$tantalum_name;"})
    rhino_idle = not rhino.active(now) and not rhino.refined
    # a collector limpet from a ship without mining tools (an explorer) starts nothing
    explorer = MiningTracker()
    explorer.feed({"event": "Loadout", "CargoCapacity": 128,
                   "Modules": [{"Item": "int_dronecontrol_collection_size1_class5"}]})
    explorer.feed({"timestamp": t0 % 1, "event": "LaunchDrone", "Type": "Collection"})
    explorer_idle = not explorer.active(now)
    # 12.12.2026: an explorer with a Pulse Wave Analyser and a cargo rack is no mining ship -
    # no HOLD line in flight; a Pulse Wave Analyser next to a mining laser still is one
    pwa = MiningTracker()
    pwa.feed({"event": "Loadout", "CargoCapacity": 128,
              "Modules": [{"Item": "hpt_mrascanner_size0_class5"}, {"Item": "int_cargorack_size7_class1"}]})
    pwa.flying = True
    pwa_no_miner = pwa.miner is False and pwa.flight_lines() == []
    pwa.feed({"event": "Loadout", "CargoCapacity": 128,
              "Modules": [{"Item": "hpt_mrascanner_size0_class5"}, {"Item": "hpt_mininglaser_fixed_small"}]})
    pwa_miner = pwa.miner is True and len(pwa.flight_lines()) == 1
    # a collector limpet even from a mining ship starts nothing - only a prospector does
    collector = MiningTracker()
    collector.feed({"event": "Loadout", "CargoCapacity": 322, "Modules": [{"Item": "hpt_mininglaser_fixed_small"}]})
    collector.feed({"timestamp": t0 % 1, "event": "LaunchDrone", "Type": "Collection"})
    collector_idle = not collector.active(now)
    # a jump ends the session like docking
    jumper = MiningTracker()
    jumper.feed({"timestamp": t0 % 1, "event": "LaunchDrone", "Type": "Prospector"})
    jumper.feed({"timestamp": t0 % 2, "event": "FSDJump", "StarSystem": "X"})
    jump_ends = not jumper.active(now)
    # undocked again: the next limpet starts a new session from zero
    m.feed({"timestamp": "2026-11-06T10:05:00Z", "event": "LaunchDrone", "Type": "Prospector"})
    fresh = sum(m.refined.values()) == 0 and m.limpets_used == 1
    # 21.12.2026 (user: a full hold, no limpet left, nothing thrown out): the LIMPETS line
    # steers - limpets over or short of that end (15.11.2026: the hold full with 43 aboard)
    full = MiningTracker()
    full.feed({"event": "Loadout", "CargoCapacity": 322, "Modules": [{"Item": "hpt_mininglaser_fixed_small"}]})
    full.feed({"timestamp": t0 % 1, "event": "LaunchDrone", "Type": "Prospector"})
    for i in range(11):                       # 12 limpets for 30 t: 0.40 per tonne, as on 15.11.
        full.feed({"timestamp": t0 % 2, "event": "LaunchDrone", "Type": "Collection"})
    for i in range(30):
        full.feed({"timestamp": "2026-11-06T09:%02d:%02dZ" % (1 + i // 30, 10 + i), "event": "MiningRefined",
                   "Type": "$tritium_name;", "Type_Localised": "Tritium"})
    later = now + 300                         # the collectors' working time is over
    full.feed({"timestamp": t0 % 3, "event": "Cargo"}, cargo={"drones": 60, "tritium": 240})
    gate_line = full.lines(later)[-1][0]      # one rock alone tells too little (21.12.2026 evening)
    full.prospectors += BALANCE_ROCKS         # as if three rocks had been finished at the same rate
    over_line = full.lines(later)[-1][0]      # 22 t free at 0.4: 15 needed, 45 over
    pending_line = full.lines(now)[-1][0]     # 11 collectors 57 s out still bring ~16 t
    full.feed({"timestamp": t0 % 3, "event": "Cargo"}, cargo={"drones": 25, "tritium": 120})
    short_line = full.lines(later)[-1][0]     # 177 t free: 118 needed, 93 short
    full.feed({"timestamp": t0 % 3, "event": "Cargo"}, cargo={"drones": 40, "tritium": 222})
    target_line = full.lines(later)[-1][0]    # 60 t free: 40 needed
    full.feed({"timestamp": t0 % 3, "event": "Cargo"}, cargo={"drones": 10, "tritium": 312})
    full_line = full.lines(later)[-1][0]
    full.feed({"timestamp": "2026-11-06T09:02:00Z", "event": "EjectCargo", "Type": "bromellite", "Count": 5})
    full.feed({"timestamp": "2026-11-06T09:02:01Z", "event": "EjectCargo", "Type": "drones", "Count": 3})
    kept = full.kept()                        # 30 refined, 5 t thrown out; limpets are no ore
    # 21.12.2026 evening (user: you fly on until the hold is full, not back to the carrier): with a
    # finished rock you mined, the line names the collectors per rock that use the limpets up
    full.feed({"timestamp": "2026-11-06T09:02:02Z", "event": "LaunchDrone", "Type": "Prospector"})
    full.feed({"timestamp": t0 % 3, "event": "Cargo"}, cargo={"drones": 60, "tritium": 240})
    aim_line = full.lines(later)[-1][0]       # r* 60/82, p 4/25 (the three rocks above), r 28/65, c 11
    # MP1: tonnes per rock, by the main material's share; the ROCK line says what to expect
    y = RockYield()

    def rock(share):
        return {"event": "ProspectedAsteroid", "Materials": [{"Name": "Tritium", "Proportion": share}]}
    for tonnes in (8, 10, 11, 12, 15):
        y.feed(rock(20.0))
        for _ in range(tonnes):
            y.feed({"event": "MiningRefined", "Type": "$tritium_name;"})
    y.feed(rock(40.0))                                   # prospected, never mined: no count
    y.feed({"event": "LaunchSRV"})
    y.feed(rock(30.0))
    y.feed({"event": "MiningRefined", "Type": "$tritium_name;"})     # in the Rhino: not the ship's rock
    y.feed({"event": "DockSRV"})
    y.feed({"event": "Docked"})
    exp20, exp30 = y.expect(22.0), y.expect(30.0)
    exp_late, exp_left = _prospected_ahead()
    yt = MiningTracker()
    yt.yields = y
    yt.feed({"timestamp": t0 % 0, "event": "Loadout", "CargoCapacity": 320,
             "Modules": [{"Item": "hpt_mining_abrblstr_fixed_small"}]})
    yt.feed({"timestamp": t0 % 1, "event": "ProspectedAsteroid", "Materials": [{"Name": "Tritium", "Proportion": 22.0}],
             "Content": "$AsteroidMaterialContent_Medium;", "Remaining": 100.0})
    y_line = yt.lines(now)[0][0]
    # MO1 (5.1.0): no session, a mining ship in flight - the hold line alone
    fl = MiningTracker()
    fl.feed({"timestamp": t0 % 0, "event": "Loadout", "CargoCapacity": 320,
             "Modules": [{"Item": "hpt_mining_abrblstr_fixed_small"}]}, cargo={"Drones": 40, "Platinum": 100})
    fl.status({"Flags": 1 << 24 | 1})               # docked
    fl_docked = fl.flight_lines()
    fl.status({"Flags": 1 << 24 | 1 << 4})          # in supercruise
    fl_flying = fl.flight_lines()
    ex = MiningTracker()
    ex.feed({"timestamp": t0 % 0, "event": "Loadout", "CargoCapacity": 16,
             "Modules": [{"Item": "int_fuelscoop_size5_class5"}]})
    ex.status({"Flags": 1 << 24})
    # 21.12.2026: a rock's limpets go out before its tonnes come in - the ratio counts finished rocks only,
    # drawn to the default, and "room" never exceeds free + limpets (it read "room for 6600 t")
    sw = MiningTracker()
    sw.feed({"event": "Loadout", "CargoCapacity": 322, "Modules": [{"Item": "hpt_mininglaser_fixed_small"}]})
    sw.feed({"timestamp": t0 % 1, "event": "LaunchDrone", "Type": "Prospector"})
    for i in range(20):
        sw.feed({"timestamp": t0 % 2, "event": "LaunchDrone", "Type": "Collection"})
        sw.feed({"timestamp": t0 % 3, "event": "MiningRefined", "Type": "$tritium_name;"})
    sw_open = sw.ratio()                       # 21 limpets for 20 t of a rock still being mined
    sw.feed({"timestamp": t0 % 4, "event": "LaunchDrone", "Type": "Prospector"})
    sw_done = sw.ratio()                       # (21 + 0.4 * PRIOR_T) / (20 + PRIOR_T)
    sw.done = (57, 60, 0, 0, 0)                    # a ratio near 1: free / (1 - r) would be 950 t
    sw.feed({"timestamp": t0 % 5, "event": "Cargo"}, cargo={"drones": 20, "tritium": 252})
    sw_hold = sw.hold()
    fails = 0
    checks = [
        (sw_open == 0.4, "the open rock does not count: %r" % sw_open),
        (round(sw_done, 3) == round((21 + 0.4 * PRIOR_T) / (20 + PRIOR_T), 3), "the finished rock counts, with the prior: %r" % sw_done),
        (sw_hold["room"] == 70, "room at most free + limpets (50 + 20): %r" % sw_hold),
        (fl_docked == [], "MO1: docked - no hold line"),
        (fl_flying and fl_flying[0][0] == "HOLD  40 limpets | 100 t ore | 180 t free",
         "MO1: flying a mining ship - the free room: %r" % (fl_flying,)),
        (ex.flight_lines() == [], "MO1: not in a mining ship - nothing"),
        (exp20 == {"t": 11, "lo": 10, "hi": 12, "n": 5}, "rocks of 20-25 %%: median 11 t (10-12), n 5: %r" % (exp20,)),
        (exp_late == {"t": 18, "lo": 18, "hi": 18, "n": 5} and exp_left is None,
         "the tonnes go to the rock the collectors went to: %r / %r" % (exp_late, exp_left)),
        (rock_verdict(10.6, 10.6, 0) is None, "the first rock is not its own measure"),
        (rock_verdict(10.6, 10.6, 0, 26.0) == "fair" and rock_verdict(8.0, 8.0, 0, 26.0) == "poor",
         "the first rock against what you usually get"),
        (rock_verdict(24.0, 24.0, 1, 26.0) == "good", "near your usual: good"),
        (rock_verdict(12.0, 14.0, 5, 26.0) == "good", "after three rocks the session's best"),
        (until(100.0, 29.0, 240) == ("limpets", 7), "limpets for 29 of 100 t: they run out first"),
        (until(100.0, 99.0, 240) == ("full", 25), "enough limpets: full"),
        (until(None, 5.0, 240) == (None, None) and until(9.0, 9.0, 0) == (None, None), "nothing to say"),
        (exp30 is None, "no rock of 25 % and more mined in the ship: no expectation"),
        ("| ~11 t (10-12)" in y_line, "ROCK line with the expectation: " + y_line),
        (len(lines) == 5, "five lines"),
        (lines[0][0].startswith("ROCK  Tritium 31.5 %") and "GOOD" not in lines[0][0], "rock line, nothing to compare with"),
        ("HOLD  120 limpets | 10 t ore | 192 t free" == lines[1][0], "hold line: " + lines[1][0]),
        (lines[2][0] == "RATE  300 t/h | 0.40 limpets/t", "rate line: " + lines[2][0]),
        (lines[3][0].startswith("SESSION  10 t Tritium") and "| full ~" in lines[3][0], "session line: " + lines[3][0]),
        (gate_line == "LIMPETS  balance from 3 rocks (0 done) | last ~150 t", "balance gate: " + gate_line),
        (over_line == "LIMPETS  +45 spare at full - more collectors per rock", "limpets over: " + over_line),
        (pending_line == "LIMPETS  +56 spare at full - more collectors per rock",
         "collectors out count in: " + pending_line),
        (short_line == "LIMPETS  93 short - good rocks only, fewer collectors", "short: " + short_line),
        (aim_line.startswith("LIMPETS  +") and aim_line.endswith(" - ~25.1 collectors/rock (now 11.0)"),
         "collectors per rock to use them up: " + aim_line),
        (target_line == "LIMPETS  on target - full with none left", "on target: " + target_line),
        (full_line == "LIMPETS  hold full, 10 aboard - launch as collectors, refinery fills", "full: " + full_line),
        (kept == 25, "ore thrown out is not kept: %r" % kept),
        (targeted == "tritium", "target from hotspot"),
        (was_active, "active"),
        (not docked_active, "docking ends the session"),
        (fresh, "a new session after docking"),
        (rhino_idle, "refining without a limpet starts nothing"),
        (jump_ends, "a jump ends the session"),
        (explorer_idle, "no session out of a ship without mining tools"),
        (collector_idle, "a collector limpet alone starts no session"),
        (pwa_no_miner, "a Pulse Wave Analyser alone makes no mining ship (no HOLD line)"),
        (pwa_miner, "with a mining laser it is one"),
        (ring_lines[3][0].startswith("HOTSPOT  Tritium Hotspot targeted"), "hotspot line: " + ring_lines[3][0]),
        (lost[3][0].startswith("HOTSPOT  not targeted"), "hotspot lost: " + lost[3][0]),
        (len(lost) == 5, "still five lines"),
    ]
    for ok, what in checks:
        if not ok:
            fails += 1
            print("FAIL", what)
    print("miningstat selftest: %d failures" % fails)
    for ln in lines:
        print("  ", ln[0])
    return fails


if __name__ == "__main__":
    raise SystemExit(1 if _selftest() else 0)
