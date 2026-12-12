# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Test-only fixture: the 10.12.2026 Panther sequence (NS2-NS6), built from the
concept and the loadouts of tests/no_scoop.py. Made-up names; no user file.

A Panther Mk II (128 t, 44.1 ly, no fuel scoop) at HERE with 5 jumps of fuel
left, a rock, an outpost and a carrier around it, a route of six systems and
canned Spansh rows.
"""
import calendar
import time

from SHBOXSEARCH import deepspace as ds

NX = {"event": "Loadout", "Ship": "explorer_nx", "ShipID": 7, "UnladenMass": 600.0, "MaxJumpRange": 68.3,
      "FuelCapacity": {"Main": 176.0, "Reserve": 1.14},
      "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"},
                  {"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}]}
PANTHER = {"event": "Loadout", "Ship": "panthermkii", "ShipID": 9, "UnladenMass": 1100.0, "MaxJumpRange": 44.1,
           "FuelCapacity": {"Main": 128.0, "Reserve": 1.11},
           "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5"},
                       {"Slot": "Slot01_Size8", "Item": "int_cargorack_size8_class1"}]}

NOW = calendar.timegm((2026, 12, 10, 19, 0, 31))      # the moment of the 5-jump warning
HERE = (0.0, 0.0, 0.0)
LONG = "Fixture Thirty Char System Nam"               # 30 characters
SERVICES = ["dock", "autodock", "commodities", "refuel", "repair", "rearm"]


def iso(ep):
    """Epoch seconds as the journal writes time."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ep))


def panther_fs(level=75.0):
    """The Panther's fuel state: 19 known jumps of 44 ly / 14.4 t, no scoop.
    Level 75 gives 5 jumps left, 30 gives 2, 75 + 26.4 (a RefuelAll) gives 7."""
    fs = ds.FuelState(capacity=128.0, level=level, max_jump=44.0, jumps=[(44.0, 14.4)] * 19)
    fs.scoop = False
    fs.ship_type = "panthermkii"
    return fs


def _location(name, id64, pos, ts):
    return {"timestamp": iso(ts), "event": "Location", "StarSystem": name, "SystemAddress": id64,
            "StarPos": list(pos)}


def _docked(name, kind, system, id64, mid, pads, ts, services=SERVICES):
    e = {"timestamp": iso(ts), "event": "Docked", "StationName": name, "StationType": kind,
         "StarSystem": system, "SystemAddress": id64, "MarketID": mid, "StationServices": list(services)}
    if pads is not None:
        e["LandingPads"] = pads
    return e


def _pair(system, id64, pos, ts, *docked):
    return [_location(system, id64, pos, ts - 5)] + list(docked)


_T = NOW - 3 * 86400
ROCK = _docked("Fixture Rock", "AsteroidBase", "Fixture A", 1001, 3001, {"Small": 4, "Medium": 4, "Large": 2}, _T)
OUTPOST = _docked("Fixture Post", "Outpost", "Fixture B", 1002, 3002, {"Small": 2, "Medium": 4, "Large": 0}, _T + 60)
CARRIER = _docked("X1X-11X", "FleetCarrier", "Fixture C", 1003, 3003, None, NOW - 10 * 86400)

POS = {"Fixture A": (31.0, 0.0, 0.0), "Fixture B": (10.0, 0.0, 0.0), "Fixture C": (12.0, 0.0, 0.0)}


def docked_events():
    """Location + Docked pairs for ROCK, OUTPOST and CARRIER (each Docked after its own Location)."""
    out = []
    for d in (ROCK, OUTPOST, CARRIER):
        ts = int(calendar.timegm(time.strptime(d["timestamp"], "%Y-%m-%dT%H:%M:%SZ")))
        out += _pair(d["StarSystem"], d["SystemAddress"], POS[d["StarSystem"]], ts, d)
    return out


ROUTE = [("R%d" % i, (40.0 * i, 0.0, 0.0)) for i in range(1, 7)]

# more than 20 ly from every route point, but within safe range of HERE
BEHIND_POS = (-35.0, 0.0, 0.0)
BEHIND = _docked("Fixture Behind", "Orbis", "Fixture D", 1004, 3004, {"Small": 9, "Medium": 9, "Large": 4}, _T)


def behind_events():
    """The BEHIND station's Location + Docked."""
    ts = int(calendar.timegm(time.strptime(BEHIND["timestamp"], "%Y-%m-%dT%H:%M:%SZ")))
    return _pair("Fixture D", 1004, BEHIND_POS, ts, BEHIND)


FAVS = {"commanders": {"F1": {"favourites": {}, "markets": {}, "online": {
    "Y2Y-22Y": {"system": "Fixture E", "id64": 1005, "pos": [25.0, 0.0, 0.0], "ts": iso(NOW - 2 * 86400),
                "access": "all", "services": ["refuel", "repair"], "checked": iso(NOW - 86400)},
    "Z3Z-33Z": {"system": "Fixture F", "id64": 1006, "pos": [0.0, 20.0, 0.0], "ts": iso(NOW - 2 * 86400),
                "access": "squadron", "services": ["refuel", "repair"], "checked": iso(NOW - 86400)}}}}}


def spansh_rows():
    """Canned Spansh station rows for NS4."""
    base = {"services": [{"name": "Refuel"}], "updated_at": iso(NOW - 3 * 3600) + "+00:00"}
    return [
        dict(base, name="Spansh Port", system_name="Fixture G", system_x=30.0, system_y=0.0, system_z=5.0,
             type="Orbis Starport", large_pads=3),
        dict(base, name="Spansh Post", system_name="Fixture H", system_x=20.0, system_y=0.0, system_z=0.0,
             type="Outpost", large_pads=0, medium_pads=2),
        dict(base, name="Spansh Unknown", system_name="Fixture I", system_x=10.0, system_y=5.0, system_z=0.0,
             type="Settlement"),
        dict(base, name="S4S-44S", system_name="Fixture J", system_x=40.0, system_y=0.0, system_z=0.0,
             type="Drake-Class Carrier", carrier_docking_access="all"),
        dict(base, name="S5S-55S", system_name="Fixture K", system_x=45.0, system_y=0.0, system_z=0.0,
             type="Drake-Class Carrier", carrier_docking_access="squadronfriends"),
    ]
