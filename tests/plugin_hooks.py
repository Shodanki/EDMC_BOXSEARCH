# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Plugin hook test (E20, 5.0): load.journal_entry() against a scripted session
- no network, no EDMC (its modules are stubbed), no window. It pins down what
the journal dispatch does today, so load.py can be split up (H6) without
changing behaviour:

  position after FSDJump / Location, fuel per jump, Loadout, plotted route,
  DSS and sampling timings, the own carrier after a carrier jump, a second
  commander, the target briefing, Status.json (fuel, selected destination),
  survey start (free / carrier), queue pruning after a jump or a target
  selection, sphere end and overlap, supercruise leg timing, Touchdown,
  the update check,
  and that a broken event never escapes the hook.

    python tests/plugin_hooks.py      (from the plugin folder)
"""
import os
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
from SHBOXSEARCH import boxelplan, cockpit, panel, planning, routewin, state, survey, uithread, updater  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
from SHBOXSEARCH.boxelplan import Planner  # noqa: E402

cfg = {}
plugin_pkg.use_settings(cfg)
panel._set_status = lambda m: None
uithread._ui = lambda f, *a, **k: None
calls = []
for mod, name in ((planning, "_request_route"), (planning, "_maybe_extend"),
                  (planning, "_update_route_targets"), (cockpit, "_maybe_route_check"),
                  (survey, "_recheck_route"), (routewin, "_route_auto_tick")):
    setattr(mod, name, (lambda n: lambda *a, **k: calls.append(n))(name))
cockpit._overlay_briefing = lambda kind, *a, **k: calls.append("briefing " + kind)
uithread._run_async = lambda fn, *a, label="", **kw: calls.append("async " + label)
ST = state.ST
ST.overlay = None

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def locked(fn):
    """The test reads the database like the plugin does: under ST.lock. The
    hooks start workers that use the same connection under that lock; an
    unlocked read beside them was this test's flake (5.2.0: sqlite3
    InterfaceError, rows built from another statement's columns)."""
    def call(*a, **k):
        with ST.lock:
            return fn(*a, **k)
    return call


NOW = [1_800_000_000.0]
time.time = lambda: NOW[0]               # the plugin and sysdb share the time module


def je(entry, cmdr="Tester", state=None):
    entry.setdefault("timestamp", "2026-11-13T01:00:00Z")
    load.journal_entry(cmdr, False, "", "", entry, state if state is not None else {"FID": "F1"})


try:
    with tempfile.TemporaryDirectory() as d:
        ST.db = SystemDB(os.path.join(d, "t.sqlite"))
        ST.active = False
        check(not ST.sources.sources["edd"].available()[0],
              "no EDDiscovery file of the developer's is found (B3: its worker raced the briefing check)")

        # 1) Location, then a jump with fuel
        je({"event": "Location", "StarSystem": "Hook A", "SystemAddress": 1001,
            "StarPos": [1.0, 2.0, 3.0]})
        check(ST.cur_system == "Hook A" and ST.cur_id64 == 1001 and ST.cur_pos == (1.0, 2.0, 3.0),
              "Location sets system, id64 and position")
        check(ST.cmdr == "Tester" and ST.db.fid == "F1", "commander and FID taken from the hook")
        je({"event": "Loadout", "ShipID": 7, "MaxJumpRange": 61.5,
            "FuelCapacity": {"Main": 32.0, "Reserve": 0.6}})
        check(ST.max_jump == 61.5 and ST.fuel.capacity == 32.0, "Loadout: jump range and tank")
        calls.clear()
        NOW[0] += 60
        je({"event": "FSDJump", "StarSystem": "Hook B", "SystemAddress": 1002,
            "StarPos": [40.0, 2.0, 3.0], "StarClass": "K", "JumpDist": 39.0,
            "FuelUsed": 4.2, "FuelLevel": 27.8})
        check(ST.cur_system == "Hook B" and ST.cur_pos == (40.0, 2.0, 3.0), "FSDJump moves us")
        check(ST.fuel.level == 27.8, "FSDJump: fuel level kept")
        check("briefing arrival" in calls and "_request_route" in calls,
              "FSDJump: arrival briefing and a route request")
        check(locked(ST.db.system)("Hook B") is not None, "FSDJump stored in the database")

        # 2) plotted route
        je({"event": "NavRoute", "Route": [
            {"StarSystem": "Hook B", "StarClass": "K", "StarPos": [40.0, 2.0, 3.0]},
            {"StarSystem": "Hook C", "StarClass": "M", "StarPos": [80.0, 2.0, 3.0]}]})
        check([h[0] for h in ST.navroute] == ["Hook B", "Hook C"], "NavRoute kept as hops")
        je({"event": "NavRouteClear"})
        check(ST.navroute == [], "NavRouteClear empties it")

        # 3) DSS timing: ApproachBody ... SAAScanComplete (was never started up to 4.9)
        ST.work_dss.clear()
        je({"event": "ApproachBody", "StarSystem": "Hook B", "SystemAddress": 1002,
            "Body": "Hook B 1", "BodyID": 1})
        NOW[0] += 95
        je({"event": "SAAScanComplete", "BodyName": "Hook B 1", "BodyID": 1,
            "SystemAddress": 1002, "ProbesUsed": 5, "EfficiencyTarget": 6})
        check(ST.work_dss == [95.0], "DSS timed from ApproachBody to SAAScanComplete")
        je({"event": "SAAScanComplete", "BodyName": "Hook B 2", "BodyID": 2,
            "SystemAddress": 1002, "ProbesUsed": 5, "EfficiencyTarget": 6})
        check(ST.work_dss == [95.0], "no approach seen -> no timing")
        NOW[0] += 30
        je({"event": "SupercruiseExit", "StarSystem": "Hook B", "SystemAddress": 1002,
            "Body": "Hook B 3", "BodyID": 3, "BodyType": "Planet"})
        NOW[0] += 70
        je({"event": "SAAScanComplete", "BodyName": "Hook B 3", "BodyID": 3,
            "SystemAddress": 1002, "ProbesUsed": 4, "EfficiencyTarget": 6})
        check(ST.work_dss == [95.0, 70.0],
              "live like the replay: SupercruiseExit at the body starts the timing too")
        NOW[0] += 200
        je({"event": "SAAScanComplete", "BodyName": "Hook B 4", "BodyID": 4,
            "SystemAddress": 1002, "ProbesUsed": 6, "EfficiencyTarget": 6})
        check(ST.work_dss == [95.0, 70.0, 200.0],
              "live like the replay: no arrival -> the gap since the last mapping")

        # 4) sampling timing: Log ... Analyse of one species
        ST.work_bio.clear()
        org = {"event": "ScanOrganic", "SystemAddress": 1002, "Body": 1,
               "Genus": "$Codex_Ent_Bacterial_Genus_Name;",
               "Species": "$Codex_Ent_Bacterial_01_Name;"}
        je(dict(org, ScanType="Log"))
        NOW[0] += 300
        je(dict(org, ScanType="Sample"))
        NOW[0] += 200
        je(dict(org, ScanType="Analyse"))
        check(ST.work_bio == [500.0], "sampling timed from Log to Analyse")

        # 5) own carrier: CarrierLocation, then a jump aboard it
        je({"event": "CarrierLocation", "CarrierType": "FleetCarrier", "CarrierID": 3700000001,
            "StarSystem": "Hook B", "SystemAddress": 1002, "BodyID": 0})
        check(ST.carrier and ST.carrier["system"] == "Hook B", "CarrierLocation: own carrier")
        NOW[0] += 900
        je({"event": "CarrierJump", "Docked": True, "StationType": "FleetCarrier",
            "MarketID": 3700000001, "StarSystem": "Hook D", "SystemAddress": 1004,
            "StarPos": [200.0, 0.0, 0.0], "Body": "Hook D", "BodyID": 0, "BodyType": "Star"})
        check(ST.cur_system == "Hook D", "CarrierJump moves us")
        check(ST.carrier and ST.carrier["system"] == "Hook D",
              "CarrierJump aboard the own carrier moves the carrier (was stale up to 4.9)")
        # 5b) the dispatch table (4.11) holds exactly the events of the old
        #     if/elif chain; Docked counts only at a fleet carrier
        from SHBOXSEARCH import journal
        chain_410 = {"FSDJump", "Location", "CarrierJump", "CarrierLocation", "CarrierStats",
                     "Docked", "ApproachBody", "Touchdown", "Loadout", "StartUp", "Liftoff",
                     "Scan", "SAAScanComplete", "SAASignalsFound", "FSSBodySignals",
                     "FSSDiscoveryScan", "FSSAllBodiesFound", "ScanOrganic", "FSDTarget",
                     "StartJump", "LoadGame"}               # 5.4 KOMFORT: the arrival star's class
        check(set(journal._HANDLERS) == chain_410,
              "dispatch table = the events of the 4.10 chain (%s)"
              % sorted(set(journal._HANDLERS) ^ chain_410))
        seen_status = []
        panel._set_status = seen_status.append
        je({"event": "Docked", "StationType": "Coriolis", "StationName": "Hook Port",
            "StarSystem": "Hook D", "SystemAddress": 1004})
        je({"event": "Docked", "StationType": "FleetCarrier", "StationName": "K7Q-1HT",
            "StarSystem": "Hook D", "SystemAddress": 1004})
        check(seen_status == ["carrier: Hook D"],
              "Docked: a station changes nothing, the own carrier is refreshed (%r)" % seen_status)
        panel._set_status = lambda m: None

        # 6) a broken event never escapes the hook
        try:
            je({"event": "FSDJump", "StarSystem": "Hook E", "SystemAddress": 1005,
                "StarPos": "garbage", "FuelUsed": "x", "JumpDist": None})
            ok = True
        except Exception:
            ok = False
        check(ok, "a malformed event does not raise out of journal_entry")
        check(ST.cur_pos == (200.0, 0.0, 0.0),
              "a malformed StarPos is not taken as the position (was up to 5.0 run 1)")
        row = locked(ST.db.system)("Hook E")
        check(row is None or row["x"] is None, "and not stored as coordinates")

        # 6b) briefing (what the overlay shows before a jump), own data only
        calls.clear()
        je({"event": "FSDTarget", "Name": "Hook B", "SystemAddress": 1002, "StarClass": "K"})
        check("briefing target" in calls, "FSDTarget asks for a target briefing")
        bi = cockpit._briefing_info("target", "Hook B", 1002, "K")
        check(bi.get("visited") and bi.get("scoopable") and bi["level"] == "unchecked"
              and bi["known_sources"] == [],
              "briefing: Hook B visited, scoopable, in no data frame (no source asked)")
        bi = cockpit._briefing_info("target", "Nowhere Q", None, "Y")
        check(not bi.get("visited") and bi.get("scoopable") is False and bi["level"] == "unchecked",
              "briefing: unknown brown dwarf - not scoopable, not visited")

        # 6c) Status.json: fuel and a selected destination (id64 in no database)
        load.dashboard_entry("Tester", False, {"Flags": 0, "Fuel": {"FuelMain": 21.5}})
        check(ST.fuel.level == 21.5, "Status.json: fuel level")
        dest = {"Flags": 0, "Destination": {"System": 422810994947, "Body": 0,
                                            "Name": "Synuefe XV-C d12"}}
        load.dashboard_entry("Tester", False, dest)
        row = locked(ST.db.system_by_id64)(422810994947)
        check(row is not None and row["name"] == "Synuefe XV-C d12",
              "Status.json: the selected destination is stored with its id64")
        seen = []
        real = ST.db.ingest_status_destination
        ST.db.ingest_status_destination = lambda d: seen.append(d) or real(d)
        load.dashboard_entry("Tester", False, dest)
        ST.db.ingest_status_destination = real
        check(seen == [], "the same destination again is not looked at twice")

        # 6d) survey start / queue pruning / sphere end (offline: no request)
        status = []
        panel._set_status = status.append
        ST.planner = Planner(ST.db)
        ST.net.offline = True
        panel._radius_var = mock.Mock(get=lambda: "40")
        panel._carrier_var = mock.Mock(get=lambda: 1)
        ST.carrier = None
        calls.clear()
        survey._start_survey()
        check(not ST.active and status[-1:] == ["no carrier position known - dock at it once"]
              and "async starting survey" not in calls,
              "carrier start without a carrier position: refused, nothing started")
        panel._carrier_var = mock.Mock(get=lambda: 0)
        survey._start_survey()
        check(ST.active and ST.center == ST.cur_pos and ST.radius == 40.0
              and ST.start_system == ST.cur_system and "async starting survey" in calls,
              "free start: sphere around the current system, worker started")
        sp = locked(ST.db.list_spheres)()
        check(len(sp) == 1 and sp[0]["origin"] == "free" and sp[0]["closed"] is None
              and ST.sphere_id == sp[0]["id"], "free start: sphere recorded, still open")
        sv = locked(ST.db.load_survey)()
        check(sv["active"] == 1 and sv["radius"] == 40.0, "free start: survey saved as active")
        first_id = ST.sphere_id
        survey._start_survey()
        check(ST.sphere_id == first_id and len(locked(ST.db.list_spheres)()) == 1,
              "the same sphere started again is not recorded twice")
        status.clear()
        survey._start_worker()
        check(ST.horizon == ST.radius and ST.plan_info,
              "offline worker: horizon = sphere, a plan from local data")
        # pruning: a new system flown to is dropped, a probe that now exists too
        here = ST.cur_pos
        ST.flight = [boxelplan.Target("Hook P", boxelplan.K_NEW, 5.0, pos=(here[0] + 5, here[1], here[2])),
                     boxelplan.Target("Hook Q", boxelplan.K_NEW, 9.0, pos=(here[0] + 9, here[1], here[2]))]
        ST.probe = [boxelplan.Target("Hook Probe AB-C d1", boxelplan.K_PROBE, 7.0, mc=3)]
        je({"event": "FSDJump", "StarSystem": "Hook P", "SystemAddress": 1016,
            "StarPos": [here[0] + 5, here[1], here[2]], "StarClass": "G", "JumpDist": 5.0},
           cmdr="Tester")
        check([t.name for t in ST.flight] == ["Hook Q"],
              "FSDJump to a flight target: it leaves the queue, the next stays")
        check([t.name for t in ST.probe] == ["Hook Probe AB-C d1"],
              "unknown probe stays in the queue")
        load.dashboard_entry("Tester", False, {"Flags": 0, "Destination": {
            "System": 7268024264082, "Body": 0, "Name": "Hook Probe AB-C d1"}})
        check(ST.probe == [], "probe confirmed by the target selection: dropped")
        # sphere end: closed only when the plan says finished
        ST.stats = {}
        survey._stop_survey()
        check(not ST.active and locked(ST.db.list_spheres)()[0]["closed"] is None
              and ST.flight == [] and ST.probe == [],
              "stop with work left: sphere stays open, queues empty")
        check(locked(ST.db.load_survey)()["active"] == 0, "stop: survey saved as inactive")
        survey._start_survey()
        ST.stats = {"finished": True}
        survey._stop_survey()
        closed = {r["id"]: r["closed"] for r in locked(ST.db.list_spheres)()}
        check(len(closed) == 2 and closed[ST.sphere_id] is not None and closed[first_id] is None,
              "stop of a finished sphere: that one closed in the history, the first still open")
        status.clear()
        panel._carrier_var = mock.Mock(get=lambda: 0)
        survey._start_survey()
        check(any(s.startswith("overlap 100%") for s in status),
              "start on an earlier sphere: the overlap is reported (%r)" % status[:1])
        survey._stop_survey()
        ST.net.offline = False
        panel._set_status = lambda m: None

        # 6f) supercruise timing body A -> body B, Touchdown tick, resets
        je({"event": "FSDJump", "StarSystem": "Hook S", "SystemAddress": 1019,
            "StarPos": [300.0, 0.0, 0.0], "StarClass": "G", "JumpDist": 50.0})
        je({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Hook S", "SystemAddress": 1019,
            "BodyName": "Hook S", "BodyID": 0, "StarType": "G", "DistanceFromArrivalLS": 0.0,
            "Radius": 7.0e8})
        je({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Hook S", "SystemAddress": 1019,
            "BodyName": "Hook S 1", "BodyID": 1, "PlanetClass": "Icy body",
            "Parents": [{"Star": 0}], "DistanceFromArrivalLS": 500.0,
            "SemiMajorAxis": 500.0 * 299792458.0, "Eccentricity": 0.0, "OrbitalInclination": 0.0,
            "Periapsis": 0.0, "OrbitalPeriod": 3.0e8, "MeanAnomaly": 0.0,
            "AscendingNode": 0.0, "Radius": 2.0e6})
        ST.sc_segments.clear()
        je({"event": "ApproachBody", "StarSystem": "Hook S", "SystemAddress": 1019,
            "Body": "Hook S", "BodyID": 0})
        je({"event": "SupercruiseEntry", "StarSystem": "Hook S", "SystemAddress": 1019})
        NOW[0] += 80
        je({"event": "SupercruiseExit", "StarSystem": "Hook S", "SystemAddress": 1019,
            "Body": "Hook S 1", "BodyID": 1, "BodyType": "Planet"})
        seg = ST.sc_segments[-1:] or [(None, None)]
        check(len(ST.sc_segments) == 1 and seg[0][1] == 80.0 and 499.0 < seg[0][0] < 501.0,
              "supercruise leg timed: star -> planet 500 LS in 80 s (%r)" % (seg,))
        je({"event": "SupercruiseEntry", "StarSystem": "Hook S", "SystemAddress": 1019})
        je({"event": "Shutdown"})
        NOW[0] += 60
        je({"event": "SupercruiseExit", "StarSystem": "Hook S", "SystemAddress": 1019,
            "Body": "Hook S", "BodyID": 0, "BodyType": "Star"})
        check(len(ST.sc_segments) == 1, "a Shutdown in between: no leg counted")
        # PLUGINS.md (audit cycle 05.12.): EDMC's synthetic "ShutDown" counts the same
        je({"event": "SupercruiseEntry", "StarSystem": "Hook S", "SystemAddress": 1019})
        je({"event": "ShutDown"})
        NOW[0] += 60
        je({"event": "SupercruiseExit", "StarSystem": "Hook S", "SystemAddress": 1019,
            "Body": "Hook S 1", "BodyID": 1, "BodyType": "Planet"})
        check(len(ST.sc_segments) == 1, "EDMC's synthetic ShutDown in between: no leg counted either")
        calls.clear()
        real_tick = routewin._route_auto_tick
        routewin._route_auto_tick = lambda b, why: calls.append(("tick", b, why))
        je({"event": "Touchdown", "StarSystem": "Hook S", "SystemAddress": 1019,
            "Body": "Hook S 1", "BodyID": 1, "Latitude": 1.0, "Longitude": 2.0})
        routewin._route_auto_tick = real_tick
        check(("tick", "Hook S 1", "landed") in calls, "Touchdown ticks the body off as landed")
        check(ST.last_body_name == "Hook S 1" and ST.last_body_sys == 1019,
              "any event naming a body moves the position marker")

        # 6e) update check against a fake gateway: notify only, once a day
        class R:
            def __init__(self, code, body=None):
                self.status_code, self._b = code, body or {}

            def json(self):
                return self._b

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError("HTTP %d" % self.status_code)

        class Net:
            usable, answer, asked = True, None, 0

            def request(self, *a, **k):
                Net.asked += 1
                return Net.answer

        real_net, real_flush = ST.net, planning._flush_net_log
        ST.net, planning._flush_net_log = Net(), lambda: None
        status = []
        panel._set_status = status.append
        ST.update_version = None
        cfg[state.CFG["check_updates"]] = False
        updater._check_for_update()
        check(Net.asked == 0, "update check switched off: GitHub not asked")
        cfg[state.CFG["check_updates"]] = True
        cfg[state.CFG["update_checked"]] = str(int(NOW[0] - 3600))
        updater._check_for_update()
        check(Net.asked == 0, "update check: checked an hour ago -> not again")
        cfg[state.CFG["update_checked"]] = str(int(NOW[0] - 90000))
        updater._check_for_update()
        check(Net.asked == 1 and cfg[state.CFG["update_checked"]] == str(int(NOW[0] - 90000)),
              "no answer (offline): asked once, the day is not used up")
        for code, what in ((403, "rate limited"), (404, "no release yet")):
            Net.answer = R(code)
            cfg[state.CFG["update_checked"]] = ""
            updater._check_for_update()
            check(cfg[state.CFG["update_checked"]] == str(int(NOW[0])) and ST.update_version is None,
                  "update check %d (%s): remembered for the day, nothing offered" % (code, what))
        Net.answer = R(200, {"tag_name": "v" + state.VERSION, "body": "x"})
        updater._check_for_update(force=True)
        check(ST.update_version is None and status[-1:] == ["up to date (%s)" % state.VERSION],
              "same version, asked by hand: 'up to date'")
        Net.answer = R(200, {"tag_name": "v99.0.0", "body": "line 1\nline 2"})
        n = Net.asked
        updater._check_for_update()
        check(Net.asked == n, "a check today already: the daily timer holds without force")
        updater._check_for_update(force=True)
        check(ST.update_version == "v99.0.0" and ST.update_notes == "line 1\nline 2"
              and status[-1] == "update v99.0.0 available - click here",
              "newer release: offered with its notes, no file touched")
        Net.answer = R(500)
        ST.update_version = None
        updater._check_for_update(force=True)
        check(ST.update_version is None, "a server error is swallowed")
        vt = updater._version_tuple
        check(vt("v4.10.0") > vt("4.9.1") and vt("garbage") == (0,) and vt("garbage") < vt("0.0.1"),
              "version compare: numeric, not text (%r)" % (vt("4.10.0"),))
        # N1 (5.0): SemVer - a pre-release sorts before its release
        order = ["4.12.1", "5.0.0-alpha", "5.0.0-alpha.1", "5.0.0-beta", "5.0.0-beta.2", "5.0.0-beta.11",
                 "5.0.0-rc.1", "5.0.0", "5.0.1", "5.1.0"]
        check(all(vt(a) < vt(b) for a, b in zip(order, order[1:])),
              "SemVer order: %r" % [(a, b) for a, b in zip(order, order[1:]) if not vt(a) < vt(b)])
        check(vt("v5.0.0-beta1") < vt("5.0.0") and vt("4.1") == vt("4.1.0") and vt("5.0.0+build.7") == vt("5.0.0")
              and vt("5.0.0-1") < vt("5.0.0-beta"),
              "SemVer details: v-prefix, short version, build metadata ignored, number below word")
        real_version = updater.VERSION
        updater.VERSION = "5.0.0-beta1"
        Net.answer = R(200, {"tag_name": "v5.0.0", "body": "final"})
        updater._check_for_update(force=True)
        check(ST.update_version == "v5.0.0", "a beta running: the final release is offered as newer")
        Net.answer = R(200, {"tag_name": "v5.0.0-beta1", "body": "same"})
        ST.update_version = None
        updater._check_for_update(force=True)
        check(ST.update_version is None, "the same pre-release is current")
        updater.VERSION = real_version
        ST.update_version = None
        ST.net, planning._flush_net_log = real_net, real_flush
        panel._set_status = lambda m: None

        # 7) a second commander: nothing of the first one's position is kept
        je({"event": "LoadGame", "Commander": "Other"}, cmdr="Other", state={"FID": "F2"})
        check(ST.cmdr == "Other" and ST.db.fid == "F2", "second commander taken over")
        check(ST.cur_system is None and ST.cur_id64 is None and ST.awaiting_position,
              "switch: position dropped, waiting for the new commander's")
        je({"event": "Location", "StarSystem": "Hook Z", "SystemAddress": 1026,
            "StarPos": [0.0, 0.0, 9.0]}, cmdr="Other", state={"FID": "F2"})
        check(ST.cur_system == "Hook Z" and not ST.awaiting_position,
              "the new commander's Location sets the system again")

        # 8) N2 (4.11): settings only through EDMC's 5.x API (get_str/int/bool
        #    with default=); the old config.get of EDMC 4 is never called, and
        #    a failing EDMC call gives the default
        from config import config as edmc_config
        from SHBOXSEARCH import maintenance
        edmc_config.get.side_effect = AssertionError("config.get called")
        edmc_config.get.reset_mock()
        cfg[state.CFG["route_top"]] = 7
        vals = (state.cfg_bool(state.CFG["debug"], True), state.cfg_int(state.CFG["route_top"], 3),
                state.cfg_str(state.CFG["filters"], "todo"))
        maintenance._journal_dir()
        check(vals == (True, 7, "todo") and not edmc_config.get.called,
              "settings read through get_bool/get_int/get_str only (%r)" % (vals,))
        edmc_config.get_bool.side_effect = RuntimeError("broken")
        check(state.cfg_bool(state.CFG["debug"], True) is True, "a failing EDMC call gives the default")
        plugin_pkg.use_settings(cfg)
        with ST.lock:
            ST.db.cx.close()
            ST.db = None
except Exception:
    import traceback
    traceback.print_exc()
    fails += 1


def unlocked_reads():
    """Lines where this test calls ST.db.<method>(...) itself, not through locked()."""
    import ast
    with open(os.path.abspath(__file__), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "db"
            and isinstance(n.func.value.value, ast.Name) and n.func.value.value.id == "ST"]


check(not unlocked_reads(), "the test reads the database only under ST.lock, like the plugin (lines %s)"
      % unlocked_reads())

print("plugin hooks: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
