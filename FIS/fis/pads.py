# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC B3: the landing pad you were given, from the moment docking is granted
until you are down (or the permission ends).

``DockingGranted`` names the pad number and the station type. Where pad N
lies in a starport (clock position seen from the mail slot, front, middle
or back) is in no game file: the layout is the community's observation.
The proof of concept carries the mechanism and an EMPTY table - filling it
is the open decision: own observation in the game, or the GPL-2.0-or-later
table of bgol/LandingPad as a third-party part (SOURCE.md, licence, credit).

Until then SHIP shows the pad number large, with the station, for the
moment it matters.
"""

from typing import Any, Dict, Optional, Tuple

# station type -> {pad: (clock position 1-12, "front" | "middle" | "back")}
LAYOUT: Dict[str, Dict[int, Tuple[int, str]]] = {}
# starports share one interior (Coriolis, Orbis, Ocellus) - one table for all
SAME_AS = {"Orbis": "Coriolis", "Ocellus": "Coriolis", "Bernal": "Coriolis"}

START = "DockingGranted"
END = ("Docked", "DockingCancelled", "DockingTimeout", "DockingDenied", "Undocked",
       "FSDJump", "SupercruiseEntry", "Died")


def pad_no(v: Any) -> Optional[int]:
    """A pad number the game could have written (1-99), else None - a
    damaged journal line must not stop the live reader."""
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if 0 < n < 100 else None


def where(station_type: Any, pad: Any) -> Optional[Tuple[int, str]]:
    """(clock, depth) of a pad, or None while the layout is not known."""
    n = pad_no(pad)
    if not isinstance(station_type, str) or n is None:
        return None
    t = SAME_AS.get(station_type, station_type)
    return LAYOUT.get(t, {}).get(n)


def feed(state: Dict[str, Any], ev: str, e: Dict[str, Any], ts: Optional[float]) -> bool:
    """Keep state["pad"] for the live tracker; True when it changed."""
    if ev == START and pad_no(e.get("LandingPad")) is not None:
        name, kind = e.get("StationName"), e.get("StationType")
        state["pad"] = {"pad": pad_no(e["LandingPad"]),
                        "station": name[:80] if isinstance(name, str) else None,
                        "type": kind[:40] if isinstance(kind, str) else None, "ts": ts,
                        "where": where(kind, e["LandingPad"])}
        return True
    if ev in END and state.get("pad"):
        state["pad"] = None
        return True
    return False
