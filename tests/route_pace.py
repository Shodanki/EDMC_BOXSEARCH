# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Route pace across a game restart (5.1.1, re-audit 01.12.).

Replays the real case of 28.11. (anonymous: one system, its stop times and
planned legs, no names): one stop ticked at 10:04, the game closed, started
again at 13:06 in the same system, then stops ticked at 13:14, 13:17 and
13:20. Before the fix the three-hour break became one leg and the route
said "pace 23.1x the estimate". Now the restart starts a fresh clock: no
pace from the first leg after it, and a plausible pace after two legs. A
jump to a new system still starts afresh, and a Location in the same
system without a break keeps nothing stale either.

    python tests/route_pace.py      (from the plugin folder)
"""
import os
import sys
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
from SHBOXSEARCH import journal, routewin, state, survey, uithread  # noqa: E402

plugin_pkg.use_settings({})
uithread._ui = lambda f, *a, **k: None
uithread._run_async = lambda fn, *a, label="", **kw: None
survey._recheck_route = lambda *a, **k: None
ST = state.ST
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Stop:
    def __init__(self, leg_s):
        self.leg_s = leg_s
        self.body = mock.MagicMock()


def at(hms):
    h, m, s = (int(x) for x in hms.split(":"))
    return 1_795_000_000.0 + h * 3600 + m * 60 + s


def tick(hms, leg_s):
    time.time = lambda: at(hms)
    ST.route_done.add(len(ST.route_done) + 1)
    routewin._route_progress_feedback(Stop(leg_s))
    return ST.route_feedback


def pace(text):
    return float(text.split("pace ")[1].split("x")[0]) if "pace " in text else None


SYS = {"StarSystem": "Pace Test", "SystemAddress": 4242, "StarPos": [0.0, 0.0, 0.0]}

try:
    ST.route = mock.MagicMock()
    ST.route.stops = []
    ST.route_done = set()
    ST.route_started = None
    ST.route_legs = []
    ST.cur_id64 = None

    journal._on_arrival("FSDJump", dict(SYS, event="FSDJump"), "T", {})
    tick("10:04:54", 156)                         # stop 1 starts the clock
    # the game is closed; started again three hours later in the same system
    journal._on_arrival("Location", dict(SYS, event="Location"), "T", {})
    journal._on_startup("StartUp", dict(SYS, event="StartUp"), "T", {})
    f1 = tick("13:14:24", 247)
    f2 = tick("13:17:47", 160)
    check(ST.route_legs == [(160, 203.0)],
          "the break is no leg: only 13:14 -> 13:17 measured (%r)" % (ST.route_legs,))
    check(pace(f1) is None and pace(f2) is None,
          "no pace from a single leg after the restart (%r, %r)" % (f1, f2))
    f3 = tick("13:20:47", 141)
    p3 = pace(f3)
    check(p3 is not None and p3 < 2.0, "pace after two legs is plausible: %r" % f3)

    # before the fix: the same session without the restart reset gave > 20x
    ST.route_started = at("10:04:54")
    ST.route_legs = []
    time.time = lambda: at("13:14:24")
    routewin._route_progress_feedback(Stop(247))
    time.time = lambda: at("13:17:47")
    routewin._route_progress_feedback(Stop(160))
    check((pace(ST.route_feedback) or 0) > 20,
          "control: a leg across the break would read %r" % ST.route_feedback)

    # a jump to another system still starts afresh
    ST.route_started = at("13:20:47")
    journal._on_arrival("FSDJump", {"event": "FSDJump", "StarSystem": "Next", "SystemAddress": 4343,
                                    "StarPos": [1.0, 0.0, 0.0]}, "T", {})
    check(ST.route_started is None and not ST.route_done, "a new system: clock and ticks reset")
except Exception:
    import traceback
    traceback.print_exc()
    fails += 1

print("route pace: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
