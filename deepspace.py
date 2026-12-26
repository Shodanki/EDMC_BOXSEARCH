# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
deepspace.py - fuel range and carrier staging for SHBOXSEARCH v4
================================================================
Three things that decide how far out you can operate:

1. SHIP FUEL - how many jumps are left before you must scoop. Out here that
   is the hard limit, not time.
2. TRITIUM - where the fleet carrier can refuel. Tritium is mined from icy
   rings, so an icy ring in the sphere is what makes a staging point viable.
3. CARRIER STAGING - given everything surveyed so far, where should the
   carrier go next? The answer has to satisfy all of: little overlap with
   ground already covered, plenty of unexplored volume, and tritium on site.

Every input is measured from the journal rather than assumed:

    Loadout        MaxJumpRange, FuelCapacity, UnladenMass, the FSD module
    Cargo          Count (the ship's hold)
    FSDJump        FuelUsed, FuelLevel, JumpDist
    Scan           Rings[].RingClass, StarType
    Status.json    Fuel.FuelMain

Standard library only.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

if __package__:
    from . import fsdmodel
else:                                      # run on its own / from the FIS
    import fsdmodel  # type: ignore

__all__ = [
    "SCOOPABLE", "RING_TRITIUM", "FuelState", "fsd_power", "mass_tier", "ring_summary", "drive_from_loadout",
    "scoop_fitted",
    "tritium_systems", "score_staging", "best_staging",
]

# The classic mnemonic: these star types can be scooped.
SCOOPABLE = frozenset("KGBFOAM")

# Tritium is mined from icy rings. Metallic and rocky rings carry other
# commodities but no tritium, so only icy rings make a carrier staging point.
RING_TRITIUM = "eRingClass_Icy"

RING_LABEL = {
    "eRingClass_Icy": "icy (tritium)",
    "eRingClass_Rocky": "rocky",
    "eRingClass_Metalic": "metallic",
    "eRingClass_MetalRich": "metal rich",
}


# ---------------------------------------------------------------------------
# Ship fuel
# ---------------------------------------------------------------------------

# The fuel power of a frame shift drive by its size. The game's drive burns
# fuel = l * (dist * mass / optimal mass) ** power, so with the mass the
# power is the only shape constant. Measured on the developer's journals
# (SK2, 17.11.2026, fit over dist * mass): size 5 2.45 (n = 48), size 7
# 2.75 (n = 71, both the normal and the SCO drive), size 8 SCO Mk II 2.50
# (n = 56); sizes 2-4 and 6 follow the same steps. Only a prior: from 4
# jumps on, the ship's own fit wins.
FSD_POWER = {2: 2.0, 3: 2.15, 4: 2.3, 5: 2.45, 6: 2.6, 7: 2.75, 8: 2.5}
_FSD_SIZE = re.compile(r"int_hyperdrive(?:_overcharge)?_size(\d)_class", re.I)
MASS_TIER_T = 50.0       # a refit that changes the unladen mass by this is another ship


def fsd_power(item: Optional[str]) -> Optional[float]:
    """The fuel power of an FSD module (Loadout Item), None when unknown."""
    m = _FSD_SIZE.search(item or "")
    return FSD_POWER.get(int(m.group(1))) if m else None


def drive_from_loadout(e: Any) -> Any:
    """5.3: the drive's own fuel formula from a Loadout (fsdmodel.Drive), a
    drive to calibrate on the ship's jumps (fsdmodel.Calibrated), or None
    where it is not known - for the FIS, which keeps the Loadout."""
    return fsdmodel.from_loadout(e)


def mass_tier(unladen: Optional[float]) -> Optional[int]:
    """The unladen-mass step a ship's fuel history belongs to (50 t steps)."""
    try:
        u = float(unladen or 0.0)
    except (TypeError, ValueError):
        return None
    return int(round(u / MASS_TIER_T)) if u > 0 else None


def _step(v: Any, step: float) -> Optional[float]:
    """v rounded to a multiple of step, None when it is no number."""
    try:
        return round(float(v) / step) * step
    except (TypeError, ValueError):
        return None


def cal_key(cmdr: Any, e: Any) -> Optional[str]:
    """CAL1 (5.3): the calibration key K of a Loadout - commander, ShipID and
    the drive: fsdmodel's signature for a drive it models, else the FSD
    module, the unladen mass to 1 t and the jump range to 0.5 ly (Loadouts
    of the same ship jitter in the last digits). None without a ShipID.
    A string, so the plugin's database and the FIS keep the same."""
    if not isinstance(e, dict) or e.get("ShipID") is None:
        return None
    d = fsdmodel.from_loadout(e)
    if d is not None:
        dk: Any = d.signature()
    else:
        item = next((str(m.get("Item") or "").lower() for m in e.get("Modules") or []
                     if isinstance(m, dict) and m.get("Slot") == "FrameShiftDrive"), "")
        dk = ("unmodelled", item, _step(e.get("UnladenMass"), 1.0), _step(e.get("MaxJumpRange"), 0.5))
    return repr((cmdr, e.get("ShipID"), dk))


class CalibrationBook:
    """
    CAL1 (5.3, user 11.12.2026): which ship + drive (calibration key K,
    cal_key) has had its fuel use calibrated on its own jumps.

    K becomes calibrated after Calibrated.MIN_JUMPS (2) checked jumps made
    with it (a mass and at least 0.5 t burnt) for a drive fsdmodel models,
    or after FuelState.MIN_FIT (4) jumps made with it for one it does not
    (the learnt curve) - only jumps made with K count. Once calibrated, K
    stays so: short hops, the 20-jump window or a missed check never bring
    "calibrating" back (how good the model is shows elsewhere). A refit back
    to an earlier K or a swap back is calibrated at once, without a new
    flip. `new` collects each first calibration for the plugin's database
    and the notice; `preload` takes what the database already knows.
    """

    def __init__(self) -> None:
        self.key: Optional[str] = None
        self.modelled = True
        self.done: Dict[str, Optional[float]] = {}      # K -> journal time of the calibrating jump
        self.new: List[Tuple[str, Optional[float]]] = []
        self._count: Dict[str, int] = {}
        self._ships: Dict[Any, Tuple[str, bool]] = {}   # (cmdr, ShipID) -> its last K
        self._ship: Any = None

    def need(self) -> int:
        """Jumps that calibrate the current drive."""
        return fsdmodel.Calibrated.MIN_JUMPS if self.modelled else FuelState.MIN_FIT

    def loadout(self, cmdr: Any, e: Dict[str, Any]) -> None:
        """A Loadout names the ship and its drive: its K is the current one."""
        k = cal_key(cmdr, e)
        if k is None:
            return
        self.key, self.modelled = k, fsdmodel.from_loadout(e) is not None
        self._ship = (cmdr, e.get("ShipID"))
        self._ships[self._ship] = (k, self.modelled)

    def ship(self, cmdr: Any, ship_id: Any) -> None:
        """LoadGame: this ship's last K (None until its first Loadout)."""
        s = (cmdr, ship_id)
        if s != self._ship:
            self._ship = s
            self.key, self.modelled = self._ships.get(s, (None, True))

    def _checks(self, dist: Any, used: Any, mass: Any) -> bool:
        """Does this jump count towards the calibration of the current drive?"""
        try:
            d, u = float(dist or 0.0), float(used or 0.0)
            m = float(mass or 0.0)
        except (TypeError, ValueError):
            return False
        if self.modelled:
            return m > 0 and u >= fsdmodel.Calibrated.MIN_T
        return d > 0.5 and u > 0.0

    def jump(self, dist: Any, used: Any, mass: Any, ts: Optional[float]) -> bool:
        """A learnt jump with the current drive; True when it calibrated K."""
        k = self.key
        if k is None or k in self.done or not self._checks(dist, used, mass):
            return False
        self._count[k] = self._count.get(k, 0) + 1
        if self._count[k] < self.need():
            return False
        self.done[k] = ts
        self.new.append((k, ts))
        return True

    def preload(self, known: Dict[str, Optional[float]]) -> None:
        """Calibrations already known (the plugin's database)."""
        for k, ts in (known or {}).items():
            self.done.setdefault(k, ts)

    def drain(self) -> List[Tuple[str, Optional[float]]]:
        """The first calibrations since the last call."""
        out, self.new = self.new, []
        return out

    def state(self) -> Dict[str, Any]:
        """{"state": "assumed" | "calibrated", "k", "need", "since"}."""
        need = self.need()
        if self.key is not None and self.key in self.done:
            return {"state": "calibrated", "k": need, "need": need, "since": self.done[self.key]}
        k = self._count.get(self.key, 0) if self.key is not None else 0
        return {"state": "assumed", "k": min(k, need - 1), "need": need, "since": None}


class FuelState:
    """
    How far the ship can go before it has to scoop.

    Consumption is strongly non-linear: Frontier's drive burns roughly
    `dist ** 2.7`, so a 64 ly jump costs hundreds of times what a 6 ly hop
    does. Averaging the last few jumps is therefore useless on its own - after
    a run of short hops it would claim thousands of jumps of range.

    Since 5.0 (SK2) the curve is `used = a * (dist * mass) ** b`, fitted in
    log space on the ship's own jumps, mass = unladen mass + fuel before the
    jump + cargo. The mass matters: a Panther Mk II that hauls 1,200 t
    scattered by 32 % around a curve over the distance alone and by 0-12 %
    with the mass; an Explorer NX by 3 % and 0.1-0.7 % (17.11.2026, own
    journals). The history is kept per commander, ship and unladen-mass step.
    With fewer than 4 jumps the power comes from the FSD (fsd_power), and
    without any mass (old data) the curve over the distance alone is used as
    up to 4.12. Range is then quoted for two cases: jumping at full range,
    and at the distance actually being flown.
    """

    FALLBACK_POWER = 2.75
    MIN_FIT = 4
    DRIVE_TOL = 0.05    # the drive's formula is dropped when it misses the ship's own jumps by more
    # S3 (07.12.2026): a jump the drive misses by more than this was made by another
    # ship (EDMC lost its Loadout) - it is not learnt; smaller burns are not judged
    FOREIGN_MISS = 0.30
    FOREIGN_MIN_T = 0.2

    def __init__(self, capacity: float = 0.0, level: float = 0.0,
                 max_jump: float = 0.0,
                 jumps: Optional[List[Tuple[float, ...]]] = None):
        self.capacity = capacity
        self.level = level
        self.max_jump = max_jump
        # (ly, tonnes) or (ly, tonnes, mass before the jump)
        self.jumps: List[Tuple[float, ...]] = [tuple(j) for j in jumps or []]
        # the jumps belong to one ship of one commander: another ship (or
        # the other commander's) burns differently - mixing them made the
        # fit claim a Caspian at 68 ly needs 29 t a jump (11.11.2026)
        self.ship: Any = None
        self._by_ship: Dict[Any, List[Tuple[float, ...]]] = {}
        self.unladen = 0.0        # Loadout UnladenMass (hull and modules, empty tanks)
        self.cargo = 0.0          # tonnes in the hold (Cargo, Vessel Ship)
        self.fsd: Optional[str] = None     # the FSD module, for the prior power
        # SK2: a reset of the model, per ship: jumps before it are not learned
        self.since: Dict[Any, float] = {}
        # 5.3: the drive's own formula from the Loadout (fsdmodel), None where unknown;
        # per ship the drive last seen and the jumps learnt since (its check window)
        self.drive: Any = None
        self._cal: Tuple[Any, Any] = (None, None)      # (calibration key, its fsdmodel.Drive)
        self._drive_seen: Dict[Any, List[Any]] = {}
        self.book = CalibrationBook()          # CAL1: calibrated ship + drive keys
        # S3: why the last jump was not learnt (it fits not this ship), until read
        self.suspect: Optional[str] = None
        # NS1 (10.12.2026): a fuel scoop fitted - True / False from the Loadout, None unknown.
        # Without one, no scoop star is ever advised (a Panther Mk II was sent to KGBFOAM stars)
        self.scoop: Optional[bool] = None
        self.ship_type: Optional[str] = None   # NS2: the journal's Ship name, lower case
        # S4: the type last seen behind (commander, ShipID): the game reuses an ID for another ship
        self._types: Dict[Tuple[Any, Any], str] = {}
        # S2 (5.4): the ship came from an older journal and no LoadGame/Loadout confirmed it yet:
        # no jump is learnt, fuel figures carry "?"; ship_ts: journal time of the last Loadout/LoadGame fed
        self.unconfirmed = False
        self.ship_ts = ""

    def retype(self, cmdr: Any, ship_id: Any, ship_type: Optional[str]) -> bool:
        """S4: a ShipID the game gave to another ship (sold, bought again) is
        another ship. True when the type behind (commander, ShipID) changed and
        its jump history was dropped; the key keeps its shape (learn_reset.json)."""
        t = (ship_type or "").strip().lower()
        if not t or ship_id is None:
            return False
        key = (cmdr, ship_id)
        was = self._types.get(key)
        self._types[key] = t
        if was is None or was == t:
            return False
        logger.info("fuel | ShipID %s is now a %s (was a %s) - its jump history starts anew", ship_id, t, was)
        for k in [k for k in self._by_ship if tuple(k[:2]) == key]:
            del self._by_ship[k]
        if self.ship is not None and tuple(self.ship[:2]) == key:
            self.jumps = []
            self.drive = None
        return True

    def set_ship(self, key: Any, unladen: Optional[float] = None) -> bool:
        """Switch to the jump history of this ship (commander, ShipID) and,
        with the Loadout's unladen mass, its mass step; the previous ship's
        history is kept for when it comes back. Without a mass (LoadGame)
        the same ship keeps its step. True when the ship changed."""
        if key is None:
            return False
        tier = mass_tier(unladen)
        if tier is None:
            if self.ship is not None and tuple(self.ship[:len(key)]) == tuple(key):
                return False
            full = tuple(key)
        else:
            full = tuple(key) + (tier,)
            self.unladen = float(unladen)
        if full == self.ship:
            return False
        if self.ship is not None:
            self._by_ship[self.ship] = self.jumps
        self.drive = None                  # the next Loadout names this ship's drive
        self.ship = full
        self.jumps = list(self._by_ship.get(full, []))
        return True

    def feed(self, e: Dict[str, Any], cmdr: Any = None, ts: Optional[float] = None) -> bool:
        """
        One journal event for the fuel model (SK2): Loadout (ship, mass
        step, FSD, tank, range), LoadGame (ship), Cargo of the ship (hold)
        and FSDJump (the jump with its mass, the level after). True when a
        jump was learnt. The plugin and the journal replay use the same.
        A supercharged jump (BoostUsed: FSD injection or a neutron star) is
        not learnt: it went up to four times as far for the same fuel.
        """
        v = e.get("event")
        if v in ("Loadout", "LoadGame"):
            self.ship_ts = str(e.get("timestamp") or self.ship_ts)
        if v == "Loadout":
            self._loadout(e, cmdr)
            self.book.loadout(cmdr, e)
        elif v == "LoadGame" and e.get("ShipID") is not None:
            self.book.ship(cmdr, e.get("ShipID"))
            self._note_type(e)
            self.retype(cmdr, e.get("ShipID"), e.get("Ship"))
            if self.set_ship((cmdr, e.get("ShipID"))):
                self.scoop = None                  # the next Loadout tells
            if isinstance(e.get("FuelLevel"), (int, float)) and not isinstance(e.get("FuelLevel"), bool):
                self.level = float(e["FuelLevel"])     # NS7: the tank at login
        elif v == "Cargo" and e.get("Vessel", "Ship") == "Ship" and e.get("Count") is not None:
            self.cargo = float(e["Count"])
        elif v == "FSDJump":
            learnt = False
            if e.get("FuelUsed") is not None:
                mass = self.jump_mass(e.get("FuelUsed"), e.get("FuelLevel"))
                self.suspect = self.foreign_jump(e, mass)          # S3: only the last jump's
                if not self.suspect and not e.get("BoostUsed") and not self.unconfirmed:
                    learnt = self.add_jump(e.get("JumpDist"), e.get("FuelUsed"), mass, ts)
            if e.get("FuelLevel") is not None:
                self.level = float(e["FuelLevel"])
            return learnt
        return False

    def foreign_jump(self, e: Dict[str, Any], mass: Optional[float]) -> Optional[str]:
        """S3 (07.12.2026): why this FSDJump cannot be this ship's, or None.
        EDMC had lost four Loadouts and the plugin learnt the jumps of an
        Eagle, an Asp and a Type-9 as the Panther's. A jump that leaves more
        fuel than the tank holds, or that the ship's own drive formula misses
        by more than FOREIGN_MISS, was made by another ship. Supercharged
        jumps and small burns are not judged."""
        if e.get("BoostUsed"):
            return None
        try:
            used, level = float(e.get("FuelUsed") or 0.0), float(e.get("FuelLevel") or 0.0)
            dist = float(e.get("JumpDist") or 0.0)
        except (TypeError, ValueError):
            return None
        if self.capacity and level + used > self.capacity + 0.5:
            return "%.1f t before the jump, the tank holds %.0f t" % (level + used, self.capacity)
        dm = self.drive_model()
        # a formula calibrated on these very jumps does not judge them: a bad
        # start would lock every later jump out (only the Loadout's formula does)
        if dm is None or dm.calibrated or not mass or used < self.FOREIGN_MIN_T:
            return None
        want = dm.fuel(dist, mass)
        if want and abs(want / used - 1.0) > self.FOREIGN_MISS:
            return "%.2f t used, the drive (%s) burns %.2f t for %.1f ly" % (used, dm.label(), want, dist)
        return None

    def _note_type(self, e: Dict[str, Any]) -> None:
        """NS2: remember the ship's type (Loadout/LoadGame `Ship`), lower case."""
        t = e.get("Ship")
        if isinstance(t, str) and t.strip():
            self.ship_type = t.strip().lower()

    def _loadout(self, e: Dict[str, Any], cmdr: Any) -> None:
        """Loadout: ship and mass step, FSD, tank size, jump range, fuel scoop.
        NS7: another ship than before (a swap at the shipyard) has a tank of
        its own - the level is unknown (0) until Status.json or a jump says."""
        if e.get("ShipID") is not None:
            self.retype(cmdr, e.get("ShipID"), e.get("Ship"))
            before = tuple(self.ship[:2]) if self.ship is not None else None
            self.set_ship((cmdr, e.get("ShipID")), e.get("UnladenMass"))
            if before is not None and before != (cmdr, e.get("ShipID")):
                self.level = 0.0
        self._note_type(e)
        fitted = scoop_fitted(e)
        if fitted is not None:
            self.scoop = fitted
        for m in e.get("Modules") or []:
            if m.get("Slot") == "FrameShiftDrive":
                self.fsd = m.get("Item")
        if e.get("MaxJumpRange"):
            self.max_jump = float(e["MaxJumpRange"])
        self._set_drive(fsdmodel.from_loadout(e))
        fc = e.get("FuelCapacity")
        cap = fc.get("Main") if isinstance(fc, dict) else fc
        if cap:
            self.capacity = float(cap)

    def jump_mass(self, used_t: Optional[float], level_after: Optional[float]) -> Optional[float]:
        """The ship's mass when it jumped: unladen + fuel before + cargo,
        None without an unladen mass."""
        try:
            if self.unladen <= 0 or level_after is None or float(level_after) < 0:
                return None
            return self.unladen + float(level_after) + float(used_t or 0.0) + max(0.0, float(self.cargo or 0.0))
        except (TypeError, ValueError):
            return None

    @property
    def mass_now(self) -> Optional[float]:
        """The mass now (unladen + tank + cargo), None without an unladen mass."""
        return self.jump_mass(0.0, self.level) if self.level and self.level > 0 else None

    def add_jump(self, dist_ly: Optional[float], used_t: Optional[float],
                 mass_t: Optional[float] = None, ts: Optional[float] = None) -> bool:
        """Remember the fuel one jump used (the last 60 jumps), with the
        ship's mass before it when known. A jump from before the ship's
        model was reset (ts < since) is not learned. True when learnt."""
        try:
            d, u = float(dist_ly or 0.0), float(used_t or 0.0)
            m = float(mass_t) if mass_t else None
        except (TypeError, ValueError):
            return False
        cut = self.since.get(self.ship)
        if cut is not None and ts is not None and ts < cut:
            return False
        if d > 0.1 and u > 0.0:
            self.jumps.append((d, u, m) if m else (d, u))
            seen = self._drive_seen.get(self.ship)
            if seen is not None:
                seen[1] += 1
            del self.jumps[:-60]
            self.book.jump(d, u, m, ts)
            return True
        return False

    def reset(self, ts: float) -> None:
        """Forget what the current ship has learnt; jumps before ts stay
        unlearnt when the journals are read again (keep `since`)."""
        self.since[self.ship] = float(ts)
        self.jumps = []

    # -- the fitted curve ---------------------------------------------------
    def _points(self) -> Tuple[List[Tuple[float, float]], bool]:
        """(x, used) for the fit: x = dist * mass when at least MIN_FIT jumps
        carry a mass, else dist alone. True when it is the mass."""
        massed = [(j[0] * j[2], j[1]) for j in self.jumps
                  if len(j) > 2 and j[2] and j[0] > 0.5 and j[1] > 0.0]
        if len(massed) >= self.MIN_FIT:
            return massed, True
        return [(j[0], j[1]) for j in self.jumps if j[0] > 0.5 and j[1] > 0.0], False

    def _fit(self) -> Optional[Tuple[float, float]]:
        fit = self._fit_full()
        return (fit[0], fit[1]) if fit else None

    def _fit_full(self) -> Optional[Tuple[float, float, bool, float, int]]:
        """(a, b, with mass, rms scatter as a factor - 1, n), None below
        MIN_FIT jumps or for an implausible power."""
        pts, massed = self._points()
        if len(pts) < self.MIN_FIT:
            return None
        xs = [math.log(x) for x, _ in pts]
        ys = [math.log(u) for _, u in pts]
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        den = sum((x - mx) ** 2 for x in xs)
        if den < 1e-9:
            return None
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
        if not (1.5 <= b <= 4.0):        # implausible fit, fall back
            return None
        a = my - b * mx
        rms = math.sqrt(sum((y - a - b * x) ** 2 for x, y in zip(xs, ys)) / n)
        return (math.exp(a), b, massed, math.exp(rms) - 1.0, n)

    def prior_power(self) -> float:
        """The power without a fit: from the FSD, else FALLBACK_POWER."""
        return fsd_power(self.fsd) or self.FALLBACK_POWER

    def _set_drive(self, drive: Any) -> None:
        """The Loadout's drive; another drive (a swap, a new booster, other
        engineering) is judged only on the jumps made with it - the older
        ones of the same ship would condemn it (06.12.2026 replay)."""
        self.drive = drive
        sig = drive.signature() if drive is not None else None
        seen = self._drive_seen.get(self.ship)
        if seen is None or seen[0] != sig:
            self._drive_seen[self.ship] = [sig, 0]

    def set_drive(self, drive: Any, jumps_since: Optional[int] = None) -> None:
        """The drive's formula from outside (the FIS, which keeps the Loadout
        and counts the jumps made with this drive)."""
        self._set_drive(drive)
        if jumps_since is not None:
            self._drive_seen[self.ship][1] = max(0, int(jumps_since))

    def _drive_jumps(self) -> List[Any]:
        """This ship's jumps since it got this drive (the last 20 at most)."""
        k = min(20, (self._drive_seen.get(self.ship) or [None, 0])[1])
        return self.jumps[-k:] if k else []

    def _formula(self) -> Any:
        """The drive's fsdmodel.Drive: the Loadout's, or for a drive without
        engineering the one calibrated on its own jumps (None before two)."""
        d = self.drive
        if d is None or not hasattr(d, "calibrate"):
            return d
        js = self._drive_jumps()
        key = (d.signature(), len(js), tuple(js[-1]) if js else None)
        if self._cal[0] != key:
            self._cal = (key, d.calibrate(js))
        return self._cal[1]

    def _drive_fit(self) -> Tuple[float, int]:
        """(median miss as a share, n) of the drive's formula on this ship's
        jumps since it got this drive (the last 20 at most) with a mass;
        (0.0, 0) without any."""
        errs = []
        dm = self._formula()
        for j in (self._drive_jumps() if dm is not None else []):
            if len(j) > 2 and j[2] and j[1] > 0.5:
                f = dm.fuel(j[0], j[2])
                if f:
                    errs.append(abs(f - j[1]) / j[1])
        errs.sort()
        return (errs[len(errs) // 2] if errs else 0.0), len(errs)

    def drive_model(self) -> Any:
        """5.3: the drive's own formula (fsdmodel.Drive) while it prices this
        ship's jumps within DRIVE_TOL, else None (the learnt curve)."""
        dm = self._formula()
        if dm is None:
            return None
        return dm if self._drive_fit()[0] <= self.DRIVE_TOL else None

    def calibration(self) -> Dict[str, Any]:
        """CAL1 (5.3, user 11.12.2026): do the fuel figures stand on
        assumptions? {"state": "assumed" | "calibrated", "k" of "need"
        jumps, "since": journal time of the jump that calibrated this ship +
        drive} - see CalibrationBook. For the overlay and the FIS alike."""
        return self.book.state()

    def calibration_key(self) -> Optional[str]:
        """The current calibration key K (cal_key), None before a Loadout."""
        return self.book.key

    def learned(self) -> Dict[str, Any]:
        """What the model stands on, for the panel and the FIS: source
        ("drive", "fit", "prior" or "none"), power, mass in the curve,
        scatter in %, and n, the jumps it learnt from (or was checked on)."""
        dm = self.drive_model()
        if dm is not None:
            miss, n = self._drive_fit()
            return {"source": "drive", "power": dm.power, "mass": True,
                    "spread_pct": round(100.0 * miss, 1) if n else None, "n": n, "drive": dm.label(),
                    "drive_class": dm.label(booster=False), "boost_ly": dm.boost,
                    "calibrated": dm.calibrated}
        f = self._fit_full()
        if f is not None:
            return {"source": "fit", "power": round(f[1], 3), "mass": f[2],
                    "spread_pct": round(100.0 * f[3], 1), "n": f[4]}
        return {"source": "prior" if self.jumps else "none", "power": self.prior_power(),
                "mass": False, "spread_pct": None, "n": len(self.jumps)}

    def cost_of(self, dist_ly: float, mass_t: Optional[float] = None) -> Optional[float]:
        """Fuel for one jump of that length, in tonnes, at mass_t (default:
        the mass now)."""
        m = mass_t or self.mass_now
        dm = self.drive_model()
        if dm is not None and m:
            return dm.fuel(dist_ly, m)
        f = self._fit_full()
        if f is None:
            return self._cost_prior(dist_ly, m)
        a, b, massed = f[0], f[1], f[2]
        if not massed:
            return a * (dist_ly ** b)
        if not m:
            ms = [j[2] for j in self.jumps if len(j) > 2 and j[2]]
            m = sum(ms) / len(ms)
        return a * ((dist_ly * m) ** b)

    def _cost_prior(self, dist_ly: float, mass_t: Optional[float]) -> Optional[float]:
        """Below MIN_FIT jumps: the last jump scaled by the prior power, with
        the mass when both are known."""
        pts = [j for j in self.jumps if j[0] > 0.5 and j[1] > 0.0]
        if not pts:
            return None
        last = pts[-1]
        p = self.prior_power()
        if len(last) > 2 and last[2] and mass_t:
            return last[1] * ((dist_ly * mass_t) / (last[0] * last[2])) ** p
        return last[1] * (dist_ly / last[0]) ** p

    def jumps_at(self, dist_ly: float) -> Optional[int]:
        """How many jumps of dist_ly the fuel in the tank lasts, or None
        without data."""
        c = self.cost_of(dist_ly)
        if not c or c <= 0 or self.level <= 0:
            return None
        return int(self.level / c)

    @property
    def typical_jump(self) -> float:
        """The distance actually being flown lately."""
        pts = [j[0] for j in self.jumps[-15:]]
        return (sum(pts) / len(pts)) if pts else (self.max_jump or 0.0)

    def _drive_max(self) -> Optional[float]:
        """The most fuel one jump burns, in tonnes, or None without the
        unladen mass. MaxJumpRange is quoted for the ship without cargo and
        with just the fuel of that jump: the curve there - and at least what
        the ship's dearest jump has used (a guardian FSD booster's fixed
        light years bend the curve: a Panther Mk II used 14.4 t where the
        fit said 9.5, 06.12.2026)."""
        dm = self.drive_model()
        if dm is not None:
            return dm.max_fuel
        if self.unladen <= 0 or not self.max_jump:
            return None
        seen = max((j[1] for j in self.jumps if len(j) > 1 and j[1] > 0), default=0.0)
        c = seen
        for _ in range(4):           # the fuel is part of the mass: a few rounds settle it
            nxt = self.cost_of(self.max_jump, self.unladen + c)
            if not nxt:
                break
            c = nxt
        top = max(seen, c)
        return top if top > 0 else None

    @property
    def full_jump_cost(self) -> Optional[float]:
        """Fuel of the longest jump the ship can make now, in tonnes, or None.
        The longest jump is the one that burns the drive's maximum, laden or
        empty - laden it is shorter than MaxJumpRange (06.12.2026: 120 of
        128 t after a trade hop read '3 jumps left'). The curve alone is not
        trusted for it: after a laden run it put an empty 42 ly jump at
        10.1 t, 14.4 real, and read 10 jumps for 7 (LOGCHECK 06.12.). Without
        an unladen mass (old data) the curve at MaxJumpRange, as up to 5.3."""
        cap = self._drive_max()
        if cap:
            return cap
        return self.cost_of(self.max_jump) if self.max_jump else None

    @property
    def full_jump(self) -> float:
        """The longest jump now, in light years: MaxJumpRange, or shorter
        where the mass makes that jump dearer than the drive's maximum."""
        top = float(self.max_jump or 0.0)
        c = self.cost_of(top) if top > 0 else None
        full = self.full_jump_cost
        if not c or not full or c <= full:
            return top
        lo, hi = 0.0, top
        for _ in range(30):
            mid = (lo + hi) / 2.0
            cm = self.cost_of(mid)
            if cm is not None and cm <= full:
                lo = mid
            else:
                hi = mid
        return lo

    @property
    def reach(self) -> float:
        """The range to tell what one jump reaches now: full_jump with the 2 %
        the curve may miss, never more than MaxJumpRange. (22.12.2026: NEXT
        HOP named 40 of 54 hops beyond a laden ship's 18 ly, "within 28.7".)"""
        top = float(self.max_jump or 0.0)
        return min(top, self.full_jump * 1.02) if top else 0.0

    @property
    def jumps_left(self) -> Optional[int]:
        """Worst case: jumping at the longest range the ship has now."""
        c = self.full_jump_cost
        if not c or c <= 0 or self.level <= 0:
            return None
        return int(self.level / c)

    @property
    def topped(self) -> bool:
        """The tank misses less than one full-range jump: it cannot be low,
        there is nothing to refuel (22.12.2026: a Type-11's 32 t tank holds
        five such jumps - 30.8 t read "fuel low" on every page)."""
        c = self.full_jump_cost
        return bool(c and self.capacity > 0 and self.level > self.capacity - c)

    @property
    def range_left(self) -> Optional[float]:
        """Light years the tank lasts at the longest jump, or None."""
        j = self.jumps_left
        return (j * self.full_jump) if (j is not None and self.max_jump) else None

    @property
    def pct(self) -> float:
        """Fuel in the tank, in percent of its capacity."""
        return (100.0 * self.level / self.capacity) if self.capacity else 0.0

    @property
    def samples(self) -> int:
        """How many jumps the fuel model has learnt from."""
        return len(self.jumps)

    def summary(self) -> str:
        """One line for the panel: fuel, jumps and range left."""
        if self.capacity <= 0:
            return "fuel: unknown"
        if self.level <= 0:
            bits = ["fuel ?/%.0ft (level not read yet)" % self.capacity]      # NS7: after a ship swap
        else:
            bits = ["fuel %.0f/%.0ft (%.0f%%)" % (self.level, self.capacity, self.pct)]
        if self.scoop is False:
            bits.append("no fuel scoop")
        jmax = self.jumps_left
        if jmax is None:
            bits.append("no jump data yet")
            return " | ".join(bits)
        full = self.full_jump
        bits.append("%d jumps at max %.0f ly" % (jmax, full))
        typ = self.typical_jump
        if typ > 0.5 and abs(typ - full) > 2.0:
            jt = self.jumps_at(typ)
            if jt is not None:
                bits.append("%d at your usual %.0f ly" % (jt, typ))
        lm = self.learned()
        if lm["source"] == "drive":
            bits.append("drive formula %s%s, %.1f t a jump at most (checked on %d jumps%s)"
                        % (lm["drive"], " from its own jumps" if lm["calibrated"] else "",
                           self.drive_model().max_fuel, lm["n"],
                           "" if lm["spread_pct"] is None else ", ±%.1f%%" % lm["spread_pct"]))
        elif lm["source"] == "fit":
            bits.append("burn ~%s^%.2f, ±%.1f%% (learned from %d jumps)"
                        % ("(dist*mass)" if lm["mass"] else "dist", lm["power"], lm["spread_pct"], lm["n"]))
        else:
            bits.append("burn ~dist^%.2f from the FSD (%d of %d jumps to learn)"
                        % (lm["power"], lm["n"], self.MIN_FIT))
        return " | ".join(bits)

    def warning(self, ahead: Optional[bool] = None) -> Optional[str]:
        """A short warning when fuel is getting tight, otherwise None; with
        a ship no LoadGame or Loadout confirmed yet (S2) it is marked.
        KOMFORT: `ahead` - the answer of fuelguard.scoop_ahead_now() at this
        moment (never kept): True softens the low warning's text."""
        text = self._warning(ahead)
        if text and self.unconfirmed:
            return "? %s (ship unconfirmed)" % text
        return text

    def _warning(self, ahead: Optional[bool] = None) -> Optional[str]:
        j = self.jumps_left
        if j is None:
            return None
        if j <= 2:
            if self.scoop is False:
                return "FUEL CRITICAL - %d full-range jumps left, no fuel scoop: dock now" % j
            return "FUEL CRITICAL - %d full-range jumps left, scoop now" % j
        if j <= 5 and not self.topped:
            if self.scoop is False:
                return "fuel low - %d full-range jumps left, no fuel scoop: refuel at a station or carrier" % j
            if self.scoop is True and ahead is True and not self.unconfirmed:   # fuelsafe.calm
                return "fuel low - %d full-range jumps left, scoop star ahead" % j
            return "fuel low - %d full-range jumps left, find a KGBFOAM star" % j
        return None


def scoop_fitted(loadout: Any) -> Optional[bool]:
    """NS1: whether a Loadout carries a fuel scoop (int_fuelscoop_*), None
    when it lists no modules."""
    mods = loadout.get("Modules") if isinstance(loadout, dict) else None
    if not isinstance(mods, list) or not mods:
        return None
    return any(str(m.get("Item") or "").lower().startswith("int_fuelscoop") for m in mods if isinstance(m, dict))


def is_scoopable(star_type: Optional[str]) -> bool:
    """True for the star classes a fuel scoop works at (KGBFOAM), giants
    and supergiants of them included ("M_RedGiant", "B_BlueWhiteSuperGiant").
    5.2.0 (SG2): the first letter alone is not enough - "AeBe" (Herbig) and
    "MS" are not main-sequence A or M stars and cannot be scooped."""
    s = str(star_type or "").strip()
    if not s:
        return False
    head = s.split("_", 1)[0]
    return len(head) == 1 and head.upper() in SCOOPABLE


# ---------------------------------------------------------------------------
# F1: where to scoop at the latest along a plotted route
# ---------------------------------------------------------------------------

SCOOP_RESERVE = 0.15     # at most this share of the tank is kept back ...
# ... and otherwise one jump in hand: the dearest jump of the route


def scoop_plan(fs: FuelState, hops: Sequence[Tuple[str, Optional[str], float]],
               here: Optional[Tuple[str, Optional[str]]] = None,
               reserve_frac: float = SCOOP_RESERVE) -> Optional[Dict[str, Any]]:
    """
    F1: along a plotted multi-jump route, the star at which you must scoop
    AT THE LATEST so you never run dry.

    hops: the jumps still to fly, in order - (system, star class, jump ly).
    here: (system, star class) where you are now; a scoopable star here is
    a refuel point before the first jump.

    The fuel per jump comes from the commander's own fitted curve
    (FuelState.cost_of), the start from the current tank. A scoopable star
    (KGBFOAM) is a refuel point; scooping there is assumed to fill the tank.
    Walking the route, whenever the next jump would leave less than the
    reserve (fuel for the dearest jump of the route, at most SCOOP_RESERVE
    of the tank - one jump in hand for the model's error), the LAST refuel
    point passed since
    the last fill becomes a "scoop here at the latest" mark and the walk
    goes on from there with a full tank. No refuel point left -> stranded.

    Separately, every stretch between two refuel points (or to the end)
    that needs more than a full tank is a gap - no scooping can bridge it,
    the route has to be plotted differently.

    Returns None without a tank size or fuel model, else
      jumps, latest [{n, name, star_class}] (n = jumps flown when you are
      there, 0 = here), gaps [{from, to, need, cap}], stranded {n, name} or
      None (hard: not even the jump itself, else only the reserve), arrive
      (t left at the end with the marked stops), ok (no stop
      needed at all), reserve (t).
    """
    cap = float(fs.capacity or 0.0)
    if cap <= 0 or not hops:
        return None
    costs: List[float] = []
    for _name, _cls, d in hops:
        c = fs.cost_of(float(d or 0.0)) if d else 0.0
        if c is None:
            return None
        costs.append(max(0.0, c))
    n = len(hops)
    reserve = min(cap * reserve_frac, max(costs))
    names = [here[0] if here else None] + [h[0] for h in hops]
    classes = [here[1] if here else None] + [h[1] for h in hops]
    scoop = getattr(fs, "scoop", None) is not False
    # refuel possible at position p (NS1: never without a scoop)
    point = [scoop and is_scoopable(c) for c in classes]

    latest: List[Dict[str, Any]] = []
    stranded = None
    lvl = min(float(fs.level or 0.0), cap)
    last = 0 if point[0] else None                  # latest refuel point since the last fill
    used_at = -1
    i = 0
    while i < n:
        if lvl - costs[i] < reserve:
            if last is None or last == used_at:
                stranded = {"n": i + 1, "name": names[i + 1], "hard": lvl < costs[i]}
                break
            latest.append({"n": last, "name": names[last], "star_class": classes[last]})
            used_at = last
            lvl = cap - sum(costs[last:i])
            if lvl - costs[i] < reserve:
                stranded = {"n": i + 1, "name": names[i + 1], "hard": lvl < costs[i]}
                break
        lvl -= costs[i]
        i += 1
        if point[i]:
            last = i
    gaps = []
    marks = [p for p in range(n + 1) if point[p]]
    for a, b in zip(marks, marks[1:] + [n]):
        need = sum(costs[a:b])
        if b > a and need > cap:
            gaps.append({"from": a + 1, "to": b, "need": round(need, 1), "cap": round(cap, 1)})
    return {"jumps": n, "latest": latest, "gaps": gaps, "stranded": stranded,
            "arrive": None if stranded else round(max(0.0, lvl), 1),
            "ok": not latest and stranded is None, "reserve": round(reserve, 1), "scoop": scoop}


def scoop_line(plan: Optional[Dict[str, Any]]) -> Optional[Tuple[str, str]]:
    """One overlay line for the plan: (text, level 'ok' | 'warn' | 'alert')."""
    if not plan:
        return None
    if plan["stranded"]:
        s = plan["stranded"]
        how = "plot via scoop stars" if plan.get("scoop", True) else "no scoop: dock to refuel first"
        return ("FUEL %s by jump %d - %s" % ("OUT" if s.get("hard") else "LOW", s["n"], how), "alert")
    if plan["gaps"]:
        g = plan["gaps"][0]
        return ("NO SCOOP STAR jumps %d-%d: %.0f t > tank" % (g["from"], g["to"], g["need"]), "alert")
    if plan["latest"]:
        m = plan["latest"][0]
        where = "here" if m["n"] == 0 else "jump %d/%d" % (m["n"], plan["jumps"])
        more = " (+%d)" % (len(plan["latest"]) - 1) if len(plan["latest"]) > 1 else ""
        return ("SCOOP at the latest %s %s%s" % (where, m["star_class"] or "", more), "warn")
    return ("FUEL OK for %d jumps (~%.0f t left)" % (plan["jumps"], plan["arrive"] or 0), "ok")


# ---------------------------------------------------------------------------
# Rings and tritium
# ---------------------------------------------------------------------------

def ring_summary(rings: Sequence[dict]) -> Dict[str, int]:
    """Count ring classes as written in a Scan event."""
    out: Dict[str, int] = {}
    for r in rings or []:
        cls = r.get("RingClass")
        if cls:
            out[cls] = out.get(cls, 0) + 1
    return out


def tritium_systems(db, center: Sequence[float], radius: float
                    ) -> List[Dict[str, object]]:
    """
    Systems inside the sphere with an icy ring - the carrier can refuel there.

    Ring mass is carried through because a bigger ring means a longer usable
    seam, which matters if the carrier is going to sit there a while.
    """
    out: List[Dict[str, object]] = []
    for row in db.sphere(center, radius):
        if not row["id64"]:
            continue
        icy = 0
        mass = 0.0
        for b in db.bodies_of(row["id64"]):
            try:
                if (b["ring_classes"] or "").find(RING_TRITIUM) >= 0:
                    icy += 1
                    mass += float(b["ring_mass"] or 0.0)
            except (KeyError, IndexError, TypeError):
                continue
        if icy:
            out.append({
                "name": row["name"],
                "id64": row["id64"],
                "pos": (row["x"], row["y"], row["z"]),
                "icy_rings": icy,
                "ring_mass": mass,
                "dist": math.dist((row["x"], row["y"], row["z"]), tuple(center)),
            })
    out.sort(key=lambda d: -d["ring_mass"])
    return out


# ---------------------------------------------------------------------------
# Carrier staging
# ---------------------------------------------------------------------------

def score_staging(db, candidate: Sequence[float], radius: float,
                  has_tritium: bool, known_here: int, unexplored: int,
                  exclude_id: Optional[int] = None) -> Dict[str, object]:
    """
    Rate one candidate position for the next sphere.

    Three things matter and they pull against each other:

      * overlap with what is already surveyed - wasted effort
      * unexplored volume - the reason to go at all
      * tritium on site - without it the carrier is stranded

    Tritium is treated as a hard gate rather than a weighting, because a
    staging point you cannot refuel at is not a staging point.
    """
    ov = db.sphere_overlap(candidate, radius, exclude_id=exclude_id)
    fresh = max(0.0, 100.0 - ov["volume_pct"]) / 100.0
    virgin = (unexplored / max(1, known_here + unexplored))
    score = 0.0 if not has_tritium else (2.0 * fresh + 1.5 * virgin)
    return {
        "pos": tuple(candidate),
        "score": score,
        "overlap_pct": ov["volume_pct"],
        "visited_here": ov["visited"],
        "known_here": ov["known"],
        "unexplored": unexplored,
        "has_tritium": has_tritium,
    }


def best_staging(db, planner, current: Sequence[float], radius: float,
                 masscodes: Sequence[int], max_hops: float = 0.0,
                 limit: int = 6) -> List[Dict[str, object]]:
    """
    Propose the next carrier position.

    Candidates are the tritium systems we already know about, taken from a
    search volume three spheres wide - far enough to leave the current ground
    behind, near enough that the carrier can get there. Each is scored, and
    only those with tritium survive.

    Deliberately conservative: it only ever proposes somewhere we have already
    seen an icy ring with our own eyes. Guessing at unvisited systems would
    risk sending the carrier somewhere it cannot refuel.
    """
    search_r = max(radius * 3.0, 150.0)
    if max_hops:
        search_r = min(search_r, max_hops)
    cands = tritium_systems(db, current, search_r)
    out: List[Dict[str, object]] = []
    for c in cands:
        if c["dist"] < radius * 0.75:
            continue            # too close, it would just repeat this sphere
        plan = planner.build(c["pos"], radius, masscodes=masscodes,
                             probe_depth=0, include_empty=False,
                             include_tasks=False)
        res = score_staging(db, c["pos"], radius, True,
                            plan["known"], plan["boxel_unexplored"])
        res["name"] = c["name"]
        res["dist"] = c["dist"]
        res["icy_rings"] = c["icy_rings"]
        res["ring_mass"] = c["ring_mass"]
        out.append(res)
    out.sort(key=lambda d: -d["score"])
    return out[:limit]


def staging_lines(rows: Sequence[Dict[str, object]]) -> List[str]:
    """The best carrier positions with tritium on site as text lines, or a hint
    when none is known yet."""
    if not rows:
        return ["no tritium system known far enough out yet - "
                "scan icy rings as you go"]
    out = ["next carrier position (tritium on site):"]
    for r in rows:
        out.append("  %-26s %6.0f ly | %d icy ring%s | overlap %3.0f%% | "
                   "%d boxels unexplored | score %.2f"
                   % (str(r["name"])[:26], r["dist"], r["icy_rings"],
                      "" if r["icy_rings"] == 1 else "s", r["overlap_pct"],
                      r["unexplored"], r["score"]))
    return out
