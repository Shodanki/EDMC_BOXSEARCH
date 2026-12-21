# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
M8: combat mode - is the commander fighting (or about to)?

Read only, from what the game writes anyway:

  Status.json  hardpoints deployed (Flags bit 6), in danger (bit 22),
               being interdicted (bit 23), HUD in analysis mode (bit 27)
  journal      UnderAttack (you), ShieldState off, HullDamage of your ship,
               Interdicted, ShipTargeted (a ship locked)

Three levels the views can paint with the theme's tokens:

  alert   being shot at or pulled out of supercruise right now
          (journal hits count for ALERT_S seconds) - whatever the HUD
  combat  hardpoints out with the HUD in combat mode: the weapons are live
  ready   hardpoints out with the HUD in analysis mode: the scanners are
          out, the weapons are not - ready, not fighting

A ship locked within TARGET_S seconds is named as a reason while the
hardpoints are out. In supercruise bit 6 means a scanner (DSS, analysis
tools) is selected - no weapons can be out there (L1, 5.3.0), so it is no
"ready" or "combat"; interdiction and danger still count.

Mining (21.12.2026, user): mining tools fire with the HUD in either mode, so
hardpoints out alone looked like a fight (COMBAT MODE) or READY. While the journal shows mining
(a prospector or collector limpet, a prospected or cracked rock, a refined
tonne) within MINING_S, hardpoints out are mining - no level; a ship
locked within TARGET_S and every alert still count.

`until` tells the browser when the state ends by itself (no new file write
needed to calm down).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

ALERT_S = 30.0
TARGET_S = 60.0
MINING_S = 300.0
MINING_EVENTS = ("ProspectedAsteroid", "MiningRefined", "AsteroidCracked")
HARDPOINTS, DANGER, INTERDICTED, ANALYSIS = 6, 22, 23, 27
DOCKED, LANDED, SUPERCRUISE = 0, 1, 4


def _bit(v: Any, n: int) -> bool:
    return bool(int(v or 0) >> n & 1)


# the plugin's threatwarn.AUTHORITY_FROM: an NPC of these is police, military or security
AUTHORITY_FROM = ("$shipname_police_", "$shipname_military_", "$shipname_powerssecurity")


def authority_stop(e: Dict[str, Any]) -> bool:
    """19.12.2026: an NPC interdiction by police, military or security - a stop for a cargo scan, no fight."""
    return not e.get("IsPlayer") and str(e.get("Interdictor") or "").lower().startswith(AUTHORITY_FROM)


def note_event(hits: Dict[str, float], e: Dict[str, Any], ts: Optional[float]) -> bool:
    """Remember the time of a combat event (live.py). True when it was one."""
    if ts is None:
        return False
    ev = e.get("event")
    if ev == "UnderAttack" and e.get("Target", "You") in ("You", None):
        hits["attacked"] = ts
    elif ev == "ShieldState" and not e.get("ShieldsUp", True):
        hits["shields_down"] = ts
    elif ev == "HullDamage" and e.get("PlayerPilot") and not e.get("Fighter"):
        hits["hull_hit"] = ts
    elif ev == "Interdicted" and not authority_stop(e):
        hits["interdicted"] = ts
    elif ev == "ShipTargeted" and e.get("TargetLocked"):
        hits["target"] = ts
    elif ev in MINING_EVENTS or (ev == "LaunchDrone" and str(e.get("Type") or "").lower()
                                 in ("prospector", "collection")):
        hits["mining"] = ts
    elif ev in ("Docked", "Died", "Shutdown", "LoadGame", "Resurrect"):
        hits.clear()                # the fight is over, whatever happened
        return True
    else:
        return False
    return True


def threat_view(tw: Any, live: Dict[str, Any], now: float) -> Optional[Dict[str, Any]]:
    """5.4: the open threat warning (threatwarn.view of the live Watch snapshot), None without the plugin's
    module or on any error."""
    try:
        if tw is None:
            return None
        return tw.view(live.get("threat"), now)
    except Exception:
        return None


def combat_state(live: Dict[str, Any], now: float, tw: Any = None) -> Dict[str, Any]:
    """{'level': None|'ready'|'combat'|'alert', 'reasons': [...], 'until': ts|None, 'threat': view|None}.

    tw is the plugin's threatwarn module: an attack (level 3) makes the state an alert, a pre-warning
    (level 2) only shows in `threat`."""
    st = live.get("status") or {}
    flags = st.get("flags") or 0
    hits = live.get("combat_hits") or {}
    reasons = []
    until = None
    docked = _bit(flags, DOCKED) or _bit(flags, LANDED)
    for key in ("attacked", "shields_down", "hull_hit", "interdicted"):
        ts = hits.get(key)
        if ts is not None and 0 <= now - ts < ALERT_S and not docked:
            reasons.append(key)
            until = max(until or 0, ts + ALERT_S)
    threat = threat_view(tw, live, now)
    if threat and threat.get("level") == 3:
        reasons.append("threat")
    if threat:
        until = max(until or 0, threat["until"])
    if _bit(flags, INTERDICTED):
        reasons.append("interdicted_now")
    if _bit(flags, DANGER) and not docked:
        reasons.append("danger")
    level = "alert" if reasons else None
    hardpoints = _bit(flags, HARDPOINTS) and not docked and not _bit(flags, SUPERCRUISE)
    if hardpoints:
        analysis = _bit(flags, ANALYSIS)
        reasons.append("hardpoints")
        reasons.append("analysis_hud" if analysis else "combat_hud")
        ts = hits.get("target")
        target = ts is not None and 0 <= now - ts < TARGET_S
        if target:
            reasons.append("target")
            if level is None:
                until = max(until or 0, ts + TARGET_S)
        mined = hits.get("mining")
        if level is None and not target and mined is not None and 0 <= now - mined < MINING_S:
            reasons[-2:] = ["hardpoints", "mining"]          # 21.12.2026: mining tools, no fight
            return {"level": None, "reasons": reasons, "until": mined + MINING_S, "threat": threat}
        level = level or ("ready" if analysis else "combat")
    return {"level": level, "reasons": reasons, "until": until, "threat": threat}
