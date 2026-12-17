# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The stock power capacity of a power plant (5.4, 17.12.2026).

The journal names the plant (``int_powerplant_size2_class5``) but gives its
capacity only when it is engineered (modifier ``PowerCapacity``). Without
engineering SHIP showed "plant capacity unknown" - an Eagle's 2A plant on
17.12.2026. This table gives the stock value; engineering still wins.

Sources, with a clear reference as the user asked (17.12.2026):

- symbols, sizes and ratings: EDCD/FDevIDs ``outfitting.csv``
  (https://github.com/EDCD/FDevIDs, commit 87e3d79 of 12.12.2026) - 35
  standard plants (size 2-8, E-A), the free size-2 E plant and 7 Guardian
  hybrid plants (size 2-8, A);
- capacities: the game's own values. Every engineered plant in the
  developer's journals carries its stock value as ``OriginalValue`` - eight
  of them (3D, 3A, 4A, 5E, 5A, 6A, 7A, 8A) match this table exactly; all 42
  were checked against EDCD/coriolis-data ``power_plant.json`` (17.12.2026)
  without a difference. No data file is bundled: the numbers below are
  typed in here.

A standard plant gives a size's C value times 0.8 (E), 0.9 (D), 1.0 (C),
1.1 (B) or 1.2 (A).
"""
from __future__ import annotations

import re
from typing import Dict, Optional

# MW of a C-rated standard plant by size
STANDARD: Dict[int, float] = {2: 8.0, 3: 10.0, 4: 13.0, 5: 17.0, 6: 21.0, 7: 25.0, 8: 30.0}
# journal class digit -> factor (1 = E ... 5 = A)
RATING: Dict[int, float] = {1: 0.8, 2: 0.9, 3: 1.0, 4: 1.1, 5: 1.2}
# MW of a Guardian hybrid plant by size (always A)
GUARDIAN: Dict[int, float] = {2: 12.7, 3: 15.8, 4: 20.6, 5: 26.9, 6: 33.3, 7: 39.6, 8: 47.5}

_STD_RX = re.compile(r"^int_powerplant_size(\d)_class(\d)(?:_free)?$")
_GUARD_RX = re.compile(r"^int_guardianpowerplant_size(\d)$")


def stock_capacity(item: Optional[str]) -> Optional[float]:
    """The stock capacity in MW of a power plant symbol (any case), or None
    for anything that is not a known plant."""
    it = (item or "").lower()
    m = _STD_RX.match(it)
    if m:
        base, factor = STANDARD.get(int(m.group(1))), RATING.get(int(m.group(2)))
        return round(base * factor, 2) if base and factor else None
    m = _GUARD_RX.match(it)
    return GUARDIAN.get(int(m.group(1))) if m else None
