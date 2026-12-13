# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 (user 13.12.2026): the BRIEFING warns when the jump target was visited
before and its last known security was criminal - "is help coming?".

Symbols seen in the real journals (read only, 13.12.2026):
``$GALAXY_MAP_SECURITY_low_criminal;`` (Low Criminal),
``$GAlAXY_MAP_INFO_state_anarchy;`` (Anarchy - the game spells GAlAXY with a
small L, so symbols are matched case-insensitively) and
``$SYSTEM_SECURITY_low|medium|high;``. ``..._medium_criminal;`` and
``..._high_criminal;`` are not in these journals; they are matched by
pattern. R2 (controller ruling): an anarchy system is warned of as well -
no police either. Both come from the last FSDJump / Location / CarrierJump
of the system with a SystemSecurity; a later lawful visit clears the
warning.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Optional, Tuple

CRIMINAL_RE = re.compile(r"^\$GALAXY_MAP_SECURITY_(low|medium|high)_criminal;$", re.I)
ANARCHY_RE = re.compile(r"^\$GALAXY_MAP_INFO_state_anarchy;$", re.I)
EVENTS = ("FSDJump", "Location", "CarrierJump")


def index(evs: Iterable[Dict[str, Any]]) -> Dict[str, Tuple[str, str]]:
    """``"i:<id64>"`` and ``"n:<name lower>"`` -> (symbol, timestamp) of the
    last visit that wrote a SystemSecurity. Events come in journal order."""
    idx: Dict[str, Tuple[str, str]] = {}
    for e in evs:
        if e.get("event") not in EVENTS:
            continue
        sec = e.get("SystemSecurity")
        if not isinstance(sec, str):
            continue
        val = (sec, str(e.get("timestamp") or ""))
        sid, name = e.get("SystemAddress"), e.get("StarSystem")
        if isinstance(sid, int):
            idx["i:%d" % sid] = val
        if isinstance(name, str) and name:
            idx["n:" + name.lower()] = val
    return idx


def criminal(idx: Dict[str, Tuple[str, str]], id64: Optional[int], name: Optional[str]) -> Optional[Dict[str, str]]:
    """``{"level": "low"|"medium"|"high"|"anarchy", "ts": ...}`` when the last
    visit was criminal (or anarchy), else None. The id64 is asked first, then the name."""
    hit = None
    if isinstance(id64, int):
        hit = idx.get("i:%d" % id64)
    if hit is None and isinstance(name, str) and name:
        hit = idx.get("n:" + name.lower())
    if hit is None:
        return None
    m = CRIMINAL_RE.match(hit[0])
    if m:
        return {"level": m.group(1).lower(), "ts": hit[1]}
    if ANARCHY_RE.match(hit[0]):
        return {"level": "anarchy", "ts": hit[1]}
    return None
