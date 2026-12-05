# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Audit Befund 6 (5.2.0): the FIS's online lookups (carriers near me, a
favourite's position, carriers in the jump plan's target) run in a worker,
not in the request handler - a Spansh answer can take up to 20 s, and the
handler thread stayed busy all that time.

A click starts a job and gets "202 {job, pending}" at once; the page asks
GET /api/jobs?key=... until the answer is there. One job per key at a time:
a second click while one runs starts nothing (the online module's netgate
pacing, daily cap and offline switch are unchanged - this only moves where
the wait happens).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

KEEP_S = 600.0              # a finished answer is kept this long for the page to fetch

Work = Callable[[], Tuple[int, Any]]

__all__ = ["Jobs", "KEEP_S"]


class Jobs:
    """Background jobs by key: start(key, work) and get(key)."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._clock = clock

    def start(self, key: str, work: Work) -> bool:
        """Run work() -> (HTTP code, answer) in a worker; False (nothing
        started) while a job with this key still runs."""
        with self._lock:
            j = self._jobs.get(key)
            if j and j["pending"]:
                return False
            self._jobs[key] = {"pending": True, "code": None, "result": None, "t": self._clock()}

        def run() -> None:
            try:
                code, result = work()
            except Exception:
                code, result = 500, {"error": "lookup failed"}
            with self._lock:
                self._jobs[key] = {"pending": False, "code": int(code), "result": result, "t": self._clock()}
        threading.Thread(target=run, name="fis-job-" + key, daemon=True).start()
        return True

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        """{pending, code, result} of the newest job with this key, None
        when there is none (or its answer is older than KEEP_S)."""
        with self._lock:
            j = self._jobs.get(key)
            if j is None:
                return None
            if not j["pending"] and self._clock() - j["t"] > KEEP_S:
                del self._jobs[key]
                return None
            return {"pending": j["pending"], "code": j["code"], "result": j["result"]}
