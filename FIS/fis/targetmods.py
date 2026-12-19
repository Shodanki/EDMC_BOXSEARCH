# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0: the modules of a locked ship, as far as the commander has cycled its subsystems.

A fully scanned ship gives one module per ShipTargeted while its subsystems are cycled
(`Subsystem` "$hpt_plasmaaccelerator_fixed_large_name;", `Subsystem_Localised`, `SubsystemHealth`;
war zone 19.12.2026: a Python Mk II gave weapons, chaff, heat sink, shield boosters and its core
modules). The game names a module type, not its slot: two equal weapons are one entry here. Nothing
else tells another ship's fit - without cycling there is no list.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# weapon token -> (label, damage): "heavy" weapons raise the danger
WEAPONS = {
    "plasmaaccelerator": ("Plasma accelerator", "heavy"), "railgun": ("Rail gun", "heavy"),
    "advancedtorppylon": ("Torpedoes", "heavy"),
    "beamlaser": ("Beam laser", "thermal"), "pulselaser": ("Pulse laser", "thermal"),
    "burstlaser": ("Burst laser", "thermal"),
    "multicannon": ("Multi-cannon", "kinetic"), "cannon": ("Cannon", "kinetic"),
    "slugshot": ("Fragment cannon", "kinetic"),
    "dumbfiremissilerack": ("Missiles", "explosive"), "basicmissilerack": ("Seeker missiles", "explosive"),
    "drunkmissilerack": ("Pack-hound missiles", "explosive"), "minelauncher": ("Mines", "explosive"),
    "flakmortar": ("Remote flak", "explosive"),
}
# defence token -> label
DEFENCE = {
    "chafflauncher": "Chaff", "electroniccountermeasure": "ECM", "plasmapointdefence": "Point defence",
    "heatsinklauncher": "Heat sink", "shieldbooster": "Shield booster", "shieldcellbank": "Shield cell bank",
}
# core module token -> label (the game sends no Subsystem_Localised for some, 19.12.: a Clipper's drive)
CORE = {
    "drive": "Drive", "powerplant": "Power plant", "hyperdrive": "FSD", "lifesupport": "Life support",
    "powerdistributor": "Power distributor", "shieldgenerator": "Shield generator", "sensors": "Sensors",
    "fsdinterdictor": "Interdictor", "modularcargobaydoor": "Cargo hatch", "fueltank": "Fuel tank",
}
# hardpoints and utilities that are no threat
UTILITY = ("cargoscanner", "cloudscanner", "crimescanner", "mrascanner", "antiunknownshutdown", "xenoscanner",
           "mininglaser", "mining")
SIZES = {"small": "S", "medium": "M", "large": "L", "huge": "H"}
MOUNTS = ("fixed", "gimbal", "turret")


def module_key(raw: Any) -> str:
    """"$hpt_beamlaser_gimbal_medium_name;" -> "hpt_beamlaser_gimbal_medium"."""
    k = str(raw or "").strip().lower().lstrip("$").rstrip(";")
    return k[:-5] if k.endswith("_name") else k


def note(mods: Optional[Dict[str, Any]], e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The modules seen so far, with this ShipTargeted's subsystem added (a new dict); None without any."""
    out = dict(mods or {})
    if e.get("Subsystem"):
        h = e.get("SubsystemHealth")
        out[module_key(e["Subsystem"])] = {
            "name": e.get("Subsystem_Localised") or e.get("Subsystem"),
            "health": float(h) / 100.0 if isinstance(h, (int, float)) and not isinstance(h, bool) else None}
    return out or None


def classify(key: str) -> Dict[str, Any]:
    """group (weapon / defence / utility / core), label, damage, size letter and mount of a module key."""
    parts = key.split("_")
    tok = parts[1] if len(parts) > 1 else ""
    if parts[0] == "int" and tok in DEFENCE:              # a shield cell bank refills the shields
        return {"group": "defence", "kind": tok, "label": DEFENCE[tok]}
    if parts[0] != "hpt" or not tok:
        return {"group": "core", "kind": parts[0] if parts[0] in CORE else tok,
                "label": CORE.get(parts[0]) or CORE.get(tok)}
    size = next((SIZES[p] for p in parts if p in SIZES), None)
    mount = next((p for p in parts if p in MOUNTS), None)
    if tok in DEFENCE:
        return {"group": "defence", "kind": tok, "label": DEFENCE[tok]}
    if tok in UTILITY:
        return {"group": "utility", "kind": tok}
    label, dmg = WEAPONS.get(tok, (None, None))
    if size == "H" and dmg != "heavy":
        dmg = "heavy" if dmg is None else dmg
    return {"group": "weapon", "kind": tok, "label": label, "damage": dmg, "size": size, "mount": mount,
            "heavy": dmg == "heavy" or size == "H"}


def summary(mods: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The seen modules by group, in the order the commander cycled them: weapons (label, size, mount,
    health), defence, core (name, health); heavy is true when a plasma accelerator, rail gun, torpedo or a
    huge weapon was seen. None without any module."""
    if not mods:
        return None
    out: Dict[str, Any] = {"weapons": [], "defence": [], "core": [], "heavy": False}
    for key, m in mods.items():
        c = classify(key)
        item = {"kind": c.get("kind"), "name": m.get("name"), "health": m.get("health")}
        if c["group"] == "weapon":
            item.update(label=c["label"], size=c["size"], mount=c["mount"], damage=c["damage"])
            out["weapons"].append(item)
            out["heavy"] = out["heavy"] or c["heavy"]
        elif c["group"] == "defence":
            item["label"] = c["label"]
            out["defence"].append(item)
        elif c["group"] == "core":
            item["label"] = c["label"]
            out["core"].append(item)
    return out


def raise_danger(d: Optional[Dict[str, Any]], mods: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """threatwarn's danger with heavy weapons seen: one point more and the reason "why_heavy" (the same
    levels: low up to 1 point, medium up to 3, high above)."""
    if not d or not mods or not mods.get("heavy"):
        return d
    score = int(d.get("score") or 0) + 1
    return dict(d, score=score, level="low" if score <= 1 else "medium" if score <= 3 else "high",
                why=list(d.get("why") or []) + ["why_heavy"], args=list(d.get("args") or []) + [{}])


def _item(w: Dict[str, Any]) -> str:
    return " ".join(x for x in (w.get("label") or w.get("name") or "?", w.get("size") or "") if x)


def line_texts(mods: Dict[str, Any]) -> List[str]:
    """The plain lines' parts: "WEAPONS · Plasma accelerator L · ...", "DEFENCE · Chaff · ..."."""
    out = []
    if mods.get("weapons"):
        out.append(" · ".join(["WEAPONS"] + [_item(w) for w in mods["weapons"]]))
    if mods.get("defence"):
        out.append(" · ".join(["DEFENCE"] + [d.get("label") or d.get("name") or "?" for d in mods["defence"]]))
    return out
