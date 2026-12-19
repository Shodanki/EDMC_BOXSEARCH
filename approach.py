# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
approach.py - a descent profile to a known settlement (17./18.12.2026)
=====================================================================
When the game's target (Status.json ``Destination``) is a settlement whose
place the plugin already knows - an earlier ``ApproachSettlement`` left a
surface mark with its latitude and longitude - this module works out, from
where the ship is, the way down like an instrument approach.

The profile (18.12.2026, after two real approaches to Trophy Camp): one
straight path of SLOPE_DEG (30) to the settlement, from orbital cruise
through the game's glide gate (GATE_ALT_M, where the game starts its glide)
down to where the game ends the glide (the glide end, learnt from own
flights: GLIDE_END_ALT_M until then). The good approach flew 26-31 degrees
to the target all through the glide. After the glide the ship is slow and
may sink steeply: from the glide end on - or once the game's glide has ended
near the target - any direct line to the pads between DIRECT_MIN_DEG (15)
and DIRECT_MAX_DEG (55) is fine (the fixed 20-degree final of the first
profile called a good approach "HIGH +2 km" all the way down); in the last
FINAL_M the ship goes down over the pads.

For each fix:

* distance and course to the settlement and the turn to it;
* the altitude the path asks for and the deviation, as metres and as dots
  of a glide slope scale (gs_dots, + = above the path; +-ON_DOTS is on it in
  the glide, +-2 dots are the 15-55 degree band after it);
* the next gate (glide gate, glide end, pads) and the dive angle from here
  to it;
* a state: ``on``, ``high``, ``steep`` (in the glide: too high to make the
  gate below MAX_DIVE_DEG - extend; after it: above 55 degrees - sink or
  circle), ``low`` (hold the altitude and meet the path from below),
  ``final`` in the last FINAL_M, ``coarse`` farther than SHOW_M;
* with a ground speed from Track: the sink rate now and the one the dive
  asks for, and in the glide where it will end at this sink rate (an aim
  point like an airliner's flight path vector) - OUT before the settlement
  or PAST it, too close asks for a steeper glide;
* with the leg (where the game's glide began and ended, kept by the caller):
  the course from the glide's beginning to the settlement as a localizer
  (loc_deg, + = right of the course) and whether the glide has ended;
* after the glide a speed over ground that fits the situation
  (speed_target, 18.12.2026: the approach was flown too fast): the sink rate
  to plan with (sink_plan) times distance over height - then the height is
  gone when the distance is - never faster than the aim point in TO_GO_S
  seconds; SLOW TO / SPEED UP / SPEED OK against the speed flown.

The body's size and gravity (18.12.2026, checked on 20 own descents):

* the size - distances run on the sphere and Status.json gives the height
  over the ground below, so arriving (when the height is gone) needs no more;
  the dive angle against the local horizon is a little flatter than height
  over distance, by r / (r + h): the path holds SLOPE_DEG to the local
  horizon all the way (profile_alt, dive_deg), which on a small moon asks a
  little more height far out (500 km radius: 25.6 instead of 25.0 km at the
  glide gate; on Makalu 70 m);
* the gravity - 0.06-0.64 g showed no link to the sink rate flown
  (r = 0.06), so below 1 g it changes nothing. Above 1 g the thrusters first
  lift the weight before they stop a descent: until own approaches in that
  band (G_BANDS) teach the sink rate, the one learnt below 1 g is divided by
  the gravity (an estimate; shown with the gravity, "2.3G").

The glide gate height is an estimate (players' reports, ohne Gewaehr); the
glide end is learnt from own flights (learn_glide_end). Read and display
only - it gives numbers, it flies nothing. The altitude is approximate:
Status.json measures from the ground below the ship (from the mean radius
high up), and the settlement's own elevation is not known.

The result is plain numbers so the overlay, the FIS PLANET view, the cockpit
display and later a 3D planet view can draw it each their own way. No EDMC
imports.
"""

from __future__ import annotations

import json
import math
import statistics
from typing import Any, Dict, Iterable, List, Optional, Tuple

if __package__:
    from .surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m
    from .shipstate import GLIDE
else:                                      # run on its own / from the FIS
    from surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m  # type: ignore
    from shipstate import GLIDE  # type: ignore

__all__ = ["SLOPE_DEG", "GATE_ALT_M", "GATE_M", "GLIDE_END_ALT_M", "FAF_M", "FAF_ALT_M", "SHOW_M", "COARSE_M",
           "FINAL_M", "MAX_DIVE_DEG", "DIRECT_MIN_DEG", "DIRECT_MAX_DEG", "DOT_DEG", "ON_DOTS", "LOC_DOT_DEG",
           "GLIDE_BIT", "AREA_M", "REARM_M", "CALL_M", "CALL_S", "GLIDE_END_KEY", "profile_alt", "faf",
           "glide_end_alt", "learn_glide_end", "find_target", "solve", "lines", "ils_text", "unknown_line",
           "Track", "glide_note", "leg_edge", "Arming", "pads", "pad_place", "call_line", "pad_lines",
           "SINK_KEY", "SINK_OK_MS", "body_gravity_g", "g_band", "sink_plan", "learn_sink", "speed_target",
           "dive_deg", "path_dist", "sink_samples", "RESET_KEY", "reset_pending", "learnt_status"]

Line = Tuple[str, str]

SLOPE_DEG = 30.0          # the path: the game's glide wants the nose 30-45 degrees down, the good approach flew 26-31
GATE_ALT_M = 25000.0      # the game starts its glide about here (estimate; glide_note logs the real one)
GATE_M = GATE_ALT_M / math.tan(math.radians(SLOPE_DEG))                           # ~43.3 km
GLIDE_END_ALT_M = 3500.0  # where the game ends its glide until own flights say (18.12.: 2.1 and 4.8 km)
GLIDE_END_MIN_M = 1000.0  # a logged glide end counts between these heights ...
GLIDE_END_MAX_M = 12000.0
GLIDE_END_KEEP = 9        # ... the last nine; the median is the glide end
GLIDE_END_KEY = "approach_glide_ends"   # the database's meta key (a JSON list of metres)
FAF_ALT_M = GLIDE_END_ALT_M                                                     # the glide end, until learnt
FAF_M = FAF_ALT_M / math.tan(math.radians(SLOPE_DEG))                           # ~6.1 km
FINAL_M = 1000.0          # the last kilometre: down over the pads, the path no longer matters
SHOW_M = 200000.0         # the profile is judged from this distance on
COARSE_M = 5000000.0      # before that only course and distance (COARSE), up to here
MAX_DIVE_DEG = 60.0       # a steeper dive aborts the glide (emergency drop): extend instead
DIRECT_MIN_DEG = 15.0     # after the glide: a direct line to the pads between these is fine
DIRECT_MAX_DEG = 55.0
DOT_DEG = 3.0             # in the glide one dot of the glide slope scale ...
ON_DOTS = 1.5             # ... and on the path within this many
LOC_DOT_DEG = 5.0         # one dot of the localizer
LOC_MAX_DEG = 25.0        # farther off the course the beam is lost: no localizer
END_TOL_M = 3000.0        # the glide's predicted end this close to the glide end point is fine
LEG_MAX_S = 1800.0        # a glide edge older than this is another approach
LOOK_M = 1000.0           # this close to a gate the next one is the aim
LINE_MAX = 44             # like the other overlay blocks
GLIDE_BIT = GLIDE         # Status.json Flags2: glide mode (shipstate, audit E13)
# 18.12.2026: the speed after the glide (speed_target). The approach to Trophy Camp flew 177 m/s over ground
# with ~100 m/s sink from 5.7 km out and came over the pads 1.2 km high.
SINK_OK_MS = 100.0        # the sink rate to plan with after the glide until own approaches say
SINK_MIN_MS = 20.0        # a learnt sink rate counts between these (m/s)
SINK_MAX_MS = 250.0
SINK_FLOOR_MS = 10.0      # a sink rate divided by a high gravity never below this
SINK_KEEP = 9             # per ship type and gravity band the last nine approaches; the median counts
SINK_SAMPLES = 5          # an approach teaches with this many sink samples after the glide ...
SINK_SAMPLE_ALT = (300.0, 6000.0)   # ... between these heights, sinking faster than SINK_MIN_MS
SINK_KEY = "approach_sinks"   # the database's meta key: JSON {ship type: {band: [m/s, ...]}}
G_BANDS = (("low", 1.0), ("mid", 2.0), ("high", None))   # gravity bands, below 1 g, 1-2 g, above
RESET_KEY = "approach_reset_applied"   # meta: the FIS reset mark (learn_reset.json "approach") already applied
THIN_APPROACHES = 3       # LEARNING STATUS calls a sink rate from fewer approaches thin
G0 = 9.80665              # m/s^2 per g
ROCK_KG_M3 = 5500.0       # density for a body known by its radius alone (rocky, Earth-like)
GRAV_CONST = 6.674e-11
EARTH_KG = 5.972e24
SPEED_MAX_MS = 250.0      # after the glide never faster over ground than this ...
SPEED_MIN_MS = 15.0       # ... the slowest target (hovering over the pad)
TO_GO_S = 15.0            # ... and not faster than the aim point in this many seconds
SLOW_SHARE = 1.2          # SLOW TO above 120 % of the target (and 15 m/s over it) ...
SLOW_OVER_MS = 15.0
FAST_SHARE = 0.6          # ... SPEED UP below 60 % (and 30 m/s under it), not in the final
FAST_UNDER_MS = 30.0
AREA_M = 10000.0          # the station's area: down in it, or out of it again, ends the approach
REARM_M = 30000.0         # the same target again only after this far away or this high once
CALL_M = 7500.0           # the game takes a docking request from here on
CALL_S = 15.0             # s: how long the call to ask for docking stays
# 18.12.2026: stations on the ground - no fixed pad layout; from the docking
# grant the approach's pad block leads (the overlay pad line and the FIS page
# LANDING PAD stay out of it, so the two never say different things)
SURFACE_PORTS = ("CraterOutpost", "CraterPort", "OnFootSettlement", "SurfaceStation", "PlanetaryConstructionDepot")


def surface_port(station_type: Any) -> bool:
    """A station on the ground (journal StationType, any case)."""
    return isinstance(station_type, str) and station_type.lower() in {s.lower() for s in SURFACE_PORTS}


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def glide_end_alt(values: Any) -> float:
    """The glide end height (m): the median of the logged ones in range
    (learn_glide_end), GLIDE_END_ALT_M without any."""
    ok = sorted(v for v in (_num(x) for x in (values or [])) if v is not None
                and GLIDE_END_MIN_M <= v <= GLIDE_END_MAX_M)
    if not ok:
        return GLIDE_END_ALT_M
    n = len(ok)
    return ok[n // 2] if n % 2 else (ok[n // 2 - 1] + ok[n // 2]) / 2.0


def learn_glide_end(values: Any, alt: Any, dist: Any) -> Optional[List[float]]:
    """The list with one more glide end: the game ended its glide `alt`
    metres up, `dist` metres from the target. None when it does not count -
    no target near (farther than the glide gate), or out of range."""
    a, d = _num(alt), _num(dist)
    if a is None or d is None or d > GATE_M or not GLIDE_END_MIN_M <= a <= GLIDE_END_MAX_M:
        return None
    old = [v for v in (_num(x) for x in (values or [])) if v is not None]
    return (old + [round(a)])[-GLIDE_END_KEEP:]


def body_gravity_g(gravity_ms2: Any = None, radius_m: Any = None, mass_em: Any = None) -> Optional[float]:
    """The body's surface gravity in g - its size counts: the scan's
    SurfaceGravity (m/s^2) when known, else from its mass (earth masses) and
    radius, else from the radius alone at ROCK_KG_M3; None without any."""
    g, r, m = _num(gravity_ms2), _num(radius_m), _num(mass_em)
    if g is not None and g > 0:
        return g / G0
    if r is None or r <= 0:
        return None
    if m is not None and m > 0:
        return GRAV_CONST * m * EARTH_KG / (r * r) / G0
    return 4.0 / 3.0 * math.pi * GRAV_CONST * ROCK_KG_M3 * r / G0


def g_band(g: Any) -> str:
    """The gravity band (G_BANDS) of a body of `g`; low when not known."""
    v = _num(g)
    for name, top in G_BANDS:
        if v is None or top is None or v < top:
            return name
    return G_BANDS[-1][0]


def _ship(ship: Any) -> str:
    return str(ship or "").strip().lower() or "?"


def _median(values: Any) -> Optional[float]:
    vals = sorted(v for v in (_num(x) for x in (values or [])) if v is not None)
    return vals[len(vals) // 2] if vals else None


def _band_list(book: Any, ship: Any, band: str) -> List[float]:
    per = book.get(_ship(ship)) if isinstance(book, dict) else None
    vals = per.get(band) if isinstance(per, dict) else None
    return [v for v in (_num(x) for x in (vals if isinstance(vals, list) else []))
            if v is not None and SINK_MIN_MS <= v <= SINK_MAX_MS]


def sink_plan(book: Any, ship: Any, g: Any = None) -> Dict[str, Any]:
    """The sink rate to plan with after the glide on a body of gravity `g`:
    {"sink", "g", "band", "n" (own approaches behind it), "scaled" (divided
    by g: an estimate above 1 g)}. The ship type's approaches in this band
    when there are any; else its approaches below 1 g (SINK_OK_MS without),
    divided by g above 1 g."""
    band, gv = g_band(g), _num(g)
    own = _band_list(book, ship, band)
    if own:
        return {"sink": _median(own), "g": gv, "band": band, "n": len(own), "scaled": False}
    low = _band_list(book, ship, "low")
    base = _median(low) or SINK_OK_MS
    scaled = band != "low" and gv is not None and gv > 1.0
    sink = max(SINK_FLOOR_MS, base / gv) if scaled else base
    return {"sink": sink, "g": gv, "band": band, "n": 0 if scaled else len(low), "scaled": scaled}


def reset_pending(reset_ts: Any, applied: Any) -> bool:
    """20.12.2026: True when the commander reset the approach learning in the
    FIS (learn_reset.json "approach" at `reset_ts`) after the last reset the
    plugin applied (meta RESET_KEY): until then the learnt values count as
    forgotten, in the plugin and the FIS."""
    r, a = _num(reset_ts), _num(applied)
    return r is not None and (a is None or r > a)


def _loads(raw: Any, kind: type) -> Any:
    try:
        got = json.loads(raw) if isinstance(raw, str) and raw else None
    except ValueError:
        got = None
    return got if isinstance(got, kind) else kind()


def learnt_status(glide_raw: Any, sink_raw: Any, reset_ts: Any = None, applied: Any = None) -> Dict[str, Any]:
    """LEARNING STATUS (20.12.2026): what the approach aid learnt - the glide
    end (median of n glides, or the default) and per ship type and gravity
    band the sink rate after the glide (median of n approaches, thin below
    THIN_APPROACHES) - from the meta values as stored (JSON text). A
    pending reset (reset_pending) shows nothing learnt."""
    pending = reset_pending(reset_ts, applied)
    ends = [] if pending else _loads(glide_raw, list)
    book = {} if pending else _loads(sink_raw, dict)
    n_ends = sum(1 for v in (_num(x) for x in ends) if v is not None and GLIDE_END_MIN_M <= v <= GLIDE_END_MAX_M)
    sinks = []
    for ship in sorted(book):
        for band, _limit in G_BANDS:
            vals = _band_list(book, ship, band)
            if vals:
                sinks.append({"ship": ship, "band": band, "sink": _median(vals), "n": len(vals),
                              "thin": len(vals) < THIN_APPROACHES})
    return {"glide_end_m": glide_end_alt(ends), "glide_n": n_ends, "glide_default_m": GLIDE_END_ALT_M,
            "sink_default": SINK_OK_MS, "sinks": sinks, "since": _num(reset_ts), "pending": pending}


def sink_samples(res: Optional[Dict[str, Any]]) -> Optional[float]:
    """The sink rate of one fix when it teaches (learn_sink): after the
    glide, short of the final, SINK_SAMPLE_ALT high and sinking."""
    if not res or res.get("phase") != "approach" or res.get("state") == "final":
        return None
    sink, alt = _num(res.get("sink_ms")), _num(res.get("alt_m"))
    if sink is None or alt is None or sink < SINK_MIN_MS or not SINK_SAMPLE_ALT[0] <= alt <= SINK_SAMPLE_ALT[1]:
        return None
    return sink


def learn_sink(book: Any, ship: Any, samples: Any, g: Any = None) -> Optional[Dict[str, Any]]:
    """A new book when one approach flew SINK_SAMPLES sink rates after the
    glide (sink_samples): its median, appended to the ship type's gravity
    band (the last SINK_KEEP). None when it teaches nothing."""
    vals = [v for v in (_num(x) for x in (samples or [])) if v is not None]
    med = _median(vals) if len(vals) >= SINK_SAMPLES else None
    if med is None or not SINK_MIN_MS <= med <= SINK_MAX_MS:
        return None
    out: Dict[str, Any] = {}
    for k, per in (book.items() if isinstance(book, dict) else ()):
        if isinstance(per, dict):
            out[k] = {b: list(v) for b, v in per.items() if isinstance(v, list)}
    per = out.setdefault(_ship(ship), {})
    band = g_band(g)
    per[band] = (per.get(band) or [])[1 - SINK_KEEP:] + [round(med, 1)]
    return out


def speed_target(d: float, alt: Any, sink: float) -> Optional[float]:
    """After the glide: the speed over ground for this place - `sink` (m/s,
    the sink rate to plan with) times distance over height, so the height is
    gone when the distance is (both measured as Status.json gives them: over
    the ground, along the sphere - exact on any body size); at most the aim
    point in TO_GO_S seconds and SPEED_MAX_MS; at or below the 15-degree band
    only the time cap (hold the altitude, no sink needed). None without an
    altitude."""
    a = _num(alt)
    if a is None:
        return None
    cap = max(SPEED_MIN_MS, min(SPEED_MAX_MS, d / TO_GO_S))
    angle = math.degrees(math.atan2(max(a, 0.0), max(d, 1.0)))
    if angle <= DIRECT_MIN_DEG:
        return cap
    return max(SPEED_MIN_MS, min(cap, sink / math.tan(math.radians(angle))))


def _speed_verdict(gs: Any, want: Optional[float], final: bool) -> Optional[str]:
    v = _num(gs)
    if v is None or want is None:
        return None
    if v > want * SLOW_SHARE and v - want > SLOW_OVER_MS:
        return "slow"
    if not final and v < want * FAST_SHARE and want - v > FAST_UNDER_MS:
        return "faster"
    return "ok"


def _curved(r: Any) -> Optional[float]:
    v = _num(r)
    return v if v is not None and v > 0 else None


def dive_deg(d: float, h: float, r: Any = None, h2: float = 0.0) -> float:
    """The dive angle against the local horizon (degrees) that leads from
    `h` metres up to `h2` metres up `d` metres on (along the ground) on a body
    of radius `r`, held all the way: atan(r * ln((r+h)/(r+h2)) / d) - a
    little flatter than (h-h2)/d, as the horizon tilts on the way; flat
    without a radius."""
    rr = _curved(r)
    rise = h - h2 if rr is None else rr * (math.log1p(h / rr) - math.log1p(h2 / rr))
    return math.degrees(math.atan2(rise, max(d, 1.0)))


def path_dist(h: float, r: Any = None) -> float:
    """How far from the settlement the path is `h` metres high."""
    rr, t = _curved(r), math.tan(math.radians(SLOPE_DEG))
    return h / t if rr is None else rr * math.log1p(h / rr) / t


def faf(end_alt: Any = None, r: Any = None) -> Tuple[float, float]:
    """(distance, height) of the glide end on the path - the final approach fix."""
    h = _num(end_alt) or GLIDE_END_ALT_M
    return path_dist(h, r), h


def profile_alt(d: float, r: Any = None) -> float:
    """The altitude (m) the path asks for `d` metres from the settlement:
    SLOPE_DEG to the local horizon all the way (dive_deg) - on a body of
    radius `r` r * (exp(d tan / r) - 1), flat d tan without one."""
    rr, x = _curved(r), max(0.0, d) * math.tan(math.radians(SLOPE_DEG))
    return x if rr is None else rr * math.expm1(x / rr)


def _gate(d: float, after: bool, fd: float, fa: float, gm: float = GATE_M) -> Tuple[str, str, float, float]:
    """(phase, next gate, gate distance, gate altitude) for distance d; `gm`
    the glide gate's distance on this body (path_dist). Closer than LOOK_M
    to a gate the one after it counts: right at a gate the dive to it would
    say nothing (0 degrees)."""
    if after:
        return "approach", "pads", 0.0, 0.0
    phase = "orbit" if d > gm else "glide"
    for name, gd, galt in (("glide", gm, GATE_ALT_M), ("faf", fd, fa)):
        if d - gd >= LOOK_M:
            return phase, name, gd, galt
    return phase, "pads", 0.0, 0.0


def find_target(marks: Iterable[Any], name: Optional[str]) -> Optional[Dict[str, Any]]:
    """The settlement mark whose label is the target's name (case and
    spaces ignored), the newest with a position; None without one."""
    want = " ".join(str(name or "").split()).casefold()
    if not want:
        return None
    best = None
    for m in marks:
        m = dict(m)
        if m.get("kind") != "settlement" or " ".join(str(m.get("label") or "").split()).casefold() != want:
            continue
        lat, lon = _num(m.get("lat")), _num(m.get("lon"))
        if lat is None or lon is None:
            continue
        if best is None or str(m.get("ts") or "") >= str(best.get("ts") or ""):
            best = {"name": m.get("label"), "lat": lat, "lon": lon, "ts": m.get("ts")}
    return best


def _dots(angle: Optional[float], after: bool) -> Optional[float]:
    """The glide slope deviation in dots (+ = above the path). In the glide
    one dot is DOT_DEG; after it the band's edges (15 and 55 degrees) are
    two dots below and above the 30-degree line."""
    if angle is None:
        return None
    off = angle - SLOPE_DEG
    if not after:
        return off / DOT_DEG
    return 2.0 * off / ((DIRECT_MAX_DEG if off > 0 else SLOPE_DEG) - (SLOPE_DEG if off > 0 else DIRECT_MIN_DEG))


def _state(d: float, dots: Optional[float], need: Optional[float], coarse: bool, after: bool) -> str:
    if coarse:
        return "coarse"
    if d < FINAL_M:
        return "final"
    if dots is None:
        return "unknown"
    lim = 2.0 if after else ON_DOTS
    if dots > lim:
        return "steep" if after or (need is not None and need > MAX_DIVE_DEG) else "high"
    return "low" if dots < -lim else "on"


def _leg_fix(fix: Any, body: Any, now: Optional[float]) -> Optional[Dict[str, Any]]:
    """A glide edge of the leg on this body and recent enough, else None."""
    if not isinstance(fix, dict) or fix.get("body") != body:
        return None
    if now is not None and (_num(fix.get("t")) is None or now - fix["t"] > LEG_MAX_S):
        return None
    if _num(fix.get("lat")) is None or _num(fix.get("lon")) is None:
        return None
    return fix


def _leg(leg: Any, pos: Dict[str, Any], target: Dict[str, Any], r: float,
         now: Optional[float]) -> Tuple[Optional[Dict[str, Any]], bool]:
    """(where this approach's glide began - the localizer's course - or
    None, whether the game's glide has ended near the target since)."""
    leg = leg if isinstance(leg, dict) else {}
    begin = _leg_fix(leg.get("begin"), pos.get("body"), now)
    end = _leg_fix(leg.get("end"), pos.get("body"), now)
    if begin is not None and surface_distance_m(begin["lat"], begin["lon"], target["lat"], target["lon"], r) > SHOW_M:
        begin = None
    glided = end is not None and (begin is None or end.get("t", 0) >= begin.get("t", 0)) and \
        surface_distance_m(end["lat"], end["lon"], target["lat"], target["lon"], r) <= GATE_M
    return begin, glided


def _loc(begin: Optional[Dict[str, Any]], lat: float, lon: float, target: Dict[str, Any], r: float,
         d: float) -> Optional[float]:
    """The localizer: degrees off the course from the glide's beginning to
    the settlement, seen from the settlement (+ = right of it); None
    without a course, in the last FINAL_M or farther off than LOC_MAX_DEG."""
    if begin is None or d < FINAL_M:
        return None
    d13 = surface_distance_m(begin["lat"], begin["lon"], lat, lon, r)
    course = bearing_deg(begin["lat"], begin["lon"], target["lat"], target["lon"])
    xtd = d13 * math.sin(math.radians(bearing_deg(begin["lat"], begin["lon"], lat, lon) - course)) if d13 > 1 else 0.0
    deg = math.degrees(math.atan2(xtd, d))
    return deg if abs(deg) <= LOC_MAX_DEG else None


def _glide_end(d: float, alt: Optional[float], speed: Optional[Dict[str, float]], fd: float,
               fa: float) -> Tuple[Optional[float], Optional[str]]:
    """In the glide: where it ends at this sink rate (metres before the
    settlement, negative = past it) and the verdict ok / steeper /
    shallower against the glide end point."""
    gs, sink = (speed or {}).get("gs"), (speed or {}).get("sink")
    if alt is None or gs is None or sink is None or sink < 50.0 or alt <= fa:
        return None, None
    end = d - (alt - fa) * gs / sink
    if abs(end - fd) <= END_TOL_M:
        return end, "ok"
    return end, "steeper" if end < fd else "shallower"


def solve(pos: Dict[str, Any], target: Optional[Dict[str, Any]], radius: Any,
          speed: Optional[Dict[str, float]] = None, leg: Any = None, end_alt: Any = None,
          now: Optional[float] = None, plan: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The approach from `pos` (lat, lon, alt, heading, landed, mode, body as
    the plugin keeps Status.json) to `target` (find_target) on a body of
    `radius` metres. None when there is nothing to show: no target, no
    position, landed or docked, out of the ship, or farther than COARSE_M.
    Between SHOW_M and COARSE_M the state is "coarse" and target_alt_m is
    the altitude where the profile begins (at SHOW_M), with no deviation.
    `speed` (Track.speed) adds the sink rates and the glide's end; `leg`
    ({"begin", "end"}: the glide's edges, leg_edge) the localizer and
    whether the glide has ended; `end_alt` the learnt glide end height
    (glide_end_alt); `now` drops leg edges older than LEG_MAX_S; `plan` the
    sink rate to plan with on this body (sink_plan) for the speed after the
    glide. The path and the angles take the body's size (`radius`) in."""
    r = _num(radius)
    lat, lon = _num(pos.get("lat")), _num(pos.get("lon"))
    if not target or not r or r <= 0 or lat is None or lon is None:
        return None
    if pos.get("landed") or pos.get("docked") or (pos.get("mode") or "ship") != "ship":
        return None
    d = surface_distance_m(lat, lon, target["lat"], target["lon"], r)
    if d > COARSE_M:
        return None
    brg = bearing_deg(lat, lon, target["lat"], target["lon"])
    hdg, alt = _num(pos.get("heading")), _num(pos.get("alt"))
    coarse = d > SHOW_M
    fd, fa = faf(end_alt, r)
    gm = path_dist(GATE_ALT_M, r)
    begin, glided = _leg(leg, pos, target, r, now)
    after = not coarse and (d <= fd or glided)
    phase, gate, gd, galt = _gate(d, after, fd, fa, gm)
    path_alt = profile_alt(min(d, SHOW_M), r)
    angle = None if alt is None else dive_deg(d, max(alt, 0.0), r)
    dev = None if alt is None or coarse else alt - path_alt
    dots = None if coarse else _dots(angle, after)
    # the dive from here to the next gate; below it the ship holds (negative)
    need = None if alt is None or coarse else dive_deg(d - gd, alt, r, galt)
    state = _state(d, dots, need, coarse, after)
    gs = (speed or {}).get("gs")
    ask = None
    if gs is not None and alt is not None and need is not None and state not in ("final", "low"):
        # over the ground the height to lose over the way to the gate (exact on any size)
        ask = gs * min(max(alt - galt, 0.0) / max(d - gd, 1.0), math.tan(math.radians(MAX_DIVE_DEG)))
    end, verdict = _glide_end(d, alt, speed, fd, fa) if phase == "glide" and state != "final" else (None, None)
    pl = plan or sink_plan(None, None)
    want = speed_target(d, alt, pl["sink"]) if after else None
    return {"name": target["name"], "lat": target["lat"], "lon": target["lon"],
            "dist_m": d, "bearing": brg, "turn": None if hdg is None else relative_deg(brg, hdg),
            "phase": "coarse" if coarse else phase, "slope_deg": SLOPE_DEG, "target_alt_m": path_alt,
            "alt_m": alt, "dev_m": dev, "angle_now_deg": angle, "gs_dots": dots,
            "loc_deg": None if coarse else _loc(begin, lat, lon, target, r, d),
            "course": None if begin is None else {"lat": begin["lat"], "lon": begin["lon"]},
            "loc_dot_deg": LOC_DOT_DEG, "glided": glided, "faf_m": fd, "faf_alt_m": fa,
            "gate_m": gm, "gate_top_m": GATE_ALT_M, "radius_m": r,
            # the corridor's edges for a drawing: in the glide +-ON_DOTS, after it the direct band
            "glide_band_deg": [SLOPE_DEG - ON_DOTS * DOT_DEG, SLOPE_DEG + ON_DOTS * DOT_DEG],
            "direct_band_deg": [DIRECT_MIN_DEG, DIRECT_MAX_DEG],
            "gate": gate, "gate_dist_m": gd, "gate_alt_m": galt, "need_deg": need,
            "glide_end_m": end, "glide_end": verdict,
            "gs_ms": gs, "sink_ms": (speed or {}).get("sink"), "sink_ask_ms": ask, "state": state,
            "speed_want_ms": want, "speed": _speed_verdict(gs, want, state == "final"),
            "sink_plan_ms": pl["sink"], "gravity_g": pl.get("g"), "sink_scaled": bool(pl.get("scaled"))}


_SAY = {"on": "ON PATH", "high": "HIGH", "low": "LOW - HOLD ALT", "steep": "TOO HIGH - EXTEND",
        "final": "FINAL - DOWN OVER THE PADS", "unknown": "ALTITUDE NOT KNOWN"}
_SAY_AFTER = {"on": "DIRECT OK", "steep": "TOO HIGH - CIRCLE", "low": "LOW - HOLD ALT"}
_PHASE = {"orbit": "ORBIT", "glide": "GLIDE", "approach": "DIRECT", "coarse": "ORBIT"}
_GATE = {"glide": "GLIDE", "faf": "GLIDE END", "pads": "PADS"}


def _signed(m: float) -> str:
    return ("+" if m >= 0 else "-") + fmt_dist(abs(m))


def _speed_text(m: float) -> str:
    return "%.1f km/s" % (m / 1000.0) if abs(m) >= 1000 else "%.0f m/s" % m


def _gate_line(res: Dict[str, Any]) -> str:
    """NEXT GLIDE 25.0 km AT 43.3 km  DIVE 34 - the gate and the way to it;
    in the glide with a speed where it ends: GLIDE END ~7.9 km OUT  OK."""
    if res.get("glide_end") is not None:
        e = res["glide_end_m"]
        where = "~%s OUT" % fmt_dist(e) if e >= 0 else "%s PAST" % fmt_dist(-e)
        return "GLIDE END %s  %s" % (where, res["glide_end"].upper())
    g = res["gate"]
    where = "NEXT PADS" if g == "pads" else \
        "NEXT %s %s AT %s" % (_GATE[g], fmt_dist(res["gate_alt_m"]), fmt_dist(res["gate_dist_m"]))
    need = res["need_deg"]
    # low: hold the altitude and meet the path from below, as on an ILS
    how = "HOLD ALT" if need is None or need < 0 or res["state"] == "low" else "DIVE %.0f" % need
    return "%s  %s" % (where, how)


def speed_line(res: Optional[Dict[str, Any]]) -> Optional[Tuple[str, str]]:
    """After the glide (18.12.2026): GS 179 m/s  SLOW TO ~120  SINK 98 m/s -
    above 1 g without own approaches there the gravity in place of the sink
    rate (GS 90 m/s  SLOW TO ~40  2.3G); (text, "warn" / "dim"); None without
    a target speed or a ground speed."""
    if not res or res.get("speed") is None:
        return None
    word = {"slow": "SLOW TO ~%.0f", "faster": "SPEED UP TO ~%.0f", "ok": "SPEED OK ~%.0f"}[res["speed"]]
    text = "GS %s  %s" % (_speed_text(res["gs_ms"]), word % res["speed_want_ms"])
    if res.get("sink_scaled") and res.get("gravity_g"):
        text += "  %.1fG" % res["gravity_g"]          # above 1 g: an estimate until own approaches there
    elif res.get("sink_ms") is not None and len(text) + 15 <= LINE_MAX:
        text += "  SINK %s" % _speed_text(res["sink_ms"])
    return text[:LINE_MAX], "warn" if res["speed"] == "slow" else "dim"


def _sink_line(res: Dict[str, Any]) -> Optional[str]:
    """SINK 52 m/s ASK 58  GS 160 m/s - only with a ground speed."""
    if res["gs_ms"] is None or res["state"] in ("coarse", "final"):
        return None
    sink = res["sink_ms"]
    text = "SINK %s" % ("-" if sink is None else _speed_text(sink))
    if res["sink_ask_ms"] is not None:
        text += " ASK %s" % _speed_text(res["sink_ask_ms"])
    return "%s  GS %s" % (text, _speed_text(res["gs_ms"]))


def _say(res: Dict[str, Any]) -> str:
    state = res["state"]
    if res["phase"] == "approach" and state in _SAY_AFTER:
        return _SAY_AFTER[state]
    return _SAY[state]


def lines(res: Optional[Dict[str, Any]], heading: Any = None,
          colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """Overlay lines (LINE_MAX wide) for a solve() result:

        APPROACH Demolition Unlimited
        GLIDE 30 DEG 20.0 km brg 284 < 12
        ALT ~13.0 km / 11.5 km  ON PATH
        GLIDE END ~7.9 km OUT  OK      (no speed: NEXT GLIDE END 3.5 km AT 6.1 km  DIVE 31)
        SINK 1.2 km/s ASK 1.3 km/s  GS 2.2 km/s

    Farther than SHOW_M (coarse) the third line, pale, says where the
    profile begins: "PATH FROM 200 km AT ~115 km"; after the glide DIRECT
    and the angle band; the sink line only with a ground speed (Track)."""
    if not res:
        return []
    col = colours or {}
    c_head, c_data = col.get("head", "#3EF2E0"), col.get("data", "#7CFF6B")
    c_warn, c_dim = col.get("warn", "#FFB23E"), col.get("dim", "#8FA3A6")
    hdg = _num(heading)
    head = ("APPROACH %s" % res["name"])[:LINE_MAX]
    seg = "%s %g DEG" % (_PHASE.get(res["phase"], "GLIDE"), res["slope_deg"]) if res["phase"] != "approach" \
        else "DIRECT %g-%g" % (DIRECT_MIN_DEG, DIRECT_MAX_DEG)
    way = ("%-12s %7s %s" % (seg, fmt_dist(res["dist_m"]), course_text(res["bearing"], hdg)))[:LINE_MAX]
    state = res["state"]
    out = [(head, c_head), (way, c_data)]
    if state == "coarse":
        out.append(("PATH FROM %s AT ~%s" % (fmt_dist(SHOW_M), fmt_dist(res["target_alt_m"])), c_dim))
        return out
    sp = speed_line(res)
    sp_line = None if sp is None else (sp[0], c_warn if sp[1] == "warn" else c_dim)
    if state == "final" or res["alt_m"] is None:
        out.append((_SAY[state], c_head if state == "final" else c_data))
        return out + ([sp_line] if sp_line else [])
    if res["phase"] == "approach":
        tail = "ALT ~%s  ANGLE %.0f  %s" % (fmt_dist(max(res["alt_m"], 0.0)), res["angle_now_deg"], _say(res))
    else:
        tail = "ALT ~%s / %s  %s" % (fmt_dist(max(res["alt_m"], 0.0)), fmt_dist(res["target_alt_m"]), _say(res))
        if state == "high" and len(tail) + 1 + len(_signed(res["dev_m"])) <= LINE_MAX:
            tail += " " + _signed(res["dev_m"])
    colour = c_warn if state in ("high", "low", "steep") else c_data
    out.append((tail[:LINE_MAX], colour))
    gl = _gate_line(res)
    warn = state == "steep" or res.get("glide_end") not in (None, "ok")
    out.append((gl[:LINE_MAX], c_warn if warn else c_data))
    sink = None if sp_line else _sink_line(res)
    if sp_line:
        out.append(sp_line)                     # after the glide the speed hint replaces the sink line
    elif sink:
        out.append((sink[:LINE_MAX], c_dim))
    return out


def _scale(v: Optional[float], half: int = 4) -> str:
    """One ASCII scale, two dots each side, a mark each half dot; o = the ship."""
    cells = ["-"] * (2 * half + 1)
    cells[half] = "|"
    if v is not None:
        cells[half + max(-half, min(half, int(round(v * half / 2.0))))] = "o"
    return "".join(cells)


def ils_text(res: Optional[Dict[str, Any]]) -> Optional[str]:
    """The two scales as one ASCII line for an overlay that cannot draw
    shapes, the ship's place on each: "G/S LO[----|-o--]HI LOC L[--o-|----]R"
    (here a little high and left of the course; LOC only with a course).
    None when there is nothing
    to show (far, final, no altitude)."""
    if not res or res["state"] in ("coarse", "final") or res.get("gs_dots") is None:
        return None
    text = "G/S LO[%s]HI" % _scale(res["gs_dots"])
    if res.get("loc_deg") is not None:          # the course is known from the glide's beginning on
        text += " LOC L[%s]R" % _scale(res["loc_deg"] / LOC_DOT_DEG)
    return text


def call_line(colours: Optional[Dict[str, str]] = None) -> Line:
    """The short call at CALL_M: docking can be asked for now."""
    return ("IN RANGE - REQUEST DOCKING", (colours or {}).get("head", "#3EF2E0"))


def unknown_line(name: Optional[str], colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """The target is a settlement on this body whose place is not known yet:
    one pale line - the first ApproachSettlement records it."""
    if not name:
        return []
    dim = (colours or {}).get("dim", "#8FA3A6")
    return [("APPROACH %s - not known yet" % str(name)[:LINE_MAX - 25], dim)]


class Track:
    """Ground speed and sink rate from successive Status.json fixes (the
    game reports no speed). Fixes closer than MIN_DT seconds wait for the
    next; a gap over MAX_DT, another body or a missing altitude starts over;
    a value older than STALE_S is not given."""

    MIN_DT = 0.8
    MAX_DT = 10.0
    STALE_S = 6.0
    SMOOTH = 0.5            # share of the newest sample

    def __init__(self) -> None:
        self.last: Optional[Dict[str, Any]] = None
        self.gs: Optional[float] = None
        self.sink: Optional[float] = None
        self.t: Optional[float] = None

    def reset(self) -> None:
        """Forget the fixes: a new body, a gap, no position."""
        self.last = self.gs = self.sink = self.t = None

    def feed(self, pos: Dict[str, Any], radius: Any, now: float) -> None:
        """One fix (lat, lon, alt, body) at monotonic or wall time `now`."""
        r, alt = _num(radius), _num(pos.get("alt"))
        lat, lon = _num(pos.get("lat")), _num(pos.get("lon"))
        if not r or lat is None or lon is None or alt is None:
            self.reset()
            return
        fix = {"body": pos.get("body"), "lat": lat, "lon": lon, "alt": alt, "t": now}
        last = self.last
        if last is None or last["body"] != fix["body"] or not 0 <= now - last["t"] <= self.MAX_DT:
            self.reset()
            self.last = fix
            return
        dt = now - last["t"]
        if dt < self.MIN_DT:
            return
        gs = surface_distance_m(last["lat"], last["lon"], lat, lon, r) / dt
        sink = (last["alt"] - alt) / dt
        k = self.SMOOTH
        self.gs = gs if self.gs is None else k * gs + (1 - k) * self.gs
        self.sink = sink if self.sink is None else k * sink + (1 - k) * self.sink
        self.t, self.last = now, fix

    def speed(self, now: float) -> Optional[Dict[str, float]]:
        """{"gs": m/s over ground, "sink": m/s down (negative = climbing)}."""
        if self.t is None or self.gs is None or self.sink is None or now - self.t > self.STALE_S:
            return None
        return {"gs": self.gs, "sink": self.sink}


def glide_note(on: bool, alt: Any, res: Optional[Dict[str, Any]]) -> str:
    """The log line when the game's glide begins or ends (Status.json
    Flags2 GLIDE_BIT), with the distance to the target when one is known -
    the glide ends near a target teach the glide end (learn_glide_end)."""
    a = _num(alt)
    height = "?" if a is None else fmt_dist(max(a, 0.0))
    text = "approach | glide %s at %s altitude" % ("began" if on else "ended", height)
    if res:
        text += ", %s from %s (profile: glide gate %s at %s, glide end %s at %s)" % (
            fmt_dist(res["dist_m"]), res["name"], fmt_dist(GATE_ALT_M), fmt_dist(res.get("gate_m") or GATE_M),
            fmt_dist(res["faf_alt_m"]), fmt_dist(res["faf_m"]))
    return text


def leg_edge(leg: Optional[Dict[str, Any]], on: bool, pos: Optional[Dict[str, Any]],
             now: float) -> Dict[str, Any]:
    """The leg after a glide edge: its beginning (on) - which starts a new
    leg - or its end, where the ship is now (pos: body, lat, lon, alt)."""
    fix = None
    if pos and _num(pos.get("lat")) is not None and _num(pos.get("lon")) is not None:
        fix = {"body": pos.get("body"), "lat": pos["lat"], "lon": pos["lon"], "alt": pos.get("alt"), "t": now}
    if on:
        return {"begin": fix, "end": None}
    return dict(leg or {}, end=fix)


def _key(name: Any) -> str:
    return " ".join(str(name or "").split()).casefold()


class Arming:
    """When the approach is shown (18.12.2026, user): once down at the
    target (within AREA_M) it is done; flying out of the AREA_M around the
    target ends it too, whatever the height (an approach given up). The
    same target counts again only after the ship was REARM_M away or REARM_M
    high once; another target - or the target chosen anew - at once. From
    the docking grant (a pad, with or without the docking computer) the pad
    block takes over until docked or the grant ends. At CALL_M a short call:
    docking can be asked for now."""

    def __init__(self) -> None:
        self.key: Optional[str] = None
        self.armed = True
        self.inside = False
        self.called = False
        self.call_until = 0.0
        self.grant: Optional[Dict[str, Any]] = None

    def target(self, name: Any) -> None:
        """The game's target now (None without one): another one arms."""
        k = _key(name) or None
        if k != self.key:
            self.key, self.armed, self.inside, self.called = k, True, False, False

    def update(self, d: float, alt: Any, down: bool, now: float) -> bool:
        """One fix `d` metres from the target: whether the approach shows.
        A new call (CALL_M reached) starts here; calling() tells."""
        a = _num(alt) or 0.0
        if down:
            if d <= AREA_M:
                self.armed = self.inside = False
            return False
        if not self.armed:
            if d >= REARM_M or a >= REARM_M:
                self.armed, self.inside, self.called = True, False, False
            else:
                return False
        if d <= AREA_M:
            self.inside = True
        elif self.inside:
            self.armed = self.inside = False          # left the area: given up
            return False
        if d <= CALL_M and not self.called and self.grant is None:
            self.called, self.call_until = True, now + CALL_S
        return self.grant is None

    def calling(self, now: float) -> bool:
        """The call to ask for docking is on."""
        return self.grant is None and now < self.call_until

    def granted(self, pad: Any, station: Any) -> None:
        """DockingGranted: the pad block from now on."""
        self.grant = {"pad": pad, "station": station}
        self.call_until = 0.0

    def ended(self) -> None:
        """Docked, cancelled, timed out, denied, gone: the grant is over."""
        self.grant = None


def pads(marks: Iterable[Any], station: Any = None) -> List[Dict[str, Any]]:
    """The landing pads learnt from own dockings ("pad" marks: label
    "Pad 3", detail the station), one per station and pad, the median of its
    dockings (ships set down a little apart; a docking logged far off - a
    wrong pad grant, a touchdown beside the pad - does not pull the place
    away, review 20.12.2026); only `station` when given."""
    want = _key(station) if station else None
    acc: Dict[Tuple[str, str], List[Any]] = {}
    for m in marks:
        m = dict(m)
        lat, lon = _num(m.get("lat")), _num(m.get("lon"))
        if m.get("kind") != "pad" or lat is None or lon is None:
            continue
        st = str(m.get("detail") or "")
        if want is not None and _key(st) != want:
            continue
        a = acc.setdefault((st, str(m.get("label") or "")), [[], [], ""])
        a[0].append(lat)
        a[1].append(lon)
        a[2] = max(a[2], str(m.get("ts") or ""))
    out = []
    for (st, label), (las, los, ts) in acc.items():
        num = label.rsplit(" ", 1)[-1]
        out.append({"station": st, "label": label, "pad": int(num) if num.isdigit() else None,
                    "lat": statistics.median(las), "lon": statistics.median(los), "n": len(las), "ts": ts})
    out.sort(key=lambda p: (p["station"], p["pad"] if p["pad"] is not None else 999, p["label"]))
    return out


def pad_place(marks: Iterable[Any], station: Any, pad: Any) -> Optional[Dict[str, Any]]:
    """Where pad `pad` of `station` lies, when an own docking taught it."""
    for p in pads(marks, station):
        if p["pad"] == pad:
            return p
    return None


def pad_lines(grant: Dict[str, Any], pos: Dict[str, Any], radius: Any, place: Optional[Dict[str, Any]],
              target: Optional[Dict[str, Any]], speed: Optional[Dict[str, float]] = None,
              colours: Optional[Dict[str, str]] = None, res: Optional[Dict[str, Any]] = None) -> List[Line]:
    """The pad block from the docking grant until down, in place of the
    approach:

        PAD 3 - Demolition Unlimited
        ALT ~420 m  SINK 5 m/s
        PAD 340 m brg 040 30 >           (learnt from an own docking)
        SETTLEMENT 1.2 km brg 040 30 >   (else the settlement's point ...)
        pad position not known yet       (... and this, pale)
        GS 179 m/s  SLOW TO ~120         (18.12.: `res`, solve() to the pad or the settlement)"""
    col = colours or {}
    c_head, c_data, c_dim = col.get("head", "#3EF2E0"), col.get("data", "#7CFF6B"), col.get("dim", "#8FA3A6")
    pad = grant.get("pad")
    head = ("PAD %s - %s" % (pad if pad is not None else "?", grant.get("station") or "")).rstrip(" -")
    out = [(head[:LINE_MAX], c_head)]
    alt = _num(pos.get("alt"))
    if alt is not None:
        text = "ALT ~%s" % fmt_dist(max(alt, 0.0))
        if speed and speed.get("sink") is not None:
            text += "  SINK %s" % _speed_text(speed["sink"])
        out.append((text, c_data))
    r, lat, lon = _num(radius), _num(pos.get("lat")), _num(pos.get("lon"))
    to, what = (place, "PAD") if place else (target, "SETTLEMENT") if target else (None, "")
    if to and r and lat is not None and lon is not None:
        d = surface_distance_m(lat, lon, to["lat"], to["lon"], r)
        text = "%s %s %s" % (what, fmt_dist(d), course_text(bearing_deg(lat, lon, to["lat"], to["lon"]),
                                                            _num(pos.get("heading"))))
        out.append((text[:LINE_MAX], c_data))
    if not place:
        out.append(("pad position not known yet", c_dim))
    sp = speed_line(res)
    if sp:
        out.append((sp[0], col.get("warn", "#FFB23E") if sp[1] == "warn" else c_dim))
    return out
