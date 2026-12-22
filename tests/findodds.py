# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
FX3 (5.0): the chance of a find (findodds) and its V0 loop (findlog): the
counting leans on broader cells, the first arrival keeps one prediction
from what was known before (not spoilt by the arrival star's scan that
follows the jump), a revisit keeps none, and the calibration sets the kept
predictions against what the scans showed.

    python tests/findodds.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import findlog, findodds, state  # noqa: E402
from SHBOXSEARCH.procgen import MASSCODES, parse_name  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


print("mass code and star groups")
for n in ("Synuefe WD-G b44-0", "Synuefe XT-Q c21-13", "Pyroifoo AA-A h0", "Col 285 Sector AB-C d1-23",
          "Eol Prou RS-T d3-94", "Shinrarta Dezhra", "HIP 22961", "Sol", "Wregoe ZE-B c28-0", ""):
    p = parse_name(n)
    want = MASSCODES[p.mc] if p else "named"
    check(findodds.kind_of(n) == want, "%r -> %s (procgen says %s)" % (n, findodds.kind_of(n), want))
for sc, g in (("M", "M"), ("K", "K"), ("G", "FG"), ("F", "FG"), ("B", "OBA"), ("A", "OBA"), ("T", "LTY"),
              ("Y", "LTY"), ("TTS", "rest"), ("DA", "rest"), ("N", "rest"), ("MS", "rest"), (None, "")):
    check(findodds.star_group(sc) == g, "star %r -> %s" % (sc, g))

print("counting leans on broader cells")
empty = findodds.FindOdds()
p0 = empty.predict("Synuefe WD-G b44-0", "M", "unchecked")
check(abs(p0["p"] - findodds.PRIOR["pg"]) < 1e-9 and p0["n"] == 0 and p0["why"] == "prior",
      "no data: the prior %.2f (got %.3f, %s)" % (findodds.PRIOR["pg"], p0["p"], p0["why"]))
check(p0["low"] <= p0["p"] <= p0["high"], "the range holds the chance")
named = empty.predict("Shinrarta Dezhra", "K", "inhabited")
check(abs(named["p"] - findodds.PRIOR["named"]) < 1e-9, "named systems have their own prior")
m = findodds.FindOdds()
for i in range(40):                       # b + M pays one in two, everything else never
    m.add("b", "M", "", i % 2 == 0)
    m.add("c", "T", "", False)
pb = m.predict("Synuefe WD-G b44-0", "M")
pc = m.predict("Synuefe XT-Q c21-13", "T")
check(0.35 < pb["p"] < 0.55 and pb["n"] == 40, "b/M learnt from 40: %.2f" % pb["p"])
check(pc["p"] < 0.05, "c/T never paid: %.3f" % pc["p"])
check(pb["learnt"] == 80, "learnt from all 80 visits")
pk = m.predict("Synuefe GV-D b45-4", "K")
check(0.2 < pk["p"] < pb["p"] and pk["why"] == "pg/?/b",
      "b/K without data leans on b: %.2f (%s)" % (pk["p"], pk["why"]))
lv = m.predict("Synuefe WD-G b44-0", "M", "checked")
check(abs(lv["p"] - pb["p"]) < 1e-9, "a level without data changes nothing")
check(pb["high"] - pb["low"] < p0["high"] - p0["low"], "more data, narrower range")
print("S2+: the data level counts on its own, across all kinds")
lm = findodds.FindOdds()
for i in range(40):                       # b/M one in two, old visits without a level
    lm.add("b", "M", "", i % 2 == 0)
for i in range(5):                        # "in no database": every visit a find
    lm.add("c", "K", "checked", True)
for i in range(70):                       # "known": one in ten
    lm.add("d", "G", "known", i % 10 == 0)
f_chk, f_kn = lm.level_factor("checked"), lm.level_factor("known")
check(f_chk > 2.0 and f_kn < 1.0 and lm.level_factor("unchecked") == 1.0 and lm.level_factor("") == 1.0,
      "checked x%.2f, known x%.2f, a level without visits x1" % (f_chk, f_kn))
base = lm.predict("Synuefe WD-G b44-0", "M")
chk = lm.predict("Synuefe WD-G b44-0", "M", "checked")
want = base["p"] * f_chk / (1 - base["p"] + base["p"] * f_chk)
check(abs(chk["p"] - want) < 1e-9 and base["p"] < chk["p"] < 1.0 and "level" in chk["why"],
      "b/M in no database: %.2f, not %.2f - the level reaches the prediction (%s)" % (chk["p"], base["p"], chk["why"]))
hm = findodds.FindOdds()
for i in range(60):                       # above the plane one in four, near it never
    hm.add("c", "K", "", i % 4 == 0, "high")
    hm.add("c", "K", "", False, "low")
hi_, lo_ = hm.predict("Synuefe XT-Q c21-13", "K", "", 250.0), hm.predict("Synuefe XT-Q c21-13", "K", "", -40.0)
check(hi_["height"] == "high" and lo_["height"] == "low" and hi_["p"] > 0.18 > 0.03 > lo_["p"],
      "height splits: above %.2f, near the plane %.3f" % (hi_["p"], lo_["p"]))
nb = hm.predict("Synuefe GV-D b45-4", "M", "", 300.0)
check(0.1 < nb["p"] < hi_["p"] and nb["why"] == "pg/high", "b/M above the plane leans on 'high': %.2f (%s)"
      % (nb["p"], nb["why"]))
check(findodds.height_band(None) == "?" and findodds.height_band(-100.0) == "high", "height bands")

print("V0: the first arrival keeps one prediction")
ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
ST.db.set_commander("F1", "Cmdr")
T = "2027-01-15T08:%02d:00Z"


def jump(minute, name, sid, pos, star="M"):
    e = {"event": "FSDJump", "timestamp": T % minute, "StarSystem": name, "SystemAddress": sid,
         "StarPos": list(pos), "StarClass": star}
    ST.db.ingest_journal_event(e)
    return e


def scan(minute, name, sid, body, discovered, ls=0.0):
    ST.db.ingest_journal_event({"event": "Scan", "timestamp": T % minute, "ScanType": "AutoScan",
                                "StarSystem": name, "SystemAddress": sid, "BodyID": body,
                                "BodyName": name if not body else "%s %d" % (name, body), "StarType": "M",
                                "DistanceFromArrivalLS": ls, "WasDiscovered": discovered})


def all_found(minute, name, sid, count):
    ST.db.ingest_journal_event({"event": "FSSAllBodiesFound", "timestamp": T % minute, "SystemName": name,
                                "SystemAddress": sid, "Count": count})


A, B = "Synuefe WD-G b44-0", "Synuefe GV-D b45-4"
started = []
findlog.threading = type("T", (), {"Thread": lambda **kw: started.append(kw) or type(
    "X", (), {"start": lambda self: None})()})
e = jump(0, A, 101, (500.0, -140.0, -115.0))
findlog.on_jump(e)
check(len(started) == 1, "first arrival: the prediction goes to a worker thread")
scan(1, A, 101, 0, True)                  # the arrival star's scan lands before the worker runs
pred = findlog.keep_prediction(started[0]["args"][0])
row = ST.db.cx.execute("SELECT * FROM find_log WHERE sys_id64=101").fetchone()
check(pred is not None and row is not None, "kept although the arrival star was scanned meanwhile")
check(row is not None and row["kind"] == "b" and row["star"] == "M" and row["level"] == "unchecked"
      and row["height"] == "high", "kind b, star M, level unchecked (no database asked), above the plane")
check(row is not None and abs(row["p"] - findodds.PRIOR["pg"]) < 1e-9, "nothing learnt yet: the prior")
scan(2, A, 101, 1, False, 500.0)          # a find
all_found(3, A, 101, 2)
check(findlog.keep_prediction(started[0]["args"][0]) is None, "a second prediction for A is not kept")
started.clear()
findlog.on_jump(jump(4, A, 101, (500.0, -140.0, -115.0)))
check(len(started) == 1 and started[0]["target"] is findlog.refresh,
      "a revisit (own scans there) predicts nothing, only counts the model again")
started.clear()
findlog.on_jump(jump(5, B, 102, (505.0, -200.0, -103.0)))
pb = findlog.keep_prediction(started[0]["args"][0])
check(pb is not None and pb["learnt"] == 1 and pb["p"] > findodds.PRIOR["pg"],
      "B learns from A's find: %.2f from %s visit" % (pb["p"] if pb else -1, pb["learnt"] if pb else "?"))
scan(6, B, 102, 0, True)

print("calibration: predictions against scans")
q = lambda s, a: ST.db.cx.execute(s, a).fetchall()  # noqa: E731
cal = findodds.calibration(q)
check(cal["logged"] == 2 and cal["waiting"] == 1, "2 kept, B waits for a completed FSS (%s)" % cal)
b1 = cal["bands"][findodds.band(findodds.PRIOR["pg"])]
check(b1["n"] == 1 and b1["hits"] == 1 and b1["rate"] == 1.0, "A's band: 1 of 1 found")
check(cal["learnt"] == 1 and cal["base"].get("pg") == {"n": 1, "hits": 1}, "base: procgen 1 of 1")
all_found(7, B, 102, 1)
cal = findodds.calibration(q)
check(cal["waiting"] == 0 and cal["learnt"] == 2, "B settled without a find")
check(sum(b["n"] for b in cal["bands"]) == 2, "both in the bands")
check(findodds.calibration(lambda s, a: (_ for _ in ()).throw(RuntimeError("no table")))["logged"] == 0,
      "no table: an empty calibration, no error")

print("FX4: the height hint on starting a sphere")
check(findlog.height_hint(-40.0) is None, "too few visits in both bands: no hint")
real_model = findodds.model
fake = findodds.FindOdds()
for i in range(60):
    fake.add("c", "K", "", i % 4 == 0, "high")       # 25 % off the plane
    fake.add("c", "K", "", i % 30 == 0, "low")       # 3 % near it
findodds.model = lambda q, skip=None: fake
h = findlog.height_hint(-78.0)
check(h is not None and abs(h["there"] - 0.25) < 1e-9 and h["n_here"] == 60,
      "near the plane, off-plane pays 8x: hint (%s)" % h)
check(h is not None and "3 %" in findlog.height_hint_text(h) and "25 %" in findlog.height_hint_text(h),
      "status line: %s" % (findlog.height_hint_text(h) if h else ""))
check(findlog.height_hint(-150.0) is None and findlog.height_hint(None) is None,
      "a sphere already off the plane, or no position: no hint")
even = findodds.FindOdds()
for i in range(60):
    even.add("c", "K", "", i % 10 == 0, "high")
    even.add("c", "K", "", i % 12 == 0, "low")
findodds.model = lambda q, skip=None: even
check(findlog.height_hint(-40.0) is None, "off-plane only a little better (10 vs 8 %): no hint")
findodds.model = real_model

print("5.6: finds stand together - the visits nearby")
nm = findodds.FindOdds()
for i in range(30):
    nm.add("b", "M", "known", i % 2 == 0, "low", (1500.0 + i, -50.0, -1100.0))       # the sphere: one in two
    nm.add("b", "M", "known", False, "low", (100.0 + i, -50.0, 0.0))                  # the bubble: none
near_, far_, no_ = (nm.predict("Synuefe WD-G b44-0", "M", "known", -50.0, q)
                    for q in ((1510.0, -40.0, -1110.0), (90.0, -40.0, 5.0), None))
check(near_["near"] == [15, 30] and 0.4 < near_["p"] < 0.55, "in the sphere: its own share decides (%.2f)" % near_["p"])
check(far_["near"] == [0, 30] and far_["p"] < 0.08, "where nothing was ever found: low (%.2f)" % far_["p"])
check(no_["near"] == [0, 0] and far_["p"] < no_["p"] < near_["p"], "no position: as before (%.2f)" % no_["p"])
check(near_["low"] <= near_["p"] <= near_["high"], "the range holds the chance")
check(findodds.reason(near_).startswith("15 of 30 visits nearby paid, near plane"), findodds.reason(near_))
check(findodds.reason({"why": "pg/low/b/M x level 2.10"}) == "near plane, mc b, M star",
      "the level factor stays out of the words (was 'M x level 2.10 star')")

print("FX5: the briefing's odds and their reason")
check(findodds.reason({"why": "prior"}) == "no own data yet", "prior: no own data yet")
check(findodds.reason({"why": "pg/high/b/M/checked"}) == "off-plane, mc b, M star, in no DB",
      "the deciding cell in words: %s" % findodds.reason({"why": "pg/high/b/M/checked"}))
check(findodds.reason({"why": "named/low"}) == "near plane" and findodds.reason({"why": "pg/?/c"}) == "mc c",
      "named / unknown height")
ST.find_model = None
check(findlog.odds_for("Synuefe XT-Q c21-13", "K", "known", 250.0) is None, "no model counted yet: no odds")
ST.find_model = hm
od = findlog.odds_for("Synuefe XT-Q c21-13", "K", "known", 250.0)
check(od is not None and abs(od["p"] - hi_["p"]) < 1e-9 and od["reason"] == "off-plane, mc c, K star",
      "odds from the counted model: %.2f, %s" % (od["p"] if od else -1, od["reason"] if od else ""))
started.clear()
findlog.refresh()
check(isinstance(ST.find_model, findodds.FindOdds) and ST.find_model.n == cal["learnt"],
      "refresh counts the settled visits (%s)" % getattr(ST.find_model, "n", None))
ST.find_model = None
ST.find_warming = False
findlog.warm()
findlog.warm()
check(len(started) == 1 and started[0]["target"] is findlog.refresh, "warm: counted once per session")
findlog.on_jump(jump(8, A, 101, (500.0, -140.0, -115.0)))
check(len(started) == 2 and started[1]["target"] is findlog.refresh, "a revisit refreshes the model")

print("5.1.1: the real journal order - StartJump names the star, FSDJump does not")
C = "Oochoxt KU-Q a114-0"                    # 28.11.: a brown dwarf (L), kept with no star
ST.db.ingest_journal_event({"event": "StartJump", "timestamp": T % 9, "JumpType": "Hyperspace",
                            "StarSystem": C, "SystemAddress": 103, "StarClass": "L"})
real = {"event": "FSDJump", "timestamp": T % 10, "StarSystem": C, "SystemAddress": 103,
        "StarPos": [600.0, -20.0, -100.0]}       # as the game writes it: no StarClass
ST.db.ingest_journal_event(real)
started.clear()
findlog.on_jump(real)
pc_ = findlog.keep_prediction(started[0]["args"][0]) if started else None
rc = ST.db.cx.execute("SELECT star FROM find_log WHERE sys_id64=103").fetchone()
check(pc_ is not None and pc_["star"] == "LTY" and rc is not None and rc["star"] == "LTY",
      "kept with the star from StartJump: %r" % (rc["star"] if rc else None))
check(findlog.star_class_before({"StarSystem": "Nowhere AA-A a0-0"}) is None,
      "a system the database does not know: no star, no error")
check(findlog.star_class_before({"StarSystem": C, "StarClass": "K"}) == "K",
      "a star class in the event itself wins")

print("N2 (5.6.0): the flight list, best chance of a find per ly first (option)")
from SHBOXSEARCH import survey  # noqa: E402
from SHBOXSEARCH.boxelplan import K_NEW, K_SCAN, Target  # noqa: E402


def tgt(name, kind, d, p=None):
    t = Target(name, kind, d)
    t.dist_origin, t.p = d, p
    return t


near_low, far_high, scan = tgt("near", K_NEW, 6.0, 0.05), tgt("far", K_NEW, 30.0, 0.9), tgt("scan", K_SCAN, 2.0)
q = [far_high, scan, near_low]
survey.order_flight(q, False)
check([t.name for t in q] == ["scan", "near", "far"], "the default: nearest first (%s)" % [t.name for t in q])
survey.order_flight(q, True)
check([t.name for t in q] == ["far", "near", "scan"],
      "value first: 0.9/30 before 0.05/6, a target without a chance last (%s)" % [t.name for t in q])
q = [tgt("a", K_NEW, 0.1, 0.1), tgt("b", K_NEW, 4.0, 0.12)]
survey.order_flight(q, True)
check([t.name for t in q] == ["b", "a"], "nearer than %.0f ly counts as that far" % survey.VALUE_MIN_LY)
ST.db.upsert("Oddsys AB-C a1-1", 10.0, -30.0, 10.0, source="Spansh")
odd = tgt("Oddsys AB-C a1-1", K_NEW, 10.0)
odd.x, odd.y, odd.z = 10.0, -30.0, 10.0
other = tgt("scan", K_SCAN, 3.0)
check(findlog.flight_odds([odd, other]) == 1 and odd.p is not None and 0.0 <= odd.p <= 1.0 and other.p is None,
      "flight_odds: a chance for each unvisited system, none for a scan task (%r)" % odd.p)

print("%d failure(s)" % fails)
sys.exit(1 if fails else 0)
