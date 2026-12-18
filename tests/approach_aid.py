# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
17.12.2026 - the approach aid to the targeted settlement whose place an
earlier ApproachSettlement recorded (approach.py); since 18.12. a descent
profile: 30 degrees through the game's glide gate to the final approach fix,
then 20 degrees, the next gate and the dive to it, ground speed and sink rate
from successive fixes, the glide logged. The numbers, the overlay lines, the pale line for a settlement whose
place is not known yet, quiet when landed, docked, far or targeting the body
itself; then a descent played through the EDMC hooks into the overlay's
compass block.

    python tests/approach_aid.py      (from the plugin folder)
"""
import math
import os
import sys
import tempfile
import time
import logging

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

print("the profile (18.12.2026)")
tan = lambda deg: math.tan(math.radians(deg))  # noqa: E731
check(abs(approach.FAF_ALT_M - 8000 * tan(20)) < 1 and abs(approach.GATE_M - 46258) < 2,
      "final approach fix 8 km at ~2.9 km, glide gate 25 km at ~46.3 km (%.0f)" % approach.GATE_M)
check(abs(approach.profile_alt(approach.GATE_M) - 25000) < 1 and abs(approach.profile_alt(5000) - 5000 * tan(20)) < 1
      and abs(approach.profile_alt(200000) - 113763) < 5 and approach.profile_alt(-5) == 0,
      "one 30-degree line through the glide gate, 20 degrees after the fix, ~114 km at 200 km")
check(all(approach.profile_alt(d + 1) > approach.profile_alt(d) for d in range(0, 200000, 997)),
      "the profile only rises with distance - no step at the fix")
res = approach.solve(south(50000, approach.profile_alt(50000)), t, R)
check(res is not None and abs(res["dist_m"] - 50000) < 5, "distance 50 km (%.0f)" % (res or {}).get("dist_m", -1))
check(abs(res["bearing"]) < 0.5 or abs(res["bearing"] - 360) < 0.5, "course north")
check(res["state"] == "on" and res["phase"] == "orbit" and res["slope_deg"] == 30 and res["gate"] == "glide",
      "50 km at 27.2 km: on the path, orbital cruise, 30 degrees, next the glide gate")
check(abs(res["need_deg"] - 30) < 0.1 and abs(res["turn"]) < 0.5, "on the path the dive to the gate is the path's 30")
at_gate = approach.solve(south(46300, approach.profile_alt(46300)), t, R)
at_faf = approach.solve(south(8100, approach.profile_alt(8100)), t, R)
check(at_gate["gate"] == "faf" and abs(at_gate["need_deg"] - 30) < 0.5 and at_faf["gate"] == "pads"
      and 20 < at_faf["need_deg"] < 22, "right at a gate the next one is the aim - the dive never drops to 0 "
      "(%.1f, %.1f)" % (at_gate["need_deg"], at_faf["need_deg"]))
glide = approach.solve(south(20000, 13000), t, R)
check(glide["phase"] == "glide" and glide["gate"] == "faf" and glide["state"] == "high"
      and abs(glide["need_deg"] - math.degrees(math.atan2(13000 - approach.FAF_ALT_M, 12000))) < 0.01,
      "20 km at 13 km: high in the glide, dive %.0f to the final approach fix" % glide["need_deg"])
steep = approach.solve(south(20000, 30000), t, R)
check(steep["state"] == "steep" and steep["need_deg"] > approach.MAX_DIVE_DEG, "20 km at 30 km: too high - extend")
low = approach.solve(south(20000, 5000), t, R)
check(low["state"] == "low" and low["dev_m"] < -4000, "20 km at 5 km: low")
check(approach.solve(south(20000, 9840 * 1.15), t, R)["state"] == "on", "within a fifth of the asked height: on")
fin = approach.solve(south(5000, approach.profile_alt(5000)), t, R)
check(fin["state"] == "on" and fin["phase"] == "approach" and fin["slope_deg"] == 20 and fin["gate"] == "pads"
      and abs(fin["need_deg"] - 20) < 0.1, "5 km at 1.8 km: on the 20-degree final, the pads next")
check(approach.solve(south(1500, 900), t, R)["state"] == "final", "under 2 km: final")
check(approach.solve(south(50000, None), t, R)["state"] == "unknown", "no altitude: not known")
west = approach.solve(south(20000, 2000, heading=270.0), t, R)
check(abs(west["turn"] - 90) < 1, "flying west to a settlement in the north: turn right 90")
far = approach.solve(south(640000, 90000, heading=20.0), t, R)
check(far is not None and far["state"] == "coarse" and far["dev_m"] is None and far["need_deg"] is None,
      "640 km out: coarse, no judgement")
check(abs(far["target_alt_m"] - 113763) < 5 and abs(far["turn"] + 20) < 1, "the profile begins at 200 km, ~114 km up")
cl = approach.lines(far, 20.0, COL)
check(cl[2] == ("PATH FROM 200 km AT ~114 km", COL["dim"]) and "640 km" in cl[1][0] and len(cl) == 3,
      "coarse lines: %r" % cl)
check(approach.solve(south(201000, 114000), t, R)["state"] == "coarse"
      and approach.solve(south(199000, 113000), t, R)["state"] == "on", "coarse beyond 200 km, fine within")
for pos, what in ((south(5100000, 300000), "farther than 5000 km"), (south(5000, 0, landed=True), "landed"),
                  (south(5000, 0, docked=True), "docked"), (south(500, 2, mode="srv"), "in the SRV"),
                  (south(5000, 500, lat=None), "no position")):
    check(approach.solve(pos, t, R) is None, "quiet: %s" % what)
check(approach.solve(south(5000, 500), None, R) is None and approach.solve(south(5000, 500), t, 0) is None,
      "quiet without target or radius")

print("ground speed and sink rate")
tr = approach.Track()
tr.feed(south(6000, 2300), R, 100.0)
check(tr.speed(100.0) is None, "one fix: no speed yet")
tr.feed(south(5990, 2295), R, 100.3)
check(tr.speed(100.3) is None, "a fix after 0.3 s waits for the next")
tr.feed(south(5600, 2200), R, 102.0)
sp = tr.speed(102.0)
check(sp is not None and abs(sp["gs"] - 200) < 1 and abs(sp["sink"] - 50) < 0.5,
      "400 m and 100 m down in 2 s: 200 m/s over ground, sinking 50 m/s (%r)" % sp)
tr.feed(south(5200, 2100), R, 104.0)
check(abs(tr.speed(104.0)["gs"] - 200) < 1, "steady: still 200 m/s")
check(tr.speed(104.0 + approach.Track.STALE_S + 1) is None, "an old value is not given")
tr.feed(south(5000, 2000), R, 120.0)
check(tr.speed(120.0) is None, "a gap over 10 s starts over")
tr.feed(dict(south(4800, 1900), body="Elsewhere"), R, 121.0)
check(tr.speed(121.0) is None and tr.last["body"] == "Elsewhere", "another body starts over")
tr.feed(south(4600, None), R, 122.0)
check(tr.last is None, "no altitude: nothing kept")
fs = approach.solve(south(5000, approach.profile_alt(5000)), t, R, {"gs": 200.0, "sink": 50.0})
check(abs(fs["sink_ask_ms"] - 200 * tan(20)) < 0.1 and fs["gs_ms"] == 200 and fs["sink_ms"] == 50,
      "on the 20-degree final at 200 m/s the dive asks 73 m/s sink (ground speed x tan)")
check(approach.solve(south(20000, 5000), t, R, {"gs": 200.0, "sink": 0.0})["sink_ask_ms"] is None,
      "low: no sink asked - hold the altitude")

print("the overlay lines")
ls = approach.lines(glide, 300.0, COL)
check(len(ls) == 4 and all(len(text) <= approach.LINE_MAX for text, _c in ls), "four lines, 44 wide: %r" % ls)
check(ls[0] == ("APPROACH Demolition Unlimited", COL["head"]), "the name")
check(ls[1][0].startswith("GLIDE 30 DEG") and "20.0 km" in ls[1][0] and "brg 000" in ls[1][0], "phase, slope, distance")
check(ls[2] == ("ALT ~13.0 km / 9.8 km  HIGH +3.2 km", COL["warn"]), "high: altitude, asked altitude, amber")
check(ls[3] == ("NEXT FAF 2.9 km AT 8.0 km  DIVE 40", COL["data"]), "the next gate and the dive to it")
sl = approach.lines(steep, 0, COL)
check(sl[2][0].endswith("TOO HIGH - EXTEND") and sl[3][1] == COL["warn"], "too high: extend, amber %r" % sl[2:])
ll = approach.lines(low, 0, COL)
check(ll[2][0].endswith("LOW - HOLD ALT") and ll[3][0].endswith("HOLD ALT"), "low: hold the altitude %r" % ll[2:])
on = approach.lines(res, 0, COL)
check(on[1][0].startswith("ORBIT 30 DEG") and on[2][0].endswith("ON PATH") and on[2][1] == COL["data"]
      and on[3][0] == "NEXT GLIDE 25.0 km AT 46.3 km  DIVE 30", "on the path in orbital cruise: %r" % on[1:])
fl = approach.lines(fs, 0, COL)
check(fl[1][0].startswith("APPR 20 DEG") and fl[3][0] == "NEXT PADS  DIVE 20"
      and fl[4] == ("SINK 50 m/s ASK 73 m/s  GS 200 m/s", COL["dim"]), "the final with speed: %r" % fl[1:])
fast = approach.lines(approach.solve(south(30000, approach.profile_alt(30000)), t, R,
                                     {"gs": 1500.0, "sink": 820.0}), 0, COL)
check(fast[4][0] == "SINK 820 m/s ASK 866 m/s  GS 1.5 km/s", "fast in the glide: km/s %r" % fast[4:])
fin = approach.lines(approach.solve(south(1500, 900), t, R, {"gs": 80.0, "sink": 10.0}), 0, COL)
check(fin == fin[:2] + [("FINAL - PADS AHEAD", COL["head"])], "final: no gate, no sink line")
check(all(ord(ch) < 128 for text, _c in ls + fl for ch in text), "plain characters only (overlay fonts differ)")
check(approach.lines(None) == [], "nothing to show: no lines")
u = approach.unknown_line("A Very Long Settlement Name Indeed", COL)
check(len(u) == 1 and len(u[0][0]) <= approach.LINE_MAX and u[0][0].endswith("not known yet") and u[0][1] == COL["dim"],
      "a place not known yet: one pale line %r" % u)
check(approach.glide_note(True, 24800, res).startswith("approach | glide began at 24.8 km altitude, 50.0 km from "
                                                       "Demolition Unlimited (profile: glide gate 25.0 km at 46.3 km")
      and approach.glide_note(False, None, None) == "approach | glide ended at ? altitude", "the glide log lines")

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


def status(m, alt, flags=IN_SHIP, dest=DEST, flags2=0):
    p = south(m, alt, heading=10.0)
    e = {"timestamp": "2026-12-17T19:17:00Z", "event": "Status", "Flags": flags, "Flags2": flags2,
         "Latitude": p["lat"], "Longitude": p["lon"], "Altitude": alt, "Heading": 10,
         "BodyName": "Makalu", "PlanetRadius": R}
    if dest:
        e["Destination"] = dest
    ST._nav_shown = 0.0
    journal._surface_status(e)
    return c.nav()


shown = status(30000, 30000)
check(shown[:1] == ["APPROACH Demolition Unlimited"] and " HIGH " in shown[2] + " ", "on the way down: %r" % shown[:4])
check(any(s == "PATH FROM 200 km AT ~114 km" for s in status(640000, 90000)), "640 km out: the coarse line")
ST.approach_track.reset()
ST.approach_track.feed(south(10400, 4300), R, time.time() - 2.0)
shown = status(10000, 4066)
check(shown[2].endswith("ON PATH") and shown[4].startswith("SINK 117 m/s ASK ") and shown[4].endswith("GS 200 m/s"),
      "10 km at 4.1 km after 400 m in 2 s: on the path, the sink line %r" % shown[2:5])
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

print("the glide in the log")
seen = []


class Grab(logging.Handler):
    def emit(self, record):
        seen.append(record.getMessage())


journal.logger.addHandler(Grab())
journal.logger.setLevel(logging.DEBUG)
ST._glide = False
status(40000, 24000, flags=IN_SHIP | (1 << 4), flags2=approach.GLIDE_BIT)
status(39000, 23000, flags2=approach.GLIDE_BIT)
status(9000, 3100)
glides = [m for m in seen if m.startswith("approach | glide")]
check(len(glides) == 2 and glides[0].startswith("approach | glide began at 24.0 km altitude")
      and glides[1].startswith("approach | glide ended at 3.1 km altitude, 9.0 km from Demolition Unlimited"),
      "glide begins and ends logged once each: %r" % glides)

print("approach aid: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
