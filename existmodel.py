# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
LN1 (5.2.0, user 05.12.): what every piece of existence evidence says about
the slots a sphere survey asks for - one counted model per mass code and
codex region.

The evidence, all from the plugin database. A slot test is a name the plan
asked for, with the outcome it got:

    exist_log   every probe candidate whose outcome came in since LN1, with
                the chance the plan gave it: confirmed (a galaxy map pick,
                a target, a NAV panel selection - 1) or ruled out (the
                galaxy map's "not there", a finished panel sweep - 0)
    absent      the "not there" names from before (misses only; phantoms -
                names a database knows - are none)
    edsm_names  a candidate EDSM knew by name (EN1): it exists, but it is
                no find - a miss for the chance of a find

Not counted as tests: systems a route passed or the commander picked
freely. They show what exists, never what does not - measured 05.12.: as
hits they made a probe look 50 % likely, against 4 of 332 probes that
paid. They still raise the highest number known in their boxel (the gaps
below it are asked for) and count in "met": the share of the systems the
client met that no database knew (absence proofs against client systems
a database reports).

Each outcome is a slot of one of three kinds, read against what the
databases knew of its boxel:

    empty   n2 = 0 of a boxel nobody knew a system in
    next    above the highest number a database knew there (the probe)
    gap     below it (the slot exists - but under this procgen name?)

p(kind, mc, region) counts hits and outcomes and leans on its broader cell
with W pseudo-outcomes: region -> mass code -> all mass codes -> a prior
(PRIOR, from the measurements before LN1). "~", a 95 % range (Wilson) and
"learnt from n" go with every value. Bias, said openly: before LN1 only
misses were kept, so the old outcomes pull the chances down; the slot
tests from LN1 on carry both.

Besides: the systems per boxel known (a lower bound: median and 90 %),
"met" (above) and the NAV panel's range seen (WF2).

A reset (learn_reset.json, part "exist") leaves out what came before it.
The reality check: exist_log keeps the chance a probe had when its
outcome came in; reality() sets the predicted against the measured share.

Pure module: no EDMC, no Tk, no network - the FIS loads it as well.
``query`` is any callable (sql, args) -> rows (sqlite3.Row or tuples in
the selected order).
"""

from __future__ import annotations

import calendar
import math
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__:
    from . import procgen
else:                                      # from the FIS
    import procgen  # type: ignore

KINDS = ("empty", "next", "gap")
W = 10.0                     # pseudo-outcomes a cell needs to outweigh its parent
# the root: (rate, weight) - next: FX4/F4 (18.11.2026: 4 of 332 probes paid);
# empty: an unknown boxel's first slot; gap: a slot below a known system
PRIOR = {"empty": (0.10, 20.0), "next": (0.02, 50.0), "gap": (0.80, 20.0)}
LEARNT_N = 30                # outcomes a mass code needs before its value counts as learnt
BANDS = (0.02, 0.05, 0.15)   # edges of the predicted chance in reality()
EXTERNAL = {"EDDiscovery", "Spansh", "EDSM", "external"}
CLIENT = {"navroute", "fsdtarget", "destination", "journal", "scan", "startjump", "fss",
          "inhabited", "carrier", "panel"}
MC_LETTERS = "abcdefgh"

Query = Callable[[str, Sequence[Any]], Iterable[Any]]
RegionOf = Callable[[float, float, float], Optional[int]]

__all__ = ["KINDS", "W", "PRIOR", "ExistModel", "build", "wilson", "kind_of", "ts_of"]


def wilson(k: float, n: float, z: float = 1.96) -> Tuple[float, float]:
    """95 % range of a share k of n (0..1 when n is 0)."""
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(max(0.0, p * (1 - p) / n + z * z / (4 * n * n))) / d
    return max(0.0, c - h), min(1.0, c + h)


def ts_of(v: Any) -> Optional[float]:
    """Unix time of a database time stamp (ISO "...Z" text or a number)."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(v)                    # a number kept as text (meta)
    except ValueError:
        pass
    try:
        return float(calendar.timegm(time.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def kind_of(n2: int, top: int) -> str:
    """The slot kind of number n2 in a boxel whose highest known number is
    top (-1: nothing known there)."""
    if top < 0:
        return "empty" if n2 == 0 else "next"
    return "next" if n2 > top else "gap"


def _row(r: Any, i: int, key: str) -> Any:
    try:
        return r[key]
    except (TypeError, IndexError, KeyError):
        return r[i]


def _srcs(v: Any) -> set:
    return {s for s in str(v or "").split(",") if s}


class ExistModel:
    """The counted cells and the side values (see the module text)."""

    def __init__(self) -> None:
        self.cells: Dict[Tuple[str, Any, Any], List[float]] = {}     # (kind, mc|"*", region|"*") -> [hits, n]
        self.tops: Dict[int, List[int]] = {}                        # mc -> known systems per boxel (top + 1)
        self.met: List[int] = [0, 0]                                 # client systems: [no database knew, n]
        self.edsm: List[int] = [0, 0]                                # EDSM by name: [knew, asked with a result]
        self.panel: Dict[str, Any] = {"range": None, "n": 0}
        self.log: List[Tuple[float, int]] = []                       # exist_log: (p, outcome)
        self.since: Optional[float] = None
        self.a_bands: Dict[int, Tuple[float, float]] = {}  # S1+/P-5: mass code a heights per sector layer
        self.impossible_n = 0                                        # misses left out as impossible
        self.bands: Dict[int, Tuple[float, float, int]] = {}        # N3: mc -> (lowest y, highest y, systems)

    def impossible(self, name: Any) -> bool:
        """S1+ (5.6.0): a mass-code-a slot outside the learnt height band was never
        there to find - its "not there" is no miss (157 old Synuefe misses).
        P-5: against the band of the slot's own sector layer."""
        p = procgen.parse_name(name or "")
        if p is None or p.mc != 0 or not self.a_bands:
            return False
        y = procgen.slot_y(name)
        out = y is not None and not procgen.in_bands(y, self.a_bands)
        self.impossible_n += 1 if out else 0
        return out

    # ------------------------------------------------------------- counting
    def add(self, kind: str, mc: int, region: Optional[int], hit: bool) -> None:
        """One outcome for its region, mass code and all mass codes."""
        for k in ((kind, mc, region), (kind, mc, "*"), (kind, "*", "*")):
            if k[2] is None:
                continue
            c = self.cells.setdefault(k, [0.0, 0.0])
            c[0] += 1.0 if hit else 0.0
            c[1] += 1.0

    def outcomes(self, kind: Optional[str] = None) -> int:
        """Outcomes counted (of one kind, or all)."""
        return int(sum(v[1] for k, v in self.cells.items()
                       if k[1] == "*" and (kind is None or k[0] == kind)))

    # ------------------------------------------------------------- reading
    def p(self, kind: str, mc: Optional[int], region: Optional[int] = None) -> Dict[str, Any]:
        """{p, low, high, n, learnt, from}: the chance that a slot of this
        kind, mass code and region holds a system no database knew. n is
        the outcomes of the most specific cell asked for that has any; from
        says which one decided ("region", "mc", "all" or "prior")."""
        base, wt = PRIOR.get(kind, (0.05, 20.0))
        h, n = self.cells.get((kind, "*", "*"), (0.0, 0.0))
        p = (h + wt * base) / (n + wt)
        deciding, src = (h, n), "all" if n else "prior"
        # S1 (5.6.0): each level leans on the data OUTSIDE it - the level above
        # holds the same outcomes again, and leaning on it counted them twice
        # (157 misses of one region drove every level of mass code a to ~0.03 %)
        parent = ((h, n), (wt * base, wt))
        for key, name in (((kind, mc, "*"), "mc"), ((kind, mc, region), "region")):
            if key[1] is None or key[2] is None or key not in self.cells:
                continue
            (ph, pn), (pk, pw) = parent
            h, n = self.cells[key]
            rest = (max(0.0, ph - h) + pk) / (max(0.0, pn - n) + pw)
            p = (h + W * rest) / (n + W)
            deciding, src = (h, n), name
            parent = ((h, n), (W * rest, W))
        lo, hi = wilson(deciding[0], deciding[1])
        own = int(deciding[1]) if (mc is None or src in ("mc", "region")) else 0
        # a thin cell's range is no narrower than the estimate itself
        lo, hi = min(lo, p), max(hi, p)
        return {"p": p, "low": lo, "high": hi, "n": own, "learnt": own >= LEARNT_N, "from": src}

    def p_slot(self, kind: str, mc: Optional[int], region: Optional[int] = None, depth: int = 1) -> float:
        """The chance alone; a probe `depth` numbers above the known top
        needs every slot below it too."""
        p = self.p(kind, mc, region)["p"]
        return p ** max(1, depth) if kind == "next" else p

    def p_boxel(self, mc: int, region: Optional[int], top: int, gaps: int = 0) -> float:
        """The chance that a galaxy map look at this boxel shows a system no
        database knew: its next slot (or first, when nothing is known) and
        its gaps."""
        miss = 1.0 - self.p_slot("empty" if top < 0 else "next", mc, region)
        if gaps:
            miss *= (1.0 - self.p_slot("gap", mc, region)) ** gaps
        return 1.0 - miss

    def _band_row(self, mc: Any) -> Optional[Dict[str, Any]]:
        """N3 (5.6.0, user 20.12.2026): where the known systems of a mass code
        lie in height, and whether the plan uses it (mass code a, from
        procgen.A_BAND_MIN_N systems on)."""
        b = self.bands.get(mc) if isinstance(mc, int) else None
        if not b:
            return None
        used = mc == 0 and bool(self.a_bands)
        return {"low": round(b[0], 1), "high": round(b[1], 1), "n": b[2], "used": used,
                "margin": procgen.A_BAND_MARGIN_LY if used else None,
                "layers": len(self.a_bands) if used else 0,                 # P-5
                "probe_every": procgen.A_BAND_PROBE_EVERY if used else None}

    def summary(self) -> Dict[str, Any]:
        """Per mass code for LEARNING STATUS: the three chances, the systems
        per boxel known, and the side values."""
        rows = []
        mcs = sorted({k[1] for k in self.cells if k[1] != "*"} | set(self.tops))
        for mc in mcs:
            tops = sorted(self.tops.get(mc, []))
            row: Dict[str, Any] = {"mc": MC_LETTERS[mc] if isinstance(mc, int) and 0 <= mc < 8 else str(mc)}
            for kind in KINDS:
                row[kind] = _pct(self.p(kind, mc))
            row["boxels"] = len(tops)
            row["median"] = tops[len(tops) // 2] if tops else None
            row["q90"] = tops[min(len(tops) - 1, int(0.9 * len(tops)))] if tops else None
            row["size_ly"] = procgen.boxel_size(mc) if isinstance(mc, int) else None
            row["band"] = self._band_row(mc)
            rows.append(row)
        met_lo, met_hi = wilson(self.met[0], self.met[1])
        ed_lo, ed_hi = wilson(self.edsm[0], self.edsm[1])
        return {"rows": rows, "outcomes": self.outcomes(), "since": self.since,
                "all": {k: _pct(self.p(k, None)) for k in KINDS},
                "met": {"unknown": self.met[0], "n": self.met[1],
                        "p": round(100.0 * self.met[0] / self.met[1], 1) if self.met[1] else None,
                        "low": round(100.0 * met_lo, 1), "high": round(100.0 * met_hi, 1)},
                "edsm": {"knew": self.edsm[0], "n": self.edsm[1],
                         "p": round(100.0 * self.edsm[0] / self.edsm[1], 1) if self.edsm[1] else None,
                         "low": round(100.0 * ed_lo, 1), "high": round(100.0 * ed_hi, 1)},
                "panel": dict(self.panel)}

    def reality(self) -> Dict[str, Any]:
        """Predicted against measured: exist_log per band of the chance a
        probe had when its outcome came in."""
        bands = []
        edges = (0.0,) + BANDS + (1.01,)
        for lo, hi in zip(edges, edges[1:]):
            got = [(p, o) for p, o in self.log if lo <= p < hi]
            n = len(got)
            bands.append({"from": lo, "to": hi if hi <= 1 else None, "n": n,
                          "predicted": (sum(p for p, _ in got) / n) if n else None,
                          "rate": (sum(o for _, o in got) / n) if n else None})
        n = len(self.log)
        gap = (sum(abs(b["predicted"] - b["rate"]) * b["n"] for b in bands if b["n"]) / n) if n else None
        return {"bands": bands, "n": n, "gap_pp": None if gap is None else round(100.0 * gap, 1)}


def _pct(c: Dict[str, Any]) -> Dict[str, Any]:
    return {"p": round(100.0 * c["p"], 2), "low": round(100.0 * c["low"], 2),
            "high": round(100.0 * c["high"], 2), "n": c["n"], "learnt": c["learnt"], "from": c["from"]}


def _fresh(ts: Any, since: Optional[float]) -> bool:
    if since is None:
        return True
    t = ts_of(ts)
    return t is not None and t >= since


def _boxel_regions(rows: List[Any], region_of: Optional[RegionOf]) -> Dict[str, Optional[int]]:
    """The codex region of each boxel, from its first system with a position."""
    out: Dict[str, Optional[int]] = {}
    if region_of is None:
        return out
    for r in rows:
        p = procgen.parse_name(_row(r, 0, "name") or "")
        x = _row(r, 2, "x")
        if p is None or x is None or p.boxel_key in out:
            continue
        try:
            got = region_of(float(x), float(_row(r, 3, "y")), float(_row(r, 4, "z")))
        except Exception:
            got = None
        out[p.boxel_key] = got[0] if isinstance(got, tuple) else got
    return out


def _exist_log(query: Query, m: ExistModel, since: Optional[float],
               regions: Dict[str, Optional[int]]) -> set:
    """The planner's own logged outcomes; returns the names logged (S1+: a miss
    the height band rules out is left out)."""
    logged: set = set()
    if not _has(query, "exist_log"):
        return logged
    for r in query("SELECT name, mc, kind, p, outcome, ts FROM exist_log", ()):
        name, kind = _row(r, 0, "name"), _row(r, 2, "kind")
        logged.add(name)
        if not _fresh(_row(r, 5, "ts"), since) or kind not in KINDS:
            continue
        pn = procgen.parse_name(name or "")
        hit = bool(_row(r, 4, "outcome"))
        if hit or not m.impossible(name):
            m.add(kind, int(_row(r, 1, "mc")), regions.get(pn.boxel_key) if pn else None, hit)
        if _row(r, 3, "p") is not None:
            m.log.append((float(_row(r, 3, "p")), 1 if hit else 0))
    return logged


def _heights(rows: List[Any]) -> Dict[int, List[float]]:
    """N3 (5.6.0): the heights (y) of the known systems per mass code."""
    out: Dict[int, List[float]] = {}
    for r in rows:
        p = procgen.parse_name(_row(r, 0, "name") or "")
        if p is not None and _row(r, 3, "y") is not None:
            out.setdefault(p.mc, []).append(float(_row(r, 3, "y")))
    return out


def _a_bands(rows: List[Any]) -> Dict[int, Tuple[float, float]]:
    """S1+ (5.6.0) / P-5: the height bands of the known mass-code-a systems per
    sector layer (procgen.height_bands)."""
    return procgen.height_bands(_heights(rows).get(0, []))


def _has(query: Query, table: str) -> bool:
    try:
        return bool(list(query("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))))
    except Exception:
        return False


def build(query: Query, since: Optional[float] = None, region_of: Optional[RegionOf] = None) -> ExistModel:
    """Count every piece of evidence in the database (see the module text)."""
    m = ExistModel()
    m.since = since
    rows = list(query("SELECT name, sources, x, y, z, id64, quality, first_seen FROM systems", ()))
    proofs: Dict[Any, Any] = {}
    if _has(query, "absence_proofs"):
        proofs = {_row(r, 0, "id64"): _row(r, 1, "ts") for r in query("SELECT id64, ts FROM absence_proofs", ())}
    regions = _boxel_regions(rows, region_of)
    hts = _heights(rows)
    m.a_bands = procgen.height_bands(hts.get(0, []))
    m.bands = {mc: (min(ys), max(ys), len(ys)) for mc, ys in hts.items() if ys}       # N3
    top: Dict[str, int] = {}          # highest number known, any source
    for r in rows:
        p = procgen.parse_name(_row(r, 0, "name") or "")
        src = _srcs(_row(r, 1, "sources"))
        id64 = _row(r, 5, "id64")
        proof = id64 in proofs
        if (src & CLIENT) and (proof or src & EXTERNAL):
            if _fresh(proofs[id64] if proof else _row(r, 7, "first_seen"), since):
                m.met[1] += 1
                m.met[0] += 1 if proof else 0
        if p is not None:
            top[p.boxel_key] = max(top.get(p.boxel_key, -1), p.n2)
    logged = _exist_log(query, m, since, regions)
    for r in _absent(query):
        name = _row(r, 0, "name")
        if name in logged or _row(r, 2, "reason") == "phantom" or not _fresh(_row(r, 1, "ts"), since):
            continue
        p = procgen.parse_name(name or "")
        if p is not None and not m.impossible(name):
            m.add(kind_of(p.n2, top.get(p.boxel_key, -1)), p.mc, regions.get(p.boxel_key), False)
    _edsm(query, m, since, regions, logged)
    for key, t in top.items():
        pk = procgen.parse_boxel_key(key)
        if pk is not None:
            m.tops.setdefault(pk.mc, []).append(t + 1)
    _panel(query, m, since)
    return m


def _absent(query: Query) -> List[Any]:
    """The "not there" names; a database from before F2 has no reason column."""
    if not _has(query, "absent"):
        return []
    try:
        return list(query("SELECT name, ts, reason FROM absent", ()))
    except Exception:
        return [(r[0], r[1], None) for r in query("SELECT name, ts FROM absent", ())]


def _edsm(query: Query, m: ExistModel, since: Optional[float], regions: Dict[str, Optional[int]],
          logged: set) -> None:
    """EN1: a candidate EDSM knew by name exists - but is no find."""
    if not _has(query, "edsm_names"):
        return
    try:
        got = list(query("SELECT name, result, asked_at FROM edsm_names WHERE result IS NOT NULL", ()))
    except Exception:
        return                                         # a table from before EN1
    for r in got:
        if not _fresh(_row(r, 2, "asked_at"), since) or _row(r, 0, "name") in logged:
            continue
        knew = _row(r, 1, "result") in ("pos", "name")
        m.edsm[1] += 1
        m.edsm[0] += 1 if knew else 0
        p = procgen.parse_name(_row(r, 0, "name") or "")
        if knew and p is not None:
            m.add("empty" if p.n2 == 0 else "next", p.mc, regions.get(p.boxel_key), False)


def _panel(query: Query, m: ExistModel, since: Optional[float]) -> None:
    """WF2: the NAV panel's farthest exact selection and how many were seen."""
    try:
        meta = {_row(r, 0, "k"): _row(r, 1, "v") for r in query(
            "SELECT k, v FROM meta WHERE k IN ('panel_range_seen','panel_range_n','panel_range_ts')", ())}
    except Exception:
        return
    if since is not None and (ts_of(meta.get("panel_range_ts")) or 0.0) < since:
        return
    try:
        m.panel = {"range": float(meta["panel_range_seen"]) if meta.get("panel_range_seen") else None,
                   "n": int(meta.get("panel_range_n") or 0)}
    except ValueError:
        pass
