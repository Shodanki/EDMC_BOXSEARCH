# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Local-first flow test (4.6, L2/L3): load.py against a fake galaxy - no
network, no EDMC (its modules are stubbed). Survey start asks the nearest
shell only, the next shell when needed, valid shells are never asked
again, reload/offline/EDSM-off behave.

    python tests/localfirst_flow.py      (from the plugin folder)
"""
import json
import math
import os
import random
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import cockpit, journal, panel, planning, state, survey, sysdb, uithread  # noqa: E402
from SHBOXSEARCH import flightshare, netgate, shells  # noqa: E402
netgate.MIN_INTERVAL = {"edsm": 0.0, "spansh": 0.0, "github": 0.0}
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
from SHBOXSEARCH.boxelplan import Planner  # noqa: E402

random.seed(4)
GAL = []
for i in range(400):
    r = 60 * random.random() ** (1 / 3)
    d = [random.gauss(0, 1) for _ in range(3)]
    n = math.sqrt(sum(v * v for v in d))
    GAL.append(("Fake %d" % i, [r * v / n for v in d]))


class Resp:
    def __init__(self, body):
        self.status_code = 200
        self.headers = {}
        self._b = body

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def shell_requests():
    """The shell requests of the session log - the name lookups (route check,
    4.12 EDSM by name for probe candidates) are counted where they are tested."""
    return [x for x in Sess.log if x[0] != "edsm-names"]


class Sess:
    log = []

    def __init__(self):
        self.headers = {}

    def request(self, method, url, **kw):
        if "api-v1/systems" in url:              # I1 route check: names, one request
            names = kw["params"]["systemName[]"]
            Sess.log.append(("edsm-names", len(names)))
            have = dict(GAL, **{"Far Hop": (600.0, 0.0, 0.0)})
            return Resp([{"name": n, "coords": {"x": have[n][0], "y": have[n][1], "z": have[n][2]}}
                         for n in names if n in have])
        if "edsm" in url:
            p = kw["params"]
            c = (p["x"], p["y"], p["z"])
            lo, hi = p.get("minRadius", 0), p["radius"]
            Sess.log.append(("edsm", lo, hi))
            out = [{"name": n, "coords": {"x": x[0], "y": x[1], "z": x[2]}}
                   for n, x in GAL if lo <= math.dist(x, c) <= hi]
            return Resp(out)
        body = json.loads(kw["data"])
        f = body["filters"]["distance"]
        lo, hi = float(f["min"]), float(f["max"])
        Sess.log.append(("spansh", lo, hi))
        rc = body["reference_coords"]
        c = (rc["x"], rc["y"], rc["z"])
        # 5.6.0: an even "Fake" number has bodies at Spansh, an odd one is a stub (name only)
        out = [dict({"name": n, "x": x[0], "y": x[1], "z": x[2]},
                    **({"body_count": 3} if int(n.split()[-1]) % 2 == 0 else {}))
               for n, x in GAL if lo <= math.dist(x, c) <= hi]
        return Resp({"results": out[:500]})


cfg = {state.CFG["src_edd"]: False}
plugin_pkg.use_settings(cfg)
panel._set_status = lambda m: None
uithread._ui = lambda f, *a, **k: None
planning._update_route_targets = lambda: None
ran = []
uithread._run_async = lambda fn, *a, label="", **kw: ran.append(label) or fn(*a, **kw)
ST = state.ST
ST.net._factory = Sess
ST.net.offline = False                 # online path, with the fake session (plugin_pkg starts offline)

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


with tempfile.TemporaryDirectory() as d:
    ST.db = SystemDB(os.path.join(d, "t.sqlite"))
    ST.planner = Planner(ST.db)
    ST.active, ST.center, ST.radius, ST.start_system = True, (0.0, 0.0, 0.0), 50.0, "Fake 0"
    ST.cur_pos = (0.0, 0.0, 0.0)

    # 1) start: shell 0-25 from both; plan finds nothing left (fake names)
    #    -> extends once more to 25-50, then stops at the radius
    survey._start_worker()
    check(shell_requests()[:2] == [("spansh", 0.0, 25.0), ("edsm", 0.0, 25.0)],
          "start: first shell 0-25 ly from Spansh and EDSM")
    check(ST.horizon == 25.0 and len(shell_requests()) == 2 and ST.flight,
          "targets left inside 25 ly: the next shell waits")
    # 5.6.0 (user 20.12.2026): Spansh's systems without a body are "name only"
    inside = [n for n, x in GAL if math.dist(x, (0.0, 0.0, 0.0)) <= 25.0]
    odd = next(n for n in inside if int(n.split()[-1]) % 2)
    even = next(n for n in inside if int(n.split()[-1]) % 2 == 0)
    lv = {n: shells.info_level((ST.db.system(n)["sources"] or "").split(","), None, {})[0] for n in (odd, even)}
    check(lv == {odd: "stub", even: "known"}, "Spansh without a body: name only; with bodies: known (%s)" % lv)
    with ST.lock:
        ST.db.set_stub(odd, False)
    check(shells.STUB not in (ST.db.system(odd)["sources"] or ""), "Spansh knows a body later: the mark goes")
    ST.cur_pos = (16.0, 0.0, 0.0)
    planning._maybe_extend()
    check(ST.horizon == 50.0 and ("spansh", 25.0, 50.0) in shell_requests()
          and ("edsm", 25.0, 50.0) in shell_requests() and len(shell_requests()) == 4,
          "10 ly from the edge -> next shell 25-50, then stop at 50 ly")
    ST.cur_pos = (0.0, 0.0, 0.0)
    n_db = ST.db.cx.execute("SELECT COUNT(*) FROM systems").fetchone()[0]
    inside = sum(1 for _, x in GAL if math.dist(x, (0, 0, 0)) <= 50)
    check(n_db == inside, "every system of the sphere stored once (%d)" % inside)
    check(len(ST.db.valid_shells("edsm")) == 2 and len(ST.db.valid_shells("spansh")) == 2,
          "both shells remembered per service")
    calls = ST.db.external_calls_since(0) - ST.db.external_calls_since(0, "edsm", "systems/names")
    check(calls == 4, "call log: 4 shell requests")

    # 2) EDMC restart with the survey running: valid shells, no request
    Sess.log.clear()
    planning._resume_worker()
    check(shell_requests() == [] and ST.horizon == 50.0, "restart: shells still valid - no request")

    # 3) shells expire -> restart plans nothing until asked, then asks shell 1
    #    (F2: no phantom plan with radius 0, even with no position known)
    ST.db.cx.execute("UPDATE fetched_shells SET expires_at=?", (time.time() - 1,))
    ST.db.cx.commit()
    ST.cur_pos = None
    seen = []
    real_build = Planner.build
    Planner.build = lambda self, c, r, **kw: seen.append(r) or real_build(self, c, r, **kw)
    planning._resume_worker()
    Planner.build = real_build
    check(shell_requests() == [("spansh", 0.0, 25.0), ("edsm", 0.0, 25.0)]
          and ST.horizon == 25.0 and ST.flight,
          "expired: asked again, nearest shell first, then a real plan")
    check(seen and min(seen) > 0, "no plan built with radius 0 (phantom probes)")
    ST.cur_pos = (0.0, 0.0, 0.0)

    # 4) reload button: the shells up to the horizon again - and no further (F3)
    Sess.log.clear()
    planning._reload_online()
    check(shell_requests() == [("spansh", 0.0, 25.0), ("edsm", 0.0, 25.0)],
          "reload: shells up to the horizon asked again, not beyond")

    # 5) offline: nothing sent, the plan uses local data to the radius
    Sess.log.clear()
    ST.net.offline = True
    survey._start_worker()
    check(shell_requests() == [] and ST.horizon == 50.0, "offline: no request, horizon = sphere")
    ST.net.offline = False

    # 6) a new survey 3 ly away: its shells count as fetched (>= 90 %)
    Sess.log.clear()
    ST.center = (3.0, 0.0, 0.0)
    survey._start_worker()
    check(not any(lo == 0.0 for _, lo, _ in shell_requests()) and ST.horizon >= 25.0,
          "survey 3 ly away: the valid 0-25 shell is not asked again")

    # 7) EDSM switched off: only Spansh asked
    Sess.log.clear()
    cfg[state.CFG["src_edsm"]] = False
    ST.center = (200.0, 0.0, 0.0)
    survey._start_worker()
    check(shell_requests() and all(s == "spansh" for s, _, _ in shell_requests()),
          "EDSM off: only Spansh asked")
    cfg[state.CFG["src_edsm"]] = True

    # 8) EDDiscovery current (its source is Spansh): its systems come from EDD's file; Spansh is asked
    #    once per shell for the body status only (5.6.0); EDSM is still asked (L4e)
    class FakeEDD:
        name, priority, last_ok, truncated = "EDDiscovery", 10, False, False
        busy, current, reads = False, True, []

        def available(self):
            return (False, "EDD database busy") if self.busy else (True, "ok")

        def set_reference(self, *a):
            pass

        def is_current(self, service, now=None):
            return self.current and service == "spansh"

        def fetch(self, center, radius, progress=None, r_min=0.0):
            self.reads.append((r_min, radius))
            self.last_ok = not self.busy
            if self.busy:
                return []
            return [{"name": n, "x": x[0], "y": x[1], "z": x[2], "id64": None}
                    for n, x in GAL if r_min <= math.dist(x, center) <= radius]

    edd = FakeEDD()
    ST.sources.sources["edd"] = edd
    cfg[state.CFG["src_edd"]] = True
    Sess.log.clear()
    ST.center = (400.0, 0.0, 0.0)
    survey._start_worker()
    check(shell_requests() and ("spansh", 0.0, 25.0) in shell_requests() and ("edsm", 0.0, 25.0) in shell_requests(),
          "EDD current: 5.6.0 - Spansh still asked once per shell (body status), EDSM too")
    check(any(r == (0.0, 25.0) for r in edd.reads),
          "EDD read locally for the shell instead")
    check("Spansh systems from EDDiscovery (current), body status online" in planning._external_today_line()
          and "covered" not in planning._external_today_line(),
          "statistics say so - and no longer that Spansh is not asked (audit 20.12.2026, S-1)")

    # 9) EDDiscovery busy (EDD running): noted, read again later - no
    #    online request instead of it
    edd.busy, edd.reads = True, []
    Sess.log.clear()
    ST.center = (800.0, 0.0, 0.0)
    survey._start_worker()
    check(ST.edd_pending and ("spansh", 0.0, 25.0) in shell_requests(),
          "EDD busy: noted; not current any more, so Spansh is asked")
    edd.busy = False
    ST.edd_next_try = 0.0
    ST.edd_retrying = False
    planning._maybe_extend()
    check(not ST.edd_pending and edd.reads[-1] == (0.0, ST.radius),
          "EDD free again: read on the next plan, locally")
    cfg[state.CFG["src_edd"]] = False

    # 10) daily cap reached: nothing is sent, the plan uses local data
    Sess.log.clear()
    ST.net.seed_today({"edsm": netgate.DAILY_CAP["edsm"],
                       "spansh": netgate.DAILY_CAP["spansh"]})
    ST.center = (1200.0, 0.0, 0.0)
    # the commander flies at the sphere's edge (far outside, nothing would be
    # fetched at all - see shells.needs_next)
    ST.cur_pos = (1245.0, 0.0, 0.0)
    survey._start_worker()
    check(shell_requests() == [] and ST.horizon == ST.radius,
          "daily cap %d reached: no request, local plan" % netgate.DAILY_CAP["edsm"])
    check("50 of 50" in planning._external_today_line(), "statistics show the count")

    # 11) a second commander on this PC: nothing of the first one's place stays
    ST.cmdr, ST.cur_system, ST.cur_id64 = "Alpha", "Old System", 4711
    ST.route_done = {3, 4}
    load.journal_entry("Beta", False, None, None,
                       {"event": "LoadGame", "timestamp": "2026-11-11T07:00:00Z"}, {})
    load.journal_entry("Beta", False, None, None, {"event": "StartUp"}, {})
    check(ST.cur_id64 is None and ST.awaiting_position and not ST.route_done
          and "route recheck" not in ran[-1:],
          "commander switch: old system and ticks dropped, no route for it")
    planning._resolve_current_system()
    check(ST.cur_id64 is None, "and nothing guessed from the other commander's journals")
    load.journal_entry("Beta", False, None, None,
                       {"event": "Location", "StarSystem": "New System", "SystemAddress": 815,
                        "StarPos": [1.0, 2.0, 3.0], "timestamp": "2026-11-11T07:00:05Z"}, {})
    check(ST.cur_id64 == 815 and not ST.awaiting_position,
          "the new commander's Location sets the system")

    # 11b) 20.12.2026: the game rewrote the newest journal mid-session - its
    #      Location went with it. After an EDMC restart the place must not come
    #      from yesterday's journal when the plugin saw a newer one itself.
    jd = os.path.join(d, "journals")
    os.makedirs(jd)

    def jl(name, evs):
        with open(os.path.join(jd, name), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in evs))

    jl("Journal.2026-12-19T135422.01.log",
       [{"timestamp": "2026-12-19T18:39:00Z", "event": "Commander", "FID": "F1", "Name": "Beta"},
        {"timestamp": "2026-12-19T19:31:07Z", "event": "FSDJump", "StarSystem": "Yesterday",
         "SystemAddress": 901, "StarPos": [9.0, 9.0, 9.0]}])
    jl("Journal.2026-12-20T100624.01.log",
       [{"timestamp": "2026-12-20T09:58:25Z", "event": "Fileheader", "part": 1},
        {"timestamp": "2026-12-20T09:59:24Z", "event": "FSDTarget", "Name": "Next", "SystemAddress": 77}])
    real_dir = planning.maintenance._journal_dir
    planning.maintenance._journal_dir = lambda: jd

    def restart():
        ST.cur_system = ST.cur_id64 = ST.cur_pos = None
        ST.awaiting_position = False
        planning._resolve_current_system()
        return ST.cur_system

    check(restart() == "Yesterday", "own record older than the journal (11.11.): the journal's place")
    load.journal_entry("Beta", False, None, None,
                       {"event": "Location", "StarSystem": "Today", "SystemAddress": 902,
                        "StarPos": [1551.2, -52.7, -1122.1], "timestamp": "2026-12-20T09:56:30Z"}, {})
    check(restart() == "Today" and ST.cur_id64 == 902 and ST.cur_pos == (1551.2, -52.7, -1122.1),
          "journal rewritten: the plugin's own newer place, not yesterday's (%s)" % ST.cur_system)
    jl("Journal.2026-12-20T110000.01.log",
       [{"timestamp": "2026-12-20T10:00:00Z", "event": "LoadGame", "Commander": "Gamma"}])
    check(restart() == "Yesterday", "another commander logged in since: not Beta's record")
    planning.maintenance._journal_dir = real_dir

    # 11c) 5.6.0: the flight queue's head goes to meta flight_order for the FIS
    #      star chart - from a worker thread, an unchanged list not again
    from SHBOXSEARCH.boxelplan import Target

    def stored(wait=3.0):
        end = time.time() + wait
        while time.time() < end and flightshare._running[0]:
            time.sleep(0.02)
        raw = ST.db.get_meta(flightshare.FLIGHT_ORDER)
        return json.loads(raw) if raw else None

    uithread.config.shutting_down = False          # the config stub answers a MagicMock otherwise
    q = [Target("Fly %d" % i, "new", 10.0 + i, pos=(1.0 * i, 2.0, 3.0)) for i in range(30)]
    q.append(Target("No Pos", "gap", 50.0))
    flightshare.publish(q)
    rec = stored()
    check(rec and len(rec["targets"]) == flightshare.SHOWN and rec["targets"][0] == {"name": "Fly 0", "kind": "new", "p": [0.0, 2.0, 3.0]},
          "flight list: the first %d targets with kind and position" % flightshare.SHOWN)
    ST.db.set_meta(flightshare.FLIGHT_ORDER, json.dumps(dict(rec, ts="old")))
    flightshare.publish(q)
    check(stored()["ts"] == "old", "an unchanged list is not written again")
    flightshare.publish([Target("No Pos", "gap", 50.0)])
    check(stored()["targets"] == [{"name": "No Pos", "kind": "gap", "p": None}], "a target without position: p null")

    # 12) overlay KNOWN POINTS / NAV (4.9): a species lost in a crash is not
    #     "done" - "lost - redo"; picked up within NAV_LOST_S without a new mark
    ev = ST.db.ingest_journal_event
    ST.db.set_meta(sysdb.CMDR_READY, "2026-11-12T00:00:00Z")
    ev({"event": "Commander", "FID": "F9", "Name": "Gamma", "timestamp": "2026-11-12T10:00:00Z"})
    ev({"event": "FSDJump", "StarSystem": "Nav Alpha", "SystemAddress": 601,
        "StarPos": [5.0, 0.0, 0.0], "timestamp": "2026-11-12T10:01:00Z"})
    ev({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Nav Alpha", "SystemAddress": 601,
        "BodyName": "Nav Alpha 1", "BodyID": 1, "PlanetClass": "Rocky body",
        "DistanceFromArrivalLS": 10.0, "Radius": 400000.0, "timestamp": "2026-11-12T10:02:00Z"})
    ev({"event": "FSSBodySignals", "SystemAddress": 601, "BodyID": 1, "BodyName": "Nav Alpha 1",
        "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 1}]})
    ev({"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 601, "Body": 1,
        "Species_Localised": "Stratum Tectonicas", "Genus_Localised": "Stratum",
        "timestamp": "2026-11-12T10:20:00Z"})
    ev({"event": "Died", "timestamp": "2026-11-12T10:30:00Z"})
    shown = []

    class FakeOverlay:
        enabled = True

        def show_nav(self, lines, seconds=4):
            shown.append(list(lines))
            return True

        def show_ils(self, res, seconds=4, text=None):     # 18.12.2026: the approach's scales (none here)
            return False

    ST.overlay, ST.cur_id64, ST._nav_cache, ST._nav_shown = FakeOverlay(), 601, None, 0.0
    pos = {"body": "Nav Alpha 1", "lat": 0.0, "lon": 0.0, "heading": 0.0}
    t0 = 1800000000.0
    with mock.patch.object(load, "cfg_bool", lambda k, d: True):
        journal._nav_overlay(pos, 400000.0, t0, False)      # in orbital cruise
        head = shown[-1][0][0] if shown else None
        check(head == "KNOWN POINTS  bio 0 done, 1 lost - redo",          # 44 chars max
              "overlay KNOWN POINTS: species lost in the crash -> 'lost - redo' (%r)" % head)
        ev({"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 601, "Body": 1,
            "Species_Localised": "Stratum Tectonicas", "Genus_Localised": "Stratum",
            "timestamp": "2026-11-12T11:20:00Z"})
        n = len(shown)
        journal._nav_overlay(pos, 400000.0, t0 + journal.NAV_LOST_S + 1, True)
        check(ST._nav_cache is not None and ST._nav_cache[4] == ["scan"]
              and not any("lost" in blk[0][0] for blk in shown[n:]),
              "overlay NAV: redone -> no longer lost (%r)" % (ST._nav_cache or [None] * 5)[4])
    ST.overlay = None

    # 13) I1 route check: a plotted route through space we have no data for
    #     is checked once - one bundled EDSM request, remembered 14 days
    from SHBOXSEARCH.netgate import Gateway
    from SHBOXSEARCH.sources import SourceManager
    ST.net = Gateway(state.VERSION, session_factory=Sess)       # a fresh day, no cap reached
    ST.sources = SourceManager(None, gateway=ST.net)
    hops = [("Here", "K", (0.0, 0.0, 0.0)), ("Far Hop", "M", (600.0, 0.0, 0.0)),
            ("Nobody Knows AB-C d1", "M", (610.0, 0.0, 0.0)), ("No Pos", "M", None)]
    n0 = len(Sess.log)
    ran.clear()
    cockpit._maybe_route_check(hops)
    calls = [x for x in Sess.log[n0:] if x[0] == "edsm-names"]
    check(ran == ["route check"] and calls == [("edsm-names", 2)],
          "route check: one EDSM request for the two unchecked hops (%r)" % calls)
    with ST.lock:
        regions = {k: ST.db.valid_shells(k) for k in ("edd", "spansh", "edsm")}
        row = ST.db.system("Far Hop")
        lv_known = shells.info_level(set((row["sources"] or "").split(",")), (600.0, 0.0, 0.0),
                                     regions)[0]
        lv_none = shells.info_level(set(), (610.0, 0.0, 0.0), regions)
    check(lv_known == "known", "route check: EDSM knows it -> known (%s)" % lv_known)
    check(lv_none == ("checked", ["EDSM"]),
          "route check: EDSM does not -> in no database, checked: EDSM (%r)" % (lv_none,))
    cockpit._maybe_route_check(hops)
    ST._route_checked = None
    cockpit._maybe_route_check(hops)                    # plotted again later: nothing left to ask
    check(len([x for x in Sess.log[n0:] if x[0] == "edsm-names"]) == 1,
          "route check: the same route asks nothing again")
    cockpit._maybe_route_check(hops[:2])
    check(len([x for x in Sess.log[n0:] if x[0] == "edsm-names"]) == 1,
          "route check: a single jump is never checked")

    # 14) H3 #2: the plot suggestion goes to meta for SHBOX FIS GALAXY
    ST.route_targets = [{"name": "Fake 9", "dist": 61.04, "jumps": 3, "boxels": 14, "score": 20.0,
                         "pos": (60.0, 1.0, -40.0)}]
    planning._store_corridor((10.0, 0.0, -5.0), 32.0)
    doc = json.loads(ST.db.get_meta(cockpit.CORRIDOR_META))
    check(doc["from"] == [10.0, 0.0, -5.0] and doc["half"] == 16.0
          and doc["targets"] == [{"name": "Fake 9", "x": 60.0, "y": 1.0, "z": -40.0, "ly": 61.0,
                                  "jumps": 3, "boxels": 14}],
          "corridor: suggestion stored for the FIS (%r)" % doc)
    ST.route_targets = []
    planning._store_corridor((10.0, 0.0, -5.0), 32.0)
    check(json.loads(ST.db.get_meta(cockpit.CORRIDOR_META))["targets"] == [],
          "corridor: no target -> the FIS shows none")
    ST.db.close()

print("failures: %d" % fails)
sys.exit(1 if fails else 0)
