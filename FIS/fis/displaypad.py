# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 LANDING PAD: the cockpit display page `pad` - the landing pad granted,
from DockingGranted until the permission ends (fis/pads.py, the live state
SHIP's B3 frame shows). The page carries the live pad dict as it is; the
display draws it with SHIP's renderer (web/js/views/padmap.js). Level 0
always: no cause calls it up - the situation layer shows it while a pad is
granted.
"""

from typing import Any, Dict, List, Optional, Tuple

from . import linemsg
from .displaytarget import STATION_TYPES

__all__ = ["page_pad", "lines", "msg_lines"]

# where the pad lies in words - as SHIP words it (padmap.js PAD_DEPTH, PAD_DECK)
DECK = {"fleet": "Fleet carrier deck", "squadron": "Squadron carrier deck", "colonisation": "Colonisation ship deck"}


def page_pad(live: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The page: {"id": "pad", "level": 0, "pad": a copy of the live pad, or None without a grant}."""
    pad = (live or {}).get("pad") if isinstance(live, dict) else None
    return {"id": "pad", "level": 0, "pad": dict(pad) if isinstance(pad, dict) and pad.get("pad") else None}


def _where(p: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """The second line: the clock and row in a starport, the deck on a carrier, else SHIP's sentence."""
    m = linemsg.msg
    w = p.get("where") if isinstance(p.get("where"), dict) else None
    if w and w.get("kind") == "starport":
        return "active", m("{c} o'clock, {d}", c=w.get("clock"), d=str(w.get("row") or "?"))
    if w and w.get("deck"):
        return "active", m("{deck}", deck=DECK.get(w.get("kind"), str(w.get("kind") or "?")))
    if p.get("surface"):
        return "active", m("No fixed pad layout here - the approach leads (PLANET, overlay)")
    return "na", m("{type} - pad position not known for this station type", type=str(p.get("type") or "?"))


def msg_lines(page: Dict[str, Any]) -> List[Tuple[str, str, Dict[str, Any]]]:
    """The page as plain (state, text, message) lines: the pad, the station and its type; where it lies."""
    m = linemsg.msg
    p = page.get("pad")
    if not p:
        return [linemsg.line("na", m("No landing pad granted - request docking."))]
    head = [m("Pad {pad}", pad=p.get("pad"))]
    if p.get("station"):
        head.append(m("{name}", name=str(p["station"])))
    if p.get("type"):
        head.append(m("{kind}", kind=str(dict(STATION_TYPES).get(p["type"], p["type"]))))
    return [linemsg.line("active", linemsg.join(head)), linemsg.line(*_where(p))]


def lines(page: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The page as plain (state, text) lines."""
    return [(state, text) for state, text, _m in msg_lines(page)]
