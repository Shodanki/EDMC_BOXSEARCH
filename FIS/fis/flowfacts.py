# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): the facts of the task flow, from what the FIS already serves -
the SYSTEM record (bodies, route), the live state (target, route, Status.json,
WAYFINDER) and the survey - for the plugin's pure model systasks.build().

The flow is an add-on: it reads these records and changes none of them;
the tabs BRIEFING, SYSTEM and GALAXY stay as they are. Only for the
cockpit displays (view `display`, /api/display).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

FLAG_DOCKED = 1 << 0
FLAG_LOW_FUEL = 1 << 19
MINING_RECENT_S = 600.0

# the plugin's settings of the flow (EDMC config.toml, read only)
SETTING_KEYS = {"panel": "shboxsearch_flow_panel", "overlay": "shboxsearch_flow_overlay",
                "profile": "shboxsearch_flow_profile", "honk": "shboxsearch_flow_honk",
                "dss": "shboxsearch_flow_dss", "risk": "shboxsearch_flow_risk_mcr",
                "low": "shboxsearch_flow_low_kcr"}


def _true(v: Any) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def plugin_settings(raw: Optional[Dict[str, Any]], profiles: Any = ("full",), st: Any = None) -> Dict[str, Any]:
    """The flow's switches and profile as the plugin keeps them (off, 'full'
    when EDMC's config cannot be read). "custom" comes with its choice as
    `custom` (systasks.custom_profile), the same the plugin builds."""
    raw = raw or {}
    prof = str(raw.get(SETTING_KEYS["profile"]) or "full")
    ok = prof in profiles or (st is not None and prof == getattr(st, "CUSTOM", None))
    out = {"panel": _true(raw.get(SETTING_KEYS["panel"], False)),
           "overlay": _true(raw.get(SETTING_KEYS["overlay"], False)),
           "profile": prof if ok else "full", "readable": bool(raw), "risk_mcr": _mcr(raw.get(SETTING_KEYS["risk"])),
           "low_kcr": _mcr(raw.get(SETTING_KEYS["low"]))}
    if ok and st is not None and prof == st.CUSTOM:
        out["custom"] = st.custom_profile(_true(raw.get(SETTING_KEYS["honk"], False)),
                                          str(raw.get(SETTING_KEYS["dss"], "valuable,terraform,bio")))
    return out


def _mcr(v: Any) -> int:
    """E5/E4: a threshold of the plugin (unsold data in M Cr, "hardly pays" in
    k Cr), 50 when unset or odd."""
    try:
        return max(1, int(float(v)))
    except (TypeError, ValueError):
        return 50


def risk(unsold: Optional[Dict[str, Any]], here: Any, carrier_pos: Any, settings: Dict[str, Any]) -> Dict[str, Any]:
    """E5: what a loss would cost (unsold.py's total, the same as SHIP), the own
    carrier's distance, the plugin's threshold."""
    out: Dict[str, Any] = {"unsold": (unsold or {}).get("total"),
                           "threshold": int(settings.get("risk_mcr") or 50) * 1_000_000}
    d = _dist(here, carrier_pos)
    if d is not None:
        out["carrier_ly"] = d
    return out


def _dist(a: Any, b: Any) -> Optional[float]:
    try:
        return math.dist(a, b) if a and b else None
    except (TypeError, ValueError):
        return None


def planets(sysrec: Dict[str, Any], values: Optional[Dict[Any, Any]] = None) -> List[Dict[str, Any]]:
    """The planets of the SYSTEM record, as systasks wants them; values
    {body_id: (scan_cr, map_cr)} from body_values() (E4)."""
    out = []
    for b in sysrec.get("bodies") or []:
        if b.get("kind") != "Planet":
            continue
        f = b.get("flags") or {}
        p = {"short": b.get("short"), "ls": b.get("arrival_ls"), "terraform": b.get("terraform") or "",
             "bio": f.get("bio") or 0, "valuable": bool(f.get("valuable")), "first": bool(f.get("first")),
             "mapped": bool(f.get("mapped"))}
        v = (values or {}).get(b.get("body_id"))
        if v:
            p["scan_cr"], p["map_cr"] = v
        out.append(p)
    return out


def body_values(rows: Any, bv: Any) -> Dict[Any, Any]:
    """E4: {body_id: (what the scan pays, what the body pays mapped)} from the
    plugin's bodyvalue (the same as the plugin's own list)."""
    out = {}
    for r in rows or []:
        try:
            out[r["body_id"]] = (bv.scan_value(r), bv.body_values(r)["mapped"])
        except Exception:
            continue
    return out


def stops(sysrec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The stops of the SYSTEM record's route; a leg with nothing to do there
    (the arrival star the route starts at) is a waypoint, not a task. The full
    tour (nothing outstanding) is no list of tasks: all done (22.12.2026, a
    finished system read "Fly to (main star): first")."""
    ls = {b.get("body_id"): b.get("arrival_ls") for b in sysrec.get("bodies") or []}
    route = sysrec.get("route") or {}
    full = bool(route.get("full_tour"))
    return [{"short": g.get("short"), "ls": ls.get(g.get("body_id")), "work": g.get("work"),
             "done": full or bool(g.get("done"))}
            for g in route.get("legs") or [] if (g.get("work") or "").strip()]


def fss(sysrec: Dict[str, Any], values: Optional[Dict[Any, Any]] = None) -> Dict[str, Any]:
    """Honk (the body count is known), bodies scanned, complete - and what the
    scans pay (E4)."""
    n = sysrec.get("body_count")
    scanned = sum(1 for b in sysrec.get("bodies") or [] if b.get("kind") in ("Star", "Planet"))
    out = {"honk": n is not None, "body_count": n, "scanned": scanned, "complete": bool(sysrec.get("fss_complete"))}
    if values:
        out["value"] = sum(v[0] for v in values.values())
    return out


def jump(live: Dict[str, Any], here: Any, pos_of: Any = None, st: Any = None,
         order: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The next system, as in the plugin (taskstrip.jump_facts): the selected
    target, the sphere's next target (order, the head of the plugin's flight
    list), then the plotted route from where you are (st: systasks)."""
    tg = live.get("target") or {}
    if tg.get("name"):
        pos = pos_of(tg.get("id64"), tg.get("name")) if pos_of else None
        return {"name": tg["name"], "ly": _dist(here, pos), "star_class": tg.get("star_class"), "source": "target",
                "pos": pos, "remaining": tg.get("remaining_jumps")}
    if order and order.get("name"):
        pos = order.get("pos") or (pos_of(None, order["name"]) if pos_of else None)
        return {"name": order["name"], "ly": _dist(here, pos), "star_class": order.get("star_class"),
                "source": "sphere", "pos": pos}
    hops = ahead(live, st)
    if hops:
        h = hops[0]
        return {"name": h.get("name"), "ly": _dist(here, h.get("pos")), "star_class": h.get("star_class"),
                "source": "route", "pos": h.get("pos"), "remaining": len(hops)}
    return {}


def ahead(live: Dict[str, Any], st: Any = None) -> List[Dict[str, Any]]:
    """The stops of the plotted route still ahead (systasks.route_ahead)."""
    hops = live.get("navroute") or []
    find = getattr(st, "route_ahead", None)
    if len(hops) < 2 or find is None:
        return hops[1:]
    return hops[find([h.get("name") for h in hops], (live.get("system") or {}).get("name"),
                     (live.get("target") or {}).get("remaining_jumps")):]


def prejump(jmp: Dict[str, Any], fuel: Dict[str, Any], hops: List[Dict[str, Any]], carrier_pos: Any,
            scoopable: Any, tritium: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """E2: what the checks before the jump read - the tank (model.build_ship's
    fuel), the jumps ahead on the plotted route (hops, see ahead()), the own
    carrier, the carrier's jump plan. The same facts the plugin's taskstrip.prejump_facts builds."""
    if not jmp.get("name"):
        return {}
    out: Dict[str, Any] = {}
    n = max(1, int(jmp.get("remaining") or 1))
    if fuel.get("jumps_left") is not None:
        out["fuel"] = {"jumps_left": fuel["jumps_left"], "need": n}
        if fuel.get("calm"):
            out["fuel"]["calm"] = True            # KOMFORT: a scoop star lies ahead (the plugin's gather sets it too)
    if fuel.get("capacity"):
        sc = jmp.get("star_class")
        ahead = [h.get("star_class") for h in (hops or [])[:n] if h.get("star_class")]
        out["scoop"] = {"full": float(fuel.get("pct") or 0) >= 99.0, "target": scoopable(sc) if sc else None,
                        "route": any(scoopable(c) for c in ahead), "n": n}
        if fuel.get("scoop") is not None:
            out["scoop"]["fitted"] = fuel["scoop"]         # NS1: False - no scoop check
    reach, after = fuel.get("range_ly"), _dist(jmp.get("pos"), carrier_pos)
    if after is not None and reach is not None:
        out["carrier"] = {"after_ly": after, "reach_ly": max(0.0, float(reach) - float(jmp.get("ly") or 0))}
    if tritium:
        out["tritium"] = tritium
    return out


def panel(live: Dict[str, Any], sweep: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """PANEL: while WAYFINDER navigation is on and the sweep applies here, or
    (N4, 5.6.0) where the survey sphere's advice says a sweep pays.
    The FIS cannot see the plugin's probe queue: one candidate stands for
    'the sweep applies' (the plugin's own lines count them)."""
    wf = live.get("wayfinder") or {}
    sw = sweep or {}
    on = bool(wf.get("active")) and bool(sw.get("active"))
    last = sw.get("last") or {}
    return {"wayfinder": on, "candidates": 1 if on else 0, "selected": sw.get("selected") or 0,
            "checked": bool(last.get("here")), "sphere": bool(sw.get("sphere")),      # N4 (5.6.0)
            "due": int(sw.get("due") or 0)}


def session_from(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """This session (since the last LoadGame): systems jumped to and light years."""
    n, ly = 0, 0.0
    for e in reversed(events or []):
        ev = e.get("event")
        if ev == "LoadGame":
            break
        if ev == "FSDJump":
            n += 1
            try:
                ly += float(e.get("JumpDist") or 0)
            except (TypeError, ValueError):
                pass
    return {"systems": n, "ly": ly}


def recent_prospect(events: List[Dict[str, Any]], now: float, parse_ts: Any) -> Dict[str, Any]:
    """Prospector reports of the last MINING_RECENT_S: how many, the best share."""
    n, best = 0, None
    for e in reversed(events or []):
        t = parse_ts(e.get("timestamp"))
        if t is not None and now - t > MINING_RECENT_S:
            break
        if e.get("event") != "ProspectedAsteroid":
            continue
        n += 1
        for m in e.get("Materials") or []:
            if isinstance(m, dict) and (best is None or float(m.get("Proportion") or 0) > best[1]):
                best = (m.get("Name_Localised") or m.get("Name") or "?", float(m.get("Proportion") or 0))
    return {"prospected": n, "best": "%s %.0f %%" % best if best else None}


def mining(prospect: Dict[str, Any], hold: Optional[Dict[str, Any]], carrier: bool) -> Dict[str, Any]:
    """The mining facts from the prospector reports and mining.build_live's hold."""
    hold = hold or {}
    key = (hold.get("target") or hold.get("key") or "").lower()
    return {"hotspot": hold.get("target_name"), "at_ring": prospect.get("prospected", 0) > 0,
            "prospected": prospect.get("prospected", 0), "best": prospect.get("best"),
            "cargo": hold.get("used"), "limpets": hold.get("limpets"),
            "capacity": hold.get("capacity") or None,
            "tritium": carrier and key == "tritium"}


ALERT_EVENTS = ("HeatWarning", "HeatDamage", "HullDamage", "Repair", "RepairAll", "JetConeDamage", "Died",
                "Resurrect", "FSDJump", "CarrierJump", "Location", "LoadGame", "Loadout")


def alerts_from(st: Any, events: List[Dict[str, Any]], flags: Any, now: float, parse_ts: Any) -> Any:
    """E1: the plugin's fold (systasks.Alerts) over this session's journal
    (since the last LoadGame), then Status.json's flags - the same lists the
    plugin shows."""
    al = st.Alerts()
    evs = events or []
    start = 0
    for i in range(len(evs) - 1, -1, -1):
        if evs[i].get("event") == "LoadGame":
            start = i
            break
    for e in evs[start:]:
        ev = e.get("event")
        if ev in ALERT_EVENTS:
            t = parse_ts(e.get("timestamp"))
            al.feed(ev, e, now if t is None else t)
    if flags is not None:
        al.status(flags, now)
    al.expired(now)
    return al


def sphere(survey: Optional[Dict[str, Any]], minutes: Optional[List[float]] = None) -> Dict[str, Any]:
    """E3: the active sphere - visited of known systems (build_survey's own
    count) and the minutes per worked system."""
    sv = survey or {}
    out: Dict[str, Any] = {"active": bool(sv.get("active"))}
    sy = sv.get("systems") or {}
    if out["active"] and sy.get("known"):
        out.update(done=sy.get("visited") or 0, total=sy["known"], minutes=list(minutes or []))
    return out


def build_facts(sysrec: Optional[Dict[str, Any]], live: Optional[Dict[str, Any]],
                survey: Optional[Dict[str, Any]] = None, settings: Optional[Dict[str, Any]] = None,
                sweep: Optional[Dict[str, Any]] = None, pos_of: Any = None,
                session: Optional[Dict[str, Any]] = None,
                mine: Optional[Dict[str, Any]] = None,
                alerts: Optional[Dict[str, Any]] = None, pre: Any = None,
                minutes: Optional[List[float]] = None, values: Optional[Dict[Any, Any]] = None,
                risk_: Optional[Dict[str, Any]] = None, st: Any = None,
                order: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """All the facts systasks.build() reads; a missing record leaves its part out."""
    sysrec, live = sysrec or {}, live or {}
    cur = live.get("system") or {}
    flags = int(((live.get("status") or {}).get("flags")) or 0)
    facts: Dict[str, Any] = {
        "system": {"name": sysrec.get("name") or cur.get("name"), "id64": sysrec.get("id64") or cur.get("id64"),
                   "populated": bool(cur.get("populated"))},
        "sphere": sphere(survey, minutes),
        "docked": bool(flags & FLAG_DOCKED),
        "profile": (settings or {}).get("custom") or (settings or {}).get("profile") or "full",
        "jump": jump(live, cur.get("pos"), pos_of, st, order),
        "panel": panel(live, sweep),
        "session": session or {},
        "alerts": alerts or {},
        "risk": risk_ or {},
        "value_low": int((settings or {}).get("low_kcr") or 50) * 1_000,
    }
    if pre is not None:
        facts["prejump"] = pre(facts["jump"])         # E2, once the next system is known
    if mine:
        facts["mining"] = mine
        facts["mining_recent"] = bool(mine.get("prospected"))
    if sysrec:
        facts["fss"] = fss(sysrec, values)
        facts["dss"] = {"planets": planets(sysrec, values)}
        facts["bodies"] = {"stops": stops(sysrec)}
    return facts


__all__ = ["build_facts", "alerts_from", "prejump", "plugin_settings", "planets", "stops", "fss", "jump", "ahead",
           "panel", "SETTING_KEYS"]
