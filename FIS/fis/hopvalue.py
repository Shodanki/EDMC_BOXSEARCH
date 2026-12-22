# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
LN3 (5.2.0): NEXT HOP and WAYFINDER by expected value.

A hop is worth what it is likely to bring - its value is the chance of at
least one find there:

    value = 1 - (1 - find) * prod over the new boxels (1 - p_boxel)

    find     the chance of an undiscovered body at the hop itself (FX5
             target_odds, learnt from the commander's own visits)
    p_boxel  per boxel that comes wholly into the NAV panel's range there
             (and was not in it here, and no panel sweep showed it yet) the
             learnt chance that a look at it shows a system no database
             knew (the plugin's existmodel, LN1: its next slot and gaps)

The panel's range is the one the plugin learnt from the selections (LN1),
else WAYFINDER's 20 ly, minus the 2 ly margin a sweep uses (WF2). Only mass
codes a and b fit wholly in it. Each row gets its reason in numbers
({boxels, p, n}; n: the outcomes the boxel chances were learnt from,
0 = assumed); the browser words it ("+3 unswept boxels in panel range,
~22 % find").

Safety comes before value:

* fuel (SG2): at "low" or "critical" a hop with a scoopable star comes
  first (the fuel stop itself is shown above the list, as before);
* dead ends (SG1): a hop around which the plugin knows other systems, but
  none within the jump range of it except the way back, is marked and comes
  last.

The list is worked out at every request, so after every jump, every sweep
and every new system the plugin learns it is planned again. Read and display
only; the plugin database is only read.
"""

from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

__all__ = ["rank", "panel_range", "sweeps"]

MARGIN_LY = 2.0               # the plugin's panelsweep.MARGIN_LY
GAIN_MCS = (0, 1)             # only a (10 ly) and b (20 ly) boxels fit wholly in the panel
MAX_HOPS = 60                 # the hops valued (best chance first); the rest keep the old order
SWEEP_DAYS = 90               # a sweep counts like "not there" (sysdb.ABSENT_DAYS, F2)
DEAD_WIDE = 3                 # a dead end is only said where this many systems are known around
FUEL_FIRST = ("low", "critical")


def panel_range(model: Any, default: float) -> float:
    """The NAV panel's range: the one learnt from the selections (LN1) when
    it is plausible, else default (WAYFINDER's 20 ly)."""
    try:
        r = (model.summary().get("panel") or {}).get("range") if model is not None else None
    except Exception:
        r = None
    return float(r) if isinstance(r, (int, float)) and 5.0 <= r <= default + 5.0 else default


def sweeps(db: Any, now: Optional[float] = None) -> List[Dict[str, Any]]:
    """The panel sweeps still valid (plugin table panel_sweeps, LN2): not
    older than SWEEP_DAYS and from this game version. [] without the table."""
    if db is None or not db.has_table("panel_sweeps"):
        return []
    now = time.time() if now is None else now
    ver = None
    if db.has_table("meta"):
        r = db.query("SELECT v FROM meta WHERE k=?", ("game_version",))
        ver = r[0]["v"] if r else None
    rows = db.query("SELECT ts, x, y, z, radius, margin, game_version FROM panel_sweeps", ())
    return [dict(r) for r in rows if now - (r["ts"] or 0) <= SWEEP_DAYS * 86400
            and not (ver and r["game_version"] and r["game_version"] != ver)]


def _inside(c: Sequence[float], half: float, pos: Sequence[float], r: float) -> bool:
    return math.dist(tuple(pos), tuple(c)) + half <= r


def _swept(c: Sequence[float], half: float, sw: List[Dict[str, Any]]) -> bool:
    return any(math.dist(tuple(c), (s["x"], s["y"], s["z"])) + half <= s["radius"] - s["margin"] for s in sw)


class _Ctx:
    """What every hop's value needs, worked out once per request."""

    def __init__(self, pg: Any, model: Any, region_of: Any, here: Sequence[float], reach: float,
                 tops: Dict[str, int], done: set, sw: List[Dict[str, Any]]) -> None:
        self.pg, self.model, self.region_of = pg, model, region_of
        self.here, self.reach = tuple(here), reach
        self.tops, self.done, self.sw = tops, done, sw
        self.cache: Dict[Tuple[int, Tuple[int, int, int]], Optional[Tuple[str, float, int]]] = {}

    def region(self, c: Sequence[float]) -> Optional[int]:
        """The codex region of a boxel centre (None without the map)."""
        if self.region_of is None:
            return None
        try:
            got = self.region_of(*c)
        except Exception:
            return None
        return got[0] if isinstance(got, tuple) else got

    def boxel(self, mc: int, g: Tuple[int, int, int]) -> Optional[Tuple[str, float, int]]:
        """(key, chance of a find there, outcomes it was learnt from) of a
        boxel not yet seen whole, else None."""
        k = (mc, tuple(g))
        if k in self.cache:
            return self.cache[k]
        pg = self.pg
        c = pg.boxel_center(g, mc)
        half = pg.boxel_size(mc) * math.sqrt(3) / 2
        out = None
        # 22.12.2026: a mass-code-a boxel outside the learnt height band holds no system the client
        # could know (S1+) - the plan leaves it out, so it is no reason to jump there either
        bands = getattr(self.model, "a_bands", None) if mc == 0 else None
        if bands and not pg.in_bands(c[1], bands):
            self.cache[k] = None
            return None
        if not _inside(c, half, self.here, self.reach) and not _swept(c, half, self.sw):
            keys = [pg.boxel_key_of(name, mc, rel) for name, rel in pg.boxel_labels(g, mc)]
            keys = [x for x in keys if x and x not in self.done]
            if keys:
                top = max(self.tops.get(x, -1) for x in keys)
                reg = self.region(c)
                n = self.model.p("empty" if top < 0 else "next", mc, reg)["n"]
                out = (keys[0], self.model.p_boxel(mc, reg, top), int(n))
        self.cache[k] = out
        return out

    def gain(self, pos: Sequence[float]) -> Tuple[int, float, int]:
        """(boxels newly wholly in panel range at pos, chance of at least one
        find there, the most outcomes one of their chances was learnt from -
        0: all assumed)."""
        n, miss, learnt = 0, 1.0, 0
        for mc in GAIN_MCS:
            half = self.pg.boxel_size(mc) * math.sqrt(3) / 2
            for g in self.pg.boxels_in_sphere(mc, pos, self.reach):
                c = self.pg.boxel_center(g, mc)
                if not _inside(c, half, pos, self.reach):
                    continue
                b = self.boxel(mc, tuple(g))
                if b is not None:
                    n += 1
                    miss *= 1.0 - b[1]
                    learnt = max(learnt, b[2])
        return n, 1.0 - miss, learnt


def _tops(pg: Any, rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """The highest system number known per boxel."""
    tops: Dict[str, int] = {}
    for r in rows:
        pn = pg.parse_name(str(r.get("name") or ""))
        if pn is not None and pn.n2 > tops.get(pn.boxel_key, -1):
            tops[pn.boxel_key] = pn.n2
    return tops


def _onward(pos: Sequence[float], rng: float, rows: Sequence[Dict[str, Any]], skip: Sequence[str]
            ) -> Tuple[int, int]:
    """(systems known within rng of pos but the skipped ones, all known within 2 rng)."""
    near = wide = 0
    for r in rows:
        if str(r.get("name") or "").lower() in skip:
            continue
        d = math.dist(tuple(pos), (r["x"], r["y"], r["z"]))
        if d < 0.05:
            continue
        wide += 1 if d <= 2 * rng else 0
        near += 1 if d <= rng else 0
    return near, wide


def rank(rows: List[Dict[str, Any]], *, pg: Any, model: Any, region_of: Any, here: Sequence[float],
         rng: float, panel: float, wide: Sequence[Dict[str, Any]], done: set, sw: List[Dict[str, Any]],
         fuel_level: Optional[str] = None, scoopable: Any = None, cur_name: str = "",
         marked: Any = None) -> Dict[str, Any]:
    """
    Value the hops (rows with name, ly, odds and the private "_pos") and sort
    them in place: dead ends last, at low fuel the scoopable first, then by
    value, information level and distance as before. Returns
    {panel_ly, valued, learnt} for the list's head line; without the
    procgen module or the model the rows keep their order (value None).
    WF4: marked(name, id64) - own permit marks; a marked hop beyond the NAV
    panel cannot be plotted (the galaxy map shows it locked): last of all.
    """
    reach = panel - MARGIN_LY
    info = {"panel_ly": round(panel, 1), "valued": 0, "learnt": model is not None}
    ctx = _Ctx(pg, model, region_of, here, reach, _tops(pg, wide), done, sw) if pg and model else None
    fuel_first = fuel_level in FUEL_FIRST
    for i, h in enumerate(rows):
        find = ((h.get("odds") or {}).get("p") or 0.0) / 100.0
        pos = h.get("_pos")
        if ctx is not None and pos is not None and i < MAX_HOPS:
            n, p, learnt = ctx.gain(pos)
            h["value"] = round(1.0 - (1.0 - find) * (1.0 - p), 4)
            h["gain"] = {"boxels": n, "p": round(100 * p, 1), "n": learnt}
            info["valued"] += 1
        else:
            h["value"] = None
        if pos is not None:
            near, around = _onward(pos, rng, wide, (str(h["name"]).lower(), cur_name.lower()))
            h["dead_end"] = near == 0 and around >= DEAD_WIDE
        else:
            h["dead_end"] = False
        sc = scoopable(h.get("star_class")) if scoopable and h.get("star_class") else None
        h["scoop"] = sc
        h["_fuel"] = fuel_first and not sc
        h["permit_mark"] = marked(h.get("name"), h.get("id64")) if marked else None
        h["beyond_panel"] = bool(h["permit_mark"]) and float(h.get("ly") or 0) > panel
    rows.sort(key=lambda h: (h["beyond_panel"], h["dead_end"], h["_fuel"],
                             -(h["value"] if h["value"] is not None else -1.0),
                             -((h.get("odds") or {}).get("p") or 0), h.get("_rank", 9), h["ly"]))
    for h in rows:
        h.pop("_fuel", None)
    return info
