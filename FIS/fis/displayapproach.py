# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
18.12.2026 APPROACH: the cockpit display page `approach` - while the approach
aid leads down to a known settlement on this body (the plugin's approach.py,
the `approach` of model.build_surface, the same answer FIS PLANET draws):
the numbers for the display's picture - a glide slope and a localizer scale
as on an airliner's primary flight display, the profile from the side with
the corridor - and the same as plain lines. Level 0 always: no cause calls
it up; the situation layer shows it while an approach is active (closer than
the profile's 200 km, not landed, no pad granted - LANDING PAD leads then).
"""

from typing import Any, Dict, List, Optional, Tuple

from . import linemsg
from .displaysurface import surface_now

__all__ = ["page_approach", "active", "lines", "msg_lines"]

# the state in words - as the overlay and FIS PLANET say it (approach.lines, surface.js)
SAY = {"on": "ON PATH", "high": "HIGH – DESCEND", "low": "LOW – HOLD ALTITUDE", "steep": "TOO HIGH – EXTEND",
       "final": "FINAL – DOWN OVER THE PADS", "unknown": "ALTITUDE NOT KNOWN", "coarse": "ORBITAL CRUISE"}
SAY_AFTER = {"on": "DIRECT – FINE", "steep": "TOO HIGH – CIRCLE", "low": "LOW – HOLD ALTITUDE"}
END = {"ok": "about right", "steeper": "steeper", "shallower": "shallower"}
# 19.12.2026: while the docking computer flies (model._surface_approach `autodock`)
AUTODOCK = "DOCKING COMPUTER FLIES – no guidance"
# after the glide (18.12.2026): the speed over ground against the one that fits the situation
SPEED = {"slow": "slow to ~{v} m/s", "faster": "speed up to ~{v} m/s", "ok": "fits (~{v} m/s)"}


def page_approach(app: Any, live: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The page: {"id": "approach", "level": 0, "approach": the approach (model.build_surface), or None}."""
    surf, _sig = surface_now(app, live)
    a = (surf or {}).get("approach") if surf and surf.get("here") else None
    return {"id": "approach", "level": 0, "approach": dict(a) if isinstance(a, dict) else None}


def active(page: Optional[Dict[str, Any]]) -> bool:
    """The situation's `approach`: an approach closer than the profile's start (not coarse)."""
    a = (page or {}).get("approach")
    return isinstance(a, dict) and a.get("state") not in (None, "coarse")


def _km(m: Any) -> Dict[str, Any]:
    v = float(m or 0.0)
    return linemsg.msg("{dist} km", dist=round(v / 1000.0, 1)) if abs(v) >= 1000 else \
        linemsg.msg("{dist} m", dist=round(v))


def _say(a: Dict[str, Any]) -> str:
    st = a.get("state") or "unknown"
    return SAY_AFTER.get(st, SAY.get(st, st)) if a.get("phase") == "approach" else SAY.get(st, st)


def _end_line(a: Dict[str, Any]) -> Optional[Tuple[str, str, Dict[str, Any]]]:
    """Where the glide ends at this sink rate, or the next gate."""
    m = linemsg.msg
    if a.get("glide_end"):
        e = float(a.get("glide_end_m") or 0.0)
        where = m("glide ends {d} km out", d=round(e / 1000.0, 1)) if e >= 0 else \
            m("glide ends {d} km past", d=round(-e / 1000.0, 1))
        return linemsg.line("active" if a["glide_end"] == "ok" else "warn",
                            linemsg.join([where, m(END[a["glide_end"]])]))
    if a.get("need_deg") is None or a.get("state") in ("final", "coarse"):
        return None
    if a.get("gate") == "pads":
        return linemsg.line("active", m("next: the pads · dive {n}°", n=round(float(a["need_deg"]))))
    tpl = "next: glide gate at {d} km · dive {n}°" if a.get("gate") == "glide" else \
        "next: glide end at {d} km · dive {n}°"
    return linemsg.line("active", m(tpl, d=round(float(a.get("gate_dist_m") or 0) / 1000.0, 1),
                                    n=round(float(a["need_deg"]))))


def _speed_line(a: Dict[str, Any]) -> Optional[Tuple[str, str, Dict[str, Any]]]:
    """After the glide: the speed over ground and the one that fits; above 1 g
    without own approaches there the gravity, the sink rate an estimate."""
    if not a.get("speed") or a.get("gs_ms") is None or a.get("speed_want_ms") is None:
        return None
    m = linemsg.msg
    parts = [m("speed {gs} m/s", gs=round(float(a["gs_ms"]))), m(SPEED[a["speed"]], v=round(float(a["speed_want_ms"])))]
    if a.get("sink_scaled") and a.get("gravity_g"):
        parts.append(m("{g} g – sink rate estimated", g=round(float(a["gravity_g"]), 1)))
    return linemsg.line("warn" if a["speed"] == "slow" else "active", linemsg.join(parts))


def msg_lines(page: Dict[str, Any]) -> List[Tuple[str, str, Dict[str, Any]]]:
    """The page as plain (state, text, message) lines: the settlement, distance
    and course; the state with the altitude; where the glide ends or the next
    gate; after the glide the speed. While the docking computer flies only
    that it flies."""
    m = linemsg.msg
    a = page.get("approach")
    if not a:
        return [linemsg.line("na", m("No approach - target a known settlement on this body."))]
    head = [m("{name}", name=str(a.get("name") or "?")), _km(a.get("dist_m")),
            m("course {b}°", b=round(float(a.get("bearing") or 0)) % 360)]
    out = [linemsg.line("active", linemsg.join(head))]
    if a.get("autodock"):                           # 19.12.: the docking computer flies - no orders
        return out + [linemsg.line("active", m(AUTODOCK))]
    st = a.get("state")
    warn = st in ("high", "low", "steep")
    say = m(_say(a))
    if a.get("alt_m") is not None and st not in ("final", "coarse"):
        say = linemsg.join([say, m("altitude {alt} km · angle {deg}°", alt=round(max(0.0, a["alt_m"]) / 1000.0, 1),
                                   deg=round(float(a.get("angle_now_deg") or 0)))])
    out.append(linemsg.line("warn" if warn else "active", say))
    for extra in (_end_line(a), _speed_line(a)):
        if extra:
            out.append(extra)
    return out


def lines(page: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The page as plain (state, text) lines."""
    return [(state, text) for state, text, _m in msg_lines(page)]
