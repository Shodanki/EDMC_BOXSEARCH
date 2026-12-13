# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.0: GAIN / LOSS - what the active commander earned and spent, from the
journal alone, "like in real life" (user, 17.11.).

Three kinds of money, kept apart:
- income: data sold (exobiology, exploration, codex), goods (mining sold at
  AvgPricePaid 0, trade at its full sale price - GV2), rewards;
  5.4: mined goods belong to the ship that refined them (MiningRefined, first
  in, first out per commodity), also when another ship sells them later;
- running costs: the cost of the goods sold in trade (GV2: AvgPricePaid x
  Count, booked at the sale; buying them is only cash), repairs, fuel,
  ammunition and vehicles, limpets, tritium bought for the carrier (GV1: its
  fuel, used up), a ship lost (the rebuy), crew, fines;
- investment: ships, modules, transfers, on-foot gear, a carrier - buying
  counts here, selling gives it back (a negative investment).

Each sum is booked to the ship flown at the time (LoadGame, Loadout,
ShipyardSwap, ShipyardNew; module events name their ShipID). What belongs to
no ship (community goals, fines, crew, stored modules, on-foot gear) is the
commander's.

GV2: every running cost booked to a ship is also kept per session (the
LoadGame it followed), ship and ISO week - so the statement can give it to
the segment the commander mainly ran with that ship in that session
(statement.allocate). The cost of goods sold stays with trade.

Missions and anything else the journal does not book (no MissionCompleted
in many journals) come from the credit balance: between two known balances
(LoadGame Credits, CarrierBankTransfer PlayerBalance, Status.json at the
end) the change the booked events do not explain is shown apart as "from
the balance" - more than booked: income, less: costs. Journals missing for
a stretch show up there too; it is an honest rest, not a guess.

The own carrier: transfers to and from it (CarrierBankTransfer) move money,
they are neither gain nor loss - 5.4: so do sales to and purchases from its
own market (MarketID = an own CarrierID from CarrierBuy / CarrierStats).
Its upkeep (5.0, PL2) comes from the carrier's balance (CarrierStats) with
the transfers taken out - an estimate, shown beside the sums, not in them
(fleet.upkeep_between, in the server).

Plain Python, nothing online.
"""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .carriers import own_market_ids
from .live import parse_ts

INCOME, COSTS, INVEST = "income", "costs", "invest"
WEEKS = 12                       # the weekly bars: the last twelve weeks with entries
JUMPS_TOP = 8                    # ST12: the largest unexplained balance moves shown ...
JUMPS_MIN = 1000                 # ... from this size on (rounding and small fees are no story)
CMDR = None                      # "no ship": the commander's own


class _Ledger:
    """The replay: books every money event to a ship or the commander."""

    def __init__(self, since: Optional[float], items: bool = False) -> None:
        self.since = since
        # DAILY P&L: every booking as an item, only when asked for (memory)
        self.items: Optional[List[Dict[str, Any]]] = [] if items else None
        self.balance_ts: Optional[float] = None
        self.ship: Optional[int] = None
        self.ships: Dict[int, Dict[str, Any]] = {}
        self.cmdr = _account()
        self.totals = _account()
        self.deaths: List[Dict[str, Any]] = []
        self.weeks: Dict[str, Dict[str, float]] = {}
        self.pending_buy: Optional[Tuple[float, int]] = None   # ShipyardBuy until ShipyardNew names the ship
        self.balance: Optional[int] = None
        self.flow = 0                                        # booked cash since the last known balance
        self.rest = {"plus": 0, "minus": 0, "gaps": 0}
        self.rises: List[Tuple[float, float]] = []          # SM1: (time, Cr) the balance rose unexplained
        self.jumps: List[Tuple[float, float]] = []          # ST12: (time, +/- Cr) each unexplained move in the period
        self.carrier = {"deposit": 0, "withdraw": 0}
        # GV1: every amount also per ISO week, month and year (all time, the
        # statement picks its period), and the balances the game stated
        self.periods: Dict[str, Dict[str, Dict[str, Dict[str, float]]]] = {"week": {}, "month": {}, "year": {}}
        self.balances: List[Tuple[float, int]] = []
        # GV2: running costs per (session, ship, week) - session: the LoadGame's time
        self.session: Optional[float] = None
        self.ship_costs: Dict[Tuple[Optional[float], int, str], Dict[str, float]] = {}
        # 5.4: the own carriers' market ids and the mined stock (who refined what)
        self.own: set = set()
        self.mined = _MinedStock()

    # ---------------------------------------------------------------- booking
    def book(self, ts: Optional[float], kind: str, key: str, cr: float, ship: Any = "current",
             text: str = "") -> None:
        """One amount: cash flow (always, for the balance check) and, inside
        the period, the sums of the ship or the commander."""
        cr = float(cr or 0)
        self.flow += cr if kind == INCOME else -cr
        if ts is not None and cr:
            self._period(ts, kind, key, cr)
        if ts is None or (self.since is not None and ts < self.since) or not cr:
            return
        sid = self.ship if ship == "current" else ship
        self._item(ts, kind, key, cr, sid, text)
        if kind == COSTS and sid is not None and key != "cogs":
            self._ship_cost(ts, sid, key, cr)
        acc = self.cmdr if sid is None else self._ship(sid)["acc"]
        for a in (acc, self.totals):
            row = a[kind].setdefault(key, [0.0, 0])
            row[0] += cr
            row[1] += 1
        if kind != INVEST:
            y, w, _d = datetime.fromtimestamp(ts, timezone.utc).isocalendar()
            wk = self.weeks.setdefault("%d-W%02d" % (y, w), {INCOME: 0.0, COSTS: 0.0})
            wk[kind] += cr

    def _item(self, ts: float, side: str, key: str, cr: float, ship: Optional[int], text: str) -> None:
        """DAILY P&L: one booking as an item (cr >= 0, the side gives the
        direction; a negative investment is a sale)."""
        if self.items is None:
            return
        sold = side == INVEST and cr < 0
        amount = round(abs(cr)) if (cr > 0 or sold) else 0
        if not amount:
            return
        item: Dict[str, Any] = {"ts": ts, "day": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d"),
                                "side": side, "key": key, "cr": amount, "ship": ship, "session": self.session,
                                "text": text or key}
        if sold:
            item["sold"] = True
        self.items.append(item)

    def _period(self, ts: float, kind: str, key: str, cr: float) -> None:
        d = datetime.fromtimestamp(ts, timezone.utc)
        y, w, _d = d.isocalendar()
        for gran, label in (("week", "%d-W%02d" % (y, w)), ("month", "%d-%02d" % (d.year, d.month)),
                            ("year", "%d" % d.year)):
            acc = self.periods[gran].setdefault(label, {INCOME: {}, COSTS: {}, INVEST: {}})
            acc[kind][key] = acc[kind].get(key, 0.0) + cr

    def _ship_cost(self, ts: float, sid: int, key: str, cr: float) -> None:
        y, w, _d = datetime.fromtimestamp(ts, timezone.utc).isocalendar()
        acc = self.ship_costs.setdefault((self.session, sid, "%d-W%02d" % (y, w)), {})
        acc[key] = acc.get(key, 0.0) + cr

    def cash(self, cr: float, ts: Optional[float] = None, side: Optional[str] = None, key: str = "",
             text: str = "") -> None:
        """Money that moves without gain or loss (goods bought, carrier
        transfers). With a ``side`` it is also an item (DAILY P&L), inside
        the period."""
        self.flow += float(cr or 0)
        if side and ts is not None and (self.since is None or ts >= self.since):
            self._item(ts, side, key, abs(float(cr or 0)), None if side.startswith("carrier") else self.ship, text)

    def carrier_stat(self, ts: Optional[float], key: str, cr: float) -> None:
        """Money paid into ("deposit") or taken out of ("withdraw") the own
        carrier, inside the period."""
        if ts is not None and (self.since is None or ts >= self.since):
            self.carrier[key] += cr

    def known_balance(self, ts: Optional[float], bal: Any) -> None:
        """A balance the game states: what the booked events do not explain
        since the last one is the rest "from the balance"."""
        try:
            bal = int(bal)
        except (TypeError, ValueError):
            return
        if ts is not None:
            self.balances.append((ts, bal))
        if self.balance is not None:
            rest = bal - self.balance - self.flow
            if abs(rest) >= 1:
                self.flow = 0.0
                if rest > 0:
                    self.book(ts, INCOME, "from_balance", rest, CMDR, "balance")
                    self._rest(ts, "plus", rest)
                    if ts is not None:
                        self.rises.append((ts, rest))
                else:
                    self.book(ts, COSTS, "from_balance", -rest, CMDR, "balance")
                    self._rest(ts, "minus", -rest)
                self._since(ts)
        self.balance, self.flow = bal, 0.0
        self.balance_ts = ts if ts is not None else self.balance_ts

    def _since(self, ts: Optional[float]) -> None:
        """The rest item names the span it covers: since the last known balance."""
        if self.items and ts is not None and self.balance_ts is not None:
            last = self.items[-1]
            if last["key"] == "from_balance" and last["ts"] == ts and "since" not in last:
                last["since"] = self.balance_ts

    def _rest(self, ts: Optional[float], sign: str, cr: float) -> None:
        if ts is not None and (self.since is None or ts >= self.since):
            self.rest[sign] += cr
            self.rest["gaps"] += 1
            self.jumps.append((ts, cr if sign == "plus" else -cr))

    def _ship(self, sid: int) -> Dict[str, Any]:
        return self.ships.setdefault(sid, {"type": None, "name": None, "acc": _account()})

    def fly(self, sid: Any, typ: Any = None, name: Any = None) -> None:
        """The ship flown from now on."""
        if sid is None:
            return
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            return
        self.ship = sid
        s = self._ship(sid)
        if typ:
            s["type"] = str(typ)
        if name:
            s["name"] = str(name)


class _MinedStock:
    """5.4: the mined tons per commodity, oldest first, as [ship, tons] - which
    ship refined the rock a later sale, deposit or eject uses up. A cargo
    transfer leaves it alone: the rock is still the commander's."""

    def __init__(self) -> None:
        self.queues: Dict[str, deque] = {}

    def add(self, typ: str, ship: Optional[int], tons: float = 1.0) -> None:
        """Tons refined by a ship (None: not known yet - then the seller's)."""
        q = self.queues.setdefault(typ, deque())
        if q and q[-1][0] == ship:
            q[-1][1] += tons
        else:
            q.append([ship, tons])

    def take(self, typ: str, tons: float) -> List[Tuple[Optional[int], float]]:
        """Up to `tons`, first in first out: [(ship, tons)], fewer when the stock is short."""
        q = self.queues.get(typ)
        out: List[Tuple[Optional[int], float]] = []
        while q and tons > 0:
            n = min(q[0][1], tons)
            out.append((q[0][0], n))
            tons -= n
            q[0][1] -= n
            if q[0][1] <= 0:
                q.popleft()
        return out


def commodity(typ: Any) -> str:
    """The plain commodity name: "$tritium_name;" (MiningRefined) -> "tritium", as MarketSell names it."""
    s = str(typ or "").strip().lower()
    if s.startswith("$") and s.endswith("_name;"):
        s = s[1:-len("_name;")]
    return s


def _account() -> Dict[str, Dict[str, List[float]]]:
    return {INCOME: {}, COSTS: {}, INVEST: {}}


def _num(e: Dict[str, Any], *keys: str) -> float:
    for k in keys:
        v = e.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return 0.0


# ------------------------------------------------------------------ handlers
# each: (ledger, event, timestamp)

def _load(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    L.session = ts
    L.fly(e.get("ShipID"), e.get("Ship"), e.get("ShipName"))
    L.known_balance(ts, e.get("Credits"))


def _loadout(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    L.fly(e.get("ShipID"), e.get("Ship"), e.get("ShipName"))


def _swap(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    L.fly(e.get("ShipID"), e.get("ShipType"))


def _ship_buy(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    # the old ship sold in the same deal gives its price back
    L.pending_buy = (_num(e, "ShipPrice") - _num(e, "SellPrice"), 0)


def _ship_new(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    L.fly(e.get("NewShipID"), e.get("ShipType"))
    if L.pending_buy is not None:
        L.book(ts, INVEST, "ships", L.pending_buy[0])
        L.pending_buy = None


def _ship_sell(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    sid = e.get("SellShipID", e.get("SellShipId"))
    L.book(ts, INVEST, "ships", -_num(e, "ShipPrice"), int(sid) if isinstance(sid, int) else CMDR)


def _module_buy(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    sid = e.get("ShipID") if isinstance(e.get("ShipID"), int) else "current"
    L.book(ts, INVEST, "modules", _num(e, "BuyPrice") - _num(e, "SellPrice"), sid)


def _module_sell(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    sid = e.get("ShipID") if e.get("event") == "ModuleSell" and isinstance(e.get("ShipID"), int) else CMDR
    L.book(ts, INVEST, "modules", -_num(e, "SellPrice"), sid)


def _transfer(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    sid = e.get("ShipID") if isinstance(e.get("ShipID"), int) else "current"
    L.book(ts, INVEST, "transfers", _num(e, "TransferPrice", "TransferCost"), sid)


def _resurrect(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    cost = _num(e, "Cost")
    L.book(ts, COSTS, "ship_loss", cost)
    if ts is not None and (L.since is None or ts >= L.since):
        s = L.ships.get(L.ship) or {}
        L.deaths.append({"ts": ts, "ship": s.get("name"), "type": s.get("type"),
                         "cost": cost, "option": e.get("Option")})


def _shares(L: _Ledger, typ: str, count: float) -> List[Tuple[Optional[int], float]]:
    """5.4: tons per ship of a sale of mined goods - the mined stock first in
    first out, what it does not cover (journals missing) the seller's; one
    entry per ship, in that order."""
    got = L.mined.take(typ, count)
    rest = count - sum(n for _s, n in got)
    if rest > 0 or not got:
        got.append((None, rest if rest > 0 else 1.0))
    per: Dict[Optional[int], float] = {}
    for sid, n in got:
        sid = L.ship if sid is None else sid
        per[sid] = per.get(sid, 0.0) + n
    return list(per.items())


def _split(total: float, shares: List[Tuple[Optional[int], float]]) -> List[float]:
    """`total` over the shares in proportion to their tons, rounded so the
    parts add up to `total` exactly."""
    whole = sum(n for _s, n in shares)
    parts: List[float] = []
    cum = done = 0.0
    for i, (_s, n) in enumerate(shares):
        cum += n
        part = total - done if i == len(shares) - 1 else round(total * cum / whole) - done
        parts.append(part)
        done += part
    return parts


def _mined_sale(L: _Ledger, e: Dict[str, Any], ts: Optional[float], sale: float) -> None:
    """Mined goods sold: one income per ship that refined them."""
    shares = _shares(L, commodity(e.get("Type")), _num(e, "Count"))
    for (sid, n), cr in zip(shares, _split(sale, shares)):
        L.book(ts, INCOME, "mining", cr, sid, _goods(e, n))


def _market_sell(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    sale, paid = _num(e, "TotalSale"), _num(e, "AvgPricePaid") * _num(e, "Count")
    if e.get("MarketID") in L.own:
        # 5.4: the own carrier pays from its bank - a transfer, whatever was paid for the goods
        # (an item of its own key; the paid in / taken out stay bank transfers, as the CARRIER card)
        L.mined.take(commodity(e.get("Type")), _num(e, "Count"))
        L.cash(sale, ts, "carrier_in", "carrier_market", _goods(e))
    elif paid and _tritium(e):
        # GV1: bought tritium was booked as material - its sale is all income
        L.book(ts, INCOME, "trade", sale, text=_goods(e))
    elif paid:
        # GV2 trade gross (cost of sales method): the full sale is revenue,
        # what was paid for these goods their cost - booked now, at the sale;
        # the money went out with MarketBuy, so the cash flow is the sale alone
        L.cash(paid)
        L.book(ts, INCOME, "trade", sale, text=_goods(e))
        L.book(ts, COSTS, "cogs", paid, text=_goods(e))
    else:
        _mined_sale(L, e, ts, sale)


def _bank(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    dep, wd = _num(e, "Deposit"), _num(e, "Withdraw")
    L.cash(-dep, ts, "carrier_out", "carrier_transfer", "carrier")
    L.cash(wd, ts, "carrier_in", "carrier_transfer", "carrier")
    L.carrier_stat(ts, "deposit", dep)
    L.carrier_stat(ts, "withdraw", wd)
    L.known_balance(ts, e.get("PlayerBalance"))


def _voucher(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    typ = str(e.get("Type") or "").lower()
    key = {"codex": "codex", "bounty": "combat", "combatbond": "combat", "trade": "trade",
           "settlement": "other", "scannable": "other"}.get(typ, "other")
    L.book(ts, INCOME, key, _num(e, "Amount"))


def _bio(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    L.book(ts, INCOME, "exobiology", sum(_num(b, "Value") + _num(b, "Bonus") for b in e.get("BioData") or []))


def _simple(kind: str, key: str, fields: Tuple[str, ...], ship: Any = "current",
            text: Optional[Callable[[Dict[str, Any]], str]] = None
            ) -> Callable[[_Ledger, Dict[str, Any], Optional[float]], None]:
    """A handler that books one amount field (``text`` names it in the item)."""
    def h(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
        L.book(ts, kind, key, _num(e, *fields), ship, text(e) if text else "")
    return h


def _goods(e: Dict[str, Any], count: Optional[float] = None) -> str:
    """Count (`count`: these tons of it) and name of the goods of a market event."""
    name = str(e.get("Type_Localised") or e.get("Type") or "")
    count = int(round(_num(e, "Count") if count is None else count))
    return ("%d %s" % (count, name[:1].upper() + name[1:])).strip() if count else name


def _systems(e: Dict[str, Any]) -> str:
    n = len(e.get("Discovered") or [])
    return "%d systems" % n if n else "exploration"


def _mission(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    name = str(e.get("LocalisedName") or e.get("Name") or "")
    L.book(ts, INCOME, "missions", _num(e, "Reward"), text=name)
    L.book(ts, COSTS, "other", _num(e, "Donated"), text=name)


def _tritium(e: Dict[str, Any]) -> bool:
    return str(e.get("Type") or "").lower() == "tritium"


def _buy_goods(L: _Ledger, e: Dict[str, Any], ts: Optional[float]) -> None:
    if e.get("MarketID") in L.own:
        # 5.4: bought from the own carrier's market - money into its bank, a transfer
        L.cash(-_num(e, "TotalCost"), ts, "carrier_out", "carrier_market", _goods(e))
    # GV1: tritium is the carrier's fuel - material used up, not goods to sell
    elif _tritium(e):
        L.book(ts, COSTS, "tritium", _num(e, "TotalCost"), CMDR, _goods(e))
    else:
        L.cash(-_num(e, "TotalCost"), ts, "cash_out", "trade_buy", _goods(e))


HANDLERS: Dict[str, Callable[[_Ledger, Dict[str, Any], Optional[float]], None]] = {
    "LoadGame": _load, "Loadout": _loadout, "ShipyardSwap": _swap,
    "ShipyardBuy": _ship_buy, "ShipyardNew": _ship_new,
    "ShipyardSell": _ship_sell, "SellShipOnRebuy": _ship_sell,
    "ModuleBuy": _module_buy, "ModuleBuyAndStore": _simple(INVEST, "modules", ("BuyPrice",), CMDR),
    "ModuleSell": _module_sell, "ModuleSellRemote": _module_sell,
    "ShipyardTransfer": _transfer, "FetchRemoteModule": _transfer,
    "BuySuit": _simple(INVEST, "onfoot", ("Price",), CMDR),
    "BuyWeapon": _simple(INVEST, "onfoot", ("Price",), CMDR),
    "UpgradeSuit": _simple(INVEST, "onfoot", ("Cost",), CMDR),
    "UpgradeWeapon": _simple(INVEST, "onfoot", ("Cost",), CMDR),
    "BuyMicroResources": _simple(INVEST, "onfoot", ("TotalCost", "Price"), CMDR),
    "SellSuit": _simple(INCOME, "sales", ("Price",), CMDR),
    "SellWeapon": _simple(INCOME, "sales", ("Price",), CMDR),
    "SellMicroResources": _simple(INCOME, "sales", ("Price",), CMDR),
    "CarrierBuy": _simple(INVEST, "carrier", ("Price",), CMDR),
    "Repair": _simple(COSTS, "repairs", ("Cost",)), "RepairAll": _simple(COSTS, "repairs", ("Cost",)),
    "RefuelAll": _simple(COSTS, "fuel", ("Cost",)), "RefuelPartial": _simple(COSTS, "fuel", ("Cost",)),
    "BuyAmmo": _simple(COSTS, "ammo", ("Cost",)), "RestockVehicle": _simple(COSTS, "ammo", ("Cost",)),
    "BuyDrones": _simple(COSTS, "limpets", ("TotalCost",)),
    "SellDrones": _simple(INCOME, "sales", ("TotalSale",)),
    "Resurrect": _resurrect,
    "PayFines": _simple(COSTS, "fines", ("Amount",), CMDR),
    "PayBounties": _simple(COSTS, "fines", ("Amount",), CMDR),
    "PayLegacyFines": _simple(COSTS, "fines", ("Amount",), CMDR),
    "NpcCrewPaidWage": _simple(COSTS, "crew", ("Amount",), CMDR),
    "CrewHire": _simple(COSTS, "crew", ("Cost",), CMDR),
    "BuyExplorationData": _simple(COSTS, "other", ("Cost",)),
    "BuyTradeData": _simple(COSTS, "other", ("Cost",)),
    "MultiSellExplorationData": _simple(INCOME, "exploration", ("TotalEarnings",), text=_systems),
    "SellExplorationData": _simple(INCOME, "exploration", ("TotalEarnings",)),
    "SellOrganicData": _bio,
    "RedeemVoucher": _voucher,
    "MarketSell": _market_sell, "MarketBuy": _buy_goods,
    "MissionCompleted": _mission,
    "SearchAndRescue": _simple(INCOME, "rescue", ("Reward",)),
    "CommunityGoalReward": _simple(INCOME, "community_goals", ("Reward",), CMDR),
    "PowerplaySalary": _simple(INCOME, "other", ("Amount",), CMDR),
    "CarrierBankTransfer": _bank,
}


# 5.4: events that only move the mined stock - no money, no time (each: ledger, event)
def _refined(L: _Ledger, e: Dict[str, Any]) -> None:
    L.mined.add(commodity(e.get("Type")), L.ship)


def _deposit_fuel(L: _Ledger, e: Dict[str, Any]) -> None:
    # own or someone else's carrier: no booking (bought tritium was a cost already, mined never booked)
    L.mined.take("tritium", _num(e, "Amount"))


def _eject(L: _Ledger, e: Dict[str, Any]) -> None:
    L.mined.take(commodity(e.get("Type")), _num(e, "Count"))


STOCK: Dict[str, Callable[[_Ledger, Dict[str, Any]], None]] = {
    "MiningRefined": _refined, "CarrierDepositFuel": _deposit_fuel, "EjectCargo": _eject}
# the archive keeps these (fleet.EVENTS)
EVENTS = tuple(HANDLERS) + tuple(STOCK)


def _replay(L: _Ledger, events: Iterable[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float]]:
    """Every event through its handler; the first and last time of a money event."""
    first = last = None
    for e in events:
        ev = e.get("event")
        stock = STOCK.get(ev)
        if stock is not None:
            stock(L, e)
            continue
        h = HANDLERS.get(ev)
        if h is None:
            continue
        ts = parse_ts(e.get("timestamp"))
        first = ts if first is None else first
        last = ts if ts is not None else last
        h(L, e, ts)
    return first, last


def build_ledger(events: Iterable[Dict[str, Any]], days: Optional[float] = None,
                 now: Optional[float] = None, balance_now: Any = None, items: bool = False) -> Dict[str, Any]:
    """GAIN / LOSS of the commander whose events these are, over the last
    ``days`` (None: all). ``balance_now`` (Status.json) closes the last
    stretch of the balance check. ``items`` (DAILY P&L) adds every booking
    as an item under "items"."""
    now = time.time() if now is None else now
    since = now - days * 86400 if days else None
    return close(*replay(events, since, items), now=now, balance_now=balance_now)


def replay(events: Iterable[Dict[str, Any]], since: Optional[float],
           items: bool = False) -> Tuple[_Ledger, Optional[float], Optional[float]]:
    """F4 (5.4): the first half of build_ledger - every event booked from
    ``since`` on, nothing of the time now: (ledger, first, last). ``since``
    is only compared with the events' own times (``ts < since``), so any
    ``since`` with the same events before it gives the same ledger."""
    events = events if isinstance(events, list) else list(events)
    L = _Ledger(since, items)
    L.own = own_market_ids(events)
    first, last = _replay(L, events)
    return L, first, last


def close(L: _Ledger, first: Optional[float], last: Optional[float], now: float,
          balance_now: Any = None) -> Dict[str, Any]:
    """F4 (5.4): the second half of build_ledger - the balance now closes the
    last stretch, then the answer. Changes ``L``: give it a copy to keep one."""
    if balance_now is not None:
        L.known_balance(now, balance_now)
    res = _result(L, L.since, first, last)
    if L.items is not None:
        res["items"] = L.items
    return res


def unexplained_income(events: Iterable[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """SM1: (time, Cr) of every rise of the balance that no journal event
    explains - at the balance the game stated next (LoadGame,
    CarrierBankTransfer). A sale the game did not log shows up here."""
    L = _Ledger(None)
    _replay(L, events)          # the own carrier's market changes no cash flow: not needed here
    return list(L.rises)


def _thin(pts: List[Tuple[float, int]], keep: int = 400) -> List[Tuple[float, int]]:
    """At most `keep` points of a course, the last one always kept."""
    if len(pts) <= keep:
        return list(pts)
    step = len(pts) / float(keep - 1)
    return [pts[int(i * step)] for i in range(keep - 1)] + [pts[-1]]


def _rows(acc: Dict[str, List[float]]) -> List[Dict[str, Any]]:
    return sorted(({"key": k, "cr": round(v[0]), "n": v[1]} for k, v in acc.items() if round(v[0])),
                  key=lambda r: -abs(r["cr"]))


def _sum(acc: Dict[str, List[float]]) -> int:
    return round(sum(v[0] for v in acc.values()))


def _summary(acc: Dict[str, Dict[str, List[float]]]) -> Dict[str, Any]:
    inc, cost, inv = _sum(acc[INCOME]), _sum(acc[COSTS]), _sum(acc[INVEST])
    return {"income": inc, "costs": cost, "invest": inv, "net": inc - cost,
            "income_rows": _rows(acc[INCOME]), "cost_rows": _rows(acc[COSTS]), "invest_rows": _rows(acc[INVEST])}


def _result(L: _Ledger, since: Optional[float], first: Optional[float], last: Optional[float]) -> Dict[str, Any]:
    ships = []
    for sid, s in L.ships.items():
        sm = _summary(s["acc"])
        if sm["income"] or sm["costs"] or sm["invest"]:
            ships.append(dict(sm, id=sid, type=s["type"], name=s["name"], current=sid == L.ship))
    ships.sort(key=lambda s: -s["net"])
    weeks = [{"week": k, "income": round(v[INCOME]), "costs": round(v[COSTS])}
             for k, v in sorted(L.weeks.items())][-WEEKS:]
    tot = _summary(L.totals)
    periods = {g: [{"label": k, **{kind: {key: round(v) for key, v in acc[kind].items() if round(v)}
                                   for kind in (INCOME, COSTS, INVEST)}}
                   for k, acc in sorted(per.items())] for g, per in L.periods.items()}
    ship_costs = [{"session": se, "ship": sid, "week": wk, "costs": {k: round(v) for k, v in c.items() if round(v)}}
                  for (se, sid, wk), c in L.ship_costs.items()]
    return {"periods": periods, "balances": _thin(L.balances), "ship_costs": [r for r in ship_costs if r["costs"]],
            "since": since, "first": first, "last": last, "empty": not (tot["income"] or tot["costs"] or tot["invest"]),
            "totals": tot, "cmdr": _summary(L.cmdr), "ships": ships, "deaths": L.deaths, "weeks": weeks,
            "rest": {k: round(v) for k, v in L.rest.items()}, "carrier": {k: round(v) for k, v in L.carrier.items()},
            "jumps": _jumps(L.jumps)}


def _jumps(jumps: List[Tuple[float, float]], top: int = JUMPS_TOP) -> List[Dict[str, Any]]:
    """ST12: the largest unexplained balance moves of the period, newest first."""
    big = sorted((j for j in jumps if abs(j[1]) >= JUMPS_MIN), key=lambda j: -abs(j[1]))[:top]
    return [{"ts": ts, "cr": round(c)} for ts, c in sorted(big, key=lambda j: -j[0]) if round(c)]
