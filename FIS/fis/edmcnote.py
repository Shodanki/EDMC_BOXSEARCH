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

import json
import time
from typing import Any, Dict, Optional

META_KEY = "edmc_loadout_lost"          # as shipsync.META_KEY in the plugin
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
