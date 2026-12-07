# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
fsdmodel.py - the frame shift drive's own fuel formula, from the Loadout (5.3)
=============================================================================
The drive burns

    fuel = l * (d_base * mass / optimal mass) ** p

with mass = unladen + fuel before the jump + cargo, p by the drive's size and
l by its rating. A guardian FSD booster adds B * (fuel / max fuel) ** (1/p)
light years: its bonus shrinks with the fuel a jump burns (a short laden
hop gets ~8 of its 10.5 ly). So a jump of d ly costs

    fuel = (d / (opt / (mass * l ** (1/p)) + B / max_fuel ** (1/p))) ** p

What the journal gives: the Loadout names the drive (size, rating, SCO) and
the booster; with engineering it carries the optimal mass (FSDOptimalMass)
and, when changed, the max fuel per jump (MaxFuelPerJump). Without that the
max fuel is solved from MaxJumpRange, quoted for no cargo and just the fuel
of that jump.

Checked on the developer's journals of 06./07.12.2026: exact (0.0 %) for a
Panther Mk II with an SCO 7A drive, with and without a size-5 booster (214
jumps, laden 1,105 t and empty), a Panther with SCO 7A (131), a Type-9
Military 7A (20), a Type-9 6A (9), a Type-7, an Asp and a Diamondback
Explorer with 5A (24), an Eagle 3C (7). The constants are those measured
there; the community formula (ED_LRR, fsd_eq.py) has the same form.

The size-8 SCO Mk II (..._overchargebooster_mkii) has its own constants,
p 2.5 and l 11.07, not those of size 8: checked on 98 jumps of two Explorer
NX, with and without a size-5 booster, to within 0.3 % (the median 0.0 %).

Not modelled - the learnt curve stays (deepspace.FuelState): drives without
engineering (no optimal mass in the journal), SCO drives below A, other
sizes of the Mk II. Ratings B, D, E and booster sizes 1-4 are not checked
on own jumps; deepspace checks every model against the ship's own jumps and
drops it beyond 5 %.

Standard library only.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

__all__ = ["Drive", "from_loadout", "POWER", "LINEAR", "LINEAR_SCO", "POWER_MK2", "LINEAR_MK2", "BOOST_LY"]

# p by the drive's size
POWER = {2: 2.0, 3: 2.15, 4: 2.3, 5: 2.45, 6: 2.6, 7: 2.75, 8: 2.9}
# l in kg per t-ly unit (x 0.001 t) by the class digit: 5 = A ... 1 = E
LINEAR = {5: 12.0, 4: 10.0, 3: 8.0, 2: 10.0, 1: 11.0}
LINEAR_SCO = {5: 13.0}          # SCO: only A checked
# the SCO Mk II: its own p (by size) and l (by class) - only 8A checked
POWER_MK2 = {8: 2.5}
LINEAR_MK2 = {5: 11.07}
# light years a guardian FSD booster adds at the drive's max fuel, by size
BOOST_LY = {1: 4.0, 2: 6.0, 3: 7.75, 4: 9.25, 5: 10.5}
RATING = {5: "A", 4: "B", 3: "C", 2: "D", 1: "E"}

_FSD = re.compile(r"int_hyperdrive(_overcharge)?_size(\d)_class(\d)(_overchargebooster_mkii)?$", re.I)
_BOOSTER = re.compile(r"int_guardianfsdbooster_size(\d)", re.I)


class Drive:
    """One ship's drive: p, l (t), optimal mass, max fuel per jump, booster ly."""

    def __init__(self, size: int, cls: int, sco: bool, opt: float, max_fuel: float, boost: float,
                 mk2: bool = False) -> None:
        self.size, self.sco, self.mk2 = size, sco or mk2, mk2
        self.rating = RATING.get(cls, "?")
        self.power = (POWER_MK2 if mk2 else POWER)[size]
        self.linear = _linear_table(sco, mk2)[cls] / 1000.0
        self.opt, self.max_fuel, self.boost = float(opt), float(max_fuel), float(boost)

    def _per_fuel(self, mass: float) -> float:
        """Light years per fuel ** (1/p) at this mass (the booster's part included)."""
        p = self.power
        k = self.opt / (mass * self.linear ** (1.0 / p))
        if self.boost:
            k += self.boost / self.max_fuel ** (1.0 / p)
        return k

    def fuel(self, dist_ly: float, mass_t: float) -> Optional[float]:
        """Fuel for a jump of dist_ly at mass_t, in tonnes (may exceed the max:
        then the jump is out of reach)."""
        try:
            d, m = float(dist_ly), float(mass_t)
        except (TypeError, ValueError):
            return None
        if d <= 0 or m <= 0:
            return None
        return (d / self._per_fuel(m)) ** self.power

    def reach(self, fuel_t: float, mass_t: float) -> float:
        """Light years a jump burning fuel_t reaches at mass_t."""
        f = min(max(float(fuel_t), 0.0), self.max_fuel)
        return f ** (1.0 / self.power) * self._per_fuel(float(mass_t))

    def boost_ly(self, fuel_t: float) -> float:
        """The booster's share of a jump burning fuel_t."""
        if not self.boost:
            return 0.0
        return self.boost * (min(float(fuel_t), self.max_fuel) / self.max_fuel) ** (1.0 / self.power)

    def signature(self) -> tuple:
        """What makes two drives burn alike - a swap or a refit changes it."""
        return (self.size, self.rating, self.sco, self.mk2, round(self.opt, 1), round(self.max_fuel, 2), self.boost)

    def label(self, booster: bool = True) -> str:
        """'7A SCO, booster +10.5 ly' (or '7A SCO', '8A SCO Mk II') - for the panel and the FIS."""
        s = "%d%s%s" % (self.size, self.rating, " SCO Mk II" if self.mk2 else " SCO" if self.sco else "")
        return s + (", booster +%.1f ly" % self.boost if self.boost and booster else "")


def _linear_table(sco: bool, mk2: bool) -> Dict[int, float]:
    return LINEAR_MK2 if mk2 else LINEAR_SCO if sco else LINEAR


def _modules(e: Any):
    mods = e.get("Modules") if isinstance(e, dict) else None
    return mods if isinstance(mods, list) else []


def _fsd_of(e: Dict[str, Any]):
    """(size, class digit, sco, mk2, engineering modifiers) of the Loadout's drive, or None."""
    for m in _modules(e):
        if isinstance(m, dict) and m.get("Slot") == "FrameShiftDrive":
            hit = _FSD.match(str(m.get("Item") or ""))
            if not hit:
                return None
            eng = m.get("Engineering") if isinstance(m.get("Engineering"), dict) else {}
            mods = {x.get("Label"): x.get("Value") for x in eng.get("Modifiers") or [] if isinstance(x, dict)}
            return int(hit.group(2)), int(hit.group(3)), bool(hit.group(1)), bool(hit.group(4)), mods
    return None


def _booster_ly(e: Dict[str, Any]) -> Optional[float]:
    """Light years of the guardian FSD booster (0.0 without one), None for an unknown size."""
    for m in _modules(e):
        hit = _BOOSTER.search(str((m or {}).get("Item") or "")) if isinstance(m, dict) else None
        if hit:
            return BOOST_LY.get(int(hit.group(1)))
    return 0.0


def _max_fuel_from_range(d: Drive, unladen: float, max_jump: float) -> Optional[float]:
    """The max fuel per jump that makes MaxJumpRange (no cargo, just that fuel)."""
    lo, hi = 0.01, 100.0
    for _ in range(60):
        mid = (lo + hi) / 2.0
        d.max_fuel = mid
        if d.reach(mid, unladen + mid) < max_jump:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0 if 0.05 < lo < 99.0 else None


def from_loadout(e: Any) -> Optional[Drive]:
    """The ship's Drive from a Loadout event, or None where the formula is
    not known for it (see the module docstring). Never raises."""
    try:
        return _from_loadout(e)
    except (TypeError, ValueError, KeyError, ZeroDivisionError, OverflowError):
        return None


def _from_loadout(e: Any) -> Optional[Drive]:
    fsd = _fsd_of(e) if isinstance(e, dict) else None
    if fsd is None:
        return None
    size, cls, sco, mk2, mods = fsd
    boost = _booster_ly(e)
    opt = mods.get("FSDOptimalMass")
    if size not in (POWER_MK2 if mk2 else POWER) or cls not in _linear_table(sco, mk2) or boost is None or not opt:
        return None
    unladen, max_jump = float(e.get("UnladenMass")), float(e.get("MaxJumpRange"))
    given = mods.get("MaxFuelPerJump")
    d = Drive(size, cls, sco, float(opt), float(given or 1.0), boost, mk2)
    if not given:
        mf = _max_fuel_from_range(d, unladen, max_jump)
        if mf is None:
            return None
        d.max_fuel = mf
    return d
