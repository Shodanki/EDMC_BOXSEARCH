# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3 (H1): EDMC loses the ship's Loadouts - the plugin's note for a banner.

07.12.2026: EDMC's "Ship Loadout" export was on without an output folder;
EDMC failed on every Loadout and passed none on, so the plugin and its
overlay kept an old ship while the FIS (it reads the journal itself) showed
the right one. The plugin now reads the lost Loadout from the journal
(shipsync.py) and leaves a note in its database's meta table, which goes
once EDMC passes a Loadout on again. The FIS only reads it (``/api/notes``)
and shows a banner with the fix.
"""

from __future__ import annotations

import calendar
import json
import time
from typing import Any, Dict, Optional

META_KEY = "edmc_loadout_lost"          # as shipsync.META_KEY in the plugin
SHIP_KEY = "plugin_ship"                 # as shipsync.SHIP_KEY in the plugin (5.4, H3)
GRACE_S = 15.0                           # H3: the plugin gets this long after the FIS saw a Loadout
STALE_S = 7 * 24 * 3600                  # an older note (plugin gone meanwhile) is not shown


def loadout_note(db: Any, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """{"n": lost Loadouts, "ship": the last one's ship, "ts": when} while the
    plugin says EDMC loses Loadouts, else None. Never raises."""
    try:
        if not db.has_table("meta"):
            return None
        row = db.one("SELECT v FROM meta WHERE k=?", (META_KEY,))
        got = json.loads(row["v"]) if row is not None and row["v"] else None
    except Exception:
        return None
    if not isinstance(got, dict) or not isinstance(got.get("n"), int) or got["n"] < 1:
        return None
    ts = got.get("ts")
    if not isinstance(ts, (int, float)) or (now if now is not None else time.time()) - ts > STALE_S:
        return None
    return {"n": got["n"], "ship": str(got.get("ship") or "?")[:40], "ts": float(ts)}


def _ship_name(name: Any, typ: str) -> str:
    """What a ship is called in the banner: its name, else its type (40 characters)."""
    return (str(name or "").strip() or typ.title())[:40]


def _plugin_ship(db: Any) -> Optional[Dict[str, Any]]:
    """The ship the plugin last applied a Loadout for (meta SHIP_KEY), or None."""
    try:
        if not db.has_table("meta"):
            return None
        row = db.one("SELECT v FROM meta WHERE k=?", (SHIP_KEY,))
        got = json.loads(row["v"]) if row is not None and row["v"] else None
    except Exception:
        return None
    if not isinstance(got, dict) or isinstance(got.get("id"), bool) or not isinstance(got.get("id"), int) \
            or not isinstance(got.get("type"), str) or not got["type"]:
        return None
    return got


def _loadout_time(loadout: Any) -> Optional[float]:
    """The journal time (UTC) of a Loadout event as seconds, or None."""
    try:
        return float(calendar.timegm(time.strptime(str(loadout["timestamp"]), "%Y-%m-%dT%H:%M:%SZ")))
    except (KeyError, TypeError, ValueError):
        return None


def ship_mismatch(db: Any, loadout: Optional[Dict[str, Any]],
                  now: Optional[float] = None) -> Optional[Dict[str, str]]:
    """H3 (5.4): {"overlay": ship, "fis": ship} when the plugin names another
    ship than the FIS's own Loadout - but only when the plugin wrote the
    database GRACE_S after that Loadout (it runs and has seen later events,
    yet still names the old ship). Never raises."""
    try:
        if not isinstance(loadout, dict):
            return None
        at = _loadout_time(loadout)
        sid, typ = loadout.get("ShipID"), loadout.get("Ship")
        if at is None or isinstance(sid, bool) or not isinstance(sid, int) or not isinstance(typ, str) or not typ:
            return None
        if (now if now is not None else time.time()) < at + GRACE_S or db.mtime() < at + GRACE_S:
            return None
        mine = _plugin_ship(db)
        if mine is None or (mine["id"], mine["type"].lower()) == (sid, typ.lower()):
            return None
        return {"overlay": _ship_name(mine.get("name"), mine["type"]),
                "fis": _ship_name(loadout.get("ShipName"), typ)}
    except Exception:
        return None
