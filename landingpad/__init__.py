# -*- coding: utf-8 -*-
# Derived from LandingPad by Bernd Gollesch (bgol),
# https://github.com/bgol/LandingPad, files lpads/starport.py,
# lpads/fleetcarrier.py and load.py at tag v2.6.0
# (commit 3029c0a4c9eda80fc32da7aaa56f308463d2e7d6).
# Copyright (c) 2018-2026 Bernd Gollesch. GNU General Public License,
# version 2 or (at your option) any later version - full text in LICENSE
# next to this file.
# Modified for SHBOXSEARCH (2026, Shodanki): only the pad layout data and
# the station / carrier detection taken over, as plain data and pure
# functions; the drawing code, Tk and the settings are left out.
# SPDX-License-Identifier: GPL-2.0-or-later
"""
Where an assigned landing pad lies - after DockingGranted.

Starports (Coriolis, Orbis, Ocellus, Bernal, asteroid base, Dodec) share one
interior of 45 pads: twelve sectors like a clock face, seen from the mail
slot with the green lights on the right (pad 1 at six o'clock), and up to
three rows from the slot inwards (front, middle, back). Pads 1-15 fill six
to nine o'clock; 16-30 and 31-45 repeat the pattern four hours on each.

Fleet carriers, squadron carriers (two decks) and colonisation ships have a
deck of 16 pads per deck: 8 large, 4 medium, 4 small, given as rectangles in
a top view (centre 0/0, y downwards as on a screen).

Pure data and functions - no Tk, no files, no network. Used by the FIS
(SHIP) and, later, the plugin's overlay line.
"""

from typing import Any, Dict, List, Optional, Tuple

STARPORT_TYPES = frozenset({"bernal", "coriolis", "orbis", "asteroidbase", "ocellus", "dodec"})
STARPORT_PADS = 45
ROWS = ("front", "middle", "back")
# (sector, row) of pads 1-15; sector 0 = six o'clock, clockwise
STARPORT_PATTERN: Tuple[Tuple[int, int], ...] = (
    (0, 0), (0, 0), (0, 2), (0, 2),
    (1, 0), (1, 0), (1, 1), (1, 2),
    (2, 0), (2, 2),
    (3, 0), (3, 0), (3, 1), (3, 2), (3, 2),
)

DECK_W, DECK_H = 48, 76               # one carrier deck, in bgol's units
SQUADRON_OFFSET = 26                  # the two decks of a squadron carrier: x +26 and -26
SMALL_X_FLEET = (-24, 14, 20, -18)    # x of the small pads 13-16, fleet carrier
SMALL_X_OTHER = (-24, -18, 14, 20)    # squadron carrier and colonisation ship
COLONISATION_MIDS = frozenset({
    129032183,   # Trailblazer Dream
    129032283,   # Surveyor's Reach
    129032439,   # Trailblazer Song
    129032695,   # Trailblazer Wish
    129032951,   # Trailblazer Star
    129033207,   # Trailblazer Promise
    129033463,   # Trailblazer Faith
})
COLONISATION_NAME = "$EXT_PANEL_ColonisationShip"
CARRIERS = ("fleet", "squadron", "colonisation")

Rect = Tuple[int, int, int, int, str]


def starport_where(pad: int) -> Optional[Tuple[int, str]]:
    """(clock 1-12, row) of a starport pad 1-45, else None."""
    if not isinstance(pad, int) or not 1 <= pad <= STARPORT_PADS:
        return None
    i = pad - 1
    sector, row = STARPORT_PATTERN[i % 15]
    sector += (i // 15) * 4
    return (6 + sector - 1) % 12 + 1, ROWS[row]


def _one_deck(dx: int, small_x: Tuple[int, ...]) -> List[Rect]:
    """The 16 pads of one deck, in pad order, shifted by dx."""
    out: List[Rect] = []
    for y in (22, 2, -18, -38):                  # 8 large
        for x in (-12, 2):
            out.append((x + dx, y, x + dx + 10, y + 16, "L"))
    for x in (-22, 15):                          # 4 medium
        for y in (25, 10):
            out.append((x + dx, y, x + dx + 7, y + 11, "M"))
    for x in small_x:                            # 4 small
        out.append((x + dx, 0, x + dx + 4, 6, "S"))
    return out


def carrier_deck(kind: str) -> List[Rect]:
    """All pads of a carrier kind, pad 1 first: (x1, y1, x2, y2, size)."""
    if kind == "squadron":
        return _one_deck(SQUADRON_OFFSET, SMALL_X_OTHER) + _one_deck(-SQUADRON_OFFSET, SMALL_X_OTHER)
    if kind == "colonisation":
        return _one_deck(0, SMALL_X_OTHER)
    if kind == "fleet":
        return _one_deck(0, SMALL_X_FLEET)
    return []


def carrier_box(kind: str) -> Tuple[int, int]:
    """Width and height of the top view, centred on 0/0."""
    return (2 * SQUADRON_OFFSET + DECK_W if kind == "squadron" else DECK_W), DECK_H


def kind_of(station_type: Any, name: Any, market_id: Any) -> Optional[str]:
    """"starport", "fleet", "squadron", "colonisation" or None (layout
    unknown: outposts, surface ports, megaships ...)."""
    t = station_type.lower() if isinstance(station_type, str) and station_type else "unknown"
    name = name if isinstance(name, str) else ""
    if t in ("surfacestation", "unknown") and (market_id in COLONISATION_MIDS
                                               or name.startswith(COLONISATION_NAME)):
        return "colonisation"
    if t in STARPORT_TYPES:
        return "starport"
    if t == "fleetcarrier":
        return "squadron" if len(name) == 4 else "fleet"   # bgol: a squadron carrier has a 4-letter name
    return None


def locate(station_type: Any, name: Any, market_id: Any, pad: Any) -> Optional[Dict[str, Any]]:
    """Where pad lies: {"kind": "starport", "clock", "row"} or
    {"kind": <carrier>, "deck": [...], "box": [w, h], "index"} - None when
    the station's layout is not known or the pad does not exist there."""
    kind = kind_of(station_type, name, market_id)
    if kind is None or not isinstance(pad, int) or isinstance(pad, bool):
        return None
    if kind == "starport":
        w = starport_where(pad)
        return {"kind": kind, "clock": w[0], "row": w[1]} if w else None
    deck = carrier_deck(kind)
    if not 1 <= pad <= len(deck):
        return None
    return {"kind": kind, "deck": [list(r) for r in deck], "box": list(carrier_box(kind)), "index": pad - 1}
