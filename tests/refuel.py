# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS2 (5.4.0): the pad size of a ship and the refuel points (refuel.py, pure).

    python tests/refuel.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import deepspace as ds, refuel  # noqa: E402
import fixture_1012 as fx  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


NOW, HERE = fx.NOW, fx.HERE

print("pad_for")
for ship in ("panthermkii", "type9", "type9_military", "anaconda", "cutter", "federation_corvette", "belugaliner",
             "empire_trader", "type7"):     # final review C1: Imperial Clipper and Type-7 need an L pad
    check(refuel.pad_for(ship) == "L", "%s: L" % ship)
check(refuel.pad_for("python") == "M" and refuel.pad_for("krait_mkii") == "M", "python, krait_mkii: M")
check(refuel.pad_for("sidewinder") == "S", "sidewinder: S")
check(refuel.pad_for("PantherMkII") == "L", "case does not matter")
check(refuel.pad_for("mandalay") == "M" and refuel.pad_for("type8") == "M", "mandalay, type8: M")
check(refuel.pad_for("dolphin") == "S" and refuel.pad_for("smallcombat01_nx") == "S", "dolphin, kestrel mk ii: S")
check(refuel.pad_for("explorer_nx") == "L", "explorer_nx: L")
check(refuel.pad_for("mediumtransport01") == "M", "mediumtransport01 (Lynx Highliner): M")
check(refuel.pad_for("lakonminer") == "M" and refuel.pad_for("explorer_nx") == "L"
      and "explorer_nx" in refuel.SHIP_PAD, "Type-11 Prospector: M; Caspian Explorer: L, named - not by the fallback")
check(refuel.pad_for(None) == "L" and refuel.pad_for("brand_new_ship") == "L", "unknown ship: L")

print("max_pad")
check(refuel.max_pad(fx.ROCK["LandingPads"], "AsteroidBase") == "L", "rock pads: L")
check(refuel.max_pad(fx.OUTPOST["LandingPads"], "Outpost") == "M", "outpost pads: M")
check(refuel.max_pad(None, "Outpost") == "M", "outpost by type: M")
check(refuel.max_pad(None, "Drake-Class Carrier") == "L" and refuel.max_pad(None, "FleetCarrier") == "L",
      "carriers by type: L")
check(refuel.max_pad(None, "OnFootSettlement") is None, "settlement: unknown")
check(refuel.max_pad({"large_pads": 0, "medium_pads": 3}, "Coriolis Starport") == "M", "counts beat the type")

check(refuel.max_pad({"Small": 0, "Medium": 0, "Large": 0}, "Outpost") is None, "all counts 0: None")
check(refuel.max_pad({"has_large_pad": True}, None) == "L", "has_large_pad True: L")
check(refuel.max_pad({"has_large_pad": False}, "Outpost") == "M", "has_large_pad False, outpost: M")
check(refuel.max_pad({"has_large_pad": False}, "Coriolis Starport") is None, "has_large_pad False, other: None")
check(refuel.max_pad({}, "Outpost") == "M" and refuel.max_pad({}, "Orbis Starport") == "L", "empty dict: the type")

print("point_from_docked")
rock = refuel.point_from_docked(fx.ROCK, (31.0, 0.0, 0.0))
check(rock["refuel"] is True and rock["pad"] == "L" and rock["kind"] == "station", "rock: refuel, L, station")
check(rock["source"] == "journal" and rock["x"] == 31.0 and rock["market_id"] == 3001, "rock: journal, position, market")
check(refuel.point_from_docked(fx.CARRIER, (12.0, 0.0, 0.0))["kind"] == "carrier", "carrier: kind carrier")
check(refuel.point_from_docked({"event": "Docked", "StationName": "Old", "StationType": "Outpost"}, None)["market_id"]
      is None, "no MarketID: market_id None")
check(refuel.point_from_docked(dict(fx.ROCK, StationServices=["dock", "repair"]), None)["refuel"] is False,
      "no refuel service: refuel False")
check(refuel.point_from_docked({"event": "Location"}, None) is None, "not a Docked: None")

print("points_from_events")
evs = fx.docked_events()
pts = refuel.points_from_events(evs)
check(sorted(p["name"] for p in pts) == ["Fixture Post", "Fixture Rock", "X1X-11X"], "three points")
later = dict(fx.ROCK, timestamp=fx.iso(NOW - 3600), LandingPads={"Small": 1, "Medium": 1, "Large": 0})
pts = refuel.points_from_events(evs + [later])
one = [p for p in pts if p["name"] == "Fixture Rock"]
check(len(one) == 1 and one[0]["ts"] == NOW - 3600 and one[0]["pad"] == "M", "newer Docked at the same market wins")
lost = dict(fx.ROCK, SystemAddress=9999, MarketID=77, StationName="No Position")
check(all(p["name"] != "No Position" for p in refuel.points_from_events(evs + [lost])),
      "a Docked in a system with no StarPos seen is dropped")

print("time stamps")
check(refuel._epoch("2026-12-10 18:41:19+00") == refuel._epoch("2026-12-10T18:41:19Z") == NOW - 1152, "Spansh stamp with a space")
check(refuel._epoch("nonsense") is None and refuel._epoch(None) is None, "unreadable stamp: None")

print("favourites")
fav = refuel.points_from_favourites(fx.FAVS, "F1")
byname = {p["name"]: p for p in fav}
check(set(byname) == {"Y2Y-22Y", "Z3Z-33Z"}, "two carriers")
check(refuel.usable(byname["Y2Y-22Y"], "L", NOW), "Y2Y (all): usable")
check(not refuel.usable(byname["Z3Z-33Z"], "L", NOW), "Z3Z (squadron): not usable")
check(refuel.points_from_favourites([], "F1") == [] and refuel.points_from_favourites(fx.FAVS, "nobody") == []
      and refuel.points_from_favourites({"commanders": {"F1": {"online": 5}}}, "F1") == [],
      "bad shape or missing commander: []")
y2y = {"system": "Fixture E", "pos": [3, 4, 5], "ts": fx.iso(NOW - 3600), "services": ["refuel"]}
lookup = {"online": {"found": True, "docking_access": "all"}}
enriched = {"commanders": {"F1": {"online": {"Y2Y-22Y": y2y}, "favourites": {"Y2Y-22Y": lookup}}}}
got = refuel.points_from_favourites(enriched, "F1")
check(len(got) == 1 and got[0]["access"] == "all" and refuel.usable(got[0], "L", NOW),
      "a favourite's stored lookup adds the docking access")

print("final review M11: one rule for the points once each, no dead code")
a = {"market_id": 7001, "name": "Q1Q-11Q", "kind": "carrier", "source": "journal"}
b = {"market_id": None, "name": "q1q-11q", "kind": "carrier", "source": "Spansh"}
st_a = {"market_id": None, "id64": 5, "name": "Same Name", "kind": "station"}
st_b = {"market_id": None, "id64": 6, "name": "Same Name", "kind": "station"}
got = refuel.unique_points([a, b, st_a, st_b, dict(st_a)])
check([p["source"] for p in got if p["kind"] == "carrier"] == ["journal"] and len(got) == 3,
      "unique_points: one carrier by callsign in any case (the first), two stations of the same name: %s" % got)
check(not hasattr(refuel.AskGate, "due") and not hasattr(refuel.AskGate, "mark"), "AskGate: take only")
check(list(__import__("inspect").signature(refuel.points_from_favourites).parameters) == ["data", "fid"],
      "points_from_favourites(data, fid): no unused now")

print("stop_and_text")
rock["dist"] = 31.0
check(refuel.stop_for(5, rock) is None, "5 jumps left: no stop yet")
st = refuel.stop_for(2, rock)
check(st is not None and "(L pad)" in st["reason"] and st["name"] == "Fixture A", "2 jumps left: stop, reason says pad")
check(refuel.stop_for(None, rock) is None and refuel.stop_for(1, None) is None, "unknown jumps or no point: None")
check(refuel.point_text(rock, NOW) == "Fixture Rock in Fixture A 31 ly (L pad)", "point_text")
online = dict(byname["Y2Y-22Y"], ts=NOW - 3 * 3600 - 10, dist=25.0)
check(refuel.point_text(online, NOW).endswith("(L pad, Spansh 3 h ago)"), "online point: ends with its age")
# review M2: a Spansh station shows the age of the answer (checked), a carrier the age of its sighting (ts)
sp_station = {"name": "Spansh Port", "system": "Fixture G", "kind": "station", "pad": "L", "source": "Spansh",
              "dist": 30.4, "ts": NOW - 10 * 3600, "checked": NOW - 3 * 3600 - 10}
check(refuel.point_text(sp_station, NOW).endswith("(L pad, Spansh 3 h ago)"), "online station: the answer's age")
check(refuel.point_text(dict(sp_station, checked=None), NOW).endswith("(L pad, Spansh 10 h ago)"),
      "online station without checked: its ts")
check(refuel.point_text(dict(online, checked=NOW - 600), NOW).endswith("(L pad, Spansh 3 h ago)"),
      "online carrier: the age of its sighting, not of the answer")
check(refuel.online_points([(NOW - 3600, '[{"name": "A", "ts": 1.0}]')], NOW)[0]["checked"] == NOW - 3600,
      "online_points carries checked")

print("pad_fit_panther_never_outpost")
allpts = refuel.points_from_events(evs)
near = refuel.nearest(allpts, HERE, 220, "L", NOW)
check([p["name"] for p in near] == ["Fixture Rock"], "L ship: only the rock (outpost M, carrier 10 days old)")
check(near and near[0]["dist"] == 31.0, "rock at 31.0 ly")
check("Fixture Post" in [p["name"] for p in refuel.nearest(allpts, HERE, 220, "M", NOW)], "an M ship may use the outpost")
unknown = dict(rock, name="Mystery", pad=None)
check(not refuel.fits(unknown, "S") and refuel.nearest([unknown], HERE, 220, "S", NOW) == [],
      "unknown pad: never recommended")

print("carrier_stale_and_access")
car = refuel.point_from_docked(dict(fx.CARRIER, timestamp=fx.iso(NOW - 10 * 86400)), (12.0, 0.0, 0.0))
check(not refuel.usable(car, "L", NOW), "carrier docked 10 days ago: not usable")
car["ts"] = NOW - 86400
check(refuel.usable(car, "L", NOW), "carrier docked 1 day ago: usable")
on = dict(byname["Y2Y-22Y"], access="squadronfriends")
check(not refuel.usable(on, "L", NOW), "access squadronfriends: not usable")
check(refuel.usable(dict(on, access="All"), "L", NOW), "access All: usable")
old = dict(car, ts=NOW - 40 * 86400)
check(refuel.usable(dict(old, own=True), "L", NOW) and not refuel.usable(old, "L", NOW),
      "the own carrier where it is now (flag own) is usable at any age; by name alone it is not")
check(not refuel.usable(dict(old, access="none", source="Spansh"), "L", NOW),
      "final review I2: a 40-day-old entry named like the own carrier, access none: not usable")
pts = [dict(car, name="X1X-11X"), dict(car, name="x1x-11x", source="Spansh"), dict(car, name="Q2Q-22Q")]
check([p["name"] for p in refuel.not_own(pts, "X1x-11x")] == ["Q2Q-22Q"] and refuel.not_own(pts, None) == pts,
      "not_own drops the own callsign's entries in any case")

print("nearest_limit")
many = [dict(rock, name="P%d" % i, x=float(i + 1), market_id=i) for i in range(15)]
got = refuel.nearest(many, HERE, 500, "L", NOW)
check(len(got) == 10 and [p["dist"] for p in got] == sorted(p["dist"] for p in got), "15 usable: 10, sorted")
check(len(refuel.nearest([dict(rock, x=100.0)], HERE, 100.0, "L", NOW)) == 1, "a point at exactly reach counts")
check(refuel.nearest([rock], None, 500, "L", NOW) == [] and refuel.nearest([rock], (0, 0, float("nan")), 500, "L", NOW)
      == [] and refuel.nearest([rock], (0, 0), 500, "L", NOW) == [], "no usable position: []")
check(len(refuel.nearest([dict(rock, x=100.5)], HERE, 100.0, "L", NOW)) == 0, "beyond reach: out")

print("ship_type")
fs = ds.FuelState()
check(fs.ship_type is None, "None until known")
fs.feed(fx.NX, "Cmdr")
fs.feed({"event": "ShipyardSwap", "ShipType": "panthermkii"}, "Cmdr")
fs.feed(fx.PANTHER, "Cmdr")
check(fs.ship_type == "panthermkii", "Loadout: panthermkii")
fs.feed({"event": "LoadGame", "Ship": "Explorer_NX", "ShipID": 7}, "Cmdr")
check(fs.ship_type == "explorer_nx", "LoadGame: lower case")

print("FAILED: %d" % fails if fails else "all ok")
sys.exit(1 if fails else 0)
