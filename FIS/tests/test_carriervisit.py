# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4: the trade page of someone else's carrier - profile, last market,
your trade there (invented carriers, callsigns and systems only)."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from fis import carriervisit as cv
from fis.favourites import FavouriteStore
from fis.server import App, make_server
from tests.test_api import _Base, fed_tracker
from tests.test_i18n import german, used_keys

OWN = {"market_id": 900, "callsign": "OWN-001"}
CS = "K4T-9PB"


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-12-%sZ" % ts, "event": ev}, **kw)


def _sell(ts, mid, typ, n, price, avg=0, loc=None):
    e = _e(ts, "MarketSell", MarketID=mid, Type=typ, Count=n, SellPrice=price, TotalSale=n * price,
           AvgPricePaid=avg)
    if loc:
        e["Type_Localised"] = loc
    return e


EVS = [
    _e("01T09:00:00", "Commander", FID="F9", Name="Tester"),
    _e("01T09:00:01", "CarrierStats", CarrierID=900, CarrierType="FleetCarrier", Callsign="OWN-001",
       Name="MY OWN"),
    _e("01T10:00:00", "FSDJump", StarSystem="Test Alpha", SystemAddress=1, StarPos=[0, 0, 0]),
    _e("01T10:00:05", "FSSSignalDiscovered", SystemAddress=1, SignalType="FleetCarrier",
       SignalName="SILVER WREN K4T-9PB", IsStation=True),
    _e("01T10:02:00", "SupercruiseDestinationDrop", Type="SILVER WREN MK2 K4T-9PB", Threat=0),
    _e("01T10:03:00", "SupercruiseDestinationDrop", Type="QUIET LANTERN M2D-7RA", Threat=0),
    _e("01T10:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
       StarSystem="Test Alpha", SystemAddress=1, DistFromStarLS=55.5,
       StationServices=["dock", "refuel", "repair"], LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("01T10:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
       StarSystem="Test Alpha", CarrierDockingAccess="squadron"),
    _sell("01T10:07:00", 4711, "gold", 10, 50000, avg=45000, loc="Gold"),
    _sell("01T10:08:00", 4711, "bauxite", 20, 4000),
    _e("01T10:09:00", "MarketBuy", MarketID=4711, Type="tritium", Type_Localised="Tritium", Count=5,
       BuyPrice=50000, TotalCost=250000),
    _e("01T10:10:00", "Undocked", StationName=CS, MarketID=4711),
    # your own carrier and a station: their trade is not this carrier's
    _e("01T11:00:00", "Docked", StationName="OWN-001", StationType="FleetCarrier", MarketID=900,
       StarSystem="Test Alpha", SystemAddress=1),
    _sell("01T11:01:00", 900, "gold", 3, 60000, avg=45000),
    _e("01T11:02:00", "Undocked", StationName="OWN-001", MarketID=900),
    _e("01T11:10:00", "Docked", StationName="Some Port", StationType="Coriolis", MarketID=12,
       StarSystem="Test Alpha", SystemAddress=1),
    _sell("01T11:11:00", 12, "gold", 2, 40000, avg=45000),
    _e("01T11:12:00", "Undocked", StationName="Some Port", MarketID=12),
    # the second visit, after the carrier jumped
    _e("02T08:00:00", "FSDJump", StarSystem="Test Beta", SystemAddress=2, StarPos=[10, 0, 0]),
    _e("02T08:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
       StarSystem="Test Beta", SystemAddress=2, DistFromStarLS=120.25,
       StationServices=["dock", "refuel", "commodities", "bartender"],
       LandingPads={"Small": 4, "Medium": 4, "Large": 8}),
    _e("02T08:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
       StarSystem="Test Beta", CarrierDockingAccess="all"),
    _e("02T08:20:00", "Undocked", StationName=CS, MarketID=4711),
]

STORE = {
    "favourites": {},
    "markets": {CS: {"ts": "2026-12-02T08:06:30Z", "system": "Test Beta", "access": "all",
                     "buys": [{"key": "gold", "name": "Gold", "price": 50000, "demand": 100},
                              {"key": "bauxite", "name": "Bauxite", "price": 4000, "demand": 5000}],
                     "sells": [{"key": "silver", "name": "Silver", "price": 30000, "stock": 10},
                               {"key": "tritium", "name": "Tritium", "price": 50000, "stock": 1000}]}},
    "online": {"S5P-0NL": {"system": "Test Far", "id64": 77, "pos": [500, 0, 0],
                           "ts": "2026-12-01T12:00:00Z", "access": "all", "services": []}},
}


class TestName(unittest.TestCase):
    def test_name_strips_the_callsign_newest_wins(self):
        self.assertEqual(cv.carrier_name(EVS[:4], CS), "SILVER WREN")          # FSS
        self.assertEqual(cv.carrier_name(EVS, CS), "SILVER WREN MK2")           # the later drop
        self.assertEqual(cv.carrier_name(EVS, "M2D-7RA"), "QUIET LANTERN")      # a drop only
        self.assertIsNone(cv.carrier_name(EVS, "OWN-001"))
        # a squadron carrier or a station is no fleet carrier name
        squad = [_e("01T10:00:00", "FSSSignalDiscovered", SignalType="SquadronCarrier",
                    SignalName="WING HOME X1X-2Y2")]
        self.assertIsNone(cv.carrier_name(squad, "X1X-2Y2"))


class TestBuild(unittest.TestCase):
    def visit(self, cs=CS, evs=EVS, store=STORE, cargo=None, own=OWN):
        return cv.build_visit(evs, own, store, cargo if cargo is not None else {"gold": 7}, cs)

    def test_profile_from_docked_and_market(self):
        v = self.visit()
        self.assertEqual((v["callsign"], v["name"], v["market_id"]), (CS, "SILVER WREN MK2", 4711))
        p = v["profile"]
        # the newest Docked and the newest Market event
        self.assertEqual(p["services"], ["dock", "refuel", "commodities", "bartender"])
        self.assertEqual(p["pads"], {"small": 4, "medium": 4, "large": 8})
        self.assertEqual(p["dist_ls"], 120.25)
        self.assertEqual((p["access"], p["access_ts"]), ("all", "2026-12-02T08:06:00Z"))
        self.assertEqual(v["visits"], {"n": 2, "first": "2026-12-01T10:05:00Z", "last": "2026-12-02T08:05:00Z"})
        self.assertEqual((v["position"]["system"], v["position"]["how"]), ("Test Beta", "docked"))

    def test_a_field_never_logged_stays_out(self):
        evs = [_e("01T10:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
                  StarSystem="Test Alpha", SystemAddress=1)]
        v = self.visit(evs=evs, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertEqual(v["profile"], {})
        self.assertIsNone(v["market"])
        self.assertIsNone(v["trade"])
        self.assertIsNone(v["name"])

    def test_market_split_by_value_with_cargo(self):
        m = self.visit()["market"]
        self.assertEqual((m["ts"], m["system"]), ("2026-12-02T08:06:30Z", "Test Beta"))
        # demand x price: bauxite 20 M before gold 5 M; what you carry is marked
        self.assertEqual([(b["key"], b["carry"], b["value"]) for b in m["buys"]],
                         [("bauxite", 0, 20000000), ("gold", 7, 5000000)])
        self.assertEqual([(s["key"], s["value"]) for s in m["sells"]], [("tritium", 50000000), ("silver", 300000)])

    def test_trade_rows_and_totals(self):
        tr = self.visit()["trade"]
        self.assertEqual([(r["kind"], r["name"], r["count"], r["price"], r["total"], r["profit"]) for r in tr["rows"]],
                         [("buy", "Tritium", 5, 50000, 250000, None),
                          ("sell", "Bauxite", 20, 4000, 80000, None),            # AvgPricePaid 0: no profit
                          ("sell", "Gold", 10, 50000, 500000, 50000)])
        self.assertEqual(tr["rows"][0]["ts"], "2026-12-01T10:09:00Z")
        self.assertEqual(tr["totals"], {"n": 3, "sold_t": 30, "sold_cr": 580000, "bought_t": 5,
                                        "bought_cr": 250000, "profit": 50000, "profit_n": 1, "sales_n": 2})

    def test_match_by_market_id_then_callsign(self):
        # MarketID known: the own carrier's and the station's sales are left out (above);
        # a Docked without MarketID still counts by its callsign
        evs = [_e("01T10:05:00", "Docked", StationName="M2D-7RA", StationType="FleetCarrier",
                  StarSystem="Test Alpha", SystemAddress=1, DistFromStarLS=9.0),
               _e("01T10:06:00", "MarketSell", Type="gold", Count=1, SellPrice=100, TotalSale=100, AvgPricePaid=0),
               _e("01T10:07:00", "Undocked", StationName="M2D-7RA"),
               _e("01T10:08:00", "MarketSell", Type="gold", Count=9, SellPrice=100, TotalSale=900, AvgPricePaid=0)]
        v = self.visit("M2D-7RA", evs=evs, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertIsNone(v["market_id"])
        self.assertEqual(v["profile"]["dist_ls"], 9.0)
        self.assertEqual([r["count"] for r in v["trade"]["rows"]], [1])        # only while docked there
        # with a MarketID, a sale elsewhere under the same callsign's dock does not count
        evs2 = [dict(evs[0], MarketID=31), dict(evs[1], MarketID=32)]
        v2 = self.visit("M2D-7RA", evs=evs2, store={"favourites": {}, "markets": {}, "online": {}})
        self.assertEqual(v2["market_id"], 31)
        self.assertIsNone(v2["trade"])

    def test_own_carrier_refused(self):
        self.assertIsNone(self.visit("OWN-001"))
        # a carrier you owned before (CarrierBuy / CarrierStats id): its MarketID is yours
        self.assertIsNone(self.visit(CS, own=dict(OWN, market_ids={900, 4711})))

    def test_spansh_only_carrier(self):
        v = self.visit("S5P-0NL")
        self.assertEqual((v["position"]["system"], v["position"]["how"], v["position"]["ts"]),
                         ("Test Far", "online", "2026-12-01T12:00:00Z"))
        self.assertEqual((v["profile"], v["visits"], v["market"], v["trade"]), ({}, None, None, None))

    def test_unknown_carrier(self):
        self.assertIsNone(self.visit("ZZZ-999"))
        self.assertIsNone(self.visit("not a callsign"))

    def test_lower_case_callsign(self):
        self.assertEqual(self.visit(CS.lower())["callsign"], CS)

    def test_fifty_rows_at_most(self):
        evs = EVS[:7] + [_sell("01T10:%02d:%02d" % (10 + i // 60, i % 60), 4711, "gold", 1, 100) for i in range(60)]
        tr = self.visit(evs=evs)["trade"]
        self.assertEqual(len(tr["rows"]), cv.MAX_ROWS)
        self.assertEqual(cv.MAX_ROWS, 50)
        self.assertEqual(tr["rows"][0]["ts"], "2026-12-01T10:10:59Z")             # newest first
        self.assertEqual((tr["totals"]["n"], tr["totals"]["sold_t"]), (60, 60))     # totals over all

    def test_carry_map(self):
        d = tempfile.mkdtemp()
        self.assertEqual(cv.carry_map(d), {})
        self.assertEqual(cv.carry_map(None), {})
        with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "Ship", "Inventory": [{"Name": "Gold", "Count": 7}, {"Name": "gold", "Count": 1}]}, fh)
        self.assertEqual(cv.carry_map(d), {"gold": 8})
        with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "SRV", "Inventory": [{"Name": "gold", "Count": 2}]}, fh)
        self.assertEqual(cv.carry_map(d), {})


class TestReviewPolish(unittest.TestCase):
    """Fix round 1 (5.4 review)."""

    def test_trade_before_the_first_docking_in_the_archive(self):
        # the archive starts mid-visit: Market, a sale, and the Docked only later
        evs = [_e("01T10:06:00", "Market", MarketID=4711, StationName=CS, StationType="FleetCarrier",
                  StarSystem="Test Alpha", CarrierDockingAccess="all"),
               _sell("01T10:07:00", 4711, "gold", 4, 50000, avg=45000, loc="Gold"),
               _e("01T10:08:00", "Undocked", StationName=CS, MarketID=4711),
               _e("02T08:05:00", "Docked", StationName=CS, StationType="FleetCarrier", MarketID=4711,
                  StarSystem="Test Beta", SystemAddress=2)]
        v = cv.build_visit(evs, OWN, {"favourites": {}, "markets": {}, "online": {}}, {}, CS)
        self.assertEqual(v["market_id"], 4711)
        self.assertEqual([(r["kind"], r["count"], r["profit"]) for r in v["trade"]["rows"]], [("sell", 4, 20000)])
        self.assertEqual(v["profile"]["access"], "all")

    def test_carry_map_skips_broken_entries(self):
        d = tempfile.mkdtemp()
        for inv, want in (({"gold": 3}, {}), ("gold", {}), (None, {}),
                          (["gold", 5, None, {"Name": "Gold", "Count": 2}], {"gold": 2})):
            with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
                json.dump({"Vessel": "Ship", "Inventory": inv}, fh)
            self.assertEqual(cv.carry_map(d), want, inv)

    def test_visiting_carrier_skips_broken_cargo(self):
        from fis.shipview import visiting_carrier
        from tests.test_visiting import Ar, TRIT, _market
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "Market.json"), "w", encoding="utf-8") as fh:
            json.dump(_market(555, [TRIT]), fh)
        ar = Ar([{"event": "Docked", "MarketID": 555, "StationType": "FleetCarrier",
                  "timestamp": "2026-11-10T20:10:00Z"}])
        for inv, carry in (({"tritium": 3}, 0), ("tritium", 0), (["x", 4, {"Name": "tritium", "Count": 9}], 9)):
            with open(os.path.join(d, "Cargo.json"), "w", encoding="utf-8") as fh:
                json.dump({"Vessel": "Ship", "Inventory": inv}, fh)
            v = visiting_carrier(ar, {"status": {"flags": 1}}, d, own_id=999)
            self.assertEqual(v["buys"][0]["carry"], carry, inv)


class TestMentioned(unittest.TestCase):
    """Audit 5.4 S-B2: one index per journal state instead of nine passes per callsign."""

    def test_index_holds_every_carrier_the_journal_knows(self):
        from fis import carriers
        evs = EVS + [_e("03T08:00:00", "Docked", StationName="q7x-2lm", StationType="FleetCarrier", MarketID=55)]
        seen = cv.mentioned(evs)
        for cs in list(carriers.known_carriers(evs)) + [CS, "M2D-7RA", "OWN-001", "Q7X-2LM"]:
            self.assertIn(cs, seen)
        self.assertNotIn("ZZZ-999", seen)

    def test_unmentioned_part_is_journal_parts_answer(self):
        own = dict(OWN, market_ids={900})
        for evs in (EVS, EVS[:7], []):
            seen = cv.mentioned(evs)
            for cs in ("ZZZ-999", "S5P-0NL", "A1B-2C3", CS, "M2D-7RA", "OWN-001"):
                if cs not in seen:
                    self.assertEqual(cv.unmentioned_part(own, cs), cv.journal_part(evs, own, cs), cs)
        self.assertIsNone(cv.unmentioned_part(own, "OWN-001"))
        self.assertIsNone(cv.unmentioned_part(own, "nope"))


class TestEndpoint(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jd = tempfile.mkdtemp()
        with open(os.path.join(cls.jd, "Journal.2026-12-01T090000.01.log"), "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(x) + "\n" for x in EVS))
        cls.cfg.journal_dir = cls.jd
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=cls.db)
        cls.app.favourites = FavouriteStore(os.path.join(cls.jd, "favourites.json"))
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, q):
        try:
            with urllib.request.urlopen(self.base + "/api/carriers/visit" + q, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, None

    def test_answers(self):
        st, v = self.get("?cs=" + CS)
        self.assertEqual(st, 200)
        self.assertEqual((v["callsign"], v["name"], v["visits"]["n"], v["trade"]["totals"]["n"]),
                         (CS, "SILVER WREN MK2", 2, 3))
        self.assertIsNone(v["market"])                       # no snapshot in this store
        self.assertEqual(self.get("?cs=nope")[0], 400)
        self.assertEqual(self.get("")[0], 400)
        self.assertEqual(self.get("?cs=OWN-001")[0], 404)    # your own carrier has CARRIER TRADE
        self.assertEqual(self.get("?cs=ZZZ-999")[0], 404)

    def test_unknown_callsigns_cost_no_pass_and_no_cache(self):
        """Audit 5.4 S-B2: every unknown callsign used to cost a full journal pass, a cache entry that
        pushed out STATISTICS and GALAXY, and a build lock that was never freed."""
        app = self.app
        self.assertEqual(self.get("?cs=" + CS)[0], 200)
        app.cached("statistics:30", ("sig",), lambda: {"built": True})
        passes = []
        real = app.archive.events

        def counting(*a, **kw):
            passes.append(1)
            return real(*a, **kw)
        app.archive.events = counting
        try:
            before_locks, before_keys = len(app._build_locks), sorted(app._cache)
            for i in range(300):
                self.assertEqual(self.get("?cs=U%02d-%03d" % (i % 100, i))[0], 404)
            self.assertEqual(len(app._build_locks), before_locks, "no lock per callsign")
            self.assertEqual(sorted(app._cache), before_keys, "no cache entry per callsign")
            self.assertIn("statistics:30", app._cache, "the expensive entries stay")
            self.assertLessEqual(len(passes), 1, "at most one pass per journal state")
            st, v = self.get("?cs=" + CS)
            self.assertEqual((st, v["visits"]["n"]), (200, 2), "a known carrier answers as before")
        finally:
            del app.archive.events
            with app._cache_lock:
                app._cache.pop("statistics:30", None)

    def test_build_locks_leave_with_their_entry(self):
        app = App.__new__(App)
        app._cache, app._cache_lock, app._build_locks = {}, threading.Lock(), {}
        for i in range(200):
            app.cached("k%d" % i, 1, lambda: i)
        self.assertEqual((len(app._cache), sorted(app._build_locks) == sorted(app._cache)), (64, True))

        def boom():
            raise RuntimeError("build failed")
        with self.assertRaises(RuntimeError):
            app.cached("broken", 1, boom)
        self.assertNotIn("broken", app._build_locks, "a failed build leaves no lock")
        # review: a lock someone holds (a build running) stays - one build per key at a time
        app.cached("busy", 1, lambda: 0)
        busy = app._build_locks["busy"]
        busy.acquire()
        try:
            for i in range(100):
                app.cached("m%d" % i, 1, lambda: i)
            self.assertNotIn("busy", app._cache)
            self.assertIs(app._build_locks.get("busy"), busy, "a held lock is not dropped")
            with self.assertRaises(RuntimeError):
                app.cached("broken", 1, boom)
            self.assertNotIn("broken", app._build_locks)
        finally:
            busy.release()

    def test_journal_part_cached_store_and_cargo_fresh(self):
        calls = []
        real = cv.journal_part

        def counting(*a, **kw):
            calls.append(a[-1])
            return real(*a, **kw)
        cv.journal_part = counting
        with self.app._cache_lock:
            self.app._cache.pop("carriers_visit:" + CS, None)
        try:
            self.assertEqual(self.get("?cs=" + CS)[0], 200)
            self.get("?cs=" + CS)
            self.assertEqual(calls, [CS])                      # the journal did not change: built once
            # the market snapshot and the cargo are read fresh on every request
            self.app.favourites.note_market("F9", {"callsign": CS, "market_ts": "2026-12-03T00:00:00Z",
                                                   "system": "Test Beta",
                                                   "buys": [{"key": "gold", "name": "Gold", "price": 9,
                                                             "demand": 1}]})
            with open(os.path.join(self.jd, "Cargo.json"), "w", encoding="utf-8") as fh:
                json.dump({"Vessel": "Ship", "Inventory": [{"Name": "gold", "Count": 3}]}, fh)
            st, v = self.get("?cs=" + CS)
            self.assertEqual((v["market"]["ts"], v["market"]["buys"][0]["carry"]), ("2026-12-03T00:00:00Z", 3))
            self.assertEqual(calls, [CS])
        finally:
            cv.journal_part = real
            for f in ("Cargo.json", "favourites.json"):
                if os.path.exists(os.path.join(self.jd, f)):
                    os.remove(os.path.join(self.jd, f))


JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
NODE = shutil.which("node")

# carrier.js under Node: its imports replaced by small stand-ins (a tree of
# plain nodes for el(), t() filling placeholders), the module state read
# through an appended hook. One module instance per scenario.
HARNESS = r"""
import fs from "fs";
class N {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.kids = []; this.text = ""; this.className = ""; }
  append(...k) { for (const x of k.flat()) if (x !== null && x !== undefined && x !== false) this.kids.push(x); }
  replaceChildren(...k) { this.kids = []; this.append(...k); }
  get classList() { const n = this; return { add: (c) => { n.className = (n.className + " " + c).trim(); } }; }
  get textContent() { return this.text + this.kids.map(k => typeof k === "object" ? k.textContent : String(k)).join(""); }
  matches(sel) {
    const cls = (sel.match(/\.[\w-]+/g) || []).map(c => c.slice(1));
    const att = [...sel.matchAll(/\[([\w-]+)="([^"]*)"\]/g)];
    const mine = this.className.split(/\s+/);
    return cls.every(c => mine.includes(c)) && att.every(([, k, v]) => this.attrs[k] === v);
  }
  querySelector(sel) {
    for (const k of this.kids) {
      if (typeof k !== "object") continue;
      if (k.matches(sel)) return k;
      const d = k.querySelector(sel); if (d) return d;
    }
    return null;
  }
  focus() { globalThis.__focused = this; }
}
const el = (tag, attrs = {}, ...kids) => {
  const n = new N(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v; else if (k === "text") n.text = String(v);
    else if (k.startsWith("on")) n[k] = v; else n.attrs[k] = String(v);
  }
  n.append(...kids);
  return n;
};
const mem = {};
Object.assign(globalThis, {
  el, N_: (s) => s, fmt: (v, d = 0) => (v === null || v === undefined ? "-" : Number(v).toFixed(d)),
  t: (s, vars) => (vars ? s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? String(vars[k]) : m)) : s),
  frame: (title, tag, body) => el("div", { class: "frame" }, el("h2", { text: title }), tag ? el("span", { text: tag }) : null, [body].flat()),
  meter: () => el("i"), withPopout: (f) => f, copyText: () => {}, planView: () => el("div"), equipmentView: () => el("div"),
  postJSON: async () => ({}), postJob: async () => ({}),
  failText: (e, msg) => (e && e.archive ? e.message : globalThis.t(msg, { e: (e && e.message) || e })),
  // F2 (5.4): the ui.js helpers for a page that waits for the journals
  archivePending: (d) => !!(d && d.pending === true && d.reason === "archive"),
  archiveRetry: (key) => { globalThis.__retries = (globalThis.__retries || []).concat([key]); },
  journalsWait: (title) => el("div", { class: "frame wait" }, el("h2", { text: title })),
  getJSON: async (p) => { const r = globalThis.__api(p); if (r instanceof Error) throw r; return r; },
  localStorage: { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); } },
});
const src = fs.readFileSync(process.argv[2], "utf8").replace(/^import .*$/mg, "")
  + "\nexport const __h = { st: () => ({ visitCs, tab, knownMsg, visitMsg }), takeVisit, openVisit, closeVisit, render,"
  + " set: (d, k) => { data = d; known = k; } };\n";
fs.writeFileSync(process.argv[3], src);
const url = new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href;
const out = {};
let n = 0;
const fresh = async (tab, cs) => { Object.keys(mem).forEach(k => delete mem[k]);
  if (tab) mem["fis.carrier.tab"] = tab; if (cs !== undefined) mem["fis.carrier.visit"] = cs;
  return (await import(url + "?n=" + (n++))).__h; };

// a stored callsign is checked at load
out.bad = (await fresh("visit", 'K4T-9PB"><x')).st();
out.good = (await fresh("visit", "K4T-9PB")).st();

// HTTP 400 falls back like 404
let h = await fresh("visit", "K4T-9PB");
h.takeVisit({ _err: "HTTP 400", _status: 400 });
out.f400 = h.st();
h = await fresh("visit", "K4T-9PB");
h.takeVisit({ _err: "HTTP 500", _status: 500 });
out.f500 = h.st();
// audit 5.4 O-2: any other error in words like the other carrier messages, never the raw address
h = await fresh("visit", "K4T-9PB");
h.takeVisit({ _err: new Error("/api/carriers/visit?cs=K4T-9PB → HTTP 503"), _status: 503 });
out.f503 = h.st();
h = await fresh("visit", "K4T-9PB");
h.takeVisit({ _err: new Error("Failed to fetch"), _status: 0 });
out.fnet = h.st();
// F2 (5.4): pending while the journals are read - the page stays, no "no longer known"
h = await fresh("visit", "K4T-9PB");
h.takeVisit({ pending: true, reason: "archive" });
out.pending = Object.assign(h.st(), { retries: globalThis.__retries || [] });

// focus, link text, source text, profit note
h = await fresh("known");
const root = new N("div");
const mod = await import(url + "?n=" + (n - 1));
mod.mount(root);
const row = { callsign: "K4T-9PB", name: null, how: null, ts: null, docked_n: 1, started: [], favourite: false };
h.set({ empty: true, fleet: [] }, { favourites: [], met: [row], sighted: [], counts: { favourites: 0, known: 1, sighted: 0 } });
h.render();
const link = root.querySelector(".kc-link");
out.link = { text: link.textContent, row: root.querySelector(".kc-main").textContent };
globalThis.__api = () => ({ callsign: "K4T-9PB", name: null, market_id: 1, profile: {}, visits: null, market: null,
  position: { system: "Test Alpha", ts: "2026-12-01T10:00:00Z", how: null },
  trade: { rows: [{ ts: "2026-12-01T10:00:00Z", kind: "sell", name: "Gold", count: 1, price: 5, total: 5, profit: 1 },
                  { ts: "2026-12-01T10:01:00Z", kind: "sell", name: "Tin", count: 1, price: 5, total: 5, profit: null }],
           totals: { n: 2, sold_t: 2, sold_cr: 10, bought_t: 0, bought_cr: 0, profit: 1, profit_n: 1, sales_n: 2 } } });
await h.openVisit("K4T-9PB");
out.openFocus = globalThis.__focused ? globalThis.__focused.className : null;
out.visitText = root.textContent;
h.closeVisit();
const f = globalThis.__focused;
out.closeFocus = f ? [f.className, f.attrs["data-cs"]] : null;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "Node not installed")
class TestVisitJs(unittest.TestCase):
    """Fix round 1: the view's behaviour in carrier.js under Node."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            script, mod = os.path.join(tmp, "run.mjs"), os.path.join(tmp, "carrier_copy.mjs")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write(HARNESS)
            res = subprocess.run([NODE, script, os.path.join(JS, "views", "carrier.js"), mod],
                                 capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_stored_callsign_checked_at_load(self):
        self.assertEqual((self.out["bad"]["visitCs"], self.out["bad"]["tab"]), ("", "known"))
        self.assertEqual((self.out["good"]["visitCs"], self.out["good"]["tab"]), ("K4T-9PB", "visit"))

    def test_pending_keeps_the_page(self):
        """F2 (5.4): a pending answer is no "unknown carrier" - the visit stays open and is asked again."""
        p = self.out["pending"]
        self.assertEqual((p["visitCs"], p["tab"], p["knownMsg"]), ("K4T-9PB", "visit", ""))
        self.assertEqual(p["retries"], ["carrier"])

    def test_bad_request_falls_back_like_not_found(self):
        self.assertEqual(self.out["f400"]["visitCs"], "")
        self.assertIn("no longer known", self.out["f400"]["knownMsg"])
        self.assertEqual(self.out["f500"]["visitCs"], "K4T-9PB")         # a server error keeps the page

    def test_other_errors_in_words(self):
        """Audit 5.4 O-2: an HTTP error other than 400/404 showed "/api/carriers/visit?cs=… → HTTP 500"."""
        self.assertEqual(self.out["f503"]["visitMsg"], "Could not load this carrier: HTTP 503")
        self.assertEqual(self.out["fnet"]["visitMsg"], "Could not load this carrier: Failed to fetch")
        self.assertEqual(self.out["f503"]["visitCs"], "K4T-9PB")

    def test_focus_moves_with_the_page(self):
        self.assertIn("kc-back", self.out["openFocus"].split())
        self.assertEqual(self.out["closeFocus"], ["kc-link", "K4T-9PB"])

    def test_link_text_and_no_source_without_how(self):
        self.assertEqual(self.out["link"]["text"], "K4T-9PB")
        self.assertNotIn("seen in the FSS", self.out["link"]["row"])
        self.assertNotIn("seen in the FSS", self.out["visitText"])

    def test_profit_counts_only_sales_with_known_cost(self):
        self.assertIn("Profit: 1 Cr", self.out["visitText"])
        self.assertIn("(1 of 2 sales with known cost)", self.out["visitText"])


class TestTexts(unittest.TestCase):
    KEYS = ("CARRIER TRADE · {cs}", "back to KNOWN CARRIERS", "open the trade page of this carrier",
            "PROFILE", "Last known", "Landing pads", "From the arrival star", "Visits",
            "{n}× docked · first {a} · last {b}",
            "Market of {d} - open it again in the game for fresh figures.",
            "No market seen yet - open the commodity market there once.",
            "It traded nothing then.",
            "YOUR TRADE WITH THIS CARRIER", "sale", "purchase", "profit", "No trade with this carrier in your journals.",
            "Sold: {t} t · {cr}", "Bought: {t} t · {cr}", "Profit: {cr}",
            "the newest {n} of {m} trades", "{n} trades",
            "Orders, finances, bar, shipyard and outfitting are only known for your own carrier.",
            "This carrier is no longer known - back to KNOWN CARRIERS.",
            "({n} of {m} sales with known cost)", "Could not load this carrier: {e}")

    def test_new_texts_have_german(self):
        used, de = set(used_keys()), german()
        for k in self.KEYS:
            self.assertIn(k, used, k)
            self.assertIn(k, de, k)


if __name__ == "__main__":
    unittest.main()
