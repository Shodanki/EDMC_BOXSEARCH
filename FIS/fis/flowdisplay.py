# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): /api/display - the data of the cockpit displays, schema v1.

Read only. Off until the commander switches the cockpit displays on in
SETTINGS > COCKPIT DISPLAYS: then the answer says so and carries no data.
The FIS's own view `display` reads it, and so may devices we do not build
(an e-ink panel, a button box with a screen): the schema is described in
FIS/README.md, and a change raises "v".
"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

from . import flowfacts

SCHEMA = 1


def _pos_reader(db: Any) -> Any:
    """(id64, name) -> position from the plugin's database, or None."""
    def pos_of(id64: Any, name: Any) -> Optional[list]:
        try:
            row = db.system_by_id64(int(id64)) if id64 else None
            if row is None and name:
                row = db.system_by_name(str(name).lower())
            if row is not None and row["x"] is not None:
                return [row["x"], row["y"], row["z"]]
        except Exception:
            return None
        return None
    return pos_of


def gather(app: Any, settings: Dict[str, Any]) -> Dict[str, Any]:
    """The facts of the current system from the records the FIS serves."""
    from . import panelsweep
    live = app.live_state()
    id64 = app.current_id64()
    sysrec = None
    if id64:
        try:
            sysrec = app.system(id64)
        except Exception:
            sysrec = None
    try:
        survey = app.cached("survey", app.db.mtime(), lambda: app.model.build_survey(app.db))
    except Exception:
        survey = None
    try:
        sweep = panelsweep.build(live, app.db)
    except Exception:
        sweep = None
    return flowfacts.build_facts(sysrec, live, survey, settings, sweep, _pos_reader(app.db))


def build(app: Any, settings: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """The /api/display answer."""
    now = time.time() if now is None else now
    st = app.model.plugin().systasks
    out: Dict[str, Any] = {"v": SCHEMA, "generated": now, "available": st is not None,
                           "enabled": bool(app.cfg.displays), "settings": settings}
    if st is None or not out["enabled"]:
        return out
    facts = gather(app, settings)
    res = st.build(facts, now)
    out["system"] = res.get("system")
    out["tasks"] = res
    return out


__all__ = ["build", "gather", "SCHEMA"]
