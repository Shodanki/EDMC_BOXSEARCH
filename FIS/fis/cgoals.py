# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
COMMUNITY GOALS (5.3, Z1): the goals you joined, from your own journal.

The game writes a `CommunityGoal` event (at login and whenever the goal
panel at a station is opened) with every goal the commander joined:
title, system, market, expiry, the commander's contribution, tier reached,
the top tier, the size of the top rank and the percentile band. Per goal
(CGID) the newest entry counts; `CommunityGoalJoin`, `CommunityGoalReward`
and `CommunityGoalDiscard` add when it was joined, what it paid and that
it was left.

State of a goal:
  active    expiry in the future, not complete
  complete  the game said IsComplete
  expired   expiry passed, the last entry did not say complete (the result
            is the one of the last time you looked)
  left      discarded by the commander

Ended goals are shown for KEEP_DAYS after their expiry, at most MAX_ENDED.
Reads the journal archive only; nothing is sent.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from .live import parse_ts

KEEP_DAYS = 30
MAX_ENDED = 5


def tier_no(name: Any) -> Optional[int]:
    """'Tier 4' -> 4; anything without a number -> None."""
    m = re.search(r"(\d+)", str(name or ""))
    return int(m.group(1)) if m else None


def _int(v: Any) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _from_goal(g: Dict[str, Any], ts: Optional[float]) -> Dict[str, Any]:
    """One entry of CurrentGoals, flattened."""
    top = g.get("TopTier") or {}
    return {"title": g.get("Title"), "system": g.get("SystemName"), "station": g.get("MarketName"),
            "expiry": parse_ts(g.get("Expiry")), "complete": bool(g.get("IsComplete")),
            "total": _int(g.get("CurrentTotal")), "contribution": _int(g.get("PlayerContribution")),
            "contributors": _int(g.get("NumContributors")),
            "tier_name": g.get("TierReached"), "tier": tier_no(g.get("TierReached")),
            "top_tier_name": top.get("Name"), "top_tier": tier_no(top.get("Name")),
            "top_rank_size": _int(g.get("TopRankSize")), "in_top_rank": bool(g.get("PlayerInTopRank")),
            "percentile": _int(g.get("PlayerPercentileBand")), "bonus": _int(g.get("Bonus")),
            "seen": ts}


def _blank(cid: Any) -> Dict[str, Any]:
    return {"id": cid, "title": None, "system": None, "station": None, "expiry": None, "complete": False,
            "total": None, "contribution": None, "contributors": None, "tier_name": None, "tier": None,
            "top_tier_name": None, "top_tier": None, "top_rank_size": None, "in_top_rank": False,
            "percentile": None, "bonus": None, "seen": None, "joined": None, "reward": None, "left": None}


def collect(events: List[Dict[str, Any]]) -> Dict[Any, Dict[str, Any]]:
    """Per CGID the newest status, with join, reward and discard - the
    journal's part of build(); from_goals() adds the time's."""
    goals: Dict[Any, Dict[str, Any]] = {}
    for e in events:
        ev = e.get("event")
        if ev == "CommunityGoal":
            ts = parse_ts(e.get("timestamp"))
            for g in e.get("CurrentGoals") or []:
                if isinstance(g, dict) and g.get("CGID") is not None:
                    goals.setdefault(g["CGID"], _blank(g["CGID"])).update(_from_goal(g, ts))
            continue
        if ev not in ("CommunityGoalJoin", "CommunityGoalReward", "CommunityGoalDiscard") or e.get("CGID") is None:
            continue
        d = goals.setdefault(e["CGID"], _blank(e["CGID"]))
        d["title"] = d["title"] or e.get("Name")
        d["system"] = d["system"] or e.get("System")
        ts = parse_ts(e.get("timestamp"))
        if ev == "CommunityGoalJoin":
            d["joined"], d["left"] = ts, None
        elif ev == "CommunityGoalReward":
            d["reward"] = _int(e.get("Reward"))
        else:
            d["left"] = ts
    return goals


def state_of(d: Dict[str, Any], now: float) -> str:
    """active / complete / expired / left (see the module text)."""
    if d.get("left"):
        return "left"
    if d.get("complete"):
        return "complete"
    if d.get("expiry") is not None and d["expiry"] <= now:
        return "expired"
    return "active"


def build(events: List[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Any]:
    """The community-goal card: active goals first (soonest expiry first),
    then ended ones of the last KEEP_DAYS (newest first, at most MAX_ENDED)."""
    return from_goals(collect(events), now)


def from_goals(goals: Dict[Any, Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Any]:
    """build() from collect()'s goals (F8, 5.4: kept per journal state by
    the server): their state at ``now``. The goals' dicts are changed and
    used in the answer - hand over a copy of your own."""
    now = time.time() if now is None else now
    active: List[Dict[str, Any]] = []
    ended: List[Dict[str, Any]] = []
    for d in goals.values():
        d["state"] = state_of(d, now)
        d["left_s"] = round(d["expiry"] - now) if d.get("expiry") is not None else None
        if d["state"] == "active":
            active.append(d)
            continue
        end = d.get("expiry") or d.get("left") or d.get("seen") or 0
        if now - end <= KEEP_DAYS * 86400:
            ended.append(d)
    active.sort(key=lambda d: d.get("expiry") or float("inf"))
    ended.sort(key=lambda d: -(d.get("expiry") or d.get("left") or d.get("seen") or 0))
    return {"goals": active + ended[:MAX_ENDED], "active": len(active), "ended": len(ended),
            "keep_days": KEEP_DAYS}
