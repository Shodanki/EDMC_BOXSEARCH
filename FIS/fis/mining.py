# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
MINING: the last mining session from the journal, and what the tritium you
mined means for the carrier.

A session is the last run of mining events (prospector / collector limpets,
prospected asteroids, refined tonnes) without a break longer than GAP_S. It
is "active" while the last of them is younger than that.

build_mining bundles everything for the MINING view: the session, tritium
for the carrier (tank, ship, mined, delivered), every session so far, the
mined goods with what selling them earned against the carrier's upkeep, the
nearest ring hotspots (plugin database) and the mining ships of the fleet.

Reads the journal, Cargo.json and the plugin database - nothing else.
"""

from __future__ import annotations

import copy
import math
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from . import miningmethods
from .live import parse_ts
from .model import _optional

GAP_S = 30 * 60
RANK_NEAREST = 40          # L3: rank the nearest hotspots ...
RANK_TOP = 8               # ... and show the best of them
EVENTS = ("ProspectedAsteroid", "MiningRefined", "LaunchDrone", "AsteroidCracked")


def type_key(typ: Optional[str]) -> str:
    """'$tritium_name;' / 'Tritium' / 'LowTemperatureDiamond' -> 'tritium' ..."""
    s = (typ or "").strip().strip("$;").lower()
    if s.endswith("_name"):
        s = s[:-5]
    return s.replace(" ", "")


def content_level(content: Optional[str]) -> Optional[str]:
    """'$AsteroidMaterialContent_Low;' -> 'low' (medium, high)."""
    s = (content or "").lower()
    for k in ("high", "medium", "low"):
        if k in s:
            return k
    return None


def _asteroid(e: Dict[str, Any]) -> Dict[str, Any]:
    mats = [{"key": type_key(m.get("Name")), "name": m.get("Name_Localised") or m.get("Name"),
             "pct": round(float(m.get("Proportion") or 0), 1)} for m in e.get("Materials") or []]
    mats.sort(key=lambda m: -m["pct"])
    return {"t": parse_ts(e.get("timestamp")), "materials": mats,
            "content": content_level(e.get("Content")), "remaining": e.get("Remaining"),
            "motherlode": e.get("MotherlodeMaterial_Localised") or e.get("MotherlodeMaterial")}


VEHICLE_OUT = ("LaunchSRV", "LaunchVessel")
VEHICLE_IN = ("DockSRV", "DockVessel")


RHINO_CAPACITY_T = 72   # the SRV Rhino's hold (Frontier)
RIG_FULL_T = 12         # a full rig: 12 chunks since 4.4.1.1, one tonne each


def rhino_hold(live: Optional[Dict[str, Any]], cargo: Optional[Dict[str, Any]] = None,
               evs: Optional[List[Dict[str, Any]]] = None, now: Optional[float] = None
               ) -> Optional[Dict[str, Any]]:
    """
    Out in the Rhino: how full its hold is and how many full rigs still fit.
    A rig is only taken in whole - with less room than a full rig the
    commander has to throw cargo out first. Which rigs are out the game
    does not say (placing one writes nothing), so this counts full rigs
    that would fit. None when not in the Rhino.

    4.12 with ``evs`` (the archive's events): also the ship - its hold
    takes the Rhino's load when it docks - and what still fits of both,
    the rig being collected (the plugin's groundmine, the same numbers as
    the overlay).
    """
    live = live or {}
    if "rhino" not in (live.get("vehicle") or "").lower():
        return None
    used = (live.get("status") or {}).get("cargo")
    if used is None and cargo and cargo.get("Vessel") == "SRV":
        used = cargo.get("Count")
    if used is None:
        return None
    used = int(round(float(used)))
    free = max(0, RHINO_CAPACITY_T - used)
    out = {"capacity": RHINO_CAPACITY_T, "used": used, "free": free, "rig_t": RIG_FULL_T,
           "rigs_fit": free // RIG_FULL_T, "short": free < RIG_FULL_T, "limit": "rhino"}
    gm = _ground(evs, used)
    if gm is not None:
        r = gm.room()
        out.update({k: r[k] for k in ("ship_capacity", "ship_cargo", "ship_free_after", "room",
                                      "room_rigs", "limit", "short")})
        out["rig"] = gm.rig(time.time() if now is None else now)
    return out


def _ground(evs: Optional[List[Dict[str, Any]]], srv_used: int) -> Any:
    """The plugin's GroundMine fed with this game session's events (from the
    Loadout before the last Rhino launch), the Rhino's load as measured now."""
    if not evs:
        return None
    try:
        from .model import plugin
        mod = plugin().groundmine
    except Exception:
        return None
    if mod is None:
        return None
    launch = next((i for i in range(len(evs) - 1, -1, -1) if evs[i]["event"] == "LaunchSRV"), None)
    if launch is None:
        return None
    start = next((i for i in range(launch, -1, -1) if evs[i]["event"] == "Loadout"), launch)
    gm = mod.GroundMine().replay((e, parse_ts(e.get("timestamp"))) for e in evs[start:])
    gm.in_rhino, gm.srv_cargo = True, srv_used
    return gm


def ship_hold(cargo: Dict[str, Any], evs: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """The ship's hold from Cargo.json: (inventory, count) - out in the SRV
    (the file is the SRV's then) from the journal; count None when the
    inventory says it all."""
    vessel = (cargo or {}).get("Vessel", "Ship")
    if vessel == "SRV":
        si = _ship_inventory(evs)
        return (si[1], si[0]) if si is not None else ([], None)
    return (cargo or {}).get("Inventory") or [] if vessel == "Ship" else [], None


def _ship_inventory(evs: List[Dict[str, Any]]) -> Optional[Tuple[int, List[Dict[str, Any]]]]:
    """In the SRV Cargo.json is the SRV's: the ship's load from the journal -
    (count, inventory of the last ship Cargo event that listed one)."""
    last = next((e for e in reversed(evs) if e["event"] == "Cargo" and e.get("Vessel") == "Ship"), None)
    if last is None or last.get("Count") is None:
        return None
    inv = next((e.get("Inventory") for e in reversed(evs)
                if e["event"] == "Cargo" and e.get("Vessel") == "Ship" and e.get("Inventory")), None) or []
    return int(last["Count"]), list(inv)


def _vehicle_name(e: Dict[str, Any]) -> str:
    """'SRV Rhino', 'SRV Scarab', 'Nomad' ... from LaunchSRV / LaunchVessel."""
    return (e.get("SRVType_Localised") or e.get("VesselType_Localised")
            or e.get("SRVType") or e.get("VesselType") or "SRV")


_MEMO: Dict[str, Tuple[Any, Any]] = {}
_RUN_MEMO: Dict[Tuple[str, Any], Tuple[Any, Any]] = {}     # (what, the run's first time) -> (run, value)
_RUN_MEMO_MAX = 4000
_MEMO_LOCK = threading.Lock()


def _memo(name: str, events: List[Dict[str, Any]], build: Any) -> Any:
    """OP1 (5.1.0): one pass over the journal per name and journal state -
    MINING cut the sessions three times per answer, MINING LIVE (asked every
    few seconds) twice, each 0.05-0.1 s with the EDDiscovery archive on.
    Callers only read what comes back.
    22.12.2026: the state is the events themselves. archive.events() hands
    out a new list each time, so the list's address (the key until then)
    never held from one answer to the next. The events in it are the same
    objects, so comparing 109 000 of them takes under a millisecond."""
    with _MEMO_LOCK:
        hit = _MEMO.get(name)
    if hit is not None and hit[0] == events:
        return hit[1]
    kept = list(events)
    val = build(kept)
    with _MEMO_LOCK:
        _MEMO[name] = (kept, val)
    return val


def _settled(name: str, events: List[Dict[str, Any]], build: Any) -> Any:
    """5.6: as _memo, but the lines of the session that runs (fleet.DRIP) are
    no new state - for what is learnt from whole sessions."""
    from . import fieldodds
    sig = fieldodds.settled_sig(events)
    with _MEMO_LOCK:
        hit = _MEMO.get(name)
    if hit is not None and hit[0] == sig:
        return hit[1]
    val = build(events)
    with _MEMO_LOCK:
        _MEMO[name] = (sig, val)
    return val


def _per_run(name: str, run: List[Dict[str, Any]], build: Any) -> Any:
    """22.12.2026: ``build(run)`` once per mining run - a new event changes
    only the running session, the flown ones keep their value. Callers only
    read what comes back."""
    key = (name, run[0].get("timestamp"))
    with _MEMO_LOCK:
        hit = _RUN_MEMO.get(key)
    if hit is not None and hit[0] == run:
        return hit[1]
    val = build(run)
    with _MEMO_LOCK:
        if len(_RUN_MEMO) >= _RUN_MEMO_MAX:
            _RUN_MEMO.clear()
        _RUN_MEMO[key] = (run, val)
    return val


class _Cutter:
    """The cut into mining runs, carried on from one journal state to the
    next (5.6: while you mine every line cut all sessions again, 0.2 s apiece
    beside the game). ``feed`` takes the new events; ``runs`` hands out lists
    that never change afterwards."""

    def __init__(self) -> None:
        self.done: List[List[Dict[str, Any]]] = []
        self.cur: List[Dict[str, Any]] = []
        self.vehicle: Optional[str] = None
        self.late = False                      # docked after a run: the refinery still gives its last tonnes

    def _close(self) -> None:
        self.done.append(self.cur)
        self.cur = []

    def _docked(self) -> None:
        """Docking at a station or carrier ends a session."""
        self.vehicle = None
        if self.cur:
            self.cur[-1] = dict(self.cur[-1], _docked=True)
            self.late = not self.cur[-1].get("_vehicle")
            self._close()

    def _last_tonne(self, e: Dict[str, Any]) -> None:
        run = self.done[-1]                    # a new list: the old one was handed out
        self.done[-1] = run[:-1] + [{k: v for k, v in run[-1].items() if k != "_docked"}, dict(e, _docked=True)]

    def feed(self, e: Dict[str, Any]) -> None:
        """One event."""
        ev = e["event"]
        if self.late and ev == "MiningRefined" and not self.cur and not self.vehicle:
            self._last_tonne(e)
            return
        if ev in ("Undocked", "LaunchDrone", "ProspectedAsteroid", "FSDJump", "LoadGame"):
            self.late = False
        if ev in VEHICLE_OUT:
            self.vehicle = _vehicle_name(e)
        elif ev in VEHICLE_IN:
            self.vehicle = None
        elif (ev in EVENTS or ev in ("Docked", "EjectCargo")) and parse_ts(e.get("timestamp")):
            if ev == "Docked":
                self._docked()
            elif ev != "LaunchDrone" or (e.get("Type") or "").lower() in ("prospector", "collection"):
                self._mined(e)

    def _mined(self, e: Dict[str, Any]) -> None:
        if self.vehicle and e["event"] == "MiningRefined":
            e = dict(e, _vehicle=self.vehicle)
        last = self.cur[-1] if self.cur else None
        if last and (parse_ts(e["timestamp"]) - parse_ts(last["timestamp"]) > GAP_S
                     or bool(e.get("_vehicle")) != bool(last.get("_vehicle"))):
            self._close()
        self.cur.append(e)

    def runs(self) -> List[List[Dict[str, Any]]]:
        """The runs so far that refined or prospected something."""
        return [r for r in self.done + ([list(self.cur)] if self.cur else [])
                if any(e["event"] in ("MiningRefined", "ProspectedAsteroid") for e in r)]


def _cut_runs(events: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Mining events in runs without a break longer than GAP_S; only runs
    that refined or prospected something (repair, fuel or research limpets
    are no mining). Refining while out in a surface vehicle (the Rhino's
    mining tool) is ground mining (M2): such events carry `_vehicle`, and a
    change between ship and vehicle starts a new run. The refinery gives its
    last tonnes after docking (21.12.2026: 6 t, 22 s later): they belong to
    the run just flown, not to a new one."""
    c = _Cutter()
    for e in events:
        c.feed(e)
    return c.runs()


_CUT: Dict[str, Any] = {"seen": [], "cutter": None, "runs": []}
_CUT_LOCK = threading.Lock()


def _runs(events: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Mining runs of the commander's events: of a journal that only grew
    only the new events are cut, any other list from its start."""
    with _CUT_LOCK:
        seen = _CUT["seen"]
        n = len(seen)
        grew = _CUT["cutter"] is not None and len(events) >= n and events[:n] == seen
        if grew and len(events) == n:
            return _CUT["runs"]
        c = _CUT["cutter"] if grew else _Cutter()
        kept = list(events)
        _CUT["cutter"] = None                  # a broken event leaves nothing half cut
        for e in kept[n if grew else 0:]:
            c.feed(e)
        _CUT.update(seen=kept, cutter=c, runs=c.runs())
        return _CUT["runs"]


def session(events: List[Dict[str, Any]], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The newest mining session from the journal events, or None."""
    runs = _runs(events)
    return _summary(runs[-1], now) if runs else None


def sessions(events: List[Dict[str, Any]], now: Optional[float] = None) -> List[Dict[str, Any]]:
    """Every mining session from the journal events."""
    return [_summary(r, now) for r in _runs(events)]


def _summary(run: List[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Any]:
    """One mining run as MINING shows it; a flown one is summed up once
    (nothing in it moves with the clock), the caller gets its own copy."""
    now = time.time() if now is None else now
    end = parse_ts(run[-1]["timestamp"])
    if now - end <= GAP_S and not run[-1].get("_docked"):
        return _sum_up(run, now, True)
    return copy.deepcopy(_per_run("summary", run, lambda r: _sum_up(r, now, False)))


def _sum_up(run: List[Dict[str, Any]], now: float, active: bool) -> Dict[str, Any]:
    start, end = parse_ts(run[0]["timestamp"]), parse_ts(run[-1]["timestamp"])
    refined: Dict[str, Dict[str, Any]] = {}
    ticks: List[float] = []
    drones = {"prospector": 0, "collection": 0}
    asteroids: List[Dict[str, Any]] = []
    cracked = 0
    thrown: Dict[str, int] = {}               # EjectCargo in the run: ore by key, limpets as "drones"
    for e in run:
        ev = e["event"]
        if ev == "EjectCargo":
            k = type_key(e.get("Type"))
            thrown[k] = thrown.get(k, 0) + int(e.get("Count") or 0)
        elif ev == "MiningRefined":
            k = type_key(e.get("Type"))
            r = refined.setdefault(k, {"key": k, "name": e.get("Type_Localised") or k.capitalize(), "count": 0})
            r["count"] += 1
            ticks.append(parse_ts(e["timestamp"]))
        elif ev == "LaunchDrone":
            typ = (e.get("Type") or "").lower()
            drones[typ] += 1
        elif ev == "ProspectedAsteroid":
            asteroids.append(_asteroid(e))
        elif ev == "AsteroidCracked":
            cracked += 1
    hours = max(60.0, (now if active else end) - start) / 3600.0
    total = sum(r["count"] for r in refined.values())
    out_ref = sorted(refined.values(), key=lambda r: -r["count"])
    for r in out_ref:
        r["per_hour"] = round(r["count"] / hours, 1)
    main = out_ref[0]["key"] if out_ref else None
    tops: Dict[str, float] = {}               # the best share of each material
    for a in asteroids:
        for m in a["materials"]:
            tops[m["key"]] = max(tops.get(m["key"], 0.0), m["pct"])
    best = None
    if main and asteroids:
        def share(a):
            return max((m["pct"] for m in a["materials"] if m["key"] == main), default=0.0)
        b = max(asteroids, key=share)
        if share(b) > 0:
            best = dict(b, share=share(b))
    vehicles = sorted({e["_vehicle"] for e in run if e.get("_vehicle")})
    return {
        "kind": "ground" if vehicles else "space", "vehicle": vehicles[-1] if vehicles else None,
        "start": start, "end": end, "active": active, "minutes": round(hours * 60),
        "refined": out_ref, "total": total, "per_hour": round(total / hours, 1),
        "per_min": round(total / (hours * 60), 2), "main": main,
        "drones": drones, "cracked": cracked, "asteroids": len(asteroids),
        "motherlodes": sum(1 for a in asteroids if a["motherlode"]),
        "last": asteroids[-1] if asteroids else None, "best": best,
        "tritium": refined.get("tritium", {}).get("count", 0),
        "main_name": out_ref[0]["name"] if out_ref else None,
        "rocks": asteroids[-8:], "tops": tops,
        # 22.12.2026: every tonne of the rate's window - the last 40 capped the rate at 240 t/h
        "ticks": [t for t in ticks if now - t <= RATE_WINDOW_S][-400:] if active else ticks[-40:],
        # 21.12.2026 (user: full hold, no limpet left, nothing dumped): what stayed in the hold
        "kept": max(0, total - sum(n for k, n in thrown.items() if k != "drones")),
        "ejected": {k: n for k, n in thrown.items() if k != "drones"},
        "ejected_limpets": thrown.get("drones", 0),
    }


# limpet load: a launched limpet leaves the hold, so its tonne is free for
# ore again. With r limpets per refined tonne (your sessions), at any moment
# limpets left + ore = L - r T + T <= C: load L = r C and the hold ends full
# of ore. Plus a reserve - running dry with room left costs a trip, a few
# spare cost a few tonnes. (06.11.: 159 limpets, 126 used for 272 t, the
# hold ended at 305 of 322 t - the old split r C / (1 + r) would have run
# out at ~228 t.)
DEFAULT_RATIO = 0.4          # laser mining, until your own sessions say better
# ML1: collector limpets expire, but the journal writes no event for it. A
# launch wave (collection launches less than WAVE_GAP_S apart) keeps
# working as long as tonnes are refined before the next wave or the end of
# the session - "seen working up to", per limpet controller. Measured on the
# developer's journals, 17.11.2026 (mining multi-limpet controller 5A):
# median 108 s, 90 % 258 s, max 730 s (80 waves).
WAVE_GAP_S = 60.0
_GRADE = {"1": "E", "2": "D", "3": "C", "4": "B", "5": "A"}
# 21.12.2026 (user: "the advice is too high"; a full Type-11 hold took 149
# limpets, LIMPET LOAD said 175): on the last eight full-hold sessions a 10 %
# reserve left 15 limpets over on average, 5 % left 8 and three times fell
# short by at most 12 - the user chose 5 %.
# 21.12.2026 evening (user: "run 155 through"): a session with twice as rich
# rocks took 0.35 limpets per tonne after 0.57 and 0.52 - 92 limpets aboard
# when the hold was full. No load fits every time; the user's carrier is in
# the same system, so the balance now says how many to leave there or take
# from it (no dumping, user). A learnt hull loads the MEDIAN of its last
# SPREAD_WINDOW sessions, no reserve (0.49 x 322 = 157, the user's 155);
# until then the recent mean plus LIMPET_RESERVE.
LIMPET_RESERVE = 0.05
MIN_TONNES = 20              # sessions shorter than this tell nothing
# MO2 (5.1.0, user 24.11.: "still too many"): on the developer's journals
# (7 sessions, Type-11, 0.37-0.47 limpets per tonne, the last two 0.40 and
# 0.375) the plain mean 0.42 plus 10 % left ~40 limpets in a full hold. The
# advice now weights recent sessions more (half-life RECENT_HALF sessions,
# your technique improves), and once LEARN_SESSIONS sessions of the hull
# are in, the reserve was their spread (relative SD) - since 21.12.2026 a
# learnt hull takes the median and no reserve (above).
LEARN_SESSIONS = 5
RECENT_HALF = 3.0
# MO2b (5.1.0, user's test 24.11.: "spread ±59 %" on 38 Type-11 sessions):
# the plain SD took the whole EDD history and one 23 t / 55 limpet session
# (r 2.4). The spread is now the median deviation (x 1.4826, an SD for normal
# data) of the last SPREAD_WINDOW sessions: one odd session moves it little,
# old technique not at all.
SPREAD_WINDOW = 10


def controller_of(loadout: Optional[Dict[str, Any]]) -> Optional[str]:
    """The limpet controller that launches collectors (a collector or a
    multi-limpet controller), as its Loadout item - None without one."""
    for m in (loadout or {}).get("Modules") or []:
        it = (m.get("Item") or "").lower()
        if "dronecontrol_collection" in it or "multidronecontrol_mining" in it or "multidronecontrol_universal" in it:
            return it
    return None


def controller_label(item: Optional[str]) -> Optional[Dict[str, str]]:
    """{"kind": collector / mining multi / universal multi, "grade": "5A"}."""
    if not item:
        return None
    kind = "collector" if "collection" in item else "universal" if "universal" in item else "mining"
    size = item.split("_size")[-1].split("_")[0] if "_size" in item else "?"
    cls = item.split("_class")[-1][:1] if "_class" in item else "?"
    return {"kind": kind, "grade": size + _GRADE.get(cls, "?")}


def _waves(run: List[Dict[str, Any]]) -> Tuple[List[float], Optional[float]]:
    """Collector waves of one session: seconds from the wave's launch to the
    last tonne refined before the next wave or the end, and when the last
    wave was launched."""
    out: List[float] = []
    start = last_launch = last_refine = None
    for e in run:
        t = parse_ts(e.get("timestamp"))
        if t is None:
            continue
        if e["event"] == "LaunchDrone" and (e.get("Type") or "").lower() == "collection":
            if last_launch is None or t - last_launch > WAVE_GAP_S:
                if start is not None and last_refine is not None:
                    out.append(last_refine - start)
                start, last_refine = t, None
            last_launch = t
        elif e["event"] == "MiningRefined" and start is not None and not e.get("_vehicle"):
            last_refine = t
    if start is not None and last_refine is not None:
        out.append(last_refine - start)
    return out, start


def _spread(xs: List[float]) -> Optional[Dict[str, Any]]:
    """n, median, 90 % and max of durations in seconds."""
    if not xs:
        return None
    xs = sorted(xs)
    n = len(xs)
    med = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
    return {"n": n, "median_s": round(med), "p90_s": round(xs[min(n - 1, int(0.9 * n))]), "max_s": round(xs[-1])}


def collector_life(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    ML1: how long collector waves were seen working, per limpet controller
    (the Loadout before each session) - {item: {n, median_s, p90_s, max_s,
    label}}. Only what was seen: the journal writes no expiry, so neither
    when a wave died nor how long it would have worked on is known.
    """
    out = {}
    for c, xs in collector_waves(events).items():
        s = _spread(xs)
        if s:
            out[c] = dict(s, label=controller_label(c))
    return out


def collector_waves(events: List[Dict[str, Any]]) -> Dict[str, List[float]]:
    """ML1: the collector waves per controller (cached per journal state)."""
    return _memo("waves", events, _collector_waves)


_MARKS: Dict[int, Tuple[Dict[str, Any], Optional[str]]] = {}      # id(Loadout) -> (it, its limpet controller)


def _controller_marks(events: List[Dict[str, Any]]) -> List[Tuple[float, Optional[str]]]:
    """(time, limpet controller) of every Loadout; each one is read once."""
    out: List[Tuple[float, Optional[str]]] = []
    for e in [x for x in events if x.get("event") == "Loadout"]:
        hit = _MARKS.get(id(e))
        if hit is None or hit[0] is not e:
            if len(_MARKS) >= _RUN_MEMO_MAX:
                _MARKS.clear()
            hit = _MARKS[id(e)] = (e, controller_of(e))
        t = parse_ts(e.get("timestamp"))
        if t is not None:
            out.append((t, hit[1]))
    return out


def _collector_waves(events: List[Dict[str, Any]]) -> Dict[str, List[float]]:
    """ML1: the seconds each collector wave was seen working, per limpet
    controller, in the order they flew (also for the reality check)."""
    marks = _controller_marks(events)
    by: Dict[str, List[float]] = {}
    for run in _runs(events):
        t0 = parse_ts(run[0].get("timestamp")) or 0.0
        c = next((c for t, c in reversed(marks) if t <= t0), None)
        if c:
            by.setdefault(c, []).extend(_per_run("waves", run, _waves)[0])
    return by


def limpet_load(cargo: int, ratio: float, reserve: float = LIMPET_RESERVE) -> Dict[str, int]:
    """Limpets to take for a cargo hold at this limpets-per-tonne ratio, with a
    reserve, and the room left for ore."""
    if not cargo:
        return {"limpets": 0, "ore": 0}
    n = max(0, min(cargo, int(math.ceil(ratio * cargo * (1.0 + reserve)))))
    spare = int(math.ceil(ratio * cargo * reserve))           # left over at the end
    return {"limpets": n, "ore": max(0, cargo - min(n, spare))}


def room_for(free: int, ratio: float) -> int:
    """Tonnes of ore that still fit: each tonne refined also frees r tonnes
    of limpets."""
    return int(free / (1.0 - ratio)) if ratio < 1 else free


def _ratio_learning(lst: List[Dict[str, Any]]) -> Dict[str, Any]:
    """MO2: the recent ratio (recency-weighted, tonne-weighted), the spread of
    the sessions, the reserve it gives and whether the hull is learnt."""
    lst = sorted(lst, key=lambda r: r.get("start") or 0)
    n = len(lst)
    w = [0.5 ** ((n - 1 - i) / RECENT_HALF) for i in range(n)]
    lim = sum(wi * (r["drones"]["prospector"] + r["drones"]["collection"]) for wi, r in zip(w, lst))
    ton = sum(wi * _kept(r) for wi, r in zip(w, lst))
    rs = [(r["drones"]["prospector"] + r["drones"]["collection"]) / _kept(r) for r in lst if _kept(r)]
    rs = rs[-SPREAD_WINDOW:]
    spread = None
    if len(rs) >= 3:
        med = _median(rs)
        spread = round(1.4826 * _median([abs(x - med) for x in rs]) / med, 3) if med else None
    learnt = n >= LEARN_SESSIONS
    return {"recent": round(lim / ton, 3) if ton else None, "spread": spread, "spread_of": len(rs),
            "median": round(_median(rs), 3) if rs else None,
            "reserve": 0.0 if learnt else LIMPET_RESERVE, "learnt": learnt, "need": max(0, LEARN_SESSIONS - n)}


def _median(xs: List[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _kept(run: Dict[str, Any]) -> int:
    """The tonnes a session left in the hold: refined less the ore thrown
    out (older summaries without it: all refined)."""
    return run.get("kept", run["total"])


def limpet_ratio(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Limpets launched per tonne kept in the hold over your sessions,
    overall and per hull type, with what it rests on. 21.12.2026 (user: the
    hold full, no limpet left, nothing dumped): the tonnes are those that
    stayed - limpets that collected ore thrown out again count as cost,
    limpets thrown out are not launched and count as nothing."""
    use = [r for r in runs if r["total"] >= MIN_TONNES and _kept(r) and r.get("kind") != "ground"
           and (r["drones"]["prospector"] + r["drones"]["collection"])]

    def agg(lst):
        lim = sum(r["drones"]["prospector"] + r["drones"]["collection"] for r in lst)
        t = sum(_kept(r) for r in lst)
        rocks = sum(r["asteroids"] for r in lst)
        return {"ratio": round(lim / t, 3) if t else None, "sessions": len(lst), "tonnes": t, "limpets": lim,
                "collectors": sum(r["drones"]["collection"] for r in lst),
                **_ratio_learning(lst),
                "per_rock_prospector": round(sum(r["drones"]["prospector"] for r in lst) / rocks, 2) if rocks else None,
                "per_rock_collector": round(sum(r["drones"]["collection"] for r in lst) / rocks, 2) if rocks else None,
                "tonnes_per_rock": round(t / rocks, 1) if rocks else None}
    out = {"all": agg(use) if use else None, "by_type": {}}
    for typ in sorted({r.get("ship_type") for r in use if r.get("ship_type")}):
        out["by_type"][typ] = agg([r for r in use if r.get("ship_type") == typ])
    return out


# ---------------------------------------------------------------- live status
RATE_WINDOW_S = 600


def _share(rock: Optional[Dict[str, Any]], key: Optional[str]) -> float:
    if not rock or not key:
        return 0.0
    return max((m["pct"] for m in rock["materials"] if m["key"] == key), default=0.0)


def _target_material(live: Dict[str, Any]) -> Optional[str]:
    """'Tritium Hotspot' (Status.json destination in a ring) -> 'tritium'."""
    dest = ((live.get("status") or {}).get("destination") or {})
    name = dest.get("name") or ""
    if "hotspot" not in name.lower():
        return None
    raw = name
    if "#type=" in raw:                     # $SAA_RingHotspot:#type=$Tritium_name;;
        raw = raw.split("#type=", 1)[1]
    return type_key(raw.replace("Hotspot", "").replace("hotspot", "").strip()) or None


# F9 (5.4): what /api/mining/live learns from your earlier sessions - None,
# with {"archive": "loading"}, until the journal archive is loaded
LIVE_ARCHIVE_PARTS = ("ratio", "advice", "room_t", "limpets_for_t", "full_in_min", "collectors", "odds",
                      "balance", "pending_t", "junk", "session_ratio", "calib")


def build_live(archive: Any, live: Dict[str, Any], journal_dir: Optional[str],
               now: Optional[float] = None, db: Any = None, loading: bool = False) -> Dict[str, Any]:
    """What the miner needs right now: the hold (limpets / goods / free), the
    refining rate, the target hotspot, the last prospector reports - and how
    far cargo space and limpets will go.

    loading (F9, 5.4): the archive is still read - no forced read of the
    journals (it would wait for the start-up scan), the parts learnt from
    earlier sessions (LIVE_ARCHIVE_PARTS) None and ``"archive": "loading"``."""
    now = time.time() if now is None else now
    if not loading:
        _refresh_now(archive)
    evs = archive.events()
    runs = _runs(evs)
    s = _summary(runs[-1], now) if runs else None
    lo = next((e for e in reversed(evs) if e["event"] == "Loadout"), None) or {}
    cargo = {}
    if journal_dir:
        from .shipview import _read_json
        cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) or {}
    inv, ship_count = ship_hold(cargo, evs)     # 4.12: out in the SRV - the ship's from the journal
    limpets = sum(c.get("Count") or 0 for c in inv if (c.get("Name") or "").lower() == "drones")
    goods = sorted(({"key": type_key(c.get("Name")),
                     "name": c.get("Name_Localised") or (c.get("Name") or "").capitalize(),
                     "count": c.get("Count") or 0} for c in inv if (c.get("Name") or "").lower() != "drones"),
                   key=lambda g: -g["count"])
    cap = int(lo.get("CargoCapacity") or 0)
    used = limpets + sum(g["count"] for g in goods)
    if ship_count is not None and ship_count > used:   # inventory older than the count
        goods.append({"key": "cargo", "name": "Cargo", "count": ship_count - used})
        used = ship_count
    out: Dict[str, Any] = {"generated": now, "ship": lo.get("ShipName") or lo.get("Ship"), "capacity": cap,
                           "limpets": limpets, "goods": goods, "used": used,
                           "free": max(0, cap - used) if cap else None,
                           "target": _target_material(live),
                           "target_name": (((live.get("status") or {}).get("destination") or {}).get("name"))}
    rh = rhino_hold(live, cargo, evs=evs, now=now)
    if rh:
        out["rhino"] = rh
    if db is not None and not loading:
        out["odds"] = _live_odds(_shared_events(archive), db, live, out["target"] or (s and s["main"]))
    if s:
        recent = [t for t in s["ticks"] if now - t <= RATE_WINDOW_S]
        out["active"] = s["active"]
        out["ticks"] = [round(now - t) for t in recent]          # seconds ago
        # as the overlay's (miningstat.rate_h): early in a session its own minutes, not the full ten
        out["rate_h"] = round(len(recent) * 3600.0 / min(RATE_WINDOW_S, max(120.0, now - s["start"]))) if recent else 0
        key = _followed(live, s)
        best = s["tops"].get(key or "", 0.0)
        judge = _overlay("rock_verdict")
        usual = None if loading else _usual(evs, lo, key)
        rocks = []
        for i, r in enumerate(reversed(s["rocks"][-6:])):
            sh = _share(r, key)
            verdict = judge(sh, best, s["asteroids"] - 1 - i, usual) if judge and key else None
            rocks.append(dict(r, share=sh, verdict=verdict, ago=round(now - (r["t"] or now))))
        out["rocks"] = rocks
        out["key"] = key
        out["best_share"] = best
        out["session"] = {k: s[k] for k in ("start", "total", "per_hour", "minutes", "drones", "asteroids")}
    if loading:
        out.update({k: None for k in LIVE_ARCHIVE_PARTS}, archive="loading")
        return out
    # how far cargo space and limpets go (limpets per kept tonne from your sessions)
    out["collectors"] = _collectors_now(evs, runs, lo, s, now)
    hist = sessions(evs, now)
    _limpet_reach(out, evs, lo, cap, limpets, now, hist,
                  runs[-1] if s and s["active"] else [], (out["collectors"] or {}).get("life"))
    out["junk"] = _junk(hist[:-1] if s else hist, s)
    fl = _field_for(evs, lo, live, cap, out.get("key") or out.get("target") or "tritium", db)
    if fl:                                              # the bar's mark: the same plan as LIMPET LOAD
        out["advice"] = limpet_load(cap, fl["ratio"], 0.0)
    return out


def _refresh_now(archive: Any) -> None:
    """Read the journals now - mining events are seconds apart. F11 (5.4):
    only the journal the game writes to (Archive.refresh_newest), not a
    forced rescan of every journal on every poll; a stand-in archive
    without it is refreshed as before."""
    newest = getattr(archive, "refresh_newest", None)
    if newest is not None:
        newest()
        return
    try:
        archive.refresh(force=True)
    except TypeError:
        archive.refresh()


def _limpet_reach(out: Dict[str, Any], evs: List[Dict[str, Any]], lo: Dict[str, Any], cap: int, limpets: int,
                  now: float, hist: List[Dict[str, Any]], run: List[Dict[str, Any]],
                  life: Optional[Dict[str, Any]]) -> None:
    """How far cargo space and limpets go: the limpets per refined tonne
    from your sessions (of this ship type, else all), the advised load, the
    room and when the hold is full at this rate. 21.12.2026 (user: the advice
    is too high): the hold bar's mark took every hull's plain ratio (a
    Panther's 0.7 in a Type-11's advice: 186 limpets where LIMPET LOAD said
    175) - now it is the same plan, _plan_basis. And the balance: the limpets
    over (+) or short (-) of a hold that ends full with none left, the ore
    the collectors out now still bring counted in (limpet_balance)."""
    _session_ships(hist, evs)          # 21.12.2026: the hull's own sessions, as in LIMPET LOAD
    ratio, reserve, _own, basis = _plan_basis(limpet_ratio(hist), (lo.get("Ship") or "").lower())
    out["ratio"] = ratio
    if cap:
        out["advice"] = limpet_load(cap, ratio, reserve)
    # 21.12.2026 evening: rich or poor rocks change the rate. The calibration (minecal: yield by
    # prospector share, habit, per ship + tool) predicts it from the first rock prospected; the
    # session's own tonnes are drawn to that prediction, so the balance shows from the first rock.
    pred, cal = _predicted(evs, lo, run, out.get("key") or out.get("target") or "tritium")
    live_r, rocks = session_ratio(run, pred["ratio"] if pred else ratio)
    ready = rocks >= BALANCE_ROCKS or pred is not None
    out["session_ratio"] = round(live_r, 3) if ready else None
    out["calib"] = _calib_line(cal, pred)
    use_r = live_r if ready else ratio
    if out.get("free") is not None:
        out["limpets_for_t"] = int(limpets / use_r) if use_r else None
        out["room_t"] = min(room_for(out["free"], use_r), out["free"] + limpets)      # every limpet out: no more room
        until = _overlay("until")
        what, mins = until(out["room_t"], out["limpets_for_t"], out.get("rate_h") or 0) if until else (None, None)
        if what:
            out["full_in_min" if what == "full" else "limpets_out_min"] = mins
        tpc = (basis["tonnes"] / basis["collectors"]) if basis and basis.get("collectors") else T_PER_COLLECTOR
        pending = pending_ore(run, now, tpc, (life or {}).get("median_s") or COLLECTOR_WORK_S)
        out["pending_t"] = round(pending, 1)
        # only while mining: docked, loading more limpets takes room too - LIMPET LOAD says how many
        out["balance"] = None
        if run:
            out["balance"] = {"state": "learning", "rocks": rocks, "need": BALANCE_ROCKS}
            if ready:
                out["balance"] = limpet_balance(limpets, out["free"], live_r, pending, cap, rock_mix(run))
                _beyond(out["balance"], cal, pred, limpets, max(0.0, out["free"] - pending))


# 21.12.2026 (user): the goal is a hold that ends full of ore, no limpet left
# and nothing thrown out. Per session the limpets a tonne takes still varies
# about +-15 % (0.38-0.53 on a Type-11), +-25 limpets on 322 t - no load
# fits every time, but steering does: the balance says, while you mine, how
# many limpets are over or short of that end. With L limpets aboard, F t free
# and r limpets per kept tonne, launching x limpets frees x t and brings x/r t:
# the hold is full when F + x = x/r, x = F r / (1 - r); over = L - x.
# Collectors out now still bring ore (the refinery's bins too - the game
# writes nothing of them): PENDING, their tonnes by how much of a wave's
# working time is left. A wave works ~COLLECTOR_WORK_S (ML1 median, 17.11.)
# until the controller's own waves say better; T_PER_COLLECTOR (6.0 t per
# rock / 1.86 collectors) until your sessions say better.
COLLECTOR_WORK_S = 108.0
T_PER_COLLECTOR = 3.0
RATIO_CAP = 0.95                 # above this a limpet hardly frees room - no endless x
# 21.12.2026 evening: the balance takes this session's limpets per kept tonne over its finished
# rocks (up to the last prospector), drawn to the plan as if PRIOR_T tonnes had gone at it, and
# shows only from BALANCE_ROCKS finished rocks (the first rock alone read "139 short" for a
# session that ended 92 over). While mining you do not fly back to the carrier (user, 21.12.2026
# evening) - the lever is collectors per rock: to use L limpets on the F t still free, a tonne
# may take r* = L / (F + L). Prospectors take p per tonne (you keep prospecting as you do), the
# collectors the rest: at c per rock you mine, the target is c* = c (r* - p) / (r - p).
# 22.12.2026: 160 t instead of 40 (see miningstat.PRIOR_T: replayed on 44 own sessions).
PRIOR_T = 160
BALANCE_ROCKS = 3


_CAL: Dict[str, Any] = {"key": None, "rocks": [], "by_mat": {}}
_CAL_LOCK = threading.Lock()


def _calibration(evs: List[Dict[str, Any]], mat: str) -> Dict[str, Any]:
    """The mining calibration per setup (the plugin's minecal) for one
    material, learnt up to the last docking - cached until the next one."""
    mc = _optional("minecal")
    if mc is None:
        return {}
    last = next((i for i in range(len(evs) - 1, -1, -1) if evs[i]["event"] == "Docked"), -1)
    key = (evs[0].get("timestamp") if evs else None, last)
    with _CAL_LOCK:
        if _CAL["key"] != key:
            _CAL.update(key=key, rocks=mc.rocks(evs[:last + 1]), by_mat={})
        if mat not in _CAL["by_mat"]:
            _CAL["by_mat"][mat] = mc.learn(_CAL["rocks"], mat)
        return _CAL["by_mat"][mat]


def _ring_at(evs: List[Dict[str, Any]]) -> Optional[str]:
    """The ring of the last drop (or relog) in the journal, None elsewhere."""
    e = next((x for x in reversed(evs) if x["event"] in ("SupercruiseExit", "Location", "FSDJump")), None) or {}
    return e.get("Body") if e.get("BodyType") == "PlanetaryRing" else None


def _followed(live: Dict[str, Any], s: Optional[Dict[str, Any]]) -> Optional[str]:
    """The material to plan for, as in the overlay (miningstat.key): the
    hotspot targeted, else the session's most refined, else the richest of
    the last rock."""
    key = _target_material(live) or (s or {}).get("main")
    if key or not s or not s.get("rocks"):
        return key
    mats = s["rocks"][-1].get("materials") or []
    return max(mats, key=lambda m: m.get("pct") or 0)["key"] if mats else None


def _predicted(evs: List[Dict[str, Any]], lo: Dict[str, Any], run: List[Dict[str, Any]],
               mat: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """This session's limpets per tonne as the prospector's shares predict
    them (None before the first rock with the material), and the setup's
    calibration."""
    mc = _optional("minecal")
    setup = mc.setup_of(lo) if mc else None
    if not setup:
        return None, None
    cal = _calibration(evs, mat).get(setup)
    ring = _ring_at(evs)
    pred = mc.session(cal, [dict(r, ring=ring) for r in mc.rocks(run)], mat) if run else None
    return (pred if pred and pred.get("ratio") else None), cal


def _overlay(name: str) -> Any:
    """A rule the overlay's mining block uses too (miningstat), so that both say the same; None without it."""
    return getattr(_optional("miningstat"), name, None)


def _usual(evs: List[Dict[str, Any]], lo: Dict[str, Any], mat: Optional[str]) -> Optional[float]:
    """A good rock's share as you know it with this ship and tool (minecal.usual_share)."""
    mc = _optional("minecal")
    setup = mc.setup_of(lo) if mc else None
    if not setup or not mat:
        return None
    return mc.usual_share(_calibration(evs, mat).get(setup), _ring_at(evs))


def _calib_line(cal: Optional[Dict[str, Any]], pred: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the prediction rests on, for the balance's title."""
    if not pred:
        return None
    return {"ratio": round(pred["ratio"], 3), "t_rock": pred["tonnes"], "mined": pred["mined"],
            "learnt": bool(cal and cal.get("learnt")), "rocks": (cal or {}).get("mined", 0),
            "setup": (cal or {}).get("setup")}


def _beyond(b: Optional[Dict[str, Any]], cal: Optional[Dict[str, Any]], pred: Optional[Dict[str, Any]],
            limpets: int, free: float) -> None:
    """More collectors per rock than you ever sent (your 90 %) still leave
    limpets: say how many fewer to load next time instead of a target no
    one flies. With c90 collectors a tonne takes r = (p + c90) / t; the hold
    is full after x = F r / (1 - r) more limpets - the rest is too many."""
    c90 = (cal or {}).get("col90")
    if not b or b.get("state") != "over" or not c90 or not pred or b.get("per_rock") is None:
        return
    if b["per_rock"] <= c90:
        return
    r = min(RATIO_CAP, (pred["pros"] + c90) / pred["tonnes"]) if pred["tonnes"] else None
    if r is None:
        return
    b["cap"] = round(c90, 1)
    b["fewer"] = max(0, int(round(limpets - free * r / (1.0 - r))))


def session_ratio(run: List[Dict[str, Any]], prior: float) -> Tuple[float, int]:
    """This run's limpets per kept tonne over its finished rocks (each
    prospector closes the rock before), drawn to `prior`, and how many rocks
    are finished."""
    used = kept = 0
    done = (0, 0)
    pros = 0
    for e in run:
        ev = e["event"]
        if ev == "LaunchDrone" and (e.get("Type") or "").lower() in ("prospector", "collection"):
            if (e.get("Type") or "").lower() == "prospector":
                done = (used, kept)
                pros += 1
            used += 1
        elif ev == "MiningRefined":
            kept += 1
        elif ev == "EjectCargo" and type_key(e.get("Type")) != "drones":
            kept -= int(e.get("Count") or 0)
    u, t = done
    return (u + prior * PRIOR_T) / (max(0, t) + PRIOR_T), max(0, pros - 1)


def rock_mix(run: List[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    """Over the finished rocks of this run (up to the last prospector): the
    collectors per rock you sent collectors to ("c") and the prospectors per
    kept tonne ("p"); None before a rock with collectors is finished."""
    cols = pros = kept = mined = 0
    rock_cols = 0
    done = None
    for e in run:
        ev = e["event"]
        kind = (e.get("Type") or "").lower() if ev == "LaunchDrone" else ""
        if kind == "prospector":
            mined += 1 if rock_cols else 0
            if mined and kept > 0:
                done = {"c": cols / mined, "p": pros / kept}
            pros += 1
            rock_cols = 0
        elif kind == "collection" and pros:
            cols += 1
            rock_cols += 1
        elif ev == "MiningRefined":
            kept += 1
        elif ev == "EjectCargo" and type_key(e.get("Type")) != "drones":
            kept -= int(e.get("Count") or 0)
    return done


def pending_ore(run: List[Dict[str, Any]], now: float, t_per_collector: float, work_s: float) -> float:
    """Tonnes the collectors launched in this run are still to bring: each
    t_per_collector, by the share of work_s it still has."""
    out = 0.0
    for e in run:
        if e["event"] == "LaunchDrone" and (e.get("Type") or "").lower() == "collection":
            age = now - (parse_ts(e.get("timestamp")) or now)
            if 0 <= age < work_s:
                out += t_per_collector * (1.0 - age / work_s)
    return out


def limpet_balance(limpets: int, free: Optional[int], ratio: float, pending_t: float = 0.0,
                   capacity: int = 0, mix: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    """The limpets over (n > 0) or short (n < 0) of a hold that ends full with
    none left, and what to do: 'full' (no room, limpets aboard - launch them,
    the refinery fills the room), 'ok' (within tol), 'over' (more collectors
    per rock), 'short' (good rocks only, fewer). With the session's rock_mix
    also the collectors per rock it takes (`per_rock`) and so far (`now`)."""
    if free is None or not ratio:
        return None
    r = min(ratio, RATIO_CAP)
    need = max(0.0, free - pending_t) * r / (1.0 - r)
    n = int(round(limpets - need))
    tol = max(2, int(round(0.01 * capacity)))
    if free == 0 and limpets:
        state = "full"
    elif abs(n) <= tol:
        state = "ok"
    else:
        state = "over" if n > 0 else "short"
    out = {"n": n, "state": state, "tol": tol, "per_rock": None, "now": None}
    room = max(0.0, free - pending_t) + limpets
    if mix and room > 0 and r - mix["p"] > 0.01:
        target = mix["c"] * (limpets / room - mix["p"]) / (r - mix["p"])
        out["per_rock"], out["now"] = round(max(0.0, target), 1), round(mix["c"], 1)
    return out


def _junk(hist: List[Dict[str, Any]], s: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Materials of the running session that you threw out in a mining session
    before (or in this one): purge their refinery bin instead - refined, a
    tonne took a limpet's worth of room and is dumped again (21.12.2026: 17 t
    Bromellite ejected from a tritium hold)."""
    if not s or not s.get("active"):
        return []
    thrown = {k for h in hist for k in (h.get("ejected") or {})} | set(s.get("ejected") or {})
    main = s.get("main")
    return [{"key": r["key"], "name": r["name"], "refined": r["count"]}
            for r in s["refined"] if r["key"] in thrown and r["key"] != main]


def _collectors_now(evs: List[Dict[str, Any]], runs: List[List[Dict[str, Any]]], lo: Dict[str, Any],
                    s: Optional[Dict[str, Any]], now: float) -> Optional[Dict[str, Any]]:
    """ML1 live: the current controller's waves seen so far, and when the
    last wave of the running session went out."""
    c = controller_of(lo)
    if not c:
        return None
    life = collector_life(evs).get(c)
    last = _waves(runs[-1])[1] if runs and s and s.get("active") else None
    return {"life": life, "label": controller_label(c),
            "last_wave_ago": round(now - last) if last is not None else None}


def _shared_events(archive: Any) -> List[Dict[str, Any]]:
    """SP2: every commander's events - what a ring yields is shared knowledge
    (as BEST HOTSPOTS), and the plugin's overlay counts the same fields."""
    from .fleet import ALL_COMMANDERS
    try:
        return archive.events(ALL_COMMANDERS)
    except TypeError:                                   # an archive without commanders
        return archive.events()


def _field_odds(evs: List[Dict[str, Any]], db: Any, hotspots: List[Dict[str, Any]]) -> Dict[str, Any]:
    """MP4: the chance of a good field for each hotspot shown, and what the
    model rests on."""
    from . import fieldodds
    try:
        m, rf, smp = fieldodds.model(evs, db)
    except Exception:
        return {"fields": 0, "min": fieldodds.MIN_FIELDS}
    for h in hotspots:
        h["odds"] = fieldodds.odds_for(m, rf, h["ring"], h["key"])
    return {"fields": m.fields, "good": m.n[1], "min": fieldodds.MIN_FIELDS, "thin": fieldodds.THIN_FIELDS}


def _live_ring(db: Any, live: Dict[str, Any]) -> Optional[str]:
    """The ring ahead: the destination (a hotspot is a ring's body), else
    the ring the ship is at."""
    st = live.get("status") or {}
    dest = st.get("destination") or {}
    if dest.get("system") is not None and dest.get("body") is not None:
        try:
            rows = db.query("SELECT body_name FROM hotspots WHERE sys_id64 = ? AND body_id = ? LIMIT 1",
                            (dest["system"], dest["body"]))
            if rows and rows[0]["body_name"]:
                return rows[0]["body_name"]
        except Exception:
            pass
    name = st.get("body_name") or ""
    return name if name.endswith(("Ring", "Belt")) else None


def _live_odds(evs: List[Dict[str, Any]], db: Any, live: Dict[str, Any],
               key: Optional[str]) -> Optional[Dict[str, Any]]:
    """MP4 on the approach: the chance for the ring ahead and its material."""
    from . import fieldodds
    ring = _live_ring(db, live)
    if not ring or not key:
        return None
    try:
        m, rf, _smp = fieldodds.model(evs, db)
    except Exception:
        return None
    o = fieldodds.odds_for(m, rf, ring, key)
    return dict(o, ring=ring) if o else None


def _ly(a, b) -> Optional[float]:
    if not a or not b or None in a or None in b:
        return None
    return math.dist(a, b)


def hotspots_near(db: Any, pos, limit: int = 60) -> List[Dict[str, Any]]:
    """Ring hotspots from the plugin database, nearest first."""
    if db is None:
        return []
    rows = db.query("SELECT h.material, h.label, h.count, h.body_name, h.ring_class, s.name AS system, "
                    "s.id64, s.x, s.y, s.z FROM hotspots h JOIN systems s ON s.id64 = h.sys_id64")
    out = []
    for r in rows:
        ly = _ly(pos, (r["x"], r["y"], r["z"])) if r["x"] is not None else None
        out.append({"key": type_key(r["material"]), "material": r["label"] or r["material"], "count": r["count"],
                    "ring": r["body_name"], "system": r["system"], "id": r["id64"],
                    "ly": round(ly, 1) if ly is not None else None})
    out.sort(key=lambda h: (h["ly"] is None, h["ly"] or 0, -h["count"]))
    return out[:limit] if limit else out


def build_mining(archive: Any, db: Any, live: Dict[str, Any], journal_dir: Optional[str],
                 now: Optional[float] = None, capi_path: Optional[str] = None) -> Dict[str, Any]:
    """The MINING view: the session, history, the hold, limpets, rings and what
    they paid."""
    now = time.time() if now is None else now
    evs = archive.events()
    hist = sessions(evs, now)
    _session_ships(hist, evs)
    out: Dict[str, Any] = {"generated": now, "session": hist[-1] if hist else None,
                           "sessions": list(reversed(hist[-30:]))}
    # ---------------------------------------------------------- tritium -> carrier
    car = archive.carrier()
    month = now - 30 * 86400
    to_carrier, deposited = _tritium_moved(evs, month)
    trit: Dict[str, Any] = {"to_carrier": to_carrier, "deposited": deposited}
    cargo = {}
    if journal_dir:
        from .shipview import _read_json
        cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) or {}
    inv, _count = ship_hold(cargo, evs)
    trit["ship"] = sum(c.get("Count") or 0 for c in inv if (c.get("Name") or "").lower() == "tritium")
    out["limpets"] = sum(c.get("Count") or 0 for c in inv if (c.get("Name") or "").lower() == "drones")
    out["cargo_used"] = sum(c.get("Count") or 0 for c in inv)
    if car:
        _tritium_carrier(trit, car, out["session"], capi_path, now)
    out["tritium"] = trit
    # ---------------------------------------------------------- goods: mined, sold, against upkeep
    goods = _mined_goods(evs, car, month, to_carrier)
    out["goods"] = sorted(goods.values(), key=lambda g: (-g["refined"]))
    out["methods"] = miningmethods.compare(hist, out["goods"])        # MP2: laser - core - ground
    from . import fieldrating
    out["fields"] = _settled("fields", evs, fieldrating.rate_fields)      # MP3: purity, prospectors, by-catch
    rev30 = sum(g["revenue_30d"] for g in goods.values())
    from . import capi
    fup = (capi.load(capi_path, now) or {}).get("upkeep") or {}
    upkeep = fup.get("per_week") or ((car or {}).get("upkeep") or {}).get("per_week")
    out["income"] = {"revenue_30d": rev30, "per_week": round(rev30 / 30 * 7),
                     "upkeep_per_week": upkeep,
                     "covers_pct": round(100.0 * (rev30 / 30 * 7) / upkeep) if upkeep else None}
    # ---------------------------------------------------------- where: hotspots near you
    pos = (live.get("system") or {}).get("pos")
    out["hotspots"] = hotspots_near(db, pos)
    out["from"] = (live.get("system") or {}).get("name")
    out["field_odds"] = _field_odds(_shared_events(archive), db, out["hotspots"])   # MP4: good field before mining?
    # L3: the nearby hotspots ranked by what YOU mined there per hour - in
    # that ring, else in rings of its class, else in any ring
    try:
        out["hotspot_rank"] = _hotspot_rank(archive, db, out["hotspots"])
    except Exception:
        out["hotspot_rank"] = []
    out["ships"] = _mining_ships(archive)
    # ---------------------------------------------------------- limpet load per mining ship
    rat = limpet_ratio(hist)
    out["limpet_plan"] = {"ratio": rat, "default": DEFAULT_RATIO, "reserve": LIMPET_RESERVE,
                          "learn_sessions": LEARN_SESSIONS, "window": SPREAD_WINDOW,
                          "ships": _limpet_plans(rat, out["ships"], out["limpets"],
                                                 max(0, out["cargo_used"] - out["limpets"])),
                          "collector_life": list(collector_life(evs).values())}
    cur = next((p for p in out["limpet_plan"]["ships"] if p["current"]), None)
    if cur:
        lo = next((e for e in reversed(evs) if e["event"] == "Loadout"), None) or {}
        mat = _followed(live, hist[-1] if hist else None) or "tritium"      # as the hold bar's mark
        _with_field(cur, _field_for(evs, lo, live, int(cur["cargo"] or 0), mat, db),
                    max(0, out["cargo_used"] - out["limpets"]), out["limpets"])
    return out


def _session_ships(hist: List[Dict[str, Any]], evs: List[Dict[str, Any]]) -> None:
    """The ship each session was flown in (last Loadout before it began)."""
    loads = [(parse_ts(e.get("timestamp")) or 0, e) for e in evs if e["event"] == "Loadout"]
    for s in hist:
        lo = None
        for t, e in loads:
            if t > s["start"]:
                break
            lo = e
        if lo:
            s["ship_type"] = (lo.get("Ship") or "").lower()
            s["ship_name"] = lo.get("ShipName")
            s["tools"] = miningmethods.tools(lo)           # MP2: lasers, abrasion, seismic, sub-surface


def _tritium_moved(evs: List[Dict[str, Any]], month: float) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Tritium moved to a carrier (cargo transfers) and deposited into its tank."""
    to_carrier = {"30d": 0, "all": 0}
    deposited = {"30d": 0, "all": 0}
    for e in evs:
        ts = parse_ts(e.get("timestamp")) or 0
        if e["event"] == "CargoTransfer":
            for t in e.get("Transfers") or []:
                if (t.get("Type") or "").lower() == "tritium" and t.get("Direction") == "tocarrier":
                    to_carrier["all"] += t.get("Count") or 0
                    if ts >= month:
                        to_carrier["30d"] += t.get("Count") or 0
        elif e["event"] == "CarrierDepositFuel":
            deposited["all"] += e.get("Amount") or 0
            if ts >= month:
                deposited["30d"] += e.get("Amount") or 0
    return to_carrier, deposited


def _tritium_carrier(trit: Dict[str, Any], car: Dict[str, Any], s: Optional[Dict[str, Any]],
                     capi_path: Optional[str], now: float) -> None:
    """The carrier's tank, hold and range, and what the session mined in jumps."""
    from . import fleet as fl
    tank, load = int(car["fuel"] or 0), car["load"] or 0
    model = (car.get("tritium_model") or {}).get("model")     # learnt from your jumps
    per = fl.tritium_for_jump(fl.CARRIER_MAX_JUMP, load, tank, model) or 1
    from .shipview import hold_tritium
    hold = hold_tritium(capi_path, now)
    if hold:
        trit["hold"] = hold
        if hold["t"]:
            trit["with_hold"] = fl.carrier_range(tank + hold["t"], max(0, load - hold["t"]), model=model)
    trit.update({"tank": tank, "tank_max": fl.CARRIER_TANK, "to_full": max(0, fl.CARRIER_TANK - tank),
                 "per_jump": per, "range": fl.carrier_range(tank, load, model=model),
                 "with_ship": fl.carrier_range(min(fl.CARRIER_TANK, tank + trit["ship"]), load, model=model)
                 if trit["ship"] else None})
    if s and s["tritium"]:
        trit["mined"] = {"t": s["tritium"], "active": s["active"], "jumps": round(s["tritium"] / per, 1),
                         "ly": round(s["tritium"] / per * fl.CARRIER_MAX_JUMP, 0)}
        s["carrier_jumps"] = trit["mined"]["jumps"]


def _mined_goods(evs: List[Dict[str, Any]], car: Any, month: float,
                 to_carrier: Dict[str, int]) -> Dict[str, Dict[str, Any]]:
    """What was refined, sold (and for how much) or put into the own carrier."""
    goods: Dict[str, Dict[str, Any]] = {}
    for e in evs:
        if e["event"] == "MiningRefined":
            k = type_key(e.get("Type"))
            g = goods.setdefault(k, {"key": k, "name": e.get("Type_Localised") or k.capitalize(),
                                     "refined": 0, "refined_30d": 0, "sold": 0, "revenue": 0, "revenue_30d": 0})
            g["refined"] += 1
            if (parse_ts(e.get("timestamp")) or 0) >= month:
                g["refined_30d"] += 1
    own = (car or {}).get("stats", {}).get("CarrierID") if car else None
    for e in evs:
        if e["event"] == "MarketSell" and type_key(e.get("Type")) in goods:
            g = goods[type_key(e.get("Type"))]
            if own and e.get("MarketID") == own:          # into your carrier's hold
                g["to_carrier"] = g.get("to_carrier", 0) + (e.get("Count") or 0)
                if g["key"] == "tritium":
                    to_carrier["all"] += e.get("Count") or 0
                    if (parse_ts(e.get("timestamp")) or 0) >= month:
                        to_carrier["30d"] += e.get("Count") or 0
                continue
            g["sold"] += e.get("Count") or 0
            g["revenue"] += e.get("TotalSale") or 0
            if (parse_ts(e.get("timestamp")) or 0) >= month:
                g["revenue_30d"] += e.get("TotalSale") or 0
    for g in goods.values():
        g["avg_price"] = round(g["revenue"] / g["sold"]) if g["sold"] else None
    return goods


def _hotspot_rank(archive: Any, db: Any, hotspots: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """L3: the nearest hotspots ranked by what you mined per hour in that ring,
    else in rings of its class, else in any ring."""
    from . import learn, prospect
    rates = learn.ring_rates(learn.runs_of(archive), learn.ring_classes(db))
    cls_of = {}
    for r in db.query("SELECT body_name, ring_class FROM hotspots"):
        cls_of[r["body_name"]] = prospect.ring_class(r["ring_class"])
    rc = learn.ring_classes(db)
    ranked, seen = [], set()
    for h in hotspots[:RANK_NEAREST]:
        if (h["ring"], h["key"]) in seen:          # the same hotspot written twice
            continue
        seen.add((h["ring"], h["key"]))
        rate = learn.expected_rate(rates, h["ring"], cls_of.get(h["ring"]) or rc.get(h["ring"]), h["key"])
        if rate:
            h["rate"] = {k: rate.get(k) for k in ("t_h", "lo", "hi", "runs", "level", "thin")}
            ranked.append(h)
    order = {"ring": 0, "class": 1, "all": 2}
    ranked.sort(key=lambda h: (-(h["rate"]["t_h"] or 0), order.get(h["rate"]["level"], 3),
                               h["ly"] if h["ly"] is not None else 1e9))
    return ranked[:RANK_TOP]


def _mining_ships(archive: Any) -> List[Dict[str, Any]]:
    """---------------------------------------------------------- mining ships"""
    ships = []
    for s in archive.fleet()["ships"]:
        r = ((s.get("rating") or {}).get("roles") or {}).get("mining") or 0
        if r >= 3:
            ships.append({"name": s.get("name"), "type": s.get("type_name") or s.get("type"), "ident": s.get("ident"),
                          "type_key": s.get("type"),
                          "cargo": s.get("cargo"), "rating": r, "location": s.get("location"),
                          "current": bool(s.get("current"))})
    ships.sort(key=lambda s: (-s["rating"], -(s["cargo"] or 0)))
    return ships


def _plan_basis(rat: Dict[str, Any], typ: str) -> Tuple[float, float, bool, Optional[Dict[str, Any]]]:
    """The limpets per tonne and the reserve for a hull: a learnt hull's median
    of its last sessions and no reserve, a hull still learning its recent
    ratio and the flat reserve, else every hull's ratio with the flat reserve,
    else DEFAULT_RATIO. Returns (ratio, reserve, own, basis)."""
    basis = rat["by_type"].get(typ) or rat["all"]
    own = bool(rat["by_type"].get(typ))
    if own and basis.get("learnt") and basis.get("median"):
        return basis["median"], 0.0, own, basis
    r = (basis.get("recent") or basis["ratio"]) if basis and basis["ratio"] else DEFAULT_RATIO
    return r, (basis["reserve"] if basis and own else LIMPET_RESERVE), own, basis


def _field_for(evs: List[Dict[str, Any]], lo: Dict[str, Any], live: Dict[str, Any], cap: int,
               mat: str, db: Any = None) -> Optional[Dict[str, Any]]:
    """5.6.0: the load for the field this ship (and tool) mined in this
    system - the ring of the hotspot you target first (_live_ring: the
    destination only names the hotspot, not its ring), else the last one: its rocks' shares through the
    yield curve and your habit (minecal.field_load); None elsewhere or
    before FIELD_MIN rocks."""
    mc = _optional("minecal")
    setup = mc.setup_of(lo) if mc else None
    if not setup or not cap:
        return None
    cal = _calibration(evs, mat).get(setup)
    ring = mc.field_here(cal, ((live or {}).get("system") or {}).get("name"), _live_ring(db, live or {}))
    return mc.field_load(cal, ring, cap) if ring else None


def _with_field(p: Dict[str, Any], fl: Optional[Dict[str, Any]], ore: int, limpets: int) -> None:
    """The ship's plan from its field's load instead of the hull's median."""
    if not fl:
        return
    p.update(limpet_load(int(p["cargo"] or 0), fl["ratio"], 0.0), ratio=fl["ratio"], reserve=0.0, field=fl)
    if "on_board" in p:
        room = limpet_load(max(0, int(p["cargo"] or 0) - ore), fl["ratio"], 0.0)
        p["diff"] = room["limpets"] - limpets


def _limpet_plans(rat: Dict[str, Any], ships: List[Dict[str, Any]], limpets: int,
                  ore: int = 0) -> List[Dict[str, Any]]:
    """Limpets to take per mining ship, from your own ratio for that ship type.
    The ship you are in: 21.12.2026 - with ore still aboard (a stop at the
    carrier between rocks) "take N more" counts the room that is left."""
    plans = []
    for s in ships:
        r, reserve, own, basis = _plan_basis(rat, (s.get("type_key") or "").lower())
        p = dict(limpet_load(int(s["cargo"] or 0), r, reserve), name=s["name"] or s["type"], cargo=s["cargo"],
                 ratio=r, own=own, current=s["current"], reserve=reserve,
                 learnt=bool(own and basis["learnt"]), sessions=basis["sessions"] if own else 0,
                 need=basis["need"] if own else LEARN_SESSIONS, spread=basis["spread"] if own else None,
                 spread_of=basis.get("spread_of") if own else None)
        if s["current"]:
            p["on_board"] = limpets
            p["ore_aboard"] = ore
            room = limpet_load(max(0, int(s["cargo"] or 0) - ore), r, reserve) if ore else p
            p["diff"] = room["limpets"] - limpets
        plans.append(p)
    return plans
