# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC B4: what the commander is doing right now - exploration, mining, trade
or combat - from the journal events of the last minutes. The OBS source
(``?obs=1&follow=1``) shows the view that fits: BRIEFING while exploring,
MINING, TRADE, SHIP in a fight.

Every event of a kind counts with its weight; older events fade out after
WINDOW_S. The leader must beat the current activity by LEAD to take over,
so a single stray event does not flip the stream's picture.
"""

from collections import deque
from typing import Any, Deque, Dict, Optional, Tuple

WINDOW_S = 15 * 60
LEAD = 1.5             # the new activity needs 1.5x the score of the current one
MAX_EVENTS = 400

# event -> (activity, weight)
WEIGHTS: Dict[str, Tuple[str, float]] = {
    "FSDJump": ("exploration", 1.0), "FSSDiscoveryScan": ("exploration", 2.0),
    "Scan": ("exploration", 0.5), "SAAScanComplete": ("exploration", 2.0),
    "ScanOrganic": ("exploration", 2.0), "CodexEntry": ("exploration", 1.0),
    "FSSAllBodiesFound": ("exploration", 1.0),
    "ProspectedAsteroid": ("mining", 1.0), "MiningRefined": ("mining", 2.0),
    "AsteroidCracked": ("mining", 3.0),
    "MarketBuy": ("trade", 3.0), "MarketSell": ("trade", 3.0), "CargoTransfer": ("trade", 1.0),
    "Bounty": ("combat", 3.0), "FactionKillBond": ("combat", 3.0), "CapShipBond": ("combat", 3.0),
    "UnderAttack": ("combat", 1.0), "HullDamage": ("combat", 1.0), "Interdicted": ("combat", 2.0),
    "ShipTargeted": ("combat", 0.2),
}
VIEW = {"exploration": "briefing", "mining": "mining", "trade": "trade", "combat": "ship"}


class Activity:
    """The recent events and the activity they add up to."""

    def __init__(self) -> None:
        self._evs: Deque[Tuple[float, str, float]] = deque(maxlen=MAX_EVENTS)
        self.current: Optional[str] = None

    def feed(self, ev: Any, e: Dict[str, Any], ts: Optional[float]) -> Optional[str]:
        """One journal event; returns the activity when it changed."""
        w = WEIGHTS.get(ev)
        if w is None or not isinstance(ts, (int, float)):
            return None
        if ev == "MarketSell" and str(e.get("Type") or "").lower() in _MINED:
            w = ("mining", 3.0)          # selling the haul keeps the miner a miner
        self._evs.append((ts, w[0], w[1]))
        return self._decide(ts)

    def scores(self, now: float) -> Dict[str, float]:
        """Weight per activity in the window."""
        out: Dict[str, float] = {}
        for ts, act, w in self._evs:
            if now - ts <= WINDOW_S:
                out[act] = out.get(act, 0.0) + w
        return out

    def _decide(self, now: float) -> Optional[str]:
        sc = self.scores(now)
        if not sc:
            return None
        best = max(sc, key=lambda k: sc[k])
        cur = self.current
        if best != cur and (cur is None or sc[best] >= LEAD * sc.get(cur, 0.0)):
            self.current = best
            return best
        return None

    def state(self, now: float) -> Dict[str, Any]:
        """For the API: the activity, the view it wants, the scores."""
        return {"activity": self.current, "view": VIEW.get(self.current or ""),
                "scores": {k: round(v, 1) for k, v in self.scores(now).items()}}


_MINED = {"painite", "platinum", "lowtemperaturediamond", "opal", "tritium", "monazite",
          "musgravite", "grandidierite", "alexandrite", "benitoite", "serendibite", "rhodplumsite",
          "bromellite", "osmium", "samarium", "praseodymium", "bauxite", "bertrandite"}
