# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
ENGINEERS (5.4, experimental): which engineering work on the current ship is
left, what of it the Remote Workshop can do, and the shortest trip to the
engineers that must be visited in person - from the commander's own journals
only.

How engineering works (Frontier forum "Beyond 3.0 Beta 2 - Changes to
Engineers", the community wiki, and the commander's own journals: 61 of 62
crafts away from any workshop): one blueprint per engineer can be pinned, with
all its grades; a pinned blueprint is crafted at any station with a Remote
Workshop. Experimental effects, a new pin, a blueprint that is not pinned and
rank progress need the engineer's own workshop.

What the journal tells, and nothing more is assumed:
  * status and rank of every engineer (`EngineerProgress`);
  * what an engineer did for you, blueprint and grade - a lower bound of
    what they can do (`EngineerCraft`, the `Engineering` of a `Loadout`);
  * where the workshop is: the station of a craft with an experimental
    effect, or where the engineer was unlocked (both happen only there);
  * which blueprint was pinned: one crafted away from the workshop (on a
    carrier, at a station where several engineers crafted, or anywhere but
    the known workshop);
  * what each engineer did in all (14.12.2026): every blueprint with its
    highest grade and the rolls, the experimental effects, the last craft.
An engineer whose workshop was never seen has no position and is never
routed - there is no table of engineers and nothing is guessed. Nothing is
sent anywhere.
"""

from __future__ import annotations

import itertools
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .live import star_pos

SHIP_ENGINEERS = (300000, 400000)      # 400xxx are the on-foot engineers
PRE_ENGINEERED = 399999                # modules bought engineered: no engineer to visit
STOP_LY = 1000.0      # one stop fewer is worth this detour (like the router idea)
MAX_CANDIDATES = 10   # engineers the exact search tries at most
MAX_EXACT_STOPS = 7   # every order of up to this many stops is tried

Pos = Optional[List[float]]


def module_key(item: Any) -> Optional[str]:
    """The kind of module an item is, without size, class and mount -
    "int_hyperdrive_overcharge_size7_class5" -> "int_hyperdrive" (an SCO
    drive is engineered like any drive), "anaconda_armour_grade1" -> "armour"."""
    s = str(item or "").lower()
    if not s:
        return None
    if "_armour_" in s:
        return "armour"
    if s.startswith("hpt_"):
        return "_".join(s.split("_")[:2])
    s = re.sub(r"_size\d.*$", "", s)
    s = re.sub(r"_(tiny|overcharge)$", "", s)
    return s if s.startswith("int_") else None


def _is_ship_engineer(eid: Any) -> bool:
    return isinstance(eid, int) and SHIP_ENGINEERS[0] <= eid < SHIP_ENGINEERS[1] and eid != PRE_ENGINEERED


class _Scan:
    """One pass over the events: where the ship is docked, what each engineer did."""

    def __init__(self) -> None:
        self.pos: Pos = None
        self.system: Optional[str] = None
        self.dock: Optional[Dict[str, Any]] = None
        self.eng: Dict[int, Dict[str, Any]] = {}
        self.crafts: List[Dict[str, Any]] = []
        self.loadout: Optional[Dict[str, Any]] = None
        self.pending: List[Dict[str, Any]] = []     # crafts while the dock was not written
        # module kinds an experimental effect was ever seen on - not every
        # module has one (a surface scanner has none), and no table says which
        self.exp_kinds: Set[str] = set()

    def _engineer(self, eid: int, name: Any = None) -> Dict[str, Any]:
        it = self.eng.setdefault(eid, {"id": eid, "name": None, "progress": None, "rank": None, "base": None,
                                       "grades": {}, "modules": set(), "crafts": 0, "remote": 0,
                                       "pinned": None, "rolls": {}, "effects": {}, "last": None})
        if name:
            it["name"] = str(name)
        return it

    def feed(self, e: Dict[str, Any]) -> None:
        """One event."""
        ev = e.get("event")
        if ev in ("FSDJump", "Location", "CarrierJump"):
            self._moved(e)
        elif ev == "Docked":
            self._docked(e)
        elif ev == "Undocked":
            self._undocked(e)
        elif ev == "EngineerProgress":
            self._progress(e)
        elif ev == "EngineerCraft":
            self._craft(e)
        elif ev == "Loadout":
            self._loadout(e)

    def _moved(self, e: Dict[str, Any]) -> None:
        p = star_pos(e.get("StarPos"))
        if p:
            self.pos, self.system = p, e.get("StarSystem")
        self.dock, self.pending = None, []
        if e.get("Docked"):
            self._docked(e)

    def _docked(self, e: Dict[str, Any]) -> None:
        self.dock = {"system": e.get("StarSystem") or self.system, "station": e.get("StationName"),
                     "type": str(e.get("StationType") or ""), "market": e.get("MarketID"), "pos": self.pos}

    def _undocked(self, e: Dict[str, Any]) -> None:
        """A login on foot writes no Docked; Undocked still names the station,
        so crafts made before it get their dock afterwards."""
        if self.pending and e.get("StationName"):
            self._docked(dict(e, StarSystem=self.system))
            for c in self.pending:
                c["dock"] = dict(self.dock)
        self.dock, self.pending = None, []

    def _progress(self, e: Dict[str, Any]) -> None:
        for x in e.get("Engineers") or [e]:
            eid = x.get("EngineerID")
            if not _is_ship_engineer(eid):
                continue
            it = self._engineer(eid, x.get("Engineer"))
            was = it["progress"]
            it["progress"], it["rank"] = x.get("Progress"), x.get("Rank")
            # a single update to Unlocked is written at the workshop itself
            if "Engineers" not in e and was != "Unlocked" and x.get("Progress") == "Unlocked":
                self._seen_at_base(it)

    def _seen_at_base(self, it: Dict[str, Any]) -> None:
        if self.dock and self.dock["pos"] and self.dock["type"].lower() != "fleetcarrier":
            it["base"] = dict(self.dock)

    def _craft(self, e: Dict[str, Any]) -> None:
        eid = e.get("EngineerID")
        if not _is_ship_engineer(eid):
            return
        it = self._engineer(eid, e.get("Engineer"))
        it["crafts"] += 1
        self._grade(it, e.get("BlueprintName"), e.get("Level"), e.get("Module"))
        if e.get("BlueprintName"):
            bp = str(e["BlueprintName"])
            it["rolls"][bp] = it["rolls"].get(bp, 0) + 1
        it["last"] = max(it["last"] or "", str(e.get("timestamp") or "")) or None
        if e.get("ApplyExperimentalEffect"):
            self._seen_at_base(it)          # experimental effects only at the workshop
            self._exp_kind(e.get("Module"))
            _effect(it, e.get("ApplyExperimentalEffect"), e.get("ExperimentalEffect_Localised"))
        craft = {"eid": eid, "bp": e.get("BlueprintName"), "ts": e.get("timestamp"),
                 "dock": dict(self.dock) if self.dock else None}
        self.crafts.append(craft)
        if craft["dock"] is None:
            self.pending.append(craft)

    @staticmethod
    def _grade(it: Dict[str, Any], bp: Any, level: Any, item: Any) -> None:
        if bp:
            try:
                lv = int(level or 0)
            except (TypeError, ValueError):
                lv = 0
            it["grades"][str(bp)] = max(it["grades"].get(str(bp), 0), lv)
        k = module_key(item)
        if k:
            it["modules"].add(k)

    def _exp_kind(self, item: Any) -> None:
        k = module_key(item)
        if k:
            self.exp_kinds.add(k)

    def _loadout(self, e: Dict[str, Any]) -> None:
        self.loadout = e
        for m in e.get("Modules") or []:
            g = m.get("Engineering") if isinstance(m.get("Engineering"), dict) else None
            if g and g.get("ExperimentalEffect"):
                self._exp_kind(m.get("Item"))
            if g and _is_ship_engineer(g.get("EngineerID")):
                it = self._engineer(g["EngineerID"], g.get("Engineer"))
                self._grade(it, g.get("BlueprintName"), g.get("Level"), m.get("Item"))
                if g.get("ExperimentalEffect"):
                    _effect(it, g["ExperimentalEffect"], g.get("ExperimentalEffect_Localised"))


def effect_name(key: Any, localised: Any = None) -> str:
    """An experimental effect's name: the game's localised one, else made
    from its key ("special_feedback_cascade" -> "Feedback Cascade")."""
    loc = str(localised or "")
    if loc and not loc.startswith("$"):
        return loc
    raw = re.sub(r"^\$|_name;$|;$", "", str(key or loc))
    return re.sub(r"^special_", "", raw).replace("_", " ").title()


def _effect(it: Dict[str, Any], key: Any, localised: Any) -> None:
    """One effect per key - the newest name wins (an older journal may be in
    another language)."""
    k = str(key or localised or "").lower()
    if k:
        it["effects"][k] = effect_name(key, localised)


def _station_key(d: Dict[str, Any]) -> Tuple[Any, Any]:
    return (d.get("market") or d.get("station"), d.get("system"))


def _remote_crafts(scan: _Scan) -> None:
    """Mark crafts made away from the workshop and the blueprint pinned there."""
    by_station: Dict[Tuple[Any, Any], Set[int]] = {}
    for c in scan.crafts:
        if c["dock"]:
            by_station.setdefault(_station_key(c["dock"]), set()).add(c["eid"])
    for c in scan.crafts:
        d, it = c["dock"], scan.eng[c["eid"]]
        if not d:
            continue
        base = it["base"]
        remote = (d["type"].lower() == "fleetcarrier"
                  or len(by_station.get(_station_key(d), ())) > 1
                  or (base is not None and _station_key(base) != _station_key(d)))
        if remote:
            it["remote"] += 1
            if c["bp"]:
                it["pinned"] = {"blueprint": c["bp"], "ts": c["ts"]}


def _done(it: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What an engineer did for you in all: each blueprint with its highest
    grade and the rolls in the journal (0: seen only on a fitted module),
    highest grade first."""
    rows = [{"blueprint": bp, "grade": g, "rolls": it["rolls"].get(bp, 0)} for bp, g in it["grades"].items()]
    return sorted(rows, key=lambda r: (-r["grade"], -r["rolls"], r["blueprint"]))


def _public(it: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(it, modules=sorted(it["modules"]), name=it["name"] or "#%d" % it["id"],
               effects=sorted(set(it["effects"].values())), done=_done(it))
    out.pop("rolls", None)
    if it["base"]:
        out["base"] = {k: it["base"][k] for k in ("system", "station", "pos")}
    return out


# ------------------------------------------------------------- the ship

def _status(mod: Dict[str, Any], engineers: Dict[int, Dict[str, Any]], exp_kinds: Set[str]) -> Dict[str, Any]:
    """What is left on one engineered module, and who can do it. G5 without
    an effect counts as done unless an effect was seen on that kind of module."""
    bp, level = mod["blueprint"], mod["grade"]
    unlocked = [e for e in engineers.values() if e["progress"] == "Unlocked"]
    if level < 5:
        pins = [e for e in unlocked if (e["pinned"] or {}).get("blueprint") == bp]
        if pins:
            return {"state": "remote", "engineers": [e["id"] for e in pins]}
        can = [e for e in unlocked if bp in e["grades"]]
        return {"state": "visit" if can else "unknown", "engineers": [e["id"] for e in can]}
    if mod["experimental"] or mod["key"] not in exp_kinds:
        return {"state": "done", "engineers": []}
    can = [e for e in unlocked if mod["key"] in e["modules"]]
    return {"state": "experimental" if can else "unknown", "engineers": [e["id"] for e in can]}


def ship_modules(loadout: Optional[Dict[str, Any]], engineers: Dict[int, Dict[str, Any]],
                 exp_kinds: Set[str]) -> List[Dict[str, Any]]:
    """Every engineered module of the ship and what is left on it - only
    modules that carry engineering: which blueprints fit a plain module is
    not in the journal."""
    from .fleet import module_name
    out = []
    for m in (loadout or {}).get("Modules") or []:
        g = m.get("Engineering") if isinstance(m.get("Engineering"), dict) else None
        if not g or not g.get("BlueprintName") or g.get("EngineerID") == PRE_ENGINEERED:
            continue
        try:
            grade = int(g.get("Level") or 0)
        except (TypeError, ValueError):
            grade = 0
        mod = {"slot": m.get("Slot"), "item": m.get("Item"), "name": module_name(m.get("Item")),
               "key": module_key(m.get("Item")), "blueprint": str(g["BlueprintName"]), "grade": grade,
               "engineer": g.get("Engineer"),
               "experimental": g.get("ExperimentalEffect_Localised") or g.get("ExperimentalEffect")}
        mod.update(_status(mod, engineers, exp_kinds))
        out.append(mod)
    return out


# ------------------------------------------------------------- the trip

def _path_ly(start: Pos, stops: Iterable[Pos], back: bool) -> float:
    pts = ([start] if start else []) + list(stops)
    if back and start:
        pts.append(start)
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _best_order(start: Pos, picks: Tuple[int, ...], pos: Dict[int, List[float]],
                back: bool) -> Tuple[float, Tuple[int, ...], bool]:
    """Shortest order through the picked engineers: every order up to
    MAX_EXACT_STOPS stops, else the nearest one next (not proven best)."""
    if len(picks) <= MAX_EXACT_STOPS:
        best = min(itertools.permutations(picks), key=lambda o: _path_ly(start, [pos[i] for i in o], back))
        return _path_ly(start, [pos[i] for i in best], back), best, True
    order: List[int] = []
    here, left = start or pos[picks[0]], set(picks)
    while left:
        nxt = min(left, key=lambda i: (math.dist(here, pos[i]), i))
        order.append(nxt)
        left.discard(nxt)
        here = pos[nxt]
    return _path_ly(start, [pos[i] for i in order], back), tuple(order), False


def _covers(picks: Iterable[int], needs: List[Set[int]]) -> bool:
    got = set(picks)
    return all(n & got for n in needs)


def _search(cands: List[int], todo: List[Set[int]], pos: Dict[int, List[float]], start: Pos,
            back: bool, stop_ly: float) -> Optional[Tuple[float, Tuple[int, ...], float, bool]]:
    """(cost, order, ly, proven) of the cheapest covering set, by growing size."""
    best: Optional[Tuple[float, Tuple[int, ...], float, bool]] = None
    for k in range(1, len(cands) + 1):
        if best and k * stop_ly >= best[0]:
            break                       # more stops can only cost more
        for picks in itertools.combinations(cands, k):
            if not _covers(picks, todo):
                continue
            ly, order, proven = _best_order(start, picks, pos, back)
            if best is None or ly + k * stop_ly < best[0]:
                best = (ly + k * stop_ly, order, ly, proven)
    return best


def plan_visits(needs: List[Set[int]], pos: Dict[int, List[float]], start: Pos,
                back: bool = False, stop_ly: float = STOP_LY) -> Dict[str, Any]:
    """The cheapest set of engineers that covers every need (a need is the
    set of engineers that can do it) and the order to visit them in: cost =
    light years + stop_ly per stop. Needs no located engineer can do come
    back as "open" (their index). Exact up to MAX_CANDIDATES engineers;
    beyond that only the nearest ones are tried and "exact" is False."""
    routable = [n & set(pos) for n in needs]
    cands = sorted(set().union(*routable)) if any(routable) else []
    exact = len(cands) <= MAX_CANDIDATES
    if not exact:
        cands = sorted(cands, key=lambda i: (math.dist(start, pos[i]) if start else 0.0, i))[:MAX_CANDIDATES]
    keep = set(cands)
    open_ = [i for i, n in enumerate(routable) if not n & keep]
    todo = [n & keep for n in routable if n & keep]
    best = _search(cands, todo, pos, start, back, stop_ly) if todo else None
    if best is None:
        return {"stops": [], "ly": 0.0, "open": open_, "exact": exact}
    return {"stops": list(best[1]), "ly": round(best[2], 1), "open": open_, "exact": exact and best[3]}


def legs(start: Pos, stops: List[int], engineers: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The legs of a trip through the engineers' workshops: distance per leg and running total."""
    out, here, total = [], start, 0.0
    for eid in stops:
        b = engineers[eid]["base"]
        leg = math.dist(here, b["pos"]) if here else 0.0
        total += leg
        out.append({"engineer": eid, "name": engineers[eid]["name"], "system": b["system"],
                    "station": b["station"], "leg": round(leg, 1), "total": round(total, 1)})
        here = b["pos"]
    return out


_legs = legs


def _trip(mods: List[Dict[str, Any]], engineers: Dict[int, Dict[str, Any]], start: Pos) -> Dict[str, Any]:
    """The visits the ship's open work needs (experimental effects and
    blueprints without a pin): the trip and what is done at each stop."""
    work = [m for m in mods if m["state"] in ("experimental", "visit")]
    pos = {i: e["base"]["pos"] for i, e in engineers.items() if e["base"] and e["base"].get("pos")}
    plan = plan_visits([set(m["engineers"]) for m in work], pos, start)
    for leg in legs(start, plan["stops"], engineers):
        leg["work"] = [m["name"] for m in work if leg["engineer"] in m["engineers"]]
        plan.setdefault("legs", []).append(leg)
    plan["open"] = [work[i]["name"] for i in plan["open"]]
    plan.setdefault("legs", [])
    return plan


def target_trip(steps: List[Dict[str, Any]], sc: _Scan) -> Dict[str, Any]:
    """The trip of ``_trip`` for open target-build steps that need a visit: every
    unlocked engineer who ever did the step's blueprint is a candidate. A step
    is told by its label in ``legs[].work`` and in ``open`` (nobody located)."""
    unlocked = [e for e in sc.eng.values() if e["progress"] == "Unlocked"]
    work = [dict(s, engineers={e["id"] for e in unlocked if grade_of(e, s["blueprint"]) is not None})
            for s in steps]
    pos = {i: e["base"]["pos"] for i, e in sc.eng.items() if e["base"] and e["base"].get("pos")}
    plan = plan_visits([w["engineers"] for w in work], pos, sc.pos)
    plan["legs"] = []
    for leg in legs(sc.pos, plan["stops"], sc.eng):
        leg["work"] = [w["label"] for w in work if leg["engineer"] in w["engineers"]]
        plan["legs"].append(leg)
    plan["open"] = [work[i]["label"] for i in plan["open"]]
    return plan


def grade_of(eng: Dict[str, Any], blueprint: Any) -> Optional[int]:
    """The highest grade this engineer did of a blueprint (case-blind), or None."""
    want = str(blueprint or "").lower()
    got = [lv for bp, lv in eng["grades"].items() if bp.lower() == want]
    return max(got) if got else None


def scan(evs: Iterable[Dict[str, Any]]) -> _Scan:
    """One pass over the journal events: engineers, crafts, workshops, pins."""
    sc = _Scan()
    for e in evs:
        sc.feed(e)
    _remote_crafts(sc)
    return sc


def build(evs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """ENGINEERS for /api/engineers: the engineers, the current ship's
    engineered modules with what is left, and the trip to the workshops."""
    scan_ = scan(evs)
    engineers = scan_.eng
    mods = ship_modules(scan_.loadout, engineers, scan_.exp_kinds)
    lo = scan_.loadout or {}
    order = sorted(engineers.values(), key=lambda e: (e["progress"] != "Unlocked", e["name"] or ""))
    return {"engineers": [_public(e) for e in order],
            "ship": {"type": lo.get("Ship"), "name": lo.get("ShipName"), "modules": mods} if lo else None,
            "trip": _trip(mods, engineers, scan_.pos),
            "start": scan_.system, "stop_ly": STOP_LY}
