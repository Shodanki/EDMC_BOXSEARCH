# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Science report for one body - what a ship's science officer would be told.

Rule based, from fixed text building blocks: no AI. The server returns facts
as (section, id, values, level); the browser words them in the display
language (web/js/views/planet.js, table REPORT). Sections in reading order:

  class       what it is (class, size, mass, gravity / star type, age)
  record      who was first (as far as the journal knows: you or someone)
  atmosphere  atmosphere, pressure, temperature, rotation
  geology     volcanism, geological signals
  biology     signals, analysed species, genera still open, forecast
  resources   notable materials (jumponium, rare grade 4), rings and hotspots
  hazards     gravity, temperature, atmosphere, star types to keep away from
  advice      what to do here (DSS, landing, sampling, scooping)
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

# FSD injection (jumponium) recipes - the raw materials of the game's recipes
JUMPONIUM = {
    "basic": ("carbon", "vanadium", "germanium"),
    "standard": ("carbon", "vanadium", "germanium", "cadmium", "niobium"),
    "premium": ("carbon", "germanium", "arsenic", "niobium", "yttrium", "polonium"),
}
RARE_RAW = ("antimony", "polonium", "ruthenium", "technetium", "tellurium", "yttrium")
VALUABLE = ("Earthlike body", "Water world", "Ammonia world")
TOXIC_ATMO = ("ammonia", "sulphurdioxide", "sulphur dioxide", "methane", "neon")

HIGH_G = 2.0
VERY_HIGH_G = 3.0
HOT_K = 800.0
COLD_K = 60.0


def _f(section: str, key: str, level: str = "info", **v: Any) -> Dict[str, Any]:
    return {"section": section, "id": key, "level": level, "v": v}


def _biology(bio: Dict[str, Any]) -> List[Dict[str, Any]]:
    """PLANET INFO, biology: signals, what is still to sample, the forecast.
    4.11.1: a genus that reports one signal for several species (Brain
    Trees) is named, with the species the codex saw on the body."""
    out: List[Dict[str, Any]] = []
    sig, done = int(bio.get("signals") or 0), len(bio.get("species") or [])
    if not sig:
        return out
    out.append(_f("biology", "bio_signals", n=sig, a=done))
    open_genera = [gn for gn in bio.get("genera") or []
                   if gn not in {s.get("genus") for s in bio.get("species") or []}]
    open_genera += list(bio.get("open_species") or [])     # seen in the codex, not sampled
    for gn in bio.get("multi") or []:
        out.append(_f("biology", "bio_multi", level="warn" if bio.get("open_species") else "info",
                      g=gn, s=", ".join(bio.get("seen") or []) or "-"))
    if open_genera:
        out.append(_f("biology", "bio_open", level="warn", g=", ".join(open_genera)))
    elif not bio.get("genera") and bio.get("prediction"):
        top = bio["prediction"][0]
        out.append(_f("biology", "bio_forecast", g=top.get("genus"), p=round(100 * (top.get("score") or 0))))
    return out


def body_report(b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """`b` is the PLANET INFO record (fis.model.build_body)."""
    out: List[Dict[str, Any]] = []
    star = b.get("star")
    g = b.get("gravity_g")
    t = b.get("temp_k")
    flags = b.get("flags") or {}
    bio = b.get("bio") or {}

    out += _body_class(b, star, g)
    out += _body_record(b, flags)
    if not star:
        out += _body_surface(b, t, bio)
    # ---- biology
    sig, done = int(bio.get("signals") or 0), len(bio.get("species") or [])
    out.extend(_biology(bio))
    out += _body_resources(b)
    out += _body_hazards(b, star, g, t)
    out += _body_advice(b, star, flags, g, bio, sig, done)
    return out


def _body_class(b: Dict[str, Any], star: Any, g: Any) -> List[Dict[str, Any]]:
    """---- class"""
    out: List[Dict[str, Any]] = []
    if star:
        out.append(_f("class", "star", t=(star.get("type") or "?") + str(star.get("subclass") or ""),
                      lum=star.get("luminosity") or "", m=star.get("mass_sol"), age=star.get("age_my")))
    elif b.get("kind") == "Planet":
        out.append(_f("class", "planet", cls=b.get("cls") or "?", r=b.get("radius_km"),
                      m=b.get("mass_em"), g=g))
        if b.get("parent"):
            out.append(_f("class", "orbits", p=b["parent"]))
        if b.get("terraform") == "Terraformable":
            out.append(_f("class", "terraformable", level="good"))
    return out


def _body_record(b: Dict[str, Any], flags: Dict[str, Any]) -> List[Dict[str, Any]]:
    """---- discovery record"""
    out: List[Dict[str, Any]] = []
    if flags.get("first"):
        out.append(_f("record", "first_discovery", level="good"))
    elif b.get("was_discovered") is True:
        out.append(_f("record", "known_before"))
    if flags.get("first_map"):
        out.append(_f("record", "first_mapped", level="good"))
    if flags.get("footfall"):
        out.append(_f("record", "first_footfall_open", level="good"))
    dss = b.get("dss")
    if dss and dss.get("probes") is not None:
        out.append(_f("record", "dss_efficient" if dss.get("efficient") else "dss_done",
                      level="good" if dss.get("efficient") else "info",
                      p=dss["probes"], target=dss.get("target")))
    return out


def _body_surface(b: Dict[str, Any], t: Any, bio: Dict[str, Any]) -> List[Dict[str, Any]]:
    """---- atmosphere and surface, ---- geology (not for a star)"""
    out: List[Dict[str, Any]] = []
    if b.get("atmosphere") or (b.get("atmo_type") and b.get("atmo_type") != "None"):
        out.append(_f("atmosphere", "atmosphere", a=b.get("atmosphere") or b.get("atmo_type"),
                      p=b.get("pressure_atm")))
    elif b.get("kind") == "Planet":              # a ring or a belt cluster has no air to speak of
        out.append(_f("atmosphere", "no_atmosphere"))
    if t is not None:
        out.append(_f("atmosphere", "temperature", k=t, c=round(t - 273.15)))
    if b.get("tidal_lock"):
        out.append(_f("atmosphere", "tidal_lock"))
    elif b.get("rotation_d"):
        out.append(_f("atmosphere", "rotation", d=b.get("rotation_d")))
    if b.get("volcanism"):
        out.append(_f("geology", "volcanism", v=b["volcanism"]))
    elif b.get("kind") == "Planet" and b.get("landable"):
        out.append(_f("geology", "no_volcanism"))
    if bio.get("geo"):
        out.append(_f("geology", "geo_signals", n=bio["geo"]))
    return out


def _body_resources(b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """---- resources"""
    out: List[Dict[str, Any]] = []
    mats = {k.lower(): v for k, v in (b.get("materials") or [])}
    rare = [m for m in RARE_RAW if m in mats]
    if rare:
        out.append(_f("resources", "rare_materials", level="good",
                      m=", ".join("%s %.1f %%" % (m.capitalize(), mats[m]) for m in rare)))
    for grade in ("premium", "standard", "basic"):
        if all(m in mats for m in JUMPONIUM[grade]):
            out.append(_f("resources", "jumponium_" + grade, level="good"))
            break
    if b.get("rings"):
        cls = ", ".join(sorted({r.get("cls") or "?" for r in b["rings"]}))
        # a star has belts; the game names reserves only at planets, and not at every one (5.6.0)
        key = "belts" if b.get("kind") == "Star" else "rings" if b.get("reserve") else "rings_plain"
        out.append(_f("resources", key, n=len(b["rings"]), c=cls, **({"r": b["reserve"]} if key == "rings" else {})))
    if b.get("hotspots"):
        out.append(_f("resources", "hotspots", level="good",
                      h=", ".join("%s ×%s" % (h["material"], h["count"]) for h in b["hotspots"][:4])))
    return out


def _body_hazards(b: Dict[str, Any], star: Any, g: Any, t: Any) -> List[Dict[str, Any]]:
    """---- hazards"""
    out: List[Dict[str, Any]] = []
    if g is not None and g >= VERY_HIGH_G and b.get("landable"):
        out.append(_f("hazards", "gravity_very_high", level="danger", g=g))
    elif g is not None and g >= HIGH_G and b.get("landable"):
        out.append(_f("hazards", "gravity_high", level="warn", g=g))
    if t is not None and not star and t >= HOT_K:
        out.append(_f("hazards", "hot", level="warn", k=t))
    elif t is not None and not star and t <= COLD_K and b.get("landable"):
        out.append(_f("hazards", "cold", level="warn", k=t))
    atmo = (b.get("atmosphere") or "").lower().replace(" ", "")
    if b.get("landable") and any(x.replace(" ", "") in atmo for x in TOXIC_ATMO):
        out.append(_f("hazards", "toxic", level="warn", a=b.get("atmosphere")))
    if star:
        st = (star.get("type") or "")
        if st == "N":
            out.append(_f("hazards", "neutron", level="danger"))
        elif st.startswith("D"):
            out.append(_f("hazards", "white_dwarf", level="danger"))
        elif st in ("H", "SupermassiveBlackHole"):
            out.append(_f("hazards", "black_hole", level="danger"))
    return out


def _body_advice(b: Dict[str, Any], star: Any, flags: Dict[str, Any], g: Any, bio: Dict[str, Any],
                 sig: int, done: int) -> List[Dict[str, Any]]:
    """---- advice"""
    out: List[Dict[str, Any]] = []
    if star:
        out.append(_f("advice", "scoopable" if star.get("scoopable") else "not_scoopable",
                      level="good" if star.get("scoopable") else "warn"))
    elif b.get("kind") == "Planet":
        valuable = b.get("cls") in VALUABLE or b.get("terraform") == "Terraformable"
        if not flags.get("mapped") and (valuable or sig):
            out.append(_f("advice", "dss_recommended", level="warn",
                          why="bio" if sig and not valuable else "value"))
        if b.get("landable"):
            out.append(_f("advice", "landing", g=g, level="warn" if g and g >= HIGH_G else "info"))
        # 4.11.1: a species the codex saw and nobody sampled is open, even when
        # as many species as signals are done (Brain Trees: one signal, several)
        left = max(0, sig - done) + len(bio.get("open_species") or [])
        if sig and left:
            out.append(_f("advice", "sample", n=left, level="warn"))
        if sig and not left:
            out.append(_f("advice", "bio_complete", level="good"))
    return out


# ---------------------------------------------------------------- the whole system
# Observatory-style notes, in plain rules on the plugin database's rows
G = 9.80665
ECC_HIGH = 0.8
ORBIT_FAST_S = 6 * 3600          # a planet or moon around in under 6 h
ROTATION_FAST_S = 3600           # a day shorter than an hour (not tidally locked)
CLOSE_GAP_RADII = 2.0            # periapsis within two radii of the parent's surface
FAR_LS = 100000
MANY_MOONS = 8
STAR_HAZARD = {"N": "neutron", "H": "black_hole", "SupermassiveBlackHole": "black_hole"}


def _short(name: str, system: str) -> str:
    return name[len(system):].strip() if system and name and name.startswith(system) else (name or "?")


def system_report(rows: List[Dict[str, Any]], sys_out: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Facts about the whole system; `rows` are the plugin's body rows (dicts),
    `sys_out` the SYSTEM record (flags per body, FSS state)."""
    name = sys_out.get("name") or ""
    by = {r["body_id"]: r for r in rows}
    flags = {b["body_id"]: b.get("flags") or {} for b in sys_out.get("bodies") or []}
    out: List[Dict[str, Any]] = []
    s = lambda r: _short(r.get("name") or "", name)       # noqa: E731
    stars = [r for r in rows if r.get("kind") == "Star"]
    planets = [r for r in rows if r.get("kind") == "Planet"]
    # overview
    out.append(_f("class", "sys_bodies", stars=len(stars), planets=len(planets),
                  types=", ".join(sorted({r.get("star_type") or "?" for r in stars})),
                  known=sys_out.get("body_count") or "?"))
    if sys_out.get("fss_complete"):
        out.append(_f("class", "sys_fss_done", level="good"))
    else:
        out.append(_f("class", "sys_fss_open", level="warn"))
    first = [r for r in rows if r.get("kind") in ("Star", "Planet") and r.get("was_discovered") == 0]
    if first:
        out.append(_f("record", "sys_first", n=len(first), level="good"))
    # value and life
    val = [r for r in planets if r.get("planet_class") in VALUABLE or (r.get("terraform") or "") == "Terraformable"]
    if val:
        out.append(_f("record", "sys_valuable", list=", ".join(s(r) for r in val), level="good"))
    todo = [r for r in planets if flags.get(r["body_id"], {}).get("wants_dss") and not r.get("mapped")]
    bio_sig = sum(int(r.get("sig_bio") or 0) for r in planets)
    bio_done = sum(min(int(r.get("organics") or 0), int(r.get("sig_bio") or 0)) for r in planets)
    if bio_sig:
        out.append(_f("biology", "sys_bio", n=bio_sig, p=sum(1 for r in planets if r.get("sig_bio")), done=bio_done,
                      level="good" if bio_done >= bio_sig else "info"))
    geo = sum(int(r.get("sig_geo") or 0) for r in planets)
    if geo:
        out.append(_f("geology", "sys_geo", n=geo, p=sum(1 for r in planets if r.get("sig_geo"))))
    out += _sys_resources(planets, s)
    out += _sys_notable(rows, planets, by, s)
    out += _sys_hazards(stars, planets, s, name)
    # what to do next here
    if not sys_out.get("fss_complete"):
        out.append(_f("advice", "sys_next_fss", level="warn"))
    elif todo:
        out.append(_f("advice", "sys_next_dss", n=len(todo), list=_lst([s(r) for r in todo]), level="warn"))
    elif bio_sig > bio_done:
        out.append(_f("advice", "sys_next_bio", n=bio_sig - bio_done, level="warn"))
    else:
        out.append(_f("advice", "sys_next_done", level="good"))
    return out


def _lst(xs: List[str]) -> str:
    """At most six names, then an ellipsis."""
    return ", ".join(xs[:6]) + (" …" if len(xs) > 6 else "")


def _sys_resources(planets: List[Dict[str, Any]], s: Any) -> List[Dict[str, Any]]:
    """Resources: rings, a complete premium jumponium set on a landable body."""
    out: List[Dict[str, Any]] = []
    ringed = [r for r in planets if r.get("ring_classes")]
    if ringed:
        out.append(_f("resources", "sys_rings", n=len(ringed), list=", ".join(s(r) for r in ringed[:6])))
    jp = []
    for r in planets:
        if not r.get("landable") or not r.get("materials"):
            continue
        try:
            mats = {k.lower() for k in (json.loads(r["materials"]) or {})}
        except (TypeError, ValueError):
            continue
        if all(m in mats for m in JUMPONIUM["premium"]):
            jp.append(s(r))
    if jp:
        out.append(_f("resources", "sys_jumponium", list=", ".join(jp[:6]), level="good"))
    return out


def _sys_notable(rows: List[Dict[str, Any]], planets: List[Dict[str, Any]], by: Dict[int, Dict[str, Any]],
                 s: Any) -> List[Dict[str, Any]]:
    """Notable orbits and bodies."""
    out: List[Dict[str, Any]] = []
    ecc = [s(r) for r in planets if (r.get("ecc") or 0) >= ECC_HIGH]
    if ecc:
        out.append(_f("notable", "sys_eccentric", list=_lst(ecc)))
    fast = [s(r) for r in planets if r.get("period") and 0 < abs(r["period"]) < ORBIT_FAST_S]
    if fast:
        out.append(_f("notable", "sys_fast_orbit", list=_lst(fast)))
    spin = [s(r) for r in planets
            if r.get("rotation") and abs(r["rotation"]) < ROTATION_FAST_S and not r.get("tidal_lock")]
    if spin:
        out.append(_f("notable", "sys_fast_spin", list=_lst(spin)))
    close = _close_orbits(planets, by, s)
    if close:
        out.append(_f("notable", "sys_close", list=_lst(close)))
    kids: Dict[int, int] = {}
    for r in planets:
        if by.get(r.get("parent_id"), {}).get("kind") == "Planet":
            kids[r["parent_id"]] = kids.get(r["parent_id"], 0) + 1
    many = [s(by[k]) + " (" + str(n) + ")" for k, n in kids.items() if n >= MANY_MOONS]
    if many:
        out.append(_f("notable", "sys_many_moons", list=_lst(many)))
    nested = [s(r) for r in planets
              if by.get(r.get("parent_id"), {}).get("kind") == "Planet"
              and by.get(by[r["parent_id"]].get("parent_id"), {}).get("kind") == "Planet"]
    if nested:
        out.append(_f("notable", "sys_nested", list=_lst(nested)))
    atmo = [s(r) for r in planets if r.get("landable") and (r.get("atmosphere") or "").strip()]
    if atmo:
        out.append(_f("notable", "sys_landable_atmo", list=_lst(atmo)))
    far = [s(r) for r in rows if r.get("kind") in ("Star", "Planet") and (r.get("arrival_ls") or 0) >= FAR_LS]
    if far:
        out.append(_f("notable", "sys_far", list=_lst(far), level="warn"))
    return out


def _close_orbits(planets: List[Dict[str, Any]], by: Dict[int, Dict[str, Any]], s: Any) -> List[str]:
    """Moons whose periapsis comes within CLOSE_GAP_RADII of their planet's surface."""
    close = []
    for r in planets:
        p = by.get(r.get("parent_id"))
        if not p or not r.get("sma") or not p.get("radius") or not r.get("radius") or p.get("kind") != "Planet":
            continue
        gap = r["sma"] * (1 - (r.get("ecc") or 0)) - p["radius"] - r["radius"]
        if gap < CLOSE_GAP_RADII * p["radius"]:
            close.append(s(r))
    return close


def _sys_hazards(stars: List[Dict[str, Any]], planets: List[Dict[str, Any]], s: Any,
                 name: str) -> List[Dict[str, Any]]:
    """Hazards: stars that hurt - and boost (B8); heavy landable planets."""
    out: List[Dict[str, Any]] = []
    for r in stars:
        k = STAR_HAZARD.get(r.get("star_type") or "")
        if not k and (r.get("star_type") or "").startswith("D"):
            k = "white_dwarf"
        if k:
            out.append(_f("hazards", "sys_" + k, name=s(r) or name, level="warn"))
    heavy = [s(r) + " " + format((r.get("gravity") or 0) / G, ".1f") + " g" for r in planets
             if r.get("landable") and (r.get("gravity") or 0) / G >= HIGH_G]
    if heavy:
        out.append(_f("hazards", "sys_heavy", list=_lst(heavy), level="warn"))
    return out


def worst(report: List[Dict[str, Any]]) -> str:
    """The highest level in a report: danger, warn, good or info."""
    order = {"danger": 3, "warn": 2, "good": 1, "info": 0}
    return max((f["level"] for f in report), key=lambda lv: order.get(lv, 0), default="info")
