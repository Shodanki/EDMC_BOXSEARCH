# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
sysdb.py - persistent database for SHBOXSEARCH v4
=================================================
Holds systems, bodies, signals, scan progress, boxel knowledge and the
negative cache. Replaces neareststars.json + survey_state.json as the
storage layer.

Data integrity
--------------
Every coordinate carries a quality level. A lower-quality write NEVER
overwrites a higher-quality one, so no source (external API, estimate) can
ever degrade exact journal data.

    Q_JOURNAL   40  FSDJump / Location / NavRoute        exact, game client
    Q_EXTERNAL  30  EDSM / Spansh / EDDiscovery          exact, community
    Q_CONFIRMED 20  FSDTarget / Status.json Destination  existence proven
    Q_ESTIMATE  10  derived from name or id64            boxel centre
    Q_UNKNOWN    0

Standard library only.
"""

from __future__ import annotations

import calendar
import copy
import glob
import json
import logging
import math
import os
import pathlib
import shutil
import sqlite3
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

if __package__:     # inside the plugin package (EDMC)
    from .procgen import (SectorRegistry, boxel_index_of_coords,
                          boxel_labels, computed_sector_index, decode_id64,
                          id64_of_slot, id64_slot, make_name, parse_boxel_key,
                          parse_name, star_pos)
    from .shells import INHABITED, PROVEN, STUB, inhabited_event
    from .biosig import open_bio
    from . import refuel
    from .shipstate import ALT_FROM_AVERAGE
else:               # on its own: the FIS, plain imports
    from procgen import (SectorRegistry, boxel_index_of_coords,
                         boxel_labels, computed_sector_index, decode_id64,
                         id64_of_slot, id64_slot, make_name, parse_boxel_key,
                         parse_name, star_pos)
    from shells import INHABITED, PROVEN, STUB, inhabited_event
    from biosig import open_bio
    import refuel  # type: ignore
    from shipstate import ALT_FROM_AVERAGE  # type: ignore

logger = logging.getLogger(__name__)

Q_UNKNOWN = 0
Q_ESTIMATE = 10
Q_CONFIRMED = 20
Q_EXTERNAL = 30
Q_JOURNAL = 40

# 4: external_calls, fetched_shells (4.6 local-first)
# 5: exploration per commander (4.8, C1)
SCHEMA_VERSION = 5

# Body classes that are always worth mapping (DSS)
VALUABLE_CLASSES = {
    "Earthlike body", "Water world", "Ammonia world",
    "High metal content body", "Metal rich body",
}

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS systems (
    name        TEXT PRIMARY KEY,
    id64        INTEGER,
    x REAL, y REAL, z REAL,
    quality     INTEGER NOT NULL DEFAULT 0,
    source      TEXT,
    sources     TEXT,          -- every source that reported it, comma separated
    star_class  TEXT,
    visited     INTEGER NOT NULL DEFAULT 0,
    visited_ts  TEXT,
    body_count  INTEGER,          -- from FSSDiscoveryScan / FSSAllBodiesFound
    nonbody_count INTEGER,
    fss_complete  INTEGER NOT NULL DEFAULT 0,
    prediscovered INTEGER,        -- 5.6: the game knew it before the discovery tags (no first discovery)
    first_seen  TEXT,
    updated     TEXT
);
CREATE INDEX IF NOT EXISTS ix_sys_id64 ON systems(id64);
CREATE INDEX IF NOT EXISTS ix_sys_xyz  ON systems(x, y, z);
CREATE INDEX IF NOT EXISTS ix_sys_vis  ON systems(visited);

CREATE TABLE IF NOT EXISTS bodies (
    sys_id64    INTEGER NOT NULL,
    body_id     INTEGER NOT NULL,
    name        TEXT,
    kind        TEXT,             -- Star / Planet / Ring / BaryCentre
    planet_class TEXT,
    terraform   TEXT,
    landable    INTEGER,
    was_discovered INTEGER,       -- NULL = unknown
    was_mapped  INTEGER,
    scanned     INTEGER NOT NULL DEFAULT 0,
    mapped      INTEGER NOT NULL DEFAULT 0,
    sig_bio     INTEGER NOT NULL DEFAULT 0,
    sig_geo     INTEGER NOT NULL DEFAULT 0,
    arrival_ls  REAL,
    parent_id   INTEGER,
    sma REAL, ecc REAL, inc REAL, peri REAL, node REAL, mean_anom REAL, period REAL,
    ring_classes TEXT, ring_mass REAL, star_type TEXT, scan_ts REAL,
    route_done INTEGER NOT NULL DEFAULT 0, route_done_ts TEXT,
    organics    INTEGER NOT NULL DEFAULT 0,
    genuses     TEXT,
    updated     TEXT,
    PRIMARY KEY (sys_id64, body_id)
);
CREATE INDEX IF NOT EXISTS ix_bod_sys ON bodies(sys_id64);

CREATE TABLE IF NOT EXISTS absent (
    name  TEXT PRIMARY KEY,
    boxel TEXT,
    n2    INTEGER,
    ts    TEXT,
    game_version TEXT,       -- F2 (5.1.0): the game's version when the map said so
    reason TEXT              -- F2: NULL / 'map' not there; 'phantom' - a database knows it;
                             -- WF2 (5.2.0): 'panel' - a full NAV panel sweep did not list it
);
CREATE INDEX IF NOT EXISTS ix_absent_boxel ON absent(boxel);

CREATE TABLE IF NOT EXISTS boxels (
    key      TEXT PRIMARY KEY,
    sector   TEXT,
    mc       INTEGER,
    n2_max   INTEGER,
    n2_end   INTEGER,
    complete INTEGER NOT NULL DEFAULT 0,
    updated  TEXT
);

CREATE TABLE IF NOT EXISTS sectors (
    name TEXT PRIMARY KEY,
    sx INTEGER, sy INTEGER, sz INTEGER
);

CREATE TABLE IF NOT EXISTS survey (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    active       INTEGER NOT NULL DEFAULT 0,
    start_system TEXT,
    cx REAL, cy REAL, cz REAL,
    radius       REAL,
    masscodes    TEXT,
    started      TEXT,
    updated      TEXT
);

CREATE TABLE IF NOT EXISTS spheres (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    label    TEXT,
    cx REAL, cy REAL, cz REAL,
    radius   REAL,
    origin   TEXT,            -- 'free' or 'carrier'
    started  TEXT,
    closed   TEXT
);

CREATE TABLE IF NOT EXISTS hotspots (
    sys_id64  INTEGER NOT NULL,
    body_id   INTEGER NOT NULL,
    body_name TEXT,
    material  TEXT NOT NULL,     -- 'Platinum', 'LowTemperatureDiamond', ...
    label     TEXT,              -- localised name where the game gives one
    count     INTEGER NOT NULL,  -- number of hotspots in that ring
    ring_class TEXT,
    found     TEXT,
    PRIMARY KEY (sys_id64, body_id, material)
);
CREATE INDEX IF NOT EXISTS ix_hot_mat ON hotspots(material);

CREATE TABLE IF NOT EXISTS earnings (
    ts       TEXT,
    kind     TEXT,              -- 'exploration' or 'organic'
    base     INTEGER,
    bonus    INTEGER,
    total    INTEGER,
    systems  INTEGER,
    bodies   INTEGER,
    detail   TEXT,
    PRIMARY KEY (ts, kind)
);

CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);

-- 4.3: what a body offers besides rings - planetary mining locations,
-- geological / biological / thargoid / guardian / human signals, the genera
-- the DSS names (Brain Trees!), codex sites. body_id -1 = whole system.
CREATE TABLE IF NOT EXISTS signals (
    sys_id64  INTEGER NOT NULL,
    body_id   INTEGER NOT NULL,
    body_name TEXT,
    kind      TEXT NOT NULL,     -- 'mining_location', 'geological', 'genus:Brain Trees' ...
    label     TEXT,
    count     INTEGER NOT NULL DEFAULT 1,
    found     TEXT,
    PRIMARY KEY (sys_id64, body_id, kind)
);
CREATE INDEX IF NOT EXISTS signals_kind ON signals(kind);

-- 4.3: where engineering materials were actually picked up. One row per
-- MaterialCollected event (timestamp in the key), so replaying a journal
-- never counts the same pickup twice.
CREATE TABLE IF NOT EXISTS material_finds (
    ts        TEXT NOT NULL,
    sys_id64  INTEGER NOT NULL,
    body_name TEXT,              -- NULL = in space, not near a body
    material  TEXT NOT NULL,
    label     TEXT,
    category  TEXT,
    count     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (ts, sys_id64, material)
);
CREATE INDEX IF NOT EXISTS material_finds_mat ON material_finds(material);

-- 4.4: the way you moved on a body (from Status.json, live only - no journal
-- holds it) and the places where something happened there.
CREATE TABLE IF NOT EXISTS surface_track (
    sys_id64  INTEGER NOT NULL,
    body_name TEXT NOT NULL,
    ts        REAL NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL, alt REAL, heading REAL,
    mode      TEXT,              -- 'ship', 'srv', 'foot'
    alt_mean  INTEGER,           -- 5.6: 1 = alt above the mean radius (Status.json flag 29), 0 = above ground
    PRIMARY KEY (sys_id64, body_name, ts)
);
-- R1 (5.1.0): every MiningRefined looks for a Rhino fix within 15 s by
-- time - without this index each refined tonne scanned the whole track
-- in EDMC's main thread (3.7 ms a tonne on 17 000 rows, growing)
CREATE INDEX IF NOT EXISTS surface_track_ts ON surface_track(ts);
CREATE TABLE IF NOT EXISTS surface_marks (
    ts        TEXT NOT NULL,
    sys_id64  INTEGER NOT NULL,
    body_name TEXT NOT NULL,
    kind      TEXT NOT NULL,     -- touchdown, liftoff, srv_out, srv_in, disembark,
                                 -- srv_parked, embark, bio_log, bio_sample, bio_analyse,
                                 -- material, codex, settlement, screenshot,
                                 -- orbit_photo (from space, no waypoint),
                                 -- refined (one tonne from a Rhino rig),
                                 -- pad (18.12.2026: docked at a ground station, "Pad 3")
    label     TEXT,
    detail    TEXT,              -- genus for bio marks, category for materials
    lat REAL, lon REAL,          -- NULL when the position is unknown
    PRIMARY KEY (ts, kind, body_name, label)
);
CREATE INDEX IF NOT EXISTS surface_marks_body ON surface_marks(sys_id64, body_name);

-- 4.6 local-first: one row per request to an outside service (netgate),
-- kept CALL_LOG_DAYS days - shows how gently the plugin asks EDSM/Spansh.
CREATE TABLE IF NOT EXISTS external_calls (
    id       INTEGER PRIMARY KEY,
    ts       REAL NOT NULL,            -- epoch seconds
    service  TEXT NOT NULL,            -- edsm | spansh | github
    endpoint TEXT NOT NULL,
    status   INTEGER NOT NULL,         -- HTTP status, 0 = no answer
    ok       INTEGER NOT NULL,
    ms       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS external_calls_ts ON external_calls(ts);

-- 4.6 local-first: which shell (centre, r_min..r_max) each online service
-- delivered completely, and until when that counts (5-14 days, random).
-- The systems themselves are in `systems`; this only says "asked already".
CREATE TABLE IF NOT EXISTS fetched_shells (
    id         INTEGER PRIMARY KEY,
    service    TEXT NOT NULL,          -- edsm | spansh
    cx REAL NOT NULL, cy REAL NOT NULL, cz REAL NOT NULL,
    r_min      REAL NOT NULL,
    r_max      REAL NOT NULL,
    fetched_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    systems    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS fetched_shells_svc ON fetched_shells(service, expires_at);

-- 4.12 (H3 #5): probe names asked at EDSM by name, and until when that counts.
-- A name EDSM did not know is NOT absent - it is only not asked again soon.
CREATE TABLE IF NOT EXISTS edsm_names (
    name       TEXT PRIMARY KEY,
    expires_at REAL NOT NULL,
    asked_at   REAL,                   -- 5.2.0 (EN1): when; NULL before
    result     TEXT                    -- 5.2.0 (EN1): pos | name | no; NULL before
);

-- 4.8 (C1): more than one commander on one PC. What is KNOWN about a system
-- or body (positions, bodies, signals, rings, hotspots, finds) stays shared in
-- the tables above; what each commander EXPLORED (visited, FSS, scanned,
-- mapped, first discoveries, species analysed) is kept here per FID. The
-- shared columns (systems.visited, bodies.scanned ...) still mean "any
-- commander", so older readers keep working.
CREATE TABLE IF NOT EXISTS commanders (
    fid        TEXT PRIMARY KEY,       -- Frontier ID, 'F1234567'
    name       TEXT,
    carrier    INTEGER NOT NULL DEFAULT 0,   -- owns a fleet carrier
    first_seen TEXT,
    last_seen  TEXT
);
CREATE TABLE IF NOT EXISTS cmdr_logins (
    fid TEXT NOT NULL,
    ts  TEXT NOT NULL,                 -- LoadGame timestamp: one per session
    PRIMARY KEY (fid, ts)
);
CREATE TABLE IF NOT EXISTS cmdr_systems (
    fid          TEXT NOT NULL,
    sys_id64     INTEGER NOT NULL,
    visited_ts   TEXT,                 -- first arrival (journal time)
    fss_complete INTEGER NOT NULL DEFAULT 0,
    arrival_ts   TEXT,                 -- R3: the last arrival decided below
    start_body   INTEGER,              -- R3: route starts at this body (carrier)
    start_name   TEXT,                 --     NULL = at the main star
    lost_ts      TEXT,                 -- data of this system lost with the ship
    PRIMARY KEY (fid, sys_id64)
);
CREATE INDEX IF NOT EXISTS ix_cmdr_sys ON cmdr_systems(sys_id64);
-- 5.0 (test finding own-4): the route's estimate for a system, the first
-- one after this commander's FSS was complete - to set against the time
-- the system really took (FIS STATISTICS > TIME PER SYSTEM)
CREATE TABLE IF NOT EXISTS route_estimates (
    fid       TEXT NOT NULL,
    sys_id64  INTEGER NOT NULL,
    ts        TEXT NOT NULL,           -- when it was made (UTC, ISO)
    total_s   REAL NOT NULL,
    travel_s  REAL,
    work_s    REAL,
    stops     INTEGER,
    PRIMARY KEY (fid, sys_id64)
);
-- 5.0 FX3 (V0): the chance of a find predicted on the first arrival in a
-- system (findodds), to set against what the scans then showed (FIS
-- STATISTICS > LEARNING STATUS). level = shells.info_level before arrival
CREATE TABLE IF NOT EXISTS find_log (
    fid       TEXT NOT NULL,
    sys_id64  INTEGER NOT NULL,
    ts        TEXT NOT NULL,           -- arrival (journal time, UTC ISO)
    name      TEXT,
    kind      TEXT,                    -- mass code a-h or 'named'
    star      TEXT,                    -- arrival star class group
    level     TEXT,                    -- known / checked / unchecked / inhabited
    height    TEXT,                    -- low / high (|y| 100 ly) / ?
    p         REAL NOT NULL,
    low       REAL,
    high      REAL,
    n         INTEGER,                 -- visits the deciding cell had
    PRIMARY KEY (fid, sys_id64)
);

-- 5.0 FX4: a system the game client proved that a check found in no
-- database (I1 route check, EDD by id64). Kept for good: the databases
-- learn the system later (EDSM, Spansh, EDD after the visit), the check's
-- region expires - but at the time nobody had it. The planner counts its
-- boxel as a hit of its prospect calibration (boxelplan).
CREATE TABLE IF NOT EXISTS absence_proofs (
    id64     INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    service  TEXT,                     -- edd / edsm / spansh: who was asked
    ts       REAL NOT NULL             -- when (Unix time)
);
-- 5.2.0 LN1: a slot test - a probe candidate the plan gave a chance, and
-- the outcome it got (1 confirmed: a galaxy map pick, a target, a NAV panel
-- selection; 0 ruled out: "not there", a panel sweep). The learnt existence
-- model (existmodel) counts these; its reality check sets p against outcome.
CREATE TABLE IF NOT EXISTS exist_log (
    name     TEXT PRIMARY KEY,
    mc       INTEGER NOT NULL,
    kind     TEXT NOT NULL,            -- empty / next / gap (existmodel.KINDS)
    p        REAL,                     -- the chance the plan gave it, NULL = none
    outcome  INTEGER NOT NULL,
    source   TEXT,                     -- map / panel / pick
    ts       REAL NOT NULL
);

-- 5.2.0 LN2: a finished NAV panel sweep (WF2) - where the panel listed
-- every system up to its range. The planner asks no slot of a boxel that
-- lies wholly inside one (range minus margin); a sweep expires like a
-- "not there" (F2: after a game patch or ABSENT_DAYS).
CREATE TABLE IF NOT EXISTS panel_sweeps (
    ts       REAL NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL,
    radius   REAL NOT NULL,
    margin   REAL NOT NULL,
    system   TEXT,
    game_version TEXT
);

-- 5.3 CAL1: a ship + drive (deepspace.cal_key: commander, ShipID, drive)
-- whose fuel use is calibrated on its own jumps, with the journal time of
-- the jump that did it - kept so a restart or a refit back says nothing
-- new; the FIS reads it
CREATE TABLE IF NOT EXISTS fuel_calibrations (
    cal_key  TEXT PRIMARY KEY,
    ts       REAL                      -- Unix time, NULL when unknown
);

-- 5.6 (PLANET 3D): the settlements a mission sends you to (MissionAccepted's
-- DestinationSettlement), whose mission it is and until when, and how it
-- ended - the FIS marks them on the globe once ApproachSettlement has told
-- where they are
CREATE TABLE IF NOT EXISTS missions (
    mission_id  INTEGER PRIMARY KEY,
    name        TEXT,
    settlement  TEXT NOT NULL,
    system      TEXT,
    accepted_ts TEXT,
    state       TEXT NOT NULL DEFAULT 'open',   -- open, done, failed, abandoned
    end_ts      TEXT,
    fid         TEXT,                           -- the commander who took it
    expiry      TEXT                            -- MissionAccepted's Expiry (ISO time)
);

CREATE TABLE IF NOT EXISTS cmdr_bodies (
    fid            TEXT NOT NULL,
    sys_id64       INTEGER NOT NULL,
    body_id        INTEGER NOT NULL,
    scanned        INTEGER NOT NULL DEFAULT 0,
    mapped         INTEGER NOT NULL DEFAULT 0,
    was_discovered INTEGER,            -- as this commander's own scan saw it
    was_mapped     INTEGER,
    was_footfalled INTEGER,
    organics       INTEGER NOT NULL DEFAULT 0,   -- distinct species analysed
    bio_species    TEXT,               -- JSON list, this commander's analyses
    -- data carried, not sold yet - lost when the ship is destroyed (Died)
    scan_open      INTEGER NOT NULL DEFAULT 0,
    map_open       INTEGER NOT NULL DEFAULT 0,
    scan_sold      INTEGER NOT NULL DEFAULT 0,
    map_sold       INTEGER NOT NULL DEFAULT 0,
    bio_open       TEXT,               -- JSON list of species analysed, not sold
    lost_ts        TEXT,               -- when data of this body was lost
    lost_what      TEXT,               -- JSON: "scan", "map", "bio:<species>" still to redo
    open_ts        TEXT,               -- journal time of the newest open scan / map / species
    PRIMARY KEY (fid, sys_id64, body_id)
);
CREATE INDEX IF NOT EXISTS ix_cmdr_bod ON cmdr_bodies(sys_id64);
"""
SCHEMA += refuel.SCHEMA_SQL         # 5.4 NS3: refuel_points, refuel_online (one source)

# SM1: what a sold mark clears for one commander (open becomes sold)
_SOLD_SQL = {
    "explo": "UPDATE cmdr_bodies SET scan_sold=MAX(scan_sold,scan_open), map_sold=MAX(map_sold,map_open), "
             "scan_open=0, map_open=0 WHERE fid=? AND (scan_open=1 OR map_open=1)",
    "bio": "UPDATE cmdr_bodies SET bio_open=NULL WHERE fid=? AND bio_open IS NOT NULL",
}

# C1: the full journal replay that fills the per-commander tables; until it
# has run, readers fall back to the shared columns (any commander).
CMDR_READY = "upgrade_48_cmdr"
CARRIER_EVENT_TS = "carrier_event_ts"   # journal time of the event behind the carrier position (20.12.2026)
# LD1 (5.0.1): open_ts keeps the newest journal time of a body's open work
_OPEN_TS = "open_ts=CASE WHEN open_ts IS NULL OR open_ts < ? THEN ? ELSE open_ts END"
# a death this close to the clock is played live (or just after): it also
# takes the rows from before 5.0.1 that carry no open_ts
LIVE_DIED_S = 24 * 3600
# events that change what a commander carries unsold (and loses with the ship)
LOSS_EVENTS = frozenset(("Scan", "SAAScanComplete", "ScanOrganic", "SellExplorationData",
                         "MultiSellExplorationData", "SellOrganicData", "Died"))
LOSS_REPLAY = "upgrade_48_lost"     # one replay fills the carried / lost state
# the columns of a body that are exploration (per commander), not knowledge
EXPLORE_COLS = ("scanned", "mapped", "was_discovered", "was_mapped",
                "was_footfalled", "organics", "bio_species")
PLAN = "plan"            # system_progress(fid=PLAN): the main commander
CURRENT = "current"      # ... fid=CURRENT: the commander playing now

CALL_LOG_DAYS = 30


def _epoch(stamp: Optional[str]) -> Optional[float]:
    """Journal timestamp to unix seconds - the epoch of the orbital elements."""
    if not stamp:
        return None
    try:
        return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError):
        return None


def _in_body_count(r: Any) -> bool:
    """Counts toward the game's BodyCount: not a belt cluster, not a barycentre."""
    return r["kind"] != "BaryCentre" and "Belt Cluster" not in (r["name"] or "")


ABSENT_DAYS = 90          # F2 (5.1.0): a 'not in the galaxy map' is asked again after this long


def hotspot_material(raw: str) -> str:
    """One spelling per ring material (20.12.2026): the game sometimes writes
    a hotspot all lower case ("tritium" beside "Tritium") - the first letter
    goes up then, so ATLAS, the briefing and the mining views find one
    material, not two. Mixed case ("LowTemperatureDiamond") stays."""
    t = (raw or "").strip()
    return t[:1].upper() + t[1:] if t and t == t.lower() else t


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# One-time data repairs; each sets its meta key when done. A database that
# still misses one of them (or has another schema version) gets a backup
# before it is touched.
ORBIT_PHOTO = "orbit_photo"      # surface_marks: a screenshot taken from space (5.6.0), no waypoint
REPAIRS = ("fix_phantoms", "fix_marks45", "fix_n1zero", "fix_lost_ticks",
           "fix_boxel_end410", "fix_prediscovered", "fix_hotspot_case",
           "fix_orbit_photos")
BACKUP_KEEP = 3          # newest backups kept next to the database


def stored_state(path: str) -> Optional[Tuple[int, Set[str]]]:
    """(schema version, repairs done) of an existing database, read only.

    None for a missing or empty file - a new database needs no backup.
    A database without the meta table counts as schema 0.
    """
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    cx = sqlite3.connect(path, timeout=15.0)
    try:
        tables = {r[0] for r in cx.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            return None
        if "meta" not in tables:
            return 0, set()
        meta = dict(cx.execute("SELECT k, v FROM meta").fetchall())
    finally:
        cx.close()
    try:
        version = int(meta.get("schema") or 0)
    except ValueError:
        version = 0
    return version, {k for k in REPAIRS if meta.get(k)}


def needs_migration(state: Optional[Tuple[int, Set[str]]]) -> bool:
    """True when a stored database is older than SCHEMA_VERSION or misses a
    repair (then it is backed up first); False for a new file."""
    if state is None:
        return False
    version, done = state
    return version != SCHEMA_VERSION or not set(REPAIRS) <= done


def backup_database(path: str, tag: str, keep: int = BACKUP_KEEP) -> str:
    """Copy the database (WAL included, via SQLite's backup API) to
    <path>.<tag>-<UTC stamp>.bak and keep only the newest `keep` backups.
    Raises OSError when the disk lacks room for the copy."""
    size = os.path.getsize(path)
    if os.path.exists(path + "-wal"):
        size += os.path.getsize(path + "-wal")
    free = shutil.disk_usage(os.path.dirname(os.path.abspath(path))).free
    if free < size * 1.2 + 10 * 1024 * 1024:
        raise OSError("not enough disk space for a backup (%d MB free)"
                      % (free // (1024 * 1024)))
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dst_path = "%s.%s-%s.bak" % (path, tag, stamp)
    n = 1
    while os.path.exists(dst_path):          # two migrations in one second
        n += 1
        dst_path = "%s.%s-%s-%d.bak" % (path, tag, stamp, n)
    src = sqlite3.connect(path, timeout=15.0)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    old = sorted(glob.glob(glob.escape(path) + ".*.bak"),
                 key=lambda f: (os.path.getmtime(f), f), reverse=True)
    for f in old[max(1, keep):]:
        try:
            os.remove(f)
        except OSError:
            logger.warning("could not remove old backup %s", f)
    return dst_path


def _js(v: Any) -> Optional[str]:
    """Compact JSON, or None for an empty value."""
    return json.dumps(v, separators=(",", ":")) if v else None


def _pct(lst: Any, key: str = "Name") -> Any:
    """A journal list of {Name, Percent} as {name: percent}; a dict stays."""
    if not lst:
        return None
    if isinstance(lst, dict):
        return lst
    return {d.get(key): d.get("Percent") for d in lst
            if isinstance(d, dict) and d.get(key)}


def _flag(entry: dict, key: str) -> Optional[int]:
    """1 / 0 for a journal flag that is there, None when the event has none."""
    return (1 if entry.get(key) else 0) if key in entry else None


def _scan_physics(entry: dict) -> Dict[str, Any]:
    """The physical data of a Scan event, as body columns."""
    rings = entry.get("Rings") or []
    ring_list = [{"name": r.get("Name"),
                  "cls": (r.get("RingClass") or "").replace("eRingClass_", ""),
                  "mass": r.get("MassMT"),
                  "inner": r.get("InnerRad"), "outer": r.get("OuterRad")}
                 for r in rings]
    return dict(
        radius=entry.get("Radius"),
        mass_em=entry.get("MassEM"),
        gravity=entry.get("SurfaceGravity"),
        temp_k=entry.get("SurfaceTemperature"),
        pressure=entry.get("SurfacePressure"),
        atmosphere=entry.get("Atmosphere") or None,
        atmo_type=entry.get("AtmosphereType") or None,
        atmo_comp=_js(_pct(entry.get("AtmosphereComposition"))),
        volcanism=entry.get("Volcanism") or None,
        composition=_js(entry.get("Composition")),
        materials=_js(_pct(entry.get("Materials"))),
        tidal_lock=_flag(entry, "TidalLock"),
        axial_tilt=entry.get("AxialTilt"),
        rotation=entry.get("RotationPeriod"),
        was_footfalled=_flag(entry, "WasFootfalled"),
        rings_json=_js(ring_list),
        reserve=entry.get("ReserveLevel"),
        stellar_mass=entry.get("StellarMass"),
        abs_mag=entry.get("AbsoluteMagnitude"),
        age_my=entry.get("Age_MY"),
        luminosity=entry.get("Luminosity"),
        subclass=entry.get("Subclass"),
    )


def _scan_kind(ev: str, entry: dict) -> str:
    """Star, Planet, BaryCentre or Other (belt clusters)."""
    if entry.get("StarType"):
        return "Star"
    if entry.get("PlanetClass") is not None:
        return "Planet"
    return "BaryCentre" if ev == "ScanBaryCentre" else "Other"


def _scan_parent(entry: dict) -> Optional[int]:
    """The body id of the nearest parent in a Scan's Parents list."""
    for pr in (entry.get("Parents") or []):
        if isinstance(pr, dict) and pr:
            return list(pr.values())[0]
    return None


def _scan_orbit(ev: str, entry: dict) -> Dict[str, Any]:
    """What a Scan says about the body's place, orbit, class and discovery,
    as body columns."""
    rings = entry.get("Rings") or []
    ring_cls = ",".join(sorted({r.get("RingClass") for r in rings
                                if r.get("RingClass")})) or None
    ring_mass = sum(float(r.get("MassMT") or 0.0)
                    for r in rings
                    if r.get("RingClass") == "eRingClass_Icy")
    return dict(
        scan_ts=_epoch(entry.get("timestamp")),
        ring_classes=ring_cls,
        ring_mass=ring_mass or None,
        star_type=entry.get("StarType"),
        arrival_ls=entry.get("DistanceFromArrivalLS"),
        parent_id=_scan_parent(entry),
        sma=entry.get("SemiMajorAxis"),
        ecc=entry.get("Eccentricity"),
        inc=entry.get("OrbitalInclination"),
        peri=entry.get("Periapsis"),
        node=entry.get("AscendingNode"),
        mean_anom=entry.get("MeanAnomaly"),
        period=entry.get("OrbitalPeriod"),
        name=entry.get("BodyName"), kind=_scan_kind(ev, entry),
        planet_class=entry.get("PlanetClass"),
        terraform=entry.get("TerraformState"),
        landable=1 if entry.get("Landable") else 0,
        was_discovered=_flag(entry, "WasDiscovered"),
        was_mapped=_flag(entry, "WasMapped"),
        # a nav beacon hands over every body's data: the data
        # counts, but it is not your scan (no discovery, no
        # exploration data) - an own scan stays an own scan
        scanned=None if entry.get("ScanType") == "NavBeaconDetail" else 1)


def _discovery_flags(entry: dict) -> Dict[str, Optional[int]]:
    """Was the body discovered, mapped, walked on before you (None: not said)."""
    return dict(was_discovered=_flag(entry, "WasDiscovered"),
                was_mapped=_flag(entry, "WasMapped"),
                was_footfalled=_flag(entry, "WasFootfalled"))


KNOWN_CHUNK = 500           # values per bundled read (SQLite's old limit is 999)


class SystemDB:
    """All writes are idempotent and commit-safe."""

    def __init__(self, path: str):
        self.path = path
        self.backup_path: Optional[str] = None
        self._dock_market_id: Optional[int] = None
        self._dock_carrier = False      # 4.12: docked at a fleet carrier (no surface there)
        try:
            state = stored_state(path)
        except sqlite3.Error:
            logger.exception("could not read the database version")
            state = (0, set())
        if needs_migration(state):
            # "your data": copy it before a schema change or repair touches it.
            # The changes themselves only add tables and columns, so a failed
            # backup is reported but does not stop the plugin.
            try:
                self.backup_path = backup_database(path, "schema%d" % state[0])
                logger.info("database backup before migration: %s",
                            os.path.basename(self.backup_path))
            except Exception:
                logger.exception("database backup before migration failed - "
                                 "migrating without a backup")
        self.cx = sqlite3.connect(path, check_same_thread=False, timeout=15.0)
        self.cx.row_factory = sqlite3.Row
        self.cx.executescript(SCHEMA)
        self.lost_taken_back = 0                # LM1: false loss marks taken back at this start
        self._migrate()
        self.cx.execute("INSERT OR REPLACE INTO meta(k,v) VALUES ('schema',?)",
                        (str(SCHEMA_VERSION),))
        if state is None:
            # a new database has no history to sort per commander: whatever
            # it learns from now on (or from the first import) is per FID
            self.cx.execute("INSERT OR IGNORE INTO meta(k,v) VALUES (?,?)",
                            (CMDR_READY, _now()))
        self.cx.commit()
        # C1: the commander whose events arrive now (Commander / LoadGame or
        # EDMC's state) and the main commander the survey plans for
        self.fid: Optional[str] = None
        self.fid_name: Optional[str] = None
        self.plan_fid: Optional[str] = None
        self._cmdr_written: Optional[Tuple[str, Optional[str]]] = None
        # SM1: fid -> the commander's sold marks from the FIS ({"explo": ts,
        # "bio": ts}), set by the plugin (survey.sold_marks); None: no marks
        self.sold_marks: Optional[Callable[[str], Dict[str, float]]] = None
        self.prune_external_calls()
        self.prune_shells()
        self.sectors = SectorRegistry()
        self._load_sectors()
        # where the commander is, for MaterialCollected (which names no body)
        self._here_sys: Optional[int] = None
        self._here_body: Optional[str] = None
        self._cruise: Optional[bool] = None      # in supercruise; None: not known yet
        # last Status.json position on a body (live only), for marks whose
        # journal event carries no position (ScanOrganic, MaterialCollected)
        self._pos: Optional[Dict[str, Any]] = None
        self._vehicle: Optional[str] = None     # SRV type of the last launch
        self._refine_ts: Optional[str] = None    # same-second MiningRefined
        self._refine_seq = 0
        self.marks_rev = 0                      # bumped on every new mark

    def _migrate(self) -> None:
        """Add columns introduced after the first release, in place."""
        self._migrate_columns()
        self._migrate_repairs()

    def _migrate_system_columns(self) -> None:
        """The systems table's later columns: sources (4.6), prediscovered (5.6)."""
        have = {r[1] for r in self.cx.execute("PRAGMA table_info(systems)")}
        if "sources" not in have:
            self.cx.execute("ALTER TABLE systems ADD COLUMN sources TEXT")
            self.cx.execute("UPDATE systems SET sources=source WHERE sources IS NULL")
            self.cx.commit()
        if "prediscovered" not in have:             # 5.6 (19.12.2026, Muang)
            self.cx.execute("ALTER TABLE systems ADD COLUMN prediscovered INTEGER")
            self.cx.commit()

    def _migrate_columns(self) -> None:
        """Columns added after the first release, in place."""
        ahave = {r[1] for r in self.cx.execute("PRAGMA table_info(absent)")}
        for col in ("game_version", "reason"):            # F2 (5.1.0)
            if col not in ahave:
                self.cx.execute("ALTER TABLE absent ADD COLUMN %s TEXT" % col)
        self.cx.commit()
        self._migrate_system_columns()
        bhave = {r[1] for r in self.cx.execute("PRAGMA table_info(bodies)")}
        for col, typ in (("arrival_ls", "REAL"), ("parent_id", "INTEGER"),
                         ("sma", "REAL"), ("ecc", "REAL"), ("inc", "REAL"),
                         ("peri", "REAL"), ("node", "REAL"),
                         ("mean_anom", "REAL"), ("period", "REAL"),
                         ("ring_classes", "TEXT"), ("ring_mass", "REAL"),
                         ("star_type", "TEXT"), ("scan_ts", "REAL"),
                         ("route_done", "INTEGER"),
                         ("route_done_ts", "TEXT"),
                         # 4.1: physical data - bio prediction and body details
                         ("radius", "REAL"),          # metres
                         ("mass_em", "REAL"),         # planets, earth masses
                         ("gravity", "REAL"),         # m/s^2 (journal unit)
                         ("temp_k", "REAL"),          # surface temperature
                         ("pressure", "REAL"),        # Pa
                         ("atmosphere", "TEXT"),
                         ("atmo_type", "TEXT"),
                         ("atmo_comp", "TEXT"),       # JSON {name: percent}
                         ("volcanism", "TEXT"),
                         ("composition", "TEXT"),     # JSON {Ice, Rock, Metal}
                         ("materials", "TEXT"),       # JSON {name: percent}
                         ("tidal_lock", "INTEGER"),
                         ("axial_tilt", "REAL"),      # radians
                         ("rotation", "REAL"),        # seconds
                         ("was_footfalled", "INTEGER"),
                         ("rings_json", "TEXT"),      # JSON list incl. radii
                         ("reserve", "TEXT"),
                         ("stellar_mass", "REAL"),
                         ("abs_mag", "REAL"),
                         ("age_my", "REAL"),
                         ("luminosity", "TEXT"),
                         ("subclass", "INTEGER"),
                         ("bio_species", "TEXT")):    # JSON list, ScanOrganic
            if col not in bhave:
                self.cx.execute("ALTER TABLE bodies ADD COLUMN %s %s" % (col, typ))
        chave = {r[1] for r in self.cx.execute("PRAGMA table_info(cmdr_systems)")}
        for col, typ in (("arrival_ts", "TEXT"), ("start_body", "INTEGER"),
                         ("start_name", "TEXT"), ("lost_ts", "TEXT")):
            if col not in chave:
                self.cx.execute("ALTER TABLE cmdr_systems ADD COLUMN %s %s" % (col, typ))
        bchave = {r[1] for r in self.cx.execute("PRAGMA table_info(cmdr_bodies)")}
        for col, typ in (("scan_open", "INTEGER NOT NULL DEFAULT 0"),
                         ("map_open", "INTEGER NOT NULL DEFAULT 0"),
                         ("scan_sold", "INTEGER NOT NULL DEFAULT 0"),
                         ("map_sold", "INTEGER NOT NULL DEFAULT 0"),
                         ("bio_open", "TEXT"), ("lost_ts", "TEXT"), ("lost_what", "TEXT"),
                         ("open_ts", "TEXT")):
            if col not in bchave:
                self.cx.execute("ALTER TABLE cmdr_bodies ADD COLUMN %s %s" % (col, typ))
        thave = {r[1] for r in self.cx.execute("PRAGMA table_info(surface_track)")}
        if "alt_mean" not in thave:                                       # 5.6, B8
            self.cx.execute("ALTER TABLE surface_track ADD COLUMN alt_mean INTEGER")
        mhave = {r[1] for r in self.cx.execute("PRAGMA table_info(missions)")}
        for col in ("fid", "expiry"):                                     # 5.6 review: a 5.6 test build's table
            if mhave and col not in mhave:
                self.cx.execute("ALTER TABLE missions ADD COLUMN %s TEXT" % col)
        nhave = {r[1] for r in self.cx.execute("PRAGMA table_info(edsm_names)")}
        for col, typ in (("asked_at", "REAL"), ("result", "TEXT")):       # EN1 (5.2.0)
            if col not in nhave:
                self.cx.execute("ALTER TABLE edsm_names ADD COLUMN %s %s" % (col, typ))
        self.cx.commit()

    def _migrate_repairs(self) -> None:
        """The one-time repairs, each once (a meta key marks it done)."""
        self._repair_once("fix_phantoms", self.repair_phantoms,
                          "database repair (destination phantoms): %d removed",
                          "database repair (destination phantoms) failed")
        self._repair_once("fix_marks45", self.repair_marks45,
                          "database repair (SRV parked / vehicle landings): %s",
                          "database repair (surface marks) failed")
        if not self.get_meta("fix_lost_ticks") and self.get_meta(LOSS_REPLAY):
            self._repair_once("fix_lost_ticks", self.repair_lost_ticks,
                              "database repair (route ticks of data lost in a crash): %d cleared",
                              "database repair (lost route ticks) failed")
        elif not self.get_meta("fix_lost_ticks"):
            self.set_meta("fix_lost_ticks", _now())     # nothing lost recorded yet
        self._repair_once("fix_n1zero", self.repair_n1zero,
                          "database repair (n1=0 naming rule): %s",
                          "database repair (n1=0 naming rule) failed")
        self._repair_once("fix_boxel_end410", self.repair_boxel_ends,
                          "database repair (boxel ends below a known system): %s",
                          "database repair (boxel ends) failed")
        self._repair_once("fix_prediscovered", self.repair_prediscovered,
                          "database repair (systems known before the discovery tags): %s",
                          "database repair (known systems) failed")
        self._repair_once("fix_hotspot_case", self.repair_hotspot_case,
                          "database repair (ring materials in one spelling): %s",
                          "database repair (ring materials) failed")
        self._repair_once("fix_orbit_photos", self.repair_orbit_photos,
                          "database repair (screenshots from space are no waypoints): %d",
                          "database repair (screenshots from space) failed")
        try:                                    # LM1: on every start, not once
            self.lost_taken_back = self.repair_false_losses()
        except Exception:
            logger.exception("database repair (false loss marks) failed")

    def _repair_once(self, key: str, repair: Callable[[], Any], done: str, failed: str) -> None:
        """Run one repair unless meta key says it ran; the repair sets the key."""
        if self.get_meta(key):
            return
        try:
            res = repair()
            logger.info(done, res)
        except Exception:
            logger.exception(failed)

    def repair_hotspot_case(self) -> Dict[str, int]:
        """One-time repair (5.6, 20.12.2026): ring hotspots stored in lower case
        ("tritium") get the one spelling (hotspot_material); where the ring
        already has the material in that spelling, the newer scan stays."""
        renamed = merged = 0
        rows = self.cx.execute("SELECT rowid, sys_id64, body_id, material, label, found FROM hotspots").fetchall()
        for r in rows:
            canon = hotspot_material(r["material"])
            if canon == r["material"]:
                continue
            label = hotspot_material(r["label"]) if r["label"] == r["material"] else r["label"]
            twin = self.cx.execute("SELECT rowid, found FROM hotspots WHERE sys_id64=? AND body_id=? AND material=?",
                                   (r["sys_id64"], r["body_id"], canon)).fetchone()
            if twin is None:
                self.cx.execute("UPDATE hotspots SET material=?, label=? WHERE rowid=?", (canon, label, r["rowid"]))
                renamed += 1
                continue
            if (r["found"] or "") > (twin["found"] or ""):      # the lower-case row is the newer scan
                self.cx.execute("DELETE FROM hotspots WHERE rowid=?", (twin["rowid"],))
                self.cx.execute("UPDATE hotspots SET material=?, label=? WHERE rowid=?", (canon, label, r["rowid"]))
            else:
                self.cx.execute("DELETE FROM hotspots WHERE rowid=?", (r["rowid"],))
            merged += 1
        self.set_meta("fix_hotspot_case", _now())
        self.cx.commit()
        return {"renamed": renamed, "merged": merged}

    def repair_prediscovered(self) -> Dict[str, int]:
        """One-time repair (5.6, 19.12.2026 Muang): the systems stored with a
        body that others mapped but nobody "discovered" are known to the game
        from before the discovery tags - no first discovery on any of their
        bodies (mark_prediscovered)."""
        ids = {r[0] for r in self.cx.execute(
            "SELECT DISTINCT sys_id64 FROM bodies WHERE was_discovered=0 AND was_mapped=1 "
            "UNION SELECT DISTINCT sys_id64 FROM cmdr_bodies WHERE was_discovered=0 AND was_mapped=1")}
        bodies = sum(self.mark_prediscovered(a) for a in ids)
        self.set_meta("fix_prediscovered", _now())
        self.cx.commit()
        return {"systems": len(ids), "bodies": bodies}

    def mark_prediscovered(self, a: int) -> int:
        """5.6: system `a` was known before the discovery tags - every body of
        it counts as discovered (none is a first discovery, in the shared and
        the commanders' rows); the count of rows changed."""
        self.cx.execute("UPDATE systems SET prediscovered=1 WHERE id64=?", (a,))
        n = self.cx.execute("UPDATE bodies SET was_discovered=1 WHERE sys_id64=? AND was_discovered=0",
                            (a,)).rowcount
        n += self.cx.execute("UPDATE cmdr_bodies SET was_discovered=1 WHERE sys_id64=? AND was_discovered=0",
                             (a,)).rowcount
        return n

    def _prediscovered(self, a: int, entry: dict) -> bool:
        """5.6 (19.12.2026, Muang): is system `a` one the game knew before the
        discovery tags? A body that others mapped (WasMapped) but nobody
        "discovered" (WasDiscovered false) says so for the whole system - its
        star and belts are never mapped - and marks it (mark_prediscovered)."""
        if entry.get("WasDiscovered") is False and entry.get("WasMapped") is True:
            row = self.cx.execute("SELECT prediscovered FROM systems WHERE id64=?", (a,)).fetchone()
            if not (row and row[0]):
                n = self.mark_prediscovered(a)
                logger.info("system %s: known before the discovery tags - no first discovery (%d bodies)",
                            entry.get("StarSystem") or a, n)
            return True
        row = self.cx.execute("SELECT prediscovered FROM systems WHERE id64=?", (a,)).fetchone()
        return bool(row and row[0])

    def repair_boxel_ends(self) -> Dict[str, int]:
        """
        One-time repair (4.10): a boxel must not end at or below a system
        that exists in it.

        Up to 4.10 "not there" closed the boxel at that number, also when a
        higher number was known - the slot below can be a catalogue star
        ("HIP 33254" is n2 = 0 of "Synuefe RH-U c19"), so its procedural name
        is missing from the galaxy map while the boxel runs on to 21. Such an
        end is dropped; the boxel is open again and the planner decides anew.
        The absent name itself stays recorded - that name really is not there.
        """
        rows = self.cx.execute(
            "SELECT key, n2_max, n2_end FROM boxels WHERE n2_end IS NOT NULL").fetchall()
        reopened = 0
        for r in rows:
            top = self.boxel_known_max(r["key"])
            if top is not None and top >= r["n2_end"]:
                self.cx.execute("UPDATE boxels SET n2_end=NULL, complete=0, n2_max=?, "
                                "updated=? WHERE key=?", (top, _now(), r["key"]))
                reopened += 1
        self.set_meta("fix_boxel_end410", _now())
        self.cx.commit()
        return {"boxels_with_end": len(rows), "reopened": reopened}

    def repair_n1zero(self) -> Dict[str, int]:
        """
        One-time repair for the pre-4.1 naming bug.

        Up to 4.0 "Synuefe XV-C d12" was read as "boxel XV-C d12 holds exactly
        one system" and that boxel was closed. In truth it is system n2=12 of
        boxel "XV-C d" (n1 = 0). Two kinds of rows are therefore wrong:

        * boxels with an n1 = 0 key ("... d"): every probe ever generated for
          them used a name of the form "XV-C d-3" that does not exist in the
          game, so any closure of such a boxel was based on a search that
          could never have found anything.
        * boxels whose key is the name of such a system ("... d12"): closed by
          the old shortcut, although the real boxel d12 (d12-0, d12-1 ...)
          was never looked at.

        Both are rebuilt from scratch from the systems we know and from the
        absent entries that are still valid. Nothing the commander flew for is
        touched.
        """
        sysnames = [r[0] for r in self.cx.execute("SELECT name FROM systems")]
        n1zero_names = set()
        for nm in sysnames:
            p = parse_name(nm)
            if p and p.n1 == 0:
                n1zero_names.add(nm)
        absent_by_key: Dict[str, List[Tuple[str, int]]] = {}
        bad_absent = []
        for nm, key in self.cx.execute("SELECT name, boxel FROM absent "
                                       "WHERE reason IS NULL OR reason IN ('map','panel')").fetchall():  # no phantom
            p = parse_name(nm)
            if p is None:
                bad_absent.append(nm)       # e.g. old "XV-C d-3" form
            else:
                absent_by_key.setdefault(p.boxel_key, []).append((nm, p.n2))

        reset: List[str] = []
        for r in self.cx.execute(
                "SELECT key, n2_max, n2_end FROM boxels").fetchall():
            key = r["key"]
            if key[-1:].isalpha():
                reset.append(key)
            elif key in n1zero_names and (r["n2_max"] is None or r["n2_max"] < 0) \
                    and r["n2_end"] == 0 and key not in absent_by_key:
                reset.append(key)
            elif key in n1zero_names and r["n2_end"] == 0 \
                    and not any(n2 == 0 for _, n2 in absent_by_key.get(key, [])):
                # overwritten later by a real system, but still carries the
                # bogus end=0 of the old shortcut
                reset.append(key)

        for nm in bad_absent:
            self.cx.execute("DELETE FROM absent WHERE name=?", (nm,))
        for key in reset:
            self.cx.execute("DELETE FROM boxels WHERE key=?", (key,))
        reset_set = set(reset)
        # rebuild what is known about the reset boxels and every n1 = 0 boxel
        touched = 0
        for nm in sysnames:
            p = parse_name(nm)
            if p and (p.n1 == 0 or p.boxel_key in reset_set):
                self._touch_boxel(nm)
                touched += 1
        for key in reset_set:
            for nm, n2 in absent_by_key.get(key, []):
                self._touch_boxel(nm, n2_end=n2)
        self.set_meta("fix_n1zero", _now())
        self.cx.commit()
        return {"boxels_reset": len(reset), "bad_absent_removed": len(bad_absent),
                "systems_retouched": touched, "n1zero_systems": len(n1zero_names)}

    # ------------------------------------------------------------------ util
    def snapshot(self) -> "SystemDB":
        """PB1 (5.6.0): the database as it is now, for a long read outside
        ST.lock (the plan build): the same object on a read-only connection of
        its own, held at this moment. Call it with the lock held, read without
        it, then end_snapshot(). Raises sqlite3.Error when there is no file to
        read (the caller then reads under the lock, as before)."""
        self.cx.commit()                        # what was stored so far belongs to it
        snap = copy.copy(self)
        uri = pathlib.Path(self.path).resolve().as_uri() + "?mode=ro"
        snap.cx = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=5.0)
        try:
            snap.cx.row_factory = sqlite3.Row
            snap.cx.execute("BEGIN")
            snap.cx.execute("SELECT COUNT(*) FROM meta").fetchone()     # the read starts here
        except sqlite3.Error:
            snap.cx.close()
            raise
        return snap

    def end_snapshot(self) -> None:
        """Close a snapshot's own connection (nothing was written)."""
        self.cx.close()

    def plan_marks(self) -> Tuple[Any, ...]:
        """PB1: what a click on a probe changes - names ruled out, list ends,
        panel sweeps. A plan built from other marks is out of date."""
        one = self.cx.execute
        return tuple(one("SELECT (SELECT COUNT(*) FROM absent), (SELECT COUNT(n2_end) FROM boxels), "
                         "(SELECT TOTAL(n2_end) FROM boxels), (SELECT COUNT(*) FROM panel_sweeps)").fetchone())

    def close(self) -> None:
        """Commit and close the connection; errors on the way out are ignored."""
        try:
            self.cx.commit()
            self.cx.close()
        except Exception:
            pass

    def _note_game_version(self, version: str) -> None:
        """F2: the game's version - a new one (a patch) lets the "not there"
        of the old one be asked again."""
        if self.get_meta("game_version") != version:
            self.set_meta("game_version", version)
            n = self.expire_absent()
            if n:
                logger.info("game version %s: %d 'not in the galaxy map' entries will be checked again", version, n)

    def get_meta(self, k: str, default: Optional[str] = None) -> Optional[str]:
        """One value from the key/value table meta, or default."""
        r = self.cx.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    def set_meta(self, k: str, v: str) -> None:
        """Store one value in meta (as text) and commit."""
        self.cx.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)", (k, str(v)))
        self.cx.commit()

    # ------------------------------------------------------ external calls
    def log_external_calls(self, records: Iterable[Sequence[Any]]) -> int:
        """Store netgate records (ts, service, endpoint, status, ok, ms)."""
        rows = [(float(r[0]), str(r[1]), str(r[2]), int(r[3]), 1 if r[4] else 0,
                 int(r[5])) for r in records]
        if rows:
            self.cx.executemany(
                "INSERT INTO external_calls(ts, service, endpoint, status, ok, ms)"
                " VALUES (?,?,?,?,?,?)", rows)
            self.cx.commit()
        return len(rows)

    def external_calls_since(self, since: float, service: Optional[str] = None,
                             endpoint: Optional[str] = None) -> int:
        """Requests in the call log since an epoch time - of one service and,
        when given, one endpoint label."""
        if service and endpoint:
            r = self.cx.execute("SELECT COUNT(*) FROM external_calls "
                                "WHERE ts>=? AND service=? AND endpoint=?", (since, service, endpoint))
        elif service:
            r = self.cx.execute("SELECT COUNT(*) FROM external_calls "
                                "WHERE ts>=? AND service=?", (since, service))
        else:
            r = self.cx.execute("SELECT COUNT(*) FROM external_calls WHERE ts>=?",
                                (since,))
        return int(r.fetchone()[0])

    def prune_external_calls(self, days: int = CALL_LOG_DAYS) -> int:
        """Delete call-log entries older than days; returns how many went."""
        n = self.cx.execute("DELETE FROM external_calls WHERE ts<?",
                            (time.time() - days * 86400.0,)).rowcount
        self.cx.commit()
        return n

    # ------------------------------------------------------ fetched shells
    def record_shell(self, service: str, center: Sequence[float], r_min: float,
                     r_max: float, systems: int, ttl_s: float,
                     now: Optional[float] = None) -> None:
        """Remember that service delivered the shell r_min..r_max around center
        (local first: not asked again before ttl_s has passed)."""
        now = time.time() if now is None else now
        self.cx.execute(
            "INSERT INTO fetched_shells(service, cx, cy, cz, r_min, r_max,"
            " fetched_at, expires_at, systems) VALUES (?,?,?,?,?,?,?,?,?)",
            (service, float(center[0]), float(center[1]), float(center[2]),
             float(r_min), float(r_max), now, now + float(ttl_s), int(systems)))
        self.cx.commit()

    def edsm_names_asked(self, now: Optional[float] = None) -> Set[str]:
        """H3 #5: the probe names asked at EDSM whose answer still counts."""
        now = time.time() if now is None else now
        return {r["name"] for r in self.cx.execute(
            "SELECT name FROM edsm_names WHERE expires_at > ?", (now,))}

    def edsm_names_yield(self) -> Tuple[int, int]:
        """N5 (5.6.0): (names EDSM knew, names with a recorded answer) - all time."""
        k, n = self.cx.execute("SELECT SUM(result IN ('pos', 'name')), COUNT(*) FROM edsm_names "
                               "WHERE result IS NOT NULL").fetchone()
        return int(k or 0), int(n or 0)

    def edsm_names_mark(self, names: Sequence[str], ttl_s: float,
                        now: Optional[float] = None, results: Optional[Dict[str, str]] = None) -> None:
        """H3 #5: these names were asked at EDSM - not again for ttl_s. EN1:
        with what EDSM said per name (pos = known with a position, name =
        known by name only, a flight target now, no = not known)."""
        now = time.time() if now is None else now
        res = results or {}
        self.cx.executemany("INSERT OR REPLACE INTO edsm_names(name, expires_at, asked_at, result) VALUES (?,?,?,?)",
                            [(n, now + float(ttl_s), now, res.get(n)) for n in names if n])
        self.cx.commit()

    def valid_shells(self, service: str, now: Optional[float] = None
                     ) -> List[Tuple[float, float, float, float, float]]:
        """Regions (cx, cy, cz, r_min, r_max) the service delivered and that
        are still valid."""
        now = time.time() if now is None else now
        return [(r[0], r[1], r[2], r[3], r[4]) for r in self.cx.execute(
            "SELECT cx, cy, cz, r_min, r_max FROM fetched_shells"
            " WHERE service=? AND expires_at>?", (service, now))]

    def prune_shells(self, keep_days: int = 60) -> int:
        """Forget shells that expired more than keep_days ago."""
        n = self.cx.execute("DELETE FROM fetched_shells WHERE expires_at<?",
                            (time.time() - keep_days * 86400.0,)).rowcount
        self.cx.commit()
        return n

    # ---------------------------------------------------------------- sectors
    def _load_sectors(self) -> None:
        for r in self.cx.execute("SELECT name, sx, sy, sz FROM sectors"):
            self.sectors.load_dict({r["name"]: (r["sx"], r["sy"], r["sz"])})

    def learn_sector(self, name: str, id64: Optional[int] = None,
                     coords: Optional[Sequence[float]] = None) -> None:
        """Teach the sector registry where a named system's sector lies, from
        its id64 or its coordinates; a newly placed sector is stored."""
        p = parse_name(name)
        if p is None:
            return
        before = self.sectors.index_of(p.sector)
        ok = False
        if id64:
            ok = self.sectors.learn_from_id64(name, id64)
        if not ok and coords and coords[0] is not None:
            ok = self.sectors.learn_from_coords(name, *coords)
        idx = self.sectors.index_of(p.sector)
        if idx and idx != before:
            self.cx.execute("INSERT OR REPLACE INTO sectors(name,sx,sy,sz) VALUES (?,?,?,?)",
                            (p.sector, int(idx[0]), int(idx[1]), int(idx[2])))

    def name_from_id64(self, id64: int) -> Optional[str]:
        """Rebuild the procgen name from an id64 alone - only when the boxel
        can carry one name. Inside a hand-authored sector the name is that
        sector's; where the sector's surface cuts the boxel the id64 cannot
        tell which name the star has, so None (4.10; before, the procedural
        name was invented there)."""
        try:
            d = decode_id64(id64)
            per = 128 >> d["mc"]
            g = tuple(s * per + b for s, b in zip(d["sector_idx"], d["boxel"]))
            labels = boxel_labels(g, d["mc"], self.sectors.resolve)
            if len(labels) != 1:
                return None
            sect, bx = labels[0]
            return make_name(sect, d["mc"], bx, d["n2"])
        except Exception:
            return None

    # ---------------------------------------------------------------- systems
    def upsert(self, name: Optional[str], x: Optional[float] = None,
               y: Optional[float] = None, z: Optional[float] = None,
               id64: Optional[int] = None, quality: int = Q_EXTERNAL,
               source: str = "?", star_class: Optional[str] = None,
               visited: Optional[bool] = None, commit: bool = True) -> bool:
        """Insert or improve. Downgrades are discarded."""
        if not name and id64:
            name = self.name_from_id64(id64)
        name = (name or "").strip()
        if not name:
            return False

        if x is None and id64:
            try:
                d = decode_id64(id64)
                x, y, z = d["center"]
                quality = min(quality, Q_ESTIMATE) if quality > Q_CONFIRMED else quality
            except Exception:
                pass

        row = self.cx.execute("SELECT * FROM systems WHERE name=?", (name,)).fetchone()
        now = _now()
        changed = False

        if row is None:
            self.cx.execute(
                "INSERT INTO systems(name,id64,x,y,z,quality,source,sources,"
                "star_class,visited,visited_ts,first_seen,updated) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (name, id64, x, y, z, quality, source, source, star_class,
                 1 if visited else 0, now if visited else None, now, now))
            changed = True
        else:
            sets: List[str] = []
            args: List[object] = []
            if id64 and not row["id64"]:
                sets.append("id64=?")
                args.append(id64)
            if x is not None and quality >= (row["quality"] or 0):
                if (row["x"] is None or quality > (row["quality"] or 0)
                        or abs((row["x"] or 0) - x) > 1e-6):
                    sets += ["x=?", "y=?", "z=?", "quality=?", "source=?"]
                    args += [x, y, z, quality, source]
            if star_class and not row["star_class"]:
                sets.append("star_class=?")
                args.append(star_class)
            if visited and not row["visited"]:
                sets += ["visited=1", "visited_ts=?"]
                args.append(now)
            have = set((row["sources"] or "").split(",")) - {""}
            if source and source not in have:
                have.add(source)
                sets.append("sources=?")
                args.append(",".join(sorted(have)))
            if sets:
                sets.append("updated=?")
                args += [now, name]
                self.cx.execute("UPDATE systems SET %s WHERE name=?" % ",".join(sets), args)
                changed = True

        self.cx.execute("DELETE FROM absent WHERE name=?", (name,))
        self.learn_sector(name, id64=id64, coords=(x, y, z) if x is not None else None)
        self._touch_boxel(name)
        if commit:
            self.cx.commit()
        return changed

    def mark_inhabited(self, name: Optional[str], id64: Optional[int]) -> int:
        """I1: population, factions or a station seen in the journal - the
        system is known to every database without asking. Stored as the
        pseudo source 'inhabited' (no schema change). 1 when newly marked."""
        if not name and not id64:
            return 0
        if name:
            self.upsert(name, id64=id64, quality=Q_ESTIMATE, source="journal")
        row = (self.system_by_id64(id64) if id64 else None) or (
            self.system(name) if name else None)
        if row is None:
            return 0
        have = set((row["sources"] or "").split(",")) - {""}
        if INHABITED in have:
            return 0
        have.add(INHABITED)
        self.cx.execute("UPDATE systems SET sources=?, updated=? WHERE name=?",
                        (",".join(sorted(have)), _now(), row["name"]))
        self.cx.commit()
        return 1

    def system_by_id64(self, id64: int) -> Optional[sqlite3.Row]:
        """The systems row with this id64, or None."""
        return self.cx.execute("SELECT * FROM systems WHERE id64=?", (id64,)).fetchone()

    def system(self, name: str) -> Optional[sqlite3.Row]:
        """The systems row with this exact name, or None."""
        return self.cx.execute("SELECT * FROM systems WHERE name=?", (name,)).fetchone()

    def known_of(self, names: Sequence[str], ids: Sequence[int]) -> Tuple[Set[str], Set[int]]:
        """PB2 (5.6.0): which of these names and which of these id64s are
        stored - a few bundled reads instead of two per name."""
        out: List[Set[Any]] = []
        for col, vals in (("name", names), ("id64", ids)):
            got: Set[Any] = set()
            for i in range(0, len(vals), KNOWN_CHUNK):
                part = list(vals[i:i + KNOWN_CHUNK])
                got.update(r[0] for r in self.cx.execute(
                    "SELECT %s FROM systems WHERE %s IN (%s)" % (col, col, ",".join("?" * len(part))), part))
            out.append(got)
        return out[0], out[1]

    def sphere(self, center: Sequence[float], radius: float,
               min_quality: int = 0) -> List[sqlite3.Row]:
        """Systems with coordinates inside the sphere, of at least min_quality;
        visited and FSS state are the main commander's (the survey plans for
        them)."""
        cx0, cy0, cz0 = center
        rows = self.cx.execute(
            "SELECT * FROM systems WHERE quality>=? AND x BETWEEN ? AND ? "
            "AND y BETWEEN ? AND ? AND z BETWEEN ? AND ?",
            (min_quality, cx0 - radius, cx0 + radius, cy0 - radius,
             cy0 + radius, cz0 - radius, cz0 + radius)).fetchall()
        r2 = radius * radius
        out = [r for r in rows if r["x"] is not None
               and (r["x"] - cx0) ** 2 + (r["y"] - cy0) ** 2 + (r["z"] - cz0) ** 2 <= r2]
        fid = self.view_fid(PLAN)
        if fid and out:
            # C1: the survey plans for the main commander - "visited" and
            # "FSS complete" are theirs, the systems themselves are shared
            mine = self.visited_by(fid)
            own = []
            for r in out:
                d = dict(r)
                m = mine.get(r["id64"]) if r["id64"] else None
                d["visited"] = 1 if m is not None and m["visited_ts"] else 0
                d["visited_ts"] = m["visited_ts"] if m is not None else None
                d["fss_complete"] = m["fss_complete"] if m is not None else 0
                own.append(d)
            out = own
        return out

    # ------------------------------------------------------------ negative cache
    def known_elsewhere(self, name: str) -> Optional[str]:
        """F2: the sources that report this name (EDSM, Spansh, EDDiscovery,
        the journal), or None - a name the galaxy map then cannot find is a
        map bug in that region, not a missing system."""
        r = self.cx.execute("SELECT sources, source FROM systems WHERE name=? COLLATE NOCASE",
                            (name.strip(),)).fetchone()
        if r is None:
            return None
        src = (r["sources"] or r["source"] or "").strip(", ")
        return src or None

    def mark_phantom(self, name: str, sources: str) -> None:
        """F2: the galaxy map did not find a name a database knows - kept as a
        phantom (the map's fault, as in the permit-bugged regions where NEXT
        HOP helps): it closes nothing and the name is not ruled out."""
        name = name.strip()
        p = parse_name(name)
        self.cx.execute("INSERT OR REPLACE INTO absent(name,boxel,n2,ts,game_version,reason) VALUES (?,?,?,?,?,?)",
                        (name, p.boxel_key if p else None, p.n2 if p else None, _now(),
                         self.get_meta("game_version"), "phantom"))
        self.cx.commit()

    def phantoms(self) -> List[Dict[str, Any]]:
        """F2: names the galaxy map missed although a database knows them."""
        return [dict(r) for r in self.cx.execute(
            "SELECT name, ts, game_version FROM absent WHERE reason='phantom' ORDER BY ts DESC")]

    def expire_absent(self, now: Optional[float] = None) -> int:
        """F2: a "not there" holds for one game version and ABSENT_DAYS - after
        a patch or that long the name is asked again: the entry goes, and a
        boxel it closed opens again. Returns the entries that went."""
        now = time.time() if now is None else now
        version = self.get_meta("game_version")
        gone = 0
        for r in self.cx.execute("SELECT name, boxel, n2, ts, game_version FROM absent "
                                 "WHERE reason IS NULL OR reason IN ('map','panel')").fetchall():
            try:
                age = now - calendar.timegm(time.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ"))
            except (TypeError, ValueError):
                age = 0.0
            patched = bool(version and r["game_version"] and r["game_version"] != version)
            if not (patched or age > ABSENT_DAYS * 86400):
                continue
            self.cx.execute("DELETE FROM absent WHERE name=?", (r["name"],))
            if r["boxel"] is not None and r["n2"] is not None:
                self.cx.execute("UPDATE boxels SET n2_end=NULL, complete=0, updated=? WHERE key=? AND n2_end=?",
                                (_now(), r["boxel"], r["n2"]))
            gone += 1
        if gone:
            self.cx.commit()
        return gone

    def mark_absent(self, name: str, reason: str = "map") -> bool:
        """The galaxy map does not know this name (reason 'map'), or a full
        NAV panel sweep did not list it (WF2: 'panel'). True when that closes
        the boxel there (n2 runs on from 0, so nothing above it exists).

        Below the highest system known in the boxel it closes nothing: that
        slot exists under another name (a catalogue star such as "HIP 33254"
        fills "Synuefe RH-U c19-0"), only this one name is ruled out."""
        name = name.strip()
        p = parse_name(name)
        self.cx.execute(
            "INSERT OR REPLACE INTO absent(name,boxel,n2,ts,game_version,reason) VALUES (?,?,?,?,?,?)",
            (name, p.boxel_key if p else None, p.n2 if p else None, _now(), self.get_meta("game_version"), reason))
        closes = False
        if p:
            top = self.boxel_known_max(p.boxel_key)
            closes = top is None or p.n2 > top
            if closes:
                self._touch_boxel(name, n2_end=p.n2)
        self.cx.commit()
        return closes

    def unmark_absent(self, name: str) -> None:
        """Take a name off the absent list (it was found after all)."""
        self.cx.execute("DELETE FROM absent WHERE name=?", (name.strip(),))
        self.cx.commit()

    def absent_set(self) -> Set[str]:
        """Every name the galaxy map said does not exist (F2: phantoms - names
        a database knows - are not ruled out)."""
        return {r[0] for r in self.cx.execute(
            "SELECT name FROM absent WHERE reason IS NULL OR reason IN ('map','panel')")}

    def probe_outcomes(self) -> Dict[int, List[int]]:
        """FX4: the galaxy map's own verdicts per mass code, [hits, n]:
        hits are procgen systems it confirmed (target selected, quality
        confirmed, no database source), misses the names it ruled out
        (absent). A probe later flown to counts no more (its quality rose) -
        a bias towards misses, the same for every mass code."""
        out: Dict[int, List[int]] = {}
        for (name,) in self.cx.execute("SELECT name FROM absent"):
            p = parse_name(name)
            if p is not None:
                out.setdefault(p.mc, [0, 0])[1] += 1
        ext = set(self.EXTERNAL_SOURCES) | {"external"}
        for name, src in self.cx.execute("SELECT name, sources FROM systems WHERE quality=?", (Q_CONFIRMED,)):
            p = parse_name(name)
            if p is None or {v for v in (src or "").split(",") if v} & ext:
                continue
            c = out.setdefault(p.mc, [0, 0])
            c[0] += 1
            c[1] += 1
        return out

    # ------------------------------------------------------------------ boxel
    def _touch_boxel(self, name: str, n2_end: Optional[int] = None) -> None:
        p = parse_name(name)
        if p is None:
            return
        row = self.cx.execute("SELECT n2_max,n2_end FROM boxels WHERE key=?",
                              (p.boxel_key,)).fetchone()
        n2_max = row["n2_max"] if row and row["n2_max"] is not None else -1
        if n2_end is None:
            n2_max = max(n2_max, p.n2)
        end = row["n2_end"] if row else None
        if n2_end is not None and (end is None or n2_end < end):
            end = n2_end
        complete = 1 if (end is not None and n2_max >= end - 1) else 0
        self.cx.execute(
            "INSERT OR REPLACE INTO boxels(key,sector,mc,n2_max,n2_end,complete,updated)"
            " VALUES (?,?,?,?,?,?,?)",
            (p.boxel_key, p.sector, p.mc, n2_max, end, complete, _now()))

    def boxel_gidx(self, boxel_key: str) -> Optional[Tuple[int, Tuple[int, int, int]]]:
        """(mass code, global index) of the physical boxel behind a label -
        from a system of it with an id64 or a position, else computed for a
        procedural sector. None when nothing tells."""
        pk = parse_boxel_key(boxel_key)
        if pk is None:
            return None
        for r in self.cx.execute("SELECT name, id64, x, y, z FROM systems WHERE name LIKE ?",
                                 (boxel_key + "%",)):
            p = parse_name(r["name"])
            if p is None or p.boxel_key != boxel_key:
                continue
            if r["id64"]:
                mc, g, _n2 = id64_slot(int(r["id64"]))
                if mc == pk.mc:
                    return mc, g
            if r["x"] is not None:
                return pk.mc, boxel_index_of_coords(r["x"], r["y"], r["z"], pk.mc)
        si = computed_sector_index(pk.sector)
        if si is None:
            return None
        per = 128 >> pk.mc
        return pk.mc, tuple(s * per + b for s, b in zip(si, pk.boxel))  # type: ignore[return-value]

    def slot_n2(self, mc: int, gidx: Sequence[int]) -> Set[int]:
        """Every n2 some system with an id64 fills in one physical boxel -
        whatever its name (catalogue stars included)."""
        low = id64_of_slot(mc, gidx, 0)
        shift = 44 - 3 * mc
        mask = (1 << shift) - 1
        out: Set[int] = set()
        for (i,) in self.cx.execute(
                "SELECT id64 FROM systems WHERE id64 IS NOT NULL AND (id64 & ?) = ?",
                (mask, low)):
            out.add((int(i) >> shift) & ((1 << (11 + 3 * mc)) - 1))
        return out

    def slot_map(self) -> Dict[Tuple[int, Tuple[int, int, int]], Set[int]]:
        """(mass code, global boxel index) -> filled n2, from every id64.
        Called once per plan run."""
        out: Dict[Tuple[int, Tuple[int, int, int]], Set[int]] = {}
        for (i,) in self.cx.execute("SELECT id64 FROM systems WHERE id64 IS NOT NULL"):
            try:
                mc, g, n2 = id64_slot(int(i))
            except (TypeError, ValueError):
                continue
            out.setdefault((mc, g), set()).add(n2)
        return out

    def known_n2(self, boxel_key: str) -> Set[int]:
        """Every n2 known for one boxel: by name, and (4.10) every slot a
        system with an id64 fills there under any name."""
        out: Set[int] = set()
        # "XV-C d" (n1 = 0) holds "XV-C d0", "XV-C d1" ...; "VA-I b2" holds
        # "VA-I b2-0" ... - one LIKE covers both, the parse below filters.
        for (nm,) in self.cx.execute("SELECT name FROM systems WHERE name LIKE ?",
                                     (boxel_key + "%",)):
            p = parse_name(nm)
            if p and p.boxel_key == boxel_key:
                out.add(p.n2)
        where = self.boxel_gidx(boxel_key)
        if where is not None:
            out |= self.slot_n2(*where)
        return out

    def boxel_known_max(self, boxel_key: str) -> Optional[int]:
        """The highest n2 known to exist in a boxel, or None."""
        known = self.known_n2(boxel_key)
        return max(known) if known else None

    def close_boxel(self, boxel_key: str, last: Optional[int] = None) -> Optional[int]:
        """
        Declare a boxel finished after seeing its full list in the galaxy map.

        last is the highest number the galaxy map listed (4.10: "list ends
        at"). Every slot up to it exists - a number missing from the list is
        a catalogue star - so the end is last + 1 and the numbers up to it
        nobody knows yet become certain gaps. A last below a known system is
        refused (None): the list was cut off or it is the wrong boxel.
        Without last, the end is just above the highest known n2. Returns
        the end.
        """
        known = self.known_n2(boxel_key)
        top = max(known) if known else -1
        if last is not None:
            if last < top:
                return None
            top = last
        end = top + 1
        row = self.cx.execute("SELECT sector, mc FROM boxels WHERE key=?",
                              (boxel_key,)).fetchone()
        sector = row["sector"] if row else None
        mc = row["mc"] if row else None
        if sector is None:
            p = parse_boxel_key(boxel_key)
            if p:
                sector, mc = p.sector, p.mc
        self.cx.execute(
            "INSERT OR REPLACE INTO boxels(key,sector,mc,n2_max,n2_end,complete,"
            "updated) VALUES (?,?,?,?,?,1,?)",
            (boxel_key, sector, mc, top, end, _now()))
        self.cx.commit()
        return end

    def boxel_end(self, key: str) -> Optional[int]:
        """The end of a boxel's list (n2_end, from 'list ends at'), or None."""
        r = self.cx.execute("SELECT n2_end FROM boxels WHERE key=?", (key,)).fetchone()
        return r["n2_end"] if r else None

    def mc_heights(self, mc: int) -> List[float]:
        """S1+ (5.6.0): the y of every known system of mass code `mc` (by its
        name) - the planner learns from them where that mass code occurs."""
        out = []
        for nm, y in self.cx.execute("SELECT name, y FROM systems WHERE y IS NOT NULL"):
            p = parse_name(nm)
            if p is not None and p.mc == mc:
                out.append(float(y))
        return out

    def boxel_n2_map(self) -> Dict[str, Set[int]]:
        """boxel_key -> set of known n2 values. Called once per plan run."""
        out: Dict[str, Set[int]] = {}
        for (nm,) in self.cx.execute("SELECT name FROM systems"):
            p = parse_name(nm)
            if p:
                out.setdefault(p.boxel_key, set()).add(p.n2)
        return out

    # ------------------------------------------------------------- scan state
    def _body_upsert(self, sys_id64: int, body_id: int, commit: bool = True,
                     **fields) -> None:
        if sys_id64 is None or body_id is None:
            return
        row = self.cx.execute(
            "SELECT 1 FROM bodies WHERE sys_id64=? AND body_id=?",
            (sys_id64, body_id)).fetchone()
        if row is None:
            self.cx.execute("INSERT INTO bodies(sys_id64,body_id,updated) VALUES (?,?,?)",
                            (sys_id64, body_id, _now()))
        if fields:
            cols, args = [], []
            for k, v in fields.items():
                if v is None:
                    continue
                cols.append("%s=?" % k)
                args.append(v)
            if cols:
                cols.append("updated=?")
                args.append(_now())
                args += [sys_id64, body_id]
                self.cx.execute("UPDATE bodies SET %s WHERE sys_id64=? AND body_id=?"
                                % ",".join(cols), args)
        if commit:
            self.cx.commit()

    def _link_parents(self, sys_id64: int, parents) -> None:
        """
        Give barycentres their parent, from a body's Parents chain.

        ScanBaryCentre carries orbital elements but no Parents, so a
        barycentre never learnt what it orbits and was placed around the
        system origin. Binary moons (two moons around a common barycentre
        that orbits a planet) then appeared thousands of LS away from their
        planet. The chain of any body below the barycentre names each link:
        [{"Null": 35}, {"Planet": 30}, {"Null": 29}, {"Star": 0}] means
        barycentre 35 orbits planet 30, barycentre 29 orbits star 0.
        """
        chain = [list(p.items())[0] for p in (parents or [])
                 if isinstance(p, dict) and p]
        for (kind, node), (_k, up) in zip(chain, chain[1:]):
            if kind != "Null":
                continue                # real bodies get theirs from their own Scan
            row = self.cx.execute("SELECT parent_id FROM bodies WHERE sys_id64=? "
                                  "AND body_id=?", (sys_id64, node)).fetchone()
            if row is None:
                # barycentre not scanned (yet): placeholder, orbit unknown -
                # it then sits on its parent, which is far better than the origin
                self.cx.execute("INSERT INTO bodies(sys_id64,body_id,kind,parent_id,"
                                "updated) VALUES (?,?,?,?,?)",
                                (sys_id64, node, "BaryCentre", up, _now()))
            elif row["parent_id"] is None:
                self.cx.execute("UPDATE bodies SET parent_id=? WHERE sys_id64=? AND "
                                "body_id=?", (up, sys_id64, node))

    def system_progress(self, id64: Optional[int], fid: Optional[str] = PLAN
                        ) -> Dict[str, object]:
        """What is still outstanding in this system - for the main commander
        (default), the current one (CURRENT), a given FID or anyone (None)."""
        empty = {"body_count": None, "scanned": 0, "mapped": 0, "fss_complete": False,
                 "dss_open": [], "bio_open": [], "bio_signals_open": 0,
                 "new_discoveries": 0, "valuable": []}
        if not id64:
            return empty
        fid = self.view_fid(fid)
        s = self.system_by_id64(id64)
        rows = self.bodies_for(id64, fid)
        if fid:
            own = self.cmdr_system(fid, id64)
            s = dict(s) if s is not None else None
            if s is not None:
                s["fss_complete"] = own["fss_complete"] if own else 0
        # the game's BodyCount holds stars and planets only: belt clusters
        # and barycentres are scanned too, but must not fill the count up
        scanned = sum(1 for r in rows if r["scanned"] and _in_body_count(r))
        mapped = sum(1 for r in rows if r["mapped"])
        dss_open, bio_open, valuable = [], [], []
        bio_signals_open = 0
        seen = self.codex_species(id64)
        for r in rows:
            worth = (r["sig_bio"] or 0) > 0 or (r["planet_class"] in VALUABLE_CLASSES) \
                or (r["terraform"] or "") == "Terraformable"
            if r["kind"] == "Planet" and worth and not r["mapped"]:
                dss_open.append(r["name"] or "Body %d" % r["body_id"])
            # M1: open = signals minus species analysed - a body with three
            # signals and one species done is still open. 4.11.1 (biosig):
            # Brain Trees report one signal for several species; each one
            # the codex saw and that is not analysed counts as open
            left = self._bio_left(r, seen.get(r["body_id"], ()))
            if left > 0:
                bio_open.append(r["name"] or "Body %d" % r["body_id"])
                bio_signals_open += left
            if r["planet_class"] in VALUABLE_CLASSES or (r["terraform"] or "") == "Terraformable":
                valuable.append((r["name"], r["planet_class"], r["terraform"]))
        return {
            "body_count": s["body_count"] if s else None,
            "scanned": scanned,
            "mapped": mapped,
            "fss_complete": bool(s["fss_complete"]) if s else False,
            "dss_open": dss_open,
            "bio_open": bio_open,
            "bio_signals_open": bio_signals_open,
            "new_discoveries": sum(1 for r in rows if r["was_discovered"] == 0),
            "valuable": valuable,
        }

    def unfinished_systems(self, center: Sequence[float], radius: float
                           ) -> List[Dict[str, object]]:
        """Visited systems inside the sphere that still have work outstanding
        (for the main commander, as the whole survey plan)."""
        out = []
        for r in self.sphere(center, radius):
            if not r["visited"] or not r["id64"]:
                continue
            p = self.system_progress(r["id64"], PLAN)
            need_fss = (p["body_count"] is not None
                        and p["scanned"] < p["body_count"] and not p["fss_complete"])
            if need_fss or p["dss_open"] or p["bio_open"]:
                dist = math.dist((r["x"], r["y"], r["z"]), tuple(center))
                out.append({"name": r["name"], "id64": r["id64"], "dist": dist,
                            "fss": (p["scanned"], p["body_count"]),
                            "dss": p["dss_open"], "bio": p["bio_open"]})
        out.sort(key=lambda d: d["dist"])
        return out

    # ------------------------------------------------- commanders (C1, 4.8)
    def cmdr_ready(self) -> bool:
        """Has the per-commander history been filled (one journal replay)?"""
        return bool(self.get_meta(CMDR_READY))

    def view_fid(self, fid: Optional[str]) -> Optional[str]:
        """Resolve PLAN / CURRENT to a FID; None = the shared view (anyone),
        also while the per-commander history is not filled yet."""
        if fid == PLAN:
            fid = self.plan_fid or self.fid
        elif fid == CURRENT:
            fid = self.fid
        if not fid or not self.cmdr_ready():
            return None
        return str(fid)

    def set_commander(self, fid: Optional[str], name: Optional[str] = None,
                      ts: Optional[str] = None) -> bool:
        """The commander whose events follow. True when it changed."""
        if not fid:
            return False
        fid = str(fid)
        changed = fid != self.fid
        self.fid = fid
        if name:
            self.fid_name = name
        elif changed:
            self.fid_name = None
        if self._cmdr_written != (fid, name) or ts:
            stamp = ts or _now()
            self.cx.execute(
                "INSERT INTO commanders(fid,name,first_seen,last_seen) VALUES (?,?,?,?) "
                "ON CONFLICT(fid) DO UPDATE SET name=COALESCE(excluded.name,name), "
                "first_seen=MIN(first_seen,excluded.first_seen), "
                "last_seen=MAX(last_seen,excluded.last_seen)",
                (fid, name, stamp, stamp))
            self.cx.commit()
            self._cmdr_written = (fid, name)
        return changed

    def _cmdr_event(self, ev: str, entry: dict) -> None:
        """Commander / LoadGame name the FID; carrier events mark an owner."""
        if ev in ("Commander", "LoadGame") and entry.get("FID"):
            self.set_commander(entry["FID"], entry.get("Name") or entry.get("Commander"),
                               entry.get("timestamp"))
            if ev == "LoadGame" and entry.get("timestamp"):
                self.cx.execute("INSERT OR IGNORE INTO cmdr_logins(fid,ts) VALUES (?,?)",
                                (self.fid, entry["timestamp"]))
        elif self.fid and (ev == "CarrierStats" or ev == "CarrierLocation") and \
                entry.get("CarrierType", "FleetCarrier") == "FleetCarrier":
            self.cx.execute("UPDATE commanders SET carrier=1 WHERE fid=? AND carrier=0",
                            (self.fid,))

    def _cmdr_system(self, a: Optional[int], ts: Optional[str] = None,
                     fss: bool = False) -> None:
        if not self.fid or not a:
            return
        self.cx.execute("INSERT OR IGNORE INTO cmdr_systems(fid,sys_id64) VALUES (?,?)",
                        (self.fid, a))
        if fss:
            self.cx.execute("UPDATE cmdr_systems SET fss_complete=1 WHERE fid=? AND sys_id64=?",
                            (self.fid, a))
        else:
            # the FIRST arrival, also when a replay brings an older one after
            # a live one (LM1 judges loss marks by it)
            t = ts or _now()
            self.cx.execute("UPDATE cmdr_systems SET visited_ts=CASE WHEN visited_ts IS NULL "
                            "OR visited_ts > ? THEN ? ELSE visited_ts END "
                            "WHERE fid=? AND sys_id64=?", (t, t, self.fid, a))

    def _cmdr_body(self, a: Optional[int], bid: Optional[int], **cols) -> None:
        """This commander's exploration of a body. was_* keep the lowest value
        seen: once your scan saw 'undiscovered', it stays your discovery."""
        if not self.fid or a is None or bid is None:
            return
        self.cx.execute("INSERT OR IGNORE INTO cmdr_bodies(fid,sys_id64,body_id) "
                        "VALUES (?,?,?)", (self.fid, a, bid))
        sets, args = [], []
        for k, v in cols.items():
            if v is None:
                continue
            if k.startswith("was_"):
                sets.append("%s=MIN(COALESCE(%s,?),?)" % (k, k))
                args += [v, v]
            else:
                sets.append("%s=?" % k)
                args.append(v)
        if sets:
            self.cx.execute("UPDATE cmdr_bodies SET %s WHERE fid=? AND sys_id64=? AND body_id=?"
                            % ",".join(sets), args + [self.fid, a, bid])

    def _cmdr_species(self, a: int, bid: int, entry: dict, sp: Optional[str]) -> None:
        """Bio done per commander: the species this commander analysed."""
        if not self.fid or not sp:
            return
        cur = self.cx.execute("SELECT bio_species FROM cmdr_bodies WHERE fid=? AND "
                              "sys_id64=? AND body_id=?", (self.fid, a, bid)).fetchone()
        try:
            species = json.loads(cur["bio_species"]) if cur and cur["bio_species"] else []
        except ValueError:
            species = []
        if sp not in [s.get("species") for s in species]:
            species.append({"species": sp,
                            "genus": entry.get("Genus_Localised") or entry.get("Genus"),
                            "variant": entry.get("Variant_Localised") or entry.get("Variant"),
                            "ts": entry.get("timestamp")})
        self._cmdr_body(a, bid, organics=len(species), bio_species=json.dumps(species))
        self.cx.commit()

    # ------------------------------------------------- lost with the ship
    def _lost_list(self, raw: Optional[str]) -> List[str]:
        try:
            return list(json.loads(raw)) if raw else []
        except ValueError:
            return []

    def _done_again(self, a: int, bid: int, what: str) -> None:
        """A lost scan / map / species redone - its loss mark goes."""
        r = self.cx.execute("SELECT lost_what FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND "
                            "body_id=?", (self.fid, a, bid)).fetchone()
        if r is None or not r["lost_what"]:
            return
        left = [w for w in self._lost_list(r["lost_what"]) if w != what]
        self.cx.execute("UPDATE cmdr_bodies SET lost_what=?, lost_ts=CASE WHEN ? THEN lost_ts END "
                        "WHERE fid=? AND sys_id64=? AND body_id=?",
                        (json.dumps(left) if left else None, 1 if left else 0, self.fid, a, bid))

    def _cmdr_carried(self, ev: str, entry: dict) -> None:
        """
        What this commander carries unsold - and what a destroyed ship takes
        with it. Scans, maps and analysed species are "open" until sold
        (Sell(Multi)ExplorationData by system, SellOrganicData by species).
        Died: every open scan / map / species is undone for this commander
        (the route plans the body again, bio counts as open again) and marked
        lost (lost_what, lost_ts) until it is redone. Knowledge about the
        body stays.
        """
        a, ts = entry.get("SystemAddress"), entry.get("timestamp")
        self.apply_sold_marks(ts)                      # SM1: a sale the game did not log
        if ev == "Scan" and a and entry.get("BodyID") is not None and entry.get("ScanType") != "NavBeaconDetail":
            self._carry_scan(ev, entry, a, ts)
        elif ev == "SAAScanComplete" and a and entry.get("BodyID") is not None:
            self._carry_map(ev, entry, a, ts)
        elif ev == "ScanOrganic" and entry.get("ScanType") == "Analyse" and a and entry.get("Body") is not None:
            if not self._carry_bio(ev, entry, a, ts):
                return
        elif ev in ("SellExplorationData", "MultiSellExplorationData"):
            self._carry_sold_data(ev, entry, a, ts)
        elif ev == "SellOrganicData":
            self._carry_sold_bio(ev, entry, a, ts)
        elif ev == "Died":
            self._carry_died(ev, entry, a, ts)
        self.cx.commit()

    def apply_sold_marks(self, ts: Any = None) -> int:
        """
        SM1 (5.0): the game logged no sale, so the commander marked their
        data as sold in the FIS. Once the events (a journal timestamp) or the
        clock (ts None) are past a mark, every open scan and map (part
        "explo") or analysed species ("bio") of this commander counts as
        sold. Each mark is applied once (meta sold_mark:<fid>:<part>), so a
        later start or replay does not take newer data with it. Returns how
        many parts were applied.
        """
        if not self.fid or self.sold_marks is None:
            return 0
        try:
            marks = self.sold_marks(self.fid) or {}
        except Exception:
            logger.debug("sold marks unreadable", exc_info=True)
            return 0
        at = _epoch(ts) if isinstance(ts, str) else (time.time() if ts is None else float(ts))
        n = 0
        for part, mark in marks.items():
            key = "sold_mark:%s:%s" % (self.fid, part)
            done = self.get_meta(key)
            if at is None or at <= mark or part not in _SOLD_SQL or (done and float(done) >= mark):
                continue
            self.cx.execute(_SOLD_SQL[part], (self.fid,))
            self.set_meta(key, repr(float(mark)))       # commits
            n += 1
        return n

    def _carry_scan(self, ev: str, entry: dict, a: Any, ts: Any) -> None:
        """A scan is open (unsold) until the system's data is sold."""
        bid = entry["BodyID"]
        self._cmdr_body(a, bid)
        self.cx.execute("UPDATE cmdr_bodies SET scan_open=1, " + _OPEN_TS + " WHERE fid=? AND sys_id64=? AND "
                        "body_id=? AND scan_sold=0", (ts, ts, self.fid, a, bid))
        self._done_again(a, bid, "scan")

    def _carry_map(self, ev: str, entry: dict, a: Any, ts: Any) -> None:
        """A map is open (unsold) until the system's data is sold."""
        bid = entry["BodyID"]
        self._cmdr_body(a, bid)
        self.cx.execute("UPDATE cmdr_bodies SET map_open=1, " + _OPEN_TS + " WHERE fid=? AND sys_id64=? AND "
                        "body_id=? AND map_sold=0", (ts, ts, self.fid, a, bid))
        self._done_again(a, bid, "map")

    def _carry_bio(self, ev: str, entry: dict, a: Any, ts: Any) -> bool:
        """An analysed species is open (unsold) until it is sold. False: no species named."""
        sp = entry.get("Species_Localised") or entry.get("Species")
        bid = entry["Body"]
        if not sp:
            return False
        self._cmdr_body(a, bid)
        r = self.cx.execute("SELECT bio_open FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND "
                            "body_id=?", (self.fid, a, bid)).fetchone()
        open_ = self._lost_list(r["bio_open"] if r else None)
        if sp not in open_:
            open_.append(sp)
        self.cx.execute("UPDATE cmdr_bodies SET bio_open=?, " + _OPEN_TS + " WHERE fid=? AND sys_id64=? AND "
                        "body_id=?", (json.dumps(open_), ts, ts, self.fid, a, bid))
        self._done_again(a, bid, "bio:" + sp)
        return True

    def _carry_sold_data(self, ev: str, entry: dict, a: Any, ts: Any) -> None:
        """Exploration data sold: the scans and maps of these systems are no longer at risk."""
        names = [d.get("SystemName") for d in entry.get("Discovered") or []] \
            or list(entry.get("Systems") or [])
        for nm in names:
            row = self.system(nm) if nm else None
            if row is None or not row["id64"]:
                continue
            self.cx.execute("UPDATE cmdr_bodies SET scan_sold=MAX(scan_sold,scan_open), "
                            "map_sold=MAX(map_sold,map_open), scan_open=0, map_open=0 "
                            "WHERE fid=? AND sys_id64=?", (self.fid, row["id64"]))

    def _carry_sold_bio(self, ev: str, entry: dict, a: Any, ts: Any) -> None:
        """Organic data sold: those species are no longer at risk."""
        for b in entry.get("BioData") or []:
            sp = b.get("Species_Localised") or b.get("Species")
            if not sp:
                continue
            r = self.cx.execute("SELECT rowid, bio_open FROM cmdr_bodies WHERE fid=? AND "
                                "bio_open LIKE ? ORDER BY rowid LIMIT 1",
                                (self.fid, '%' + json.dumps(sp) + '%')).fetchone()
            if r is not None:
                left = [x for x in self._lost_list(r["bio_open"]) if x != sp]
                self.cx.execute("UPDATE cmdr_bodies SET bio_open=? WHERE rowid=?",
                                (json.dumps(left) if left else None, r["rowid"]))

    def _carry_died(self, ev: str, entry: dict, a: Any, ts: Any) -> None:
        """
        Died: every open scan, map and species of this commander is undone
        and marked lost - only what was open BEFORE the death (LD1, 5.0.1).

        "Replay journals" (the advice after a journal gap) replays the one
        real death of 11.07. again; up to 5.0.0 it reset everything open
        today, and the later events opened it again - except what the game
        had cut from its rewritten journal (22.11.: 74 bodies, 26 of them
        stayed "lost" after the sale). open_ts (the journal time of the
        newest open work) decides; a row from before 5.0.1 without it
        counts only for a death of the last LIVE_DIED_S.
        """
        live = ts is None or abs(time.time() - (_epoch(ts) or 0.0)) <= LIVE_DIED_S
        rows = self.cx.execute(
            "SELECT rowid, * FROM cmdr_bodies WHERE fid=? AND (scan_open=1 OR map_open=1 "
            "OR bio_open IS NOT NULL) AND (open_ts <= ? OR (open_ts IS NULL AND ?))",
            (self.fid, ts or "", 1 if live else 0)).fetchall()
        systems = set()
        for r in rows:
            lost = self._lost_list(r["lost_what"])
            sets = {"scan_open": 0, "map_open": 0, "bio_open": None, "lost_ts": ts}
            if r["scan_open"]:
                sets["scanned"] = 0
                lost.append("scan")
            if r["map_open"]:
                sets["mapped"] = 0
                lost.append("map")
            gone = self._lost_list(r["bio_open"])
            if gone:
                species = [x for x in self._lost_list(r["bio_species"])
                           if isinstance(x, dict) and x.get("species") not in gone]
                sets["bio_species"] = json.dumps(species) if species else None
                sets["organics"] = len(species)
                lost += ["bio:" + g for g in gone]
            if not (r["scan_open"] or r["map_open"] or gone):
                continue
            sets["lost_what"] = json.dumps(sorted(set(lost)))
            self.cx.execute("UPDATE cmdr_bodies SET %s WHERE rowid=?"
                            % ",".join("%s=?" % k for k in sets),
                            list(sets.values()) + [r["rowid"]])
            if r["scan_open"]:
                systems.add(r["sys_id64"])
        for sa in systems:
            self.cx.execute("UPDATE cmdr_systems SET fss_complete=0, lost_ts=? WHERE fid=? "
                            "AND sys_id64=?", (ts, self.fid, sa))
        # the route ticks of that work went down with it
        self._clear_lost_ticks(ts, " AND c.fid=? AND c.lost_ts=?", (self.fid, ts))
        if rows:
            logger.info("ship lost: %d bodies with unsold data reset for %s", len(rows), self.fid)

    def _clear_lost_ticks(self, before: Optional[str], where: str = "", args: Sequence[Any] = ()) -> int:
        """Route ticks set before a crash belong to work that is gone - the
        stops have to be flown again. Ticks made after it stay."""
        cur = self.cx.execute(
            "UPDATE bodies SET route_done=0, route_done_ts=NULL WHERE route_done=1 "
            "AND (route_done_ts IS NULL OR ? IS NULL OR route_done_ts < ?) AND EXISTS ("
            "SELECT 1 FROM cmdr_bodies c WHERE c.sys_id64=bodies.sys_id64 "
            "AND c.body_id=bodies.body_id AND c.lost_what IS NOT NULL%s)" % where,
            (before, before) + tuple(args))
        return cur.rowcount or 0

    def repair_false_losses(self, deaths: Optional[Set[Tuple[Any, str]]] = None,
                            minutes: Optional[Set[str]] = None) -> int:
        """
        LM1 (5.0.1): take back the loss marks no real death carries.

        A mark is valid only if a real Died made it and the lost work was
        open before that death. A mark is false when
          * the commander first arrived in its system after lost_ts - the
            work there only came after the death. 22.11.2026: "Replay
            journals" met the real death of 11.07. again, and up to 5.0.0 it
            took what was open that day, also what the game had cut from its
            rewritten journal (26 bodies stayed "lost" after the sale);
          * after a replay (deaths and minutes given): the replay read journal
            events of the minute of lost_ts but no Died of this commander at
            that time.
        The work counts as done again: sold when the system's data (scan,
        map) or organic data (bio) was sold since, otherwise carried open.
        Runs on every start and after every replay; returns how many bodies.
        """
        rows = self.cx.execute(
            "SELECT b.rowid, b.*, c.visited_ts AS first_ts FROM cmdr_bodies b "
            "LEFT JOIN cmdr_systems c ON c.fid=b.fid AND c.sys_id64=b.sys_id64 "
            "WHERE b.lost_what IS NOT NULL AND b.lost_ts IS NOT NULL").fetchall()
        touched = set()
        n = 0
        for r in rows:
            lts = r["lost_ts"]
            after = bool(r["first_ts"]) and r["first_ts"] > lts
            no_death = deaths is not None and minutes is not None and lts[:16] in minutes \
                and (r["fid"], lts) not in deaths
            if after or no_death:
                self._take_back_loss(r)
                touched.add((r["fid"], r["sys_id64"], lts))
                n += 1
        for fid, a, lts in touched:
            self._loss_system_back(fid, a, lts)
        if n:
            self.cx.commit()
            logger.info("false loss marks taken back: %d bodies in %d systems (no death carries them)",
                        n, len({(f, a) for f, a, _ in touched}))
        return n

    def _take_back_loss(self, r: sqlite3.Row) -> None:
        """LM1: a false loss mark goes; its scan / map / species count as done
        again - sold if a sale came since, else carried open."""
        what = self._lost_list(r["lost_what"])
        ref = max(r["first_ts"] or "", r["lost_ts"] or "")
        sys_sold = self.cx.execute(
            "SELECT 1 FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND rowid<>? AND "
            "(scan_sold=1 OR map_sold=1) LIMIT 1", (r["fid"], r["sys_id64"], r["rowid"])).fetchone() is not None
        sets: Dict[str, Any] = {"lost_what": None, "lost_ts": None}
        for w, done in (("scan", "scanned"), ("map", "mapped")):
            if w in what:
                sets[done] = 1
                sets[w + ("_sold" if sys_sold else "_open")] = 1
        bios = [w[4:] for w in what if w.startswith("bio:")]
        if bios:
            species = [x for x in self._lost_list(r["bio_species"]) if isinstance(x, dict)]
            have = {x.get("species") for x in species}
            species += [{"species": sp, "genus": None, "variant": None, "ts": ref} for sp in bios if sp not in have]
            sets["bio_species"], sets["organics"] = json.dumps(species), len(species)
            bio_sold = self.cx.execute("SELECT 1 FROM earnings WHERE kind='organic' AND ts>? LIMIT 1",
                                       (ref,)).fetchone() is not None
            if not bio_sold:
                open_ = self._lost_list(r["bio_open"])
                sets["bio_open"] = json.dumps(open_ + [sp for sp in bios if sp not in open_])
        if any(k.endswith("_open") for k in sets):
            sets["open_ts"] = max(r["open_ts"] or "", ref)
        self.cx.execute("UPDATE cmdr_bodies SET %s WHERE rowid=?" % ",".join("%s=?" % k for k in sets),
                        list(sets.values()) + [r["rowid"]])

    def _loss_system_back(self, fid: str, a: int, lts: str) -> None:
        """LM1: the system's own loss mark goes with its last false body mark;
        its FSS counts as complete again when every body is scanned."""
        if self.cx.execute("SELECT 1 FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND lost_what IS NOT NULL "
                           "LIMIT 1", (fid, a)).fetchone() is not None:
            return
        cnt = self.cx.execute("SELECT body_count FROM systems WHERE id64=?", (a,)).fetchone()
        done = self.cx.execute("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND scanned=1",
                               (fid, a)).fetchone()[0]
        fss = 1 if cnt is not None and cnt[0] and done >= cnt[0] else 0
        self.cx.execute("UPDATE cmdr_systems SET lost_ts=NULL, fss_complete=MAX(fss_complete,?) "
                        "WHERE fid=? AND sys_id64=? AND lost_ts=?", (fss, fid, a, lts))

    def repair_lost_ticks(self) -> int:
        """One-time: ticks older than the loss of their body (4.8 installs
        whose crash was marked before ticks were cleared with it)."""
        n = 0
        for r in self.cx.execute("SELECT DISTINCT fid, lost_ts FROM cmdr_bodies "
                                 "WHERE lost_what IS NOT NULL").fetchall():
            n += self._clear_lost_ticks(r["lost_ts"], " AND c.fid=? AND c.lost_ts=?",
                                        (r["fid"], r["lost_ts"]))
        self.set_meta("fix_lost_ticks", _now())
        self.cx.commit()
        return n

    def lost_of_body(self, fid: Optional[str], sys_id64: int, body_id: Optional[int]) -> List[str]:
        """What of one body this commander lost in a crash and has not redone
        ("scan", "map", "bio:<species>"); [] without a commander or loss."""
        if not fid or body_id is None:
            return []
        r = self.cx.execute("SELECT lost_what FROM cmdr_bodies WHERE fid=? AND sys_id64=? "
                            "AND body_id=?", (fid, sys_id64, body_id)).fetchone()
        return self._lost_list(r["lost_what"]) if r is not None else []

    def lost_summary(self, fid: Optional[str]) -> List[Dict[str, Any]]:
        """Systems with data lost in a crash and not redone yet, newest first."""
        if not fid:
            return []
        out: Dict[int, Dict[str, Any]] = {}
        for r in self.cx.execute("SELECT b.sys_id64, b.body_id, b.lost_ts, b.lost_what, s.name "
                                 "FROM cmdr_bodies b LEFT JOIN systems s ON s.id64=b.sys_id64 "
                                 "WHERE b.fid=? AND b.lost_what IS NOT NULL", (fid,)):
            d = out.setdefault(r["sys_id64"], {"id64": r["sys_id64"], "name": r["name"],
                                               "ts": r["lost_ts"], "scan": 0, "map": 0, "bio": []})
            for w in self._lost_list(r["lost_what"]):
                if w == "scan":
                    d["scan"] += 1
                elif w == "map":
                    d["map"] += 1
                elif w.startswith("bio:"):
                    d["bio"].append(w[4:])
        return sorted(out.values(), key=lambda d: d["ts"] or "", reverse=True)

    def unsold_rows(self, fid: Optional[str]) -> List[sqlite3.Row]:
        """4.12: the bodies this commander carries unsold data of (scan, map
        or analysed species) - with the shared body row (class, terraform,
        star type) and the commander's own first discovery / first map."""
        if not fid:
            return []
        return self.cx.execute(
            "SELECT c.sys_id64, c.body_id, c.scan_open, c.map_open, c.bio_open, "
            "c.was_discovered, c.was_mapped, b.kind, b.planet_class, b.terraform, b.star_type, "
            "CASE WHEN c.map_open=1 THEN 1 ELSE 0 END AS mapped, 1 AS scanned "
            "FROM cmdr_bodies c LEFT JOIN bodies b ON b.sys_id64=c.sys_id64 AND b.body_id=c.body_id "
            "WHERE c.fid=? AND (c.scan_open=1 OR c.map_open=1 OR "
            "(c.bio_open IS NOT NULL AND c.bio_open NOT IN ('', '[]')))", (fid,)).fetchall()

    def hotspots_of(self, sys_id64: int, body_name: str) -> List[sqlite3.Row]:
        """4.12: the hotspots of one ring (most first)."""
        return self.cx.execute("SELECT material, label, count FROM hotspots WHERE sys_id64=? AND "
                               "body_name=? ORDER BY count DESC, material", (sys_id64, body_name)).fetchall()

    def finds_of(self, sys_id64: int, body_id: int) -> List[sqlite3.Row]:
        """4.12: what a body offers besides biology - geological, guardian,
        thargoid, human signals, mining locations (signals table)."""
        return self.cx.execute("SELECT kind, label, count FROM signals WHERE sys_id64=? AND body_id=? "
                               "AND kind NOT LIKE 'genus:%' AND kind NOT LIKE 'codex:%' "
                               "AND kind <> 'biological' ORDER BY count DESC, kind",
                               (sys_id64, body_id)).fetchall()

    def is_visited(self, row: Any, fid: Optional[str] = PLAN) -> bool:
        """Has this commander (default: the main one) been in the system?"""
        if row is None:
            return False
        f = self.view_fid(fid)
        if not f or not row["id64"]:
            return bool(row["visited"])
        m = self.cmdr_system(f, row["id64"])
        return bool(m is not None and m["visited_ts"])

    def explored(self, fid: str, id64: int) -> bool:
        """Has this commander explored the system - FSS complete or any body
        scanned with their own scanner?"""
        r = self.cmdr_system(fid, id64)
        if r is not None and r["fss_complete"]:
            return True
        return self.cx.execute("SELECT 1 FROM cmdr_bodies WHERE fid=? AND sys_id64=? "
                               "AND scanned=1 LIMIT 1", (fid, id64)).fetchone() is not None

    def _cmdr_arrival(self, ev: str, entry: dict) -> None:
        """
        R3: riding along on a fleet carrier, you start at the carrier, not at
        the main star. Arriving by CarrierJump, or loading the game docked at
        a FleetCarrier, in a system THIS commander has not explored: the
        route of this visit starts at the carrier's body (Body / BodyID of the
        event). Any other arrival (FSDJump, a carrier jump into an explored
        system) starts at the main star again. Location away from a carrier
        changes nothing. Decided once, when the arrival happens - a replay of
        an older arrival keeps what was decided then.
        """
        a, ts = entry.get("SystemAddress"), entry.get("timestamp")
        if not self.fid or not a or not ts:
            return
        carrier = ev == "CarrierJump" or (
            ev == "Location" and entry.get("Docked")
            and entry.get("StationType") == "FleetCarrier")
        if ev == "Location" and not carrier:
            return
        cur = self.cmdr_system(self.fid, a)
        if cur is not None and cur["arrival_ts"] and ts <= cur["arrival_ts"]:
            return
        body, name = None, None
        if carrier and entry.get("BodyID") is not None and not self.explored(self.fid, a):
            body, name = entry["BodyID"], entry.get("Body")
        self.cx.execute("INSERT OR IGNORE INTO cmdr_systems(fid,sys_id64) VALUES (?,?)",
                        (self.fid, a))
        self.cx.execute("UPDATE cmdr_systems SET arrival_ts=?, start_body=?, start_name=? "
                        "WHERE fid=? AND sys_id64=?", (ts, body, name, self.fid, a))

    def route_start(self, fid: Optional[str], id64: Optional[int]
                    ) -> Optional[Tuple[int, Optional[str]]]:
        """R3: (body id, body name) the route of this visit starts at, or
        None for the main star."""
        if not fid or not id64:
            return None
        r = self.cmdr_system(fid, id64)
        if r is None or r["start_body"] is None:
            return None
        return int(r["start_body"]), r["start_name"]

    def cmdr_system(self, fid: str, id64: int) -> Optional[sqlite3.Row]:
        """One commander's row for a system (visited, FSS complete), or None."""
        return self.cx.execute("SELECT * FROM cmdr_systems WHERE fid=? AND sys_id64=?",
                               (fid, id64)).fetchone()

    def logged_genera_rows(self, fid: Optional[str]) -> List[Tuple[int, str]]:
        """PoC B1: (system id64, genus) of every species this commander
        analysed - each was logged in the codex of its region."""
        out: List[Tuple[int, str]] = []
        for r in self.cx.execute("SELECT sys_id64, bio_species FROM cmdr_bodies WHERE fid=? "
                                 "AND bio_species IS NOT NULL", (fid,)):
            try:
                species = json.loads(r["bio_species"])
            except ValueError:
                continue
            if not isinstance(species, list):
                continue
            out.extend((r["sys_id64"], sp.get("genus") or sp.get("species") or "")
                       for sp in species if isinstance(sp, dict))
        return out

    def codex_species(self, sys_id64: int) -> Dict[int, List[str]]:
        """body id -> the organics its codex entries named (Brain Trees are
        kept per body as signals "codex:<species>")."""
        out: Dict[int, List[str]] = {}
        for r in self.cx.execute("SELECT body_id, label FROM signals WHERE sys_id64=? "
                                 "AND kind LIKE 'codex:%' AND body_id >= 0", (sys_id64,)):
            out.setdefault(r["body_id"], []).append(r["label"])
        return out

    @staticmethod
    def _bio_left(r: Any, seen: Iterable[str]) -> int:
        """Biological signals still to sample on one body (biosig.open_bio)."""
        try:
            analysed = json.loads(r["bio_species"]) if r["bio_species"] else []
        except (ValueError, TypeError, KeyError, IndexError):
            analysed = []
        if not analysed and r["organics"]:
            # an old row without the species list: the count as before
            return max(0, (r["sig_bio"] or 0) - (r["organics"] or 0))
        genera = [g.strip() for g in (r["genuses"] or "").split(",") if g.strip()]
        return open_bio(r["sig_bio"] or 0, genera, analysed, seen)["open"]

    def keep_route_estimate(self, fid: Optional[str], sys_id64: int, total_s: float, travel_s: float,
                            work_s: float, stops: int) -> bool:
        """The first route estimate of a system once the commander's FSS is
        complete; later ones (the route shrinks as you work) are not kept.
        True when this one was stored."""
        if not fid or not sys_id64 or not stops:
            return False
        own = self.cx.execute("SELECT fss_complete FROM cmdr_systems WHERE fid=? AND sys_id64=?",
                              (fid, sys_id64)).fetchone()
        if not own or not own["fss_complete"]:
            return False
        cur = self.cx.execute("INSERT OR IGNORE INTO route_estimates (fid, sys_id64, ts, total_s, travel_s, "
                              "work_s, stops) VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (fid, sys_id64, _now(), float(total_s), float(travel_s), float(work_s), int(stops)))
        self.cx.commit()
        return cur.rowcount > 0

    def fuel_calibrations(self) -> Dict[str, Optional[float]]:
        """CAL1: every calibrated ship + drive key with its time."""
        return {r["cal_key"]: r["ts"] for r in self.cx.execute("SELECT cal_key, ts FROM fuel_calibrations")}

    def keep_fuel_calibrations(self, rows: Iterable[Tuple[str, Optional[float]]]) -> int:
        """CAL1: store first calibrations (key, Unix time); a key kept before
        keeps its first time. Returns how many were new."""
        n = 0
        for key, ts in rows:
            if key:
                n += self.cx.execute("INSERT OR IGNORE INTO fuel_calibrations (cal_key, ts) VALUES (?, ?)",
                                     (str(key), None if ts is None else float(ts))).rowcount
        self.cx.commit()
        return n

    def keep_refuel_point(self, p: Optional[dict]) -> int:
        """NS3: store a refuel point (refuel.point_from_docked) - one row per
        market, a newer Docked replaces an older one. A point without a
        market id is skipped. Returns 1 when stored."""
        if not p or p.get("market_id") is None:
            return 0
        cur = self.cx.execute(
            "INSERT INTO refuel_points (market_id, name, kind, sys_id64, system, pad, refuel, services, ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(market_id) DO UPDATE SET name=excluded.name, "
            "kind=excluded.kind, sys_id64=excluded.sys_id64, system=excluded.system, pad=excluded.pad, "
            "refuel=excluded.refuel, services=excluded.services, ts=excluded.ts "
            "WHERE refuel_points.ts IS NULL OR IFNULL(excluded.ts, 0) >= refuel_points.ts",
            (int(p["market_id"]), p.get("name"), p.get("kind"), p.get("id64"), p.get("system"), p.get("pad"),
             1 if p.get("refuel") else 0, json.dumps(list(p.get("services") or [])), p.get("ts")))
        self.cx.commit()
        return 1 if cur.rowcount > 0 else 0

    def keep_refuel_online(self, cell: str, ts: float, ref: Sequence[float], radius: float,
                           points: List[dict], keep: int = refuel.CACHE_CELLS) -> None:
        """NS4: the answer of the online refuel lookup for its cache cell
        (refuel.cell) - one row per cell, the newest wins; at most `keep`
        rows stay, the oldest go first."""
        self.cx.execute(
            "INSERT OR REPLACE INTO refuel_online (cell, ts, ref_x, ref_y, ref_z, radius, rows) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(cell), float(ts), float(ref[0]), float(ref[1]), float(ref[2]), float(radius), json.dumps(points)))
        self.cx.execute("DELETE FROM refuel_online WHERE cell NOT IN "
                        "(SELECT cell FROM refuel_online ORDER BY ts DESC LIMIT ?)", (int(keep),))
        self.cx.commit()

    def refuel_online_fresh(self, now: float, limit: int = refuel.CACHE_CELLS) -> List[Tuple[float, str]]:
        """NS4: (ts, rows_json) of every stored answer younger than
        refuel.CACHE_S, newest first, at most `limit`."""
        rows = self.cx.execute("SELECT ts, rows FROM refuel_online WHERE ts > ? ORDER BY ts DESC LIMIT ?",
                               (float(now) - refuel.CACHE_S, int(limit))).fetchall()
        return [(r[0], r[1]) for r in rows]

    def refuel_online_get(self, cell: str) -> Optional[Tuple[float, float, str]]:
        """NS4: (ts, radius, rows_json) of the stored answer for a cache cell, or None."""
        row = self.cx.execute("SELECT ts, radius, rows FROM refuel_online WHERE cell = ?", (str(cell),)).fetchone()
        return (row[0], row[1], row[2]) if row else None

    def has_own_scans(self, fid: Optional[str], sys_id64: int) -> bool:
        """True when this commander has scanned a body of the system."""
        return bool(self.cx.execute("SELECT 1 FROM cmdr_bodies WHERE fid=? AND sys_id64=? AND scanned=1 LIMIT 1",
                                    (fid, sys_id64)).fetchone())

    def proofs_from_checks(self, client: Iterable[str], radius: float = 0.1) -> int:
        """FX4: keep an absence proof for every system with a client source
        (``client``) inside a still valid check region that held nothing
        (r_max <= radius) - unless another service's check at the same place
        had it (I1: EDD had nothing, EDSM had the name). Returns how many
        were new."""
        client = set(client)
        new = 0
        for sh in self.cx.execute("SELECT service, cx, cy, cz, fetched_at FROM fetched_shells "
                                  "WHERE systems=0 AND r_max<=? AND expires_at>?",
                                  (radius + 1e-9, time.time())).fetchall():
            if self.cx.execute("SELECT 1 FROM fetched_shells WHERE systems>0 AND r_max<=? AND ABS(cx-?)<? "
                               "AND ABS(cy-?)<? AND ABS(cz-?)<? LIMIT 1",
                               (radius + 1e-9, sh[1], radius, sh[2], radius, sh[3], radius)).fetchone():
                continue
            for r in self.cx.execute("SELECT name, id64, sources FROM systems WHERE x BETWEEN ? AND ? "
                                     "AND y BETWEEN ? AND ? AND z BETWEEN ? AND ? AND id64 IS NOT NULL",
                                     (sh[1] - radius, sh[1] + radius, sh[2] - radius, sh[2] + radius,
                                      sh[3] - radius, sh[3] + radius)).fetchall():
                if set((r[2] or "").split(",")) & client:
                    new += self.cx.execute("INSERT OR IGNORE INTO absence_proofs (id64, name, service, ts) "
                                           "VALUES (?, ?, ?, ?)", (r[1], r[0], sh[0], sh[4])).rowcount
        self._mark_proven()
        self.cx.commit()
        return new

    def set_stub(self, name: Optional[str], stub: bool) -> bool:
        """5.6.0 (user 20.12.2026): Spansh's body status as the pseudo source
        STUB - on when Spansh knows the system without any body, off when it
        knows one. No commit (the caller stores a whole shell). True when
        the row changed."""
        row = self.system(name) if name else None
        if row is None:
            return False
        have = set((row["sources"] or "").split(",")) - {""}
        new = (have | {STUB}) if stub else (have - {STUB})
        if new == have:
            return False
        self.cx.execute("UPDATE systems SET sources=? WHERE name=?", (",".join(sorted(new)), row["name"]))
        return True

    def _mark_proven(self) -> int:
        """5.6.0: the pseudo source PROVEN on every system with an absence
        proof (also the ones proven before 5.6.0) - shells.info_level keeps it
        "in no database" when the databases learn it from our own uploads."""
        n = 0
        for id64, srcs in self.cx.execute("SELECT s.id64, s.sources FROM systems s JOIN absence_proofs p "
                                          "ON p.id64 = s.id64").fetchall():
            have = set((srcs or "").split(",")) - {""}
            if PROVEN not in have:
                have.add(PROVEN)
                n += self.cx.execute("UPDATE systems SET sources=? WHERE id64=?",
                                     (",".join(sorted(have)), id64)).rowcount
        return n

    def absence_names(self) -> Set[str]:
        """FX4: the names of the systems with an absence proof (none when
        the table is missing - a read-only copy from before FX4)."""
        try:
            return {r[0] for r in self.cx.execute("SELECT name FROM absence_proofs")}
        except sqlite3.OperationalError:
            return set()

    def log_exist(self, name: str, mc: int, kind: str, p: Optional[float], outcome: bool,
                  source: str, now: Optional[float] = None) -> bool:
        """LN1: the outcome of a slot test - kept once per name (the first
        outcome counts; a name asked again after "not there" expired keeps
        its first). True when stored."""
        try:
            cur = self.cx.execute(
                "INSERT OR IGNORE INTO exist_log(name, mc, kind, p, outcome, source, ts) VALUES (?,?,?,?,?,?,?)",
                (name, int(mc), kind, None if p is None else float(p), 1 if outcome else 0, source,
                 time.time() if now is None else now))
            self.cx.commit()
            return cur.rowcount > 0
        except sqlite3.OperationalError:
            return False

    def add_panel_sweep(self, pos: Sequence[float], radius: float, margin: float, system: Optional[str],
                        now: Optional[float] = None) -> None:
        """LN2: a finished NAV panel sweep at pos."""
        self.cx.execute("INSERT INTO panel_sweeps(ts, x, y, z, radius, margin, system, game_version) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (time.time() if now is None else now, float(pos[0]), float(pos[1]), float(pos[2]),
                         float(radius), float(margin), system, self.get_meta("game_version")))
        self.cx.commit()

    def panel_sweeps(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        """LN2: the sweeps still valid - not older than ABSENT_DAYS and from
        this game version (F2, like "not there"); [] without the table."""
        now = time.time() if now is None else now
        version = self.get_meta("game_version")
        try:
            rows = self.cx.execute("SELECT ts, x, y, z, radius, margin, system, game_version FROM panel_sweeps")
            return [dict(r) for r in rows
                    if now - r["ts"] <= ABSENT_DAYS * 86400
                    and not (version and r["game_version"] and r["game_version"] != version)]
        except sqlite3.OperationalError:
            return []

    def keep_find_prediction(self, fid: Optional[str], sys_id64: int, ts: str, name: str,
                             pred: Dict[str, Any]) -> bool:
        """FX3 (V0): the find prediction of a commander's first visit to a
        system (the caller checks has_own_scans at the jump); a second one
        for the same system is not kept. True when stored."""
        if not fid or not sys_id64:
            return False
        cur = self.cx.execute("INSERT OR IGNORE INTO find_log (fid, sys_id64, ts, name, kind, star, level, "
                              "height, p, low, high, n) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (fid, sys_id64, ts or _now(), name, pred.get("kind"), pred.get("star"),
                               pred.get("level"), pred.get("height"), float(pred["p"]), pred.get("low"),
                               pred.get("high"), int(pred.get("n") or 0)))
        self.cx.commit()
        return cur.rowcount > 0

    def bio_left_of(self, sys_id64: int, body_id: int, fid: Optional[str]) -> int:
        """Biological signals still to sample on one body for one commander
        (biosig.open_bio, with the species the codex saw there)."""
        row = next((r for r in self.bodies_for(sys_id64, fid) if r["body_id"] == body_id), None)
        if row is None:
            return 0
        return self._bio_left(row, self.codex_species(sys_id64).get(body_id, ()))

    def bodies_for(self, sys_id64: int, fid: Optional[str]) -> List[Any]:
        """The bodies of a system as one commander explored them: the shared
        knowledge (class, orbit, signals ...) with that commander's scanned /
        mapped / first discovery / species analysed. fid None = anyone."""
        rows = self.bodies_of(sys_id64)
        if not fid:
            return rows
        own = {r["body_id"]: r for r in self.cx.execute(
            "SELECT * FROM cmdr_bodies WHERE fid=? AND sys_id64=?", (fid, sys_id64))}
        out = []
        for r in rows:
            d = dict(r)
            o = own.get(r["body_id"])
            d["scanned"] = o["scanned"] if o else 0
            d["mapped"] = o["mapped"] if o else 0
            d["organics"] = o["organics"] if o else 0
            d["bio_species"] = o["bio_species"] if o else None
            for k in ("was_discovered", "was_mapped", "was_footfalled"):
                if o is not None and o[k] is not None:
                    d[k] = o[k]
            d["lost_what"] = o["lost_what"] if o is not None else None
            out.append(d)
        return out

    def visited_by(self, fid: str) -> Dict[int, sqlite3.Row]:
        """id64 -> (visited_ts, fss_complete) of one commander."""
        return {r["sys_id64"]: r for r in self.cx.execute(
            "SELECT sys_id64, visited_ts, fss_complete FROM cmdr_systems WHERE fid=?",
            (fid,))}

    def commanders(self) -> List[Dict[str, Any]]:
        """Every commander seen, with what the main-commander suggestion uses."""
        rows = self.cx.execute(
            "SELECT c.fid, c.name, c.carrier, c.last_seen, "
            "(SELECT COUNT(*) FROM cmdr_logins l WHERE l.fid=c.fid) logins, "
            "(SELECT COUNT(*) FROM cmdr_systems s WHERE s.fid=c.fid "
            " AND s.visited_ts IS NOT NULL) systems "
            "FROM commanders c").fetchall()
        return [dict(r) for r in rows]

    def suggest_main(self) -> Optional[str]:
        """C1: the commander with an own carrier, else the one with the most
        sessions (journals), else the most systems."""
        best = sorted(self.commanders(),
                      key=lambda c: (c["carrier"], c["logins"], c["systems"],
                                     c["last_seen"] or ""), reverse=True)
        return best[0]["fid"] if best else None

    def set_main_commander(self, fid: Optional[str]) -> Optional[str]:
        """Use this FID ('' / None = the suggestion) for the survey plan and
        statistics; stored in meta for the FIS. Returns the FID in use."""
        use = str(fid) if fid else self.suggest_main()
        self.plan_fid = use
        if (self.get_meta("main_fid") or None) != use:
            self.set_meta("main_fid", use or "")
        return use

    def commander_name(self, fid: Optional[str]) -> Optional[str]:
        """The commander name stored for a Frontier ID, or None."""
        if not fid:
            return None
        r = self.cx.execute("SELECT name FROM commanders WHERE fid=?", (fid,)).fetchone()
        return r["name"] if r is not None else None

    def explorers(self, id64: Optional[int], but: Optional[str] = None) -> List[str]:
        """Names of the commanders who have been in this system (C1 'also
        explored by'), leaving out `but`."""
        if not id64:
            return []
        rows = self.cx.execute(
            "SELECT s.fid, c.name FROM cmdr_systems s LEFT JOIN commanders c ON c.fid=s.fid "
            "WHERE s.sys_id64=? AND s.visited_ts IS NOT NULL ORDER BY s.visited_ts",
            (id64,)).fetchall()
        return [r["name"] or r["fid"] for r in rows if r["fid"] != but]

    # -------------------------------------------------------------- ingestion
    CRUISE_ON = ("SupercruiseEntry", "FSDJump", "ApproachBody")
    CRUISE_OFF = ("SupercruiseExit", "Touchdown", "Liftoff", "Docked", "Undocked", "Disembark", "Embark",
                  "LaunchSRV", "DockSRV", "LaunchVessel", "DockVessel", "CarrierJump")

    def _track_cruise(self, ev: str, entry: dict) -> None:
        """Whether the ship is in supercruise - where a screenshot shows the
        planet from space (_from_space)."""
        if ev in self.CRUISE_ON:
            self._cruise = True
        elif ev in self.CRUISE_OFF:
            self._cruise = False
        elif ev in ("Location", "StartUp"):      # a position there means: on the ground
            self._cruise = False if entry.get("Docked") or entry.get("Latitude") is not None else None
        elif ev in ("LoadGame", "Died"):
            self._cruise = None

    def _from_space(self, e: dict) -> bool:
        """5.6.0 (user 25.12.2026): a screenshot from orbital cruise or the
        surface scanner. Its position is the point below the ship, not what
        the picture shows - no waypoint. Where the journal has not told yet
        (EDMC started in flight): one without an altitude, unless Status.json
        says that we stand on the ground."""
        if self._cruise is not None:
            return self._cruise
        p = self._fresh_pos(e.get("Body"), _epoch(e.get("timestamp")))
        return e.get("Altitude") is None and not (p and (p["mode"] != "ship" or p.get("landed")))

    def _track_location(self, ev: str, entry: dict) -> None:
        """Keep track of the body we are at, for MaterialCollected."""
        self._track_cruise(ev, entry)
        if ev in ("FSDJump", "CarrierJump", "Location", "StartUp"):
            self._here_sys = entry.get("SystemAddress") or self._here_sys
            self._here_body = entry.get("Body") if entry.get("BodyType") in (
                "Planet", "Star") else None
        elif ev in ("Touchdown", "ApproachBody", "SupercruiseExit", "Disembark",
                    "ApproachSettlement", "Liftoff"):
            body = entry.get("Body") or entry.get("BodyName")
            if body:
                self._here_sys = entry.get("SystemAddress") or self._here_sys
                self._here_body = body
        elif ev in ("LeaveBody", "SupercruiseEntry"):
            self._here_body = None

    # ------------------------------------------------------- surface (4.4)
    POS_MAX_AGE = 120.0      # s: a Status.json fix older than this is stale

    def note_status(self, st: dict, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """
        Remember the latest position on a body from Status.json. Returns the
        fix (with mode) or None when not on/near a body.
        """
        lat, lon, body = st.get("Latitude"), st.get("Longitude"), st.get("BodyName")
        flags = int(st.get("Flags") or 0)
        flags2 = int(st.get("Flags2") or 0)
        if lat is None or lon is None or not body or self.aboard_station(flags2):
            self._pos = None
            return None
        mode = "foot" if flags2 & 1 else ("srv" if flags & (1 << 26) else "ship")
        self._pos = {"body": body, "lat": float(lat), "lon": float(lon),
                     "alt": st.get("Altitude"), "heading": st.get("Heading"),
                     "radius": st.get("PlanetRadius"), "mode": mode,
                     "alt_mean": bool(flags & self.FLAG_ALT_MEAN),
                     "landed": bool(flags & 2), "docked": bool(flags & 1), "t": now if now is not None else time.time(),
                     "gt": _epoch(st.get("timestamp"))}     # game time of the fix
        return self._pos

    # 5.6 (B8): Status.json Flags bit 29 - Altitude is measured from the average
    # radius, not from the ground below
    FLAG_ALT_MEAN = ALT_FROM_AVERAGE      # Status.json flag 29 (shipstate, audit E13)

    # Status.json Flags2: on foot in a station, its hangar or social space
    STATION_FOOT = (1 << 3) | (1 << 13) | (1 << 14)

    def aboard_station(self, flags2: int = 0) -> bool:
        """4.12: aboard a carrier or station, not on the ground. Parked
        beside a planet, the carrier makes the game write the planet's
        latitude and longitude into Status.json, and Disembark says OnPlanet
        (developer's journal 14.11.2026) - the compass and the surface
        marks would take the hangar for the planet's surface."""
        return self._dock_carrier or bool(flags2 & self.STATION_FOOT)

    def _fresh_pos(self, body: Optional[str], at: Optional[float] = None
                   ) -> Optional[Dict[str, Any]]:
        """
        The last Status.json fix, if it belongs to this body and to the time
        of the event. `at` is the event's game time: replaying an old journal
        while standing on the same body must not stamp today's position on
        a sample taken months ago.
        """
        p = self._pos
        if not p or (body and p["body"] != body):
            return None
        if at is not None:
            return p if p.get("gt") is not None and abs(at - p["gt"]) <= self.POS_MAX_AGE else None
        if time.time() - p["t"] > self.POS_MAX_AGE:
            return None
        return p

    LIVE_SLACK_S = 3.0       # s: a live fix this much after the event still tells where it happened

    def _pos_at(self, sys_id64: Optional[int], body: Optional[str],
                at: Optional[float]) -> Optional[Dict[str, Any]]:
        """
        4.12.1: where we were on the body when the event happened. The live
        Status.json fix if it is not newer than the event (as for every
        event EDMC passes on at once), else the last stored track point
        before it - for events stored late (journalgap: EDMC passed nothing
        on for minutes, the live fix is from now) and journal replays. None
        when neither fits: no position is better than today's.
        """
        p = self._fresh_pos(body, at)
        if p and (at is None or p.get("gt") is None or p["gt"] <= at + self.LIVE_SLACK_S):
            return p
        if at is None or not sys_id64 or not body:
            return None
        r = self.cx.execute(
            "SELECT lat, lon, mode FROM surface_track WHERE sys_id64=? AND body_name=?"
            " AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1",
            (sys_id64, body, at - self.POS_MAX_AGE, at + self.LIVE_SLACK_S)).fetchone()
        return {"body": body, "lat": r[0], "lon": r[1], "mode": r[2]} if r else None

    def add_track_point(self, sys_id64: int, pos: Dict[str, Any], ts: float) -> None:
        """Store one point of the surface track (position, altitude, heading,
        mode); the same time twice is ignored."""
        self.cx.execute(
            "INSERT OR IGNORE INTO surface_track(sys_id64,body_name,ts,lat,lon,alt,"
            "heading,mode,alt_mean) VALUES (?,?,?,?,?,?,?,?,?)",
            (sys_id64, pos["body"], ts, pos["lat"], pos["lon"], pos.get("alt"),
             pos.get("heading"), pos.get("mode"),
             None if pos.get("alt_mean") is None else int(bool(pos["alt_mean"]))))
        self.cx.commit()

    def _mark(self, entry: dict, kind: str, body: Optional[str], label: str = "",
              detail: Optional[str] = None, lat=None, lon=None) -> bool:
        a = entry.get("SystemAddress") or self._here_sys
        body = body or self._here_body or (self._pos or {}).get("body")
        if not a or not body:
            return False
        if lat is None or lon is None:
            p = self._pos_at(a, body, _epoch(entry.get("timestamp")))
            if p:
                lat, lon = p["lat"], p["lon"]
        # 4.12.1: the same event again (a replay) fills in a position the
        # mark was stored without - EDMC had passed nothing on and the
        # replay of 4.12.0 knew no track; a position once stored stays
        self.cx.execute(
            "INSERT INTO surface_marks(ts,sys_id64,body_name,kind,label,"
            "detail,lat,lon) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(ts,kind,body_name,label) DO UPDATE SET lat=excluded.lat, lon=excluded.lon "
            "WHERE surface_marks.lat IS NULL AND excluded.lat IS NOT NULL",
            (entry.get("timestamp") or _now(), a, body, kind, label or "", detail,
             lat, lon))
        self.cx.commit()
        self.marks_rev += 1
        return True

    def _body_name_of(self, sys_id64: Optional[int], body_id: Optional[int]) -> Optional[str]:
        if sys_id64 is None or body_id is None:
            return None
        r = self.cx.execute("SELECT name FROM bodies WHERE sys_id64=? AND body_id=?",
                            (sys_id64, body_id)).fetchone()
        return r[0] if r else None

    def _surface_event(self, ev: str, e: dict) -> None:
        """Turn surface journal events into marks."""
        if ev in ("Touchdown", "Liftoff"):
            self._mark_landing(ev, e)
        elif ev in ("LaunchSRV", "LaunchVessel"):
            # LaunchVessel: the Nomad (flying SRV), dropped from a ship in flight
            self._vehicle = (e.get("SRVType_Localised") or e.get("VesselType_Localised")
                             or "SRV")
            self._mark(e, "srv_out", None, self._vehicle)
        elif ev in ("DockSRV", "DockVessel"):
            self._mark(e, "srv_in", None, e.get("SRVType_Localised") or
                       e.get("VesselType_Localised") or "SRV")
        elif ev == "Disembark" and e.get("OnPlanet") and not self.aboard_station():
            self._mark_disembark(ev, e)
        elif ev == "Embark" and e.get("OnPlanet") and not self.aboard_station():
            self._mark(e, "embark", e.get("Body"), "SRV" if e.get("SRV") else "ship")
        elif ev == "ScanOrganic":
            kind = {"Log": "bio_log", "Sample": "bio_sample",
                    "Analyse": "bio_analyse"}.get(e.get("ScanType") or "")
            if kind:
                body = self._body_name_of(e.get("SystemAddress"), e.get("Body"))
                self._mark(e, kind, body,
                           e.get("Species_Localised") or e.get("Species") or "",
                           detail=e.get("Genus_Localised") or e.get("Genus"))
        elif ev == "MaterialCollected":
            if self._here_body and self._fresh_pos(self._here_body,
                                                   _epoch(e.get("timestamp"))):
                self._mark(e, "material", self._here_body,
                           e.get("Name_Localised") or (e.get("Name") or "").capitalize(),
                           detail=e.get("Category"))
        elif ev == "MiningRefined":
            self._rig_refined(e)
        elif ev == "CodexEntry" and e.get("Latitude") is not None:
            body = (e.get("BodyName") or
                    self._body_name_of(e.get("SystemAddress"), e.get("BodyID")))
            self._mark(e, "codex", body, e.get("Name_Localised") or "",
                       detail=e.get("SubCategory_Localised"),
                       lat=e.get("Latitude"), lon=e.get("Longitude"))
        elif ev == "ApproachSettlement" and e.get("Latitude") is not None:
            self._mark(e, "settlement", e.get("BodyName"), e.get("Name_Localised") or
                       e.get("Name") or "", lat=e.get("Latitude"), lon=e.get("Longitude"))
        elif ev == "Screenshot" and e.get("Latitude") is not None:
            self._mark_screenshot(e)

    def _mark_screenshot(self, e: dict) -> None:
        """A screenshot with a position: a waypoint, or a picture from space
        (kind ORBIT_PHOTO: kept, shown nowhere). A replay puts right what was
        stored as the other kind."""
        kind, other = ((ORBIT_PHOTO, "screenshot") if self._from_space(e) else ("screenshot", ORBIT_PHOTO))
        self.cx.execute("DELETE FROM surface_marks WHERE ts=? AND kind=? AND label=?",
                        (e.get("timestamp"), other, e.get("Filename") or ""))
        self._mark(e, kind, e.get("Body"), e.get("Filename") or "",
                   lat=e.get("Latitude"), lon=e.get("Longitude"))

    # 18.12.2026: stations on the ground - where their pads lie is learnt from own dockings
    SURFACE_PORTS = ("CraterOutpost", "CraterPort", "OnFootSettlement", "SurfaceStation",
                     "PlanetaryConstructionDepot")
    PAD_END = ("Undocked", "DockingCancelled", "DockingTimeout", "DockingDenied", "FSDJump",
               "SupercruiseEntry", "Died", "LoadGame", "Shutdown")

    def _pad_event(self, ev: str, e: dict) -> None:
        """18.12.2026: a docking at a station on the ground leaves a "pad"
        mark (label "Pad 3", detail the station) where the ship stands - the
        pad number from the DockingGranted before it, the place from the live
        Status.json fix or, in a replay, the stored track (_pos_at). The FIS
        map shows the pads learnt, the approach aid's pad block the way."""
        if ev == "DockingGranted":
            self._pad_grant = (e.get("MarketID"), e.get("StationName"), e.get("LandingPad"))
            return
        if ev in self.PAD_END:
            self._pad_grant = None
            return
        grant = getattr(self, "_pad_grant", None)
        if ev != "Docked" or not grant or e.get("StationType") not in self.SURFACE_PORTS:
            return
        self._pad_grant = None
        mid, name, pad = grant
        same = (mid == e.get("MarketID")) if mid is not None else name == e.get("StationName")
        if same and isinstance(pad, int) and not isinstance(pad, bool):
            self._mark(e, "pad", None, "Pad %d" % pad,
                       detail=e.get("StationName_Localised") or e.get("StationName"))

    def _mark_landing(self, ev: str, e: dict) -> None:
        """Touchdown or Liftoff, and who landed: ship, SRV or an automatic flight."""
        # who landed: the flying Nomad writes Touchdown/Liftoff too, and a
        # ship sent away or called back does it without the player
        if e.get("PlayerControlled") is False:
            who = "auto"
        else:
            p = self._pos_at(e.get("SystemAddress") or self._here_sys, e.get("Body"),
                             _epoch(e.get("timestamp")))
            who = ("srv" if p["mode"] == "srv" else "ship") if p else None
        self._mark(e, ev.lower(), e.get("Body"), e.get("Body") or "", detail=who,
                   lat=e.get("Latitude"), lon=e.get("Longitude"))

    def _mark_disembark(self, ev: str, e: dict) -> None:
        """Out on a planet: on foot from the ship, or the SRV parked."""
        if e.get("SRV"):
            # the vehicle stays here - the point to walk back to
            self._mark(e, "srv_parked", e.get("Body"), "SRV",
                       detail=self._vehicle or "SRV")
        else:
            self._mark(e, "disembark", e.get("Body"), "on foot")

    def _rig_refined(self, e: dict) -> None:
        """
        Surface mining: the Rhino collects a finished rig by driving over it,
        and every tonne refined writes one MiningRefined - so where they are
        written is where the rig stood. Placing a rig writes nothing at all.
        Only in the SRV (the ship's refinery writes the same event when
        mining asteroids). The position is the live Status.json fix or, when
        replaying a journal, the stored surface track within 15 s.
        """
        stamp = e.get("timestamp")
        t = _epoch(stamp)
        p = self._fresh_pos(self._here_body, t) if self._here_body else None
        if p and p.get("mode") == "srv":
            sys_id, body, lat, lon = self._here_sys, p["body"], p["lat"], p["lon"]
        elif t is not None:
            r = self.cx.execute(
                "SELECT sys_id64, body_name, lat, lon FROM surface_track WHERE mode='srv'"
                " AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                (t - 15, t + 15, t)).fetchone()
            if not r:
                return
            sys_id, body, lat, lon = r
        else:
            return
        name = (e.get("Type_Localised") or
                (e.get("Type") or "").strip("$;").replace("_name", "").capitalize() or "?")
        # one tonne per event, sometimes two in the same second: the key
        # holds the timestamp, so number the second one on
        self._refine_seq = self._refine_seq + 1 if stamp == self._refine_ts else 0
        self._refine_ts = stamp
        label = name if not self._refine_seq else "%s#%d" % (name, self._refine_seq)
        self._mark({"timestamp": stamp, "SystemAddress": sys_id}, "refined", body, label,
                   detail="rig", lat=lat, lon=lon)

    def surface_bodies(self) -> List[sqlite3.Row]:
        """Bodies with marks or a track, most recent first."""
        return self.cx.execute(
            "SELECT sys_id64, body_name, MAX(ts) last, COUNT(*) n FROM ("
            " SELECT sys_id64, body_name, ts FROM surface_marks"
            " UNION ALL SELECT sys_id64, body_name, datetime(ts,'unixepoch') FROM surface_track)"
            " GROUP BY sys_id64, body_name ORDER BY last DESC").fetchall()

    def mark_ship_gone(self, sys_id64: int, body: str, ts: str, lat: float, lon: float) -> bool:
        """4.12: the hovering ship has flown off - the SRV went too far from
        it (surfacenav.hover_gone). No journal event says so; the plugin
        marks the moment where it happened."""
        return self._mark({"SystemAddress": sys_id64, "timestamp": ts}, "ship_gone", body, "hover",
                          lat=lat, lon=lon)

    def marks_of(self, sys_id64: int, body_name: str) -> List[sqlite3.Row]:
        """The surface marks of a body (samples, SRV, finds), oldest first."""
        return self.cx.execute(
            "SELECT * FROM surface_marks WHERE sys_id64=? AND body_name=? ORDER BY ts",
            (sys_id64, body_name)).fetchall()

    def track_of(self, sys_id64: int, body_name: str) -> List[sqlite3.Row]:
        """The surface track of a body, oldest first."""
        return self.cx.execute(
            "SELECT * FROM surface_track WHERE sys_id64=? AND body_name=? ORDER BY ts",
            (sys_id64, body_name)).fetchall()

    def ingest_journal_event(self, entry: dict) -> int:
        """Process one journal event. Returns the number of records touched."""
        ev = entry.get("event")
        n = 0
        if ev in ("Fileheader", "LoadGame") and entry.get("gameversion"):
            self._note_game_version(str(entry["gameversion"]))
        self._track_location(ev, entry)
        self._note_dock(ev, entry)
        try:
            self._cmdr_event(ev, entry)
        except Exception:
            logger.debug("commander event failed for %s", ev, exc_info=True)
        try:
            self._surface_event(ev, entry)
        except Exception:
            logger.debug("surface mark failed for %s", ev, exc_info=True)
        try:
            self._pad_event(ev, entry)
        except Exception:
            logger.debug("pad mark failed for %s", ev, exc_info=True)
        if inhabited_event(entry):
            n += self.mark_inhabited(entry.get("StarSystem"), entry.get("SystemAddress"))
        handler = _INGEST.get(ev)
        if handler is not None:
            n += handler(self, ev, entry)
        if self.fid and ev in LOSS_EVENTS:
            self._cmdr_carried(ev, entry)
        return n

    # one handler per journal event (4.12: was one chain of 56); each returns
    # the number of records it touched
    def _ing_arrival(self, ev: str, entry: dict) -> int:
        n = 0
        pos = star_pos(entry.get("StarPos"))
        if entry.get("StarSystem") and pos:
            self.upsert(entry["StarSystem"], pos[0], pos[1], pos[2],
                        id64=entry.get("SystemAddress"), quality=Q_JOURNAL,
                        source="journal", visited=True)
            self._cmdr_arrival(ev, entry)
            self._cmdr_system(entry.get("SystemAddress"), entry.get("timestamp"))
            n += 1
        # CarrierJump is caught here, so the carrier branch below only
        # ever saw CarrierLocation: riding along on the own carrier
        # left it in the old system until the next login.
        if ev == "CarrierJump" and self._own_carrier_event(ev, entry):
            self.set_carrier(entry.get("StarSystem"), entry.get("SystemAddress"),
                             tuple(pos[:3]) if pos and len(pos) >= 3 else None,
                             ts=entry.get("timestamp"))
        return n

    def _ing_fsd_target(self, ev: str, entry: dict) -> int:
        nm = entry.get("Name") or entry.get("StarSystem")
        self.upsert(nm, id64=entry.get("SystemAddress"), quality=Q_CONFIRMED,
                    source="fsdtarget", star_class=entry.get("StarClass"))
        return 1

    def _ing_start_jump(self, ev: str, entry: dict) -> int:
        if entry.get("JumpType") != "Hyperspace":
            return 0
        nm = entry.get("StarSystem")
        if not nm:
            return 0
        self.upsert(nm, id64=entry.get("SystemAddress"),
                    quality=Q_CONFIRMED, source="startjump",
                    star_class=entry.get("StarClass"))
        return 1

    def _ing_navroute(self, ev: str, entry: dict) -> int:
        n = 0
        for hop in entry.get("Route") or []:
            pos = star_pos(hop.get("StarPos"))
            if hop.get("StarSystem") and pos:
                self.upsert(hop["StarSystem"], pos[0], pos[1], pos[2],
                            id64=hop.get("SystemAddress"), quality=Q_JOURNAL,
                            source="navroute", star_class=hop.get("StarClass"),
                            commit=False)
                n += 1
        self.cx.commit()
        return n

    def _ing_fss_discovery(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        self.upsert(entry.get("SystemName"), id64=a, quality=Q_CONFIRMED,
                    source="fss")
        self.cx.execute(
            "UPDATE systems SET body_count=?, nonbody_count=?, updated=? WHERE id64=?",
            (entry.get("BodyCount"), entry.get("NonBodyCount"), _now(), a))
        self.cx.commit()
        return 1

    def _ing_fss_all_found(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        self.upsert(entry.get("SystemName"), id64=a, quality=Q_CONFIRMED,
                    source="fss")
        self.cx.execute(
            "UPDATE systems SET body_count=?, fss_complete=1, updated=? WHERE id64=?",
            (entry.get("Count"), _now(), a))
        self._cmdr_system(a, fss=True)
        self.cx.commit()
        return 1

    def _ing_scan(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        if not a:
            return 0
        self.upsert(entry.get("StarSystem"), id64=a, quality=Q_CONFIRMED,
                    source="scan")
        orbit, found = _scan_orbit(ev, entry), _discovery_flags(entry)
        if found["was_discovered"] == 0 and self._prediscovered(a, entry):
            orbit["was_discovered"] = found["was_discovered"] = 1     # 5.6: a known system
        self._body_upsert(a, entry.get("BodyID"), **_scan_physics(entry))
        self._body_upsert(a, entry.get("BodyID"), **orbit)
        self._link_parents(a, entry.get("Parents"))
        if entry.get("ScanType") != "NavBeaconDetail" and ev == "Scan":
            self._cmdr_body(a, entry.get("BodyID"), scanned=1, **found)
            self.cx.commit()
        return 1

    def _ing_saa_complete(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        if not a:
            return 0
        self._body_upsert(a, entry.get("BodyID"),
                          name=entry.get("BodyName"), mapped=1)
        self._cmdr_body(a, entry.get("BodyID"), mapped=1)
        self.cx.commit()
        return 1

    def _ing_body_signals(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        if not a:
            return 0
        self._store_hotspots(a, entry)
        self._store_signals(a, entry)
        bio = geo = 0
        for sig in entry.get("Signals") or []:
            t = (sig.get("Type") or "")
            c = sig.get("Count", 0)
            if "Biological" in t:
                bio += c
            elif "Geological" in t:
                geo += c
        gen = ",".join(g.get("Genus_Localised") or g.get("Genus", "")
                       for g in entry.get("Genuses") or []) or None
        self._body_upsert(a, entry.get("BodyID"),
                          name=entry.get("BodyName"),
                          sig_bio=bio or None, sig_geo=geo or None,
                          genuses=gen)
        return 1

    def _ing_scan_organic(self, ev: str, entry: dict) -> int:
        a = entry.get("SystemAddress")
        bid = entry.get("Body")
        if not (a and bid is not None and entry.get("ScanType") == "Analyse"):
            return 0
        cur = self.cx.execute(
            "SELECT organics, bio_species FROM bodies "
            "WHERE sys_id64=? AND body_id=?", (a, bid)).fetchone()
        species = []
        try:
            species = json.loads(cur["bio_species"]) if cur and \
                cur["bio_species"] else []
        except ValueError:
            species = []
        sp = (entry.get("Species_Localised") or entry.get("Species"))
        if sp:
            if sp not in [s.get("species") for s in species]:
                species.append({
                    "species": sp,
                    "genus": entry.get("Genus_Localised") or entry.get("Genus"),
                    "variant": entry.get("Variant_Localised")
                    or entry.get("Variant"),
                    "ts": entry.get("timestamp")})
            # one per distinct species - replaying the same journal
            # (first import, route bootstrap) must not count twice
            organics = len(species)
        else:
            organics = (cur["organics"] if cur else 0) + 1
        self._body_upsert(a, bid, organics=organics,
                          bio_species=json.dumps(species) if species
                          else None)
        self._cmdr_species(a, bid, entry, sp)
        return 1

    def _ing_carrier_location(self, ev: str, entry: dict) -> int:
        if not self._own_carrier_event(ev, entry):
            return 0
        nm = entry.get("StarSystem")
        pos = star_pos(entry.get("StarPos"))
        a = entry.get("SystemAddress")
        if not nm:
            return 0
        if pos:
            self.upsert(nm, pos[0], pos[1], pos[2], id64=a,
                        quality=Q_JOURNAL, source="carrier",
                        visited=(ev == "CarrierJump"))
        else:
            self.upsert(nm, id64=a, quality=Q_CONFIRMED, source="carrier")
        self.set_carrier(nm, a, pos, ts=entry.get("timestamp"))
        return 1

    def _ing_carrier_stats(self, ev: str, entry: dict) -> int:
        if entry.get("CarrierType", "FleetCarrier") != "FleetCarrier":
            return 0
        if entry.get("CarrierID"):
            self.set_meta("carrier_market_id", entry["CarrierID"])
        self.set_meta("carrier_callsign", entry.get("Callsign") or "")
        self.set_meta("carrier_name", entry.get("Name") or "")
        return 0

    def _ing_refuel_point(self, entry: dict) -> int:
        """NS3: the station or carrier of a Docked as a refuel point; never
        raises (the own-carrier handling after it must still run)."""
        try:
            return self.keep_refuel_point(refuel.point_from_docked(entry, None))
        except Exception:
            logger.debug("refuel point not stored", exc_info=True)
            return 0

    def _ing_docked(self, ev: str, entry: dict) -> int:
        self._ing_refuel_point(entry)
        if not (entry.get("StationType") == "FleetCarrier"
                and self._own_carrier_event(ev, entry)):
            return 0
        nm = entry.get("StarSystem")
        if not nm:
            return 0
        self.set_carrier(nm, entry.get("SystemAddress"),
                         callsign=entry.get("StationName"), ts=entry.get("timestamp"))
        return 1

    def _ing_sell_exploration(self, ev: str, entry: dict) -> int:
        disc = entry.get("Discovered") or []
        base = int(entry.get("BaseValue") or 0)
        bonus = int(entry.get("Bonus") or 0)
        total = int(entry.get("TotalEarnings") or (base + bonus))
        bodies = sum(int(d.get("NumBodies") or 0) for d in disc)
        self.cx.execute(
            "INSERT OR REPLACE INTO earnings(ts,kind,base,bonus,total,"
            "systems,bodies,detail) VALUES (?,?,?,?,?,?,?,?)",
            (entry.get("timestamp"), "exploration", base, bonus, total,
             len(disc) or len(entry.get("Systems") or []), bodies, None))
        self.cx.commit()
        return 1

    def _ing_sell_organic(self, ev: str, entry: dict) -> int:
        bio = entry.get("BioData") or []
        base = sum(int(b.get("Value") or 0) for b in bio)
        bonus = sum(int(b.get("Bonus") or 0) for b in bio)
        top = max(bio, key=lambda b: int(b.get("Value") or 0)) if bio else {}
        self.cx.execute(
            "INSERT OR REPLACE INTO earnings(ts,kind,base,bonus,total,"
            "systems,bodies,detail) VALUES (?,?,?,?,?,?,?,?)",
            (entry.get("timestamp"), "organic", base, bonus, base + bonus,
             0, len(bio),
             top.get("Species_Localised") or top.get("Species")))
        self.cx.commit()
        return 1

    def _ing_codex(self, ev: str, entry: dict) -> int:
        self.upsert(entry.get("System"), id64=entry.get("SystemAddress"),
                    quality=Q_CONFIRMED, source="codex")
        self._store_codex(entry)
        return 1

    def _ing_fss_signal(self, ev: str, entry: dict) -> int:
        return 1 if self._store_fss_signal(entry) else 0

    MISSION_END = {"MissionCompleted": "done", "MissionFailed": "failed", "MissionAbandoned": "abandoned"}

    def _ing_mission(self, ev: str, entry: dict) -> int:
        """
        5.6 (PLANET 3D): a mission that sends you to a settlement on a body
        (DestinationSettlement, Odyssey ground missions) and how it ended.
        Missions without a settlement are not kept; the commander and the
        expiry are kept with it (the game writes no end for a mission that
        expires while it is closed). Replaying a journal
        changes nothing twice: an accepted mission is stored once, an end
        only closes a mission still open.
        """
        mid = entry.get("MissionID")
        if not isinstance(mid, int) or isinstance(mid, bool):
            return 0
        if ev == "MissionAccepted":
            place = entry.get("DestinationSettlement_Localised") or entry.get("DestinationSettlement")
            if not place:
                return 0
            cur = self.cx.execute(
                "INSERT INTO missions(mission_id,name,settlement,system,accepted_ts,state,fid,expiry) "
                "VALUES (?,?,?,?,?,'open',?,?) ON CONFLICT(mission_id) DO NOTHING",
                (mid, entry.get("LocalisedName") or entry.get("Name"), str(place),
                 entry.get("DestinationSystem"), entry.get("timestamp"), self.fid,
                 entry.get("Expiry") if isinstance(entry.get("Expiry"), str) else None))
        else:
            cur = self.cx.execute("UPDATE missions SET state=?, end_ts=? WHERE mission_id=? AND state='open'",
                                  (self.MISSION_END.get(ev, "done"), entry.get("timestamp"), mid))
        if cur.rowcount <= 0:
            return 0
        self.cx.commit()
        self.marks_rev += 1
        return 1

    def _ing_material(self, ev: str, entry: dict) -> int:
        return 1 if self._store_material(entry) else 0

    def ingest_status_destination(self, dest: dict) -> Optional[str]:
        """
        Status.json -> Destination. The selected destination carries the id64
        even for systems that appear in no database at all; the name is
        rebuilt from it. Returns the system name if newly confirmed.
        """
        a = dest.get("System")
        if not a:
            return None
        # Already known under its real name: nothing new. Catalogue systems
        # (HIP, HD ...) sit in a boxel slot too, so rebuilding a procgen
        # name from their id64 invented a second, unfindable "system" - up
        # to 4.2 that phantom then showed up as a flight target.
        if self.system_by_id64(a) is not None:
            return None
        nm = None
        given = dest.get("Name") or ""
        if not dest.get("Body") and given and not given.startswith("$"):
            nm = given                       # the game's own name for it
        if not nm:
            nm = self.name_from_id64(a)
        if not nm:
            return None
        existed = self.system(nm) is not None
        self.upsert(nm, id64=a, quality=Q_CONFIRMED, source="destination")
        return None if existed else nm

    def repair_marks45(self) -> Dict[str, int]:
        """
        4.5 one-time fix of recorded surface marks:
          * leaving the SRV was stored as a plain 'disembark' - the next
            'embark' says whether it was the SRV; those become 'srv_parked'
            (the vehicle you have to walk back to)
          * Touchdown/Liftoff carry no vehicle; the Nomad lands and lifts off
            on its own. The track's mode at that moment tells ship from SRV.
        """
        parked = vehicle = 0
        rows = self.cx.execute(
            "SELECT rowid, ts, sys_id64, body_name, kind, label FROM surface_marks "
            "WHERE kind IN ('disembark','embark','srv_out') ORDER BY body_name, ts").fetchall()
        last_srv: Dict[str, str] = {}
        for i, r in enumerate(rows):
            if r["kind"] == "srv_out":
                last_srv[r["body_name"]] = r["label"] or "SRV"
                continue
            if r["kind"] != "disembark":
                continue
            nxt = next((n for n in rows[i + 1:] if n["body_name"] == r["body_name"]
                        and n["kind"] in ("embark", "disembark")), None)
            if nxt is not None and nxt["kind"] == "embark" and nxt["label"] == "SRV":
                self.cx.execute("UPDATE OR IGNORE surface_marks SET kind='srv_parked', "
                                "label='SRV', detail=? WHERE rowid=?",
                                (last_srv.get(r["body_name"], "SRV"), r["rowid"]))
                parked += 1
        for r in self.cx.execute(
                "SELECT rowid, ts, sys_id64, body_name FROM surface_marks "
                "WHERE kind IN ('touchdown','liftoff') AND detail IS NULL").fetchall():
            t = _epoch(r["ts"])
            if t is None:
                continue
            tr = self.cx.execute(
                "SELECT mode FROM surface_track WHERE sys_id64=? AND body_name=? "
                "AND ts BETWEEN ? AND ? ORDER BY abs(ts-?) LIMIT 1",
                (r["sys_id64"], r["body_name"], t - 30, t + 30, t)).fetchone()
            if tr is not None and tr["mode"]:
                self.cx.execute("UPDATE surface_marks SET detail=? WHERE rowid=?",
                                ("srv" if tr["mode"] == "srv" else "ship", r["rowid"]))
                vehicle += 1
        self.set_meta("fix_marks45", _now())
        self.cx.commit()
        return {"srv_parked": parked, "vehicle_set": vehicle}

    def _on_ground(self, at: Tuple[Any, ...]) -> bool:
        """Were we on the ground of a body at a time (system, body, stamp)? Out
        of the ship - on foot or in the SRV, wherever the ship went without us
        (detail 'auto') or how we came (a port writes no Touchdown) - or in
        the ship while it stood there."""
        last = ("SELECT kind FROM surface_marks WHERE sys_id64=? AND body_name=? AND ts<=? AND %s "
                "ORDER BY ts DESC LIMIT 1")
        out = self.cx.execute(last % "(kind IN ('disembark','srv_out','srv_parked','embark','srv_in') OR "
                              "(kind='liftoff' AND COALESCE(detail,'')<>'auto')) "
                              "AND NOT (kind='embark' AND label='SRV')", at).fetchone()
        if out is not None and out["kind"] in ("disembark", "srv_out", "srv_parked"):
            return True
        ship = self.cx.execute(last % "kind IN ('touchdown','liftoff')", at).fetchone()
        return ship is not None and ship["kind"] == "touchdown"

    def repair_orbit_photos(self) -> int:
        """5.6.0, once: screenshots stored as waypoints that were taken from
        space (_from_space) become ORBIT_PHOTO; nothing is deleted. A mark does
        not say so itself, the track does: its altitude was measured from the
        average radius, or there is no track at that time at all - the surface
        scanner's view reports no position. Kept as they are: pictures taken
        on the ground (_on_ground: standing still leaves no track), and those
        from before the first track (4.4)."""
        first = self.cx.execute("SELECT MIN(ts) FROM surface_track").fetchone()[0]
        n = 0
        for r in self.cx.execute("SELECT rowid, ts, sys_id64, body_name FROM surface_marks "
                                 "WHERE kind='screenshot'").fetchall():
            t = _epoch(r["ts"])
            if t is None or first is None or t < first:
                continue
            at = (r["sys_id64"], r["body_name"])
            tr = self.cx.execute("SELECT alt_mean FROM surface_track WHERE sys_id64=? AND body_name=? "
                                 "AND ts BETWEEN ? AND ? ORDER BY abs(ts-?) LIMIT 1",
                                 at + (t - 60, t + 60, t)).fetchone()
            if (tr["alt_mean"] if tr is not None else not self._on_ground(at + (r["ts"],))):
                self.cx.execute("UPDATE surface_marks SET kind=? WHERE rowid=?", (ORBIT_PHOTO, r["rowid"]))
                n += 1
        self.set_meta("fix_orbit_photos", _now())
        self.cx.commit()
        return n

    def repair_phantoms(self) -> int:
        """
        Drop systems that were only ever seen as a rebuilt destination name
        while the same id64 is known under a better name (4.3 one-time fix).
        The boxel knowledge stays: the slot really is occupied.
        """
        rows = self.cx.execute(
            "SELECT p.name FROM systems p JOIN systems r ON r.id64 = p.id64 "
            "AND r.name <> p.name AND r.quality > p.quality "
            "WHERE p.sources = 'destination'").fetchall()
        for (nm,) in rows:
            self.cx.execute("DELETE FROM systems WHERE name=?", (nm,))
        self.set_meta("fix_phantoms", _now())
        self.cx.commit()
        return len(rows)

    def ingest_external(self, systems: Iterable[dict], source: str) -> int:
        """Store systems from a catalogue (EDSM, Spansh, EDDiscovery) at
        external quality; returns how many were new or improved."""
        n = 0
        for s in systems:
            if self.upsert(s.get("name"), s.get("x"), s.get("y"), s.get("z"),
                           id64=s.get("id64"), quality=Q_EXTERNAL, source=source,
                           commit=False):
                n += 1
        self.cx.commit()
        return n

    # --------------------------------------------------------------- survey
    def save_survey(self, active: bool, start_system: Optional[str],
                    center: Optional[Sequence[float]], radius: float,
                    masscodes: Sequence[int]) -> None:
        """Store the running survey (start, centre, radius, mass codes); the
        first start time is kept."""
        c = tuple(center) if center else (None, None, None)
        self.cx.execute(
            "INSERT OR REPLACE INTO survey(id,active,start_system,cx,cy,cz,radius,"
            "masscodes,started,updated) VALUES (1,?,?,?,?,?,?,?,"
            "COALESCE((SELECT started FROM survey WHERE id=1),?),?)",
            (1 if active else 0, start_system, c[0], c[1], c[2], radius,
             ",".join(str(m) for m in masscodes), _now(), _now()))
        self.cx.commit()

    def load_survey(self) -> Optional[sqlite3.Row]:
        """The stored survey row, or None."""
        return self.cx.execute("SELECT * FROM survey WHERE id=1").fetchone()

    # --------------------------------------------------------------- carrier
    def _own_carrier_event(self, ev: str, entry: dict) -> bool:
        """
        Is this carrier event about the commander's OWN fleet carrier?

        Up to 4.7 every Docked at a fleet carrier and every CarrierJump moved
        "my carrier": docking at someone else's carrier (or riding along on
        it) overwrote the own carrier's position and callsign - and a
        commander without a carrier got a stranger's carrier as their own.
        The own carrier is known by its CarrierID (= MarketID) from
        CarrierLocation / CarrierStats, which the game writes for owners at
        every login. Without that ID nothing but CarrierLocation counts.
        """
        if ev == "CarrierLocation":
            if entry.get("CarrierType", "FleetCarrier") != "FleetCarrier":
                return False             # squadron carrier, not the own one
            if entry.get("CarrierID"):
                self.set_meta("carrier_market_id", entry["CarrierID"])
            return True
        own = self.get_meta("carrier_market_id")
        mid = entry.get("MarketID")
        if ev == "CarrierJump" and not mid:
            mid = self._dock_market_id     # on foot aboard: no MarketID
        if own and mid:
            return str(mid) == str(own)
        if not own and ev == "Docked":
            cs = self.get_meta("carrier_callsign")
            return bool(cs) and entry.get("StationName") == cs
        return False

    def _note_dock(self, ev: str, entry: dict) -> None:
        """Remember where the commander is docked (for CarrierJump on foot),
        and whether it is a fleet carrier (4.12: no surface while aboard)."""
        if ev == "Docked" or (ev == "Location" and entry.get("Docked")):
            self._dock_market_id = entry.get("MarketID")
            self._dock_carrier = entry.get("StationType") == "FleetCarrier"
        elif ev in ("Undocked", "FSDJump", "Died", "LoadGame", "Shutdown") or (
                ev == "Location" and not entry.get("Docked")):
            self._dock_market_id = None
            self._dock_carrier = False

    def set_carrier(self, name: str, id64: Optional[int] = None,
                    coords: Optional[Sequence[float]] = None,
                    callsign: Optional[str] = None,
                    label: Optional[str] = None,
                    ts: Optional[str] = None) -> None:
        """
        Remember where the fleet carrier is parked. ts is the journal time of
        the event: an event older than the one stored is ignored.

        20.12.2026: after a journal rewrite (the game lost the newest part of
        the journal) a replay of older journals ended on yesterday's carrier
        position and stored it over today's - the newest file no longer had
        the event that would have put it right again.
        """
        if not name:
            return
        if ts:
            if (self.get_meta(CARRIER_EVENT_TS) or "") > ts:
                return
            self.set_meta(CARRIER_EVENT_TS, ts)
        if coords is None:
            row = self.system(name)
            if row and row["x"] is not None:
                coords = (row["x"], row["y"], row["z"])
            elif id64:
                try:
                    coords = decode_id64(id64)["center"]
                except Exception:
                    coords = None
        self.set_meta("carrier_system", name)
        if id64:
            self.set_meta("carrier_id64", id64)
        if coords:
            self.set_meta("carrier_pos", ",".join("%.5f" % c for c in coords))
        if callsign:
            self.set_meta("carrier_callsign", callsign)
        if label:
            self.set_meta("carrier_name", label)
        self.set_meta("carrier_updated", _now())

    def get_carrier(self) -> Optional[Dict[str, object]]:
        """The own carrier from meta: system, coordinates (from the systems
        table if not stored), id64, callsign, name, last update - or None."""
        nm = self.get_meta("carrier_system")
        if not nm:
            return None
        pos = self.get_meta("carrier_pos")
        coords = None
        if pos:
            try:
                coords = tuple(float(v) for v in pos.split(","))
            except ValueError:
                coords = None
        if coords is None:
            row = self.system(nm)
            if row and row["x"] is not None:
                coords = (row["x"], row["y"], row["z"])
        i = self.get_meta("carrier_id64")
        return {"system": nm, "coords": coords,
                "id64": int(i) if i else None,
                "callsign": self.get_meta("carrier_callsign"),
                "name": self.get_meta("carrier_name"),
                "updated": self.get_meta("carrier_updated")}

    # -------------------------------------------------------------- spheres
    def record_sphere(self, center: Sequence[float], radius: float,
                      label: Optional[str], origin: str = "free") -> int:
        """Store a survey sphere in the history. Returns its id."""
        cur = self.cx.execute(
            "SELECT id FROM spheres WHERE ABS(cx-?)<0.01 AND ABS(cy-?)<0.01 "
            "AND ABS(cz-?)<0.01 AND ABS(radius-?)<0.01",
            (center[0], center[1], center[2], radius)).fetchone()
        if cur:
            return cur["id"]
        c = self.cx.execute(
            "INSERT INTO spheres(label,cx,cy,cz,radius,origin,started) "
            "VALUES (?,?,?,?,?,?,?)",
            (label, center[0], center[1], center[2], radius, origin, _now()))
        self.cx.commit()
        return c.lastrowid

    def close_sphere(self, sphere_id: int) -> None:
        """Mark a survey sphere as closed now."""
        self.cx.execute("UPDATE spheres SET closed=? WHERE id=?", (_now(), sphere_id))
        self.cx.commit()

    def list_spheres(self) -> List[sqlite3.Row]:
        """All survey spheres, oldest first."""
        return self.cx.execute("SELECT * FROM spheres ORDER BY id").fetchall()

    @staticmethod
    def _lens_volume(r1: float, r2: float, d: float) -> float:
        """Volume shared by two spheres."""
        if d >= r1 + r2:
            return 0.0
        if d <= abs(r1 - r2):
            return 4.0 / 3.0 * math.pi * min(r1, r2) ** 3
        return (math.pi * (r1 + r2 - d) ** 2
                * (d * d + 2 * d * r2 - 3 * r2 * r2 + 2 * d * r1
                   + 6 * r1 * r2 - 3 * r1 * r1) / (12.0 * d))

    def sphere_overlap(self, center: Sequence[float], radius: float,
                       exclude_id: Optional[int] = None) -> Dict[str, object]:
        """
        How much does a planned sphere repeat previous work?
        Volume share plus the number of systems already visited inside it.
        """
        own = 4.0 / 3.0 * math.pi * radius ** 3
        worst = None
        union = 0.0
        for r in self.list_spheres():
            if exclude_id is not None and r["id"] == exclude_id:
                continue
            d = math.dist((r["cx"], r["cy"], r["cz"]), tuple(center))
            v = self._lens_volume(radius, r["radius"], d)
            if v <= 0:
                continue
            union += v
            if worst is None or v > worst[1]:
                worst = (r, v, d)
        rows = self.sphere(center, radius)
        visited = sum(1 for x in rows if x["visited"])
        return {
            "volume_pct": min(100.0, 100.0 * union / own) if own else 0.0,
            "worst_pct": (100.0 * worst[1] / own) if worst else 0.0,
            "worst_label": (worst[0]["label"] or "sphere %d" % worst[0]["id"]) if worst else None,
            "worst_distance": worst[2] if worst else None,
            "known": len(rows),
            "visited": visited,
            "clear_distance": radius * 2.0,
        }

    # ------------------------------------------------------------ route ticks
    def set_route_done(self, sys_id64: int, body_id: int, done: bool) -> None:
        """
        Remember that a body has been worked, so ticks survive a restart.

        Kept per body rather than as a session list: you often leave a system
        half finished, fly elsewhere and come back days later, and the ticks
        have to still be there when you do.
        """
        self.cx.execute(
            "UPDATE bodies SET route_done=?, route_done_ts=? "
            "WHERE sys_id64=? AND body_id=?",
            (1 if done else 0, _now() if done else None, sys_id64, body_id))
        self.cx.commit()

    def route_done_of(self, sys_id64: int) -> Set[int]:
        """Body ids of a system that the in-system route marked as done."""
        return {r[0] for r in self.cx.execute(
            "SELECT body_id FROM bodies WHERE sys_id64=? AND route_done=1",
            (sys_id64,))}

    def clear_route_done(self, sys_id64: int) -> int:
        """Reset the route's done marks of a system; returns how many."""
        cur = self.cx.execute(
            "UPDATE bodies SET route_done=0, route_done_ts=NULL "
            "WHERE sys_id64=? AND route_done=1", (sys_id64,))
        self.cx.commit()
        return cur.rowcount or 0

    def systems_part_done(self) -> List[sqlite3.Row]:
        """Systems left part-worked - useful when deciding where to go back to."""
        return self.cx.execute(
            "SELECT s.name, s.id64, COUNT(*) done FROM bodies b "
            "JOIN systems s ON s.id64 = b.sys_id64 "
            "WHERE b.route_done=1 GROUP BY b.sys_id64 ORDER BY done DESC"
        ).fetchall()

    # --------------------------------------------------------------- mining
    # Signal types that are neither biological nor geological are mining
    # materials: a ring scan reports "Platinum x3", "Low Temp. Diamonds x5"
    # and so on. Worth keeping - finding a good ring again months later is
    # otherwise a matter of remembering where you were.
    def _store_hotspots(self, sys_id64: int, entry: dict) -> None:
        body_id = entry.get("BodyID")
        name = entry.get("BodyName") or ""
        if body_id is None or "Ring" not in name:
            return
        ring_class = None
        row = self.cx.execute(
            "SELECT ring_classes FROM bodies WHERE sys_id64=? AND body_id=?",
            (sys_id64, body_id)).fetchone()
        if row:
            ring_class = row["ring_classes"]
        for sig in entry.get("Signals") or []:
            t = hotspot_material(sig.get("Type") or "")
            if not t or "Biological" in t or "Geological" in t:
                continue
            self.cx.execute(
                "INSERT OR REPLACE INTO hotspots(sys_id64,body_id,body_name,"
                "material,label,count,ring_class,found) VALUES (?,?,?,?,?,?,?,?)",
                (sys_id64, body_id, name, t, sig.get("Type_Localised") or t,
                 int(sig.get("Count") or 0), ring_class, _now()))
        self.cx.commit()

    # ------------------------------------------------------------ signal atlas
    @staticmethod
    def signal_kind(sig_type: str) -> Tuple[str, str]:
        """Journal signal type -> (kind, readable label)."""
        t = sig_type or ""
        if "PlanetaryMiningLocation" in t:
            return "mining_location", "Planetary mining location"
        if t.startswith("$SAA_SignalType_"):
            k = t[len("$SAA_SignalType_"):].rstrip(";")
            return k.lower(), k
        return t.strip("$;").lower(), t.strip("$;")

    def _sig_put(self, sys_id64: int, body_id: int, body_name: Optional[str],
                 kind: str, label: str, count: int) -> None:
        self.cx.execute(
            "INSERT OR REPLACE INTO signals(sys_id64,body_id,body_name,kind,label,"
            "count,found) VALUES (?,?,?,?,?,?,?)",
            (sys_id64, body_id, body_name, kind, label, max(1, int(count or 1)),
             _now()))

    def _store_signals(self, sys_id64: int, entry: dict) -> None:
        """Body signals and DSS genera - everything except ring hotspots."""
        body_id = entry.get("BodyID")
        name = entry.get("BodyName") or ""
        if body_id is None or "Ring" in name:
            return
        for sig in entry.get("Signals") or []:
            t = sig.get("Type") or ""
            if not t:
                continue
            kind, label = self.signal_kind(t)
            self._sig_put(sys_id64, body_id, name, kind,
                          sig.get("Type_Localised") or label, sig.get("Count") or 1)
        for g in entry.get("Genuses") or []:
            genus = g.get("Genus_Localised") or g.get("Genus") or ""
            if genus:
                self._sig_put(sys_id64, body_id, name, "genus:" + genus, genus, 1)
        self.cx.commit()

    def _store_codex(self, entry: dict) -> None:
        """Geology/anomaly sites and Brain Trees from the codex."""
        a = entry.get("SystemAddress")
        label = entry.get("Name_Localised") or ""
        sub = entry.get("SubCategory_Localised") or ""
        if not a or not label:
            return
        if "Organic" in sub and "Brain Tree" not in label:
            return              # ordinary species are covered by ScanOrganic
        cat = entry.get("Category_Localised") or ""
        if ("Astronomical" in cat or "Stellar" in cat) and not any(
                w in label for w in ("Cloud", "Nebula", "Lagrange", "Anomal")):
            return              # planet and star classes, not sites
        body_id = entry.get("BodyID")
        self._sig_put(a, body_id if body_id is not None else -1,
                      entry.get("BodyName"), "codex:" + label, label, 1)
        self.cx.commit()

    def _store_fss_signal(self, entry: dict) -> bool:
        """Non-human signal sources and other rare system signals."""
        a = entry.get("SystemAddress")
        uss = entry.get("USSType") or ""
        st = entry.get("SignalType") or ""
        name = entry.get("SignalName_Localised") or entry.get("SignalName") or ""
        if not a:
            return False
        if "NonHuman" in uss:
            label = entry.get("USSType_Localised") or "Non-Human signal source"
            self._sig_put(a, -1, None, "uss:nonhuman", label, 1)
        elif st in ("Titan", "Codex"):
            # not by name: fleet carriers are called "Guardian of ..." too;
            # Guardian and Thargoid sites report as body signals instead
            self._sig_put(a, -1, None, "site:" + (name or st), name or st, 1)
        else:
            return False
        self.cx.commit()
        return True

    # Surface sites the journal never reports: they are found with the SRV
    # wave scanner and leave no event. The pickup is the only trace, so the
    # body is marked from what was collected there. Internal names: Thargoid
    # material is "unknown..." / "tg_..." (Sensor Fragment = unknownenergysource),
    # Guardian material "guardian_..." / "ancient...".
    @staticmethod
    def site_from_material(mat: str) -> Optional[Tuple[str, str]]:
        """A surface site the journal never reports, from what was picked up
        there: (key, label) for Thargoid or Guardian material, else None."""
        m = (mat or "").lower()
        if m.startswith(("unknown", "tg_")):
            return "site:nonhuman", "Non-human site (from pickup)"
        if m.startswith(("guardian_", "ancient")):
            return "site:guardian", "Guardian site (from pickup)"
        return None

    def _store_material(self, entry: dict) -> bool:
        a = self._here_sys or entry.get("SystemAddress")
        mat = entry.get("Name")
        if not a or not mat:
            return False
        site = self.site_from_material(mat)
        if site and self._here_body:
            r = self.cx.execute("SELECT body_id FROM bodies WHERE sys_id64=? AND "
                                "name=?", (a, self._here_body)).fetchone()
            self._sig_put(a, r[0] if r else -1, self._here_body, site[0], site[1], 1)
        self.cx.execute(
            "INSERT OR IGNORE INTO material_finds(ts,sys_id64,body_name,material,"
            "label,category,count) VALUES (?,?,?,?,?,?,?)",
            (entry.get("timestamp") or _now(), a, self._here_body, mat,
             entry.get("Name_Localised") or mat.capitalize(),
             entry.get("Category"), int(entry.get("Count") or 1)))
        self.cx.commit()
        return True

    def signal_kinds(self) -> List[Dict[str, object]]:
        """Every signal kind seen, with how many bodies carry it."""
        out = []
        for r in self.cx.execute(
                "SELECT kind, MAX(label) label, COUNT(*) bodies, SUM(count) total "
                "FROM signals GROUP BY kind ORDER BY total DESC"):
            out.append({"kind": r["kind"], "label": r["label"],
                        "bodies": r["bodies"], "total": r["total"]})
        return out

    def material_kinds(self) -> List[Dict[str, object]]:
        """Every material found, with label, category, how many places and the
        total collected - for the atlas."""
        out = []
        for r in self.cx.execute(
                "SELECT material, MAX(label) label, MAX(category) category, "
                "COUNT(DISTINCT sys_id64 || '/' || IFNULL(body_name,'')) places, "
                "SUM(count) total FROM material_finds GROUP BY material "
                "ORDER BY category, label"):
            out.append({"material": r["material"], "label": r["label"],
                        "category": r["category"], "places": r["places"],
                        "total": r["total"]})
        return out

    def _with_dist(self, rows, near) -> List[Dict[str, object]]:
        out = []
        for r in rows:
            d = None
            if near is not None and r["x"] is not None:
                d = math.dist((r["x"], r["y"], r["z"]), tuple(near))
            out.append(dict(r, dist=d))
        out.sort(key=lambda h: (h["dist"] if h["dist"] is not None else 1e9,
                                -(h.get("count") or 0)))
        return out

    def find_signals(self, kind: Optional[str] = None,
                     near: Optional[Sequence[float]] = None,
                     limit: int = 40) -> List[Dict[str, object]]:
        """Bodies (or systems) carrying a signal kind, nearest first."""
        sql = ("SELECT g.kind, g.label, g.count, g.body_name, g.body_id, "
               "s.name sys_name, g.sys_id64, s.x, s.y, s.z FROM signals g "
               "LEFT JOIN (SELECT id64, name, x, y, z, MAX(quality) q FROM systems GROUP BY id64) s "
               "ON s.id64 = g.sys_id64")
        args: List[object] = []
        if kind:
            sql += " WHERE g.kind = ?"
            args.append(kind)
        else:
            # 20.12.2026: since the game update of 07.09.2026 nearly every planet reports a
            # planetary mining location - in "all" they buried biology, geology and the sites;
            # picked on their own they still show
            sql += " WHERE g.kind <> 'mining_location'"
        rows = self._with_dist(self.cx.execute(sql, args).fetchall(), near)
        for r in rows:
            r["system"] = r["sys_name"] or str(r["sys_id64"])
        return rows[:limit]

    def find_materials(self, material: Optional[str] = None,
                       near: Optional[Sequence[float]] = None,
                       limit: int = 40) -> List[Dict[str, object]]:
        """Places where a material was picked up, nearest first."""
        sql = ("SELECT m.material, MAX(m.label) label, MAX(m.category) category, "
               "m.body_name, m.sys_id64, s.name sys_name, s.x, s.y, s.z, "
               "SUM(m.count) count, MAX(m.ts) last FROM material_finds m "
               "LEFT JOIN (SELECT id64, name, x, y, z, MAX(quality) q FROM systems GROUP BY id64) s "
               "ON s.id64 = m.sys_id64")
        args: List[object] = []
        if material:
            sql += " WHERE m.material = ?"
            args.append(material)
        sql += " GROUP BY m.material, m.sys_id64, m.body_name"
        rows = self._with_dist(self.cx.execute(sql, args).fetchall(), near)
        for r in rows:
            r["system"] = r["sys_name"] or str(r["sys_id64"])
        return rows[:limit]

    # finds on the ground worth coming back to (surface marks with a position)
    FIND_KINDS = (("codex", "codex finds"), ("bio_analyse", "biology analysed"),
                  ("settlement", "settlements"), ("screenshot", "screenshots / waypoints"))

    def find_kinds(self) -> List[Dict[str, object]]:
        """How many places of each kind of ground find are recorded."""
        have = {r[0]: r[1] for r in self.cx.execute(
            "SELECT kind, COUNT(DISTINCT sys_id64 || '/' || body_name || '/' || label) "
            "FROM surface_marks WHERE kind IN (%s) GROUP BY kind"
            % ",".join("?" * len(self.FIND_KINDS)), [k for k, _l in self.FIND_KINDS])}
        return [{"kind": k, "label": l, "places": have.get(k, 0)}
                for k, l in self.FIND_KINDS if have.get(k)]

    def find_marks(self, kind: Optional[str] = None,
                   near: Optional[Sequence[float]] = None,
                   limit: int = 40, text: Optional[str] = None) -> List[Dict[str, object]]:
        """
        Ground finds, one row per thing per body (the latest position), nearest
        system first. Codex entries of the same thing on the same body - the
        game logs one per sighting - count as one place with a count.
        """
        kinds = [kind] if kind else [k for k, _l in self.FIND_KINDS]
        sql = ("SELECT m.kind, m.label, MAX(m.detail) detail, m.body_name, m.sys_id64, "
               "s.name sys_name, s.x, s.y, s.z, COUNT(*) count, MAX(m.ts) last, "
               "m.lat, m.lon FROM surface_marks m "
               "LEFT JOIN (SELECT id64, name, x, y, z, MAX(quality) q FROM systems "
               "GROUP BY id64) s ON s.id64 = m.sys_id64 WHERE m.kind IN (%s)"
               % ",".join("?" * len(kinds)))
        args: List[object] = list(kinds)
        if text:
            sql += " AND (m.label LIKE ? OR m.body_name LIKE ? OR m.detail LIKE ?)"
            args += ["%" + text + "%"] * 3
        sql += " GROUP BY m.kind, m.sys_id64, m.body_name, m.label"
        rows = self._with_dist(self.cx.execute(sql, args).fetchall(), near)
        for r in rows:
            r["system"] = r["sys_name"] or str(r["sys_id64"])
        return rows[:limit]

    def hotspot_materials(self) -> List[sqlite3.Row]:
        """Every material seen, with how many rings carry it."""
        return self.cx.execute(
            "SELECT material, label, COUNT(*) rings, SUM(count) spots "
            "FROM hotspots GROUP BY material ORDER BY spots DESC").fetchall()

    def find_hotspots(self, material: Optional[str] = None,
                      near: Optional[Sequence[float]] = None,
                      limit: int = 40) -> List[Dict[str, object]]:
        """
        Rings carrying a material, nearest first.

        Distance is from the given point when the system's coordinates are
        known; rings in systems we have no position for still come back, just
        without one, rather than being dropped.
        """
        sql = ("SELECT h.*, s.name sys_name, s.x, s.y, s.z FROM hotspots h "
               "LEFT JOIN (SELECT id64, name, x, y, z, MAX(quality) q FROM systems "
               "GROUP BY id64) s ON s.id64 = h.sys_id64")
        args: List[object] = []
        if material:
            sql += " WHERE h.material = ?"
            args.append(material)
        out: List[Dict[str, object]] = []
        for r in self.cx.execute(sql, args):
            d = None
            if near is not None and r["x"] is not None:
                d = math.dist((r["x"], r["y"], r["z"]), tuple(near))
            out.append({
                "system": r["sys_name"] or str(r["sys_id64"]),
                "body": r["body_name"],
                "material": r["label"] or r["material"],
                "count": r["count"],
                "ring_class": (r["ring_class"] or "").replace("eRingClass_", ""),
                "dist": d,
            })
        out.sort(key=lambda h: (h["dist"] if h["dist"] is not None else 1e9,
                                -h["count"]))
        return out[:limit]

    def bodies_without_physics(self) -> List[Tuple[int, int]]:
        """5.0: (system, body) of the stars and planets that were stored without
        their physics (no radius and no axial tilt) - e.g. from a source that
        knew only the orbit. Their moons are placed without the equator then."""
        return [(r[0], r[1]) for r in self.cx.execute(
            "SELECT sys_id64, body_id FROM bodies WHERE kind IN ('Star','Planet') "
            "AND radius IS NULL AND axial_tilt IS NULL")]

    def fill_missing_physics(self, entries: Iterable[dict]) -> int:
        """5.0: take the physics of older Scan lines (journal or EDDiscovery's
        archive) into body rows - only into columns that are still empty, a
        value already stored is never overwritten. Returns the rows filled."""
        n = 0
        for e in entries:
            a, bid = e.get("SystemAddress"), e.get("BodyID")
            if a is None or bid is None:
                continue
            vals = {k: v for k, v in _scan_physics(e).items() if v is not None}
            if not vals:
                continue
            cur = self.cx.execute(
                "UPDATE bodies SET %s WHERE sys_id64=? AND body_id=? AND (%s)" % (
                    ",".join("%s=COALESCE(%s,?)" % (k, k) for k in vals),
                    " OR ".join("%s IS NULL" % k for k in vals)),
                list(vals.values()) + [a, bid])
            n += cur.rowcount
        self.cx.commit()
        return n

    def star_class_of(self, sys_id64: Any) -> Optional[str]:
        """KOMFORT: the class of a system's main star, read only: the system row's (journal, NavRoute, EDSM)
        first, else the arrival star's scan; None when unknown."""
        if not sys_id64:
            return None
        row = self.cx.execute("SELECT star_class FROM systems WHERE id64=? AND star_class IS NOT NULL "
                              "AND star_class != '' LIMIT 1", (sys_id64,)).fetchone()
        if row is None:
            row = self.cx.execute("SELECT star_type FROM bodies WHERE sys_id64=? AND kind='Star' "
                                  "AND star_type IS NOT NULL AND IFNULL(arrival_ls, 0) < 0.01 LIMIT 1",
                                  (sys_id64,)).fetchone()
        return row[0] if row else None

    def bodies_of(self, sys_id64: int) -> List[sqlite3.Row]:
        """The shared body rows of a system (no commander view)."""
        return self.cx.execute("SELECT * FROM bodies WHERE sys_id64=?",
                               (sys_id64,)).fetchall()

    def bio_training_rows(self) -> List[sqlite3.Row]:
        """Every body with analysed species - what biopredict learns from."""
        return self.cx.execute(
            "SELECT * FROM bodies WHERE bio_species IS NOT NULL").fetchall()

    # --------------------------------------------------------- source coverage
    EXTERNAL_SOURCES = ("EDDiscovery", "Spansh", "EDSM")

    def source_coverage(self, center: Sequence[float], radius: float
                        ) -> Dict[str, object]:
        """
        How well do the public databases agree about this region?

        A system that only one of three sources knows is a symptom of thin
        reporting - and thin reporting is exactly where undiscovered systems
        hide. The disagreement rate is therefore a usable prospecting signal.
        """
        rows = self.sphere(center, radius)
        by_count = {0: 0, 1: 0, 2: 0, 3: 0}
        per_source = {k: 0 for k in self.EXTERNAL_SOURCES}
        only_one = []
        for r in rows:
            have = {v for v in (r["sources"] or "").split(",") if v}
            ext = have & set(self.EXTERNAL_SOURCES)
            for e in ext:
                per_source[e] += 1
            by_count[min(3, len(ext))] = by_count.get(min(3, len(ext)), 0) + 1
            if len(ext) == 1:
                only_one.append(r["name"])
        total = len(rows)
        seen_ext = total - by_count[0]
        return {
            "total": total,
            "per_source": per_source,
            "by_count": by_count,
            "disagreement_pct": (100.0 * by_count[1] / seen_ext) if seen_ext else 0.0,
            "journal_only": by_count[0],
            "only_one_examples": only_one[:5],
        }

    # ---------------------------------------------------------------- reports
    def earnings(self) -> Dict[str, object]:
        """
        What the survey has actually paid, split by what earned it.

        Worth knowing because the two are nowhere near equal: on the test
        data 142 bodies of exploration data sold for 4.5 M, while 14
        biological samples from the same trip made 114 M. Per unit of effort
        bio is an order of magnitude ahead, which is a strong argument for
        keeping the "has bio or geo signals" filter on.
        """
        rows = self.cx.execute(
            "SELECT kind, SUM(base) b, SUM(bonus) o, SUM(total) t, "
            "SUM(bodies) n, COUNT(*) c FROM earnings GROUP BY kind").fetchall()
        out: Dict[str, object] = {"exploration": None, "organic": None,
                                  "total": 0, "sales": 0}
        for r in rows:
            out[r["kind"]] = {"base": r["b"] or 0, "bonus": r["o"] or 0,
                              "total": r["t"] or 0, "units": r["n"] or 0,
                              "sales": r["c"]}
            out["total"] += r["t"] or 0
            out["sales"] += r["c"]
        return out

    def lifetime(self) -> Dict[str, object]:
        """
        Totals across everything the plugin has ever recorded.

        Distance flown is summed over consecutive visited systems ordered by
        when they were first visited - an approximation, but it is the only
        figure available without keeping a separate flight log, and it is
        right to within the odd out-of-order jump.
        """
        def q(s, *a):
            return self.cx.execute(s, a).fetchone()[0]
        fid = self.view_fid(PLAN)
        if fid:
            return self._lifetime_of(fid)
        rows = self.cx.execute(
            "SELECT x, y, z FROM systems WHERE visited=1 AND x IS NOT NULL "
            "ORDER BY visited_ts").fetchall()
        ly = 0.0
        for a, b in zip(rows, rows[1:]):
            d = math.dist((a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"]))
            if d < 500.0:            # ignore carrier hops and session gaps
                ly += d
        first = self.cx.execute(
            "SELECT MIN(first_seen) FROM systems").fetchone()[0]
        return {
            "systems_visited": q("SELECT COUNT(*) FROM systems WHERE visited=1"),
            "systems_known": q("SELECT COUNT(*) FROM systems"),
            "jumps_ly": ly,
            "bodies": q("SELECT COUNT(*) FROM bodies"),
            "mapped": q("SELECT COUNT(*) FROM bodies WHERE mapped=1"),
            "first_discoveries": q(
                "SELECT COUNT(*) FROM bodies WHERE was_discovered=0"),
            "first_mapped": q("SELECT COUNT(*) FROM bodies WHERE was_mapped=0 "
                              "AND mapped=1"),
            "bio_sampled": q("SELECT COUNT(*) FROM bodies WHERE organics>0"),
            "boxels_closed": q("SELECT COUNT(*) FROM boxels WHERE complete=1"),
            "not_there": q("SELECT COUNT(*) FROM absent"),
            "spheres": q("SELECT COUNT(*) FROM spheres"),
            "since": first or "?",
        }

    def _lifetime_of(self, fid: str) -> Dict[str, object]:
        """lifetime() for one commander (C1): their visits, scans and finds;
        boxels, absent names and spheres stay shared survey knowledge."""
        def q(s, *a):
            return self.cx.execute(s, a).fetchone()[0]
        rows = self.cx.execute(
            "SELECT s.x, s.y, s.z FROM cmdr_systems c JOIN systems s ON s.id64=c.sys_id64 "
            "WHERE c.fid=? AND c.visited_ts IS NOT NULL AND s.x IS NOT NULL "
            "ORDER BY c.visited_ts", (fid,)).fetchall()
        ly = 0.0
        for a, b in zip(rows, rows[1:]):
            d = math.dist((a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"]))
            if d < 500.0:
                ly += d
        others = [c for c in self.commanders() if c["fid"] != fid and c["systems"]]
        return {
            "commander": self.commander_name(fid) or fid,
            "also": [(c["name"] or c["fid"], c["systems"]) for c in others],
            "systems_visited": q("SELECT COUNT(*) FROM cmdr_systems WHERE fid=? "
                                 "AND visited_ts IS NOT NULL", fid),
            "systems_known": q("SELECT COUNT(*) FROM systems"),
            "jumps_ly": ly,
            "bodies": q("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? AND scanned=1", fid),
            "mapped": q("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? AND mapped=1", fid),
            "first_discoveries": q("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? "
                                   "AND was_discovered=0", fid),
            "first_mapped": q("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? "
                              "AND was_mapped=0 AND mapped=1", fid),
            "bio_sampled": q("SELECT COUNT(*) FROM cmdr_bodies WHERE fid=? AND organics>0", fid),
            "boxels_closed": q("SELECT COUNT(*) FROM boxels WHERE complete=1"),
            "not_there": q("SELECT COUNT(*) FROM absent"),
            "spheres": q("SELECT COUNT(*) FROM spheres"),
            "since": q("SELECT MIN(visited_ts) FROM cmdr_systems WHERE fid=?", fid) or "?",
        }

    def stats(self) -> Dict[str, int]:
        """Counts for the log and the self test: systems by quality, visited,
        bodies, mapped and more."""
        def q(s, *a):
            return self.cx.execute(s, a).fetchone()[0]
        return {
            "systems": q("SELECT COUNT(*) FROM systems"),
            "visited": q("SELECT COUNT(*) FROM systems WHERE visited=1"),
            "exact_journal": q("SELECT COUNT(*) FROM systems WHERE quality>=?", Q_JOURNAL),
            "exact_external": q("SELECT COUNT(*) FROM systems WHERE quality=?", Q_EXTERNAL),
            "confirmed_only": q("SELECT COUNT(*) FROM systems WHERE quality<=?", Q_CONFIRMED),
            "bodies": q("SELECT COUNT(*) FROM bodies"),
            "mapped": q("SELECT COUNT(*) FROM bodies WHERE mapped=1"),
            "first_discoveries": q("SELECT COUNT(*) FROM bodies WHERE was_discovered=0"),
            "negative_cache": q("SELECT COUNT(*) FROM absent"),
            "boxels": q("SELECT COUNT(*) FROM boxels"),
            "boxels_closed": q("SELECT COUNT(*) FROM boxels WHERE complete=1"),
            "sectors": q("SELECT COUNT(*) FROM sectors"),
        }

    # -------------------------------------------------------------- migration
    def import_neareststars(self, path: str) -> Tuple[int, int]:
        """Import the old plugin's neareststars.json at external quality;
        returns (imported, skipped)."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        rows = data.get("Nearest", []) if isinstance(data, dict) else []
        ok = skipped = 0
        for s in rows:
            try:
                nm = str(s["Name"]).strip()
                if not nm:
                    skipped += 1
                    continue
                self.upsert(nm, float(s["X"]), float(s["Y"]), float(s["Z"]),
                            id64=s.get("id64"), quality=Q_EXTERNAL,
                            source="neareststars.json", commit=False)
                ok += 1
            except (KeyError, TypeError, ValueError):
                skipped += 1
        self.cx.commit()
        return ok, skipped

    def import_survey_state(self, path: str) -> Tuple[int, int]:
        """Import the old plugin's survey_state.json (pending, all and visited
        systems); returns (systems, visited)."""
        with open(path, "r", encoding="utf-8") as f:
            st = json.load(f)
        ok = 0
        for s in st.get("pending_systems", []):
            self.upsert(s.get("name"), s.get("x"), s.get("y"), s.get("z"),
                        id64=s.get("id64"), quality=Q_EXTERNAL,
                        source="survey_state", commit=False)
            ok += 1
        for s in (st.get("all_systems") or {}).values():
            self.upsert(s.get("name"), s.get("x"), s.get("y"), s.get("z"),
                        id64=s.get("id64"), quality=Q_EXTERNAL,
                        source="survey_state", commit=False)
            ok += 1
        vis = 0
        for nm in st.get("visited_names", []):
            self.upsert(nm, quality=Q_UNKNOWN, source="survey_state",
                        visited=True, commit=False)
            vis += 1
        self.cx.commit()
        return ok, vis

    # Lines processed per lock acquisition during a replay. Small enough that
    # anything else waiting for the database (EDMC's main thread delivering a
    # live journal event, the UI refresh) gets in within a few milliseconds.
    REPLAY_CHUNK = 200
    REPLAY_SLICE = 0.04     # seconds of work per lock hold
    REPLAY_PAUSE = 0.003    # seconds the lock is left free in between

    def import_journals(self, journal_dir: str, max_files: int = 0,
                        progress=None, lock=None) -> Dict[str, int]:
        """
        Replay existing journal files. Purely additive; the files are never
        modified. progress(done, total, filename) is called once per file.

        lock: the lock that guards this connection. When given, it is taken
        per chunk of REPLAY_CHUNK lines and released in between - never for
        the whole replay. A full replay takes about a minute, and in 4.1.0
        holding the lock that long froze EDMC's start-up for the same time.
        """
        import contextlib
        import glob
        guard = lock if lock is not None else contextlib.nullcontext()
        files = sorted(set(glob.glob(os.path.join(journal_dir, "Journal.*.log"))
                           + glob.glob(os.path.join(journal_dir, "Journal_*.log"))))
        if max_files:
            files = files[-max_files:]
        res = {"files": len(files), "events": 0, "lines": 0, "errors": 0}
        ctx: Tuple[Optional[str], Optional[str]] = (None, None)   # replay's commander
        # LM1: the deaths the replay met (commander, time) and the minutes it read
        seen: Tuple[Set[Tuple[Any, str]], Set[str]] = (set(), set())
        for i, fn in enumerate(files, 1):
            if progress:
                try:
                    progress(i, len(files), os.path.basename(fn))
                except Exception:
                    pass
            try:
                # file I/O outside the lock
                with open(fn, "r", encoding="utf-8", errors="replace") as f:
                    lines = [ln.strip() for ln in f]
            except OSError:
                res["errors"] += 1
                continue
            lines = [ln for ln in lines if ln]
            pos = 0
            while pos < len(lines):
                with guard:
                    # C1: the replay follows the commanders in the files; the
                    # live commander (EDMC) is put back after every chunk, so
                    # an event arriving in between is never filed under the
                    # commander of an old journal - nor the other way round
                    live = (self.fid, self.fid_name)
                    self.fid, self.fid_name = ctx
                    # at most REPLAY_CHUNK lines and at most REPLAY_SLICE seconds
                    t_end = time.perf_counter() + self.REPLAY_SLICE
                    stop = min(pos + self.REPLAY_CHUNK, len(lines))
                    while pos < stop:
                        res["lines"] += 1
                        self._replay_line(lines[pos], res, seen)
                        pos += 1
                        if time.perf_counter() > t_end:
                            break
                    ctx = (self.fid, self.fid_name)
                    self.fid, self.fid_name = live
                    self.cx.commit()
                if lock is not None:
                    # Python locks are not fair: without a real pause this
                    # thread takes the lock straight back and a waiting
                    # thread can starve for seconds.
                    time.sleep(self.REPLAY_PAUSE)
        with guard:
            res["false_losses"] = self.repair_false_losses(*seen)
        return res

    def _replay_line(self, line: str, res: Dict[str, int], seen: Tuple[Set[Tuple[Any, str]], Set[str]]) -> None:
        """One journal line of a replay; notes its minute and a death (LM1)."""
        try:
            entry = json.loads(line)
            res["events"] += self.ingest_journal_event(entry)
        except Exception:
            res["errors"] += 1
            return
        ts = entry.get("timestamp")
        if isinstance(ts, str):
            seen[1].add(ts[:16])
            if entry.get("event") == "Died":
                seen[0].add((self.fid, ts))


# journal event -> its handler in SystemDB (4.12)
_INGEST = {
    "FSDJump": SystemDB._ing_arrival,
    "Location": SystemDB._ing_arrival,
    "CarrierJump": SystemDB._ing_arrival,
    "FSDTarget": SystemDB._ing_fsd_target,
    "StartJump": SystemDB._ing_start_jump,
    "NavRoute": SystemDB._ing_navroute,
    "Route": SystemDB._ing_navroute,
    "FSSDiscoveryScan": SystemDB._ing_fss_discovery,
    "FSSAllBodiesFound": SystemDB._ing_fss_all_found,
    "Scan": SystemDB._ing_scan,
    "ScanBaryCentre": SystemDB._ing_scan,
    "SAAScanComplete": SystemDB._ing_saa_complete,
    "SAASignalsFound": SystemDB._ing_body_signals,
    "FSSBodySignals": SystemDB._ing_body_signals,
    "ScanOrganic": SystemDB._ing_scan_organic,
    "CarrierLocation": SystemDB._ing_carrier_location,
    "CarrierStats": SystemDB._ing_carrier_stats,
    "Docked": SystemDB._ing_docked,
    "SellExplorationData": SystemDB._ing_sell_exploration,
    "MultiSellExplorationData": SystemDB._ing_sell_exploration,
    "SellOrganicData": SystemDB._ing_sell_organic,
    "CodexEntry": SystemDB._ing_codex,
    "FSSSignalDiscovered": SystemDB._ing_fss_signal,
    "MaterialCollected": SystemDB._ing_material,
    "MissionAccepted": SystemDB._ing_mission,
    "MissionCompleted": SystemDB._ing_mission,
    "MissionFailed": SystemDB._ing_mission,
    "MissionAbandoned": SystemDB._ing_mission,
}
