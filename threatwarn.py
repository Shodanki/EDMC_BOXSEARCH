# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 (threat warning): what the journal tells about an attack that is coming
or under way - pure, read only, no EDMC, no Tk, no network. The plugin and the
FIS import this one module, so both read the same signs.

Two levels: 2 "pre-warning" (amber: a pirate scans, hunts, demands, or a
bounty hunter turns hostile) and 3 "attack" (red: interdicted, shot at,
shields down). This part holds the signs: message symbols, who sends, the
system security, the ship size class and the rough danger estimate. The
estimate always carries its reasons and "without guarantee".

SHOW is the one switch that keeps the feature hidden until it is complete.
"""
from typing import Any, Dict, List, Optional, Tuple

if __package__:
    from .refuel import SHIP_PAD
else:                                      # run on its own / from the FIS
    from refuel import SHIP_PAD  # type: ignore

SHOW = False

QUIET_S = 60.0          # an encounter ends this long after the last hit
KEEP_CLOSED = 20        # closed encounters that are kept
LINE_MAX = 44           # width of an overlay line; only the name is cut

# (symbol prefix, message key) of a pirate's threat; matched on the symbol
PRE: Tuple[Tuple[str, str], ...] = (
    ("$Pirate_OnStartScanCargo", "pre_scan"),
    ("$Pirate_HunterHostileSC", "pre_hunt"),
    ("$Pirate_StartInterdiction", "pre_interdict"),
    ("$Pirate_OnDeclarePiracyAttack", "pre_declare"),
    ("$Pirate_UnprovokedAttack", "pre_declare"),
    ("$Pirate_Threaten", "pre_demand"),
    ("$Pirate_Reminder", "pre_demand"),
)
# a pirate that lets the commander go
STAND_DOWN: Tuple[str, ...] = (
    "$Pirate_OnNoCargoFound",
    "$Pirate_LargeCargoIgnoreThreat",
    "$Pirate_OnSatisfactoryCargoDropped",
)
# the police is on its way (help)
POLICE_COMING: Tuple[str, ...] = (
    "$Police_ArriveInvestigate",
    "$Police_ArrivedAtInvestigationLocation",
    "$Police_StartPatrol",
)
# a sender that is police, military or security is never an attacker
AUTHORITY_FROM: Tuple[str, ...] = ("$ShipName_Police_", "$ShipName_Military_", "$ShipName_PowersSecurity")

RANKS: Tuple[str, ...] = ("Harmless", "Mostly Harmless", "Novice", "Competent", "Expert", "Master",
                          "Dangerous", "Deadly", "Elite")

_BOUNTY = "$BountyHunter_"
_BOUNTY_HOSTILE = ("hostile", "attack", "interdict")


def symbol(message: Any) -> str:
    """The message symbol without its number, arguments and ';'."""
    if not isinstance(message, str):
        return ""
    s = message.split(":#", 1)[0].rstrip(";").rstrip("0123456789")
    return s


def _from_authority(sender: Any) -> bool:
    return isinstance(sender, str) and sender.startswith(AUTHORITY_FROM)


def _prefixed(sym: str, prefixes: Tuple[str, ...]) -> bool:
    return sym.startswith(prefixes)


def sign_of(e: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """The sign a ReceiveText gives: ("pre", msg_key), ("down", ""), ("police", "") or None."""
    if not isinstance(e, dict) or e.get("event") != "ReceiveText" or e.get("Channel") != "npc":
        return None
    sym = symbol(e.get("Message"))
    if not sym:
        return None
    if _prefixed(sym, POLICE_COMING):
        return ("police", "")
    if _from_authority(e.get("From")):
        return None
    if _prefixed(sym, STAND_DOWN):
        return ("down", "")
    for prefix, key in PRE:
        if sym.startswith(prefix):
            return ("pre", key)
    if sym.startswith(_BOUNTY) and any(w in sym.lower() for w in _BOUNTY_HOSTILE):
        return ("pre", "pre_bounty")
    return None


def kind_of(pilot_key: Any = None, is_player: Any = None) -> Optional[str]:
    """"player" or "npc" from IsPlayer (wins) or the pilot's name key; None when unknown."""
    if isinstance(is_player, bool):
        return "player" if is_player else "npc"
    if isinstance(pilot_key, str):
        low = pilot_key.lower()
        if low.startswith("$cmdr_decorate"):
            return "player"
        if low.startswith("$npc_name_decorate"):
            return "npc"
    return None


def security_of(raw: Any) -> str:
    """high, medium, low, alone (anarchy / criminal) or unknown, from a SystemSecurity symbol."""
    if not isinstance(raw, str):
        return "unknown"
    low = raw.lower()
    if "anarchy" in low or "_criminal" in low:
        return "alone"
    for tail in ("high", "medium", "low"):
        if low.endswith("_%s;" % tail):
            return tail
    return "unknown"


def size_of(ship_key: Any) -> Optional[str]:
    """The ship's pad size S/M/L from the journal symbol; None for an unknown type."""
    if not isinstance(ship_key, str):
        return None
    return SHIP_PAD.get(ship_key.strip().lower())


def rank_index(rank: Any) -> Optional[int]:
    """Index 0-8 of a PilotRank word or an integer CombatRank; None when unknown."""
    if isinstance(rank, bool):
        return None
    if isinstance(rank, int):
        return rank if 0 <= rank < len(RANKS) else None
    if isinstance(rank, str) and rank in RANKS:
        return RANKS.index(rank)
    return None


def _rank_points(idx: int) -> int:
    return 3 if idx >= 7 else 2 if idx >= 5 else 1 if idx >= 3 else 0


def _attacker_points(a: Dict[str, Any]) -> Tuple[int, List[str], List[Dict[str, Any]]]:
    """Points and reasons of one attacker."""
    pts = 0
    why: List[str] = []
    args: List[Dict[str, Any]] = []
    if a.get("kind") == "player":
        pts += 2
        why.append("why_player")
        args.append({})
    idx = rank_index(a.get("rank"))
    if idx is None:
        why.append("why_rank_unknown")
        args.append({})
    else:
        p = _rank_points(idx)
        if p:
            pts += p
            why.append("why_rank")
            args.append({"rank": RANKS[idx]})
    size = size_of(a.get("ship"))
    if size is None:
        why.append("why_ship_unknown")
        args.append({})
    elif size in ("M", "L"):
        pts += 1 if size == "M" else 2
        why.append("why_size_%s" % size.lower())
        args.append({})
    return pts, why, args


def danger(attackers: Optional[List[Dict[str, Any]]], shields_up: Optional[bool],
           hull: Optional[float]) -> Dict[str, Any]:
    """Rough danger of an attack: {"level", "score", "why": [MSG keys], "args": [one dict per reason]}."""
    attackers = [a for a in (attackers or []) if isinstance(a, dict)]
    if attackers:
        best = max((_attacker_points(a) for a in attackers), key=lambda t: t[0])
    else:
        best = _attacker_points({})
    score, why, args = best[0], list(best[1]), list(best[2])
    if shields_up is False:
        score += 1
        why.append("why_shields")
        args.append({})
    if isinstance(hull, (int, float)) and not isinstance(hull, bool) and hull < 0.6:
        score += 2 if hull < 0.3 else 1
        why.append("why_hull")
        args.append({"hullpct": int(round(hull * 100))})
    if len(attackers) >= 2:
        score += 1
        why.append("why_many")
        args.append({"n": len(attackers)})
    level = "low" if score <= 1 else "medium" if score <= 3 else "high"
    return {"level": level, "score": score, "why": why, "args": args}
