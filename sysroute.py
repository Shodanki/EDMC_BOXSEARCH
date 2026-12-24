# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
sysroute.py - in-system route planning for SHBOXSEARCH v4
=========================================================
After arriving in a system, in which order should the bodies be flown?

Data basis
----------
Every `Scan` event carries a full set of Kepler elements:

    SemiMajorAxis, Eccentricity, OrbitalInclination, Periapsis,
    AscendingNode, MeanAnomaly, OrbitalPeriod, Parents, DistanceFromArrivalLS

Measured on real journals: all seven orbital elements present in 100% of scans,
Parents and DistanceFromArrivalLS in 98% (the exception is the primary star,
which sits at the origin anyway). That is enough to place every body in real
3D space rather than sorting by radial distance alone - two moons can both sit
at "1090 LS" and still be nowhere near each other.

Positions are resolved recursively through the Parents chain, so a moon is
placed relative to its planet and the planet relative to its star.

Each level has its own frame (5.0, K1): the angles of an orbit are measured
in the orbital frame of its parent, not in one frame shared by the whole
system. The frame of an orbit is

    B = B(parent) * Rz(-AscendingNode) * Rx(Inclination) * Rz(-Periapsis)

and the body sits at B * (x, y, 0), its place in its own orbital plane.
The children of a body (moons) orbit in its equator, not in its orbital
plane: their frame is B * Rx(AxialTilt) of the parent (K2).
The planets around a pair of stars (children of a star barycentre that
carry no star) orbit in the plane of the pair, measured from the periapsis
of its first star (the lower BodyID): their frame is turned by that star's
Rz(-AscendingNode) * Rx(Inclination) * Rz(-Periapsis) (KR1).
Measured against the game's DistanceFromArrivalLS on 1,989 bodies of the
developer's journals, this puts 96 % of all bodies within 1 % of their own
orbit (one shared frame up to 4.12: 40 %), the planets of a companion star
100 % (1 %), the moons 97 % (2 %), the planets around a star pair that
orbits another barycentre 97 % (before KR1: 15 %). See
tests/kepler_reality.py.

Cost model
----------
Supercruise time is dominated by acceleration and deceleration, not by cruise
speed, so it is strongly non-linear. The model here is

    t = ENTRY + k * sqrt(distance_ls)

with a hard floor, plus a fixed cost per drop-out. It is calibrated against
clean SupercruiseEntry -> SupercruiseExit segments from the commander's own
journals (see calibrate_from_journal), and falls back to defaults otherwise.

Honest limitation: absolute times are estimates. Measurements taken from real
journals scatter by more than a factor of five for the same distance, because
scanning, mapping and landing time is mixed in. The ORDER of targets, however,
barely depends on the exact constants - it depends on the geometry, which is
exact. Treat the minutes as a rough budget, not a promise.

Standard library only.
"""

from __future__ import annotations

import math
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = ["Body", "Stop", "SystemRoute", "plan_route", "DEFAULT_MODEL",
           "CostModel", "group_label", "is_moon", "bodies_from_rows",
           "calibrate_from_journal", "shorten", "resolve_positions",
           "orbit_basis", "orbit_points", "equator_pole", "kepler_check",
           "check_summary", "CHECK_BAR", "TRUST_BAR", "orbit_recheck", "RECHECK_GAP"]

LS_PER_METRE = 1.0 / 299792458.0

# SK1 (5.0): the Kepler watch. A body lies right when the model puts it
# within 1 % of its own orbit of the game's DistanceFromArrivalLS, at the
# time of its scan (the bar of tests/kepler_reality.py). Off by more than
# 5 % of that distance, the model has failed for the body and the game's
# figure wins.
CHECK_BAR = 0.01
ARRIVAL_STEPS = 4           # DistanceFromArrivalLS is a 32-bit number: so many of its steps are no error
TRUST_BAR = 0.05

# Bodies worth a detailed surface scan
VALUABLE = {
    "Earthlike body", "Water world", "Ammonia world",
    "High metal content body", "Metal rich body",
}


class CostModel:
    """
    What a stop actually costs, in seconds.

    Two parts, because they behave completely differently:

    * TRAVEL - supercruise, dominated by acceleration, so entry + k * d**power
      (0.5 for the defaults, LEG_POWER once fitted on the own legs).
    * WORK - what you do once you arrive. A drive-by scan is seconds; a
      detailed surface scan is a couple of minutes; taking three biological
      samples is the better part of ten.

    Every constant can be measured from the commander's own journals rather
    than guessed, and each carries the sample count that backs it, so the
    panel can say how much the estimate is worth.
    """

    def __init__(self, entry: float = 40.0, k: float = 11.0,
                 dropout: float = 25.0, floor: float = 15.0,
                 samples: int = 0, dss: float = 150.0, bio: float = 205.0,
                 approach: float = 45.0, work_samples: int = 0, power: float = 0.5):
        self.entry = entry            # spin-up before the ship really moves
        self.k = k                    # seconds per (light second ** power)
        self.power = power
        self.dropout = dropout        # cost of dropping out at the target
        self.floor = floor            # nothing is ever faster than this
        self.samples = samples        # measurements behind the travel model
        self.dss = dss                # one detailed surface scan
        self.bio = bio                # one biological sample, log to analyse
        self.approach = approach      # lining up and dropping to a body
        self.work_samples = work_samples

    def travel(self, distance_ls: float) -> float:
        """Supercruise seconds for a leg: entry time plus k * distance**power,
        at least floor."""
        if distance_ls <= 0.05:
            return self.floor
        return max(self.floor, self.entry + self.k * distance_ls ** self.power)

    def hop(self, distance_ls: float) -> float:
        """Seconds for a leg including the drop out of supercruise."""
        return self.travel(distance_ls) + self.dropout

    def work(self, body: "Body") -> float:
        """Time on station at one body, from what it still needs."""
        t = 0.0
        if body.wants_dss:
            t += self.dss + self.approach
        if body.wants_bio:
            outstanding = max(1, body.sig_bio - body.organics)
            t += self.bio * outstanding + self.approach
        return t

    def as_dict(self) -> Dict[str, float]:
        """The calibrated values, rounded - for the log and the route window."""
        return {"entry": round(self.entry, 1), "k": round(self.k, 2), "power": self.power,
                "dropout": self.dropout, "floor": self.floor,
                "travel_samples": self.samples,
                "dss": round(self.dss), "bio": round(self.bio),
                "approach": round(self.approach),
                "work_samples": self.work_samples}


DEFAULT_MODEL = CostModel()


# ---------------------------------------------------------------------------
# Kepler
# ---------------------------------------------------------------------------

def _kepler_E(M: float, e: float, iters: int = 12) -> float:
    """Solve M = E - e sin E by Newton iteration."""
    E = M if e < 0.8 else math.pi
    for _ in range(iters):
        d = E - e * math.sin(E) - M
        denom = 1.0 - e * math.cos(E)
        if abs(denom) < 1e-12:
            break
        step = d / denom
        E -= step
        if abs(step) < 1e-12:
            break
    return E


def orbital_position(sma_m: float, ecc: float, inc_deg: float,
                     peri_deg: float, node_deg: float, mean_anom_deg: float,
                     period_s: Optional[float] = None,
                     seconds_since: float = 0.0) -> Tuple[float, float, float]:
    """
    Position relative to the parent, in light seconds.

    Angles are degrees as written by the journal. seconds_since advances the
    body along its orbit from the epoch of the scan; for planning within one
    session it is normally left at zero, because orbital periods run from days
    to years.
    """
    if not sma_m:
        return (0.0, 0.0, 0.0)
    e = max(0.0, min(0.999, ecc or 0.0))
    M = math.radians(mean_anom_deg or 0.0)
    if period_s and seconds_since:
        M += 2.0 * math.pi * (seconds_since / period_s)
    M = math.fmod(M, 2.0 * math.pi)

    E = _kepler_E(M, e)
    # position in the orbital plane
    xv = sma_m * (math.cos(E) - e)
    yv = sma_m * (math.sqrt(max(0.0, 1.0 - e * e)) * math.sin(E))

    w = math.radians(peri_deg or 0.0)
    node = math.radians(node_deg or 0.0)
    i = math.radians(inc_deg or 0.0)
    cw, sw = math.cos(w), math.sin(w)
    cO, sO = math.cos(node), math.sin(node)
    ci, si = math.cos(i), math.sin(i)

    x = (cw * cO - sw * ci * sO) * xv + (-sw * cO - cw * ci * sO) * yv
    y = (cw * sO + sw * ci * cO) * xv + (-sw * sO + cw * ci * cO) * yv
    z = (sw * si) * xv + (cw * si) * yv
    return (x * LS_PER_METRE, y * LS_PER_METRE, z * LS_PER_METRE)


Matrix = Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]
IDENTITY: Matrix = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _mat_mul(a: Matrix, b: Matrix) -> Matrix:
    rows = []
    for i in range(3):
        rows.append(tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] for j in range(3)))
    return (rows[0], rows[1], rows[2])  # type: ignore[return-value]


def _mat_vec(m: Matrix, v: Sequence[float]) -> Tuple[float, float, float]:
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


def _rot_z(deg: float) -> Matrix:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def _rot_x(deg: float) -> Matrix:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def orbit_basis(inc_deg: float, peri_deg: float, node_deg: float,
                parent: Matrix = IDENTITY) -> Matrix:
    """
    The frame of one orbit, chained onto the frame of its parent (5.0, K1).

    The game measures the angles of an orbit in the orbital frame of the
    parent body: parent * Rz(-node) * Rx(inc) * Rz(-periapsis). For a flat
    orbit of a planet of the arrival star this is the same distance as
    before; for moons and for the planets of a companion star it is what
    puts them where DistanceFromArrivalLS says (tests/kepler_reality.py).
    """
    m = _mat_mul(parent, _rot_z(-(node_deg or 0.0)))
    m = _mat_mul(m, _rot_x(inc_deg or 0.0))
    return _mat_mul(m, _rot_z(-(peri_deg or 0.0)))


def _plane_point(sma_m: float, ecc: float, mean_anom_deg: float,
                 period_s: Optional[float] = None, seconds_since: float = 0.0) -> Tuple[float, float, float]:
    """Place on the orbit in its own plane (periapsis on +x), in LS."""
    return orbital_position(sma_m, ecc, 0.0, 0.0, 0.0, mean_anom_deg, period_s, seconds_since)


# ---------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------

def _tristate(v) -> Optional[bool]:
    """Journal/DB flag to True, False or None (not reported)."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        return v.strip().lower() not in ("0", "false", "no")
    return bool(v)


class Body:
    """One body of a system, placed in 3D space."""

    __slots__ = ("body_id", "name", "short", "kind", "planet_class", "terraform",
                 "landable", "arrival_ls", "parent_id", "pos", "rel",
                 "scanned", "mapped", "was_discovered", "was_mapped",
                 "sig_bio", "sig_geo", "organics", "rings", "bio_hint",
                 "orbit", "basis", "tilt", "check", "trusted")

    def __init__(self, body_id: int, name: str, **kw):
        self.body_id = body_id
        self.name = name or ""
        self.short = self.name
        self.kind = kw.get("kind") or "Other"
        self.planet_class = kw.get("planet_class")
        self.terraform = kw.get("terraform")
        self.landable = bool(kw.get("landable"))
        self.arrival_ls = float(kw.get("arrival_ls") or 0.0)
        self.parent_id = kw.get("parent_id")
        self.rel = kw.get("rel") or (0.0, 0.0, 0.0)
        # orbital elements (sma, ecc, inc, peri, node, mean_anom, period,
        # seconds since the scan); with them resolve_positions places the
        # body in its parent's frame and sets rel and basis (5.0, K1)
        self.orbit: Optional[Tuple[float, ...]] = kw.get("orbit")
        self.basis: Optional[Matrix] = None
        # AxialTilt in radians as the journal writes it: the equator its
        # moons orbit in is tilted against its own orbit by this (5.0, K2)
        self.tilt = float(kw.get("tilt") or 0.0)
        self.pos: Optional[Tuple[float, float, float]] = None
        # SK1: (error in parts of the own orbit, error in parts of the
        # arrival distance) at the time of the scan; None = not checkable
        self.check: Optional[Tuple[float, float]] = None
        self.trusted = False            # placed by the game's figure (SK1)
        self.scanned = bool(kw.get("scanned"))
        self.mapped = bool(kw.get("mapped"))
        # True / False / None (unknown). SQLite hands these over as 1 / 0 /
        # NULL; up to 4.2.0 the 0 was kept as an int, so every
        # `is False` test below failed and the filters "not discovered by
        # anyone yet" and "not surface-scanned by anyone yet" and the label
        # "first" never matched a single body.
        self.was_discovered = _tristate(kw.get("was_discovered"))
        self.was_mapped = _tristate(kw.get("was_mapped"))
        self.sig_bio = int(kw.get("sig_bio") or 0)
        self.sig_geo = int(kw.get("sig_geo") or 0)
        self.organics = int(kw.get("organics") or 0)
        self.rings = bool(kw.get("rings"))
        # genera expected or known (biopredict.BioModel.hint), set by load.py
        self.bio_hint = kw.get("bio_hint") or ""

    # -- what is still to do here ------------------------------------------
    @property
    def wants_dss(self) -> bool:
        """True for an unmapped planet worth mapping: bio signals, a valuable
        class or terraformable."""
        if self.mapped or self.kind != "Planet":
            return False
        return (self.sig_bio > 0
                or self.planet_class in VALUABLE
                or (self.terraform or "") == "Terraformable")

    @property
    def wants_bio(self) -> bool:
        """True while bio signals are left that no species analysis covers."""
        return self.sig_bio > 0 and self.organics < self.sig_bio

    @property
    def has_work(self) -> bool:
        """True when the body wants a DSS or bio work."""
        return self.wants_dss or self.wants_bio

    def work_label(self) -> str:
        """What is to do on the body, short: DSS, bio count, first discovery,
        a valuable class or terraformable."""
        bits = []
        if self.wants_dss:
            bits.append("DSS")
        if self.wants_bio:
            bits.append("bio x%d" % self.sig_bio)
        if self.was_discovered is False:
            bits.append("first")
        if self.planet_class in VALUABLE:
            bits.append(self.planet_class or "")
        elif (self.terraform or "") == "Terraformable":
            bits.append("terraformable")
        return ", ".join(b for b in bits if b)

    def __repr__(self):  # pragma: no cover
        return "<Body %s %s>" % (self.body_id, self.name)


def _dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def resolve_positions(bodies: Dict[int, Body]) -> None:
    """
    Turn parent-relative orbits into absolute positions, recursively.

    Two things matter for correctness:

    * The origin is the ARRIVAL STAR, not the barycentre. In a binary system
      the star you drop out at orbits a barycentre that can sit thousands of
      light seconds away, so everything is shifted onto the arrival star at
      the end. Without that shift a binary system comes out wildly wrong.
    * If a body's parent is missing (partial scan data) it falls back to its
      arrival distance placed on one axis - crude, but it keeps such a body in
      the route instead of dropping it at the origin.
    """
    _resolve_orbits(bodies)
    _shift_to_arrival(bodies)
    _trust_arrival(bodies)


def _chain_orbit(b: Body, frame: Matrix) -> None:
    """rel and basis of a body in the frame of its parent (5.0, K1). A body
    without orbital elements (hand-built, a barycentre never scanned) keeps
    its rel and hands its parent's frame on."""
    if not b.orbit or not b.orbit[0]:
        b.basis = frame
        return
    sma, ecc, inc, peri, node, mean_anom, period, since = b.orbit
    b.basis = orbit_basis(inc, peri, node, frame)
    b.rel = _mat_vec(b.basis, _plane_point(sma, ecc, mean_anom, period, since))


def _child_frame(parent: Body) -> Matrix:
    """The frame the children of a body orbit in (5.0, K2): its orbital
    frame turned by its axial tilt, so moons lie in the planet's equator. A
    barycentre has no equator; a body without an orbit of its own (the main
    star) hands on the frame it got."""
    frame = parent.basis or IDENTITY
    if parent.tilt and parent.orbit and parent.orbit[0] and parent.kind != "BaryCentre":
        frame = _mat_mul(frame, _rot_x(math.degrees(parent.tilt)))
    return frame


def equator_pole(b: Body) -> Optional[Tuple[float, float, float]]:
    """
    The pole of a body's equator, a unit vector in the system frame: the
    plane its rings and moons lie in (5.0, K2). None before
    resolve_positions or for a body without an orbit of its own.
    """
    if b.basis is None or not b.orbit or not b.orbit[0]:
        return None
    f = _child_frame(b)
    return (f[0][2], f[1][2], f[2][2])


def _has_star(b: Body, kids: Dict[int, List[Body]], depth: int = 0) -> bool:
    """True for a star or a barycentre with a star below it."""
    if b.kind == "Star":
        return True
    if b.kind != "BaryCentre" or depth > 8:
        return False
    return any(_has_star(k, kids, depth + 1) for k in kids.get(b.body_id, ()))


def _is_pair(a: Body, b: Body) -> bool:
    """The two orbits of a pair around their barycentre: one plane, the
    periapses half a turn apart."""
    if not (a.orbit and a.orbit[0] and b.orbit and b.orbit[0]):
        return False
    inc, peri, node = a.orbit[2] or 0.0, a.orbit[3] or 0.0, a.orbit[4] or 0.0
    turn = (peri - (b.orbit[3] or 0.0)) % 360.0
    return (abs(inc - (b.orbit[2] or 0.0)) < 0.01 and abs(node - (b.orbit[4] or 0.0)) < 0.01
            and abs(turn - 180.0) < 0.1)


def _pair_turns(bodies: Dict[int, Body]) -> Dict[int, Matrix]:
    """
    KR1 (5.0): the extra turn of the children of a star pair that carry no
    star - planets and planet pairs around a barycentre of two stars.

    They orbit in the plane of the pair, measured from the periapsis of its
    first star (the lower BodyID): the frame of their parent turned by that
    star's Rz(-AscendingNode) * Rx(Inclination) * Rz(-Periapsis). Without
    it a planet around a star pair that orbits another barycentre missed
    the game's distance by a median of 25 % of its orbit (Synuefe MQ-M
    b40-0 ABCD 2: 392 LS). The parent may be missing (the root barycentre
    has no Scan); then only the signature of a pair counts.
    Returns {body_id of the child: turn}.
    """
    kids: Dict[int, List[Body]] = {}
    for b in bodies.values():
        if b.parent_id is not None:
            kids.setdefault(b.parent_id, []).append(b)
    out: Dict[int, Matrix] = {}
    for pid, children in kids.items():
        parent = bodies.get(pid)
        if parent is not None and parent.kind != "BaryCentre":
            continue
        stars = sorted((c for c in children if _has_star(c, kids)), key=lambda c: c.body_id)
        if len(stars) != 2 or not _is_pair(stars[0], stars[1]):
            continue
        _sma, _ecc, inc, peri, node = stars[0].orbit[:5]
        turn = orbit_basis(inc, peri, node)
        for c in children:
            if not _has_star(c, kids):
                out[c.body_id] = turn
    return out


def _resolve_orbits(bodies: Dict[int, Body],
                    turns: Optional[Dict[int, Matrix]] = None) -> None:
    """Absolute positions from parent-relative orbits, every orbit in the
    frame of its parent (a planet around a star pair also turned into the
    plane of the pair, KR1; `turns` from _pair_turns, computed here when
    None); a body without its parent sits at its arrival distance on one
    axis."""
    if turns is None:
        turns = _pair_turns(bodies)
    done: Dict[int, Tuple[float, float, float]] = {}

    def resolve(bid: int, depth: int = 0) -> Tuple[float, float, float]:
        if bid in done:
            return done[bid]
        b = bodies.get(bid)
        if b is None or depth > 8:
            return (0.0, 0.0, 0.0)
        done[bid] = (0.0, 0.0, 0.0)      # guard against orbital cycles
        frame = IDENTITY
        if b.parent_id is None or b.parent_id not in bodies:
            base = (0.0, 0.0, 0.0)
            if b.parent_id is not None and b.rel == (0.0, 0.0, 0.0):
                base = (b.arrival_ls, 0.0, 0.0)
        else:
            base = resolve(b.parent_id, depth + 1)
            frame = _child_frame(bodies[b.parent_id])
        if bid in turns:
            frame = _mat_mul(frame, turns[bid])
        _chain_orbit(b, frame)
        p = (base[0] + b.rel[0], base[1] + b.rel[1], base[2] + b.rel[2])
        done[bid] = p
        b.pos = p
        return p

    for bid in list(bodies):
        resolve(bid)

    for b in bodies.values():
        if b.pos is None:
            b.pos = (b.arrival_ls or 0.0, 0.0, 0.0)


def orbit_points(b: Body, centre: Sequence[float], n: int = 72) -> Optional[List[List[float]]]:
    """
    The orbit of a body as n + 1 points around `centre` (its parent's place),
    in the same chained frame as its position - call resolve_positions first.
    None for a body without orbital elements.
    """
    if not b.orbit or not b.orbit[0]:
        return None
    basis = b.basis or IDENTITY
    sma, ecc = b.orbit[0], b.orbit[1]
    pts = []
    for k in range(n + 1):
        x, y, z = _mat_vec(basis, _plane_point(sma, ecc, 360.0 * k / n))
        pts.append([centre[0] + x, centre[1] + y, centre[2] + z])
    return pts


def _anchor(bodies: Dict[int, Body]) -> Optional[Body]:
    """The arrival star: the lowest star at 0 LS, else the lowest body at 0 LS."""
    anchor = None
    for b in bodies.values():
        if b.arrival_ls is not None and b.arrival_ls <= 0.01 and b.kind == "Star":
            if anchor is None or b.body_id < anchor.body_id:
                anchor = b
    if anchor is None:
        for b in sorted(bodies.values(), key=lambda x: x.body_id):
            if b.arrival_ls is not None and b.arrival_ls <= 0.01:
                anchor = b
                break
    return anchor


def _shift_to_arrival(bodies: Dict[int, Body]) -> None:
    """--- shift the origin onto the arrival star."""
    anchor = _anchor(bodies)
    if anchor is not None and anchor.pos and anchor.pos != (0.0, 0.0, 0.0):
        ox, oy, oz = anchor.pos
        for b in bodies.values():
            if b.pos:
                b.pos = (b.pos[0] - ox, b.pos[1] - oy, b.pos[2] - oz)


def _trust_arrival(bodies: Dict[int, Body]) -> None:
    """
    --- final sanity pass against the journal's own arrival distance.

    SK1 (5.0): a body the Kepler watch has checked is moved only when the
    model failed for it (more than TRUST_BAR of the arrival distance off at
    its scan); then it goes onto the game's distance, keeping its direction,
    and its moons move with it. A body without a check (no scan time, hand
    built) keeps the old rule: only a factor of 3 off counts.
    """
    shift: Dict[int, Tuple[float, float, float]] = {}
    zero = (0.0, 0.0, 0.0)
    for b in sorted(bodies.values(), key=lambda x: _depth(bodies, x)):
        d = shift.get(b.parent_id, zero) if b.parent_id is not None else zero
        if b.pos and d != zero:
            b.pos = (b.pos[0] + d[0], b.pos[1] + d[1], b.pos[2] + d[2])
        if b.pos and _failed(b):
            before = b.pos
            b.pos = _onto_arrival(b.pos, b.arrival_ls)
            b.trusted = True
            d = (d[0] + b.pos[0] - before[0], d[1] + b.pos[1] - before[1], d[2] + b.pos[2] - before[2])
        shift[b.body_id] = d


def _depth(bodies: Dict[int, Body], b: Body) -> int:
    """How many parents up to the root (at most 9, cycles guarded)."""
    n = 0
    while b.parent_id is not None and b.parent_id in bodies and n < 9:
        b = bodies[b.parent_id]
        n += 1
    return n


def _failed(b: Body) -> bool:
    """True when the game's arrival distance should replace the model's place."""
    if b.arrival_ls is None or b.arrival_ls <= 1.0:
        return False
    if b.check is not None:
        return b.check[1] > TRUST_BAR
    r = math.sqrt(b.pos[0] ** 2 + b.pos[1] ** 2 + b.pos[2] ** 2)
    return r < 1e-6 or r > b.arrival_ls * 3.0 + 10.0 or r < b.arrival_ls / 3.0 - 10.0


def _onto_arrival(pos: Tuple[float, float, float], arrival: float) -> Tuple[float, float, float]:
    """The point at the arrival distance in the direction of pos (on +x
    without a direction)."""
    r = math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2)
    if r <= 1e-6:
        return (arrival, 0.0, 0.0)
    f = arrival / r
    return (pos[0] * f, pos[1] * f, pos[2] * f)


def _rows_at(rows: List[Dict], t: float) -> List[Dict]:
    """The rows with every orbit moved to unix time t, also backwards (a
    parent may have been scanned after its moon)."""
    out = []
    for r in rows:
        d = dict(r)
        if d.get("period") and d.get("scan_ts") and d.get("mean_anom") is not None:
            d["mean_anom"] = d["mean_anom"] + 360.0 * (t - float(d["scan_ts"])) / d["period"]
            d["scan_ts"] = t
        out.append(d)
    return out


def _chain_ids(bodies: Dict[int, Body], bid: Optional[int]) -> List[int]:
    """A body and all its parents present in the map."""
    out: List[int] = []
    while bid is not None and bid in bodies and bid not in out and len(out) < 10:
        out.append(bid)
        bid = bodies[bid].parent_id
    return out


def _off_by(p: Sequence[float], arrival: float) -> float:
    """How far (LS) a place lies from the game's distance to the arrival star,
    less what the journal's 32-bit number cannot tell: at 72 000 LS one step
    is 0.008 LS, as much as the whole orbit of a pair of moons."""
    step = 2.0 ** (math.frexp(arrival)[1] - 24)
    err = abs(math.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2) - arrival)
    return max(0.0, err - ARRIVAL_STEPS * step)


def kepler_check(rows: Iterable) -> Dict[int, Tuple[float, float]]:
    """
    SK1 (5.0), the Kepler watch: how far the model places each scanned body
    from the game's DistanceFromArrivalLS, at the time of its own scan.

    Returns {body_id: (error / own semi-major axis, error / arrival
    distance)} for every body with an orbit, a scan time and more than 1 LS
    from the arrival star. Only the body's own parent chain and the arrival
    star's chain are resolved per scan time, so the cost grows with the
    depth of the system, not its square.
    """
    rows = [dict(r) for r in rows]
    key = tuple(sorted((r.get("body_id"), r.get("parent_id"), r.get("scan_ts"), r.get("sma"),
                        r.get("arrival_ls"), r.get("mean_anom"), r.get("axial_tilt")) for r in rows))
    hit = _CHECKS.get(key)
    if hit is None:
        hit = _kepler_check(rows)
        if len(_CHECKS) > 64:
            _CHECKS.clear()
        _CHECKS[key] = hit
    return dict(hit)


# the watch depends only on the scan-time data of a system, not on "now";
# a survey replays many legs of one system (calibration), so it is kept
_CHECKS: Dict[tuple, Dict[int, Tuple[float, float]]] = {}


def _kepler_check(rows: List[Dict]) -> Dict[int, Tuple[float, float]]:
    """kepler_check without the cache."""
    full = _build_bodies(rows, None)
    turns = _pair_turns(full)           # from all bodies: the stars of a pair may not be in a chain
    anchor = _anchor(full)
    anchor_ids = _chain_ids(full, anchor.body_id) if anchor is not None else []
    out: Dict[int, Tuple[float, float]] = {}
    for r in rows:
        ts, sma, arrival = r.get("scan_ts"), r.get("sma"), r.get("arrival_ls")
        if not ts or not sma or not arrival or arrival <= 1.0 or r.get("body_id") not in full:
            continue
        ids = set(_chain_ids(full, r["body_id"])) | set(anchor_ids)
        sub = _build_bodies([x for x in _rows_at(rows, float(ts)) if x.get("body_id") in ids], None)
        _resolve_orbits(sub, turns)
        _shift_to_arrival(sub)
        p = sub[r["body_id"]].pos or (0.0, 0.0, 0.0)
        err = _off_by(p, float(arrival))
        out[r["body_id"]] = (err / (float(sma) * LS_PER_METRE), err / arrival)
    return out


RECHECK_GAP = 3600.0        # Z3c: a later sighting counts from one hour after the stored scan


def orbit_recheck(rows: Iterable, seen: Iterable[Tuple[int, float, float]],
                  min_gap: float = RECHECK_GAP) -> List[Tuple[int, float, float]]:
    """
    Z3c (5.3): the orbit model carried forward (or back) in time, against
    the game.

    `rows` are the stored bodies of one system (elements of the last scan,
    `scan_ts`); `seen` are other sightings of its bodies: (body_id, unix
    time, DistanceFromArrivalLS) from Scan events at least `min_gap` away
    from the stored scan. Every orbit of the system is moved to the time of
    the sighting - moons with their planet, the arrival star with its own
    barycentre - and the body's distance to the arrival star is compared
    with the game's figure. Returns (body_id, seconds between, error / own
    semi-major axis) per sighting; the same bar as the Kepler watch
    (CHECK_BAR) says whether the model would have placed it right "now".
    """
    rows = [dict(r) for r in rows]
    by_id = {r.get("body_id"): r for r in rows}
    full = _build_bodies(rows, None)
    turns = _pair_turns(full)
    anchor = _anchor(full)
    anchor_ids = _chain_ids(full, anchor.body_id) if anchor is not None else []
    out: List[Tuple[int, float, float]] = []
    for bid, ts, arrival in seen:
        r = by_id.get(bid)
        if r is None or r.get("kind") == "Ring" or not r.get("sma") or not r.get("period") or not r.get("scan_ts"):
            continue
        if not arrival or arrival <= 1.0 or abs(float(ts) - float(r["scan_ts"])) < min_gap:
            continue
        ids = set(_chain_ids(full, bid)) | set(anchor_ids)
        sub = _build_bodies([x for x in _rows_at(rows, float(ts)) if x.get("body_id") in ids], None)
        _resolve_orbits(sub, turns)
        _shift_to_arrival(sub)
        p = sub[bid].pos or (0.0, 0.0, 0.0)
        err = _off_by(p, float(arrival))
        out.append((bid, abs(float(ts) - float(r["scan_ts"])), err / (float(r["sma"]) * LS_PER_METRE)))
    return out


def check_summary(bodies: Dict[int, Body]) -> Dict[str, int]:
    """
    The Kepler watch for the SYSTEM view: of `checked` bodies, `ok` lie
    within CHECK_BAR of their own orbit at their scan, `trusted` were moved
    onto the game's distance (model off by more than TRUST_BAR).
    """
    # a ring's scan carries placeholder elements (all angles 0): it says nothing about the model
    checked = [b for b in bodies.values() if b.check is not None and b.kind != "Ring"]
    return {"checked": len(checked),
            "ok": sum(1 for b in checked if b.check[0] <= CHECK_BAR),
            "trusted": sum(1 for b in bodies.values() if b.trusted)}


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

_MOON_TOKEN = re.compile(r"^[a-z]$")


def group_label(body: Body, bodies: Optional[Dict[int, Body]] = None) -> str:
    """
    The planetary system a body belongs to: `2` for `2 d`, `AB 1` for `AB 1 f`.

    Derived from the NAME hierarchy, not from the parent chain. That is
    deliberate: moons frequently orbit an unnamed barycentre between
    themselves, and those barycentres are usually never scanned, so the
    parent chain has holes. Measured on real data, going by parent alone split
    ten moons of one planet into six separate "systems".

    Frontier names bodies strictly hierarchically - `<system> AB 1 d` is moon
    `d` of planet `AB 1` - so the name is the reliable source. Everything up
    to the first single lower-case token is the planetary system.
    """
    short = (body.short or body.name or "").strip()
    if not short:
        return "?"
    parts = short.split()
    keep = []
    for tok in parts:
        if _MOON_TOKEN.match(tok):
            break
        keep.append(tok)
    return " ".join(keep) if keep else short


def is_moon(body: Body) -> bool:
    """True when the name marks this as a moon rather than a planet."""
    short = (body.short or body.name or "").strip()
    parts = short.split()
    return bool(parts) and bool(_MOON_TOKEN.match(parts[-1]))


class Stop:
    """One stop of the in-system route: the body, the leg there (LS and
    seconds), the time so far, the work on station and the planetary system
    it belongs to."""
    __slots__ = ("body", "leg_ls", "leg_s", "cum_s", "work",
                 "group", "group_start", "is_moon", "work_s")

    def __init__(self, body: Body, leg_ls: float, leg_s: float, cum_s: float,
                 group: str = "", group_start: bool = False,
                 is_moon: bool = False, work_s: float = 0.0):
        self.work_s = work_s        # time spent at the body, not travelling
        self.body = body
        self.leg_ls = leg_ls
        self.leg_s = leg_s
        self.cum_s = cum_s
        self.work = body.work_label()
        self.group = group          # which planetary system this belongs to
        self.group_start = group_start   # first stop after switching system
        self.is_moon = is_moon


class SystemRoute:
    """The planned order of bodies in one system, with times from the cost
    model."""
    def __init__(self, system: str, stops: List[Stop], skipped: int,
                 model: CostModel):
        self.system = system
        self.stops = stops
        self.skipped = skipped
        self.model = model

    @property
    def total_s(self) -> float:
        """Seconds for the whole route, travel and work."""
        return self.stops[-1].cum_s if self.stops else 0.0

    @property
    def total_ls(self) -> float:
        """Light seconds flown over the whole route."""
        return sum(s.leg_ls for s in self.stops)

    @property
    def travel_s(self) -> float:
        """Seconds in supercruise over the whole route."""
        return sum(s.leg_s for s in self.stops)

    @property
    def work_s(self) -> float:
        """Seconds of work on station (DSS, bio) over the whole route."""
        return sum(s.work_s for s in self.stops)

    @property
    def group_switches(self) -> int:
        """How often the route moves on to another planetary system."""
        return sum(1 for s in self.stops[1:] if s.group_start)

    def lines(self, limit: int = 0) -> List[str]:
        """The route as text lines, one per stop (limit: only the first ones)."""
        out = []
        stops = self.stops if not limit else self.stops[:limit]
        for i, s in enumerate(stops, 1):
            mark = ">>" if (s.group_start and i > 1) else "  "
            name = ("  " + s.body.short) if s.is_moon else s.body.short
            out.append("%s%2d. %-30s %7.0f LS  +%4.0f min  %s"
                       % (mark, i, name[:30], s.leg_ls, s.leg_s / 60.0, s.work))
        if limit and len(self.stops) > limit:
            out.append("    ... %d more" % (len(self.stops) - limit))
        return out

    def groups(self) -> List[Tuple[str, List[Stop]]]:
        """The route as clusters: (planetary system label, its stops in order)."""
        out: List[Tuple[str, List[Stop]]] = []
        for s in self.stops:
            if s.group_start or not out:
                out.append((s.group, [s]))
            else:
                out[-1][1].append(s)
        return out

    def bounds(self) -> Tuple[float, float, float, float]:
        """(min_x, max_x, min_z, max_z) over all stops, for drawing a map."""
        xs = [s.body.pos[0] for s in self.stops if s.body.pos] + [0.0]
        zs = [s.body.pos[2] for s in self.stops if s.body.pos] + [0.0]
        return (min(xs), max(xs), min(zs), max(zs))

    def summary(self) -> str:
        """One line: stops, planetary systems, distance and minutes."""
        if not self.stops:
            return "%s: nothing left to do here" % self.system
        return ("%s: %d stops in %d planetary systems, %.0f LS, about %.0f min "
                "(%.0f travel + %.0f on station)%s"
                % (self.system, len(self.stops), self.group_switches + 1,
                   self.total_ls, self.total_s / 60.0,
                   self.travel_s / 60.0, self.work_s / 60.0,
                   " | %d bodies need nothing" % self.skipped if self.skipped else ""))


# What counts as "needs doing". Any combination can be active at once.
F_ALL = "all"            # every body, always
F_UNDISCOVERED = "new"   # nobody has scanned it before - the real prize
F_UNMAPPED = "unmapped"  # never surface-scanned by anyone
F_SIGNALS = "signals"    # carries biological or geological signals
F_LANDABLE = "landable"  # you can set down on it
F_VALUABLE = "valuable"  # ELW, water world, ammonia, terraformable
F_RINGS = "rings"        # has rings
F_OUTSTANDING = "todo"   # DSS or bio still open by our own records

ALL_FILTERS = (F_ALL, F_UNDISCOVERED, F_UNMAPPED, F_SIGNALS, F_LANDABLE,
               F_VALUABLE, F_RINGS, F_OUTSTANDING)

FILTER_LABEL = {
    F_ALL: "every body",
    F_UNDISCOVERED: "not discovered by anyone yet",
    F_UNMAPPED: "not surface-scanned by anyone yet",
    F_SIGNALS: "has bio or geo signals",
    F_LANDABLE: "landable",
    F_VALUABLE: "high value (ELW, water, ammonia, terraformable)",
    F_RINGS: "has rings",
    F_OUTSTANDING: "DSS or bio still open",
}


def is_secondary_star(b: Body) -> bool:
    """
    A star other than the one you arrive at. Nothing on it needs a visit -
    the FSS from the arrival point discovers it - so it is never a stop.
    Flying out to it only made routes in multi-star systems longer (user,
    05.11.2026). The arrival star stays: it is where the route starts.
    """
    return b.kind == "Star" and not (b.arrival_ls is not None and b.arrival_ls <= 0.01)


def body_matches(b: Body, filters: Sequence[str]) -> bool:
    """Does this body qualify under the active filters?"""
    if not filters or F_ALL in filters:
        return b.kind in ("Planet", "Star")
    # rings are discovered together with their planet - routing to a ring as
    # a stop of its own sent the commander to the same planet twice
    if F_UNDISCOVERED in filters and b.was_discovered is False \
            and b.kind in ("Planet", "Star"):
        return True
    if F_UNMAPPED in filters and b.kind == "Planet" and b.was_mapped is False:
        return True
    if F_SIGNALS in filters and (b.sig_bio > 0 or b.sig_geo > 0):
        return True
    if F_LANDABLE in filters and b.landable:
        return True
    if F_VALUABLE in filters and (b.planet_class in VALUABLE
                                  or (b.terraform or "") == "Terraformable"):
        return True
    if F_RINGS in filters and b.rings:
        return True
    if F_OUTSTANDING in filters and b.has_work:
        return True
    return False


def spread_points(points: Dict[int, Tuple[float, float]], min_d: float = 12.0,
                  rounds: int = 40, fixed: Sequence[int] = ()) -> Dict[int, Tuple[float, float]]:
    """
    E17: pull apart map points that sit on top of each other (screen
    space). The planets of a far companion star all land on one spot of a
    log-scaled map; a few rounds of pairwise pushing give each its own
    place while points that are already apart do not move. `fixed` keys
    (the arrival star) stay put. The map is schematic anyway - direction
    and order are kept, distances inside a tight cluster are not.
    """
    pts = {k: [float(x), float(y)] for k, (x, y) in points.items()}
    keys = sorted(pts)
    fix = set(fixed)
    for _ in range(max(0, rounds)):
        moved = False
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                pa, pb = pts[a], pts[b]
                dx, dy = pb[0] - pa[0], pb[1] - pa[1]
                d = math.hypot(dx, dy)
                if d >= min_d:
                    continue
                if d < 1e-6:                     # exactly on top: a fixed direction per body
                    dx, dy, d = math.cos(b * 2.399963), math.sin(b * 2.399963), 1.0
                push = (min_d - d) / 2.0
                ux, uy = dx / d, dy / d
                wa = 0.0 if a in fix else (1.0 if b in fix else 0.5)
                wb = 0.0 if b in fix else (1.0 if a in fix else 0.5)
                pa[0] -= ux * push * 2 * wa
                pa[1] -= uy * push * 2 * wa
                pb[0] += ux * push * 2 * wb
                pb[1] += uy * push * 2 * wb
                moved = True
        if not moved:
            break
    return {k: (round(v[0], 1), round(v[1], 1)) for k, v in pts.items()}


def map_projection(pts: Sequence[Sequence[float]], cx: float, cy: float, span: float):
    """
    Projection of the in-system route map (load.py draws it): returns
    (project, rmax), where project(pos) gives the screen point of a body
    position in light seconds and rmax is the largest radius in the plane.

    The plane is picked from the data instead of assuming one. Orbits in a
    system are close to coplanar, but that plane is not the same one in
    every system: measured over real systems, five of six have z within a
    few light seconds of zero while x and y span thousands, and one binary
    is the other way round. A fixed X/Z collapsed most systems onto one
    line; dropping whichever axis varies least keeps the spread in every
    case. Distances span four orders of magnitude (a moon 2 LS out, a gas
    giant 4000 LS out), so the radius is on a log scale; angles are exact.

    Turned like the game's system map (5.6.0, checked against its pictures):
    x runs right, y away from the viewer, which is up on the screen, and z
    points down. Screen y grows downwards, so y is the axis to turn round.
    """
    def _spread(idx: int) -> float:
        vals = [p[idx] for p in pts]
        m = sum(vals) / len(vals)
        return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))

    spreads = [(_spread(i), i) for i in range(3)]
    flattest = min(spreads)[1]
    ax, ay = [i for i in range(3) if i != flattest][:2]
    down = 1.0 if ay == 2 else -1.0
    rmax = max(math.sqrt(p[ax] ** 2 + p[ay] ** 2) for p in pts) or 1.0

    def project(p) -> Tuple[float, float]:
        u, v = p[ax], p[ay]
        rr0 = math.sqrt(u * u + v * v)
        if rr0 < 1e-9:
            return (cx, cy)
        # log radial scale so moons and outer giants both stay visible
        rr = math.log10(1.0 + rr0) / math.log10(1.0 + rmax)
        return (cx + (u / rr0) * rr * span, cy + down * (v / rr0) * rr * span)

    return project, rmax


PACE_MIN_LEG_S = 20.0   # legs planned shorter than this say nothing about pace


def pace_ratio(legs: Sequence[Tuple[float, float]]) -> Optional[float]:
    """
    R1: how the commander's pace compares with the estimate, from
    (planned s, actual s) per leg - the median ratio, so one leg with a
    repair, a landing or a body mapped on the side does not decide it.
    None with fewer than two usable legs.
    """
    r = sorted(a / p for p, a in legs if p >= PACE_MIN_LEG_S and a > 0)
    if len(r) < 2:
        return None
    n = len(r)
    return r[n // 2] if n % 2 else (r[n // 2 - 1] + r[n // 2]) / 2.0


def is_arrival_star(b: Body) -> bool:
    """The star the jump drops you at: a star 0 LS from the arrival point."""
    return b.kind == "Star" and b.arrival_ls < 1.0


def start_at_body(bodies: Dict[int, Body], body_id: Optional[int]
                  ) -> Optional[Tuple[float, float, float]]:
    """
    R3: where a route starts that begins at a body instead of the arrival
    star - the body a fleet carrier is parked at (CarrierJump / Location
    name it). Its Kepler position now, in the system frame plan_route uses;
    None when that body is not known yet (no FSS so far): the route then
    starts at the main star as usual.
    """
    if body_id is None or body_id not in bodies:
        return None
    resolve_positions(bodies)
    b = bodies[body_id]
    return tuple(b.pos) if b.pos else None


def plan_route(system: str, bodies: Dict[int, Body],
               model: CostModel = DEFAULT_MODEL,
               start: Sequence[float] = (0.0, 0.0, 0.0),
               only_work: bool = True,
               group_moons: bool = True,
               filters: Optional[Sequence[str]] = None,
               skip_arrival: bool = False) -> SystemRoute:
    """
    Order the bodies into a short route.

    Nearest neighbour to build a first tour, then 2-opt to iron out crossings.
    For the 10-40 stops a system typically has, that lands within a few percent
    of optimal in well under a millisecond - and unlike an exact solver it
    degrades gracefully on the rare 60-body system.

    group_moons keeps a planet and its moons together as one cluster. They sit
    within a few light seconds of each other, so splitting them up is always a
    loss, and clustering shrinks the problem the optimiser has to solve.

    skip_arrival leaves out the star you arrive at (0 LS) - the route then
    starts with the first planned body instead of the arrival star.
    """
    resolve_positions(bodies)

    targets = _route_targets(bodies, only_work, filters, skip_arrival)
    skipped = len(bodies) - len(targets)
    if not targets:
        return SystemRoute(system, [], skipped, model)

    # --- cluster by parent so moons stay with their planet -----------------
    if group_moons:
        clusters: Dict[str, List[Body]] = {}
        for b in targets:
            clusters.setdefault(group_label(b), []).append(b)
        groups = list(clusters.values())
    else:
        groups = [[b] for b in targets]

    def gpos(g: List[Body]) -> Tuple[float, float, float]:
        n = float(len(g))
        return (sum(b.pos[0] for b in g) / n,
                sum(b.pos[1] for b in g) / n,
                sum(b.pos[2] for b in g) / n)

    pts = [gpos(g) for g in groups]
    order = _best_tour(pts, start, model)
    return SystemRoute(system, _route_stops(order, groups, start, model), skipped, model)


def _route_targets(bodies: Dict[int, Body], only_work: bool, filters: Optional[Sequence[str]],
                   skip_arrival: bool) -> List[Body]:
    """The bodies the route visits: by filters, else those with work (or
    every planet and star); no secondary star, the arrival star on request."""
    if filters:
        targets = [b for b in bodies.values() if body_matches(b, filters)]
    else:
        targets = [b for b in bodies.values()
                   if (b.has_work if only_work else b.kind in ("Planet", "Star"))]
    targets = [b for b in targets if not is_secondary_star(b)]
    if skip_arrival:
        targets = [b for b in targets if not is_arrival_star(b)]
    return targets


def _best_tour(pts: List[Tuple[float, float, float]], start: Sequence[float],
               model: CostModel) -> List[int]:
    """
    RT2 (5.0.1): the cheapest of several improved tours - nearest neighbour
    from the start, and nearest neighbour begun at each group in turn (up to
    MULTI_START of them, nearest the start first). One local search alone
    lands up to 4 % above the optimum on random systems; the best of the
    starts stays within 0.3 % (tests/route_order.py), in about 10 ms for a
    system of 15 planets.
    """
    if len(pts) < 3:
        return _two_opt(_nearest_neighbour(pts, start), pts, start, model)
    firsts = sorted(range(len(pts)), key=lambda i: _dist(start, pts[i]))[:MULTI_START]
    best: Optional[Tuple[float, List[int]]] = None
    for first in [None] + firsts:
        order = _two_opt(_nearest_neighbour(pts, start, first), pts, start, model)
        c = _tour_cost(order, pts, start, model)
        if best is None or c < best[0] - 1e-6:
            best = (c, order)
    return best[1]


def _tour_cost(order: List[int], pts: List[Tuple[float, float, float]], start: Sequence[float],
               model: CostModel) -> float:
    """Seconds of travel along an open tour from start."""
    c, prev = 0.0, tuple(start)
    for i in order:
        c += model.hop(_dist(prev, pts[i]))
        prev = pts[i]
    return c


MULTI_START = 16        # RT2: tours begun at the 16 groups nearest the start


def _nearest_neighbour(pts: List[Tuple[float, float, float]], start: Sequence[float],
                       first: Optional[int] = None) -> List[int]:
    """--- nearest neighbour: a first tour from start (RT2: optionally
    beginning with group `first`)."""
    order: List[int] = []
    left = set(range(len(pts)))
    cur = tuple(start)
    if first is not None:
        order.append(first)
        left.discard(first)
        cur = pts[first]
    while left:
        j = min(left, key=lambda i: _dist(cur, pts[i]))
        order.append(j)
        left.discard(j)
        cur = pts[j]
    return order


def _two_opt(order: List[int], pts: List[Tuple[float, float, float]], start: Sequence[float],
             model: CostModel) -> List[int]:
    """
    --- improve the tour: 2-opt and Or-opt until no move pays (RT2, 5.0.1).

    Up to 5.0.0 this was 2-opt alone, with the first stop fixed. It got
    stuck: in a real system (23.11.) the route went out to the far planet at
    15 800 LS and back to one at 5 700 LS, 22 % longer than the best order,
    because moving one planet to another place in the tour takes two
    reversals at once. Now the first stop may change too, and Or-opt moves a
    run of one to three groups to any other place, either way round. Every
    move is costed in O(1) from a table of hop costs.
    """
    n = len(order)
    if n < 2:
        return order
    allp = list(pts) + [tuple(start)]
    s = len(pts)                        # index of the start in the table
    cost = [[model.hop(_dist(a, b)) for b in allp] for a in allp]
    for _ in range(50 * n):
        better = _reverse_move(order, cost, s) or _shift_move(order, cost, s)
        if better is None:
            break
        order = better
    return order


def _edge(cost: List[List[float]], a: int, b: Optional[int]) -> float:
    """The hop a -> b; nothing after the last stop (the route is open)."""
    return cost[a][b] if b is not None else 0.0


def _reverse_move(order: List[int], cost: List[List[float]], s: int) -> Optional[List[int]]:
    """2-opt: the first reversal of a stretch order[i..j] that saves time
    (the first stop may move as well), or None."""
    n = len(order)
    for i in range(n - 1):
        prev = order[i - 1] if i else s
        for j in range(i + 1, n):
            nxt = order[j + 1] if j + 1 < n else None
            old = cost[prev][order[i]] + _edge(cost, order[j], nxt)
            new = cost[prev][order[j]] + _edge(cost, order[i], nxt)
            if new < old - 1e-6:
                return order[:i] + order[i:j + 1][::-1] + order[j + 1:]
    return None


def _shift_move(order: List[int], cost: List[List[float]], s: int) -> Optional[List[int]]:
    """Or-opt: the first move of a run of 1-3 groups to another place,
    either way round, that saves time, or None."""
    n = len(order)
    for size in (1, 2, 3):
        for i in range(n - size + 1):
            seg = order[i:i + size]
            prev = order[i - 1] if i else s
            nxt = order[i + size] if i + size < n else None
            gain = cost[prev][seg[0]] + _edge(cost, seg[-1], nxt) - _edge(cost, prev, nxt)
            rest = order[:i] + order[i + size:]
            hit = _best_slot(rest, seg, cost, s, i, gain)
            if hit is not None:
                return rest[:hit[0]] + hit[1] + rest[hit[0]:]
    return None


def _best_slot(rest: List[int], seg: List[int], cost: List[List[float]], s: int,
               home: int, gain: float) -> Optional[Tuple[int, List[int]]]:
    """The first place in `rest` where the run `seg` costs less than its
    removal saved: (slot, run in the direction to insert), or None. Slot
    `home` is where it came from."""
    for k in range(len(rest) + 1):
        if k == home:
            continue
        a = rest[k - 1] if k else s
        b = rest[k] if k < len(rest) else None
        for run in (seg, seg[::-1]):
            add = cost[a][run[0]] + _edge(cost, run[-1], b) - _edge(cost, a, b)
            if add < gain - 1e-6:
                return k, list(run)
    return None


def _route_stops(order: List[int], groups: List[List[Body]], start: Sequence[float],
                 model: CostModel) -> List[Stop]:
    """--- expand clusters and cost the legs."""
    stops: List[Stop] = []
    cur = tuple(start)
    cum = 0.0
    last_group = None
    for gi in order:
        g = sorted(groups[gi], key=lambda b: (is_moon(b), b.short or "",
                                              b.body_id))
        for b in g:
            d = _dist(cur, b.pos)
            sec = model.hop(d)
            work_s = model.work(b)
            cum += sec + work_s
            grp = group_label(b)
            stops.append(Stop(b, d, sec, cum, group=grp,
                              group_start=(grp != last_group),
                              is_moon=is_moon(b), work_s=work_s))
            last_group = grp
            cur = b.pos
    return stops


# ---------------------------------------------------------------------------
# Calibration from the commander's own journals
# ---------------------------------------------------------------------------

def _median(xs: List[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _trimmed(xs: List[float], lo: float = 0.1, hi: float = 0.9) -> List[float]:
    """
    Drop the tails before averaging.

    Journal timings are contaminated in one direction only - the commander
    walks away, takes a screenshot, fights an interdiction - so the upper tail
    is noise while the lower tail is real. Trimming both and taking the median
    of what remains is far more stable than a mean.
    """
    xs = sorted(xs)
    n = len(xs)
    if n < 5:
        return xs
    return xs[int(n * lo):max(int(n * hi), int(n * lo) + 1)]


def calibrate_work_from_journal(dss: List[float], bio: List[float],
                                approach: List[float],
                                base: "CostModel") -> "CostModel":
    """
    Measure how long the work at a body actually takes.

    Unlike supercruise timings these are clean: a detailed surface scan is
    bracketed by arrival and SAAScanComplete, and a biological sample by its
    own Log and Analyse events, with nothing else that can stretch them except
    the commander pausing.
    """
    n = len(dss) + len(bio) + len(approach)
    if n < 4:
        return base
    return CostModel(
        entry=base.entry, k=base.k, dropout=base.dropout, floor=base.floor,
        samples=base.samples,
        dss=_median(_trimmed(dss)) or base.dss,
        bio=_median(_trimmed(bio)) or base.bio,
        approach=_median(_trimmed(approach)) or base.approach,
        work_samples=n, power=base.power)


MIN_TRAVEL_LEGS = 20     # clean body-to-body legs of 100 LS or more before fitting
LEG_POWER = 0.4          # how the time grows with the distance, once measured
MAX_ENTRY_S = 300        # s: the highest entry time a fit may find


def _slope(pts: List[Tuple[float, float]], entry: float) -> float:
    """The k that leaves the least absolute error for this entry time: the
    median of (t - entry) / x, weighted by x."""
    v = sorted(((t - entry) / x, x) for x, t in pts)
    half, run = sum(x for _, x in v) / 2.0, 0.0
    for k, x in v:
        run += x
        if run >= half:
            return k
    return v[-1][0]


def calibrate_from_journal(segments: Iterable[Tuple[float, float]],
                           base: CostModel = DEFAULT_MODEL) -> CostModel:
    """
    segments: (distance_ls, seconds) from SupercruiseEntry -> Exit pairs.

    Fitted to the least absolute error, so a leg stretched by a scan or a
    break hardly moves it. Below MIN_TRAVEL_LEGS legs the defaults stay: a
    bad fit is worse than a generic one.

    22.12.2026: the fit before took the fastest third and entry times up to
    120 s; the commander's own legs need about 170 s, so every fit ended on
    the edge of the grid and was thrown away - the model never learnt. Left
    out one by one (36 legs, 100 - 400 000 LS), the mean error falls from
    262 s to 88 s; with a square root instead of LEG_POWER it is 118 s.
    """
    # Legs under 100 LS are dominated by the approach, glide and landing at
    # the target, not by supercruise speed (measured: 18 LS took 276 s at
    # best) - the model has its own floor/dropout terms for those.
    pts = [(d ** LEG_POWER, t) for d, t in segments if d >= 100.0 and 5.0 < t < 3600.0]
    if len(pts) < MIN_TRAVEL_LEGS:
        return base
    best = None
    for entry in range(0, MAX_ENTRY_S + 5, 5):
        k = _slope(pts, entry)
        err = sum(abs(entry + k * x - t) for x, t in pts)
        if k > 0 and (best is None or err < best[0]):
            best = (err, k, entry)
    # No time that grows with the distance, or an entry time on the upper
    # edge: the data do not pin the model down - keep what we had.
    if best is None or best[2] >= MAX_ENTRY_S:
        return base
    # the measured times end with the drop out: hop() adds it on top again
    return CostModel(entry=max(0.0, best[2] - base.dropout), k=best[1], power=LEG_POWER, dropout=base.dropout,
                     floor=base.floor, samples=len(pts),
                     dss=base.dss, bio=base.bio, approach=base.approach,
                     work_samples=base.work_samples)


# ---------------------------------------------------------------------------
# Building bodies from the database
# ---------------------------------------------------------------------------

def _row_orbit(r, now: Optional[float]) -> Tuple[Tuple[float, float, float], Optional[Tuple[float, ...]]]:
    """The orbit of one database row: the place in one shared frame (the
    fallback while the parent is unknown) and the elements for the chained
    frames, advanced to `now`."""
    try:
        if not r["sma"]:
            return (0.0, 0.0, 0.0), None
        elapsed = 0.0
        ts = _get(r, "scan_ts")
        if now is not None and ts:
            elapsed = max(0.0, now - float(ts))
        orbit = (float(r["sma"]), r["ecc"] or 0.0, r["inc"] or 0.0, r["peri"] or 0.0,
                 r["node"] or 0.0, r["mean_anom"] or 0.0, r["period"], elapsed)
        return orbital_position(*orbit), orbit
    except (KeyError, IndexError, TypeError, ValueError):
        return (0.0, 0.0, 0.0), None


def bodies_from_rows(rows: Iterable, now: Optional[float] = None
                     ) -> Dict[int, Body]:
    """
    Build the body map from sysdb `bodies` rows.

    The orbital elements are a snapshot taken when the body was scanned, so
    every body is advanced along its orbit by the time elapsed since. Pass
    now=None to skip that (useful for comparing against the original layout).
    Every body also carries its Kepler watch (SK1, kepler_check).
    """
    rows = list(rows)
    out = _build_bodies(rows, now)
    try:
        for bid, c in kepler_check(rows).items():
            if bid in out:
                out[bid].check = c
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        pass                # a row without the fields: no watch, old rule
    return out


def _build_bodies(rows: Iterable, now: Optional[float]) -> Dict[int, Body]:
    """The Body objects of the rows, without the Kepler watch."""
    out: Dict[int, Body] = {}
    for r in rows:
        rel, orbit = _row_orbit(r, now)
        b = Body(r["body_id"], r["name"] or "",
                 kind=r["kind"], planet_class=r["planet_class"],
                 terraform=r["terraform"], landable=r["landable"],
                 arrival_ls=_get(r, "arrival_ls"), parent_id=_get(r, "parent_id"),
                 rel=rel, orbit=orbit, tilt=_get(r, "axial_tilt"), scanned=r["scanned"], mapped=r["mapped"],
                 was_discovered=r["was_discovered"], was_mapped=r["was_mapped"],
                 sig_bio=r["sig_bio"], sig_geo=r["sig_geo"], organics=r["organics"])
        out[b.body_id] = b
    return out


def leg_distance_ls(rows: Iterable, a: str, b: str,
                    at: Optional[float] = None) -> Optional[float]:
    """
    Straight-line distance in LS between two bodies of one system, from
    their orbital elements, at unix time `at` (None = scan epoch).

    This is what makes supercruise timing measurable: a SupercruiseEntry at
    body A followed by a SupercruiseExit at body B is a flight over exactly
    this distance. None when either body has no usable position.
    """
    bodies = bodies_from_rows(rows, now=at)
    resolve_positions(bodies)
    pos = {x.name: x.pos for x in bodies.values() if x.pos is not None}
    pa, pb = pos.get(a), pos.get(b)
    if pa is None or pb is None:
        return None
    return _dist(pa, pb)


def _get(row, key, default=None):
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


def shorten(name: str, system: str) -> str:
    """`Synuefe VC-J b42-3 1 a` -> `1 a`. The primary star keeps a label."""
    if system and name and name.startswith(system):
        rest = name[len(system):].strip()
        return rest if rest else "(main star)"
    return name or "?"
