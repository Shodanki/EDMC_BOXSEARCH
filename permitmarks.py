# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF4 (5.2.0, user 05.12.2026): the commander's own permit marks.

In some regions the game's galaxy map shows systems as permit-locked that
are not (Col 132 Sector, 05.12.): they cannot be searched or plotted there,
only picked in the cockpit's NAV panel. No data source knows it -
EDDiscovery's PermitSystems lists the real permits, none of these. So the
commander marks them, in the FIS (GALAXY, beside the WAYFINDER switch):
"Galaxy map shows permit here" for the system, or for its whole sector.

The marks live in FIS/permit_marks.json (a user file, written only by the
FIS; the same for every commander - it is the galaxy map's fault, not the
commander's). They stay apart from real permits: a real one (EDD) is never
marked, and the FIS names them differently.

Used for: shading in GALAXY; the one-time "WAYFINDER?" hint where the
current system or the target is marked; NEXT HOP puts marked systems beyond
the NAV panel last (they cannot be plotted); the probe queue puts marked
probes last (a galaxy map search is what a probe is); the flight list plans
no jump to a marked system (WF4b, 5.6.0, user 20.12.2026 - it is known to be
blocked; the system you are in keeps its scans). An export as text for
a bug report to Frontier - the commander files it; nothing is sent.

Pure: read, match, write, text. Used by the plugin and the FIS. Read and
display only towards the game.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from typing import Any, Dict, List, Optional, Tuple

if __package__:
    from . import procgen
else:                                   # the FIS and the tests run it on its own
    import procgen  # type: ignore

logger = logging.getLogger(__name__)

FILE_NAME = "permit_marks.json"
SCOPES = ("system", "sector")
MAX_MARKS = 2000

__all__ = ["FILE_NAME", "SCOPES", "FileBusy", "read", "sector_of", "Index", "add", "remove", "export_text",
           "fis_path", "index", "marked", "note_target", "here_or_target"]


class FileBusy(OSError):
    """Audit 5.6 S-1: the marks file exists but cannot be read now (a virus
    scanner, a backup) or a broken one cannot be set aside - nothing was
    written. An OSError, so the FIS answers "could not write the marks"."""


def sector_of(name: Optional[str]) -> Optional[str]:
    """The sector of a procedurally generated name ("Col 132 Sector QS-I
    b10-3" -> "Col 132 Sector"); None for other names."""
    p = procgen.parse_name(str(name or ""))
    return p.sector if p is not None else None


def _mark(m: Any) -> Optional[Dict[str, Any]]:
    """One mark, checked; None when bad."""
    if not isinstance(m, dict) or m.get("scope") not in SCOPES:
        return None
    name = str(m.get("name") or "")[:80]
    if not name:
        return None
    try:
        id64 = int(m["id64"]) if m.get("id64") is not None else None
    except (TypeError, ValueError):
        id64 = None
    sector = str(m.get("sector") or "")[:80] or None
    if m["scope"] == "sector" and not sector:
        return None
    try:
        ts = float(m.get("ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    pos = m.get("pos")
    # finite numbers only (audit addendum 05.12.): NaN or Infinity would make
    # the file and GET /api/permitmarks invalid JSON for the page
    if not (isinstance(pos, (list, tuple)) and len(pos) == 3
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in pos)):
        pos = None
    return {"scope": m["scope"], "name": name, "id64": id64, "sector": sector, "pos": pos, "ts": ts}


def _checked(got: Any) -> List[Dict[str, Any]]:
    """The good marks of a file's content (bad ones left out)."""
    marks = got.get("marks") if isinstance(got, dict) else None
    marks = marks if isinstance(marks, list) else []
    return [m for m in (_mark(x) for x in marks[:MAX_MARKS]) if m is not None]


def read(path: str) -> List[Dict[str, Any]]:
    """The marks of the file, checked (bad ones left out); [] without it, or
    when it cannot be read - for showing and matching only, never before a
    write (that is _read_for_write)."""
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return []
    return _checked(got)


def _set_aside(path: str, now: Optional[float] = None) -> bool:
    """Move a broken file to ``path.bad-<UTC time>`` (``-2`` ... when taken,
    an earlier one is never overwritten), as FIS/fis/userfile.set_aside."""
    base = path + ".bad-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    for n in range(1, 100):
        target = base if n == 1 else "%s-%d" % (base, n)
        if os.path.exists(target):
            continue
        try:
            os.replace(path, target)
        except OSError:
            return False
        logger.warning("permit marks file broken, set aside: %s", os.path.basename(target))
        return True
    return False


def _read_for_write(path: str) -> List[Dict[str, Any]]:
    """
    Audit 5.6 S-1: the marks before a change. [] without the file; a broken
    one (no JSON, wrong layout) is set aside as ``.bad-<UTC>`` first and
    then counts as empty. A file that cannot be read now, or a broken one
    that cannot be set aside: `FileBusy`, and nothing is written - before,
    an empty list was saved over the commander's marks.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return []
    except OSError:
        logger.warning("permit marks file cannot be read now, nothing written: %s", os.path.basename(path))
        raise FileBusy(os.path.basename(path)) from None
    except ValueError:                    # JSON and Unicode decode errors
        got = None
    if isinstance(got, dict) and isinstance(got.get("marks", []), list):
        return _checked(got)
    if not _set_aside(path):
        logger.warning("permit marks file broken and cannot be set aside, nothing written: %s",
                       os.path.basename(path))
        raise FileBusy(os.path.basename(path))
    return []


class Index:
    """The marks as sets, for matching many names fast."""

    def __init__(self, marks: List[Dict[str, Any]]) -> None:
        self.ids = {m["id64"] for m in marks if m["scope"] == "system" and m["id64"]}
        self.names = {m["name"].lower() for m in marks if m["scope"] == "system"}
        self.sectors = {m["sector"].lower() for m in marks if m["scope"] == "sector"}
        self.n = len(marks)

    def match(self, name: Optional[str], id64: Optional[int] = None) -> Optional[str]:
        """"system" or "sector" when this system is marked, else None."""
        if not self.n:
            return None
        try:
            if id64 is not None and int(id64) in self.ids:
                return "system"
        except (TypeError, ValueError):
            pass
        low = str(name or "").lower()
        if low and low in self.names:
            return "system"
        if self.sectors:
            sec = sector_of(name)
            if sec and sec.lower() in self.sectors:
                return "sector"
        return None


def _write(path: str, marks: List[Dict[str, Any]]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "marks": marks}, fh, indent=1)
    os.replace(tmp, path)


def add(path: str, scope: str, name: str, id64: Optional[int] = None, pos: Any = None,
        now: Optional[float] = None) -> Dict[str, Any]:
    """Mark a system or its sector (atomic; a mark already there is kept).
    Raises ValueError for a bad scope, no name, or a sector without one;
    `FileBusy` (an OSError, nothing written) when the file cannot be read
    now - a broken one is set aside first (audit 5.6 S-1)."""
    mark = _mark({"scope": scope, "name": name, "id64": id64, "pos": pos,
                  "sector": sector_of(name) if scope == "sector" else None,
                  "ts": time.time() if now is None else now})
    if mark is None:
        raise ValueError("scope" if scope not in SCOPES else "sector" if scope == "sector" else "name")
    marks = _read_for_write(path)
    same = [m for m in marks if m["scope"] == mark["scope"]
            and (m["sector"] or "").lower() == (mark["sector"] or "").lower()
            and (mark["scope"] == "sector" or m["name"].lower() == mark["name"].lower())]
    if same:
        return same[0]
    if len(marks) >= MAX_MARKS:
        raise ValueError("too many marks")
    marks.append(mark)
    _write(path, marks)
    return mark


def remove(path: str, name: str, id64: Optional[int] = None) -> int:
    """Undo: every mark that covers this system (its own and its sector's).
    Returns how many went. `FileBusy` (nothing written) as for add."""
    marks = _read_for_write(path)
    keep = [m for m in marks if Index([m]).match(name, id64) is None]
    if len(keep) != len(marks):
        _write(path, keep)
    return len(marks) - len(keep)


def export_text(marks: List[Dict[str, Any]]) -> str:
    """The marks as plain text for a bug report to Frontier (copied by the
    commander; nothing is sent)."""
    lines = ["Systems the galaxy map shows as permit-locked, reachable through the NAV panel",
             "(own marks, SHBOX FIS; date UTC, system address)"]
    for m in sorted(marks, key=lambda m: m["ts"]):
        day = time.strftime("%Y-%m-%d", time.gmtime(m["ts"])) if m["ts"] else "?"
        what = "sector %s (marked at %s)" % (m["sector"], m["name"]) if m["scope"] == "sector" else m["name"]
        lines.append("%s  %s%s" % (day, what, "  [%d]" % m["id64"] if m["id64"] else ""))
    return "\n".join(lines)


# ------------------------------------------------------------ plugin side
def fis_path() -> str:
    """FIS/permit_marks.json next to this module."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "FIS", FILE_NAME)


_CACHE: Tuple[Any, Index] = (None, Index([]))
_TARGET: Dict[str, Any] = {"name": None, "id64": None}


def index(path: Optional[str] = None) -> Index:
    """The marks, re-read only when the file changed (one stat). Any thread:
    the cache is one tuple, replaced whole."""
    global _CACHE
    path = path or fis_path()
    try:
        st = os.stat(path)
        key: Any = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        key = (path, None, None)
    if key != _CACHE[0]:
        _CACHE = (key, Index(read(path)) if key[1] is not None else Index([]))
    return _CACHE[1]


def marked(name: Optional[str], id64: Optional[int] = None, path: Optional[str] = None) -> Optional[str]:
    """Plugin: this system's own permit mark ("system" / "sector") or None."""
    return index(path).match(name, id64)


def note_target(entry: Dict[str, Any]) -> None:
    """Main thread, FSDTarget: the selected system, for the hint."""
    _TARGET.update(name=entry.get("Name"), id64=entry.get("SystemAddress"))


def here_or_target(name: Optional[str], id64: Optional[int] = None, path: Optional[str] = None) -> bool:
    """The current system or the selected one carries an own permit mark."""
    return bool(marked(name, id64, path) or (_TARGET["name"] and marked(_TARGET["name"], _TARGET["id64"], path)))
