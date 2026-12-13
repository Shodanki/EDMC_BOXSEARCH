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

import calendar
import time
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .fleet import upkeep_between, weekly_cost
from .live import parse_ts
from . import statement

DAY_S = 86400


def day_key(ts: float) -> str:
    """The UTC day of a timestamp as "YYYY-MM-DD"."""
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def _day_start(ts: float) -> float:
    return ts - ts % DAY_S


# I1: events only the carrier's owner writes. Not CarrierJump (riding someone else's carrier writes it too)
# and not CarrierDepositFuel (anyone may donate tritium to a carrier).
OWN_CARRIER_EVENTS = frozenset((
    "CarrierBuy", "CarrierStats", "CarrierBankTransfer", "CarrierCrewServices", "CarrierJumpRequest",
    "CarrierJumpCancelled", "CarrierFinance", "CarrierTradeOrder", "CarrierNameChange", "CarrierDockingPermission",
    "CarrierDecommission", "CarrierCancelDecommission"))


def _carrier_events(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The events that prove an own fleet carrier (a squadron carrier is not the commander's)."""
    return [e for e in events if e.get("event") in OWN_CARRIER_EVENTS
            and e.get("CarrierType", "FleetCarrier") == "FleetCarrier"]


def _start(carrier: Dict[str, Any], events: List[Dict[str, Any]]) -> Optional[float]:
    """The carrier's purchase (CarrierBuy), else its first own-carrier event, else its first balance."""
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
    dec = statement.decommission(events, own_id)
    if dec and not dec.get("cancelled"):
        scrap = dec.get("scrap_time")
        scrap = float(scrap) if isinstance(scrap, (int, float)) else parse_ts(scrap)
        if scrap is not None:
            return min(now, scrap)
    return now


def _week_share(bals: list, trs: list, label: str) -> Optional[int]:
    """PL2 per day of one ISO week: the cost over the readings' span / its days."""
    a, b = statement.bounds("week", label)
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
    fstart = statement.bounds("week", statement.label("week", saved))[0] if fpw and saved else None
    weeks: Dict[str, Optional[int]] = {}
    out: Dict[str, Dict[str, Any]] = {}
    day, last = _day_start(start), _end(carrier, evs, now)
    while day <= last:
        if fstart is not None and day >= fstart:
            cr, src = round(fpw / 7), "frontier"
        else:
            lab = statement.label("week", day)
            if lab not in weeks:
                weeks[lab] = _week_share(bals, trs, lab)
            cr, src = (weeks[lab], "pl2") if weeks[lab] else (est_day, "estimate")
            if cr is None:
                src = "unknown"
        out[day_key(day)] = {"cr": cr, "source": src}
        day = (datetime.fromtimestamp(day, timezone.utc) + timedelta(days=1)).timestamp()
    return out


# ------------------------------------------------------------------ activity time per day
def activity_by_day(events: Iterable[Dict[str, Any]], gap: float = statement.GAP_S,
                    spans: Optional[Iterable[statement.Span]] = None) -> Dict[str, Dict[str, float]]:
    """Seconds per activity and UTC day: {"YYYY-MM-DD": {segment: seconds}}.
    A stretch over midnight is split at 00:00Z. `spans`: statement.timed_spans(events, None, gap), when
    the caller has them already."""
    out: Dict[str, Dict[str, float]] = {}
    keys: Dict[int, str] = {}                      # I4: one strftime per UTC day, not per stretch
    for seg, a, b, _session, _ship in (statement.timed_spans(events, None, gap) if spans is None else spans):
        while a < b:
            n = int(a // DAY_S)
            cut = min(b, (n + 1) * DAY_S)
            label = keys.get(n)
            if label is None:
                label = keys[n] = day_key(n * DAY_S)
            acc = out.setdefault(label, {})
            acc[seg] = acc.get(seg, 0.0) + (cut - a)
            a = cut
    return out


# ------------------------------------------------------------------ the day
def _by_day(items: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        out.setdefault(it["day"], []).append(it)
    return out


def _order(it: Dict[str, Any]) -> Tuple[bool, bool, float]:
    """Time order; an item without a time (the carrier) after the timed ones, the balance rest last."""
    return it["key"] == "from_balance", it.get("ts") is None, it.get("ts") or 0.0


def _carrier_item(label: str, entry: Dict[str, Any]) -> Dict[str, Any]:
    return {"ts": None, "day": label, "side": "costs", "key": "carrier_upkeep", "cr": entry.get("cr"),
            "ship": None, "session": None, "text": "carrier", "est": True, "source": entry.get("source")}


def _lists(its: List[Dict[str, Any]], extra: Optional[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """The day's items sorted into its lists; cogs stays out of the expenses (cash view)."""
    out: Dict[str, List[Dict[str, Any]]] = {"income": [], "costs": [], "invest": [], "carrier_moves": []}
    for it in its:
        side, key = it["side"], it["key"]
        if side == "income":
            out["income"].append(it)
        elif (side == "costs" and key != "cogs") or (side == "cash_out" and key == "trade_buy"):
            out["costs"].append(it)
        elif side == "invest":
            out["invest"].append(it)
        elif side in ("carrier_out", "carrier_in"):
            out["carrier_moves"].append(it)
    if extra is not None:
        out["costs"].append(extra)
    for lst in out.values():
        lst.sort(key=_order)
    return out


def _sum(its: Iterable[Dict[str, Any]]) -> int:
    return sum(i["cr"] or 0 for i in its)


class Mains(Dict[Any, str]):
    """statement.main_segments() (session, ship -> segment) plus, optionally, the timed spans of every
    (session, ship), so a running cost can follow the activity at its time (R10)."""

    spans: Dict[Any, Tuple[List[float], List[str]]]

    def __init__(self, mains: Optional[Dict[Any, str]] = None) -> None:
        super().__init__(mains if mains is not None else {})
        self.spans = {}

    def at(self, session: Any, ship: Any, ts: Optional[float]) -> Optional[str]:
        """The segment of the span holding ts, else of the last span of that session and ship that
        started before ts; None when there is none."""
        starts, segs = self.spans.get((session, ship), ([], []))
        i = bisect_right(starts, ts) - 1 if ts is not None else -1
        return segs[i] if i >= 0 else None


def activity_locator(events: Iterable[Dict[str, Any]], mains: Dict[Any, str], gap: float = statement.GAP_S,
                     spans: Optional[Iterable[statement.Span]] = None) -> Mains:
    """R10: the main segments with the spans per (session, ship) built once, in time order.
    A running cost goes to the activity it happened in - on purpose unlike the SEGMENTS tab (GV2),
    which gives a whole session's costs to its main segment, and to UNALLOCATED when there is none.
    `spans`: statement.timed_spans(events, None, gap), when the caller has them already."""
    out = Mains(mains)
    for seg, a, _b, session, ship in (statement.timed_spans(events, None, gap) if spans is None else spans):
        if ship is not None:
            starts, segs = out.spans.setdefault((session, ship), ([], []))
            starts.append(a)
            segs.append(seg)
    return out


def _cost_segment(it: Dict[str, Any], mains: Dict[Any, str]) -> Optional[str]:
    """R4/R10: the activity a running cost belongs to - tritium and the upkeep to the carrier, a ship's
    costs to the activity of its time (see activity_locator), else its session's main activity, else
    unallocated; the commander's own costs to none."""
    key = it["key"]
    if key == "cogs":
        return "trade"
    if key in ("tritium", "carrier_upkeep"):
        return "carrier"
    if it.get("ship") is None:
        return None
    if isinstance(mains, Mains):
        seg = mains.at(it.get("session"), it["ship"], it.get("ts"))
        if seg is not None:
            return seg
    return mains.get((it.get("session"), it["ship"]), statement.UNALLOCATED)


def _tally(its: Iterable[Dict[str, Any]], mains: Dict[Any, str]) -> Tuple[Dict[str, int], Dict[str, Dict[str, int]]]:
    """Revenue per activity, and the costs per activity per key."""
    rev: Dict[str, int] = {}
    cost: Dict[str, Dict[str, int]] = {}
    keys = {k: seg for seg, ks, _c in statement.SEGMENTS for k in ks}
    for it in its:
        if it["side"] == "income" and it["key"] in keys:
            rev[keys[it["key"]]] = rev.get(keys[it["key"]], 0) + it["cr"]
        elif it["side"] == "costs" and it["cr"]:
            seg = _cost_segment(it, mains)
            if seg is not None:
                acc = cost.setdefault(seg, {})
                acc[it["key"]] = acc.get(it["key"], 0) + it["cr"]
    return rev, cost


def _row(seg: str, seconds: float, income: int, costs: int) -> Dict[str, Any]:
    net = income - costs
    h = seconds / 3600.0
    return {"seg": seg, "seconds": round(seconds), "income": income, "costs": costs, "net": net,
            "per_hour": round(net / h) if h >= 0.5 else None}


def _trade_columns(row: Dict[str, Any], its: List[Dict[str, Any]], cost: Dict[str, int]) -> None:
    """Buy (cash, not in the result), sell, the cost of goods sold, fuel, repairs and the other costs:
    net = sell - cogs - fuel - repairs - other."""
    row["buy"] = sum(i["cr"] for i in its if i["key"] == "trade_buy")
    row["sell"] = row["income"]
    row["cogs"] = cost.get("cogs", 0)
    row["fuel"] = cost.get("fuel", 0)
    row["repairs"] = cost.get("repairs", 0)
    row["other"] = row["costs"] - row["cogs"] - row["fuel"] - row["repairs"]


def activities(its: List[Dict[str, Any]], seconds: Dict[str, float], mains: Dict[Any, str]) -> List[Dict[str, Any]]:
    """The balance per activity (2a): time, income, costs allocated to it, result, per hour (from half an
    hour on); trade also buy, sell, fuel and repairs. What no activity got is the row "unallocated", last."""
    rev, cost = _tally(its, mains)
    rows = []
    for seg, _keys, _c in statement.SEGMENTS:
        c = cost.get(seg) or {}
        r, h = rev.get(seg, 0), seconds.get(seg, 0.0)
        if not (r or sum(c.values()) or h):
            continue
        row = _row(seg, h, r, sum(c.values()))
        if seg == "trade":
            _trade_columns(row, its, c)
        rows.append(row)
    rows.sort(key=lambda r: -r["net"])
    rest = sum((cost.get(statement.UNALLOCATED) or {}).values())
    if rest:
        rows.append(_row(statement.UNALLOCATED, 0.0, 0, rest))
    return rows


def _flown(its: List[Dict[str, Any]], secs: Dict[str, float]) -> bool:
    """Flown: any activity time, or a booking that is not an investment, a carrier transfer or the balance rest."""
    return bool(secs) or any(i["side"] not in ("invest", "carrier_out", "carrier_in") and i["key"] != "from_balance"
                             for i in its)


def _est(its: Iterable[Dict[str, Any]]) -> bool:
    """I3: did an estimated amount go into this sum? (the carrier's upkeep; "unknown" adds nothing)"""
    return any(i.get("est") and i.get("cr") for i in its)


def _est_flags(rows: List[Dict[str, Any]]) -> Dict[str, bool]:
    """income_est, costs_est and est (either) of a sum of days or months."""
    inc, cost = any(r["income_est"] for r in rows), any(r["costs_est"] for r in rows)
    return {"income_est": inc, "costs_est": cost, "est": inc or cost}


def _day_entry(label: str, its: List[Dict[str, Any]], entry: Optional[Dict[str, Any]],
               secs: Optional[Dict[str, float]], mains: Dict[Any, str]) -> Dict[str, Any]:
    upkeep = _carrier_item(label, entry) if entry is not None else None
    lists = _lists(its, upkeep)
    secs = secs or {}
    income_sum, costs_sum = _sum(lists["income"]), _sum(lists["costs"])
    inc_est, cost_est = _est(lists["income"]), _est(lists["costs"])
    return {"label": label, "income": lists["income"], "costs": lists["costs"],
            "income_sum": income_sum, "costs_sum": costs_sum, "net": income_sum - costs_sum,
            "income_est": inc_est, "costs_est": cost_est, "est": inc_est or cost_est,
            "active_s": round(sum(secs.values())), "flown": _flown(its, secs),
            "invest": lists["invest"], "carrier_moves": lists["carrier_moves"],
            "activities": activities(its + ([upkeep] if upkeep else []), secs, mains)}


def day(items: Iterable[Dict[str, Any]], label: str, carrier: Optional[Dict[str, Dict[str, Any]]],
        seconds: Optional[Dict[str, Dict[str, float]]], mains: Optional[Dict[Any, str]]) -> Dict[str, Any]:
    """The books of one UTC day "YYYY-MM-DD" (cash view): income and expenses as lists (by time, the balance
    rest last; the carrier's upkeep as an estimated expense, cr None when unknown), their sums, the net (with
    income_est / costs_est / est: an estimate went into that figure, shown with "~"), the
    active time, whether the day was flown, the investments and carrier transfers (listed, never summed),
    and the balance per activity. `items`: ledger items (any days), `carrier`: carrier_daily(),
    `seconds`: activity_by_day(), `mains`: statement.main_segments()."""
    its = [i for i in items if i["day"] == label]
    mains = mains if mains is not None else {}
    return _day_entry(label, its, (carrier or {}).get(label), (seconds or {}).get(label), mains)


# ------------------------------------------------------------------ the month
def _median(xs: List[int]) -> float:
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return 0.0
    return float(xs[n // 2]) if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _level(net: int, med: float) -> int:
    """The colour step -3..3 of a flown day against the month's median |net|."""
    if not net:
        return 0
    a = abs(net)
    step = 1 if a < 0.5 * med else 2 if a < 2 * med else 3
    return step if net > 0 else -step


def _cell(e: Dict[str, Any], has_carrier: bool) -> Dict[str, Any]:
    return {"label": e["label"], "income_sum": e["income_sum"], "costs_sum": e["costs_sum"], "net": e["net"],
            "income_est": e["income_est"], "costs_est": e["costs_est"], "est": e["est"],
            "flown": e["flown"], "carrier_only": has_carrier and not e["flown"], "level": 0}


def _month_days(by_day: Dict[str, List[Dict[str, Any]]], label: str, carrier: Dict[str, Dict[str, Any]],
                seconds: Dict[str, Dict[str, float]], mains: Dict[Any, str]) -> List[Dict[str, Any]]:
    """Every day of the month as a calendar cell with its colour level."""
    y, m = (int(x) for x in label.split("-"))
    cells = []
    for d in range(1, calendar.monthrange(y, m)[1] + 1):
        key = "%s-%02d" % (label, d)
        entry = carrier.get(key)
        e = _day_entry(key, by_day.get(key, []), entry, seconds.get(key), mains)
        cells.append(_cell(e, entry is not None))
    med = _median([abs(c["net"]) for c in cells if c["flown"]])
    for c in cells:
        c["level"] = _level(c["net"], med) if c["flown"] else (-1 if c["carrier_only"] else 0)
    return cells


def _month_items(by_day: Dict[str, List[Dict[str, Any]]], label: str) -> List[Dict[str, Any]]:
    return [i for k in sorted(by_day) if k.startswith(label + "-") for i in by_day[k]]


def _bridge(its: List[Dict[str, Any]], carrier: Dict[str, Dict[str, Any]], label: str,
            statement_carrier: Optional[int]) -> Dict[str, int]:
    """R6: what separates the cash view from the income statement - goods bought, their cost when sold,
    the carrier's daily shares against the statement's estimate; est: a carrier estimate is in it."""
    shares = sum(v.get("cr") or 0 for k, v in carrier.items() if k.startswith(label + "-"))
    return {"goods_bought": sum(i["cr"] for i in its if i["key"] == "trade_buy"),
            "cost_of_sales": sum(i["cr"] for i in its if i["key"] == "cogs"),
            "carrier_vs_statement": shares - (statement_carrier or 0), "est": bool(shares or statement_carrier)}


def _month_seconds(seconds: Dict[str, Dict[str, float]], label: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for k, acc in seconds.items():
        if k.startswith(label + "-"):
            for seg, s in acc.items():
                out[seg] = out.get(seg, 0.0) + s
    return out


def _invest_net(its: Iterable[Dict[str, Any]]) -> int:
    """Investments of the items, bought minus sold."""
    return sum(-i["cr"] if i.get("sold") else i["cr"] for i in its if i["side"] == "invest")


def month(items: Iterable[Dict[str, Any]], label: str, carrier: Optional[Dict[str, Dict[str, Any]]],
          seconds: Optional[Dict[str, Dict[str, float]]], mains: Optional[Dict[Any, str]],
          statement_carrier: Optional[int] = None) -> Dict[str, Any]:
    """The month "YYYY-MM" as a calendar: per day {label, income_sum, costs_sum, net, flown, carrier_only,
    level (-3..3; pale red -1: only the carrier), income_est, costs_est, est}, the sums of the days (with the
    same est flags), flown days, the investments (bought
    minus sold, not in the net), the balance per activity and the bridge to the income statement (net +
    goods_bought - cost_of_sales + carrier_vs_statement = its result). `statement_carrier`: the statement's
    carrier estimate for the month (None: it has none)."""
    carrier, seconds, mains = carrier or {}, seconds or {}, mains if mains is not None else {}
    by_day = _by_day(items)
    days = _month_days(by_day, label, carrier, seconds, mains)
    its = _month_items(by_day, label)
    inc, cost = sum(d["income_sum"] for d in days), sum(d["costs_sum"] for d in days)
    carrier_cost = sum(v.get("cr") or 0 for k, v in carrier.items() if k.startswith(label + "-"))
    acts = activities(its + [{"side": "costs", "key": "carrier_upkeep", "cr": carrier_cost, "ship": None}],
                      _month_seconds(seconds, label), mains)
    return dict({"label": label, "days": days, "income_sum": inc, "costs_sum": cost, "net": inc - cost,
                 "flown_days": sum(1 for d in days if d["flown"]), "days_in_month": len(days),
                 "invest_sum": _invest_net(its), "activities": acts,
                 "bridge": _bridge(its, carrier, label, statement_carrier)}, **_est_flags(days))


# ------------------------------------------------------------------ the year
def _best_worst(days: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    flown = [d for d in days if d["flown"]]
    if not flown:
        return None, None
    best, worst = max(flown, key=lambda d: d["net"]), min(flown, key=lambda d: d["net"])
    return ({"label": best["label"], "net": best["net"], "est": best["est"]},
            {"label": worst["label"], "net": worst["net"], "est": worst["est"]})


def _month_labels(by_day: Dict[str, List[Dict[str, Any]]], carrier: Dict[str, Dict[str, Any]],
                  seconds: Dict[str, Dict[str, float]], label: str) -> List[str]:
    """The months of the year that have any day with a booking, activity or upkeep."""
    keys = set(by_day) | set(carrier) | set(seconds)
    return sorted({k[:7] for k in keys if k.startswith(label + "-")})


def year(items: Iterable[Dict[str, Any]], label: str, carrier: Optional[Dict[str, Dict[str, Any]]],
         seconds: Optional[Dict[str, Dict[str, float]]] = None, mains: Optional[Dict[Any, str]] = None
         ) -> Dict[str, Any]:
    """The year "YYYY" as a table: per month with data {label, income_sum, costs_sum, net, flown_days,
    best, worst (a flown day {label, net, est}, or None), income_est, costs_est, est} and the sums (with the est
    flags). Without `seconds` a day counts as flown
    only by its bookings."""
    carrier, seconds, mains = carrier or {}, seconds or {}, mains if mains is not None else {}
    items = list(items)
    by_day = _by_day(items)
    rows = []
    for lab in _month_labels(by_day, carrier, seconds, label):
        m = month(items, lab, carrier, seconds, mains)
        best, worst = _best_worst(m["days"])
        rows.append(dict({"label": lab, "income_sum": m["income_sum"], "costs_sum": m["costs_sum"], "net": m["net"],
                          "flown_days": m["flown_days"], "best": best, "worst": worst, "invest_sum": m["invest_sum"]},
                         **_est_flags([m])))
    inc, cost = sum(r["income_sum"] for r in rows), sum(r["costs_sum"] for r in rows)
    return dict({"label": label, "months": rows, "income_sum": inc, "costs_sum": cost, "net": inc - cost,
                 "flown_days": sum(r["flown_days"] for r in rows), "invest_sum": sum(r["invest_sum"] for r in rows)},
                **_est_flags(rows))


# ------------------------------------------------------------------ the endpoint
_FORMATS = {"day": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}


def parse_at(view: str, at: Optional[str], now: float) -> Optional[Tuple[str, str]]:
    """(view, label) for ?view=day|month|year&at=...; without `at` today, this month or this year (UTC).
    None for another view or a value that is no such date ("2026-13-40", "abc", "2026-W50")."""
    fmt = _FORMATS.get(view)
    if fmt is None:
        return None
    if not at:
        return view, datetime.fromtimestamp(now, timezone.utc).strftime(fmt)
    try:
        when = datetime.strptime(at, fmt)
    except ValueError:
        return None
    return (view, at) if when.strftime(fmt) == at else None     # "2026-1-5" is no day key


def build_parts(events: Iterable[Dict[str, Any]], balance: Any, carrier: Optional[Dict[str, Any]],
                frontier: Optional[Dict[str, Any]], now: float,
                activity: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The heavy parts of every view, built once per archive revision: {items, seconds, mains, carrier
    (carrier_daily), carrier_raw, months (the ledger's month entries by label, for the income statement's
    result), first_day (earliest day with an item or a carrier day, else None)}. ``activity`` (F4):
    statement.activity_table(events), shared with the statement, when the caller has it."""
    from .ledger import build_ledger
    evs = list(events)
    led = build_ledger(evs, None, now=now, balance_now=balance, items=True)
    items = led.get("items") or []
    daily = carrier_daily(carrier, evs, frontier, now)
    days = {i["day"] for i in items} | set(daily)
    if activity is None:
        spans = list(statement.timed_spans(evs, None, statement.GAP_S))      # I4: walked once for all three
        raw = statement.main_segments(evs, spans=spans)
    else:
        spans, raw = list(activity["spans"]), activity["mains"]
    mains = activity_locator(evs, raw, spans=spans)
    return {"items": items, "seconds": activity_by_day(evs, spans=spans), "mains": mains, "carrier": daily,
            "carrier_raw": carrier or {}, "first_day": min(days) if days else None,
            "months": {e["label"]: e for e in (led.get("periods") or {}).get("month") or []}}


def _statement_upkeep(carrier: Dict[str, Any], label: str) -> Optional[Dict[str, Any]]:
    """The income statement's carrier upkeep for the month (PL2), as statement.statements makes it."""
    bals = carrier.get("balances") or []
    if not bals:
        return None
    a, b = statement.bounds("month", label)
    return upkeep_between(bals, carrier.get("transfers") or [], a, min_days=3.0, until=b)


def _month_view(label: str, parts: Dict[str, Any]) -> Dict[str, Any]:
    """month() with the bridge closed by the income statement's result (I3): net + goods_bought -
    cost_of_sales + carrier_vs_statement = statement_result."""
    up = _statement_upkeep(parts["carrier_raw"], label)
    out = month(parts["items"], label, parts["carrier"], parts["seconds"], parts["mains"], (up or {}).get("cost"))
    entry = (parts.get("months") or {}).get(label) or {"label": label}
    out["bridge"]["statement_result"] = statement.statement(entry, up)["result"]
    return out


def respond(view: str, label: str, parts: Dict[str, Any]) -> Dict[str, Any]:
    """The answer of /api/dailypnl: day(), month() or year() cut from the parts, plus {view, label, first_day}."""
    items, seconds, mains, daily = parts["items"], parts["seconds"], parts["mains"], parts["carrier"]
    if view == "day":
        out = day(items, label, daily, seconds, mains)
    elif view == "month":
        out = _month_view(label, parts)
    else:
        out = year(items, label, daily, seconds, mains)
    out.update(view=view, label=label, first_day=parts["first_day"])
    return out
