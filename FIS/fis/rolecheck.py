# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
ROLE CHECK (5.4): which modules a ship lacks for each of its roles.

One rule is a module-name prefix, a limpet function or a Loadout field; the
rules per role are our own wording (what a role needs, as the player base
knows it - see also ``fleet.LIMPET_FUNCS`` for the limpet controllers:
https://elite-dangerous.fandom.com/wiki/Limpet_Controllers). Each rule has a
level: required, recommended or useful.

What is checked: only the ship's last fitting (its Loadout) and, for the ship
flown now, the limpets in its hold (Cargo.json). What is NOT checked: numbers
or optimisation (power, shield strength, jump range, damage), hull-specific
rules (luxury cabins, fighter bay per hull) and power. A module no rule and
no name knows is counted as "not rated" and never turns a check into
"missing". Without a known fitting every check is "unknown", never "missing".

The ratings 0-5 of ``fleet.rate_loadout`` stay as they are; the check only
lists. Read only; no file, no network.
"""
import json
import logging
import math
import os
import re
import threading
import time
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from . import eddarchive, equipment, fleet
from .equipment import classify, fits_slot, item_key
from .live import parse_ts

log = logging.getLogger("fis.rolecheck")
ROLES = ("combat", "mining", "transport", "exploration", "passengers", "sar")
LEVELS = ("required", "recommended", "useful")
STALE_S = 30 * 86400           # a sale place older than this is shown as stale
MAX_SEEN = 3                   # sale places listed per check
EDD_OUTFIT_S = 6 * 3600        # EDD's outfitting lists are read again at most this often
EDD_RETRY_S = 60               # after a failed read the next one waits this long


class Rule(NamedTuple):
    """One check: id "<role>.<name>", level, kind and its argument."""
    id: str
    level: str
    kind: str
    arg: Tuple[str, ...]


_MINING_TOOLS = tuple(fleet._MINING) + ("hpt_miningtoolv2",)
_HANGAR = ("int_buggybay", "int_mkiilargebuggybay")
_FSD_ANY = ("int_hyperdrive",)


def _r(rid: str, level: str, kind: str, *arg: str) -> Rule:
    return Rule(rid, level, kind, tuple(arg))


RULES: Dict[str, Tuple[Rule, ...]] = {
    "exploration": (
        _r("exploration.scoop", "required", "module", "int_fuelscoop"),
        _r("exploration.dss", "required", "module", "int_detailedsurfacescanner"),
        _r("exploration.fsd_a", "recommended", "fsd_class", "5"),
        _r("exploration.fsd_eng", "recommended", "fsd_eng"),
        _r("exploration.afmu", "recommended", "module", "int_repairer"),
        _r("exploration.heatsink", "useful", "module", "hpt_heatsinklauncher"),
        _r("exploration.booster", "useful", "module", "int_guardianfsdbooster"),
        _r("exploration.hangar", "useful", "module", *_HANGAR),
    ),
    "mining": (
        _r("mining.tool", "required", "module", *_MINING_TOOLS),
        _r("mining.refinery", "required", "module", "int_refinery"),
        _r("mining.collector", "required", "limpet", "collector"),
        _r("mining.cargo", "required", "cargo_min", "1"),
        _r("mining.limpets", "required", "limpets_aboard"),
        _r("mining.prospector", "recommended", "limpet", "prospector"),
        _r("mining.pulsewave", "useful", "module", "hpt_mrascanner"),
        _r("mining.hangar", "useful", "module", *_HANGAR),
    ),
    "transport": (
        _r("transport.cargo", "required", "cargo_min", "8"),
        _r("transport.scoop", "useful", "module", "int_fuelscoop"),
    ),
    "combat": (
        _r("combat.weapon", "required", "weapon"),
        _r("combat.shield", "required", "module", "int_shieldgenerator"),
        _r("combat.booster", "recommended", "module", "hpt_shieldbooster"),
        _r("combat.hullreinf", "recommended", "module", "int_hullreinforcement"),
        _r("combat.heatsink", "useful", "module", "hpt_heatsinklauncher"),
    ),
    "passengers": (
        _r("passengers.cabin", "required", "module", "int_passengercabin"),
        _r("passengers.scoop", "useful", "module", "int_fuelscoop"),
    ),
    "sar": (
        _r("sar.function", "required", "limpet", "fuel transfer", "repair"),
        _r("sar.limpets", "required", "limpets_aboard"),
        _r("sar.scoop", "recommended", "module", "int_fuelscoop"),
        _r("sar.decon", "useful", "limpet", "decontamination", "hatch breaker"),
        _r("sar.collector", "useful", "limpet", "collector"),
        _r("sar.cargo", "useful", "cargo_min", "1"),
    ),
}

_NOT_WEAPON = tuple(fleet._UTILITY_NOT_WEAPON) + _MINING_TOOLS


def limpets_aboard(cargo: Optional[Dict[str, Any]], current: bool) -> Optional[int]:
    """Limpets in the hold from Cargo.json; None = not known (not the ship
    flown now, no file, or the SRV's hold)."""
    if not current or not isinstance(cargo, dict) or str(cargo.get("Vessel") or "").lower() == "srv":
        return None
    inv = cargo.get("Inventory")
    if not isinstance(inv, list):
        return None
    total = 0
    for it in inv:
        if isinstance(it, dict) and str(it.get("Name") or "").lower() == "drones":
            try:
                total += int(it.get("Count") or 0)
            except (TypeError, ValueError):
                continue
    return total


def _items(lo: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(slot, lower-case item) of every module."""
    return [(m.get("Slot") or "", (m.get("Item") or "").lower()) for m in lo.get("Modules") or []]


def _ok(have: List[str]) -> Tuple[str, List[str]]:
    return ("ok" if have else "missing"), have


def _names(items: List[str]) -> List[str]:
    return [fleet.module_name(i) for i in items]


def _st_module(rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    return _ok(_names([i for _s, i in _items(lo) if i.startswith(rule.arg)]))


def _st_weapon(_rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    return _ok(_names([i for s, i in _items(lo) if "Hardpoint" in s and not s.startswith("Tiny")
                       and not i.startswith(_NOT_WEAPON)]))


def _st_limpet(rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    have = [i for _s, i in _items(lo) if fleet.limpet_functions([i]) & set(rule.arg)]
    return _ok(_names(have))


def _st_cargo(rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    cargo = int(lo.get("CargoCapacity") or 0)
    return _ok(["%d t" % cargo] if cargo >= int(rule.arg[0]) else [])


def _st_fsd_class(rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    fsd = fleet.fsd_of(lo)
    item = (fsd or {}).get("item") or ""
    m = re.search(r"class(\d)", item.lower())
    return _ok(_names([item]) if m and m.group(1) == rule.arg[0] else [])


def _st_fsd_eng(_rule: Rule, lo: Dict[str, Any], _n: Optional[int]) -> Tuple[str, List[str]]:
    fsd = fleet.fsd_of(lo)
    return _ok(_names([fsd["item"]]) if fsd and fsd.get("blueprint") else [])


def _st_limpets(_rule: Rule, _lo: Dict[str, Any], n: Optional[int]) -> Tuple[str, List[str]]:
    if n is None:
        return "unknown", []
    return _ok(["%d limpets" % n] if n > 0 else [])


_STATUS = {"module": _st_module, "weapon": _st_weapon, "limpet": _st_limpet, "cargo_min": _st_cargo,
           "fsd_class": _st_fsd_class, "fsd_eng": _st_fsd_eng, "limpets_aboard": _st_limpets}


def _status(rule: Rule, lo: Optional[Dict[str, Any]], limpets: Optional[int]) -> Dict[str, Any]:
    """One rule against one fitting: {"id", "level", "status", "have"}."""
    if lo is None:
        status, have = "unknown", []
    else:
        status, have = _STATUS[rule.kind](rule, lo, limpets)
    return {"id": rule.id, "level": rule.level, "status": status, "have": have}


def _not_rated(lo: Dict[str, Any]) -> int:
    """Modules neither the names of the fleet module nor armour know."""
    n = 0
    for slot, item in _items(lo):
        if fleet.slot_group(slot) == "cosmetic" or "_armour_" in item:
            continue
        if not any(rx.match(item) for rx, _n in fleet._NAME_RE):
            n += 1
    return n


def check_ship(loadout: Optional[Dict[str, Any]], limpets: Optional[int]) -> Dict[str, Any]:
    """The role check of one fitting. Without a Loadout every status is
    "unknown". `limpets` = limpets aboard (None = not known)."""
    lo = loadout if isinstance(loadout, dict) and loadout.get("Modules") is not None else None
    roles = {r: [_status(rule, lo, limpets) for rule in RULES[r]] for r in ROLES}
    return {"known": lo is not None, "roles": roles, "not_rated": _not_rated(lo) if lo else 0}


def live_outfitting(journal_dir: Optional[str]) -> Optional[Dict[str, Any]]:
    """The list of Outfitting.json in the journal folder (slim: market, station,
    system, iso, items), or None when there is none or it is unreadable."""
    if not journal_dir:
        return None
    try:
        with open(os.path.join(journal_dir, "Outfitting.json"), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return None
    iso = d.get("timestamp") if isinstance(d, dict) else None
    if not isinstance(iso, str) or not isinstance(d.get("Items"), list):
        return None
    keys = [item_key(it["Name"]) for it in d["Items"] if isinstance(it, dict) and isinstance(it.get("Name"), str)
            and it["Name"]]
    if not keys:
        return None
    return dict(eddarchive.clean_place(d.get("MarketID"), d.get("StationName"), d.get("StarSystem")),
                iso=iso, items=keys)


_EDD_LOCK = threading.Lock()
_EDD_OUTFIT: Dict[str, Any] = {"path": None, "t": 0.0, "sig": None, "lists": [], "failed": None}


def _edd_due(c: Dict[str, Any], path: str, sig: Any, now: float) -> bool:
    """Whether the cache must be read again: another file, a back-off that
    has run out, or a changed file after EDD_OUTFIT_S."""
    if c["path"] != path:
        return True
    if c["failed"] is not None:
        return now - c["failed"] > EDD_RETRY_S
    return sig != c["sig"] and now - c["t"] > EDD_OUTFIT_S


def edd_outfitting(path: Optional[str]) -> List[Dict[str, Any]]:
    """The outfitting lists of EDDiscovery's archive (eddarchive.outfitting_lists),
    read once per file state and then at most every EDD_OUTFIT_S; empty when
    `path` is None (switch off). A locked, odd or unreadable file never breaks
    the check: the failure is logged, the lists of the last good read of the
    same file stay (none for another file) and the next read waits EDD_RETRY_S.
    The dicts are shared with the cache; callers must not change them."""
    if not path:
        return []
    with _EDD_LOCK:
        c = _EDD_OUTFIT
        sig = eddarchive.signature(path)
        now = time.time()
        if _edd_due(c, path, sig, now):
            try:
                lists = eddarchive.outfitting_lists(path)
            except Exception as exc:          # a locked, odd or huge file must never break the check
                log.warning("EDDiscovery outfitting lists unreadable (%s): %r", type(exc).__name__, exc)
                same = c["path"] == path
                c.update(path=path, sig=c["sig"] if same else None, t=c["t"] if same else 0.0, failed=now,
                         lists=c["lists"] if same else [])
                return list(c["lists"])
            c.update(path=path, t=now, sig=sig, lists=lists, failed=None)
        return list(c["lists"])


def place_id(place: Dict[str, Any]) -> Any:
    """What makes a sale place one place: its market, or without a usable
    market its station and system."""
    c = eddarchive.clean_place(place.get("market"), place.get("station"), place.get("system"))
    return c["market"] if c["market"] is not None else (c["station"], c["system"])


def sale_index(lists: Iterable[Dict[str, Any]], now: float) -> Dict[str, List[Dict[str, Any]]]:
    """Module key -> the newest sighting per market, newest first:
    {"market", "station", "system", "ts", "stale"} (stale = older than STALE_S)."""
    best: Dict[str, Dict[Any, Dict[str, Any]]] = {}
    for lst in lists:
        ts = parse_ts(lst.get("iso")) or 0.0
        for k in lst.get("items") or []:
            per = best.setdefault(k, {})
            ident = place_id(lst)
            cur = per.get(ident)
            if cur is None or ts > cur["ts"]:
                per[ident] = dict(eddarchive.clean_place(lst.get("market"), lst.get("station"), lst.get("system")),
                                  ts=ts, stale=now - ts > STALE_S)
    return {k: sorted(v.values(), key=lambda s: -s["ts"]) for k, v in best.items()}


def _prefixes(rule: Rule) -> Tuple[str, ...]:
    """The module-name prefixes a rule can be met with; empty for rules a
    module cannot meet (cargo, weapon, FSD, limpets aboard)."""
    if rule.kind == "module":
        return rule.arg
    if rule.kind == "limpet":
        return tuple(pre for pre, funcs in fleet.LIMPET_FUNCS.items() if set(funcs) & set(rule.arg))
    return ()


def _stored_hits(prefixes: Tuple[str, ...], ship: Dict[str, Any], stored: List[Dict[str, Any]],
                 now: float) -> List[Dict[str, Any]]:
    out = []
    for x in stored:
        item = x.get("item") or ""
        c = classify(item)
        if c["group"] == "armour" or not item.startswith(prefixes):
            continue
        until = x.get("transit_until")
        out.append({"name": x.get("name") or fleet.module_name(item),
                    "where": x.get("where") or x.get("system") or "?",
                    "fits": any(fits_slot(item, c, s) for s in ship.get("slots") or []),
                    "transit_s": int(until - now) if until and until > now else 0})
    out.sort(key=lambda h: not h["fits"])
    return out


def _other_hits(prefixes: Tuple[str, ...], ship: Dict[str, Any], others: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for o in others:
        if o.get("id") is not None and o.get("id") == ship.get("id"):
            continue
        for m in (o.get("loadout") or {}).get("Modules") or []:
            item = item_key(m.get("Item"))
            if item.startswith(prefixes):
                c = classify(item)
                out.append({"name": o.get("name"), "module": fleet.module_name(item), "where": o.get("where") or "",
                            "current": bool(o.get("current")),
                            "fits": any(fits_slot(item, c, s) for s in ship.get("slots") or [])})
                break
    return out


def _distance(here: Optional[List[float]], system: Any, positions: Dict[str, List[float]]) -> Optional[float]:
    pos = positions.get(system) if isinstance(system, str) else None
    if not here or not pos or len(here) < 3 or len(pos) < 3:
        return None
    return round(math.dist(here[:3], pos[:3]), 1)


def _seen_hits(prefixes: Tuple[str, ...], sales: Dict[str, List[Dict[str, Any]]], here: Optional[List[float]],
               positions: Dict[str, List[float]]) -> List[Dict[str, Any]]:
    """One place per market with the matching modules, fresh before stale,
    then nearest first (unknown distance last), at most MAX_SEEN."""
    per: Dict[Any, Dict[str, Any]] = {}
    for key, sights in sales.items():
        if not key.startswith(prefixes):
            continue
        for sg in sights:
            p = per.setdefault(place_id(sg), {
                "station": sg.get("station"), "system": sg.get("system"), "ts": sg.get("ts"),
                "stale": bool(sg.get("stale")), "ly": _distance(here, sg.get("system"), positions), "items": []})
            if (sg.get("ts") or 0.0) > (p["ts"] or 0.0):
                p.update(ts=sg.get("ts"), stale=bool(sg.get("stale")))
            name = fleet.module_name(key)
            if name not in p["items"]:
                p["items"].append(name)
    rows = list(per.values())
    rows.sort(key=lambda r: (r["stale"], r["ly"] is None, r["ly"] or 0.0, -(r["ts"] or 0.0)))
    return rows[:MAX_SEEN]


def find_missing(rule: Rule, ship: Dict[str, Any], stored: List[Dict[str, Any]], others: List[Dict[str, Any]],
                 sales: Dict[str, List[Dict[str, Any]]], here: Optional[List[float]],
                 positions: Dict[str, List[float]], now: float) -> Dict[str, List[Dict[str, Any]]]:
    """Where a missing module of `rule` can be had: in storage (with whether
    it fits a slot of `ship`), in another own ship, last seen for sale (at
    most MAX_SEEN places, stale ones after the fresh ones). Only module and
    limpet rules have a finder; nothing here changes its arguments."""
    pre = _prefixes(rule)
    if not pre:
        return {"stored": [], "ships": [], "seen": []}
    return {"stored": _stored_hits(pre, ship, stored, now), "ships": _other_hits(pre, ship, others),
            "seen": _seen_hits(pre, sales, here, positions)}


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) else None


def files_sig(journal_dir: Optional[str], edd_path: Optional[str]) -> Tuple[Any, ...]:
    """(mtime, size) of the files a role check reads besides the archive -
    Outfitting.json, Cargo.json and EDDiscovery's file: a cached answer is
    only good while they are the same."""
    sigs: List[Any] = []
    for n in ("Outfitting.json", "Cargo.json") if journal_dir else ():
        try:
            st = os.stat(os.path.join(journal_dir or "", n))
            sigs.append((st.st_mtime_ns, st.st_size))
        except OSError:
            sigs.append(None)
    return tuple(sigs) + ((eddarchive.signature(edd_path),) if edd_path else ())


def _newest_per_place(lists: Iterable[Optional[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Only the newest list of every place (first one wins a tie, so the
    journal folder's list goes before EDDiscovery's): an older list must not
    still offer what a station dropped since."""
    best: Dict[Any, Tuple[float, Dict[str, Any]]] = {}
    for lst in lists:
        if not lst:
            continue
        ts = parse_ts(lst.get("iso")) or 0.0
        ident = place_id(lst)
        if ident not in best or ts > best[ident][0]:
            best[ident] = (ts, lst)
    return [v[1] for v in best.values()]


def ships_by_id(archive: Any, now: float) -> Dict[Any, Dict[str, Any]]:
    """The fleet's ships by id (Archive.fleet at `now`)."""
    return {sh.get("id"): sh for sh in archive.fleet(now)["ships"]}


def _storage(archive: Any, journal_dir: Optional[str], evs: List[Dict[str, Any]]
             ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """The modules in storage with a "where" (the place name EQUIPMENT shows)
    and the time of the storage list."""
    snap = equipment.latest_snapshot(journal_dir, archive.commander()[0])
    if not snap:
        return [], None
    carrier_id, stations, _name = equipment.storage_places(archive, evs, snap)
    out = [dict(x, where=equipment.where_name(x, carrier_id, stations)) for x in equipment.stored_now(snap, evs)]
    return out, snap.get("timestamp")


def _checks_with_finders(res: Dict[str, Any], fitted: Optional[Dict[str, Any]], ctx: Dict[str, Any]
                         ) -> Dict[str, List[Dict[str, Any]]]:
    """The checks per role; a missing one of a known fitting gets "find"."""
    rules = {r.id: r for rs in RULES.values() for r in rs}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for role, rows in res["roles"].items():
        out[role] = []
        for c in rows:
            c = dict(c, findable=bool(_prefixes(rules[c["id"]])))
            if fitted is not None and c["status"] == "missing":
                c["find"] = find_missing(rules[c["id"]], fitted, ctx["stored"], ctx["others"], ctx["sales"],
                                         ctx["here"], ctx["positions"], ctx["now"])
            out[role].append(c)
    return out


def build(archive: Any, live: Optional[Dict[str, Any]], journal_dir: Optional[str], edd_path: Optional[str],
          ship_id: int, now: float) -> Dict[str, Any]:
    """The role check of one own ship (ROLE CHECK, 5.4): per role its checks
    and, for each missing one, where it can be had. Ships come ordered by
    their 0-5 dots. Reads the archive, Cargo.json and Outfitting.json of the
    journal folder and, while `edd_path` is given, EDDiscovery's outfitting
    lists; nothing here changes what the archive holds."""
    ships = ships_by_id(archive, now)
    entry = ships.get(ship_id)
    if entry is None:
        return {"generated": now, "error": "unknown ship"}
    evs = archive.events()
    fittings = equipment.own_fittings(evs, list(ships.values()))
    fitted = next((f for f in fittings if f["id"] == ship_id), None)
    stored, storage_ts = _storage(archive, journal_dir, evs)
    live_list = live_outfitting(journal_dir)
    edd = edd_outfitting(edd_path) if fitted is not None else []
    sales = sale_index(_newest_per_place([live_list] + edd), now)
    here = ((live or {}).get("system") or {}).get("pos")
    cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) if journal_dir else None
    current = bool(entry.get("current"))
    res = check_ship(fitted["loadout"] if fitted else None, limpets_aboard(cargo, current))
    others = [dict(f, where=(ships.get(f["id"]) or {}).get("location") or "")
              for f in fittings if f["id"] != ship_id]
    ctx = {"stored": stored, "others": others, "sales": sales, "here": here, "positions": archive.positions(),
           "now": now}
    checks = _checks_with_finders(res, fitted, ctx)
    dots = (entry.get("rating") or {}).get("roles") or {}
    order = sorted(ROLES, key=lambda r: (-int(dots.get(r) or 0), ROLES.index(r)))
    lo = fitted["loadout"] if fitted else None
    return {"generated": now,
            "ship": {"id": ship_id, "name": (fitted or entry).get("name"), "type_name": entry.get("type_name"),
                     "current": current},
            "known": res["known"],
            "roles": [{"role": r, "dots": int(dots.get(r) or 0), "checks": checks[r]} for r in order],
            "not_rated": res["not_rated"],
            "links": {"edsy": fitted["edsy"], "coriolis": fitted["coriolis"]} if fitted else None,
            "fsd": fleet.fsd_of(lo) if lo else None,
            "sources": {"outfitting_now": live_list is not None, "edd": bool(edd), "storage_ts": storage_ts}}
