# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Conflict missions (5.6.0, war zone 19.12.2026).

A conflict mission names both sides when it is accepted: ``Faction`` gives
it, ``TargetFaction`` is the enemy ("Kill Nova Paresa ships" for Amsitia
Holdings). TARGET tells an ally from an enemy by them before the first kill
bond says it. When the kills are done the game writes MissionRedirected to
the station where it is handed in - shown as "mission done, hand in at".

Read only, from the journal archive (fleet.EVENTS keeps the mission events):
MissionAccepted opens one, MissionRedirected marks it done, MissionCompleted,
MissionAbandoned and MissionFailed end it, the login's Missions list drops
the ones the game no longer has, the expiry ends it too.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from .live import parse_ts

ENDED = ("MissionCompleted", "MissionAbandoned", "MissionFailed")

__all__ = ["conflict_missions", "side_by_missions"]


def _conflict(e: Dict[str, Any]) -> bool:
    """A mission that fights one faction for another: a conflict mission with a target faction."""
    return "conflict" in str(e.get("Name") or "").lower() and bool(e.get("TargetFaction")) and bool(e.get("Faction"))


def _accepted(e: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": e.get("MissionID"), "name": e.get("LocalisedName") or e.get("Name"),
            "for": e.get("Faction"), "against": e.get("TargetFaction"), "kills": e.get("KillCount"),
            "expiry": e.get("Expiry"), "done": False, "station": e.get("DestinationStation"),
            "system": e.get("DestinationSystem")}


def _ids(e: Dict[str, Any], key: str) -> set:
    return {m.get("MissionID") for m in e.get(key) or [] if isinstance(m, dict)}


def _still_active(ms: Dict[Any, Dict[str, Any]], e: Dict[str, Any]) -> None:
    """The login's Missions list: what the game no longer lists has ended. "Complete" holds the
    missions whose goal is met but which wait to be handed in - they stay, marked done (audit
    20.12.2026, P-1: they vanished after a relog with their "hand in at" line)."""
    active, done = _ids(e, "Active"), _ids(e, "Complete")
    for mid in [k for k in ms if k not in active and k not in done]:
        del ms[mid]
    for mid in done & set(ms):
        ms[mid]["done"] = True


def conflict_missions(evs: Iterable[Dict[str, Any]], now: float) -> List[Dict[str, Any]]:
    """The commander's open conflict missions, in the order accepted: {"id", "name", "for", "against",
    "kills", "expiry", "done", "station", "system"} - done once redirected, station and system then where
    it is handed in."""
    ms: Dict[Any, Dict[str, Any]] = {}
    for e in evs:
        ev, mid = e.get("event"), e.get("MissionID")
        if ev == "MissionAccepted" and mid is not None and _conflict(e):
            ms[mid] = _accepted(e)
        elif ev == "MissionRedirected" and mid in ms:
            ms[mid].update(done=True, station=e.get("NewDestinationStation") or ms[mid]["station"],
                           system=e.get("NewDestinationSystem") or ms[mid]["system"])
        elif ev in ENDED:
            ms.pop(mid, None)
        elif ev == "Missions":
            _still_active(ms, e)
    out = []
    for m in ms.values():
        end = parse_ts(m.get("expiry"))
        if end is None or end > now:
            out.append(m)
    return out


def side_by_missions(faction: Any, missions: Optional[List[Dict[str, Any]]]) -> Optional[str]:
    """"ally" or "enemy" for a ship's faction by the open conflict missions; None when none names it."""
    fac = str(faction or "").casefold()
    if not fac:
        return None
    for m in missions or []:
        if fac == str(m.get("against") or "").casefold():
            return "enemy"
        if fac == str(m.get("for") or "").casefold():
            return "ally"
    return None
