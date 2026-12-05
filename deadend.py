# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG1 (5.2.0, user 28.11.2026): a dead-end check before a boosted jump.

A jump beyond the ship's normal range (neutron or white dwarf supercharge,
FSD injection) can land where nothing is within normal range - the commander
is stuck. Before such a jump the overlay, the FIS BRIEFING and GALAXY say
"ONE-WAY?" with the reason. What is weighed:

* is the jump beyond the normal range (Loadout MaxJumpRange)?
* does the target itself boost the next jump (neutron x4, white dwarf x1.5)?
* how many systems the plugin knows within normal range of the target -
  where it knows little around the target at all, the answer is "~";
* does the jumponium on board pay for the way back (FSD injection +25 %,
  +50 %, +100 %; the raw materials per grade as the FIS's JUMPONIUM uses);
* is a known carrier within 500 ly (a carrier can come and fetch you).

Read and display only. Nothing goes to the game. Standard library only; the
FIS imports this module too.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Line = Tuple[str, str]
AMBER, RED = "#FFB000", "#FF4040"

CARRIER_LY = 500.0
INJECTION = (("premium", 2.0), ("standard", 1.5), ("basic", 1.25))     # best first
GRADES = {
    "basic": ("carbon", "vanadium", "germanium"),
    "standard": ("carbon", "vanadium", "germanium", "cadmium", "niobium"),
    "premium": ("carbon", "germanium", "arsenic", "niobium", "yttrium", "polonium"),
}
RAW = frozenset(m for g in GRADES.values() for m in g)
WIDE = 3.0                # "little known": nothing known within this many ranges

__all__ = ["CARRIER_LY", "INJECTION", "GRADES", "star_boost", "injections", "best_injection",
           "neighbours", "assess", "overlay_line", "RawStock"]

_SQL_NEAR = ("SELECT name, x, y, z FROM systems WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ? "
             "AND z BETWEEN ? AND ? AND x IS NOT NULL")


def star_boost(star_class: Optional[str]) -> Optional[float]:
    """The supercharge a star gives the next jump: neutron x4, white dwarf
    (D, DA, DB, DAB ...) x1.5; None for every other class."""
    s = str(star_class or "").strip().upper()
    if s == "N":
        return 4.0
    if s.startswith("D") and s[1:].isalpha() or s == "D":
        return 1.5
    return None


def injections(have: Dict[str, int]) -> Dict[str, int]:
    """How many FSD injections of each grade the raw materials make (one of
    each material per injection)."""
    return {g: min(int(have.get(m, 0) or 0) for m in mats) for g, mats in GRADES.items()}


def best_injection(have: Dict[str, int]) -> Optional[Tuple[str, float]]:
    """The strongest injection that can be made now, (grade, factor), or None."""
    can = injections(have)
    for g, f in INJECTION:
        if can.get(g, 0) > 0:
            return g, f
    return None


def neighbours(cx: Any, pos: Sequence[float], rng: float,
               skip: Optional[str] = None) -> Tuple[int, int]:
    """(systems within rng of pos, systems within WIDE * rng) from the plugin
    database - the second says whether we know anything around at all."""
    x, y, z = (float(v) for v in pos)
    r = rng * WIDE
    rows = cx.execute(_SQL_NEAR, (x - r, x + r, y - r, y + r, z - r, z + r)).fetchall()
    near = wide = 0
    seen = set()
    for row in rows:
        name = str(row[0] or "").lower()
        if not name or name in seen or (skip and name == skip.lower()):
            continue
        seen.add(name)
        d = math.dist((x, y, z), (row[1], row[2], row[3]))
        if d < 0.05:
            continue
        wide += 1 if d <= r else 0
        near += 1 if d <= rng else 0
    return near, wide


def _ways_out(target_class: Optional[str], near: Optional[int], wide: Optional[int],
              inj: Optional[Tuple[str, float]], need: float) -> Tuple[List[str], List[str], bool]:
    """(ways out, missing, little known)."""
    ok: List[str] = []
    bad: List[str] = []
    tb = star_boost(target_class)
    if tb:
        ok.append("target %s boosts x%g" % (target_class, tb))
    little = near is None or (near == 0 and not wide)
    if near:
        ok.append("%d known system%s in range" % (near, "" if near == 1 else "s"))
    elif little:
        bad.append("~ little known around the target")
    else:
        bad.append("no known system in range")
    if inj and inj[1] >= need:
        ok.append("FSD injection %s covers the way back" % inj[0])
    else:
        bad.append(("jumponium %s too weak (needs +%.0f %%)" % (inj[0], 100 * (need - 1)))
                   if inj else "no jumponium for the way back")
    return ok, bad, little


def assess(dist: Optional[float], max_jump: Optional[float], target_class: Optional[str],
           near: Optional[int], wide: Optional[int], have: Optional[Dict[str, int]],
           carrier_ly: Optional[float]) -> Optional[Dict[str, Any]]:
    """
    The verdict for one jump target:
    {boosted, one_way (True / None = "~" / False), level ("ok" | "warn" |
    "alert"), need (the way back as a factor of the range), ok [...],
    missing [...], carrier_ly}. None without a distance or a range.
    """
    if dist is None or not max_jump or max_jump <= 0:
        return None
    boosted = dist > max_jump + 0.05
    out: Dict[str, Any] = {"boosted": boosted, "dist": round(dist, 2), "range": round(max_jump, 2),
                           "need": round(dist / max_jump, 2), "one_way": False, "level": "ok",
                           "ok": [], "missing": [], "carrier_ly": carrier_ly}
    if not boosted:
        return out
    ok, bad, little = _ways_out(target_class, near, wide, best_injection(have or {}), dist / max_jump)
    if have is None:                      # no Materials event seen yet: say so, do not guess
        bad = [b if not b.startswith("no jumponium") else "jumponium not known yet" for b in bad]
    carrier = carrier_ly is not None and carrier_ly <= CARRIER_LY
    if carrier:
        ok.append("carrier %.0f ly away can fetch you" % carrier_ly)
    else:
        bad.append("no known carrier within %d ly" % CARRIER_LY)
    stuck = not any(not w.startswith("carrier") for w in ok)
    out.update(ok=ok, missing=bad)
    if stuck:
        out["one_way"] = None if little else True
        out["level"] = "warn" if carrier else "alert"
    return out


def overlay_line(v: Optional[Dict[str, Any]]) -> Optional[Line]:
    """The briefing's ONE-WAY? line, or None when there is a way out."""
    if not v or not v.get("boosted") or v.get("one_way") is False:
        return None
    why = (v.get("missing") or ["?"])[0]
    if v.get("one_way") is None:
        why = "~ little known"
    text = "ONE-WAY? %s" % why
    if v.get("carrier_ly") is not None and v["carrier_ly"] <= CARRIER_LY:
        short = why.replace("no known system in range", "nothing in range")
        text = "ONE-WAY? %s, carrier %.0f ly" % (short, v["carrier_ly"])
    return (text[:44], RED if v["level"] == "alert" else AMBER)


class RawStock:
    """The jumponium raw materials on board, from the journal: the last
    Materials event, then what was collected, discarded, traded, used by a
    synthesis or an engineer since."""

    def __init__(self) -> None:
        self.have: Dict[str, int] = {}
        self.seen = False                  # a Materials event was read

    def stock(self) -> Optional[Dict[str, int]]:
        """The stock, or None before the first Materials event."""
        return dict(self.have) if self.seen else None

    def _add(self, name: Any, n: Any) -> None:
        k = str(name or "").lower()
        if k in RAW:
            try:
                self.have[k] = max(0, self.have.get(k, 0) + int(n or 0))
            except (TypeError, ValueError):
                pass

    def _take(self, items: Iterable[Dict[str, Any]], name_key: str = "Name") -> None:
        for m in items or []:
            self._add(m.get(name_key), -int(m.get("Count") or 0))

    def feed(self, ev: str, e: Dict[str, Any]) -> None:
        """One journal event."""
        if ev == "Materials":
            self.have, self.seen = {}, True
            for m in e.get("Raw") or []:
                self._add(m.get("Name"), m.get("Count"))
        elif ev == "MaterialCollected" and e.get("Category") == "Raw":
            self._add(e.get("Name"), e.get("Count"))
        elif ev == "MaterialDiscarded" and e.get("Category") == "Raw":
            self._add(e.get("Name"), -int(e.get("Count") or 0))
        elif ev == "Synthesis":
            self._take(e.get("Materials"))
        elif ev == "EngineerCraft":
            self._take(e.get("Ingredients"))
        elif ev == "MaterialTrade":
            paid, got = e.get("Paid") or {}, e.get("Received") or {}
            self._add(paid.get("Material"), -int(paid.get("Quantity") or 0))
            self._add(got.get("Material"), got.get("Quantity"))
