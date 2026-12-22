# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG2 (5.2.0, user 29.11.2026): fuel safety - the nearest scoop star.

Three steps, all read and display only:

1. At 5 full-range jumps left or fewer (deepspace.FuelState, the
   commander's own fitted burn curve and mass) the overlay warns: "fuel low,
   ~5 jumps, nearest scoop star X in n ly". The line stands out for a few
   seconds when it starts (it alternates colour), then stays steady.
2. At 2 jumps or fewer the flight target becomes a fuel stop: the nearest
   scoopable star that the fuel still reaches, with its reason.
3. A button copies that star's name to the clipboard - for the galaxy
   map's search. Nothing is sent to the game.

Where the star class comes from (local only, nothing online):

* the plugin database - ``systems.star_class`` (FSDJump/StartJump,
  FSDTarget and NavRoute.json's StarClass, all from the journal) and the
  arrival star's scan (``bodies.star_type`` at 0 ls);
* EDDiscovery's ``EDDSystem.sqlite`` has no star class we can rely on: its
  SystemTable carries an ``info`` column whose meaning is not documented,
  and its values do not follow the galaxy's star mix (checked 01.12.2026),
  so it is not used;
* where nothing is known: the share of scoopable arrival stars the plugin
  has seen per mass code (id64 & 7), shown with "~" and "seen n".

Standard library only; the FIS imports this module too.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__:
    from .deepspace import is_scoopable
    from .situation import LINE_MAX
else:                                      # run on its own / from the FIS
    from deepspace import is_scoopable  # type: ignore
    from situation import LINE_MAX  # type: ignore

Line = Tuple[str, str]

WARN_JUMPS = 5            # overlay warning from here on
STOP_JUMPS = 2            # the flight target becomes a fuel stop
ONSET_S = 10.0            # s the warning stands out after it starts
NEAR_R = 250.0            # ly searched at most around the ship
FAR_LS = 20000.0          # this far from the arrival star, a jump out beats the supercruise back
CALM_WHERE = "scoop star ahead"
AMBER, RED, DIM = "#FFB000", "#FF4040", "#9A8A70"
IN_SHIP, DOCKED, LANDED = 1 << 24, 1 << 0, 1 << 1

__all__ = ["WARN_JUMPS", "STOP_JUMPS", "level_of", "scoop_ahead", "calm", "one_jump_reach", "safe_range",
           "scoop_rows", "nearest_scoop", "scoop_text", "masscode_share", "estimate_here", "FuelWatch",
           "fuel_stop", "overlay_lines"]

_SQL_SYS = ("SELECT name, id64, x, y, z, star_class FROM systems WHERE star_class IS NOT NULL "
            "AND star_class != '' AND x BETWEEN ? AND ? AND y BETWEEN ? AND ? AND z BETWEEN ? AND ?")
_SQL_STAR = ("SELECT s.name, s.id64, s.x, s.y, s.z, b.star_type star_class FROM bodies b "
             "JOIN systems s ON s.id64 = b.sys_id64 WHERE b.kind = 'Star' AND b.star_type IS NOT NULL "
             "AND IFNULL(b.arrival_ls, 0) < 0.01 AND s.x BETWEEN ? AND ? AND s.y BETWEEN ? AND ? "
             "AND s.z BETWEEN ? AND ?")


def level_of(jumps_left: Optional[int], topped: bool = False) -> Optional[str]:
    """None, "low" (<= WARN_JUMPS) or "critical" (<= STOP_JUMPS). `topped`
    (FuelState.topped): a tank that misses less than one jump is never low."""
    if jumps_left is None:
        return None
    if jumps_left <= STOP_JUMPS:
        return "critical"
    if jumps_left <= WARN_JUMPS and not topped:
        return "low"
    return None


def scoop_ahead(hops: Optional[Sequence[Optional[str]]], jumps_left: Optional[int]) -> Optional[bool]:
    """KOMFORT: is a scoop star at hand? `hops` are the star classes of the
    current system followed by the next route hops (NavRoute order, current
    system first). True when the current star or any of the next
    max(1, jumps_left - 1) hops is scoopable; False when the route covers
    that many hops and none is; None when it cannot be told (no route, too
    short, an unknown class in the window)."""
    if not hops or jumps_left is None:
        return None
    window = list(hops[:1 + max(1, int(jumps_left) - 1)])
    if any(is_scoopable(c) for c in window):
        return True
    if len(window) < 1 + max(1, int(jumps_left) - 1) or any(not c for c in window):
        return None
    return False


def calm(level: Optional[str], scoop: Optional[bool], ahead: Optional[bool]) -> bool:
    """KOMFORT: the low-fuel warning is shown dimmed - level "low" (never
    "critical"), a fuel scoop fitted (known) and a scoop star at hand."""
    return level == "low" and scoop is True and ahead is True


def one_jump_reach(fs: Any, steps: int = 24) -> float:
    """The longest single jump the fuel in the tank still pays for, up to
    the ship's maximum range (bisection on the fitted burn curve)."""
    top = float(getattr(fs, "max_jump", 0.0) or 0.0)
    level = float(getattr(fs, "level", 0.0) or 0.0)
    if top <= 0 or level <= 0:
        return 0.0
    c = fs.cost_of(top)
    if c is not None and c <= level:
        return top
    lo, hi = 0.0, top
    for _ in range(steps):
        mid = (lo + hi) / 2.0
        cm = fs.cost_of(mid)
        if cm is not None and cm <= level:
            lo = mid
        else:
            hi = mid
    return lo


def safe_range(fs: Any) -> float:
    """Light years the fuel still carries: the full-range jumps left times
    the range, or - with less than one full jump - the one shorter jump."""
    j = fs.jumps_left
    if j:
        # laden, the longest jump is shorter than MaxJumpRange (06.12.2026)
        return j * float(getattr(fs, "full_jump", None) or fs.max_jump)
    return one_jump_reach(fs)


def scoop_rows(cx: Any, pos: Sequence[float], radius: float = NEAR_R) -> List[Dict[str, Any]]:
    """Systems with a known arrival star class in the cube around pos, from
    the plugin database (cx: a sqlite3 connection or anything with an
    execute returning rows). One row per name; the journal's own class
    first, the arrival star's scan where that is missing."""
    x, y, z = (float(v) for v in pos)
    args = (x - radius, x + radius, y - radius, y + radius, z - radius, z + radius)
    out: Dict[str, Dict[str, Any]] = {}
    for sql, src in ((_SQL_SYS, "journal"), (_SQL_STAR, "scan")):
        try:
            rows = cx.execute(sql, args).fetchall()
        except Exception:                  # an older database without the column
            continue
        for r in rows:
            name = r[0]
            if not name or r[2] is None or name.lower() in out:
                continue
            out[name.lower()] = {"name": name, "id64": r[1], "x": r[2], "y": r[3], "z": r[4],
                                 "star_class": r[5], "source": src}
    return list(out.values())


def nearest_scoop(rows: Iterable[Dict[str, Any]], pos: Sequence[float], reach: float,
                  here_ls: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The nearest scoopable system within reach (ly), with its distance,
    or None. Distance 0 means: you are at one - scoop here.

    here_ls: how far the body you are at is from the arrival star (ls). Past
    FAR_LS (test 04.12.: a companion 405 428 ls out) the system you are in
    only counts when no other scoop star is in reach - then with "far_ls"."""
    best: Optional[Dict[str, Any]] = None
    far: Optional[Dict[str, Any]] = None
    for r in rows:
        if not is_scoopable(r.get("star_class")):
            continue
        d = math.dist(tuple(pos), (r["x"], r["y"], r["z"]))
        if d > reach + 1e-6:
            continue
        if d < 0.05 and here_ls is not None and here_ls > FAR_LS:
            far = dict(r, dist=round(d, 2), far_ls=float(here_ls))
            continue
        if best is None or d < best["dist"]:
            best = dict(r, dist=round(d, 2))
    return best or far


def scoop_text(near: Dict[str, Any]) -> str:
    """The panel's words for where to scoop (near from nearest_scoop)."""
    if near.get("far_ls"):
        return "scoop: arrival star %s %.0f ls away, no other in reach" % (near["name"], near["far_ls"])
    if near["dist"] < 0.05:
        return "scoop here"
    return "scoop: %s %.0f ly" % (near["name"], near["dist"])


def masscode_share(rows: Iterable[Tuple[Any, Any]]) -> Dict[int, Tuple[int, int]]:
    """Per mass code: (scoopable, seen) over (id64, star class) pairs the
    plugin knows - the "~" when nothing near is known."""
    out: Dict[int, List[int]] = {}
    for id64, sc in rows:
        if not id64 or not sc:
            continue
        mc = int(id64) & 7
        cell = out.setdefault(mc, [0, 0])
        cell[1] += 1
        cell[0] += 1 if is_scoopable(sc) else 0
    return {k: (v[0], v[1]) for k, v in out.items()}


def estimate_here(share: Dict[int, Tuple[int, int]], mc: Optional[int]) -> Optional[Dict[str, Any]]:
    """{p, n, mc} - the learnt share of scoopable arrival stars at that mass
    code (or over all, when that code was never seen), None without data."""
    if mc is not None and share.get(mc, (0, 0))[1] >= 5:
        k, n = share[mc]
    else:
        k = sum(v[0] for v in share.values())
        n = sum(v[1] for v in share.values())
        mc = None
    if n <= 0:
        return None
    return {"p": k / float(n), "n": n, "mc": mc}


NO_SCOOP_LOW = "NO SCOOP: DOCK TO REFUEL"      # NS1: the ship has no fuel scoop
NO_SCOOP_CRIT = "NO SCOOP: DOCK NOW"


def fuel_stop(jumps_left: Optional[int], near: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Step 2: at STOP_JUMPS or fewer, the nearest reachable scoop star as
    the fuel stop {name, dist, star_class, reason}; None otherwise or when
    you are at one already."""
    if level_of(jumps_left) != "critical" or not near or near["dist"] < 0.05:
        return None
    return {"name": near["name"], "dist": near["dist"], "star_class": near.get("star_class"),
            "reason": "fuel stop: %d full-range jump%s left, nearest scoop star (%s)" % (
                jumps_left, "" if jumps_left == 1 else "s", near.get("star_class") or "?")}


def _where(near: Optional[Dict[str, Any]], est: Optional[Dict[str, Any]]) -> str:
    """The second half of the warning: where to scoop."""
    if near and near.get("far_ls"):
        return "SCOOP ARRIVAL STAR %.0fK LS" % (near["far_ls"] / 1000.0)
    if near and near["dist"] < 0.05:
        return "SCOOP HERE"
    if near:
        return "SCOOP %s %.0f LY" % (near["name"], near["dist"])
    if est:
        return "NO KNOWN SCOOP STAR ~%.0f%% (%d)" % (100 * est["p"], est["n"])
    return "NO KNOWN SCOOP STAR"


def _no_scoop_where(level: Optional[str], p: Optional[Dict[str, Any]], room: int) -> str:
    """NS3: the second half of the warning without a fuel scoop, at most
    `room` characters: "REFUEL <sys> <d> LY" (only the system name is cut,
    the distance always stays), "REFUEL HERE" in the point's system; without
    a known refuel point the NS1 text (dock to refuel / dock now)."""
    if not p:
        return NO_SCOOP_CRIT if level == "critical" else NO_SCOOP_LOW
    try:
        d = float(p.get("dist") or 0.0)
    except (TypeError, ValueError):
        d = 0.0
    if d < 0.05:
        return "REFUEL HERE"
    tail = " %.0f LY" % d
    name = str(p.get("system") or p.get("name") or "")[:max(0, room - len("REFUEL ") - len(tail))].rstrip()
    return "REFUEL %s%s" % (name, tail)


def overlay_lines(level: Optional[str], jumps_left: Optional[int], near: Optional[Dict[str, Any]],
                  est: Optional[Dict[str, Any]], flags: Any, onset_age: float,
                  scoop: Optional[bool] = None, refuel: Optional[Dict[str, Any]] = None,
                  ahead: Optional[bool] = None) -> List[Line]:
    """The overlay's fuel line: amber when low, red when critical; in the
    ship and away from a pad only. In the first ONSET_S seconds the colour
    alternates every second (the only blinking), then it stays. NS1: a ship
    without a fuel scoop (scoop False) is told to dock, never to scoop; NS3:
    with a known refuel point (refuel), where to - "REFUEL <sys> <d> LY".
    KOMFORT: a low warning with a scoop fitted and a scoop star ahead (calm)
    is dim, without the onset flicker, and says so."""
    try:
        flags = int(flags or 0)
    except (TypeError, ValueError):
        return []
    if level is None or not flags & IN_SHIP or flags & (DOCKED | LANDED):
        return []
    head = "FUEL CRITICAL %d JUMP%s" % (jumps_left, "" if jumps_left == 1 else "S") \
        if level == "critical" else "FUEL LOW ~%d JUMPS" % jumps_left
    if calm(level, scoop, ahead):
        return [(("%s - %s" % (head, CALM_WHERE))[:LINE_MAX], DIM)]
    col = RED if level == "critical" else AMBER
    if 0 <= onset_age < ONSET_S and int(onset_age) % 2 == 1:
        col = DIM
    where = _no_scoop_where(level, refuel, LINE_MAX - len(head) - 3) if scoop is False else _where(near, est)
    return [(("%s - %s" % (head, where))[:LINE_MAX], col)]


class FuelWatch:
    """What the plugin knows between two checks: the level, when it began,
    the nearest scoop star the last background check found and (NS3, no
    fuel scoop) the nearest refuel point it found."""

    def __init__(self) -> None:
        self.level: Optional[str] = None
        self.since = 0.0
        self.near: Optional[Dict[str, Any]] = None
        self.est: Optional[Dict[str, Any]] = None
        self.pos: Optional[Tuple[float, float, float]] = None
        self.scoop: Optional[bool] = None       # NS1: fuel scoop fitted (FuelState.scoop)
        self.refuel: Optional[Dict[str, Any]] = None    # NS3: nearest refuel point (refuelguard)
        self.ahead: Optional[bool] = None       # KOMFORT: a scoop star within the next jumps (scoop_ahead)
        self.topped = False                     # the tank misses less than one jump (FuelState.topped)
        self._calm = False                      # the last line was a calm one

    def update(self, jumps_left: Optional[int], now: float) -> bool:
        """Note the level; True when it just got worse (the onset)."""
        lvl = level_of(jumps_left, self.topped)
        rank = {None: 0, "low": 1, "critical": 2}
        worse = rank[lvl] > rank[self.level]
        if worse:
            self.since = now
        self.level = lvl
        return worse

    def lines(self, jumps_left: Optional[int], flags: Any, now: float) -> List[Line]:
        """The overlay line for this moment."""
        self.update(jumps_left, now)
        quiet = calm(self.level, self.scoop, self.ahead)
        if self._calm and not quiet and self.level is not None:
            self.since = now                    # the calm is over: an onset, like a worsening
        self._calm = quiet
        return overlay_lines(self.level, jumps_left, self.near, self.est, flags, now - self.since, self.scoop,
                             self.refuel, self.ahead)

    def stop(self, jumps_left: Optional[int]) -> Optional[Dict[str, Any]]:
        """The fuel stop now, if any - never a scoop star without a scoop (NS1):
        then the nearest refuel point (NS3), if one is known."""
        if self.scoop is False:
            return _refuel().stop_for(jumps_left, self.refuel)
        return fuel_stop(jumps_left, self.near)


def _refuel() -> Any:
    """The refuel module, imported late: it imports this one (STOP_JUMPS)."""
    if __package__:
        from . import refuel
    else:                                  # run on its own / from the FIS
        import refuel  # type: ignore
    return refuel
