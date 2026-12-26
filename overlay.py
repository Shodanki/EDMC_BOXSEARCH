# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
overlay.py - cockpit overlay for SHBOXSEARCH (optional)
=======================================================
Draws two small blocks over the game through EDMCModernOverlay (or the older
EDMCOverlay) using their common `edmcoverlay` API:

  NEXT TARGETS   the next stops of the in-system route, with distance and
                 what is to be done there - refreshed whenever the route
                 changes or a stop is ticked off
  BRIEFING       a few seconds after selecting a jump target and on arrival:
                 star class, scoopable, whether any database knows the system
  SITUATION      (4.12, cockpitinfo / situation.py) in the opposite corner:
                 warnings, the landing card, the system's value, the session

Rules this module keeps:
  * it never raises - a missing or broken overlay must not touch the survey
  * it only DISPLAYS; nothing is sent to the game (Frontier's rules)
  * without an overlay plugin installed it does nothing at all

The overlay is a separate transparent window drawn by the overlay plugin on a
1280 x 960 virtual canvas; it is not part of the game's own rendering.

No EDMC imports here, so the text builders can be tested on their own.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Colour palette of the SHBOX display style
COL = {
    "head": "#3EF2E0",     # cyan - headings
    "data": "#7CFF6B",     # green - ordinary data
    "warn": "#FFB23E",     # amber - attention
    "alert": "#FF4D4D",    # red - fuel critical
    "new": "#B57CFF",      # violet - nobody has seen this yet
    "dim": "#8FA3A6",      # grey - secondary
}

# Top-left corner of each block on the 1280 x 960 canvas
ANCHORS: Dict[str, Tuple[int, int]] = {
    "top-left": (16, 96),
    "top-right": (900, 96),
    "bottom-left": (16, 690),
    "bottom-right": (900, 690),
}
POSITIONS = tuple(ANCHORS)
STATE_ANCHOR = (16, 440)  # 5.0 (own-3, user 18.11.): left middle, clear of every corner block
LINE_H = {"small": 16, "normal": 20}
BRIEFING_GAP = 8          # lines below the targets block where a briefing goes
MAX_LINES = 8
NAV_BELOW_BIO = 3         # the compass starts this many lines below the bio line
MAX_INFO = 9              # 4.12: lines of the situation column
MAX_TASKS = 4             # 5.3.0 (FL): lines of the add-on TASKS block

Line = Tuple[str, str]    # (text, colour)
# 18.12.2026: the approach's glide slope and localizer scales, as on an airliner's PFD
ILS_DOT = 20              # px per dot (two dots each side)
ILS_MAGENTA = "#FF4FD8"   # the beam's diamond (an airliner draws it magenta)
ILS_RIGHT = 380           # px right of the compass block (left of it in the right half)
Shape = Tuple[str, str, str, int, int, int, int]   # (id, colour, fill, x, y, w, h) - a rectangle


def _clamp_dots(v: float) -> float:
    return max(-2.4, min(2.4, v))


def ils_shapes(res: Optional[Dict[str, Any]], x: int, y: int) -> Tuple[List[Shape], List[Tuple[str, str, int, int]]]:
    """
    The approach's two scales at (x, y) on the 1280 x 960 canvas, as
    rectangles and labels - pure, for any client that draws shapes:

        G/S  a vertical scale, two dots up and down; the magenta box is the
             glide path - below the middle when the ship is high
        LOC  a horizontal scale below; the box is the course from the
             glide's beginning - left of the middle when the ship is right

    Returns ([], []) when there is nothing to show (no approach, far out,
    in the last kilometre, no altitude). Labels are (id, text, x, y).
    """
    if not res or res.get("state") in (None, "coarse", "final") or res.get("gs_dots") is None:
        return [], []
    shapes: List[Shape] = []
    labels: List[Tuple[str, str, int, int]] = [("gs-l", "G/S", x, y)]
    gx, cy = x + 10, y + 20 + 2 * ILS_DOT + 6
    for k in (-2, -1, 1, 2):                       # the dots: small open squares
        shapes.append(("gs%d" % k, COL["dim"], "", gx - 3, cy + k * ILS_DOT - 3, 6, 6))
    shapes.append(("gs0", COL["head"], COL["head"], gx - 9, cy - 1, 18, 2))   # the middle
    gy = cy + int(round(_clamp_dots(float(res["gs_dots"])) * ILS_DOT))
    shapes.append(("gsb", ILS_MAGENTA, ILS_MAGENTA, gx - 5, gy - 5, 10, 10))
    ly, cx = cy + 3 * ILS_DOT + 8, x + 70
    labels.append(("loc-l", "LOC", x - 4, ly - 8))
    for k in (-2, -1, 1, 2):
        shapes.append(("loc%d" % k, COL["dim"], "", cx + k * ILS_DOT - 3, ly - 3, 6, 6))
    shapes.append(("loc0", COL["head"], COL["head"], cx - 1, ly - 9, 2, 18))
    loc = res.get("loc_deg")
    if loc is not None:
        lx = cx - int(round(_clamp_dots(float(loc) / float(res.get("loc_dot_deg") or 5.0)) * ILS_DOT))
        shapes.append(("locb", ILS_MAGENTA, ILS_MAGENTA, lx - 5, ly - 5, 10, 10))
    return shapes, labels


# ---------------------------------------------------------------------------
# Text builders (pure)
# ---------------------------------------------------------------------------

def _stop_tasks(body: Any) -> str:
    out = []
    if getattr(body, "sig_bio", 0) and getattr(body, "organics", 0) < body.sig_bio:
        hint = getattr(body, "bio_hint", "") or ""
        out.append("BIO %d%s" % (body.sig_bio - body.organics,
                                 (" " + hint[:28]) if hint else ""))
    if getattr(body, "kind", "") == "Planet" and not getattr(body, "mapped", False):
        work = getattr(body, "work_label", None)
        label = work() if callable(work) else ""
        if "DSS" in (label or ""):
            out.append("DSS")
    if getattr(body, "was_discovered", None) == 0:
        out.append("NEW")
    return " ".join(out)


def targets_lines(route: Any, done: Iterable[int], limit: int = 3) -> List[Line]:
    """NEXT TARGETS block from a sysroute.SystemRoute."""
    if route is None or not getattr(route, "stops", None):
        return []
    done = set(done or ())
    left = [s for s in route.stops if s.body.body_id not in done]
    if not left:
        return [("SHBOX > %s" % (route.system or "system"), COL["head"]),
                ("all stops done", COL["data"])]
    out: List[Line] = [("SHBOX > NEXT TARGETS", COL["head"])]
    for i, s in enumerate(left[:limit], 1):
        name = (s.body.short or s.body.name or "?")[:18]
        tasks = _stop_tasks(s.body)
        colour = COL["new"] if getattr(s.body, "was_discovered", None) == 0 \
            else (COL["warn"] if "BIO" in tasks else COL["data"])
        out.append(("%d  %-18s %7.0f LS  %s" % (i, name, s.leg_ls, tasks), colour))
    rest_min = sum(s.leg_s + s.work_s for s in left) / 60.0
    out.append(("%d of %d left  ~%.0f min" % (len(left), len(route.stops), rest_min),
                COL["dim"]))
    return out


def _star_line(sc: str, scoop: Optional[bool]) -> Line:
    """STAR line of the briefing: class, and whether a fuel scoop works."""
    return ("STAR  %s%s" % (sc, "  scoopable" if scoop else
                            ("  NOT scoopable" if scoop is False else "")),
            COL["data"] if scoop or scoop is None else COL["warn"])


def _known_lines(info: Dict[str, Any]) -> List[Line]:
    """What the databases know of the place (shells.info_level)."""
    src = info.get("known_sources")
    level = info.get("level")
    if level == "stub":                 # 5.6.0: Spansh has the name only
        return [("NAME ONLY - Spansh knows no body, nobody scanned it", COL["new"])]
    if src:
        return [("KNOWN  %s" % ", ".join(src), COL["dim"])]
    if level == "inhabited":
        return [("INHABITED - known to the databases", COL["dim"])]
    if level == "unchecked":
        # I1: nobody was asked about this place - never claim "no database"
        return [("NOT CHECKED - outside our data frame", COL["dim"])]
    if level == "checked" or (level is None and src is not None):
        out = [("IN NO DATABASE - first discovery likely", COL["new"])]
        if info.get("checked_by"):
            out.append(("checked: %s" % ", ".join(info["checked_by"]), COL["dim"]))
        return out
    return []


def _odds_line(odds: Dict[str, Any]) -> Line:
    """FX5: the chance of a find (findodds), how many visits it is learnt
    from, and the cell that decided it."""
    p = float(odds.get("p") or 0.0)
    text = "FIND ~%.0f %% (%d)  %s" % (100 * p, int(odds.get("n") or 0), odds.get("reason") or "")
    return (text[:44], COL["new"] if p >= 0.15 else COL["data"] if p >= 0.05 else COL["dim"])


def _lost_line(lost: Dict[str, Any]) -> Line:
    """Visited, yes - but what you did there went down with the ship."""
    bits = [b for b in ("%d scan" % lost["scan"] if lost.get("scan") else "",
                        "%d map" % lost["map"] if lost.get("map") else "",
                        "%d bio" % len(lost["bio"]) if lost.get("bio") else "") if b]
    return (("LOST IN CRASH  %s - redo" % ", ".join(bits))[:44], COL["alert"])


def _jumps_left_lines(info: Dict[str, Any]) -> List[Line]:
    """The briefing's fuel line; S2: with a ship nobody confirmed yet it carries a ? and says so."""
    unsure = bool(info.get("ship_unconfirmed"))
    out: List[Line] = [("FUEL  %d full-range jumps%s" % (info["jumps_left"], "?" if unsure else ""), COL["dim"])]
    if unsure:
        out.append(("  (ship unconfirmed)", COL["dim"]))
    return out


def briefing_lines(info: Dict[str, Any]) -> List[Line]:
    """
    BRIEFING block. info keys (all optional):
      name, kind ('target' | 'arrival'), star_class, scoopable (bool),
      known_sources (list of database names), visited (bool),
      boxel_open (int, open candidates in that boxel), jumps_left (int),
      fuel_warning (str), bodies (int), bodies_new (int),
      level ('known' | 'inhabited' | 'checked' | 'unchecked', shells.info_level),
      lost ({scan, map, bio} - data lost there in a crash, not redone yet),
      checked_by (list of sources that covered the position),
      region (codex region name),
      odds ({p, n, reason} - FX5, the chance of a find, findlog.odds_for),
      one_way ((text, colour) - SG1, deadend.overlay_line, right under the head)
    """
    name = info.get("name") or "?"
    kind = info.get("kind") or "target"
    head = "BRIEFING > %s" % name if kind == "target" else "ARRIVED > %s" % name
    out: List[Line] = [(head[:44], COL["head"])]
    sc = info.get("star_class")
    if sc:
        out.append(_star_line(sc, info.get("scoopable")))
    if info.get("region"):
        # 4.10: codex region (klightspeed's region map)
        out.append((("REGION  %s" % info["region"])[:44], COL["dim"]))
    out += _known_lines(info)
    if info.get("odds"):
        out.append(_odds_line(info["odds"]))
    if info.get("visited"):
        out.append(("visited before", COL["dim"]))
    lost = info.get("lost")
    if lost:
        out.append(_lost_line(lost))
    if info.get("also_by"):
        # C1: another commander on this PC has been there - your own
        # exploration is still open, the knowledge is shared
        out.append(("also explored by %s" % ", ".join(info["also_by"])[:26], COL["dim"]))
    if info.get("bodies"):
        nb = info.get("bodies_new") or 0
        out.append(("BODIES  %d%s" % (info["bodies"], ("  %d undiscovered" % nb) if nb else ""),
                    COL["new"] if nb else COL["data"]))
    if info.get("scoop"):
        # F1: where to scoop at the latest along the plotted route
        text, lvl = info["scoop"]
        out.append((text[:44], COL["alert"] if lvl == "alert" else
                    COL["warn"] if lvl == "warn" else COL["dim"]))
    if info.get("boxel_open"):
        out.append(("BOXEL  %d candidate%s still open" % (
            info["boxel_open"], "" if info["boxel_open"] == 1 else "s"), COL["warn"]))
    if info.get("one_way"):
        # SG1 (5.2.0): a boosted jump with no way back known
        out.insert(1, tuple(info["one_way"]))
    if info.get("wayfinder"):
        # WAYFINDER (5.2.0): the panel selection rated
        out.insert(1, ("WAYFINDER " + info["wayfinder"][:60], COL["warn"]))
    if info.get("wayfinder_next"):
        out.insert(2 if info.get("wayfinder") else 1, (info["wayfinder_next"][:64], COL["dim"]))
    if info.get("fuel_warning"):
        out.append((info["fuel_warning"][:44], COL["alert"]))
    elif info.get("jumps_left") is not None:
        out.extend(_jumps_left_lines(info))
    return out[:MAX_LINES]


# ---------------------------------------------------------------------------
# Overlay client
# ---------------------------------------------------------------------------

class CockpitOverlay:
    """Thin, failure-proof wrapper around edmcoverlay.Overlay."""

    PREFIX = "shbox-"

    # Status.json GuiFocus values where the game shows its own full-screen
    # UI and the overlay would cover it: 5 station services, 6 galaxy map,
    # 7 system map, 8 orrery, 9 FSS, 10 SAA (DSS), 11 codex.
    # 0 cockpit and 1-4 (side panels, comms, role panel) keep it visible.
    HIDE_FOCUS = frozenset({5, 6, 7, 8, 9, 10, 11})
    BRIEF_KEEP = 300        # a held-back briefing is shown up to 5 min later
    TARGETS_TTL = 900       # s the overlay keeps the targets block on screen
    TARGETS_REFRESH = 300   # s: sent again well before that runs out

    def __init__(self, log: Optional[logging.Logger] = None, client: Any = None):
        self.log = log or logger
        self._client = client
        self._tried = client is not None
        self._drawn: Dict[str, int] = {}     # group -> number of lines on screen
        self._until: Dict[str, float] = {}   # group -> when its time on screen ends
        self.enabled = True
        self.position = "top-left"
        self.size = "small"
        self.hidden = False                  # a game screen is in front
        self._last_targets: List[Line] = []
        self.mute_targets = False            # mining / on the ground: the route block steps aside
        self._mute_why: set = set()          # 4.12: why ("mining", "surface") - each lifts its own
        self._pending_brief: Optional[Tuple[List[Line], int, float]] = None
        self._targets_t = 0.0                # when the targets block was last sent
        self._last_state: List[Line] = []    # 5.0 (own-3): gear, lights, hardpoints
        self._state_t = 0.0
        self._state_raw: List[Line] = []     # the lines without the lead line, for its redraw
        self._lead: Optional[Tuple[Line, float]] = None   # 17.12.2026: the pad line and its end
        self._state_logged: Dict[str, float] = {}   # line -> when it was last logged
        self._last_tasks: List[Line] = []    # 5.3.0 (FL): the add-on TASKS block
        self._tasks_t = 0.0
        self._pending_notice: Optional[Tuple[List[Line], int, float]] = None   # 5.3: spherepause
        self._scene_off: frozenset = frozenset()   # 5.3: groups the scene leaves out (overlayscene)
        self._ils_ids: List[str] = []        # 18.12.2026: the ILS scales' shapes on screen

    # -- game screens ------------------------------------------------------
    def set_focus(self, focus: Optional[int]) -> None:
        """
        Follow Status.json GuiFocus. Selecting a jump target happens in the
        galaxy map, so a briefing drawn right away lands on top of the map's
        own system panel. While such a screen is open everything is held back
        and drawn again on the way back to the cockpit - the briefing then
        appears exactly when you look out of the canopy again.
        """
        try:
            hide = int(focus or 0) in self.HIDE_FOCUS
        except (TypeError, ValueError):
            hide = False
        if hide == self.hidden:
            return
        self.hidden = hide
        if hide:
            self.clear()
            return
        if self._last_targets and not self.mute_targets:
            self.draw("targets", self._last_targets, ttl=self.TARGETS_TTL)
        if self._last_tasks:
            self.draw("tasks", self._last_tasks, ttl=self.TARGETS_TTL)
        self._flush_brief()
        pn = self._pending_notice
        self._pending_notice = None
        if pn and time.time() - pn[2] <= self.BRIEF_KEEP:
            self.draw("notice", pn[0], ttl=pn[1])

    def _flush_brief(self) -> None:
        """Draw a held-back briefing (newest, at most BRIEF_KEEP old) - kept
        while the scene still leaves the briefing out."""
        pb = self._pending_brief
        if not pb or "brief" in self._scene_off:
            return
        self._pending_brief = None
        if time.time() - pb[2] <= self.BRIEF_KEEP:
            self.draw("brief", pb[0], ttl=pb[1])

    # -- scenes (5.3, overlayscene) ----------------------------------------
    def set_scene(self, off: Iterable[str]) -> None:
        """The groups the scene leaves out: blanked now and not drawn until
        the scene lets them back (docked, aboard on foot, on the surface).
        The route block goes through mute_route (reason "scene") so mining
        and the surface keep their own reasons; coming back, the route, the
        TASKS and a held-back briefing are drawn again at once."""
        off = frozenset(off)
        if off == self._scene_off:
            return
        gone, back = off - self._scene_off, self._scene_off - off
        self._scene_off = off
        self.mute_route("targets" in off, "scene")
        for g in gone - {"targets"}:
            self.clear(g)
        if self.hidden:
            return
        if "tasks" in back and self._last_tasks:
            self.draw("tasks", self._last_tasks, ttl=self.TARGETS_TTL)
        if "brief" in back:
            self._flush_brief()

    # -- connection --------------------------------------------------------
    def _get(self):
        if self._client is not None:
            return self._client
        if self._tried:
            return None
        self._tried = True
        try:
            import edmcoverlay  # provided by EDMCModernOverlay / EDMCOverlay
            self._client = edmcoverlay.Overlay()
            self.log.info("overlay | connected (%s)", getattr(
                edmcoverlay, "MODERN_OVERLAY_IDENTITY", {}).get("plugin", "edmcoverlay"))
        except Exception as e:
            self._client = None
            self.log.info("overlay | no overlay plugin available (%s)", e)
        return self._client

    def available(self) -> bool:
        """True when a drawing client is there (EDMCModernOverlay or the own
        window)."""
        return self._get() is not None

    @property
    def client(self) -> Any:
        """The drawing client in use (edmcoverlay's, or the plugin's own window)."""
        return self._client

    def use_client(self, client: Any) -> None:
        """D3 (4.12): draw through another client - the plugin's own window, or
        None to look for EDMCModernOverlay again. What is on screen is cleared."""
        self.clear()
        self._client = client
        self._tried = client is not None
        self._drawn = {}
        if self._last_targets and not self.mute_targets and not self.hidden:
            self.draw("targets", self._last_targets, ttl=self.TARGETS_TTL)
        if self._last_tasks and not self.hidden:
            self.draw("tasks", self._last_tasks, ttl=self.TARGETS_TTL)

    # -- drawing -----------------------------------------------------------
    def _origin(self, group: str) -> Tuple[int, int]:
        x, y = ANCHORS.get(self.position, ANCHORS["top-left"])
        if group == "info":
            return self._info_origin()
        if group == "tasks":
            return self._tasks_origin()
        if group == "state":
            # 5.0 (own-3): left middle (user 18.11.) - the bottom-left corner
            # sat on the cockpit's own orange panels and went unseen
            return STATE_ANCHOR
        if group == "notice":
            # 5.3 (spherepause): two lines above the state block, left middle
            return STATE_ANCHOR[0], STATE_ANCHOR[1] - 2 * LINE_H.get(self.size, 16)
        if group in ("brief", "bio", "nav", "mine"):
            lh = LINE_H.get(self.size, 16)
            down = (self._drawn.get("targets", 0) + 1) * lh
            if self.position.startswith("bottom"):
                y -= (MAX_LINES + 1) * lh          # briefing above the targets
                if group in ("nav", "mine"):
                    y -= (MAX_LINES + 1) * lh
            else:
                y += max(down, BRIEFING_GAP * lh // 2)
                if group == "mine":
                    return x, self._mine_y(y, lh)
                if group == "nav":
                    y += NAV_BELOW_BIO * lh        # room for the bio distance line
        return x, y

    def _mine_y(self, top: int, lh: int) -> int:
        """The mining block (blocks at the top), from the top of the briefing
        place: below the bio distance line, below the compass (Rhino, 4.12)
        and - live flight 12.12.2026 - below an ARRIVED card on screen, whose
        4th line the HOLD line covered."""
        y = top + NAV_BELOW_BIO * lh
        if self._drawn.get("nav"):
            y += (self._drawn["nav"] + 1) * lh
        if self._drawn.get("brief") and time.time() < self._until.get("brief", 0):
            y = max(y, top + (self._drawn["brief"] + 1) * lh)
        return y

    def _info_origin(self) -> Tuple[int, int]:
        """4.12: the situation column - the corner across from the other
        blocks (left <-> right), so the two never cover each other."""
        side, _sep, edge = self.position.partition("-")
        other = "%s-%s" % (side, "right" if edge == "left" else "left")
        return ANCHORS.get(other, ANCHORS["top-right"])

    def _tasks_origin(self) -> Tuple[int, int]:
        """5.3.0 (FL): the add-on TASKS block - in the situation column's
        corner, below the column (top) or above it (bottom), so it covers
        neither the column nor NEXT TARGETS and what goes below it."""
        x, y = self._info_origin()
        lh = LINE_H.get(self.size, 16)
        if self.position.startswith("bottom"):
            return x, y - (MAX_TASKS + 1) * lh
        return x, y + (MAX_INFO + 1) * lh

    def draw(self, group: str, lines: Sequence[Line], ttl: int) -> bool:
        """Draw one block of lines at its place; lines left over from a longer
        block before are blanked. True when sent. A group the scene leaves
        out (set_scene) is not drawn."""
        if not self.enabled or group in self._scene_off:
            return False
        c = self._get()
        if c is None:
            return False
        x, y = self._origin(group)
        lh = LINE_H.get(self.size, 16)
        try:
            for i, (text, colour) in enumerate(lines):
                c.send_message("%s%s-%d" % (self.PREFIX, group, i), text, colour,
                               x, y + i * lh, ttl=ttl, size=self.size)
            # blank whatever is left over from a longer previous block
            for i in range(len(lines), self._drawn.get(group, 0)):
                c.send_message("%s%s-%d" % (self.PREFIX, group, i), "", COL["dim"],
                               x, y + i * lh, ttl=1, size=self.size)
            self._drawn[group] = len(lines)
            self._until[group] = time.time() + ttl
            if group == "targets":
                self._targets_t = time.time()
            return True
        except Exception as e:
            self.log.debug("overlay | draw %s failed: %s", group, e)
            return False

    def clear(self, group: Optional[str] = None) -> None:
        """Blank one block, or all blocks."""
        c = self._client
        if c is None:
            return
        groups = [group] if group else list(self._drawn)
        for g in groups:
            for i in range(self._drawn.get(g, 0)):
                try:
                    c.send_message("%s%s-%d" % (self.PREFIX, g, i), "", COL["dim"],
                                   0, 0, ttl=1, size=self.size)
                except Exception:
                    pass
            self._drawn[g] = 0
        if not group or group == "ils":
            self._ils_clear(c)

    # -- the two blocks ----------------------------------------------------
    def show_targets(self, route: Any, done: Iterable[int]) -> bool:
        """The next targets of the in-system route; not drawn while muted or
        while a game screen hides the overlay."""
        lines = targets_lines(route, done)
        self._last_targets = lines
        if self.mute_targets:
            self.clear("targets")
            return False
        if not lines:
            self.clear("targets")
            return False
        if self.hidden:
            return False                     # drawn when the screen closes
        return self.draw("targets", lines, ttl=self.TARGETS_TTL)

    def keep_targets(self, now: Optional[float] = None) -> bool:
        """
        Send the targets block again before its time on screen runs out.
        Only a route change redraws it otherwise, so on a long supercruise
        leg, on foot or in the SRV it vanished after 15 minutes.
        """
        now = time.time() if now is None else now
        if (self.mute_targets or self.hidden or not self._last_targets
                or now - self._targets_t < self.TARGETS_REFRESH):
            return False
        return self.draw("targets", self._last_targets, ttl=self.TARGETS_TTL)

    STATE_TTL = 600         # s; sent again after half of it while unchanged
    STATE_LOG_REPEAT = 600.0  # s; one line is logged again only after this (mining toggles it)

    def show_state(self, lines: Sequence[Line], now: Optional[float] = None) -> bool:
        """5.0 (own-3): what is still out (shipstate.reminder_lines) - drawn
        when it changes, blanked when nothing is out or a game screen is in
        front. True while it is on screen. Logged when it changes, but the
        same line at most once per STATE_LOG_REPEAT: while mining, hardpoints
        and the cargo scoop flip it up to 171 times an hour (re-audit 01.12.)."""
        raw = list(lines)
        now = time.time() if now is None else now
        self._state_raw = raw
        lines = self._with_lead(raw, now)
        if self.hidden or not lines:
            if self._drawn.get("state"):
                self.clear("state")
            self._last_state = []
            return False
        if lines == self._last_state and self._drawn.get("state") and now - self._state_t < self.STATE_TTL / 2:
            return True
        if not self.draw("state", lines, ttl=self.STATE_TTL):
            return False
        if raw and raw[0] not in self._last_state:
            self._log_state(raw[0][0], now)
        self._last_state, self._state_t = lines, now
        return True

    def _with_lead(self, lines: List[Line], now: float) -> List[Line]:
        """The state lines with the lead line on top while it is due."""
        if self._lead and now >= self._lead[1]:
            self._lead = None
        return [self._lead[0]] + lines if self._lead else lines

    def set_lead(self, line: Optional[Line], seconds: int = 0, now: Optional[float] = None) -> None:
        """17.12.2026 (pad hint): one line on top of the state block, kept for
        `seconds` or until taken away (None) - the pad until you are down. A
        30-second notice was gone 15 s before the docking computer set down at
        a crater outpost, beside a FUEL LOW line nobody misses."""
        if line is None and self._lead is None:
            return
        now = time.time() if now is None else now
        self._lead = (line, now + seconds) if line else None
        self.show_state(self._state_raw, now=now)

    def _log_state(self, text: str, now: float) -> None:
        """One 'still out' log line, unless the same text was logged within
        STATE_LOG_REPEAT (every different state still gets its line)."""
        if now - self._state_logged.get(text, -1e18) < self.STATE_LOG_REPEAT:
            return
        self._state_logged = {k: t for k, t in self._state_logged.items() if now - t < self.STATE_LOG_REPEAT}
        self._state_logged[text] = now
        self.log.info("overlay | still out: %s", text)

    def show_bio(self, lines: Sequence[Line], seconds: int = 8) -> bool:
        """Exobiology distance line while sampling; held back like a briefing."""
        if self.hidden:
            return False
        return self.draw("bio", list(lines), ttl=seconds)

    def show_nav(self, lines: Sequence[Line], seconds: int = 4) -> bool:
        """Surface compass; refreshed every second while a position exists."""
        if self.hidden:
            return False
        return self.draw("nav", list(lines), ttl=seconds)

    def _ils_origin(self) -> Tuple[int, int]:
        """The scales right of the compass block (left of it when that sits in the right half)."""
        x, y = self._origin("nav")
        return (x + ILS_RIGHT if x < 640 else x - 150), y

    def _ils_clear(self, c: Any) -> None:
        """Take the scales' shapes off (an empty colour; ttl 1 where that is not understood)."""
        for sid in self._ils_ids:
            try:
                if sid.endswith("-l"):
                    c.send_message(sid, "", COL["dim"], 0, 0, ttl=1, size=self.size)
                else:
                    c.send_shape(sid, "rect", "", "", 0, 0, 0, 0, ttl=1)
            except Exception:
                pass
        self._ils_ids = []

    def show_ils(self, res: Optional[Dict[str, Any]], seconds: int = 4, text: Optional[str] = None) -> bool:
        """18.12.2026: the approach's glide slope and localizer scales (ils_shapes)
        beside the compass; None takes them off. An overlay that draws no shapes
        gets `text` (approach.ils_text) as one line instead."""
        c = self._get()
        shapes, labels = ils_shapes(res, *self._ils_origin())
        if c is None or not self.enabled or self.hidden or "nav" in self._scene_off or not shapes:
            if c is not None and (self._ils_ids or self._drawn.get("ils")):
                self.clear("ils")
            return False
        if not hasattr(c, "send_shape"):
            return self.draw("ils", [(text, COL["dim"])] if text else [], ttl=seconds)
        lh = LINE_H.get(self.size, 16)
        try:
            ids = []
            for sid, colour, fill, x, y, w, h in shapes:
                ids.append(self.PREFIX + "ils-" + sid)
                c.send_shape(ids[-1], "rect", colour, fill, x, y, w, h, ttl=seconds)
            for sid, label, x, y in labels:
                ids.append(self.PREFIX + "ils-" + sid)
                c.send_message(ids[-1], label, COL["head"], x, y - lh // 2, ttl=seconds, size=self.size)
            old, self._ils_ids = self._ils_ids, ids
            self._ils_ids = [i for i in old if i not in ids]
            self._ils_clear(c)                 # what the last call drew and this one not (the LOC box)
            self._ils_ids = ids
            return True
        except Exception as e:
            self.log.debug("overlay | ILS scales failed: %s", e)
            return False

    def mute_route(self, on: bool, why: str = "mining") -> None:
        """While mining - and since 4.12 on the ground (landed, in the SRV,
        on foot) - the route targets are no help: hide them, bring them back
        when no reason is left. Each reason lifts only itself."""
        (self._mute_why.add if on else self._mute_why.discard)(why)
        on = bool(self._mute_why)
        if on == self.mute_targets:
            return
        self.mute_targets = on
        if on:
            self.clear("targets")
        elif self._last_targets and not self.hidden:
            self.draw("targets", self._last_targets, ttl=self.TARGETS_TTL)

    def show_mining(self, lines: Sequence[Line], seconds: int = 30) -> bool:
        """Mining block (miningstat): at most five lines, while you mine."""
        if self.hidden:
            return False
        return self.draw("mine", list(lines)[:5], ttl=seconds)

    def show_info(self, lines: Sequence[Line], seconds: int = 7) -> bool:
        """4.12: the situation column (cockpitinfo); not while a game screen
        is in front - the next tick draws it again."""
        if self.hidden:
            return False
        return self.draw("info", list(lines)[:MAX_INFO], ttl=seconds)

    def show_tasks(self, lines: Sequence[Line]) -> bool:
        """5.3.0 (FL): the add-on TASKS block (taskstrip); empty lines blank it.
        Kept like the targets block: drawn again after a game screen closes
        and before its time on screen runs out (keep_tasks)."""
        lines = list(lines)[:MAX_TASKS]
        self._last_tasks = lines
        if not lines:
            self.clear("tasks")
            return False
        if self.hidden:
            return False
        self._tasks_t = time.time()
        return self.draw("tasks", lines, ttl=self.TARGETS_TTL)

    def keep_tasks(self, now: Optional[float] = None) -> bool:
        """Send the TASKS block again before its time on screen runs out."""
        now = time.time() if now is None else now
        if self.hidden or not self._last_tasks or now - self._tasks_t < self.TARGETS_REFRESH:
            return False
        self._tasks_t = now
        return self.draw("tasks", self._last_tasks, ttl=self.TARGETS_TTL)

    def show_notice(self, lines: Sequence[Line], seconds: int = 20) -> bool:
        """5.3 (spherepause): a short notice - at most two lines for a while,
        no answer expected; held back like a briefing while a game screen is
        in front, and drawn when it closes."""
        lines = list(lines)[:2]
        if self.hidden:
            self._pending_notice = (lines, seconds, time.time())
            return False
        return self.draw("notice", lines, ttl=seconds)

    def show_briefing(self, info: Dict[str, Any], seconds: int = 10) -> bool:
        """The briefing of a jump target; while a game screen hides the overlay
        only the newest is kept and drawn afterwards."""
        lines = briefing_lines(info)
        if self.hidden or "brief" in self._scene_off:    # 5.3: docked / aboard: shown after undocking
            # newest wins: picking several targets in the map shows only
            # the last one once you are back in the cockpit
            self._pending_brief = (lines, seconds, time.time())
            return False
        return self.draw("brief", lines, ttl=seconds)
