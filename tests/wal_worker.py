# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WK1 (5.1.1): the WAL checkpoint of the plugin database runs in its own
thread with its own connection, never in a commit on EDMC's main thread.

  - while the thread runs, the main connection does no automatic checkpoint;
  - the thread checkpoints (PASSIVE) and the log is folded back;
  - a burst it cannot keep up with hands the checkpoint back to SQLite,
    and takes it again once the log is short;
  - stop() and a failing thread both give the automatic checkpoint back;
  - plugin_stop stops the thread before the database closes.

Measured before/after on a copy of the real database (re-audit 01.12.,
41 190 real journal events, in bursts of 100 with 50 ms pauses): the
slowest event 71 ms -> 24 ms, events over 50 ms 4 -> 0.

    python tests/wal_worker.py      (from the plugin folder)
"""
import os
import sys
import tempfile
import threading
import time
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import state, walkeeper  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def write_rows(db, n, tag):
    for i in range(n):
        db.cx.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)", ("wk-%s-%d" % (tag, i), "x" * 2000))
        db.cx.commit()


try:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.sqlite")
        db = SystemDB(path)
        lock = threading.RLock()
        check(walkeeper.auto_pages(db.cx) == 1000, "before: SQLite's automatic checkpoint (1000 pages)")

        wk = walkeeper.WalKeeper(path, db.cx, lock, interval_s=0.05, min_bytes=0)
        seen = []
        real_cp = wk.checkpoint
        wk.checkpoint = lambda cx: seen.append(threading.current_thread().name) or real_cp(cx)
        check(wk.start() and wk.running, "the thread runs")
        check(walkeeper.auto_pages(db.cx) == 0, "while it runs: no automatic checkpoint on the main connection")
        write_rows(db, 300, "a")
        check(wait_for(lambda: wk.stats["frames"] > 0), "the thread folded the log back (%s)" % wk.stats)
        check(seen and set(seen) == {walkeeper.THREAD_NAME},
              "checkpoints only on the worker thread (%s)" % sorted(set(seen)))
        check(wk.stats["busy"] == 0, "PASSIVE never waited for the main connection")

        # a burst the thread cannot keep up with: SQLite takes over, then gives it back
        wk._guard(walkeeper.HARD_FRAMES + 1)
        check(walkeeper.auto_pages(db.cx) == walkeeper.AUTO_PAGES and wk.stats["handed_back"] == 1,
              "a log over %d frames: SQLite checkpoints in the commits again" % walkeeper.HARD_FRAMES)
        wk._guard(10)
        check(walkeeper.auto_pages(db.cx) == 0, "the log short again: back to the thread")

        wk.stop()
        check(not wk.running, "stop() ends the thread")
        check(walkeeper.auto_pages(db.cx) == walkeeper.AUTO_PAGES, "stop() gives the automatic checkpoint back")

        # a failing thread gives it back by itself
        wk2 = walkeeper.WalKeeper(path, db.cx, lock, interval_s=0.02, min_bytes=0)
        wk2.checkpoint = lambda cx: (_ for _ in ()).throw(RuntimeError("disk gone"))
        wk2.log = mock.MagicMock()
        wk2.start()
        check(wait_for(lambda: not wk2.running), "a failing checkpoint ends the thread")
        check(walkeeper.auto_pages(db.cx) == walkeeper.AUTO_PAGES and wk2.log.exception.called,
              "... logged, and SQLite does it again")

        # the hooks: plugin_stop stops the thread before the database closes
        order = []
        state.ST.wal = mock.MagicMock()
        state.ST.wal.stop.side_effect = lambda *a, **k: order.append("wal stop")
        state.ST.db = mock.MagicMock()
        state.ST.db.close.side_effect = lambda: order.append("db close")
        state.ST.overlay = None
        load.plugin_stop()
        check(order == ["wal stop", "db close"], "plugin_stop: thread first, then the database (%s)" % order)
        state.ST.db = None
        state.ST.wal = None
        db.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails += 1

print("wal worker: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
