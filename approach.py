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

The profile (18.12.2026, after real approaches): one continuous descent of
SLOPE_DEG (30) from orbital cruise through the game's glide - the ship meets
the glide gate (GATE_ALT_M, where the game starts its glide) nose down at
the angle the game likes - down to the final approach fix (FAF_M); from
there FINAL_SLOPE_DEG (20), like the Space Shuttle's outer glide slope;
under FINAL_M the pads are in sight. An airliner's 3 degrees would make a
ship crawl for minutes; the old single 6-degree path sent it into the glide
some 240 km short of the settlement.

For each fix:

* distance and course to the settlement and the turn to it;
* the altitude the profile asks for at that distance and the deviation;
* the next gate (glide gate, final approach fix, pads) and the dive angle
  from here to it - relative to where the ship is, not only high or low;
* a state: ``on``, ``high``, ``steep`` (too high to make the gate below
  MAX_DIVE_DEG - extend), ``low`` (hold the altitude and meet the path from
  below, as an airliner meets its glide slope), ``final`` in the last
  FINAL_M, ``coarse`` farther than SHOW_M (course, distance and where the
  profile begins only);
* with a ground speed from Track: the sink rate now and the one the dive
  asks for (ground speed x tan(angle), the pilot's rule).

The gate heights are estimates (players' reports, ohne Gewaehr); the plugin
logs where the game's glide really begins and ends (glide_note) so they can
be set from own flights. Read and display only - it gives numbers, it flies
nothing. The altitude is approximate: Status.json measures from the ground
below the ship (from the mean radius high up), and the settlement's own
elevation is not known.

The result is plain numbers so the overlay, the FIS PLANET view and later a
3D planet view can draw it each their own way. No EDMC imports.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

if __package__:
    from .surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m
else:                                      # run on its own / from the FIS
    from surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m  # type: ignore

__all__ = ["SLOPE_DEG", "FINAL_SLOPE_DEG", "GATE_ALT_M", "GATE_M", "FAF_M", "FAF_ALT_M", "SHOW_M", "COARSE_M",
           "FINAL_M", "MAX_DIVE_DEG", "GLIDE_BIT", "AREA_M", "REARM_M", "CALL_M", "CALL_S", "profile_alt",
           "find_target", "solve", "lines", "unknown_line", "Track", "glide_note", "Arming", "pads",
           "pad_place", "call_line", "pad_lines"]

Line = Tuple[str, str]

SLOPE_DEG = 30.0          # orbital cruise and glide: the game's glide wants the nose 30-45 degrees down
FINAL_SLOPE_DEG = 20.0    # final approach: the Space Shuttle's outer glide slope was 18-20 degrees
GATE_ALT_M = 25000.0      # the game starts its glide about here (estimate; glide_note logs the real one)
FAF_M = 8000.0            # final approach fix: the 20-degree final begins here
FINAL_M = 2000.0          # the last part: the pads are in sight, the path no longer matters
FAF_ALT_M = FAF_M * math.tan(math.radians(FINAL_SLOPE_DEG))                       # ~2.9 km
GATE_M = FAF_M + (GATE_ALT_M - FAF_ALT_M) / math.tan(math.radians(SLOPE_DEG))     # ~46 km
SHOW_M = 200000.0         # the profile is judged from this distance on
COARSE_M = 5000000.0      # before that only course and distance (COARSE), up to here
MAX_DIVE_DEG = 60.0       # a steeper dive aborts the glide (emergency drop): extend instead
LOOK_M = 1000.0           # this close to a gate the next one is the aim
TOL_FRAC = 0.2            # "on the path" within this share of the asked altitude ...
TOL_MIN_M = 100.0         # ... and never closer than this
LINE_MAX = 44             # like the other overlay blocks
GLIDE_BIT = 1 << 12       # Status.json Flags2: glide mode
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


def profile_alt(d: float) -> float:
    """The altitude (m) the profile asks for `d` metres from the settlement."""
    d = max(0.0, d)
    if d <= FAF_M:
        return d * math.tan(math.radians(FINAL_SLOPE_DEG))
    return FAF_ALT_M + (d - FAF_M) * math.tan(math.radians(SLOPE_DEG))


def _gate(d: float) -> Tuple[str, str, float, float, float]:
    """(phase, next gate, gate distance, gate altitude, slope) for distance
    d. Closer than LOOK_M to a gate the one after it counts: right at a
    gate the dive to it would say nothing (0 degrees)."""
    phase, slope = ("orbit", SLOPE_DEG) if d > GATE_M else ("glide", SLOPE_DEG) if d > FAF_M \
        else ("approach", FINAL_SLOPE_DEG)
    for name, gd, galt in (("glide", GATE_M, GATE_ALT_M), ("faf", FAF_M, FAF_ALT_M)):
        if d - gd >= LOOK_M:
            return phase, name, gd, galt, slope
    return phase, "pads", 0.0, 0.0, slope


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


def _state(d: float, dev: Optional[float], tol: float, need: Optional[float], coarse: bool) -> str:
    if coarse:
        return "coarse"
    if d < FINAL_M:
        return "final"
    if dev is None:
        return "unknown"
    if dev > tol:
        return "steep" if need is not None and need > MAX_DIVE_DEG else "high"
    return "low" if dev < -tol else "on"


def solve(pos: Dict[str, Any], target: Optional[Dict[str, Any]], radius: Any,
          speed: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    """The approach from `pos` (lat, lon, alt, heading, landed, mode as the
    plugin keeps Status.json) to `target` (find_target) on a body of
    `radius` metres. None when there is nothing to show: no target, no
    position, landed or docked, out of the ship, or farther than COARSE_M.
    Between SHOW_M and COARSE_M the state is "coarse" and target_alt_m is
    the altitude where the profile begins (at SHOW_M), with no deviation.
    `speed` (Track.speed) adds the sink rate now and the one asked for."""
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
    phase, gate, gd, galt, slope = _gate(d)
    want = profile_alt(min(d, SHOW_M))
    dev = None if alt is None or coarse else alt - want
    # the dive from here to the next gate; below it the ship holds (negative)
    need = None if alt is None or coarse else math.degrees(math.atan2(alt - galt, max(d - gd, 1.0)))
    state = _state(d, dev, max(TOL_MIN_M, TOL_FRAC * want), need, coarse)
    gs = (speed or {}).get("gs")
    ask = None
    if gs is not None and need is not None and state not in ("final", "low"):
        ask = gs * math.tan(math.radians(min(max(need, 0.0), MAX_DIVE_DEG)))
    return {"name": target["name"], "lat": target["lat"], "lon": target["lon"],
            "dist_m": d, "bearing": brg, "turn": None if hdg is None else relative_deg(brg, hdg),
            "phase": "coarse" if coarse else phase, "slope_deg": slope, "target_alt_m": want,
            "alt_m": alt, "dev_m": dev,
            "angle_now_deg": None if alt is None else math.degrees(math.atan2(alt, max(d, 1.0))),
            "gate": gate, "gate_dist_m": gd, "gate_alt_m": galt, "need_deg": need,
            "gs_ms": gs, "sink_ms": (speed or {}).get("sink"), "sink_ask_ms": ask, "state": state}


_SAY = {"on": "ON PATH", "high": "HIGH", "low": "LOW - HOLD ALT", "steep": "TOO HIGH - EXTEND",
        "final": "FINAL - PADS AHEAD", "unknown": "ALTITUDE NOT KNOWN"}
_PHASE = {"orbit": "ORBIT", "glide": "GLIDE", "approach": "APPR", "coarse": "ORBIT"}
_GATE = {"glide": "GLIDE", "faf": "FAF", "pads": "PADS"}


def _signed(m: float) -> str:
    return ("+" if m >= 0 else "-") + fmt_dist(abs(m))


def _speed_text(m: float) -> str:
    return "%.1f km/s" % (m / 1000.0) if abs(m) >= 1000 else "%.0f m/s" % m


def _gate_line(res: Dict[str, Any]) -> str:
    """NEXT GLIDE 25.0 km AT 46.3 km  DIVE 34 - the gate and the way to it."""
    g = res["gate"]
    where = "NEXT PADS" if g == "pads" else \
        "NEXT %s %s AT %s" % (_GATE[g], fmt_dist(res["gate_alt_m"]), fmt_dist(res["gate_dist_m"]))
    need = res["need_deg"]
    # low: hold the altitude and meet the path from below, as on an ILS
    how = "HOLD ALT" if need is None or need < 0 or res["state"] == "low" else "DIVE %.0f" % need
    return "%s  %s" % (where, how)


def _sink_line(res: Dict[str, Any]) -> Optional[str]:
    """SINK 52 m/s ASK 58  GS 160 m/s - only with a ground speed."""
    if res["gs_ms"] is None or res["state"] in ("coarse", "final"):
        return None
    sink = res["sink_ms"]
    text = "SINK %s" % ("-" if sink is None else _speed_text(sink))
    if res["sink_ask_ms"] is not None:
        text += " ASK %s" % _speed_text(res["sink_ask_ms"])
    return "%s  GS %s" % (text, _speed_text(res["gs_ms"]))


def lines(res: Optional[Dict[str, Any]], heading: Any = None,
          colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """Overlay lines (LINE_MAX wide) for a solve() result:

        APPROACH Demolition Unlimited
        GLIDE 30 DEG 20.0 km brg 284 < 12
        ALT ~13.0 km / 9.8 km  HIGH +3.2 km
        NEXT FAF 2.9 km AT 8.0 km  DIVE 40
        SINK 610 m/s ASK 689 m/s  GS 820 m/s

    Farther than SHOW_M (coarse) the third line, pale, says where the
    profile begins: "PATH FROM 200 km AT ~114 km"; the sink line only with
    a ground speed (Track)."""
    if not res:
        return []
    col = colours or {}
    c_head, c_data = col.get("head", "#3EF2E0"), col.get("data", "#7CFF6B")
    c_warn, c_dim = col.get("warn", "#FFB23E"), col.get("dim", "#8FA3A6")
    hdg = _num(heading)
    head = ("APPROACH %s" % res["name"])[:LINE_MAX]
    seg = "%s %g DEG" % (_PHASE.get(res["phase"], "GLIDE"), res["slope_deg"])
    way = ("%-12s %7s %s" % (seg, fmt_dist(res["dist_m"]), course_text(res["bearing"], hdg)))[:LINE_MAX]
    state = res["state"]
    out = [(head, c_head), (way, c_data)]
    if state == "coarse":
        out.append(("PATH FROM %s AT ~%s" % (fmt_dist(SHOW_M), fmt_dist(res["target_alt_m"])), c_dim))
        return out
    if state == "final" or res["alt_m"] is None:
        out.append((_SAY[state], c_head if state == "final" else c_data))
        return out
    tail = "ALT ~%s / %s  %s" % (fmt_dist(max(res["alt_m"], 0.0)), fmt_dist(res["target_alt_m"]), _SAY[state])
    if state == "high" and len(tail) + 1 + len(_signed(res["dev_m"])) <= LINE_MAX:
        tail += " " + _signed(res["dev_m"])
    colour = c_warn if state in ("high", "low", "steep") else c_data
    out.append((tail[:LINE_MAX], colour))
    out.append((_gate_line(res)[:LINE_MAX], c_warn if state == "steep" else c_data))
    sink = _sink_line(res)
    if sink:
        out.append((sink[:LINE_MAX], c_dim))
    return out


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
    so the gate heights can be set from own flights."""
    a = _num(alt)
    height = "?" if a is None else fmt_dist(max(a, 0.0))
    text = "approach | glide %s at %s altitude" % ("began" if on else "ended", height)
    if res:
        text += ", %s from %s (profile: glide gate %s at %s, FAF %s at %s)" % (
            fmt_dist(res["dist_m"]), res["name"], fmt_dist(GATE_ALT_M), fmt_dist(GATE_M),
            fmt_dist(FAF_ALT_M), fmt_dist(FAF_M))
    return text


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
    "Pad 3", detail the station), one per station and pad, the mean of its
    dockings (ships set down a little apart); only `station` when given."""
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
        a = acc.setdefault((st, str(m.get("label") or "")), [0.0, 0.0, 0, ""])
        a[0] += lat
        a[1] += lon
        a[2] += 1
        a[3] = max(a[3], str(m.get("ts") or ""))
    out = []
    for (st, label), (la, lo, n, ts) in acc.items():
        num = label.rsplit(" ", 1)[-1]
        out.append({"station": st, "label": label, "pad": int(num) if num.isdigit() else None,
                    "lat": la / n, "lon": lo / n, "n": n, "ts": ts})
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
              colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """The pad block from the docking grant until down, in place of the
    approach:

        PAD 3 - Demolition Unlimited
        ALT ~420 m  SINK 5 m/s
        PAD 340 m brg 040 30 >           (learnt from an own docking)
        SETTLEMENT 1.2 km brg 040 30 >   (else the settlement's point ...)
        pad position not known yet       (... and this, pale)"""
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
    return out
