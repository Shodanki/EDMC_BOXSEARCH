# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS1 (5.2.0, user 05.12.): the main star of a system from EDDiscovery's
EDDSystem.sqlite - its type code and position - for systems the plugin
never visited.

SystemTable.info holds EDD's EDStar enum. The names and numbers below were
read from EDD's own EliteDangerous.dll (05.12.2026, metadata only) and agree
with every arrival star the plugin database knows (B, A, F, G, K, M, L, T,
Y, TTS, N, K giant). The names are the journal's StarType, except EDD's
"SuperMassiveBlackHole".

Uses: the nearest neutron star or white dwarf (boost, NH2) and scoop stars
(KGBFOAM) for SG2 beyond the systems in our own database. Every read is
short (a small ball, growing in steps), read only, in a worker thread.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence

if __package__:
    from . import fuelsafe
else:                                      # from the FIS
    import fuelsafe  # type: ignore

EDSTAR = (
    "Unknown", "O", "B", "A", "F", "G", "K", "M", "L", "T", "Y", "AeBe", "TTS",
    "W", "WN", "WNC", "WC", "WO", "CS", "C", "CN", "CJ", "CHd", "MS", "S",
    "D", "DA", "DAB", "DAO", "DAZ", "DAV", "DB", "DBZ", "DBV", "DO", "DOV", "DQ", "DC", "DCV", "DX",
    "N", "H", "X", "A_BlueWhiteSuperGiant", "F_WhiteSuperGiant", "M_RedSuperGiant", "M_RedGiant",
    "K_OrangeGiant", "RoguePlanet", "Nebula", "StellarRemnantNebula", "SupermassiveBlackHole",
    "B_BlueWhiteSuperGiant", "G_WhiteSuperGiant",
)
SCOOP_STEPS = (20.0, 50.0)      # ly: read these balls first, the full reach last
JET_STEPS = (30.0, 80.0, 150.0)

__all__ = ["EDSTAR", "star_class", "jet_kind", "with_class", "scoop_rows", "nearest_jet"]


def star_class(code: Any) -> Optional[str]:
    """EDD's EDStar code -> the journal's StarType, None when unknown."""
    try:
        i = int(code)
    except (TypeError, ValueError):
        return None
    return EDSTAR[i] if 0 < i < len(EDSTAR) else None


def jet_kind(cls: Optional[str]) -> Optional[str]:
    """'neutron' or 'white_dwarf' for a star with jet cones (FSD boost)."""
    if cls == "N":
        return "neutron"
    if cls and cls.startswith("D") and cls in EDSTAR:
        return "white_dwarf"
    return None


def with_class(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """EDD rows (fetch_stars) as plugin rows: star_class named, source edd;
    rows without a known type dropped."""
    out = []
    for r in rows:
        cls = star_class(r.get("info"))
        if cls:
            out.append({"name": r["name"], "id64": r.get("id64"), "x": r["x"], "y": r["y"], "z": r["z"],
                        "star_class": cls, "source": "edd"})
    return out


def _read(pos: Sequence[float], radius: float) -> Optional[List[Dict[str, Any]]]:
    from . import eddcheck               # plugin only (the FIS passes its own read)
    edd = eddcheck._edd()
    look = getattr(edd, "fetch_stars", None) if edd is not None else None
    if look is None:
        return None
    rows = look(tuple(pos), radius)
    return None if rows is None else with_class(rows)


def scoop_rows(pos: Sequence[float], radius: float, read: Any = None) -> List[Dict[str, Any]]:
    """Scoopable stars around pos from EDD, in growing balls up to radius;
    stops at the first ball that holds one. [] without EDD."""
    read = read or _read
    for r in [s for s in SCOOP_STEPS if s < radius] + [radius]:
        rows = read(pos, r)
        if rows is None:
            return []
        hit = [x for x in rows if fuelsafe.is_scoopable(x["star_class"])]
        if hit:
            return hit
    return []


def nearest_jet(pos: Sequence[float], kinds: Sequence[str] = ("neutron",), radius: float = JET_STEPS[-1],
                read: Any = None) -> Optional[Dict[str, Any]]:
    """The nearest star of these jet kinds from EDD within radius, with its
    distance, or None."""
    read = read or _read
    for r in [s for s in JET_STEPS if s < radius] + [radius]:
        rows = read(pos, r)
        if rows is None:
            return None
        best = None
        for x in rows:
            if jet_kind(x["star_class"]) not in kinds:
                continue
            d = math.dist(tuple(pos), (x["x"], x["y"], x["z"]))
            if d > 0.05 and (best is None or d < best["dist"]):
                best = dict(x, dist=round(d, 2), kind=jet_kind(x["star_class"]))
        if best:
            return best
    return None
