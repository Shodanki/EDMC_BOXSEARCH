# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The plugin's shared state and settings.

Everything the other modules share lives here: the version, the settings
keys (all ``shboxsearch_*`` in EDMC's config), the one ``State`` object
``ST`` (database, planner, survey, position, route, timing) and the small
config helpers. This module imports no sibling module, so every other
module can import it first.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

# EDMC API
from config import appname, config

from . import approach as _approach_mod
from . import deepspace as _deepspace_mod
from . import groundmine
from . import journalscan
from . import miningstat
from . import netgate
from . import overlay as _overlay_mod
from . import sources as _sources_mod
from . import sysdb as _sysdb_mod
from .boxelplan import K_BIO, K_CHECK, K_DSS, K_EMPTY, K_GAP, K_NEW, K_PROBE, K_SCAN, Planner, Target
from .deepspace import FuelState
from .netgate import Gateway
from .sources import SourceManager
from .sysdb import SystemDB
from .sysroute import ALL_FILTERS, DEFAULT_MODEL, F_OUTSTANDING

_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))

VERSION = "5.5.1"
PLUGIN_NAME = os.path.basename(_PLUGIN_DIR)
logger = logging.getLogger("%s.%s" % (appname, PLUGIN_NAME))
for _mod in (_sysdb_mod, _sources_mod, netgate, _overlay_mod, _deepspace_mod):
    _mod.logger = logger

DB_FILE = os.path.join(_PLUGIN_DIR, "shboxsearch.sqlite")

# ------------------------------------------------------------------- settings
CFG = {
    "radius": "%s_radius" % PLUGIN_NAME,
    "masscodes": "%s_masscodes" % PLUGIN_NAME,
    "probe_depth": "%s_probe_depth" % PLUGIN_NAME,
    "panel_ly": "%s_panel_ly" % PLUGIN_NAME,          # WF2 (5.2.0): the NAV panel's range
    "include_empty": "%s_include_empty" % PLUGIN_NAME,
    "flight_value_first": "%s_flight_value_first" % PLUGIN_NAME,   # N2 (5.6.0): best find per ly first
    "include_tasks": "%s_include_tasks" % PLUGIN_NAME,
    "autocopy": "%s_autocopy" % PLUGIN_NAME,
    "src_edd": "%s_src_edd" % PLUGIN_NAME,
    "src_spansh": "%s_src_spansh" % PLUGIN_NAME,
    "src_edsm": "%s_src_edsm" % PLUGIN_NAME,
    "offline": "%s_offline" % PLUGIN_NAME,
    "refuel_online": "%s_refuel_online" % PLUGIN_NAME,       # NS4 (5.4): the one automatic Spansh lookup
    "edd_path": "%s_edd_path" % PLUGIN_NAME,
    # E-01 (5.2.0): the journal folder is the plugin's own setting - EDMC's keys are not read
    "journal_dir": "%s_journal_dir" % PLUGIN_NAME,
    # 5.0: the fuel model and the tonnes per rock also learn from EDDUser.sqlite
    "edd_archive": "%s_edd_archive" % PLUGIN_NAME,
    "jump_range": "%s_jump_range" % PLUGIN_NAME,
    "harvest_navroute": "%s_harvest_navroute" % PLUGIN_NAME,
    "harvest_destination": "%s_harvest_dest" % PLUGIN_NAME,
    "debug": "%s_debug" % PLUGIN_NAME,
    "carrier_start": "%s_carrier_start" % PLUGIN_NAME,
    "show_stats": "%s_show_stats" % PLUGIN_NAME,
    "show_route": "%s_show_route" % PLUGIN_NAME,
    "route_all": "%s_route_all" % PLUGIN_NAME,
    "route_done_tour": "%s_route_done_tour" % PLUGIN_NAME,   # 4.12: nothing left - the full tour?
    "pad_hint": "%s_pad_hint" % PLUGIN_NAME,                 # B3: where the granted landing pad lies
    "leave_hint": "%s_leave_hint" % PLUGIN_NAME,             # PoC A2: work left behind at a jump
    "route_arrival": "%s_route_arrival" % PLUGIN_NAME,
    # Z3a (5.3): bodies where they are now - on by default (user 11.12.2026); a new
    # stored name, so an "off" saved by the earlier default (prefs save on OK) is not kept
    "route_now": "%s_route_bodies_now" % PLUGIN_NAME,
    "route_top": "%s_route_top" % PLUGIN_NAME,
    "route_map": "%s_route_map" % PLUGIN_NAME,
    "filters": "%s_filters" % PLUGIN_NAME,
    "map_size": "%s_map_size" % PLUGIN_NAME,
    "panel_fuel": "%s_panel_fuel" % PLUGIN_NAME,
    "flow_panel": "%s_flow_panel" % PLUGIN_NAME,             # 5.3.0 (FL): "Tasks"/"Next" lines, off by default
    "flow_overlay": "%s_flow_overlay" % PLUGIN_NAME,         # 5.3.0 (FL): the TASKS overlay block, off by default
    "flow_profile": "%s_flow_profile" % PLUGIN_NAME,         # 5.3.0 (FL): which bodies count (systasks.PROFILES)
    "flow_honk": "%s_flow_honk" % PLUGIN_NAME,               # 5.3.0 (FL): "custom" - the honk is enough
    "flow_dss": "%s_flow_dss" % PLUGIN_NAME,                 # 5.3.0 (FL): "custom" - what DSS counts
    "flow_risk_mcr": "%s_flow_risk_mcr" % PLUGIN_NAME,       # 5.3.0 (E5): unsold data amber above (Mcr)
    "flow_low_kcr": "%s_flow_low_kcr" % PLUGIN_NAME,         # 5.3.0 (E4): a step "hardly pays" below (kcr)
    "panel_queue": "%s_panel_queue" % PLUGIN_NAME,
    "mine_mat": "%s_mine_mat" % PLUGIN_NAME,
    "atlas_mode": "%s_atlas_mode" % PLUGIN_NAME,
    "atlas_sig": "%s_atlas_sig" % PLUGIN_NAME,
    "atlas_mat": "%s_atlas_mat" % PLUGIN_NAME,
    "atlas_find": "%s_atlas_find" % PLUGIN_NAME,
    "atlas_range": "%s_atlas_range" % PLUGIN_NAME,
    "check_updates": "%s_check_updates" % PLUGIN_NAME,
    "update_seen": "%s_update_seen" % PLUGIN_NAME,
    "update_checked": "%s_update_checked" % PLUGIN_NAME,
    "overlay": "%s_overlay" % PLUGIN_NAME,
    "overlay_pos": "%s_overlay_pos" % PLUGIN_NAME,
    "overlay_brief": "%s_overlay_brief" % PLUGIN_NAME,
    "overlay_nav": "%s_overlay_nav" % PLUGIN_NAME,
    "overlay_bio_hide_done": "%s_overlay_bio_hide_done" % PLUGIN_NAME,   # 5.1.0: finished species out
    "overlay_mining": "%s_overlay_mining" % PLUGIN_NAME,
    "overlay_state": "%s_overlay_state" % PLUGIN_NAME,       # 5.0 (own-3): gear, lights, hardpoints
    "overlay_suit": "%s_overlay_suit" % PLUGIN_NAME,         # 5.0 (own-2): suit heat / cold, time left
    "overlay_rebuy": "%s_overlay_rebuy" % PLUGIN_NAME,       # 5.1.0 (RB1): credits short of the rebuy
    "overlay_backend": "%s_overlay_backend" % PLUGIN_NAME,   # D3: "modern" | "window"
    # 4.12: the situation column (cockpitinfo) - warnings, places, session tally
    "overlay_info_warn": "%s_overlay_info_warn" % PLUGIN_NAME,
    "overlay_info_place": "%s_overlay_info_place" % PLUGIN_NAME,
    "overlay_info_session": "%s_overlay_info_session" % PLUGIN_NAME,
    "fis_autostart": "%s_fis_autostart" % PLUGIN_NAME,
    "main_cmdr": "%s_main_cmdr" % PLUGIN_NAME,      # C1: FID, "" = suggestion
}

# Where releases live. A check is a single call to the GitHub releases API.
REPO_URL = "https://github.com/Shodanki/EDMC_BOXSEARCH"
RELEASES_API = "https://api.github.com/repos/Shodanki/EDMC_BOXSEARCH/releases/latest"
RELEASES_URL = REPO_URL + "/releases/latest"
RADIUS_CHOICES = ["50", "100", "150"]

# Events that tell us which body the ship is at. ApproachBody alone is far too
# rare - in a typical session it fires 11 times against 180 for the others.
POSITION_EVENTS = frozenset((
    "ApproachBody", "Touchdown", "Liftoff", "SupercruiseExit",
    "SAAScanComplete", "ScanOrganic", "SAASignalsFound",
))

KIND_SHORT = {K_SCAN: "FSS", K_DSS: "DSS", K_BIO: "BIO", K_NEW: "NEW",
              K_GAP: "GAP", K_PROBE: "PROBE", K_EMPTY: "EMPTY",
              K_CHECK: "CHECK", "fuel": "FUEL STOP"}


def _edmc_user_agent() -> str:
    """EDMC's own User-Agent (config.user_agent), which PLUGINS.md asks
    plugins to send, with ours appended by netgate. Empty on EDMC builds
    without it."""
    ua = getattr(config, "user_agent", "")
    return ua if isinstance(ua, str) else ""


# ============================================================================
# State
# ============================================================================

class State:
    """The shared state of the plugin: database, gateway, sources, the survey,
    the queues and the live position. Worker threads hold lock while they
    change it."""
    def __init__(self):
        self.db: Optional[SystemDB] = None
        self.lock = threading.RLock()
        # the plugin's one door to the internet - created once, so pacing
        # and rests survive a rebuilt SourceManager
        self.net = Gateway(VERSION, base_ua=_edmc_user_agent())
        self.sources = SourceManager(gateway=self.net)
        # local-first (shells.py): how far out the online sources have been
        # asked for the running survey; the planner plans only inside it
        self.horizon = 0.0
        self.fetch_lock = threading.Lock()
        self.extending = False
        # EDDiscovery's file was busy (EDD running) - read it again later
        self.edd_pending = False
        self.edd_next_try = 0.0
        # 4.10: probe candidates already looked up in EDD's file by id64
        self.edd_asked: Set[int] = set()
        # FX4: systems never looked up were asked in EDD's file this session
        self.edd_backfilled = False
        # FX5: the counted find odds (findodds.FindOdds) for the briefing
        self.find_model: Any = None
        self.find_warming = False
        self.planner: Optional[Planner] = None

        self.active = False
        self.center: Optional[Tuple[float, float, float]] = None
        self.start_system: Optional[str] = None
        self.radius: float = 50.0

        self.flight: List[Target] = []
        self.probe: List[Target] = []
        self.exist: Any = None                   # LN1: existmodel.ExistModel of the last plan
        self.plan_counts: Dict[str, int] = {}
        self.plan_info: str = ""

        self.cur_system: Optional[str] = None
        # KOMFORT: the main star's class of the current system - the journal's FSDJump/Location carry none; it
        # comes from the Hyperspace StartJump before (jump_star: its address and class) or the database
        self.cur_star_class: Optional[str] = None
        self.jump_star: Optional[Tuple[Any, Optional[str]]] = None
        self.cmdr: Optional[str] = None          # commander of the last journal event
        self.awaiting_position = False           # commander switched: no system until Location
        self.cur_id64: Optional[int] = None
        self.cur_pos: Optional[Tuple[float, float, float]] = None
        self.max_jump: Optional[float] = None
        self.route_targets: List[Dict[str, Any]] = []   # NavRoute plot suggestions
        self.last_track: Optional[Dict[str, Any]] = None  # last stored surface point
        # species being sampled: {"body", "species", "genus", "points": [(lat, lon)]}
        self.bio_active: Optional[Dict[str, Any]] = None
        self._bio_shown = 0.0
        self._nav_shown = 0.0
        # 4.12: the last surface fix (pos, radius, low) while near a body, so
        # the compass can be redrawn when Status.json is quiet (standing still)
        self._nav_args: Optional[Tuple[Dict[str, Any], float, bool]] = None
        self._nav_timer = False
        self.mine = miningstat.MiningTracker()          # overlay mining block
        self.ground = groundmine.GroundMine()           # 4.12: Rhino trip - rigs, Rhino and ship hold
        self._mine_shown = 0.0
        self._mine_drawn = False
        self._mine_cap_asked = 0.0                       # 5.1.0: last read of the hold from the journal
        self._nav_cache: Optional[Tuple[Any, ...]] = None   # (key, marks, sig_bio, genera, lost, body_id)
        self.status_dest: Optional[Dict[str, Any]] = None   # 17.12.2026: Status.json Destination (approach aid)
        self.approach_track = _approach_mod.Track()          # 18.12.2026: ground speed and sink rate
        self.approach_arm = _approach_mod.Arming()           # 18.12.2026: when the approach shows
        self._approach_target: Optional[Dict[str, Any]] = None  # the settlement approached (glide log)
        self._approach_res: Optional[Dict[str, Any]] = None     # 18.12.: the approach shown now (ILS scales)
        self._glide = False                                   # Status.json Flags2 glide bit, last seen
        self.approach_leg: Dict[str, Any] = {}                # 18.12.: where the glide began and ended (leg_edge)
        self.glide_ends: Optional[List[float]] = None         # 18.12.: learnt glide ends (meta), read once
        self.sink_book: Optional[Dict[str, Any]] = None       # 18.12.: learnt sink rates per ship and gravity (meta)
        self.sink_samples: List[float] = []                   # 18.12.: this approach's sink rates after the glide
        self.sink_open = False                                # 18.12.: sink rates count from glide end to the final
        self.autodock = False                                 # 19.12.: the docking computer flies (its music)
        self.approach_g: Optional[float] = None               # 18.12.: the body's gravity in g (scan, else size)
        self._route_checked: Optional[Tuple[str, ...]] = None  # I1: the route checked last
        self.last_dest_id64: Optional[int] = None

        self.sphere_id: Optional[int] = None
        self.stats: Dict[str, Any] = {}
        self.stats_lines: List[str] = []
        self.carrier: Optional[Dict[str, Any]] = None
        self.route = None
        self.route_lines: List[str] = []
        self.route_done: set = set()
        self.route_full = False
        self.route_from: Optional[str] = None    # R3: body of the carrier the route starts at
        # F1: the plotted route (NavRoute) - (system, star class, StarPos) per hop
        self.navroute: List[Tuple[str, Optional[str], Optional[Tuple[float, float, float]]]] = []
        self.route_start_pos: Optional[Tuple[float, float, float]] = None
        self.route_feedback = ""
        self.route_started: Optional[float] = None
        self.route_legs: List[Tuple[float, float]] = []   # R1: (planned s, actual s) per leg
        self.cost_model = DEFAULT_MODEL
        self.sc_segments: List[Tuple[float, float]] = []
        self.work_dss: List[float] = []
        self.work_bio: List[float] = []
        self.work_approach: List[float] = []
        self.work_meter = journalscan.WorkMeter()   # live DSS / sampling timing
        self.sys_times: List[Tuple[str, float, int]] = []
        self.fuel = FuelState()
        self.staging: List[Dict[str, Any]] = []
        self.update_version: Optional[str] = None
        self.files_problem: str = ""        # 4.12: integrity.summary() when files are missing / damaged
        self.journal_gap: str = ""          # 4.12.1: EDMC passes on no journal events (journalgap)
        self.ship_note: str = ""            # 5.3 (H1): EDMC loses the ship's Loadouts (shipsync)
        self.update_notes: str = ""
        self.last_body_id: Optional[int] = None
        self.last_body_name: str = ""
        self.last_body_sys: Optional[int] = None
        self.sys_minutes: List[float] = []
        self._sys_enter: Optional[float] = None
        self._sc_start: Optional[Tuple[float, float]] = None
        self.finished_announced = False

        self.wal = None          # WK1 (5.1.1): walkeeper.WalKeeper of the database
        self.busy = False
        self.status = "ready"


ST = State()


# ============================================================================
# Config helpers (EDMC's config API, 5.0 and newer)
# ============================================================================

def cfg_bool(key: str, default: bool) -> bool:
    """A plugin setting through EDMC's config API (5.0+), with its default."""
    # The default has to go to EDMC itself: since EDMC 6 (config.toml) a key
    # that was never saved reads as False, not None, so a "True" default
    # applied afterwards never took effect. Up to 4.2.0 that silently
    # switched off the update check and the overlay for everyone who had not
    # opened and saved the preferences since those options existed.
    try:
        v = config.get_bool(key, default=default)
    except Exception:
        return default
    return default if v is None else bool(v)


def cfg_int(key: str, default: int) -> int:
    """A whole-number setting; a stored 0 counts as unset when there is a default."""
    try:
        v = config.get_int(key, default=default)
    except Exception:
        return default
    return default if v in (None, 0) and default else (default if v is None else int(v))


def cfg_str(key: str, default: str = "") -> str:
    """A text setting; empty counts as unset."""
    try:
        v = config.get_str(key, default=default)
    except Exception:
        return default
    return default if v in (None, "") else str(v)


def cfg_set(key: str, value) -> None:
    """Store a setting through EDMC's config; a failure is logged, not raised."""
    try:
        config.set(key, value)
    except Exception as e:
        logger.warning("config.set(%s) failed: %s", key, e)


def get_filters() -> List[str]:
    """Which bodies count as needing a visit. Empty means 'still outstanding'."""
    raw = cfg_str(CFG["filters"], F_OUTSTANDING)
    out = [f.strip() for f in raw.split(",") if f.strip() in ALL_FILTERS]
    return out or [F_OUTSTANDING]


def get_masscodes() -> List[int]:
    """The mass codes chosen in the settings (0-7), default a to d."""
    raw = cfg_str(CFG["masscodes"], "0,1,2,3")
    out = []
    for p in raw.split(","):
        p = p.strip()
        if p.isdigit() and 0 <= int(p) <= 7:
            out.append(int(p))
    return out or [0, 1, 2, 3]
