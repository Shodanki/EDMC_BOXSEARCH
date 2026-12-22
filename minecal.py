# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6.0 (user 21.12.2026: "plan it into a calibration ... the whole picture"):
how many limpets a mining session takes, from what the commander's own
journals show - shared by the FIS (MINING, LEARNING STATUS) and the overlay
(LIMPETS), so both count the same way. Plain Python, no EDMC, no Tk.

The limpets a tonne takes are (prospectors + collectors) per rock mined,
divided by the tonnes such a rock gives. The tonnes follow the share the
prospector shows (372 Type-11 tritium rocks: ~4 t under 8 %, ~11 t at
16-20 %, ~15 t above 25 % - about 0.68 t per %), the collectors per rock
are the commander's habit (2.4-3.2 whatever the share). So one ring gave
0.57 limpets per tonne in its poor part and 0.28 in its rich part on the
same day - no fixed load fits, the share of the rocks tells.

Learnt per SETUP (ship + mining tool: a Type-11 with the Mk II volley
repeater differs from a Type-10 with lasers) and material:

- the yield curve: tonnes per rock mined by prospector share (median per
  band once MIN_BAND rocks are in it, else K_DEFAULT t per % up to the cap);
- the habit: collectors per rock mined (mean, 90 %) and rocks prospected per
  rock mined (the ones left alone count);
- per field (ring + material): the shares of the rocks mined there - the
  load for a field is (p + c) / mean tonnes x cargo.

A rock is the window from one ProspectedAsteroid to the next (or a break):
the collectors launched in it, and the tonnes refined - those that come
while the new rock has no collector yet still belong to the rock before
(the refinery's tonnes come after the next prospector: without that the
backtest of 17 sessions said 0.8 limpets per tonne where they took 0.45).
Counting only; read only.
"""

from __future__ import annotations

import calendar
import time
from typing import Any, Dict, Iterable, List, Optional

Row = Dict[str, Any]

GAP_S = 30 * 60                  # as the mining sessions
BREAKS = ("Docked", "FSDJump", "SupercruiseEntry", "Location", "Died")
BANDS = (0.0, 8.0, 12.0, 16.0, 20.0, 25.0, 30.0, 101.0)
MIN_BAND = 5                     # rocks in a band before its median counts
MIN_ROCKS = 20                   # rocks mined with a setup before its curve counts
RECENT = 400                     # rocks kept per setup and material (technique changes)
FIELD_MIN = 10                   # rocks mined in a field before its load counts
FIELD_RECENT = 150
K_DEFAULT = 0.68                 # t per % share (own 372 Type-11 tritium rocks, 21.12.2026)
CAP_DEFAULT = 15.0               # t per rock at most until learnt (same rocks, above 25 %)
COL_DEFAULT = 2.8                # collectors per rock mined (same rocks)
PROS_DEFAULT = 1.1               # rocks prospected per rock mined
T_ROCK_DEFAULT = 9.75            # t per rock mined until learnt: 0.4 limpets per tonne at this habit
SESSION_PRIOR = 20               # rocks' weight of the learnt yield and habit against this session's own
NEEDED = ("Loadout", "ProspectedAsteroid", "MiningRefined", "LaunchDrone", "SupercruiseExit") + BREAKS
_NEEDED = frozenset(NEEDED)

__all__ = ["rocks", "extend", "learn", "expect", "ratio_for", "field_here", "field_load", "session", "setup_of",
           "tool_of", "mat_key"]


def parse_ts(stamp: Any) -> Optional[float]:
    """Journal timestamp (UTC) to seconds, None when it is not one."""
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError):
        return None


def mat_key(name: Optional[str]) -> str:
    """'$tritium_name;' / 'Tritium' / 'LowTemperatureDiamond' -> 'tritium' ..."""
    s = (name or "").strip().strip("$;").lower()
    if s.endswith("_name"):
        s = s[:-5]
    return s.replace(" ", "")


def tool_of(modules: Iterable[Any]) -> Optional[str]:
    """'volley' with the Mk II mining tool (the Type-11's volley repeater,
    hpt_miningtoolv2), 'laser' with mining lasers only, None without either."""
    items = [str((m or {}).get("Item") or "").lower() for m in modules or []]
    if any("miningtoolv2" in i for i in items):
        return "volley"
    if any("mininglaser" in i for i in items):
        return "laser"
    return None


def setup_of(loadout: Optional[Row]) -> Optional[str]:
    """'lakonminer|volley', 'type9_military|laser' - None for a ship
    without a mining tool."""
    if not loadout:
        return None
    tool = tool_of(loadout.get("Modules") or [])
    return "%s|%s" % (str(loadout.get("Ship") or "").lower(), tool) if tool else None


def _shares(e: Row) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for m in e.get("Materials") or []:
        try:
            out[mat_key(m.get("Name"))] = float(m.get("Proportion") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def _content(e: Row) -> str:
    raw = str(e.get("Content") or e.get("Content_Localised") or "").lower()
    return "high" if "high" in raw else "medium" if "medium" in raw else "low"


class _Reader:
    """Walks the journal once: the setup flown, the ring, the run."""

    def __init__(self) -> None:
        self.setup: Optional[str] = None
        self.ring: Optional[str] = None
        self.run = 0
        self.last = 0.0
        self.cur: Optional[Row] = None
        self.mining: Optional[Row] = None       # the last rock collectors went to
        self.launched = 0                       # prospectors out since the last report
        self.out: List[Row] = []

    def feed(self, e: Row) -> None:
        """One journal event: a new rock, a tonne, a collector, a break."""
        ev = e.get("event")
        if ev not in _NEEDED:                       # the FIS passes every event of every journal
            return
        t = parse_ts(e.get("timestamp"))
        if t is not None and self.last and t - self.last > GAP_S:
            self._break()
        if t is not None:
            self.last = t
        if ev == "Loadout":
            self.setup = setup_of(e)
            self._break()
        elif ev in ("SupercruiseExit", "Location"):     # Location: a relog in the ring names it (22.12.2026)
            if ev == "Location":
                self._break()
            self.ring = e.get("Body") if e.get("BodyType") == "PlanetaryRing" else None
        elif ev in BREAKS:
            self._break()
            self.ring = None
        elif ev == "ProspectedAsteroid":
            self.cur = {"t": t, "setup": self.setup, "ring": self.ring, "run": self.run, "share": _shares(e),
                        "content": _content(e), "tonnes": {}, "collectors": 0, "pros": self.launched}
            self.launched = 0
            self.out.append(self.cur)
        elif ev == "LaunchDrone" and (e.get("Type") or "").lower() == "prospector":
            self.launched += 1
        elif self.cur is not None and ev == "MiningRefined":
            rock = self.cur if self.cur["collectors"] or self.mining is None else self.mining
            k = mat_key(e.get("Type"))
            rock["tonnes"][k] = rock["tonnes"].get(k, 0) + 1
        elif self.cur is not None and ev == "LaunchDrone" and (e.get("Type") or "").lower() == "collection":
            self.cur["collectors"] += 1
            self.mining = self.cur

    def _break(self) -> None:
        if self.cur is not None:
            self.run += 1
            self.cur["pros"] += self.launched           # out and never reported: spent all the same
        self.launched = 0
        self.cur = self.mining = None


def rocks(events: Iterable[Row]) -> List[Row]:
    """Every prospected rock, oldest first: when, setup, ring, run, the
    shares the prospector showed, content, tonnes refined and collectors
    launched until the next rock, prospectors launched for it (`pros`)."""
    r = _Reader()
    for e in events:
        r.feed(e)
    return r.out


def extend(known: List[Row], events: Iterable[Row], loadout: Optional[Row], ring: Optional[str]) -> List[Row]:
    """The known rocks and those of a session just flown (its events without
    the Loadout and the drop into the ring) - only rocks newer than the last
    known one, as runs of their own; a new list."""
    last = max((r["t"] or 0.0 for r in known), default=0.0)
    base = max((r["run"] for r in known), default=-1) + 1
    setup = setup_of(loadout)
    return known + [dict(r, run=base + r["run"], setup=setup, ring=r["ring"] or ring)
                    for r in rocks(events) if (r["t"] or 0.0) > last]


def _mined(rock: Row, mat: str) -> bool:
    return rock["collectors"] > 0 and rock["tonnes"].get(mat, 0) > 0 and rock["share"].get(mat, 0) > 0


def _prospectors(rs: List[Row]) -> int:
    """The prospector limpets of these rocks: every launch - 16 % of them
    never report a rock (578 launched, 496 reported, 22.12.2026)."""
    return max(len(rs), sum(r.get("pros") or 0 for r in rs))


def _all_t(rs: List[Row]) -> float:
    return float(sum(sum(r["tonnes"].values()) for r in rs))


def _median(xs: List[float]) -> Optional[float]:
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _quantile(xs: List[float], q: float) -> Optional[float]:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def _bands(mined: List[Row], mat: str) -> List[Row]:
    out = []
    for lo, hi in zip(BANDS, BANDS[1:]):
        ts = [float(r["tonnes"][mat]) for r in mined if lo <= r["share"][mat] < hi]
        if ts:
            out.append({"lo": lo, "hi": hi, "n": len(ts), "t": round(sum(ts) / len(ts), 1)})
    return out


def _calib(setup: str, mat: str, all_rocks: List[Row]) -> Optional[Row]:
    """One setup's curve, habit and fields for one material."""
    runs = {r["run"] for r in all_rocks if _mined(r, mat)}
    if not runs:
        return None
    seen = [r for r in all_rocks if r["run"] in runs][-RECENT * 2:]
    mined = [r for r in seen if _mined(r, mat)][-RECENT:]
    first = mined[0]["t"] or 0.0
    prospected = _prospectors([r for r in seen if (r["t"] or 0.0) >= first])
    low = [r for r in mined if r["share"][mat] < 25.0]
    low_share = sum(r["share"][mat] for r in low)
    high = [float(r["tonnes"][mat]) for r in mined if r["share"][mat] >= 25.0]
    cols = [float(r["collectors"]) for r in mined]
    main_t = float(sum(r["tonnes"][mat] for r in mined))
    w = min(1.0, len(mined) / float(MIN_ROCKS))         # a few rocks are no habit yet: drawn to the defaults
    fields: Dict[str, List[float]] = {}
    field_t: Dict[str, float] = {}
    for r in mined:
        if r["ring"]:
            fields.setdefault(r["ring"], []).append(r["share"][mat])
            field_t[r["ring"]] = r["t"] or 0.0
    return {"setup": setup, "mat": mat, "mined": len(mined), "prospected": prospected,
            "learnt": len(mined) >= MIN_ROCKS, "bands": _bands(mined, mat),
            "k": round(sum(r["tonnes"][mat] for r in low) / low_share, 3) if len(low) >= MIN_BAND else K_DEFAULT,
            "cap": round(_quantile(high, 0.75), 1) if len(high) >= MIN_BAND else CAP_DEFAULT,
            "col": round(w * sum(cols) / len(cols) + (1 - w) * COL_DEFAULT, 2),
            "col90": _quantile(cols, 0.9) if w >= 1 else None,
            "pros": round(w * prospected / len(mined) + (1 - w) * PROS_DEFAULT, 2),
            "t_per_col": round(main_t / max(1.0, sum(cols)), 2),
            "t_rock": round(w * main_t / len(mined) + (1 - w) * T_ROCK_DEFAULT, 1),
            "by": round(_all_t(mined) / main_t, 3),      # all tonnes kept per tonne of this material
            "fields": {k: v[-FIELD_RECENT:] for k, v in fields.items()}, "field_t": field_t,
            "last": mined[-1]["t"]}


def learn(all_rocks: List[Row], mat: str = "tritium") -> Dict[str, Row]:
    """Per setup: the calibration for one material (see the module text)."""
    by: Dict[str, List[Row]] = {}
    for r in all_rocks:
        if r["setup"]:
            by.setdefault(r["setup"], []).append(r)
    out = {}
    for setup, rs in by.items():
        c = _calib(setup, mat, rs)
        if c:
            out[setup] = c
    return out


def expect(cal: Optional[Row], share: float) -> float:
    """Tonnes a rock of this share gives: its band's mean, drawn to K t per
    % (up to the cap) while the band has fewer than MIN_BAND rocks. K is the
    tonnes over the shares of all rocks under 25 % - a median of t per %
    said 10.5 t a rock where the same 34 rocks gave 13.0."""
    k = (cal or {}).get("k") or K_DEFAULT
    line = max(0.5, min(k * share, (cal or {}).get("cap") or CAP_DEFAULT))
    for b in (cal or {}).get("bands") or []:
        if b["lo"] <= share < b["hi"]:
            n = min(b["n"], MIN_BAND)
            return (n * b["t"] + (MIN_BAND - n) * line) / MIN_BAND
    return line


def ratio_for(cal: Optional[Row], shares: List[float], col: Optional[float] = None,
              pros: Optional[float] = None) -> Optional[float]:
    """Limpets per tonne kept for rocks of these shares: (prospectors per
    mined + collectors per mined) / mean tonnes, the by-catch of the same
    rocks counted in (22.12.2026) - the habit unless col / pros given."""
    if not shares:
        return None
    t = sum(expect(cal, s) for s in shares) / len(shares) * ((cal or {}).get("by") or 1.0)
    c = col if col is not None else (cal or {}).get("col", COL_DEFAULT)
    p = pros if pros is not None else (cal or {}).get("pros", PROS_DEFAULT)
    return (p + c) / t if t > 0 else None


def usual_share(cal: Optional[Row], ring: Optional[str] = None) -> Optional[float]:
    """A good rock as you know it: the upper quarter of the shares you mined
    with this setup, in this field once FIELD_MIN rocks were mined there."""
    fields = (cal or {}).get("fields") or {}
    here = fields.get(ring or "") or []
    xs = here if len(here) >= FIELD_MIN else [s for v in fields.values() for s in v]
    return _quantile(xs, 0.75) if len(xs) >= FIELD_MIN else None


def field_here(cal: Optional[Row], system: Optional[str], prefer: Optional[str] = None) -> Optional[str]:
    """The field to plan for in this system: `prefer` (the hotspot ring you
    target) when this setup mined there, else the ring of the system it
    mined last; None when it never mined in the system."""
    fields = (cal or {}).get("fields") or {}
    if prefer and prefer in fields:
        return prefer
    if not system:
        return None
    here = [k for k in fields if k.lower().startswith(system.lower() + " ")]
    return max(here, key=lambda k: (cal or {}).get("field_t", {}).get(k, 0.0)) if here else None


def field_load(cal: Optional[Row], ring: Optional[str], capacity: int) -> Optional[Row]:
    """The load for a field this setup mined at least FIELD_MIN rocks in:
    limpets, the ratio and what it rests on; None otherwise."""
    shares = ((cal or {}).get("fields") or {}).get(ring or "") or []
    if len(shares) < FIELD_MIN or not capacity:
        return None
    r = ratio_for(cal, shares)
    if not r:
        return None
    n = min(int(capacity), int(round(r * capacity)))
    return {"ring": ring, "limpets": n, "ratio": round(r, 3), "rocks": len(shares),
            "share": round(_median(shares) or 0.0, 1)}


def session(cal: Optional[Row], run: List[Row], mat: str) -> Optional[Row]:
    """This session's rocks (rocks() of the running session): the limpets per
    tonne to expect of the rocks to come, prospected and mined so far, and the
    habit and tonnes per rock behind it. 22.12.2026: the learnt yield (of the
    field, once FIELD_MIN rocks were mined in it) and habit weigh as much as
    SESSION_PRIOR rocks of this session - one poor rock or two early
    collectors set them alone before, and the balance swung by thousands."""
    if not any(r["share"].get(mat, 0) > 0 for r in run):
        return None
    mined = [r for r in run if _mined(r, mat)]
    m, n = SESSION_PRIOR, len(mined)
    field = ((cal or {}).get("fields") or {}).get(run[-1].get("ring") or "") or []
    if len(field) >= FIELD_MIN:
        base = sum(expect(cal, s) for s in field) / len(field)
    else:
        base = (cal or {}).get("t_rock") or T_ROCK_DEFAULT
    t = (m * base + sum(expect(cal, r["share"][mat]) for r in mined)) / (m + n)
    by_t = m * base
    by = (by_t * ((cal or {}).get("by") or 1.0) + _all_t(mined)) / (by_t + sum(r["tonnes"][mat] for r in mined))
    col = (m * (cal or {}).get("col", COL_DEFAULT) + sum(r["collectors"] for r in mined)) / (m + n)
    pros = (m * (cal or {}).get("pros", PROS_DEFAULT) + (_prospectors(run) if n else 0)) / (m + n)
    return {"ratio": (pros + col) / (t * by) if t > 0 else None, "prospected": len(run), "mined": n,
            "col": round(col, 2), "pros": round(pros, 2), "tonnes": round(t * by, 1)}
