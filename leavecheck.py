# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Don't leave it behind (PoC A2): work still open when you jump on.

The in-system route knows which of its stops still want a surface scan
(DSS) or biology. When the frame shift drive starts a hyperspace jump
(``StartJump`` with ``JumpType`` "Hyperspace", written as the countdown
begins) while such stops are open, the panel and the overlay say so once:

    "Leaving work behind: 2 DSS, bio on 1 body - A 3, B 1 a"

* Only stops of the route count, so the route's own filters decide what
  matters. A stop ticked off by hand counts as done: that is how a
  commander says "skip this one".
* Once per system visit; arriving in another system arms it again.
* Nothing is sent to the game and nothing is stopped - the countdown can be
  cancelled in the cockpit, that is the commander's call.

Runs on EDMC's main thread (the journal hook), reads only what the plugin
already holds in memory.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from .state import CFG, ST, cfg_bool, logger
from . import overlay
from . import panel

NOTICE_S = 15              # seconds in the overlay: the countdown is short
MAX_NAMES = 4              # bodies named in the line, the rest as "+n"

_warned: Optional[int] = None      # id64 of the system already warned about


def open_work(stops: Iterable[Any], done: Iterable[int]) -> Dict[str, List[str]]:
    """The stops still open: {"dss": [short names], "bio": [short names]}.

    A stop is open while it is not ticked off and its body still wants a
    DSS or biology (sysroute.Body.wants_dss / wants_bio)."""
    done = set(done)
    out: Dict[str, List[str]] = {"dss": [], "bio": []}
    for st in stops or ():
        b = st.body
        if b.body_id in done:
            continue
        if b.wants_dss:
            out["dss"].append(b.short)
        if b.wants_bio:
            out["bio"].append(b.short)
    return out


def hint_text(work: Dict[str, List[str]]) -> str:
    """The one line, or "" when nothing is open."""
    dss, bio = work.get("dss") or [], work.get("bio") or []
    if not (dss or bio):
        return ""
    parts = []
    if dss:
        parts.append("%d DSS" % len(dss))
    if bio:
        parts.append("bio on %d bod%s" % (len(bio), "y" if len(bio) == 1 else "ies"))
    names: List[str] = []
    for n in dss + bio:
        if n not in names:
            names.append(n)
    shown = ", ".join(names[:MAX_NAMES])
    if len(names) > MAX_NAMES:
        shown += " +%d" % (len(names) - MAX_NAMES)
    return "Leaving work behind: %s - %s" % (", ".join(parts), shown)


def journal(ev: str, entry: Dict[str, Any]) -> None:
    """EDMC journal event (main thread, after the plugin's own handlers).
    Never raises."""
    global _warned
    try:
        if ev in ("FSDJump", "Location", "CarrierJump"):
            if entry.get("SystemAddress") != _warned:
                _warned = None
            return
        if ev != "StartJump" or entry.get("JumpType") != "Hyperspace":
            return
        if not cfg_bool(CFG["leave_hint"], True):
            return
        sys_id = ST.cur_id64
        if sys_id is None or sys_id == _warned or ST.route is None:
            return
        text = hint_text(open_work(ST.route.stops, ST.route_done))
        if not text:
            return
        _warned = sys_id
        logger.info("leave | %s", text)
        panel._set_status(text)
        ov = getattr(ST, "overlay", None)
        if ov is not None:
            ov.show_notice([("SHBOX · " + text, overlay.COL["warn"])], seconds=NOTICE_S)
    except Exception:
        logger.exception("leave | %s failed", ev)


def reset() -> None:
    """Forget the warned system (tests, commander switch)."""
    global _warned
    _warned = None
