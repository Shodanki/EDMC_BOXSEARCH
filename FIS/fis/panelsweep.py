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

N4 (5.6.0, user 20.12.2026): in a running survey sphere the sweep is a
standard step wherever it pays. The plugin works that out (own candidates
inside the panel range, no valid sweep within one range) and stores it with
the next good point (meta panel_sweep_advice); the FIS shows it for the
current system only, while the sphere runs.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

from . import wayfind

FILE_NAME = "panel_sweep.json"

__all__ = ["FILE_NAME", "build", "advice", "write_close"]


def _meta(db: Any, key: str) -> Optional[str]:
    try:
        if db is None or not db.has_table("meta"):
            return None
        rows = db.query("SELECT v FROM meta WHERE k=?", (key,))
        return rows[0]["v"] if rows else None
    except Exception:
        return None


def build(live: Optional[Dict[str, Any]], db: Any) -> Dict[str, Any]:
    """{active, selected, range_seen, last, sphere, due, next} for BRIEFING
    and GALAXY; active False outside the WAYFINDER region unless the sphere's
    advice (N4) says a sweep pays here - "next" still names the next point,
    and "idle" says why none is needed here (5.6.0): "covered" by the sweep in
    `covered` {system, ly}, or "none" - no own candidate in range."""
    live = live or {}
    adv = advice(live, db)
    try:
        last = json.loads(_meta(db, "panel_sweep_last") or "null")
    except ValueError:
        last = None
    sysname = (live.get("system") or {}).get("name")
    if isinstance(last, dict):
        last["here"] = bool(sysname) and last.get("system") == sysname
    else:
        last = None
    due = int((adv or {}).get("due") or 0)
    sphere = adv is not None and (due > 0 or bool(last and last["here"]))
    if not wayfind.in_region(live) and not sphere:
        off: Dict[str, Any] = {"active": False, "next": (adv or {}).get("next")}
        if adv is not None and "covered" in adv:       # not from an older plugin's advice
            off.update(idle="covered" if adv["covered"] else "none", covered=adv["covered"])
        return off
    try:
        seen = float(_meta(db, "panel_range_seen") or 0) or None
    except ValueError:
        seen = None
    return {"active": True, "selected": len(live.get("panel_marked") or []), "range_seen": seen,
            "last": last, "sphere": sphere, "due": due, "next": (adv or {}).get("next")}


def advice(live: Optional[Dict[str, Any]], db: Any) -> Optional[Dict[str, Any]]:
    """N4: the plugin's sweep advice for the current system while a survey
    sphere runs, else None."""
    try:
        row = db.survey() if db is not None and db.has_table("survey") else None
    except Exception:
        row = None
    if row is None or not row["active"]:
        return None
    try:
        adv = json.loads(_meta(db, "panel_sweep_advice") or "null")
    except ValueError:
        return None
    cur = (live or {}).get("system") or {}
    if not isinstance(adv, dict) or not cur.get("name"):
        return None
    if adv.get("id64") and cur.get("id64"):
        return adv if adv["id64"] == cur["id64"] else None
    return adv if adv.get("system") == cur["name"] else None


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
