# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The FIS's own online requests per UTC day (A4, 5.1.0): one daily cap for
plugin and FIS together.

The plugin logs every request in its database (external_calls); the FIS
reads that log, but its own requests (Spansh: carriers near me, a carrier's
position) were counted only in its memory - after a FIS restart another 50
were free, and the plugin never saw them. Now the FIS keeps its count in
FIS/fis_calls.json (next to fis.ini, written atomically, only by the FIS):
{"day": <UTC day number>, "counts": {"spansh": n}}. The FIS seeds its
gateway with the plugin's log plus this file; the plugin adds the file when
it seeds its own at start-up.

Audit 5.6 S-1: the count feeds the daily cap, so it fails closed. A file
that is there but cannot be read now, or is broken, counts as the cap used
up for every service today (CLOSED); a broken one is set aside as
``.bad-<UTC>`` at the next count and the day is written as used up, so it
stays closed until the next UTC day. A file last changed on an earlier UTC
day holds no count of today, so it closes nothing (else a broken file that
nobody rewrites would close every day). Before, a bad file counted as 0 and
the cap could be passed.

Standard library only; never raises.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Callable, Dict, Optional, Tuple

FILE_NAME = "fis_calls.json"
_LOCK = threading.Lock()
# fail closed (audit 5.6 S-1): netgate.DAILY_CAP's services, each at its cap
# or above (tests/call_count.py checks both against netgate)
SERVICES = ("edsm", "spansh", "spansh_fuel", "github")
CLOSED = 50

logger = logging.getLogger(__name__)

__all__ = ["FILE_NAME", "SERVICES", "CLOSED", "plugin_path", "today", "add"]


def plugin_path(plugin_dir: str) -> str:
    """Where the FIS keeps the file in a plugin folder."""
    return os.path.join(plugin_dir, "FIS", FILE_NAME)


def _day(clock: Callable[[], float]) -> int:
    return int(clock() // 86400)


def _closed() -> Dict[str, int]:
    """Every capped service used up for today (fail closed)."""
    return {s: CLOSED for s in SERVICES}


def _read(path: str, clock: Callable[[], float]) -> Dict[str, int]:
    """Today's counts in the file ({} when it is missing or from another
    day). OSError when it cannot be read now, ValueError when broken."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    try:
        if int(data.get("day", -1)) != _day(clock):
            return {}
        return {str(k): int(v) for k, v in (data.get("counts") or {}).items() if int(v) > 0}
    except (TypeError, AttributeError) as e:
        raise ValueError("layout") from e


def _stale(path: str, clock: Callable[[], float]) -> bool:
    """The file was last changed on an earlier UTC day: whatever it holds
    is no count of today (False when even that cannot be seen)."""
    try:
        return int(os.stat(path).st_mtime // 86400) < _day(clock)
    except OSError:
        return False


def _unread(path: str, clock: Callable[[], float]) -> Dict[str, int]:
    """Today's counts of a file that could not be read or is broken: none
    when it is from an earlier day, else every capped service at CLOSED."""
    return {} if _stale(path, clock) else _closed()


def today(path: Optional[str], clock: Callable[[], float] = time.time) -> Dict[str, int]:
    """The FIS's requests per service on the current UTC day ({} when none,
    the file is missing or from another day). A file of today that cannot
    be read or is broken: every capped service at CLOSED - fail closed
    (audit 5.6 S-1)."""
    if not path:
        return {}
    try:
        return _read(path, clock)
    except OSError:
        logger.warning("FIS call count cannot be read now, daily cap closed: %s", os.path.basename(path))
    except Exception:                     # broken (ValueError) or worse: never raises, fails closed
        logger.warning("FIS call count broken, daily cap closed for today: %s", os.path.basename(path))
    return _unread(path, clock)


def _set_aside(path: str, clock: Callable[[], float]) -> bool:
    """Move a broken file to ``path.bad-<UTC time>`` (``-2`` ... when taken,
    an earlier one is never overwritten), as FIS/fis/userfile.set_aside."""
    base = path + ".bad-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(clock()))
    for n in range(1, 100):
        target = base if n == 1 else "%s-%d" % (base, n)
        if os.path.exists(target):
            continue
        try:
            os.replace(path, target)
        except OSError:
            return False
        logger.warning("FIS call count broken, set aside: %s", os.path.basename(target))
        return True
    return False


def _before_add(path: str, clock: Callable[[], float]) -> Tuple[Dict[str, int], bool]:
    """(today's counts before adding, whether the file may be written). Not
    written: a file that cannot be read now, or a broken one that cannot be
    set aside. A broken file of today set aside: the day starts as used up
    (CLOSED), never at 0."""
    try:
        return _read(path, clock), True
    except OSError:
        logger.warning("FIS call count cannot be read now, not counted: %s", os.path.basename(path))
        return _unread(path, clock), False
    except Exception:                     # broken
        counts = _unread(path, clock)     # before the move: the file's day
        if not _set_aside(path, clock):
            logger.warning("FIS call count broken and cannot be set aside, not counted: %s",
                           os.path.basename(path))
            return counts, False
        return counts, True


def add(path: str, counts: Dict[str, int], clock: Callable[[], float] = time.time) -> Dict[str, int]:
    """Count requests the FIS sent (per service); a new UTC day starts at 0.
    Returns today's counts; a write failure leaves the file as it was. A
    file that cannot be read is left alone, a broken one is set aside and
    the day written as used up (audit 5.6 S-1)."""
    with _LOCK:
        now, writable = _before_add(path, clock)
        for k, n in counts.items():
            if n:
                now[k] = now.get(k, 0) + int(n)
        if not writable:
            return now
        tmp = "%s.%d.tmp" % (path, os.getpid())
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"day": _day(clock), "counts": now}, fh, sort_keys=True)
            os.replace(tmp, path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return now
