# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
B3 - the landing pad layouts of landingpad/ (from bgol's LandingPad, GPL):
the clock and row of starport pads, the carrier decks without overlaps,
how a station is told apart, and that nothing outside a known layout gets
a place.

    python tests/landingpad_check.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH import landingpad as L  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


print("starports")
WANT = {1: (6, "front"), 7: (7, "middle"), 13: (9, "middle"), 15: (9, "back"), 16: (10, "front"),
        23: (11, "back"), 30: (1, "back"), 31: (2, "front"), 38: (3, "back"), 45: (5, "back")}
got = {p: L.starport_where(p) for p in WANT}
check(got == WANT, "the worked examples: %s" % {p: g for p, g in got.items() if g != WANT[p]})
places = {}
for p in range(1, 46):
    places.setdefault(L.starport_where(p), []).append(p)
check(all(len(v) <= 2 for v in places.values()), "at most two pads share one place (side by side)")
check({c for c, _ in places} == set(range(1, 13)), "all twelve sectors are used")
check(all(L.starport_where(p) is None for p in (0, 46, -1, "3", None, 2.0)), "no place for pads that do not exist")
check(L.starport_where(16)[0] == L.starport_where(1)[0] + 4, "pads 16-30 repeat the pattern four hours on")

print("carriers")


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


for kind, n in (("fleet", 16), ("squadron", 32), ("colonisation", 16)):
    deck = L.carrier_deck(kind)
    w, h = L.carrier_box(kind)
    check(len(deck) == n, "%s: %d pads" % (kind, n))
    check(all(-w / 2 <= r[0] < r[2] <= w / 2 and -h / 2 <= r[1] < r[3] <= h / 2 for r in deck),
          "%s: every pad inside the %dx%d top view" % (kind, w, h))
    check(not any(overlap(a, b) for i, a in enumerate(deck) for b in deck[i + 1:]), "%s: no two pads overlap" % kind)
    check([r[4] for r in deck[:16]] == ["L"] * 8 + ["M"] * 4 + ["S"] * 4, "%s: 8 large, 4 medium, 4 small" % kind)
check(L.carrier_deck("fleet")[12][0] == -24 and L.carrier_deck("fleet")[13][0] == 14, "fleet carrier: small pads 13, 14")
check(L.carrier_deck("squadron")[16][0] < 0 < L.carrier_deck("squadron")[0][0], "squadron: pad 17 on the other deck")
check(L.carrier_deck("megaship") == [], "no deck for other kinds")

print("which station")
check(L.kind_of("Orbis", "Jameson Memorial", 128666762) == "starport", "Orbis is a starport")
check(L.kind_of("DODEC", "x", 1) == "starport" and L.kind_of("AsteroidBase", "x", 1) == "starport",
      "Dodec and asteroid base, any case")
check(L.kind_of("FleetCarrier", "V2L-07J", 3712967680) == "fleet", "fleet carrier")
check(L.kind_of("FleetCarrier", "ABCD", 1) == "squadron", "four letters: squadron carrier")
check(L.kind_of("SurfaceStation", "Trailblazer Dream", 129032183) == "colonisation", "colonisation ship by market id")
check(L.kind_of(None, "$EXT_PANEL_ColonisationShip; Hauser", 5) == "colonisation", "colonisation ship by name")
check(L.kind_of("Coriolis", "x", 129032183) == "starport", "the id only counts for surface stations")
check(L.kind_of("Outpost", "x", 1) is None and L.kind_of("MegaShip", None, None) is None, "outposts, megaships: unknown")

print("locate")
a = L.locate("Orbis", "Jameson Memorial", 128666762, 23)
check(a == {"kind": "starport", "clock": 11, "row": "back"}, "Orbis pad 23: %s" % a)
b = L.locate("FleetCarrier", "V2L-07J", 3712967680, 7)
check(b and b["kind"] == "fleet" and b["index"] == 6 and len(b["deck"]) == 16 and b["box"] == [48, 76], "carrier pad 7")
check(L.locate("FleetCarrier", "V2L-07J", 1, 17) is None, "a fleet carrier has no pad 17")
check(L.locate("FleetCarrier", "ABCD", 1, 20)["index"] == 19, "a squadron carrier has")
check(L.locate("Outpost", "x", 1, 2) is None and L.locate("Orbis", "x", 1, True) is None, "unknown layout, bad pad")

print("landingpad check: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
