# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
boxelplan.py - completeness planner for SHBOXSEARCH v4
======================================================
Turns a sphere (centre, radius) into ONE prioritised work list.

Target kinds
------------
  NEW    known system inside the sphere, never visited
  GAP    n2 missing between 0 and a boxel's maximum
         -> almost certainly exists, but is in no database
  PROBE  n2 above the known maximum -> looking for the end of the boxel
  EMPTY  boxel with no known system at all, probe on "-0"
         -> ONE lookup decides whether the boxel holds any stars
  SCAN   visited, but the FSS sweep is incomplete
  DSS    body with a bio signal or of value, not yet mapped
  BIO    bio signal present, but no sample taken yet

The gap logic rests on this: within a boxel, n2 runs contiguously from 0.
That holds for mass codes a through g. Mass code h has culling gaps, which
is why h is off by default.

The commander checks a candidate in the galaxy map search:
  hit    -> set it as target -> FSDTarget / Status.json Destination
            -> the plugin picks it up automatically
  no hit -> press "not there" -> negative cache, never suggested again
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

if __package__:     # inside the plugin package (EDMC)
    from .procgen import (MASSCODES, boxel_center, boxel_index_of_coords,
                          boxel_key_of, boxel_labels,
                          boxel_size, boxel_prefix, boxels_in_sphere,
                          ha_regions_near, id64_of_slot, make_name, parse_name,
                          height_bands, in_bands, band_probe)
    from .sysdb import SystemDB
    from . import permitmarks
else:               # on its own: the FIS, plain imports
    from procgen import (MASSCODES, boxel_center, boxel_index_of_coords,
                         boxel_key_of, boxel_labels,
                         boxel_size, boxel_prefix, boxels_in_sphere,
                         ha_regions_near, id64_of_slot, make_name, parse_name,
                         height_bands, in_bands, band_probe)
    from sysdb import SystemDB
    import permitmarks  # type: ignore

K_NEW = "new"
K_GAP = "gap"
K_PROBE = "probe"
K_EMPTY = "empty"
K_SCAN = "scan"
K_DSS = "dss"
K_BIO = "bio"
K_CHECK = "check"

# lower = handled earlier within the same distance band
PRIORITY = {K_NEW: 0, K_SCAN: 1, K_DSS: 2, K_BIO: 3,
            K_GAP: 4, K_PROBE: 5, K_EMPTY: 6, K_CHECK: 7}

# Two distinct activities:
#   FLIGHT - fly there, scan, map
#   PROBE  - check in the galaxy map search whether the name exists
FLIGHT_KINDS = (K_NEW, K_SCAN, K_DSS, K_BIO)
PROBE_KINDS = (K_GAP, K_PROBE, K_EMPTY)

# Names of the form "Sector XX-Y d12" are ordinary procgen names with n1 = 0
# (system n2=12 of boxel "XX-Y d") and are planned like any other since 4.1.
# K_CHECK stays defined so older UI code and exports keep working.

LABEL = {
    K_NEW: "known, not yet visited",
    K_GAP: "boxel gap - in no database",
    K_PROBE: "probe above boxel maximum",
    K_EMPTY: "empty probe - boxel unexplored",
    K_SCAN: "FSS sweep incomplete",
    K_DSS: "mapping outstanding",
    K_BIO: "bio sample outstanding",
    K_CHECK: "name without system number - verify first",
}


class Target:
    """One entry of a work queue: a system to fly to, check in the galaxy map
    or survey, with its kind, distance, boxel and position (exact or
    estimated)."""
    __slots__ = ("name", "kind", "dist", "dist_origin", "mc", "boxel_key", "n2",
                 "x", "y", "z", "uncertainty", "detail", "id64", "score", "p", "region")

    def __init__(self, name, kind, dist, mc=None, boxel_key=None, n2=None,
                 pos=(None, None, None), detail="", id64=None):
        self.name = name
        self.kind = kind
        self.dist = dist              # distance to the sphere centre
        self.dist_origin = dist       # distance to the commander, set later
        self.mc = mc
        self.boxel_key = boxel_key
        self.n2 = n2
        self.x, self.y, self.z = pos
        self.detail = detail
        self.id64 = id64
        self.score = 0.0
        self.p: Optional[float] = None       # LN1: the learnt chance of a find (probe kinds)
        self.region: Optional[int] = None    # LN1: the codex region of its boxel
        self.uncertainty = (boxel_size(mc) * math.sqrt(3) / 2) if mc is not None else 0.0

    @property
    def is_speculative(self) -> bool:
        """True for targets only the galaxy map can confirm (gap, probe, empty
        boxel), not known systems."""
        return self.kind in (K_GAP, K_PROBE, K_EMPTY)

    def __repr__(self):  # pragma: no cover
        return "<%s %s %.1fly>" % (self.kind, self.name, self.dist)


def set_origin(targets: List["Target"], origin: Sequence[float]) -> None:
    """(Re)compute the distance of every target from a given point."""
    o = tuple(origin)
    for t in targets:
        if t.x is not None:
            t.dist_origin = math.dist((t.x, t.y, t.z), o)
        else:
            t.dist_origin = t.dist


EXTERNAL_SOURCES = ("EDDiscovery", "Spansh", "EDSM")
_NEIGHBOURS = [(i, j, k)
               for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)
               if (i, j, k) != (0, 0, 0)]


class ProspectMap:
    """
    Where is an unprobed boxel worth a look?

    Two measurable signals, no guesswork:

    1. Neighbourhood density. The Stellar Forge places stars by mass density,
       so a boxel surrounded by populated boxels is far more likely to hold
       something than one in a void. Measured over the 26 adjacent boxels.
    2. Source disagreement. A system that only one of the three databases
       knows is a symptom of thin reporting - and thin reporting is exactly
       where undiscovered systems survive. Measured over the same neighbourhood.

    Both are observations from the data at hand, not a model of the galaxy.
    """

    def __init__(self, rows, masscodes: Sequence[int]):
        self.count: Dict[int, Dict[Tuple[int, int, int], int]] = {}
        self.thin: Dict[int, Dict[Tuple[int, int, int], int]] = {}
        for mc in masscodes:
            c: Dict[Tuple[int, int, int], int] = {}
            t: Dict[Tuple[int, int, int], int] = {}
            for r in rows:
                if r["x"] is None:
                    continue
                g = boxel_index_of_coords(r["x"], r["y"], r["z"], mc)
                c[g] = c.get(g, 0) + 1
                ext = {v for v in (r["sources"] or "").split(",") if v} \
                    & set(EXTERNAL_SOURCES)
                if len(ext) == 1:
                    t[g] = t.get(g, 0) + 1
            self.count[mc] = c
            self.thin[mc] = t

    def score(self, mc: int, gidx: Tuple[int, int, int]) -> float:
        """0 = void, higher = more promising. Roughly 0 .. 5."""
        c, t = self.count.get(mc, {}), self.thin.get(mc, {})
        filled = systems = thin = 0
        for d in _NEIGHBOURS:
            g = (gidx[0] + d[0], gidx[1] + d[1], gidx[2] + d[2])
            n = c.get(g, 0)
            if n:
                filled += 1
                systems += n
            thin += t.get(g, 0)
        if not filled:
            return 0.0
        fill_rate = filled / 26.0
        density = min(systems / 26.0, 2.0)
        underreport = min(thin / max(systems, 1), 1.0)
        return 2.5 * fill_rate + 1.0 * density + 1.5 * underreport


# H3 #7 (4.9): the formula above is a guess about which neighbourhood pays.
# What it actually paid is in the database: boxels no database knows where the
# game client proved a system (route plot, target selection, a jump) - hits -
# and boxels whose first system the galaxy map search ruled out - misses.
CLIENT_SOURCES = {"navroute", "fsdtarget", "destination", "journal", "scan", "startjump",
                  "fss", "inhabited", "carrier"}
NOT_CLIENT = set(EXTERNAL_SOURCES) | {"external"}
SCORE_BANDS = (1.0, 2.0, 3.0, 4.0)       # edges of the formula score
LEARN_WEIGHT = 20.0                       # outcomes a band needs to outweigh the formula
LEARN_MIN_HITS = 5                        # below this the formula alone orders the probes


def _wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


class ProspectCalibration:
    """
    How often a boxel nobody had in a database really held a system, per
    band of the formula score - per mass code, leaning on all mass codes
    where one is thin, and on the formula where both are thin.

    The formula says which neighbourhood is MORE promising, not how often it
    pays; so the outcomes are read relative to their own average:

        pooled = (hits + W * f) / (n + W)          f = mean formula chance
        prior  = pooled * p_formula / f            (no data: the formula)
        p_all  = (hits_band + W * prior) / (n_band + W)
        p_mc   = (hits_mc   + W * p_all) / (n_mc   + W)          W = 20
        score  = 5 * p_mc * f / pooled             (the formula's own scale)

    A band that paid better than the average climbs, one that paid worse
    drops; a band without outcomes keeps its formula score. Nothing changes
    before LEARN_MIN_HITS hits: misses alone say nothing about what pays.
    Counting only - no model. Bias, said openly: hits come from route plots
    and targets the commander picked, misses from galaxy map searches.
    """

    def __init__(self) -> None:
        self.cells: Dict[Tuple[Any, int], List[int]] = {}
        self.hits = 0
        self.n = 0
        self.sum_p0 = 0.0

    @staticmethod
    def band(raw: float) -> int:
        """The score band of a formula score (SCORE_BANDS)."""
        return sum(1 for e in SCORE_BANDS if raw >= e)

    @staticmethod
    def _p0(raw: float) -> float:
        return max(0.0, min(raw / 5.0, 1.0))

    def add(self, mc: int, raw: float, hit: bool) -> None:
        """Count one outcome - the boxel held a system (hit) or not - for its
        mass code and band, and for all mass codes."""
        b = self.band(raw)
        for k in ((mc, b), ("*", b)):
            c = self.cells.setdefault(k, [0, 0])
            c[0] += 1 if hit else 0
            c[1] += 1
        self.hits += 1 if hit else 0
        self.n += 1
        self.sum_p0 += self._p0(raw)

    def outcomes(self) -> int:
        """How many outcomes were counted."""
        return self.n

    def active(self) -> bool:
        """True once there are LEARN_MIN_HITS hits: before that the formula
        score stays as it is."""
        return self.hits >= LEARN_MIN_HITS

    def score(self, mc: int, raw: float) -> float:
        """The formula score read against the own outcomes (see the class
        docstring); unchanged while not active."""
        if not self.active():
            return raw
        f = self.sum_p0 / self.n
        if f <= 0:
            return raw
        pooled = (self.hits + LEARN_WEIGHT * f) / (self.n + LEARN_WEIGHT)
        b = self.band(raw)
        prior = min(1.0, pooled * self._p0(raw) / f)
        ha, na = self.cells.get(("*", b), (0, 0))
        pa = (ha + LEARN_WEIGHT * prior) / (na + LEARN_WEIGHT)
        hm, nm = self.cells.get((mc, b), (0, 0))
        pm = (hm + LEARN_WEIGHT * pa) / (nm + LEARN_WEIGHT)
        return 5.0 * pm * f / pooled

    def summary(self) -> List[Dict[str, Any]]:
        """Per band over all mass codes: outcomes, hits, rate, 95 % range."""
        out = []
        for b in range(len(SCORE_BANDS) + 1):
            h, n = self.cells.get(("*", b), (0, 0))
            lo = SCORE_BANDS[b - 1] if b else 0.0
            lo_r, hi_r = _wilson(h, n)
            out.append({"band": b, "from": lo,
                        "to": SCORE_BANDS[b] if b < len(SCORE_BANDS) else None,
                        "n": n, "hits": h, "rate": (h / n) if n else None,
                        "low": lo_r, "high": hi_r, "thin": n < LEARN_WEIGHT})
        return out


class _Context:
    """What Planner.build reads from the database once per plan."""
    __slots__ = ("absent", "known_rows", "known_names", "visited", "boxel_n2", "slots",
                 "pmap", "observed", "ha_near", "client_boxels", "db_boxels", "proof_boxels", "a_bands")


class _Plan:
    """What Planner.build collects: targets, counts and the boxel tallies."""

    def __init__(self) -> None:
        self.targets: List[Target] = []
        self.counts = {k: 0 for k in PRIORITY}
        self.boxel_total = 0
        self.boxel_unknown = 0
        self.boxel_closed = 0
        self.boxel_open = 0
        self.boxel_untested = 0
        # Sample for the estimate: ONLY boxels we have probed to the end.
        # Boxels that merely appear in a database are a biased sample - they
        # are in there precisely because somebody found a system in them.
        self.probed: Dict[int, List[int]] = {}
        self.sectors_missing: Set[Tuple[int, int, int]] = set()
        self.raw_score: Dict[str, Tuple[int, float]] = {}
        self.calib = ProspectCalibration()
        self.exist: Any = None          # LN1: existmodel.ExistModel, or None
        self.region_of: Any = None      # LN1: (x, y, z) -> (region id, name) or None
        self.sweeps: List[Dict[str, Any]] = []     # LN2: finished NAV panel sweeps
        self.boxel_swept = 0            # LN2: boxels a sweep showed whole - no slot asked
        self.boxel_offband = 0          # S1+ (5.6.0): mass-code-a boxels outside the learnt height band
        self.boxel_offband_probe = 0    # P-5: of them, kept as probes (procgen.band_probe)


def _off_band(acc: "_Plan", cx: "_Context", b: "_Boxel", bcenter: Sequence[float]) -> bool:
    """S1+ / P-5: leave out an unknown mass-code-a boxel outside its sector
    layer's learnt height band - unless it is one of the few kept as a probe,
    so the band can still learn from the commander's own finds."""
    if in_bands(bcenter[1], cx.a_bands):
        return False
    acc.boxel_offband += 1            # no mass-code-a system was ever seen at this height
    if band_probe(b.key):
        acc.boxel_offband_probe += 1
        return False
    return True


class _Boxel:
    """One physical boxel in a plan: its labels, their keys, what is known."""

    def __init__(self, mc: int, gidx: Sequence[int], labels: List[Tuple[str, Tuple[int, int, int]]],
                 cx: _Context) -> None:
        self.mc, self.gidx, self.labels, self.cx = mc, gidx, labels, cx
        self.keys = [boxel_key_of(s, mc, b) for s, b in labels]
        self.key = self.keys[0]
        self.known: Set[int] = set()
        self.also = ("also named: " + ", ".join(boxel_prefix(k) for k in self.keys[1:])
                     ) if len(self.keys) > 1 else ""

    def variant(self, n2: int) -> Tuple[Optional[str], str, bool]:
        """(name to probe, its boxel key, already known) - the
        first label whose name is neither known nor marked
        'not there'; None when every label was ruled out."""
        for (s, b), k in zip(self.labels, self.keys):
            nm = make_name(s, self.mc, b, n2)
            if nm in self.cx.known_names:
                return None, k, True
        for (s, b), k in zip(self.labels, self.keys):
            nm = make_name(s, self.mc, b, n2)
            if nm not in self.cx.absent:
                return nm, k, False
        return None, self.key, False


Label = Tuple[str, Tuple[int, int, int]]          # (sector, boxel index in it)


def _observed_labels(near_rows: Sequence[Any]) -> Dict[Tuple[int, Tuple[int, int, int]], List[Label]]:
    """Names a physical boxel was really seen under (4.10): where the
    surface of a hand-authored sector cuts a boxel, its systems carry
    either label; a name some source or the journal gave with a
    position is proof, so it is tried first."""
    observed: Dict[Tuple[int, Tuple[int, int, int]], List[Label]] = {}
    for r in near_rows:
        p = parse_name(r["name"])
        if p is None or r["x"] is None:
            continue
        g = boxel_index_of_coords(r["x"], r["y"], r["z"], p.mc)
        lab = (p.sector, tuple(p.boxel))
        lst = observed.setdefault((p.mc, g), [])
        if lab not in lst:
            lst.append(lab)
    return observed


def _proof_boxels(known_rows: Sequence[Any]) -> Tuple[Set[str], Set[str]]:
    """Boxels the game client proved a system in, and boxels some
    database knows - a hit counts only where no database knew it."""
    client_boxels: Set[str] = set()
    db_boxels: Set[str] = set()
    for r in known_rows:
        p = parse_name(r["name"])
        if p is None:
            continue
        src = {v for v in (r["sources"] or "").split(",") if v}
        if src & NOT_CLIENT:
            db_boxels.add(p.boxel_key)
        elif src & CLIENT_SOURCES:
            client_boxels.add(p.boxel_key)
    return client_boxels, db_boxels


def _calib_hit(cx: "_Context", keys: Sequence[str]) -> bool:
    """A hit of the prospect calibration: the client proved a system where
    no database knew one - now, or (FX4) when a check asked before the
    databases learnt it (absence proof). Up to FX4 the second never
    counted: EDSM, Spansh and EDD learn a visited system within days, so
    the hits stayed 0 (FX1 measurement, 18.11.2026)."""
    if any(k in cx.proof_boxels for k in keys):
        return True
    return any(k in cx.client_boxels for k in keys) and not any(k in cx.db_boxels for k in keys)


EXIST_KIND = {K_EMPTY: "empty", K_PROBE: "next", K_GAP: "gap"}     # LN1: existmodel.KINDS


def log_test(db: Any, t: Target, outcome: bool, source: str) -> bool:
    """LN1: keep the outcome of a probe target's slot test with the chance
    the plan gave it (SystemDB.log_exist). True when stored."""
    if t.mc is None or t.kind not in EXIST_KIND or not hasattr(db, "log_exist"):
        return False
    return db.log_exist(t.name, t.mc, EXIST_KIND[t.kind], t.p, outcome, source)


def _region(acc: _Plan, pos: Sequence[float]) -> Optional[int]:
    """LN1: the codex region of a boxel centre (None without the map)."""
    if acc.region_of is None:
        return None
    try:
        got = acc.region_of(*pos)
    except Exception:
        return None
    return got[0] if isinstance(got, tuple) else got


def _chance(acc: _Plan, t: Target, kind: str, depth: int = 1) -> Target:
    """LN1: the learnt chance of a find for a probe target (None without a model)."""
    if acc.exist is not None:
        t.region = _region(acc, (t.x, t.y, t.z))
        t.p = acc.exist.p_slot(kind, t.mc, t.region, depth)
    return t


def _gaps_and_probes(acc: _Plan, b: _Boxel, bdist: float, bcenter: Tuple[float, float, float],
                     list_end: Optional[int], closed: bool, probe_depth: int) -> None:
    """The gap targets below the highest known number (or the list end) and,
    in a boxel not closed, probe targets above it."""
    mc, gidx = b.mc, b.gidx
    top = max(b.known) if b.known else -1
    upper = max(top, list_end - 1) if list_end is not None else top
    for n2 in range(0, upper + 1):
        if n2 in b.known:
            continue
        nm, k, _ = b.variant(n2)
        if nm is None:
            continue
        t = _chance(acc, Target(nm, K_GAP, bdist, mc, k, n2, bcenter, detail=b.also,
                                id64=id64_of_slot(mc, gidx, n2)), "gap")
        if list_end is not None and n2 < list_end and t.p is not None:
            t.p = 1.0                    # below the map's list end: it exists, nobody knows it
        acc.targets.append(t)
        acc.counts[K_GAP] += 1

    if not closed:
        for d in range(1, probe_depth + 1):
            nm, k, _ = b.variant(top + d)
            if nm is None:
                continue
            acc.targets.append(_chance(acc, Target(nm, K_PROBE, bdist, mc, k, top + d, bcenter,
                                                   detail=b.also,
                                                   id64=id64_of_slot(mc, gidx, top + d)), "next", d))
            acc.counts[K_PROBE] += 1


def list_end_hint(left: int, also: str, prefix: str) -> str:
    """The status tail after "list ends at": the gaps nobody knows - and
    where a hand-authored sector cuts the boxel (also: a target's "also
    named: ..." detail), that they may be listed under that other name,
    as its systems share the boxel's numbers (user 05.12.: Oochoxt IK-C
    d14 and Col 121 Sector GG-W d2)."""
    if not left:
        return ""
    out = ", %d in the list nobody knows: pick them in the map" % left
    tag = "also named: "
    other = [p.strip() for p in also[len(tag):].split(",")] if also.startswith(tag) else []
    other = [p for p in other if p and p != prefix]
    if other:
        out += " - or under %s (the same boxel)" % " / ".join(other)
    return out


PROBE_WEIGHT = 10.0      # FX4: pseudo-probes a mass code needs to outweigh the average
PROBE_MIN_HITS = 2       # below this the misses alone decide (F4) ...
PRIOR_RATE = 0.02        # ... against the hit rate measured before (18.11.2026: 4 of 332)
PRIOR_WEIGHT = 50.0      # ... worth this many probes
PRIOR_MIN_N = 30         # ... and only for a mass code probed this often


def probe_factors(outcomes: Dict[int, Sequence[int]]) -> Dict[int, float]:
    """
    FX4 (5.0): how much better or worse than average a galaxy map probe of
    each mass code paid, from the probes' own outcomes ({mc: [hits, n]},
    SystemDB.probe_outcomes): rate_mc = (hits + W * rate) / (n + W),
    factor = rate_mc / rate, W = PROBE_WEIGHT. {} (all alike) before
    PROBE_MIN_HITS hits. Measured 18.11.2026: mass code a 2 of 319, b 2 of
    13 - a probe in b paid about 25 times as often. F4 (5.1.0): below
    PROBE_MIN_HITS hits a mass code probed PRIOR_MIN_N times or more is
    judged by its misses against PRIOR_RATE.
    """
    hits = sum(int(v[0]) for v in outcomes.values())
    n = sum(int(v[1]) for v in outcomes.values())
    if hits < PROBE_MIN_HITS:
        # F4 (5.1.0): without hits the misses still tell - 317 probes in mass
        # code a without one find put it behind b and c (before: every mass
        # code alike until two hits, which never came)
        return {mc: ((h + PRIOR_WEIGHT * PRIOR_RATE) / (k + PRIOR_WEIGHT)) / PRIOR_RATE
                for mc, (h, k) in outcomes.items() if int(k) >= PRIOR_MIN_N}
    if n <= 0:
        return {}
    rate = (hits + 1.0) / (n + 2.0)
    return {mc: ((h + PROBE_WEIGHT * rate) / (k + PROBE_WEIGHT)) / rate
            for mc, (h, k) in outcomes.items()}


def _queues(targets: List[Target], boxel_score: Dict[str, float],
            mc_factor: Optional[Dict[int, float]] = None
            ) -> Tuple[List[Target], List[Target], List[Target], List[Target]]:
    """The flight, probe and check queues of a sorted target list, and the
    flight targets held back for an own permit mark (WF4b); probes
    ordered by distance per expected find (neighbourhood score and, FX4,
    the mass code's own probe outcomes)."""
    flight, held = without_marked([t for t in targets if t.kind in FLIGHT_KINDS], permitmarks.index().match)
    # Probes are grouped per boxel: one galaxy map search shows the whole
    # boxel at once, so working boxel by boxel is far cheaper than hopping
    # between them in pure distance order.
    probe = [t for t in targets if t.kind in PROBE_KINDS]
    for t in probe:
        t.score = boxel_score.get(t.boxel_key or "", 0.0)
    order_probes(probe, mc_factor, permitmarks.index().match)     # WF4: own permit marks last (one stat)
    check = [t for t in targets if t.kind == K_CHECK]
    return flight, probe, check, held


HERE_LY = 0.5          # a target this close to the origin is the system you are in: no jump


def without_marked(flight: List[Target], marked: Optional[Callable[..., Any]]
                   ) -> Tuple[List[Target], List[Target]]:
    """
    WF4b (5.6.0, user 20.12.2026): no jump is planned to a system the
    commander marked as permit-locked (FIS GALAXY, system or whole sector) -
    it is known to be blocked. Returns (kept, held back), both in order.

    The system you are in stays (dist_origin below HERE_LY): its scans need
    no jump. marked(name, id64) is permitmarks.index().match - one stat.
    """
    if marked is None:
        return list(flight), []
    kept: List[Target] = []
    held: List[Target] = []
    for t in flight:
        here = t.dist_origin is not None and t.dist_origin < HERE_LY
        (held if not here and marked(t.name, t.id64) else kept).append(t)
    return kept, held


def boxel_finds(probe: Sequence[Target]) -> Dict[str, float]:
    """LN2: per boxel the chance that one galaxy map look there shows a
    system no database knew - 1 - prod(1 - p) over its candidates (the
    look lists the whole boxel). Only targets with a learnt chance."""
    miss: Dict[str, float] = {}
    for t in probe:
        if t.p is not None:
            k = t.boxel_key or t.name
            miss[k] = miss.get(k, 1.0) * (1.0 - min(max(t.p, 0.0), 1.0))
    return {k: 1.0 - v for k, v in miss.items()}


def order_probes(probe: List[Target], mc_factor: Optional[Dict[int, float]] = None,
                 marked: Optional[Callable[..., Any]] = None) -> List[Target]:
    """
    Sort the probe queue in place by distance per expected find, boxel by
    boxel (one galaxy map search shows the whole boxel, so working boxel by
    boxel is far cheaper than hopping between them in distance order):

        LN2, with the learnt chances:  distance / (P(find in the boxel) * (1 + score))
        before (and without them):     distance / (1 + score) / mass code factor (FX4)

    score is the boxel's neighbourhood score (ProspectMap, calibrated), the
    distance the nearest candidate's from the commander (dist_origin) - so
    after every jump the same call orders the queue from the new place.

    WF4: marked(name, id64) - the commander's own permit marks - puts the
    probes the galaxy map shows as permit-locked last: a probe is a galaxy
    map search, and there it finds nothing (the NAV panel sweep does).
    """
    rank: Dict[str, float] = {}
    for t in probe:
        k = t.boxel_key or t.name
        if k not in rank or t.dist_origin < rank[k]:
            rank[k] = t.dist_origin
    finds = boxel_finds(probe)
    mcf = mc_factor or {}

    def cost(t: Target) -> float:
        k = t.boxel_key or t.name
        if k in finds:
            return rank[k] / max(finds[k] * (1.0 + t.score), 1e-9)
        return rank[k] / (1.0 + t.score) / mcf.get(t.mc, 1.0)

    # a boxel twice as far but three times as likely wins; at the same cost
    # (both where you are) the likelier first
    blocked = {t.name for t in probe if marked(t.name, t.id64)} if marked else set()
    probe.sort(key=lambda t: (t.name in blocked, cost(t), -finds.get(t.boxel_key or t.name, 0.0), t.boxel_key or "",
                              t.n2 if t.n2 is not None else 0))
    return probe


def swept(center: Sequence[float], mc: int, sweeps: Sequence[Dict[str, Any]]) -> bool:
    """LN2: True when a finished NAV panel sweep showed this whole boxel:
    its centre plus half its diagonal inside the sweep's range minus the
    margin (panelsweep.fully_inside, for a boxel centre)."""
    half = boxel_size(mc) * math.sqrt(3) / 2
    for s in sweeps:
        if math.dist(tuple(center), (s["x"], s["y"], s["z"])) + half <= s["radius"] - s["margin"]:
            return True
    return False


class Planner:
    """Plans a survey sphere from the database: boxel gaps, probes, known
    systems to visit and to survey, sorted into the work queues."""
    def __init__(self, db: SystemDB):
        self.db = db

    # --------------------------------------------------------------------- api
    def build(self, center: Sequence[float], radius: float,
              masscodes: Sequence[int] = (0, 1, 2, 3),
              probe_depth: int = 2, include_empty: bool = True,
              include_tasks: bool = True, limit: int = 20000,
              origin: Optional[Sequence[float]] = None, exist: Any = None,
              region_of: Any = None) -> Dict[str, object]:
        """
        origin is the commander's current position. Targets are ordered by
        distance from there, so when you are outside the sphere the queue
        leads you back in by the shortest hop. exist (LN1): the learnt
        existence model - every probe target gets its chance p; region_of
        gives a boxel centre's codex region for it.
        """

        center = tuple(center)
        cx = self._context(center, radius, masscodes)
        acc = _Plan()
        acc.exist, acc.region_of = exist, region_of
        acc.sweeps = self.db.panel_sweeps() if hasattr(self.db, "panel_sweeps") else []
        self._known_targets(cx, acc, center)

        # --- 2./3./4. boxel analysis ----------------------------------------
        for mc in masscodes:
            for gidx in boxels_in_sphere(mc, center, radius):
                self._boxel(cx, acc, mc, gidx, center, probe_depth, include_empty)

        # --- 5. outstanding work in systems already visited -----------------
        if include_tasks:
            self._task_targets(acc, center, radius)

        boxel_score: Dict[str, float] = {}
        for key, (mc, raw) in acc.raw_score.items():
            boxel_score[key] = acc.calib.score(mc, raw)

        targets = acc.targets
        set_origin(targets, origin if origin is not None else center)
        targets.sort(key=lambda t: (int(t.dist_origin // 5), PRIORITY[t.kind],
                                    t.dist_origin, t.n2 if t.n2 is not None else 0))
        if len(targets) > limit:
            targets = targets[:limit]
        outcomes = self.db.probe_outcomes() if hasattr(self.db, "probe_outcomes") else {}
        mc_factor = probe_factors(outcomes)
        flight, probe, check, held = _queues(targets, boxel_score, mc_factor)

        return {
            "center": center, "radius": radius,
            "targets": targets,
            "flight": flight, "probe": probe, "check": check,
            "permit_held": [t.name for t in held],          # WF4b: own permit mark, no jump planned
            "counts": acc.counts,
            "known": len(cx.known_rows),
            "visited": len(cx.visited),
            "boxel_total": acc.boxel_total,
            "boxel_unexplored": acc.boxel_unknown,
            "boxel_closed": acc.boxel_closed,
            "boxel_open": acc.boxel_open,
            "boxel_untested": acc.boxel_untested,
            "boxel_swept": acc.boxel_swept,
            "boxel_offband": acc.boxel_offband,
            "boxel_offband_probe": acc.boxel_offband_probe,
            "probed_sample": acc.probed,
            "boxel_score": boxel_score,
            "prospect_learning": acc.calib.summary(),
            "prospect_outcomes": acc.calib.outcomes(),
            "prospect_active": acc.calib.active(),
            "probe_outcomes": {MASSCODES[k]: list(v) for k, v in sorted(outcomes.items())},
            "probe_factor": {MASSCODES[k]: round(v, 2) for k, v in sorted(mc_factor.items())},
            "masscodes": list(masscodes),
            "sectors_missing": sorted(acc.sectors_missing),
        }

    def _context(self, center: Tuple[float, ...], radius: float,
                 masscodes: Sequence[int]) -> "_Context":
        """What the plan reads from the database once: known systems, names
        marked absent, filled slots, the neighbourhood and its labels."""
        cx = _Context()
        cx.absent = self.db.absent_set()
        cx.known_rows = self.db.sphere(center, radius)
        cx.known_names = {r["name"] for r in cx.known_rows}
        cx.visited = {r["name"] for r in cx.known_rows if r["visited"]}
        cx.boxel_n2 = self.db.boxel_n2_map()
        # 4.10: slots filled under any name (a catalogue star is n2 = 0 of
        # its boxel just the same), by physical boxel, from every id64
        cx.slots = self.db.slot_map()
        # neighbourhood reaches one boxel beyond the sphere
        margin = radius + boxel_size(max(masscodes) if masscodes else 0) * 2
        near_rows = self.db.sphere(center, margin)
        cx.pmap = ProspectMap(near_rows, masscodes)
        cx.observed = _observed_labels(near_rows)
        cx.ha_near = ha_regions_near(center, margin)
        cx.client_boxels, cx.db_boxels = _proof_boxels(cx.known_rows)
        # FX4: boxels a check found in no database before they were learnt
        names = getattr(self.db, "absence_names", None)
        cx.proof_boxels = {p.boxel_key for p in map(parse_name, names() if names else ()) if p}
        heights = getattr(self.db, "mc_heights", None)
        cx.a_bands = height_bands(heights(0)) if heights else None
        return cx

    @staticmethod
    def _known_targets(cx: "_Context", acc: "_Plan", center: Tuple[float, ...]) -> None:
        """--- 1. known but unvisited systems."""
        for r in cx.known_rows:
            if r["visited"] or r["name"].startswith("#"):
                continue
            d = math.dist((r["x"], r["y"], r["z"]), center)
            p = parse_name(r["name"])
            kind = K_NEW
            acc.targets.append(Target(r["name"], kind, d,
                                      mc=p.mc if p else None,
                                      boxel_key=p.boxel_key if p else None,
                                      n2=p.n2 if p else None,
                                      pos=(r["x"], r["y"], r["z"]),
                                      id64=r["id64"]))
            acc.counts[kind] += 1

    def _boxel(self, cx: "_Context", acc: "_Plan", mc: int, gidx: Sequence[int],
               center: Tuple[float, ...], probe_depth: int, include_empty: bool) -> None:
        """One physical boxel: its labels, what is known in it, whether it is
        closed - and its empty-boxel, gap and probe targets."""
        acc.boxel_total += 1
        per_sector = 128 >> mc
        # every label this physical boxel can carry: computed
        # (procedural sector, hand-authored spheres cutting it) and
        # seen; a seen label goes first
        labels = boxel_labels(gidx, mc, self.db.sectors.resolve, cx.ha_near)
        seen = cx.observed.get((mc, tuple(gidx)), [])
        labels = ([lab for lab in seen if lab in labels]
                  + [lab for lab in seen if lab not in labels]
                  + [lab for lab in labels if lab not in seen])
        if not labels:
            acc.sectors_missing.add(tuple(g // per_sector for g in gidx))
            return
        b = _Boxel(mc, gidx, labels, cx)
        b.known = set(cx.slots.get((mc, tuple(gidx)), set()))
        # the system number n2 is shared by all labels of a boxel
        for k in b.keys:
            b.known |= cx.boxel_n2.get(k, set())
        bcenter = boxel_center(gidx, mc)
        bdist = math.dist(bcenter, center)

        raw = cx.pmap.score(mc, gidx)
        for k in b.keys:
            acc.raw_score[k] = (mc, raw)
        probe0, key0, _ = b.variant(0)
        if _calib_hit(cx, b.keys):
            acc.calib.add(mc, raw, True)
        elif not b.known and probe0 is None:
            acc.calib.add(mc, raw, False)

        closed, list_end = self._boxel_end(b)
        if closed:
            acc.boxel_closed += 1
            acc.probed.setdefault(mc, []).append(len(b.known))
        elif b.known:
            acc.boxel_open += 1
        else:
            acc.boxel_untested += 1

        if acc.sweeps and swept(bcenter, mc, acc.sweeps):
            acc.boxel_swept += 1          # LN2: the panel listed every system here
            return
        if mc == 0 and not b.known and _off_band(acc, cx, b, bcenter):
            return
        if not b.known and not list_end:          # None, or empty (end 0)
            acc.boxel_unknown += 1
            if include_empty and probe0 is not None:
                acc.targets.append(_chance(acc, Target(probe0, K_EMPTY, bdist, mc, key0, 0, bcenter,
                                                       detail=b.also,
                                                       id64=id64_of_slot(mc, gidx, 0)), "empty"))
                acc.counts[K_EMPTY] += 1
            return
        _gaps_and_probes(acc, b, bdist, bcenter, list_end, closed, probe_depth)

    def _boxel_end(self, b: "_Boxel") -> Tuple[bool, Optional[int]]:
        """(closed, list end) of a boxel."""
        # closed only when every label's list was seen to its end -
        # and an end at or below a system that exists is no end (an
        # old "not there" on a catalogue star's slot, 4.10)
        ends = [self.db.boxel_end(k) for k in b.keys]
        top_known = max(b.known) if b.known else -1
        closed = all(e is not None and e > top_known for e in ends)
        # the galaxy map's list end ("list ends at"): every slot below
        # it exists - the ones nobody knows yet are certain gaps
        list_end = max([e for e in ends if e is not None and e > top_known],
                       default=None)
        return closed, list_end

    def _task_targets(self, acc: "_Plan", center: Tuple[float, ...], radius: float) -> None:
        """--- 5. outstanding work in systems already visited."""
        for t in self.db.unfinished_systems(center, radius):
            sc, bc = t["fss"]
            if bc and sc < bc:
                acc.targets.append(Target(t["name"], K_SCAN, t["dist"],
                                          detail="%d/%d bodies" % (sc, bc),
                                          id64=t["id64"]))
                acc.counts[K_SCAN] += 1
            if t["dss"]:
                acc.targets.append(Target(t["name"], K_DSS, t["dist"],
                                          detail="%d bodies: %s" % (
                                              len(t["dss"]), ", ".join(t["dss"][:3])),
                                          id64=t["id64"]))
                acc.counts[K_DSS] += 1
            if t["bio"]:
                acc.targets.append(Target(t["name"], K_BIO, t["dist"],
                                          detail="%d bodies: %s" % (
                                              len(t["bio"]), ", ".join(t["bio"][:3])),
                                          id64=t["id64"]))
                acc.counts[K_BIO] += 1

    # ------------------------------------------------------------- statistics
    def statistics(self, plan: Dict[str, object]) -> Dict[str, object]:
        """
        Turn a plan into an honest picture of the area:

          known      systems in the database inside the sphere
          visited    of those, actually flown to
          surveyed   visited, FSS complete and nothing left to map or sample
          certain    boxel gaps - they exist, no database has them
          estimate   statistical guess for boxels nobody has ever probed,
                     derived from the fill rate measured in this very sphere
          coverage   share of the estimated total that is already visited
        """
        db = self.db
        center, radius = plan["center"], plan["radius"]
        rows = db.sphere(center, radius)
        known = len(rows)
        visited = sum(1 for r in rows if r["visited"])

        surveyed = first_disc = 0
        bodies = mapped = 0
        for r in rows:
            if not r["visited"] or not r["id64"]:
                continue
            p = db.system_progress(r["id64"])
            bodies += p["scanned"]
            mapped += p["mapped"]
            first_disc += p["new_discoveries"]
            complete_fss = p["fss_complete"] or (
                p["body_count"] and p["scanned"] >= p["body_count"])
            if complete_fss and not p["dss_open"] and not p["bio_open"]:
                surveyed += 1

        certain = plan["counts"].get(K_GAP, 0)

        # Estimate for boxels nobody has ever probed. The sample is only the
        # boxels WE probed to the end - anything taken from a database is
        # biased, because it is listed precisely because a system was found
        # there. Below MIN_SAMPLE the estimate is refused rather than faked.
        MIN_SAMPLE = 20
        per_mc = {}
        probed = plan.get("probed_sample") or {}
        sample_total = 0
        for mc in plan.get("masscodes", []):
            samples = probed.get(mc) or []
            n = len(samples)
            sample_total += n
            nonempty = sum(1 for v in samples if v > 0)
            per_mc[MASSCODES[mc]] = {
                "probed": n,
                "nonempty": nonempty,
                "fill_rate": (nonempty / n) if n else 0.0,
                "avg_systems": (sum(samples) / nonempty) if nonempty else 0.0,
            }
        untested = plan.get("boxel_untested", 0)
        estimate = 0.0
        estimate_valid = sample_total >= MIN_SAMPLE
        if estimate_valid and untested:
            weight = sum(v["probed"] for v in per_mc.values()) or 1
            per_boxel = sum(v["fill_rate"] * v["avg_systems"] * v["probed"]
                            for v in per_mc.values()) / weight
            estimate = untested * per_boxel

        total_est = known + certain + estimate
        open_probes = len(plan["probe"])
        open_flight = len(plan["flight"])
        finished = (open_flight == 0 and open_probes == 0
                    and not plan["sectors_missing"])

        # How long a system actually takes, from the bodies we have on record.
        per_sys = []
        for r in rows:
            if not r["visited"] or not r["id64"]:
                continue
            n = len(db.bodies_of(r["id64"]))
            if n:
                per_sys.append(n)
        avg_bodies = (sum(per_sys) / len(per_sys)) if per_sys else 0.0

        cov = db.source_coverage(center, radius)
        scores = sorted((plan.get("boxel_score") or {}).items(),
                        key=lambda kv: -kv[1])
        hot = [(k, v) for k, v in scores if v >= 2.0]

        return {
            "source_coverage": cov,
            "prospect_learning": plan.get("prospect_learning") or [],
            "prospect_outcomes": plan.get("prospect_outcomes") or 0,
            "prospect_active": bool(plan.get("prospect_active")),
            "hot_boxels": hot[:10],
            "hot_count": len(hot),
            "avg_bodies": avg_bodies,
            "systems_measured": len(per_sys),
            "known": known,
            "visited": visited,
            "surveyed": surveyed,
            "certain_unknown": certain,
            "estimated_unknown": estimate,
            "estimate_valid": estimate_valid,
            "estimate_sample": sample_total,
            "total_estimate": total_est,
            "coverage_pct": (100.0 * visited / total_est) if total_est else 0.0,
            "survey_pct": (100.0 * surveyed / total_est) if total_est else 0.0,
            "bodies_scanned": bodies,
            "bodies_mapped": mapped,
            "first_discoveries": first_disc,
            "boxel_total": plan["boxel_total"],
            "boxel_closed": plan["boxel_closed"],
            "boxel_open": plan["boxel_open"],
            "boxel_untested": plan["boxel_untested"],
            "boxel_pct": (100.0 * plan["boxel_closed"] / plan["boxel_total"]
                          if plan["boxel_total"] else 0.0),
            "per_masscode": per_mc,
            "open_flight": open_flight,
            "open_probes": open_probes,
            "finished": finished,
        }

    @staticmethod
    def stats_table(st: Dict[str, object]) -> List[Tuple[str, List[Tuple[str, str]]]]:
        """
        The statistics as titled tables of (label, value).

        Only what actually informs the next decision is here. Percentages are
        clamped to 100: coverage is measured against an estimate, and an
        estimate that turns out low must not produce "112% explored".
        """
        def pct(v: float) -> str:
            return "%.1f%%" % max(0.0, min(100.0, v))

        cov = st.get("source_coverage") or {}
        out = []

        out.append(("Progress in this sphere", [
            ("Systems known", "%d" % st["known"]),
            ("Visited", "%d  (%s)" % (st["visited"], pct(st["coverage_pct"]))),
            ("Fully surveyed", "%d  (%s)" % (st["surveyed"], pct(st["survey_pct"]))),
            ("Still to fly", "%d" % st["open_flight"]),
            ("Still to check", "%d" % st["open_probes"]),
        ]))

        est = ("%.0f" % st["estimated_unknown"]) if st["estimate_valid"] else "?"
        total = ("~%.0f" % st["total_estimate"] if st["estimate_valid"]
                 else ">=%.0f" % st["total_estimate"])
        # 5.0.1 (feedback 2): a gap is a system no database knows - whether
        # anyone was ever there is not known, so it is not called undiscovered
        out.append(("Systems in no database", [
            ("Certain (boxel gaps)", "%d" % st["certain_unknown"]),
            ("Estimated further", est),
            ("Estimated total here", total),
            ("Boxels closed", "%d of %d  (%s)"
             % (st["boxel_closed"], st["boxel_total"], pct(st["boxel_pct"]))),
            ("Boxels never probed", "%d" % st["boxel_untested"]),
        ]))

        out.append(("What we contributed", [
            ("Bodies scanned", "%d" % st["bodies_scanned"]),
            ("Bodies mapped", "%d" % st["bodies_mapped"]),
            ("First discoveries", "%d" % st["first_discoveries"]),
        ]))

        if cov.get("total"):
            per = cov["per_source"]
            rows = [(k, "%d" % v) for k, v in per.items()]
            rows.append(("Only one source knows it",
                         "%d  (%s)" % (cov["by_count"].get(1, 0),
                                       pct(cov["disagreement_pct"]))))
            if cov["disagreement_pct"] >= 15:
                rows.append(("Verdict", "thin reporting - good odds here"))
            out.append(("Database coverage", rows))

        if st.get("prospect_outcomes"):
            rows = []
            for b in st.get("prospect_learning") or []:
                if not b["n"]:
                    continue
                band = ("score %.0f+" % b["from"] if b["to"] is None
                        else "score %.0f-%.0f" % (b["from"], b["to"]))
                rows.append((band, "%d of %d held a system (%.0f-%.0f%%)%s"
                             % (b["hits"], b["n"], 100 * b["low"], 100 * b["high"],
                                ", thin" if b["thin"] else "")))
            rows.append(("Used for", "probe order - thin bands lean on the formula"
                         if st.get("prospect_active") else
                         "nothing yet - the formula orders the probes until %d of them "
                         "held a system" % LEARN_MIN_HITS))
            out.append(("Prospecting learnt from your probes", rows))

        return out

    @staticmethod
    def stats_lines(st: Dict[str, object]) -> List[str]:
        """Compact rendering for the panel."""
        if st["estimate_valid"]:
            guess = "estimated %.0f more (sample %d boxels)" % (
                st["estimated_unknown"], st["estimate_sample"])
            total = "total ~%.0f" % st["total_estimate"]
        else:
            guess = "estimate needs %d more probed boxels" % (
                20 - st["estimate_sample"])
            total = "total >= %d" % st["total_estimate"]
        L = [
            "known %d | visited %d | fully surveyed %d"
            % (st["known"], st["visited"], st["surveyed"]),
            "certain unknown %d | %s | %s" % (st["certain_unknown"], guess, total),
            "coverage %.1f%% visited | %.1f%% surveyed"
            % (st["coverage_pct"], st["survey_pct"]),
            "boxels %d closed / %d open / %d never probed  (of %d, %.0f%% done)"
            % (st["boxel_closed"], st["boxel_open"], st["boxel_untested"],
               st["boxel_total"], st["boxel_pct"]),
            "bodies %d scanned, %d mapped | first discoveries %d"
            % (st["bodies_scanned"], st["bodies_mapped"], st["first_discoveries"]),
            "open: %d flight, %d probes" % (st["open_flight"], st["open_probes"]),
        ]
        cov = st.get("source_coverage") or {}
        if cov.get("total"):
            per = cov["per_source"]
            L.append("sources: " + ", ".join("%s %d" % (k, v) for k, v in per.items())
                     + " | only one knows it: %d (%.0f%%)"
                     % (cov["by_count"].get(1, 0), cov["disagreement_pct"]))
            if cov["disagreement_pct"] >= 15:
                L.append("thin reporting here - good odds for systems no database knows")
        if st.get("systems_measured"):
            L.append("systems: %.1f bodies each on average (%d measured)"
                     % (st["avg_bodies"], st["systems_measured"]))
        if st.get("hot_count"):
            top = ", ".join("%s %.1f" % (k, v) for k, v in st["hot_boxels"][:3])
            L.append("promising boxels: %d  (top: %s)" % (st["hot_count"], top))
        if st["finished"]:
            L.append("AREA COMPLETE - safe to move to the next sphere")
        return L

    # ----------------------------------------------------------------- output
    @staticmethod
    def summary(plan: Dict[str, object]) -> str:
        """The plan as text for the log: sphere, known systems, boxels, the
        queues."""
        c = plan["counts"]
        L = []
        L.append("sphere r=%.0f ly around (%.2f, %.2f, %.2f)"
                 % (plan["radius"], *plan["center"]))
        L.append("  known systems       : %d (visited %d)" % (plan["known"], plan["visited"]))
        L.append("  boxels in sphere    : %d (without a known system %d)"
                 % (plan["boxel_total"], plan["boxel_unexplored"]))
        L.append("  --- work queue ---")
        for k in sorted(c, key=lambda x: PRIORITY[x]):
            if c[k]:
                L.append("  %-8s %6d   %s" % (k, c[k], LABEL[k]))
        if plan.get("boxel_offband"):
            L.append("  outside the a band  : %d mass-code-a boxels (no a-system known at that height),"
                     " %d of them kept as probes" % (plan["boxel_offband"], plan.get("boxel_offband_probe", 0)))
        if plan.get("boxel_swept"):
            L.append("  swept by NAV panel  : %d boxels (no slot asked there)" % plan["boxel_swept"])
        L.append("  flight targets      : %d" % len(plan["flight"]))
        L.append("  galaxy map probes   : %d" % len(plan["probe"]))
        L.append("  total               : %d" % len(plan["targets"]))
        if plan["sectors_missing"]:
            L.append("  ! %d sectors have no name mapping - no system is known there yet."
                     % len(plan["sectors_missing"]))
        return "\n".join(L)

    @staticmethod
    def boxel_prefixes(plan: Dict[str, object], limit: int = 100
                       ) -> List[Tuple[str, float, int]]:
        """
        Fastest manual route: one search prefix per boxel in the galaxy map.
        The result list shows every system of that boxel at once.
        """
        agg: Dict[str, List[float]] = {}
        for t in plan["targets"]:
            if not t.is_speculative or not t.boxel_key:
                continue
            e = agg.setdefault(t.boxel_key, [t.dist, 0])
            e[0] = min(e[0], t.dist)
            e[1] += 1
        rows = [(boxel_prefix(k), v[0], int(v[1])) for k, v in agg.items()]
        rows.sort(key=lambda r: r[1])
        return rows[:limit]

    @staticmethod
    def export_csv(plan: Dict[str, object], path: str) -> int:
        """Write the plan's targets to a CSV file (semicolons); returns how
        many rows."""
        import csv
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["kind", "system", "distance_ly", "masscode", "boxel", "n2",
                        "x", "y", "z", "uncertainty_ly", "detail"])
            for t in plan["targets"]:
                w.writerow([t.kind, t.name, round(t.dist, 2),
                            MASSCODES[t.mc] if t.mc is not None else "",
                            t.boxel_key or "", t.n2 if t.n2 is not None else "",
                            t.x if t.x is not None else "",
                            t.y if t.y is not None else "",
                            t.z if t.z is not None else "",
                            round(t.uncertainty, 1), t.detail])
        return len(plan["targets"])


# ---------------------------------------------------------------------------
# Route plotting as a probe: where to plot a NavRoute to
# ---------------------------------------------------------------------------
#
# Every route plotted in the game writes NavRoute.json with every hop - name,
# SystemAddress and exact position, straight from the game's own galaxy, also
# for systems that are in no database. The plugin harvests those hops. So
# the direction of a plot decides what it finds: a route whose straight line
# runs through boxels nobody has probed turns each hop into a fair chance of
# an unknown system - without a single galaxy map search.
#
# The commander plots the route themselves (one action, nothing automated); this
# only picks a target worth plotting to.

def _corridor_hits(ab: Sequence[float], rel: Sequence[Tuple[float, float, float, float]],
                   half: float) -> Tuple[int, float]:
    """(boxels, value) within `half` ly of the line from the origin to ab.
    rel: (x, y, z, weight) of the boxel centres, seen from the origin. The two
    ends of the line (2 % each) do not count.
    PB3 (5.6.0): plain arithmetic - this loop runs some 10 000 times after a
    jump, on a worker, and took the time from EDMC's main thread."""
    dx, dy, dz = ab
    # cheap box test first: only boxels inside the line's bounding box (plus
    # the corridor width) can be close enough to it
    x0, x1 = min(0.0, dx) - half, max(0.0, dx) + half
    y0, y1 = min(0.0, dy) - half, max(0.0, dy) + half
    z0, z1 = min(0.0, dz) - half, max(0.0, dz) + half
    length2, half2 = dx * dx + dy * dy + dz * dz, half * half
    hit, value = 0, 0.0
    for x, y, z, weight in rel:
        if x0 <= x <= x1 and y0 <= y <= y1 and z0 <= z <= z1:
            t = (x * dx + y * dy + z * dz) / length2
            if 0.02 < t < 0.98:
                x, y, z = x - t * dx, y - t * dy, z - t * dz
                if x * x + y * y + z * z <= half2:
                    hit += 1
                    value += weight
    return hit, value


def bundled_probe_prefix(probe: Sequence["Target"], n: int = 5) -> Tuple[str, List[str]]:
    """
    One galaxy-map search prefix for several of the next probe boxels.

    Boxels of one sector, letter group and mass code differ only in their
    n1 digits ("Synuefe VA-I b2", "Synuefe VA-I b3"), so the key without its
    digits - "Synuefe VA-I b" - lists them all in one search (and the other
    b boxels of VA-I as well; the galaxy map sorts them by name). Looks at
    the next n distinct boxels of the queue and bundles those that share the
    first one's group; boxels of other groups are left for later - a shorter
    common prefix would list a whole sector. Grouping by the full key text
    keeps sector names of several words ("Col 285 Sector ...") intact.
    Returns (prefix, bundled boxel keys); ("", []) for an empty queue.
    """
    keys: List[str] = []
    for t in probe:
        k = getattr(t, "boxel_key", None)
        if k and k not in keys:
            keys.append(k)
            if len(keys) >= max(1, n):
                break
    if not keys:
        return "", []
    group = keys[0].rstrip("0123456789")
    bundle = [k for k in keys if k.rstrip("0123456789") == group]
    if len(bundle) == 1:
        return boxel_prefix(keys[0]), bundle
    return group, bundle


def corridor_targets(origin: Sequence[float], candidates: Sequence[Dict[str, object]],
                     empties: Sequence[Tuple[float, float, float, float]],
                     jump_range: float, limit: int = 3,
                     min_dist: float = 30.0, max_dist: float = 250.0
                     ) -> List[Dict[str, object]]:
    """
    Rank plot targets by unprobed boxels along the way.

    origin      current position
    candidates  [{"name", "x", "y", "z"}] - systems with exact coordinates
    empties     [(x, y, z, prospect_score)] - centres of boxels never probed
    jump_range  laden max jump, ly

    Score = sum over the boxels in a narrow corridor (at most 20 ly either
    side of the straight line) of (1 + prospect). A route that runs a long
    way through promising, unprobed ground wins; void boxels count little.

    How many systems a plot yields is set by the hops, not by the corridor:
    a route plotted as "economical" makes more, shorter jumps and therefore
    harvests more systems than a "fastest" one. The UI says so.
    """
    jr = max(10.0, float(jump_range or 0.0))
    half = min(20.0, max(10.0, jr * 0.5))
    o = tuple(origin)
    rel = [(e[0] - o[0], e[1] - o[1], e[2] - o[2], 1.0 + float(e[3] or 0.0)) for e in empties]
    out = []
    for c in candidates:
        p = (float(c["x"]), float(c["y"]), float(c["z"]))
        d = math.dist(o, p)
        if d < min_dist or d > max_dist:
            continue
        jumps = max(1, math.ceil(d / jr))
        hit, value = _corridor_hits((p[0] - o[0], p[1] - o[1], p[2] - o[2]), rel, half)
        if not hit:
            continue
        out.append({"name": c["name"], "dist": d, "jumps": jumps,
                    "boxels": hit, "score": value, "pos": p})
    out.sort(key=lambda r: -r["score"])
    # do not offer three targets in the same direction
    picked: List[Dict[str, object]] = []
    for r in out:
        if all(_angle(o, r["pos"], q["pos"]) > 25.0 for q in picked):
            picked.append(r)
        if len(picked) >= limit:
            break
    return picked


def _angle(o, a, b) -> float:
    va = [a[i] - o[i] for i in range(3)]
    vb = [b[i] - o[i] for i in range(3)]
    na = math.sqrt(sum(v * v for v in va)) or 1.0
    nb = math.sqrt(sum(v * v for v in vb)) or 1.0
    cos = max(-1.0, min(1.0, sum(va[i] * vb[i] for i in range(3)) / (na * nb)))
    return math.degrees(math.acos(cos))
