# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Where the landing pad lies (B3, phase 2) - EXPERIMENTAL: one overlay line
on approach. Experimental until it is tried in the game (user 09.12.2026):
said in the settings, the FIS and the log.

When the game grants docking (``DockingGranted``), the overlay and the
panel say where the pad lies - the moment it helps, in the cockpit; in the
overlay on top of the "still out" lines until you are down (17.12.2026):

    "Pad 23 · 11 o'clock, back"                      a starport, seen from the
                                                     mail slot, green lights right
    "Pad 7 · large · fleet carrier, left, row 1 of 4"   a carrier's deck as the
                                                     FIS draws it (SHIP)

The layouts come from ``landingpad`` (LandingPad by bgol, GPL, see its
SOURCE.md). Outposts and megaships have no known layout: there the line says
the number and that its position is not known ("Pad 3 · position not known";
user 14.12.2026 - silence looked unreliable). Stations on the ground
(approach.SURFACE_PORTS) have no fixed layout either, but there the approach's
pad block leads - the way to the pad once you docked there, else to the
settlement (user 18.12.2026: no "not known" here while the approach knows the
way). So no overlay line there; the panel and the log say who leads.

Switch: ``pad_hint`` (settings, overlay tab; on by default). Runs on EDMC's
main thread (the journal hook), reads only the journal line.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from .state import CFG, ST, cfg_bool, logger
from . import approach
from . import landingpad
from . import overlay
from . import panel

HOLD_S = 300               # s; the longest approach from the grant to the pad
END_EVENTS = ("Docked", "DockingCancelled", "DockingTimeout", "DockingDenied",
              "SupercruiseEntry", "FSDJump", "Died", "Shutdown")   # the pad line goes
SIZE = {"L": "large", "M": "medium", "S": "small"}
PER_DECK = 16              # pads on one carrier deck
CARRIER = {"fleet": "fleet carrier", "squadron": "squadron carrier", "colonisation": "colonisation ship"}


def _carrier_text(w: Dict[str, Any]) -> str:
    """Size, deck side and place of a carrier pad, in the deck's top view as
    the FIS draws it (SHIP): left or right of the centre line, then the row
    counted from the top of that view; small pads side by side as outer or
    inner."""
    deck, i = w["deck"], w["index"]
    x1, y1, x2, _y2, size = deck[i]
    first = (i // PER_DECK) * PER_DECK
    own = deck[first:first + PER_DECK]                 # the deck the pad is on
    mid = sum((r[0] + r[2]) / 2 for r in own) / len(own)
    cx = (x1 + x2) / 2
    left = cx < mid
    same = [r for r in own if r[4] == size and ((r[0] + r[2]) / 2 < mid) == left]
    rows = sorted({r[1] for r in same})
    where = "left" if left else "right"
    if len(rows) > 1:
        where += ", row %d of %d" % (rows.index(y1) + 1, len(rows))
    elif len(same) > 1:
        outer = max(abs((r[0] + r[2]) / 2 - mid) for r in same)
        where += ", outer" if abs(cx - mid) == outer else ", inner"
    ship = CARRIER.get(w["kind"], w["kind"])
    if w["kind"] == "squadron":
        ship += ", %s deck" % ("right" if i < PER_DECK else "left")
    return "%s · %s, %s" % (SIZE.get(size, size), ship, where)


def hint_text(entry: Dict[str, Any]) -> Optional[str]:
    """The line for a DockingGranted entry: where the pad lies, the number alone
    where the layout is not known, or None (a pad the layout does not have, a bad line)."""
    pad = entry.get("LandingPad")
    if not isinstance(pad, int) or isinstance(pad, bool):
        return None
    st, name, mid = entry.get("StationType"), entry.get("StationName"), entry.get("MarketID")
    if st is not None and not isinstance(st, str):
        return None                         # a damaged line says nothing
    if landingpad.kind_of(st, name, mid) is None:
        return None if approach.surface_port(st) else "Pad %d · position not known" % pad
    w = landingpad.locate(st, name, mid, pad)
    if w is None:
        return None
    if w["kind"] == "starport":
        return "Pad %d · %d o'clock, %s" % (pad, w["clock"], w["row"])
    return "Pad %d · %s" % (pad, _carrier_text(w))


def surface_note(entry: Dict[str, Any]) -> Optional[str]:
    """A grant at a station on the ground with no layout: the panel's words
    (the approach leads), else None."""
    pad, st = entry.get("LandingPad"), entry.get("StationType")
    if not isinstance(pad, int) or isinstance(pad, bool) or not approach.surface_port(st):
        return None
    if landingpad.kind_of(st, entry.get("StationName"), entry.get("MarketID")) is not None:
        return None                         # a colonisation ship on the ground has its deck
    return "Pad %d · no fixed layout - the approach leads" % pad


def journal(ev: str, entry: Dict[str, Any]) -> None:
    """EDMC journal event (main thread, after the plugin's own handlers).
    Never raises."""
    if ev in END_EVENTS:
        _lead(None)
        return
    if ev != "DockingGranted":
        return
    try:
        if not cfg_bool(CFG["pad_hint"], True):
            return
        note = surface_note(entry)
        if note:
            logger.info("pad (experimental) | %s at %s - surface station, no overlay pad line", note,
                        entry.get("StationName_Localised") or entry.get("StationName"))
            panel._set_status(note)
            return
        text = hint_text(entry)
        if not text:
            return
        logger.info("pad (experimental) | %s", text)
        panel._set_status(text)
        _lead(("SHBOX · " + text, overlay.COL["data"]))
    except Exception:
        logger.exception("pad | %s failed", ev)


def _lead(line: Optional[Any]) -> None:
    """The pad line on top of the overlay's state block (17.12.2026: kept
    until you are down, not a 30-second notice), or taken away (None)."""
    ov = getattr(ST, "overlay", None)
    set_lead = getattr(ov, "set_lead", None)
    if set_lead is None:
        return
    try:
        if line is None:
            set_lead(None)
        else:
            set_lead(line, seconds=HOLD_S)
    except Exception:
        logger.exception("pad | overlay line failed")
