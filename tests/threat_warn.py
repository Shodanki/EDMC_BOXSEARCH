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
import json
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


def check_case_insensitive():
    print("case-insensitive")
    check(tw.sign_of(rt("$PIRATE_onstartscancargo08;")) == ("pre", "pre_scan"), "upper/lower symbol")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;", channel="NPC")) == ("pre", "pre_scan"), "NPC channel")
    check(tw.sign_of(rt("$Pirate_OnStartScanCargo08;", frm="$SHIPNAME_POLICE_FEDERATION;")) is None,
          "upper-case authority sender is no pirate")
    check(tw.sign_of(rt("$POLICE_arriveinvestigate02;", frm="$ShipName_Police_Federation;")) == ("police", ""),
          "police symbol, any case")
    check(tw.sign_of(rt("$pirate_onnocargofound09;")) == ("down", ""), "stand-down, any case")
    check(tw.rank_index("mostly harmless") == 1 and tw.rank_index("ELITE") == 8, "rank words, any case")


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
    d = tw.danger([{"kind": "player", "rank": 6}], None, None)
    check(d["level"] == "high" and d["score"] == 4, "player, CombatRank 6, no ship: high (BW3)")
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
    check(tw.QUIET_S == 60.0 and tw.FIGHT_QUIET_S == 300.0 and tw.KEEP_CLOSED == 20 and tw.LINE_MAX == 44, "numbers")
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


# ---------------------------------------------------------------- Watch

T0 = 100000.0


def pirate(w, msg, name, t, channel="npc"):
    frm = "$npc_name_decorate:#name=%s;" % name
    e = {"event": "ReceiveText", "Channel": channel, "Message": msg, "From": frm, "From_Localised": name}
    return w.feed("ReceiveText", e, t)


def jump(w, sec, t, system="Test System"):
    e = {"event": "FSDJump", "StarSystem": system, "SystemSecurity": sec}
    return w.feed("FSDJump", e, t)


def under_attack(w, t):
    return w.feed("UnderAttack", {"event": "UnderAttack", "Target": "You"}, t)


def interdicted(w, name, t, player=False, **kw):
    e = {"event": "Interdicted", "Submitted": False, "Interdictor": name, "IsPlayer": player}
    e.update(kw)
    return w.feed("Interdicted", e, t)


def new_watch(sec="$SYSTEM_SECURITY_low;"):
    w = tw.Watch()
    jump(w, sec, T0 - 500)
    return w


def check_pre_warning():
    print("Watch: pre-warning")
    w = new_watch()
    check(pirate(w, "$Pirate_HunterHostileSC_Relevant01;", "Lise Yates", T0) is True, "feed reports the change")
    o = w.snapshot()["open"]
    att = (o or {}).get("attackers", {}).get("lise yates", {})
    check(o is not None and o["level"] == 2 and o["pre"] == "pre_hunt" and o["security"] == "low",
          "open level 2, pre_hunt, security low")
    check(att.get("kind") == "npc" and att.get("name") == "Lise Yates", "attacker is an npc: %s" % att)
    check(w.tick(T0 + 59) is False and w.snapshot()["open"] is not None, "still open after 59 s")
    check(w.tick(T0 + 60) is True and w.snapshot()["open"] is None, "closed after 60 s")
    check(tw.history(w.snapshot(), T0 + 60) == [], "level 2 leaves no history")


def check_attack_and_escape():
    print("Watch: attack, escape, repair")
    w = new_watch()
    for dt in (0, 0, 0, 0, 12, 12, 12, 12):
        under_attack(w, T0 + dt)
    o = w.snapshot()["open"]
    check(o["level"] == 3 and o["anon"] is True and o["attackers"] == {}, "level 3, anonymous, no attacker")
    w.feed("EscapeInterdiction", {"event": "EscapeInterdiction", "Interdictor": "Pinky Nicholson",
                                  "IsPlayer": False}, T0 + 78)
    o = w.snapshot()["open"]
    check(o["escaped"] is True and "pinky nicholson" in o["attackers"], "escape adds the attacker")
    check(w.tick(T0 + 78 + 60) is True and w.snapshot()["open"] is None, "closed 60 s after the last hit")
    c = w.snapshot()["closed"][-1]
    check(c["outcome"] == "escaped" and c["cost"] is None, "outcome escaped")
    check(w.feed("RepairAll", {"event": "RepairAll", "Cost": 46350}, T0 + 298) is True, "repair changes history")
    h = tw.history(w.snapshot(), T0 + 300)[0]
    check(h["who"] == "Pinky Nicholson" and h["kind"] == "npc" and h["outcome"] == "damaged"
          and h["cost"] == 46350, "history line: %s" % {k: h.get(k) for k in ("who", "kind", "outcome", "cost")})
    w.feed("RepairAll", {"event": "RepairAll", "Cost": 5}, T0 + 400)
    check(w.snapshot()["closed"][-1]["cost"] == 46350, "only the first repair is attached")


def check_died_is_destroyed():
    print("Watch: died")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.feed("Died", {"event": "Died"}, T0 + 5)
    s = w.snapshot()
    check(s["open"] is None and s["closed"][-1]["outcome"] == "destroyed", "closed at once, destroyed")
    w.feed("RepairAll", {"event": "RepairAll", "Cost": 1000}, T0 + 90)
    c = w.snapshot()["closed"][-1]
    check(c["cost"] is None and c["outcome"] == "destroyed", "a later repair is not attached")


def check_jump_ends_it():
    print("Watch: jump")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    check(jump(w, "$SYSTEM_SECURITY_high;", T0 + 10, system="Other System") is True, "jump changes the state")
    s = w.snapshot()
    check(s["open"] is None and s["closed"][-1]["outcome"] == "escaped", "closed at the jump")
    check(s["security"] == "high" and s["system"] == "Other System", "new system and its security")


def check_police_coming():
    print("Watch: police")
    pol = {"event": "ReceiveText", "Channel": "npc", "Message": "$Police_ArriveInvestigate02;",
           "From": "$ShipName_Police_Federation;"}
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Lise Yates", T0)
    w.feed("ReceiveText", pol, T0 + 5)
    check(w.snapshot()["open"]["police"] is True, "police after the open counts")
    w = new_watch()
    check(w.feed("ReceiveText", pol, T0 - 5) is False, "police before the open changes nothing")
    pirate(w, "$Pirate_OnStartScanCargo08;", "Lise Yates", T0)
    check(w.snapshot()["open"]["police"] is False, "and does not count later")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Lise Yates", T0)
    w.feed("Location", {"event": "Location", "StarSystem": "Elsewhere", "SystemSecurity": "$SYSTEM_SECURITY_high;"},
           T0 + 2)
    w.feed("ReceiveText", pol, T0 + 5)
    check(w.snapshot()["open"]["police"] is False, "police in another system does not count")


def check_not_a_pirate():
    print("Watch: not a pirate (Review 1)")
    cases = (
        ("ReceiveText", {"event": "ReceiveText", "Channel": "wing", "Message": "$Pirate_OnStartScanCargo08;",
                         "From": "$cmdr_decorate:#name=Wing Mate;"}),
        ("ReceiveText", {"event": "ReceiveText", "Channel": "player", "Message": "pirate incoming",
                         "From": "Wing Mate"}),
        ("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "Message": "$Police_StartPatrol03;",
                         "From": "$ShipName_Police_Empire;"}),
        ("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "Message": "$Military_Passthrough;",
                         "From": "$ShipName_Military_Empire;"}),
        ("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "Message": "$Pirate_OnEnemyShipDetection03;",
                         "From": "$npc_name_decorate:#name=Lise Yates;"}),
        ("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "Message": "$Pirate_OnStartScanCargo08;",
                         "From": "$ShipName_Police_Federation;"}),
        ("ShipTargeted", {"event": "ShipTargeted", "TargetLocked": True, "ScanStage": 3, "Ship": "viper",
                          "PilotName": "$npc_name_decorate:#name=Tomaas Behr;", "PilotName_Localised": "Tomaas Behr",
                          "PilotRank": "Deadly", "LegalStatus": "Hunter"}),
    )
    w = new_watch()
    for ev, e in cases:
        r = w.feed(ev, e, T0)
        s = w.snapshot()
        check(r is False and s["open"] is None and s["closed"] == [], "%s %s: nothing" % (ev, e.get("Message", "")))


def check_player_interdiction_without_lock():
    print("Watch: player interdiction without a lock (Review 2, ruling BW3)")
    w = new_watch()
    interdicted(w, "Cmdr Foo", T0, player=True, CombatRank=6)
    o = w.snapshot()["open"]
    a = o["attackers"]["cmdr foo"]
    check(o["level"] == 3 and a["kind"] == "player" and a["rank"] == 6 and a["ship"] is None, "player, rank 6: %s" % a)
    d = tw.danger(list(o["attackers"].values()), None, None)
    check(d["level"] == "high" and d["score"] == 4, "danger high, 4 points: %s" % d)
    check({"why_player", "why_rank", "why_ship_unknown"} <= set(d["why"]), "reasons: %s" % d["why"])
    w = new_watch()
    interdicted(w, "Cmdr Foo", T0, player=True)
    a = w.snapshot()["open"]["attackers"]["cmdr foo"]
    check(a["rank"] is None, "no CombatRank: rank None")
    d = tw.danger([a], None, None)
    check(d["level"] == "medium" and "why_rank_unknown" in d["why"], "danger medium, rank unknown: %s" % d)


def check_target_enriches_only_its_pilot():
    print("Watch: ShipTargeted")
    w = new_watch()
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yates", T0)
    pirate(w, "$Pirate_StartInterdiction07;", "Tomaas Behr", T0 + 1)
    e = {"event": "ShipTargeted", "TargetLocked": True, "ScanStage": 3, "Ship": "anaconda",
         "PilotName": "$npc_name_decorate:#name=Lise Yates;", "PilotName_Localised": "lise yates",
         "PilotRank": "Deadly"}
    check(w.feed("ShipTargeted", e, T0 + 2) is True, "the lock changes the state")
    at = w.snapshot()["open"]["attackers"]
    check(at["lise yates"]["ship_key"] == "anaconda" and at["lise yates"]["ship"] == "Anaconda"
          and at["lise yates"]["rank"] == "Deadly", "her entry: %s" % at["lise yates"])
    check(at["tomaas behr"]["ship_key"] is None and at["tomaas behr"]["rank"] is None, "his entry is untouched")
    e2 = dict(e, PilotName_Localised="Somebody Else", PilotName="$npc_name_decorate:#name=Somebody Else;")
    check(w.feed("ShipTargeted", e2, T0 + 3) is False and len(w.snapshot()["open"]["attackers"]) == 2,
          "an unrelated pilot changes nothing")


def check_ship_key_gives_size():
    print("Watch: size from the journal symbol (ruling BW5)")
    w = new_watch()
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yates", T0)
    e = {"event": "ShipTargeted", "TargetLocked": True, "ScanStage": 3, "Ship": "asp_scout",
         "PilotName": "$npc_name_decorate:#name=Lise Yates;", "PilotName_Localised": "lise yates",
         "PilotRank": "Competent"}
    w.feed("ShipTargeted", e, T0 + 1)
    a = w.snapshot()["open"]["attackers"]["lise yates"]
    check(a["ship_key"] == "asp_scout" and a["ship"] != a["ship_key"], "display name differs: %s" % a["ship"])
    d = tw.danger([a], True, 1.0)
    check("why_size_m" in d["why"] and "why_ship_unknown" not in d["why"], "asp scout is size M: %s" % d["why"])


def check_two_attackers():
    print("Watch: two attackers (Review 4)")
    w = new_watch()
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yates", T0)
    pirate(w, "$Pirate_StartInterdiction07;", "Tomaas Behr", T0 + 1)
    under_attack(w, T0 + 5)
    o = w.snapshot()["open"]
    check(o["level"] == 3 and len(o["attackers"]) == 2, "level 3 with 2 attackers")
    pirate(w, "$Pirate_OnNoCargoFound09;", "Lise Yates", T0 + 8)
    o = w.snapshot()["open"]
    check(o is not None and o["level"] == 3 and o["attackers"]["lise yates"]["down"] is True
          and o["attackers"]["tomaas behr"]["down"] is False, "one stands down, the other stays")
    under_attack(w, T0 + 9)
    check(len(w.snapshot()["open"]["attackers"]) == 2, "an anonymous attack adds no attacker")


def check_cargo_scan_swarm():
    print("Watch: cargo-scan swarm (Review 4)")
    w = new_watch()
    names = ["Pilot %d" % i for i in range(6)]
    for i, n in enumerate(names):
        pirate(w, "$Pirate_OnStartScanCargo08;", n, T0 + i * 0.6)
    check(w.snapshot()["open"] is not None and len(w.snapshot()["open"]["attackers"]) == 6, "open with 6 senders")
    for i, n in enumerate(names):
        pirate(w, "$Pirate_OnNoCargoFound09;", n, T0 + 3 + i * 3)
        if i < 5:
            check(w.snapshot()["open"] is not None, "still open after stand-down %d" % (i + 1))
    check(w.snapshot()["open"] is None, "closed right after the sixth")
    check(tw.history(w.snapshot(), T0 + 30) == [], "no history")


def check_old_events_are_history_only():
    print("Watch: old events (Review 3)")
    w = new_watch()
    now = T0 + 20000
    interdicted(w, "Pinky Nicholson", now - 7200)
    check(len(tw.history(w.snapshot(), now)) == 1, "history has it before the tick")
    w.tick(now)
    check(w.snapshot()["open"] is None, "nothing open after the tick")
    check(len(tw.history(w.snapshot(), now)) == 1, "history has it after")
    check(tw.history(None, now) == [], "no snapshot: empty")


def check_own_state():
    print("Watch: own shields and hull")
    w = new_watch()
    under_attack(w, T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0)
    s = w.snapshot()
    check(s["shields_up"] is False and s["open"]["level"] == 3 and s["open"]["damaged"] is True,
          "shields down in an attack: level 3, damaged")
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": True}, T0 + 3)
    check(w.snapshot()["shields_up"] is True, "shields up again")
    w.feed("HullDamage", {"event": "HullDamage", "Health": 0.54, "PlayerPilot": True, "Fighter": False}, T0 + 4)
    check(w.snapshot()["hull"] == 0.54, "hull 0.54")
    w.feed("HullDamage", {"event": "HullDamage", "Health": 0.1, "PlayerPilot": False, "Fighter": True}, T0 + 5)
    check(w.snapshot()["hull"] == 0.54, "a fighter's hull is ignored")
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 1.0}, T0 + 6)
    check(w.snapshot()["hull"] == 1.0, "Loadout sets the hull")
    ship = 1 << 24
    w.status(ship | (1 << 3))
    check(w.snapshot()["shields_up"] is True, "status: shields up")
    w.status(ship)
    check(w.snapshot()["shields_up"] is False, "status: shields down")
    w.status(ship | (1 << 3) | 1)
    check(w.snapshot()["shields_up"] is False, "docked: unchanged")
    w.status(ship | (1 << 3) | (1 << 26))
    check(w.snapshot()["shields_up"] is False, "in the SRV: unchanged")
    w.status(ship | (1 << 3) | 2)
    check(w.snapshot()["shields_up"] is False, "landed: unchanged")
    w2 = new_watch()
    w2.feed("HullDamage", {"event": "HullDamage", "Health": 0.5, "PlayerPilot": True}, T0)
    check(w2.snapshot()["open"] is None, "own hull damage alone opens nothing")


def check_lone_shield_drop():
    print("Watch: a lone shield drop (FR3)")
    w = new_watch()
    changed = w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0)
    s = w.snapshot()
    check(changed is False and s["open"] is None and s["shields_up"] is False,
          "lone ShieldState false in space: nothing opens, shields_up kept")
    check(tw.view(s, T0 + 1) is None and tw.history(s, T0 + 999) == [], "no view, no history line")
    w = new_watch()
    w.feed("AfmuRepairs", {"event": "AfmuRepairs", "Module": "$modularcargobaydoor_name;"}, T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 1)
    s = w.snapshot()
    check(s["open"] is None and tw.view(s, T0 + 2) is None and tw.history(s, T0 + 999) == [],
          "AFMU-style sequence: nothing")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 10)
    v = tw.view(w.snapshot(), T0 + 11)
    check(v is not None and v["level"] == 3 and w.snapshot()["open"]["damaged"] is True,
          "ShieldState false 10 s after a pirate scan text: level 3")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    pirate(w, "$Pirate_OnNoCargoFound01;", "Peter Fernow", T0 + 5)
    check(w.snapshot()["open"] is None, "the pirate stood down: closed")
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 20)
    v = tw.view(w.snapshot(), T0 + 21)
    check(v is not None and v["level"] == 3, "a hostile sign 20 s before, nothing open: level 3")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    pirate(w, "$Pirate_OnNoCargoFound01;", "Peter Fernow", T0 + 5)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 61)
    check(w.snapshot()["open"] is None, "the sign more than 60 s before: nothing")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.tick(T0 + 60)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 90)
    check(w.snapshot()["open"] is None and len(w.snapshot()["closed"]) == 1,
          "a lone shield drop after a quiet close does not rejoin")
    w = new_watch()
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0)
    under_attack(w, T0 + 5)
    s = w.snapshot()
    check(s["open"] is not None and s["open"]["level"] == 3 and s["open"]["start"] == T0 + 5,
          "UnderAttack after a lone drop opens normally")
    w = new_watch()
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0)
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0 + 5)
    s = w.snapshot()
    check(s["open"] is not None and s["open"]["level"] == 2, "a pirate text after a lone drop opens normally")


def check_snapshot_is_plain():
    print("Watch: snapshot")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    s = w.snapshot()
    check(isinstance(json.dumps(s), str), "JSON-safe")
    s["open"]["attackers"].clear()
    s["open"]["level"] = 9
    s["closed"].append({"x": 1})
    t = w.snapshot()
    check(t["open"]["level"] == 3 and len(t["open"]["attackers"]) == 1 and t["closed"] == [], "a copy")


def check_keep_closed():
    print("Watch: keep closed")
    w = new_watch()
    for i in range(25):
        interdicted(w, "Pilot %d" % i, T0 + i * 100)
        w.feed("Docked", {"event": "Docked"}, T0 + i * 100 + 1)
    c = w.snapshot()["closed"]
    check(len(c) == 20 and "pilot 24" in c[-1]["attackers"] and "pilot 5" in c[0]["attackers"], "20 newest kept")
    h = tw.history(w.snapshot(), T0 + 99999)
    check(len(h) == 20 and h[0]["who"] == "Pilot 24", "history newest first")


def check_end_events():
    print("Watch: other ends")
    for ev in ("Docked", "LoadGame", "Shutdown"):
        w = new_watch()
        interdicted(w, "Pinky Nicholson", T0)
        w.feed(ev, {"event": ev}, T0 + 2)
        check(w.snapshot()["open"] is None and len(w.snapshot()["closed"]) == 1, "%s closes" % ev)
    w = new_watch()
    check(w.feed("Music", {"event": "Music"}, T0) is False, "unknown event: False")


def check_docked():
    print("Watch: docked (BW6)")
    w = new_watch()
    w.feed("Docked", {"event": "Docked"}, T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 1)
    w.feed("HullDamage", {"event": "HullDamage", "Health": 0.5, "PlayerPilot": True}, T0 + 2)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": True}, T0 + 3)
    s = w.snapshot()
    check(s["open"] is None and s["closed"] == [] and tw.history(s, T0 + 4) == [], "docked shield flicker opens nothing")
    check(s["shields_up"] is True and s["hull"] == 0.5, "but the state is kept")
    under_attack(w, T0 + 5)
    check(w.snapshot()["open"] is not None, "an attack on the pad still counts")
    w.feed("Undocked", {"event": "Undocked"}, T0 + 6)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 7)
    check(w.snapshot()["open"]["damaged"] is True, "undocked: shields down count again")
    w = new_watch()
    w.feed("Location", {"event": "Location", "StarSystem": "Test System", "Docked": True}, T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 1)
    check(w.snapshot()["open"] is None, "Location.Docked counts as docked")
    check("Undocked" in tw.EVENTS, "Undocked is read")


def check_name_prefers_key():
    print("Watch: name from the key (BW7)")
    w = new_watch()
    interdicted(w, "Foo Bar", T0, player=True)
    e = {"event": "ShipTargeted", "TargetLocked": True, "ScanStage": 3, "Ship": "asp_scout",
         "PilotName": "$cmdr_decorate:#name=Foo Bar;", "PilotName_Localised": "CMDR Foo Bar", "PilotRank": "Elite"}
    w.feed("ShipTargeted", e, T0 + 2)
    a = w.snapshot()["open"]["attackers"]["foo bar"]
    check(a["ship"] == "Asp Scout" and a["rank"] == "Elite", "lock enriches the player: %s" % a)


def check_rejoin():
    print("Watch: rejoin (BW8)")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    under_attack(w, T0 + 90)
    s = w.snapshot()
    check(s["open"] is not None and s["open"]["start"] == T0 and "pinky nicholson" in s["open"]["attackers"]
          and s["closed"] == [], "a hit within 300 s reopens the same encounter")
    w.tick(T0 + 90 + 60)
    h = tw.history(w.snapshot(), T0 + 400)
    check(len(h) == 1 and h[0]["who"] == "Pinky Nicholson", "one history line")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.tick(T0 + 60)
    w.feed("Died", {"event": "Died"}, T0 + 180)
    c = w.snapshot()["closed"]
    check(len(c) == 1 and c[0]["outcome"] == "destroyed", "Died after the quiet close: destroyed")
    w.feed("RepairAll", {"event": "RepairAll", "Cost": 9}, T0 + 200)
    check(w.snapshot()["closed"][0]["cost"] is None, "no repair attached")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.tick(T0 + 60)
    w.feed("Died", {"event": "Died"}, T0 + 500)
    check(w.snapshot()["closed"][0]["outcome"] == "escaped", "Died long after: not rejoined")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    jump(w, "$SYSTEM_SECURITY_low;", T0 + 10, system="Other System")
    under_attack(w, T0 + 20)
    s = w.snapshot()
    check(s["open"]["start"] == T0 + 20 and len(s["closed"]) == 1, "after a jump: a new encounter")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.tick(T0 + 60)
    w.feed("Location", {"event": "Location", "StarSystem": "Elsewhere"}, T0 + 70)
    under_attack(w, T0 + 80)
    check(w.snapshot()["open"]["start"] == T0 + 80, "another system: a new encounter")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.feed("Docked", {"event": "Docked"}, T0 + 5)
    w.feed("Died", {"event": "Died"}, T0 + 10)
    check(w.snapshot()["closed"][0]["outcome"] == "escaped", "a Docked close is never rejoined")


def bounty(w, name, t, ship="empire_courier", ship_loc="Imperial Courier"):
    e = {"event": "Bounty", "PilotName": "$npc_name_decorate:#name=%s;" % name, "PilotName_Localised": name,
         "Target": ship, "Target_Localised": ship_loc, "TotalReward": 166550}
    return w.feed("Bounty", e, t)


def check_kill_is_won():
    print("Watch: the attacker destroyed (log 16.12.)")
    # 16.12. 20:15:32 UnderAttack without a name, quiet close at +60 s, Bounty for Errolyn at +86 s
    w = new_watch()
    under_attack(w, T0)
    w.tick(T0 + 60)
    check(w.snapshot()["closed"][0]["outcome"] == "escaped", "first the quiet close: escaped")
    check(bounty(w, "Errolyn", T0 + 86) is True, "the Bounty changes the history")
    h = tw.history(w.snapshot(), T0 + 100)[0]
    check(h["outcome"] == "won" and h["who"] == "Errolyn" and h["kind"] == "npc" and h["ship"] == "Imperial Courier",
          "won, by Errolyn (npc) in an Imperial Courier: %s" % {k: h.get(k) for k in ("outcome", "who", "kind", "ship")})
    check(tw.render(tw.msg("out_won", who="Errolyn", kind="NPC")) == "Attack by Errolyn (NPC): attacker destroyed",
          "the history text")
    w.feed("RepairAll", {"event": "RepairAll", "Cost": 5000}, T0 + 200)
    c = w.snapshot()["closed"][0]
    check(c["outcome"] == "won" and c["cost"] == 5000, "a later repair keeps won and attaches the cost")
    # a kill inside the open encounter: its attacker is no longer shown live, the close says won
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    check(bounty(w, "Pinky Nicholson", T0 + 30, "viper", "Viper Mk III") is True, "the kill of the attacker counts")
    v = tw.view(w.snapshot(), T0 + 31)
    check(v is not None and v["attackers"] == [], "the destroyed attacker leaves the live warning")
    w.tick(T0 + 30 + 60)
    check(w.snapshot()["closed"][0]["outcome"] == "won", "closed as won")
    # another pilot than the named attacker: not this encounter's kill
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    check(bounty(w, "Someone Else", T0 + 30) is False, "a kill of a bystander changes nothing")
    w.tick(T0 + 60)
    check(w.snapshot()["closed"][0]["outcome"] == "escaped", "still escaped")
    # FactionKillBond carries no name; PVPKill names the player
    w = new_watch()
    under_attack(w, T0)
    w.feed("FactionKillBond", {"event": "FactionKillBond", "Reward": 80000, "VictimFaction": "X"}, T0 + 20)
    w.tick(T0 + 80)
    check(w.snapshot()["closed"][0]["outcome"] == "won", "a combat bond counts")
    w = new_watch()
    interdicted(w, "$cmdr_decorate:#name=Rogue;", T0, player=True)
    check(w.feed("PVPKill", {"event": "PVPKill", "Victim": "Rogue", "CombatRank": 5}, T0 + 40) is True, "PVPKill counts")
    w.tick(T0 + 100)
    check(w.snapshot()["closed"][0]["outcome"] == "won", "won against a player")
    # the ship lost afterwards: destroyed wins; too late, another system or no encounter: nothing
    w = new_watch()
    under_attack(w, T0)
    bounty(w, "Errolyn", T0 + 10)
    w.feed("Died", {"event": "Died"}, T0 + 20)
    check(w.snapshot()["closed"][0]["outcome"] == "destroyed", "Died after a kill: destroyed")
    w = new_watch()
    under_attack(w, T0)
    w.tick(T0 + 60)
    check(bounty(w, "Errolyn", T0 + 60 + tw.REJOIN_S + 1) is False, "a kill long after the close changes nothing")
    w = new_watch()
    under_attack(w, T0)
    jump(w, "$SYSTEM_SECURITY_low;", T0 + 10, system="Other System")
    check(bounty(w, "Errolyn", T0 + 20) is False, "a kill after a jump changes nothing")
    check(bounty(new_watch(), "Errolyn", T0) is False, "a kill without an encounter changes nothing")


def check_limits():
    print("Watch: limits and state")
    w = new_watch()
    for i in range(15):
        pirate(w, "$Pirate_OnStartScanCargo08;", "Pilot %d" % i, T0 + i)
    at = w.snapshot()["open"]["attackers"]
    check(len(at) == tw.ATTACKERS_MAX == 12 and "pilot 14" in at and "pilot 0" not in at, "12 attackers, oldest dropped")
    w = new_watch()
    for i in range(20):
        interdicted(w, "Pilot %d" % i, T0 + i * 1000)
        w.feed("Docked", {"event": "Docked"}, T0 + i * 1000 + 1)
    interdicted(w, "Last One", T0 + 50000)
    h = tw.history(w.snapshot(), T0 + 60000)
    check(len(h) == 20 and h[0]["who"] == "Last One", "history is capped at KEEP_CLOSED")
    w = new_watch()
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": True}, T0)
    check(w.status(1 << 3) is False, "no ship flag: no change reported")
    w.status(1 << 3)
    check(w.snapshot()["shields_up"] is True, "no ship flag: shields_up unchanged")
    w.status(1 << 25)
    check(w.snapshot()["shields_up"] is False, "InFighter counts")
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 0.8}, T0 + 1)
    w.feed("LoadGame", {"event": "LoadGame"}, T0 + 2)
    s = w.snapshot()
    check(s["hull"] is None and s["shields_up"] is None, "LoadGame forgets hull and shields")
    w.feed("LoadGame", {"event": "LoadGame", "GameMode": "Solo"}, T0 + 3)
    check(w.snapshot()["mode"] == "solo", "J1: LoadGame tells the game mode")
    w = new_watch()
    interdicted(w, "Pinky Nicholson", T0)
    w.feed("Docked", {"event": "Docked"}, T0 - 30)
    c = w.snapshot()["closed"][0]
    check(c["end"] >= c["last"], "end is never before the last hit")


def check_rejoin_cleared():
    print("Watch: a later non-quiet close clears the rejoin slot")
    here = {"event": "FSDJump", "StarSystem": "Test System", "SystemSecurity": "$SYSTEM_SECURITY_low;"}
    away = {"event": "FSDJump", "StarSystem": "Other System", "SystemSecurity": "$SYSTEM_SECURITY_low;"}
    cases = (("Docked+Undocked", (("Docked", {}), ("Undocked", {}))), ("LoadGame", (("LoadGame", {}),)),
             ("Shutdown", (("Shutdown", {}),)), ("jump away and back", (("FSDJump", away), ("FSDJump", here))))
    for label, evs in cases:
        w = new_watch()
        interdicted(w, "Pinky Nicholson", T0)
        w.tick(T0 + 60)
        first = w.snapshot()["closed"][0]
        for i, (ev, e) in enumerate(evs):
            w.feed(ev, dict(e, event=ev), T0 + 70 + i)
        under_attack(w, T0 + 100)
        s = w.snapshot()
        check(s["open"] is not None and s["open"]["start"] == T0 + 100 and s["closed"][0] == first,
              "%s: a new encounter, the first unchanged" % label)
        w.tick(T0 + 200)
        check(len(tw.history(w.snapshot(), T0 + 300)) == 2, "%s: two history lines" % label)


# ---------------------------------------------------------------- the lines (Task 3)

def target(w, name, ship, rank, t):
    e = {"event": "ShipTargeted", "TargetLocked": True, "ScanStage": 3, "Ship": ship,
         "PilotName": "$npc_name_decorate:#name=%s;" % name, "PilotName_Localised": name, "PilotRank": rank}
    return w.feed("ShipTargeted", e, t)


def check_level2_text():
    print("view: level 2 text (the user's example)")
    w = new_watch("$SYSTEM_SECURITY_low;")
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    v = tw.view(w.snapshot(), T0 + 1)
    want = 'Pirate "Peter Fernow" (NPC) scanning cargo \u00b7 Security low \u2013 police unlikely'
    check(v is not None and v["level"] == 2 and v["nn"] == "warn" and v["help"] == "low" and v["danger"] is None,
          "level 2, warn, help low, no danger")
    check(tw.render(v["title"]) == "THREAT", "title THREAT")
    check(tw.render(v["items"][0]) + " \u00b7 " + tw.render(v["items"][1]) == want, "the user's example line")
    check(tw.overlay_lines(v)[0] == ('\u26a0 Pirate "Peter Fernow" (NPC) scanning cargo', "warn"), "overlay line 1")
    check(tw.overlay_lines(v)[1] == ("Security low \u2013 police unlikely", "data"), "overlay help line")
    check(tw.view(None, T0) is None and tw.overlay_lines(None) == [] and tw.nn_facts(None) is None, "None in, None out")


def check_player_lines():
    print("view: player interdiction (Review 2, rulings BW3/BW4)")
    w = new_watch("$GAlAXY_MAP_INFO_state_anarchy;")
    interdicted(w, "Cmdr Foo", T0, player=True, CombatRank=6)
    v = tw.view(w.snapshot(), T0 + 1)
    it = v["items"]
    check(v["level"] == 3 and v["nn"] == "danger" and tw.render(v["title"]) == "UNDER ATTACK", "level 3, danger")
    check(tw.render(it[0]) == "PLAYER: Cmdr Foo" and it[0].get("big") is True, "who line, big: %s" % tw.render(it[0]))
    check(tw.render(it[1]) == "Lock target for details", "lock hint")
    texts = [tw.render(i) for i in it]
    check("Criminal / anarchy \u2013 you are alone" in texts, "help line: %s" % texts)
    check("Danger high \u2013 without guarantee" in texts, "danger high (BW3): %s" % texts)
    check("player \u00b7 rank Dangerous \u00b7 ship unknown" in texts, "reasons: %s" % texts)
    check(v["danger"]["level"] == "high" and v["help"] == "alone", "danger dict, help alone")
    check(tw.overlay_lines(v)[0][1] == "alert", "first overlay line is red")
    check(tw.overlay_lines(v)[0][0] == "\u26a0 UNDER ATTACK \u00b7 PLAYER Cmdr Foo", "overlay: %s" % (tw.overlay_lines(v)[0],))
    f = tw.nn_facts(v)
    check(f == {"level": "danger", "title": v["title"], "items": v["items"], "at": v["start"]}, "nn facts")
    w = new_watch()
    interdicted(w, "Cmdr Foo", T0, player=True)
    texts = [tw.render(i) for i in tw.view(w.snapshot(), T0 + 1)["items"]]
    check("player \u00b7 rank unknown \u00b7 ship unknown" in texts, "no CombatRank: rank unknown: %s" % texts)


def check_known_ship_lines():
    print("view: known ship, own state")
    w = new_watch("$SYSTEM_SECURITY_high;")
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 1)
    # 19.12.2026: a hull read after the shields went down (HullDamage) - a Loadout before it would be old now
    w.feed("HullDamage", {"event": "HullDamage", "Health": 0.25, "PlayerPilot": True, "Fighter": False}, T0 + 1)
    target(w, "Lise Yarrow", "anaconda", "Deadly", T0 + 2)
    v = tw.view(w.snapshot(), T0 + 3)
    texts = [tw.render(i) for i in v["items"]]
    check(texts[0] == "NPC: Lise Yarrow", "who: %s" % texts)
    check(texts[1] == "Anaconda \u00b7 Deadly", "ship line: %s" % texts)
    check(texts[2] == "Shields DOWN \u00b7 Hull 25 %", "own line: %s" % texts)
    check(texts[3] == "Security high \u2013 police likely", "help: %s" % texts)
    check(texts[4] == "Danger high \u2013 without guarantee", "danger: %s" % texts)
    # J1 (5.6.0): the game mode from LoadGame follows the help line in Solo or a private group
    check(tw.mode_of("Solo") == "solo" and tw.mode_of(" Group ") == "group" and tw.mode_of("Open") == "open"
          and tw.mode_of(None) is None and tw.mode_of("Mystery") is None, "game modes")
    for mode, want in (("solo", " \u00b7 Solo \u2013 no other players"),
                       ("group", " \u00b7 Private group \u2013 only its players"), ("open", ""), (None, "")):
        sm = dict(w.snapshot(), mode=mode)
        got = [tw.render(i) for i in tw.view(sm, T0 + 3)["items"]][3]
        check(got == "Security high \u2013 police likely" + want, "help in %s: %s" % (mode, got))
    check("shields down" in texts[5] and "hull 25 %" in texts[5] and "large ship" in texts[5], "reasons: %s" % texts[5])
    lines = tw.overlay_lines(v)
    check([c for _, c in lines][:5] == ["alert", "data", "data", "data", "warn"], "colours: %s" % lines)
    check(all(len(t) <= tw.LINE_MAX for t, _ in lines), "all lines fit: %s" % lines)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": True}, T0 + 4)
    v = tw.view(w.snapshot(), T0 + 5)
    check(tw.render(v["items"][2]) == "Shields up \u00b7 Hull 25 %", "shields up line")
    w = new_watch("$SYSTEM_SECURITY_high;")
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0)
    under_attack(w, T0 + 1)
    target(w, "Lise Yarrow", "vulture", None, T0 + 2)
    texts = [tw.render(i) for i in tw.view(w.snapshot(), T0 + 3)["items"]]
    check(texts[1] == "Vulture \u00b7 rank unknown", "ship only: %s" % texts)
    w.feed("Died", {"event": "Died"}, T0 + 4)
    w = new_watch("$SYSTEM_SECURITY_high;")
    w.feed("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "From": "$ShipName_Police_Empire;",
                           "Message": "$Police_StartPatrol01;"}, T0 - 1)
    under_attack(w, T0)
    w.feed("ReceiveText", {"event": "ReceiveText", "Channel": "npc", "From": "$ShipName_Police_Empire;",
                           "Message": "$Police_ArriveInvestigate01;"}, T0 + 1)
    v = tw.view(w.snapshot(), T0 + 2)
    texts = [tw.render(i) for i in v["items"]]
    check(texts[0] == "Attacker unknown" and v["help"] == "police" and "Police on the way" in texts, "anonymous: %s" % texts)


def check_two_attackers_line():
    print("view: two attackers")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0 + 1)
    v = tw.view(w.snapshot(), T0 + 2)
    first = tw.render(v["items"][0])
    check(first == 'Pirate "Lise Yarrow" (NPC) starts an interdiction \u00b7 +1 more', "newest + more: %s" % first)
    check([a["name"] for a in v["attackers"]] == ["Lise Yarrow", "Peter Fernow"], "newest first")
    under_attack(w, T0 + 3)
    v = tw.view(w.snapshot(), T0 + 4)
    check("2 attackers" in tw.render(v["items"][-1]), "level 3: 2 attackers in the reasons: %s" % v["items"][-1])
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    pirate(w, "$Pirate_OnStartScanCargo08;", "Lise Yarrow", T0 + 1)
    pirate(w, "$Pirate_OnNoCargoFound09;", "Lise Yarrow", T0 + 2)
    first = tw.render(tw.view(w.snapshot(), T0 + 3)["items"][0])
    check("Peter Fernow" in first and "more" not in first, "a stood-down sender is not counted: %s" % first)


def music(w, track, t):
    return w.feed("Music", {"event": "Music", "MusicTrack": track}, t)


def check_combat_music():
    """19.12.2026 (war zone): UnderAttack came only every 60-265 s while the fight went on for 14 min, so the
    warning went out between the hits and the log said "escaped" after 70 s. While the game plays combat
    music an open encounter stays open (at most FIGHT_QUIET_S without a hit); music alone opens nothing."""
    print("Watch: combat music keeps the fight open")
    w = new_watch()
    check(music(w, "Combat_Dogfight", T0 - 9) is False and w.snapshot()["open"] is None, "music alone opens nothing")
    under_attack(w, T0)
    check(w.tick(T0 + 200) is False and w.snapshot()["open"] is not None, "combat music: open 200 s after the hit")
    v = tw.view(w.snapshot(), T0 + 200)
    check(v is not None and v["until"] == T0 + tw.FIGHT_QUIET_S, "the warning shows, until last + FIGHT_QUIET_S")
    under_attack(w, T0 + 265)
    music(w, "Exploration", T0 + 400)
    check(w.tick(T0 + 459) is False and w.snapshot()["open"] is not None, "music over: open QUIET_S after it")
    check(w.tick(T0 + 460) is True and w.snapshot()["open"] is None, "then closed")
    c = w.snapshot()["closed"]
    check(len(c) == 1 and c[0]["start"] == T0 and c[0]["end"] == T0 + 460,
          "one encounter, ended 60 s after the music: %s" % [(x["start"] - T0, x["end"] - T0) for x in c])
    w = new_watch()
    music(w, "Combat_LargeDogFight", T0)
    under_attack(w, T0 + 1)
    check(w.tick(T0 + tw.FIGHT_QUIET_S) is False, "combat music: open just under FIGHT_QUIET_S")
    check(w.tick(T0 + 1 + tw.FIGHT_QUIET_S) is True and w.snapshot()["open"] is None,
          "no hit for FIGHT_QUIET_S: closed even with combat music")
    check(tw.history(w.snapshot(), T0 + 400)[0]["end"] == T0 + 1 + tw.FIGHT_QUIET_S, "its end in the history")
    w = new_watch()
    music(w, "Combat_Dogfight", T0)
    w.feed("LoadGame", {"event": "LoadGame"}, T0 + 5)
    under_attack(w, T0 + 10)
    check(w.tick(T0 + 70) is True and w.snapshot()["open"] is None, "after LoadGame the old music counts no more")
    w = new_watch()
    under_attack(w, T0)
    music(w, "Combat_Dogfight", T0 + 30)
    snap = w.snapshot()
    check(tw.view(snap, T0 + 200) is not None and tw.history(snap, T0 + 200) == [],
          "music after the hit: shown, not history yet")


def check_hull_age():
    """19.12.2026: no HullDamage in a whole war-zone fight - the overlay said "Shields DOWN · Hull 99 %" from the
    Loadout while the hull was at 39 %. Since shields went down (or limpets repaired) the hull is only the last
    known value: the line says so and the danger estimate does not lean on it. A repair sets it whole again."""
    print("Watch: the hull's age")
    w = new_watch()
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 0.988651}, T0 - 60)
    under_attack(w, T0)
    s = w.snapshot()
    check(s["hull_old"] is False and s["hull_t"] == T0 - 60, "fresh from the Loadout")
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 5)
    s = w.snapshot()
    check(s["hull_old"] is True and s["hull"] == 0.988651, "shields down: the hull is old, its value kept")
    v = tw.view(s, T0 + 6)
    check(v["items"][2] == tw.msg("own_down_old", hull=99), "own line: %s" % (v["items"][2],))
    check("why_hull" not in v["danger"]["why"], "an old hull gives no hull reason")
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 0.25}, T0 + 7)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 8)
    check("why_hull" not in tw.view(w.snapshot(), T0 + 9)["danger"]["why"], "an old low hull neither")
    w.feed("HullDamage", {"event": "HullDamage", "Health": 0.4, "PlayerPilot": True, "Fighter": False}, T0 + 10)
    s = w.snapshot()
    check(s["hull_old"] is False and s["hull"] == 0.4 and "why_hull" in tw.view(s, T0 + 11)["danger"]["why"],
          "HullDamage: fresh again, and it counts")
    w.feed("RepairDrone", {"event": "RepairDrone", "HullRepaired": 43.2}, T0 + 12)
    check(w.snapshot()["hull_old"] is True, "repair limpets: old (raised by an unknown share)")
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": True}, T0 + 13)
    check(tw.view(w.snapshot(), T0 + 14)["items"][2] == tw.msg("own_up_old", hull=40), "shields up, old hull")
    w2 = new_watch()
    w2.feed("Loadout", {"event": "Loadout", "HullHealth": 0.5}, T0)
    w2.feed("RepairDrone", {"event": "RepairDrone", "HullRepaired": 10.0}, T0 + 1)
    check(tw._own_item(None, 0.5, True) == tw.msg("own_hull_old", hull=50), "hull only, old")
    w2.feed("Repair", {"event": "Repair", "Items": ["$modularcargobaydoor_name;"], "Cost": 50}, T0 + 2)
    check(w2.snapshot()["hull"] == 0.5 and w2.snapshot()["hull_old"] is True, "a module repair leaves the hull")
    # audit 5.5.1 F-1: a Repair without Items (older journals: one Item) repairs the hull only when it names it
    w2.feed("Repair", {"event": "Repair", "Item": "$int_powerplant_size5_class5_name;", "Cost": 80}, T0 + 2)
    check(w2.snapshot()["hull"] == 0.5 and w2.snapshot()["hull_old"] is True, "Repair with one module Item: no hull")
    w2.feed("Repair", {"event": "Repair", "Cost": 80}, T0 + 2)
    check(w2.snapshot()["hull"] == 0.5, "Repair with no items at all: no hull")
    check(tw.repairs_hull({"event": "Repair", "Item": "Hull"}) and tw.repairs_hull({"event": "RepairAll"})
          and not tw.repairs_hull({"event": "Repair", "Items": "Hull"}), "repairs_hull: Item, RepairAll, no string")
    w2.feed("Repair", {"event": "Repair", "Items": ["Hull", "Wear"], "Cost": 588}, T0 + 3)
    check(w2.snapshot()["hull"] == 1.0 and w2.snapshot()["hull_old"] is False, "a hull repair: whole and fresh")
    w2.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 4)
    w2.feed("RepairAll", {"event": "RepairAll", "Cost": 99578}, T0 + 5)
    check(w2.snapshot()["hull"] == 1.0 and w2.snapshot()["hull_old"] is False, "RepairAll: whole and fresh")
    w2.feed("Docked", {"event": "Docked"}, T0 + 6)
    w2.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 7)
    check(w2.snapshot()["hull_old"] is False, "a shield drop while docked changes nothing")
    w2.feed("LoadGame", {"event": "LoadGame"}, T0 + 8)
    check(w2.snapshot()["hull"] is None and w2.snapshot()["hull_old"] is False, "LoadGame forgets it")


def check_view_ends():
    print("view: ends")
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    snap = w.snapshot()
    v = tw.view(snap, T0 + 59.9)
    check(isinstance(v, dict) and v["until"] == T0 + 60 and v["start"] == T0, "open at 59.9 s, until last + 60")
    check(tw.view(snap, T0 + 60) is None, "None at 60 s")
    check(tw.view({"open": None, "closed": []}, T0) is None, "nothing open: None")


def check_overlay_fits():
    print("overlay: fits")
    name = "Abcdefghij Klmnopqrst Uvwxyzabcd Efghijk"
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", name, T0)
    lines = tw.overlay_lines(tw.view(w.snapshot(), T0 + 1))
    check(len(name) == 40 and all(len(t) <= tw.LINE_MAX for t, _ in lines), "level 2 fits: %s" % lines)
    check(lines[0][0].endswith("scanning cargo") and "\u2026" in lines[0][0], "name cut, text kept: %s" % lines[0][0])
    w = new_watch("$SYSTEM_SECURITY_low;")
    interdicted(w, name, T0, player=True, CombatRank=8)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0)
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 0.2}, T0)
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0 + 1)
    target(w, name, "anaconda", "Elite", T0 + 2)
    lines = tw.overlay_lines(tw.view(w.snapshot(), T0 + 3))
    check(all(len(t) <= tw.LINE_MAX for t, _ in lines), "level 3 fits: %s" % [t for t, _ in lines if len(t) > 44])
    check(lines[0][0].startswith("\u26a0 UNDER ATTACK \u00b7 PLAYER ") or lines[0][0].startswith("\u26a0 UNDER ATTACK \u00b7 NPC "),
          "title kept: %s" % lines[0][0])


def check_msg_args_unique():
    print("texts: unique arguments, every part is a MSG value")
    import re
    w = new_watch()
    pirate(w, "$Pirate_OnStartScanCargo08;", "Peter Fernow", T0)
    pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0 + 1)
    views = [tw.view(w.snapshot(), T0 + 2)]
    w.feed("Loadout", {"event": "Loadout", "HullHealth": 0.25}, T0 + 2)
    w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": False}, T0 + 2)
    target(w, "Lise Yarrow", "anaconda", "Deadly", T0 + 3)
    views.append(tw.view(w.snapshot(), T0 + 4))
    allowed = set(tw.MSG.values())
    ok = True
    for v in views:
        for it in v["items"] + [v["title"]]:
            holders = re.findall(r"\{(\w+)\}", it["t"])
            parts = it["t"].split(" \u00b7 ")
            fine = it["t"] in allowed or all(p in allowed for p in parts)
            if not fine or len(holders) != len(set(holders)) or sorted(holders) != sorted(it["a"]):
                ok = False
                print("    bad item: %r" % (it,))
    check(ok, "all items well formed")
    check(tw.msg("more", more=1) == {"t": "+{more} more", "a": {"more": 1}}, "msg shape")
    check(tw.render(None) == "" and tw.render(tw.msg("kind_npc")) == "NPC", "render")


def check_own_partial():
    print("view: own line with partial knowledge (BW11/BW12)")

    def own(shields, hull):
        w = new_watch()
        pirate(w, "$Pirate_StartInterdiction07;", "Lise Yarrow", T0)
        under_attack(w, T0 + 1)
        if hull is not None:
            w.feed("Loadout", {"event": "Loadout", "HullHealth": hull}, T0 + 1)
        if shields is not None:
            w.feed("ShieldState", {"event": "ShieldState", "ShieldsUp": shields}, T0 + 1)
        v = tw.view(w.snapshot(), T0 + 2)
        return v, [tw.render(i) for i in v["items"]], [t for t, _ in tw.overlay_lines(v)]
    v, texts, lines = own(None, 0.5)
    check("Hull 50 %" in texts and "Hull 50 %" in lines and not any("?" in t for t in texts), "hull only: %s" % texts)
    v, texts, lines = own(False, None)
    check("Shields DOWN" in texts and "Shields DOWN" in lines and not any("?" in t for t in texts),
          "shields only: %s" % texts)
    v, texts, lines = own(True, None)
    check("Shields up" in texts and "Shields up" in lines, "shields up only: %s" % texts)
    v, texts, lines = own(None, None)
    check(not any(t.startswith(("Shields", "Hull")) for t in texts + lines), "none known: no own line: %s" % texts)
    check(len(v["items"]) == 5 and len(tw.overlay_lines(v)) >= 5, "none known: other lines stay")
    v, texts, lines = own(True, 0.5)
    check("Shields up \u00b7 Hull 50 %" in texts and "Shields up \u00b7 Hull 50 %" in lines, "both known")
    f = tw.nn_facts(own(None, 0.5)[0])
    check([tw.render(i) for i in f["items"]][2] == "Hull 50 %", "nn_facts carries the hull line")


def check_anonymous_level2():
    print("view: level 2 without a sender name")
    w = new_watch()
    e = {"event": "ReceiveText", "Channel": "npc", "Message": "$Pirate_OnStartScanCargo08;"}
    w.feed("ReceiveText", e, T0)
    v = tw.view(w.snapshot(), T0 + 1)
    check(tw.render(v["items"][0]) == "Threat: sender unknown", "text: %s" % tw.render(v["items"][0]))
    check(tw.overlay_lines(v)[0] == ("\u26a0 Threat: sender unknown", "warn"), "overlay: %s" % (tw.overlay_lines(v)[0],))


def check_authority_stop():
    print("check_authority_stop (19.12.2026: a System Defence Force stop for a cargo scan opened level 3)")
    w = new_watch()
    changed = interdicted(w, "$ShipName_Military_Independent;", T0, Submitted=True,
                          Interdictor_Localised="System Defence Force", Faction="The Winged Hussars")
    check(not changed and w.snapshot()["open"] is None, "military NPC interdiction: no encounter")
    check(not interdicted(w, "$ShipName_Police_Federation;", T0 + 5) and w.snapshot()["open"] is None, "police too")
    e = {"event": "EscapeInterdiction", "Interdictor": "$ShipName_Military_Empire;", "IsPlayer": False}
    check(not w.feed("EscapeInterdiction", e, T0 + 9) and w.snapshot()["open"] is None, "escaping it is no fight")
    check(interdicted(w, "Pirate Pete", T0 + 20) and w.snapshot()["open"]["level"] == 3, "a pirate still opens one")
    w = new_watch()
    check(interdicted(w, "$ShipName_Military_Independent;", T0, player=True) and w.snapshot()["open"] is not None,
          "a commander with such a name is no NPC: still an attack")


def check_no_switch_left():
    print("check_no_switch_left")
    import glob
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = [os.path.join(root, "threatwarn.py"), os.path.join(root, "threatlive.py")]
    files += glob.glob(os.path.join(root, "FIS", "fis", "*.py"))
    bad = []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            if re.search(r"\bSHOW\b", fh.read()):
                bad.append(os.path.basename(path))
    check(not bad, "no SHOW switch left in the plugin or the FIS (%s)" % ", ".join(bad))
    check(not hasattr(tw, "SHOW"), "threatwarn has no SHOW")


def check_readme():
    print("check_readme")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
        text = fh.read()
    sec = text.split("## What changed in 5.4", 1)[1].split("\n## ", 1)[0]
    check("* **Threat warning" in sec, "README 5.4 has the Threat warning bullet")
    for name in ("threatwarn.py", "threatlive.py"):
        with open(os.path.join(root, name), encoding="utf-8") as fh:
            n = len(fh.read().splitlines())
        check(("| `%s` | %d |" % (name, n)) in text, "Files table: %s with %d lines" % (name, n))


def check_headline_is_the_danger():
    """B5 (5.6.0): the EMERGENCY box named the latest attacker (an NPC) while the danger came from an
    earlier player interdictor - the headline and its ship line now name the attacker the danger is about."""
    print("view: headline = the most dangerous attacker")
    att = {"cmdr x": {"name": "CMDR X", "kind": "player", "ship": None, "ship_key": None, "rank": None,
                      "t": T0 + 5, "down": False, "killed": False},
           "lise": {"name": "Lise Yates", "kind": "npc", "ship": "Sidewinder", "ship_key": "sidewinder",
                    "rank": None, "t": T0 + 20, "down": False, "killed": False}}
    snap = {"open": {"start": T0, "last": T0 + 20, "level": 3, "police": False, "security": "low",
                     "attackers": att}, "shields_up": True, "hull": 1.0}
    v = tw.view(snap, T0 + 21)
    who = v["items"][0]
    check(who["a"].get("name") == "CMDR X" and "why_player" in v["danger"]["why"],
          "headline names the player the danger is about: %s" % who["a"])
    check(v["items"][1]["t"] == tw.MSG["lock_hint"], "the ship line is the player's (not known yet), not the NPC's Sidewinder")
    att["cmdr x"]["kind"] = "npc"
    v = tw.view(snap, T0 + 21)
    check(v["items"][0]["a"].get("name") == "Lise Yates", "equal danger: the latest attacker as before")


for fn in (check_authority_stop, check_symbol, check_headline_is_the_danger, check_sign, check_case_insensitive, check_security, check_kind_size_rank, check_danger,
           check_texts_and_consts, check_no_imports,
           check_pre_warning, check_attack_and_escape, check_died_is_destroyed, check_jump_ends_it,
           check_police_coming, check_not_a_pirate, check_player_interdiction_without_lock, check_ship_key_gives_size,
           check_target_enriches_only_its_pilot, check_two_attackers, check_cargo_scan_swarm,
           check_old_events_are_history_only, check_own_state, check_lone_shield_drop, check_snapshot_is_plain, check_keep_closed,
           check_end_events, check_docked, check_name_prefers_key, check_rejoin, check_rejoin_cleared, check_kill_is_won, check_limits,
           check_level2_text, check_player_lines, check_known_ship_lines, check_two_attackers_line, check_combat_music, check_hull_age, check_view_ends,
           check_overlay_fits, check_msg_args_unique, check_own_partial, check_anonymous_level2,
           check_no_switch_left, check_readme):
    fn()

print("\nfails = %d" % fails)
sys.exit(1 if fails else 0)
