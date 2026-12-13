# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 (threat warning): the pure signs of threatwarn.py - the message
symbols, who sends, the system security, the ship size and the danger
estimate. Invented names only.

    python tests/threat_warn.py      (from the plugin folder)
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import threatwarn as tw  # noqa: E402

sys.stdout.reconfigure(errors="replace")

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def rt(msg, channel="npc", frm="$npc_name_decorate:#name=Test Pilot;"):
    return {"event": "ReceiveText", "Channel": channel, "Message": msg, "From": frm}


def check_symbol():
    print("symbol")
    check(tw.symbol("$Pirate_HunterHostileSC_Relevant04;") == "$Pirate_HunterHostileSC_Relevant", "number and ; cut")
    check(tw.symbol("$Pirate_OnStartScanCargo07;") == "$Pirate_OnStartScanCargo", "plain symbol")
    check(tw.symbol("$Pirate_ThreatenValue01:#value=;") == "$Pirate_ThreatenValue", "argument part cut")
    check(tw.symbol(None) == "" and tw.symbol(5) == "", "non-string gives empty")


def check_sign():
    print("sign_of")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;")) == ("pre", "pre_scan"), "scan = pre_scan")
    check(tw.sign_of(rt("$Pirate_HunterHostileSC_Relevant04;")) == ("pre", "pre_hunt"), "hunter = pre_hunt")
    check(tw.sign_of(rt("$Pirate_StartInterdiction07;")) == ("pre", "pre_interdict"), "interdiction")
    check(tw.sign_of(rt("$Pirate_UnprovokedAttack02;")) == ("pre", "pre_declare"), "unprovoked")
    check(tw.sign_of(rt("$Pirate_ThreatenTimer01:#seconds=;")) == ("pre", "pre_demand"), "demand")
    check(tw.sign_of(rt("$Pirate_Reminder_Units01:#x=;")) == ("pre", "pre_demand"), "reminder")
    check(tw.sign_of(rt("$Pirate_OnNoCargoFound09;")) == ("down", ""), "no cargo = stands down")
    check(tw.sign_of(rt("$Pirate_LargeCargoIgnoreThreat01;")) == ("down", ""), "large cargo = stands down")
    check(tw.sign_of(rt("$Pirate_OnSatisfactoryCargoDropped;")) == ("down", ""), "cargo dropped = stands down")
    check(tw.sign_of(rt("$Police_ArriveInvestigate02;", frm="$ShipName_Police_Federation;")) == ("police", ""),
          "police arrives")
    check(tw.sign_of(rt("$Police_StartPatrol01;", frm="$ShipName_Police_Empire;")) == ("police", ""), "patrol")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;", channel="wing")) is None, "wing channel is no sign")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;", channel="starsystem")) is None, "starsystem is no sign")
    check(tw.sign_of(rt("$Pirate_OnEnemyShipDetection03;")) is None, "enemy detection is no threat")
    check(tw.sign_of(rt("$Pirate_OnAuthorityDetection01;")) is None, "authority detection is no threat")
    check(tw.sign_of(rt("$BountyHunter_ThankYouPassedStopAndSearch01;")) is None, "thank you is no sign")
    check(tw.sign_of(rt("$BountyHunter_HostileAttack01;")) == ("pre", "pre_bounty"), "hostile bounty hunter")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;", frm="$ShipName_Police_Federation;")) is None,
          "authority sender is never a pirate")
    check(tw.sign_of(rt("$Military_Passthrough;", frm="$ShipName_Military_Empire;")) is None, "military pass")
    check(tw.sign_of({"event": "FSDJump"}) is None and tw.sign_of({}) is None, "other events: None")
    check(tw.sign_of({"event": "ReceiveText", "Channel": "npc"}) is None, "no message: None")


def check_security():
    print("security_of")
    for raw, want in (("$SYSTEM_SECURITY_high;", "high"), ("$SYSTEM_SECURITY_medium;", "medium"),
                      ("$SYSTEM_SECURITY_low;", "low"), ("$GAlAXY_MAP_INFO_state_anarchy;", "alone"),
                      ("$GALAXY_MAP_SECURITY_low_criminal;", "alone"), ("$SYSTEM_SECURITY_HIGH;", "high"),
                      (None, "unknown"), ("", "unknown"), ("odd", "unknown"), (5, "unknown")):
        check(tw.security_of(raw) == want, "%r -> %s" % (raw, want))


def check_kind_size_rank():
    print("kind, size, rank")
    check(tw.kind_of("$cmdr_decorate:#name=X;") == "player", "cmdr key is a player")
    check(tw.kind_of("$npc_name_decorate:#name=X;", False) == "npc", "npc key")
    check(tw.kind_of(None, True) == "player", "IsPlayer true")
    check(tw.kind_of("$cmdr_decorate:#name=X;", False) == "npc", "a bool wins over the key")
    check(tw.kind_of(None, None) is None and tw.kind_of("odd") is None, "unknown kind is None")
    check(tw.size_of("vulture") == "S", "vulture S")
    check(tw.size_of("Federation_Corvette") == "L", "corvette L, case-insensitive")
    check(tw.size_of("new_ship_x") is None and tw.size_of(None) is None, "unknown ship is None, never L")
    check(tw.rank_index("Mostly Harmless") == 1, "Mostly Harmless is 1")
    check(tw.rank_index(6) == 6 and tw.rank_index("Elite") == 8, "int and word")
    check(tw.rank_index("odd") is None and tw.rank_index(9) is None and tw.rank_index(True) is None, "odd rank")


def check_danger():
    print("danger")
    d = tw.danger([{"kind": "npc", "rank": "Competent", "ship": "vulture"}], True, 1.0)
    check(d["level"] == "low" and d["score"] == 1, "NPC Competent vulture: low, 1")
    d = tw.danger([{"kind": "player"}], True, 1.0)
    check(d["level"] == "medium" and d["score"] == 2, "player alone: medium")
    check({"why_player", "why_rank_unknown", "why_ship_unknown"} <= set(d["why"]), "player reasons: %s" % d["why"])
    d = tw.danger([{"kind": "npc", "rank": "Elite", "ship": "anaconda"}], False, 0.25)
    check(d["level"] == "high" and d["score"] == 8, "Elite anaconda, shields down, hull 25: high, 8")
    check(d["why"] and len(d["args"]) == len(d["why"]), "one argument dict per reason")
    ar = dict(zip(d["why"], d["args"]))
    check(ar.get("why_hull") == {"hullpct": 25} and ar.get("why_rank") == {"rank": "Elite"}, "args: %s" % ar)
    d = tw.danger([{"kind": "npc", "rank": "Novice", "ship": "sidewinder"}] * 2, True, 1.0)
    ar = dict(zip(d["why"], d["args"]))
    check(d["level"] == "low" and ar.get("why_many") == {"n": 2}, "two novices: low, why_many n=2")
    d = tw.danger([], None, None)
    ks = d["why"]
    check(d["level"] == "low" and "why_rank_unknown" in ks and "why_ship_unknown" in ks, "no attackers: low")
    d = tw.danger([{"kind": "player", "rank": 6}], True, 1.0)
    ar = dict(zip(d["why"], d["args"]))
    check(ar.get("why_rank") == {"rank": "Dangerous"}, "CombatRank 6 reads Dangerous")
    d = tw.danger([{"kind": "npc", "rank": "Expert", "ship": "python"}], True, 0.5)
    check(d["score"] == 1 + 1 + 1 and "why_size_m" in d["why"], "medium ship, hull 50")
    check(tw.danger(None, None, None)["level"] == "low", "None attackers never raise")


def check_texts_and_consts():
    print("constants")
    check(tw.SHOW is False, "SHOW is off")
    check(tw.QUIET_S == 60.0 and tw.KEEP_CLOSED == 20 and tw.LINE_MAX == 44, "numbers")
    check(len(tw.RANKS) == 9 and tw.RANKS[6] == "Dangerous", "nine ranks")


def check_no_imports():
    print("imports")
    tree = ast.parse(open(os.path.join(ROOT, "threatwarn.py"), encoding="utf-8").read())
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            mods.add(("." * n.level) + (n.module or ""))
    check(mods <= {"typing", "__future__", ".refuel", "refuel"}, "only typing, __future__, refuel: %s" % sorted(mods))


for fn in (check_symbol, check_sign, check_security, check_kind_size_rank, check_danger,
           check_texts_and_consts, check_no_imports):
    fn()

print("\nfails = %d" % fails)
sys.exit(1 if fails else 0)
