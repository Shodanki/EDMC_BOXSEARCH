# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
R1 (5.6.0, user 20.12.2026): the minor factions of the BRIEFING target and how
they stand to you - from the commander's own journals only, nothing is asked
online.

  * standing: ``MyReputation`` (-100..100) of each faction in the last
    FSDJump / Location / CarrierJump of the system, in the game's bands
    (Hostile, Unfriendly, Neutral, Cordial, Friendly, Allied) and three
    groups for the colour: friendly, neutral, unfriendly;
  * what you already got from a faction ("bonus"): missions completed for it
    (``MissionCompleted``: credits, material rewards, the reputation trend)
    and vouchers it paid (``RedeemVoucher``: bounties, combat bonds), all
    systems together - the journal names the faction, not where its office
    was.

The standing is the one of your last visit, so it may be old; the card says
when it was seen.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Tuple

# the game's reputation bands (lower bound inclusive), as the galaxy map shows them
BANDS: Tuple[Tuple[float, str, str], ...] = (
    (90.0, "Allied", "friendly"), (35.0, "Friendly", "friendly"), (4.0, "Cordial", "neutral"),
    (-35.0, "Neutral", "neutral"), (-90.0, "Unfriendly", "unfriendly"), (-101.0, "Hostile", "unfriendly"))
SYSTEM_EVENTS = ("FSDJump", "Location", "CarrierJump")
KEEP = 8                                  # factions shown at most, by influence


def band(rep: Any) -> Optional[Tuple[str, str]]:
    """(band name, group) of a MyReputation value; None when it is not a number."""
    if not isinstance(rep, (int, float)) or isinstance(rep, bool):
        return None
    for low, name, group in BANDS:
        if rep >= low:
            return name, group
    return None


def _gain(book: Dict[str, Dict[str, Any]], name: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(name, str) or not name.strip():
        return None
    return book.setdefault(name.strip(), {"missions": 0, "credits": 0, "vouchers": 0, "materials": {},
                                          "rep_up": 0, "last": None})


def _mission(book: Dict[str, Dict[str, Any]], e: Dict[str, Any]) -> None:
    g = _gain(book, e.get("Faction"))
    if g is None:
        return
    g["missions"] += 1
    g["credits"] += int(e.get("Reward") or 0)
    g["last"] = e.get("timestamp")
    for m in e.get("MaterialsReward") or []:
        if isinstance(m, dict) and m.get("Name"):
            n = str(m.get("Name_Localised") or m["Name"])
            g["materials"][n] = g["materials"].get(n, 0) + int(m.get("Count") or 0)
    for fe in e.get("FactionEffects") or []:
        rep = str(fe.get("Reputation") or "") if isinstance(fe, dict) else ""
        if fe.get("Faction") == e.get("Faction") and rep.startswith("+"):
            g["rep_up"] += len(rep)


def _voucher(book: Dict[str, Dict[str, Any]], e: Dict[str, Any]) -> None:
    paid = e.get("Factions") if isinstance(e.get("Factions"), list) else [e]
    for p in paid:
        if not isinstance(p, dict):
            continue
        g = _gain(book, p.get("Faction"))
        if g is not None:
            g["vouchers"] += int(p.get("Amount") or 0)
            g["last"] = max(str(g["last"] or ""), str(e.get("timestamp") or "")) or None


def index(evs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """One pass over the journals: the last faction list per system (id64 and name) and
    what each faction gave you."""
    systems: Dict[Any, Dict[str, Any]] = {}
    book: Dict[str, Dict[str, Any]] = {}
    for e in evs:
        ev = e.get("event")
        if ev in SYSTEM_EVENTS and isinstance(e.get("Factions"), list):
            seen = {"ts": e.get("timestamp"), "factions": e["Factions"],
                    "controlling": (e.get("SystemFaction") or {}).get("Name")
                    if isinstance(e.get("SystemFaction"), dict) else None}
            if e.get("SystemAddress") is not None:
                systems[e["SystemAddress"]] = seen
            if isinstance(e.get("StarSystem"), str):
                systems[e["StarSystem"].casefold()] = seen
        elif ev == "MissionCompleted":
            _mission(book, e)
        elif ev == "RedeemVoucher":
            _voucher(book, e)
    return {"systems": systems, "book": book}


def _row(f: Dict[str, Any], book: Dict[str, Dict[str, Any]], controlling: Any) -> Optional[Dict[str, Any]]:
    name = f.get("Name")
    if not isinstance(name, str) or not name or name.casefold() == "pilots' federation local branch":
        return None
    b = band(f.get("MyReputation"))
    g = book.get(name)
    mats = sorted((g or {}).get("materials", {}).items(), key=lambda kv: -kv[1])[:3]
    return {"name": name, "rep": f.get("MyReputation"), "band": b[0] if b else None, "group": b[1] if b else None,
            "influence": f.get("Influence"), "state": f.get("FactionState"), "controlling": name == controlling,
            "gain": {"missions": g["missions"], "credits": g["credits"], "vouchers": g["vouchers"],
                     "materials": [{"name": n, "count": c} for n, c in mats], "rep_up": g["rep_up"],
                     "last": g["last"]} if g else None}


def briefing(idx: Optional[Dict[str, Any]], id64: Any, name: Any) -> Optional[Dict[str, Any]]:
    """The factions of a system as last seen: {"ts", "rows": [...]} by influence, or None
    when you were never there (no faction list)."""
    if not idx:
        return None
    seen = idx["systems"].get(id64) if id64 is not None else None
    if seen is None and isinstance(name, str):
        seen = idx["systems"].get(name.casefold())
    if not seen:
        return None
    rows = [r for r in (_row(f, idx["book"], seen["controlling"]) for f in seen["factions"] if isinstance(f, dict))
            if r]
    rows.sort(key=lambda r: -(r["influence"] or 0))
    return {"ts": seen["ts"], "rows": rows[:KEEP]} if rows else None
