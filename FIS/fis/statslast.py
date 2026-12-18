# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
F7 (5.4): STATISTICS' last answer, saved for a cold start.

FIS/stats_last.json - personal, never in the repository, next to fis.ini,
read and written only by the FIS - keeps the last complete STATISTICS
answer per commander (FID) and period, with the FIS version that built it::

    {"version": "5.4.0", "commanders": {"F123": {"30": {"saved": ts, "answer": {...}}}}}

It is read only while the journal archive is still read at start-up, or
while the first build of that period runs: the page then shows it at once,
marked ``stale`` and ``saved``, instead of "Reading your journals" for
several seconds. It is written only after a complete (not stale) answer
with the archive loaded. The answer is what the browser was sent anyway:
the game's numbers, the learning status - no token, no path, no setting.

A file that is unreadable, broken, of another shape, of another FIS
version or larger than MAX_BYTES is ignored (the next save replaces it).
Written atomically (temporary file + os.replace), one writer at a time.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from typing import Any, Dict, Optional

log = logging.getLogger("fis.statslast")

FILE = "stats_last.json"
MAX_BYTES = 4 * 1024 * 1024          # a full answer is a few hundred kB; never more on disk
_FID = re.compile(r"^[A-Za-z0-9_]{1,24}$")


def days_key(days: Optional[int]) -> str:
    """The file's key of a period: "all" for all time, else its days."""
    return "all" if not days else str(int(days))


class StatsLastStore:
    """The saved STATISTICS answers in FIS/stats_last.json (see module)."""

    def __init__(self, path: str, version: str) -> None:
        self.path = path
        self.version = version
        self._lock = threading.Lock()
        self._data: Optional[Dict[str, Any]] = None
        self._stamp: Any = None

    def _read(self) -> Dict[str, Any]:
        """Under the lock: the file's commanders, read again when it changed;
        {} when missing, too large, broken, of another shape or version."""
        try:
            st = os.stat(self.path)
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
        if self._data is not None and stamp == self._stamp:
            return self._data
        data: Dict[str, Any] = {}
        if stamp is not None and stamp[1] <= MAX_BYTES:
            try:
                with open(self.path, encoding="utf-8") as fh:
                    got = json.load(fh)
                if (isinstance(got, dict) and got.get("version") == self.version
                        and isinstance(got.get("commanders"), dict)):
                    data = got["commanders"]
            except (OSError, ValueError):
                data = {}
        self._data, self._stamp = data, stamp
        return data

    def load(self, fid: Optional[str], days: Optional[int]) -> Optional[Dict[str, Any]]:
        """The saved answer of commander ``fid`` for ``days`` (a copy), or
        None - no commander, nothing saved, or an entry of the wrong shape."""
        if not fid or not _FID.match(fid):
            return None
        with self._lock:
            entry = (self._read().get(fid) or {})
            got = entry.get(days_key(days)) if isinstance(entry, dict) else None
        ans = got.get("answer") if isinstance(got, dict) else None
        if not isinstance(ans, dict) or not ans or ans.get("pending") or ans.get("stale"):
            return None
        return json.loads(json.dumps(ans))

    def save(self, fid: Optional[str], days: Optional[int], answer: Dict[str, Any],
             now: Optional[float] = None) -> bool:
        """Keep ``answer`` as commander ``fid``'s last one for ``days``.
        False (and nothing written) without a commander, for an answer
        that is not JSON, or when the file would exceed MAX_BYTES even with
        this commander alone."""
        if not fid or not _FID.match(fid) or not isinstance(answer, dict):
            return False
        try:
            ans = json.loads(json.dumps(answer, allow_nan=False))
        except (TypeError, ValueError):
            return False
        with self._lock:
            cmdrs = {k: dict(v) for k, v in self._read().items() if isinstance(v, dict)}
            mine = cmdrs.setdefault(fid, {})
            mine[days_key(days)] = {"saved": time.time() if now is None else now, "answer": ans}
            text = self._text(cmdrs)
            if len(text.encode("utf-8")) > MAX_BYTES:          # the others go first
                text = self._text({fid: mine})
            if len(text.encode("utf-8")) > MAX_BYTES:
                log.info("FIS: the STATISTICS answer is too large to save (%d bytes)", len(text))
                return False
            try:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(text)
                os.replace(tmp, self.path)
            except OSError:
                log.warning("FIS: could not save the last STATISTICS answer to %s", self.path)
                return False
            self._data, self._stamp = None, None              # read back on the next load
        return True

    def _text(self, cmdrs: Dict[str, Any]) -> str:
        return json.dumps({"version": self.version, "commanders": cmdrs}, ensure_ascii=False,
                          separators=(",", ":"))
