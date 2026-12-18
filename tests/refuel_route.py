# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS5 (5.4.0): a plotted route without a fuel scoop says "FUEL OK", "REFUEL
before jump k", "REFUEL FIRST" (a station behind us) or "ONE-WAY".

The 10.12.2026 Panther (tests/fixture_1012.py) on the route R1..R6 (40 ly
hops). Every fuel figure is worked out here from the ship's own fuel curve
(fs.cost_of), none is typed in. Offline, except the one online check, which
gets a fake gateway - no test reaches the internet.

    python tests/refuel_route.py      (from the plugin folder)
"""
import inspect
import itertools
import json
import logging
import os
import shutil
import sys
import tempfile
import time

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import cockpit, cockpitinfo, fuelguard, netgate, refuel, refuelguard, taskstrip, uithread  # noqa: E402
from SHBOXSEARCH.deepspace import scoop_line  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
import fixture_1012 as fx  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self.headers = {}
        self._body = body

    def json(self):
        return self._body


class Clock:
    def __init__(self, t):
        self.t = float(t)

    def __call__(self):
        return self.t


class Session:
    def __init__(self, script, clock):
        self.headers = {}
        self.script, self.clock, self.sent = script, clock, []

    def request(self, method, url, **kw):
        self.sent.append((self.clock.t, method, url, kw))
        return self.script.pop(0) if self.script else Resp(200, {"results": []})


def gateway(script=()):
    clock = Clock(fx.NOW)
    sess = Session(list(script), clock)
    gw = netgate.Gateway("9.9.9", session_factory=lambda: sess, clock=clock, rand=lambda: 0.0)
    gw._wait = lambda s: (setattr(clock, "t", clock.t + max(0.0, s)), True)[1]
    return gw, sess


TMP = tempfile.mkdtemp(prefix="shbox-refuel-route-")
SETTINGS = {}
plugin_pkg.use_settings(SETTINGS)
uithread._ui = lambda *a, **k: None          # no Tk
taskstrip.request = lambda: None             # the task flow is not built here
refuelguard.FAV_FILE = os.path.join(TMP, "favourites.json")    # missing: no favourites
refuelguard._now = lambda: fx.NOW
ST.carrier = None
ST.net.offline = True
LOG = []


class _Keep(logging.Handler):
    def emit(self, record):
        LOG.append(record.getMessage())


refuelguard.logger.addHandler(_Keep())
refuelguard.logger.setLevel(logging.DEBUG)


_IDS = itertools.count(5000)


def point(name, system, pos, kind="Orbis", pads=None, ts=fx.NOW - 86400):
    """A refuel point from a Docked at `pos` (L pad, refuel)."""
    e = fx._docked(name, kind, system, next(_IDS), next(_IDS),
                   {"Small": 4, "Medium": 4, "Large": 2} if pads is None else pads, ts)
    return refuel.point_from_docked(e, pos)


def plan(level, points=(), route=fx.ROUTE):
    fs = fx.panther_fs(level)
    return fs, refuel.route_plan(fs, route, fx.HERE, list(points), "L", fx.NOW)


def rock():
    return refuel.point_from_docked(fx.ROCK, fx.POS["Fixture A"])


def navroute(route=fx.ROUTE):
    """ST.navroute as cockpit._note_navroute keeps it: here first."""
    return [("Fixture Here", "K", fx.HERE)] + [(n, "K", p) for n, p in route]


_N = [0]


def fresh(events=(), script=(), online=False):
    """A new temp database and gateway; the Panther at HERE on ROUTE."""
    _N[0] += 1
    if ST.db is not None:
        ST.db.cx.close()
    db = SystemDB(os.path.join(TMP, "t%d.sqlite" % _N[0]))
    for e in events:
        db.ingest_journal_event(e)
    gw, sess = gateway(script)
    gw.offline = not online
    ST.db, ST.net, ST.cur_pos, ST.cur_system = db, gw, fx.HERE, "Fixture Here"
    ST.navroute = navroute()
    refuelguard.GATE = refuel.AskGate()
    refuelguard.STATE.update(plan=None, route=None, logged=None, online=None)
    SETTINGS.clear()
    del LOG[:]
    return db, gw, sess


FIS = {}          # the FIS modules, once imported (the cross-checks below)


def fis_near(fav=None, wayfinder=False):
    """The FIS's near list for the plugin's database and fuel state (one fuel state on both sides)."""
    live = {"system": {"name": ST.cur_system, "pos": list(ST.cur_pos)}, "wayfinder": {"active": wayfinder}}
    orig_fs = FIS["model"]._fuel_state
    FIS["model"]._fuel_state = lambda _live: ST.fuel
    try:
        out = FIS["fuel"].fuel_safety(FIS["Database"](ST.db.path), live, [], fav)
    finally:
        FIS["model"]._fuel_state = orig_fs
    return out, [p["name"] for p in out["refuel"]["near"]]


def cross_own_favourite():
    """Final review I2, plugin vs FIS."""
    print("final review I2: the plugin and the FIS drop the own carrier's favourites entry")
    stale = {"commanders": {"F1": {"favourites": {}, "markets": {}, "online": {
        "OWN-01X": {"system": "Old Spot", "pos": [8.0, 0.0, 0.0], "ts": fx.iso(fx.NOW - 60 * 86400),
                    "access": "none", "services": ["refuel"]}}}}}
    for docked in (True, False):                    # with and without a Docked at the own carrier
        db, gw, sess = fresh(fx.docked_events())
        with open(refuelguard.FAV_FILE, "w", encoding="utf-8") as fh:
            json.dump(stale, fh)
        db.fid = "F1"
        db.set_carrier("Far Away", 1998, (150.0, 0.0, 0.0), "OWN-01X")
        ST.carrier = {"system": "Far Away", "coords": (150.0, 0.0, 0.0), "id64": 1998, "callsign": "OWN-01X"}
        if docked:
            db.keep_refuel_point(refuel.point_from_docked(
                fx._docked("OWN-01X", "FleetCarrier", "Old Spot", 1997, 3997, None, fx.NOW - 60 * 86400), None))
        ST.fuel = fx.panther_fs(75.0)
        refuelguard.refresh()
        mine = [(p["name"], p["dist"]) for p in refuelguard.STATE["near"]]
        out, _names = fis_near(stale)
        theirs = [(p["name"], p["dist"]) for p in out["refuel"]["near"]]
        want = [("Fixture Rock", 31.0)] + ([("OWN-01X", 150.0)] if docked else [])  # the own one only where it is now
        check(mine == theirs == want, "docked at it %s: plugin %s, FIS %s" % (docked, mine, theirs))
        os.remove(refuelguard.FAV_FILE)
        ST.carrier = None


def cross_wayfinder():
    """Final review I3, plugin vs FIS."""
    print("final review I3: WAYFINDER cuts the refuel reach to the NAV panel's 20 ly - plugin and FIS alike")
    from SHBOXSEARCH import wayfinder, wayfindermode  # noqa: E402
    near15 = fx._pair("Fixture N15", 1078, (15.0, 0.0, 0.0), fx.NOW - 86400,
                      fx._docked("Panel Port", "Coriolis", "Fixture N15", 1078, 3078, {"Large": 2}, fx.NOW - 86400))
    orig_wf = wayfindermode.active
    try:
        for on, want in ((False, ["Panel Port", "Fixture Rock"]), (True, ["Panel Port"])):
            wayfindermode.active = lambda on=on: on
            db, gw, sess = fresh(fx.docked_events() + near15)
            ST.fuel = fx.panther_fs(75.0)
            fuelguard.refresh()
            mine = [p["name"] for p in refuelguard.STATE["near"]]
            out, theirs = fis_near(wayfinder=on)
            check(mine == theirs == want, "WAYFINDER %s: plugin %s, FIS %s, want %s" % (on, mine, theirs, want))
            check(not on or out["reach_ly"] == wayfinder.PANEL_LY, "FIS reach %s" % out["reach_ly"])
        wayfindermode.active = lambda: True
        db, gw, sess = fresh(fx.docked_events(), online=True)      # the rock (31 ly) is beyond the panel
        ST.fuel = fx.panther_fs(75.0)
        fuelguard.refresh()
        body = sess.sent[0][3].get("json") if sess.sent else {}
        want_r = refuel.online_radius(wayfinder.PANEL_LY)
        check(len(sess.sent) == 1 and body.get("filters", {}).get("distance", {}).get("max") == str(int(want_r)),
              "nothing within 20 ly: one lookup with the cut radius %.0f ly (%s)" % (want_r, body.get("filters")))
    finally:
        wayfindermode.active = orig_wf


try:
    fs = fx.panther_fs(75.0)
    c40 = fs.cost_of(40.0)
    full = fs.full_jump_cost
    print("NS5: fuel curve of the fixture: %.2f t per 40 ly, %.2f t a full jump" % (c40, full))

    print("NS5: enough")
    fs, p = plan(128.0, route=fx.ROUTE[:3])
    arrive = round(128.0 - 3 * c40, 1)
    check(p is not None and p["ok"] and p["jumps"] == 3, "ok over 3 hops")
    check(p and p["arrive_t"] == arrive, "arrive %s t (%s)" % (p and p["arrive_t"], arrive))
    check(p and p["jumps_left_end"] == int((128.0 - 3 * c40) / full), "jumps left at the end")
    line = refuel.route_line(p)
    check(line and line[0].startswith("FUEL OK - arrive") and line[1] == "ok", "line: %r" % (line,))
    check(line and line[0] == "FUEL OK - arrive %.0f t (%d jumps left)" % (arrive, p["jumps_left_end"]),
          "the OK text")
    check(refuel.route_plan(fs, fx.ROUTE[:1], fx.HERE, [], "L", fx.NOW) is None, "one hop: None")
    check(refuel.route_plan(fx.panther_fs(0.0), fx.ROUTE, fx.HERE, [], "L", fx.NOW) is None, "no level: None")
    check(refuel.route_line(None) is None, "route_line(None) is None")

    print("NS5: the critical jump")
    k = next(i for i in range(1, 7) if 75.0 - i * c40 < 2 * full)
    fs, p = plan(75.0)
    check(not p["ok"] and p["critical"] == {"n": k, "name": "R%d" % k}, "critical %s (k = %d)" % (p["critical"], k))
    check(p["last_safe"]["n"] == k - 1 and p["last_safe"]["pos"] == list(fx.ROUTE[k - 2][1]),
          "last safe: %s" % p["last_safe"])
    check(p["arrive_t"] is None and p["jumps_left_end"] is None, "no arrival figures")

    print("NS5: a stop on the route")
    fs, p = plan(75.0, [rock()])
    s = p["stops"][0] if p["stops"] else {}
    check(s.get("n") == 1 and (s.get("point") or {}).get("name") == "Fixture Rock", "the rock at R1: %s" % s.get("n"))
    check(s.get("detour_ly") == 18.0, "detour 9 + 49 - 40 = %s" % s.get("detour_ly"))
    check(refuel.route_line(p) == ("REFUEL before jump 2: Fixture A +18 LY", "warn"), "%r" % (refuel.route_line(p),))
    check(p["back"] is None and not p["one_way"], "a stop: no back, not one-way")

    print("NS5: a stop here")
    fs, p = plan(75.0, [point("Near Port", "Fixture N", (0.0, 5.0, 0.0))])
    check(p["stops"] and p["stops"][0]["n"] == 0, "n = 0")
    check(refuel.route_line(p)[0].startswith("REFUEL before jump 1: Fixture N +"), "%r" % (refuel.route_line(p),))

    print("NS5: a station in a route system, with a drive model (review I1)")
    fs = fx.panther_fs(75.0)
    curve = fs.cost_of
    fs.cost_of = lambda d, m=None: None if d <= 0 else curve(d, m)      # as fsdmodel.Drive.fuel does
    on_r1 = point("On Route", "R1", fx.ROUTE[0][1])
    p = refuel.route_plan(fs, fx.ROUTE, fx.HERE, [on_r1], "L", fx.NOW)
    check(p is not None and refuel.route_line(p) == ("REFUEL before jump 2: R1 +0 LY", "warn"),
          "a stop at R1: %r" % (refuel.route_line(p),))
    twice = [fx.ROUTE[0], fx.ROUTE[0]] + fx.ROUTE[1:]
    p = refuel.route_plan(fs, twice, fx.HERE, [], "L", fx.NOW)
    check(p is not None and p["jumps"] == 7, "a hop of 0 ly does not lose the plan")

    print("NS5: neighbours within 20 ly of the route")
    fs, p = plan(75.0, [point("Side Port", "Fixture S", (40.0, 15.0, 0.0))])
    s = p["stops"][0] if p["stops"] else {}
    want = 15.0 + ((40.0 ** 2 + 15.0 ** 2) ** 0.5) - 40.0
    check(s.get("n") == 1 and abs(s.get("detour_ly", -1) - want) < 0.01, "15 ly off R1: detour %s (%.2f)"
          % (s.get("detour_ly"), want))
    fs, p = plan(75.0, [point("Off Port", "Fixture O", (40.0, 25.0, 0.0))])
    check(not p["stops"], "25 ly off: no stop")

    print("NS5: a point after the critical jump is no stop")
    fs, p = plan(75.0, [point("Late Port", "Fixture L", fx.ROUTE[4][1])])
    check(k <= 5 and not p["stops"], "at R5 (k = %d): no stop" % k)

    print("NS5: a stale carrier is no stop")
    carrier = refuel.point_from_docked(fx.CARRIER, (40.0, 5.0, 0.0))
    fs, p = plan(75.0, [carrier])
    check(not p["stops"] and p["back"] is None, "the carrier seen 10 days ago next to R1: no stop")
    fs, p = plan(75.0, [refuel.point_from_docked(fx.OUTPOST, (40.0, 5.0, 0.0))])
    check(not p["stops"], "an outpost (M) is no stop for the Panther")

    print("NS5: not one-way while a station is in reach behind us")
    behind = refuel.point_from_docked(fx.BEHIND, fx.BEHIND_POS)
    fs, p = plan(75.0, [behind])
    check(not p["stops"] and p["back"] and p["back"]["name"] == "Fixture Behind", "back: the station behind")
    check(p["one_way"] is False, "not one-way")
    check(refuel.route_line(p) == ("REFUEL FIRST: Fixture D 35 LY", "warn"), "%r" % (refuel.route_line(p),))
    fs, p = plan(75.0, [behind, rock()])
    check(p["stops"] and p["back"] is None, "with the rock: the stop wins, back None")

    print("NS5: one-way")
    fs, p = plan(75.0)
    check(p["one_way"] and p["rats"] and p["alt"] is None, "no points: one-way, rats")
    check(refuel.route_line(p) == ("ONE-WAY: fuel ends at jump %d" % k, "alert"), "%r" % (refuel.route_line(p),))
    far = point("Far Port", "Fixture Far", (0.0, 300.0, 0.0))
    fs, p = plan(75.0, [far])
    check(p["one_way"] and not p["rats"] and (p["alt"] or {}).get("name") == "Far Port", "300 ly away: alt, no rats")

    print("NS5: the stops are sorted by detour, at most 3")
    pts = [point("P%d" % i, "Fixture P%d" % i, (40.0 * (i % 4), 2.0 + i, 0.0)) for i in range(6)]
    fs, p = plan(75.0, pts)
    dets = [s["detour_ly"] for s in p["stops"]]
    check(len(dets) == 3 and dets == sorted(dets), "3 stops by detour: %s" % dets)

    print("NS6 review M4: a carrier once, by its callsign in any case")
    a = {"market_id": 7001, "name": "Q1Q-11Q", "kind": "carrier", "source": "journal"}
    b = {"market_id": None, "name": "q1q-11q", "kind": "carrier", "source": "Spansh"}
    st_a = {"market_id": None, "id64": 5, "name": "Same Name", "kind": "station"}
    st_b = {"market_id": None, "id64": 6, "name": "Same Name", "kind": "station"}
    got = refuel.unique_points([a, b, st_a, st_b])
    check([p["source"] for p in got if p["kind"] == "carrier"] == ["journal"] and len(got) == 3,
          "one carrier (the first), two stations of the same name in two systems: %s" % got)
    srcs = []
    for path in ("refuelguard.py", os.path.join("FIS", "fis", "fuelsafety.py")):
        with open(os.path.join(os.path.dirname(HERE_DIR), path), encoding="utf-8") as fh:
            srcs.append(fh.read())
    check(all("def _unique" not in t and "unique_points(" in t for t in srcs),
          "final review M11: the plugin and the FIS use refuel.unique_points, no copy of their own")

    print("NS5: every line fits 44 characters; only the system name is cut")
    long_rock = dict(rock(), system=fx.LONG)
    fs, p = plan(75.0, [long_rock])
    text = refuel.route_line(p)[0]
    check(len(text) <= 44 and text.endswith(" +18 LY") and text.startswith("REFUEL before jump 2: Fixture Thirty"),
          "%r (%d)" % (text, len(text)))
    fs, p = plan(75.0, [dict(behind, system=fx.LONG)])
    text = refuel.route_line(p)[0]
    check(len(text) <= 44 and text.endswith(" 35 LY") and text.startswith("REFUEL FIRST: Fixture Thirty"),
          "%r (%d)" % (text, len(text)))
    for lv, route in ((128.0, fx.ROUTE[:3]), (75.0, fx.ROUTE), (1.0, fx.ROUTE)):
        fs, p = plan(lv, route=route)
        text = refuel.route_line(p)[0]
        check(len(text) <= 44, "%r (%d)" % (text, len(text)))

    print("NS5: box_rows and local_rows")
    db, gw, sess = fresh(fx.docked_events())
    rows = refuel.box_rows(db.cx, (20.0, -1.0, -1.0), (40.0, 1.0, 1.0))
    check([r["name"] for r in rows] == ["Fixture Rock"], "box x 20..40: the rock (%s)" % [r["name"] for r in rows])
    check(sorted(r["name"] for r in refuel.local_rows(db.cx, fx.HERE, 15.0)) == ["Fixture Post", "X1X-11X"],
          "local_rows is a cube")
    check(refuel.box_rows(db.cx, None, (1, 1, 1)) == [], "a bad box: []")

    print("NS5: refresh_route finds the rock in the database (offline)")
    db, gw, sess = fresh(fx.docked_events())
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.refresh_route()
    p = refuelguard.STATE["plan"] or {}
    check(p.get("stops") and p["stops"][0]["point"]["name"] == "Fixture Rock", "stop: the rock")
    check(sum("fuel | route of 6 jumps: REFUEL before jump 2: Fixture A +18 LY" in m for m in LOG) == 1,
          "one log line: %s" % LOG[-1:])
    check(any("Fixture Rock in Fixture A" in m and "L pad" in m for m in LOG), "the log names station and pad")
    refuelguard.refresh_route()
    check(sum("fuel | route of" in m for m in LOG) == 1, "the same verdict again: no second line")
    check(len(sess.sent) == 0, "nothing asked")

    print("final review M13: a new verdict of the same level is logged and put again")
    for e in fx.behind_events():
        db.ingest_journal_event(e)
    with db.cx:
        db.cx.execute("DELETE FROM refuel_points WHERE name = 'Fixture Rock'")
    again = refuelguard.refresh_route()
    check(again is True and sum("fuel | route of 6 jumps: REFUEL FIRST: Fixture D 35 LY" in m for m in LOG) == 1,
          "REFUEL before jump -> REFUEL FIRST (both warn): logged, the ROUTE item put again (%s, %s)"
          % (again, LOG[-1:]))
    check(refuelguard.refresh_route() is False and sum("fuel | route of" in m for m in LOG) == 2,
          "the same text again: nothing")

    print("NS5: the box query reaches beyond the safe range (short hops)")
    short = [("Q%d" % i, (20.0 * i, 0.0, 0.0)) for i in range(1, 41)]
    far_ev = fx._pair("Fixture Box", 1077, (300.0, 10.0, 0.0), fx.NOW - 86400,
                      fx._docked("Box Port", "Coriolis", "Fixture Box", 1077, 3077, {"Large": 2}, fx.NOW - 86400))
    db, gw, sess = fresh(far_ev)
    ST.navroute = navroute(short)
    ST.fuel = fx.panther_fs(75.0)
    reach = refuelguard.fuelsafe.safe_range(ST.fuel)
    refuelguard.refresh_route()
    p = refuelguard.STATE["plan"] or {}
    check(reach < 290.0 and p.get("stops") and p["stops"][0]["point"]["name"] == "Box Port",
          "300 ly out, safe range %.0f ly: the stop from the box query" % reach)

    print("NS5: the online check, once per route, at the last safe point")
    row = {"name": "Route Port", "system_name": "Fixture RP", "system_x": 120.0, "system_y": 10.0,
           "system_z": 0.0, "type": "Orbis Starport", "large_pads": 3, "services": [{"name": "Refuel"}],
           "updated_at": fx.iso(fx.NOW - 2 * 3600) + "+00:00"}
    db, gw, sess = fresh(script=[Resp(200, {"results": [row]})], online=True)
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.refresh_route()
    safe = (refuel.route_plan(ST.fuel, fx.ROUTE, fx.HERE, [], "L", fx.NOW) or {}).get("last_safe") or {}
    refuelguard.refresh_route()
    check(len(sess.sent) == 1, "two checks, one request (%d)" % len(sess.sent))
    body = sess.sent[0][3].get("json") if sess.sent else {}
    radius = refuel.online_radius(2 * ST.fuel.full_jump)
    check(body == refuel.online_body(safe.get("pos"), radius), "centred on %s, %.0f ly" % (safe.get("pos"), radius))
    p = refuelguard.STATE["plan"] or {}
    check(p.get("stops") and p["stops"][0]["point"]["name"] == "Route Port", "the online station is the stop")
    # NS6 review M2: the age of the answer (asked now), not of the station's data (2 h)
    check(any("Spansh 0 h ago" in m for m in LOG if "fuel | route of" in m), "the log gives its age: %s" % LOG[-1:])
    check(refuelguard.STATE["online"] is None, "the fuel phase's online state is left alone")
    db.cx.execute("DELETE FROM refuel_online")
    refuelguard.refresh_route()
    check(len(sess.sent) == 1, "the same route without the cache: still one request (%d)" % len(sess.sent))
    db.cx.execute("DELETE FROM refuel_online")
    refuelguard._now = lambda: fx.NOW + refuel.CACHE_S
    try:
        refuelguard.refresh_route()
    finally:
        refuelguard._now = lambda: fx.NOW
    check(len(sess.sent) == 2, "final review D2: the same route 24 h later: asked again (%d)" % len(sess.sent))
    db.cx.execute("DELETE FROM refuel_online")         # that answer is "from the future" for the clock below
    ST.navroute = navroute(fx.ROUTE[:5])
    refuelguard.refresh_route()
    check(len(sess.sent) == 3, "another route: one more request (%d)" % len(sess.sent))
    db, gw, sess = fresh(online=True)
    ST.fuel = fx.panther_fs(75.0)
    gw.offline = True
    refuelguard.refresh_route()
    check(len(sess.sent) == 0 and (refuelguard.STATE["plan"] or {}).get("one_way"), "offline: nothing asked")

    print("NS5: the one-way log line names the best alternative or the Fuel Rats (review M5)")
    db, gw, sess = fresh()
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.refresh_route()
    check(sum(m == "fuel | route of 6 jumps: ONE-WAY: fuel ends at jump %d - Fuel Rats" % k for m in LOG) == 1,
          "nothing known: Fuel Rats %s" % LOG[-1:])
    far_row = dict(row, name="Far Port", system_name="Fixture Far", system_x=0.0, system_y=300.0)
    db, gw, sess = fresh()
    db.keep_refuel_online("0:6:0", fx.NOW - 3600, (0.0, 300.0, 0.0), 100.0,
                          refuel.parse_online({"results": [far_row]}, fx.NOW - 3600))
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.refresh_route()
    check(any(m.startswith("fuel | route of 6 jumps: ONE-WAY: fuel ends at jump %d - best alternative: Far Port "
                           "in Fixture Far 300 ly (L pad, Spansh 1 h ago)" % k) for m in LOG),   # the answer's age
          "a stored answer 300 ly away: the best alternative %s" % LOG[-1:])

    print("NS5: a failed route lookup falls back to the stored answers (review M4)")
    db, gw, sess = fresh(script=[Resp(400, {"error": "bad"})], online=True)
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.STATE["online"] = {"cell": "0:0:0", "ts": fx.NOW, "radius": 250.0, "cached": True, "fit": True}
    stored, orig_stored = [], refuelguard._stored
    refuelguard._stored = lambda now: stored.append(now) or ([], None)
    try:
        refuelguard.refresh_route()
    finally:
        refuelguard._stored = orig_stored
    check(len(sess.sent) == 1 and stored == [fx.NOW], "HTTP 400: asked once, then the stored answers (%s)" % stored)
    check(refuelguard.STATE["online"]["fit"] is True, "the fuel phase's online state is kept")

    print("final review M5: the route lookup never blanks the fuel phase's online state, not even during the call")
    db, gw, sess = fresh(online=True)
    ST.fuel = fx.panther_fs(75.0)
    phase = {"cell": "0:0:0", "ts": fx.NOW, "radius": 250.0, "cached": True, "fit": False}
    refuelguard.STATE.update(online=phase, pos=ST.cur_pos)
    seen, orig_request = [], sess.request

    def watching(method, url, **kw):
        seen.append(refuelguard.no_fit_text(fx.NOW))           # what the panel (main thread) reads meanwhile
        return orig_request(method, url, **kw)
    sess.request = watching
    refuelguard.refresh_route()
    check(len(sess.sent) == 1 and seen == ["no fitting station in the online answer (Spansh, 0 h ago)"],
          "during the route lookup the panel still has its no-fit line: %s" % seen)
    check(refuelguard.STATE["online"] is phase, "after it: the same phase state")
    got = refuelguard._maybe_ask(fx.HERE, 250.0, "route:none")
    check(isinstance(got, tuple) and len(got) == 2 and isinstance(got[0], list),
          "_maybe_ask returns (points, status) - it signals nothing through STATE: %r" % (got,))

    print("NS5: refresh_route reads the plotted route once (review M3)")
    src = inspect.getsource(refuelguard.refresh_route)
    check(src.count("ST.navroute") == 1 and "_route_rest(nav)" in src and "route_key(nav)" in src,
          "one read of ST.navroute")

    print("NS5: the cockpit line - route plan without a scoop, scoop plan with one")
    db, gw, sess = fresh(fx.docked_events())
    ST.fuel = fx.panther_fs(75.0)
    refuelguard.refresh_route()
    want = refuel.route_line(refuelguard.STATE["plan"])
    check(want is not None and cockpit._route_fuel_line() == want, "no scoop: %r" % (cockpit._route_fuel_line(),))
    ST.navroute = navroute(fx.ROUTE[:4])
    ns1 = scoop_line(cockpit._scoop_plan())
    check(ns1 is not None and cockpit._route_fuel_line() == ns1,
          "another route plotted, not planned yet: the NS1 line (%r)" % (ns1,))
    ST.navroute = navroute()
    ST.fuel.scoop = True
    check(cockpit._route_fuel_line() == scoop_line(cockpit._scoop_plan()), "with a scoop: the scoop plan")
    ST.fuel.scoop = False
    asked = []
    orig = fuelguard.request
    fuelguard.request = lambda: asked.append(1)
    try:
        del LOG[:]
        cockpit._note_navroute([{"StarSystem": n, "StarClass": "K", "StarPos": list(p)}
                                for n, _c, p in navroute()])
    finally:
        fuelguard.request = orig
    check(asked == [1] and not LOG, "no scoop: _note_navroute starts the worker, logs nothing (%s)" % LOG)
    with open(os.path.join(os.path.dirname(HERE_DIR), "cockpitinfo.py"), encoding="utf-8") as fh:
        src = fh.read()
    check(src.count("cockpit._route_fuel_line()") >= 2 and "_scoop_plan" not in src, "cockpitinfo uses the helper")

    print("NS5: the overlay ROUTE item gets the route plan from the worker (review I2)")

    def route_item():
        return [t for t, _c in cockpitinfo.BOARD.lines(time.time(), ["route"])]
    db, gw, sess = fresh(fx.docked_events())
    ST.fuel = fx.panther_fs(75.0)
    cockpitinfo.BOARD.drop("route")
    cockpitinfo._on_navroute({})
    ns1 = scoop_line(cockpit._scoop_plan())
    check(ns1 is not None and ns1[0][:44] in route_item(), "a fresh route, not planned yet: the NS1 line %s" % route_item())
    fuelguard.refresh()
    want = refuel.route_line(refuelguard.STATE["plan"])
    check(want is not None and want[0] in route_item() and ns1[0][:44] not in route_item(),
          "after the worker: the route plan %s" % route_item())
    cockpitinfo.BOARD.drop("route")
    fuelguard.refresh()
    check(route_item() == [], "the same route and verdict again: the item is not put again")

    print("NS5: the fuel worker plans the route without a scoop")
    db, gw, sess = fresh(fx.docked_events())
    ST.fuel = fx.panther_fs(75.0)
    fuelguard.refresh()
    check(refuelguard.STATE["plan"] is not None and refuelguard.STATE["route"] == refuelguard.route_key(ST.navroute),
          "fuelguard.refresh -> refresh_route")
    ST.fuel.scoop = True
    refuelguard.refresh_route()
    check(refuelguard.STATE["plan"] is None, "with a scoop: no route plan")

    print("NS6 review I1: the FIS and the plugin name the same route stop (local first)")
    sys.path.insert(0, os.path.join(os.path.dirname(HERE_DIR), "FIS"))
    from fis.config import Config  # noqa: E402
    from fis import fuelsafety as fis_fuel  # noqa: E402
    from fis.data import Database  # noqa: E402
    cfg = Config()
    cfg.plugin_dir = os.path.dirname(HERE_DIR)
    cfg.use_plugin_path()
    from fis import model as fis_model  # noqa: E402
    keep_path = list(sys.path)                # tests/biosig.py must not shadow the plugin's biosig
    sys.path[:] = [d for d in sys.path if os.path.abspath(d or ".") != HERE_DIR]
    try:
        fis_model.plugin()
    finally:
        sys.path[:] = keep_path
    fis_fuel._now = lambda: float(fx.NOW)
    beside = dict(fx.spansh_rows()[0], name="Beside Port", system_name="Fixture R1S", system_x=40.0,
                  system_y=0.0, system_z=3.0)            # 3 ly off R1: a smaller detour than the rock's 18 ly
    for events, want in ((fx.docked_events(), "Fixture Rock"), ((), "Beside Port"),
                         (fx.behind_events(), "Beside Port")):        # only a station behind us: no stop
        db, gw, sess = fresh(events)
        db.keep_refuel_online("0:0:0", fx.NOW - 3600, (0.0, 0.0, 0.0), 100.0,
                              refuel.parse_online({"results": [beside]}, fx.NOW - 3600))
        ST.fuel = fx.panther_fs(75.0)
        refuelguard.refresh_route()
        mine = [s["point"]["name"] for s in (refuelguard.STATE["plan"] or {}).get("stops") or []]
        fis = fis_fuel.route_refuel(Database(db.path), ST.fuel, list(fx.HERE), fx.ROUTE, 1, [], None) or {}
        theirs = [s["point"]["name"] for s in fis.get("stops") or []]
        check(mine[:1] == theirs[:1] == [want], "local %s: plugin %s, FIS %s, want %s"
              % (events[-1]["StationName"] if events else "none", mine[:1], theirs[:1], want))
        check(len(sess.sent) == 0, "offline: nothing asked")

    FIS.update(fuel=fis_fuel, model=fis_model, Database=Database)
    cross_own_favourite()
    cross_wayfinder()

    print("NS6 review M3: no route plan while the current system is not on the plotted route")
    db, gw, sess = fresh(fx.docked_events())
    ST.fuel = fx.panther_fs(75.0)
    ST.cur_system = "Fixture Elsewhere"
    refuelguard.refresh_route()
    check(refuelguard.STATE["plan"] is None, "off the route: no plan")
    ST.cur_system = "Fixture Here"
    refuelguard.refresh_route()
    check(refuelguard.STATE["plan"] is not None, "back on it: a plan")
finally:
    try:
        ST.db.cx.close()
    except Exception:
        pass
    ST.db = None
    shutil.rmtree(TMP, ignore_errors=True)

print("refuel route: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
