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
    sphere   {active, done, total, boxels_done, boxels_total}
    fss      {honk, body_count, scanned, complete}
    dss      {planets: [{short, ls, cls, terraform, bio, valuable, first, mapped}]}
    panel    {wayfinder, candidates, selected, checked}
    bodies   {stops: [{short, ls, work, done}]}
    jump     {name, ly, star_class, scoop, why, source}
    mining   {hotspot, at_ring, prospected, best, cargo, capacity, tritium}
    session  {systems, ly, minutes}
    docked, mining_recent, profile {mode, fss, dss, ...}
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

STEP_KEYS = ("fss", "dss", "panel", "bodies", "jump")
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
    "do_panel": "Panel sweep: select each system in the NAV panel, then PANEL CHECKED (GALAXY)",
    "do_body": "Fly to {body}: {work} · {ls} LS",
    "do_jump": "System done – jump: {name} · {ly} ly",
    "do_jump_none": "System done – pick the next target",
    "do_hotspot": "Fly to the hotspot: {name}",
    "do_hotspot_none": "Pick a ring hotspot",
    "do_prospect": "Prospect the rocks",
    "do_cargo": "Fill the hold: {n} t free",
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
}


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


def step_fss(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """FSS: done after all bodies are found - or the honk, with "honk is enough"."""
    f = _d(facts, "fss")
    total, scanned = _n(f.get("body_count")), _n(f.get("scanned")) or 0
    count = (min(scanned, total), total) if total else None
    if f.get("complete") or (total and scanned >= total) or (prof.get("fss") == "honk" and f.get("honk")):
        return _step("fss", "done", count=count)
    if not f.get("honk") and not total:
        return _step("fss", "open", detail=msg("do_honk"), act=msg("do_honk"))
    act = msg("do_fss", n=total - scanned) if total else msg("do_fss_unknown")
    return _step("fss", "open", count=count, act=act)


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


def step_dss(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """DSS: the planets the profile counts, mapped; the nearest open one next."""
    want = tuple(prof.get("dss") or ())
    planets = [p for p in (_d(facts, "dss").get("planets") or []) if isinstance(p, dict)]
    counted = [(p, w) for p in planets for w in [counts_for_dss(p, want)] if w]
    if not counted:
        return _step("dss", "na")
    left = sorted((pw for pw in counted if not pw[0].get("mapped")),
                  key=lambda pw: _f(pw[0].get("ls")))
    count = (len(counted) - len(left), len(counted))
    if not left:
        return _step("dss", "done", count=count)
    p, w = left[0]
    words = render(_why(p, w))
    act = msg("do_dss", body=p.get("short") or "?", why=words, ls=_ls(p.get("ls")))
    return _step("dss", "open", count=count, detail=act, act=act)


def step_panel(facts: Dict[str, Any], prof: Dict[str, Any]) -> Dict[str, Any]:
    """PANEL: only while WAYFINDER is on and own candidates are in reach; the
    commander ticks it, in FIS > GALAXY."""
    f = _d(facts, "panel")
    cand = _n(f.get("candidates")) or 0
    if not f.get("wayfinder") or cand <= 0:
        return _step("panel", "na", kind="you")
    if f.get("checked"):
        return _step("panel", "done", kind="you", detail=msg("sel", n=_n(f.get("selected")) or 0))
    return _step("panel", "open", kind="you", detail=msg("cand", n=cand), act=msg("do_panel"))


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
    """JUMP: ready once a target is known; the next action when all else is done."""
    j = _d(facts, "jump")
    if j.get("name"):
        act = msg("do_jump", name=j["name"], ly=_ly(j.get("ly")))
        out = _step("jump", "done", detail=act, act=act)
        out["ready"] = True
        return out
    return _step("jump", "open", act=msg("do_jump_none"))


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
    """HOTSPOT · PROSPECTOR · CARGO · CARRIER (the last only when a jump plan needs tritium)."""
    m = _d(facts, "mining")
    cap, used = _n(m.get("capacity")), _n(m.get("cargo")) or 0
    hs = m.get("hotspot")
    out = [_step("hotspot", "done" if m.get("at_ring") else "open",
                 act=msg("do_hotspot", name=hs) if hs else msg("do_hotspot_none")),
           _step("prospector", "done" if (_n(m.get("prospected")) or 0) > 0 else "open",
                 detail=raw(m.get("best")) if m.get("best") else None, act=msg("do_prospect"))]
    full = bool(cap) and used >= cap
    out.append(_step("cargo", "done" if full else "open", count=(min(used, cap), cap) if cap else None,
                     act=msg("do_cargo", n=max(0, cap - used)) if cap else None))
    if m.get("tritium"):
        out.append(_step("carrier", "open", act=msg("do_carrier")))
    return out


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
    """The task list of the current system. Never raises on odd facts."""
    facts = facts if isinstance(facts, dict) else {}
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
    return {"mode": mode, "system": sys_.get("name"), "profile": prof["name"], "steps": steps,
            "next": {"key": nxt.get("key") if nxt else None, "text": nxt.get("act") if nxt else None}}


# ---------------------------------------------------------------------------
# the short forms: panel lines and overlay block (strip A + "Next")
# ---------------------------------------------------------------------------

def _chip(s: Dict[str, Any]) -> str:
    label = render(s["label"])
    c = s.get("count")
    if s["key"] == "panel" and s["state"] != "done" and s.get("detail"):
        label += " " + render(s["detail"])
    elif c and s["state"] != "done" and not s.get("ready") and c[1]:
        label += " %d/%d" % (c[0], c[1])
    return (MARK["done"] if s["state"] == "done" or s.get("ready") else "") + label


def strip_text(res: Dict[str, Any]) -> str:
    """'✓FSS · DSS 2/3 · Bodies 0/2 · ✓Jump' - the steps that apply."""
    return " · ".join(_chip(s) for s in res.get("steps") or [] if s["state"] != "na")


def next_text(res: Dict[str, Any]) -> str:
    """The next action in English."""
    return render((res.get("next") or {}).get("text"))


def overlay_lines(res: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The add-on block AUFGABEN: head, strip, next action (colour keys of overlay.COL)."""
    head = "TASKS  %s" % (res.get("system") or "")
    out = [(head[:LINE_MAX], "head")]
    strip = strip_text(res)
    if strip:
        out.append((strip[:LINE_MAX], "data"))
    nt = next_text(res)
    if nt:
        out.append((("▸ " + nt)[:LINE_MAX], "data"))
    return out[:OVERLAY_MAX]


__all__ = ["build", "detect_mode", "profile_of", "strip_text", "next_text", "overlay_lines", "render",
           "msg", "MSG", "MARK", "PROFILES", "STEP_KEYS"]
