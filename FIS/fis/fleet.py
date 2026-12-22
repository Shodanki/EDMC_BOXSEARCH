# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Ship, fleet and carrier knowledge from the commander's own journals.

The live tracker follows only the newest journals. Ship fitting history (the
last `Loadout` of every ship you have flown), the hangar (`StoredShips`) and
the carrier (`CarrierStats`, jumps, tritium, bank transfers) need the whole
history, so this module scans all journals once - only lines that mention one
of the events below are parsed - and afterwards only files that changed.

Pure reading. Nothing here is sent anywhere, nothing is written.

Also here, because the views need them:
  * module names from the journal's internal ids ("int_shieldgenerator_size6_
    class2" -> "Shield Generator 6D") - our own short wording
  * role ratings of a fitting (combat, mining, transport, exploration,
    passengers) - a rule of thumb from the modules, shown with its reasons
  * the carrier's tritium use per jump, fitted on the commander's own jumps
"""

from __future__ import annotations

import copy
import glob
import json
import math
import os
import re
import sys
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .live import parse_ts, star_pos

EVENTS = ("Loadout", "StoredShips", "ShipyardSwap", "ShipyardBuy", "ShipyardNew",
          "ShipyardSell", "ShipyardTransfer", "SellShipOnRebuy", "CarrierStats",
          "CarrierLocation", "CarrierJump", "CarrierJumpRequest", "CarrierJumpCancelled",
          "CarrierDepositFuel", "CarrierBankTransfer", "CarrierFinance", "CarrierCrewServices",
          "CarrierNameChange", "CarrierTradeOrder", "CarrierDecommission", "CarrierCancelDecommission",
          "FSDJump", "Location", "ShipTargeted", "Commander", "LoadGame",
          "SAAScanComplete", "SellOrganicData",
          # unsold data at risk (M4)
          "ScanOrganic", "FSSDiscoveryScan", "FSSAllBodiesFound", "MultiSellExplorationData", "SellExplorationData",
          "Resurrect",
          "ProspectedAsteroid", "MiningRefined", "LaunchDrone", "AsteroidCracked",
          # surface vehicles: ground mining with the Rhino (M2)
          "LaunchSRV", "DockSRV", "LaunchVessel", "DockVessel",
          # 4.12: the Rhino's and the ship's hold (groundmine)
          "Cargo", "SRVDestroyed",
          "Statistics", "Rank", "Progress", "Reputation", "MarketSell", "CargoTransfer",
          # raw materials (jumponium)
          "Materials", "MaterialCollected", "MaterialDiscarded", "Synthesis", "EngineerCraft",
          # 5.0 EN1: which engineers are unlocked, at which rank
          "EngineerProgress",
          "MaterialTrade", "TechnologyBroker", "MissionCompleted", "ScientificResearch",
          # J4 (5.6.0): rank promotions and ship-launched fighters in STATISTICS
          "Promotion", "LaunchFighter",
          # hazard log and where it happened
          "UnderAttack", "Interdicted", "EscapeInterdiction", "HullDamage", "HeatWarning", "HeatDamage",
          "ShieldState", "CockpitBreached", "SystemsShutdown", "Died", "JetConeDamage", "JetConeBoost",
          "FighterDestroyed", "SRVDestroyed", "ApproachBody", "LeaveBody", "SupercruiseExit", "Touchdown",
          "AfmuRepairs",                     # R8: a repair of the life support says it was off
          "FuelScoop", "StartJump",          # B-15: scoop rate per star class
          "Docked",
          # points of interest in SYSTEM (M10): stations, carriers, beacons
          "FSSSignalDiscovered",
          # known carriers (K1): where you docked, what you started there
          "Undocked", "MissionAccepted", "CommunityGoalJoin",
          # 5.6.0: conflict missions - their sides, done or ended (fis/missions.py)
          "MissionRedirected", "MissionAbandoned", "MissionFailed", "Missions",
          # may we dock there (A1): the carrier's access, granted / refused
          "Market", "DockingGranted", "DockingDenied",
          # a nav beacon handed over every body of the system (SYSTEM hint)
          "NavBeaconScan",
          # EQ1 (5.1.0): what was stored, retrieved, sold or sent off since the
          # last storage list (fis/equipment.py reads the list itself)
          "ModuleStore", "MassModuleStore", "ModuleBuy", "ModuleRetrieve", "ModuleSellRemote", "FetchRemoteModule",
          # unsold exploration data: which bodies you scanned (kept slim)
          "Scan",
          # 5.0 EA2: bio rates and Brain Trees also from the EDDiscovery archive
          # (slim: the bio count, biological codex entries only)
          "FSSBodySignals", "SAASignalsFound", "CodexEntry",
          # which ring the rocks were prospected in (fis/prospect.py)
          "SupercruiseEntry",
          # 5.0 GAIN / LOSS (fis/ledger.py): what was earned, spent and invested
          "ModuleBuy", "ModuleBuyAndStore", "ModuleSell", "ModuleSellRemote", "FetchRemoteModule",
          "BuySuit", "BuyWeapon", "UpgradeSuit", "UpgradeWeapon", "BuyMicroResources", "SellSuit",
          "SellWeapon", "SellMicroResources", "CarrierBuy", "Repair", "RepairAll", "RefuelAll",
          "RefuelPartial", "BuyAmmo", "RestockVehicle", "BuyDrones", "SellDrones", "PayFines",
          "PayBounties", "PayLegacyFines", "NpcCrewPaidWage", "CrewHire", "BuyExplorationData",
          "BuyTradeData", "RedeemVoucher", "MarketBuy", "SearchAndRescue", "CommunityGoalReward",
          "PowerplaySalary",
          # ST13 (5.1.0): vouchers earned, not redeemed yet (the plugin's vouchers.py)
          "Bounty", "FactionKillBond", "CapShipBond",
          # first footfall (unsold data: the x5 bonus is paid only there)
          "Disembark",
          # 5.3 Z1: the community goals you joined (fis/cgoals.py)
          "CommunityGoal", "CommunityGoalDiscard",
          # 5.4: what the time on the way served (fis/statement.py: trade, mining, missions, combat)
          "MissionFailed", "MissionAbandoned", "PVPKill", "Interdiction", "EjectCargo",
          # CMDR STATUS (5.3.0): your crimes, beside the fines and bounties paid
          "CommitCrime",
          # 5.4.0 TARGET page: settlements known after the approach, a signal source's threat
          "ApproachSettlement", "SupercruiseDestinationDrop")
_NEEDLES = tuple(('"event":"%s"' % e).encode() for e in EVENTS)
# load time F1 (5.4): one compiled filter instead of one ``in`` test per
# needle and line - the same verdicts (tests/test_loadtime_f1.py)
_KEEP = re.compile(b"|".join(re.escape(n) for n in _NEEDLES))

# CMDR STATUS (5.3.0): game 4.5 reworked crime and may start to log more of
# it (a crime tier, notoriety). Events whose name holds one of these words
# are kept too - slim, name and time only - so STATISTICS can say when new
# crime data appears (stats.crime_status).
CRIME_WORDS = ("Crime", "Fine", "Bounty", "Notoriety", "Wanted", "Prison", "Surrender", "Payoff", "Piracy",
               "Demand", "Smuggl")
CRIME_WORD = re.compile("|".join(CRIME_WORDS))
_CRIME_EVENT = re.compile(rb'"event":"\w*(?:' + "|".join(CRIME_WORDS).encode() + rb')')
_CRIME_HEAD = 200          # bytes: "event" is the second key, after "timestamp"

# carrier tritium per jump: 5 + ly * (load + tritium + BASE) / DIV, rounded.
# Fitted on 12 of the commander's own jumps (35-500 ly, 4300-8400 t load):
# every jump within +-1 t. Load = SpaceUsage Cargo + ShipPacks + ModulePacks.
TRITIUM_BASE = 26500.0
TRITIUM_DIV = 175000.0
CARRIER_MAX_JUMP = 500.0
CARRIER_TANK = 1000


Model = Optional[Tuple[float, float]]      # (base, div) of the formula, None = the fitted default
LEARN_MIN = 5          # jumps of 20 ly and more before the formula is learnt
LEARN_LAST = 50        # the newest jumps it is learnt from


def tritium_for_jump(ly: float, load_t: float, tritium_t: float, model: Model = None) -> int:
    """Tritium in tonnes a carrier jump of ly costs with this cargo and tritium
    load: 5 + ly x (load + tritium + base) / div - base and div learnt from
    your own jumps (learn_tritium), else TRITIUM_BASE / TRITIUM_DIV."""
    b, d = model or (TRITIUM_BASE, TRITIUM_DIV)
    return int(round(5 + ly * (load_t + tritium_t + b) / d))


def learn_tritium(jumps: Iterable[Tuple[float, float, float, float]]) -> Dict[str, Any]:
    """The formula fitted on your own jumps (ly, load, tritium before, used):
    used - 5 = ly x (load + tritium) / div + ly x base / div, least squares
    over the newest LEARN_LAST jumps of 20 ly and more. Below LEARN_MIN
    jumps, or with an implausible fit, the default stays. Says how far the
    chosen formula is off on those jumps (max_err, t)."""
    rows = [j for j in jumps if j[0] >= 20 and j[3] > 0][-LEARN_LAST:]
    out: Dict[str, Any] = {"n": len(rows), "learnt": False, "base": TRITIUM_BASE, "div": TRITIUM_DIV}
    if len(rows) >= LEARN_MIN:
        s11 = s12 = s22 = t1 = t2 = 0.0
        for ly, load, trit, used in rows:
            x1, x2, y = ly * (load + trit), ly, used - 5
            s11, s12, s22, t1, t2 = s11 + x1 * x1, s12 + x1 * x2, s22 + x2 * x2, t1 + x1 * y, t2 + x2 * y
        det = s11 * s22 - s12 * s12
        if det > 0:
            a = (t1 * s22 - t2 * s12) / det
            b = (s11 * t2 - s12 * t1) / det
            if a > 0 and 100000 <= 1 / a <= 400000 and 0 <= b / a <= 100000:
                out.update(learnt=True, base=round(b / a, 0), div=round(1 / a, 0))
    model = (out["base"], out["div"])
    errs = [used - tritium_for_jump(ly, load, trit, model) for ly, load, trit, used in rows]
    out["max_err"] = max((abs(e) for e in errs), default=None)
    out["model"] = model
    return out


def carrier_trip(ly: float, load_t: float, tank: int, model: Model = None) -> Dict[str, Any]:
    """Tritium for a trip of `ly` in equal jumps of at most 500 ly. Tritium
    on board weighs too: when the tank is short, the need is worked out for
    a carrier that carries it."""
    n = max(1, int(math.ceil(ly / CARRIER_MAX_JUMP - 1e-9)))
    hop = ly / n

    def cost(start: float) -> int:
        left, total = float(start), 0
        for _ in range(n):
            need = tritium_for_jump(hop, load_t, left, model)
            total += need
            left -= need
        return total

    need = cost(tank)
    if need > tank:
        start = need
        for _ in range(4):
            start = cost(start)
        need = start
    return {"ly": round(ly, 1), "jumps": n, "need": int(need), "enough": need <= tank,
            "short": max(0, int(need) - int(tank))}


def carrier_range(tritium: int, load_t: float, hop_ly: float = CARRIER_MAX_JUMP,
                  model: Model = None) -> Dict[str, Any]:
    """Full jumps of `hop_ly` the tank allows, then what is left for a short one."""
    left, jumps, ly = int(tritium), 0, 0.0
    while True:
        need = tritium_for_jump(hop_ly, load_t, left, model)
        if need > left:
            break
        left -= need
        jumps += 1
        ly += hop_ly
        if jumps > 200:
            break
    # a last, shorter jump with what remains
    extra = 0.0
    if left > 5:
        lo, hi = 0.0, hop_ly
        for _ in range(30):
            mid = (lo + hi) / 2
            if tritium_for_jump(mid, load_t, left, model) <= left:
                lo = mid
            else:
                hi = mid
        extra = lo
    return {"jumps": jumps, "ly": round(ly + extra, 0), "per_jump": tritium_for_jump(
        hop_ly, load_t, tritium, model), "left_after": left}


# --------------------------------------------------------------- names

_CLASS = {"1": "E", "2": "D", "3": "C", "4": "B", "5": "A"}
CABINS = ("int_passengercabin", "int_mkii_passengercabin")   # every passenger cabin symbol
_NAMES = [
    # (pattern on the internal id, English name) - our own short wording
    ("int_powerplant", "Power Plant"), ("int_guardianpowerplant", "Guardian Hybrid Power Plant"),
    ("int_mkiiagileboost_engine", "Mk II Agile Thrusters"),
    ("int_engine_gravityoptimised_mkii", "Mk II Gravity Thrusters"), ("int_engine_fast", "Enhanced Thrusters"),
    ("int_engine", "Thrusters"),
    ("int_hyperdrive_overcharge", "FSD (SCO)"), ("int_hyperdrive", "Frame Shift Drive"),
    ("int_lifesupport", "Life Support"), ("int_powerdistributor", "Power Distributor"),
    ("int_sensors", "Sensors"), ("int_fueltank", "Fuel Tank"),
    ("int_shieldgenerator_size\\d+_class\\d+_fast", "Bi-Weave Shield"),
    ("int_shieldgenerator_size\\d+_class\\d+_strong", "Prismatic Shield"),
    ("int_shieldgenerator", "Shield Generator"), ("int_shieldcellbank", "Shield Cell Bank"),
    ("int_guardianshieldreinforcement", "Guardian Shield Reinf."),
    ("int_hullreinforcement", "Hull Reinforcement"), ("int_guardianhullreinforcement", "Guardian Hull Reinf."),
    ("int_modulereinforcement", "Module Reinforcement"), ("int_guardianmodulereinforcement", "Guardian Module Reinf."),
    ("int_metaalloyhullreinforcement", "Meta-Alloy Hull Reinf."),
    ("int_fsdinterdictor", "FSD Interdictor"),
    ("int_largecargorack", "Large Cargo Rack"), ("int_cargorack", "Cargo Rack"),
    ("int_corrosionproofcargorack", "Corrosion-proof Cargo"),
    ("int_fuelscoop", "Fuel Scoop"), ("int_refinery", "Refinery"),
    ("int_repairer", "AFM Unit"), ("int_detailedsurfacescanner", "Detailed Surface Scanner"),
    ("int_guardianfsdbooster", "Guardian FSD Booster"), ("int_supercruiseassist", "Supercruise Assist"),
    ("int_dockingcomputer_advanced", "Adv. Docking Computer"), ("int_dockingcomputer", "Docking Computer"),
    ("int_buggybay", "Planetary Vehicle Hangar"), ("int_mkiilargebuggybay", "Vehicle Hangar (Nomad)"),
    ("int_fighterbay", "Fighter Hangar"), ("int_passengercabin", "Passenger Cabin"),
    ("int_mkii_passengercabin", "Mk II Passenger Cabin"),   # FDevIDs outfitting.csv 12.12.2026
    ("int_dronecontrol_prospector", "Prospector Limpets"), ("int_dronecontrol_collection", "Collector Limpets"),
    ("int_dronecontrol_fueltransfer", "Fuel Transfer Limpets"), ("int_dronecontrol_repair", "Repair Limpets"),
    ("int_dronecontrol_resourcesiphon", "Hatch Breaker Limpets"),
    ("int_dronecontrol_decontamination", "Decontamination Limpets"),
    ("int_dronecontrol_recon", "Recon Limpets"), ("int_dronecontrol_unkvesselresearch", "Research Limpets"),
    ("int_multidronecontrol_mining", "Mining Multi-Limpet"),
    ("int_multidronecontrol_operations", "Operations Multi-Limpet"),
    ("int_multidronecontrol_rescue", "Rescue Multi-Limpet"), ("int_multidronecontrol_xeno", "Xeno Multi-Limpet"),
    ("int_multidronecontrol_universal", "Universal Multi-Limpet"),
    ("int_planetapproachsuite", "Planetary Approach Suite"), ("int_stellarbodydiscoveryscanner", "Discovery Scanner"),
    ("int_codexscanner", "Codex Scanner"),
    ("hpt_mining_abrblstr", "Abrasion Blaster"), ("hpt_mining_seismchrgwarhd", "Seismic Charge"),
    ("hpt_mining_subsurfdispmisle", "Sub-surface Missile"), ("hpt_mininglaser", "Mining Laser"),
    ("hpt_miningtoolv2", "Mining Lance"),
    ("hpt_mrascanner", "Pulse Wave Analyser"), ("hpt_cloudscanner", "Wake Scanner"),
    ("hpt_crimescanner", "Kill Warrant Scanner"), ("hpt_cargoscanner", "Manifest Scanner"),
    ("hpt_shieldbooster", "Shield Booster"), ("hpt_heatsinklauncher", "Heat Sink Launcher"),
    ("hpt_chafflauncher", "Chaff Launcher"), ("hpt_electroniccountermeasure", "ECM"),
    ("hpt_plasmapointdefence", "Point Defence"), ("hpt_antiunknownshutdown", "Shutdown Field Neutraliser"),
    ("hpt_xenoscanner", "Xeno Scanner"),
    # Law & Disorder (game 4.5, FDevIDs outfitting.csv 11.12.2026)
    ("hpt_scanjammer", "Scanner Scrambler"), ("hpt_manifestscanneutraliser", "Manifest Scan Neutraliser"),
    ("hpt_fsddestabiliserminelauncher", "FSD Destabiliser Mine Launcher"),
    ("int_silentrunning_mkii", "Emissions Sink Stabiliser"),
    ("hpt_pulselaserburst", "Burst Laser"), ("hpt_pulselaser", "Pulse Laser"), ("hpt_beamlaser", "Beam Laser"),
    ("hpt_multicannon", "Multi-cannon"), ("hpt_atmulticannon", "AX Multi-cannon"),
    ("hpt_cannon", "Cannon"), ("hpt_slugshot", "Fragment Cannon"), ("hpt_railgun", "Rail Gun"),
    ("hpt_plasmaaccelerator", "Plasma Accelerator"), ("hpt_atdumbfiremissile", "AX Missile Rack"),
    ("hpt_basicmissilerack", "Seeker Missile Rack"), ("hpt_dumbfiremissilerack", "Missile Rack"),
    ("hpt_drunkmissilerack", "Pack-Hound"), ("hpt_minelauncher", "Mine Launcher"),
    ("hpt_advancedtorppylon", "Torpedo Pylon"), ("hpt_atventdisruptorpylon", "Guardian Nanite Torpedo"),
    ("hpt_guardian_gausscannon", "Guardian Gauss"), ("hpt_guardian_plasmalauncher", "Guardian Plasma"),
    ("hpt_guardian_shardcannon", "Guardian Shard"), ("hpt_flakmortar", "Remote Flak"),
    ("hpt_flechettelauncher", "Flechette Launcher"), ("hpt_causticmissile", "Enzyme Missile"),
]
_NAME_RE = [(re.compile(p), n) for p, n in _NAMES]


_ARMOUR = {"grade1": "Lightweight Alloy", "grade2": "Reinforced Alloy", "grade3": "Military Grade",
           "mirrored": "Mirrored Surface", "reactive": "Reactive Surface"}


def module_name(item: Optional[str]) -> str:
    """Short English name with size/class (6D), mount (F/G/T) where it applies."""
    it = (item or "").lower()
    if "_armour_" in it:
        return next((v for k, v in _ARMOUR.items() if k in it), "Armour")
    base = None
    for rx, n in _NAME_RE:
        if rx.match(it):
            base = n
            break
    if base is None:
        base = it.replace("hpt_", "").replace("int_", "").replace("_", " ").strip() or "?"
    m = re.search(r"size(\d+)_class(\d)", it)
    if m and (m.group(1), m.group(2)) != ("0", "0"):   # size 0 class 0: no size to show
        base += " %s%s" % (m.group(1), _CLASS.get(m.group(2), m.group(2)))
    mount = {"fixed": "F", "gimbal": "G", "turret": "T"}
    for k, v in mount.items():
        if "_%s_" % k in it or it.endswith("_" + k):
            base += " (%s)" % v
            break
    for k, v in (("_small", " S"), ("_medium", " M"), ("_large", " L"), ("_huge", " H"), ("_tiny", "")):
        if k in it and it.startswith("hpt_") and not m:
            base += v
            break
    return base


def readable_module(localised: Optional[str], raw: Optional[str] = None) -> str:
    """The game's own module name - unless it is still a $..._name; key:
    some variants come unlocalised (AfmuRepairs on the free fighter hangar:
    "$Int_FighterBayMk2_Size5_Class1_Name; (Free)"). Then our own name."""
    if localised and "$" not in localised:
        return localised
    key = re.sub(r"[$;]|_name\b| \(free\)|_free\b", "", (raw or localised or "").lower()).strip()
    return module_name(key) if key else "?"


def slot_group(slot: str) -> str:
    """The group a module slot belongs to: utility, hardpoints, core, optional
    ..."""
    s = slot or ""
    if s.startswith("TinyHardpoint"):
        return "utility"
    if "Hardpoint" in s:
        return "hardpoints"
    if s in ("PowerPlant", "MainEngines", "FrameShiftDrive", "LifeSupport", "PowerDistributor",
             "Radar", "FuelTank", "Armour"):
        return "core"
    if s.startswith(("Slot", "Military")):
        return "optional"
    return "cosmetic"


def slot_size(slot: str) -> Optional[int]:
    """The size class of a slot (0 utility to 8), or None."""
    m = re.search(r"Size(\d+)", slot or "")
    if m:
        return int(m.group(1))
    for k, v in (("Tiny", 0), ("Small", 1), ("Medium", 2), ("Large", 3), ("Huge", 4)):
        if re.match(k + r"(?:Mining)?Hardpoint", slot or ""):      # the Type-11 has "MediumMiningHardpoint1"
            return v
    return None


# 5.5: landing pad size per Loadout ship key - only the look of the SHIP cutaway
# (one hull form per size class); an unknown or new ship is drawn medium
_SMALL = {"sidewinder", "eagle", "hauler", "adder", "viper", "viper_mkiv", "cobramkiii", "cobramkiv", "cobramkv",
          "dolphin", "empire_courier", "empire_eagle", "diamondback", "diamondbackxl", "vulture", "smallcombat01_nx"}
_LARGE = {"type7", "type9", "type9_military", "orca", "belugaliner", "anaconda", "cutter", "federation_corvette",
          "empire_trader", "explorer_nx", "panthermkii"}


def ship_size(key: Any) -> str:
    """S, M or L for a Loadout ship key; M when the key is unknown."""
    k = str(key or "").lower()
    return "S" if k in _SMALL else "L" if k in _LARGE else "M"


# --------------------------------------------------------------- roles

_MINING = ("hpt_mininglaser", "hpt_mining_abrblstr", "hpt_mining_seismchrgwarhd",
           "hpt_mining_subsurfdispmisle")
_UTILITY_NOT_WEAPON = ("hpt_shieldbooster", "hpt_heatsinklauncher", "hpt_chafflauncher",
                       "hpt_electroniccountermeasure", "hpt_plasmapointdefence",
                       "hpt_antiunknownshutdown", "hpt_cloudscanner", "hpt_crimescanner",
                       "hpt_cargoscanner", "hpt_mrascanner", "hpt_xenoscanner",
                       "hpt_scanjammer", "hpt_manifestscanneutraliser")


def _clamp(v: float) -> int:
    return int(max(0, min(5, round(v))))


# What each limpet controller can program (Elite Dangerous Wiki, Limpet
# Controller and the five multi-limpet pages, read 05.12.2026; the user asked
# for the combinations to be checked). "int_multidronecontrol_mining" also
# covers the Mk II (..._miningv2_...).
LIMPET_FUNCS: Dict[str, Tuple[str, ...]] = {
    "int_dronecontrol_collection": ("collector",),
    "int_dronecontrol_prospector": ("prospector",),
    "int_dronecontrol_fueltransfer": ("fuel transfer",),
    "int_dronecontrol_repair": ("repair",),
    "int_dronecontrol_resourcesiphon": ("hatch breaker",),
    "int_dronecontrol_decontamination": ("decontamination",),
    "int_dronecontrol_recon": ("recon",),
    "int_dronecontrol_unkvesselresearch": ("research",),
    "int_multidronecontrol_mining": ("collector", "prospector"),
    "int_multidronecontrol_operations": ("collector", "hatch breaker", "recon"),
    "int_multidronecontrol_rescue": ("fuel transfer", "hatch breaker", "repair"),
    "int_multidronecontrol_xeno": ("decontamination", "repair", "research"),
    "int_multidronecontrol_universal": ("collector", "decontamination", "fuel transfer", "hatch breaker",
                                        "prospector", "recon", "repair", "research"),
}


def limpet_functions(items: Iterable[str]) -> set:
    """Every limpet function the fitted controllers can program (Loadout
    items, any case)."""
    out: set = set()
    for it in items:
        low = (it or "").lower()
        for pre, funcs in LIMPET_FUNCS.items():
            if low.startswith(pre):
                out.update(funcs)
    return out


def _sar(items: List[str], tank: float) -> Tuple[float, str]:
    """Search and rescue: repair and fuel limpets for others, fuel to give, a
    scoop to refill; (score, why). A dedicated fuel transfer controller
    carries more than a multi-limpet one; decontamination or hatch breaker
    (the rescue multi-limpet's third function) adds a little."""
    f = limpet_functions(items)
    repair, fuel = "repair" in f, "fuel transfer" in f
    scoop = any(i.startswith("int_fuelscoop") for i in items)
    if not (repair or fuel):
        return 0.0, "no repair or fuel limpets"
    own_fuel = any(i.startswith("int_dronecontrol_fueltransfer") for i in items)
    sar = ((1.5 if repair else 0) + (1.5 if own_fuel else 1.0 if fuel else 0)
           + (1.5 if tank >= 150 else 1.0 if tank >= 100 else 0.5 if tank >= 64 else 0)
           + (0.5 if scoop else 0) + (0.3 if f & {"decontamination", "hatch breaker"} else 0)
           + (0.2 if "collector" in f else 0))
    why = ", ".join(x for x in ("repair limpets" if repair else "", "fuel transfer limpets" if fuel else "",
                                "%d t fuel" % tank if tank else "", "scoop" if scoop else "no scoop") if x)
    return sar, why


def rate_loadout(lo: Dict[str, Any], vehicles: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """
    Role ratings 0-5 from a fitting, each with the facts it rests on. A rule of
    thumb for a quick look at the hangar, not a simulation: weapons by mount
    size, shield by size and class, cargo and jump range in steps.

    M3: `vehicles` = surface vehicles launched from this ship so far ("SRV
    Rhino", "SRV Scarab", "Nomad" - the fitting only says "hangar", the
    journal's LaunchSRV says which). Exploration counts exobiology: without
    any vehicle hangar at most 4, the Nomad hangar adds one step. Mining
    counts ground mining: a hangar from which the Rhino was launched rates
    at least 2 even without mining tools.
    """
    vehicles = set(vehicles or ())
    mods = lo.get("Modules") or []
    items = [(m.get("Slot") or "", (m.get("Item") or "").lower()) for m in mods]
    weapons = [(s, i) for s, i in items if "Hardpoint" in s and not s.startswith("Tiny")
               and not i.startswith(_MINING)]
    wsize = sum((slot_size(s) or 1) for s, _i in weapons)
    mining = [i for _s, i in items if i.startswith(_MINING)]
    shield = next((i for _s, i in items if i.startswith("int_shieldgenerator")), None)
    sh = 0.0
    if shield:
        m = re.search(r"size(\d+)_class(\d)", shield)
        if m:
            sh = int(m.group(1)) * (0.6 + 0.1 * int(m.group(2)))
    boosters = sum(1 for _s, i in items if i.startswith("hpt_shieldbooster"))
    hrp = sum(1 for _s, i in items if "hullreinforcement" in i)
    armour = next((i for s, i in items if s == "Armour"), "")
    armour_pts = 2 if ("mirrored" in armour or "reactive" in armour) else (
        1 if "grade3" in armour or "grade2" in armour else 0)
    cargo = int(lo.get("CargoCapacity") or 0)
    jump = float(lo.get("MaxJumpRange") or 0.0)
    has = lambda p: any(i.startswith(p) for _s, i in items)   # noqa: E731
    cabins = sum(1 for _s, i in items if i.startswith(CABINS))

    # a large ship full of medium guns and a big A shield reaches 5; a few
    # small guns on an explorer stay at 1-2
    combat = (wsize / 6.0 + sh / 4.0 + boosters * 0.25 + hrp * 0.3 + armour_pts * 0.4) if weapons else 0
    mine = (len(mining) * 1.2 + (1.5 if has("int_refinery") else 0)
            + (0.6 if has("int_dronecontrol_prospector") else 0)
            + (0.6 if "collector" in limpet_functions(i for _s, i in items) else 0)
            + (0.5 if has("hpt_mrascanner") else 0)) if mining else 0
    trans = 0 if cargo < 8 else (1 if cargo < 32 else 2 if cargo < 100 else 3 if cargo < 250 else
                                 4 if cargo < 500 else 5)
    expl = 0 if jump < 15 else (1 if jump < 25 else 2 if jump < 35 else 3 if jump < 45 else
                                4 if jump < 60 else 5)
    nomad_bay = has("int_mkiilargebuggybay")      # the flying Nomad needs its own bay
    srv_bay = has("int_buggybay") or nomad_bay
    if nomad_bay:
        expl = min(5, expl + 1) if expl >= 2 else expl
    elif not srv_bay:
        expl = min(expl, 4)
    rhino = srv_bay and any("rhino" in v.lower() for v in vehicles)
    if rhino:
        mine = max(mine, 2.0)
    if not has("int_fuelscoop"):
        expl = min(expl, 1)
    if not has("int_detailedsurfacescanner"):
        expl = min(expl, 2)
    pax = 0 if not cabins else min(5, 1 + cabins)
    sar, sar_why = _sar([i for _s, i in items], float((lo.get("FuelCapacity") or {}).get("Main") or 0.0))
    roles = {"combat": _clamp(combat), "mining": _clamp(mine), "transport": trans,
             "exploration": expl, "passengers": pax, "sar": _clamp(sar)}
    why = {
        "combat": "%d weapons%s%s%s" % (len(weapons), (", " + module_name(shield)) if shield else ", no shield",
                                        (", %d boosters" % boosters) if boosters else "",
                                        (", %d HRP" % hrp) if hrp else ""),
        "mining": ", ".join(sorted({module_name(i) for i in mining}
                                   | ({"ground mining (SRV Rhino)"} if rhino else set()))) or "no mining tools",
        "transport": "%d t cargo" % cargo,
        "exploration": "%.1f ly%s%s%s" % (jump, "" if has("int_fuelscoop") else ", no scoop",
                                          ", DSS" if has("int_detailedsurfacescanner") else ", no DSS",
                                          ", Nomad hangar" if nomad_bay else ", SRV hangar" if srv_bay
                                          else ", no vehicle hangar"),
        "passengers": "%d cabins" % cabins if cabins else "no cabins",
        "sar": sar_why,
    }
    # ties go to the specialised role - every hull carries some guns
    pref = ("mining", "exploration", "sar", "passengers", "transport", "combat")
    best = max(pref, key=lambda k: (roles[k], -pref.index(k)))
    return {"roles": roles, "why": why, "primary": best if roles[best] > 0 else None}


# --------------------------------------------------------------- archive

def _slim_position(e: Dict[str, Any]) -> Dict[str, Any]:
    """FSDJump / Location: the coordinates (carrier jump distances) - and for
    a Location the docking: loading the game on a pad writes no Docked, only
    Location with Docked: true."""
    slim = {"event": e["event"], "timestamp": e.get("timestamp"),
            "StarSystem": e.get("StarSystem"), "StarPos": star_pos(e.get("StarPos")),
            "SystemAddress": e.get("SystemAddress"), "JumpDist": e.get("JumpDist")}
    if e.get("Docked"):
        slim.update({k: e.get(k) for k in ("Docked", "StationName", "StationType", "MarketID")})
    if e.get("BodyType") == "PlanetaryRing":  # 22.12.2026: a relog in the ring - minecal's field goes on
        slim.update({k: e.get(k) for k in ("Body", "BodyType")})
    sec = e.get("SystemSecurity")             # 5.4: the BRIEFING's criminal-target warning
    if isinstance(sec, str):
        slim["SystemSecurity"] = sys.intern(sec)
    fac = _slim_factions(e)                   # R1 (5.6.0): the BRIEFING's factions and your standing
    if fac:
        slim["Factions"] = fac
        sf = e.get("SystemFaction")
        if isinstance(sf, dict) and isinstance(sf.get("Name"), str):
            slim["SystemFaction"] = {"Name": sys.intern(sf["Name"])}
    return slim


def _slim_factions(e: Dict[str, Any]) -> List[Dict[str, Any]]:
    """R1 (5.6.0): of each faction only name, influence, state and your reputation."""
    out = []
    for f in e.get("Factions") or []:
        if isinstance(f, dict) and isinstance(f.get("Name"), str):
            out.append({"Name": sys.intern(f["Name"]), "Influence": f.get("Influence"),
                        "FactionState": sys.intern(str(f.get("FactionState") or "")),
                        "MyReputation": f.get("MyReputation")})
    return out


def _slim_scan(e: Dict[str, Any]) -> Dict[str, Any]:
    """Scan: only who and what - the full scan is in the plugin database."""
    slim = {k: e.get(k) for k in ("event", "timestamp", "StarSystem", "SystemAddress",
                                  "BodyID", "BodyName", "ScanType")}
    # first discovery / first footfall (unsold risk) - only when present
    slim.update({k: e[k] for k in ("DistanceFromArrivalLS", "WasDiscovered",
                                   "WasFootfalled", "Landable") if k in e})
    # B6: what the data is worth (bodyvalue) - class, mass, terraforming
    slim.update({k: e[k] for k in ("StarType", "StellarMass", "PlanetClass", "MassEM",
                                   "TerraformState", "WasMapped") if k in e})
    # ST2 (5.1.0): personal records - size, gravity, temperature, spin
    slim.update({k: e[k] for k in ("Radius", "SurfaceGravity", "SurfaceTemperature", "RotationPeriod") if k in e})
    if e.get("Landable"):
        slim["AtmosphereType"] = e.get("AtmosphereType") or "None"     # 5.0 EA2: bio rates
    return slim


def _slim_signals(e: Dict[str, Any]) -> Dict[str, Any]:
    """FSSBodySignals / SAASignalsFound (5.0 EA2): the biological count only."""
    bio = sum(int(s.get("Count") or 0) for s in e.get("Signals") or []
              if "Biological" in str(s.get("Type") or ""))
    return {"event": e["event"], "timestamp": e.get("timestamp"), "SystemAddress": e.get("SystemAddress"),
            "BodyID": e.get("BodyID"), "bio": bio}


def _slim_codex(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """CodexEntry (5.0 EA2): biological entries - which species where; ST13:
    any other entry that paid a codex voucher stays as a slim CodexVoucher."""
    pay = {k: e[k] for k in ("VoucherAmount", "Region_Localised") if e.get(k)}
    if "Biology" not in str(e.get("Category") or ""):
        return dict(pay, event="CodexVoucher", timestamp=e.get("timestamp")) if pay.get("VoucherAmount") else None
    return dict(pay, event="CodexEntry", timestamp=e.get("timestamp"), SystemAddress=e.get("SystemAddress"),
                BodyID=e.get("BodyID"), Name_Localised=e.get("Name_Localised") or e.get("Name"))


def _slim_ship_targeted(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """ShipTargeted: only your own unmanned fighters (ship names)."""
    if not str(e.get("PilotName") or "").startswith("$RolePanel2_unmanned"):
        return None
    return {"event": "ShipTargeted", "timestamp": e.get("timestamp"),
            "Ship": e.get("Ship"), "Ship_Localised": e.get("Ship_Localised")}


_SLIM = {
    "FSDJump": _slim_position, "Location": _slim_position, "Scan": _slim_scan,
    "FSSBodySignals": _slim_signals, "SAASignalsFound": _slim_signals, "CodexEntry": _slim_codex,
    "Disembark": lambda e: {k: e.get(k) for k in ("event", "timestamp", "SystemAddress", "Body",
                                                  "BodyID", "OnPlanet", "SRV")},
    "ShipTargeted": _slim_ship_targeted,
}


ALL_COMMANDERS = "*"      # Archive.events(ALL_COMMANDERS): every commander's events

# F9 (5.4): the mark of a live page's answer while the archive is still read:
# {"archive": LOADING}, its archive parts None (fis/server.py and the pages)
LOADING = "loading"


def loading(archive: Any) -> bool:
    """F9 (5.4): True while ``archive`` is not loaded yet (Archive.ready) -
    the live pages answer at once then and leave their archive parts out.
    Without a warm-up the first ask reads the journals at once, as before
    F2; a stand-in archive without ``ready`` (or none) counts as loaded."""
    ready = getattr(archive, "ready", None)
    return ready is not None and not ready()


def _fleet_history(evs: List[Dict[str, Any]]
                   ) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, str], Optional[Dict[str, Any]], Optional[int]]:
    """From the events: the last fitting per ship id, ships sold, the last
    hangar list, the ship flown last."""
    loadouts: Dict[int, Dict[str, Any]] = {}
    sold: Dict[int, str] = {}
    stored: Optional[Dict[str, Any]] = None
    current = None
    for e in evs:
        ev = e["event"]
        if ev == "Loadout" and e.get("ShipID") is not None:
            loadouts[int(e["ShipID"])] = e
            current = int(e["ShipID"])
            sold.pop(int(e["ShipID"]), None)
        elif ev == "StoredShips":
            stored = e
        elif ev in ("ShipyardSell", "SellShipOnRebuy") and e.get("SellShipID") is not None:
            sold[int(e["SellShipID"])] = e.get("timestamp") or ""
        elif ev == "ShipyardSwap" and e.get("SellShipID") is not None:
            sold[int(e["SellShipID"])] = e.get("timestamp") or ""
    return loadouts, sold, stored, current


def _hangar(stored: Optional[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """The ships of the last hangar list (StoredShips), here and remote."""
    ships: Dict[int, Dict[str, Any]] = {}
    if stored:
        for where, lst in (("here", stored.get("ShipsHere") or []),
                           ("remote", stored.get("ShipsRemote") or [])):
            for s in lst:
                sid = s.get("ShipID")
                if sid is None:
                    continue
                it = ships.setdefault(int(sid), {"id": int(sid)})
                it.update(type=(s.get("ShipType") or "").lower(), name=s.get("Name"),
                          value=s.get("Value"), hot=s.get("Hot"),
                          location=(stored.get("StationName") if where == "here"
                                    else s.get("StarSystem")),
                          system=(stored.get("StarSystem") if where == "here"
                                  else s.get("StarSystem")),
                          in_transit=bool(s.get("InTransit")), stored_at=where)
    return ships


def _stored_since(evs: List[Dict[str, Any]], ships: Dict[int, Dict[str, Any]],
                  stored: Optional[Dict[str, Any]], now: Optional[float] = None, until: bool = False) -> None:
    """
    SL1 (5.0.1): ships put away AFTER the last hangar list. The game writes
    StoredShips only when the shipyard opens; a ShipyardSwap / ShipyardBuy
    a moment later stores the old ship (StoreShipID) and a ShipyardTransfer
    brings one in - up to 5.0.0 such a ship had no place ("· ?", 23.11.: a
    Type-11 swapped onto the carrier 10 s after the list). The place is the
    station of the event's MarketID: the hangar list's own ("here") or the
    last one docked at.

    ``until`` (F6 review, 5.4): each such ship also keeps "_transit_until",
    the end of its transfer (None: no transfer) - Archive.fleet() keeps the
    ships per journal state and sets in_transit from it at the time asked.
    """
    stored_ts = (stored or {}).get("timestamp") or ""
    dock: Dict[str, Any] = {}
    for e in evs:
        ev = e["event"]
        if ev == "Docked" or (ev == "Location" and e.get("Docked")):
            dock = {"MarketID": e.get("MarketID"), "StationName": e.get("StationName"),
                    "StarSystem": e.get("StarSystem")}
        if (e.get("timestamp") or "") <= stored_ts:
            continue
        if e.get("SellShipID") is not None:              # sold since (also in a swap)
            ships.pop(int(e["SellShipID"]), None)
        done: Optional[float] = None
        if ev in ("ShipyardSwap", "ShipyardBuy") and e.get("StoreShipID") is not None:
            sid, typ, transit = int(e["StoreShipID"]), e.get("StoreOldShip"), False
        elif ev == "ShipyardTransfer" and e.get("ShipID") is not None:
            sid, typ = int(e["ShipID"]), e.get("ShipType")
            done = (parse_ts(e.get("timestamp")) or 0) + float(e.get("TransferTime") or 0)
            transit = done > (time.time() if now is None else now)
        else:
            continue
        it = ships.setdefault(sid, {"id": sid})
        if typ:
            it["type"] = typ.lower()
        mid = e.get("MarketID")
        if stored and mid is not None and mid == stored.get("MarketID"):
            it.update(location=stored.get("StationName"), system=stored.get("StarSystem"), stored_at="here")
        else:
            at = dock if mid is None or dock.get("MarketID") == mid else {}
            it.update(location=at.get("StationName"), system=at.get("StarSystem"), stored_at="remote")
        it["in_transit"] = transit
        if until:
            it["_transit_until"] = done


def _fittings(evs: List[Dict[str, Any]], ships: Dict[int, Dict[str, Any]],
              loadouts: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """Ship ids come back after selling: a fitting belongs to a hangar entry
    only when the hull type matches; otherwise try same type + same name."""
    by_name: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for e in evs:
        if e["event"] == "Loadout" and e.get("ShipName"):
            by_name[((e.get("Ship") or "").lower(), e["ShipName"].strip().lower())] = e
    fits: Dict[int, Dict[str, Any]] = {}
    for sid, it in ships.items():
        lo = loadouts.get(sid)
        if lo is not None and (lo.get("Ship") or "").lower() == it["type"]:
            fits[sid] = lo
        elif it.get("name"):
            alt = by_name.get((it["type"], it["name"].strip().lower()))
            if alt is not None:
                fits[sid] = alt
    return fits


def _launched_vehicles(evs: List[Dict[str, Any]]) -> Dict[int, set]:
    """M3: which surface vehicles each ship has launched (LaunchSRV says
    the type; the fitting only knows a hangar)."""
    vehicles: Dict[int, set] = {}
    cur_sid: Optional[int] = None
    for e in evs:
        if e["event"] == "Loadout" and e.get("ShipID") is not None:
            cur_sid = int(e["ShipID"])
        elif e["event"] in ("LaunchSRV", "LaunchVessel") and cur_sid is not None:
            vehicles.setdefault(cur_sid, set()).add(
                e.get("SRVType_Localised") or e.get("VesselType_Localised")
                or e.get("SRVType") or e.get("VesselType") or "SRV")
    return vehicles


def _fit_entry(it: Dict[str, Any], lo: Dict[str, Any], vehicles: Iterable[str]) -> None:
    """A ship's entry from its fitting: name, ident, hull, value, jump, cargo, roles."""
    it["vehicles"] = sorted(vehicles)
    it["name"] = it.get("name") or lo.get("ShipName")
    it["ident"] = lo.get("ShipIdent")
    it["loadout_ts"] = lo.get("timestamp")
    it["hull"] = lo.get("HullHealth")
    it["rebuy"] = lo.get("Rebuy")
    it["value"] = it.get("value") or ((lo.get("HullValue") or 0) + (lo.get("ModulesValue") or 0)) or None
    it["jump"] = lo.get("MaxJumpRange")
    it["cargo"] = lo.get("CargoCapacity")
    # 5.0 JUMP PLAN: the laden range of a transporter is worked out from these
    it["mass"] = lo.get("UnladenMass")
    fc = lo.get("FuelCapacity") or {}
    it["fuel_cap"] = ((fc.get("Main") or 0) + (fc.get("Reserve") or 0)) if isinstance(fc, dict) else None
    it["rating"] = rate_loadout(lo, it["vehicles"])
    it["modules"] = len([m for m in lo.get("Modules") or [] if slot_group(m.get("Slot")) != "cosmetic"])
    it["fsd"] = fsd_of(lo)


def fsd_of(lo: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """EN1: the frame shift drive of a fitting - module, blueprint, grade,
    engineer and experimental effect (None for a grade means not engineered)."""
    for m in lo.get("Modules") or []:
        if m.get("Slot") == "FrameShiftDrive":
            g = m.get("Engineering") or {}
            return {"item": m.get("Item"), "blueprint": g.get("BlueprintName"), "grade": g.get("Level"),
                    "engineer": g.get("Engineer"), "experimental": g.get("ExperimentalEffect_Localised")
                    or g.get("ExperimentalEffect")}
    return None


def fsd_engineers(evs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    EN1: who has engineered a frame shift drive for you, which blueprint up
    to which grade (EngineerCraft on the FSD slot and the Engineering of
    your FSD fittings), and whether they are unlocked now (the last
    EngineerProgress). Only your own data - no table of what an engineer
    could do: an engineer that never worked on your drive is not listed.
    """
    best: Dict[Tuple[str, str], int] = {}
    progress: Dict[str, Dict[str, Any]] = {}
    for e in evs:
        ev = e.get("event")
        if ev == "EngineerProgress" and e.get("Engineers"):
            progress = {x.get("Engineer"): x for x in e["Engineers"] if x.get("Engineer")}
        elif ev == "EngineerCraft" and e.get("Slot") == "FrameShiftDrive":
            k = (e.get("Engineer") or "", e.get("BlueprintName") or "")
            best[k] = max(best.get(k, 0), int(e.get("Level") or 0))
        elif ev == "Loadout":
            f = fsd_of(e)
            if f and f["engineer"] and f["blueprint"] and f["grade"]:
                k = (f["engineer"], f["blueprint"])
                best[k] = max(best.get(k, 0), int(f["grade"]))
    out = []
    for (eng, bp), lvl in best.items():
        p = progress.get(eng) or {}
        out.append({"engineer": eng, "blueprint": bp, "max_grade": lvl,
                    "unlocked": p.get("Progress") == "Unlocked", "rank": p.get("Rank")})
    return sorted(out, key=lambda x: (-x["max_grade"], x["engineer"]))


def fsd_hint(fsd: Optional[Dict[str, Any]], engineers: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """EN1, only a hint: a drive below the highest grade an unlocked engineer
    already gave you for that blueprint (Increased Range when it is not
    engineered) - {"to": grade, "engineers": [names]} or None."""
    if not fsd:
        return None
    bp = fsd.get("blueprint") or "FSD_LongRange"
    have = int(fsd.get("grade") or 0)
    can = [e for e in engineers if e["blueprint"] == bp and e["unlocked"] and e["max_grade"] > have]
    if not can:
        return None
    top = max(e["max_grade"] for e in can)
    return {"to": top, "blueprint": bp, "engineers": [e["engineer"] for e in can if e["max_grade"] == top]}


def _jump_rows(jumps: Iterable[Dict[str, Any]], pos: Dict[str, Any]) -> List[Tuple[float, float, float, float]]:
    """(ly, load, tritium before, used) of every jump with both ends and
    the tank before and after known."""
    rows = []
    for j in jumps:
        a, b = pos.get(j["from"]), pos.get(j["to"])
        if a and b and j.get("before") is not None and j.get("after") is not None:
            rows.append((math.dist(a, b), float(j.get("load") or 0), float(j["before"]),
                         float(j["before"] - j["after"])))
    return rows


class _CarrierLog:
    """Archive.carrier's replay of the own carrier's events."""

    def __init__(self) -> None:
        self.stats: Optional[Dict[str, Any]] = None
        self.loc: Optional[Dict[str, Any]] = None
        self.pos: Dict[str, Any] = {}
        self.jumps: List[Dict[str, Any]] = []
        self.transfers: List[Dict[str, Any]] = []
        self.balances: List[Tuple[float, int]] = []
        self.own: set = set()                  # 5.4: the own carriers' ids (= MarketID), as seen so far
        self.pend: Optional[Dict[str, Any]] = None
        self.cur: Optional[str] = None
        self.fuel: Any = None
        self.load: Any = None
        self.services: Dict[str, Any] = {}
        # CarrierLocation is written at every login; the day the carrier
        # arrived is the last jump
        self.arrived_ts: Any = None

    def feed(self, e: Dict[str, Any]) -> None:
        """One event."""
        ev = e["event"]
        p = star_pos(e.get("StarPos"))
        if p and e.get("StarSystem"):
            self.pos[e["StarSystem"]] = p
        if ev in ("CarrierStats", "CarrierBuy") and e.get("CarrierType", "FleetCarrier") == "FleetCarrier":
            self.own.add(e.get("CarrierID"))
        if ev == "CarrierStats":
            self._stats(e)
        elif ev in ("MarketSell", "MarketBuy"):
            self._market(ev, e)
        elif ev == "CarrierDepositFuel":
            if self.pend:
                self.pend["dep"] = True
            self.fuel = e.get("Total")
        elif ev == "CarrierJumpRequest":
            self.pend = {"from": self.cur, "to": e.get("SystemName"), "body": e.get("Body"),
                         "before": self.fuel, "load": self.load, "ts": e.get("timestamp"),
                         "departure": e.get("DepartureTime")}
        elif ev == "CarrierJumpCancelled":
            self.pend = None
        elif ev in ("CarrierLocation", "CarrierJump"):
            self._location(ev, e)
        elif ev == "CarrierBankTransfer":
            self.transfers.append({"ts": parse_ts(e.get("timestamp")) or 0.0,
                                   "deposit": e.get("Deposit") or 0, "withdraw": e.get("Withdraw") or 0})
        elif ev == "CarrierCrewServices":
            self.services[e.get("CrewRole") or "?"] = e.get("Operation")

    def _market(self, ev: str, e: Dict[str, Any]) -> None:
        """5.4: a sale to or a buy at the own carrier's market moves money between its bank and the
        commander, like a bank transfer - so the upkeep estimate leaves it out ("market": not one of the
        bank transfers the CARRIER card lists)."""
        if e.get("MarketID") is None or e.get("MarketID") not in self.own:
            return
        sell = ev == "MarketSell"
        cr = (e.get("TotalSale") if sell else e.get("TotalCost")) or 0
        self.transfers.append({"ts": parse_ts(e.get("timestamp")) or 0.0, "deposit": 0 if sell else cr,
                               "withdraw": cr if sell else 0, "market": True})

    def _stats(self, e: Dict[str, Any]) -> None:
        """CarrierStats: load, fuel, balance - and the fuel after a jump."""
        su = e.get("SpaceUsage") or {}
        self.load = (su.get("Cargo") or 0) + (su.get("ShipPacks") or 0) + (su.get("ModulePacks") or 0)
        pend = self.pend
        if pend and pend.get("arrived") and not pend.get("dep"):
            pend["after"] = e.get("FuelLevel")
            self.jumps.append(pend)
            self.pend = None
        self.fuel = e.get("FuelLevel")
        self.stats = e
        bal = (e.get("Finance") or {}).get("CarrierBalance")
        if bal is not None:
            self.balances.append((parse_ts(e.get("timestamp")) or 0.0, int(bal)))

    def _location(self, ev: str, e: Dict[str, Any]) -> None:
        """The first report from the target is the arrival; later logins
        (CarrierLocation again) until the next CarrierStats are not."""
        pend = self.pend
        if pend and not pend.get("arrived") and e.get("StarSystem") == pend["to"]:
            pend["arrived"] = e.get("timestamp")
            self.arrived_ts = e.get("timestamp")
        elif ev == "CarrierJump" or e.get("StarSystem") != self.cur:
            self.arrived_ts = e.get("timestamp")
        self.cur = e.get("StarSystem")
        self.loc = e


def _owned(lists: List[List[Dict[str, Any]]], fid: Optional[str], every: bool) -> List[Dict[str, Any]]:
    """The events of one commander (``every``: all), in time order. An event
    no Commander / LoadGame tagged - a journal the game wrote without them
    (16.05.2026: 1224 events of a session it rewrote) - belongs to the
    commander logged in before it; before every login, to everyone (test
    list 05.12., r2-jumps: such trades went to both commanders' LEDGER)."""
    allv = sorted((e for lst in lists for e in lst),
                  key=lambda e: (e.get("timestamp") or "", e["event"] != "Commander"))
    out: List[Dict[str, Any]] = []
    cur: Optional[str] = None
    for e in allv:
        if e["event"] == "Commander":
            cur = e.get("_fid") or cur
            continue
        owner = e.get("_fid") or cur
        if every or fid is None or owner in (fid, None):
            out.append(e)
    return out


# 5.6 (T11 session, 22.12.2026): while you mine the journal grows every second
# or two by these alone. Every such line made each replay of the whole journal
# (110 000 events) run again for the cockpit displays; beside the game an answer
# then took 3-13 s. What reads none of them keys on ``Archive.calm`` instead.
DRIP = frozenset(("MiningRefined", "LaunchDrone", "ProspectedAsteroid", "AsteroidCracked", "Cargo",
                  "MaterialCollected"))


def calm_rev(archive: Any) -> Any:
    """The archive's revision without the DRIP lines (a stand-in archive
    without one: its plain revision)."""
    return getattr(archive, "calm", getattr(archive, "rev", None))


class Archive:
    """Relevant journal events from every journal, rescanned when files change.

    5.0: with use_edd() also the older journals EDDiscovery keeps (fis/
    eddarchive.py) - read once in the background, then only what the journals
    on disk do not have is added."""

    MIN_RESCAN_S = 20.0
    EDD_RELOAD_S = 3600.0     # EDDiscovery's file changes while it runs: at most hourly

    def __init__(self, journal_dir: str) -> None:
        self.journal_dir = journal_dir
        self._files: Dict[str, Tuple[Tuple[int, int], List[Dict[str, Any]]]] = {}
        # A5 (5.1.0): per file where the last complete line ended, the
        # commander logged in there and the bytes before it (a rewritten file
        # is read whole again)
        self._tails: Dict[str, Tuple[int, Optional[str], bytes]] = {}
        self._heads: Dict[str, bytes] = {}      # A5: the first bytes of each file read
        self._lock = threading.Lock()
        self._refresh_lock = threading.Lock()   # one refresh at a time; readers are not held up
        self._scanned = 0.0
        self.rev = 0
        self.calm = 0                          # 5.6: the last revision that brought more than DRIP
        # OP2 (5.1.0): one list per commander view - the own commander's and
        # every commander's (MINING asks for both) no longer push each other out
        self._evcache: Dict[Any, List[Dict[str, Any]]] = {}
        self._memos: Dict[str, Tuple[Any, Any]] = {}     # OP1: fleet() / carrier() per journal state
        # F5 (5.4): (revision, commander()) - the last login, scanned once per revision
        self._cmdr: Optional[Tuple[int, Tuple[Optional[str], Optional[str]]]] = None
        # F10 (5.4): ((newest journal, change time, size), its last login) -
        # commander() before the journals were read once; never in _cmdr
        self._early: Optional[Tuple[Any, Tuple[Optional[str], Optional[str]]]] = None
        # the EDDiscovery archive: off until use_edd(path)
        self._edd_path: Optional[str] = None
        self._edd_raw: List[Dict[str, Any]] = []     # every event read from it
        self._edd: List[Dict[str, Any]] = []         # those the journals on disk lack
        self._edd_last = ""                          # the newest time among those (5.6)
        self._edd_sig: Any = None
        self._edd_loaded = 0.0
        self._edd_busy = False
        self.edd_state: Dict[str, Any] = {"state": "off"}
        # F2 (5.4): set once, when the journals were read in full and the
        # EDDiscovery archive is settled (read, failed or off); until then the
        # pages built from the archive alone answer "pending" (fis/server.py).
        # on_loaded() runs once, in the thread that completes it.
        self.loaded = threading.Event()
        self.on_loaded: Optional[Callable[[], None]] = None
        self._refreshed = False
        # F3 (5.4): a worker is about to run the start-up scan (begin_scan)
        self._scan_due = False

    # ------------------------------------------------------- F2: loaded
    def begin_scan(self) -> None:
        """F3 (5.4): the start-up scan is handed to a worker that has not
        taken the refresh lock yet - from now on readers treat it as running
        (they neither read the journals themselves nor wait for it) until
        the journals were read once, or end_scan() calls it off."""
        self._scan_due = True

    def end_scan(self) -> None:
        """F3 (5.4): the announced start-up scan will not come (it failed) -
        readers read the journals themselves again, as before begin_scan()."""
        self._scan_due = False

    def _scanning(self) -> bool:
        """F2/F3: the start-up scan runs, or is announced and not done."""
        return self._refresh_lock.locked() or (self._scan_due and not self._refreshed)

    def ready(self) -> bool:
        """F2: True once ``loaded`` is set. While a scan runs it does not
        wait. When none has begun - no server warm-up: tests, a single
        request - the journals are read here and now, as every request did
        before F2."""
        if not self.loaded.is_set() and not self._scanning():
            if self._refreshed:
                self._settle()
            else:
                self.refresh(force=True)
        return self.loaded.is_set()

    def _settle(self) -> None:
        """F2: set ``loaded`` (and call on_loaded once) when the journals were
        read and the EDDiscovery archive is done, failed or off."""
        if self.loaded.is_set() or not self._refreshed:
            return
        if (self.edd_state or {}).get("state") not in ("off", "ready", "error"):
            return
        with self._lock:
            if self.loaded.is_set():
                return
            self.loaded.set()
        if self.on_loaded is not None:
            self.on_loaded()

    # ------------------------------------------------------- EDD archive
    def use_edd(self, path: Optional[str]) -> None:
        """Read the EDDiscovery archive at ``path`` from now on (None: off,
        its events are dropped at once)."""
        with self._lock:
            if path == self._edd_path:
                return
            self._edd_path = path
            self._edd_raw, self._edd, self._edd_sig, self._edd_last = [], [], None, ""
            self.edd_state = {"state": "waiting", "path": path} if path else {"state": "off"}
            self._bump()
        self._scanned = 0.0
        self._kick_edd()
        self._settle()                         # F2: switched off - nothing more to wait for

    def edd_source(self) -> Optional[str]:
        """The EDDiscovery archive read from now on, None while it is off."""
        return self._edd_path

    def _kick_edd(self) -> None:
        """Start the background read of the archive when one is due."""
        with self._lock:
            due = self._edd_due()
        if due:
            threading.Thread(target=self._load_edd, args=(due,), name="fis-edd-archive", daemon=True).start()

    def _edd_due(self) -> Optional[str]:
        """Under the lock: the path to read now, if a read is due."""
        path = self._edd_path
        if not path or self._edd_busy:
            return None
        if self._edd_sig is not None:
            if time.time() - self._edd_loaded < self.EDD_RELOAD_S:
                return None
            from . import eddarchive
            if eddarchive.signature(path) == self._edd_sig:
                return None
        self._edd_busy = True
        self.edd_state = dict(self.edd_state, state="loading", path=path)
        return path

    def _load_edd(self, path: str) -> None:
        """Worker: read the archive, hand it over for merging."""
        from . import eddarchive
        sig, t0 = eddarchive.signature(path), time.time()
        try:
            got: Optional[Dict[str, Any]] = eddarchive.read(path, EVENTS, Archive._take)
            state: Dict[str, Any] = {"state": "ready", "rows": got["rows"],
                                     "commanders": len(got["commanders"])}
        except Exception as exc:           # a broken or foreign file: say so, never stop the FIS
            got, state = None, {"state": "error", "error": str(exc)[:200]}
        state.update(path=path, seconds=round(time.time() - t0, 1))
        with self._lock:
            self._edd_busy = False
            moved = path != self._edd_path     # switched off or moved meanwhile
            if not moved:
                self._edd_loaded = time.time()
                self._edd_sig = sig if got else ("error",)
                self.edd_state = state
                if got:
                    self._edd_raw = got["events"]
                    self._bump()
        if moved:
            # final review (5.4): the new path's read was turned away while this one
            # ran (busy) - start it now, or ``loaded`` would wait until a page asks
            self._kick_edd()
        self._settle()                         # F2: the archive is read (or failed)

    def _merge_edd(self) -> None:
        """Under the lock: what the archive adds to the journals on disk."""
        from . import eddarchive
        local = (e for _p, (_s, lst) in self._files.items() for e in lst)
        self._edd = eddarchive.missing_from(local, self._edd_raw)
        self._edd_last = max((e.get("timestamp") or "" for e in self._edd), default="")
        if self.edd_state.get("state") == "ready":
            stamps = [e["timestamp"] for e in self._edd if e.get("event") != "Commander"]
            self.edd_state.update(added=len(stamps), first=min(stamps) if stamps else None)

    def refresh(self, force: bool = False) -> None:
        """Read the journals again - only the files that changed, and of a
        file that only grew only the new lines - at most every MIN_RESCAN_S
        unless forced. A5 (5.1.0): the reading and parsing happen outside the
        archive's lock; under it only the results are swapped in.
        F9 (5.4): until ``loaded`` a reader never waits for the start-up scan
        (a scan of more than MIN_RESCAN_S held every live page up) - it takes
        what is there; once loaded nothing changes."""
        if not force and time.time() - self._scanned < self.MIN_RESCAN_S:
            return
        if not force and not self.loaded.is_set() and self._scanning():
            return
        with self._refresh_lock:
            self._scanned = time.time()
            paths = sorted(glob.glob(os.path.join(self.journal_dir, "Journal.*.log")))
            with self._lock:
                known = {p: (self._files.get(p), self._tails.get(p)) for p in paths}
            fresh: Dict[str, Any] = {}
            for p in paths:
                got = self._fresh(p, *known[p])
                if got is not None:
                    fresh[p] = got
            with self._lock:
                changed, added = self._swap_in(fresh)
                for p in list(self._files):
                    if p not in paths:
                        del self._files[p]
                        self._tails.pop(p, None)
                        self._heads.pop(p, None)
                        changed, added = True, None
                if changed:                    # the journals on disk changed: what the archive adds, again
                    self._bump(added)
            self._refreshed = True             # F2: every journal read once
        self._kick_edd()
        self._settle()

    NEWEST_SLACK_S = 2       # F11: files written this close to the last one count as newest

    def refresh_newest(self) -> None:
        """F11 (5.4): read only the journal the game writes to now - the new
        lines of a file that grew (the A5 tail read of ``refresh``, the same
        parsing and filter), for MINING LIVE every 1.2 s. No stat of every
        journal, no wait for MIN_RESCAN_S.

        Until the journals were read once it is the plain ``refresh()``: it
        never waits for a running start-up scan (F9), and without one it
        reads every journal once, as before. When the set of journal files
        changed (a new session began a new journal, or one was removed) it
        is the full ``refresh(force=True)``: the new file is read whole and
        the one before it gets its last lines too.

        The revision rises under the archive's lock exactly when ``refresh``
        would raise it for the same files: F6a (5.4) when a file's kept
        events changed (before: when its signature changed)."""
        if not self._refreshed:
            self.refresh()
            return
        paths = set(glob.glob(os.path.join(self.journal_dir, "Journal.*.log")))
        with self._lock:
            same = paths == set(self._files)
        if not same:
            self.refresh(force=True)
            return
        with self._refresh_lock:
            with self._lock:
                known = {p: (self._files.get(p), self._tails.get(p)) for p in self._newest_known()}
            fresh = {p: got for p, got in ((p, self._fresh(p, *k)) for p, k in known.items()) if got is not None}
            if not fresh:
                return
            with self._lock:                   # the file list only changes under _refresh_lock
                changed, added = self._swap_in(fresh)
                if changed:
                    self._bump(added)

    def _swap_in(self, fresh: Dict[str, Any]) -> Tuple[bool, Optional[List[Dict[str, Any]]]]:
        """Under the lock: take over what was read of the changed files.
        (did any kept event change, the new events when they are nothing but
        DRIP at the end of the newest journal - else None)."""
        changed, added = False, None
        for p, (sig, events, tail, head) in fresh.items():
            old = self._files.get(p)
            if self._moved(old, events):
                added = None if changed or p != max(self._files, default=p) else self._drip(old, events)
                changed = True
            self._files[p] = (sig, events)
            self._tails[p] = tail
            if head is not None:
                self._heads[p] = head
        return changed, added

    def _bump(self, added: Optional[List[Dict[str, Any]]] = None) -> None:
        """Under the lock: a new revision; ``calm`` follows unless the change
        was DRIP alone (``added``). Those events go to the end of the lists
        already made and the login stays; anything else is put together and
        sorted anew when it is asked for."""
        was, self.rev = self.rev, self.rev + 1
        if added is None:
            self.calm = self.rev
        lists = {k[1]: evs for k, evs in self._evcache.items() if k[0] == was}
        first = added[0]["timestamp"] if added else ""
        if not added or first <= self._edd_last or any(evs and evs[-1]["timestamp"] > first for evs in lists.values()):
            if self._edd_raw:
                self._merge_edd()
            return
        self._evcache = {(self.rev, fid): evs + [e for e in added if fid in (None, ALL_COMMANDERS, e["_fid"])]
                         for fid, evs in lists.items()}
        if self._cmdr is not None and self._cmdr[0] == was:
            self._cmdr = (self.rev, self._cmdr[1])

    @staticmethod
    def _drip(old: Any, events: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        """5.6 (T11 session, 22.12.2026): the new events of a journal that
        grew by nothing but DRIP, in time order and each with its commander;
        else None - also when the file was read whole again (a rewritten
        journal: equal events, but new objects)."""
        was = old[1] if old else []
        new = events[len(was):]
        if not was or not events or events[0] is not was[0] or events[:len(was)] != was:
            return None
        if any(e["event"] not in DRIP or not e.get("_fid") for e in new):
            return None
        stamps = [e.get("timestamp") or "" for e in new]
        return new if stamps[0] and stamps == sorted(stamps) else None

    @staticmethod
    def _moved(old: Any, events: List[Dict[str, Any]]) -> bool:
        """F6a (5.4): a file read again brings other kept events than the
        stored ones. The revision rises only then: a journal change that only
        brought lines the filter drops (``Music``, ``ReceiveText`` ...) or
        half a line changes nothing of the archive an answer reads - its
        event lists (the read offsets and file signatures only steer the
        next read). The revision is no clock: such lines used to raise it
        every few seconds in play, and an answer that also depends on the
        time keeps that part in its own key or sets it when asked (fleet()'s
        transfers, GALAXY, DAILY P&L, PLANET's Rhino, STATISTICS - the F6
        review). A grown file's list is the old one plus the new events, so
        this is a length check, or a compare of the same objects."""
        return events != (old[1] if old else [])

    def _newest_known(self) -> List[str]:
        """Under the lock (F11): the journals written last, by the change
        time of their last read - usually one; two at a session change."""
        if not self._files:
            return []
        top = max(sig[0] for sig, _lst in self._files.values())
        return [p for p, (sig, _lst) in self._files.items() if sig[0] >= top - self.NEWEST_SLACK_S]

    TAIL_CHECK = 64          # bytes before the read end that must still match

    def _fresh(self, p: str, old: Any, tail: Any) -> Optional[Tuple[Any, List[Dict[str, Any]], Any, Any]]:
        """Outside the lock: (signature, events, tail, head - None: kept) of a
        changed file, or None when it is unchanged. A file that only grew is read from where
        the last complete line ended; one that shrank or whose bytes there
        differ (the game rewrote it) is read whole."""
        try:
            st = os.stat(p)
        except OSError:
            return None
        sig = (int(st.st_mtime), st.st_size)
        if old and old[0] == sig:
            return None
        if old and tail and st.st_size >= tail[0] and self._same_before(p, tail):
            events, end, fid, last = self._read_from(p, tail[0], tail[1])
            return sig, old[1] + events, (end, fid, last), None
        events, end, fid, last = self._read_from(p, 0, None)
        return sig, events, (end, fid, last), self._head(p)

    def _same_before(self, p: str, tail: Tuple[int, Optional[str], bytes]) -> bool:
        """The file's first bytes and those before the last read end are
        still the same (else the game rewrote it: read it whole)."""
        end, _fid, last = tail
        head = self._heads.get(p)
        try:
            with open(p, "rb") as fh:
                if head is not None and fh.read(len(head)) != head:
                    return False
                fh.seek(max(0, end - len(last)))
                return fh.read(len(last)) == last
        except OSError:
            return False

    def _head(self, p: str) -> bytes:
        try:
            with open(p, "rb") as fh:
                return fh.read(self.TAIL_CHECK)
        except OSError:
            return b""

    @staticmethod
    def _read(path: str) -> List[Dict[str, Any]]:
        """The events of one journal file the FIS needs, slimmed, each tagged
        with the commander (FID) logged in when it happened."""
        return Archive._read_from(path, 0, None)[0]

    @staticmethod
    def _read_from(path: str, start: int, fid: Optional[str]
                   ) -> Tuple[List[Dict[str, Any]], int, Optional[str], bytes]:
        """The events from byte ``start`` to the last complete line, the
        offset after it, the commander logged in then and the TAIL_CHECK
        bytes before it. A line still being written is left for next time."""
        # one journal folder can hold several commanders: every event is
        # tagged with the commander (FID) that was logged in when it happened
        out: List[Dict[str, Any]] = []
        end = start
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                data = fh.read()
        except OSError:
            return out, start, fid, b""
        cut = data.rfind(b"\n") + 1            # complete lines ...
        rest = data[cut:].strip()
        if rest:                                # ... and a last one without its newline yet,
            try:                                # when it is already whole JSON
                json.loads(rest.decode("utf-8", errors="replace"))
                cut = len(data)
            except ValueError:
                pass                            # still being written: next time
        end = start + cut
        for raw in data[:cut].splitlines():
            if b'"event"' not in raw:
                continue
            compact = raw.replace(b" ", b"")
            seen_only = _KEEP.search(compact) is None
            if seen_only and not _CRIME_EVENT.search(compact, 0, _CRIME_HEAD):
                continue
            try:
                e = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if seen_only:                       # CMDR STATUS: a crime event the FIS does not read yet
                e = {"event": e.get("event"), "timestamp": e.get("timestamp")}
            fid = Archive._take(e, fid, out)
        last = b""
        if end:
            try:
                with open(path, "rb") as fh:
                    fh.seek(max(0, end - Archive.TAIL_CHECK))
                    last = fh.read(min(end, Archive.TAIL_CHECK))
            except OSError:
                last = b""
        return out, end, fid, last

    @staticmethod
    def _take(e: Dict[str, Any], fid: Optional[str], out: List[Dict[str, Any]]) -> Optional[str]:
        """One journal line into ``out``, slimmed and tagged with the
        commander; returns the commander (FID) logged in from then on. The
        same for the journals on disk and the EDDiscovery archive."""
        if e.get("event") in ("Commander", "LoadGame"):
            fid = e.get("FID") or fid
            out.append({"event": "Commander", "timestamp": e.get("timestamp"),
                        "_fid": fid, "Name": e.get("Name") or e.get("Commander")})
            if e.get("event") == "LoadGame":      # session start (hazard log)
                # GAIN / LOSS needs the balance and the ship at login (AU1, 18.11.)
                out.append({"event": "LoadGame", "timestamp": e.get("timestamp"), "_fid": fid,
                            **{k: e[k] for k in ("Credits", "ShipID", "Ship", "ShipName") if k in e}})
            return fid
        slim = Archive._slim(e)
        if slim is not None:
            slim["_fid"] = fid
            out.append(slim)
        return fid

    @staticmethod
    def _slim(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """What the FIS keeps of an event (big ones slimmed); None: not kept."""
        f = _SLIM.get(e.get("event"))
        return f(e) if f is not None else e

    def commander(self) -> Tuple[Optional[str], Optional[str]]:
        """(FID, name) of the commander logged in last.

        F5 (5.4): scanned once per revision, not on every call (22-27 calls
        per cockpit display answer). The revision is the whole key: every
        change of the event lists (journals read, EDDiscovery archive merged
        or switched) raises it under the same lock hold, and the scan and
        the memo happen under one lock hold too, so a remembered answer is
        always the one of the lists of its revision.

        F10 (5.4): until the journals were read once (the start-up scan
        still runs) the last login of the newest journal alone, when it has
        one - so SYSTEM, BRIEFING and EQUIPMENT have the right commander from
        the first second. Never remembered as the archive's answer; once the
        journals are read it is the full scan, as before."""
        self.refresh()
        if not self._refreshed:
            early = self._early_commander()
            if early[0]:
                return early
        with self._lock:
            memo = self._cmdr
            if memo is None or memo[0] != self.rev:
                memo = self._cmdr = (self.rev, self._last_commander())
        return memo[1]

    def _last_commander(self) -> Tuple[Optional[str], Optional[str]]:
        """Under the lock: the full scan for the last login with a FID."""
        last = None
        for lst in self._lists():
            for e in lst:
                if e["event"] == "Commander" and e.get("_fid"):
                    last = e
        return (last["_fid"], last.get("Name")) if last else (None, None)

    def _early_commander(self) -> Tuple[Optional[str], Optional[str]]:
        """F10 (5.4): (FID, name) of the last login in the newest journal
        (the archive's own file order), read once per (file, change time,
        size); (None, None) without one."""
        paths = sorted(glob.glob(os.path.join(self.journal_dir, "Journal.*.log")))
        if not paths:
            return None, None
        try:
            st = os.stat(paths[-1])
        except OSError:
            return None, None
        key = (paths[-1], st.st_mtime_ns, st.st_size)
        memo = self._early
        if memo is None or memo[0] != key:
            memo = self._early = (key, Archive._login_in(paths[-1]))
        return memo[1]

    @staticmethod
    def _login_in(path: str) -> Tuple[Optional[str], Optional[str]]:
        """F10: the last login with a FID of one journal file, as the full
        scan finds it in that file (the same _take, the commander carried
        within the file); unreadable or half-written lines are skipped."""
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return None, None
        out: List[Dict[str, Any]] = []
        fid: Optional[str] = None
        for raw in data.splitlines():
            if b'"Commander"' not in raw and b'"LoadGame"' not in raw:
                continue
            try:
                e = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("event") in ("Commander", "LoadGame"):
                fid = Archive._take(e, fid, out)
        last = next((e for e in reversed(out) if e["event"] == "Commander" and e.get("_fid")), None)
        return (last["_fid"], last.get("Name")) if last else (None, None)

    def events(self, fid: Optional[str] = None) -> List[Dict[str, Any]]:
        """Events of one commander (default: the one logged in last). With
        ALL_COMMANDERS every commander's events - for shared knowledge (what
        rings and planets yield): only the exploration is per commander."""
        self.refresh()
        if fid is None:
            fid = self.commander()[0]
        every = fid == ALL_COMMANDERS
        with self._lock:
            key = (self.rev, fid)
            hit = self._evcache.get(key)
            if hit is not None:
                return list(hit)
            evs = _owned(self._lists(), fid, every)
            self._evcache = {k: v for k, v in self._evcache.items() if k[0] == self.rev}
            self._evcache[key] = evs
        return list(evs)

    def _lists(self) -> List[List[Dict[str, Any]]]:
        """Under the lock: the event lists, the EDDiscovery archive first (so
        the journals on disk name the commander logged in last)."""
        return [self._edd] + [lst for _p, (_s, lst) in sorted(self._files.items())]

    # -------------------------------------------------------------- ships
    def ship_names(self, evs: Iterable[Dict[str, Any]]) -> Dict[str, str]:
        """Internal ship type -> display name, learnt from the journal itself."""
        names: Dict[str, str] = {}
        for e in evs:
            if e["event"] == "StoredShips":
                for s in (e.get("ShipsHere") or []) + (e.get("ShipsRemote") or []):
                    if s.get("ShipType_Localised"):
                        names[(s.get("ShipType") or "").lower()] = s["ShipType_Localised"]
            elif e["event"] in ("ShipyardSwap", "ShipyardBuy", "ShipyardNew", "ShipTargeted"):
                for k in ("ShipType", "Ship", "StoreOldShip", "SellOldShip"):
                    loc = e.get(k + "_Localised")
                    if e.get(k) and loc:
                        names[str(e[k]).lower()] = loc
        return names

    def memo(self, name: str, build: Callable[[], Any], clone: Callable[[Any], Any] = copy.deepcopy,
             calm: bool = False) -> Any:
        """OP1 (5.1.0): ``build()`` once per journal state (revision, commander,
        EDDiscovery archive) - MINING, CARRIER and STATISTICS each asked for
        fleet() and carrier() anew, 0.3-0.4 s apiece with the archive on.
        Every caller gets its own copy (``clone``, a deep copy unless the
        caller says otherwise), so none can change another's.

        F8 (5.4): open to every replay of the archive alone that several
        pages share. ``build`` must read nothing but this archive's events
        (anything else - files, the database, the time - belongs outside or
        in the caller's own key). Two requests at once may both build; each
        result is whole, the later one stays.

        ``calm`` (5.6): for a replay that reads none of the DRIP events - it
        stays through a mining session."""
        key = self.state_key()
        if calm:
            key = (self.calm,) + key[1:]
        with self._lock:
            hit = self._memos.get(name)
        if hit is None or hit[0] != key:
            hit = (key, build())
            with self._lock:
                self._memos[name] = hit
        return clone(hit[1])

    def state_key(self) -> Tuple[Any, Optional[str], Any]:
        """The journal state memo() keys on: (revision, commander, EDDiscovery
        archive state). F4 (5.4): read it before the events you build from -
        then a newer state can only cost a rebuild, never a stale hit."""
        return (self.rev, self.commander()[0], (self.edd_state or {}).get("state"))

    def activity(self) -> Dict[str, Any]:
        """F4 (5.4): statement.activity_table of events() once per journal
        state - the statement and DAILY P&L walked the same spans apiece
        (timed_spans, ~0.3 s each with the archive on). Spans and ends are
        tuples, shared; the dicts are the caller's own copies."""
        from . import statement
        return self.memo("activity", lambda: statement.activity_table(self.events()),
                         clone=lambda t: dict(t, mains=dict(t["mains"]), all=dict(t["all"])))

    def timestamps(self) -> Tuple[float, ...]:
        """F4 (5.4): every time a period cut (``since``) is compared with -
        the events' and the own carrier's balance readings and transfers -
        sorted, once per journal state (shared: a tuple)."""
        def build() -> Tuple[float, ...]:
            got = {parse_ts(e.get("timestamp")) for e in self.events()}
            car = self.carrier() or {}
            got.update(t for t, _b in car.get("balances") or [])
            got.update(x.get("ts") for x in car.get("transfers") or [])
            got.discard(None)
            return tuple(sorted(got))
        return self.memo("timestamps", build, clone=lambda t: t)

    def known_carriers(self) -> Dict[str, Dict[str, Any]]:
        """F8 (5.4): carriers.known_carriers of events() once per journal
        state (SYSTEM, the cockpit display, SHIP, GALAXY and KNOWN CARRIERS
        each replayed it, 0.4-0.6 s apiece); a deep copy for every caller."""
        from . import carriers
        return self.memo("known_carriers", lambda: carriers.known_carriers(self.events()), calm=True)

    def positions(self) -> Dict[str, List[float]]:
        """F8 (5.4): system name -> StarPos from events(), the newest one,
        once per journal state (galaxy._positions). The caller gets its own
        dict; the positions in it are shared, read them only."""
        return self.memo("positions", self._positions, dict, calm=True)

    def _positions(self) -> Dict[str, List[float]]:
        pos: Dict[str, List[float]] = {}
        for e in self.events():
            p = star_pos(e.get("StarPos"))
            if p and e.get("StarSystem"):
                pos[e["StarSystem"]] = p
        return pos

    def fleet(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Every ship you own: where it is, its last known fitting and roles
        (cached per journal state). F6 review (5.4): whether a ship sent
        with a ShipyardTransfer is still in transit is the one part that
        moves with the clock - set here, at ``now`` (default: the time now),
        not in the memo."""
        out = self.memo("fleet", self._fleet, calm=True)
        now = time.time() if now is None else now
        for it in out["ships"]:
            if "_transit_until" in it:
                done = it.pop("_transit_until")
                if done is not None:
                    it["in_transit"] = done > now
        return out

    def _fleet(self) -> Dict[str, Any]:
        evs = self.events()
        names = self.ship_names(evs)
        loadouts, sold, stored, current = _fleet_history(evs)
        ships = _hangar(stored)
        _stored_since(evs, ships, stored, until=True)        # in_transit at the time asked: fleet()
        stored_ts = stored.get("timestamp") if stored else ""
        # StoredShips never lists the ship you sit in: the one active when the
        # list was written belongs to the fleet even when its Loadout is older
        active_at_list = None
        for e in evs:
            if (e.get("timestamp") or "") > stored_ts:
                break
            if e["event"] == "Loadout" and e.get("ShipID") is not None:
                active_at_list = int(e["ShipID"])
        fits = _fittings(evs, ships, loadouts)
        for sid, lo in loadouts.items():
            if sid in ships or sid in sold:
                continue
            # not in the last hangar list: only ships bought or flown since
            if stored and (lo.get("timestamp") or "") < stored_ts and sid not in (current, active_at_list):
                continue
            ships.setdefault(sid, {"id": sid})["type"] = (lo.get("Ship") or "").lower()
            fits[sid] = lo
        vehicles = _launched_vehicles(evs)
        engineers = fsd_engineers(evs)
        for sid, lo in fits.items():
            _fit_entry(ships[sid], lo, vehicles.get(sid, ()))
            if ships[sid].get("fsd"):
                ships[sid]["fsd"]["hint"] = fsd_hint(ships[sid]["fsd"], engineers)
        if current is not None and current in ships:
            ships[current]["current"] = True
        for it in ships.values():
            it["size"] = ship_size(it.get("type"))
            it["type_name"] = names.get(it.get("type") or "", (it.get("type") or "?").replace("_", " ").title())
        stored_info = ({"station": stored.get("StationName"), "system": stored.get("StarSystem"),
                        "market_id": stored.get("MarketID"), "ts": stored.get("timestamp")}
                       if stored else None)
        order = sorted(ships.values(), key=lambda s: (not s.get("current"), s.get("stored_at") != "here",
                                                      s.get("type_name") or ""))
        return {"ships": order, "hangar": stored_info, "names": names, "fsd_engineers": engineers}

    def dss(self, sys_id64: int, body_id: int) -> Optional[Dict[str, Any]]:
        """Last surface scan of a body: probes used against the efficiency target."""
        last = None
        for e in self.events():
            if (e["event"] == "SAAScanComplete" and e.get("SystemAddress") == sys_id64
                    and e.get("BodyID") == body_id):
                last = e
        if last is None:
            return None
        p, tg = last.get("ProbesUsed"), last.get("EfficiencyTarget")
        return {"probes": p, "target": tg, "efficient": p is not None and tg is not None and p <= tg,
                "ts": last.get("timestamp")}

    def organic_values(self) -> Dict[str, Dict[str, int]]:
        """Species -> value and first-logged bonus, from your own sales of
        organic data. F8 (5.4): once per journal state, a copy per caller."""
        return self.memo("organic_values", self._organic_values, calm=True)

    def _organic_values(self) -> Dict[str, Dict[str, int]]:
        out: Dict[str, Dict[str, int]] = {}
        for e in self.events():
            if e["event"] != "SellOrganicData":
                continue
            for b in e.get("BioData") or []:
                name = b.get("Species_Localised") or b.get("Species")
                if name:
                    out[name] = {"value": int(b.get("Value") or 0), "bonus": int(b.get("Bonus") or 0)}
        return out

    def current_loadout(self) -> Optional[Dict[str, Any]]:
        """The newest Loadout event, or None."""
        last = None
        for e in self.events():
            if e["event"] == "Loadout":
                last = e
        return last

    # ------------------------------------------------------------ carrier
    def own_carrier_events(self) -> List[Dict[str, Any]]:
        """events() without the CarrierJumps of someone else's carrier: riding
        along on a stranger's carrier (docked or aboard on foot) writes a
        CarrierJump too, and that moved "your" carrier in CARRIER and GALAXY
        - for a commander without a carrier it even invented one.

        F8 (5.4): once per journal state (CARRIER and GALAXY asked twice per
        answer); every caller gets its own list of the shared events, as
        from events()."""
        return self.memo("own_carrier_events", self._own_carrier_events, list)

    def _own_carrier_events(self) -> List[Dict[str, Any]]:
        from . import carriers

        def jumps() -> Dict[int, Dict[str, Any]]:
            evs = self.events()
            return {id(e): e for e, foreign in zip(evs, carriers.own_jump_flags(evs)) if foreign}
        # 5.6: whose jumps they were stays through a mining session (the events are kept: their ids hold)
        others = self.memo("foreign_jumps", jumps, clone=lambda d: d, calm=True)
        return [e for e in self.events() if id(e) not in others]

    def access_events(self) -> List[Dict[str, Any]]:
        """5.6: the events docking_access reads (carriers.is_access_event) - every
        cockpit display answer walked the whole journal for them, twice."""
        from . import carriers

        def build() -> List[Dict[str, Any]]:
            return [e for e in self.events() if carriers.is_access_event(e)]
        return build() if loading(self) else self.memo("access_events", build, list, calm=True)

    def ammo_full(self) -> Dict[tuple, int]:
        """5.6: shipview._ammo_full of the events, once per calm journal state."""
        from . import shipview
        if loading(self):                      # F9: nothing kept from the empty archive
            return shipview._ammo_full(self)
        return self.memo("ammo_full", lambda: shipview._ammo_full(self), dict, calm=True)

    def carrier(self) -> Optional[Dict[str, Any]]:
        """The own carrier from the journals: stats, location, fuel, load, jump
        history, a pending jump with its tritium, upkeep and changed
        services (cached per journal state)."""
        return self.memo("carrier", self._carrier, calm=True)

    def _carrier(self) -> Optional[Dict[str, Any]]:
        c = _CarrierLog()
        for e in self.own_carrier_events():
            c.feed(e)
        if c.stats is None:
            return None
        pos, pend, fuel, load = c.pos, c.pend, c.fuel, c.load
        learn = learn_tritium(_jump_rows(c.jumps, pos))
        model = learn["model"]
        hist = []
        for j in c.jumps[-12:]:
            a, b = pos.get(j["from"]), pos.get(j["to"])
            ly = math.dist(a, b) if a and b else None
            hist.append({"from": j["from"], "to": j["to"], "ly": round(ly, 1) if ly else None,
                         "used": ((j["before"] - j["after"])
                                  if j.get("before") is not None and j.get("after") is not None else None),
                         "predicted": tritium_for_jump(ly, j["load"] or 0, j["before"] or 0, model) if ly else None,
                         "ts": j.get("arrived") or j.get("ts")})
        pending = None
        if pend and not pend.get("arrived"):
            a, b = pos.get(pend["from"]), pos.get(pend["to"])
            ly = math.dist(a, b) if a and b else None
            pending = {"to": pend["to"], "body": pend.get("body"), "departure": pend.get("departure"),
                       "ly": round(ly, 1) if ly else None,
                       "tritium": tritium_for_jump(ly, load or 0, fuel or 0, model) if ly else None}
        return {"stats": c.stats, "location": c.loc, "arrived": c.arrived_ts, "fuel": fuel, "load": load,
                "tritium_model": learn,
                "jumps": hist, "pending": pending, "upkeep": weekly_cost(c.balances, c.transfers),
                "services_changed": c.services,
                # PL2: the balance over time and your transfers, for GAIN / LOSS
                "balances": list(c.balances), "transfers": list(c.transfers)}


def type_label(names: Dict[str, str], typ: Optional[str]) -> str:
    """A ship type for people: the game's own name from the journal, else
    the ship table's name (B5, 5.6.0: "smallcombat01_nx" -> "Kestrel Mk II"),
    else the internal one made readable ("new_ship_x" -> "New Ship X")."""
    from .targetnames import SHIP_NAMES    # here: targetnames reaches fleet through equipment
    t = (typ or "").lower()
    return names.get(t) or SHIP_NAMES.get(t) or (t.replace("_", " ").title() if t else "?")


def upkeep_between(balances: List[Tuple[float, int]], transfers: List[Dict[str, Any]],
                   since: Optional[float], min_days: float = 3.0,
                   until: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """
    PL2: what the carrier cost over a period - its balance (CarrierStats)
    at the first and the last reading from `since` on, your own transfers
    to and from it taken out. An estimate: market income of other
    commanders at the carrier cannot be told apart, so it can come out too
    low; positive drift gives no cost. None below min_days of readings.
    """
    # `until` (GV1) ends the period: readings from then on are left out
    pts = [(t, b) for t, b in balances if (since is None or t >= since) and (until is None or t < until)]
    if len(pts) < 2 or (pts[-1][0] - pts[0][0]) / 86400.0 < min_days:
        return None
    (t0, b0), (t1, b1) = pts[0], pts[-1]
    net_tr = sum(x["deposit"] - x["withdraw"] for x in transfers if t0 < x["ts"] <= t1)
    drift = b1 - b0 - net_tr
    return {"cost": int(round(-drift)) if drift < 0 else None, "drift": int(round(drift)),
            "days": round((t1 - t0) / 86400.0, 1), "readings": len(pts), "from": t0, "to": t1}


def weekly_cost(balances: List[Tuple[float, int]], transfers: List[Dict[str, Any]],
                min_days: float = 10.0) -> Optional[Dict[str, Any]]:
    """
    What the carrier costs per week, estimated from its balance over time
    with your own bank transfers taken out. Market income (other commanders
    trading at the carrier) cannot be separated, so the estimate can come out
    too low or even positive - then it says so instead of inventing a number.
    """
    if len(balances) < 2:
        return None
    t0, b0 = balances[0]
    t1, b1 = balances[-1]
    days = (t1 - t0) / 86400.0
    if days < min_days:
        return None
    net_tr = sum(x["deposit"] - x["withdraw"] for x in transfers if t0 < x["ts"] <= t1)
    drift = (b1 - b0 - net_tr) / days * 7.0           # credits per week, negative = cost
    return {"per_week": int(round(-drift)) if drift < 0 else None, "drift_per_week": int(round(drift)),
            "days": round(days, 0), "since": t0}
