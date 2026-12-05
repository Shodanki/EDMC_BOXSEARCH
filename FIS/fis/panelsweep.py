# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF2 (5.2.0): the NAV panel sweep in the FIS's BRIEFING - where the galaxy
map selects nothing, the commander selects every system the cockpit's
NAVIGATION panel lists once and then clicks "Panel checked".

The FIS shows how many systems were selected here (live.py counts the
FSDTargets since the arrival), the panel range the plugin learnt and the
last sweep's result (plugin database, meta, read only). The click writes
FIS/panel_sweep.json - {ts, id64 of the current system}; the plugin reads it
at its next Status.json update and closes the sweep there (panelsweep.py of
the plugin rules the candidates out). The FIS never writes the plugin's
database.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

from . import wayfind

FILE_NAME = "panel_sweep.json"

__all__ = ["FILE_NAME", "build", "write_close"]


def _meta(db: Any, key: str) -> Optional[str]:
    try:
        if db is None or not db.has_table("meta"):
            return None
        rows = db.query("SELECT v FROM meta WHERE k=?", (key,))
        return rows[0]["v"] if rows else None
    except Exception:
        return None


def build(live: Optional[Dict[str, Any]], db: Any) -> Dict[str, Any]:
    """{active, selected, range_seen, last} for the BRIEFING; active False
    outside the WAYFINDER region."""
    live = live or {}
    if not wayfind.in_region(live):
        return {"active": False}
    try:
        seen = float(_meta(db, "panel_range_seen") or 0) or None
    except ValueError:
        seen = None
    try:
        last = json.loads(_meta(db, "panel_sweep_last") or "null")
    except ValueError:
        last = None
    sysname = (live.get("system") or {}).get("name")
    if isinstance(last, dict):
        last["here"] = bool(sysname) and last.get("system") == sysname
    return {"active": True, "selected": len(live.get("panel_marked") or []), "range_seen": seen,
            "last": last if isinstance(last, dict) else None}


def write_close(path: str, live: Optional[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Any]:
    """'Panel checked': the request for the plugin, for the current system.
    {ok, system} or {error}."""
    cur = (live or {}).get("system") or {}
    if not cur.get("id64"):
        return {"error": "position unknown - jump once"}
    body = {"version": 1, "ts": time.time() if now is None else now, "id64": cur["id64"],
            "system": cur.get("name")}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(body, fh)
    os.replace(tmp, path)
    return {"ok": True, "system": cur.get("name")}
