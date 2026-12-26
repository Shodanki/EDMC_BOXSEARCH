# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF2 (5.2.0, user 05.12.): the cockpit's NAVIGATION panel as an existence
oracle - like the galaxy map's probe, without the map, so it works where
the map selects nothing (the permit-bug regions, WAYFINDER).

a) Every selection (FSDTarget: name, id64, star class) proves the system
   exists. Unknown to us, it is stored - at EDD's position by id64, else at
   the centre of its boxel ("~") - with the source "panel": a probe
   candidate of that name is confirmed, and the boxel's known highest
   number goes up (the numbers below become gaps for the plan).

b) Panel sweep: the commander selects every system the panel lists once,
   then says "panel checked" (probe window, or the FIS writes
   FIS/panel_sweep.json). Every own probe candidate whose WHOLE boxel lies
   inside the panel range minus a safety margin, and that was not selected,
   counts as absent - reason "panel", expiring like the galaxy map's
   "not there" (F2). The margin stays until it is proven that the panel
   lists every system up to its range.

Learnt on the way (only in the WAYFINDER region, where every FSDTarget is a
panel selection): the panel's real range - the farthest exact distance seen.

Read and display only: nothing goes to the game; the panel is never read
from the screen.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from typing import Any, Dict, List, Optional, Sequence

from . import boxelplan
from . import learnreset
from . import panel
from . import planning
from . import procgen
from . import survey
from . import uithread
from . import wayfinder
from . import wayfinderlive
from .state import CFG, ST, cfg_int, logger
from .sysdb import Q_CONFIRMED

MARGIN_LY = 2.0             # absent only for boxels this far inside the range (guard)
FIS_FRESH_S = 3600.0        # a "panel checked" from the FIS counts this long
FILE_NAME = "panel_sweep.json"
META_RANGE = "panel_range_seen"
META_RANGE_N = "panel_range_n"          # LN1: exact panel selections seen
META_RANGE_TS = "panel_range_ts"        # LN1: when the range was last raised (a reset leaves it out)
META_LAST = "panel_sweep_last"
META_ADVICE = "panel_sweep_advice"      # N4 (5.6.0): sweep here? the next good point - for the FIS
NEXT_LIMIT = 40                         # N4: the nearest flight targets looked at for the next point

__all__ = ["SWEEP", "panel_ly", "on_arrival", "note_target", "close", "check_fis_file",
           "fully_inside", "candidates_to_rule_out", "progress_text", "swept_near", "covered_by", "sweep_due",
           "next_point", "META_ADVICE"]


class Sweep:
    """The sweep at the current position: what was selected here."""

    def __init__(self) -> None:
        self.here: Optional[tuple] = None
        self.here_id64: Optional[int] = None
        self.marked: Dict[str, Dict[str, Any]] = {}    # name -> {id64, star_class, dist, approx}
        self.lock = threading.Lock()
        self.fis_ts = 0.0                              # the FIS's last "panel checked" handled

    def reset(self, here: Optional[Sequence[float]], id64: Optional[int]) -> None:
        """A new position: a new sweep."""
        with self.lock:
            self.here = tuple(here) if here else None
            self.here_id64 = id64
            self.marked = {}


SWEEP = Sweep()


def panel_ly() -> float:
    """The panel's range (prefs, default WAYFINDER's 20 ly)."""
    v = cfg_int(CFG["panel_ly"], int(wayfinder.PANEL_LY))
    return float(v) if 5 <= v <= 50 else wayfinder.PANEL_LY


def on_arrival(entry: Dict[str, Any]) -> None:
    """FSDJump / Location / CarrierJump (main thread): a new sweep here."""
    pos = entry.get("StarPos")
    ok = isinstance(pos, (list, tuple)) and len(pos) == 3
    SWEEP.reset(tuple(float(v) for v in pos) if ok else None, entry.get("SystemAddress"))


def note_target(entry: Dict[str, Any]) -> None:
    """FSDTarget (main thread, cheap): note it; store and learn in a worker."""
    name, id64 = entry.get("Name"), entry.get("SystemAddress")
    if ST.db is None or not name or not id64:
        return
    with SWEEP.lock:
        SWEEP.marked[name] = {"id64": int(id64), "star_class": entry.get("StarClass"),
                              "dist": None, "approx": None}
    region = wayfinderlive.WAY.active
    threading.Thread(target=_confirm, args=(name, int(id64), entry.get("StarClass"), region),
                     daemon=True, name="SHBOX-panelsweep").start()


def _confirm(name: str, id64: int, star_class: Optional[str], region: bool) -> None:
    """Worker: the selected system exists - store it when unknown."""
    try:
        pos, approx = wayfinderlive._pos_of(id64)          # EDD by id64, outside ST.lock
        p = procgen.parse_name(name)
        with ST.lock:
            known = ST.db.system(name) is not None or ST.db.system_by_id64(id64) is not None
            top = ST.db.boxel_known_max(p.boxel_key) if p else None
            if not known:
                xyz = (None, None, None) if approx or pos is None else pos
                ST.db.upsert(name, *xyz, id64=id64, quality=Q_CONFIRMED, source="panel",
                             star_class=star_class or None)
        here = SWEEP.here
        dist = math.dist(here, pos) if here and pos else None
        with SWEEP.lock:
            if name in SWEEP.marked:
                SWEEP.marked[name].update(dist=None if dist is None else round(dist, 2), approx=approx)
        if not known:
            logger.info("panel | %s exists (selected) - stored%s", name, " at its boxel centre" if approx else "")
        if region and dist is not None and not approx:
            _learn_range(dist)
        if ST.active:
            survey._prune_known_probes()
            if not known and p is not None and (top is None or p.n2 > top):
                uithread._ui(lambda: uithread._run_async(planning._rebuild_plan, label="replanning"))
        if region:
            text = progress_text()
            uithread._ui(lambda: panel._set_status(text))
    except Exception:
        logger.debug("panel sweep: confirm failed", exc_info=True)


def _learn_range(dist: float, now: Optional[float] = None) -> None:
    """The farthest exact distance a panel selection had - the panel's real
    range - and how many were seen (LN1; a reset of "exist" starts anew)."""
    if dist > panel_ly() + 5.0:
        return                                    # not a panel selection after all
    now = time.time() if now is None else now
    since = learnreset.since(survey._learn_marks(), "exist")
    with ST.lock:
        old, ts = ST.db.get_meta(META_RANGE), ST.db.get_meta(META_RANGE_TS)
        try:
            best, n = float(old) if old else 0.0, int(ST.db.get_meta(META_RANGE_N) or 0)
            stale = since is not None and (float(ts) if ts else 0.0) < since
        except ValueError:
            best, n, stale = 0.0, 0, False
        if stale:
            best, n = 0.0, 0
        ST.db.set_meta(META_RANGE_N, str(n + 1))
        if dist > best or stale:
            ST.db.set_meta(META_RANGE, "%.2f" % dist)
            ST.db.set_meta(META_RANGE_TS, "%.0f" % now)


def fully_inside(t: Any, here: Sequence[float], radius: float, margin: float = MARGIN_LY) -> bool:
    """True when the whole boxel of probe candidate t lies inside radius - margin."""
    if t.id64 is None or t.mc is None:
        return False
    try:
        c = procgen.decode_id64(int(t.id64))["center"]
    except Exception:
        return False
    half = procgen.boxel_size(int(t.mc)) * math.sqrt(3) / 2
    return math.dist(tuple(here), tuple(c)) + half <= radius - margin


def candidates_to_rule_out(probe: List[Any], here: Sequence[float], radius: float,
                           marked: Dict[str, Dict[str, Any]]) -> List[Any]:
    """Own probe candidates a finished sweep rules out: whole boxel inside,
    not selected (by name or slot)."""
    ids = {m.get("id64") for m in marked.values()}
    return [t for t in probe if t.name not in marked and t.id64 not in ids and fully_inside(t, here, radius)]


def swept_near(pos: Optional[Sequence[float]], sweeps: List[Dict[str, Any]], radius: float) -> bool:
    """N4 (5.6.0): a valid sweep lies within one panel range of pos - a sweep
    there would show mostly the same systems again."""
    if not pos:
        return False
    for s in sweeps or []:
        try:
            if math.dist(tuple(pos), (float(s["x"]), float(s["y"]), float(s["z"]))) < radius:
                return True
        except (KeyError, TypeError, ValueError):
            continue
    return False


def covered_by(here: Optional[Sequence[float]], sweeps: List[Dict[str, Any]],
               radius: float) -> Optional[Dict[str, Any]]:
    """5.6.0 (user 24.12.2026): the nearest valid sweep that makes one here
    needless, so the FIS can say why no button is there - {system, ly} or
    None."""
    near = None
    for s in sweeps or []:
        if swept_near(here, [s], radius):
            d = math.dist(tuple(here or ()), (float(s["x"]), float(s["y"]), float(s["z"])))
            if near is None or d < near["ly"]:
                near = {"system": s.get("system"), "ly": d}
    return near and {"system": near["system"], "ly": round(near["ly"], 1)}


def sweep_due(here: Optional[Sequence[float]], probe: List[Any], sweeps: List[Dict[str, Any]],
              radius: float) -> int:
    """N4 (user 20.12.2026, standard step in a sphere): how many own
    candidates a sweep here could rule out - 0 when none, or when a valid
    sweep lies within one panel range."""
    if not here or swept_near(here, sweeps, radius):
        return 0
    return len(candidates_to_rule_out(probe, here, radius, {}))


def next_point(here: Optional[Sequence[float]], flight: List[Any], probe: List[Any],
               sweeps: List[Dict[str, Any]], radius: float, limit: int = NEXT_LIMIT) -> Optional[Dict[str, Any]]:
    """N4: the nearest flight target where a sweep pays - not within one
    panel range of a valid sweep, with own candidates whose whole boxel lies
    inside the range there. {name, ly, candidates} or None."""
    if not here:
        return None
    pts = []
    for t in flight or []:
        pos = (getattr(t, "x", None), getattr(t, "y", None), getattr(t, "z", None))
        if None in pos:
            continue
        pts.append((math.dist(tuple(here), pos), t.name, pos))
    pts.sort(key=lambda p: p[0])
    for d, name, pos in pts[:limit]:
        if swept_near(pos, sweeps, radius):
            continue
        n = len(candidates_to_rule_out(probe, pos, radius, {}))
        if n:
            return {"name": name, "ly": round(d, 1), "candidates": n}
    return None


def progress_text() -> str:
    """'PANEL SWEEP: n selected · k candidates inside the panel range'."""
    here, r = SWEEP.here, panel_ly()
    with SWEEP.lock:
        n = len(SWEEP.marked)
        marked = dict(SWEEP.marked)
    k = len(candidates_to_rule_out(list(ST.probe or []), here, r, marked)) if here else 0
    return "PANEL SWEEP: %d selected · %d candidate%s inside %.0f ly - 'panel checked' rules %s out" % (
        n, k, "" if k == 1 else "s", r, "it" if k == 1 else "them")


def close(source: str = "plugin") -> None:
    """'Panel checked' (main thread): rule the unselected candidates out in a worker."""
    threading.Thread(target=_close, args=(source,), daemon=True, name="SHBOX-panelsweep").start()


def _close(source: str) -> None:
    here, r = SWEEP.here, panel_ly()
    if here is None or ST.db is None:
        uithread._ui(lambda: panel._set_status("panel sweep: position not known yet - jump once"))
        return
    with SWEEP.lock:
        marked = dict(SWEEP.marked)
    out = candidates_to_rule_out(list(ST.probe or []), here, r, marked)
    closed = []
    with ST.lock:
        for t in out:
            if ST.db.mark_absent(t.name, reason="panel"):
                closed.append(t)
            boxelplan.log_test(ST.db, t, False, "panel")      # LN1: a slot test, ruled out
        ST.db.add_panel_sweep(here, r, MARGIN_LY, ST.cur_system)    # LN2: the planner skips what it showed
        ST.db.set_meta(META_LAST, json.dumps({"ts": time.time(), "system": ST.cur_system, "selected": len(marked),
                                              "ruled_out": len(out), "closed": len(closed), "range": r,
                                              "from": source}))
    logger.info("panel | sweep at %s (%s): %d selected, %d candidates ruled out (whole boxel inside %.0f - %.0f ly),"
                " %d boxels closed", ST.cur_system, source, len(marked), len(out), r, MARGIN_LY, len(closed))
    uithread._ui(lambda: _apply_close(len(marked), out, closed))


def _apply_close(selected: int, out: List[Any], closed: List[Any]) -> None:
    """Main thread: the ruled-out candidates and the boxels closed leave the plan."""
    gone = {t.name for t in out}
    shut = {(t.boxel_key, t.n2) for t in closed if t.boxel_key is not None and t.n2 is not None}
    ST.probe = [q for q in ST.probe if q.name not in gone
                and not any(q.boxel_key == k and q.n2 is not None and q.n2 >= n for k, n in shut)]
    panel._set_status("panel checked: %d selected, %d candidate%s ruled out, %d boxel%s closed"
                      % (selected, len(out), "" if len(out) == 1 else "s",
                         len(closed), "" if len(closed) == 1 else "s"))
    panel._refresh()
    if ST.active:                         # LN2/LN3: plan again - the swept boxels are out
        uithread._run_async(planning._rebuild_plan, label="replanning")


def fis_path() -> str:
    """Where the FIS writes 'panel checked' (FIS/panel_sweep.json)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "FIS", FILE_NAME)


def check_fis_file(path: Optional[str] = None) -> bool:
    """Main thread, at Status.json updates: the FIS's 'panel checked' for this
    system, handled once. True when a sweep was closed."""
    path = path or fis_path()
    try:
        if os.stat(path).st_mtime <= SWEEP.fis_ts:
            return False
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return False
    ts = float(got.get("ts") or 0) if isinstance(got, dict) else 0.0
    if ts <= SWEEP.fis_ts:
        return False
    SWEEP.fis_ts = max(ts, os.path.getmtime(path))
    if time.time() - ts > FIS_FRESH_S or got.get("id64") != SWEEP.here_id64 or not SWEEP.here_id64:
        # review 20.12.2026: no sweep was ever closed from the FIS - say why the mark is left
        logger.info("panel | FIS 'panel checked' not used: %s",
                    "older than %d s" % FIS_FRESH_S if time.time() - ts > FIS_FRESH_S
                    else "meant for another system (%s, here %s)" % (got.get("id64"), SWEEP.here_id64))
        return False
    close("FIS")
    return True
