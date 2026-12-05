# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
HZ2 (user 05.12.): which stars of the SYSTEM map have jet cones.

Only neutron stars and white dwarfs have them (a black hole has none). Which
way they point is not in the game data: the journal gives the axial tilt,
not its direction, and a check in the game (Col 132 Sector UT-Z d12,
05.12.) had nothing to compare a drawn direction with. So the map marks the
star with a hazard ring and draws no direction.
"""

from __future__ import annotations

from typing import Optional

JET_KINDS = ("neutron", "white_dwarf")


def jet(kind: Optional[str]) -> Optional[str]:
    """The jet kind of a star for the SYSTEM payload ('neutron' or
    'white_dwarf'), None for any other star."""
    return kind if kind in JET_KINDS else None
