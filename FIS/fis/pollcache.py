# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Load time F14 (5.4): the polled answers shared per live state.

The cockpit displays (/api/display) and the SHIP tab (/api/shipstatus) ask
every second or so, often from several devices or tabs at once after the
same journal or Status.json change. Each answer is kept for at most TTL_S
under its live signature (``signature``): the whole live state (Status.json
with its time and flags, the ship, the fitting and its time, the route ...),
the journal archive's state (revision, commander, EDDiscovery) and whether
it is still loading, the database's time, the journal folder's companion
files, the FIS's own files (fis.ini and the json files beside it), the plugin's settings file and the carrier
file, the FIS settings and the query. A request with the same signature
inside TTL_S takes the kept answer; one arriving while it is built waits for
it (one build). A write (any POST) drops every kept answer (``invalidate``).

What the signature does not hold - the clock and background results (the
orbit and Kepler checks, the calibration) - is at most TTL_S older than a
fresh build would see; the old code's own build took about as long.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

TTL_S = 0.4       # a kept answer serves at most this long after its build began

# the game's companion files in the journal folder the polled pages read
JOURNAL_FILES = ("Status.json", "ModulesInfo.json", "Cargo.json", "Market.json", "NavRoute.json",
                 "Backpack.json", "ShipLocker.json")
CAPI_FILE = "capi_fleetcarrier.json"
# the FIS's own files beside fis.ini that the polled pages read (or the writes behind them)
FIS_FILES = ("favourites.json", "lost_hidden.json", "vehicle_tanks.json", "jump_plan.json", "learn_reset.json",
             "panel_sweep.json", "wayfinder_mode.json", "permit_marks.json", "return_points.json",
             "market_means.json")


def _stat(path: Optional[str]) -> Optional[Tuple[int, int]]:
    if not path:
        return None
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None
    return (st.st_mtime_ns, st.st_size)


def files_sig(cfg: Any) -> Tuple[Any, ...]:
    """The files the polled pages read besides the database and the journals."""
    jd = getattr(cfg, "journal_dir", None)
    pd = getattr(cfg, "plugin_dir", None)
    ini = getattr(cfg, "ini_path", None)
    return (tuple(_stat(os.path.join(jd, n)) if jd else None for n in JOURNAL_FILES),
            _stat(os.path.join(pd, CAPI_FILE)) if pd else None,
            _stat(getattr(cfg, "edmc_config", None)),
            _stat(ini),
            tuple(_stat(os.path.join(os.path.dirname(ini), n)) for n in FIS_FILES) if ini else ())


def cfg_sig(cfg: Any) -> str:
    """The FIS settings as text (a list changed in place still shows)."""
    try:
        return repr(sorted((k, v) for k, v in vars(cfg).items() if not k.startswith("_")))
    except Exception:
        return repr(id(cfg))


def _archive_sig(app: Any) -> Any:
    try:
        return app.archive.state_key()
    except Exception:
        return None


def signature(app: Any, qs: Optional[Dict[str, Any]] = None, *extra: Any) -> Tuple[Any, ...]:
    """The live signature of a polled answer: everything it is built from
    that can change between two polls (see the module doc). ``extra``: the
    page's own inputs (the plugin's flow settings for the displays)."""
    try:
        live = app.live.snapshot()
    except Exception:
        live = None
    try:
        dbt = app.db.mtime()
    except Exception:
        dbt = None
    query = tuple(sorted((str(k), tuple(v) if isinstance(v, (list, tuple)) else v)
                         for k, v in (qs or {}).items()))
    return (live, _archive_sig(app), app.archive_loading(), dbt, files_sig(app.cfg), cfg_sig(app.cfg),
            query, extra)


class PollCache:
    """The kept answers, one per page: (generation, signature, built at,
    build number, answer). A caller must not change an answer it gets."""

    def __init__(self, ttl: float = TTL_S, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self.clock = clock
        self.gen = 0
        self._lock = threading.Lock()
        self._kept: Dict[str, Tuple[int, Any, float, int, Any]] = {}
        self._built = 0           # builds kept so far (a waiter takes one finished after it came)
        self._build_locks: Dict[str, threading.Lock] = {}

    def invalidate(self) -> None:
        """A write happened: no kept answer is given again, nor one being built now."""
        with self._lock:
            self.gen += 1
            self._kept.clear()

    def _hit(self, name: str, gen: int, sig: Any, seen: int) -> Tuple[bool, Any]:
        k = self._kept.get(name)
        if k is None or k[0] != gen or self.gen != gen or k[1] != sig:
            return False, None
        # young enough, or its build was still running when this request came (it waited for it)
        if self.clock() - k[2] < self.ttl or k[3] > seen:
            return True, k[4]
        return False, None

    def get(self, name: str, sig: Any, build: Callable[[], Any]) -> Any:
        """The kept answer for ``sig``, else ``build()`` - one build at a time per page."""
        with self._lock:
            gen, seen = self.gen, self._built
            ok, val = self._hit(name, gen, sig, seen)
            if ok:
                return val
            lock = self._build_locks.setdefault(name, threading.Lock())
        with lock:
            with self._lock:
                ok, val = self._hit(name, gen, sig, seen)
                if ok:
                    return val
            began = self.clock()
            val = build()
            with self._lock:
                if self.gen == gen:
                    self._built += 1
                    self._kept[name] = (gen, sig, began, self._built, val)
        return val


__all__ = ["PollCache", "signature", "files_sig", "cfg_sig", "TTL_S"]
