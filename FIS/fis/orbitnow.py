# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
ORBIT MODEL "NOW" (Z3, 5.3): does the Kepler model still place a body
right days or months after its scan?

Every Scan event says how far the body is from the arrival star at that
moment (DistanceFromArrivalLS). The database keeps the orbital elements of
one scan per body; every other Scan of the same body in your journals (a
second visit, a rescan, the EDDiscovery archive) is a sighting at another
time. The model moves all orbits of the system to that time and compares
(sysroute.orbit_recheck). The share within 1 % of the body's own orbit is
shown in STATISTICS > LEARNING STATUS as "Orbit model hits".

It also picks the default of the SYSTEM switch "Positions: scan time |
now": now only once the check has at least MIN_N sightings and AUTO_BAR
per cent of them hit; until then the positions of the scan. A choice made
in the browser always wins.

Pure: reads the journal archive and the plugin database the FIS already
holds. No table, no network.
"""

from __future__ import annotations

import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

__all__ = ["sightings", "check", "mode", "AUTO_BAR", "MIN_N", "MODES"]

AUTO_BAR = 90.0       # per cent of sightings within the bar before "now" is the default
MIN_N = 10            # sightings needed before the check counts
MODES = ("scan", "now")

Seen = Tuple[int, float, float]


def _epoch(ts: Any) -> Optional[float]:
    try:
        return datetime.datetime.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def sightings(events: Iterable[Dict[str, Any]]) -> Dict[int, List[Seen]]:
    """Every Scan with an arrival distance, per system: (body_id, unix
    time, DistanceFromArrivalLS), each once."""
    out: Dict[int, set] = {}
    for e in events:
        if e.get("event") != "Scan" or not e.get("SystemAddress") or e.get("BodyID") is None:
            continue
        arrival, ts = e.get("DistanceFromArrivalLS"), _epoch(e.get("timestamp"))
        if not arrival or ts is None:
            continue
        out.setdefault(int(e["SystemAddress"]), set()).add((int(e["BodyID"]), ts, float(arrival)))
    return {sa: sorted(v) for sa, v in out.items()}


def check(seen: Dict[int, List[Seen]], rows_of: Callable[[int], List[Any]],
          recheck: Callable[..., List[Tuple[int, float, float]]], bar: float = 0.01) -> Optional[Dict[str, Any]]:
    """The orbit model against every sighting away from the stored scan:
    share within `bar` of the own orbit, count, systems and the median time
    between scan and sighting in days. None without a single sighting."""
    hits: List[Tuple[int, float, float]] = []
    systems = 0
    for sa, obs in seen.items():
        rows = rows_of(sa)
        if not rows:
            continue
        try:
            got = recheck([dict(r) for r in rows], obs)
        except Exception:
            got = []
        if got:
            systems += 1
            hits += got
    if not hits:
        return None
    gaps = sorted(h[1] for h in hits)
    ok = sum(1 for h in hits if h[2] <= bar)
    return {"ok_pct": round(100.0 * ok / len(hits), 1), "n": len(hits), "systems": systems,
            "days": round(gaps[len(gaps) // 2] / 86400.0, 1)}


def mode(choice: Optional[str], result: Optional[Dict[str, Any]]) -> Tuple[str, bool]:
    """(mode, auto): the browser's choice when it made one, else "now" only
    when the check is solid (MIN_N sightings, AUTO_BAR per cent)."""
    if choice in MODES:
        return choice, False
    solid = bool(result and not result.get("pending") and (result.get("n") or 0) >= MIN_N
                 and (result.get("ok_pct") or 0.0) >= AUTO_BAR)
    return ("now" if solid else "scan"), True
