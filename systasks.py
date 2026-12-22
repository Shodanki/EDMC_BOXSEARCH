# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): the task flow of one system - pure, no EDMC, no Tk, no database.

The plugin (taskstrip.py) and the FIS (fis/flowfacts.py) each gather the
*facts* of the current system from what they already have and hand them to
build(); both show the same steps, states and next action. The flow is an
add-on: the FIS tabs, NEXT TARGETS and SITUATION stay as they are.

Steps, in the order of the next action (KONZEPT-FLOW §4):

    FSS     the honk and the full spectrum scan          auto
    DSS     the planets that count, mapped              auto
    PANEL   the NAV panel sweep - only while WAYFINDER is on and own
            candidates are in reach                     you (FIS > GALAXY)
    BODIES  the stops of the in-system route            auto
    JUMP    the next system, in the background         auto

States: done, active (the next action), open, na (does not apply here).
Every text is English with {placeholders}; the FIS translates the same
templates (MSG) into German.

Facts (every key optional - a missing one degrades to "unknown", never to
an error):

    system   {name, id64, populated}
    sphere   {active, done, total, minutes: [minutes per worked system]} (E3)
    fss      {honk, body_count, scanned, complete, value}
    dss      {planets: [{short, ls, cls, terraform, bio, valuable, first, mapped, scan_cr, map_cr}]}
    panel    {wayfinder, candidates, selected, checked}
    bodies   {stops: [{short, ls, work, done}]}
    jump     {name, ly, star_class, scoop, why, source}
    mining   {hotspot, at_ring, prospected, best, cargo, capacity, tritium}
    session  {systems, ly, minutes}
    alerts   Alerts.facts(): {fuel, heat, hull, fsd, loss} - the emergencies (E1)
    risk     {unsold, carrier_ly, threshold} - unsold data at stake (E5)
    prejump  {fuel: {jumps_left, need}, scoop: {full, target, route, n},
              carrier: {after_ly, reach_ly}, tritium: {short, need, have}} (E2)
    docked, mining_recent, profile {mode, fss, dss, ...}

E1 (KONZEPT §12): an emergency puts a short list (NN, after Boeing's
non-normal checklists) in front of the normal one; the normal list folds
into its strip and stays. When the emergency is over the list closes by
itself. The lines are hints for the commander - nothing goes to the game.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

STEP_KEYS = ("fss", "dss", "bodies", "panel", "jump")     # 5.6.0: PANEL last before the jump (user)
MINING_KEYS = ("hotspot", "prospector", "cargo", "carrier")
LINE_MAX = 44                       # characters, as the other overlay blocks
OVERLAY_MAX = 4                     # lines of the add-on block

MARK = {"done": "✓", "active": "▸", "open": "○", "part": "◔", "na": "—"}

# Profiles (KONZEPT §7): which planets the DSS step counts, whether the honk
# alone finishes FSS, whether the route's stops count
PROFILES = {
    "full": {"fss": "full", "dss": ("valuable", "terraform", "bio"), "bodies": True},
    "bio": {"fss": "full", "dss": ("bio",), "bodies": True},
    "mapping": {"fss": "full", "dss": ("all",), "bodies": True},
    "quick": {"fss": "honk", "dss": (), "bodies": False},
}
DEFAULT_PROFILE = "full"
CUSTOM = "custom"
DSS_KINDS = ("valuable", "terraform", "bio", "first", "all")     # what "custom" may count


def custom_profile(honk: bool, dss: Any) -> Dict[str, Any]:
    """The profile "custom" from its two settings: the honk is enough, and the
    planets the DSS step counts (a comma list or a sequence of DSS_KINDS)."""
    kinds = dss.split(",") if isinstance(dss, str) else list(dss or ())
    kinds = tuple(k.strip() for k in kinds if k.strip() in DSS_KINDS)
    return {"name": CUSTOM, "fss": "honk" if honk else "full", "dss": kinds, "bodies": True}


# Every text the flow shows - English, the key for the FIS's German too
MSG = {
    "fss": "FSS",
    "dss": "DSS",
    "panel": "Panel",
    "bodies": "Bodies",
    "jump": "Jump",
    "hotspot": "Hotspot",
    "prospector": "Prospector",
    "cargo": "Cargo",
    "carrier": "Carrier",
    "do_honk": "Honk: discovery scan",
    "do_fss": "Finish the FSS: {n} bodies open",
    "do_fss_unknown": "Finish the FSS",
    "do_dss": "DSS: map {body} · {why} · {ls} LS",
    "do_panel": "Panel sweep: select each system in the NAV panel, then PANEL CHECKED (FIS)",
    "do_body": "Fly to {body}: {work} · {ls} LS",
    "do_jump": "System done – jump: {name} · {ly} ly",
    "do_jump_none": "System done – pick the next target",
    "do_hotspot": "Fly to the hotspot: {name}",
    "do_hotspot_none": "Pick a ring hotspot",
    "do_prospect": "Prospect the rocks",
    "do_cargo": "Fill the hold: {n} t free",
    "do_cargo_limpets": "No room left: launch the {n} limpets as collectors, the ore takes their place",
    "do_carrier": "Bring the tritium to the carrier",
    "do_mining_done": "Hold full – back to the carrier or a market",
    "bubble": "Free flight – no task here",
    "bubble_today": "Free flight – no task here · today: {n} systems, {ly} ly",
    "why_terraform": "terraformable",
    "why_valuable": "valuable",
    "why_bio": "bio {n}",
    "why_first": "undiscovered",
    "why_planet": "planet",
    "sel": "{n} selected",
    "cand": "{n} cand.",
    # E1: the emergency lists
    "nn_fuel": "FUEL LOW",
    "nn_heat": "HEAT",
    "nn_hull": "HULL DAMAGED",
    "nn_fsd": "FSD DAMAGED",
    "nn_loss": "SHIP LOST",
    "fuel_jumps": "{n} full-range jumps left",
    "fuel_below_one": "Less fuel than one full jump",
    "fuel_scoop_at": "Scoop star: {name} · {ly} ly",
    "fuel_scoop_any": "Scoop at a KGBFOAM star",
    "fuel_scoop_ahead": "A scoop star lies ahead",
    "fuel_no_scoop": "No fuel scoop: refuel at a station or carrier",
    "fuel_refuel_at": "Refuel: {name} · {system} · {ly} ly",
    "fuel_refuel_none": "No refuel stop known in reach",
    "heat_damage": "Heat damage taken",
    "heat_warning": "The ship is overheating",
    "heat_distance": "More distance to the star cools the ship",
    "heat_scooping": "Scooping: throttle back or stop",
    "hull_pct": "Hull {pct} %",
    "hull_afmu": "AFMU on board: it repairs modules, not the hull",
    "hull_no_afmu": "No AFMU on board",
    "hull_carrier": "Own carrier {ly} ly away",
    "hull_repair": "A station or carrier repairs the hull",
    "fsd_hit": "The jet cone damaged the FSD",
    "fsd_check": "Check the FSD in the modules panel",
    "fsd_synth": "Synthesis FSD injection: FIS › VEHICLE",
    "loss_unsold": "Unsold data lost: {cr} cr",
    "loss_where": "LOSSES in the FIS lists what was lost",
    "chip_hull": "Hull {pct} %",
    # E5: unsold data at stake
    "risk_carrier": "{cr} unsold · {ly} ly from the carrier",
    "risk_plain": "{cr} unsold",
    # E2: before the jump - every check ticks itself, none holds the jump
    "pj_fuel_ok": "Fuel for {n} jumps",
    "pj_fuel_one": "Fuel for the jump",
    "pj_fuel_short": "Fuel for {have} of {n} jumps",
    "pj_fuel_short_scoop": "Fuel for {have} of {n} jumps · scoop star ahead",
    "pj_scoop_target": "The target star is scoopable",
    "pj_scoop_route": "A scoop star on the next {n} jumps",
    "pj_scoop_none": "No scoop star known on the next {n} jumps",
    "pj_carrier_ok": "Carrier {ly} ly after the jump – in fuel reach",
    "pj_carrier_far": "Carrier {ly} ly after the jump – beyond the fuel reach of {r} ly",
    "pj_tritium_ok": "Tritium for the jump plan: {have} of {need} t",
    "pj_tritium_short": "Tritium short for the jump plan: {have} of {need} t",
}

RISK_DEFAULT = 50_000_000           # E5: above this unsold data is amber (a plugin option)
VALUE_LOW = 50_000                  # E4: below this a step "hardly pays" and is shown dim
PLAN_MIN_N = 5                      # E3: fewer learnt systems and the time left is "–"
HULL_LOW = 0.6                      # cockpitinfo.HULL_LOW - below it the hull counts as damaged
HEAT_CLOSE_S = 60.0                 # the heat list closes this long after the last heat message
NN_KEYS = ("threat", "fuel", "heat", "hull", "fsd", "loss")
# the levels of FIS hazards.LEVEL: HullDamage, JetConeDamage, Died danger; heat warn.
# Fuel is danger when not even one full jump is left.
CALM_MIN_JUMPS = 2        # a calm fuel list needs more jumps than fuelsafe.STOP_JUMPS (critical is never calm)
NN_LEVEL = {"heat": "warn", "hull": "danger", "fsd": "danger", "loss": "danger"}
LEVEL_RANK = {"danger": 0, "warn": 1}


def msg(key: str, **args: Any) -> Dict[str, Any]:
    """A text as template + arguments (the FIS translates the template)."""
    return {"t": MSG[key], "a": args}


def raw(text: Any) -> Dict[str, Any]:
    """A text that is not translated (a name, a game term)."""
    return {"t": str(text), "a": {}, "raw": True}


def render(m: Optional[Dict[str, Any]]) -> str:
    """A msg() in English."""
    if not m:
        return ""
    out = m["t"]
    for k, v in (m.get("a") or {}).items():
        out = out.replace("{%s}" % k, str(v))
    return out


def _d(facts: Dict[str, Any], key: str) -> Dict[str, Any]:
    v = facts.get(key)
    return v if isinstance(v, dict) else {}


def _n(v: Any) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _f(v: Any) -> float:
    """A number for sorting; anything odd sorts last."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return float("inf")
    return f if f == f else float("inf")


def _ls(v: Any) -> str:
    try:
        return "{:,.0f}".format(float(v))
    except (TypeError, ValueError):
        return "?"


def _ly(v: Any) -> str:
    try:
        return "%.1f" % float(v)
    except (TypeError, ValueError):
        return "?"


def profile_of(facts: Dict[str, Any]) -> Dict[str, Any]:
    """The profile in force: a named one, or a custom one ({"fss", "dss", "bodies"})."""
    p = facts.get("profile")
    if isinstance(p, str):
        return dict(PROFILES.get(p, PROFILES[DEFAULT_PROFILE]), name=p if p in PROFILES else DEFAULT_PROFILE)
    if isinstance(p, dict):
        base = dict(PROFILES.get(p.get("name") or "", PROFILES[DEFAULT_PROFILE]))
        base.update({k: v for k, v in p.items() if k in ("fss", "dss", "bodies", "mode")})
        base["name"] = p.get("name") or "custom"
        return base
    return dict(PROFILES[DEFAULT_PROFILE], name=DEFAULT_PROFILE)


# ---------------------------------------------------------------------------
# the steps
# ---------------------------------------------------------------------------

def _step(key: str, state: str, kind: str = "auto", detail: Optional[Dict[str, Any]] = None,
          count: Optional[Tuple[int, int]] = None, act: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"key": key, "state": state, "kind": kind, "label": msg(key), "detail": detail,
            "count": list(count) if count else None, "act": act}


def _valued(step: Dict[str, Any], value: Optional[float], low: Any = None) -> Dict[str, Any]:
    """E4: the step's estimated worth (bodyvalue, "~"); under the threshold
    (the plugin's option, facts["value_low"]; VALUE_LOW when unset) it is shown
    dim - never skipped, never moved."""
    lim = _n(low)
    lim = VALUE_LOW if lim is None or lim < 0 else lim
    if value is not None and value == value and value >= 0:
        step["value"] = int(round(value))
        step["low"] = value < lim
    return step


def _sum_cr(xs: Any) -> Optional[float]:
    vals = [float(x) for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x]
    return sum(vals) if vals else None


def cr_text(v: Any) -> str:
    """'~4.2M', '~650k', '~800' - an estimate in credits."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if f >= 1e6:
        return "~%.1fM" % (f / 1e6)
    return "~%dk" % round(f / 1e3) if f >= 1e3 else "~%d" % round(f)


def step_fss(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """FSS: done after all bodies are found - or the honk, with "honk is enough"."""
    f = _d(facts, "fss")
    total, scanned = _n(f.get("body_count")), _n(f.get("scanned")) or 0
    count = (min(scanned, total), total) if total else None
    v = _sum_cr([f.get("value")])
    if f.get("complete") or (total and scanned >= total) or (prof.get("fss") == "honk" and f.get("honk")):
        return _valued(_step("fss", "done", count=count), v, facts.get("value_low"))
    if not f.get("honk") and not total:
        return _step("fss", "open", detail=msg("do_honk"), act=msg("do_honk"))
    act = msg("do_fss", n=total - scanned) if total else msg("do_fss_unknown")
    return _valued(_step("fss", "open", count=count, act=act), v, facts.get("value_low"))


def counts_for_dss(p: Dict[str, Any], want: Tuple[str, ...]) -> Optional[str]:
    """Why a planet counts for the DSS step under the profile - None: it does not."""
    if "all" in want:
        return "why_planet"
    for key, ok in (("terraform", (p.get("terraform") or "") == "Terraformable"),
                    ("bio", (_n(p.get("bio")) or 0) > 0),
                    ("valuable", bool(p.get("valuable"))),
                    ("first", bool(p.get("first")))):
        if key in want and ok:
            return "why_" + key
    return None


def _why(p: Dict[str, Any], why: str) -> Dict[str, Any]:
    return msg(why, n=_n(p.get("bio")) or 0) if why == "why_bio" else msg(why)


def route_ahead(names: List[Any], here: Any = None, left: Any = None) -> int:
    """The index of the next stop on a plotted route. The game writes the
    route once and keeps its start, so the stops flown stay in the list: next
    is the one after the current system, off the route the last `left` (the
    game's own count of the jumps remaining), else the second (22.12.2026)."""
    low = [str(n or "").lower() for n in names]
    h = str(here or "").lower()
    if h and h in low:
        return len(low) - low[::-1].index(h)
    n = _n(left)
    return max(0, len(low) - n) if n else 1


def step_dss(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """DSS: the planets the profile counts, mapped; next the open one the
    in-system route flies to first (22.12.2026: the nearest to the arrival
    star, against the route in 21 of 86 systems), then by distance."""
    want = tuple(prof.get("dss") or ())
    planets = [p for p in (_d(facts, "dss").get("planets") or []) if isinstance(p, dict)]
    counted = [(p, w) for p in planets for w in [counts_for_dss(p, want)] if w]
    if not counted:
        return _step("dss", "na")
    stops = [s.get("short") for s in _d(facts, "bodies").get("stops") or []
             if isinstance(s, dict) and not s.get("done")]
    left = sorted((pw for pw in counted if not pw[0].get("mapped")),
                  key=lambda pw: (stops.index(pw[0].get("short")) if pw[0].get("short") in stops else len(stops),
                                  _f(pw[0].get("ls"))))
    count = (len(counted) - len(left), len(counted))
    # E4: what mapping adds (mapped value - scan value) - still ahead, or earned once done
    gain = _sum_cr([_f(p.get("map_cr")) - _f(p.get("scan_cr")) for p, _w in (left or counted)
                    if _f(p.get("map_cr")) != float("inf") and _f(p.get("scan_cr")) != float("inf")])
    if not left:
        return _valued(_step("dss", "done", count=count), gain, facts.get("value_low"))
    p, w = left[0]
    words = render(_why(p, w))
    act = msg("do_dss", body=p.get("short") or "?", why=words, ls=_ls(p.get("ls")))
    return _valued(_step("dss", "open", count=count, detail=act, act=act), gain, facts.get("value_low"))


def step_panel(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """PANEL: while WAYFINDER is on and own candidates are in reach - and
    (5.6.0, user 20.12.2026) in a survey sphere wherever a sweep pays (N4:
    candidates inside the panel range, no valid sweep within one range). The
    commander ticks it, in FIS > BRIEFING or GALAXY; the last step before
    the jump."""
    f = _d(facts, "panel")
    cand = _n(f.get("candidates")) or 0
    due = _n(f.get("due")) or 0
    way = bool(f.get("wayfinder")) and cand > 0
    sphere = bool(f.get("sphere")) and (due > 0 or bool(f.get("checked")))
    if not (way or sphere):
        return _step("panel", "na", kind="you")
    if f.get("checked"):
        return _step("panel", "done", kind="you", detail=msg("sel", n=_n(f.get("selected")) or 0))
    return _step("panel", "open", kind="you", detail=msg("cand", n=cand if way else due), act=msg("do_panel"))


def step_bodies(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """BODIES: the stops of the in-system route (its filters decide which)."""
    if not prof.get("bodies", True):
        return _step("bodies", "na")
    stops = [s for s in (_d(facts, "bodies").get("stops") or []) if isinstance(s, dict)]
    if not stops:
        return _step("bodies", "na")
    left = [s for s in stops if not s.get("done")]
    count = (len(stops) - len(left), len(stops))
    if not left:
        return _step("bodies", "done", count=count)
    s = left[0]
    act = msg("do_body", body=s.get("short") or "?", work=s.get("work") or "-", ls=_ls(s.get("ls")))
    return _step("bodies", "open", count=count, detail=act, act=act)


def step_jump(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """JUMP: ready once a target is known; the next action when all else is
    done. With a target it carries the checks before the jump (E2)."""
    j = _d(facts, "jump")
    if j.get("name"):
        act = msg("do_jump", name=j["name"], ly=_ly(j.get("ly")))
        out = _step("jump", "done", detail=act, act=act)
        out["ready"] = True
        checks = pre_checks(facts)
        if checks:
            out["checks"] = checks
            out["count"] = [sum(1 for c in checks if c["state"] == "done"), len(checks)]
        return out
    return _step("jump", "open", act=msg("do_jump_none"))


def _check(key: str, ok: bool, text: Dict[str, Any], warn: bool = False) -> Dict[str, Any]:
    return {"key": key, "state": "done" if ok else "open", "warn": bool(warn and not ok), "text": text}


def pre_checks(facts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """E2 (KONZEPT §12, "before takeoff"): FUEL · SCOOP · CARRIER · TRITIUM -
    each only where it applies, each ticks itself; an open one never holds
    the jump and is amber only for fuel."""
    pj = _d(facts, "prejump")
    out = []
    f = pj.get("fuel") if isinstance(pj.get("fuel"), dict) else {}
    have, need = _n(f.get("jumps_left")), max(1, _n(f.get("need")) or 1)
    if have is not None:
        ok_text = msg("pj_fuel_one") if need == 1 else msg("pj_fuel_ok", n=need)
        calm = bool(f.get("calm"))       # KOMFORT: a scoop star lies ahead - short, but nothing to hurry for
        short = msg("pj_fuel_short_scoop" if calm else "pj_fuel_short", have=max(0, have), n=need)
        out.append(_check("fuel", have >= need, ok_text if have >= need else short, warn=not calm))
    sc = pj.get("scoop") if isinstance(pj.get("scoop"), dict) else {}
    if sc and not sc.get("full") and sc.get("fitted") is not False:      # NS1: no scoop, no scoop check
        n = max(1, _n(sc.get("n")) or 1)
        ok = bool(sc.get("target")) or bool(sc.get("route"))
        out.append(_check("scoop", ok, msg("pj_scoop_target") if sc.get("target") else
                          msg("pj_scoop_route", n=n) if ok else msg("pj_scoop_none", n=n)))
    c = pj.get("carrier") if isinstance(pj.get("carrier"), dict) else {}
    after, reach = c.get("after_ly"), c.get("reach_ly")
    if after is not None and reach is not None and _f(after) != float("inf") and _f(reach) != float("inf"):
        ok = float(after) <= float(reach)
        out.append(_check("carrier", ok, msg("pj_carrier_ok", ly=_ly(after)) if ok
                          else msg("pj_carrier_far", ly=_ly(after), r=_ly(reach))))
    tr = pj.get("tritium") if isinstance(pj.get("tritium"), dict) else {}
    if tr and _n(tr.get("need")):
        args = {"have": _n(tr.get("have")) or 0, "need": _n(tr.get("need"))}
        out.append(_check("tritium", not tr.get("short"),
                          msg("pj_tritium_short" if tr.get("short") else "pj_tritium_ok", **args)))
    rk = risk(facts)
    if rk is not None and rk["warn"]:
        out.append(_check("data", False, rk["text"]))       # E5: shown, never ticked
    return out


STEP_FN = {"fss": step_fss, "dss": step_dss, "panel": step_panel, "bodies": step_bodies, "jump": step_jump}


# ---------------------------------------------------------------------------
# modes without a sphere (KONZEPT §6)
# ---------------------------------------------------------------------------

def detect_mode(facts: Dict[str, Any]) -> str:
    """sphere | free | mining | bubble - automatic unless the profile fixes "sphere"."""
    prof = profile_of(facts)
    if _d(facts, "sphere").get("active"):
        return "sphere"
    if prof.get("mode") == "sphere":
        return "free"
    m = _d(facts, "mining")
    if facts.get("mining_recent") or m.get("hotspot"):
        return "mining"
    if facts.get("docked") or _d(facts, "system").get("populated"):
        return "bubble"
    return "free"


def mining_steps(facts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """HOTSPOT · PROSPECTOR · CARGO · CARRIER (the last only when a jump plan
    needs tritium). CARGO counts the ore: limpets fill the hold too, but the
    goal is a hold full of ore with none left (22.12.2026: 322/322 with 58
    limpets aboard sent you home)."""
    m = _d(facts, "mining")
    cap, used = _n(m.get("capacity")), _n(m.get("cargo")) or 0
    limpets = min(used, _n(m.get("limpets")) or 0)
    hs = m.get("hotspot")
    out = [_step("hotspot", "done" if m.get("at_ring") else "open",
                 act=msg("do_hotspot", name=hs) if hs else msg("do_hotspot_none")),
           _step("prospector", "done" if (_n(m.get("prospected")) or 0) > 0 else "open",
                 detail=raw(m.get("best")) if m.get("best") else None, act=msg("do_prospect"))]
    full = bool(cap) and used >= cap
    act = msg("do_cargo_limpets", n=limpets) if full and limpets else msg("do_cargo", n=max(0, (cap or 0) - used))
    out.append(_step("cargo", "done" if full and not limpets else "open",
                     count=(min(used - limpets, cap), cap) if cap else None, act=act if cap else None))
    if m.get("tritium"):
        out.append(_step("carrier", "open", act=msg("do_carrier")))
    return out


# ---------------------------------------------------------------------------
# E5: unsold data at stake
# ---------------------------------------------------------------------------

def risk(facts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a loss would cost (unsold.py's sum) and how far the own carrier
    is; amber above the threshold. None when nothing is unsold."""
    r = _d(facts, "risk")
    cr = _f(r.get("unsold"))
    if cr == float("inf") or cr <= 0:
        return None
    th = _f(r.get("threshold"))
    th = RISK_DEFAULT if th == float("inf") or th <= 0 else th
    ly = _f(r.get("carrier_ly"))
    text = (msg("risk_carrier", cr=cr_text(cr), ly="{:,.0f}".format(ly)) if ly != float("inf")
            else msg("risk_plain", cr=cr_text(cr)))
    return {"key": "risk", "cr": int(cr), "ly": None if ly == float("inf") else round(ly, 1),
            "warn": cr >= th, "text": text}


# ---------------------------------------------------------------------------
# E3: the flight plan of the sphere (FMS page PROGRESS)
# ---------------------------------------------------------------------------

def _mean(xs: List[float]) -> Optional[float]:
    v = [x for x in xs if x == x and x != float("inf")]
    return sum(v) / len(v) if v else None


def flightplan(facts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The whole sphere above the system's list: systems done of all known
    (done = visited, the survey's own count), the time left as open systems x
    the mean minutes per surveyed system (a sum over many systems follows the
    mean, as in STATISTICS) - None below PLAN_MIN_N learnt."""
    sp = _d(facts, "sphere")
    total, done = _n(sp.get("total")), _n(sp.get("done"))
    if not sp.get("active") or not total or total <= 0 or done is None:
        return None
    done = max(0, min(done, total))
    raw_ = sp.get("minutes")
    mins = [_f(m) for m in (raw_ if isinstance(raw_, (list, tuple)) else [])
            if isinstance(m, (int, float)) and not isinstance(m, bool) and m > 0]
    per = _mean(mins)
    hours = (total - done) * per / 60.0 if per is not None and len(mins) >= PLAN_MIN_N else None
    return {"done": done, "total": total, "open": total - done, "pct": round(100.0 * done / total, 1),
            "hours": round(hours, 2) if hours is not None else None, "n": len(mins),
            "min_per_system": round(per, 1) if per is not None else None}


def eta_text(hours: Any) -> str:
    """'~1h50', '~40 min' - or '–' when not learnt."""
    if hours is None or _f(hours) == float("inf"):
        return "–"
    m = int(round(float(hours) * 60))
    return "~%d min" % m if m < 60 else "~%dh%02d" % (m // 60, m % 60)


def plan_text(res: Dict[str, Any]) -> str:
    """'Sphere 23/37 ~1h50' - the panel's suffix; '' without a sphere."""
    p = res.get("plan")
    return "Sphere %d/%d %s" % (p["done"], p["total"], eta_text(p.get("hours"))) if p else ""


# ---------------------------------------------------------------------------
# E1: the emergencies, folded from the journal and Status.json
# ---------------------------------------------------------------------------

FLAG_LOW_FUEL = 1 << 19
FLAG_OVERHEATING = 1 << 20
FLAG_SCOOPING = 1 << 11


class Alerts:
    """The emergencies as the journal tells them - the plugin feeds it event
    by event, the FIS replays its archive since the last LoadGame into a new
    one; both hand facts() to build()."""

    def __init__(self) -> None:
        self.low_fuel = False
        self.fuel_t: Optional[float] = None
        self.scooping = False
        self.heat_t: Optional[float] = None
        self.heat_damage = False
        self.hull: Optional[float] = None       # Health 0..1 below HULL_LOW, until repaired
        self.hull_jumped = False
        self.hull_t: Optional[float] = None
        self.fsd_t: Optional[float] = None
        self.loss_t: Optional[float] = None

    def feed(self, ev: str, e: Dict[str, Any], t: float) -> bool:
        """One journal event at time t; True when an emergency changed."""
        before = self._sig()
        if ev in ("HeatWarning", "HeatDamage"):
            self.heat_t = t
            self.heat_damage = self.heat_damage or ev == "HeatDamage"
        elif ev == "HullDamage":
            self._hull(e, t)
        elif ev == "Loadout":
            self._loadout(e, t)
        elif ev in ("Repair", "RepairAll"):
            items = [str(i).lower() for i in (e.get("Items") or [e.get("Item")])]
            if ev == "RepairAll" or "hull" in items or "all" in items:
                self.hull, self.hull_jumped = None, False
        elif ev == "JetConeDamage":
            self.fsd_t = t
        elif ev in ("FSDJump", "CarrierJump"):
            self.fsd_t = None
            self.hull_jumped = self.hull is not None
        elif ev == "Died":
            self.__init__()                         # a new ship: its damage is gone
            self.loss_t = t
        elif ev in ("LoadGame", "Location", "Resurrect") and self.loss_t is not None and t > self.loss_t:
            self.loss_t = None                      # E6 keeps it in the debrief
        return self._sig() != before

    def _loadout(self, e: Dict[str, Any], t: float) -> None:
        """The Loadout knows the hull of the ship you sit in now - after a
        login (HullDamage was a session ago) or a change of ship (22.12.2026:
        the old ship's 32 % stayed)."""
        try:
            h = float(e.get("HullHealth"))
        except (TypeError, ValueError):
            return
        if h >= HULL_LOW:
            self.hull, self.hull_jumped = None, False
        elif self.hull is None:
            self.hull, self.hull_t = h, t
        else:
            self.hull = h

    def _hull(self, e: Dict[str, Any], t: float) -> None:
        if not e.get("PlayerPilot", True) or e.get("Fighter"):
            return                                  # cockpitinfo: the own ship only
        try:
            h = float(e.get("Health"))
        except (TypeError, ValueError):
            return
        if h < HULL_LOW:
            if self.hull is None:
                self.hull_t = t
            self.hull, self.hull_jumped = h, False

    def status(self, flags: Any, t: float) -> bool:
        """Status.json's flags; True when an emergency changed."""
        try:
            f = int(flags or 0)
        except (TypeError, ValueError):
            return False
        before = self._sig()
        low = bool(f & FLAG_LOW_FUEL)
        if low and not self.low_fuel:
            self.fuel_t = t
        self.low_fuel, self.scooping = low, bool(f & FLAG_SCOOPING)
        if f & FLAG_OVERHEATING:
            self.heat_t = t
        return self._sig() != before

    def _sig(self) -> Tuple[Any, ...]:
        return (self.low_fuel, self.heat_t is not None, self.heat_damage, self.hull, self.hull_jumped,
                self.fsd_t, self.loss_t)

    def expired(self, now: float) -> bool:
        """True once the heat list should close (no heat message for HEAT_CLOSE_S)."""
        if self.heat_t is not None and now - self.heat_t >= HEAT_CLOSE_S:
            self.heat_t, self.heat_damage = None, False
            return True
        return False

    def facts(self, jumps_left: Any = None, scoop: Any = None, refuel: Any = None,
              calm: bool = False) -> Dict[str, Any]:
        """The facts["alerts"] of build(); scoop False: no fuel scoop fitted (NS1).
        refuel (NS3, no scoop only): the nearest refuel point (a dict with
        name, system, dist), False when the check found none, None when unknown.
        calm (KOMFORT): the low warning is quiet - a scoop star lies ahead (fuelsafe.calm)."""
        out: Dict[str, Any] = {}
        n = _n(jumps_left)
        if self.low_fuel or (n is not None and n < 1):
            out["fuel"] = {"low": True, "jumps_left": n, "at": self.fuel_t if self.low_fuel else None}
            if scoop is False:
                out["fuel"].update(_no_scoop_fact(refuel))
            if calm:
                out["fuel"]["calm"] = True
        if self.heat_t is not None:
            out["heat"] = {"at": self.heat_t, "damage": self.heat_damage, "scooping": self.scooping}
        if self.hull is not None:
            out["hull"] = {"health": self.hull, "jumped": self.hull_jumped, "at": self.hull_t}
        if self.fsd_t is not None:
            out["fsd"] = {"at": self.fsd_t}
        if self.loss_t is not None:
            out["loss"] = {"at": self.loss_t}
        return out


def _no_scoop_fact(refuel: Any) -> Dict[str, Any]:
    """NS1/NS3: the fuel facts of a ship without a fuel scoop - the refuel
    point (only what the flow shows) or False when none was found."""
    out: Dict[str, Any] = {"no_scoop": True}
    if isinstance(refuel, dict) and refuel.get("name"):
        out["refuel"] = {k: refuel.get(k) for k in ("name", "system", "dist", "pad", "kind", "source", "ts")}
    elif refuel is False:
        out["refuel"] = False
    return out


def _nn_no_scoop(a: Dict[str, Any], n: Optional[int]) -> List[Dict[str, Any]]:
    """NS1/NS3: refuel at a station or carrier - the nearest known one, or
    that none is known in reach. Never a scoop star."""
    items = [msg("fuel_below_one") if n is not None and n < 1 else msg("fuel_jumps", n=n) if n is not None
             else msg("fuel_no_scoop")]
    p = a.get("refuel")
    if isinstance(p, dict) and p.get("name"):
        items.append(msg("fuel_refuel_at", name=p["name"], system=p.get("system") or "", ly=_ly(p.get("dist"))))
        return items
    if n is not None:
        items.append(msg("fuel_no_scoop"))
    if p is False:
        items.append(msg("fuel_refuel_none"))
    return items


def _nn_fuel(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    n = _n(a.get("jumps_left"))
    calm = bool(a.get("calm")) and n is not None and n > CALM_MIN_JUMPS     # critical is never calm
    if a.get("no_scoop"):          # NS1: a scoop star is no help without a scoop
        return ("danger" if n is not None and n < 1 else "warn"), _nn_no_scoop(a, n)
    if calm:                       # KOMFORT: nothing to hurry for
        return "calm", [msg("fuel_jumps", n=n), msg("fuel_scoop_ahead")]
    items = [msg("fuel_below_one") if n is not None and n < 1 else
             msg("fuel_jumps", n=n) if n is not None else msg("fuel_scoop_any")]
    sc = a.get("scoop") if isinstance(a.get("scoop"), dict) else None
    if sc and sc.get("name"):
        items.append(msg("fuel_scoop_at", name=sc["name"], ly=_ly(sc.get("ly"))))
    elif n is not None:
        items.append(msg("fuel_scoop_any"))
    return ("danger" if n is not None and n < 1 else "warn"), items


def _nn_heat(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    items = [msg("heat_damage" if a.get("damage") else "heat_warning")]
    items.append(msg("heat_scooping") if a.get("scooping") else msg("heat_distance"))
    return NN_LEVEL["heat"], items


def _nn_hull(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    try:
        pct = int(round(float(a.get("health")) * 100))
    except (TypeError, ValueError):
        pct = 0
    items = [msg("hull_pct", pct=pct)]
    if a.get("afmu") is not None:
        items.append(msg("hull_afmu") if a["afmu"] else msg("hull_no_afmu"))
    if a.get("carrier_ly") is not None:
        items.append(msg("hull_carrier", ly=_ly(a["carrier_ly"])))
    else:
        items.append(msg("hull_repair"))
    return NN_LEVEL["hull"], items


def _nn_fsd(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    return NN_LEVEL["fsd"], [msg("fsd_hit"), msg("fsd_check"), msg("fsd_synth")]


def _nn_loss(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    items = []
    if _n(a.get("unsold")):
        items.append(msg("loss_unsold", cr="{:,.0f}".format(float(a["unsold"]))))
    items.append(msg("loss_where"))
    return NN_LEVEL["loss"], items


def _nn_threat(a: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    """The threat list: its level and its lines come prepared in the facts (threatwarn.nn_facts)."""
    return (a["level"] if a.get("level") in ("danger", "warn") else "warn"), list(a.get("items") or [])


NN_FN = {"threat": _nn_threat, "fuel": _nn_fuel, "heat": _nn_heat, "hull": _nn_hull, "fsd": _nn_fsd, "loss": _nn_loss}


def nn_lists(facts: Dict[str, Any], now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The open emergency lists, danger before warn, then the oldest first;
    and the quiet chips (the hull after the next jump)."""
    al = _d(facts, "alerts")
    lists, chips = [], []
    for i, key in enumerate(NN_KEYS):
        a = al.get(key)
        if not isinstance(a, dict):
            continue
        if key == "heat" and now is not None and a.get("at") is not None and now - _f(a["at"]) >= HEAT_CLOSE_S:
            continue
        if key == "hull" and a.get("jumped"):
            chips.append({"key": "hull", "text": NN_FN["hull"](a)[1][0]})
            continue
        level, items = NN_FN[key](a)
        rk = risk(facts)
        if key in ("hull", "heat", "threat") and rk is not None:
            items = items + [rk["text"]]                  # E5: what is at stake, in the list
        title = (a.get("title") if isinstance(a.get("title"), dict) else raw("THREAT")) if key == "threat" \
            else msg("nn_" + key)
        lists.append({"key": key, "level": level, "title": title, "items": items,
                      "at": a.get("at"), "_order": (LEVEL_RANK.get(level, 9), _f(a.get("at")), i)})
    lists.sort(key=lambda x: x["_order"])
    for x in lists:
        x.pop("_order", None)
    return lists, chips


# ---------------------------------------------------------------------------
# the whole list
# ---------------------------------------------------------------------------

def _next(steps: List[Dict[str, Any]], mode: str) -> Optional[Dict[str, Any]]:
    """The first step not done that applies; JUMP last - it only waits."""
    for s in steps:
        if s["key"] != "jump" and s["state"] in ("open", "active") and s.get("act"):
            return s
    for s in steps:
        if s["key"] in ("jump",):
            return s
    if mode == "mining":
        return {"key": "cargo", "act": msg("do_mining_done")}
    return None


def build(facts: Optional[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Any]:
    """The task list of the current system, the open emergency lists (E1)
    in front of it. Never raises on odd facts."""
    facts = facts if isinstance(facts, dict) else {}
    out = _build_list(facts)
    out["nn"], out["chips"] = nn_lists(facts, now)
    out["plan"] = flightplan(facts)
    rk = risk(facts)
    if rk is not None:
        out["chips"].append({"key": "risk", "text": rk["text"], "warn": rk["warn"]})
    out["risk"] = rk
    return out


def _build_list(facts: Dict[str, Any]) -> Dict[str, Any]:
    prof = profile_of(facts)
    mode = detect_mode(facts)
    sys_ = _d(facts, "system")
    if mode == "bubble":
        s = _d(facts, "session")
        nxt = msg("bubble_today", n=_n(s.get("systems")) or 0, ly="{:,.0f}".format(float(s.get("ly") or 0))) \
            if _n(s.get("systems")) else msg("bubble")
        return {"mode": mode, "system": sys_.get("name"), "profile": prof["name"], "steps": [],
                "next": {"key": None, "text": nxt}}
    if mode == "mining":
        steps = mining_steps(facts)
    else:
        steps = [STEP_FN[k](facts, prof) for k in STEP_KEYS]
    nxt = _next(steps, mode)
    if nxt is not None and nxt.get("state") in ("open", "done"):
        nxt["state"] = "active"
    out = {"mode": mode, "system": sys_.get("name"), "profile": prof["name"], "steps": steps,
           "next": {"key": nxt.get("key") if nxt else None, "text": nxt.get("act") if nxt else None}}
    if nxt is not None and nxt.get("key") == "jump":
        open_ = [c for c in nxt.get("checks") or [] if c["state"] == "open"]
        if open_:
            out["next"]["note"] = open_[0]["text"]          # E2: the open check stands in "Next"
            out["next"]["warn"] = open_[0]["warn"]
    return out


# ---------------------------------------------------------------------------
# E8 (5.3.0): the pages' priority - only the cockpit displays (view `display`)
# ---------------------------------------------------------------------------
#
# Like the Airbus ECAM: a cause raises the page that shows it; a display
# calls the page up, returns when the cause is over, and a page switched away
# from counts as acknowledged (CLR) until its level rises. The FIS's own
# view runs these rules in the browser (views/display.js); Displayer below
# is their reference, tested on its own. The overlay, the EDMC panel and the
# FIS tabs never switch pages (only E1 applies there).
#
# The levels agree with the SITUATION column (situation.PRIORITY: "warnings
# first, then tasks, then information"): danger and caution are its warnings
# (hazard, risk), advisory is a task changing, normal the rest.

PRIO = {"calm": 0, "danger": 3, "warn": 2, "fuel": 2, "risk": 2, "arrive": 1, "target": 1, "sphere_done": 1,
        "session_end": 1}
LEVEL_NAME = {3: "warning", 2: "caution", 1: "advisory", 0: "normal"}
# 5.4.0: + lamps, target, surface (PLANET CLOSE), mining, system and pad (LANDING PAD), pages the commander
# or the situation layer switches to (MFD pages): no cause ever raises them, so page_causes keeps their lists empty
DISPLAY_PAGES = ("tasks", "jump", "fuel", "flightplan", "debrief", "nn", "lamps", "target", "surface", "mining",
                 "system", "pad", "approach")     # 18.12.2026: + APPROACH
IDLE_S = 10.0                       # rule 4: an advisory waits for a display left alone this long


def _cause(key: str, level: int) -> Dict[str, Any]:
    return {"key": key, "level": level}


def page_causes(res: Dict[str, Any], facts: Dict[str, Any], session_closed: Any = None,
                fuel_low: bool = False) -> Dict[str, List[Dict[str, Any]]]:
    """Per page the causes that raise it now: [{"key", "level"}]. A cause has
    one key wherever it shows (the fuel on `nn` and on `fuel`), so one
    acknowledgement covers it. `session_closed`: when the last session ended
    (the debrief's), or None; `fuel_low`: the tank's own state (5 full jumps
    or fewer, the plugin's FuelState thresholds)."""
    res, facts = res if isinstance(res, dict) else {}, facts if isinstance(facts, dict) else {}
    out: Dict[str, List[Dict[str, Any]]] = {p: [] for p in DISPLAY_PAGES}
    for x in res.get("nn") or []:
        c = _cause(x["key"], PRIO.get(x.get("level"), 2))
        out["nn"].append(c)
        if x["key"] == "fuel":
            out["fuel"].append(c)
    jmp = next((s for s in res.get("steps") or [] if s.get("key") == "jump"), None) or {}
    if any(ch.get("key") == "fuel" and ch.get("state") == "open" and ch.get("warn") for ch in jmp.get("checks") or []) \
            and not any(c["level"] for c in out["fuel"]):
        out["fuel"] = [_cause("fuel", PRIO["fuel"])]    # E2: not enough fuel for the route (a calm cause yields)
    if fuel_low and not out["fuel"]:
        out["fuel"].append(_cause("fuel", PRIO["fuel"]))          # few full jumps left in the tank
    rk = res.get("risk") or {}
    if rk.get("warn"):
        out["tasks"].append(_cause("risk", PRIO["risk"]))
    sys_ = _d(facts, "system")
    if sys_.get("id64") or sys_.get("name"):
        out["tasks"].append(_cause("arrive:%s" % (sys_.get("id64") or sys_.get("name")), PRIO["arrive"]))
    j = _d(facts, "jump")
    if j.get("name") and j.get("source") == "target":
        out["jump"].append(_cause("target:%s" % j["name"], PRIO["target"]))
    pl = res.get("plan") or {}
    if pl.get("total") and pl.get("done") == pl.get("total"):
        out["flightplan"].append(_cause("sphere_done:%s" % pl["total"], PRIO["sphere_done"]))
    if session_closed:
        out["debrief"].append(_cause("session_end:%s" % session_closed, PRIO["session_end"]))
    return out


def page_level(causes: List[Dict[str, Any]]) -> int:
    """A page's level: its strongest cause, 0 without one."""
    return max((int(c.get("level") or 0) for c in causes or []), default=0)


class Displayer:
    """
    E8 rules 1-4 for one display, the reference of views/display.js:

    1. A page of a higher level calls itself up: level 3 on a `main` display,
       2 and 1 on the `side` one (on `main` too when it has no side display).
       A `fixed` display is never taken over: it shows a chip at the edge.
    2. When the cause is over, the display returns to the page before.
    3. Switching away from a page with causes acknowledges them (CLR): they
       call nothing up again until their level rises; a chip stays meanwhile.
    4. An advisory (level 1) waits until the display was left alone IDLE_S,
       and only with `auto` on; caution and warning come at once.

    5.4.0 (spec 5): while `hold_advisories` is set - the situation layer wants a
    situation page - no advisory calls itself up, and a page called up by
    advisories only is released (not acknowledged, not marked seen), so the layer
    can turn and the advisory comes up again once the layer is back at its base.

    19.12.2026 (user: in a fight the display changes nothing by itself): while
    `hold_all` is set - a fight or a combat zone (combat_hold) - no page calls
    itself up and a page called up before is released where it stands (nothing
    acknowledged, nothing marked seen); its causes stay as chips at the edge and
    come up again once the fight is over.

    Times are passed in (seconds); nothing here reads a clock.
    """

    def __init__(self, ring: Any = ("tasks",), role: str = "main", auto: bool = True, side: bool = False) -> None:
        self.ring = [p for p in ring or () if p in DISPLAY_PAGES] or ["tasks"]
        self.role = role if role in ("main", "side", "fixed") else "main"
        self.auto, self.side = bool(auto), bool(side)
        self.cur = self.ring[0]
        self.back: Optional[str] = None
        self.pushed: Optional[set] = None
        self.acked: Dict[str, int] = {}
        self.seen: set = set()
        self.touched = float("-inf")
        self._causes: Dict[str, List[Dict[str, Any]]] = {}
        self.hold_advisories = False
        self.hold_all = False           # 19.12.2026: a fight - nothing calls itself up

    def takes(self, level: int) -> bool:
        """Rule 1: which levels this display calls up."""
        if self.role == "fixed" or level <= 0:
            return False
        if self.role == "side":
            return level in (1, 2)
        return level == 3 or not self.side

    def touch(self, t: float) -> None:
        """The commander used the display (rule 4)."""
        self.touched = t

    def go(self, page: str, t: float) -> None:
        """The commander switches to `page`: what the page shown had is acknowledged (rule 3)."""
        for c in self._causes.get(self.cur) or []:
            if c["level"] >= 2:
                self.acked[c["key"]] = max(c["level"], self.acked.get(c["key"], 0))
            self.seen.add(c["key"])
        self.cur, self.back, self.pushed = page, None, None
        self.touch(t)

    def turn(self, page: str) -> None:
        """Page turning and the situation layer (displayer.js turn): no acknowledgement, never over a called-up page."""
        if self.pushed is None:
            self.cur = page

    def _quiet(self, c: Dict[str, Any]) -> bool:
        return c["key"] in self.acked or (c["level"] == 1 and c["key"] in self.seen)

    def _pick(self, causes: Dict[str, List[Dict[str, Any]]], t: float) -> Optional[Tuple[str, int]]:
        if self.hold_all:
            return None
        here = max((c["level"] for c in causes.get(self.cur) or [] if not self._quiet(c)), default=0)
        best: Optional[Tuple[int, int, int, str]] = None
        for i, page in enumerate(DISPLAY_PAGES):
            for c in causes.get(page) or []:
                lv = c["level"]
                if page == self.cur or self._quiet(c) or not self.takes(lv) or lv <= here:
                    continue
                if lv == 1 and (self.hold_advisories or not self.auto or t - self.touched < IDLE_S):
                    continue
                rank = (lv, 1 if page in self.ring else 0, -i, page)
                if best is None or rank > best:
                    best = rank
        return (best[3], best[0]) if best else None

    def tick(self, causes: Dict[str, List[Dict[str, Any]]], t: float) -> Dict[str, Any]:
        """The causes now (page_causes) -> the page to show and the edge chips."""
        causes = {p: [c for c in causes.get(p) or [] if isinstance(c, dict) and c.get("key")]
                  for p in DISPLAY_PAGES} if isinstance(causes, dict) else {}
        live = {c["key"]: int(c.get("level") or 0) for lst in causes.values() for c in lst}
        for k in [k for k, lv in self.acked.items() if k not in live or live[k] > lv]:
            del self.acked[k]                                   # over, or worse than acknowledged
        self.seen &= set(live)
        if self.pushed is not None and not (self.pushed & set(live)):
            self.cur, self.back, self.pushed = self.back or self.ring[0], None, None      # rule 2
        released = self._yield_advisories(live)
        pick = self._pick(causes, t)
        if pick is not None:
            if self.pushed is None:
                self.back = self.cur
            self.cur = pick[0]
            self.pushed = {c["key"] for c in causes[pick[0]] if c["level"] == pick[1]}
        for c in causes.get(self.cur) or []:
            if c["level"] == 1 and c["key"] not in released:
                self.seen.add(c["key"])
        self._causes = causes
        return {"page": self.cur, "back": self.back, "chips": self.chips(causes)}

    def _yield_advisories(self, live: Dict[str, int]) -> set:
        """5.4.0: a page called up by advisories only gives way to the situation layer - released
        where it stands, nothing acknowledged; the keys released (not marked seen in this tick).
        19.12.2026: in a fight (hold_all) any called-up page is released so."""
        if self.pushed is not None and (self.hold_all or (self.hold_advisories
                                                          and all(live.get(k) == 1 for k in self.pushed))):
            out = self.pushed
            self.back, self.pushed = None, None
            return out
        return set()

    def chips(self, causes: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        """The edge chips: each caution or warning not on the page shown,
        once, at the page it calls up (the ring's first)."""
        shown = {c["key"] for c in causes.get(self.cur) or []}
        out: Dict[str, Dict[str, Any]] = {}
        for i, page in enumerate(DISPLAY_PAGES):
            for c in causes.get(page) or []:
                if c["level"] < 2 or c["key"] in shown:
                    continue
                old = out.get(c["key"])
                if old is None or (page in self.ring and old["page"] not in self.ring):
                    out[c["key"]] = {"key": c["key"], "page": page, "level": c["level"]}
        return sorted(out.values(), key=lambda x: (-x["level"], x["key"]))


DWELL_S = 8.0                       # the situation layer switches at most this often (DWELL_FREE excepted)
DWELL_FREE = ("pad", "lamps", "approach", "surface")    # pages the layer shows at once, without the dwell
TARGET_STABLE_S = 3.0               # a selection must be held this long before TARGET shows it


def combat_hold(sit: Any) -> bool:
    """19.12.2026: a fight now or a stay in a combat zone (the display's situation `combat`,
    displaytarget.in_combat) - the cockpit displays change no page by themselves but to TARGET."""
    return isinstance(sit, dict) and bool(sit.get("combat"))


class SituationLayer:
    """
    5.4.0: the page that fits the situation, below the Displayer (the reference of
    web/js/situation.js; pure, times passed in). 19.12.2026 first: in a fight or a combat zone
    (combat_hold) the locked ship (target, at once), else the page shown stays - no other
    page turns by itself (user: the pilot fights). Then the rules in rank order: a landing pad granted
    (pad, 5.4), lamps (level >= 2), a locked ship in a fight (target, 19.12.2026, without the
    dwell), an approach to a known settlement (approach, 18.12.2026),
    surface, mining, a new FSD target (jump, DWELL_S), a stable new selection (target, not in
    FSS/DSS), else base(). Gates: a called-up page, a touched display (IDLE_S), the page already
    shown, a page not on the device, and the dwell since the layer's own last switch (pad, lamps,
    approach and surface are exempt from the dwell).
    """

    def __init__(self, avail: Any = (), lamps: bool = True, tablet3d: bool = True) -> None:
        self.avail = [p for p in avail or () if p in DISPLAY_PAGES]
        self.lamps, self.tablet3d = bool(lamps), bool(tablet3d)
        self._init = False
        self._key: Optional[str] = None             # the selection now
        self._key_t = 0.0                           # since when
        self._ts: Any = None                        # the last fsd_target.ts seen
        self._jump_t: Optional[float] = None        # when a new ts was first seen
        self._switch_t = float("-inf")              # the layer's last switch
        self._target_key: Optional[str] = None      # the selection the layer last switched to target for
        self.busy = False                           # the last observation wants a situation page (not the base)
        self.want: Optional[str] = None             # the page the last observation or decision wants
        self._first = True                          # the last observation was the first call

    def _has(self, page: str) -> bool:
        return page in self.avail and (page != "system" or self.tablet3d)

    def base(self) -> str:
        """The page when nothing else applies: SYSTEM where it is available, else TASKS."""
        return "system" if self._has("system") else "tasks"

    def _track(self, sit: Dict[str, Any], t: float) -> None:
        dest, lock = sit.get("destination"), sit.get("ship_locked")
        key = (dest.get("key") if isinstance(dest, dict) else None) or lock or None
        ft = sit.get("fsd_target")
        ts = ft.get("ts") if isinstance(ft, dict) else None
        if not self._init:                          # the first call: what is there is already seen
            self._init, self._key, self._key_t, self._ts, self._target_key = True, key, t, ts, key
            return
        if key != self._key:
            self._key, self._key_t = key, t
        if ts is not None and ts != self._ts:
            self._ts, self._jump_t = ts, t

    def _wanted_target(self, sit: Dict[str, Any], t: float, cur: str) -> bool:
        if self._key is None or t - self._key_t < TARGET_STABLE_S or sit.get("gui_focus") in (9, 10):
            return False
        return self._key != self._target_key or cur == "target"

    def _wanted(self, sit: Dict[str, Any], t: float, cur: str) -> str:
        if combat_hold(sit):
            return "target" if sit.get("ship_locked") else cur      # 19.12.2026: a fight changes nothing else
        if sit.get("pad"):
            return "pad"
        if self.lamps and (sit.get("lamps_level") or 0) >= 2:
            return "lamps"
        if sit.get("approach"):
            return "approach"
        if sit.get("surface"):
            return "surface"
        if sit.get("mining"):
            return "mining"
        if self._jump_t is not None and t - self._jump_t < DWELL_S:
            return "jump"
        if self._wanted_target(sit, t, cur):
            return "target"
        return self.base()

    def observe(self, sit: Dict[str, Any], t: float, cur: str) -> None:
        """What the situation is now: tracks the selection and the FSD target and sets `busy` - before
        the Displayer's tick, so it holds advisories in the same tick."""
        sit = sit if isinstance(sit, dict) else {}
        self._first = not self._init
        self._track(sit, t)
        self.want = self._wanted(sit, t, cur)
        self.busy = self.want != self.base() and self._has(self.want)     # the Displayer holds advisories meanwhile

    def decide(self, sit: Dict[str, Any], t: float, cur: str, pushed: bool, touched: float) -> Optional[str]:
        """The page to turn to now, or None (see the class doc for the gates) - after the Displayer's
        tick, with the page it left; no tracking."""
        sit = sit if isinstance(sit, dict) else {}
        page = self.want = self._wanted(sit, t, cur)
        if self._first or pushed or t - touched < IDLE_S:
            return None
        if page == cur or not self._has(page):
            return None
        if page not in DWELL_FREE and not (page == "target" and sit.get("combat")) and t - self._switch_t < DWELL_S:
            return None
        self._switch_t = t
        if page == "target":
            self._target_key = self._key
        return page

    def step(self, sit: Dict[str, Any], t: float, cur: str, pushed: bool, touched: float) -> Optional[str]:
        """observe and decide in one: the page to turn to now, or None."""
        self.observe(sit, t, cur)
        return self.decide(sit, t, cur, pushed, touched)


def layer_on(prof: Dict[str, Any]) -> bool:
    """The situation layer runs on this display (situation.js layerOn): the profile's `sit`, never on
    a fixed display - a fixed page is never taken over - and not while the pages turn by themselves
    (`cycle`): the turning wins."""
    return bool(prof and prof.get("sit") and prof.get("role") != "fixed" and not (prof.get("cycle") or 0) > 0)


def new_view(overview: bool = False) -> Dict[str, Any]:
    """The view state tick_display keeps across ticks (display.js newView): the overview open,
    its list of all pages, the gear panel open, the pushed set last seen, the last page turning."""
    return {"overview": bool(overview), "all_pages": False, "panel": False, "pushed_key": None, "last_cycle": 0.0}


def _cycle_page(disp: Displayer, prof: Dict[str, Any], view: Dict[str, Any], t: float) -> None:
    """The page turning (an option): the next page of the ring, never over a called-up page, not while touched."""
    cycle = prof.get("cycle") or 0
    if cycle <= 0 or disp.pushed is not None or t - view["last_cycle"] < cycle or t - disp.touched < cycle:
        return
    i = disp.ring.index(disp.cur) if disp.cur in disp.ring else -1
    disp.turn(disp.ring[(i + 1) % len(disp.ring)])
    view["last_cycle"] = t


def _sync_overview(disp: Displayer, view: Dict[str, Any]) -> None:
    """A page the Displayer calls up (a new pushed set) leaves the overview."""
    key = tuple(sorted(disp.pushed)) if disp.pushed is not None else None
    if key is not None and key != view["pushed_key"]:
        view["overview"], view["all_pages"] = False, False
    view["pushed_key"] = key


def _layer_turn(disp: Displayer, layer: SituationLayer, view: Dict[str, Any], sit: Dict[str, Any], t: float) -> None:
    """The layer's turn; over the overview only for a situation page (busy) after IDLE_S untouched
    (spec 5) - then the overview closes, also when the page it wants is already the one below; the
    base page alone keeps it."""
    if view["overview"] and not (layer.busy and t - disp.touched >= IDLE_S):
        return
    p = layer.decide(sit, t, disp.cur, disp.pushed is not None, disp.touched)
    if p:
        disp.turn(p)
    if view["overview"] and disp.pushed is None and (p or (not layer._first and layer.want == disp.cur)):
        view["overview"], view["all_pages"] = False, False


def tick_display(disp: Displayer, layer: Optional[SituationLayer], prof: Dict[str, Any], view: Dict[str, Any],
                 sit: Dict[str, Any], causes: Dict[str, List[Dict[str, Any]]], t: float,
                 clock: bool = False) -> Optional[Dict[str, Any]]:
    """
    One tick of a cockpit display, the reference of situation.js tickDisplay (pure; times in
    seconds): on a clock tick the page turning, the layer's observation (busy now), the Displayer
    (rules 1-4, advisories held while the layer is busy), the overview, then the situation layer's
    turn - which closes the overview for a situation page after IDLE_S untouched. Nothing while the
    gear panel is open (None). In a fight (combat_hold, 19.12.2026) no page turning and nothing
    called up: only TARGET for a locked ship. Returns the Displayer's page, back and chips after the turn.
    """
    if view.get("panel"):
        return None
    fight = combat_hold(sit)
    if clock and not fight:             # 19.12.2026: no page turning in a fight
        _cycle_page(disp, prof, view, t)
    on = layer is not None and layer_on(prof)
    if on:
        layer.observe(sit, t, disp.cur)
    disp.hold_advisories = bool(on and layer.busy)
    disp.hold_all = fight
    disp.tick(causes, t)
    _sync_overview(disp, view)
    if on:
        _layer_turn(disp, layer, view, sit, t)
    return {"page": disp.cur, "back": disp.back, "chips": disp.chips(disp._causes)}


# ---------------------------------------------------------------------------
# the short forms: panel lines and overlay block (strip A + "Next")
# ---------------------------------------------------------------------------

def _chip(s: Dict[str, Any]) -> str:
    label = render(s["label"])
    c = s.get("count")
    if s.get("checks") and c and c[0] < c[1]:
        return "%s %s%d/%d" % (label, MARK["done"], c[0], c[1])      # E2: 'Jump ✓4/5'
    if s["key"] == "panel" and s["state"] != "done" and s.get("detail"):
        label += " " + render(s["detail"])
    elif c and s["state"] != "done" and not s.get("ready") and c[1]:
        label += " %d/%d" % (c[0], c[1])
    if s.get("value") is not None and s["state"] != "done" and not s.get("low"):
        label += " " + cr_text(s["value"])                          # E4: 'DSS 0/3 ~4.2M'
    return (MARK["done"] if s["state"] == "done" or s.get("ready") else "") + label


def strip_text(res: Dict[str, Any]) -> str:
    """'✓FSS · DSS 2/3 · Bodies 0/2 · ✓Jump' - the steps that apply, then the
    quiet chips ('Hull 54 %')."""
    parts = [_chip(s) for s in res.get("steps") or [] if s["state"] != "na"]
    parts += [render(c.get("text")) for c in res.get("chips") or []]
    if parts and res.get("plan"):
        parts.append(plan_text(res))                       # E3: '· Sphere 23/37 ~1h50'
    return " · ".join(parts)


def nn_text(nn: Dict[str, Any]) -> str:
    """'FUEL LOW – 2 full-range jumps left'."""
    items = nn.get("items") or []
    return render(nn.get("title")) + (" – " + render(items[0]) if items else "")


def next_text(res: Dict[str, Any]) -> str:
    """The next action in English - while an emergency is open, its list."""
    nn = res.get("nn") or []
    if nn:
        return ("" if nn[0].get("level") == "calm" else "⚠ ") + nn_text(nn[0])
    nx = res.get("next") or {}
    text = render(nx.get("text"))
    return text + (" · " + render(nx["note"]) if nx.get("note") and text else "")


def overlay_lines(res: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The add-on block AUFGABEN: head, strip, next action (colour keys of
    overlay.COL). An open emergency list replaces it (E1): its title, its
    items, the folded strip last while there is room."""
    nn = [x for x in res.get("nn") or [] if x.get("key") != "threat"]     # the situation column carries it
    if nn:
        return _nn_overlay(nn, strip_text(res))
    p = res.get("plan")
    head = ("SPHERE %d/%d · %s  %s" % (p["done"], p["total"], eta_text(p.get("hours")), res.get("system") or "")
            if p else "TASKS  %s" % (res.get("system") or ""))
    out = [(head[:LINE_MAX], "head")]
    strip = strip_text(dict(res, plan=None))                # the head carries the sphere
    if strip:
        out.append((strip[:LINE_MAX], "data"))
    nx = res.get("next") or {}
    nt = render(nx.get("text"))
    if nt:
        out.append((("▸ " + nt)[:LINE_MAX], "data"))
    if nx.get("note"):
        out.append((("○ " + render(nx["note"]))[:LINE_MAX], "warn" if nx.get("warn") else "dim"))
    return out[:OVERLAY_MAX]


def _nn_overlay(nn: List[Dict[str, Any]], strip: str) -> List[Tuple[str, str]]:
    first = nn[0]
    col = "alert" if first.get("level") == "danger" else "dim" if first.get("level") == "calm" else "warn"
    title = ("" if first.get("level") == "calm" else "⚠ ") + render(first.get("title"))
    if len(nn) > 1:
        title += "  +" + " ".join(render(x.get("title")) for x in nn[1:])
    out = [(title[:LINE_MAX], col)]
    for it in first.get("items") or []:
        out.append((("· " + render(it))[:LINE_MAX], "data"))
    if strip and len(out) < OVERLAY_MAX:
        out.append((strip[:LINE_MAX], "dim"))
    return out[:OVERLAY_MAX]


__all__ = ["build", "risk", "cr_text", "flightplan", "eta_text", "plan_text", "pre_checks", "Alerts", "nn_lists",
           "nn_text", "detect_mode", "profile_of", "strip_text", "next_text", "overlay_lines", "render", "msg", "MSG",
           "MARK", "PROFILES", "STEP_KEYS", "PRIO", "LEVEL_NAME", "DISPLAY_PAGES", "page_causes", "page_level",
           "Displayer"]
