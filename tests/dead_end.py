# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SG1 (5.2.0): ONE-WAY? before a boosted jump - target boost, known systems
within normal range of the target ("~" where little is known), jumponium for
the way back, a carrier within 500 ly; the jumponium stock replayed from the
journal; only a single jump is checked."""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import deadend as de  # noqa: E402
import sysdb  # noqa: E402

PREMIUM = {"carbon": 3, "germanium": 2, "arsenic": 1, "niobium": 1, "yttrium": 1, "polonium": 1}
BASIC = {"carbon": 5, "vanadium": 2, "germanium": 4}


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return fh.read()


def boosts_and_injections():
    assert de.star_boost("N") == 4.0
    for d in ("D", "DA", "DAB", "DC", "DQ", "DCV"):
        assert de.star_boost(d) == 1.5, d
    for s in ("K", "M", "H", "TTS", "", None, "AeBe"):
        assert de.star_boost(s) is None, s
    assert de.injections(PREMIUM) == {"basic": 0, "standard": 0, "premium": 1}
    assert de.best_injection(PREMIUM) == ("premium", 2.0)
    assert de.best_injection(BASIC) == ("basic", 1.25)
    assert de.best_injection({}) is None


def _db():
    cx = sqlite3.connect(":memory:")
    cx.executescript(sysdb.SCHEMA)
    rows = [("Target", 0, 0, 0), ("Near One", 30, 0, 0), ("Far One", 140, 0, 0), ("Far Two", 0, 140, 0)]
    cx.executemany("INSERT INTO systems (name, x, y, z) VALUES (?,?,?,?)", rows)
    return cx


def neighbours_counted():
    cx = _db()
    assert de.neighbours(cx, (0, 0, 0), 50.0, skip="Target") == (1, 3)
    assert de.neighbours(cx, (0, 0, 0), 20.0, skip="Target") == (0, 1)
    assert de.neighbours(cx, (1000, 0, 0), 50.0) == (0, 0)


def verdicts():
    v = de.assess(40.0, 50.0, "K", None, None, {}, None)
    assert v["boosted"] is False and v["one_way"] is False and de.overlay_line(v) is None
    # 150 ly on a 50 ly ship: the way back needs x3
    v = de.assess(150.0, 50.0, "K", 0, 4, {}, None)
    assert v["one_way"] is True and v["level"] == "alert", v
    assert v["missing"][0] == "no known system in range" and "no jumponium for the way back" in v["missing"]
    assert v["missing"][-1] == "no known carrier within 500 ly"
    line = de.overlay_line(v)
    assert line == ("ONE-WAY? no known system in range", de.RED), line
    # little known around: "~", not a hard "yes"
    v = de.assess(150.0, 50.0, "K", 0, 0, {}, None)
    assert v["one_way"] is None and de.overlay_line(v)[0] == "ONE-WAY? ~ little known"
    # the target is a neutron star: a way out
    v = de.assess(150.0, 50.0, "N", 0, 4, {}, None)
    assert v["one_way"] is False and "target N boosts x4" in v["ok"]
    # known systems in range of the target
    v = de.assess(150.0, 50.0, "K", 2, 4, {}, None)
    assert v["one_way"] is False and v["ok"] == ["2 known systems in range"]
    # premium injection (x2) does not cover x3; basic covers x1.2
    v = de.assess(150.0, 50.0, "K", 0, 4, PREMIUM, None)
    assert v["one_way"] is True and "jumponium premium too weak (needs +200 %)" in v["missing"]
    v = de.assess(60.0, 50.0, "K", 0, 4, BASIC, None)
    assert v["one_way"] is False and v["ok"] == ["FSD injection basic covers the way back"]
    # a carrier within 500 ly softens it: still one-way, amber, the carrier named
    v = de.assess(150.0, 50.0, "K", 0, 4, {}, 320.0)
    assert v["one_way"] is True and v["level"] == "warn"
    assert de.overlay_line(v) == ("ONE-WAY? nothing in range, carrier 320 ly", de.AMBER)
    assert de.assess(150.0, 50.0, "K", 0, 4, {}, 620.0)["level"] == "alert"
    # no Materials event yet: say so, never "none"
    v = de.assess(150.0, 50.0, "K", 0, 4, None, None)
    assert "jumponium not known yet" in v["missing"] and "no jumponium for the way back" not in v["missing"]
    assert de.assess(None, 50.0, "K", 0, 0, {}, None) is None
    assert de.assess(10.0, 0, "K", 0, 0, {}, None) is None
    line = de.overlay_line(de.assess(400.0, 50.0, "K", 0, 4, None, 499.0))
    assert line and len(line[0]) <= 44


def stock_replay():
    r = de.RawStock()
    assert r.stock() is None
    r.feed("Materials", {"Raw": [{"Name": "carbon", "Count": 10}, {"Name": "iron", "Count": 50},
                                 {"Name": "germanium", "Count": 3}, {"Name": "vanadium", "Count": 1}]})
    assert r.stock() == {"carbon": 10, "germanium": 3, "vanadium": 1}, r.stock()
    r.feed("MaterialCollected", {"Category": "Raw", "Name": "vanadium", "Count": 2})
    r.feed("MaterialCollected", {"Category": "Manufactured", "Name": "carbon", "Count": 99})
    used = [{"Name": "carbon", "Count": 1}, {"Name": "vanadium", "Count": 1}, {"Name": "germanium", "Count": 1}]
    r.feed("Synthesis", {"Name": "FSD Basic", "Materials": used})
    r.feed("MaterialTrade", {"Paid": {"Material": "carbon", "Quantity": 6},
                             "Received": {"Material": "polonium", "Quantity": 1}})
    r.feed("EngineerCraft", {"Ingredients": [{"Name": "germanium", "Count": 1}]})
    r.feed("MaterialDiscarded", {"Category": "Raw", "Name": "vanadium", "Count": 1})
    assert r.stock() == {"carbon": 3, "germanium": 1, "vanadium": 1, "polonium": 1}, r.stock()


def wiring():
    j = read("journal.py")
    assert "oneway.RAW.feed(ev, entry)" in j, "every event feeds the jumponium stock"
    assert 'oneway.REMAINING = entry.get("RemainingJumpsInRoute")' in j
    assert "oneway.brief(info, row, id64)" in read("cockpit.py")
    o = read("oneway.py")
    assert "REMAINING > 1" in o and "netgate" not in o and "requests" not in o
    assert 'info.get("one_way")' in read("overlay.py")


def main():
    boosts_and_injections()
    neighbours_counted()
    verdicts()
    stock_replay()
    wiring()
    print("dead end (SG1): OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
