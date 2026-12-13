# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
TARGET BUILD (5.4): our own name tables.

A Coriolis export names ships, armour and module groups the way the site
shows them; the journal uses internal symbols. These short tables connect the
two. They are written by us from the symbols the journals and the FIS already
use (``fleet._NAMES``, ``equipment.classify``) - no outside data table is
copied or imported. A name that is not in a table stays unknown: the callers
show "not checkable" and never guess a family.
"""
import re
from typing import Any, Dict, Optional, Tuple

from . import equipment as eq


def norm(s: Any) -> str:
    """Lowercase, only [a-z0-9]: "Kestrel Mk II" and "kestrel_mk_ii" both give "kestrelmkii"."""
    return re.sub(r"[^a-z0-9]", "", str(s if s is not None else "").lower())


def family_of(item: str) -> str:
    """The journal family used for matching: the symbol without size, class and mount."""
    return eq._family(item)


# normalised Coriolis ship name -> journal ship symbol
SHIPS: Dict[str, str] = {
    "sidewinder": "sidewinder", "sidewindermki": "sidewinder", "eagle": "eagle", "eaglemkii": "eagle",
    "hauler": "hauler", "adder": "adder", "viper": "viper", "vipermkiii": "viper",
    "vipermkiv": "viper_mkiv", "cobramkiii": "cobramkiii", "cobramkiv": "cobramkiv",
    "type6transporter": "type6", "type7transporter": "type7", "type8transporter": "type8",
    "type9heavy": "type9", "type10defender": "type9_military", "type11prospector": "lakonminer",
    "dolphin": "dolphin", "orca": "orca", "belugaliner": "belugaliner", "keelback": "independant_trader",
    "asp": "asp", "aspexplorer": "asp", "aspscout": "asp_scout", "vulture": "vulture",
    "diamondback": "diamondback", "diamondbackscout": "diamondback", "diamondbackxl": "diamondbackxl",
    "diamondbackexplorer": "diamondbackxl", "ferdelance": "ferdelance", "mamba": "mamba",
    "python": "python", "pythonmkii": "python_nx", "anaconda": "anaconda",
    "imperialclipper": "empire_trader", "imperialcourier": "empire_courier", "imperialeagle": "empire_eagle",
    "imperialcutter": "cutter", "federaldropship": "federation_dropship",
    "federalassaultship": "federation_dropship_mkii", "federalgunship": "federation_gunship",
    "federalcorvette": "federation_corvette", "alliancechieftain": "typex", "alliancecrusader": "typex_2",
    "alliancechallenger": "typex_3", "kraitmkii": "krait_mkii", "kraitphantom": "krait_light",
    "mandalay": "mandalay", "corsair": "corsair", "caspianexplorer": "explorer_nx",
    "pantherclippermkii": "panthermkii", "kestrelmkii": "smallcombat01_nx",
}

# Coriolis rating letters "A".."E" -> journal class number; "I" (heat sink) is kept as it is
RATING: Dict[str, int] = {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1}

# normalised bulkhead name -> suffix of "<ship>_armour_<suffix>"
ARMOUR: Dict[str, str] = {
    "lightweightalloy": "grade1", "reinforcedalloy": "grade2", "militarygradecomposite": "grade3",
    "mirroredsurfacecomposite": "mirrored", "reactivesurfacecomposite": "reactive",
}

# Coriolis standard key -> (journal core slot, family)
CORE: Dict[str, Tuple[str, str]] = {
    "powerPlant": ("PowerPlant", "int_powerplant"), "thrusters": ("MainEngines", "int_engine"),
    "frameShiftDrive": ("FrameShiftDrive", "int_hyperdrive"), "lifeSupport": ("LifeSupport", "int_lifesupport"),
    "powerDistributor": ("PowerDistributor", "int_powerdistributor"), "sensors": ("Radar", "int_sensors"),
    "fuelTank": ("FuelTank", "int_fueltank"),
}

# (Coriolis key or group, norm(name)) -> (family, fixed class or None)
VARIANTS: Dict[Tuple[str, str], Tuple[str, Optional[int]]] = {
    ("frameShiftDrive", "frameshiftdrivesco"): ("int_hyperdrive_overcharge", None),
    ("thrusters", "mkiiagileboostthrusters"): ("int_mkiiagileboost_engine", None),
    ("thrusters", "enhancedperformancethrusters"): ("int_engine_fast", None),
    ("shieldgenerator", "biweaveshieldgenerator"): ("int_shieldgenerator_fast", None),
    ("shieldgenerator", "prismaticshieldgenerator"): ("int_shieldgenerator_strong", None),
}


def _g(family: str, slot: str, rated: bool = False) -> Dict[str, Any]:
    return {"family": family, "slot": slot, "rated": rated}


def _hp(family: str) -> Dict[str, Any]:
    return _g(family, "hardpoint")


# norm(Coriolis group) -> the journal family, where it sits, and whether it has an A-E rating
GROUPS: Dict[str, Dict[str, Any]] = {
    # hardpoints (no class in the journal name)
    "pulselaser": _hp("hpt_pulselaser"), "burstlaser": _hp("hpt_pulselaserburst"),
    "beamlaser": _hp("hpt_beamlaser"), "multicannon": _hp("hpt_multicannon"), "cannon": _hp("hpt_cannon"),
    "fragmentcannon": _hp("hpt_slugshot"), "railgun": _hp("hpt_railgun"),
    "plasmaaccelerator": _hp("hpt_plasmaaccelerator"), "missilerack": _hp("hpt_dumbfiremissilerack"),
    "seekermissilerack": _hp("hpt_basicmissilerack"), "packhoundmissilerack": _hp("hpt_drunkmissilerack"),
    "torpedopylon": _hp("hpt_advancedtorppylon"), "minelauncher": _hp("hpt_minelauncher"),
    "mininglaser": _hp("hpt_mininglaser"), "abrasionblaster": _hp("hpt_mining_abrblstr"),
    "seismicchargelauncher": _hp("hpt_mining_seismchrgwarhd"),
    "subsurfacedisplacementmissile": _hp("hpt_mining_subsurfdispmisle"),
    "enzymemissilerack": _hp("hpt_causticmissile"), "remotereleaseflaklauncher": _hp("hpt_flakmortar"),
    "flechettelauncher": _hp("hpt_flechettelauncher"), "axmulticannon": _hp("hpt_atmulticannon"),
    "axmissilerack": _hp("hpt_atdumbfiremissile"), "guardiangausscannon": _hp("hpt_guardian_gausscannon"),
    "guardianplasmacharger": _hp("hpt_guardian_plasmalauncher"),
    "guardianshardcannon": _hp("hpt_guardian_shardcannon"),
    # utility mounts
    "shieldbooster": _g("hpt_shieldbooster", "utility", True),
    "heatsinklauncher": _g("hpt_heatsinklauncher", "utility"), "chafflauncher": _g("hpt_chafflauncher", "utility"),
    "electroniccountermeasure": _g("hpt_electroniccountermeasure", "utility"),
    "pointdefence": _g("hpt_plasmapointdefence", "utility"),
    "shutdownfieldneutraliser": _g("hpt_antiunknownshutdown", "utility"),
    "killwarrantscanner": _g("hpt_crimescanner", "utility", True),
    "manifestscanner": _g("hpt_cargoscanner", "utility", True),
    "frameshiftwakescanner": _g("hpt_cloudscanner", "utility", True),
    "pulsewaveanalyser": _g("hpt_mrascanner", "utility", True), "xenoscanner": _g("hpt_xenoscanner", "utility"),
    # optional internals
    "shieldgenerator": _g("int_shieldgenerator", "optional", True),
    "biweaveshieldgenerator": _g("int_shieldgenerator_fast", "optional", True),
    "prismaticshieldgenerator": _g("int_shieldgenerator_strong", "optional", True),
    "shieldcellbank": _g("int_shieldcellbank", "optional", True),
    "hullreinforcementpackage": _g("int_hullreinforcement", "optional", True),
    "modulereinforcementpackage": _g("int_modulereinforcement", "optional", True),
    "guardianhullreinforcement": _g("int_guardianhullreinforcement", "optional", True),
    "guardianmodulereinforcement": _g("int_guardianmodulereinforcement", "optional", True),
    "guardianshieldreinforcement": _g("int_guardianshieldreinforcement", "optional", True),
    "metaalloyhullreinforcement": _g("int_metaalloyhullreinforcement", "optional", True),
    "guardianfsdbooster": _g("int_guardianfsdbooster", "optional"),
    "cargorack": _g("int_cargorack", "optional", True),
    "corrosionresistantcargorack": _g("int_corrosionproofcargorack", "optional", True),
    "fuelscoop": _g("int_fuelscoop", "optional", True), "refinery": _g("int_refinery", "optional", True),
    "autofieldmaintenanceunit": _g("int_repairer", "optional", True),
    "frameshiftdriveinterdictor": _g("int_fsdinterdictor", "optional", True),
    "detailedsurfacescanner": _g("int_detailedsurfacescanner", "optional"),
    "advanceddockingcomputer": _g("int_dockingcomputer_advanced", "optional"),
    "standarddockingcomputer": _g("int_dockingcomputer", "optional"),
    "supercruiseassist": _g("int_supercruiseassist", "optional"),
    "planetaryapproachsuite": _g("int_planetapproachsuite", "optional"),
    "planetaryvehiclehangar": _g("int_buggybay", "optional", True),
    "fighterhangar": _g("int_fighterbay", "optional", True),
    "collectorlimpetcontroller": _g("int_dronecontrol_collection", "optional", True),
    "prospectorlimpetcontroller": _g("int_dronecontrol_prospector", "optional", True),
    "fueltransferlimpetcontroller": _g("int_dronecontrol_fueltransfer", "optional", True),
    "hatchbreakerlimpetcontroller": _g("int_dronecontrol_resourcesiphon", "optional", True),
    "decontaminationlimpetcontroller": _g("int_dronecontrol_decontamination", "optional", True),
    "reconlimpetcontroller": _g("int_dronecontrol_recon", "optional", True),
    "repairlimpetcontroller": _g("int_dronecontrol_repair", "optional", True),
    "researchlimpetcontroller": _g("int_dronecontrol_unkvesselresearch", "optional", True),
}

# norm(display name) -> journal symbol, for encoded materials whose name and symbol differ
# (the journal symbols were read from the commander's own Materials events)
MATERIAL_EXCEPTIONS: Dict[str, str] = {
    "untypicalshieldscans": "shielddensityreports",
    "distortedshieldcyclerecordings": "shieldcyclerecordings",
    "inconsistentshieldsoakanalysis": "shieldsoakanalysis",
    "peculiarshieldfrequencydata": "shieldfrequencydata",
    "aberrantshieldpatternanalysis": "shieldpatternanalysis",
    "abnormalcompactemissionsdata": "compactemissionsdata",
    "irregularemissiondata": "archivedemissiondata",
    "unexpectedemissiondata": "emissiondata",
    "divergentscandata": "encodedscandata",
    "classifiedscandatabanks": "scandatabanks",
    "unidentifiedscanarchives": "scanarchives",
    "atypicalencryptionarchives": "encryptionarchives",
}


def ship_symbol(name: Any, own: Dict[str, str]) -> Optional[str]:
    """The journal ship symbol for a ship name: our table, the commander's own
    ship names (normalised type_name -> type), or a journal symbol that is already one (any spelling).
    None when it cannot be resolved - never a guess."""
    n = norm(name)
    if not n:
        return None
    if n in SHIPS:
        return SHIPS[n]
    if n in (own or {}):
        return own[n]
    return next((v for v in SHIPS.values() if norm(v) == n), None)
