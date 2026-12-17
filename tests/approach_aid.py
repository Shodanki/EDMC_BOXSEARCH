# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
17.12.2026 - the approach aid: a 6-degree glide path to the targeted
settlement whose place an earlier ApproachSettlement recorded (approach.py).
The numbers, the three overlay lines, the pale line for a settlement whose
place is not known yet, quiet when landed, docked, far or targeting the body
itself; then a descent played through the EDMC hooks into the overlay's
compass block.

    python tests/approach_aid.py      (from the plugin folder)
"""
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import approach, journal, overlay, state, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


R = 4363548.5                       # Makalu, Eurybia
SET = {"kind": "settlement", "label": "Demolition Unlimited", "lat": 9.09208, "lon": -148.890732,
       "ts": "2026-12-14T19:59:00Z"}
M_PER_DEG = math.radians(1) * R     # metres per degree of latitude
COL = overlay.COL


def south(m, alt, heading=0.0, **kw):
    """A fix `m` metres due south of the settlement."""
    return dict({"body": "Makalu", "lat": SET["lat"] - m / M_PER_DEG, "lon": SET["lon"], "alt": alt,
                 "heading": heading, "mode": "ship", "landed": False}, **kw)


print("the target")
marks = [{"kind": "touchdown", "label": "Demolition Unlimited", "lat": 1.0, "lon": 1.0},
         dict(SET, ts="2026-12-10T10:00:00Z", lat=9.0),
         SET, {"kind": "settlement", "label": "Other Place", "lat": 2.0, "lon": 2.0},
         {"kind": "settlement", "label": "Demolition Unlimited", "lat": None, "lon": None, "ts": "2026-12-20"}]
t = approach.find_target(marks, "  demolition   unlimited ")
check(t is not None and t["lat"] == SET["lat"], "the newest settlement mark with a place, name case and spaces ignored")
check(approach.find_target(marks, "Nowhere") is None and approach.find_target(marks, None) is None,
      "no mark of that name, no name: none")

print("the glide path")
res = approach.solve(south(50000, 50000 * math.tan(math.radians(6))), t, R)
check(res is not None and abs(res["dist_m"] - 50000) < 5, "distance 50 km (%.0f)" % (res or {}).get("dist_m", -1))
check(abs(res["bearing"]) < 0.5 or abs(res["bearing"] - 360) < 0.5, "course north")
check(abs(res["target_alt_m"] - 5255) < 5 and res["state"] == "on", "6 degrees ask 5.3 km at 50 km: on the path")
check(abs(res["angle_now_deg"] - 6.0) < 0.05 and abs(res["turn"]) < 0.5, "the angle seen now 6 degrees, no turn")
high = approach.solve(south(50000, 9000), t, R)
low = approach.solve(south(50000, 2000), t, R)
check(high["state"] == "high" and high["dev_m"] > 3000, "9 km at 50 km: high")
check(low["state"] == "low" and low["dev_m"] < -3000, "2 km at 50 km: low")
check(approach.solve(south(50000, 5900), t, R)["state"] == "on", "within a fifth of the asked height: on the path")
check(approach.solve(south(1500, 900), t, R)["state"] == "final", "under 2 km: final")
check(approach.solve(south(50000, None), t, R)["state"] == "unknown", "no altitude: not known")
west = approach.solve(south(20000, 2000, heading=270.0), t, R)
check(abs(west["turn"] - 90) < 1, "flying west to a settlement in the north: turn right 90")
far = approach.solve(south(640000, 90000, heading=20.0), t, R)
check(far is not None and far["state"] == "coarse" and far["dev_m"] is None, "640 km out: coarse, no judgement")
check(abs(far["target_alt_m"] - 21021) < 5 and abs(far["turn"] + 20) < 1, "the path begins at 200 km, ~21 km up; turn left 20")
cl = approach.lines(far, 20.0, COL)
check(cl[2] == ("PATH FROM 200 km AT ~21.0 km", COL["dim"]) and "640 km" in cl[1][0], "coarse lines: %r" % cl)
check(approach.solve(south(201000, 21000), t, R)["state"] == "coarse"
      and approach.solve(south(199000, 21000), t, R)["state"] == "on", "coarse beyond 200 km, fine within")
for pos, what in ((south(5100000, 300000), "farther than 5000 km"), (south(5000, 0, landed=True), "landed"),
                  (south(5000, 0, docked=True), "docked"), (south(500, 2, mode="srv"), "in the SRV"),
                  (south(5000, 500, lat=None), "no position")):
    check(approach.solve(pos, t, R) is None, "quiet: %s" % what)
check(approach.solve(south(5000, 500), None, R) is None and approach.solve(south(5000, 500), t, 0) is None,
      "quiet without target or radius")

print("the overlay lines")
ls = approach.lines(high, 300.0, COL)
check(len(ls) == 3 and all(len(text) <= approach.LINE_MAX for text, _c in ls), "three lines, 44 wide: %r" % ls)
check(ls[0] == ("APPROACH Demolition Unlimited", COL["head"]), "the name")
check(ls[1][0].startswith("GLIDE 6 DEG") and "50.0 km" in ls[1][0] and "brg 000" in ls[1][0], "slope, distance, course")
check("HIGH - DESCEND" in ls[2][0] and ls[2][0].startswith("ALT ~9.0 km / 5.3 km") and ls[2][1] == COL["warn"],
      "high: altitude, asked altitude, descend, amber")
check("LOW - CLIMB" in approach.lines(low, 0, COL)[2][0], "low: climb")
on = approach.lines(res, 0, COL)[2]
check("ON GLIDE PATH" in on[0] and on[1] == COL["data"], "on the path: green")
fin = approach.lines(approach.solve(south(1500, 900), t, R), 0, COL)[2]
check(fin == ("FINAL - PADS AHEAD", COL["head"]), "final")
check(all(ord(ch) < 128 for text, _c in ls for ch in text), "plain characters only (overlay fonts differ)")
check(approach.lines(None) == [], "nothing to show: no lines")
u = approach.unknown_line("A Very Long Settlement Name Indeed", COL)
check(len(u) == 1 and len(u[0][0]) <= approach.LINE_MAX and u[0][0].endswith("not known yet") and u[0][1] == COL["dim"],
      "a place not known yet: one pale line %r" % u)

print("a descent through the EDMC hooks")


class Client:
    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text))

    def nav(self):
        last = {}
        for mid, text in self.sent:
            if mid.startswith("shbox-nav-"):
                last[mid] = text
        return [last[k] for k in sorted(last, key=lambda k: int(k.rsplit("-", 1)[1])) if last[k]]


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
plugin_pkg.use_settings({})
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = lambda fn: fn()
EURYBIA = 1458309141194
ST.cur_id64, ST.cur_system = EURYBIA, "Eurybia"
with ST.db.cx:
    ST.db.cx.execute("INSERT INTO surface_marks (ts, sys_id64, body_name, kind, label, detail, lat, lon) "
                     "VALUES (?,?,?,?,?,?,?,?)", (SET["ts"], EURYBIA, "Makalu", "settlement", SET["label"], "",
                                                  SET["lat"], SET["lon"]))
ST.db.marks_rev = getattr(ST.db, "marks_rev", 0) + 1
c = Client()
ov = overlay.CockpitOverlay(client=c)
ov.enabled = True
ST.overlay = ov
IN_SHIP = 1 << 24
DEST = {"System": EURYBIA, "Body": 6, "Name": "Demolition Unlimited"}


def status(m, alt, flags=IN_SHIP, dest=DEST):
    p = south(m, alt, heading=10.0)
    e = {"timestamp": "2026-12-17T19:17:00Z", "event": "Status", "Flags": flags, "Flags2": 0,
         "Latitude": p["lat"], "Longitude": p["lon"], "Altitude": alt, "Heading": 10,
         "BodyName": "Makalu", "PlanetRadius": R}
    if dest:
        e["Destination"] = dest
    ST._nav_shown = 0.0
    journal._surface_status(e)
    return c.nav()


shown = status(30000, 9000)
check(shown[:1] == ["APPROACH Demolition Unlimited"] and "HIGH - DESCEND" in shown[2], "on the way down: %r" % shown[:3])
check(any(s == "PATH FROM 200 km AT ~21.0 km" for s in status(640000, 90000)), "640 km out: the coarse line")
shown = status(10000, 1050)
check("ON GLIDE PATH" in shown[2], "10 km at 1 km: on the path")
BODY = {"System": EURYBIA, "Body": 6, "Name": "Makalu"}
check(not any(s.startswith("APPROACH") for s in status(5000, 500, dest=BODY)), "targeting the body itself: no approach")
check(not any(s.startswith("APPROACH") for s in status(5000, 500, dest=None)), "no target: no approach")
check(not any(s.startswith("APPROACH") for s in status(0, 0, flags=IN_SHIP | 1)), "docked: no approach")
other = {"System": EURYBIA, "Body": 6, "Name": "Fresh Camp"}
if ST.db.cx.execute("SELECT 1 FROM bodies WHERE sys_id64=? AND name=?", (EURYBIA, "Makalu")).fetchone() is None:
    ST.db.cx.execute("INSERT INTO bodies (sys_id64, body_id, name) VALUES (?,?,?)", (EURYBIA, 6, "Makalu"))
ST._nav_cache = None
shown = status(40000, 4000, dest=other)
check(any(s.startswith("APPROACH Fresh Camp") and s.endswith("not known yet") for s in shown),
      "a settlement on this body not visited yet: the pale line %r" % shown[:2])

print("approach aid: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
