# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
miningstat.py - what a miner needs on the overlay, at most five lines
=====================================================================
Follows the mining events of the journal and Status.json and condenses them
to five lines for the cockpit overlay:

  ROCK     the last prospector report: target material share, content,
           a verdict against the best rock of the session, motherlode -
           and (5.0, MP1) the tonnes such a rock gave you before
  HOLD     limpets, ore on board, free space
  RATE     tonnes per hour over the last ten minutes, limpets per tonne
  SESSION  refined this session, how long, full in ~ minutes - in a ring this line becomes
  HOTSPOT  whether the hotspot is your target (then the game's own HUD
           compass points to its centre; the game gives no position in a
           ring, so nothing here can draw a map or a compass of its own)
  LIMPETS  21.12.2026 (user: a full hold, no limpet left, nothing thrown
           out): the limpets over or short of that end at the rate your
           session uses them per tonne kept (a launched limpet frees its
           tonne; the collectors out now still bring ore) - over: more
           collectors per rock, short: good rocks only; 5.6.0 the rate from
           the prospector's share from the first rock (minecal, handed in
           by the start-up pass)

Only a prospector limpet starts a session - collectors serve other work too
(refining alone - the
Rhino SRV's ground mining, the refinery's last tonnes after docking - does
not). Docking at a station or carrier or a hyperspace jump ends it.

Read only, no EDMC imports (testable on its own). The game writes nothing
about the refinery's bins - only each finished tonne (MiningRefined).
"""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Tuple

Line = Tuple[str, str]
GAP_S = 30 * 60            # a break this long starts a new session
ACTIVE_S = 10 * 60         # the overlay block shows this long after the last mining event
RATE_S = 10 * 60
DEFAULT_RATIO = 0.4        # limpets per refined tonne until the session says better
# 21.12.2026 (user: LIMPETS "last vs room" jumped about): the limpets of a rock go out before
# its tonnes come in, so a running ratio swung 0.4 -> 1.05 -> 0.65 -> 0.98 in one session and
# "room" (free / (1 - ratio)) with it, up to 6600 t. The ratio now counts finished rocks only
# (up to the last prospector) and starts from DEFAULT_RATIO as if PRIOR_T tonnes had been mined.
# 22.12.2026: 160 t, not 40 (three rocks) - with 40 a poor first rock read "3148 short" on a hold
# of 322 t. Replayed on 44 own sessions, the balance's mean error in the first three rocks fell
# from 762 to 76 limpets, later from 217 to 39 (with minecal.SESSION_PRIOR)
PRIOR_T = 160
WAVE_PRIOR_T = 40          # the same for the tonnes a collector brings (pending)
# 21.12.2026 (user): steer to a hold that ends full with no limpet left. With L limpets, F t
# free and r limpets per kept tonne, launching x limpets frees x t and brings x/r t: full when
# F + x = x/r, so over = L - F r / (1 - r). The collectors out now still bring ore (and the
# refinery's bins - the journal says nothing of them): each about T_PER_COLLECTOR t (6.0 t per
# rock / 1.86 collectors, 17.11.) by the share of COLLECTOR_WORK_S (ML1: median wave 108 s)
# it still has; the session's finished rocks say better, drawn to it like the ratio.
T_PER_COLLECTOR = 3.0
COLLECTOR_WORK_S = 108.0
RATIO_CAP = 0.95
# 21.12.2026 evening: after one rock the line read "139 short" for a session that ended 92 over
# (rocks twice as rich, 0.35 limpets per tonne) - the balance shows from BALANCE_ROCKS finished
# rocks. Nothing is dumped and you fly on until the hold is full (user): the lever is collectors
# per rock - the line names how many use the limpets up as the hold fills (_per_rock).
BALANCE_ROCKS = 3
EVENTS = ("MiningRefined", "ProspectedAsteroid", "LaunchDrone", "AsteroidCracked", "Loadout", "Docked",
          "EjectCargo")
# what makes a mining ship: a tool that takes ore out of a rock, or a refinery.
# Not the Pulse Wave Analyser alone - explorers fit it too (live flight 12.12.2026:
# an Anaconda explorer with one and a cargo rack got the HOLD line)
MINING_TOOLS = ("hpt_mininglaser", "hpt_mining_", "int_refinery")
PLACE = ("SupercruiseExit", "SupercruiseEntry", "FSDJump", "Location")
COLOURS = {"head": "#3EF2E0", "data": "#7CFF6B", "warn": "#FFB23E", "new": "#B57CFF", "dim": "#8FA3A6"}


def _ts(e: Dict[str, Any]) -> float:
    try:
        return datetime.strptime(e.get("timestamp", ""), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return time.time()


def type_key(s: Optional[str]) -> str:
    """A material's internal key from a journal name, a hotspot type or a label
    - lower case, no 'hotspot', no blanks."""
    s = (s or "").strip().strip("$;").lower()
    if "#type=" in s:
        s = s.split("#type=", 1)[1].strip("$;")
    if s.endswith("_name"):
        s = s[:-5]
    return s.replace(" hotspot", "").replace("hotspot", "").replace(" ", "")


# MP1 (5.0): tonnes a mined rock gave, by the share of its main material.
# Measured on the developer's journals, 22.12.2026 (141 tritium rocks a
# Type-11 sent collectors to): 5-10 % median 5 t, 10-15 % 11 t, 15-20 % 15 t,
# 20-25 % 17 t, 25 % and more 21 t; the content level hardly matters next to
# the share.
YIELD_BINS = (10.0, 15.0, 20.0, 25.0)
YIELD_MIN_N = 5
YIELD_END = ("Docked", "FSDJump", "SupercruiseEntry", "LoadGame", "Died", "Shutdown")


class RockYield:
    """
    MP1: what a prospected rock gave - the tonnes refined until collectors
    go to another rock or the session ends, of the rock's main refined
    material, against that material's share. 22.12.2026: a prospector alone
    does not end a rock - the next ones are looked at while the tonnes of
    this one still come in, and the ROCK line said about half of what a rock
    gives. Rocks left without a tonne do not count; tonnes refined in a
    surface vehicle neither. expect(share) gives median and middle half of
    the rocks like it.
    """

    def __init__(self) -> None:
        self.bins: Dict[int, List[int]] = {}
        self._rock: Optional[Dict[str, float]] = None
        self._got: Dict[str, int] = {}
        self._cols = False                      # collectors went to _rock
        self._next: Optional[Dict[str, float]] = None      # prospected after it, no collectors yet
        self._vehicle = False

    @staticmethod
    def _bin(share: float) -> int:
        return sum(1 for b in YIELD_BINS if share >= b)

    def _close(self) -> None:
        if self._rock is not None and self._got:
            main = max(self._got, key=self._got.get)
            self.bins.setdefault(self._bin(self._rock.get(main, 0.0)), []).append(self._got[main])
            for v in self.bins.values():
                del v[:-400]
        self._rock, self._got, self._cols = None, {}, False

    def feed(self, e: Dict[str, Any]) -> None:
        """One journal event."""
        ev = e.get("event")
        if ev in ("LaunchSRV", "LaunchVessel"):
            self._vehicle = True
        elif ev in ("DockSRV", "DockVessel", "SRVDestroyed"):
            self._vehicle = False
        elif ev == "ProspectedAsteroid":
            rock = {type_key(m.get("Name")): float(m.get("Proportion") or 0) for m in e.get("Materials") or []}
            if self._cols:
                self._next = rock
            else:
                self._close()
                self._rock = rock
        elif ev == "LaunchDrone":
            if (e.get("Type") or "").lower() == "collection" and (self._rock is not None or self._next is not None):
                if self._next is not None:
                    self._close()
                    self._rock, self._next = self._next, None
                self._cols = True
        elif ev == "MiningRefined" and self._rock is not None and not self._vehicle:
            k = type_key(e.get("Type"))
            self._got[k] = self._got.get(k, 0) + 1
        elif ev in YIELD_END:
            self._close()
            self._next = None

    def expect(self, share: float) -> Optional[Dict[str, int]]:
        """{"t": median, "lo", "hi" (middle half), "n"} for rocks of this
        share, None below YIELD_MIN_N rocks."""
        xs = sorted(self.bins.get(self._bin(share), []))
        n = len(xs)
        if n < YIELD_MIN_N:
            return None
        med = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
        return {"t": int(round(med)), "lo": xs[n // 4], "hi": xs[(3 * n) // 4], "n": n}


VERDICT_ROCKS = 3                   # rocks before the session's own best is a measure


def rock_verdict(share: float, best: float, before: int, usual: Optional[float] = None) -> Optional[str]:
    """"good" (75 % of the measure and more), "fair", "poor" (under 40 %): the
    measure is the session's best rock, during the first VERDICT_ROCKS also
    what you usually get (usual, minecal.usual_share) - the first rock was
    always its own best and "good", at 10 % tritium too (22.12.2026). None
    for a first rock with nothing learnt."""
    ref = max(best, share)
    if before < VERDICT_ROCKS:
        if not before and not usual:
            return None
        ref = max(ref, usual or 0.0)
    if ref <= 0:
        return None
    return "good" if share >= 0.75 * ref else "poor" if share < 0.4 * ref else "fair"


def until(room: Optional[float], reach: Optional[float], rate: float) -> Tuple[Optional[str], Optional[int]]:
    """What comes first at this rate and in how many minutes: "full" (the
    hold) or "limpets" (they run out before it, 22.12.2026: "full in 7 min"
    with limpets for 29 of 100 t)."""
    if not rate or room is None:
        return None, None
    if reach is not None and reach < 0.95 * room:
        return "limpets", int(round(reach / rate * 60))
    return "full", int(round(room / rate * 60))


def _fewer(pred: Optional[Dict[str, Any]], per_rock: Optional[Tuple[float, float]], limpets: int,
           free: float) -> Optional[Tuple[int, int]]:
    """5.6.0: when even the most collectors per rock you ever send (your
    90 %) would leave limpets at a full hold - that most and the limpets
    still over at it; None otherwise (the FIS's mining._beyond)."""
    c90 = ((pred or {}).get("cal") or {}).get("col90")
    if not pred or not c90 or not per_rock or per_rock[0] <= c90 or not pred.get("tonnes"):
        return None
    r = min(RATIO_CAP, (pred["pros"] + c90) / pred["tonnes"])
    over = int(round(limpets - free * r / (1.0 - r)))
    return (int(round(c90)), over) if over > 0 else None


class MiningTracker:
    """One mining session from the journal: last prospected rock, refined
    tonnes, rate, limpets - the mining block of the overlay."""
    def __init__(self) -> None:
        self.reset()
        self.capacity = 0
        self.cargo: Dict[str, int] = {}
        self.target: Optional[str] = None
        self.target_name: Optional[str] = None
        self.ring: Optional[str] = None           # the ring you dropped into
        self.miner: Optional[bool] = None         # ship has mining tools (None: no Loadout yet)
        self.flying = False                       # MO1: in the ship, not docked or landed (Status.json)
        self.yields = RockYield()                 # MP1: tonnes per rock, learnt across sessions
        # 5.6.0: the mining calibration (the plugin's minecal, handed in so this module stays
        # importable on its own) with the rocks of all journals and the learnt per material
        self.cal: Optional[Tuple[Any, List[Dict[str, Any]], Dict[str, Any]]] = None
        self.lo: Optional[Dict[str, Any]] = None  # the last Loadout: ship and mining tool

    def reset(self) -> None:
        """Start a new session (the hold and the capacity stay); the calibration takes the last one in."""
        if getattr(self, "cal", None) and self.evs:
            model, rocks, _by = self.cal
            self.cal = (model, model.extend(rocks, self.evs, self.lo, self.mined_ring), {})
        self.mined_ring: Optional[str] = None   # the ring of this session
        self.start = 0.0
        self.last = 0.0
        self.refined: Dict[str, int] = {}
        self.names: Dict[str, str] = {}
        self.ticks: Deque[float] = deque(maxlen=400)
        self.limpets_used = 0
        self.collectors = 0
        self.prospectors = 0
        self.mined = 0                          # rocks you sent collectors to
        self.rock_cols = 0                      # collectors at the rock now
        self.thrown = 0                         # ore thrown out (EjectCargo) this session
        self.out: Deque[float] = deque(maxlen=60)   # when collectors went out
        # limpets, tonnes kept, collectors, rocks mined, prospectors - over the finished rocks
        self.done: Tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)
        self.rock: Optional[Dict[str, Any]] = None
        self.tops: Dict[str, float] = {}        # the best share of each material this session
        self.seen = 0                           # rocks prospected this session
        self.ended = False
        self.evs: List[Dict[str, Any]] = []        # the session's mining events, for the calibration
        self._pred: Tuple[Any, Any] = (None, None)

    # -- input ---------------------------------------------------------------
    def loadout(self, e: Dict[str, Any]) -> None:
        """The ship's hold capacity and whether it is a mining ship, from a
        Loadout (also the one read from the journal at start, 5.1.0)."""
        self.capacity = int(e.get("CargoCapacity") or 0)
        self.lo = e
        # a mining ship carries mining tools; a collector limpet out of an
        # explorer (picking up cargo) is no mining
        mods = e.get("Modules")
        self.miner = (any(str(m.get("Item") or "").lower().startswith(MINING_TOOLS) for m in mods)
                      if mods else None)

    def feed(self, e: Dict[str, Any], cargo: Optional[Dict[str, int]] = None) -> bool:
        """A journal event; True when the overlay block should be redrawn."""
        ev = e.get("event")
        self.yields.feed(e)
        if cargo is not None:
            self.cargo = {str(k).lower(): int(v or 0) for k, v in cargo.items()}
        if ev == "Loadout":
            self.loadout(e)
            return False
        if ev in PLACE:
            self.ring = (e.get("Body") if ev in ("SupercruiseExit", "Location")      # Location: a relog there
                         and e.get("BodyType") == "PlanetaryRing" else None)
            if ev == "FSDJump":               # a jump: navigating now, mining is over
                changed = bool(self.last)
                self.last = 0.0
                self.ended = True
                return changed
            return bool(self.last)
        if ev not in EVENTS:
            return False
        if ev == "Docked":                    # at a station or carrier: the session is over
            changed = bool(self.last)
            self.last = 0.0
            self.ended = True
            return changed
        if ev == "LaunchDrone" and (e.get("Type") or "").lower() not in ("prospector", "collection"):
            return False                      # repair, fuel, research limpets are no mining
        t = _ts(e)
        # only a prospector or collector limpet starts a session: refining
        # alone - ground mining in the Rhino SRV, the last tonnes in the
        # refinery after docking - is no mining-ship session (07.11.2026:
        # 44 t Tantalum/Thorium from a Rhino out of an explorer)
        # collector limpets serve other work too (cargo, escape pods): only a
        # prospector - which every mining run begins with - starts a session
        armed = ((ev == "LaunchDrone" and (e.get("Type") or "").lower() == "prospector")
                 or ev == "ProspectedAsteroid") and self.miner is not False
        if self.ended or (self.last and t - self.last > GAP_S):
            if not armed:
                return False
            self.reset()                      # a new session after docking, a jump or a long break
        if not self.start:
            if not armed:
                return False
            self.start = t
        self.last = t
        self._take(e, ev, t)
        return True

    def _take(self, e: Dict[str, Any], ev: str, t: float) -> None:
        """One mining event of the running session into its counts."""
        if ev in ("ProspectedAsteroid", "MiningRefined", "LaunchDrone") and len(self.evs) < 20000:
            self.evs.append(e)
            self.mined_ring = self.ring or self.mined_ring
        if ev == "EjectCargo":
            if type_key(e.get("Type")) != "drones":
                self.thrown += int(e.get("Count") or 0)
        elif ev == "MiningRefined":
            k = type_key(e.get("Type"))
            self.refined[k] = self.refined.get(k, 0) + 1
            self.names[k] = e.get("Type_Localised") or k.capitalize()
            self.ticks.append(t)
        elif ev == "LaunchDrone":
            self._launched(e)
        elif ev == "ProspectedAsteroid":
            mats = [(type_key(m.get("Name")), m.get("Name_Localised") or m.get("Name") or "?",
                     float(m.get("Proportion") or 0)) for m in e.get("Materials") or []]
            content = (e.get("Content") or "").lower()
            self.rock = {"t": t, "mats": mats, "remaining": e.get("Remaining"),
                         "content": "high" if "high" in content else "medium" if "medium" in content else "low",
                         "motherlode": e.get("MotherlodeMaterial_Localised") or e.get("MotherlodeMaterial")}
            self.seen += 1
            for k, _n, p in mats:
                self.tops[k] = max(self.tops.get(k, 0.0), p)

    def _launched(self, e: Dict[str, Any]) -> None:
        """A mining limpet out; a prospector means a new rock - the ones before are done (ratio)."""
        if (e.get("Type") or "").lower() == "prospector":
            self.mined += 1 if self.rock_cols else 0
            self.done = (self.limpets_used, self.kept(), self.collectors, self.mined, self.prospectors)
            self.prospectors += 1
            self.rock_cols = 0
        else:
            self.collectors += 1
            self.rock_cols += 1
            self.out.append(_ts(e))
        self.limpets_used += 1

    def kept(self) -> int:
        """Tonnes refined this session less the ore thrown out again."""
        return max(0, sum(self.refined.values()) - self.thrown)

    def status(self, entry: Dict[str, Any]) -> None:
        """Status.json: the target hotspot ('Tritium Hotspot') sets the material."""
        if "Flags" not in entry:
            return
        flags = int(entry.get("Flags") or 0)
        # MO1 (5.1.0): in the main ship (bit 24), neither docked (0) nor landed (1)
        self.flying = bool(flags & (1 << 24)) and not flags & 0b11
        dest = entry.get("Destination") or {}
        name = dest.get("Name_Localised") or dest.get("Name") or ""
        if "hotspot" in (dest.get("Name") or name).lower():
            self.target = type_key(dest.get("Name") or name) or None
            self.target_name = name
        else:
            self.target = self.target_name = None

    # -- derived -------------------------------------------------------------
    def key(self) -> Optional[str]:
        """The material the block follows: the chosen target, else the most
        refined, else the richest in the last rock."""
        if self.target:
            return self.target
        if self.refined:
            return max(self.refined, key=self.refined.get)
        if self.rock and self.rock["mats"]:
            return max(self.rock["mats"], key=lambda m: m[2])[0]
        return None

    def _share(self, rock: Optional[Dict[str, Any]]) -> float:
        k = self.key()
        return max((p for mk, _n, p in (rock or {}).get("mats", []) if mk == k), default=0.0)

    def active(self, now: Optional[float] = None) -> bool:
        """True while the last mining event is no older than ACTIVE_S."""
        now = time.time() if now is None else now
        return bool(self.last) and now - self.last <= ACTIVE_S

    def rate_h(self, now: Optional[float] = None) -> int:
        """Refined tonnes per hour over the last RATE_S seconds, or since the
        session began (22.12.2026: the first ten minutes read far too low)."""
        now = time.time() if now is None else now
        n = sum(1 for t in self.ticks if now - t <= RATE_S)
        return round(n * 3600.0 / (min(RATE_S, max(120.0, now - self.start)) if self.start else RATE_S))

    def calibrate(self, model: Any, rocks: List[Dict[str, Any]]) -> None:
        """5.6.0: the mining calibration (minecal) and the rocks of all
        journals, from the start-up pass - one assignment (worker thread)."""
        self.cal = (model, rocks, {})

    def _learnt(self) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """The calibration model and what it learnt for this ship, tool and material."""
        cal, key = self.cal, self.key()
        if not cal or not key or not self.lo:
            return None, None
        model, rocks, by_mat = cal
        setup = model.setup_of(self.lo)
        if setup and key not in by_mat:
            by_mat[key] = model.learn(rocks, key)
        return model, by_mat[key].get(setup) if setup else None

    def predicted(self) -> Optional[Dict[str, Any]]:
        """This session's limpets per tonne as the prospectors' shares
        predict them with the habit of this ship and tool (minecal.session)
        and that setup's calibration under "cal"; None without a mining tool,
        the calibration or a prospected rock of the material."""
        cal, key = self.cal, self.key()
        if not cal or not self.evs or not key or not self.lo:
            return None
        model, rocks, by_mat = cal
        setup = model.setup_of(self.lo)
        sig = (len(self.evs), key, setup)
        if setup and self._pred[0] != sig:
            if key not in by_mat:
                by_mat[key] = model.learn(rocks, key)
            c = by_mat[key].get(setup)
            p = model.session(c, [dict(r, ring=self.mined_ring) for r in model.rocks(self.evs)], key)
            self._pred = (sig, dict(p, cal=c) if p and p.get("ratio") else None)
        return self._pred[1] if setup else None

    def ratio(self) -> float:
        """Limpets used per tonne kept over the finished rocks, drawn to the
        calibration's prediction (5.6.0), else DEFAULT_RATIO, as if PRIOR_T
        tonnes had been mined at it."""
        used, tonnes = self.done[:2]
        p = self.predicted()
        prior = p["ratio"] if p else DEFAULT_RATIO
        return (used + prior * PRIOR_T) / (tonnes + PRIOR_T)

    def pending(self, now: Optional[float] = None) -> float:
        """Tonnes the collectors out now are still to bring (see T_PER_COLLECTOR)."""
        now = time.time() if now is None else now
        tonnes, cols = self.done[1:3]
        tpc = (tonnes + WAVE_PRIOR_T) / (cols + WAVE_PRIOR_T / T_PER_COLLECTOR)
        return sum(tpc * (1.0 - (now - t) / COLLECTOR_WORK_S) for t in self.out if 0 <= now - t < COLLECTOR_WORK_S)

    # -- the five lines ------------------------------------------------------
    def lines(self, now: Optional[float] = None, col: Optional[Dict[str, str]] = None) -> List[Line]:
        """The mining block as (text, colour) lines, at most five: rock, hold
        (limpets, ore, free), rate, session with "full in", limpets."""
        now = time.time() if now is None else now
        c = dict(COLOURS, **(col or {}))
        out: List[Line] = []
        if self.rock:
            out.append(self._rock_line(c))
        h = self.hold(now)
        out.append(self._hold_line(h, c))
        rate = self.rate_h(now)
        full = until(h["room"], h["reach"], rate)
        if rate:
            out.append(("RATE  %d t/h | %.2f limpets/t" % (rate, h["ratio"]), c["data"]))
        else:
            out.append(("RATE  nothing refined in 10 min", c["dim"]))
        out.append(self._session_line(now, full, c))
        out.append(self._limpet_line(h, c))
        return out[:5]

    def _rock_line(self, c: Dict[str, str]) -> Line:
        """ROCK: the last prospected asteroid against the best of the session."""
        k, r = self.key(), self.rock or {}
        name = next((n for mk, n, _p in r["mats"] if mk == k), (self.names.get(k) or (k or "?").capitalize()))
        share = self._share(r)
        model, cal = self._learnt()
        usual = model.usual_share(cal, self.ring) if cal else None
        verdict, colour = {"good": ("GOOD", c["data"]), "poor": ("MOVE ON", c["warn"]), "fair": ("FAIR", c["dim"])}.get(
            rock_verdict(share, self.tops.get(k or "", 0.0), self.seen - 1, usual) or "", ("", c["dim"]))
        txt = "ROCK  %s %.1f %% | %s" % (name, share, r["content"])
        if verdict:
            txt += " | " + verdict
        if r.get("remaining") is not None and r["remaining"] < 100:
            txt += " | %d %% left" % round(r["remaining"])
        exp = self.yields.expect(share)
        if exp:
            txt += " | ~%d t (%d-%d)" % (exp["t"], exp["lo"], exp["hi"])
        if r.get("motherlode"):
            txt += " | MOTHERLODE " + str(r["motherlode"])
            colour = c["new"]
        return txt, colour

    def _hold_line(self, h: Dict[str, Any], c: Dict[str, str]) -> Line:
        """HOLD  limpets | ore | free - amber once less than 5 % is free."""
        hold = "HOLD  %d limpets | %d t ore" % (h["limpets"], h["ore"])
        if h["free"] is not None:
            hold += " | %d t free" % h["free"]
        tight = h["free"] is not None and self.capacity and h["free"] < 0.05 * self.capacity
        return (hold, c["warn"] if tight else c["data"])

    def flight_lines(self, col: Optional[Dict[str, str]] = None) -> List[Line]:
        """
        MO1 (5.1.0, user 24.11.): outside a mining session, flying a mining
        ship (not docked, not landed), the hold alone - how much room is
        still free on the way to the ring and back. [] otherwise.
        """
        if not self.flying or self.miner is not True or not self.capacity:
            return []
        return [self._hold_line(self.hold(), dict(COLOURS, **(col or {})))]

    def hold(self, now: Optional[float] = None) -> Dict[str, Any]:
        """The hold now: limpets, ore, free (None without the capacity), the
        ore that still fits (a launched limpet frees its tonne), how far the
        limpets go, and the balance: limpets over (+) or short (-) of a hold
        that ends full with none left (None without the capacity)."""
        limpets = self.cargo.get("drones", 0)
        ore = sum(v for n, v in self.cargo.items() if n != "drones")
        free = max(0, self.capacity - ore - limpets) if self.capacity else None
        ratio = self.ratio()
        room = None
        if free is not None:            # never more than with every limpet out (21.12.2026)
            room = min(int(free / (1.0 - ratio)), free + limpets) if ratio < 1 else free + limpets
        reach = int(limpets / ratio) if ratio else 0
        balance = per_rock = fewer = None
        if free is not None:
            r = min(ratio, RATIO_CAP)
            left = max(0.0, free - self.pending(now))
            balance = int(round(limpets - left * r / (1.0 - r)))
            per_rock = self._per_rock(limpets, left, r)
            fewer = _fewer(self.predicted(), per_rock, limpets, left) if balance > 0 else None
        return {"limpets": limpets, "ore": ore, "free": free, "ratio": ratio, "room": room,
                "reach": reach, "balance": balance, "per_rock": per_rock, "rocks": max(0, self.prospectors - 1),
                "predicted": self.predicted() is not None, "fewer": fewer}

    def _per_rock(self, limpets: int, free: float, r: float) -> Optional[Tuple[float, float]]:
        """Collectors per rock you mine that use the limpets up as the hold fills, and so far:
        a tonne may take r* = L / (F + L); prospectors take p per tonne, so c* = c (r* - p) / (r - p)."""
        _u, kept, cols, mined, pros = self.done
        if not mined or kept <= 0 or free + limpets <= 0:
            return None
        c, p = cols / mined, pros / kept
        if r - p <= 0.01:
            return None
        return max(0.0, c * (limpets / (free + limpets) - p) / (r - p)), c

    def _session_line(self, now: float, full: Tuple[Optional[str], Optional[int]], c: Dict[str, str]) -> Line:
        """SESSION or, in a ring, HOTSPOT: tonnes, minutes, full in (or the limpets out first, until())."""
        total = sum(self.refined.values())
        mins = max(1, round((now - self.start) / 60)) if self.start else 0
        tail = " | %s ~%d min" % ("limpets out" if full[0] == "limpets" else "full", full[1]) if full[0] else ""
        if self.ring and self.target:
            return ("HOTSPOT  %s targeted | %d t in %d min%s"
                    % (self.target_name or self.target, total, mins, tail), c["head"])
        if self.ring:
            return ("HOTSPOT  not targeted (nav panel) | %d t in %d min%s" % (total, mins, tail), c["warn"])
        main = max(self.refined, key=self.refined.get) if self.refined else None
        what = (" " + self.names.get(main, "")) if main else ""
        return "SESSION  %d t%s | %d min%s" % (total, what, mins, tail), c["head"]

    def _limpet_line(self, h: Dict[str, Any], c: Dict[str, str]) -> Line:
        """LIMPETS: over or short of a hold that ends full with no limpet left,
        and how many collectors per rock (21.12.2026, user: full, none left, nothing
        thrown out; 15.11.2026: the hold full with 43 limpets aboard)."""
        n = h["balance"]
        if n is None:
            return "LIMPETS  last ~%d t" % h["reach"], c["dim"]
        if h["free"] == 0 and h["limpets"]:
            return "LIMPETS  hold full, %d aboard - launch as collectors, refinery fills" % h["limpets"], c["warn"]
        if h["rocks"] < BALANCE_ROCKS and not h.get("predicted"):
            return ("LIMPETS  balance from %d rocks (%d done) | last ~%d t"
                    % (BALANCE_ROCKS, h["rocks"], h["reach"]), c["dim"])
        if abs(n) <= max(2, round(0.01 * self.capacity)):
            return "LIMPETS  on target - full with none left", c["data"]
        pr = h["per_rock"]
        aim = " - ~%.1f collectors/rock (now %.1f)" % pr if pr else ""
        if n > 0 and h.get("fewer"):
            return ("LIMPETS  +%d spare - over your %d collectors/rock; rocks this rich: ~%d fewer"
                    % (n, h["fewer"][0], h["fewer"][1]), c["warn"])
        if n > 0:
            return "LIMPETS  +%d spare at full%s" % (n, aim or " - more collectors per rock"), c["warn"]
        return "LIMPETS  %d short - good rocks only%s" % (-n, aim or ", fewer collectors"), c["warn"]
