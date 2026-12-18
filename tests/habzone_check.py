# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC A4 - habitable zones of the arrival star: the physics checked on the
Sun (Earth's 278 K black body at 1 AU = 499 ls), the inverse, the line, a
black hole without a temperature, and the hook: once per system, only for
the arrival star.

    python tests/habzone_check.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import habzone, panel  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


SUN_R, SUN_T = 6.957e8, 5772.0
AU_LS = 149_597_870_700.0 / habzone.LS_M

print("physics")
d = habzone.distance_ls(SUN_R, SUN_T, 278.0)
check(abs(d - AU_LS) / AU_LS < 0.01, "Sun: 278 K at %.0f ls (1 AU = %.0f ls)" % (d, AU_LS))
t = habzone.black_body_k(SUN_R, SUN_T, d * habzone.LS_M)
check(abs(t - 278.0) < 1e-6, "the inverse gives the temperature back: %.3f K" % t)
z = dict((k, (a, b)) for k, a, b in habzone.zones(SUN_R, SUN_T))
check(set(z) == set(habzone.BANDS), "every class: %s" % sorted(z))
check(all(a < b for a, b in z.values()), "inner edge before outer edge")
# Earth's black body is 278 K - the hot edge of the ELW band, so 1 AU sits on its inner rim
check(z["ELW"][0] * 0.99 <= AU_LS < z["ELW"][1],
      "Earth's orbit on the inner rim of the Sun's ELW zone %.0f-%.0f ls" % z["ELW"])
check(habzone.zones(30000.0, 0.0) == [] and habzone.zones(None, 5000) == [] and habzone.zones("x", 1) == [],
      "black hole, missing or broken data: no zones")

print("the line")
scan = {"event": "Scan", "StarType": "G", "BodyName": "Sol", "SystemAddress": 10477373803,
        "DistanceFromArrivalLS": 0.0, "Radius": SUN_R, "SurfaceTemperature": SUN_T}
txt = habzone.zone_text(scan)
check(txt.startswith("Hab zones (ls): ELW 50") and "WW" in txt and "AW" in txt and "TF" in txt, txt)
hot = dict(scan, Radius=SUN_R * 20, SurfaceTemperature=30000.0)
check("k-" in habzone.zone_text(hot) or "k " in habzone.zone_text(hot), "big numbers short: %s"
      % habzone.zone_text(hot))

print("the hook")
status = []
panel._set_status = status.append
habzone.journal("Scan", dict(scan, DistanceFromArrivalLS=1200.0, SystemAddress=1))
check(not status, "a companion star far from the arrival point: quiet")
habzone.journal("Scan", {"event": "Scan", "PlanetClass": "Icy body", "DistanceFromArrivalLS": 0.0})
check(not status, "a planet: quiet")
habzone.journal("Scan", scan)
check(status == [txt], "the arrival star: the line in the panel")
habzone.journal("Scan", scan)
check(len(status) == 1, "a second scan of it (FSS, DSS): not again")
habzone.journal("Scan", dict(scan, SystemAddress=2))
check(len(status) == 2, "the next system: again")

print("the README names where the bands come from")
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
          encoding="utf-8") as fh:
    readme = fh.read()
check("Hab-Zone Calculator" in readme and "`habzone.py`" in readme, "source of the temperature bands in the README")

print("habzone check: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
