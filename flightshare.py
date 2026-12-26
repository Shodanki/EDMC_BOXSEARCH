# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The flight list for the FIS (5.6.0, 20.12.2026).

The flight queue lives only in the plugin's memory. The FIS star chart (the
GALAXY layer "star chart nearby") draws the order the plugin flies, so the
first SHOWN targets are kept in the database, meta FLIGHT_ORDER:
{"ts": UTC time, "targets": [{"name", "kind", "p": [x, y, z] or null}]}.

The queue is re-sorted on the main thread after every jump, and a database
write may wait for ST.lock - so publish() only takes a snapshot and one
worker thread writes the newest one; an unchanged list is not written again.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from . import uithread
from .state import ST, logger

FLIGHT_ORDER = "flight_order"
SHOWN = 25

_lock = threading.Lock()
_pending: List[Optional[Dict[str, Any]]] = [None]
_running = [False]
_last = [""]


def snapshot(flight: Iterable[Any]) -> List[Dict[str, Any]]:
    """The first SHOWN targets as plain data (name, kind, position or None)."""
    out = []
    for t in list(flight)[:SHOWN]:
        pos = None
        if t.x is not None and t.y is not None and t.z is not None:
            pos = [round(float(t.x), 2), round(float(t.y), 2), round(float(t.z), 2)]
        out.append({"name": t.name, "kind": t.kind, "p": pos})
    return out


def publish(flight: Iterable[Any]) -> None:
    """Keep the flight queue's head for the FIS; never blocks, never raises."""
    try:
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "targets": snapshot(flight)}
    except Exception:
        logger.debug("flight list snapshot failed", exc_info=True)
        return
    with _lock:
        _pending[0] = rec
        if _running[0]:
            return
        _running[0] = True
    threading.Thread(target=_write, daemon=True, name="SHBOX-flightshare").start()


def _write() -> None:
    """Worker: write the newest snapshot until none is waiting."""
    while True:
        with _lock:
            rec = _pending[0]
            _pending[0] = None
            if rec is None:
                _running[0] = False
                return
        key = json.dumps(rec["targets"], sort_keys=True)
        if key == _last[0] or not ST.db or uithread._shutting_down():
            continue
        try:
            with ST.lock:
                ST.db.set_meta(FLIGHT_ORDER, json.dumps(rec))
            _last[0] = key
        except Exception:
            logger.debug("flight list not stored", exc_info=True)
