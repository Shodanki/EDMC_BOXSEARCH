# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""HTTP server: static web files, JSON API and Server-Sent Events.

Standard library only (ThreadingHTTPServer). Default bind 127.0.0.1; with
--lan it binds 0.0.0.0 and every request from another device needs the token
from fis.ini, as `?token=...` or header `X-FIS-Token`; this PC itself (loopback
with a local Host) passes without it (5.0.1).
"""

from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import hmac
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import traceback
from bisect import bisect_left, bisect_right
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import ParseResult, parse_qs, urlencode, urlparse

from . import config as config_mod
from . import __version__, jsonsafe, setup
from . import qr as qr_mod
from . import userfile
from .config import WEB_DIR, Config
from .data import Database
from .fleet import LOADING
from .live import Hub, LiveTracker

log = logging.getLogger("fis.server")

_RE_SYS = re.compile(r"^/api/system/(\d+)$")
_RE_BODY = re.compile(r"^/api/body/(\d+)/(\d+)$")

# F2 (5.4): the endpoints whose whole answer is journal archive data. Until
# Archive.loaded they answer ARCHIVE_PENDING and build (and cache) nothing.
ARCHIVE_PENDING = {"pending": True, "reason": "archive"}
_ARCHIVE_ROUTES = frozenset({
    "/api/statistics", "/api/ledger", "/api/ledger/statement", "/api/dailypnl", "/api/trip", "/api/trip/spans",
    "/api/carrier", "/api/carriers/known", "/api/carriers/visit", "/api/jumpplan",
    "/api/equipment", "/api/inventory", "/api/mining", "/api/trade", "/api/cgoals", "/api/engineers",
    "/api/targetbuild", "/api/rolecheck"})

# F9 (5.4): the live pages answer at once while the archive is read - these
# parts of theirs come from the journal archive and are None until it is
# loaded, the answer marked {"archive": LOADING}; nothing built without the
# archive is cached. The rest is live data and the plugin database.
SYSTEM_ARCHIVE_PARTS = ("poi", "nav_beacon", "time_here", "carrier", "carrier_incoming", "bio_multi")
BODY_ARCHIVE_PARTS = ("dss", "ring_spots")
# F9 review (5.4): the POSTs that write or read a user file under the
# commander logged in (archive.commander()). While the journals are read
# and no commander is known yet they answer 409 COMMANDER_PENDING and write
# nothing - a write under "no commander" would vanish once it is known.
ARCHIVE_WRITE_PENDING = {"error": "reading your journals - try again in a moment",
                         "pending": True, "reason": "archive"}
COMMANDER_PENDING = {"error": "reading your journals - the commander is not known yet",
                     "pending": True, "reason": "archive"}
_COMMANDER_POSTS = frozenset({
    "/api/carriers/favourite", "/api/carriers/lookup", "/api/carriers/nearby",
    "/api/jumpplan/plan", "/api/jumpplan/clear", "/api/jumpplan/import", "/api/jumpplan/full",
    "/api/jumpplan/online", "/api/ship/lost_hidden", "/api/unsold/sold", "/api/wayfinder",
    "/api/returnpoints", "/api/targetbuild", "/api/targetbuild/remove"})


def _pos_choice(qs: Dict[str, Any]) -> Optional[str]:
    """Z3a: the browser's "Positions: scan time | now" (?pos=scan|now), else None."""
    v = (qs.get("pos") or [""])[0]
    return v if v in ("scan", "now") else None


class App:
    """Everything a request handler needs, shared across threads."""

    def __init__(self, cfg: Config, live: Optional[LiveTracker] = None,
                 db: Optional[Database] = None, web_dir: str = WEB_DIR) -> None:
        cfg.use_plugin_path()
        from . import model  # after sys.path is set
        self.model = model
        self.cfg = cfg
        from . import fuelsafety
        fuelsafety.use_settings(cfg._plugin_settings)     # C-02: the switch "fuel stops online"
        self.lan_at_start = cfg.lan          # LAN on/off needs a restart
        self.watch_restarts = 0
        self._watch_stop = threading.Event()
        self.db = db or Database(cfg.db_path)
        self.db.main_setting = getattr(cfg, "main_cmdr", "") or ""
        self.hub = live.hub if live else Hub()
        self.live = live or LiveTracker(cfg.journal_dir, self.hub, cfg.poll_s)
        self.web_dir = web_dir
        self.started = time.time()
        self._cache: Dict[str, Tuple[Any, Any]] = {}
        self._cache_lock = threading.Lock()
        self._build_locks: Dict[str, threading.Lock] = {}     # I4: one build per cache key at a time
        from .pollcache import PollCache
        self.polls = PollCache()            # F14 (5.4): /api/display and /api/shipstatus per live state
        self._kepler_busy = False
        self._kepler_last: Optional[Dict[str, Any]] = None
        self._orbit_busy = False
        self._orbit_last: Optional[Dict[str, Any]] = None
        self._stop = threading.Event()
        from .fleet import Archive
        self.archive = Archive(cfg.journal_dir)
        self.archive.on_loaded = self._archive_loaded        # F2: before use_edd, which may settle it
        self.archive.use_edd(cfg.edd_user_db())     # 5.0: EDDiscovery's archive, when on
        from .favourites import FavouriteStore
        # personal (K2): next to fis.ini, never in the repository
        self.favourites = FavouriteStore(os.path.join(os.path.dirname(cfg.ini_path), "favourites.json"))
        from .losthidden import LostHiddenStore
        # SHIP -> LOST DATA: crash losses hidden from the list (FIS-owned file)
        self.lost_hidden = LostHiddenStore(os.path.join(os.path.dirname(cfg.ini_path), "lost_hidden.json"))
        from .vehicletanks import VehicleTankStore
        # V1b: tank size per vehicle type, learnt after a refuel synthesis (FIS-owned file)
        self.vehicle_tanks = VehicleTankStore(os.path.join(os.path.dirname(cfg.ini_path), "vehicle_tanks.json"))
        # 5.0 JUMP PLAN: the carrier's plan and "target full" reports (FIS-owned file)
        from .jumpplan import PlanStore
        self.jumpplans = PlanStore(os.path.join(os.path.dirname(cfg.ini_path), "jump_plan.json"))
        self._edd_stars: Any = None
        self._edd_stars_retry = 0.0          # F13: unreadable settings - not before this time again
        # K5: the one online lookup of the FIS (on a click, through the plugin's gateway)
        from .online import CarrierLookup
        # A4: the FIS's own requests per UTC day, kept in fis_calls.json
        self.own_calls_path = os.path.join(os.path.dirname(cfg.ini_path), "fis_calls.json")
        self.lookup = CarrierLookup(__version__, calls_today=self._calls_today,
                                    offline=self._plugin_offline, note_calls=self._note_own_calls)
        from .jobs import Jobs
        self.jobs = Jobs()           # Befund 6 (5.2.0): the lookups wait in a worker, not in a handler
        # SK3: when a learnt model was reset (FIS-owned file next to fis.ini,
        # read by the plugin at start-up too)
        self.learn_reset_path = os.path.join(os.path.dirname(cfg.ini_path), "learn_reset.json")
        # WF2: "panel checked" for the plugin (FIS-owned file next to fis.ini)
        self.panel_sweep_path = os.path.join(os.path.dirname(cfg.ini_path), "panel_sweep.json")
        # WF3: the WAYFINDER switch for the plugin (FIS-owned file next to fis.ini, per commander)
        self.wayfinder_path = os.path.join(os.path.dirname(cfg.ini_path), "wayfinder_mode.json")
        self._wayfinder_lock = threading.Lock()
        self.permit_path = os.path.join(os.path.dirname(cfg.ini_path), "permit_marks.json")   # WF4
        from .returnpoints import ReturnPointStore
        # 5.3 RETURN POINTS: systems to come back to (FIS-owned file next to fis.ini, per commander)
        self.return_points = ReturnPointStore(os.path.join(os.path.dirname(cfg.ini_path), "return_points.json"))
        from .targetbuild import FILE as TARGET_FILE, TargetStore
        # 5.4 TARGET BUILD: the pasted Coriolis exports, one per ship (FIS-owned file next to fis.ini, per commander)
        self.target_builds = TargetStore(os.path.join(os.path.dirname(cfg.ini_path), TARGET_FILE))
        from .statslast import FILE as STATS_LAST, StatsLastStore
        # F7 (5.4): STATISTICS' last answer for a cold start (FIS-owned file next to fis.ini, per commander)
        self.stats_last = StatsLastStore(os.path.join(os.path.dirname(cfg.ini_path), STATS_LAST), __version__)
        self._stats_saved: Dict[Any, Any] = {}       # F7: (fid, days) -> the key of the answer saved last
        self._rebuilding: set = set()                # F7: cache keys rebuilt in the background now
        lr = model.plugin().learnreset
        if lr is not None:
            self.live.fuel_since = lr.fuel_since(lr.load(self.learn_reset_path))
        from .calib import Calibrator
        self.calib = Calibrator(cfg.journal_dir, model.plugin().sysroute, self._leg_ls,
                                marks=self._learn_marks)

    def _archive_loaded(self) -> None:
        """F2 (5.4): the archive is complete - the pages that answered
        "pending" load again (pattern: the Kepler check's publish)."""
        self.hub.publish("scan", {"source": "archive", "ts": time.time()})

    def archive_pending(self) -> Optional[Dict[str, Any]]:
        """F2 (5.4): ``{"pending": True, "reason": "archive"}`` while the
        journals are still read or the EDDiscovery archive is still loading,
        else None. A stand-in archive without ``ready`` counts as loaded."""
        ready = getattr(self.archive, "ready", None)
        if ready is None or ready():
            return None
        return dict(ARCHIVE_PENDING)

    def archive_loading(self) -> bool:
        """F9 (5.4): True while the archive is not loaded (archive_pending) -
        the live pages answer at once with their live and database core,
        their archive parts None and ``"archive": "loading"``, and cache
        nothing built without the archive."""
        from .fleet import loading
        return loading(self.archive)

    def commander_pending(self) -> Optional[Dict[str, Any]]:
        """F9 review: COMMANDER_PENDING while the archive is loading and no
        commander is known yet, else None (then the write goes ahead as ever)."""
        if self.archive_loading() and self.fid() is None:
            return dict(COMMANDER_PENDING)
        return None

    def _learn_marks(self) -> Dict[str, Any]:
        """The model resets (plugin learnreset), empty with an older plugin."""
        lr = self.model.plugin().learnreset
        return lr.load(self.learn_reset_path) if lr is not None else {}

    def _sold_marks(self) -> Dict[str, float]:
        """SM1: the logged-in commander's sold marks ({"explo": ts, "bio": ts})."""
        lr = self.model.plugin().learnreset
        if lr is None or not hasattr(lr, "sold_since"):
            return {}
        return lr.sold_since(self._learn_marks(), self.archive.commander()[0])

    def _unsold_now(self) -> Optional[Dict[str, Any]]:
        """M4 unsold data with the commander's limits, value reset and sold marks."""
        from . import shipview
        return shipview._unsold(self.archive, self.cfg.unsold, self._learn_marks().get("value"),
                                self._sold_marks())

    def _ledger_sig(self, days: Optional[int], since: Optional[float]) -> Tuple[Any, ...]:
        """F4 (5.4): the key of a ledger replay - the journal state, the
        period and, for a period, how many of the archive's times lie before
        its start. Every test of the start in the replay is ``ts >= since``
        (or ``ts < since``) on one of those times, so the same count gives
        the same replay however far the start has moved meanwhile. Read
        before the events: a newer state then only costs a rebuild."""
        cut = bisect_left(self.archive.timestamps(), since) if since is not None else None
        return (self.archive.state_key(), days, cut)

    def ledger_book(self, days: Optional[int], now: float, balance: Any) -> Dict[str, Any]:
        """F4 (5.4): ledger.build_ledger(events, days, now=now,
        balance_now=balance), the replay cached per journal state and
        period (_ledger_sig); the balance now and the time now close a copy
        of it on every call, so the answer is the uncached one."""
        from . import ledger
        since = now - days * 86400 if days else None
        sig = self._ledger_sig(days, since)
        evs = self.archive.events()
        book, first, last = self.cached("ledger_state:%s" % days, sig, lambda: ledger.replay(evs, since))
        book = copy.deepcopy(book)
        book.since = since
        return ledger.close(book, first, last, now, balance)

    def ledger_extras(self, days: Optional[int], since: Optional[float]) -> Dict[str, Any]:
        """F4 (5.4): the GAIN / LOSS parts that read only the journal state
        and the period (key: _ledger_sig) - ship names, unredeemed vouchers,
        the carrier's upkeep and its money in the journal. Read only: the
        caller copies what it hands on."""
        sig = self._ledger_sig(days, since)
        evs = self.archive.events()

        def build() -> Dict[str, Any]:
            from . import carriermoney
            from .fleet import upkeep_between
            from .model import _optional
            vb = _optional("vouchers")                    # ST13: unredeemed bounties, bonds, codex
            car = self.archive.carrier()
            own_id = ((car or {}).get("stats") or {}).get("CarrierID")
            return {"names": self.archive.ship_names(evs),
                    "vouchers": vb.VoucherBook().feed_all(evs).totals() if vb else None,
                    "carrier": bool(car),
                    "upkeep": (upkeep_between(car.get("balances") or [], car.get("transfers") or [], since)
                               if car else None),
                    "journal": carriermoney.journal(car, evs, own_id, since) if car else None}
        return self.cached("ledger_extras:%s" % days, sig, build)

    def _leg_ls(self, id64: int, a: str, b: str, at: float) -> Optional[float]:
        """Distance body a -> body b at time `at`, from the plugin's orbits."""
        try:
            sysroute = self.model.plugin().sysroute
            return sysroute.leg_distance_ls(self.db.bodies_of(int(id64)), a, b, at=at)
        except Exception:
            return None

    def _arrival_ls(self, id64: int, body_id: Optional[int], name: Optional[str]) -> Optional[float]:
        try:
            if body_id is not None:
                r = self.db.body(int(id64), int(body_id))
                if r is not None:
                    return r["arrival_ls"]
            if name:
                for r in self.db.bodies_of(int(id64)):
                    if r["name"] == name:
                        return r["arrival_ls"]
        except Exception:
            return None
        return None

    def watch_db(self, interval: float = 1.0) -> threading.Thread:
        """Push a `scan` event when the plugin has written to the database,
        so the views refresh after the plugin (not only the journal) moved."""
        def run() -> None:
            last = self.db.mtime()
            while not self._stop.wait(interval):
                mt = self.db.mtime()
                if mt != last:
                    last = mt
                    self.hub.publish("scan", {"source": "db", "ts": time.time()})
        th = threading.Thread(target=run, name="fis-db", daemon=True)
        th.start()
        return th

    def stop(self) -> None:
        """Ask the background watchers to stop."""
        self._stop.set()

    # ------------------------------------------------------- F3: warm-up
    EDD_STARS_RETRY_S = 60.0       # F13: unreadable plugin settings - edd_stars() asks again after this
    WARM_LOAD_MAX_S = 600.0        # F3: the longest the warm-up waits for the archive
    # F3 (5.4): the start-up work, one step after the other in one thread.
    # Calibration and the Kepler check (database only) run while the
    # EDDiscovery archive loads in its own thread; the orbit check needs the
    # loaded archive; the pages are built after them. STATISTICS adds the
    # Kepler and orbit results to every answer (F6c), so a page a request
    # built first (at loaded, Kepler may still run) shows them as soon as
    # they are there. The wait builds publish "scan" when done, as the
    # background builds do. Then TRADE's EDD means.
    WARM_STEPS = ("journals", "calibration", "kepler", "loaded", "orbit", "pages", "trade_means")
    # the pages' first requests (the views' default variants), built through
    # their own handlers and caches - the same keys a request uses
    WARM_PAGES = (("/api/statistics", {"days": ["30"]}), ("/api/ledger", {}),
                  ("/api/ledger/statement", {}), ("/api/dailypnl", {"view": ["day"], "at": [""]}))

    def start_warm_up(self) -> threading.Thread:
        """F3 (5.4): announce the start-up scan - a request before the
        worker takes the refresh lock then neither reads the journals itself
        nor waits for them - and run warm_up() in one daemon thread."""
        begin = getattr(self.archive, "begin_scan", None)
        if begin is not None:
            begin()
        th = threading.Thread(target=self.warm_up, name="fis-warmup", daemon=True)
        th.start()
        return th

    def warm_up(self) -> None:
        """F3 (5.4): the start-up work in WARM_STEPS order - journals,
        calibration, Kepler check, wait for the archive (EDDiscovery's
        included), orbit check, the pages' first answers, TRADE's EDD market
        means. A failed step is logged and the others still run; stops
        between steps once the FIS stops. Only fills caches earlier: every
        answer is the one a request would build."""
        for step in self.WARM_STEPS:
            if self._stop.is_set():
                return
            try:
                getattr(self, "_warm_" + step)()
            except Exception:
                log.exception("FIS warm-up: step %s failed", step)

    def _warm_journals(self) -> None:
        """F3: every journal read once (the start-up scan)."""
        try:
            self.archive.refresh(force=True)
        except Exception:
            end = getattr(self.archive, "end_scan", None)
            if end is not None:
                end()                  # the requests read the journals themselves again
            raise

    def _warm_calibration(self) -> None:
        """F3: the route times measured from the journals (as the plugin)."""
        self.calib.run_once()

    def _warm_kepler(self) -> None:
        """F3/R1: the Kepler reality check ahead of the first STATISTICS visit."""
        self.kepler_check(wait=True)

    def _warm_loaded(self) -> None:
        """F3: wait until the archive is loaded (journals and EDDiscovery's
        archive), at most WARM_LOAD_MAX_S, never past the FIS's stop."""
        ev = getattr(self.archive, "loaded", None)
        if ev is None:
            return
        until = time.time() + self.WARM_LOAD_MAX_S
        while not ev.wait(0.25):
            if self._stop.is_set():
                return
            if time.time() >= until:
                log.warning("FIS warm-up: the journal archive is not loaded after %.0f s", self.WARM_LOAD_MAX_S)
                return

    def _warm_orbit(self) -> None:
        """F3/F13: the orbit check on the loaded archive (while it still
        loads, orbit_check answers pending and computes nothing)."""
        self.orbit_check(wait=True)

    def _warm_pages(self) -> None:
        """F3: STATISTICS, GAIN / LOSS, its statement and DAILY P&L built
        once through their handlers (WARM_PAGES), the answer dropped."""
        h = _WarmHandler(self)
        for path, qs in self.WARM_PAGES:
            if self._stop.is_set():
                return
            try:
                h._api(path, {k: list(v) for k, v in qs.items()})
            except Exception:
                log.exception("FIS warm-up: %s failed", path)

    def _warm_trade_means(self) -> None:
        """F12: EDDiscovery's market means read now, not in the first TRADE
        request (trade.edd_means keeps them for hours)."""
        from . import trade
        src = getattr(self.archive, "edd_source", None)
        trade.edd_means(src() if src is not None else None)

    def live_state(self) -> Dict[str, Any]:
        """A copy of the live state, with WAYFINDER's switch (WF3)."""
        s = self.live.snapshot()
        s["wayfinder"] = self.wayfinder(s)
        return s

    def fuel_favourites(self) -> Optional[Dict[str, Any]]:
        """NS6 (5.4): the logged-in commander's favourites file entry as
        {"commanders": {fid: ...}} (the store /api/carriers/known reads) -
        the known carriers for a ship without a fuel scoop; None on error."""
        try:
            fid = self.archive.commander()[0]
            return {"commanders": {fid: self.favourites.get(fid)}}
        except Exception:
            return None

    def permit_marked(self) -> Any:
        """WF4: marked(name, id64) for the own permit marks, or None (no
        plugin module, or no marks)."""
        from .model import plugin
        pm = getattr(plugin(), "permitmarks", None)
        if pm is None:
            return None
        try:
            idx = pm.index(self.permit_path)
        except Exception:
            return None
        return idx.match if idx.n else None

    def wayfinder(self, live: Dict[str, Any]) -> Dict[str, Any]:
        """WF3: the effective WAYFINDER state of the logged-in commander."""
        from . import wayfindmode
        try:
            with self._wayfinder_lock:
                return wayfindmode.state(self.wayfinder_path, self.archive.commander()[0], live, self.db)
        except Exception:                 # never cost the live state
            return {"active": False, "goal": None, "ts": 0.0, "note": None, "blocked": wayfindmode.blocked(live)}

    def forecast_inputs(self) -> Dict[str, Any]:
        """B-24: your survey minutes per surveyed system (own-4; without docked and
        mining time, 5.6) and value per hour of your sessions of at least 30 min (RT1/FX0), cached while the
        journals and the database stand still.

        F6b (5.4): with the whole systime card and the whole session list
        ("systime", "sessions": every row, newest first) - STATISTICS cuts
        its cards from them (statistics_play) instead of building both
        again. Only the row lists depend on ``keep``; the counts and medians
        are over every row either way."""
        since = self._learn_marks().get("route")
        sig = self._calm_minute() + (self.db.mtime(), since)
        evs = self.archive.events()

        def build() -> Dict[str, Any]:
            from . import stats, systime
            from .shipview import _bodyvalue
            st = systime.build(evs, self.db, self.archive.commander()[0], keep=1 << 30, since=since)
            ses = stats.play_sessions(evs, _bodyvalue(), self.archive.organic_values(), keep=1 << 30)
            long_ = [r for r in ses["sessions"] if r["minutes"] * 60 >= stats.SESSION_MIN_S]
            return {"minutes": {r["id64"]: r["survey_min"] for r in st["systems"]
                                if r["survey_min"] > 0 and (r["honk"] or r["maps"] or r["bio"])},
                    "value_h": [r["value_h"] for r in long_ if r["value_h"] is not None],
                    "systime": st, "sessions": ses}
        return self.cached("forecast_inputs", sig, build)

    def statistics_play(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """F6b (5.4): STATISTICS' session card (stats.play_sessions) and
        time-per-system card (systime.build), each with its default number
        of rows, cut from the whole lists forecast_inputs() keeps."""
        from . import stats, systime
        inp = self.forecast_inputs()
        ses, st = inp["sessions"], inp["systime"]
        return (dict(ses, sessions=ses["sessions"][:stats.SESSIONS_KEEP]),
                dict(st, systems=st["systems"][:systime.KEEP]))

    def sphere_forecast(self, survey: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """B-24: hours, value and finds still ahead in the active sphere."""
        if not survey or not survey.get("center") or not survey.get("systems"):
            return None
        from . import forecast, learn
        inp = self.forecast_inputs()
        mins, own = self.survey_minutes(survey)
        out = forecast.sphere(survey["systems"], mins, inp["value_h"], learn.find_odds(self.db),
                              learn.area_finds(self.db, survey["center"], survey.get("radius") or 0.0))
        if out:
            out["minutes_from"] = "sphere" if own else "all"
        return out

    def survey_minutes(self, survey: Dict[str, Any]) -> Tuple[List[float], bool]:
        """Your minutes per surveyed system and whether they are the sphere's
        own (from PLAN_MIN_N on; before that all of yours) - one list for
        STATISTICS and the cockpit display's FLIGHT PLAN (5.6: they named
        two different times for the same sphere)."""
        mins = self.forecast_inputs()["minutes"]
        c = survey["center"]
        ids = {int(r["id64"]) for r in self.db.systems_in_sphere(c[0], c[1], c[2], survey.get("radius") or 0.0)
               if r["visited"] and r["id64"] is not None}
        own = [v for k, v in mins.items() if k in ids]
        if len(own) >= getattr(self.model.plugin().systasks, "PLAN_MIN_N", 5):
            return own, True
        return list(mins.values()), False

    def forecasts(self) -> Dict[str, Any]:
        """B-24 for STATISTICS > LEARNING STATUS: the sphere's rest and the
        tank in jumps."""
        return {"sphere": self.forecast_sphere(), "jumps": self.forecast_jumps()}

    def forecast_sphere(self) -> Optional[Dict[str, Any]]:
        """B-24: the active sphere's rest (None on error). F6c (5.4): it
        reads the database and the journals only."""
        try:
            return self.sphere_forecast(self.model.build_survey(self.db))
        except Exception:
            return None

    def forecast_jumps(self) -> Optional[Dict[str, Any]]:
        """B-24: the tank in jumps (None on error) - from the live state."""
        try:
            from . import forecast
            return forecast.jumps(self.model._fuel_state(self.live_state()))
        except Exception:
            return None

    def statistics_sig(self, days: Optional[int], now: float) -> Tuple[Any, ...]:
        """F6c (5.4): the key of STATISTICS' cached part - the database, the
        journal state and, for a period, where its start lies among the
        archive's times: how many lie before it and how many at or before
        it. Every period test in the cached part (``<``, ``<=``, ``>=``
        against ``now - days * 86400``) is on one of those times, so the
        same counts give the same part however far the clock has moved; the
        minute of the old key is gone. Read before the events."""
        state = self.archive.state_key()
        return (self.db.mtime(), state, self.period_cut(days, now))

    def statistics_hit(self, key: str, sig: Tuple[Any, ...]) -> Tuple[str, Any]:
        """F7 (5.4): what the cache holds for a STATISTICS key at ``sig`` -
        ("fresh", base) for this very state, ("stale", base) for an older
        state of the same commander (statistics_sig's journal state names
        the commander), else ("miss", None)."""
        with self._cache_lock:
            hit = self._cache.get(key)
        if not hit:
            return "miss", None
        if hit[0] == sig:
            return "fresh", hit[1]
        if hit[0][1][1] == sig[1][1]:
            return "stale", hit[1]
        return "miss", None

    def statistics_base(self, key: str, base: Any) -> Optional[str]:
        """Final review (5.4): a short name of the cached STATISTICS part
        ``base`` of ``key`` - the page marks a stale answer with it
        (``stale_base``) and draws a stale answer on the same part only
        once, so an open list or a date field is not closed every few
        seconds. None when the cache holds another part by now (the page
        then draws as before)."""
        with self._cache_lock:
            hit = self._cache.get(key)
        if not hit or hit[1] is not base:
            return None
        return hashlib.sha1(repr((key, hit[0])).encode("utf-8")).hexdigest()[:12]

    # F7 review (5.4): the shortest time between two background rebuilds of
    # one key (from the end of the last one). A full STATISTICS build takes
    # 4-7 s with the EDDiscovery archive on; while playing the database and
    # the journals move every few seconds, so without a pause the page would
    # rebuild back to back. 30 s keeps that below a fifth of one core and the
    # page at most ~30 s plus one build behind (it asks again while stale).
    REBUILD_COOLDOWN_S = 30.0

    def rebuild_later(self, key: str, sig: Any, build, source: str = "statistics") -> bool:
        """F7 (5.4): build ``key`` at ``sig`` through cached() in one daemon
        thread - never on the request's - and publish ``scan`` with
        ``source`` when it is done, so the page asks again. False (nothing
        started) while one runs for the key, within REBUILD_COOLDOWN_S of
        the last one's end, or when the last one failed at this very
        ``sig`` (F7 review: a failure is logged once per state and
        publishes nothing - no loop of asks)."""
        busy = self.__dict__.setdefault("_rebuilding", set())
        ended = self.__dict__.setdefault("_rebuild_end", {})
        failed = self.__dict__.setdefault("_rebuild_failed", {})
        with self._cache_lock:
            if key in busy or failed.get(key) == sig:
                return False
            last = ended.get(key)
            if last is not None and time.monotonic() - last < self.REBUILD_COOLDOWN_S:
                return False
            busy.add(key)

        def run() -> None:
            ok = False
            try:
                self.cached(key, sig, build)
                ok = True
            except Exception:
                log.exception("FIS: background rebuild of %s failed", key)
            finally:
                with self._cache_lock:
                    busy.discard(key)
                    ended[key] = time.monotonic()
                    if ok:
                        failed.pop(key, None)
                    else:
                        failed[key] = sig
            if ok:
                self.hub.publish("scan", {"source": source, "ts": time.time()})
        try:
            threading.Thread(target=run, name="fis-rebuild", daemon=True).start()
        except Exception:                 # F7 review: no thread - the key is free again
            with self._cache_lock:
                busy.discard(key)
            log.exception("FIS: could not start the rebuild of %s", key)
            return False
        return True

    def rebuild_failed(self, key: str, sig: Any) -> bool:
        """F7 review (5.4): True when the last background rebuild of ``key``
        failed at this very ``sig`` (none is tried again at it)."""
        with self._cache_lock:
            return self.__dict__.get("_rebuild_failed", {}).get(key) == sig

    def saved_statistics(self, days: Optional[int]) -> Optional[Dict[str, Any]]:
        """F7 (5.4): the saved last STATISTICS answer of the commander known
        now (at start-up from the newest journal, F10) for ``days``, or None."""
        try:
            return self.stats_last.load(self.fid(), days)
        except Exception:
            return None

    def save_statistics(self, days: Optional[int], sig: Any, answer: Dict[str, Any]) -> bool:
        """F7 (5.4): keep a complete STATISTICS answer for the next cold
        start - once per (commander, period) and cached state, never while
        the archive is loading. False when nothing was written."""
        if self.archive_loading():
            return False
        fid = self.fid()
        done = self.__dict__.setdefault("_stats_saved", {})
        if not fid or done.get((fid, days)) == sig:
            return False
        try:
            ok = self.stats_last.save(fid, days, answer)
        except Exception:
            log.exception("FIS: saving the last STATISTICS answer failed")
            ok = False
        if ok:
            done[(fid, days)] = sig
        return ok

    def period_cut(self, days: Optional[int], now: float) -> Optional[Tuple[int, int]]:
        """F6c (5.4): where the start of a period of ``days`` (None: all
        time) lies among the archive's times - how many lie before it, how
        many at or before it. Two clocks with the same counts compare every
        archive time with the start alike (``<``, ``<=``, ``>=``)."""
        if not days:
            return None
        ts, since = self.archive.timestamps(), now - days * 86400
        return (bisect_left(ts, since), bisect_right(ts, since))

    def kepler_check(self, wait: bool = False) -> Optional[Dict[str, Any]]:
        """V0: the Kepler watch over every system with two scanned bodies or
        more - a few seconds (12 s on a full database), so kept until 25 more
        bodies are scanned. R1: without `wait` it never computes in the
        request - it hands back the last result (or {"pending": True}) and
        computes in the background, then tells the browsers."""
        n = (self.db.one("SELECT COUNT(*) AS n FROM bodies WHERE scanned = 1") or {"n": 0})["n"]
        sig = int(n) // 25
        with self._cache_lock:
            hit = self._cache.get("kepler_check")
        if hit and hit[0] == sig:
            return hit[1]
        if wait:
            with self._cache_lock:          # F13: a request meanwhile starts no second build
                busy, self._kepler_busy = self._kepler_busy, True
            try:
                val = self._kepler_compute(sig)
            finally:
                if not busy:                # a background build still running keeps its flag (and publishes)
                    with self._cache_lock:
                        self._kepler_busy = False
            if not busy:                    # as the background build: the pages turned away load again
                self.hub.publish("scan", {"source": "kepler", "ts": time.time()})
            return val
        with self._cache_lock:
            busy, self._kepler_busy = self._kepler_busy, True
        if not busy:
            def run() -> None:
                try:
                    self._kepler_compute(sig)
                    self.hub.publish("scan", {"source": "kepler", "ts": time.time()})
                except Exception:
                    with self._cache_lock:          # no retry loop until 25 more scans
                        self._cache["kepler_check"] = (sig, None)
                    self._kepler_last = None
                finally:
                    with self._cache_lock:
                        self._kepler_busy = False
            threading.Thread(target=run, name="fis-kepler", daemon=True).start()
        return self._kepler_last if self._kepler_last is not None else {"pending": True}

    def _kepler_compute(self, sig: int) -> Optional[Dict[str, Any]]:
        from . import realitycheck

        def build() -> Optional[Dict[str, Any]]:
            m = self.model
            p = m.plugin()
            sr = p.sysroute
            ids = [r["sys_id64"] for r in self.db.query(
                "SELECT sys_id64 FROM bodies WHERE scanned = 1 GROUP BY sys_id64 HAVING COUNT(*) >= 2")]
            now = time.time()

            def summary(id64: int) -> Optional[Dict[str, int]]:
                rows = self.db.bodies_for(id64, None)
                srow = self.db.system_by_id64(id64)
                bodies, _by = m._system_bodies(p, self.db, rows, (srow["name"] if srow else "") or "", now)
                if not any(b.pos for b in bodies.values()):
                    sr.resolve_positions(bodies)
                out = sr.check_summary(bodies)
                bar, ls_m = getattr(sr, "CHECK_BAR", 0.01), getattr(sr, "LS_PER_METRE", 1.0 / 299792458.0)
                out.update(realitycheck.double_moons(bodies, bar, ls_m))
                return out
            return realitycheck.kepler(ids, summary)
        val = self.cached("kepler_check", sig, build)
        self._kepler_last = val
        return val

    def orbit_check(self, wait: bool = False) -> Optional[Dict[str, Any]]:
        """Z3c (5.3): the orbit model carried to the time of every other
        Scan of a body in your journals (orbitnow). Like the Kepler watch it
        never computes in a request without `wait`: the last result (or
        {"pending": True}) comes back and the check runs in the background,
        kept until 25 more Scan events.

        F13 (5.4): never while the archive is loading - its sightings are
        those of a half-read archive, and with fewer than 25 of them a
        result from 0 would be kept after the load ({"pending": True}
        instead: SYSTEM shows positions at scan time, as for no result)."""
        from . import fleet, orbitnow
        if self.archive_loading():
            return {"pending": True}
        seen = self.cached("orbit_seen", (fleet.calm_rev(self.archive), (self.archive.edd_state or {}).get("state")),
                           lambda: orbitnow.sightings(self.archive.events(fleet.ALL_COMMANDERS)))
        sig = sum(len(v) for v in seen.values()) // 25
        with self._cache_lock:
            hit = self._cache.get("orbit_check")
        if hit and hit[0] == sig:
            return hit[1]

        def build() -> Optional[Dict[str, Any]]:
            sr = self.model.plugin().sysroute
            val = orbitnow.check(seen, self.db.bodies_of, sr.orbit_recheck, getattr(sr, "CHECK_BAR", 0.01))
            self._orbit_last = val
            return val
        if wait:
            with self._cache_lock:          # F13: a request meanwhile starts no second build
                busy, self._orbit_busy = self._orbit_busy, True
            try:
                val = self.cached("orbit_check", sig, build)
            finally:
                if not busy:
                    with self._cache_lock:
                        self._orbit_busy = False
            if not busy:                    # as the background build: the pages turned away load again
                self.hub.publish("scan", {"source": "orbit", "ts": time.time()})
            return val
        with self._cache_lock:
            busy, self._orbit_busy = self._orbit_busy, True
        if not busy:
            def run() -> None:
                try:
                    self.cached("orbit_check", sig, build)
                    self.hub.publish("scan", {"source": "orbit", "ts": time.time()})
                except Exception:
                    with self._cache_lock:
                        self._cache["orbit_check"] = (sig, None)
                finally:
                    with self._cache_lock:
                        self._orbit_busy = False
            threading.Thread(target=run, name="fis-orbit", daemon=True).start()
        return self._orbit_last if self._orbit_last is not None else {"pending": True}

    def reality(self, stats_out: Dict[str, Any]) -> List[Dict[str, Any]]:
        """V0: one error value per learning model, from what the statistics
        payload already holds plus the fuel and Kepler checks."""
        from . import realitycheck
        L = stats_out.get("learning") or {}
        models = L.get("models") or {}
        parts: Dict[str, Any] = {"route": stats_out.get("systime"), "work": models.get("work"),
                                 "value": models.get("value"),
                                 "finds": realitycheck.finds(L.get("finds")),
                                 "exist": (L.get("exist") or {}).get("reality"),
                                 "bio": (stats_out.get("bio_rates") or {}).get("v0")}
        try:
            live = self.live_state()
            base = self.model._fuel_state(live)

            def make(js: List[Any]) -> Any:
                fs = self.model._fuel_state(dict(live, jumps=js))
                fs.unladen, fs.cargo, fs.fsd = getattr(base, "unladen", 0.0), getattr(base, "cargo", 0.0), base.fsd
                return fs
            parts["fuel"] = realitycheck.fuel(live.get("jumps") or [], make)
        except Exception:
            parts["fuel"] = None
        try:
            parts["kepler"] = self.kepler_check()
        except Exception:
            parts["kepler"] = None
        try:
            parts["orbit"] = self.orbit_check()
        except Exception:
            parts["orbit"] = None
        parts.update(self.mining_reality())
        try:
            parts["scoop"] = self.scoop()["reality"]
        except Exception:
            parts["scoop"] = None
        return realitycheck.build(parts)

    def scoop(self) -> Dict[str, Any]:
        """B-15: fuel scoop rate per star class from your journals, and its
        reality check - cached while the journals stand still."""
        evs = self.archive.events()
        sig = (len(evs), evs[-1].get("timestamp") if evs else None)

        def build() -> Dict[str, Any]:
            from . import scooprate
            smp = scooprate.samples(evs)
            return {"rates": scooprate.rates(smp), "reality": scooprate.reality(smp), "min_n": scooprate.MIN_N}
        return self.cached("scoop", sig, build)

    def mining_reality(self) -> Dict[str, Any]:
        """R3: tonnes per rock (MP1, the plugin's RockYield) and collector
        lifetime (ML1) against what came after - cached while the journals
        stand still."""
        evs = self.archive.events()
        sig = (len(evs), evs[-1].get("timestamp") if evs else None)

        def build() -> Dict[str, Any]:
            from . import mining, realitycheck
            from .model import _optional
            ms = _optional("miningstat")
            out: Dict[str, Any] = {"rocks": None, "collectors": None}
            try:
                if ms is not None and hasattr(ms, "RockYield"):
                    out["rocks"] = realitycheck.rock_yield(evs, ms.RockYield)
            except Exception:
                out["rocks"] = None
            try:
                out["collectors"] = realitycheck.collectors(mining.collector_waves(evs))
            except Exception:
                out["collectors"] = None
            try:
                from . import fieldodds                     # MP4: field odds, each field left out in turn
                out["fields"] = fieldodds.reality(fieldodds.model(mining._shared_events(self.archive), self.db)[2])
            except Exception:
                out["fields"] = None
            return out
        return self.cached("mining_reality", sig, build)

    def target_build(self) -> Dict[str, Any]:
        """5.4 TARGET BUILD: ``targetbuild.build`` for the commander's current ship, once per journal state,
        target file and storage list (the answer holds nothing that moves with the clock)."""
        from . import equipment, targetbuild
        ar = self.archive
        key = ar.state_key()                                   # first: a newer state can only cost a rebuild
        snap = equipment.latest_snapshot(self.cfg.journal_dir, key[1])
        sig = (key, self.target_builds.mtime(), (snap or {}).get("timestamp"))
        return self.cached("targetbuild", sig, lambda: targetbuild.build(
            ar, self.cfg.journal_dir, self.target_builds.get(key[1]), time.time()))

    def forget_target_build(self) -> None:
        """The cached TARGET BUILD answer is stale (the file was written): drop it."""
        with self._cache_lock:
            self._cache.pop("targetbuild", None)

    def cached(self, key: str, sig: Any, build) -> Any:
        """Rebuild only when the database or the relevant live data moved.
        One build per key at a time (I4): a parallel request for the same key
        waits for it and takes its result; other keys do not wait."""
        with self._cache_lock:
            hit = self._cache.get(key)
            if hit and hit[0] == sig:
                return hit[1]
            locks = self.__dict__.setdefault("_build_locks", {})
            lock = locks.setdefault(key, threading.Lock())
        try:
            with lock:
                with self._cache_lock:
                    hit = self._cache.get(key)
                    if hit and hit[0] == sig:
                        return hit[1]
                val = build()
                with self._cache_lock:
                    self._cache[key] = (sig, val)
                    if len(self._cache) > 64:
                        old = next(iter(self._cache))
                        self._cache.pop(old)
                        _drop_idle(locks, old)          # the lock leaves with its entry
        except BaseException:
            with self._cache_lock:
                if key not in self._cache:
                    _drop_idle(locks, key)              # audit 5.4 S-B2: no lock left behind
            raise
        return val

    def _calls_today(self) -> Dict[str, int]:
        """Today's requests: the plugin's call log (read only) plus the FIS's
        own (fis_calls.json, A4) - one cap for both."""
        out: Dict[str, int] = {}
        try:
            day0 = int(time.time() // 86400) * 86400
            rows = self.db.query("SELECT service, COUNT(*) n FROM external_calls WHERE ts >= ? "
                                 "GROUP BY service", (day0,))
            out = {r["service"]: int(r["n"]) for r in rows}
        except Exception:
            pass
        cc = self.model.plugin().callcount
        for k, n in (cc.today(self.own_calls_path) if cc is not None else {}).items():
            out[k] = out.get(k, 0) + n
        return out

    def _note_own_calls(self, counts: Dict[str, int]) -> None:
        """A4: requests the FIS just sent, counted in fis_calls.json."""
        cc = self.model.plugin().callcount
        if cc is not None and counts:
            cc.add(self.own_calls_path, counts)

    def _plugin_offline(self) -> bool:
        """The plugin's "offline" switch (EDMC config.toml) holds for the FIS too."""
        try:
            data = self.cfg._plugin_settings() or {}
        except Exception:
            data = {}
        return str(data.get("shboxsearch_offline", "")).lower() in ("true", "1")

    # ------------------------------------------------------------ routes
    def fid(self) -> Optional[str]:
        """C1: the commander playing (journal archive), for their own exploration."""
        try:
            return self.archive.commander()[0]
        except Exception:
            return None

    def system(self, id64: int, pos: Optional[str] = None) -> Dict[str, Any]:
        """The SYSTEM record of a system: bodies with positions, signals,
        carriers and places; cached for 30 s while the database does not
        change. pos (Z3a): "scan" or "now" as chosen in the browser; without
        a choice "now" only once the orbit check holds (orbitnow.mode)."""
        from . import orbitnow
        from .fleet import calm_rev
        loading = self.archive_loading()          # F9: first - without a warm-up this reads the journals
        orbit = self.orbit_check()
        mode, auto = orbitnow.mode(pos, orbit)
        live = self.live_state()
        fx = live.get("last_fix") or {}
        cur = live.get("system") or {}
        # positions move along their orbits; a 30 s bucket is plenty
        sig = (self.db.mtime(), int(time.time() // 30), cur.get("id64"),
               fx.get("body_id"), fx.get("body"),
               int((fx.get("ts") or 0) // 60), id(self.calib.model),
               tuple(self.cfg.filters), self.cfg.skip_arrival, calm_rev(self.archive),
               self.fid(), mode)
        self.calib.maybe_refresh()
        cm, om = self.calib.model, self.calib.order_model

        def build(archive: Any) -> Dict[str, Any]:
            return self.model.build_system(
                self.db, id64, live, self.cfg.filters, cost_model=cm, order_model=om,
                skip_arrival=self.cfg.skip_arrival, archive=archive, fid=self.fid(), at_scan=mode == "scan")
        # F9: before the archive is loaded the record is built without it, and never cached
        out = build(None) if loading else self.cached("sys:%d" % id64, sig, lambda: build(self.archive))
        out = dict(out, positions={"mode": mode, "auto": auto, "default": orbitnow.mode(None, orbit)[0],
                                   "orbit": orbit if orbit and not orbit.get("pending") else None})
        if loading:
            return dict(out, archive=LOADING, **{k: None for k in SYSTEM_ARCHIVE_PARTS})
        out = self._with_places(self._with_favourites(self._with_carrier(out, id64)), id64)
        try:
            out = dict(out, time_here=self._time_here(id64))
        except Exception:
            pass
        return out

    def _calm_minute(self) -> Tuple[Any, ...]:
        """5.6: the key of a replay that reads the times of every event but no
        DRIP line (fleet.DRIP): once a minute while you mine, not per line."""
        from .fleet import calm_rev
        self.archive.refresh()
        return (calm_rev(self.archive), self.archive.commander()[0], (self.archive.edd_state or {}).get("state"),
                int(time.time() // 60))

    def _time_here(self, id64: int) -> Optional[Dict[str, Any]]:
        """own-4: the time spent in this system so far and the route's kept
        estimate (systime)."""
        from . import systime
        sig = self._calm_minute()
        v = self.cached("systime:visits", sig, lambda: systime.visits(self.archive.events()))
        return systime.here(v.get(id64), systime.estimates(self.db, self.fid()).get(id64))

    def archive_planets(self) -> List[Dict[str, Any]]:
        """EA2: landable planets the archive knows and the plugin database
        does not (learn.archive_planets) - with the EDDiscovery archive on."""
        from . import fleet, learn
        known = {(r["sys_id64"], r["body_id"]) for r in self.db.query("SELECT sys_id64, body_id FROM bodies")}
        return learn.archive_planets(self.archive.events(fleet.ALL_COMMANDERS), known)

    def _with_places(self, out: Dict[str, Any], id64: int) -> Dict[str, Any]:
        """S2b: what the SYSTEM map draws - your favourite carriers as long as
        their newest known position is here, other carriers while fresh, never
        your own a second time (carriers.map_places)."""
        try:
            from . import carriers
            favs = carriers.build_known(self.archive, self.favourites, None, sighted=0)["favourites"]
            here = [f for f in carriers.carriers_here(id64, out.get("name"), None, favs)
                    if f.get("kind") == "favourite"]
            own = (out.get("carrier") or {}).get("callsign")
            poi, extra = carriers.map_places(out.get("poi") or [], own, here)
        except Exception:
            return out
        return dict(out, poi=poi, fav_here=extra)

    def _with_favourites(self, out: Dict[str, Any]) -> Dict[str, Any]:
        """K4: a star at your favourite carriers among the points of interest;
        A1: their docking access where known, carriers refusing us left out."""
        if not out.get("poi"):
            return out
        try:
            from .carriers import access_events, docking_access, mark_docking_pois, mark_favourite_pois
            saved = self.favourites.get(self.archive.commander()[0])
        except Exception:
            return out
        favs = saved.get("favourites") or {}
        poi = out["poi"]
        hidden = 0
        try:
            acc = docking_access(access_events(self.archive), saved.get("markets"), favs)
            poi, hidden = mark_docking_pois(poi, acc)
        except Exception:
            pass
        if favs:
            poi = mark_favourite_pois(poi, favs)
        if poi is out["poi"] and not hidden:
            return out
        return dict(out, poi=poi, poi_hidden=hidden)

    def favourite_carriers_at(self) -> List[Dict[str, Any]]:
        """K4 GALAXY: your favourite carriers at their last known position."""
        try:
            from . import carriers
            favs = carriers.build_known(self.archive, self.favourites, None, sighted=0)["favourites"]
        except Exception:
            return []
        out = []
        for c in favs:
            p = c.get("pos")
            if p and len(p) >= 3:
                out.append({"callsign": c["callsign"], "name": c.get("name"), "system": c.get("system"),
                            "id": c.get("id64"), "ts": c.get("ts"), "how": c.get("how"),
                            "x": round(float(p[0]), 2), "y": round(float(p[1]), 2), "z": round(float(p[2]), 2)})
        return out

    def carriers_here(self, live: Dict[str, Any]) -> List[Dict[str, Any]]:
        """B1 BRIEFING: your own and your favourite carriers known in the
        jump target's system - or, without a target, in the current one -
        from the journal and the stored Spansh lookup, no request. Cached per
        journal change, favourites file and minute."""
        from .fleet import calm_rev
        tgt = self.model.current_target(live or {})
        cur = ({"id64": tgt.get("id64"), "name": tgt.get("name")} if tgt
               else (live or {}).get("system") or {})
        if not (cur.get("id64") or cur.get("name")):
            return []
        try:
            fmt = os.path.getmtime(self.favourites.path)
        except OSError:
            fmt = None
        sig = (calm_rev(self.archive), fmt, cur.get("id64"), cur.get("name"), int(time.time() // 60))

        def build() -> List[Dict[str, Any]]:
            from . import carriers, galaxy
            try:
                own = galaxy.carrier_now(self.archive, self.db)
            except Exception:
                own = None
            try:
                favs = carriers.build_known(self.archive, self.favourites, None, sighted=0)["favourites"]
            except Exception:
                favs = []
            return carriers.carriers_here(cur.get("id64"), cur.get("name"), own, favs)
        try:
            return self.cached("carriers_here", sig, build)
        except Exception:
            return []

    def _with_carrier(self, out: Dict[str, Any], id64: int) -> Dict[str, Any]:
        """Your carrier, when it is in this system or jumping here."""
        from . import galaxy
        try:
            cn = galaxy.carrier_now(self.archive, self.db)
        except Exception:
            cn = None
        if not cn:
            return out
        out = dict(out)
        if cn.get("id") == id64:
            out["carrier"] = {k: cn.get(k) for k in ("name", "callsign", "body_id", "body", "since", "expected")}
        j = cn.get("jump") or {}
        if j.get("id") == id64:
            out["carrier_incoming"] = {"name": cn.get("name"), "callsign": cn.get("callsign"),
                                       "departure": j.get("departure"), "body": j.get("body"),
                                       "body_id": j.get("body_id"), "from": cn.get("system")}
        return out

    def edd_stars(self) -> Any:
        """JUMP PLAN: EDDiscovery's star database through the plugin's reader
        (read only), once calibrated; False when there is none.
        F13 (5.4): unreadable plugin settings are not remembered as "none" -
        asked again after EDD_STARS_RETRY_S."""
        if self._edd_stars is None and time.time() >= self._edd_stars_retry:
            from . import jumpplan
            from .config import PLUGIN_PREFIX
            settings = self.cfg._plugin_settings()
            found = jumpplan.edd_stars((settings or {}).get(PLUGIN_PREFIX + "edd_path") or None)
            if found or settings is not None:
                self._edd_stars = found or False
            else:
                self._edd_stars_retry = time.time() + self.EDD_STARS_RETRY_S
        return self._edd_stars or None

    def carrier_now(self) -> Optional[Dict[str, Any]]:
        """JUMP PLAN: the own carrier's system, position, tank and load."""
        c = self.archive.carrier()
        if not c:
            return None
        from . import galaxy
        name = (c.get("location") or {}).get("StarSystem")
        su = (c.get("stats") or {}).get("SpaceUsage") or {}
        used = None
        if su.get("TotalCapacity") and su.get("FreeSpace") is not None:
            used = su["TotalCapacity"] - su["FreeSpace"]      # what Spansh calls "used capacity"
        return {"system": name, "pos": galaxy._positions(self.archive, self.db)(name) if name else None,
                "fuel": c.get("fuel"), "load": c.get("load"), "used": used,
                "model": (c.get("tritium_model") or {}).get("model")}

    def current_id64(self) -> Optional[int]:
        """The current system: from the journal, else the last one visited."""
        cur = self.live_state().get("system") or {}
        if cur.get("id64"):
            return int(cur["id64"])
        row = self.db.last_visited()
        return int(row["id64"]) if row is not None and row["id64"] else None

    # ---------------------------------------------------------- watchdog
    WATCH_S = 5.0
    STALL_S = 20.0

    def watchdog_state(self) -> Dict[str, Any]:
        """State of the live reader for /api/health: thread alive, age of the
        last poll, journal rewrites, restarts."""
        lp = getattr(self.live, "last_poll", 0.0) or 0.0
        return {"live_thread": self.live.alive() if hasattr(self.live, "alive") else None,
                "poll_age_s": round(time.time() - lp, 1) if lp else None,
                "journal_rewrites": getattr(self.live, "rewrites", 0),
                "restarts": self.watch_restarts}

    _market_sig: Any = None

    def snapshot_market(self, live: Optional[Dict[str, Any]] = None) -> bool:
        """
        K3: docked at someone else's carrier with its market open - keep what
        it buys and sells (Market.json is overwritten at the next market).
        Same rules as the CARRIER hint (shipview.visiting_carrier): docked,
        the last docking was this market, the market younger than it.
        Checked when Market.json or the journal archive changed.
        """
        jd = self.cfg.journal_dir
        if not jd:
            return False
        try:
            mt = os.path.getmtime(os.path.join(jd, "Market.json"))
        except OSError:
            return False
        self.archive.refresh()
        sig = (mt, self.archive.rev)
        if sig == self._market_sig:
            return False
        from . import carriers, shipview
        evs = self.archive.events()
        own = carriers.own_carrier_ids(evs)["market_id"]
        vis = shipview.visiting_carrier(self.archive, live if live is not None else self.live_state(), jd, own)
        if not vis:
            return False                  # not (yet) docked there: try again on the next change
        saved = self.favourites.note_market(self.archive.commander()[0], vis)
        self._market_sig = sig                # S-B5: only once it was kept - a busy file is retried
        return saved

    def watch(self) -> None:
        """Keeps the live link alive: a dead polling thread is started again;
        the state goes to /api/health and every SSE ping."""
        def run() -> None:
            while not self._watch_stop.wait(self.WATCH_S):
                try:
                    if hasattr(self.live, "alive") and not self.live.alive():
                        self.watch_restarts += 1
                        print("FIS watchdog: the journal reader had stopped - restarted (%d)"
                              % self.watch_restarts, flush=True)
                        self.live.restart()
                except Exception:
                    pass
                try:
                    self.snapshot_market()
                except Exception:
                    pass
        threading.Thread(target=run, name="fis-watchdog", daemon=True).start()

    SERVER_NOTICE_S = 30 * 60

    def server_notice(self, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """SV1b (5.1.0, user 25.11.): the game wrote its journal anew within
        the last half hour - what a lost connection to the game's servers
        leaves (06.11., 16.11., 22.11.); the game's netLog shows nothing
        that tells a disturbed session from a normal one (checked in 13 of
        the developer's sessions). None otherwise."""
        now = time.time() if now is None else now
        ts = getattr(self.live, "rewrite_ts", None)
        if ts is None or now - ts > self.SERVER_NOTICE_S:
            return None
        return {"state": "rewrite", "since": ts, "count": getattr(self.live, "rewrites", 1)}

    def health(self) -> Dict[str, Any]:
        """The FIS's state for /api/health: version, uptime, database, journal,
        live reader."""
        live = self.live_state()
        return {
            "ok": True, "version": __version__, "uptime_s": round(time.time() - self.started, 1),
            "db": self.db.health(),
            "journal": {"dir": self.cfg.journal_dir, "exists": os.path.isdir(self.cfg.journal_dir),
                        "file": live.get("journal"), "last_event": live.get("last_event"),
                        "errors": self.live.errors},
            "watchdog": self.watchdog_state(),
            "sse_clients": self.hub.clients, "lan": self.cfg.lan,
            "cost_model": self.calib.info,
            "ai_at_runtime": False,
        }


DAY_SPANS = (1, 7, 30, 90)        # the period buttons of STATISTICS, GAIN / LOSS, GALAXY


def same_token(given: str, stored: str) -> bool:
    """Constant-time token comparison as bytes. compare_digest raises
    TypeError on a str with non-ASCII characters (A1, 5.0.1); every token
    check goes through here (S-02, audit 05.12.2026)."""
    return hmac.compare_digest(given.encode("utf-8", "replace"), stored.encode("utf-8", "replace"))


def _activity(archive: Any) -> Optional[Dict[str, Any]]:
    """F4 (5.4): the archive's activity table (spans once per journal state,
    shared by the statement and DAILY P&L); None from a stand-in archive
    without one - then each builder walks the events itself."""
    get = getattr(archive, "activity", None)
    return get() if get is not None else None


# F6c (5.4): the LEARNING STATUS parts STATISTICS keeps per state (Handler._stats_<name>)
_STATS_STEPS = ("learning", "finds", "edsm_names", "sphere", "scoop", "bio_rates", "play")
_STEP_FAILED = object()          # a kept part that raised: LEARNING STATUS fails where it is used


def _days(qs: Dict[str, Any]) -> Optional[int]:
    """M2: ?days= as one of DAY_SPANS, else None (all time) - any other value
    would only fill the answer cache with copies."""
    try:
        d = int(float((qs.get("days") or ["0"])[0]))
    except (ValueError, OverflowError):
        return None
    return d if d in DAY_SPANS else None


class Handler(BaseHTTPRequestHandler):
    """The FIS's HTTP handler: static files and the JSON API, local only unless
    the home network is switched on (token)."""
    server_version = "SHBOX-FIS/" + __version__
    app: App  # set on the class by make_server
    protocol_version = "HTTP/1.1"
    # audit 5.6 (S-2): a connection that sends nothing, or announces a body it
    # never sends, gives its thread back after this long (the live stream
    # writes at least every PING_S, so it is not cut)
    timeout = 30
    # F7 (5.4): False - STATISTICS answers an older (or the saved) part at
    # once and rebuilds in the background; True - it builds in the request
    SYNC_BUILD = False

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
        """Quiet: requests are written only with FIS_DEBUG set."""
        if os.environ.get("FIS_DEBUG"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------- E14: home-network brake
    # Devices in the home network (never the game PC itself) get at most
    # RATE_MAX data requests per RATE_WINDOW_S, and after FAIL_MAX wrong tokens
    # within FAIL_WINDOW_S nothing at all for BLOCK_S (guessing the token is
    # pointless anyway, this keeps a stuck or hostile device from hammering the
    # FIS). The page's own files count apart, up to STATIC_MAX: one page load is
    # about 60 of them, mostly "unchanged", and every open window reloads on a
    # theme change - counted with the data, the second load within 10 s lost
    # modules and the page stayed empty (user 26.12.2026).
    RATE_WINDOW_S, RATE_MAX, STATIC_MAX = 10.0, 120, 1000
    FAIL_WINDOW_S, FAIL_MAX, BLOCK_S = 600.0, 20, 600.0
    _brake_lock = threading.Lock()
    _hits: Dict[str, Any] = {}
    _fails: Dict[str, Any] = {}
    _blocked: Dict[str, float] = {}
    TRACK_MAX = 256                   # M12: addresses kept before the old ones are dropped

    @classmethod
    def _prune(cls, now: float) -> None:
        """M12 (under _brake_lock): forget addresses with nothing in their
        window any more - the three dicts grew with every device ever seen."""
        if len(cls._hits) + len(cls._fails) + len(cls._blocked) <= cls.TRACK_MAX:
            return
        for ip in [k for k, q in cls._hits.items() if not q or now - q[-1] > cls.RATE_WINDOW_S]:
            del cls._hits[ip]
        for ip in [k for k, q in cls._fails.items() if not q or now - q[-1] > cls.FAIL_WINDOW_S]:
            del cls._fails[ip]
        for ip in [k for k, until in cls._blocked.items() if now >= until]:
            del cls._blocked[ip]

    def _braked(self, static: bool = False) -> Optional[float]:
        """None = go on; else seconds to wait (answer 429). static: a file of
        the page, not data."""
        if self._local():
            return None
        ip = self.client_address[0] if self.client_address else "?"
        now = time.monotonic()
        cls = Handler
        with cls._brake_lock:
            cls._prune(now)
            until = cls._blocked.get(ip)
            if until is not None:
                if now < until:
                    return until - now
                cls._blocked.pop(ip, None)
            q = cls._hits.setdefault((ip, static), [])
            while q and now - q[0] > cls.RATE_WINDOW_S:
                q.pop(0)
            if len(q) >= (cls.STATIC_MAX if static else cls.RATE_MAX):
                return cls.RATE_WINDOW_S - (now - q[0])
            q.append(now)
        return None

    def _note_fail(self) -> None:
        if self._local():
            return
        ip = self.client_address[0] if self.client_address else "?"
        now = time.monotonic()
        cls = Handler
        with cls._brake_lock:
            q = cls._fails.setdefault(ip, [])
            while q and now - q[0] > cls.FAIL_WINDOW_S:
                q.pop(0)
            q.append(now)
            if len(q) >= cls.FAIL_MAX:
                cls._blocked[ip] = now + cls.BLOCK_S
                q.clear()

    def _too_many(self, wait: float) -> None:
        self.close_connection = True
        self._send(429, b'{"error":"too many requests"}', "application/json; charset=utf-8",
                   {"Retry-After": str(max(1, int(wait + 0.999)))})

    # ---------------------------------------------------------- helpers
    def _authorised(self, qs: Dict[str, Any]) -> bool:
        cfg = self.app.cfg
        if not cfg.lan:
            return True
        tok = (qs.get("token") or [""])[0] or self.headers.get("X-FIS-Token", "")
        if not tok and self._local_client():
            # 5.0.1: the token guards the home network; the game PC itself
            # opens the FIS as it does without LAN (the app's start page has
            # no token, a browser restart dropped the page's cookie, an old
            # cookie after a new token). A wrong token given is still wrong.
            return True
        cookie = self.headers.get("Cookie", "")
        m = re.search(r"fis_token=([A-Za-z0-9_\-]+)", cookie)
        if not tok and m:
            tok = m.group(1)
        # A1 (5.0.1): compared as bytes - compare_digest raises TypeError on a
        # str with non-ASCII characters (?token=%C3%BC), which tore the
        # connection down without an answer and without counting the try
        return bool(cfg.token) and same_token(tok, cfg.token)

    GZIP_MIN = 2048                   # smaller answers are sent as they are

    # audit 5.4 S-B3: no other page may show the FIS in a frame (clickjacking:
    # a hidden FIS under another site's buttons passed the same-origin checks).
    # The FIS frames nothing itself - its own windows are popups (?solo=).
    FRAME_HEADERS = (("X-Frame-Options", "DENY"), ("Content-Security-Policy", "frame-ancestors 'none'"))

    def end_headers(self) -> None:
        """Every response - JSON, pages, 304, the event stream, the server's
        own error pages - carries the frame headers."""
        for k, v in self.FRAME_HEADERS:
            self.send_header(k, v)
        super().end_headers()

    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None,
              cache: str = "no-store") -> None:
        if (len(body) >= self.GZIP_MIN and ctype.startswith("application/json")
                and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()):
            # R1 (5.1.0): JSON compressed when the browser takes it - GALAXY
            # 614 KB -> 120 KB (~10 ms), for the tablet in the home network
            body = gzip.compress(body, 5)
            extra = dict(extra or {}, **{"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        if self.command == "POST":
            self._drop_polls()          # F14: before the writer hears back and asks again
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if self.close_connection and "Connection" not in (extra or {}):
            self.send_header("Connection", "close")    # M10: the client knows not to reuse it
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _drop_polls(self) -> None:
        """F14 (5.4): a write (POST) - the polled answers kept so far are not given again."""
        polls = getattr(self.app, "polls", None)
        if polls is not None:
            polls.invalidate()

    # settings: only from the game PC itself, only from the FIS page
    LOCAL = ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _local(self) -> bool:
        return (self.client_address[0] if self.client_address else "") in self.LOCAL

    def _same_origin(self) -> bool:
        """A page of another site cannot send the custom header without a
        preflight (which we never answer), and its Origin would differ."""
        if self.headers.get("X-FIS-Settings") != "1":
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        port = self.app.cfg.port
        return origin in ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port, "http://[::1]:%d" % port)

    def _settings(self) -> Dict[str, Any]:
        cfg = self.app.cfg
        fw = None
        if cfg.lan:
            try:
                fw = setup.firewall_rule_ok(cfg.port)
            except Exception:
                fw = None
        db = self.app.db
        try:
            cmdrs = [{"fid": c["fid"], "name": c["name"], "carrier": bool(c["carrier"]),
                      "logins": c["logins"], "systems": c["systems"]} for c in db.commanders()]
            auto = db.commander_name(db.suggest_main()) if cmdrs else None
            prev, db.main_setting = db.main_setting, ""
            auto_fid = db.main_fid()
            db.main_setting = prev
        except Exception:
            cmdrs, auto, auto_fid = [], None, None
        return {"language": cfg.language, "open_browser": cfg.open_browser, "lan": cfg.lan,
                "port": cfg.port, "ini": cfg.ini_path, "running_lan": self.app.lan_at_start,
                # on the game PC only: the address for the tablet, with the token
                "lan_urls": setup.lan_urls(cfg.port, cfg.token) if cfg.lan and cfg.token else [],
                "firewall": fw,
                # C1: main commander ("" = automatic: the plugin's choice / suggestion)
                "main_cmdr": cfg.main_cmdr, "commanders": cmdrs,
                "main_auto": db.commander_name(auto_fid) or auto,
                # 4.11: the commander's own limits for UNSOLD DATA (M Cr / systems)
                "unsold": dict(cfg.unsold),
                "unsold_defaults": {k: v[0] for k, v in config_mod.UNSOLD_LIMITS.items()},
                # FG1: the key bindings in SHIP (reads the game's Bindings folder)
                "show_controls": cfg.show_controls,
                # FL (5.3.0): the cockpit displays, and the plugin's flow switches (EDMC, read only)
                "displays": cfg.displays, "display_auto_external": cfg.display_auto_external,
                "flow": self._flow_settings(), "hint_off": list(cfg.hint_off),
                "flow_hint": self._flow_hint(),
                # 5.0: the EDDiscovery archive - switch, file, what it added
                "edd_archive": cfg.edd_archive, "edd": self.app.archive.edd_state}

    def _content_length(self) -> int:
        """The body's announced length; -1 when it is not a number."""
        try:
            return int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return -1

    def do_POST(self) -> None:
        """The few writing calls (carrier favourites and lookups, lost and
        hidden ships, settings, the jump plan): a body of at most 4 KiB (a
        Spansh route to import: 256 KiB), under the request brake; each call
        checks who may write."""
        wait = self._braked()
        if wait is not None:
            self.close_connection = True
            return self._too_many(wait)
        url = self._url()
        if url is None:
            self.close_connection = True
            return self._error(400, "malformed address")
        limit = _POST_LIMITS.get(url.path, 4096)
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            # M10: a chunked body has no Content-Length - it would stay unread
            # in the connection and be taken for the next request
            self.close_connection = True
            return self._error(411, "length required")
        # read the (small) body first: answering before it was read makes
        # Windows reset the connection instead of delivering the answer
        n = self._content_length()
        if n > 4096 and not self._page_write_ok():
            # audit 15.12. I-01: a body over 4 KiB (a Spansh route, a Coriolis export)
            # is only read for the FIS page itself - a foreign page gets its 403 at once
            self.close_connection = True
            self._note_fail()
            return self._error(403, "only from the FIS page")
        raw = self.rfile.read(n) if 0 < n <= limit else b""
        if n > limit or n < 0:
            self.close_connection = True
            if limit < n <= max(65536, limit + 65536):
                # a too large body is still read (and dropped) up to 64 KiB over the limit, or
                # Windows resets the connection before the 400 arrives
                # (test_losthidden.test_locks failed about once in three runs)
                try:
                    self.rfile.read(n)
                except OSError:
                    pass
            return self._error(400, "bad request")
        fn = _POST_ROUTES.get(url.path)
        if fn is None:
            return self._error(404, "not found")
        try:
            return self._dispatch(url.path, fn, raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None
        except Exception:
            # A2 (5.0.1): like do_GET - a writing call that fails answers 500
            # instead of dropping the connection; the details stay in the console
            traceback.print_exc()
            try:
                return self._error(500, "internal error - see the FIS console")
            except OSError:
                return None
        finally:
            self._drop_polls()               # F14: also when nothing was sent

    def _dispatch(self, path: str, fn: Any, raw: bytes) -> None:
        """Run one POST handler - F9 review: a commander-keyed one only once
        the commander is known (else 409 COMMANDER_PENDING, nothing written).
        A caller without the page's locks still gets the handler's own 403."""
        if path in _COMMANDER_POSTS and self._page_write_ok():
            wait = self.app.commander_pending()
            if wait is not None:
                return self._json(wait, 409)
        try:
            return fn(self, raw)
        except userfile.FileBusy:
            return self._busy()                # S-B5: nothing was written

    def _post_settings(self, raw: bytes) -> None:
        """POST /api/settings: only from the game PC, only from the FIS page.
        Fields that are missing keep their value; nothing is changed when the
        request is refused."""
        if not self._local():
            return self._error(403, "settings only on the game PC")
        if not self._same_origin() or not self._local_host():     # audit 5.6 (H-1): Host as on the other writes
            return self._error(403, "settings only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        hint = body.get("hint_off")
        if hint not in (None, "") and _hint_class(hint) is None:
            return self._error(400, "bad planet class")      # audit 5.4 S-B1: nothing changed
        cfg = self.app.cfg
        if "unsold" in body:
            # 4.11: the commander's own limits for UNSOLD DATA - checked first
            before = dict(cfg.unsold)
            if not isinstance(body["unsold"], dict) or not cfg.set_unsold_limits(body["unsold"]):
                cfg.unsold = before
                return self._error(400, "limits must be whole numbers")
        lang = str(body.get("language", cfg.language)).lower()
        cfg.language = lang if lang in config_mod.LANGUAGES else cfg.language
        cfg.open_browser = bool(body.get("open_browser", cfg.open_browser))
        cfg.show_controls = bool(body.get("show_controls", cfg.show_controls))
        cfg.displays = bool(body.get("displays", cfg.displays))
        cfg.display_auto_external = bool(body.get("display_auto_external", cfg.display_auto_external))
        _hint_off(cfg, body.get("hint_off"))
        cfg.edd_archive = bool(body.get("edd_archive", cfg.edd_archive))
        self.app.archive.use_edd(cfg.edd_user_db())
        cfg.lan = bool(body.get("lan", cfg.lan))
        if "main_cmdr" in body:
            mc = str(body.get("main_cmdr") or "")
            known = {c["fid"] for c in self.app.db.commanders()}
            if mc == "" or mc in known:
                cfg.main_cmdr = mc
                self.app.db.main_setting = mc
        if cfg.lan:
            cfg.ensure_token(save=False)
        changed = False
        if body.get("new_token") is True and cfg.lan:
            cfg.new_token()
            changed = True
        cfg.setup_done = True
        cfg.save()
        out = self._settings()
        out["saved"] = True
        out["token_changed"] = changed
        out["restart"] = cfg.lan != self.app.lan_at_start
        return self._json(out)

    LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")

    def _page_write_ok(self) -> bool:
        """
        K2: may this request change a favourite? Unlike the settings (which
        can switch the LAN and the token, so game PC only) a star and a note
        are harmless and the tablet beside the screen is where you look at
        CARRIER - so the tablet may, under the same locks as every read plus
        the ones a write needs:
          * the custom header X-FIS-Settings (another site's page cannot send
            it without a preflight, which is never answered),
          * Origin, when sent, equal to this very address,
          * without LAN only a localhost Host (no DNS-rebinding detour),
          * with LAN the token (header or the page's cookie),
          * the E14 brake (do_POST) and small bodies (4 KiB).
        """
        if self.headers.get("X-FIS-Settings") != "1":
            return False
        host = self.headers.get("Host") or ""
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + host:
            return False
        if not self.app.cfg.lan:
            return self._local_host()
        return self._authorised({})

    def _local_client(self) -> bool:
        """A request of this PC to this PC: from the loopback address AND
        with a local Host header - a tablet, or this PC asking by its LAN
        address, still needs the token."""
        return self._local() and bool((self.headers.get("Host") or "").strip()) and self._local_host()

    def _local_host(self) -> bool:
        """The Host header names this PC (127.0.0.1, localhost, [::1]). A page
        of another site that re-points its own name at 127.0.0.1 (DNS
        rebinding) still sends its own name and is refused. No Host at all
        (HTTP/1.0 tools) cannot come from a browser and is let through."""
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return True
        name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        return name in self.LOCAL_HOSTS

    def _post_favourite(self, raw: bytes) -> None:
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "favourites only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        from . import carriers
        cs = str(body.get("callsign") or "")
        if not carriers.is_callsign(cs):
            return self._error(400, "bad callsign")
        app = self.app
        fid = app.archive.commander()[0]
        info = carriers.known_of(app.archive).get(cs)
        note = body.get("note")
        try:
            fav = app.favourites.set_favourite(fid, cs, bool(body.get("on", True)),
                                               note=None if note is None else str(note), info=info)
        except ValueError as exc:
            return self._error(400, str(exc))
        seen = app.lookup.from_nearby(cs) if fav is not None and not fav.get("online") else None
        if seen:
            app.favourites.set_online(fid, cs, seen)     # H2: starred from the nearby list
        return self._json({"callsign": cs, "favourite": fav is not None, "note": (fav or {}).get("note", "")})

    def _post_panel_sweep(self, raw: bytes = b"") -> None:
        """WF2, POST /api/panelsweep/close: 'Panel checked' - the plugin closes
        the NAV panel sweep at the current system (it reads the file at its
        next Status.json update). The FIS page only; with LAN the token."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        from . import panelsweep
        try:
            res = panelsweep.write_close(self.app.panel_sweep_path, self.app.live_state())
        except OSError:
            return self._error(500, "could not write the request")
        return self._json(res, 409 if res.get("error") else 200)

    def _get_wayfinder(self, qs: Dict[str, Any]) -> None:
        """WF3: WAYFINDER's state for GALAXY, with the panel sweep while on."""
        from . import panelsweep
        live = self.app.live_state()
        out = dict(live.get("wayfinder") or {})
        out["panel_sweep"] = panelsweep.build(live, self.app.db)
        return self._json(out)

    def _get_permit_marks(self, qs: Dict[str, Any]) -> None:
        """WF4: the own permit marks and their text for a bug report."""
        from .model import plugin
        pm = getattr(plugin(), "permitmarks", None)
        marks = pm.read(self.app.permit_path) if pm else []
        return self._json({"marks": marks, "text": pm.export_text(marks) if pm and marks else ""})

    def _post_permit_marks(self, raw: bytes = b"") -> None:
        """
        WF4, POST /api/permitmarks {"action": "add", "scope": "system" |
        "sector", "name", "id64", "pos"} or {"action": "remove", "name",
        "id64"}: the commander's own mark "the galaxy map shows permit here"
        (FIS/permit_marks.json). A real permit (EDDiscovery) is not marked.
        The FIS page only; with LAN the token.
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        from .model import plugin
        pm = getattr(plugin(), "permitmarks", None)
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        if pm is None or not isinstance(body, dict):
            return self._error(400, "bad request")
        name, raw_id = str(body.get("name") or "")[:80], body.get("id64")
        id64 = jsonsafe.to_id64(raw_id) if raw_id is not None else None
        if raw_id is not None and id64 is None:
            return self._error(400, "bad id64")                 # audit 5.4 S-B6
        try:
            with self.app._wayfinder_lock:
                if body.get("action") == "remove":
                    pm.remove(self.app.permit_path, name, id64)
                elif body.get("action") == "add":
                    edd = self.app.edd_stars()
                    if id64 is not None and edd and id64 in edd.permits():
                        return self._error(409, "a real permit (EDDiscovery) - not an own mark")
                    pm.add(self.app.permit_path, str(body.get("scope") or ""), name, id64, body.get("pos"))
                else:
                    return self._error(400, "action: add or remove")
        except ValueError as e:
            return self._error(400, "mark: %s" % e)
        except pm.FileBusy:
            return self._busy()                    # review 20.12.2026: busy is 503, nothing written
        except OSError:
            return self._error(500, "could not write the marks")
        return self._get_permit_marks({})

    def _get_return_points(self, qs: Dict[str, Any]) -> None:
        """5.3 RETURN POINTS: the paused sphere (the plugin's, read only) and the
        remembered systems, with the distance to you and to the carrier."""
        from . import returnpoints
        app = self.app
        you = (app.live_state().get("system") or {}).get("pos")
        if app.archive_loading():              # F9: the carrier comes with the archive
            return self._json(dict(returnpoints.build(app.return_points.get(app.fid()),
                                                      returnpoints.paused_sphere(app.db), you, None), archive=LOADING))
        return self._json(returnpoints.build(app.return_points.get(app.fid()), returnpoints.paused_sphere(app.db),
                                             you, app.carrier_now()))

    def _post_return_points(self, raw: bytes = b"") -> None:
        """
        5.3, POST /api/returnpoints {"action": "add", "name", "id64", "note"}
        or {"action": "remove", "name", "id64"}: remember / forget a system to
        come back to (FIS/return_points.json). The position comes from the
        journals or the plugin database. The FIS page only; with LAN the token.
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        body = self._body(raw)
        if body is None:
            return self._error(400, "bad request")
        app = self.app
        name = str(body.get("name") or "")[:80]
        id64 = jsonsafe.to_id64(body["id64"]) if body.get("id64") else None
        if body.get("id64") and id64 is None:
            return self._error(400, "bad id64")                 # audit 5.4 S-B6: range too
        try:
            if body.get("action") == "remove":
                app.return_points.remove(app.fid(), name, id64)
            elif body.get("action") == "add":
                app.return_points.add(app.fid(), *self._return_place(name, id64), note=body.get("note"))
            else:
                return self._error(400, "action: add or remove")
        except ValueError as e:
            return self._error(400, str(e))
        except OSError:
            return self._error(500, "could not write the return points")
        return self._get_return_points({})

    def _return_place(self, name: str, id64: Optional[int]) -> Tuple[str, Optional[int], Any]:
        """(name, id64, position) of a system to remember: the plugin database
        first, else the journals' StarPos."""
        from . import galaxy
        db = self.app.db
        row = (db.system_by_id64(id64) if id64 else None) or (db.system_by_name(name) if name else None)
        if row is None:
            return name, id64, galaxy._positions(self.app.archive, db)(name)
        pos = [row["x"], row["y"], row["z"]] if row["x"] is not None else galaxy._positions(self.app.archive, db)(name)
        return name or row["name"], id64 or row["id64"], pos

    def _post_hint_off(self, raw: bytes = b"") -> None:
        """
        E7, POST /api/display/hint_off {"cls": planet class}: "don't ask
        again" for the profile hint of the cockpit displays (fis.ini). Like a
        favourite harmless, so the tablet may - the FIS page only, with LAN
        the token. The profile itself never changes here.
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        if not isinstance(body, dict) or not _hint_off(self.app.cfg, body.get("cls")):
            return self._error(400, "cls missing")
        self.app.cfg.save()
        return self._json({"ok": True, "hint_off": list(self.app.cfg.hint_off)})

    def _post_wayfinder(self, raw: bytes = b"") -> None:
        """
        WF3, POST /api/wayfinder {"action": "on", "goal": {kind, name, id64,
        pos}} or {"action": "off"}: the WAYFINDER switch, written for the
        plugin (FIS/wayfinder_mode.json, this commander's entry). The FIS
        page only; with LAN the token.
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        from . import wayfindmode
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        action = body.get("action") if isinstance(body, dict) else None
        app = self.app
        cmdr = app.archive.commander()[0]
        try:
            with app._wayfinder_lock:
                if action == "off":
                    wayfindmode.write(app.wayfinder_path, cmdr, False, reason="manual")
                elif action == "on":
                    goal = wayfindmode.goal_from(body.get("goal"), app.db)
                    if goal.get("error"):
                        return self._error(400, "goal: " + goal["error"])
                    wayfindmode.write(app.wayfinder_path, cmdr, True, goal)
                else:
                    return self._error(400, "action: on or off")
        except OSError:
            return self._error(500, "could not write the switch")
        return self._json(app.live_state()["wayfinder"])

    def _post_learning_reset(self, raw: bytes) -> None:
        """
        SK3, POST /api/learning/reset {"part": "route" | "work" | "fuel" | "value" | "exist" | "approach"}:
        forget what a model learnt - measurements before now are left out
        from then on, here and in the plugin at its next start. Same locks
        as a favourite (the FIS page only; with LAN the token).
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "resets only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
            part = str(body.get("part") or "") if isinstance(body, dict) else ""
        except (ValueError, UnicodeDecodeError):
            part = ""
        app = self.app
        lr = app.model.plugin().learnreset
        if lr is None or part not in lr.PARTS:
            return self._error(400, "bad request")
        now = time.time()
        ship = app.live.reset_fuel(now) if part == "fuel" else None
        if part == "fuel" and ship is None:
            return self._error(409, "no ship known yet")
        try:
            lr.mark(app.learn_reset_path, part, now, ship=ship)
        except lr.FileBusy:
            return self._busy()                    # review 20.12.2026: busy is 503, nothing written
        except (OSError, ValueError):
            return self._error(500, "could not write the reset")
        if part not in ("fuel", "approach"):
            threading.Thread(target=app.calib.run_once, name="fis-calib", daemon=True).start()
        return self._json({"part": part, "since": now})

    def _post_unsold_sold(self, raw: bytes) -> None:
        """
        SM1, POST /api/unsold/sold {"parts": ["explo", "bio"], "ts": null}:
        the game logged no sale, so the commander marks their data as sold -
        what was scanned before ts (default now; never in the future) counts
        as sold, here and in the plugin. Only the FIS's learn_reset.json
        changes. Same locks as a favourite (the FIS page only; with LAN the
        token).
        """
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body = None
        app = self.app
        lr = app.model.plugin().learnreset
        now = time.time()
        parts = body.get("parts", ["explo", "bio"]) if isinstance(body, dict) else None
        ts = body.get("ts") if isinstance(body, dict) else None
        if (lr is None or not isinstance(parts, list) or not parts
                or any(p not in lr.SOLD_PARTS for p in parts)
                or (ts is not None and (not isinstance(ts, (int, float)) or isinstance(ts, bool)
                                        or not 0 < ts <= now))):
            return self._error(400, "bad request")
        fid = app.archive.commander()[0]
        if not fid:
            return self._error(409, "no commander known yet")
        ts = now if ts is None else float(ts)
        try:
            lr.mark_sold(app.learn_reset_path, fid, ts, tuple(parts))
        except lr.FileBusy:
            return self._busy()                    # review 20.12.2026: busy is 503, nothing written
        except (OSError, ValueError):
            return self._error(500, "could not write the mark")
        return self._json({"parts": parts, "ts": ts})

    def _post_lost_hidden(self, raw: bytes) -> None:
        """SHIP -> LOST DATA: hide crash losses from the list, or show them
        all again. Only the FIS's own lost_hidden.json changes - the plugin
        database stays read-only, the tasks stay planned.
          {"hide": [{"id64": n, "what": null | "scan" | "map" | "bio:<species>"}]}
          {"cap": 100 | 250 | 500 | 1000}   every listed system farther away
          {"reset": true}"""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        app = self.app
        fid = app.archive.commander()[0]
        store = app.lost_hidden
        if body.get("reset") is True:
            return self._json({"shown": store.reset(fid)})
        try:
            lost = app.db.lost_summary(fid)
        except Exception:
            lost = []
        if "cap" in body:
            items = self._lost_beyond(body, lost, store.get(fid))
        else:
            items = self._lost_listed(body)
        if items is None:
            return None                       # the error is sent
        try:
            n = store.hide(fid, items, lost)
        except ValueError as exc:
            return self._error(400, str(exc))
        return self._json({"hidden": n})

    def _lost_beyond(self, body: Dict[str, Any], lost: Any, hidden: Any
                     ) -> Optional[List[Tuple[int, Optional[str]]]]:
        """{"cap": ly}: every listed system farther away; None after an error."""
        from . import losthidden
        if body["cap"] not in losthidden.CAPS_LY or isinstance(body["cap"], bool):
            self._error(400, "bad cap")
            return None
        pos = (self.app.live_state().get("system") or {}).get("pos")
        if not pos:
            self._error(409, "position unknown")
            return None
        vis, _ = losthidden.apply(lost, hidden, pos)
        return [(s["id64"], None) for s in losthidden.beyond(vis, body["cap"])]

    def _lost_listed(self, body: Dict[str, Any]) -> Optional[List[Tuple[int, Optional[str]]]]:
        """{"hide": [...]}: at most 50 entries, each checked; None after an error."""
        from . import losthidden
        items: List[Tuple[int, Optional[str]]] = []
        hide = body.get("hide")
        if not isinstance(hide, list) or not hide or len(hide) > 50:
            self._error(400, "bad request")
            return None
        from .jsonsafe import as_id64
        for h in hide:
            # 5.1.0: a large id64 comes back as text (jsonsafe)
            sid = as_id64(h.get("id64")) if isinstance(h, dict) else None
            if sid is None or not losthidden.valid_what(h.get("what")):
                self._error(400, "bad entry")
                return None
            items.append((sid, h.get("what")))
        return items

    def _post_lookup(self, raw: bytes) -> None:
        """K5: one favourite's position at Spansh - on a click, cached 6 h."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "lookups only from the FIS page")
        try:
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "bad request")
        from . import carriers
        cs = str(body.get("callsign") or "")
        if not carriers.is_callsign(cs):
            return self._error(400, "bad callsign")
        app = self.app
        fid = app.archive.commander()[0]
        fav = app.favourites.get(fid)["favourites"].get(cs)
        if not fav:
            return self._error(400, "only favourites are looked up")
        hit = app.lookup.cached(fav)
        if hit:
            return self._json(dict(hit, callsign=cs, cached=True))

        lookup = app.lookup

        def work() -> Tuple[int, Any]:
            res = lookup.lookup(cs)
            if res.get("error"):
                return (503 if res["error"] != "offline" else 409), dict(res, callsign=cs)
            app.favourites.set_online(fid, cs, res)
            return 200, dict(res, callsign=cs, cached=False)
        return self._job("lookup-" + cs, work)

    def _job(self, key: str, work: Any) -> None:
        """Befund 6: start the lookup in a worker (unless that job still
        runs) and answer at once; the page asks GET /api/jobs?key=..."""
        self.app.jobs.start(key, work)
        return self._json({"job": key, "pending": True}, 202)

    def _get_jobs(self, qs: Dict[str, Any]) -> None:
        """Befund 6: {pending, code, result} of a lookup started by a click."""
        key = (qs.get("key") or [""])[0]
        j = self.app.jobs.get(key) if key else None
        if j is None:
            return self._error(404, "no such job")
        return self._json(j)

    def _body(self, raw: bytes) -> Optional[Dict[str, Any]]:
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):        # RecursionError: deeply nested
            return None
        return body if isinstance(body, dict) else None

    def _post_jumpplan(self, raw: bytes) -> None:
        """JUMP PLAN: plan the carrier's jumps to a target (name or id64,
        optionally a body) - from your own data, checked and extended with
        EDDiscovery's star database. Nothing goes online."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "plans only from the FIS page")
        body = self._body(raw)
        if body is None:
            return self._error(400, "bad request")
        from . import jumpplan
        app = self.app
        car = app.carrier_now()
        if not car or not car.get("pos"):
            return self._error(409, "carrier position unknown")
        edd = app.edd_stars()
        own = jumpplan.own_stars(app.db, app.archive.events())
        permits = edd.permits() if edd else set()
        own.drop(permits)                    # a carrier cannot go to a permit-locked system
        id64 = jsonsafe.to_id64(body["id64"]) if body.get("id64") else None
        if body.get("id64") and id64 is None:
            return self._error(400, "bad id64")                 # audit 5.4 S-B6: range too
        target = jumpplan.resolve(own, edd, name=str(body.get("name") or "")[:80] or None, id64=id64)
        if target is None:
            return self._json({"error": "target unknown", "spansh": True}, 404)
        if target["name"].lower() == (car["system"] or "").lower():
            return self._json({"ok": False, "here": True, "spansh": False})
        bid = body.get("body_id")
        plan = jumpplan.make_plan({"name": car["system"], "pos": car["pos"]}, target, own, edd, time.time(),
                                  body=str(body.get("body") or "")[:80] or None,
                                  body_id=bid if isinstance(bid, int) else None)
        plan["target"]["permit"] = bool(target.get("id64") and int(target["id64"]) in permits)
        if plan["hops"]:
            app.jumpplans.set_plan(app.archive.commander()[0], plan)
        return self._json({"ok": bool(plan["hops"]), "plan": plan, "spansh": not plan["hops"]})

    def _post_jumpplan_import(self, raw: bytes) -> None:
        """JUMP PLAN: a route the commander computed at Spansh (its JSON or
        CSV export, chosen or pasted in the page) becomes the plan. The FIS
        reads no file itself and asks nothing online."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "plans only from the FIS page")
        body = self._body(raw)
        from . import jumpplan
        jumps = jumpplan.parse_spansh(str((body or {}).get("text") or ""))
        if not jumps:
            return self._error(400, "not a Spansh fleet carrier route (JSON or CSV)")
        app = self.app
        own = jumpplan.own_stars(app.db, app.archive.events())
        plan = jumpplan.spansh_plan(jumps, own, app.edd_stars(), time.time())
        if plan is None:
            return self._error(400, "the route has no jump")
        app.jumpplans.set_plan(app.archive.commander()[0], plan)
        car = app.carrier_now() or {}
        return self._json({"ok": True, "plan": plan,
                           "other_start": (car.get("system") or "").lower() != plan["start"]["name"].lower()})

    def _post_jumpplan_full(self, raw: bytes) -> None:
        """JUMP PLAN: the target is full - with "report" the commander's
        report is kept for learning (a system fills and empties within
        minutes: a hint, never a rule); always the alternatives: other bodies
        of the system, then systems near it within a laden jump of a
        transporter on board, reachable from the jump before the target."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "plans only from the FIS page")
        body = self._body(raw) or {}
        from . import jumpplan
        app = self.app
        fid = app.archive.commander()[0]
        saved = app.jumpplans.get(fid)
        plan = saved["plan"]
        if not plan or not plan.get("hops") or not plan["target"].get("pos"):
            return self._error(409, "no plan with a target position")
        tgt, now, evs = plan["target"], time.time(), app.archive.events()
        sight = jumpplan.sightings(evs)
        if body.get("report"):
            app.jumpplans.report_full(fid, {"system": tgt["name"], "id64": tgt.get("id64"), "body": tgt.get("body"),
                                            "ts": now, "seen": jumpplan.seen_at(sight, tgt.get("id64"), now)})
        ships = jumpplan.transporters(app.archive.fleet()["ships"], jumpplan.laden_seen(evs))
        pick = next((x for x in ships if x["id"] == body.get("ship")), ships[0] if ships else None)
        laden = pick["laden"] if pick else jumpplan.DEFAULT_LADEN
        hops = plan["hops"]
        before = hops[-2]["pos"] if len(hops) > 1 and hops[-2].get("pos") else plan["start"]["pos"]
        own = jumpplan.own_stars(app.db, evs)
        if app.edd_stars():
            own.drop(app.edd_stars().permits())
        finders = [own] + ([app.edd_stars()] if app.edd_stars() else [])
        avoid = [r["system"] for r in app.jumpplans.get(fid)["full"] if now - (r.get("ts") or 0) <= jumpplan.FULL_FRESH]
        alts = jumpplan.alternatives(tgt, before, finders, laden, bool(body.get("fewest", True)), avoid, sight, now)
        bodies = []
        if tgt.get("id64") and app.db.exists:
            bodies = [b["name"] for b in app.db.bodies_of(int(tgt["id64"])) if b["name"] != tgt.get("body")][:8]
        return self._json({"alternatives": alts, "bodies": bodies, "ship": pick, "laden": laden,
                           "fewest": bool(body.get("fewest", True)), "reported": bool(body.get("report"))})

    def _post_jumpplan_online(self, raw: bytes = b"") -> None:
        """JUMP PLAN: the carriers Spansh knows in the target - only in the
        bubble, only on a click, through the same gateway, cache and daily
        cap as "carriers near me" (online.CarrierLookup.nearby)."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "lookups only from the FIS page")
        from . import jumpplan
        plan = self.app.jumpplans.get(self.app.archive.commander()[0])["plan"]
        tgt = (plan or {}).get("target") or {}
        if not tgt.get("pos") or not jumpplan.in_bubble(tgt["pos"]):
            return self._error(409, "only for targets in the bubble")
        lookup = self.app.lookup

        def work() -> Tuple[int, Any]:
            res = lookup.nearby(tgt["pos"])
            if res.get("error"):
                return (503 if res["error"] != "offline" else 409), res
            return 200, jumpplan.carriers_in(res, tgt)
        return self._job("jumpplan-online", work)

    def _post_jumpplan_clear(self, raw: bytes = b"") -> None:
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "plans only from the FIS page")
        self.app.jumpplans.set_plan(self.app.archive.commander()[0], None)
        return self._json({"ok": True})

    def _post_nearby(self, raw: bytes = b"") -> None:
        """H2: carriers near the commander at Spansh - on a click only, one
        request per region and day (online.CarrierLookup.nearby)."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "lookups only from the FIS page")
        from .live import star_pos
        pos = star_pos(((self.app.live_state() or {}).get("system") or {}).get("pos"))
        if pos is None:
            return self._error(409, "position unknown - jump once or open the galaxy map")
        # one request up to 5000 ly everywhere: within 100 ly as ever, and the
        # rescue list when nothing is that close (a border "1000 ly from Sol"
        # took empty space 670 ly out for the bubble - user 19.11.)
        app = self.app
        fid, lookup = app.archive.commander()[0], app.lookup

        def work() -> Tuple[int, Any]:
            res = lookup.nearby(pos, deep=True)
            if res.get("error"):
                return (503 if res["error"] != "offline" else 409), res
            try:            # what was shown joins KNOWN CARRIERS (user 19.11.)
                app.favourites.note_online(fid, (res.get("carriers") or []) + (res.get("rescue") or []))
            except (OSError, userfile.FileBusy):
                pass
            return 200, res
        return self._job("nearby", work)

    def _json(self, obj: Any, code: int = 200) -> None:
        from . import jsonsafe                 # id64 beyond 2^53 as text (5.1.0)
        body = jsonsafe.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _error(self, code: int, msg: str) -> None:
        self._json({"error": msg}, code)

    def _busy(self) -> None:
        """S-B5: a user file could not be read right now - nothing was written."""
        try:
            return self._error(503, "a file is busy - try again in a moment")
        except OSError:
            return None

    def _url(self) -> Optional[ParseResult]:
        """The requested address in parts; None when it is none ("http://[/")."""
        try:
            return urlparse(self.path)
        except ValueError:
            return None

    # ------------------------------------------------------------- verbs
    def do_HEAD(self) -> None:
        """As GET (the body is sent the same way)."""
        self.do_GET()

    def do_GET(self) -> None:
        """Static files, the JSON API and the live event stream, under the
        request brake."""
        url = self._url()
        wait = self._braked(static=url is not None and not url.path.startswith("/api/"))
        if wait is not None:
            return self._too_many(wait)
        if url is None:
            return self._error(400, "malformed address")
        qs = parse_qs(url.query)
        if not self.app.cfg.lan and not self._local_host():
            # DNS rebinding: refused, but not counted for the brake - every
            # such request comes from 127.0.0.1, and the brake would then
            # lock out the commander's own browser too
            return self._error(403, "this PC only - open http://127.0.0.1:%d/" % self.app.cfg.port)
        if not self._authorised(qs):
            self._note_fail()
            return self._error(401, "token required")
        path = url.path
        try:
            if path == "/api/events":
                return self._api(path, qs)              # stays open for hours: no connection held
            if path.startswith("/api/"):
                with self.app.db.shared():              # one database connection per answer
                    return self._api(path, qs)
            return self._static(path, qs)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None
        except userfile.FileBusy:
            return self._busy()
        except Exception:
            # N10: the details (paths, names, values) stay in the FIS console;
            # the browser - possibly a tablet in the home network - learns
            # only that something went wrong
            traceback.print_exc()
            try:
                return self._error(500, "internal error - see the FIS console")
            except OSError:
                return None

    def _settings_qr(self, qs: Dict[str, Any]) -> None:
        """The tablet address WITH token as QR code - same rule as the
        settings: only the game PC itself ever sees it."""
        if not self._local():
            return self._error(403, "settings only on the game PC")
        # M13 (5.0.1): only the addresses - the whole settings record asked
        # the firewall (netsh, 0.6 s and more each time) for every QR code
        cfg = self.app.cfg
        urls = setup.lan_urls(cfg.port, cfg.token) if cfg.lan and cfg.token else []
        if not urls:
            return self._error(404, "home network is off")
        try:
            i = int((qs.get("i") or ["0"])[0])
        except ValueError:
            i = 0
        text = urls[i] if 0 <= i < len(urls) else urls[0]
        # 5.3.0: a cockpit display link - the view's own parameters behind the
        # token, only the few a display link has
        extra = _link_query((qs.get("q") or [""])[0])
        if extra:
            text += "&" + extra
        return self._send(200, qr_mod.svg(text).encode("utf-8"), "image/svg+xml; charset=utf-8")

    def _controls(self) -> Dict[str, Any]:
        """FG1: the key bindings - read only while switched on in the settings."""
        if not self.app.cfg.show_controls:
            return {"enabled": False}
        from . import bindings
        st = (self.app.live_state() or {}).get("status") or {}
        return dict(bindings.read_with_conflicts(), enabled=True, fire_group=st.get("fire_group"))

    def _api(self, path: str, qs: Dict[str, Any]) -> None:
        """One GET of the JSON API: a fixed path from _GET_ROUTES, a system or a body."""
        route = _GET_ROUTES.get(path)
        if route is not None:
            if path in _ARCHIVE_ROUTES:
                pending = self.app.archive_pending()      # F2: never an answer from the half-read archive
                if pending is not None:
                    saved = self._saved_statistics(qs) if path == "/api/statistics" else None
                    return self._json(saved if saved is not None else pending)     # F7: the saved one
            return route(self, qs)
        app = self.app
        m = app.model
        mm = _RE_SYS.match(path) or _RE_BODY.match(path)
        ids = [jsonsafe.to_id64(g) for g in mm.groups()] if mm else []
        if None in ids:
            return self._error(400, "bad id64")                 # audit 5.4 S-B6: beyond SQLite's range
        if mm and mm.re is _RE_SYS:
            return self._json(app.system(ids[0], _pos_choice(qs)))
        if mm:
            loading = app.archive_loading()            # F9: no journal parts until the archive is loaded
            out = m.build_body(app.db, ids[0], ids[1], None if loading else app.archive, fid=app.fid())
            if out is None:
                return self._error(404, "body not found")
            if loading:
                out = dict(out, archive=LOADING, **{k: None for k in BODY_ARCHIVE_PARTS})
            return self._json(out)
        return self._error(404, "unknown endpoint")

    def _get_health(self, qs: Dict[str, Any]) -> None:
        """The FIS's state: version, uptime, database, journal, live reader."""
        app = self.app
        return self._json(app.health())

    def _get_settings(self, qs: Dict[str, Any]) -> None:
        """The settings page's values - only on the game PC."""
        if not self._local():
            return self._error(403, "settings only on the game PC")
        return self._json(self._settings())

    def _get_settings_qr(self, qs: Dict[str, Any]) -> None:
        """The QR code for a device in the home network."""
        return self._settings_qr(qs)

    def _get_controls(self, qs: Dict[str, Any]) -> None:
        """The key bindings for SHIP, when switched on."""
        return self._json(self._controls())

    def _get_config(self, qs: Dict[str, Any]) -> None:
        """Language and the addresses for other devices, never the token."""
        app = self.app
        # addresses for other devices, never the token (that stays on this PC)
        from . import files
        return self._json({"language": app.cfg.language, "lan": app.cfg.lan,
                           "port": app.cfg.port,
                           "lan_urls": setup.lan_urls(app.cfg.port, "") if app.cfg.lan else [],
                           # 4.12: missing or damaged files (relative names only)
                           "files": files.for_browser()})

    def _get_notes(self, qs: Dict[str, Any]) -> None:
        """5.3 (H1): notes the plugin leaves for a banner - EDMC loses the
        ship's Loadouts (edmcnote); 5.4 (H3): the overlay names another ship
        than the FIS's Loadout. Read only."""
        from . import edmcnote
        app = self.app
        loading = app.archive_loading()          # F9: not while the archive loads
        lo = None if loading else app.live_state().get("loadout")
        return self._json({"loadout": edmcnote.loadout_note(app.db),
                           "ship": None if loading else edmcnote.ship_mismatch(app.db, lo)})

    def _get_events(self, qs: Dict[str, Any]) -> None:
        """The live event stream (server-sent events)."""
        return self._sse()

    def _get_live(self, qs: Dict[str, Any]) -> None:
        """The live state."""
        app = self.app
        return self._json(app.live_state())

    def _flow_settings(self) -> Dict[str, Any]:
        """FL: the plugin's flow switches and profile (EDMC config.toml, read only)."""
        from . import flowfacts
        st = self.app.model.plugin().systasks
        try:
            raw = self.app.cfg._plugin_settings()
        except Exception:
            raw = None
        return flowfacts.plugin_settings(raw, tuple(st.PROFILES) if st is not None else ("full",), st)

    def _flow_hint(self) -> Optional[Dict[str, Any]]:
        """E7: the one profile hint for SETTINGS > COCKPIT DISPLAYS, or None."""
        if not self.app.cfg.displays:
            return None
        try:
            from . import flowdisplay
            hs = flowdisplay.page_debrief(self.app, self._flow_settings())["debrief"]["hints"]
        except Exception:
            return None
        return hs[0] if hs else None

    def _get_display(self, qs: Dict[str, Any]) -> None:
        """
        FL (5.3.0): the data of the cockpit displays (view `display`), read
        only, schema v1 - for the FIS's own view and for devices we do not
        build. Off until switched on in SETTINGS > COCKPIT DISPLAYS.
        """
        from . import flowdisplay, pollcache
        app, settings = self.app, self._flow_settings()
        # F14 (5.4): one build per live state for every display asking within TTL_S
        return self._json(app.polls.get("display", pollcache.signature(app, qs, settings),
                                        lambda: flowdisplay.build(app, settings)))

    def _get_system_current(self, qs: Dict[str, Any]) -> None:
        """The SYSTEM record of the current system."""
        app = self.app
        id64 = app.current_id64()
        if not id64:
            return self._error(404, "no current system yet")
        return self._json(app.system(id64, _pos_choice(qs)))

    def _get_briefing(self, qs: Dict[str, Any]) -> None:
        """The BRIEFING of the jump target, with the carriers there."""
        app = self.app
        m = app.model
        loading = app.archive_loading()        # F9: the journal parts wait for the archive
        live = app.live_state()
        evs, fav = (None, None) if loading else self._no_scoop_inputs(live)
        out = m.build_briefing(app.db, live, fid=app.fid(), edd=app.edd_stars(), evs=evs, fav=fav)
        out["carriers_here"] = None if loading else app.carriers_here(live)
        # at the jump target when there is one (11.11.: a carrier left
        # behind in the current system says nothing about the next one)
        out["carriers_where"] = "target" if out.get("target") else "here"
        out["dead_end"] = None if loading else self._dead_end(live)                 # SG1 (5.2.0)
        out["bio_target"] = None if loading else self._bio_briefing(out)            # BZ2 (5.2.0)
        out["security"] = None if loading else self._target_security(out)          # 5.4: criminal target
        out["factions"] = None if loading else self._target_factions(out)          # R1 (5.6.0)
        out["wayfinder"] = self._wayfinder_best(out.get("wayfinder"), live)   # LN3
        out["permit_mark"] = self._permit_briefing(out, live)                 # WF4b
        out["wayfinder_offer"] = self._wayfinder_offer(out, live)             # 5.4: the switch by hand
        from . import returnpoints
        out["sphere_paused"] = returnpoints.paused_sphere(app.db)               # 5.3: the return hint
        if loading:
            self._refuel_loading(out, live)
            out["archive"] = LOADING
        return self._json(out)

    def _target_security(self, out: Dict[str, Any]) -> Optional[Dict[str, str]]:
        """5.4: the target's last known SystemSecurity when it was criminal
        (or anarchy) - from the archive only, so only after it is loaded."""
        tg = out.get("target")
        if not tg:
            return None
        from . import syssecurity
        try:
            arch = self.app.archive
            idx = arch.memo("syssecurity", lambda: syssecurity.index(arch.events()), clone=lambda x: x)
            return syssecurity.criminal(idx, tg.get("id64"), tg.get("name"))
        except Exception:
            log.debug("target security lookup failed", exc_info=True)
            return None

    def _target_factions(self, out: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """R1 (5.6.0): the target's factions as last seen, your standing with each and what
        each already gave you (factions.briefing) - from the archive only."""
        tg = out.get("target")
        if not tg:
            return None
        from . import factions
        try:
            arch = self.app.archive
            idx = arch.memo("factions", lambda: factions.index(arch.events()), clone=lambda x: x)
            return factions.briefing(idx, tg.get("id64"), tg.get("name"))
        except Exception:
            log.debug("target factions lookup failed", exc_info=True)
            return None

    def _refuel_loading(self, out: Dict[str, Any], live: Dict[str, Any]) -> None:
        """F9: a ship without a fuel scoop - its refuel plan on the route
        (NS6, fuel_route.refuel) needs the archive's stations and carriers:
        None until it is loaded, and no refuel stop marked on the route."""
        fr = out.get("fuel_route")
        try:
            scoopless = getattr(self.app.model._fuel_state(live), "scoop", None) is False
        except Exception:
            scoopless = False
        if not fr or not (scoopless or fr.get("refuel")):
            return
        out["fuel_route"] = dict(fr, refuel=None)
        for p in out.get("navroute") or []:
            p.pop("refuel_stop", None)

    def _no_scoop_inputs(self, live: Dict[str, Any]) -> Tuple[Optional[List[Dict[str, Any]]], Optional[Dict[str, Any]]]:
        """NS6 (5.4): the archive's events and the favourites for the refuel
        plan on the route - read only for a ship without a fuel scoop."""
        app = self.app
        try:
            if getattr(app.model._fuel_state(live), "scoop", None) is not False:
                return None, None
            return app.archive.events(), app.fuel_favourites()
        except Exception:
            return None, None

    def _wayfinder_offer(self, out: Dict[str, Any], live: Dict[str, Any]) -> bool:
        """5.4: BRIEFING offers WAYFINDER's one-click switch (wayfindmode.offer):
        a pick without a route, or the target or the current system marked
        by hand as permit-locked."""
        from . import wayfindmode
        cur = (live or {}).get("system") or {}
        mark = bool((out.get("permit_mark") or {}).get("mark"))
        if not mark:
            marked = self.app.permit_marked()
            try:
                mark = bool(marked and cur.get("name") and marked(cur["name"], cur.get("id64")))
            except Exception:
                mark = False
        return wayfindmode.offer(live, bool((out.get("wayfinder") or {}).get("active")), mark)

    def _permit_briefing(self, b: Dict[str, Any], live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """WF4b (user 05.12.): "Report as permit locked" in the BRIEFING - for
        the target just selected (FSDTarget): its own permit mark, or that it
        is a real permit (EDDiscovery). Never the current system: you are in
        it, so it is not locked (user 05.12.)."""
        tg = b.get("target") or {}
        cur = (live or {}).get("system") or {}
        name, id64 = tg.get("name"), tg.get("id64")
        if not name or (id64 and id64 == cur.get("id64")) or str(name).lower() == str(cur.get("name") or "").lower():
            return None
        marked = self.app.permit_marked()
        try:
            edd = self.app.edd_stars()
            real = bool(id64 and edd and int(id64) in edd.permits())
        except Exception:
            real = False
        pos = tg.get("pos")
        return {"name": name, "id64": id64, "pos": pos if isinstance(pos, (list, tuple)) else None,
                "mark": marked(name, id64) if marked else None, "real": real}

    def _wayfinder_best(self, wf: Optional[Dict[str, Any]], live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """LN3: WAYFINDER gets the best hop for the search (NEXT HOP's head),
        as a copy - wayfind keeps its own cache."""
        if not wf or not wf.get("active"):
            return wf
        from . import nexthop
        try:
            best = nexthop.best_for_wayfinder(self.app.db, live, self.app._learn_marks().get("exist"),
                                              marked=self.app.permit_marked())
        except Exception:
            best = None
        return dict(wf, best=best)

    def _bio_briefing(self, b: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """BZ2: suited for valuable bio - for the jump target; None on trouble."""
        tg = b.get("target")
        if not tg:
            return None
        from . import biotarget
        try:
            sid = tg.get("id64")
            if not sid and tg.get("name"):
                row = self.app.db.system_by_name(tg["name"])
                sid = row["id64"] if row is not None else None
            return biotarget.briefing(self.app.db, sid, tg.get("star_class"), self.app.archive.organic_values())
        except Exception:
            return None

    def _get_biotarget(self, qs: Dict[str, Any]) -> None:
        """BZ1: the species to choose from and, with ?target=, where it fits
        and the known planets with the best chance (optionally ?radius= ly)."""
        from . import biotarget
        app = self.app
        loading = app.archive_loading()        # F9: what your sales paid comes with the archive
        values = {} if loading else app.archive.organic_values()
        out: Dict[str, Any] = {"targets": biotarget.targets(app.db, values)}
        if loading:
            out["archive"] = LOADING
        tgt = (qs.get("target") or [""])[0].strip()
        if tgt:
            try:
                radius = float((qs.get("radius") or ["0"])[0]) or None
            except ValueError:
                radius = None
            pos = ((app.live_state() or {}).get("system") or {}).get("pos")
            out["result"] = biotarget.search(app.db, tgt, pos, radius)
        return self._json(out)

    def _dead_end(self, live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """SG1: ONE-WAY? for the selected target; None on any trouble."""
        from . import deadendview
        try:
            return deadendview.build(self.app.db, live, self.app.archive.events())
        except Exception:
            return None

    def _get_ship(self, qs: Dict[str, Any]) -> None:
        """The ship's state for the cockpit view."""
        app = self.app
        m = app.model
        live = app.live_state()
        out = m.build_ship(live, app.db)                    # CAL1: the plugin's fuel calibrations
        out["server"] = app.server_notice()                 # SV1b: the game rewrote its journal
        wf = live.get("wayfinder") or {}                    # WF3: the header shows WAYFINDER on
        out["wayfinder"] = {"active": bool(wf.get("active")), "note": wf.get("note"),
                            "goal": (wf.get("goal") or {}).get("name") if wf.get("goal") else None,
                            "kind": (wf.get("goal") or {}).get("kind")}
        return self._json(out)

    def _get_vehicle(self, qs: Dict[str, Any]) -> None:
        """VEHICLE: the SRV's state, tank sizes learnt, synthesis recipes."""
        app = self.app
        m = app.model
        live = app.live_state()
        v = live.get("srv") or {}
        full = v.get("tank_full")
        if full and v.get("type"):              # V1b: a full tank after a refuel synthesis
            app.vehicle_tanks.learn(v["type"], full.get("t"), v.get("name"),
                                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(full.get("ts") or 0)))
        out = m.build_vehicle(live, tanks=app.vehicle_tanks.all())
        if app.archive_loading():             # F9: the recipes come with the archive
            out.update(synthesis=None, archive=LOADING)
            return self._json(out)
        try:                                  # V1c: recipes from your own Synthesis events
            from . import synthesis
            out["synthesis"] = synthesis.build_synthesis(app.archive)
        except Exception:
            out["synthesis"] = None
        return self._json(out)

    def _get_surface(self, qs: Dict[str, Any]) -> None:
        """SURFACE of a body (or the current one); on foot with the backpack."""
        app = self.app
        m = app.model
        sid = (qs.get("sys") or [None])[0]
        body = (qs.get("body") or [None])[0]
        if sid and jsonsafe.to_id64(sid) is None:
            return self._error(400, "bad id64")                 # audit 5.4 S-B6: "²", too many digits
        # 5.4.0: once per state (displaysurface.surface_answer) - PLANET and
        # PLANET CLOSE ask on every live change; the cached answer stays untouched
        from . import displaysurface
        out = displaysurface.surface_answer(app, app.live_state(),
                                            jsonsafe.to_id64(sid) if sid else None, body or None)
        if out.get("life"):
            out = dict(out, backpack=m.backpack(app.cfg.journal_dir))     # on foot (M5)
        return self._json(out)

    def _get_atlas_kinds(self, qs: Dict[str, Any]) -> None:
        """The kinds the ATLAS can list for a view."""
        app = self.app
        m = app.model
        return self._json({"view": (qs.get("view") or ["signals"])[0],
                           "kinds": m.build_atlas_kinds(app.db, (qs.get("view") or ["signals"])[0])})

    def _get_atlas(self, qs: Dict[str, Any]) -> None:
        """ATLAS: signals, materials, rings ... nearest first, filtered."""
        app = self.app
        m = app.model
        view = (qs.get("view") or ["signals"])[0]
        kind = (qs.get("kind") or [None])[0] or None
        q = (qs.get("q") or [None])[0] or None
        try:
            limit = max(1, min(300, int((qs.get("limit") or ["60"])[0])))
        except ValueError:
            limit = 60
        try:
            max_ly = float((qs.get("max") or ["0"])[0]) or None
        except ValueError:
            max_ly = None
        near = (app.live_state().get("system") or {}).get("pos")
        return self._json(m.build_atlas(app.db, view, kind, near, limit, q, max_ly, archive=app.archive))

    def _get_shipstatus(self, qs: Dict[str, Any]) -> None:
        """SHIP: status, modules, fuel, data at risk, ships lost or hidden -
        one build per live state for every tab asking within TTL_S (F14)."""
        from . import pollcache
        app = self.app
        return self._json(app.polls.get("shipstatus", pollcache.signature(app, qs), self._shipstatus))

    def _shipstatus(self) -> Dict[str, Any]:
        """The /api/shipstatus answer (built anew)."""
        app = self.app
        m = app.model
        from . import shipview
        live = app.live_state()
        try:
            live = dict(live, fuel_warning=m._fuel_state(live).warning() if live.get("ship") else None)
        except Exception:
            pass
        loading = app.archive_loading()        # F9: the journal parts wait for the archive
        out = shipview.build_shipstatus(live, app.archive, app.cfg.journal_dir, app.db,
                                        lost_hidden=app.lost_hidden,
                                        unsold_limits=app.cfg.unsold,
                                        value_since=app._learn_marks().get("value"),
                                        sold_marks=app._sold_marks(), loading=loading)
        if loading:
            out.update(synthesis=None, archive=LOADING)
            if not out.get("empty"):
                out["emergency"] = None
            return out
        try:
            from . import synthesis
            out["synthesis"] = synthesis.build_synthesis(app.archive, ship=True)      # V2
        except Exception:
            out["synthesis"] = None
        if not out.get("empty"):
            try:
                from . import emergency                     # SG3/SG4 (5.2.0): QRH, Fuel Rats
                out["emergency"] = emergency.collect(app.db, app.archive, live, out, app.fuel_favourites())
            except Exception:
                out["emergency"] = None
        return out

    def _get_nexthop(self, qs: Dict[str, Any]) -> None:
        """NH1: the systems within one jump, best chance of a find first."""
        from . import nexthop
        loading = self.app.archive_loading()   # final review (5.4): the journal parts wait, as in BRIEFING
        live = self.app.live_state()
        evs, fav = (None, None) if loading else self._no_scoop_inputs(live)   # NS6: only without a scoop (M8)
        out = nexthop.build_nexthop(self.app.db, live, evs, fav,
                                    since=self.app._learn_marks().get("exist"),                  # LN3
                                    marked=self.app.permit_marked())                             # WF4
        out["dead_end"] = None if loading else self._dead_end(live)     # SG1 (5.2.0): also in GALAXY
        if loading:
            self._hop_loading(out, live)
        return self._json(out)

    def _hop_loading(self, out: Dict[str, Any], live: Dict[str, Any]) -> None:
        """Final review (5.4): NEXT HOP while the archive is read - a ship
        without a fuel scoop gets no station or carrier stop (NS6 needs the
        archive's stations and carriers; _refuel_loading in BRIEFING), and
        the answer says ``"archive": "loading"``."""
        try:
            scoopless = getattr(self.app.model._fuel_state(live), "scoop", None) is False
        except Exception:
            scoopless = False
        if scoopless and out.get("fuel_stop"):
            out["fuel_stop"] = None
        out["archive"] = LOADING

    def _get_carrier(self, qs: Dict[str, Any]) -> None:
        """CARRIER: the own carrier, its jumps and hold."""
        app = self.app
        from . import shipview
        from . import capi
        return self._json(shipview.build_carrier(app.archive, app.live_state(),
                                                 journal_dir=app.cfg.journal_dir,
                                                 capi_path=capi.path_for(app.cfg.plugin_dir)))

    def _get_inventory(self, qs: Dict[str, Any]) -> None:
        """SHIP > MATERIALS: every material collected, with the count."""
        from . import inventory
        return self._json(inventory.build_inventory(self.app.archive, self.app.cfg.journal_dir, time.time()))

    def _get_equipment(self, qs: Dict[str, Any]) -> None:
        """CARRIER > EQUIPMENT (EQ1): the modules in storage, where, what they fit."""
        from . import equipment
        return self._json(equipment.build_equipment(self.app.archive, self.app.cfg.journal_dir, time.time()))

    def _get_jumpplan(self, qs: Dict[str, Any]) -> None:
        """CARRIER > JUMP PLAN: the plan with tritium, time and what is done."""
        app = self.app
        from . import jumpplan, shipview, capi
        car = app.carrier_now()
        hold = shipview.hold_tritium(capi.path_for(app.cfg.plugin_dir), time.time())
        saved = app.jumpplans.get(app.archive.commander()[0])
        out = jumpplan.build(saved["plan"], car, app.archive.own_carrier_events(),
                             int((hold or {}).get("t") or 0), time.time())
        out.update(carrier=car, hold_info=hold, edd=app.edd_stars() is not None,
                   spansh=jumpplan.spansh_help(car, saved["plan"], int((hold or {}).get("t") or 0)))
        plan = saved["plan"]
        if plan and plan.get("hops") and not out.get("arrived"):
            evs = app.archive.events()
            out["full"] = jumpplan.full_estimate(plan["target"], saved["full"],
                                                 jumpplan.arrivals(app.archive.own_carrier_events()),
                                                 jumpplan.sightings(evs), time.time())
            out["transporters"] = jumpplan.transporters(app.archive.fleet()["ships"], jumpplan.laden_seen(evs))
            out["bubble"] = bool(plan["target"].get("pos")) and jumpplan.in_bubble(plan["target"]["pos"])
        return self._json(out)

    def _get_carriers_known(self, qs: Dict[str, Any]) -> None:
        """KNOWN CARRIERS: favourites and carriers seen."""
        app = self.app
        from . import carriers
        return self._json(carriers.build_known(app.archive, app.favourites, app.live_state(), db=app.db))

    def _get_carriers_visit(self, qs: Dict[str, Any]) -> None:
        """5.4: the trade page of someone else's carrier (?cs=CALLSIGN) -
        profile, last market, your trade there; read only. 400 for a bad
        callsign, 404 for an unknown carrier or your own."""
        from . import carriers, carriervisit
        cs = (qs.get("cs") or [""])[0].strip().upper()
        if not carriers.is_callsign(cs):
            return self._error(400, "bad callsign")
        app = self.app
        fid = app.archive.commander()[0]                 # reads new journal lines: the revision is current

        def index() -> Any:
            evs = app.archive.events()
            own = dict(carriers.own_carrier_ids(evs), market_ids=carriers.own_market_ids(evs))
            return own, carriervisit.mentioned(evs)
        # audit 5.4 S-B2: one index per journal revision for every carrier -
        # a callsign the journal never names costs no pass and no cache entry
        own, seen = app.cached("carriers_visit", (app.archive.rev,), index)
        if cs in seen:
            # the journal part only changes with the journal; the market snapshot,
            # the favourite and the cargo are read fresh every time
            part = app.cached("carriers_visit:" + cs, (app.archive.rev,),
                              lambda: carriervisit.journal_part(app.archive.events(), own, cs))
        else:
            part = carriervisit.unmentioned_part(own, cs)
        saved = app.favourites.get(fid) if app.favourites is not None else {}
        out = carriervisit.finish_visit(part, saved, carriervisit.carry_map(app.cfg.journal_dir))
        if out is None:
            return self._error(404, "unknown carrier")
        return self._json(out)

    def _get_mining_live(self, qs: Dict[str, Any]) -> None:
        """The mining session now."""
        app = self.app
        from . import mining
        return self._json(mining.build_live(app.archive, app.live_state(), app.cfg.journal_dir,
                                            db=app.db, loading=app.archive_loading()))     # F9

    def _get_mining(self, qs: Dict[str, Any]) -> None:
        """MINING: sessions, hold, limpets, rings."""
        app = self.app
        from . import mining
        from . import capi
        return self._json(mining.build_mining(app.archive, app.db, app.live_state(), app.cfg.journal_dir,
                                              capi_path=capi.path_for(app.cfg.plugin_dir)))

    def _get_ledger(self, qs: Dict[str, Any]) -> None:
        """5.0 GAIN / LOSS of the active commander, per ship, over ?days= (0: all)."""
        app = self.app
        days = _days(qs)              # M2: only the spans the pages offer
        app.archive.refresh()
        bal = ((app.live_state() or {}).get("status") or {}).get("balance")
        out = app.ledger_book(days, time.time(), bal)          # F4: the replay once per journal state
        # B6: the open block - unsold data as UNSOLD DATA values it
        un = app._unsold_now()
        out["open"] = ({"bio": un["bio"]["value"], "bio_count": un["bio"]["count"],
                        "systems": un["exploration"]["systems"], "explo": un["exploration"].get("value")}
                       if un else None)
        part = app.ledger_extras(days, out.get("since"))
        out["vouchers"] = copy.deepcopy(part["vouchers"])        # ST13: unredeemed bounties, bonds, codex
        from .fleet import type_label
        for s in out["ships"]:
            s["type_name"] = type_label(part["names"], s.get("type"))   # PL2: readable without a localised name
        for d in out["deaths"]:
            d["type_name"] = type_label(part["names"], d.get("type"))
        # PL2: the carrier's upkeep over the period - an estimate from its balance
        if part["carrier"]:
            out["carrier"]["upkeep"] = copy.deepcopy(part["upkeep"])
        # CT2: the carrier's money - Frontier's figures (read now: their age) and the journal's
        from . import capi, carriermoney
        out["carrier"]["money"] = ({"frontier": carriermoney.frontier(capi.path_for(app.cfg.plugin_dir)),
                                    "journal": copy.deepcopy(part["journal"])} if part["carrier"] else None)
        return self._json(out)

    def _get_regions(self, qs: Dict[str, Any]) -> None:
        """SC3 (5.1.0): the codex regions' outlines for GALAXY (built once)."""
        from . import regions
        out = regions.cached(self.app.model.plugin().regionmap)
        if out is None:
            return self._error(404, "no region map")
        return self._json(out)

    def _get_trip(self, qs: Dict[str, Any]) -> None:
        """ST14 (5.1.0): the trip report for ?from=YYYY-MM-DD&to=YYYY-MM-DD
        (both days included; default: the last 14 days)."""
        app = self.app
        from . import trip
        now = time.time()
        end = trip.parse_day((qs.get("to") or [""])[0])
        end = end + 86400 if end is not None else now
        start = trip.parse_day((qs.get("from") or [""])[0])
        start = start if start is not None else end - 14 * 86400
        if end <= start or end - start > trip.MAX_DAYS * 86400:
            return self._json({"error": "bad span"}, 400)
        rm = app.model.plugin().regionmap
        app.archive.refresh()
        return self._json(trip.build(app.archive.events(), start, end, rm.find_region if rm else None))

    def _get_trip_spans(self, qs: Dict[str, Any]) -> None:
        """PoC A5: trips from sale to sale, newest first, for the trip report's picker."""
        from . import trip
        self.app.archive.refresh()
        return self._json({"spans": trip.sale_spans(self.app.archive.events())})

    def _get_statement(self, qs: Dict[str, Any]) -> None:
        """5.0 GV1: GAIN / LOSS as an annual statement - income statement per
        week, month and year, balance sheet, segments, outlook."""
        app = self.app
        from . import capi, carriermoney, statement
        app.archive.refresh()
        evs = app.archive.events()
        bal = ((app.live_state() or {}).get("status") or {}).get("balance")
        led = app.ledger_book(None, time.time(), bal)           # F4: the replay once per journal state
        un = app._unsold_now()
        open_ = {"bio": un["bio"]["value"], "explo": un["exploration"].get("value")} if un else None
        return self._json(statement.build(led, app.archive.carrier(),
                                          carriermoney.frontier(capi.path_for(app.cfg.plugin_dir)),
                                          app.archive.fleet()["ships"], evs, bal, open_,
                                          activity=_activity(app.archive)))     # F4: spans once per state

    def _get_dailypnl(self, qs: Dict[str, Any]) -> None:
        """5.4 DAILY P&L: the books of one UTC day, month or year (?view=day|month|year&at=...), cut from
        parts built once per archive revision; read only."""
        app = self.app
        from . import capi, carriermoney, dailypnl
        now = time.time()
        want = dailypnl.parse_at((qs.get("view") or ["day"])[0], (qs.get("at") or [""])[0] or None, now)
        if want is None:
            return self._json({"error": "bad view or date"}, 400)
        app.archive.refresh()
        evs = app.archive.events()
        bal = ((app.live_state() or {}).get("status") or {}).get("balance")
        fr = carriermoney.frontier(capi.path_for(app.cfg.plugin_dir))
        # F6 review (5.4): the minute too - the parts close the books at the time
        # built (the balance now, the carrier's last day); no Music line moves
        # the revision any more
        sig = (app.archive.rev, bal, dailypnl.day_key(now), (fr or {}).get("saved"), int(now // 60))
        parts = app.cached("dailypnl", sig, lambda: dailypnl.build_parts(evs, bal, app.archive.carrier(), fr, now,
                                                                         activity=_activity(app.archive)))
        return self._json(dailypnl.respond(want[0], want[1], parts))

    def _get_trade(self, qs: Dict[str, Any]) -> None:
        """TRADE (HD1): your sale prices per commodity, the galactic mean and
        - docked - what this market pays."""
        app = self.app
        from . import trade
        app.archive.refresh()
        return self._json(trade.build_trade(app.archive, app.live_state(), app.cfg.journal_dir,
                                            os.path.join(os.path.dirname(app.cfg.ini_path), "market_means.json"),
                                            edd_path=app.archive.edd_source()))

    def _get_cgoals(self, qs: Dict[str, Any]) -> None:
        """COMMUNITY GOALS (Z1): the goals you joined, from the journal. F8
        (5.4): the journal's goals once per journal state; their state
        against the time is worked out on every call."""
        from . import cgoals
        ar = self.app.archive
        return self._json(cgoals.from_goals(ar.memo("cgoals", lambda: cgoals.collect(ar.events()))))

    def _get_engineers(self, qs: Dict[str, Any]) -> None:
        """ENGINEERS (5.4, experimental): what is left on the ship, what the
        Remote Workshop can do, the trip to the workshops - journal only.
        F8 (5.4): built once per journal state (it reads the journal alone)."""
        from . import engineers, targetbuild
        ar = self.app.archive
        out = ar.memo("engineers", lambda: engineers.build(ar.events()))
        if (qs.get("target") or [""])[0] != "1":
            return self._json(out)
        # 5.4 TARGET BUILD: also the trip for the target's open steps that need a visit in person
        ans = self.app.target_build()
        steps = targetbuild.open_steps(ans.get("rows") or [])
        near = [s for s, w in zip(steps, ans.get("engineers") or []) if w["in_person"]]
        sc = ar.memo("engineers_scan", lambda: engineers.scan(ar.events()), clone=lambda x: x)
        return self._json(dict(out, target_trip=engineers.target_trip(near, sc)))

    def _get_targetbuild(self, qs: Dict[str, Any]) -> None:
        """5.4 TARGET BUILD: the target of the current ship against its fitting, the open materials and
        engineers - computed locally from the journal and FIS/target_builds.json, nothing goes online."""
        return self._json(self.app.target_build())

    def _get_rolecheck(self, qs: Dict[str, Any]) -> None:
        """5.4 ROLE CHECK, ``/api/rolecheck?ship=<id>``: the checks of one own ship per role and where a missing
        module can be had - journals, storage and outfitting lists only, nothing goes online. Built once per
        journal state and minute (the 30-day and transit times move with the clock); 400 for a bad ship."""
        from . import equipment, rolecheck
        try:
            ship = int((qs.get("ship") or [""])[0])
        except ValueError:
            return self._error(400, "bad ship")
        app = self.app
        ar = app.archive
        ar.refresh()                                           # the revision is current ...
        key = ar.state_key()                                   # ... and read first: a newer state only costs a rebuild
        now = time.time()
        if ship not in rolecheck.ships_by_id(ar, now):
            return self._json({"generated": now, "error": "unknown ship"})     # nothing cached for arbitrary ids
        snap = equipment.latest_snapshot(app.cfg.journal_dir, key[1])
        live = app.live_state()
        edd = ar.edd_source()
        sig = (ship, key, (snap or {}).get("timestamp"), rolecheck.files_sig(app.cfg.journal_dir, edd), edd,
               tuple((live.get("system") or {}).get("pos") or ()), int(now // 60))
        return self._json(app.cached("rolecheck", sig, lambda: rolecheck.build(
            ar, live, app.cfg.journal_dir, edd, ship, now)))

    def _target_pending(self) -> bool:
        """True (and 409 sent, nothing written) while the journals are read: the current ship is not
        settled yet."""
        if self.app.archive_pending() is None:
            return False
        self._json(dict(ARCHIVE_WRITE_PENDING), 409)
        return True

    def _target_refused(self, err: Any) -> None:
        self._json({"error": "target build refused: %s" % err.code, "code": err.code}, 400)

    def _post_targetbuild(self, raw: bytes) -> None:
        """
        5.4, POST /api/targetbuild {"text": the pasted Coriolis export}: keep it as the target build of
        the current ship (one per ship; FIS/target_builds.json, the only thing written, never the game
        or the export). Only from the FIS page; with LAN the token. 400 with ``code``: not_json,
        not_coriolis, too_large, no_ship, unknown_ship, wrong_ship; nothing is written then.
        """
        from . import targetbuild
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        app = self.app
        if self._target_pending():
            return None
        body = self._body(raw)
        text = body.get("text") if body else None
        if not isinstance(text, str):
            return self._json({"error": "bad request", "code": "not_json"}, 400)
        try:
            sid, entry = targetbuild.prepare(text, app.archive.events(), app.archive.fleet(), time.time())
        except targetbuild.ParseError as e:
            return self._target_refused(e)
        try:
            app.target_builds.set(app.fid(), sid, entry)
        except OSError:
            log.warning("could not write the target build file")
            return self._error(500, "could not write the target build")
        finally:
            app.forget_target_build()
        log.info("target build saved for ship %s", sid)
        return self._get_targetbuild({})

    def _post_targetbuild_remove(self, raw: bytes) -> None:
        """5.4, POST /api/targetbuild/remove {"ship_id": int}: forget the target of one ship (the file
        FIS/target_builds.json). Same locks as the paste. The answer is the GET answer plus ``removed``."""
        if not self._page_write_ok():
            self._note_fail()
            return self._error(403, "only from the FIS page")
        body = self._body(raw) or {}
        sid = body.get("ship_id")
        if not isinstance(sid, int) or isinstance(sid, bool):
            return self._error(400, "ship_id: a whole number")
        app = self.app
        if self._target_pending():
            return None
        try:
            removed = app.target_builds.remove(app.fid(), sid)
        except OSError:
            log.warning("could not write the target build file")
            return self._error(500, "could not write the target build")
        finally:
            app.forget_target_build()
        if removed:
            log.info("target build removed for ship %s", sid)
        return self._json(dict(app.target_build(), removed=removed))

    def _get_colony(self, qs: Dict[str, Any]) -> None:
        """COLONY CANDIDATES (Z2): scanned systems scored for colonisation."""
        from . import colony
        return self._json(colony.build(self.app.db))

    def _get_statistics(self, qs: Dict[str, Any]) -> None:
        """STATISTICS, with what the FIS has learnt so far.

        M3: the part read from the database and the journals is built once
        per state (App.statistics_sig). F6c (5.4): no longer once a minute
        as well - what moves with the clock or the live state (the models,
        the tank in jumps, the fuel, Kepler and orbit checks, the
        existence model, Frontier's carrier file, the hourly journal parts,
        the legal state) is added to it on every answer
        (_statistics_live), as the old minute's build would have had it.

        F7 (5.4): when the cached part is of an older state of the same
        commander, the answer is that part with today's live parts, marked
        ``"stale": true``, and the new part is built in the background
        (App.rebuild_later, which publishes ``scan`` with source
        "statistics" when done). Without any part of this commander the
        saved last answer (stats_last.json) stands in the same way, marked
        ``"saved": true`` too. Only without either the build runs in the
        request, as before. A complete answer is saved for the next start."""
        app = self.app
        days = _days(qs)              # M2: only the spans the pages offer
        app.archive.refresh()
        now = time.time()
        key = "statistics:%s" % days
        sig = app.statistics_sig(days, now)

        def build() -> Dict[str, Any]:
            return self._statistics(days, now)
        kind, base = app.statistics_hit(key, sig)
        if kind != "fresh" and not self.SYNC_BUILD:
            if kind == "stale":
                out = dict(self._with_crime_live(self._statistics_live(base)), stale=True,
                           stale_base=app.statistics_base(key, base))
            else:
                out = self._saved_statistics(qs, live=True)
            if out is not None:
                app.rebuild_later(key, sig, build)
                if app.rebuild_failed(key, sig):        # F7 review: the page stops asking
                    out["rebuild_failed"] = True
                return self._json(out)
        if kind != "fresh":
            base = app.cached(key, sig, build)
        out = self._with_crime_live(self._statistics_live(base))
        self._json(out)
        app.save_statistics(days, sig, out)
        return None

    def _saved_statistics(self, qs: Dict[str, Any], live: bool = False) -> Optional[Dict[str, Any]]:
        """F7 (5.4): the saved last STATISTICS answer of the commander known
        so far, marked stale and saved, with the legal state now beside it
        (live data, no journal); None without one. While the archive is
        read (the F2 gate, ``live`` False) its other parts stay as saved:
        built then they would come from the half-read archive and the
        pending checks. F7 review: with the archive loaded (``live``) the
        parts that move with the clock or the live state are those of now,
        as on a stale answer (_saved_live)."""
        saved = self.app.saved_statistics(_days(qs))
        if saved is None:
            return None
        if live:
            saved = self._saved_live(saved)
        return dict(self._with_crime_live(saved), stale=True, saved=True,
                    stale_base="saved" if live else "saved:loading")

    def _saved_live(self, saved: Dict[str, Any]) -> Dict[str, Any]:
        """F7 review (5.4): a saved answer with the parts _statistics_live
        adds built now - Frontier's carrier file beside the saved journal
        half, the models, the value calibration, the existence model, the
        tank in jumps, the reality checks and the journal parts - under the
        old failure rules (a failed LEARNING STATUS part: learning None)."""
        from . import capi, carriermoney, learn
        app = self.app
        out = dict(saved)
        cm = out.get("carrier_money")
        if isinstance(cm, dict) and "journal" in cm:
            try:
                out["carrier_money"] = carriermoney.with_frontier(cm["journal"], capi.path_for(app.cfg.plugin_dir))
            except Exception:
                out["carrier_money"] = None
        if isinstance(out.get("learning"), dict):
            try:
                L = out["learning"] = dict(out["learning"])
                L["models"] = learn.model_status(app.calib.info, app.live_state(), app.calib.model)
                un = app._unsold_now()
                L["models"]["value"] = un["exploration"].get("calibration") if un else None
                L["exist"] = learn.exist_status(app.db, app._learn_marks().get("exist"))
                L["models"]["approach"] = learn.approach_status(app.db, app._learn_marks().get("approach"))
                L["forecast"] = dict(L.get("forecast") or {}, jumps=app.forecast_jumps())
                L["reality"] = app.reality(out)
            except Exception:
                out["learning"] = None
        out.update(self._statistics_journal_parts())
        return out

    def _with_crime_live(self, out: Dict[str, Any]) -> Dict[str, Any]:
        """CMDR STATUS (5.3.0): the legal state and the system's security
        now, beside the cached record (the cached answer stays untouched)."""
        if not isinstance(out.get("crime"), dict):
            return out
        from . import stats
        try:
            live = stats.crime_live(self.app.live_state())
        except Exception:
            live = None
        return dict(out, crime=dict(out["crime"], live=live))

    def _statistics(self, days: Optional[int], now: float) -> Dict[str, Any]:
        """STATISTICS' cached part at ``now`` (F6c): the game's numbers and
        the crime record, the carrier money in the journal, and the
        LEARNING STATUS parts that read only the database and the journals
        (_STATS_STEPS; a failed one is kept as failed). Nothing of it reads
        the clock beyond the period's start or the live state."""
        app = self.app
        from . import carriermoney, stats
        out = stats.build_statistics(app.archive, days, now=now)
        try:                              # CMDR STATUS (5.3.0): the own crime record
            out["crime"] = stats.crime_status(app.archive.events(), days, now=now)
        except Exception:
            out["crime"] = None
        try:                              # CT2: the carrier's money over the period (the journal's half)
            car = carriermoney.journal_part(app.archive.carrier(), app.archive.events(),
                                            now - days * 86400 if days else None)
        except Exception:
            car = None
        pre: Dict[str, Any] = {}
        for name in _STATS_STEPS:
            try:
                pre[name] = getattr(self, "_stats_" + name)()
            except Exception:
                pre[name] = _STEP_FAILED
        return {"out": out, "carrier": car, "pre": pre}

    # F6c: the LEARNING STATUS parts kept with STATISTICS' cached part
    def _stats_learning(self) -> Any:
        from . import learn                      # L4: what the FIS has learnt from your own data so far
        return learn.learning_status(self.app.archive, self.app.db)

    def _stats_finds(self) -> Any:
        from . import learn                      # FX3: predicted finds vs scans
        return learn.find_odds(self.app.db)

    def _stats_edsm_names(self) -> Any:
        from . import learn                      # EN1: EDSM by name, name-only hits
        return learn.edsm_names(self.app.db)

    def _stats_sphere(self) -> Any:
        return self.app.forecast_sphere()        # B-24

    def _stats_scoop(self) -> Any:
        return self.app.scoop()                  # B-15

    def _stats_bio_rates(self) -> Any:
        from . import learn                      # BQ1, EA2
        app = self.app
        return app.cached("bio_rates", (app.db.mtime(), app.archive.rev),
                          lambda: learn.bio_rates(app.db, extra=app.archive_planets()))

    def _stats_play(self) -> Any:
        return self.app.statistics_play()        # RT1 sessions, own-4 time per system (F6b)

    def _statistics_live(self, base: Dict[str, Any]) -> Dict[str, Any]:
        """F6c (5.4): the STATISTICS answer now - the cached part plus what
        moves with the clock or the live state, in the old order and with
        the old failure rules (a failed LEARNING STATUS step: learning None,
        the parts after it left out). The cached part stays untouched."""
        app = self.app
        out = dict(base["out"])
        out["carrier_money"] = None
        if base["carrier"] is not None:
            try:                              # CT2: Frontier's file as it is now
                from . import capi, carriermoney
                out["carrier_money"] = carriermoney.with_frontier(base["carrier"], capi.path_for(app.cfg.plugin_dir))
            except Exception:
                out["carrier_money"] = None
        try:
            self._learning_live(out, base["pre"])
        except Exception:
            out["learning"] = None
        out.update(self._statistics_journal_parts())
        return out

    def _learning_live(self, out: Dict[str, Any], pre: Dict[str, Any]) -> None:
        """F6c: LEARNING STATUS in the old order - the kept parts from
        ``pre``, the models, the value calibration, the existence model,
        the tank in jumps and the reality checks built now."""
        from . import learn
        app = self.app

        def kept(name: str) -> Any:
            if pre[name] is _STEP_FAILED:
                raise RuntimeError("STATISTICS step %s failed" % name)
            return pre[name]
        L = out["learning"] = dict(kept("learning"))
        # SK3: the route, work and fuel models with what they rest on
        L["models"] = learn.model_status(app.calib.info, app.live_state(), app.calib.model)
        un = app._unsold_now()
        L["models"]["value"] = un["exploration"].get("calibration") if un else None
        L["finds"] = kept("finds")
        L["edsm_names"] = kept("edsm_names")
        L["exist"] = learn.exist_status(app.db, app._learn_marks().get("exist"))  # LN1 (counted once a minute)
        L["models"]["approach"] = learn.approach_status(app.db, app._learn_marks().get("approach"))  # 20.12.2026
        L["forecast"] = {"sphere": kept("sphere"), "jumps": app.forecast_jumps()}  # B-24
        L["scoop"] = kept("scoop")
        out["bio_rates"] = kept("bio_rates")
        out["sessions"], out["systime"] = kept("play")
        L["reality"] = app.reality(out)                # V0: every model against reality

    def _statistics_journal_parts(self) -> Dict[str, Any]:
        """OP3 (5.1.0): the parts of STATISTICS that read only the journals -
        RECORDS & ATLAS (ST2/6/8/9), the career (ST3/4/5/7) and ENGINEERING
        (ST10/11) - rebuilt when the journals change (and once an hour for
        the "last 30 days" and the travel grid), not with every minute's
        statistics: 0.5 s of the rebuild with the EDDiscovery archive on."""
        app = self.app
        sig = (app.archive.rev, (app.archive.edd_state or {}).get("state"), app.archive.commander()[0],
               int(time.time() // 3600))

        def build() -> Dict[str, Any]:
            out: Dict[str, Any] = {}
            evs = app.archive.events()
            try:                          # ST2/ST6/ST8/ST9 (5.1.0): RECORDS & ATLAS, all time
                from . import records
                rm = app.model.plugin().regionmap
                out["atlas"] = records.build(evs, rm.find_region if rm else None, rm.region_names() if rm else ())
            except Exception:
                out["atlas"] = None
            try:                          # BZ3 (5.2.0): the most bio signals, per planet and system
                from . import biotop
                out["biotop"] = biotop.build(evs, app.archive.organic_values())
            except Exception:
                out["biotop"] = None
            try:                          # ST3/ST4/ST5/ST7 (5.1.0): travel grid, ships, bio catalogue, play
                from . import careerstats
                out["career"] = careerstats.build(evs, app.archive.organic_values())
            except Exception:
                out["career"] = None
            try:                          # ST10/ST11 (5.1.0): materials flow, engineering history
                from . import craftstats
                out["craft"] = craftstats.build(evs, time.time())
            except Exception:
                out["craft"] = None
            return out
        return app.cached("statistics:journal", sig, build)

    def _get_galaxy(self, qs: Dict[str, Any]) -> None:
        """GALAXY layers for a mass code and period (cached while nothing changes)."""
        app = self.app
        from . import galaxy
        try:
            mc = int((qs.get("mc") or [""])[0])
        except ValueError:
            mc = None
        days = _days(qs)              # M2: only the spans the pages offer
        live = app.live_state()
        if app.archive_loading():     # F9: the map from the database at once, the journal layers later
            return self._json(dict(galaxy.build_galaxy(app.db, app.archive, live, mc, days, loading=True),
                                   fav_carriers=None, archive=LOADING))
        pos = tuple((live.get("system") or {}).get("pos") or ())
        nav = len(live.get("navroute") or [])
        app.archive.refresh()
        # F6 review (5.4): the path's period start counted in archive times (no
        # Music line moves the revision any more); the parts that move with
        # the clock are set at the time asked (galaxy.at_time)
        now = time.time()
        sig = (app.db.mtime(), app.archive.rev, pos, nav, mc, days, app.period_cut(days, now))
        out = app.cached("galaxy:%s:%s" % (mc, days), sig,
                         lambda: galaxy.build_galaxy(app.db, app.archive, live, mc, days, now=now))
        out = galaxy.at_time(out, app.db, app.archive, now)
        return self._json(dict(out, fav_carriers=app.favourite_carriers_at()))

    def _get_cartography(self, qs: Dict[str, Any]) -> None:
        """5.6.0 STAR CHART NEARBY: the GALAXY layer around your ship (cached
        while the database and your position stay)."""
        app = self.app
        from . import cartography, galaxy
        sysl = app.live_state().get("system") or {}
        you = None
        if sysl.get("pos"):
            p = sysl["pos"]
            you = {"name": sysl.get("name"), "x": p[0], "y": p[1], "z": p[2]}
        elif not app.archive_loading():        # FIS started before the game: the last system of the log
            you = galaxy._you(sysl, [], app.archive)
        key = (app.db.mtime(), tuple((you or {}).get(k) for k in ("x", "y", "z")))
        return self._json(app.cached("cartography", key, lambda: cartography.build(app.db, you)))

    def _get_survey_export(self, qs: Dict[str, Any]) -> None:
        """The survey sphere as a CSV or JSON file."""
        app = self.app
        m = app.model
        # M14: the survey sphere as a file - CSV or JSON
        fmt = "json" if (qs.get("format") or ["csv"])[0] == "json" else "csv"
        res = m.survey_export(app.db, fmt)
        day = time.strftime("%Y-%m-%d")
        if fmt == "json":
            body = json.dumps(res, ensure_ascii=False, indent=1, default=str).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        else:
            body = ("\ufeff" + res).encode("utf-8")   # BOM: Excel reads UTF-8 then
            ctype = "text/csv; charset=utf-8"
        return self._send(200, body, ctype, {
            "Content-Disposition": 'attachment; filename="shbox-survey-%s.%s"' % (day, fmt)})

    def _get_survey(self, qs: Dict[str, Any]) -> None:
        """The survey state (cached while the database does not change),
        with B-24's forecast of the sphere's rest."""
        app = self.app
        m = app.model
        out = dict(app.cached("survey", app.db.mtime(), lambda: m.build_survey(app.db)))
        if app.archive_loading():              # F9: the forecast learns from your journals
            out.update(forecast=None, archive=LOADING)
            return self._json(out)
        try:
            out["forecast"] = self.app.sphere_forecast(out)
        except Exception:
            out["forecast"] = None
        return self._json(out)

    PING_S = 15.0                            # quiet game: a ping at least this often

    def _sse(self) -> None:
        q = self.app.hub.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self._sse_write("snapshot", self.app.live_state())
            while True:
                try:
                    ev, data = q.get(timeout=self.PING_S)
                    self._sse_write(ev, data)
                except queue.Empty:
                    # a named event: the page's watchdog sees it (comments it would not)
                    self._sse_write("ping", dict(self.app.watchdog_state(), t=time.time()))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.app.hub.unsubscribe(q)
            self.close_connection = True

    def _sse_write(self, event: str, data: Any) -> None:
        from . import jsonsafe
        payload = jsonsafe.dumps(data, ensure_ascii=False, default=str)
        self.wfile.write(("event: %s\ndata: %s\n\n" % (event, payload)).encode("utf-8"))
        self.wfile.flush()

    # what the web folder holds; anything else is served as plain bytes
    STATIC_TYPES = {
        ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
        ".woff2": "font/woff2", ".webmanifest": "application/manifest+json",
    }

    def _static(self, path: str, qs: Dict[str, Any]) -> None:
        if path in ("", "/"):
            path = "/index.html"
        root = os.path.realpath(self.app.web_dir)
        # normalise first, then require the result to lie inside the web
        # folder - and once more after resolving links
        full = os.path.normpath(os.path.join(root, path.lstrip("/").replace("/", os.sep)))
        if not full.startswith(root + os.sep):
            return self._error(404, "not found")
        full = os.path.realpath(full)
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            return self._error(404, "not found")
        # the browser may keep the pages and modules, but asks every time
        # whether they changed (ETag -> 304): an update shows at once, and a
        # tablet on Wi-Fi no longer fetches 1.9 MB (Three.js) per page load -
        # the 3D view gave up after 8 s there (11.11.)
        st = os.stat(full)
        etag = '"%x-%x"' % (int(st.st_mtime_ns // 1000), st.st_size)
        cookie = self._token_cookie(qs)
        if etag in [t.strip() for t in (self.headers.get("If-None-Match") or "").split(",")]:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            if cookie:
                # 5.0.1: also here - a page served from the cache otherwise
                # left its modules without the cookie (bare page, 401s)
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            return
        with open(full, "rb") as fh:
            body = fh.read()
        ctype = self.STATIC_TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        extra = {"ETag": etag}
        if cookie:
            extra["Set-Cookie"] = cookie
        self._send(200, body, ctype, extra, cache="no-cache")

    COOKIE_DAYS = 30

    def _token_cookie(self, qs: Dict[str, Any]) -> str:
        """The cookie that remembers the token for the module and API
        requests of this page - the stored token (the request's was checked
        equal to it; nothing a request sends ends up in a header), kept
        across browser restarts (5.0.1)."""
        cfg = self.app.cfg
        tok = (qs.get("token") or [""])[0]
        if not (cfg.lan and cfg.token and tok and same_token(tok, cfg.token)):
            return ""     # this PC passes without a token - a wrong one sets nothing
        return "fis_token=%s; Path=/; Max-Age=%d; SameSite=Strict; HttpOnly" % (
            cfg.token, self.COOKIE_DAYS * 86400)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


# POST path -> its Handler method (5.0 JUMP PLAN: was a chain in do_POST)
_POST_ROUTES = {
    "/api/carriers/favourite": Handler._post_favourite,
    "/api/carriers/lookup": Handler._post_lookup,
    "/api/carriers/nearby": Handler._post_nearby,
    "/api/jumpplan/plan": Handler._post_jumpplan,
    "/api/jumpplan/clear": Handler._post_jumpplan_clear,
    "/api/jumpplan/import": Handler._post_jumpplan_import,
    "/api/jumpplan/full": Handler._post_jumpplan_full,
    "/api/jumpplan/online": Handler._post_jumpplan_online,
    "/api/ship/lost_hidden": Handler._post_lost_hidden,
    "/api/unsold/sold": Handler._post_unsold_sold,
    "/api/learning/reset": Handler._post_learning_reset,
    "/api/panelsweep/close": Handler._post_panel_sweep,
    "/api/wayfinder": Handler._post_wayfinder,
    "/api/display/hint_off": Handler._post_hint_off,
    "/api/permitmarks": Handler._post_permit_marks,
    "/api/returnpoints": Handler._post_return_points,
    "/api/targetbuild": Handler._post_targetbuild,
    "/api/targetbuild/remove": Handler._post_targetbuild_remove,
    "/api/settings": Handler._post_settings,
}


def _drop_idle(locks: Dict[str, threading.Lock], key: str) -> None:
    """Audit 5.4 S-B2: forget a build lock nobody holds or waits for - one
    that is held stays, so a key still gets one build at a time."""
    lock = locks.get(key)
    if lock is not None and not lock.locked():
        locks.pop(key, None)


def _hint_class(cls: Any) -> Optional[str]:
    """E7: a planet class for the "don't ask again" list, or None. Only
    printable text (audit 5.4 S-B1: a carriage return wrote new keys into
    fis.ini); the list separator never gets in."""
    if not isinstance(cls, str):
        return None
    c = cls.strip()[:60].replace("|", "")
    return c if c and c.isprintable() else None


def _hint_off(cfg: Any, cls: Any) -> bool:
    """E7: one planet class more on the "don't ask again" list (fis.ini)."""
    c = _hint_class(cls)
    if c is None:
        return False
    cfg.hint_off = sorted(set(cfg.hint_off) | {c})[:40]
    return True


# 5.3.0: the parameters a display link may carry in its QR code - nothing
# else gets into the code (the token comes from fis.ini, never from here)
_LINK_KEYS = ("solo", "kiosk", "obs", "scale", "pages", "role", "size", "card", "follow")
_LINK_VALUE = re.compile(r"^[A-Za-z0-9,._-]{1,80}$")


def _link_query(raw: str) -> str:
    """The query of a display link for its QR code: known keys, plain values."""
    if not isinstance(raw, str) or len(raw) > 400:
        return ""
    got = parse_qs(raw, keep_blank_values=False)
    pairs = [(k, got[k][0]) for k in _LINK_KEYS if k in got and _LINK_VALUE.match(got[k][0])]
    return urlencode(pairs, safe=",")


# bodies larger than 4 KiB: a Spansh route to import, a pasted Coriolis export (its 512 KiB, JSON-escaped)
_POST_LIMITS = {"/api/jumpplan/import": 256 * 1024, "/api/targetbuild": 2 * 512 * 1024 + 4096}

# GET path -> its Handler method (4.12: was one chain of 48)
_GET_ROUTES = {
    "/api/health": Handler._get_health,
    "/api/settings": Handler._get_settings,
    "/api/settings/qr": Handler._get_settings_qr,
    "/api/controls": Handler._get_controls,
    "/api/config": Handler._get_config,
    "/api/notes": Handler._get_notes,
    "/api/events": Handler._get_events,
    "/api/live": Handler._get_live,
    "/api/system/current": Handler._get_system_current,
    "/api/display": Handler._get_display,
    "/api/briefing": Handler._get_briefing,
    "/api/ship": Handler._get_ship,
    "/api/vehicle": Handler._get_vehicle,
    "/api/surface": Handler._get_surface,
    "/api/atlas/kinds": Handler._get_atlas_kinds,
    "/api/atlas": Handler._get_atlas,
    "/api/shipstatus": Handler._get_shipstatus,
    "/api/carrier": Handler._get_carrier,
    "/api/carriers/known": Handler._get_carriers_known,
    "/api/carriers/visit": Handler._get_carriers_visit,
    "/api/jobs": Handler._get_jobs,
    "/api/jumpplan": Handler._get_jumpplan,
    "/api/equipment": Handler._get_equipment,
    "/api/inventory": Handler._get_inventory,
    "/api/mining/live": Handler._get_mining_live,
    "/api/mining": Handler._get_mining,
    "/api/statistics": Handler._get_statistics,
    "/api/ledger": Handler._get_ledger,
    "/api/trip": Handler._get_trip,
    "/api/trip/spans": Handler._get_trip_spans,
    "/api/regions": Handler._get_regions,
    "/api/ledger/statement": Handler._get_statement,
    "/api/dailypnl": Handler._get_dailypnl,
    "/api/trade": Handler._get_trade,
    "/api/cgoals": Handler._get_cgoals,
    "/api/colony": Handler._get_colony,
    "/api/engineers": Handler._get_engineers,
    "/api/targetbuild": Handler._get_targetbuild,
    "/api/rolecheck": Handler._get_rolecheck,
    "/api/galaxy": Handler._get_galaxy,
    "/api/cartography": Handler._get_cartography,
    "/api/nexthop": Handler._get_nexthop,
    "/api/wayfinder": Handler._get_wayfinder,
    "/api/permitmarks": Handler._get_permit_marks,
    "/api/returnpoints": Handler._get_return_points,
    "/api/biotarget": Handler._get_biotarget,
    "/api/survey/export": Handler._get_survey_export,
    "/api/survey": Handler._get_survey,
}


class _WarmHandler(Handler):
    """F3 (5.4): the handler without a socket, for the warm-up - the
    answer is built through the page's own code and caches, then dropped."""

    SYNC_BUILD = True          # F7: the warm-up builds, it never answers a stale part

    def __init__(self, app: App) -> None:      # no request: nothing to read or send
        self.app = app
        self.client_address = ("127.0.0.1", 0)
        self.headers = {}

    def _json(self, obj: Any, code: int = 200) -> None:
        return None

    def _error(self, code: int, msg: str) -> None:
        return None


def make_server(app: App, host: Optional[str] = None, port: Optional[int] = None) -> ThreadingHTTPServer:
    """The HTTP server for an app, on the configured host and port."""
    handler = type("FISHandler", (Handler,), {"app": app})
    return _Server((host or app.cfg.host, app.cfg.port if port is None else port), handler)


def main(argv: Optional[list] = None) -> int:
    """Start the FIS: settings (first start asks), database, live reader,
    watchers and the HTTP server, until Ctrl+C."""
    # parameters are for development and tests - users start start_fis.bat,
    # the first start asks and remembers the answers in fis.ini
    ap = argparse.ArgumentParser(prog="fis", description="SHBOX FIS - flight information system")
    ap.add_argument("--lan", action="store_true", help="serve the home network (0.0.0.0, token required)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--ini", default=None, help="path of fis.ini")
    ap.add_argument("--db", default=None, help="database (default: the plugin's)")
    ap.add_argument("--journal", default=None, help="journal folder")
    ap.add_argument("--open", action="store_true", help="open the browser")
    ap.add_argument("--setup", action="store_true", help="ask the first-start questions again (fis_settings.bat)")
    ap.add_argument("--no-setup", action="store_true", help="never ask (tests, services)")
    a = ap.parse_args(argv)

    cfg = Config().load(a.ini)
    asked = False
    if not a.no_setup and (a.setup or not cfg.setup_done) and setup.interactive_console():
        # first start (or fis_settings.bat): ask once, remember in fis.ini
        setup.run_setup(cfg)
        asked = True
    if a.lan:
        cfg.lan, cfg.host = True, "0.0.0.0"
    if a.port:
        cfg.port = a.port
    if a.db:
        cfg.db_path = a.db
    if a.journal:
        cfg.journal_dir = a.journal
    if cfg.lan and cfg.ensure_token():
        print("LAN token created and stored in fis.ini.")
    if cfg.lan and not a.no_setup:
        # firewall rule (asked once, only with the user's yes) + where to find the page
        setup.check_lan(cfg, interactive=setup.interactive_console()
                        and (asked or cfg.firewall != "declined"))
    if a.setup:
        print(setup.msg(cfg.language, "saved") % cfg.ini_path)

    app = App(cfg)
    try:
        srv = make_server(app)
    except OSError as e:
        # typical: FIS already running (second double-click) or port taken
        app.stop()
        print("Port %d is in use (%s)." % (cfg.port, e.strerror or e))
        print("Is the FIS already running? Then just open http://127.0.0.1:%d/ -"
              " otherwise pick another port with fis_settings.bat." % cfg.port)
        return 2
    app.live.start()
    app.watch()
    app.watch_db()
    # F3 (5.4): one ordered warm-up in the background - the journal archive,
    # route times (like the plugin), the Kepler and orbit checks, the first pages
    app.start_warm_up()
    local = "http://127.0.0.1:%d/" % cfg.port
    # M15: the FIS writes its own files (fis.ini, favourites, hidden losses, tanks,
    # jump plan ...) - never the game's, the journals or the plugin's database
    print("SHBOX FIS %s - reads the game's files, sends nothing to the game, writes only its own"
          " files, no AI at runtime." % __version__)
    print("Database  : %s (%s)" % (cfg.db_path, "ok" if app.db.exists else "MISSING"))
    print("Journal   : %s" % cfg.journal_dir)
    if cfg.lan:
        local += "?token=" + cfg.token
    print("This PC   : %s" % local)
    print("Settings  : fis_settings.bat    Stop: Ctrl+C")
    if a.open or (cfg.open_browser and not a.no_setup and not a.setup):
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(local)).start()
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        app.live.stop()
        srv.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
