# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0 (user 21.12.2026: "the whole picture"): the overlay's LIMPETS line
from the mining calibration - handed in by the start-up pass over all
journals, it shows from the first prospected rock and says when even your
most collectors per rock would leave limpets at a full hold.

    python tests/minecal_overlay.py      (from the plugin folder)
"""
import json
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()
from SHBOXSEARCH import maintenance, miningstat, survey  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402

RING = "Oochoxt CZ-J b56-0 3 B Ring"
LOADOUT = {"event": "Loadout", "Ship": "lakonminer", "CargoCapacity": 322,
           "Modules": [{"Item": "hpt_miningtoolv2_fixed_large"}, {"Item": "int_refinery_size3_class5"}]}
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Clock:
    def __init__(self, day):
        self.day, self.s, self.out = day, 8 * 3600, []

    def add(self, name, **kw):
        self.s += 5
        stamp = "2026-12-%02dT%02d:%02d:%02dZ" % (self.day, self.s // 3600, self.s // 60 % 60, self.s % 60)
        self.out.append(dict({"timestamp": stamp, "event": name}, **kw))

    def rock(self, share, cols, tonnes):
        self.add("LaunchDrone", Type="Prospector")
        self.add("ProspectedAsteroid", Materials=[{"Name": "Tritium", "Name_Localised": "Tritium", "Proportion": share}],
                 Content="$AsteroidMaterialContent_Medium;", Remaining=100.0)
        for _ in range(cols):
            self.add("LaunchDrone", Type="Collection")
        for _ in range(tonnes):
            self.add("MiningRefined", Type="$tritium_name;", Type_Localised="Tritium")


def history():
    c = Clock(20)
    c.add("Loadout", **LOADOUT)
    c.add("SupercruiseExit", Body=RING, BodyType="PlanetaryRing", StarSystem="Oochoxt CZ-J b56-0")
    for i in range(30):
        share = (6.0, 14.0, 22.0)[i % 3]
        c.rock(share, 3, int(share * 0.7))
    c.add("Docked", StationName="carrier")
    return c.out


def main():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "Journal.2026-12-20T080000.01.log"), "w", encoding="utf-8") as fh:
            for e in history():
                fh.write(json.dumps(e, separators=(", ", ":")) + "\n")       # as the game writes it
        ST.mine = miningstat.MiningTracker()
        with mock.patch.object(maintenance, "_journal_dir", return_value=d), \
                mock.patch.object(survey, "_archive_lines", return_value=[]):
            survey._bootstrap_fields()
    cal = ST.mine.cal
    check(cal is not None and len(cal[1]) == 30, "the start-up pass hands in the calibration and the rocks: %r"
          % (len(cal[1]) if cal else None))

    print("one rich rock: the balance shows at once")
    m = ST.mine
    m.feed(dict(LOADOUT, timestamp="2026-12-21T09:00:00Z"))
    m.cargo = {"drones": 160}
    live = Clock(21)
    live.s = 9 * 3600 + 60
    live.rock(25.0, 2, 0)
    for e in live.out:
        m.feed(e)
    h = m.hold(now=live.s)
    check(h["predicted"] and h["rocks"] == 0, "predicted from the first rock: %r" % {k: h[k] for k in ("predicted", "rocks")})
    line = m._limpet_line(h, miningstat.COLOURS)[0]
    check("balance from" not in line and line.startswith("LIMPETS  +"), line)

    print("far too many for rocks this rich: how many fewer")
    for share, cols, t in ((26.0, 3, 18), (27.0, 3, 19), (25.0, 3, 17)):
        live.rock(share, cols, t)
    for e in live.out[len(m.evs):]:                         # the first rock is fed already
        m.feed(e)
    m.cargo = {"drones": 250, "tritium": 54}
    h = m.hold(now=live.s + 600)
    line = m._limpet_line(h, miningstat.COLOURS)[0]
    check(h["fewer"] is not None and h["fewer"][0] == 3, "your most collectors per rock: %r" % (h["fewer"],))
    check("over your 3 collectors/rock; rocks this rich: ~" in line, line)

    print("no calibration (a ship without a mining tool in its Loadout): as before")
    m2 = miningstat.MiningTracker()
    m2.calibrate(cal[0], cal[1])
    m2.feed(dict(LOADOUT, timestamp="2026-12-21T09:00:00Z", Modules=[{"Item": "int_refinery_size3_class5"}]))
    m2.cargo = {"drones": 160}
    for e in live.out[:4]:
        m2.feed(e)
    h2 = m2.hold(now=live.s)
    check(not h2["predicted"] and "balance from 3 rocks" in m2._limpet_line(h2, miningstat.COLOURS)[0],
          m2._limpet_line(h2, miningstat.COLOURS)[0])
    print("the session just flown joins the calibration with the next one")
    known = len(m.cal[1])
    m.feed({"timestamp": "2026-12-21T12:00:00Z", "event": "Docked"})
    check(len(m.cal[1]) == known, "docked: the session still stands")
    live.s = 13 * 3600
    m.feed({"timestamp": "2026-12-21T13:00:00Z", "event": "LaunchDrone", "Type": "Prospector"})
    check(len(m.cal[1]) == known + 4 and m.cal[1][-1]["setup"] == "lakonminer|volley", "its 4 rocks are learnt: %d"
          % (len(m.cal[1]) - known))
    print("minecal overlay: %s" % ("all OK" if not fails else "%d FAILED" % fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
