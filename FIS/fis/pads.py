# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
B3 (experimental until tried in the game): the landing pad you were given
and where it lies, from the moment docking is granted until you are down
(or the permission ends).

``DockingGranted`` names the pad number, the station type, its name and
market id. Where the pad lies comes from the plugin's ``landingpad`` folder
- the layouts of Bernd Gollesch's LandingPad (GPL-2.0-or-later, see its
SOURCE.md): in a starport the clock position seen from the mail slot and
the row (front, middle, back), on a carrier the deck with all its pads.
Outposts and megaships have no known layout: SHIP shows the number alone,
and so it does when the plugin folder is not there. Stations on the ground
(SURFACE_PORTS, as the plugin's approach.py) have no fixed layout either:
there the approach leads (18.12.2026) - the pad dict says "surface", the
display's situation layer does not switch to LANDING PAD, and the page says
the approach leads instead of "not known".
"""

import sys
from typing import Any, Dict, Optional

START = "DockingGranted"
# 5.4 review: a relog (LoadGame) or the game closed (Shutdown) ends the permission too
END = ("Docked", "DockingCancelled", "DockingTimeout", "DockingDenied", "Undocked",
       "FSDJump", "SupercruiseEntry", "Died", "LoadGame", "Shutdown")

_layouts: Any = None          # the plugin's landingpad module, False when missing
SURFACE_PORTS = ("CraterOutpost", "CraterPort", "OnFootSettlement", "SurfaceStation", "PlanetaryConstructionDepot")


def layouts() -> Optional[Any]:
    """The plugin's ``landingpad`` module, imported once from the plugin
    folder (on sys.path, as config sets it for regionmap) - None without it.
    Nothing is written there (no bytecode)."""
    global _layouts
    if _layouts is None:
        keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            import landingpad  # type: ignore   # plugin 5.4+: pad layouts
            _layouts = landingpad if hasattr(landingpad, "locate") else False
        except Exception:
            _layouts = False
        finally:
            sys.dont_write_bytecode = keep
    return _layouts or None


def pad_no(v: Any) -> Optional[int]:
    """A pad number the game could have written (1-99), else None - a
    damaged journal line must not stop the live reader."""
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if 0 < n < 100 else None


def where(station_type: Any, name: Any, market_id: Any, pad: Any) -> Optional[Dict[str, Any]]:
    """Where the pad lies (landingpad.locate), or None while not known."""
    n, lp = pad_no(pad), layouts()
    if n is None or lp is None:
        return None
    try:
        return lp.locate(station_type, name, market_id, n)
    except Exception:
        return None


def _text(v: Any, limit: int) -> Optional[str]:
    return v[:limit] if isinstance(v, str) else None


def feed(state: Dict[str, Any], ev: str, e: Dict[str, Any], ts: Optional[float]) -> bool:
    """Keep state["pad"] for the live tracker; True when it changed."""
    if ev == START and pad_no(e.get("LandingPad")) is not None:
        name, kind = e.get("StationName"), e.get("StationType")
        w = where(kind, name, e.get("MarketID"), e["LandingPad"])
        state["pad"] = {"pad": pad_no(e["LandingPad"]),
                        "station": _text(e.get("StationName_Localised") or name, 80),
                        "type": _text(kind, 40), "ts": ts, "where": w,
                        "surface": w is None and isinstance(kind, str)
                        and kind.lower() in {s.lower() for s in SURFACE_PORTS}}
        return True
    if ev in END and state.get("pad"):
        state["pad"] = None
        return True
    return False
