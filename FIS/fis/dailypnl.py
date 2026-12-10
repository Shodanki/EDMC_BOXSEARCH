# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 DAILY P&L: the books of one UTC day (00:00-24:00), then of a month and a
year. It only reads - the journal's money and Frontier's carrier file - and
shows; it sends nothing to the game and asks no network.

The carrier's upkeep is billed weekly and the journal never states the
deduction, so every day from the carrier's purchase gets its share from the
best source there is: Frontier's own weekly figure (from the week it was
saved on), else the balance drift of that week (PL2, per day of the readings'
span), else the overall estimate, else "unknown" (no figure, but the day
exists). Everything but Frontier's figure is an estimate and carries "~".
The upkeep runs until the ScrapTime of a pending decommission.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from .fleet import upkeep_between, weekly_cost
from .live import parse_ts
from .statement import _label, bounds, decommission

DAY_S = 86400


def day_key(ts: float) -> str:
    """The UTC day of a timestamp as "YYYY-MM-DD"."""
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def _day_start(ts: float) -> float:
    return ts - ts % DAY_S


def _carrier_events(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [e for e in events if str(e.get("event") or "").startswith("Carrier")]


def _start(carrier: Dict[str, Any], events: List[Dict[str, Any]]) -> Optional[float]:
    """The carrier's purchase (CarrierBuy), else its first event, else its first balance."""
    first = None
    for e in events:
        ts = parse_ts(e.get("timestamp"))
        if ts is None:
            continue
        if e.get("event") == "CarrierBuy":
            return ts
        first = ts if first is None else min(first, ts)
    if first is not None:
        return first
    bals = carrier.get("balances") or []
    return bals[0][0] if bals else None


def _end(carrier: Dict[str, Any], events: List[Dict[str, Any]], now: float) -> float:
    """The last day with upkeep: today, or the ScrapTime of a decommission nobody cancelled."""
    own_id = (carrier.get("stats") or {}).get("CarrierID")
    dec = decommission(events, own_id)
    if dec and not dec.get("cancelled"):
        scrap = dec.get("scrap_time")
        scrap = float(scrap) if isinstance(scrap, (int, float)) else parse_ts(scrap)
        if scrap is not None:
            return min(now, scrap)
    return now


def _week_share(bals: list, trs: list, label: str) -> Optional[int]:
    """PL2 per day of one ISO week: the cost over the readings' span / its days."""
    a, b = bounds("week", label)
    up = upkeep_between(bals, trs, a, min_days=2.0, until=b) if bals else None
    if up and up.get("cost") and up.get("days"):
        return round(up["cost"] / up["days"])
    return None


def carrier_daily(carrier: Optional[Dict[str, Any]], events: Iterable[Dict[str, Any]],
                  frontier: Optional[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
    """The carrier's upkeep per UTC day: {"YYYY-MM-DD": {"cr", "source"}} from the
    purchase to today (or the ScrapTime). cr is a cost (positive) or None for
    "unknown"; source is "frontier", "pl2", "estimate" or "unknown"."""
    now = time.time() if now is None else now
    carrier = carrier or {}
    evs = _carrier_events(events)
    start = _start(carrier, evs)
    if start is None:
        return {}
    bals, trs = carrier.get("balances") or [], carrier.get("transfers") or []
    est = weekly_cost(bals, trs) if bals else None
    est_day = round(est["per_week"] / 7) if est and est.get("per_week") else None
    fpw = (frontier or {}).get("per_week")
    saved = (frontier or {}).get("saved")
    fstart = bounds("week", _label("week", saved))[0] if fpw and saved else None
    weeks: Dict[str, Optional[int]] = {}
    out: Dict[str, Dict[str, Any]] = {}
    day, last = _day_start(start), _end(carrier, evs, now)
    while day <= last:
        if fstart is not None and day >= fstart:
            cr, src = round(fpw / 7), "frontier"
        else:
            lab = _label("week", day)
            if lab not in weeks:
                weeks[lab] = _week_share(bals, trs, lab)
            cr, src = (weeks[lab], "pl2") if weeks[lab] else (est_day, "estimate")
            if cr is None:
                src = "unknown"
        out[day_key(day)] = {"cr": cr, "source": src}
        day = (datetime.fromtimestamp(day, timezone.utc) + timedelta(days=1)).timestamp()
    return out
