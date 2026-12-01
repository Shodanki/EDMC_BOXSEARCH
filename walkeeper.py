# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WK1 (5.1.1): the plugin database's WAL checkpoint, moved off EDMC's main
thread.

The database runs in WAL mode. SQLite folds the log back into the database
file by itself once it holds 1000 pages - inside whichever commit crosses
that line, and most commits come from journal events on EDMC's main
thread. Measured 25.11.: the plugin needs 0.26 ms per event, but now and
then about 200 ms - those are the checkpoints.

So while the plugin runs, the main connection does no automatic checkpoint
(wal_autocheckpoint 0), and a daemon thread with its own connection runs a
PASSIVE checkpoint every INTERVAL_S seconds once the log has grown past
MIN_WAL_BYTES. PASSIVE never waits for a reader or writer: a commit on the
main thread goes on meanwhile.

The log can never grow without bound: when the thread ends - stop(), or any
error - the main connection gets its automatic checkpoint back; and under a
long burst of writes (a journal replay), where PASSIVE never catches up,
SQLite takes over again from HARD_FRAMES until the log is short again.
journal_size_limit lets a reset log shrink. Closing the database at the end
folds in the rest, as before.

No EDMC, no Tk: plain sqlite3 and threading.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from typing import Any, Dict, Optional

INTERVAL_S = 30.0               # how often the log size is looked at
MIN_WAL_BYTES = 256 * 1024      # smaller logs are left alone
AUTO_PAGES = 1000               # SQLite's default, given back on stop
HARD_FRAMES = 8000              # a log this long (~32 MB): SQLite takes over again
SIZE_LIMIT = 8 * 1024 * 1024    # journal_size_limit: a reset log shrinks to this
THREAD_NAME = "SHBOX-wal"       # uithread._join_workers waits for SHBOX-* threads


class WalKeeper:
    """One checkpoint thread for one database file."""

    def __init__(self, path: str, main_cx: sqlite3.Connection, lock: Any = None,
                 logger: Optional[logging.Logger] = None,
                 interval_s: float = INTERVAL_S, min_bytes: int = MIN_WAL_BYTES) -> None:
        self.path = path
        self.main_cx = main_cx
        self.lock = lock
        self.log = logger or logging.getLogger(__name__)
        self.interval_s = interval_s
        self.min_bytes = min_bytes
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.stats: Dict[str, float] = {"runs": 0, "frames": 0, "max_ms": 0.0, "busy": 0, "handed_back": 0}
        self._auto = AUTO_PAGES

    # -------------------------------------------------------------- control
    def start(self) -> bool:
        """Start the thread; True when it runs. Only then is the main
        connection's automatic checkpoint switched off."""
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop.clear()
        t = threading.Thread(target=self._run, daemon=True, name=THREAD_NAME)
        try:
            self._set_size_limit()
            self._set_auto(0)
            t.start()
        except Exception:
            self.log.exception("WAL checkpoint thread could not start - SQLite keeps doing it")
            self._set_auto(AUTO_PAGES)
            return False
        self._thread = t
        return True

    def stop(self, timeout: float = 1.0) -> None:
        """End the thread (waits up to timeout s) and give the main
        connection its automatic checkpoint back."""
        self._stop.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout)
        self._thread = None
        self._set_auto(AUTO_PAGES)

    @property
    def running(self) -> bool:
        """Whether the checkpoint thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    # --------------------------------------------------------------- worker
    def wal_bytes(self) -> int:
        """Size of the -wal file now (0 when there is none)."""
        try:
            return os.path.getsize(self.path + "-wal")
        except OSError:
            return 0

    def checkpoint(self, cx: sqlite3.Connection) -> Optional[tuple]:
        """One PASSIVE checkpoint on the worker's connection, when the log is
        big enough: (busy, log frames, checkpointed frames), or None."""
        if self.wal_bytes() < self.min_bytes:
            return None
        t0 = time.perf_counter()
        row = cx.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        ms = (time.perf_counter() - t0) * 1000.0
        self.stats["runs"] += 1
        self.stats["frames"] += row[2] if row and row[2] > 0 else 0
        self.stats["busy"] += 1 if row and row[0] else 0
        self.stats["max_ms"] = max(self.stats["max_ms"], ms)
        self.log.debug("wal | checkpoint: %s of %s frames in %.0f ms (busy %s)",
                       row[2] if row else "?", row[1] if row else "?", ms, row[0] if row else "?")
        if row:
            self._guard(row[1])
        return tuple(row) if row else None

    def _guard(self, log_frames: int) -> None:
        """A burst the thread cannot keep up with: SQLite checkpoints in the
        commits again from HARD_FRAMES, and stops once the log is short."""
        if log_frames > HARD_FRAMES and self._auto == 0:
            self._set_auto(AUTO_PAGES)
            self.stats["handed_back"] += 1
            self.log.info("wal | log at %d frames - SQLite checkpoints in the commits for now", log_frames)
        elif 0 <= log_frames <= AUTO_PAGES and self._auto != 0:
            self._set_auto(0)

    def _run(self) -> None:
        cx = None
        try:
            cx = sqlite3.connect(self.path, timeout=5.0, check_same_thread=True)
            while not self._stop.wait(self.interval_s):
                self.checkpoint(cx)
        except Exception:
            self.log.exception("WAL checkpoint thread stopped - SQLite does it again")
        finally:
            if cx is not None:
                try:
                    cx.close()
                except Exception:
                    pass
            if not self._stop.is_set():
                self._set_auto(AUTO_PAGES)

    def _set_auto(self, pages: int) -> None:
        """wal_autocheckpoint of the main connection. Never raises."""
        if self._main_pragma("wal_autocheckpoint=%d" % int(pages)):
            self._auto = int(pages)

    def _set_size_limit(self) -> None:
        """journal_size_limit of the main connection. Never raises."""
        self._main_pragma("journal_size_limit=%d" % SIZE_LIMIT)

    def _main_pragma(self, pragma: str) -> bool:
        """One PRAGMA on the main connection, under the plugin's lock when
        one was given; False when it failed."""
        try:
            if self.lock is not None:
                with self.lock:
                    self.main_cx.execute("PRAGMA " + pragma).fetchall()
            else:
                self.main_cx.execute("PRAGMA " + pragma).fetchall()
            return True
        except Exception:
            self.log.debug("wal | PRAGMA %s failed", pragma, exc_info=True)
            return False


def auto_pages(cx: sqlite3.Connection) -> int:
    """The connection's wal_autocheckpoint setting (for the log and tests)."""
    return int(cx.execute("PRAGMA wal_autocheckpoint").fetchone()[0])
