# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD: a synthetic Coriolis export and Loadout for the tests (invented names, no personal data)."""
import copy
import json

_PP_GRADES = {
    "1": {"components": {"Sulphur": 1}},
    "2": {"components": {"Conductive Components": 1, "Heat Conduction Wiring": 1}},
    "3": {"components": {"Conductive Components": 1, "Heat Conduction Wiring": 1, "Selenium": 1}},
    "4": {"components": {"Cadmium": 1, "Conductive Ceramics": 1, "Heat Dispersion Plate": 1}},
}


def _std(cls, rating, **extra):
    d = {"class": cls, "rating": rating, "enabled": True, "priority": 1}
    d.update(extra)
    return d


def _hp(group, cls, rating, mount, **extra):
    d = {"class": cls, "rating": rating, "enabled": True, "priority": 2, "group": group, "mount": mount}
    d.update(extra)
    return d


def _item(group, cls, rating, **extra):
    d = {"class": cls, "rating": rating, "enabled": True, "priority": 1, "group": group}
    d.update(extra)
    return d


EXPORT = {
    "$schema": "https://coriolis.io/schemas/ship-loadout/4.json#",
    "name": "Test Hawk (PvE)",
    "ship": "Kestrel Mk II",
    "references": [{"name": "Coriolis.io", "url": "https://coriolis.io/outfit/kestrel_mk_ii?code=TEST",
                    "shipId": "kestrel_mk_ii"}],
    "components": {
        "standard": {
            "bulkheads": "Military Grade Composite",
            "cargoHatch": {"enabled": True, "priority": 1},
            "powerPlant": _std(5, "A", blueprint={
                "fdname": "PowerPlant_Boosted", "grade": 4, "grades": copy.deepcopy(_PP_GRADES),
                "special": {"name": "Test Special", "edname": "special_powerplant_highcharge",
                            "components": {"Grid Resistors": 5, "Vanadium": 3}}}),
            "thrusters": _std(5, "A", name="MkII Agile Boost Thrusters"),
            "frameShiftDrive": _std(4, "A", name="Frame Shift Drive (SCO)"),
            "lifeSupport": _std(1, "A"),
            "powerDistributor": _std(5, "A"),
            "sensors": _std(2, "A"),
            "fuelTank": _std(4, "C"),
        },
        "hardpoints": [
            _hp("Plasma Accelerator", 3, "B", "Fixed"),
            _hp("Plasma Accelerator", 3, "B", "Fixed", name="Mk II Test Variant"),
            None,
            _hp("Multi-cannon", 1, "F", "Turret"),
        ],
        "utility": [
            _item("Shield Booster", 0, "A", blueprint={
                "fdname": "ShieldBooster_Resistive", "grade": 3,
                "grades": {"1": {"components": {"Phosphorus": 1}}, "2": {"components": {"Phosphorus": 1}},
                           "3": {"components": {"Phosphorus": 1, "Germanium": 1}}}}),
            _item("Point Defence", 0, "I"),
            None,
            _item("Heat Sink Launcher", 0, "I", name="Heat Sink Launcher"),
        ],
        "internal": [
            _item("Shield Generator", 5, "A"),
            _item("Shield Cell Bank", 3, "A"),
            _item("Hull Reinforcement Package", 4, "D"),
            _item("Cargo Rack", 2, "E"),
            None,
        ],
    },
    "stats": {"unladenMass": 350.0, "fullTankRange": 15.2, "shield": 400.0, "armour": 900.0},
}


def _mod(slot, item, **extra):
    d = {"Slot": slot, "Item": item, "On": True, "Priority": 0, "Health": 1.0}
    d.update(extra)
    return d


LOADOUT = {
    "timestamp": "2026-12-01T12:00:00Z", "event": "Loadout", "Ship": "smallcombat01_nx", "ShipID": 7,
    "ShipName": "TEST", "ShipIdent": "TS-01",
    "Modules": [
        _mod("SmallHardpoint1", "hpt_multicannon_turret_small"),
        _mod("MediumHardpoint1", "hpt_plasmaaccelerator_fixed_medium"),
        _mod("MediumHardpoint2", "hpt_plasmaaccelerator_fixed_medium"),
        _mod("TinyHardpoint1", "hpt_shieldbooster_size0_class5", Engineering={
            "EngineerID": 300100, "Engineer": "Test Engineer A", "BlueprintName": "ShieldBooster_Resistive",
            "Level": 3, "Quality": 0.5}),
        _mod("TinyHardpoint2", "hpt_plasmapointdefence_turret_tiny"),
        _mod("TinyHardpoint4", "hpt_heatsinklauncher_turret_tiny"),
        _mod("Armour", "smallcombat01_nx_armour_grade3"),
        _mod("PowerPlant", "int_powerplant_size5_class5", Engineering={
            "EngineerID": 300100, "Engineer": "Test Engineer A", "BlueprintName": "PowerPlant_Boosted",
            "Level": 3, "Quality": 1.0}),
        _mod("MainEngines", "int_mkiiagileboost_engine_size5_class5"),
        _mod("FrameShiftDrive", "int_hyperdrive_overcharge_size4_class5"),
        _mod("LifeSupport", "int_lifesupport_size1_class5"),
        _mod("PowerDistributor", "int_powerdistributor_size5_class5"),
        _mod("Radar", "int_sensors_size2_class5"),
        _mod("FuelTank", "int_fueltank_size4_class3"),
        _mod("Slot01_Size5", "int_shieldgenerator_size5_class5"),
        _mod("Slot02_Size3", "int_shieldcellbank_size3_class5"),
        _mod("Slot03_Size2", "int_cargorack_size2_class1"),
        _mod("Military01", "int_hullreinforcement_size4_class2"),
    ],
}


def text(export=EXPORT):
    """The export as the text a commander would paste."""
    return json.dumps(export)
