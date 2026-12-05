# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
HZ2 (user 05.12.): the direction of a star's jet cones for the SYSTEM map.

The jets leave a neutron star or white dwarf along its spin axis. The journal
gives no axis, only the axial tilt and the orbit. With a tilt of 0 the spin
axis is the normal of the star's own orbit - the pole of its equator in the
chained Kepler frame of sysroute, the same frame the orbits are drawn in.
Any other tilt says how far the axis leans, not in which direction: then no
direction is drawn. A star without an orbit of its own (the only star of a
system) takes the system's reference normal, again only with a tilt of 0.
Every direction is approximate ("~").
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

JET_KINDS = ("neutron", "white_dwarf")
TILT_ZERO = 1e-6        # radians: the game writes 0.0 exactly for these stars
REFERENCE = [0.0, 0.0, 1.0]


def jet(sr: Any, b: Any, kind: Optional[str], tilt_rad: Optional[float]) -> Optional[Dict[str, Any]]:
    """The jet cones of one star for the SYSTEM payload, None for a star
    without jets. axis is a unit vector in the system frame or None; from
    says what it was taken from ("orbit" or "reference"); why says why
    there is no direction ("tilt": tilt known but not 0, "no_tilt")."""
    if kind not in JET_KINDS:
        return None
    out: Dict[str, Any] = {"kind": kind, "axis": None, "from": None, "why": None, "approx": True}
    if tilt_rad is None:
        out["why"] = "no_tilt"
        return out
    if abs(float(tilt_rad)) > TILT_ZERO:
        out["why"] = "tilt"
        return out
    pole = sr.equator_pole(b)
    if pole:
        out["axis"], out["from"] = _unit(pole), "orbit"
    else:
        out["axis"], out["from"] = list(REFERENCE), "reference"
    return out


def _unit(v: Any) -> List[float]:
    n = sum(x * x for x in v) ** 0.5 or 1.0
    return [round(x / n, 4) for x in v]
