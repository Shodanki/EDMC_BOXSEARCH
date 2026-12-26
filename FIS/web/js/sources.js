// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// 19.12.2026 (user: say what is live and what only follows events, and which): where each
// block of the FIS gets its values and when they change. One table for the chips on the
// frames (srcParts, registered with ui.js frame()), the line at the foot of each page (app.js)
// and the cockpit display pages (display.js).
//
// Kinds: live (Status.json, rewritten by the game about once a second while you fly, read
// by the FIS twice a second), events (journal events - between them the value stays as it
// was), journal (counted from all journals, read again at most every 20 s), db (the
// plugin's database: scans and visits), file (a companion file the game writes, read when
// the page asks), capi (Frontier's companion API through EDMC).

import { N_, t } from "./i18n.js";
import { el, setSrcMaker } from "./ui.js";

export const KINDS = ["live", "events", "journal", "db", "file", "capi"];

export const LABEL = { live: N_("LIVE"), events: N_("EVENTS"), journal: N_("JOURNALS"), db: N_("DATABASE"),
  file: N_("FILE"), capi: "cAPI" };

const HOW = {
  live: N_("LIVE – Status.json ({what}): the game rewrites it about once a second while you fly, the FIS reads it twice a second."),
  events: N_("EVENTS – changes only when the game writes {what} to the journal; in between it stays as it was."),
  journal: N_("JOURNALS – counted from all your journals; read again at most every 20 s while the page is shown."),
  db: N_("DATABASE – the plugin's database (your scans and visits); new as soon as the plugin stores them."),
  file: N_("FILE – {what}, written by the game beside the journal; read when the page asks for it."),
  capi: N_("cAPI – Frontier's companion API through EDMC; at most every 15 min, only while EDMC is logged in."),
};

const HULL_NOTE = N_("The hull is never live: Status.json has no hull, and in a fight the game often writes no HullDamage. The value is the last one the game wrote – its time is shown with it.");
const ARRIVE = ["FSDJump", "Location", "CarrierJump"];
const DOCKING = ["DockingGranted", "Docked", "DockingCancelled", "DockingTimeout", "Undocked"];

// key -> {live: [Status.json fields], events: [journal events], journal, db, file: [files], capi, note}
export const SOURCES = {
  // ship bar
  "bar.system": { events: ARRIVE },
  "bar.fuel": { live: ["Fuel"], events: ["Loadout", "FuelScoop", "RefuelAll", "ReservoirReplenished"] },
  "bar.target": { live: ["Destination"], events: ["FSDTarget", "NavRoute", "StartJump"] },
  "bar.focus": { live: ["GuiFocus", "Flags"] },
  "bar.combat": { live: ["Flags"], events: ["UnderAttack", "ShieldState", "HullDamage", "Interdicted", "ShipTargeted", "Music"],
    note: N_("A fight counts from the last shot or combat music; it ends by itself after a quiet while.") },
  // SHIP
  "ship.status": { live: ["Flags", "Flags2"], events: ["Loadout", "HullDamage", "RepairAll", "HeatWarning", "HeatDamage",
    "CockpitBreached", "SystemsShutdown", "AfmuRepairs", "ModuleInfo", "Music"], file: ["ModulesInfo.json", "Cargo.json"],
    note: HULL_NOTE },
  "ship.target": { live: ["Destination"], events: ["ShipTargeted", "FSDTarget", "StartJump", "SupercruiseEntry", "Died"],
    note: N_("A locked ship's shield and hull are what the game wrote at the lock or the last scan stage – not live. Cycle its subsystems to see its modules.") },
  "ship.pad": { events: DOCKING },
  "ship.logistics": { live: ["Balance", "Fuel"], file: ["Cargo.json", "ShipLocker.json"] },
  "ship.controls": { live: ["FireGroup"], file: ["*.binds"] },
  "ship.cutaway": { events: ["Loadout"] },
  "ship.engineer": { live: ["Pips"], events: ["Loadout", "AfmuRepairs", "BuyAmmo", "Synthesis", "FactionKillBond", "UnderAttack"],
    file: ["ModulesInfo.json"], note: N_("Module health and ammunition are as of the last Loadout; a \"?\" marks a fight since then.") },
  "ship.report": { events: ["Loadout", "AfmuRepairs", "HullDamage", "RepairAll"], note: HULL_NOTE },
  "ship.qrh": { live: ["Flags"], events: ["Loadout"], journal: true },
  "ship.risk": { journal: true, db: true },
  "ship.hazard": { journal: true, events: ["HeatWarning", "HeatDamage", "CockpitBreached", "Interdicted", "UnderAttack"] },
  "ship.synthesis": { journal: true },
  // VEHICLE
  "vehicle.vehicle": { events: ["LaunchSRV", "DockSRV", "SRVDestroyed", "LaunchVessel", "DockVessel", "Disembark", "Embark"] },
  "vehicle.tank": { live: ["Fuel"] },
  "vehicle.cargo": { live: ["Cargo"], events: ["Cargo", "MiningRefined", "MaterialCollected"] },
  "vehicle.position": { live: ["Latitude", "Longitude", "Altitude", "Heading"] },
  "vehicle.switches": { live: ["Flags", "Flags2"] },
  "vehicle.activity": { events: ["ScanOrganic", "MaterialCollected", "MiningRefined", "Touchdown", "Liftoff"] },
  // PLANET, SYSTEM, BRIEFING
  "planet.surface": { live: ["Latitude", "Longitude", "Altitude", "Heading", "BodyName"], db: true },
  "planet.info": { db: true, note: N_("As the plugin stored the scan; the scan's age is shown.") },
  "system.map": { db: true, events: ARRIVE },
  "system.poi": { journal: true, db: true },
  "briefing.target": { events: ["FSDTarget", "NavRoute", ...ARRIVE], db: true },
  "briefing.approach": { live: ["BodyName", "Latitude", "Longitude"], db: true },
  "briefing.carriers": { journal: true, note: N_("Last known – where a carrier was when your journals last saw it.") },
  // CMDR
  "cmdr.status": { live: ["LegalState"], events: ARRIVE, note: N_("As of opening the page – open it again for the newest state.") },
  "cmdr.record": { journal: true },
};

// a page at the foot of the window: where the page as a whole comes from
export const VIEW_SOURCES = {
  briefing: { events: ["FSDTarget", "NavRoute", ...ARRIVE], live: ["Destination", "BodyName"], db: true },
  tactical: { db: true, events: ARRIVE, journal: true, live: ["Latitude", "Longitude", "BodyName"] },
  planet: { db: true },
  surface: { live: ["Latitude", "Longitude", "Altitude", "Heading"], db: true },
  galaxy: { db: true, events: ARRIVE },
  atlas: { db: true, note: N_("Read when the page opens or a filter changes.") },
  ship: { live: ["Flags", "Fuel", "Pips"], events: ["Loadout", "ShipTargeted", "HullDamage"], file: ["Cargo.json", "ModulesInfo.json"],
    note: HULL_NOTE },
  engineers: { journal: true },
  vehicle: { live: ["Flags", "Fuel", "Latitude", "Longitude"], events: ["LaunchSRV", "DockSRV", "Cargo", "ScanOrganic"] },
  carrier: { journal: true, capi: true },
  mining: { journal: true, file: ["Cargo.json"], db: true },
  ledger: { journal: true, live: ["Balance"] },
  trade: { journal: true },
  cg: { journal: true },
  statistics: { journal: true, note: N_("Your journals' Statistics, Rank and Progress events – the game writes them at each login.") },
};

// the cockpit display pages
export const PAGE_SOURCES = {
  tasks: { db: true, events: ARRIVE },
  jump: { events: ["FSDTarget", "NavRoute", "FSDJump"], db: true },
  fuel: { live: ["Fuel"], events: ["Loadout", "FSDJump"] },
  flightplan: { db: true },
  debrief: { journal: true },
  nn: { live: ["Flags", "Fuel"], events: ["HeatWarning", "HeatDamage", "HullDamage", "Loadout", "JetConeDamage", "Died"], note: HULL_NOTE },
  lamps: { live: ["Flags", "Flags2"], events: ["Loadout", "HeatWarning", "AfmuRepairs", "Music"], note: HULL_NOTE },
  target: { live: ["Destination"], events: ["ShipTargeted", "FSDTarget"],
    note: N_("A locked ship's shield and hull are what the game wrote at the lock or the last scan stage – not live. Cycle its subsystems to see its modules.") },
  surface: { live: ["Latitude", "Longitude", "Altitude", "Heading"], db: true },
  approach: { live: ["Latitude", "Longitude", "Altitude", "Heading", "Flags2"], db: true },
  mining: { events: ["ProspectedAsteroid", "MiningRefined"], file: ["Cargo.json"] },
  system: { db: true },
  pad: { events: DOCKING },
};

/** The entry of a key in one of the tables, or null. */
export function entry(key, table = SOURCES) { return (key && table[key]) || null; }

/** The kinds an entry has, in KINDS order. */
export function kindsOf(e) { return e ? KINDS.filter((k) => e[k] && (!Array.isArray(e[k]) || e[k].length)) : []; }

/** The short label: "LIVE + EVENTS" (translated). */
export function labelOf(e) { return kindsOf(e).map((k) => t(LABEL[k])).join(" + "); }

/** The explanation, one line per kind, then the note (translated). */
export function linesOf(e) {
  const out = kindsOf(e).map((k) => {
    const what = Array.isArray(e[k]) ? e[k].join(", ") : "";
    return t(HOW[k], { what });
  });
  if (e && e.note) out.push(t(e.note));
  return out;
}

// The chip in a frame's title bar; a click (or a tap on a tablet) opens the explanation below
// the title. Open ones stay open across re-renders (by key).
const SRC_OPEN = new Set();

/** The source chip and its note for a sources.js key (or an entry): [chip, note], or [null, null]. */
export function srcParts(src, table = SOURCES) {
  const e = typeof src === "string" ? entry(src, table) : src;
  if (!e || !kindsOf(e).length) return [null, null];
  const key = typeof src === "string" ? src : labelOf(e);
  const note = el("div", { class: "src-note small", hidden: SRC_OPEN.has(key) ? null : true },
    ...linesOf(e).map((l) => el("div", { text: l })));
  const chip = el("button", { type: "button", class: "chip src src-" + kindsOf(e)[0], text: labelOf(e),
    title: linesOf(e).join("\n"), "aria-expanded": SRC_OPEN.has(key) ? "true" : "false",
    onclick: (ev) => {
      ev.stopPropagation();
      note.hidden = !note.hidden;
      if (note.hidden) SRC_OPEN.delete(key); else SRC_OPEN.add(key);
      chip.setAttribute("aria-expanded", note.hidden ? "false" : "true");
    } });
  return [chip, note];
}

setSrcMaker(srcParts);
