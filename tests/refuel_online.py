# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS4 (5.4.0): the one automatic online lookup - a ship without a fuel scoop
that knows no refuel point in reach asks Spansh once per warning phase,
over its own netgate service "spansh_fuel" (own cap of 50 a day, Spansh's
pace), never offline, never with the switch off, and from a 24 h cell
cache. No network: the gateway gets a fake session and a fake clock.

    python tests/refuel_online.py      (from the plugin folder)
"""
import logging
import os
import re
import shutil
import sys
import tempfile

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import fuelguard, netgate, panel, planning, refuel, refuelguard, taskstrip, uithread  # noqa: E402
from SHBOXSEARCH.state import CFG, ST  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
import fixture_1012 as fx  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


class Resp:
    def __init__(self, status=200, body=None, bad_json=False):
        self.status_code = status
        self.headers = {}
        self._body = body
        self._bad = bad_json

    def json(self):
        if self._bad:
            raise ValueError("not JSON")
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
    return gw, sess, clock


TMP = tempfile.mkdtemp(prefix="shbox-refuel-online-")
SETTINGS = {}
plugin_pkg.use_settings(SETTINGS)
uithread._ui = lambda *a, **k: None          # no Tk
taskstrip.request = lambda: None             # the task flow is not built here
refuelguard.FAV_FILE = os.path.join(TMP, "favourites.json")    # missing: no favourites
NOW = [fx.NOW]
refuelguard._now = lambda: NOW[0]
ST.carrier = None
LOG = []


class _Keep(logging.Handler):
    def emit(self, record):
        LOG.append(record.getMessage())


refuelguard.logger.addHandler(_Keep())
refuelguard.logger.setLevel(logging.DEBUG)
_N = [0]


def fresh(script=(), events=()):
    """A new temp database, gateway, gate and settings; the Panther at HERE."""
    _N[0] += 1
    if ST.db is not None:
        ST.db.cx.close()
    db = SystemDB(os.path.join(TMP, "t%d.sqlite" % _N[0]))
    for e in events:
        db.ingest_journal_event(e)
    gw, sess, clock = gateway(script)
    ST.db, ST.net, ST.cur_pos = db, gw, fx.HERE
    refuelguard.GATE = refuel.AskGate()
    SETTINGS.clear()
    NOW[0] = fx.NOW
    del LOG[:]
    return db, gw, sess


def at(level, pos=fx.HERE):
    """The Panther with `level` t at `pos`; one fuel check (the fuel worker)."""
    ST.fuel = fx.panther_fs(level)
    ST.cur_pos = pos
    fuelguard.refresh()
    return ST.fuel.jumps_left


def docs_both_triggers(root, readme, sec1, flat):
    """Final review I4/M10: the docs name both triggers and say what the switch hides."""
    print("final review I4/M10: the docs name both triggers and say what the switch hides")
    with open(os.path.join(root, "prefs.py"), encoding="utf-8") as fh:
        prefs = " ".join(fh.read().split()).replace('" "', "")      # joined string literals
    with open(os.path.join(root, "FIS", "README.md"), encoding="utf-8") as fh:
        fisreadme = " ".join(fh.read().split())
    flat1 = " ".join(sec1.split())
    for where, text in (("CONTRIBUTING section 1", flat1), ("README", flat)):
        check("once per low-fuel phase" in text and "once per plotted route" in text and "whatever the fuel" in text,
              "%s: the low-fuel and the plotted-route trigger" % where)
    check("runs low or its plotted route is one-way" in prefs, "prefs: the setting's label names both triggers")
    check("neither the plugin nor the FIS shows an online answer" in flat1 and "the FIS cannot see the switch" not in flat1,
          "CONTRIBUTING: off, the switch hides online answers in the plugin and in the FIS (audit C-02, 5.4)")
    check("the time of the last `Docked` for a journal station" in fisreadme, "FIS/README: age_s of a journal station")
    check("the nearest of the points loaded for the plan" in fisreadme, "FIS/README: alt is the nearest loaded point")
    table = dict(re.findall(r"^\| `(\w+\.py)` \| (\d+) \|", readme, re.M))
    for mod in ("refuel.py", "refuelguard.py", "fuelguard.py", "fuelsafe.py", "netgate.py", "sysdb.py", "prefs.py",
                "cockpit.py", "cockpitinfo.py", "panel.py", "state.py", "taskstrip.py", "planning.py", "deepspace.py",
                "systasks.py"):                       # every plugin module the NS work touched (5.4)
        with open(os.path.join(root, mod), encoding="utf-8") as fh:
            n = len(fh.read().splitlines())
        check(table.get(mod) == str(n), "README module table: %s %s lines (file %d)" % (mod, table.get(mod), n))


try:
    print("NS4: the request body is the working H2 body minus the type filter")
    body = refuel.online_body(fx.HERE, 250.0)
    check(sorted(body) == ["filters", "page", "reference_coords", "size", "sort"], "keys: %s" % sorted(body))
    check(body["filters"] == {"distance": {"min": "0", "max": "250"}}, "filters: %s" % body["filters"])
    check(body["size"] == 50 == refuel.ONLINE_SIZE and body["page"] == 0, "size 50, page 0")
    check(body["sort"] == [{"distance": {"direction": "asc"}}], "nearest first")
    check(body["reference_coords"] == {"x": 0.0, "y": 0.0, "z": 0.0}, "reference_coords")
    with open(os.path.join(os.path.dirname(HERE_DIR), "FIS", "fis", "online.py"), encoding="utf-8") as fh:
        h2 = fh.read()
    check('"sort": [{"distance": {"direction": "asc"}}]' in h2 and '"reference_coords"' in h2
          and refuel.SPANSH_STATIONS in h2, "the same endpoint and keys as the FIS's working request")

    print("NS4: the answer degrades, never raises")
    rows = [
        {"name": "L Port", "system_name": "S1", "system_x": 1, "system_y": 0, "system_z": 0, "type": "Coriolis Starport",
         "large_pads": 2, "services": [{"name": "Refuel"}]},
        {"name": "Post", "system_name": "S2", "system_x": 2, "system_y": 0, "system_z": 0, "type": "Outpost",
         "services": [{"name": "Refuel"}]},
        {"name": "A1A-11A", "system_name": "S3", "system_x": 3, "system_y": 0, "system_z": 0,
         "type": "Drake-Class Carrier", "carrier_docking_access": "all", "services": [{"name": "Refuel"}],
         "updated_at": fx.iso(fx.NOW - 3600) + "+00:00"},
        {"name": "B2B-22B", "system_name": "S4", "system_x": 4, "system_y": 0, "system_z": 0,
         "type": "Drake-Class Carrier", "carrier_docking_access": "squadron", "services": [{"name": "Refuel"}]},
        {"name": "Odd", "system_name": "S5", "system_x": 5, "system_y": 0, "system_z": 0, "type": "Mystery",
         "services": [{"name": "Refuel"}]},
        {"name": "No Services", "system_name": "S6", "system_x": 6, "system_y": 0, "system_z": 0, "type": "Orbis"},
        {"name": "Nowhere", "system_name": "S7", "type": "Orbis", "large_pads": 1, "services": [{"name": "Refuel"}]},
        "not a row",
    ]
    pts = {p["name"]: p for p in refuel.parse_online({"results": rows}, fx.NOW)}
    check(sorted(pts) == ["A1A-11A", "B2B-22B", "L Port", "No Services", "Odd", "Post"],
          "rows without coordinates are dropped: %s" % sorted(pts))
    check(pts["L Port"]["pad"] == "L" and pts["L Port"]["source"] == "Spansh" and pts["L Port"]["refuel"],
          "large_pads 2: L, source Spansh, refuel")
    check(pts["Post"]["pad"] == "M", "an outpost without counts: M")
    check(pts["A1A-11A"]["kind"] == "carrier" and pts["A1A-11A"]["ts"] == fx.NOW - 3600
          and refuel.usable(pts["A1A-11A"], "L", fx.NOW), "a carrier open to all is usable (ts from updated_at)")
    check(pts["B2B-22B"]["access"] == "squadron" and not refuel.usable(pts["B2B-22B"], "S", fx.NOW),
          "a squadron carrier is not usable")
    check(pts["Odd"]["pad"] is None and not refuel.usable(pts["Odd"], "S", fx.NOW),
          "an unknown type without counts: pad None, never usable")
    check(pts["No Services"]["refuel"] is False, "no services: refuel False")
    check(pts["L Port"]["ts"] == fx.NOW, "no updated_at: ts is now")
    check(refuel.parse_online("x", fx.NOW) == [] and refuel.parse_online({}, fx.NOW) == []
          and refuel.parse_online({"results": None}, fx.NOW) == [] and refuel.parse_online(None, fx.NOW) == [],
          "no results list: []")

    print("NS4: radius and cell")
    check(refuel.online_radius(220) == 250 and refuel.online_radius(10) == 50 and refuel.online_radius(900) == 500,
          "220 -> 250, 10 -> 50, 900 -> 500")
    check(refuel.cell((49.9, 0, -0.1)) == "0:0:-1", "cell: %s" % refuel.cell((49.9, 0, -0.1)))
    check(refuel.online_points([(fx.NOW - 86400, "[{}]"), (fx.NOW - 10, "[{\"name\": \"a\"}]"), (fx.NOW, "x")],
                               fx.NOW) == [{"name": "a", "checked": fx.NOW - 10}],
          "online_points: fresh rows only, each with checked")

    print("NS4: once per phase - 5, 4, 3, 2 jumps in one cell ask once")
    db, gw, sess = fresh([Resp(200, {"results": fx.spansh_rows()})])
    left = [at(lv) for lv in (75.0, 60.0, 45.0, 30.0)]
    check(left == [5, 4, 3, 2], "jumps left: %s" % left)
    check(len(sess.sent) == 1, "one request: %d" % len(sess.sent))
    t, method, url, kw = sess.sent[0]
    check(method == "POST" and url == refuel.SPANSH_STATIONS and kw.get("timeout") == 20
          and kw.get("json") == refuel.online_body(fx.HERE, 250.0), "the request: %s %s %s" % (method, url, kw))
    best = refuelguard.best() or {}
    check(best.get("name") == "Spansh Port" and best.get("source") == "Spansh", "best: %s" % best.get("name"))
    check(refuelguard.STATE["online"] and refuelguard.STATE["online"]["fit"] is True, "online fit")
    # NS6 review M2: a station shows the age of the answer (asked now), not of its data (3 h)
    check(any("Spansh 0 h ago" in m for m in LOG), "the log gives the answer's age: %s" % LOG[-1:])
    check(fuelguard.stop_target() is not None and fuelguard.stop_target().name == "Fixture G",
          "the fuel stop at 2 jumps is the online point")
    check(db.refuel_online_get("0:0:0") is not None, "the answer is kept for its cell")
    at(30.0, (60.0, 0.0, 0.0))
    check(len(sess.sent) == 1, "another cell in the same phase: no request (%d)" % len(sess.sent))
    best = refuelguard.best() or {}
    check(best.get("name") == "S4S-44S" and best.get("source") == "Spansh" and best.get("checked") == fx.NOW,
          "and an online stop stays - the stored answer's nearest from here (20 ly): %s" % best.get("name"))
    check((refuelguard.STATE["online"] or {}).get("ts") == fx.NOW, "online state from the row used")
    check(at(101.4) == 7, "refuelled: 7 jumps")
    at(75.0)
    check(len(sess.sent) == 1, "back to 5 in the first cell: from the cache (%d)" % len(sess.sent))
    NOW[0] = fx.NOW + 86401
    at(101.4)
    at(75.0)
    check(len(sess.sent) == 2, "a day later, a new phase: one more request (%d)" % len(sess.sent))
    check(db.external_calls_since(fx.NOW // 86400 * 86400, "spansh_fuel") == 2,
          "call log: spansh_fuel 2 (%d)" % db.external_calls_since(fx.NOW // 86400 * 86400, "spansh_fuel"))
    check(gw.calls.get("spansh", 0) == 0, "nothing counted on Spansh's own cap")

    print("NS4: the online stop survives the cell changes of one phase (review)")
    far = [{"name": "Far Port", "system_name": "Far", "system_x": 130.0, "system_y": 0.0, "system_z": 0.0,
            "type": "Orbis Starport", "large_pads": 3, "services": [{"name": "Refuel"}]}]
    db, gw, sess = fresh([Resp(200, {"results": far})])
    seen = []
    for level, x in ((75.0, 0.0), (60.0, 44.0), (45.0, 88.0), (30.0, 110.0)):
        at(level, (x, 0.0, 0.0))
        seen.append(((refuelguard.best() or {}).get("name"), refuel.cell((x, 0.0, 0.0))))
    check(all(n == "Far Port" for n, _c in seen), "best at x = 0, 44, 88, 110: %s" % seen)
    t = fuelguard.stop_target()
    check(t is not None and t.name == "Far" and abs(t.dist_origin - 20.0) < 0.01,
          "the fuel stop at 2 jumps: %r" % ((t.name, t.dist_origin) if t else None,))
    check(len(sess.sent) == 1, "one request in all (%d)" % len(sess.sent))
    rows = db.refuel_online_fresh(fx.NOW)
    check(len(rows) == 1 and rows[0][0] == fx.NOW and db.refuel_online_fresh(fx.NOW + 86400) == [],
          "refuel_online_fresh: fresh rows only")

    print("NS4: the cache keeps at most 64 cells")
    for i in range(70):
        db.keep_refuel_online("%d:9:9" % i, fx.NOW + i, (0.0, 0.0, 0.0), 50.0, [])
    n = db.cx.execute("SELECT COUNT(*) FROM refuel_online").fetchone()[0]
    check(n == refuel.CACHE_CELLS, "%d cells kept" % n)
    check(db.refuel_online_get("0:9:9") is None and db.refuel_online_get("69:9:9") is not None, "the oldest go")
    check(len(db.refuel_online_fresh(fx.NOW)) <= refuel.CACHE_CELLS, "refuel_online_fresh: at most 64 rows")

    print("NS4: local first - a known station in reach, nothing asked")
    db, gw, sess = fresh(events=fx.docked_events())
    at(75.0)
    check(len(sess.sent) == 0 and (refuelguard.best() or {}).get("name") == "Fixture Rock",
          "0 requests, the rock (%d)" % len(sess.sent))
    check(refuelguard.STATE["online"] is None, "no online state")

    print("NS4: an answer without a fitting station says so")
    outposts = [r for r in fx.spansh_rows() if r["type"] == "Outpost"]
    db, gw, sess = fresh([Resp(200, {"results": outposts})])
    at(75.0)
    check(len(sess.sent) == 1 and refuelguard.best() is None, "asked, nothing usable")
    check(refuelguard.STATE["online"] is not None and refuelguard.STATE["online"]["fit"] is False, "fit False")
    check(any("no fitting station in the online answer (Spansh, 0 h ago)" in m for m in LOG), "log: %s" % LOG[-1:])
    text = refuelguard.no_fit_text(fx.NOW)
    check(text == "no fitting station in the online answer (Spansh, 0 h ago)", "no_fit_text: %r" % text)
    text = panel._fuel_text()
    check("no fuel scoop | no fitting station in the online answer (Spansh, " in text, "panel: %r" % text)

    print("NS4: offline and the switch")
    db, gw, sess = fresh([Resp(200, {"results": fx.spansh_rows()})])
    gw.offline = True
    at(75.0)
    check(len(sess.sent) == 0, "offline: 0 requests")
    db, gw, sess = fresh([Resp(200, {"results": fx.spansh_rows()})])
    SETTINGS[CFG["refuel_online"]] = False
    at(75.0)
    check(len(sess.sent) == 0, "switch off: 0 requests")
    check(CFG["refuel_online"].endswith("_refuel_online"), "setting key %s" % CFG["refuel_online"])
    ST.fuel = fx.panther_fs(75.0)
    ST.fuel.scoop = True
    SETTINGS.clear()
    check(refuelguard._maybe_ask(fx.HERE, 250.0, "low") == ([], None) and len(sess.sent) == 0, "with a scoop: never")
    # M8 (review): offline still shows a fresh stored answer (it sends nothing); the switch off hides it
    db, gw, sess = fresh()
    db.keep_refuel_online("0:0:0", fx.NOW - 3600, fx.HERE, 250.0, refuel.parse_online(
        {"results": fx.spansh_rows()}, fx.NOW - 3600))
    gw.offline = True
    at(75.0)
    check(len(sess.sent) == 0 and (refuelguard.best() or {}).get("name") == "Spansh Port",
          "offline: the stored answer is shown, nothing sent (%s)" % (refuelguard.best() or {}).get("name"))
    at(30.0, (60.0, 0.0, 0.0))
    check(len(sess.sent) == 0 and (refuelguard.best() or {}).get("source") == "Spansh",
          "offline in another cell: the stored answers too")
    gw.offline = False
    SETTINGS[CFG["refuel_online"]] = False
    at(75.0)
    check(len(sess.sent) == 0 and refuelguard.best() is None and refuelguard.STATE["online"] is None,
          "switch off: no online answer at all")
    SETTINGS.clear()

    print("NS4: AskGate.take checks and marks at once (review M2)")
    g = refuel.AskGate()
    g.phase("ship", 5)
    check(g.take("low") is True and g.take("low") is False, "take: once")
    g.phase("ship", 7)
    g.phase("ship", 5)
    check(g.take("low") is True, "a new phase: once more")
    print("final review D2: a route's key expires after refuel.CACHE_S, the phase's never does")
    g = refuel.AskGate()
    check(g.take("route:x", 1000.0) is True and g.take("route:x", 1000.0 + refuel.CACHE_S - 1) is False,
          "the same route within 24 h: not again")
    check(g.take("route:x", 1000.0 + refuel.CACHE_S) is True and g.take("route:x", 1000.0 + refuel.CACHE_S) is False,
          "24 h later: once more")
    g.phase("ship", 5)
    check(g.take("low", 0.0) is True and g.take("low", 10 * refuel.CACHE_S) is False, "low: only a new phase opens it")
    g, got = refuel.AskGate(), []
    gate = __import__("threading").Barrier(8)

    def racer():
        gate.wait()
        got.append(g.take("route:x"))
    threads = [__import__("threading").Thread(target=racer) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    check(got.count(True) == 1, "8 threads at once: one take (%s)" % got)
    with open(os.path.join(os.path.dirname(HERE_DIR), "refuelguard.py"), encoding="utf-8") as fh:
        rg = fh.read()
    check("GATE.take(key, now)" in rg and "GATE.due(" not in rg, "_maybe_ask uses take (with the check's time)")

    print("NS4: fuel checks coalesce behind a slow one (review M3)")
    import threading as _th
    release, started, calls = _th.Event(), _th.Event(), []

    def slow():
        calls.append(1)
        started.set()
        release.wait(5)
    orig_refresh = fuelguard.refresh
    fuelguard.refresh = slow
    try:
        fuelguard.request()
        started.wait(5)
        for _ in range(5):
            fuelguard.request()
        workers = [t for t in _th.enumerate() if t.name == "SHBOX-fuel"]
        release.set()
        for t in workers:
            t.join(5)
    finally:
        fuelguard.refresh = orig_refresh
    check(len(calls) == 2, "six requests during a slow check: two checks (%d)" % len(calls))
    check(len(workers) == 1, "one fuel worker thread (%d)" % len(workers))

    print("final review D1: a BaseException in the fuel worker never leaves it marked busy")

    def stop():
        raise SystemExit("stop")
    fuelguard.refresh, fuelguard._busy, fuelguard._again = stop, True, False
    try:
        fuelguard._worker()
    except SystemExit:
        pass
    finally:
        fuelguard.refresh = orig_refresh
    check(fuelguard._busy is False, "after SystemExit: not busy - the next request starts a worker")
    fuelguard._busy = False

    print("NS4: its own cap, Spansh's pace")
    check(netgate.DAILY_CAP["spansh_fuel"] == 50 and netgate.MIN_INTERVAL["spansh_fuel"] == 1.0,
          "cap 50, pause 1 s")
    check(netgate.PACE_WITH == {"spansh_fuel": "spansh"}, "PACE_WITH")
    gw, sess, clock = gateway()
    gw.seed_today({"spansh": 50})
    check(gw.status("spansh_fuel")[0] is True, "Spansh's cap used up: spansh_fuel still ready")
    gw.seed_today({"spansh_fuel": 50})
    check(gw.request("spansh_fuel", "POST", refuel.SPANSH_STATIONS, "stations/search") is None and not sess.sent,
          "its own cap used up: nothing sent")
    gw, sess, clock = gateway()
    gw.request("spansh", "POST", refuel.SPANSH_STATIONS, "stations/search")
    gw.request("spansh_fuel", "POST", refuel.SPANSH_STATIONS, "stations/search")
    gap = sess.sent[1][0] - sess.sent[0][0] if len(sess.sent) == 2 else -1
    check(gap >= 1.0, "spansh then spansh_fuel: %.2f s apart" % gap)
    gw, sess, clock = gateway()
    gw.request("spansh_fuel", "GET", "u")
    gw.request("edsm", "GET", "u")
    check(sess.sent[1][0] == sess.sent[0][0], "EDSM does not wait for spansh_fuel")
    # M1 (review): a time-based rest of the shared pace stops both; the daily cap stays apart
    gw, sess, clock = gateway()
    gw._rest("spansh", clock.t + 600.0, "HTTP 429, asked to wait 600 s")
    check(bool(gw.resting("spansh_fuel")) and gw.request("spansh_fuel", "POST", "u") is None and not sess.sent,
          "Spansh rests (Retry-After): spansh_fuel waits too (%s)" % gw.resting("spansh_fuel"))
    clock.t += 601.0
    check(gw.resting("spansh_fuel") is None and gw.resting("spansh") is None, "and both go on after it")
    gw._rest("spansh_fuel", clock.t + 300.0, "HTTP 503, asked to wait 300 s")
    check(bool(gw.resting("spansh")), "and the other way round")
    gw, sess, clock = gateway()
    gw.seed_today({"spansh": 50})
    gw.request("spansh", "POST", "u")
    check(bool(gw.resting("spansh")) and gw.resting("spansh_fuel") is None, "Spansh's daily cap: spansh_fuel ready")
    gw._rest("spansh", netgate.SESSION_REST, "HTTP 429 after 3 tries")
    check(gw.resting("spansh_fuel") is None, "a rest until restart is Spansh's own")
    with open(os.path.join(os.path.dirname(HERE_DIR), "netgate.py"), encoding="utf-8") as fh:
        src = fh.read()
    check(len(re.findall(r"_next_ok\[_pace_key\(service\)\]|_next_ok\.get\(_pace_key\(service\)", src)) >= 4
          and not re.search(r"_next_ok(\[service\]|\.get\(service)", src), "_pace_key at all four _next_ok sites")

    print("NS4: a failed lookup is not cached, and counts for its phase")
    db, gw, sess = fresh([Resp(400, {"error": "bad filter"})])
    at(75.0)
    check(len(sess.sent) == 1 and db.refuel_online_get("0:0:0") is None, "HTTP 400: nothing stored")
    at(60.0)
    check(len(sess.sent) == 1, "a second check in the phase: no request (%d)" % len(sess.sent))
    db, gw, sess = fresh([Resp(200, bad_json=True)])
    at(75.0)
    check(len(sess.sent) == 1 and db.refuel_online_get("0:0:0") is None, "unreadable JSON: nothing stored")
    for body in ({}, {"results": None}, ["x"]):           # M4 (review): no results list is a failed lookup
        db, gw, sess = fresh([Resp(200, body)])
        at(75.0)
        check(len(sess.sent) == 1 and db.refuel_online_get("0:0:0") is None
              and any("no results list" in m for m in LOG), "HTTP 200 %r: nothing stored, logged" % (body,))

    print("NS4: the call is logged")
    db, gw, sess = fresh([Resp(200, {"results": fx.spansh_rows()})])
    at(75.0)
    day0 = gw._clock() // 86400 * 86400
    check(db.external_calls_since(day0, "spansh_fuel") == 1, "external_calls: spansh_fuel 1")
    check("Spansh fuel 1 of 50" in planning._external_today_line(), planning._external_today_line())

    print("NS4: the docs say so")
    root = os.path.dirname(HERE_DIR)
    with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
        readme = fh.read()
    with open(os.path.join(root, "CONTRIBUTING.md"), encoding="utf-8") as fh:
        contrib = fh.read()
    sec1 = contrib.split("## 1.", 1)[-1].split("## 2.", 1)[0]
    check("spansh_fuel" in readme, "README names spansh_fuel")
    check("automatic" in sec1 and "spansh_fuel" in sec1, "CONTRIBUTING section 1: the automatic request")
    check("tests/refuel_online.py" in contrib, "CONTRIBUTING R02 lists the test")
    check("**The fuel state's automatic request.** The survey asks as it runs, the update check once a day, "
          "everything else only on a click." in sec1, "CONTRIBUTING: the automatic request, said without contradiction")
    flat = " ".join(readme.split())
    check("shown with its age in the panel, the log and the FIS" in flat, "README: where the age is shown")
    check("a stored answer is still shown" in flat, "README: offline still shows a stored answer")

    docs_both_triggers(root, readme, sec1, flat)
finally:
    try:
        ST.db.cx.close()
    except Exception:
        pass
    ST.db = None
    shutil.rmtree(TMP, ignore_errors=True)

print("refuel online: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
