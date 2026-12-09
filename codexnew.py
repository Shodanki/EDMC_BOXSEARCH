# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""New to your codex in this region (PoC B1).

The codex is kept per galactic region: a genus logged in the Inner Orion
Spur is a new codex entry again in the Norma Expanse. The route's bio hint ("Stratum?, Bacterium?" before the DSS,
the genera after it) marks every genus the commander has not yet logged in
the region of the current system:

    "Stratum? (new), Bacterium?"

Where it comes from: every species the commander analysed (ScanOrganic,
kept per commander in sysdb's cmdr_bodies) was logged in the codex of its
region when it was first scanned. The plugin does not keep the ordinary
organic CodexEntry events (ScanOrganic covers them), so the analyses are
the source; the system's id64 gives the region (regionmap). Read only,
local, no network.

Limits of the proof of concept: genera only, not species or colour
variants; a species only looked at with the composition scanner (codex
entry, no analysis) is not known; species lost with a destroyed ship before
they were sold drop out of the analyses although the codex keeps them.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, Optional, Set, Tuple

MARK = " (new)"


def genus_of(label: Any) -> str:
    """'Stratum Tectonicas - Green' -> 'Stratum' ('' for nothing)."""
    words = str(label or "").strip().split()
    return words[0].capitalize() if words else ""


def logged_genera(rows: Iterable[Tuple[int, str]],
                  region_of: Callable[[int], Optional[Tuple[int, str]]]) -> Dict[int, Set[str]]:
    """{region id: genera logged there} from (system id64, genus or species) rows."""
    out: Dict[int, Set[str]] = {}
    regions: Dict[int, Optional[int]] = {}
    for id64, label in rows:
        if id64 not in regions:
            r = region_of(id64) if id64 else None
            regions[id64] = r[0] if r else None
        rid, g = regions[id64], genus_of(label)
        if rid is not None and g:
            out.setdefault(rid, set()).add(g)
    return out


def mark_hint(hint: str, region: Optional[int], logged: Dict[int, Set[str]]) -> str:
    """The bio hint with every genus new to the region marked."""
    if not hint or region is None or hint == "unknown here":
        return hint
    have = logged.get(region, set())
    parts = []
    for p in hint.split(","):
        p = p.strip()
        g = p.rstrip("?").strip().capitalize()
        parts.append(p + MARK if g and g not in have else p)
    return ", ".join(parts)


def current_region(id64: Optional[int], region_of: Callable[[int], Optional[Tuple[int, str]]]) -> Optional[int]:
    """The region id of a system, or None."""
    if not id64:
        return None
    r = region_of(int(id64))
    return r[0] if r else None
