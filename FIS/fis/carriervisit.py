# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4: CARRIER TRADE of someone else's fleet carrier - everything your own
logs say about one carrier of KNOWN CARRIERS, and only that.

  profile   name, last known system and how it is known (docked, FSS,
            Spansh), docking access, services, landing pads, distance
            from the arrival star, how often you docked there
  market    the last market you opened there (favourites.json "markets",
            K3), what it buys - what you carry marked - and sells
  trade     every MarketSell / MarketBuy there, newest first, with totals

Sources, read only: the journal archive (Docked, Market, MarketSell,
MarketBuy, FSSSignalDiscovered, SupercruiseDestinationDrop), the favourites
store and Cargo.json. Nothing is sent anywhere. The carrier is matched by
its MarketID when known, else by its callsign; your own carrier never gets
this page (it has its own CARRIER TRADE).
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import carriers

MAX_ROWS = 50                   # trades shown, newest first (the totals count all)
_TRADES = ("MarketSell", "MarketBuy")


def _cs(s: Any) -> str:
    return str(s or "").strip().upper()


def _int(v: Any) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def carrier_name(evs: Iterable[Dict[str, Any]], callsign: str) -> Optional[str]:
    """The carrier's newest name: an FSS signal of a fleet carrier or a drop
    from supercruise at it, both "NAME CALLSIGN" - the callsign stripped."""
    cs, name = _cs(callsign), None
    for e in evs:
        ev = e.get("event")
        if ev == "FSSSignalDiscovered" and e.get("SignalType") == "FleetCarrier":
            text = e.get("SignalName")
        elif ev == "SupercruiseDestinationDrop":
            text = e.get("Type_Localised") or e.get("Type")
        else:
            continue
        p = carriers.parse_signal(text)
        if p and p["callsign"] == cs and p["name"]:
            name = p["name"]
    return name


def _at(e: Dict[str, Any], cs: str, mid: Any) -> bool:
    """A Docked / Market event at this carrier: by MarketID when both know
    it, else by the callsign."""
    if e.get("StationType") != "FleetCarrier":
        return False
    if mid is not None and e.get("MarketID") is not None:
        return e.get("MarketID") == mid
    return _cs(e.get("StationName")) == cs


def _market_id(evs: Iterable[Dict[str, Any]], cs: str) -> Any:
    """The newest MarketID a docking or market at this callsign names."""
    mid = None
    for e in evs:
        if e.get("event") in ("Docked", "Location", "Market") and e.get("MarketID") is not None \
                and _at(e, cs, None):
            mid = e["MarketID"]
    return mid


def _profile(evs: List[Dict[str, Any]], cs: str, mid: Any) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Profile facts of the newest Docked and Market event there, and the
    visits (Docked events). Only what the logs gave."""
    docks = [e for e in evs if e.get("event") == "Docked" and _at(e, cs, mid)]
    market = next((e for e in reversed(evs) if e.get("event") == "Market" and _at(e, cs, mid)
                   and e.get("CarrierDockingAccess")), None)
    prof: Dict[str, Any] = {}
    if docks:
        d = docks[-1]
        if d.get("StationServices"):
            prof["services"] = [str(s) for s in d["StationServices"]]
            prof["services_ts"] = d.get("timestamp")
        pads = d.get("LandingPads") if isinstance(d.get("LandingPads"), dict) else {}
        pads = {k.lower(): _int(v) for k, v in pads.items() if k in ("Small", "Medium", "Large")}
        if pads:
            prof["pads"] = pads
        if d.get("DistFromStarLS") is not None:
            prof["dist_ls"] = d["DistFromStarLS"]
    if market:
        prof["access"] = str(market["CarrierDockingAccess"]).lower()
        prof["access_ts"] = market.get("timestamp")
    visits = {"n": len(docks), "first": docks[0].get("timestamp"), "last": docks[-1].get("timestamp")} \
        if docks else None
    return prof, visits


def _trade_row(e: Dict[str, Any]) -> Dict[str, Any]:
    """One sale or purchase; a sale's profit only where the game knew what
    you paid (AvgPricePaid > 0)."""
    sell = e.get("event") == "MarketSell"
    n = _int(e.get("Count"))
    price = _int(e.get("SellPrice") if sell else e.get("BuyPrice"))
    total = _int(e.get("TotalSale") if sell else e.get("TotalCost")) or n * price
    avg = _int(e.get("AvgPricePaid")) if sell else 0
    key = str(e.get("Type") or "").strip("$;").replace("_name", "").lower()
    return {"ts": e.get("timestamp"), "kind": "sell" if sell else "buy",
            "name": e.get("Type_Localised") or key.capitalize() or "?", "key": key,
            "count": n, "price": price, "total": total,
            "profit": (price - avg) * n if avg > 0 else None}


def _trades(evs: List[Dict[str, Any]], cs: str, mid: Any) -> Optional[Dict[str, Any]]:
    """Every MarketSell / MarketBuy at this carrier: by MarketID, or - when
    either side lacks it - while docked at this callsign."""
    dock = carriers.DockTracker()
    rows = []
    for e in evs:
        dock.feed(e)
        if e.get("event") not in _TRADES:
            continue
        if mid is not None and e.get("MarketID") is not None:
            ok = e.get("MarketID") == mid
        else:
            here = dock.carrier()
            ok = bool(here) and _cs(here.get("name")) == cs
        if ok:
            rows.append(_trade_row(e))
    if not rows:
        return None
    sold = [r for r in rows if r["kind"] == "sell"]
    bought = [r for r in rows if r["kind"] == "buy"]
    known = [r["profit"] for r in sold if r["profit"] is not None]
    totals = {"n": len(rows), "sold_t": sum(r["count"] for r in sold), "sold_cr": sum(r["total"] for r in sold),
              "bought_t": sum(r["count"] for r in bought), "bought_cr": sum(r["total"] for r in bought),
              "profit": sum(known), "profit_n": len(known)}
    return {"rows": list(reversed(rows))[:MAX_ROWS], "totals": totals}


def _market(snap: Optional[Dict[str, Any]], cargo: Dict[str, int]) -> Optional[Dict[str, Any]]:
    """The stored market split in what it buys and sells, by value; a good
    you carry now that it buys gets "carry"."""
    if not snap:
        return None
    buys = [dict(b, carry=int(cargo.get(str(b.get("key") or "").lower(), 0)),
                 value=_int(b.get("demand")) * _int(b.get("price"))) for b in snap.get("buys") or []]
    sells = [dict(s, value=_int(s.get("stock")) * _int(s.get("price"))) for s in snap.get("sells") or []]
    buys.sort(key=lambda b: -b["value"])
    sells.sort(key=lambda s: -s["value"])
    return {"ts": snap.get("ts"), "system": snap.get("system"), "buys": buys, "sells": sells}


def _position(k: Optional[Dict[str, Any]], fav: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Last known system with time and source - the journal / Spansh
    record, else what the favourite stored."""
    pos = {key: (k or {}).get(key) for key in ("system", "id64", "pos", "ts", "how")}
    if fav and not pos["system"] and not pos["id64"]:
        pos = {key: fav.get(key) for key in pos}
        pos["from_store"] = True
    return pos if pos["system"] or pos["id64"] else None


def carry_map(journal_dir: Optional[str]) -> Dict[str, int]:
    """What the ship carries now (Cargo.json): commodity key -> tonnes."""
    if not journal_dir:
        return {}
    try:
        with open(os.path.join(journal_dir, "Cargo.json"), encoding="utf-8") as fh:
            cargo = json.load(fh)
    except (OSError, ValueError):
        return {}
    out: Dict[str, int] = {}
    if not isinstance(cargo, dict) or cargo.get("Vessel", "Ship") != "Ship":
        return out
    for c in cargo.get("Inventory") or []:
        key = str(c.get("Name") or "").lower()
        if key:
            out[key] = out.get(key, 0) + _int(c.get("Count"))
    return out


def _is_own(cs: str, mid: Any, own_ids: Dict[str, Any]) -> bool:
    """Your own carrier, now or before (by callsign or MarketID)."""
    own = own_ids or {}
    mids = set(own.get("market_ids") or ()) | ({own["market_id"]} if own.get("market_id") is not None else set())
    return cs == _cs(own.get("callsign")) or (mid is not None and mid in mids)


def build_visit(evs: List[Dict[str, Any]], own_ids: Dict[str, Any], store_entry: Optional[Dict[str, Any]],
                cargo: Optional[Dict[str, int]], callsign: str) -> Optional[Dict[str, Any]]:
    """
    The trade page of one foreign carrier, or None when the callsign is not
    a carrier you know or is your own. ``own_ids`` is carriers.own_carrier_ids
    (optionally with "market_ids", every carrier id you owned);
    ``store_entry`` the commander's favourites store ({favourites, markets,
    online}); ``cargo`` commodity key -> tonnes in the ship.
    """
    cs = _cs(callsign)
    if not carriers.is_callsign(cs):
        return None
    saved = store_entry or {}
    known = carriers.known_carriers(evs)
    carriers._with_online(known, saved.get("online") or {})
    k, fav = known.get(cs), (saved.get("favourites") or {}).get(cs)
    mid = (k or {}).get("market_id") or _market_id(evs, cs) or (fav or {}).get("market_id")
    if _is_own(cs, mid, own_ids):
        return None
    name = carrier_name(evs, cs) or (k or {}).get("name") or (fav or {}).get("name")
    prof, visits = _profile(evs, cs, mid)
    trade = _trades(evs, cs, mid)
    snap = (saved.get("markets") or {}).get(cs)
    if not (k or fav or snap or prof or visits or trade or name):
        return None
    return {"callsign": cs, "name": name, "market_id": mid, "position": _position(k, fav),
            "profile": prof, "visits": visits, "market": _market(snap, cargo or {}),
            "trade": trade, "favourite": bool(fav), "note": (fav or {}).get("note") or ""}
