# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4: TARGET BUILD - compare a Coriolis export with the current ship.

This part is the user file ``FIS/target_builds.json``: the export the
commander pasted as the target build of a ship, one per commander (FID) and
ShipID. It is personal, written only by the FIS, never shipped and never in
the repository. Read and display only: nothing goes online and nothing goes
to the game.

Layout: ``{"version": 1, "commanders": {fid: {"ships": {"7": {"name",
"pasted_at", "ship", "export"}}}}}``. Written atomically (temporary file +
`favourites._replace`, which tries again on a Windows PermissionError); a
broken file is read as empty and kept aside as ``.bad-<UTC time>``; a file
that cannot be read right now is left alone and nothing is written
(`userfile.FileBusy`, as for the other personal files).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Dict, Optional

from . import favourites, userfile
from .targetnames import (ARMOUR, CORE, GROUPS, MATERIAL_EXCEPTIONS, RATING, SHIPS, VARIANTS,  # noqa: F401
                          family_of, norm, ship_symbol)

log = logging.getLogger("fis.targetbuild")

MAX_BYTES = 512 * 1024              # the pasted export text, UTF-8 bytes
FILE = "target_builds.json"


def _valid(data: Any) -> bool:
    return isinstance(data, dict) and isinstance(data.get("commanders"), dict)


class TargetStore:
    """The pasted target builds in FIS/target_builds.json: read again when the
    file changes, written atomically, one writer at a time."""
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: Optional[Dict[str, Any]] = None
        self._mtime: Optional[float] = None

    def mtime(self) -> Optional[float]:
        """The file's modification time (None: no file or not readable)."""
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def _load(self) -> Dict[str, Any]:
        try:
            mt: Optional[float] = os.path.getmtime(self.path)
        except FileNotFoundError:
            mt = None
        except OSError:
            raise userfile.FileBusy(os.path.basename(self.path)) from None      # leave it alone
        if self._data is not None and mt == self._mtime:
            return self._data
        data: Dict[str, Any] = {"version": 1, "commanders": {}}
        if mt is not None:
            got = userfile.read_json(self.path, _valid)
            if got is not None:
                data = got
        self._data, self._mtime = data, mt
        return data

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=1, allow_nan=False)
        try:
            favourites._replace(tmp, self.path)
        except OSError:
            self._data = None           # not written: the next read takes the file as it is
            raise
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            self._mtime = None

    def _ships(self, fid: Optional[str], create: bool = False) -> Dict[str, Any]:
        cmdrs = self._load()["commanders"]
        key = favourites._fid(fid)
        c = cmdrs.setdefault(key, {}) if create else cmdrs.get(key, {})
        if not isinstance(c.get("ships"), dict):
            if not create:
                return {}
            c["ships"] = {}
        return c["ships"]

    def get(self, fid: Optional[str]) -> Dict[str, Dict[str, Any]]:
        """One commander's target builds keyed by str(ship_id) (copies)."""
        with self._lock:
            return json.loads(json.dumps(self._ships(fid)))

    def set(self, fid: Optional[str], ship_id: int, entry: Dict[str, Any]) -> None:
        """Store the target of one ship (a new paste replaces the old one)."""
        with self._lock:
            self._ships(fid, True)[str(int(ship_id))] = json.loads(json.dumps(entry))
            self._save()

    def remove(self, fid: Optional[str], ship_id: int) -> bool:
        """Forget the target of one ship. True when there was one."""
        with self._lock:
            ships = self._ships(fid)
            if str(int(ship_id)) not in ships:
                return False
            del ships[str(int(ship_id))]
            self._save()
            return True
