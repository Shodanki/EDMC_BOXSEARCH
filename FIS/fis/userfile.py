# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 (audit S-B5): reading a personal FIS file (favourites, return points,
lost/hidden ships, jump plan, vehicle tanks) without ever harming it.

Two cases were mixed up before: a file that is **broken** (not JSON, wrong
layout) and a file that **cannot be read right now** (locked by a virus
scanner or a backup, permission, a network drive that is away). The first is
set aside as ``<name>.bad-<UTC time>`` and read as empty; a second one never
overwrites the first. The second changes nothing at all: `FileBusy` goes up,
the stores keep what they had and write nothing, so the next call reads the
file as it is.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Callable, Optional

log = logging.getLogger("fis.userfile")


class FileBusy(Exception):
    """The file exists but could not be read now; nothing was changed."""


def set_aside(path: str, now: Optional[float] = None) -> Optional[str]:
    """Move a broken file to ``path.bad-<UTC time>`` (``-2`` ... ``-99`` when
    taken, so an earlier one is never overwritten); the new path, or None when
    that failed (the file stays where it is)."""
    base = path + ".bad-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    for n in range(1, 100):
        target = base if n == 1 else "%s-%d" % (base, n)
        if os.path.exists(target):
            continue
        try:
            os.replace(path, target)
        except OSError:
            return None
        log.warning("user file broken, set aside: %s -> %s", os.path.basename(path), os.path.basename(target))
        return target
    return None


def _aside_or_busy(path: str, now: Optional[float]) -> None:
    """Set a broken file aside. When that fails the file is still there and
    must not be taken for empty (the next save would overwrite it): busy."""
    if set_aside(path, now) is None:
        log.warning("user file broken and cannot be set aside: %s", os.path.basename(path))
        raise FileBusy(os.path.basename(path))
    return None


def read_json(path: str, valid: Callable[[Any], bool], now: Optional[float] = None) -> Optional[Any]:
    """The JSON in `path`: None when the file does not exist; `FileBusy` on
    any other OSError (nothing changed); broken JSON, bad encoding or
    ``valid(data)`` false -> the file is set aside and None is returned (when
    it cannot be set aside: `FileBusy`)."""
    try:
        os.stat(path)
    except FileNotFoundError:
        return None
    except OSError:
        log.warning("user file busy: %s", os.path.basename(path))
        raise FileBusy(os.path.basename(path)) from None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    except OSError:
        log.warning("user file busy: %s", os.path.basename(path))
        raise FileBusy(os.path.basename(path)) from None
    except ValueError:                    # JSON and Unicode decode errors
        return _aside_or_busy(path, now)
    if not valid(data):
        return _aside_or_busy(path, now)
    return data
