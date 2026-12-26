# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Follows the journal, Status.json and NavRoute.json - read only.

Polling (default 0.5 s) instead of file-system notifications: standard library
only, and it works the same on a network share. Each recognised change is
published to a Hub, which the HTTP server turns into Server-Sent Events.
"""

from __future__ import annotations

import copy
import functools
import glob
import json
import math
import os
import queue
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from . import activity
from . import combat
from . import pads
from . import targetmods


def star_pos(v: Any) -> Optional[List[float]]:
    """A StarPos the FIS can use: three finite numbers, else None - the
    same rule as the plugin's procgen.star_pos (4.9.1). The game always
    writes three numbers; a damaged journal line must not break a view."""
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    try:
        out = [float(c) for c in v]
    except (TypeError, ValueError):
        return None
    if any(isinstance(c, bool) for c in v) or not all(math.isfinite(c) for c in out):
        return None
    return out


_TS_FAST = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")


@functools.lru_cache(maxsize=1 << 17)
def _parse_ts_str(stamp: str) -> Optional[float]:
    # R1: the pages parse the same 40,000 journal stamps on every request -
    # the plain shape by slicing (strptime was 7.6 us each), anything else
    # as before; datetime() checks the ranges like strptime does
    try:
        if _TS_FAST.match(stamp):
            return datetime(int(stamp[0:4]), int(stamp[5:7]), int(stamp[8:10]), int(stamp[11:13]),
                            int(stamp[14:16]), int(stamp[17:19]), tzinfo=timezone.utc).timestamp()
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def parse_ts(stamp: Optional[str]) -> Optional[float]:
    """A journal timestamp as Unix time, or None."""
    if not stamp:
        return None
    if not isinstance(stamp, str):
        return None                       # strptime refused these with TypeError
    return _parse_ts_str(stamp)


# ---------------------------------------------------------------------------
# Event hub (one queue per SSE client)
# ---------------------------------------------------------------------------

class Hub:
    """Hands live events to the browsers (server-sent events): one queue per
    client."""
    def __init__(self, maxsize: int = 200) -> None:
        self._subs: List[queue.Queue] = []
        self._lock = threading.Lock()
        self.maxsize = maxsize
        self.published = 0

    def subscribe(self) -> queue.Queue:
        """A new client queue."""
        q: queue.Queue = queue.Queue(self.maxsize)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        """Drop a client queue."""
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    @property
    def clients(self) -> int:
        """How many clients listen."""
        with self._lock:
            return len(self._subs)

    def publish(self, event: str, data: Any) -> None:
        """Hand one event to every client; a stalled client loses it rather
        than holding up the others."""
        self.published += 1
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait((event, data))
            except queue.Full:
                # a stalled client loses events rather than blocking the game feed
                pass


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

APPROACH_FIXES = 6       # 18.12.2026: Status.json fixes kept for the approach's speed
GLIDE_BIT = 1 << 12      # Status.json Flags2: glide mode (plugin approach.GLIDE_BIT)
FILL_WINDOW_S = 15.0     # V1b: Status.json after a refuel synthesis = the full tank
SCAN_EVENTS = {"Scan", "FSSDiscoveryScan", "FSSAllBodiesFound", "SAAScanComplete",
               "FSSBodySignals", "SAASignalsFound", "ScanOrganic", "ScanBaryCentre",
               "CodexEntry"}
FIX_EVENTS = {"ApproachBody", "SupercruiseExit", "Touchdown", "Liftoff",
              "SAAScanComplete", "ScanOrganic", "Disembark", "Embark",
              "ApproachSettlement", "LeaveBody"}
# 26.12.2026: the events that name the planet or moon you are close to (last_near)
NEAR_EVENTS = {"ApproachBody", "Touchdown", "Liftoff", "Location"}


def on_surface(status: Dict[str, Any]) -> bool:
    """On the ground with a position (the live status's flags, flags2, lat): landed (Flags bit 1),
    in the SRV (bit 26) or on foot (Flags2 bit 0) - the surface map applies. Gliding or orbital
    cruise is not on the ground."""
    st = status or {}
    flags, flags2 = int(st.get("flags") or 0), int(st.get("flags2") or 0)
    return bool(st.get("lat") is not None and (flags & 2 or flags & (1 << 26) or flags2 & 1))


def _populated(e: Dict[str, Any]) -> bool:
    """FL (5.3.0): people live in the system (Population of the arrival)."""
    try:
        return int(e.get("Population") or 0) > 0
    except (TypeError, ValueError):
        return False


_LEGAL_KEY = re.compile("Crime|Notoriety|Wanted|Legal")


def legal_extra(st: Dict[str, Any]) -> Dict[str, Any]:
    """CMDR STATUS (5.3.0): Status.json keys about crime the FIS does not
    read yet (anything but LegalState) - shown as "new data seen"."""
    return {k: v for k, v in st.items() if k != "LegalState" and _LEGAL_KEY.search(k)}


# 5.4.0: game 4.5's bounties and fines of a scanned ship, by scope (ShipTargeted:
# the local unconfirmed ones from stage 2, the global ones from stage 3); the
# older Bounty field is gone since 4.5 and is read only should it still come
SHIP_TARGET_45 = (("global_bounty", "GlobalBounty"), ("global_fine", "GlobalFine"),
                  ("unconfirmed_faction_bounty", "LocalUnconfirmedFactionBounty"),
                  ("unconfirmed_faction_fine", "LocalUnconfirmedFactionFine"),
                  ("unconfirmed_power_bounty", "LocalUnconfirmedPowerBounty"),
                  ("unconfirmed_power_fine", "LocalUnconfirmedPowerFine"))


# A1: events after which the docking computer's music no longer counts - a docking,
# a launch, a new game session, a death, the game shut down (review 1)
MUSIC_END = ("Docked", "Undocked", "LoadGame", "Died", "Shutdown")
# 19.12.2026: a combat zone lasts from the drop into it until one of these (the cockpit displays
# hold still meanwhile, displaytarget.in_combat)
ZONE_END = ("SupercruiseEntry", "FSDJump", "CarrierJump", "Location", "Docked", "Died", "LoadGame", "Shutdown")


def empty_state() -> Dict[str, Any]:
    """The live state before the first journal line: no commander, ship,
    system, target ..."""
    return {
        "commander": None,
        "ship": {},
        "system": {},           # name, id64, pos, ts
        "target": None,         # FSDTarget: name, id64, star_class, remaining_jumps
        "unrouted": 0,          # WAYFINDER: FSDTargets since the last plotted route
        "panel_marked": [],     # WF2: systems selected since the arrival (the NAV panel sweep)
        "ship_target": None,    # ShipTargeted: the locked ship, as far as scanned (E5)
        "vehicle": None,        # surface vehicle out now: "SRV Rhino", "Nomad" ... (M2)
        "srv": None,            # V1: the vehicle out now - type, edition, fuel, cargo, position
        "srv_last": None,       # V1: the last vehicle trip, after docking / loss
        "ship_spot": None,      # V1: where the ship was last (lat/lon on a body)
        "suit": None,           # SuitLoadout: suit, class, mods, weapons (M5)
        "navroute": [],         # NavRoute.json hops
        "fuel": {},             # main, reservoir
        "status": {},           # Status.json, decoded
        "last_fix": None,       # body, body_id, system_id64, event, ts, lat/lon/alt
        "last_near": None,      # the planet or moon you were close to last: id64, body (PLANET)
        "jumping": None,        # StartJump hyperspace until FSDJump
        "pad": None,            # PoC B3: DockingGranted until down (fis/pads.py)
        "approach_fixes": [],   # 18.12.2026: the last Status.json fixes on a body (approach speed, sink rate)
        "approach_leg": {},     # 18.12.2026: where the game's glide began and ended (plugin approach.leg_edge)
        "activity": None,       # PoC B4: exploration / mining / trade / combat (fis/activity.py)
        "jumps": [],            # (distance ly, fuel used t) for the fuel model
        "drive_jumps": 0,       # 5.3: jumps since the ship's drive last changed (fsdmodel's check)
        "calib": None,          # CAL1 (5.3): the plugin's CalibrationBook state + "key", None without it
        "loadout": None,        # last Loadout event, full (modules, health, ammo)
        "alerts": [],           # ship alerts of this session: heat, breach, AFMU ...
        "combat_hits": {},      # M8: last time of each combat event (fis/combat.py)
        "music": None,          # A1 (5.4.0): the latest Music track, until Docked / Undocked
        "side": None,           # 19.12.2026: the side in a conflict from the last kill bond (TARGET)
        "combat_zone": None,    # 19.12.2026: {"type", "ts"} from the drop into a combat zone until ZONE_END
        "threat": None,         # 5.4: the plugin's threatwarn.Watch snapshot, None without it
        "journal": None,        # file being followed
        "last_event": None, "last_event_ts": None,
    }


# M5: the journal's localised suit names are sometimes left as "$...;"
SUITS = {"explorationsuit": "Artemis Suit", "utilitysuit": "Maverick Suit",
         "tacticalsuit": "Dominator Suit", "flightsuit": "Flight Suit"}
SUIT_MODS = {
    "suit_increasedbatterycapacity": "Improved Battery Capacity", "suit_nightvision": "Night Vision",
    "suit_increasedsprintduration": "Increased Sprint Duration", "suit_improvedjumpassist": "Improved Jump Assist",
    "suit_backpackcapacity": "Extra Backpack Capacity", "suit_increasedammoreserves": "Extra Ammo Capacity",
    "suit_improvedradar": "Enhanced Tracking", "suit_increasedo2capacity": "Increased Air Reserves",
    "suit_quieterfootsteps": "Quieter Footsteps", "suit_reducedtoolbatteryconsumption": "Reduced Tool Battery Usage",
    "suit_increasedmeleedamage": "Added Melee Damage", "suit_increasedshieldregen": "Faster Shield Regen",
    "suit_increasedarmour": "Damage Resistance"}


def suit_from(e: Dict[str, Any]) -> Dict[str, Any]:
    """SuitLoadout / SwitchSuitLoadout -> what the FIS shows on foot."""
    key = (e.get("SuitName") or "").lower()
    base, _, cls = key.partition("_class")
    name = e.get("SuitName_Localised") or ""
    if not name or name.startswith("$"):
        name = SUITS.get(base, base.replace("suit", " suit").strip().title() or "Suit")
    mods = [SUIT_MODS.get(m, m.replace("suit_", "").replace("_", " ")) for m in e.get("SuitMods") or []]
    weapons = [{"slot": m.get("SlotName"), "name": m.get("ModuleName_Localised") or m.get("ModuleName"),
                "class": m.get("Class"), "mods": len(m.get("WeaponMods") or [])}
               for m in e.get("Modules") or []]
    return {"name": name, "class": int(cls) if cls.isdigit() else None, "mods": mods,
            "loadout": e.get("LoadoutName"), "weapons": weapons}


def _drive_sig(e: Dict[str, Any]) -> str:
    """What makes the drive burn as it does: the FSD with its engineering and
    the guardian booster, from a Loadout (5.3)."""
    out = []
    for m in e.get("Modules") or []:
        it = str((m or {}).get("Item") or "").lower() if isinstance(m, dict) else ""
        if it and (m.get("Slot") == "FrameShiftDrive" or "guardianfsdbooster" in it):
            eng = m.get("Engineering") if isinstance(m.get("Engineering"), dict) else {}
            mods = sorted((str(x.get("Label")), str(x.get("Value"))) for x in eng.get("Modifiers") or []
                          if isinstance(x, dict))
            out.append(repr((it, mods)))
    return "|".join(sorted(out)) + _model_sig(e)


def _model_sig(e: Dict[str, Any]) -> str:
    """CAL1 (5.3): the plugin's own drive signature (fsdmodel) - a drive
    calibrated on its jumps is another one after a refit that changes the
    ship's mass or range, as in the plugin's deepspace.FuelState; '' where
    the plugin's modules are not loaded (then the modules alone count)."""
    try:
        from .model import plugin
        mk = getattr(plugin().deepspace, "drive_from_loadout", None)
        d = mk(e) if mk is not None else None
    except Exception:          # no plugin folder configured (tests, a broken install): the modules alone
        return ""
    return "|" + repr(d.signature()) if d is not None else ""


def _calibration_book() -> Any:
    """CAL1 (5.3): a new deepspace.CalibrationBook of the plugin, None where
    the plugin's modules are not loaded or older than 5.3."""
    try:
        from .model import plugin
        book = getattr(plugin().deepspace, "CalibrationBook", None)
        return book() if book is not None else None
    except Exception:          # no plugin folder configured (tests, a broken install)
        return None


def _threat_watch() -> Any:
    """5.4: a new threatwarn.Watch of the plugin, None where the plugin's
    modules are not loaded or older than 5.4."""
    try:
        from .model import plugin
        mod = getattr(plugin(), "threatwarn", None)
        return mod.Watch() if mod is not None else None
    except Exception:          # no plugin folder configured (tests, a broken install)
        return None


def _jump_point(ship: Dict[str, Any], d: float, u: float, level_after: Any) -> List[float]:
    """One jump for the fuel model: [ly, t] and, with the Loadout's unladen
    mass, the ship's mass before the jump (unladen + fuel before + cargo, SK2)."""
    try:
        if ship.get("unladen") and level_after is not None:
            return [d, u, float(ship["unladen"]) + float(level_after) + u + float(ship.get("cargo_t") or 0.0)]
    except (TypeError, ValueError):
        pass
    return [d, u]


def _target_bounties(e: Dict[str, Any]) -> Dict[str, Any]:
    """Game 4.5 (Law & Disorder): ShipTargeted stage 3 no longer sends
    "Bounty". It sends GlobalBounty, GlobalFine and the local unconfirmed
    faction and power values instead. -> {"bounty", "fine", "unconfirmed"},
    only the keys the event carries; an old "Bounty" keeps its place."""
    out: Dict[str, Any] = {}
    if e.get("Bounty") is None and isinstance(e.get("GlobalBounty"), (int, float)):
        out["bounty"] = e["GlobalBounty"]
    if isinstance(e.get("GlobalFine"), (int, float)):
        out["fine"] = e["GlobalFine"]
    local = [e[k] for k in ("LocalUnconfirmedFactionBounty", "LocalUnconfirmedFactionFine",
                            "LocalUnconfirmedPowerBounty", "LocalUnconfirmedPowerFine")
             if isinstance(e.get(k), (int, float))]
    if local:
        out["unconfirmed"] = sum(local)
    return out


SYNTH_GRADES = ("basic", "standard", "premium")


def synth_recipe(name: Any) -> Optional[str]:
    """A Synthesis Name without its grade, lower case: "Cannon Ammo Standard" -> "cannon ammo"."""
    words = str(name or "").strip().lower().split()
    if words and words[-1] in SYNTH_GRADES:
        words = words[:-1]
    return " ".join(words) or None


class LiveTracker:
    """Owns the live state. `feed()` and `feed_status()` are pure enough to
    unit-test; `start()` runs the polling thread against real files."""

    def __init__(self, journal_dir: str, hub: Optional[Hub] = None,
                 poll_s: float = 0.5) -> None:
        self.journal_dir = journal_dir
        self.hub = hub or Hub()
        self.poll_s = poll_s
        self._lock = threading.RLock()
        self.state = empty_state()
        self.activity = activity.Activity()     # PoC B4
        self._file: Optional[str] = None
        self._offset = 0
        self._partial = b""
        self._status_sig: Optional[tuple] = None
        self._nav_sig: Optional[tuple] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._replaying = False
        self.errors = 0
        self._jumps_by_ship: Dict[Any, List[Any]] = {}     # fuel model per ship
        self._drive_by_ship: Dict[Any, List[Any]] = {}     # 5.3: [drive signature, jumps since]
        self._jump_ship: Any = None
        self.threat: Any = _threat_watch()     # 5.4: the threat warning's state machine, None without it
        self._threat_last: Optional[float] = None   # BW16: time of the last event fed (a re-read is skipped)
        self._threat_mark: Optional[float] = None   # BW19: set only while a rewritten journal is re-read
        self._threat_fid: Any = None                # BW17: the commander the Watch has seen
        self._book: Any = False            # CAL1: the CalibrationBook, made at the first Loadout
        # SK3: fuel model resets by ship key (learnreset.fuel_since), set
        # before prime(); jumps before a ship's reset are not learnt
        self.fuel_since: Dict[Any, float] = {}
        # watchdog: when the polling last ran, how often the game rewrote the
        # journal under the same name (06.11.2026: after a lost connection the
        # game started the file anew; reading on at the old offset, past the
        # new end, the FIS heard nothing until it was restarted)
        self._head: Optional[bytes] = None
        self.last_poll = 0.0
        self.rewrites = 0

    # ---------------------------------------------------------------- api
    def _fuel_ship(self, e: Dict[str, Any]) -> None:
        """The fuel model learns per ship: the jumps of another ship - or of
        the other commander's - burn differently (caller holds the lock).
        SK2: a Loadout adds the unladen-mass step (50 t), as the plugin's
        deepspace.FuelState does; a LoadGame keeps the step of the same ship."""
        name = e.get("Commander") if e.get("event") == "LoadGame" else None
        key: tuple = (name or self.state.get("commander"), e.get("ShipID"))
        cur = getattr(self, "_jump_ship", None)
        unladen = e.get("UnladenMass") if e.get("event") == "Loadout" else None
        if unladen:
            key = key + (int(round(float(unladen) / 50.0)),)
        elif cur is not None and tuple(cur[:2]) == key:
            return
        if key == cur:
            return
        if cur is not None:
            self._jumps_by_ship[cur] = self.state["jumps"]
        self._jump_ship = key
        self.state["fuel_ship"] = list(key)
        self.state["jumps"] = list(self._jumps_by_ship.get(key, []))

    def _drive_count(self, e: Dict[str, Any]) -> None:
        """5.3: the jumps made since the ship's drive (the FSD, its engineering,
        the guardian booster) last changed - the window the drive's formula is
        judged on, as the plugin's deepspace.FuelState does; older jumps of
        the same ship would condemn a new drive (caller holds the lock)."""
        key = tuple(self._jump_ship or ())
        seen = self._drive_by_ship.get(key)
        if e.get("event") == "Loadout":
            sig = _drive_sig(e)
            if seen is None or seen[0] != sig:
                seen = self._drive_by_ship[key] = [sig, 0]
        self.state["drive_jumps"] = seen[1] if seen else 0

    def _calib_ship(self, e: Dict[str, Any]) -> None:
        """CAL1: a Loadout or LoadGame for the calibration book - the same
        rules as the plugin (deepspace.CalibrationBook; caller holds the lock)."""
        if self._book is False:
            self._book = _calibration_book()
        if self._book is None:
            return
        cmdr = self.state.get("commander")
        if e.get("event") == "Loadout":
            self._book.loadout(cmdr, e)
        else:
            self._book.ship(e.get("Commander") or cmdr, e.get("ShipID"))
        self._calib_state()

    def _calib_jump(self, point: List[float], ts: Optional[float]) -> None:
        """CAL1: one learnt jump for the calibration book (caller holds the lock)."""
        if self._book:
            self._book.jump(point[0], point[1], point[2] if len(point) > 2 else None, ts)
            self._book.drain()               # the plugin stores first calibrations, not the FIS
            self._calib_state()

    def _calib_state(self) -> None:
        self.state["calib"] = dict(self._book.state(), key=self._book.key)

    def _drive_jump(self) -> None:
        """One more jump with the ship's current drive (caller holds the lock)."""
        seen = self._drive_by_ship.get(tuple(self._jump_ship or ()))
        if seen is not None:
            seen[1] += 1
            self.state["drive_jumps"] = seen[1]

    def reset_fuel(self, ts: float) -> Optional[List[Any]]:
        """SK3: forget the fuel jumps of the current ship; returns its key
        (None without a ship)."""
        with self._lock:
            key = self._jump_ship
            if key is None:
                return None
            self.fuel_since[tuple(key)] = float(ts)
            self.state["jumps"] = []
            return list(key)

    def snapshot(self) -> Dict[str, Any]:
        """A deep copy of the live state, safe to read in another thread."""
        with self._lock:
            return copy.deepcopy(self.state)

    def _emit(self, event: str, data: Any) -> None:
        if not self._replaying:
            self.hub.publish(event, data)

    # ---------------------------------------------------------- journal
    def feed(self, e: Dict[str, Any]) -> Optional[str]:
        """Apply one journal entry. Returns the SSE event name it caused."""
        ev = e.get("event")
        ts = parse_ts(e.get("timestamp"))
        s = self.state
        out: Optional[str] = None
        with self._lock:
            s["last_event"], s["last_event_ts"] = ev, ts
            if ev in ("LoadGame", "Loadout") and e.get("ShipID") is not None:
                self._fuel_ship(e)
                self._drive_count(e)
                self._calib_ship(e)
            elif ev == "Cargo" and e.get("Vessel", "Ship") == "Ship" and e.get("Count") is not None:
                s["ship"]["cargo_t"] = e.get("Count")        # SK2: the mass of a jump
            handler = _FEED.get(ev)
            if handler is not None:
                out = handler(self, s, e, ev, ts)
            if pads.feed(s, ev, e, ts) and out is None:
                out = "status"
            if self.activity.feed(ev, e, ts):
                s["activity"] = self.activity.state(ts or time.time())
                out = out or "status"
            out = self._after_event(s, e, ev, ts, out)
        if out:
            self._emit(out, {"event": ev, "ts": ts,
                             "system_id64": self.state["system"].get("id64")})
        return out

    def _after_event(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float],
                     out: Optional[str]) -> Optional[str]:
        """What every event may change besides its own handler: a vehicle lost
        with the ship, combat hits, the reference fix, the scan view."""
        if ev == "Died" and s.get("srv"):
            s["vehicle"] = None
            self._srv_end(s, ts, "lost")
        if combat.note_event(s.setdefault("combat_hits", {}), e, ts):
            out = out or "status"
        if ev in FIX_EVENTS:
            fx = self._fix_from(e, ts)
            if fx:
                s["last_fix"] = fx
                out = out or "status"
        if ev in NEAR_EVENTS:
            self._near_event(s, e, ev)
        if ev in MUSIC_END and s.get("music"):
            s["music"] = None      # A1: a docking, a launch or a new session ends the music before it
            out = out or "status"
        if self._combat_zone(s, e, ev, ts):
            out = out or "status"
        if self._threat_feed(s, e, ev, ts):
            out = out or "status"
        if ev in SCAN_EVENTS:
            out = "scan"
        return out

    @staticmethod
    def _near_event(s: Dict[str, Any], e: Dict[str, Any], ev: Any) -> None:
        """The planet or moon an event puts you close to (last_near). A Location counts only on the
        ground (with a latitude); an FIS started after the orbit knows it from here."""
        sid = e.get("SystemAddress") or s["system"].get("id64")
        if e.get("Body") and sid and (ev != "Location" or e.get("Latitude") is not None):
            s["last_near"] = {"id64": sid, "body": e["Body"]}

    @staticmethod
    def _combat_zone(s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> bool:
        """19.12.2026: the drop into a combat zone (SupercruiseDestinationDrop "$Warzone_...") starts
        one, ZONE_END ends it; True when it changed."""
        if ev == "SupercruiseDestinationDrop" and str(e.get("Type") or "").startswith("$Warzone_"):
            s["combat_zone"] = {"type": e.get("Type_Localised") or e.get("Type"), "ts": ts}
            return True
        if ev in ZONE_END and s.get("combat_zone"):
            s["combat_zone"] = None
            return True
        return False

    def _threat_feed(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> bool:
        """5.4: one event for the threat Watch; True when its snapshot changed (caller holds the lock).
        While a rewritten journal is re-read (BW19), events older than the mark were fed before and are
        skipped; live tailing never drops one (the PC clock may step back). Another commander's LoadGame
        starts a fresh Watch, so the history is the current commander's."""
        if self.threat is None or ts is None:
            return False
        if self._threat_mark is not None and ts < self._threat_mark:
            return False
        if ev == "LoadGame":
            self._threat_commander(e.get("FID"))
        self._threat_last = ts if self._threat_last is None else max(self._threat_last, ts)
        changed = self.threat.feed(ev, e, ts)
        if changed or ev == "LoadGame":
            s["threat"] = self.threat.snapshot()      # a LoadGame resets hull and shields
        return changed

    def _threat_commander(self, fid: Any) -> None:
        """A LoadGame's FID: a different commander gets a fresh Watch and a fresh time guard."""
        if fid is not None and self._threat_fid is not None and fid != self._threat_fid:
            self.threat = _threat_watch()
            self._threat_last = self._threat_mark = None
        if fid is not None:
            self._threat_fid = fid

    def _on_commander(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The commander's name."""
        out: Optional[str] = None
        s["commander"] = e.get("Name")
        return out

    def _on_load_game(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A new game session: commander, ship, fuel; no lock, no vehicle."""
        out: Optional[str] = None
        s["commander"] = e.get("Commander") or s["commander"]
        s["ship_target"] = None      # new game session: no lock yet
        s["vehicle"] = None
        self._srv_end(s, ts, "session")
        s["ship"].update(type=e.get("Ship"), name=e.get("ShipName"),
                         ident=e.get("ShipIdent"))
        if e.get("FuelCapacity"):
            s["ship"]["fuel_capacity"] = e.get("FuelCapacity")
        if e.get("FuelLevel") is not None:
            s["fuel"]["main"] = e.get("FuelLevel")
        out = "status"
        return out

    def _on_loadout(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The ship's loadout: type, name, jump range, hull, tanks."""
        out: Optional[str] = None
        s["loadout"] = e
        fc = e.get("FuelCapacity") or {}
        fsd = next((m.get("Item") for m in e.get("Modules") or [] if m.get("Slot") == "FrameShiftDrive"), None)
        s["ship"].update(type=e.get("Ship"), name=e.get("ShipName"),
                         ident=e.get("ShipIdent"),
                         unladen=e.get("UnladenMass"), fsd=fsd,
                         max_jump=e.get("MaxJumpRange"),
                         hull=e.get("HullHealth"), hull_ts=ts, hull_src="loadout",
                         fuel_capacity=fc.get("Main") if isinstance(fc, dict) else fc,
                         reserve_capacity=fc.get("Reserve") if isinstance(fc, dict) else None)
        out = "status"
        return out

    def _on_arrival(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """In a system: position, fuel used by the jump, the reference fix."""
        out: Optional[str] = None
        new_id = e.get("SystemAddress")
        changed = new_id != s["system"].get("id64")
        jp = s.get("jumping") or {}
        # KOMFORT: only a hyperspace jump's StartJump names the arrival star (same address); the
        # FSDJump, Location and CarrierJump events carry no StarClass
        star_class = jp.get("star_class") if ev == "FSDJump" and jp.get("id64") == new_id else None
        if not star_class and not changed:
            star_class = s["system"].get("star_class")          # a Location in the same system keeps it
        s["system"] = {"name": e.get("StarSystem"), "id64": new_id, "star_class": star_class or None,
                       "pos": star_pos(e.get("StarPos")), "ts": ts,
                       "populated": _populated(e),        # FL (5.3.0): the bubble needs no tasks
                       # CMDR STATUS (5.3.0): the game's own words for the security and government
                       "security": e.get("SystemSecurity_Localised") or e.get("SystemSecurity"),
                       "government": e.get("SystemGovernment_Localised") or e.get("SystemGovernment")}
        if changed or ev == "FSDJump":
            s["panel_marked"] = []        # WF2: a new place, a new panel sweep
        if ev == "FSDJump":
            if e.get("FuelLevel") is not None:
                s["fuel"]["main"] = e.get("FuelLevel")
            d, u = e.get("JumpDist"), e.get("FuelUsed")
            cut = self.fuel_since.get(tuple(self._jump_ship or ()))
            # a supercharged jump (FSD injection, neutron star) is not the drive's own burn
            if d and u and not e.get("BoostUsed") and not (cut is not None and ts is not None and ts < cut):
                s["jumps"].append(_jump_point(s["ship"], float(d), float(u), e.get("FuelLevel")))
                del s["jumps"][:-60]
                self._drive_jump()
                self._calib_jump(s["jumps"][-1], ts)
        s["jumping"] = None
        s["ship_target"] = None      # a lock never survives a jump
        if s["target"] and s["target"].get("id64") == new_id:
            s["target"] = None
        if e.get("BodyID") is not None and e.get("BodyType") not in (None, "Star", "Null") \
                and ev != "FSDJump":
            s["last_fix"] = {"body": e.get("Body"), "body_id": e.get("BodyID"),
                             "system_id64": new_id, "event": ev, "ts": ts}
        elif changed or ev == "FSDJump":
            # arrival: the fix is the arrival star (resolved by the model)
            s["last_fix"] = {"body": None, "body_id": None,
                             "system_id64": new_id, "event": ev, "ts": ts}
        out = "jump"
        return out

    def _on_start_jump(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A hyperspace jump starts: where to, and its star class."""
        out: Optional[str] = None
        if e.get("JumpType") == "Hyperspace":
            s["jumping"] = {"name": e.get("StarSystem"), "id64": e.get("SystemAddress"),
                            "star_class": e.get("StarClass"), "ts": ts}
            if s["target"] and s["target"].get("id64") == e.get("SystemAddress"):
                s["target"]["star_class"] = e.get("StarClass")
            out = "target"
        return out

    def _on_suit(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The suit worn on foot."""
        out: Optional[str] = None
        s["suit"] = suit_from(e)
        return out

    def _on_launch(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """An SRV or the Nomad launched: a new trip."""
        out: Optional[str] = None
        s["vehicle"] = (e.get("SRVType_Localised") or e.get("VesselType_Localised")
                        or e.get("SRVType") or e.get("VesselType") or "SRV")
        typ = e.get("SRVType") or e.get("VesselType") or ""
        s["srv"] = {"type": typ, "name": s["vehicle"],
                    # the ARX edition it was bought in (galactic, stellar ...),
                    # not a fitting - the journal names no modules
                    "edition": e.get("Loadout"), "id": e.get("ID"),
                    "nomad": typ.startswith("lander") or ev == "LaunchVessel",
                    "since": ts, "ship_spot": s.get("ship_spot"),
                    "fuel": None, "fuel_start": None, "cargo": 0,
                    "refined": {}, "materials": 0, "samples": 0, "landings": 0,
                    "flying": None, "on_foot": False, "pos": None, "flags": 0,
                    "pips": None, "fire_group": None}
        out = "status"
        return out

    def _on_vehicle_end(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The vehicle is back aboard or lost: the trip ends."""
        out: Optional[str] = None
        s["vehicle"] = None
        self._srv_end(s, ts, "docked" if ev.startswith("Dock") else "lost")
        out = "status"
        return out

    def _on_synthesis(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A refuel synthesis in the vehicle; an ammunition synthesis in the
        ship (19.12.2026): its recipe without the grade, e.g. "cannon ammo",
        and when - shipview.ammo_now fills the weapons it feeds."""
        out: Optional[str] = None
        recipe = synth_recipe(e.get("Name"))
        if recipe and "ammo" in recipe.split():
            s["ship"].setdefault("synth", {})[recipe] = ts
            return "status"
        if not (s.get("srv") and (e.get("Name") or "").strip().lower().startswith("fuel ")):
            return None
        # V1b: a refuel synthesis fills the vehicle's tank at once - the
        # next Status.json reading is the full tank (vehicletanks.py)
        s["srv"]["fill_at"] = ts
        out = "status"
        return out

    def _on_srv_event(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """What happens during a vehicle trip."""
        out: Optional[str] = None
        if not s.get("srv"):
            return None
        v = s["srv"]
        if ev == "MiningRefined":
            m = e.get("Type_Localised") or e.get("Type") or "?"
            v["refined"][m] = v["refined"].get(m, 0) + 1
        elif ev == "Cargo" and e.get("Vessel") == "SRV" and e.get("Count") is not None:
            v["cargo"] = e.get("Count")
        elif ev == "ScanOrganic":
            v["samples"] += 1
        elif ev == "MaterialCollected":
            v["materials"] += int(e.get("Count") or 1)
        elif ev in ("Disembark", "Embark") and e.get("SRV"):
            v["on_foot"] = ev == "Disembark"
        elif ev in ("Touchdown", "Liftoff") and v["nomad"] and e.get("PlayerControlled"):
            v["flying"] = ev == "Liftoff"
            if ev == "Touchdown":
                v["landings"] += 1
        out = "status"
        return out

    def _on_music(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A1: the latest music track - "DockingComputer" while the docking
        computer flies the ship (SHIP / LAMPS: AUTODOCK)."""
        track = e.get("MusicTrack")
        if s.get("music") == track:
            return None
        s["music"] = track
        return "status"

    def _on_ship_targeted(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A ship locked and scanned, stage by stage."""
        out: Optional[str] = None
        s["ship_target"] = self._ship_target(e, s.get("ship_target"), ts)
        out = "target"
        return out

    def _on_target_gone(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A target lock ends."""
        out: Optional[str] = None
        if not s.get("ship_target"):
            return None
        s["ship_target"] = None
        out = "target"
        return out

    def _on_fsd_target(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The jump target picked."""
        out: Optional[str] = None
        s["target"] = {"name": e.get("Name"), "id64": e.get("SystemAddress"),
                       "star_class": e.get("StarClass"),
                       "remaining_jumps": e.get("RemainingJumpsInRoute"),
                       "source": "FSDTarget", "ts": ts}
        s["unrouted"] = (s.get("unrouted") or 0) + 1
        marked = s.setdefault("panel_marked", [])
        if e.get("Name") and e.get("Name") not in marked and len(marked) < 500:
            marked.append(e.get("Name"))
        out = "target"
        return out

    def _on_navroute(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """A route plotted."""
        out: Optional[str] = None
        if e.get("Route"):
            s["navroute"] = self._hops(e["Route"])
            if len(e["Route"]) > 1:
                s["unrouted"] = 0         # a route plotted: the galaxy map works
                s["route_ts"] = ts        # WF3: WAYFINDER "out of the region" reached
        else:
            # 20.12.2026: the game's event never carries the route (it is in NavRoute.json);
            # the event itself says a route was plotted - the galaxy map works here
            s["unrouted"] = 0
            s["route_ts"] = ts
            if not self._replaying:
                self._read_navroute(force=True)
        out = "target"
        return out

    def _on_navroute_clear(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The route cleared."""
        out: Optional[str] = None
        s["navroute"] = []
        out = "target"
        return out

    def _on_fuel_scoop(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """Fuel scooped."""
        out: Optional[str] = None
        if e.get("Total") is not None:
            s["fuel"]["main"] = e.get("Total")
        out = "status"
        return out

    def _on_reservoir(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The reservoir refilled from the main tank."""
        out: Optional[str] = None
        s["fuel"]["main"] = e.get("FuelMain")
        s["fuel"]["reservoir"] = e.get("FuelReservoir")
        return out

    def _on_hull(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """The ship's hull took damage."""
        out: Optional[str] = None
        # the ship's hull (not a fighter's): Health 0..1
        if e.get("PlayerPilot") and not e.get("Fighter") and e.get("Health") is not None:
            s["ship"].update(hull=e.get("Health"), hull_ts=ts, hull_src="damage")
            out = "status"
        return out

    def _on_harm(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """19.12.2026: after this the hull and the modules may differ from the last reading (shields down, repair
        limpets, heat or jet cone damage, a breach) - the game wrote no HullDamage in a whole war-zone fight."""
        s["ship"]["harm_ts"] = ts
        return "status"

    def _on_rearm(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """19.12.2026: BuyAmmo fills every weapon; the game writes no new Loadout for it."""
        s["ship"]["rearm_ts"] = ts
        return "status"

    def _on_fire(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """19.12.2026: a kill or an attack means shots - the game writes no event for a shot, so the ammunition
        known from the Loadout or the last rearm is only an upper bound from here on."""
        s["ship"]["fire_ts"] = ts
        return "status"

    def _on_bond(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """19.12.2026: a kill bond is a shot, and it tells the commander's side in this system's conflict
        (TARGET marks a locked ship as ally or enemy)."""
        if e.get("AwardingFaction") and e.get("VictimFaction"):
            s["side"] = {"system": (s.get("system") or {}).get("name"), "ally": e["AwardingFaction"],
                         "enemy": e["VictimFaction"], "ts": ts}
        return self._on_fire(s, e, ev, ts)

    def _on_shields(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """Shields up or down."""
        out: Optional[str] = None
        s["ship"]["shields_up"] = bool(e.get("ShieldsUp"))
        if not s["ship"]["shields_up"]:
            self._on_harm(s, e, ev, ts)
        out = "status"
        return out

    def _on_alert(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """An alert for the cockpit view (the last 40)."""
        out: Optional[str] = None
        s["alerts"].append({"event": ev, "ts": ts,
                            "module": e.get("Module_Localised") or e.get("Module"),
                            "module_key": e.get("Module"),
                            "health": e.get("Health"), "full": e.get("FullyRepaired")})
        del s["alerts"][:-40]
        if ev in ("HeatDamage", "CockpitBreached"):
            self._on_harm(s, e, ev, ts)
        elif ev == "AfmuRepairs":
            s["ship"]["repair_ts"] = ts
        out = "status"
        return out

    def _on_repair(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """Repaired or docked: a breach is history."""
        out: Optional[str] = None
        # repaired / docked: a breach is history now
        s["alerts"] = [a for a in s["alerts"] if a["event"] != "CockpitBreached"]
        if ev in ("RepairAll", "Repair"):
            s["ship"]["repair_ts"] = ts
        raw = e.get("Items")
        if not isinstance(raw, list):
            raw = [e.get("Item")]                       # older journals: one Item (audit 5.5.1 F-1)
        items = [str(i).casefold() for i in raw if i]
        if ev == "RepairAll" or (ev == "Repair" and ("hull" in items or "all" in items)):
            s["ship"].update(hull=1.0, hull_ts=ts, hull_src="repair")
        return out

    def _on_refuel(self, s: Dict[str, Any], e: Dict[str, Any], ev: Any, ts: Optional[float]) -> Optional[str]:
        """Refuelled."""
        out: Optional[str] = None
        if not s["ship"].get("fuel_capacity"):
            return None
        if ev == "RefuelAll":
            s["fuel"]["main"] = s["ship"]["fuel_capacity"]
        out = "status"
        return out

    @staticmethod
    def _srv_end(s: Dict[str, Any], ts: Optional[float], how: str) -> None:
        """V1: the trip is over - keep it as the last one (docked or lost)."""
        v = s.get("srv")
        if v is not None:
            s["srv_last"] = dict(v, ended=ts, how=how)
        s["srv"] = None

    @staticmethod
    def _ship_target(e: Dict[str, Any], prev: Optional[Dict[str, Any]],
                     ts: Optional[float]) -> Optional[Dict[str, Any]]:
        """ShipTargeted -> what the scan has revealed so far. Game 4.5 sends
        one event per scan stage:

          1  the ship and its Faction
          2  shield and hull, LegalStatus, LocalUnconfirmedFaction{Fine,Bounty}
             (police may give the PilotName here already)
          3  PilotName, PilotRank, GlobalFine, GlobalBounty

        The older Bounty field is gone. Later stages of the same ship keep
        what earlier ones told; a lower stage is another ship (T4)."""
        if not e.get("TargetLocked"):
            return None
        ship_key = e.get("Ship")
        # T4 (live flight 11.12.): a lower scan stage than the one kept is a
        # new target - a second ship of the same type, not the first one again
        stage, kept = e.get("ScanStage"), (prev or {}).get("stage")
        fresh = isinstance(stage, int) and isinstance(kept, int) and stage < kept
        out: Dict[str, Any] = {}
        if prev and not fresh and prev.get("ship_key") == ship_key and \
                (e.get("PilotName") is None or prev.get("pilot_key") in (None, e.get("PilotName"))):
            out.update(prev)
        out.update({"ship_key": ship_key, "ts": ts,
                    "ship": e.get("Ship_Localised") or (ship_key or "").replace("_", " ").title(),
                    "stage": e.get("ScanStage")})
        for key, src in (("pilot", "PilotName_Localised"), ("pilot_key", "PilotName"),
                         ("rank", "PilotRank"), ("faction", "Faction"),
                         ("legal", "LegalStatus"), ("bounty", "Bounty"), ("power", "Power"),
                         ("squadron", "SquadronID")):
            if e.get(src) is not None:
                out[key] = e.get(src)
        out.update(_target_bounties(e))
        if out.get("pilot") is None and out.get("pilot_key"):
            out["pilot"] = out["pilot_key"]
        for key, src in (("shield", "ShieldHealth"), ("hull", "HullHealth")):
            if e.get(src) is not None:
                out[key] = float(e.get(src)) / 100.0       # journal: 0..100
        for key, src in SHIP_TARGET_45:                    # game 4.5: by scope, stages 2 and 3
            if isinstance(e.get(src), (int, float)) and not isinstance(e.get(src), bool):
                out[key] = e.get(src)
        if e.get("Subsystem"):
            out["subsystem"] = e.get("Subsystem_Localised") or e.get("Subsystem")
            out["subsystem_health"] = (float(e["SubsystemHealth"]) / 100.0
                                       if e.get("SubsystemHealth") is not None else None)
        # 5.6.0: every subsystem cycled through is kept for this ship (targetmods)
        mods = targetmods.note(out.get("modules"), e)
        if mods:
            out["modules"] = mods
        return out

    def _fix_from(self, e: Dict[str, Any], ts: Optional[float]) -> Optional[Dict[str, Any]]:
        ev = e.get("event")
        sysid = e.get("SystemAddress") or self.state["system"].get("id64")
        if ev == "LeaveBody":
            # leaving a body keeps it as the last reference, just re-stamps it
            fx = self.state.get("last_fix")
            if fx and fx.get("body_id") == e.get("BodyID"):
                return dict(fx, event=ev, ts=ts)
            return None
        if ev == "ScanOrganic":
            bid = e.get("Body")
            return {"body": None, "body_id": bid if isinstance(bid, int) else None,
                    "system_id64": sysid, "event": ev, "ts": ts}
        name = e.get("Body") or e.get("BodyName")
        bid = e.get("BodyID")
        if name is None and bid is None:
            return None
        fx = {"body": name, "body_id": bid, "system_id64": sysid, "event": ev, "ts": ts}
        for k_src, k in (("Latitude", "lat"), ("Longitude", "lon")):
            if e.get(k_src) is not None:
                fx[k] = e.get(k_src)
        return fx

    @staticmethod
    def _hops(route: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{"name": h.get("StarSystem"), "id64": h.get("SystemAddress"),
                 "pos": star_pos(h.get("StarPos")), "star_class": h.get("StarClass")}
                for h in route]

    # ------------------------------------------------------------ status
    @staticmethod
    def _approach_motion(s: Dict[str, Any], prev: Optional[Dict[str, Any]], new: Dict[str, Any]) -> None:
        """18.12.2026: what the approach aid needs of the motion - the FIS keeps
        no plugin state: the last APPROACH_FIXES fixes on a body (the plugin's
        approach.Track makes ground speed and sink rate of them) and where the
        game's glide (Flags2 GLIDE_BIT) began and ended, as approach.leg_edge
        keeps it - its beginning starts a new leg. Times are when the FIS read
        Status.json (its own timestamp has whole seconds only)."""
        fix = None
        if new.get("body_name") and None not in (new.get("lat"), new.get("lon"), new.get("alt")):
            fix = {"body": new["body_name"], "lat": new["lat"], "lon": new["lon"], "alt": new["alt"],
                   "t": time.time()}
            s["approach_fixes"] = (s.get("approach_fixes") or [])[1 - APPROACH_FIXES:] + [fix]
        else:
            s["approach_fixes"] = []
        on = bool(new.get("flags2", 0) & GLIDE_BIT)
        if on != bool(int((prev or {}).get("flags2") or 0) & GLIDE_BIT):
            s["approach_leg"] = {"begin": fix, "end": None} if on else dict(s.get("approach_leg") or {}, end=fix)

    def feed_status(self, st: Dict[str, Any]) -> Optional[str]:
        """Apply a parsed Status.json."""
        if not st or st.get("event") != "Status":
            return None
        ts = parse_ts(st.get("timestamp"))
        with self._lock:
            s = self.state
            prev = s["status"]
            dest = st.get("Destination") or None
            new = {"ts": ts, "flags": int(st.get("Flags") or 0),
                   "flags2": int(st.get("Flags2") or 0),
                   "gui_focus": st.get("GuiFocus"),
                   "lat": st.get("Latitude"), "lon": st.get("Longitude"),
                   "alt": st.get("Altitude"), "heading": st.get("Heading"),
                   "body_name": st.get("BodyName"),
                   "radius": st.get("PlanetRadius"),
                   "destination": ({"system": dest.get("System"), "body": dest.get("Body"),
                                    "name": dest.get("Name_Localised") or dest.get("Name"),
                                    # T3: the raw key - a USS's type is only there ("$USS_<Type>;")
                                    "name_key": dest.get("Name")}
                                   if dest else None),
                   "legal": st.get("LegalState"), "legal_extra": legal_extra(st),
                   "pips": st.get("Pips"), "cargo": st.get("Cargo"),
                   "balance": st.get("Balance"), "fire_group": st.get("FireGroup"),
                   # on foot (Odyssey): suit oxygen and health 0..1, temperature K, gravity g
                   "oxygen": st.get("Oxygen"), "health": st.get("Health"),
                   "temp_k": st.get("Temperature"), "gravity": st.get("Gravity")}
            fuel = st.get("Fuel") or {}
            in_srv = bool(new["flags"] & (1 << 26))
            if fuel and in_srv:
                self._status_in_vehicle(s, st, new, fuel, ts)
            elif fuel:
                s["fuel"]["main"] = fuel.get("FuelMain", s["fuel"].get("main"))
                s["fuel"]["reservoir"] = fuel.get("FuelReservoir", s["fuel"].get("reservoir"))
            if new["flags"] & (1 << 24) and new["lat"] is not None and not in_srv:
                s["ship_spot"] = {"body": new["body_name"], "lat": new["lat"], "lon": new["lon"],
                                  "radius": new["radius"], "landed": bool(new["flags"] & 2), "ts": ts}
            if s.get("srv") and new["flags2"] & 1:
                s["srv"]["on_foot"] = True        # left the vehicle (Nomad: sampling on foot)
            self._approach_motion(s, prev, new)
            s["status"] = new
            if self.threat is not None and self.threat.status(new["flags"]):
                s["threat"] = self.threat.snapshot()
            if new["body_name"] and new["lat"] is not None:
                if s["system"].get("id64"):
                    s["last_near"] = {"id64": s["system"]["id64"], "body": new["body_name"]}
                fx = s.get("last_fix") or {}
                same = fx.get("body") == new["body_name"]
                s["last_fix"] = {"body": new["body_name"],
                                 "body_id": fx.get("body_id") if same else None,
                                 "system_id64": s["system"].get("id64"),
                                 "event": "Status", "ts": ts,
                                 "lat": new["lat"], "lon": new["lon"], "alt": new["alt"]}
            dest_changed = (prev.get("destination") != new["destination"])
            # 5.4.0: when the destination was picked (Status.json has no own time for it)
            new["dest_ts"] = (ts if new["destination"] else None) if dest_changed else prev.get("dest_ts")
        fx = self.state.get("last_fix") or {}
        self._emit("status", {"ts": ts, "gui_focus": new["gui_focus"], "flags": new["flags"],
                              "fuel": dict(self.state["fuel"]),
                              "fix": fx.get("body") or fx.get("body_id"),
                              "on_surface": on_surface(new)})
        if dest_changed:
            self._emit("target", {"ts": ts, "destination": new["destination"]})
        return "status"

    def _status_in_vehicle(self, s: Dict[str, Any], st: Dict[str, Any], new: Dict[str, Any],
                           fuel: Dict[str, Any], ts: Optional[float]) -> None:
        """Status.json in the SRV or Nomad: its Fuel block is the vehicle's tank."""
        # V1: in the SRV / Nomad the Fuel block is the VEHICLE's (main 0,
        # reservoir = its tank) - it used to empty the ship's tank on screen
        v = s.get("srv")
        last = s.get("srv_last") or {}
        # Status.json lags the journal: the snapshots right after DockSRV
        # still say "in the SRV" - no phantom vehicle from those
        just_docked = (last.get("ended") is not None and ts is not None
                       and ts - last["ended"] < 20)
        if v is None and not just_docked:
            v = s["srv"] = {"type": "", "name": s.get("vehicle"), "edition": None, "id": None,
                            "nomad": False, "since": ts, "ship_spot": s.get("ship_spot"),
                            "fuel": None, "fuel_start": None, "cargo": 0, "refined": {},
                            "materials": 0, "samples": 0, "landings": 0, "flying": None,
                            "on_foot": False, "pos": None, "flags": 0, "pips": None,
                            "fire_group": None}
        if v is not None:
            r = fuel.get("FuelReservoir")
            if r is not None:
                v["fuel"] = r
                if v["fuel_start"] is None:
                    v["fuel_start"] = r
                fa = v.get("fill_at")
                if fa is not None and ts is not None and 0 <= ts - fa <= FILL_WINDOW_S:
                    v["tank_full"] = {"t": r, "ts": ts}
                    v["fill_at"] = None
                elif fa is not None and ts is not None and ts - fa > FILL_WINDOW_S:
                    v["fill_at"] = None
            if st.get("Cargo") is not None:
                v["cargo"] = st.get("Cargo")
            v["flags"] = new["flags"]
            v["pips"], v["fire_group"] = new["pips"], new["fire_group"]
            v["on_foot"] = False
            if new["lat"] is not None:
                v["pos"] = {"body": new["body_name"], "lat": new["lat"], "lon": new["lon"],
                            "alt": new["alt"], "heading": new["heading"],
                            "radius": new["radius"], "ts": ts}
            if v["nomad"]:
                v["flying"] = not bool(new["flags"] & 2)

    # ------------------------------------------------------------- files
    @staticmethod
    def _sig(path: str) -> Optional[tuple]:
        try:
            st = os.stat(path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    @staticmethod
    def _read_json(path: str) -> Optional[Dict[str, Any]]:
        # the game rewrites these files in place; a half-written read just
        # fails to parse and is retried on the next poll
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = fh.read()
            return json.loads(raw) if raw.strip() else None
        except (OSError, ValueError):
            return None

    def _read_status(self) -> None:
        path = os.path.join(self.journal_dir, "Status.json")
        sig = self._sig(path)
        if sig is None or sig == self._status_sig:
            return
        data = self._read_json(path)
        if data is None:
            return
        self._status_sig = sig
        self.feed_status(data)

    def _read_navroute(self, force: bool = False) -> None:
        path = os.path.join(self.journal_dir, "NavRoute.json")
        sig = self._sig(path)
        if sig is None or (sig == self._nav_sig and not force):
            return
        data = self._read_json(path)
        if data is None:
            return
        self._nav_sig = sig
        with self._lock:
            self.state["navroute"] = self._hops(data.get("Route") or [])
        self._emit("target", {"navroute": len(self.state["navroute"])})

    HEAD_BYTES = 160

    @classmethod
    def _head_of(cls, path: str) -> Optional[bytes]:
        """The file's first bytes - the Fileheader line with its timestamp."""
        try:
            with open(path, "rb") as fh:
                return fh.read(cls.HEAD_BYTES)
        except OSError:
            return None

    def _rewritten(self, path: str) -> bool:
        """The same journal file, but shorter than what we read or with
        another Fileheader: the game wrote it anew."""
        try:
            size = os.path.getsize(path)
        except OSError:
            return False
        head = self._head_of(path)
        if size < self._offset:
            return True
        if self._head and head and len(head) >= len(self._head) and head[:len(self._head)] != self._head:
            return True
        if head and (not self._head or len(head) > len(self._head)):
            self._head = head                 # remember it once it is complete
        return False

    def journals(self) -> List[str]:
        """The journal files, oldest first. OP2 (5.1.0): listed and sorted
        again only when the folder changed (a file added, renamed or
        removed) - every poll stat-ed all 100+ journals before."""
        try:
            stamp = os.stat(self.journal_dir).st_mtime_ns
        except (OSError, TypeError):
            stamp = None
        cached = getattr(self, "_journal_list", None)
        if stamp is not None and cached is not None and cached[0] == stamp:
            return list(cached[1])
        files = glob.glob(os.path.join(self.journal_dir, "Journal.*.log"))
        files = sorted(files, key=lambda p: (os.path.getmtime(p), p))
        self._journal_list = (stamp, files)
        return list(files)

    def _read_lines(self, path: str, start: int) -> int:
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                chunk = fh.read()
        except OSError:
            return start
        if not chunk:
            return start
        data = self._partial + chunk
        lines = data.split(b"\n")
        self._partial = lines.pop()            # incomplete last line
        for ln in lines:
            ln = ln.strip()
            if not ln:
                continue
            try:
                self.feed(json.loads(ln.decode("utf-8", "replace")))
            except ValueError:
                self.errors += 1
        return start + len(chunk)

    def prime(self, max_files: int = 4) -> None:
        """Read recent journals once (silently) to know where we are."""
        files = self.journals()
        if not files:
            return
        newest = files[-1]
        # a few older files first (oldest to newest) so the ship, the last
        # system and the fuel history are known even after a fresh start
        back = files[-max_files:]
        self._replaying = True
        try:
            for path in back[:-1]:
                self._partial = b""
                self._read_lines(path, 0)
            self._partial = b""
            self._offset = self._read_lines(newest, 0)
            self._file = newest
            self._head = self._head_of(newest)
        finally:
            self._replaying = False
        with self._lock:
            self.state["journal"] = os.path.basename(newest)
        self._read_navroute()
        self._read_status()

    def poll_once(self) -> None:
        """Read what is new: the newest journal (from the start again when the
        game rewrote it), Status.json and NavRoute.json."""
        files = self.journals()
        if files and files[-1] != self._file:
            self._file = files[-1]
            self._offset = 0
            self._partial = b""
            self._head = None
            with self._lock:
                self.state["journal"] = os.path.basename(self._file)
        if self._file:
            if self._offset and self._rewritten(self._file):
                # read the new content from its start, live
                self.rewrites += 1
                self.rewrite_ts = time.time()    # SV1b: when, for the ship bar
                self._offset = 0
                self._partial = b""
                self._head = self._head_of(self._file)
                self._threat_mark = self._threat_last      # BW19: what is older was fed before
            try:
                self._offset = self._read_lines(self._file, self._offset)
            finally:
                self._threat_mark = None
        self._read_status()
        self._read_navroute()
        self.last_poll = time.time()

    def alive(self) -> bool:
        """True while the reading thread runs."""
        return bool(self._thread and self._thread.is_alive())

    def restart(self) -> None:
        """Watchdog: the polling thread died - start a new one where it was."""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="fis-live", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:
                self.errors += 1
            self._stop.wait(self.poll_s)

    def start(self) -> None:
        """Read the past once (prime), then follow the journal in a thread."""
        self.prime()
        self._thread = threading.Thread(target=self._run, name="fis-live", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop following and wait up to 2 s for the thread."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)


# journal event -> its LiveTracker handler (4.12: was one chain of 53)
_FEED = {
    "Commander": LiveTracker._on_commander,
    "LoadGame": LiveTracker._on_load_game,
    "Loadout": LiveTracker._on_loadout,
    "Location": LiveTracker._on_arrival,
    "FSDJump": LiveTracker._on_arrival,
    "CarrierJump": LiveTracker._on_arrival,
    "StartJump": LiveTracker._on_start_jump,
    "SuitLoadout": LiveTracker._on_suit,
    "SwitchSuitLoadout": LiveTracker._on_suit,
    "LaunchSRV": LiveTracker._on_launch,
    "LaunchVessel": LiveTracker._on_launch,
    "DockSRV": LiveTracker._on_vehicle_end,
    "DockVessel": LiveTracker._on_vehicle_end,
    "SRVDestroyed": LiveTracker._on_vehicle_end,
    "VesselDestroyed": LiveTracker._on_vehicle_end,
    "Synthesis": LiveTracker._on_synthesis,
    "MiningRefined": LiveTracker._on_srv_event,
    "Cargo": LiveTracker._on_srv_event,
    "ScanOrganic": LiveTracker._on_srv_event,
    "MaterialCollected": LiveTracker._on_srv_event,
    "Disembark": LiveTracker._on_srv_event,
    "Embark": LiveTracker._on_srv_event,
    "Touchdown": LiveTracker._on_srv_event,
    "Liftoff": LiveTracker._on_srv_event,
    "ShipTargeted": LiveTracker._on_ship_targeted,
    "Music": LiveTracker._on_music,
    "SupercruiseEntry": LiveTracker._on_target_gone,
    "Died": LiveTracker._on_target_gone,
    "Shutdown": LiveTracker._on_target_gone,
    "FSDTarget": LiveTracker._on_fsd_target,
    "NavRoute": LiveTracker._on_navroute,
    "NavRouteClear": LiveTracker._on_navroute_clear,
    "FuelScoop": LiveTracker._on_fuel_scoop,
    "ReservoirReplenished": LiveTracker._on_reservoir,
    "HullDamage": LiveTracker._on_hull,
    "RepairDrone": LiveTracker._on_harm,
    "BuyAmmo": LiveTracker._on_rearm,
    "FactionKillBond": LiveTracker._on_bond,
    "Bounty": LiveTracker._on_fire,
    "CapShipBond": LiveTracker._on_fire,
    "UnderAttack": LiveTracker._on_fire,
    "JetConeDamage": LiveTracker._on_harm,
    "ShieldState": LiveTracker._on_shields,
    "HeatWarning": LiveTracker._on_alert,
    "HeatDamage": LiveTracker._on_alert,
    "CockpitBreached": LiveTracker._on_alert,
    "SystemsShutdown": LiveTracker._on_alert,
    "AfmuRepairs": LiveTracker._on_alert,
    "ModuleInfo": LiveTracker._on_alert,      # R8: the module panel opened - a repair session
    "RepairAll": LiveTracker._on_repair,
    "Repair": LiveTracker._on_repair,
    "Docked": LiveTracker._on_repair,
    "RefuelAll": LiveTracker._on_refuel,
    "RefuelPartial": LiveTracker._on_refuel,
}
