# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Self test of journalscan.py (moved from the module in 4.12, N7 - verbatim).

    python tests/journalscan_selftest.py      (from the plugin folder)
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH import journalscan  # noqa: E402
from SHBOXSEARCH.deepspace import FuelState  # noqa: E402
from SHBOXSEARCH.journalscan import (WorkMeter, approached_bodies, journal_files, last_body,  # noqa: E402
                                     newest_location, newest_place, replay_fuel, replay_work)


def _selftest() -> int:
    import tempfile
    fails = 0

    def check(ok: bool, what: str) -> None:
        nonlocal fails
        print("  [%s] %s" % ("OK" if ok else "FAIL", what))
        fails += 0 if ok else 1

    def t(s: int) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1_800_000_000 + s))

    ev1 = [
        {"event": "Commander", "Name": "Tester"},
        {"event": "Loadout", "ShipID": 3, "MaxJumpRange": 55.0, "FuelCapacity": {"Main": 32.0}},
        {"event": "FSDJump", "StarSystem": "Js A", "SystemAddress": 11, "StarPos": [1, 2, 3],
         "JumpDist": 40.0, "FuelUsed": 4.0, "FuelLevel": 28.0},
        {"event": "SupercruiseExit", "Body": "Js A 1", "BodyID": 1, "SystemAddress": 11},
        {"event": "SAAScanComplete", "BodyName": "Js A 1", "BodyID": 1, "SystemAddress": 11},
        {"event": "SupercruiseEntry", "SystemAddress": 11},
        {"event": "SupercruiseExit", "Body": "Js A 2", "BodyID": 2, "SystemAddress": 11},
        {"event": "SAAScanComplete", "BodyName": "Js A 3", "BodyID": 3, "SystemAddress": 11},
    ]
    times1 = [0, 1, 10, 100, 190, 300, 360, 600]
    ev2 = [
        {"event": "ScanOrganic", "ScanType": "Log", "SystemAddress": 11, "Body": 2, "Species": "S"},
        {"event": "ScanOrganic", "ScanType": "Analyse", "SystemAddress": 11, "Body": 2, "Species": "S"},
        {"event": "Location", "StarSystem": "Js B", "SystemAddress": 12, "StarPos": [4, 5, 6]},
        {"event": "Touchdown", "Body": "Js B 4", "BodyID": 4, "SystemAddress": 12},
    ]
    times2 = [700, 1100, 1200, 1300]
    with tempfile.TemporaryDirectory() as d:
        for fn, evs, ts in (("Journal.2026-11-13T010000.01.log", ev1, times1),
                            ("Journal.2026-11-13T020000.01.log", ev2, times2)):
            with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
                for e, s in zip(evs, ts):
                    f.write(json.dumps(dict(e, timestamp=t(s))) + "\n")
                f.write("not json\n")
        files = journal_files(d)
        check(len(files) == 2 and files[0].endswith("010000.01.log"), "journal files oldest first")
        check(newest_location(d) == ("Js B", 12, (4, 5, 6)), "newest location: the later Location")
        np_ = newest_place(d)
        check(np_["place"] == newest_location(d) and np_["ts"] is not None,
              "newest place: the same place, with its time (20.12.2026) %r" % (np_,))
        lb = last_body(d)
        check(lb == {"body_id": 4, "name": "Js B 4", "sys": 12}, "last body: the Touchdown")
        m = replay_work(files)
        check(m.dss == [90.0, 410.0], "DSS: arrival bracket 90 s, then gap since last mapping 410 s")
        check(m.bio == [400.0], "sampling: Log -> Analyse 400 s")
        check(m.sc_legs == [(11, "Js A 1", "Js A 2", 1_800_000_300.0, 60.0)],
              "one body-to-body supercruise leg")

        # 22.12.2026: one compiled filter per call, the same verdicts as asking every needle
        needles = ('"event": "FSDJump"', '"ScanType": "Log"', "a.b", "Js A 3")
        ref = [e for e in journalscan.read_events(files) if any(n in json.dumps(e) for n in needles)]
        real, seen = journalscan.re.compile, []
        journalscan.re.compile = lambda *a, **k: (seen.append(a[0]), real(*a, **k))[1]
        try:
            got = list(journalscan.read_events_matching(files, needles))
        finally:
            journalscan.re.compile = real
        check(got == ref and len(got) == 3, "matching events: same verdicts as needle by needle (%d)" % len(got))
        check(len(seen) == 1, "matching events: one compiled filter for all files (%d)" % len(seen))
        check(list(journalscan.read_events_matching(files, ())) == [], "no needle -> no event")

        fu = replay_fuel(files, FuelState())
        check(fu.ship == ("Tester", 3) and fu.capacity == 32.0 and fu.max_jump == 55.0
              and fu.jumps == [(40.0, 4.0)] and fu.level == 28.0, "fuel replay")
        check(approached_bodies(d, 11) == [("Js A 1", 1_800_000_100.0),
                                           ("Js A 2", 1_800_000_360.0),
                                           ("Js A 3", 1_800_000_600.0)]
              and approached_bodies(d, 99) == [], "bodies approached in one system, in order")
        check(newest_place(os.path.join(d, "none")) == {"place": None, "ts": None, "cmdr": None},
              "no folder -> no place, no time, no commander")
        check(newest_location(os.path.join(d, "none")) is None and journal_files(None) == [],
              "no folder -> nothing")
    live = WorkMeter()
    check(live.feed({"event": "ApproachBody", "Body": "X 1", "SystemAddress": 5}, 0.0) is None
          and live.feed({"event": "SAAScanComplete", "BodyName": "X 1", "SystemAddress": 5}, 5.0)
          is None, "under 10 s is no measurement")
    print("journalscan self test: %s" % ("all OK" if not fails else "%d FAILED" % fails))
    return fails


if __name__ == "__main__":
    import sys
    sys.exit(1 if _selftest() else 0)
