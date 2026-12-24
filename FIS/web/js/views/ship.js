// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// SHIP – the ship at a glance, for the pilot, the engineer and the loadmaster.
//
// Top: an annunciator panel like a fighter's – WARNING (red, act now),
// CAUTION (amber, needs attention), ADVISORY (cyan, a state you set). Every
// lamp has a fixed place and stays dark when off, so a glance shows what changed.
// Below: a schematic cutaway (our own drawing, not to scale – the game files
// name slots, not positions), the engineer's column (power, modules, damage
// and function report) and the loadmaster's column (cargo, fuel, locker).

import { failText, getJSON, postJSON, postJob } from "../api.js";
import { archiveLoading, archiveRetry, blinkFor, el, frame, fmt, journalsLine, journalsWait, meter, withPopout, copyText } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { inventoryView } from "./inventory.js";
import { padRows } from "./padmap.js";
import { TASK, drawHull, halfHull, sizeLadder, taskOf, whyText } from "./hulls.js";
import { RULE_TEXT } from "./rolecheck.js";

export const LAMP = {
  hull_crit: N_("HULL CRITICAL"), life_support: N_("LIFE SUPPORT"), overheat: N_("OVERHEAT"), fuel_crit: N_("FUEL CRITICAL"),
  danger: N_("DANGER"), interdicted: N_("INTERDICTION"), canopy: N_("CANOPY BREACH"),
  shutdown: N_("SYSTEMS SHUTDOWN"), oxygen: N_("OXYGEN LOW"),
  shields_down: N_("SHIELDS DOWN"), hull: N_("HULL"), module_dmg: N_("MODULE DAMAGE"),
  module_off: N_("MODULE OFF"), ammo: N_("AMMO"), low_fuel: N_("FUEL LOW"), heat: N_("HEAT"),
  silent: N_("SILENT RUNNING"), fa_off: N_("FA OFF"),
  lights: N_("LIGHTS"), night_vision: N_("NIGHT VISION"), gear: N_("GEAR DOWN"),
  scoop: N_("CARGO SCOOP"), hardpoints: N_("HARDPOINTS"), supercruise: N_("SUPERCRUISE"),
  scooping: N_("FUEL SCOOPING"), fsd_charging: N_("FSD CHARGING"), fsd_cooldown: N_("FSD COOLDOWN"),
  mass_locked: N_("MASS LOCK"), analysis: N_("ANALYSIS MODE"), docked: N_("DOCKED"), landed: N_("LANDED"),
  autodock: N_("AUTODOCK"), sc_assist: N_("SC ASSIST"),
};
// 5.4.0: FSD CHARGING with its detail - a jump or supercruise (shipview._info_lamps)
export const LAMP_DETAIL = { jump: N_("FSD CHARGING · JUMP"), sc: N_("FSD CHARGING · SUPERCRUISE") };
/** A lamp's words, translated: the detail's when it has one (SHIP and the LAMPS page). */
export function lampWord(p) {
  return t(LAMP_DETAIL[p.detail] || LAMP[p.key] || p.key);
}
// R8: why DANGER is lit, as its tooltip
const DANGER_WHY = { life_support: N_("probably life support off"), overheat: N_("overheating"),
  interdicted: N_("interdiction") };
const LEVEL = { warning: N_("WARNING"), caution: N_("CAUTION"), advisory: N_("ADVISORY") };
const GROUP = { hardpoints: N_("HARDPOINT MOUNTS"), utility: N_("UTILITY"), core: N_("CORE"), optional: N_("OPTIONAL") };
const MAT = { carbon: N_("Carbon"), vanadium: N_("Vanadium"), germanium: N_("Germanium"), arsenic: N_("Arsenic"),
  cadmium: N_("Cadmium"), niobium: N_("Niobium"), yttrium: N_("Yttrium"), polonium: N_("Polonium") };
const GRADE = { basic: N_("Basic"), standard: N_("Standard"), premium: N_("Premium") };
const HAZ = {
  UnderAttack: N_("under attack"), Interdicted: N_("interdicted by {by}"), EscapeInterdiction: N_("escaped interdiction by {by}"),
  HullDamage: N_("hull at {pct} %"), HeatWarning: N_("heat warning"), HeatDamage: N_("heat damage"),
  ShieldState: N_("shields down"), CockpitBreached: N_("cockpit breached"), SystemsShutdown: N_("systems shut down"),
  Died: N_("ship destroyed"), JetConeDamage: N_("jet cone damaged {m}"), JetConeBoost: N_("FSD supercharged ×{b}"),
  FighterDestroyed: N_("fighter destroyed"), SRVDestroyed: N_("SRV destroyed"),
  LifeSupportOff: N_("life support was off (AFMU repaired it)"),
  // 5.4 threat warning: one line per attack (the plugin's out_* texts), picked by outcome and repair cost
  EncounterEscaped: N_("Attack by {who} ({kind}): escaped"), EncounterDamaged: N_("Attack by {who} ({kind}): damage"),
  EncounterRepaired: N_("Attack by {who} ({kind}): damage · repair {cr} cr"),
  EncounterDestroyed: N_("Attack by {who} ({kind}): ship destroyed"),
  EncounterWon: N_("Attack by {who} ({kind}): attacker destroyed"), EncounterWonRepaired: N_("Attack by {who} ({kind}): attacker destroyed · repair {cr} cr"),
};
const OUTCOME = { escaped: "EncounterEscaped", damaged: "EncounterDamaged", destroyed: "EncounterDestroyed",
  won: "EncounterWon" };
const REPAIRED = { damaged: "EncounterRepaired", won: "EncounterWonRepaired" };
// the HAZ key of a row: an attack line by its outcome (with a known repair cost the "repaired" text), else the event
function hazKey(it) {
  if (it.kind !== "Encounter") return it.kind;
  return (it.v.cost && REPAIRED[it.v.outcome]) || OUTCOME[it.v.outcome] || "EncounterEscaped";
}
// F1: an attack's attackers, each with its own kind - "A (NPC), B" plus the template's "({kind})" for the last
function encWho(v) {
  const kw = (player) => t(player ? "PLAYER" : "NPC");
  const a = (Array.isArray(v.attackers) ? v.attackers : []).filter((x) => x && x.name);
  if (!a.length) return { who: v.by || "?", kind: kw(v.player) };
  const last = a[a.length - 1];
  return { who: a.slice(0, -1).map((x) => x.name + " (" + kw(x.kind === "player") + ")").concat([last.name]).join(", "),
    kind: kw(last.kind === "player") };
}
// the template arguments of a row
function hazArgs(it) {
  const enc = it.kind === "Encounter" ? encWho(it.v) : null;
  return { by: it.v.by || "?", pct: it.v.pct, m: it.v.module || "", b: it.v.boost ? fmt(it.v.boost, 1) : "?",
    who: enc ? enc.who : it.v.by || "?", kind: enc ? enc.kind : "", cr: it.v.cost ? fmt(it.v.cost, 0) : "" };
}
const REPORT = {
  module_damaged: N_("{w} at {v} %"), module_off: N_("{w} switched off"), ammo_empty: N_("{w}: ammunition empty"),
  ammo_low: N_("{w}: ammunition {v} %"), afmu: N_("AFMU repaired {w} to {v} %"),
  power_over: N_("power draw {v} % of the power plant"),
};

let root = null, data = null, busy = false, lostMsg = "", soldMsg = "";
let controls = null;          // FG1: key bindings, asked when the view is shown
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* private window */ } return null; };
// more lost systems than this: a summary line in UNSOLD DATA, the list in its own tab
const LOST_INLINE = 10;
let annAll = store("fis.ship.ann") === "all";      // 5.5: the annunciator as one line, all lamps on click
// 5.5 (user 16.12.): SHIP by task - LIVE ("ship") | FLIGHT ENGINEER | RISK | SYNTHESIS | MATERIALS | QRH;
// LOST DATA moved into RISK, a remembered "lost" opens RISK
let tab = store("fis.ship.tab") === "lost" ? "risk"
  : ["eng", "risk", "synth", "mats", "qrh"].includes(store("fis.ship.tab")) ? store("fis.ship.tab") : "ship";
const lostMany = () => !!(data && data.unsold && (data.unsold.lost_systems || []).length > LOST_INLINE);

export function mount(r) {
  root = r;
  root.classList.add("ship-view");
  window.addEventListener("fis-layout", () => { if (data) render(); });
}

export async function update(ctx, reason) {
  if (!root || busy) return;
  busy = true;
  try { data = await getJSON("/api/shipstatus"); } catch (e) { data = null; }
  if (reason === "show" || controls === null) {
    try { controls = await getJSON("/api/controls"); } catch (e) { controls = { enabled: false }; }
  }
  busy = false;
  render();
}

// FG1 (4.12): the key bindings an explorer reaches for, from the game's own
// files - only when switched on in the settings (off by default)
const PART = { ship: N_("SHIP"), srv: N_("SRV"), foot: N_("ON FOOT") };
const ACTION = { HyperSuperCombination: N_("Jump / supercruise"), Supercruise: N_("Supercruise"),
  Hyperspace: N_("Hyperspace jump"), TargetNextRouteSystem: N_("Next system in route"),
  ExplorationFSSEnter: N_("Full spectrum scanner (FSS)"), PlayerHUDModeToggle: N_("HUD: analysis / combat"),
  CycleFireGroupNext: N_("Next fire group"), CycleFireGroupPrevious: N_("Previous fire group"),
  PrimaryFire: N_("Primary fire"), SecondaryFire: N_("Secondary fire"), DeployHardpointToggle: N_("Hardpoints"),
  LandingGearToggle: N_("Landing gear"), ToggleCargoScoop: N_("Cargo scoop"), ShipSpotLightToggle: N_("Ship lights"),
  NightVisionToggle: N_("Night vision"), ToggleFlightAssist: N_("Flight assist"), UseBoostJuice: N_("Boost"),
  GalaxyMapOpen: N_("Galaxy map"), SystemMapOpen: N_("System map"), RecallDismissShip: N_("Recall / dismiss ship"),
  HeadlightsBuggyButton: N_("SRV lights"), ToggleBuggyTurretButton: N_("SRV turret"),
  HumanoidSwitchToSuitTool: N_("Suit tool (genetic sampler)"), HumanoidSwitchToCompAnalyser: N_("Composition scanner"),
  HumanoidToggleFlashlightButton: N_("Flashlight"), HumanoidToggleNightVisionButton: N_("Night vision"),
  HumanoidPrimaryInteractButton: N_("Interact") };

function controlsFrame() {
  const c = controls;
  if (!c || !c.enabled) return null;
  if (c.error) return frame(t("CONTROLS"), "", el("div", { class: "c-dim small", text: t("Key bindings not readable: {e}", { e: c.error }) }), { src: "ship.controls", appear: false });
  const fg = c.fire_group !== null && c.fire_group !== undefined ? t("fire group {g}", { g: String.fromCharCode(65 + c.fire_group) }) : "";
  const rows = [];
  for (const part of ["ship", "srv", "foot"]) {
    const list = (c.parts || {})[part];
    if (!list || !list.length) continue;
    rows.push(el("details", { class: "sh-ctl", open: part === "ship" ? true : null },
      el("summary", { text: t(PART[part]) }),
      ...list.map(a => el("div", { class: "kv" + (a.keys.length ? "" : " c-dim") },
        el("span", { class: "k", text: ACTION[a.action] ? t(ACTION[a.action]) : a.label }),
        el("span", { class: "v", text: a.keys.length ? a.keys.join(" · ") : t("not bound") })))));
  }
  // PoC B2: one key, two actions in the same context
  if (c.conflicts && c.conflicts.length) rows.push(el("details", { class: "sh-ctl" },
    el("summary", { class: "c-amber", text: t("{n} key conflicts", { n: c.conflicts.length }) }),
    ...c.conflicts.map(k => el("div", { class: "kv" }, el("span", { class: "k c-amber", text: k.keys }),
      el("span", { class: "v", text: k.actions.join(" · ") + " (" + k.context + ")" })))));
  if (c.builtin && c.builtin.length) rows.push(el("div", { class: "c-dim small", text: t("Preset {p} comes with the game - its bindings are in the game folder, which the FIS does not read.", { p: c.builtin.join(", ") }) }));
  rows.push(el("div", { class: "c-dim small", text: t("From {f} - read only. What is in a fire group is in no game file the FIS reads.", { f: (c.files || []).join(", ") || "-" }) }));
  return frame(t("CONTROLS"), fg, rows, { src: "ship.controls", appear: false });
}

const pct = (v) => (v === null || v === undefined ? null : Math.round(v * 100));
function hcls(h) { return h === null || h === undefined ? "" : h < 0.5 ? "bad" : h < 0.8 ? "warn" : "ok"; }
function stamp(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString(undefined, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

// V2: what you synthesised in the ship (limpets, heat sinks, FSD injections ...)
// and how often the materials on board make it again - learnt, not looked up
function shipSynthesis() {
  const S = data.synthesis;
  // F9 (5.4): your recipes come from your journals - "reading" until they are read
  if (!S && archiveLoading(data)) return el("div", { class: "sh-grid" }, jumponium(), frame(t("SYNTHESIS"), t("your own recipes"), journalsLine(), { src: "ship.synthesis", appear: false, cls: "vh-synth" }));
  const rows = [];
  for (const r of (S && S.recipes) || []) {
    const byKey = Object.fromEntries(r.materials.map((m) => [m.key, m]));
    const note = r.missing.length ? t("missing: {m}", { m: r.missing.map((k) => byKey[k].name).join(", ") })
      : r.limit ? t("limited by {m} ({n})", { m: byKey[r.limit].name, n: byKey[r.limit].have }) : "";
    rows.push(el("div", { class: "vh-syn sh-syn" },
      el("span", { class: "c-dim", text: r.name }),
      el("span", { class: "vh-syn-n " + (r.can ? "c-green" : "c-amber"), text: r.can === null ? "–" : fmt(r.can, 0) }),
      el("span", { class: "small" },
        el("span", { text: r.materials.map((m) => m.name + " " + m.need + "/" + m.have).join(" · ") }),
        note ? el("span", { class: "c-dim", text: " · " + note }) : null,
        el("span", { class: "c-dim", text: " · " + (r.confirmed && !r.made ? t("confirmed in the journal, not made in this window")
          : t("made {n}× · last {d}", { n: r.made, d: r.last ? new Date(r.last).toLocaleDateString() : "?" })) }))));
  }
  rows.push(el("div", { class: "c-dim small", text: rows.length
    ? t("Learnt from your own synthesis in the ship - a recipe appears once you have made it. Per row: material need/on board. Stock as of {d}.",
      { d: S && S.base_ts ? new Date(S.base_ts).toLocaleString() : "–" })
    : t("No synthesis in the ship yet - make limpets, a heat sink or an FSD injection once; its recipe and how often you can make it again follow here.") }));
  return el("div", { class: "sh-grid" }, jumponium(), frame(t("SYNTHESIS"), t("your own recipes"), rows, { src: "ship.synthesis", appear: false, cls: "vh-synth" }));   // 5.5: JUMPONIUM first
}

function render() {
  if (!root) return;
  root.replaceChildren();
  if (archiveLoading(data)) archiveRetry("ship", () => { if (root && root.isConnected) update(null, "data"); });
  if (data && data.empty && archiveLoading(data)) { root.append(journalsWait(t("SHIP"))); return; }   // F9: no fitting yet
  if (!data || data.empty) {
    root.append(frame(t("SHIP"), "", el("div", { class: "empty" }, t("NO SHIP DATA"), el("br"),
      el("span", { class: "c-dim", text: t("Log in to the game – the fitting is written at start, docking and outfitting.") }))));
    return;
  }
  // sub-tabs as in CARRIER: SHIP | SYNTHESIS (V2) | LOST DATA (many crash losses);
  // 5.5 G2: like on every page the first row, the status panel under them
  const tb = (k, label) => el("button", { class: tab === k ? "on" : "", "aria-pressed": tab === k ? "true" : "false", text: label,
    onclick: () => { tab = k; store("fis.ship.tab", k); render(); } });
  root.append(el("div", { class: "kc-tabs" }, tb("ship", t("LIVE")), markTab(tb("eng", t("FLIGHT ENGINEER")), engMark()),
    markTab(tb("risk", t("RISK")), riskMark()), tb("synth", t("SYNTHESIS")), tb("mats", t("MATERIALS")), qrhTab(tb)));
  root.append(annunciator());
  if (tab === "qrh") { root.append(qrhView()); return; }
  const rc = ratsCard(false);             // SG3: only when truly stranded
  if (rc) root.append(rc);
  if (tab === "synth") { root.append(shipSynthesis()); return; }
  if (tab === "mats") { root.append(inventoryView()); return; }       // user 24.11.: everything collected
  if (tab === "eng") {                     // the flight engineer: what is damaged or off next to power and modules
    root.append(el("div", { class: "sh-grid" }, el("div", { class: "sh-col sh-left" }, report()),
      el("div", { class: "sh-col sh-right" }, engineer())));
    return;
  }
  if (tab === "risk") {                    // what is at stake (the verdict and its data) and what threatened you
    const many = lostMany();               // without LOST DATA the hazard log takes the right side
    root.append(el("div", { class: "sh-grid" }, el("div", { class: "sh-col sh-left" }, unsold(), many ? hazards() : null),
      el("div", { class: "sh-col sh-right" }, many ? lostData() : hazards())));
    return;
  }
  // LIVE - left: the picture and - when switched on - the key bindings (they stay on the
  // left, user 18.11.); right: the landing pad, the target and the hold (5.5: both filled)
  root.append(el("div", { class: "sh-grid" },
    el("div", { class: "sh-col sh-left" }, cutaway(), controlsFrame()),
    el("div", { class: "sh-col sh-right" }, padFrame(), taskFrame(), target(), logistics())));
}

/** 5.5: a sub-tab that needs a look gets a coloured edge and a dot ("amber" / "red" / ""). */
function markTab(b, level) {
  if (level) { b.classList.add("tab-" + level); b.append(" ●"); }
  return b;
}
const engMark = () => (data.report && data.report.length ? "amber" : "");
function riskMark() {
  const U = data.unsold || {}, c = (data.hazards && data.hazards.counts) || {};
  if (U.risk === "high" || c.danger || lostMany()) return "red";
  return U.risk === "moderate" || c.warn ? "amber" : "";
}

// ------------------------------------------------------------ QRH (SG4, 5.2.0)
// Emergency checklists like an airliner's quick reference handbook: one per
// common emergency, tickable, each check with a button that writes our own
// answer into its line. A list stands out only while its emergency lasts; the
// tab blinks only when one begins (blinkFor), then stays marked.
const QRH_TITLE = { fuel: N_("FUEL LOW"), damage: N_("HULL / MODULES DAMAGED"), life: N_("LIFE SUPPORT OFF / CANOPY"),
  stranded: N_("STRANDED - NO JUMP LEFT"), fsd: N_("FSD DAMAGED") };
export const QRH_STEP = [N_("Stop jumping at full range - shorter hops burn far less"), N_("Jumps left"),
  N_("Nearest scoop star in reach - plot to it"), N_("Fuel scoop fitted and on; approach to 50-80 % heat"),
  N_("Carrier or station nearby"), N_("Leave danger, drop out of combat; shields up"),
  N_("AFMU on board and working - repair the worst module first"), N_("Repair limpets for the hull"),
  N_("Synthesis: AFMU refill, limpets"), N_("Carrier or station with repair"), N_("Helmet on - watch the oxygen timer"),
  N_("Synthesis Life Support (iron 2, nickel 1) - refills the oxygen"), N_("AFMU: repair life support"),
  N_("Nearest station or carrier within the oxygen time"), N_("No way in time: the Fuel Rats come for oxygen too"),
  N_("Oxygen timer showing? If yes: quit to the main menu now"), N_("Scoop star in reach"),
  N_("Synthesis: FSD injection - a longer jump to a scoop star"), N_("Carrier nearby that can come"),
  N_("Call the Fuel Rats (card below) - free, no strings"), N_("Do not jump with the FSD below 80 % unless you must"),
  N_("AFMU: repair the frame shift drive"), N_("Synthesis: AFMU refill"), N_("Station or carrier with repair in reach"),
  // NS6 (5.4): a ship without a fuel scoop - these replace the scoop steps
  N_("Station or carrier with a fitting landing pad in reach - plot to it"),
  N_("Dock, refuel, and check the tank is full before the next jump"),
  N_("Station or carrier with a fitting landing pad in reach"),
  N_("Synthesis: FSD injection - a longer jump to a station or carrier"),
  N_("Plotted route: refuel stop or one-way")];
const QRH_MARK = { ok: ["✓", "c-green"], bad: ["✗", "c-red"], open: ["○", "c-dim"] };
// the server words its answers in English with numbers and names; each form
// has its own translation here (names stay as the game writes them)
const QRH_PAT = [
  [/^(\d+) full-range jumps, reach (\d+) ly$/, (m) => t("{n} full-range jumps, reach {r} ly", { n: m[1], r: m[2] })],
  [/^no known scoop star in reach \(~(\d+) % of arrival stars scoopable, seen (\d+)\)$/,
    (m) => t("no known scoop star in reach (~{p} % of arrival stars scoopable, seen {n})", { p: m[1], n: m[2] })],
  [/^scoop here: (.+)$/, (m) => t("scoop here: {s}", { s: m[1] })],
  [/^AFMU (on|OFF), ammo (\d+), health (\d+) %$/, (m) => m[1] === "on" ? t("AFMU on, ammo {a}, health {h} %", { a: m[2], h: m[3] }) : t("AFMU OFF, ammo {a}, health {h} %", { a: m[2], h: m[3] })],
  [/^AFMU (on|OFF), health (\d+) %, ammo not in the journal$/, (m) => m[1] === "on" ? t("AFMU on, health {h} %, ammo not in the journal", { h: m[2] }) : t("AFMU OFF, health {h} %, ammo not in the journal", { h: m[2] })],
  [/^AFMU refill by synthesis ×(\d+)$/, (m) => t("AFMU refill by synthesis ×{n}", { n: m[1] })],
  [/^multi-limpet controller \(repair\) fitted, (\d+) limpets$/, (m) => t("multi-limpet controller (repair) fitted, {n} limpets", { n: m[1] })],
  [/^repair controller fitted, (\d+) limpets$/, (m) => t("repair controller fitted, {n} limpets", { n: m[1] })],
  [/^no repair limpet controller \((\d+) limpets\)$/, (m) => t("no repair limpet controller ({n} limpets)", { n: m[1] })],
  [/^carrier (\d+) ly$/, (m) => t("carrier {d} ly", { d: m[1] })],
  [/^station in (.+) (\d+) ly \((.+)\)$/, (m) => t("station in {s} {d} ly ({w})", { s: m[1], d: m[2], w: m[3] })],
  // NS6 (5.4): the plugin's refuel.point_text and why none fits
  [/^(.+?) in (.+) (\d+) ly \(([SML]) pad\)$/, (m) => t("{st} in {s} {d} ly ({p} pad)", { st: m[1], s: m[2], d: m[3], p: m[4] })],
  [/^(.+?) in (.+) (\d+) ly \(([SML]) pad, Spansh (\d+) h ago\)$/,
    (m) => t("{st} in {s} {d} ly ({p} pad, Spansh {h} h ago)", { st: m[1], s: m[2], d: m[3], p: m[4], h: m[5] })],
  [/^no station or carrier with an ([SML]) pad known in reach$/, (m) => t("no station or carrier with an {p} pad known in reach", { p: m[1] })],
  [/^no fitting station in the online answer \(Spansh, (\d+) h ago\)$/,
    (m) => t("no fitting station in the online answer (Spansh, {h} h ago)", { h: m[1] })],
  // NS6 (5.4): the plotted route (step fuel.6n, emergency._route_check)
  [/^Fuel enough – arrive with (\d+) t \((\d+) jumps left\)$/,
    (m) => t("Fuel enough – arrive with {t} t ({n} jumps left)", { t: m[1], n: m[2] })],
  [/^Refuel before jump (\d+): (.+?), (.+), \+(\d+) ly detour, ([SML]) pad$/,
    (m) => t("Refuel before jump {k}: {station}, {system}, +{d} ly detour, {p} pad", { k: m[1], station: m[2], system: m[3], d: m[4], p: m[5] })],
  [/^Refuel first: (.+?), (.+), (\d+) ly back$/,
    (m) => t("Refuel first: {station}, {system}, {d} ly back", { station: m[1], system: m[2], d: m[3] })],
  [/^ONE-WAY: fuel ends at jump (\d+)$/, (m) => t("ONE-WAY: fuel ends at jump {k}", { k: m[1] })],
  [/^Best alternative: (.+?), (.+), (\d+) ly$/,
    (m) => t("Best alternative: {station}, {system}, {d} ly", { station: m[1], system: m[2], d: m[3] })],
  [/^Spansh (\d+) h ago$/, (m) => t("Spansh {h} h ago", { h: m[1] })],
];
const QRH_FIXED = [N_("no fuel data yet"), N_("no known scoop star in reach"), N_("no AFMU fitted"),
  N_("no fuel scoop fitted - refuel at a station or carrier"),
  N_("no recipe for this made yet"), N_("nothing known nearby - ask online"),
  N_("No refuel stop known – the Fuel Rats help for free"), N_("no route plotted"),
  N_("no route of 2 or more jumps ahead"), N_("not on the plotted route"), N_("no fuel curve yet"),
  N_("no route plan (plugin older than 5.4)")];

function qrhAnswer(text) {
  return String(text || "").split(" · ").map((part) => {
    for (const [re, f] of QRH_PAT) { const m = part.match(re); if (m) return f(m); }
    return QRH_FIXED.includes(part) ? t(part) : part;
  }).join(" · ");
}

// carriers near you at Spansh - only on this click, through the FIS's gateway
// (the daily cap and the offline switch hold, as in CARRIER > carriers near me)
let onlineHelp = "";
async function askOnline() {
  onlineHelp = t("asking Spansh ...");
  render();
  try {
    const r = await postJob("/api/carriers/nearby", {});
    const list = (r.carriers || []).concat(r.rescue || []);
    const c = list[0];
    onlineHelp = c ? t("online: {n} carriers within {r} ly, nearest {d} ly", { n: list.length, r: r.radius || "?", d: fmt(c.distance, 0) })
      : t("online: no carrier within {r} ly", { r: r.radius || "?" });
  } catch (e) { onlineHelp = failText(e, "Online lookup failed: {e}"); }
  render();
}
const asked = new Set();              // checks whose answer was asked this session

function qrhTicks(key) {
  try { return JSON.parse(localStorage.getItem("fis.qrh." + key) || "[]"); } catch (e) { return []; }
}

function qrhTab(tb) {
  const E = data.emergency;
  const on = !!(E && E.active && E.active.length);
  const b = tb("qrh", t("QRH") + (on ? " · " + E.active.length : ""));
  const bl = blinkFor("ship-qrh", on, 6);
  if (on) { b.classList.add("qrh-on"); if (bl) { b.classList.add("blink"); b.setAttribute("style", bl); } }
  return b;
}

function qrhStep(L, s, ticks) {
  const ticked = ticks.includes(s.id);
  const box = el("input", { type: "checkbox", onchange: (e) => {
    const cur = new Set(qrhTicks(L.key));
    if (e.target.checked) cur.add(s.id); else cur.delete(s.id);
    try { localStorage.setItem("fis.qrh." + L.key, JSON.stringify([...cur])); } catch (x) { /* private window */ }
  } });
  box.checked = ticked;
  const a = s.answer, shown = a && asked.has(s.id);
  const mark = QRH_MARK[shown ? a.state : "open"] || QRH_MARK.open;
  const ask = s.check ? el("button", { class: "qrh-ask", text: "?", title: t("ask our data and write the answer into this line"),
    onclick: async () => { asked.add(s.id); try { data = await getJSON("/api/shipstatus"); } catch (e) { /* keep the last */ } render(); } }) : null;
  return el("div", { class: "qrh-step" + (ticked ? " done" : "") },
    el("span", { class: "qrh-mark " + mark[1], text: mark[0] }), box, el("span", { class: "qrh-text", text: t(s.text) }), ask,
    shown ? el("div", { class: "qrh-answer " + mark[1], text: "→ " + qrhAnswer(a.text) }) : null,
    shown && s.check === "help" ? el("div", { class: "qrh-answer" },
      el("button", { class: "qrh-ask", text: t("ask online (Spansh)"), title: t("one request through the FIS's gateway - daily cap and offline switch hold"),
        onclick: askOnline }), onlineHelp ? el("span", { class: "c-cyan", text: " " + onlineHelp }) : null) : null);
}

function qrhView() {
  const E = data.emergency;
  if (!E && archiveLoading(data)) return frame(t("QRH"), "", journalsLine());       // F9 (5.4)
  if (!E) return frame(t("QRH"), "", el("div", { class: "c-dim", text: t("no data yet") }));
  const out = [];
  for (const L of E.lists) {
    if (!L.active) { try { localStorage.removeItem("fis.qrh." + L.key); } catch (e) { /* private window */ } }
    const ticks = qrhTicks(L.key);
    out.push(frame(t(QRH_TITLE[L.key] || L.title), L.active ? t("ACTIVE") : t("standby"),
      [...L.steps.map((s) => qrhStep(L, s, ticks)), L.key === "stranded" && E.rats ? ratsCard(true) : null],
      { src: "ship.qrh", appear: false, kind: L.active ? "warn" : "", cls: "qrh-list" + (L.active ? " qrh-active" : " qrh-idle") }));
  }
  // 19.12.2026: FSD, AFMU and module answers come from the last Loadout - say how old they are
  if (data.ship && data.ship.loadout_ts) {
    out.push(el("div", { class: "c-dim small", text: t("Module state as of {t} – the game writes it at login, docking and outfitting.", { t: stamp(data.ship.loadout_ts) }) }));
    if (data.ship.modules_old) out.push(el("div", { class: "c-amber small", text: t("Since then: combat or repairs – the modules may differ.") }));
  }
  out.push(el("div", { class: "c-dim small", text: t("Lists of active emergencies come first and are marked. ? asks our own data (journal, plugin database) and writes the answer into the line. Ticks are kept until the emergency is over.") }));
  return el("div", { class: "qrh-view" }, ...out);
}

// ------------------------------------------------------------ Fuel Rats (SG3, 5.2.0)
// Only when truly stranded. Opens their page in your own browser; the FIS
// sends nothing and fills in nothing - copy what their form asks.
function ratsCard(inQrh) {
  const R = data.emergency && data.emergency.rats;
  if (!R) return null;
  const copyRow = (label, val) => {
    const b = el("button", { class: "hop-copy", text: "⧉", title: t("copy"), onclick: () => copyText(String(val ?? ""), b) });
    return el("div", { class: "pl-line" }, b, el("span", { class: "c-dim", text: " " + label + ": " }), el("span", { class: "c-cyan", text: String(val ?? "?") }));
  };
  const extra = [R.fuel_t != null ? t("fuel {f} t", { f: fmt(R.fuel_t, 2) }) : null,
    R.nearest_system_ly != null ? t("nearest known system {d} ly", { d: fmt(R.nearest_system_ly, 1) }) : t("no known system nearby"),
    R.carrier_ly != null ? t("carrier {d} ly", { d: fmt(R.carrier_ly, 0) }) : t("no carrier known nearby")].filter(Boolean).join(" · ");
  const body = [
    el("div", { class: "c-red", text: R.scoop === false
      ? t("No jump left and no station or carrier with a fitting landing pad in reach. The Fuel Rats bring fuel for free.")
      : t("No jump left and no scoop star in reach. The Fuel Rats bring fuel for free.") }),
    el("div", { class: "c-amber", text: t("Is an oxygen timer showing in the top right? If yes: quit to the main menu NOW, then call them.") }),
    copyRow(t("CMDR name"), R.cmdr), copyRow(t("System name"), R.system), copyRow(t("Platform"), R.platform),
    copyRow(t("For the chat"), extra),
    el("button", { class: "rats-open", text: t("Open fuelrats.com - I need fuel"), onclick: () => window.open(R.url, "_blank", "noopener") }),
    el("div", { class: "c-dim small", text: t("Opens their page in your browser. The FIS sends nothing and fills in nothing - paste the lines above into their form.") }),
  ];
  return inQrh ? el("div", { class: "rats-card" }, ...body) : frame(t("FUEL RATS"), t("stranded"), body, { appear: false, kind: "warn", cls: "rats-card" });
}

// 5.0: where the exploration data can be sold - a station only takes systems
// at least 20 ly away, a carrier with Universal Cartographics takes it all
function sellWhere(U, X) {
  const S = U.sell;
  if (!S || !X.systems || !(S.too_near || U.advice === "sell")) return [];
  const out = [];
  if (S.too_near) out.push(el("div", { class: "c-amber small", text: t("A station here buys {a} of {s} systems - {n} lie within {ly} ly, a station takes data only from {ly} ly away.", { a: S.station_now, s: X.systems, n: S.too_near, ly: fmt(S.min_ly, 0) }) }));
  const C = S.carrier;
  let line = t("A carrier with Universal Cartographics buys all of it, at any distance.");
  if (C && C.uc) line += " " + t("Your carrier: {sys}", { sys: C.system }) + (C.ly != null ? " · " + fmt(C.ly, 0) + " ly" : "");
  else if (C) line += " " + t("Your carrier ({sys}) has Universal Cartographics switched off.", { sys: C.system });
  out.push(el("div", { class: "c-dim small", text: line }));
  if (S.no_position) out.push(el("div", { class: "c-dim small", text: t("{n} systems without a known position - not counted.", { n: S.no_position }) }));
  return out;
}

// ------------------------------------------------------------ unsold data (M4)
// What a destroyed ship would cost in data: exobiology since it was sold
// (valued from your own sales), exploration data at the formula's estimate
// calibrated on your own sales (B6: ~value, range, number of sales).
const Mcr = (v) => fmt(v / 1e6, 1) + " M Cr";

function exploValue(V) {
  if (!V || !V.est) return "";
  if (!V.calibrated) return " · ~" + Mcr(V.mid) + " " + t("(formula, not calibrated yet)");
  return " · ~" + Mcr(V.mid) + " (" + fmt(V.lo / 1e6, 1) + "–" + fmt(V.hi / 1e6, 1) + ", " + t("from {n} sales", { n: V.n }) + ")";
}

// B6: the last loss in a crash, with what it was worth
function lastLoss(U) {
  const L = U.lost_last;
  if (!L || (!L.bio && !L.systems)) return null;
  const bits = [];
  if (L.bio) bits.push(t("{n} species", { n: L.bio }) + (L.bio_value ? " ≈ " + Mcr(L.bio_value) : ""));
  if (L.systems) bits.push(t("{n} systems", { n: L.systems }) + exploValue(L.explo));
  return el("div", { class: "c-red small", text: "✖ " + t("Last loss {d}: {w}", { d: L.ts ? new Date(L.ts * 1000).toLocaleDateString() : "?", w: bits.join(" · ") }) });
}

function unsold() {
  const U = data.unsold;
  if (!U && archiveLoading(data)) return frame(t("UNSOLD DATA"), "", journalsLine(), { src: "ship.risk", cls: "sh-unsold", appear: false });   // F9 (5.4)
  if (!U) return null;
  const B = U.bio, X = U.exploration;
  // after a crash nothing is unsold any more - the lost systems still show
  if (!B.count && !X.systems) return frame(t("UNSOLD DATA"), "", [el("div", { class: "c-dim", text: t("Nothing unsold - all data is cashed in.") }),
    markedLine(U), lastLoss(U), ...lostRows(U)], { src: "ship.risk", appear: false, kind: U.lost_systems && U.lost_systems.length ? "warn" : "" });
  const rows = [];
  if (B.count) {
    rows.push(el("div", { class: "pl-line" }, el("span", { class: "c-dim", text: t("Exobiology") + " " }),
      el("span", { class: "c-amber", text: t("{n} analysed, not sold", { n: B.count }) + (B.value ? " · ≈ " + Mcr(B.value) : "") }),
      B.first ? el("span", { class: "c-green", text: " · " + t("{n} with first-footfall bonus ×5", { n: B.first }) }) : null));
    if (B.unknown) rows.push(el("div", { class: "c-dim small", text: t("{n} species without a known value (never sold by you)", { n: B.unknown }) }));
    for (const x of B.items.slice(-5)) rows.push(el("div", { class: "small" }, (x.footfall ? "★ " : "◐ ") + (x.variant || x.species),
      el("span", { class: "c-dim", text: (x.system ? " · " + x.system : "") + (x.value ? " · " + Mcr(x.value) : "") })));
  }
  if (X.systems) rows.push(el("div", { class: "pl-line" }, el("span", { class: "c-dim", text: t("Exploration") + " " }),
    el("span", { text: t("{s} systems · {b} bodies · {m} mapped", { s: X.systems, b: X.bodies, m: X.mapped }) + exploValue(X.value) })));
  // risk: low, moderate, high by the limits on the settings page (4.11; default 50 / 100 M);
  // first discoveries and first-footfall biology are what cannot be had again
  const RISK = { low: [N_("RISK LOW"), "c-green"], moderate: [N_("RISK MODERATE"), "c-amber"], high: [N_("RISK HIGH"), "c-red"] };
  if (U.risk && RISK[U.risk]) rows.unshift(el("div", { class: "pl-line" }, el("span", { class: RISK[U.risk][1], text: t(RISK[U.risk][0]) }),
    el("span", { class: "c-dim", text: " · " + t("moderate from {m} M, high from {h} M Cr", { m: fmt(U.risk_cr.moderate / 1e6, 0), h: fmt(U.risk_cr.high / 1e6, 0) }) })));
  rows.push(lastLoss(U), ...lostRows(U));
  if (U.first_systems || U.footfall_bio) rows.push(el("div", { class: "c-violet" }, "★ " + [
    U.first_systems ? t("{n} systems you may be first to discover - yours only once sold", { n: U.first_systems }) : null,
    U.footfall_bio ? t("{n} species on bodies of your first footfall", { n: U.footfall_bio }) : null].filter(Boolean).join(" · ")));
  rows.push(el("div", { class: "c-dim small", text: t("Lost if the ship is destroyed. Values from your own sales; the ×5 bonus only on bodies of your first footfall; exploration data at the formula's estimate, calibrated on your own sales of at least 1 M Cr.") }));
  if (U.advice === "sell") rows.push(el("div", { class: "c-red", text: t("A lot at stake - consider selling at the next station or carrier with Vista Genomics / Universal Cartographics.") }));
  rows.push(...sellWhere(U, X));
  rows.push(...soldRows(U));
  const head = (U.total || B.value) ? "~ " + Mcr(U.total || B.value) : "";
  return frame(t("UNSOLD DATA"), head, rows, { src: "ship.risk", cls: "sh-unsold", appear: false,
    kind: U.risk === "high" ? "alert" : U.advice || U.risk === "moderate" ? "warn" : "" });
}

// SM1: the game does not always log a sale (19.11.: a carrier sale wrote no
// MultiSellExplorationData) - the commander marks their data as sold
function markedLine(U) {
  const ts = Math.max(0, ...Object.values(U.marked || {}));
  return ts ? el("div", { class: "c-dim small", text: t("Marked as sold {d} (the game logged no sale).", { d: new Date(ts * 1000).toLocaleString() }) }) : null;
}

function soldRows(U) {
  const out = [markedLine(U)];
  const H = U.unlogged_sale;
  if (H) {
    const d = new Date(H.ts * 1000).toLocaleString();
    out.push(el("div", { class: "c-amber sh-unlogged" },
      el("div", { text: "? " + t("Sold without a journal entry? On {d} your credits rose by {cr} more than the journal explains - about what {s} of these systems ({b} bodies) are worth{v}.",
        { d, cr: Mcr(H.cr), s: H.systems, b: H.bodies, v: exploValue(H.value) }) }),
      el("button", { class: "sh-sold", text: t("Yes, sold then - mark as sold"),
        onclick: () => { if (window.confirm(t("Mark the exploration data scanned before {d} as sold? Exobiology stays as it is.", { d }))) markSold({ parts: ["explo"], ts: H.ts }); } })));
  }
  if (soldMsg) out.push(el("div", { class: "c-red small", text: soldMsg }));
  out.push(el("button", { class: "sh-sold", text: t("Sold, but still listed? Mark all as sold"),
    onclick: () => { if (window.confirm(t("Mark everything scanned and analysed up to now as sold? Use this only when you did sell it and the game logged no sale - here and in the plugin it then no longer counts as at risk."))) markSold({ parts: ["explo", "bio"] }); } }));
  return out;
}

async function markSold(body) {
  try {
    await postJSON("/api/unsold/sold", body);
    soldMsg = "";
    data = await getJSON("/api/shipstatus");
  } catch (e) { soldMsg = failText(e, "Could not save: {e}"); }
  render();
}

// data that went down with the ship - planned again in SYSTEM until redone
function lostRows(U) {
  const L = U.lost_systems || [];
  if (L.length > LOST_INLINE) return [el("button", { class: "sh-lost-sum c-red", text: "✖ " + t("{n} systems lost in crashes - see LOST DATA", { n: L.length }),
    onclick: () => { tab = "risk"; store("fis.ship.tab", "risk"); render(); } })];
  const out = [];
  if (L.length) out.push(el("div", { class: "c-red pl-line", text: "✖ " + t("Lost in a crash, to redo:") }));
  for (const s of L) {
    const bio = bioCount(s).map(([b, k]) => (k > 1 ? k + "× " : "") + b).join(", ");
    out.push(el("div", { class: "small sh-lost-line" }, hideBtn(s, null), (s.name || "?") + " ", copyBtn(s),
      el("span", { class: "c-dim", text: [s.scan ? t("{n} scans", { n: s.scan }) : null, s.map ? t("{n} maps", { n: s.map }) : null,
        bio || null, distText(s), s.ts ? String(s.ts).slice(0, 10) : null].filter(Boolean).join(" · ") })));
  }
  out.push(...lostFoot(U));
  return out;
}

// ------------------------------------------------------------ LOST DATA
// Every lost system, newest day first, then nearest. Hiding takes an entry
// off this list only (FIS/lost_hidden.json) - route and SYSTEM keep planning
// the task until it is redone; a later crash in the same system lists it again.
function bioCount(s) {
  const n = {};
  for (const b of s.bio || []) n[b] = (n[b] || 0) + 1;          // the same species on several bodies
  return Object.entries(n);
}
const distText = (s) => (s.dist === null || s.dist === undefined ? null : fmt(s.dist, 1) + " ly");
const itemsOf = (s) => (s.scan ? 1 : 0) + (s.map ? 1 : 0) + bioCount(s).length;

// the name for the game's galaxy map - paste it there to plot the way back
function copyBtn(s) {
  if (!s.name) return null;
  return el("button", { class: "sh-copy", text: t("copy"), title: t("copy the system name - paste it in the galaxy map to plot the jump"),
    onclick: (e) => copyText(s.name, e.currentTarget) });
}

function hideBtn(s, what, label) {
  const name = s.name || "#" + s.id64;
  const desc = what === null ? name : what === "scan" ? t("{n} scans", { n: s.scan }) + " · " + name
    : what === "map" ? t("{n} maps", { n: s.map }) + " · " + name : what.slice(4) + " · " + name;
  return el("button", { class: "sh-hide", title: t("hide from the list"), "aria-label": t("hide from the list") + ": " + desc,
    text: label ? label + " ✕" : "✕",
    onclick: () => askHide(desc, what === null ? 1 : 0, what === null ? itemsOf(s) : 1, { hide: [{ id64: s.id64, what }] }) });
}

// every hide asks twice; the second time with what it hides and how it comes back
async function askHide(desc, nSys, nItems, body) {
  if (!window.confirm(t("Hide {what} from the list?", { what: desc }))) return;
  if (!window.confirm(t("Hiding from the list: {s} system(s), {i} item(s). It cannot be undone from the list - only \"Show hidden again\" in this view brings them back. Continue?", { s: nSys, i: nItems }))) return;
  await sendLost(body);
}

async function sendLost(body) {
  try {
    await postJSON("/api/ship/lost_hidden", body);
    lostMsg = "";
    data = await getJSON("/api/shipstatus");
  } catch (e) { lostMsg = failText(e, "Could not save: {e}"); }
  render();
}

function lostFoot(U) {
  const out = [];
  if (lostMsg) out.push(el("div", { class: "c-red small", text: lostMsg }));
  if (U.lost_hidden) out.push(el("button", { class: "sh-unhide", text: t("Show hidden again ({n})", { n: U.lost_hidden }),
    onclick: () => { if (window.confirm(t("Show all {n} hidden entries again?", { n: U.lost_hidden }))) sendLost({ reset: true }); } }));
  return out;
}

function lostData() {
  const U = data.unsold || {};
  const L = U.lost_systems || [];
  const rows = [];
  const known = L.some((s) => s.dist !== null && s.dist !== undefined);
  rows.push(el("div", { class: "sh-caps" }, el("span", { class: "c-dim", text: t("Hide farther than:") + " " }),
    ...(U.lost_caps || []).map((ly) => {
      const far = L.filter((s) => s.dist !== null && s.dist !== undefined && s.dist > ly);
      return el("button", { text: ly + " ly · " + far.length, disabled: far.length ? null : "disabled",
        onclick: () => askHide(t("everything farther than {ly} ly from here", { ly }), far.length,
          far.reduce((a, s) => a + itemsOf(s), 0), { cap: ly }) });
    }),
    known ? null : el("span", { class: "c-amber small", text: " " + t("position unknown - the distance caps need the current system") })));
  rows.push(el("div", { class: "sh-lost-row sh-lost-head c-dim small" }, el("span", { text: "" }), el("span", { text: t("System") }),
    el("span", { class: "num", text: t("Distance") }), el("span", { text: t("Lost") }), el("span", { text: t("To redo") })));
  for (const s of L) {
    rows.push(el("div", { class: "sh-lost-row" }, hideBtn(s, null),
      el("span", {}, el("span", { text: s.name || "?" }), copyBtn(s), el("span", { class: "c-dim small", text: " · " + s.id64 })),
      el("span", { class: "num", text: distText(s) || "?" }),
      el("span", { class: "c-dim", text: s.ts ? String(s.ts).slice(0, 10) : "" }),
      el("span", { class: "sh-lost-items" },
        s.scan ? hideBtn(s, "scan", t("{n} scans", { n: s.scan })) : null,
        s.map ? hideBtn(s, "map", t("{n} maps", { n: s.map })) : null,
        ...bioCount(s).map(([b, k]) => hideBtn(s, "bio:" + b, (k > 1 ? k + "× " : "") + b)))));
  }
  if (!L.length) rows.push(el("div", { class: "c-dim", text: t("Nothing listed - every loss is redone or hidden.") }));
  rows.push(...lostFoot(U));
  rows.push(el("div", { class: "c-dim small", text: t("Newest day first, then nearest. Hiding only takes entries off this list - route and SYSTEM still plan them until they are redone; a later crash in the same system lists it again.") }));
  return frame(t("LOST DATA"), t("{n} systems · {h} hidden", { n: L.length, h: U.lost_hidden || 0 }), rows,
    { src: "ship.risk", cls: "sh-lost", appear: false, kind: L.length ? "warn" : "" });
}

// ------------------------------------------------------------ target (E5)
// What is selected in the game right now: destination (Status.json), FSD
// target (galaxy map) and the locked ship as far as it is scanned.
export const LEGAL_BAD = new Set(["Wanted", "WantedEnemy", "Enemy", "Hunter", "Thargoid"]);
// the game's word stays; the tooltip says what it means (L&D 4.5)
export const LEGAL_TIP = { Hunter: N_("Hunter: wanted across systems (global bounty)") };
// B3: the landing pad granted, large, and where it lies (padmap.js, the one renderer -
// the cockpit display's LANDING PAD page draws the same picture)
function padFrame(P = data && data.pad) {
  if (!P) return null;
  // user 09.12.: an experimental feature until it is tried in the game - said in the title
  return frame(t("LANDING PAD (experimental)"), P.station || "", padRows(P), { src: "ship.pad", cls: "sh-pad", appear: false });
}

function target() {
  const T = data.target || {};
  const rows = [];
  const line = (k, v, cls = "") => el("div", { class: "pl-line" }, el("span", { class: "c-dim", text: k + " " }), el("span", { class: cls, text: v }));
  const d = T.destination;
  if (d) {
    const where = d.here ? t("in this system") : (d.system || t("another system"));
    rows.push(line(t("Destination"), (d.name || d.body || "?") + " · " + where
      + (d.here && d.arrival_ls !== null && d.arrival_ls !== undefined ? " · " + fmt(d.arrival_ls, 0) + " LS" : ""), "c-cyan"));
  }
  if (T.fsd && T.fsd.name && !(d && !d.here && d.system === T.fsd.name))
    rows.push(line(t("FSD target"), T.fsd.name + (T.fsd.star_class ? " [" + T.fsd.star_class + "]" : "")
      + (T.fsd.remaining_jumps ? " · " + t("{n} jumps left", { n: T.fsd.remaining_jumps }) : "")));
  const sh = T.ship;
  if (sh) {
    rows.push(line(t("Locked"), sh.ship + (sh.pilot ? " · " + sh.pilot : "") + (sh.rank ? " (" + sh.rank + ")" : ""), "c-amber"));
    const bits = [];
    if (sh.legal) bits.push(el("span", { class: LEGAL_BAD.has(sh.legal) ? "c-red" : sh.legal === "Unknown" ? "c-dim" : "c-green", text: sh.legal,
      title: LEGAL_TIP[sh.legal] ? t(LEGAL_TIP[sh.legal]) : null }));
    if (sh.bounty) bits.push(el("span", { class: "c-amber", text: " · " + t("bounty {n} Cr", { n: fmt(sh.bounty, 0) }) }));
    // game 4.5: GlobalFine and the local unconfirmed values (fis/live.py _target_bounties)
    if (sh.fine) bits.push(el("span", { class: "c-amber", text: " · " + t("fine {n} Cr", { n: fmt(sh.fine, 0) }) }));
    if (sh.unconfirmed) bits.push(el("span", { class: "c-dim", text: " · " + t("unconfirmed here {n} Cr", { n: fmt(sh.unconfirmed, 0) }) }));
    if (sh.faction) bits.push(el("span", { class: "c-dim", text: " · " + sh.faction }));
    if (sh.power) bits.push(el("span", { class: "c-dim", text: " · " + sh.power }));
    if (bits.length) rows.push(el("div", { class: "pl-line" }, ...bits));
    if (sh.shield !== undefined || sh.hull !== undefined)
      rows.push(line(t("Shield / hull"), (pct(sh.shield) ?? "–") + " % / " + (pct(sh.hull) ?? "–") + " %", hcls(sh.hull)));
    if (sh.subsystem) rows.push(line(t("Subsystem"), sh.subsystem + (sh.subsystem_health !== null && sh.subsystem_health !== undefined ? " " + pct(sh.subsystem_health) + " %" : "")));
    if ((sh.stage ?? 3) < 3) rows.push(el("div", { class: "c-dim small", text: t("Scan stage {n} of 3 - keep the target locked for more.", { n: sh.stage ?? 0 }) }));
  }
  if (!rows.length) rows.push(el("div", { class: "c-dim", text: t("Nothing selected - pick a target in the game.") }));
  return frame(t("TARGET"), sh ? t("ship locked") : "", rows, { src: "ship.target", cls: "sh-tgt", appear: false });
}

// ------------------------------------------------------------ annunciator
function annunciator() {
  const s = data.ship;
  const blink = blinkFor("ship-master", data.master === "warning");      // 8 s from the onset, then steady
  const master = el("div", { class: "ann-master " + data.master + (blink ? " blinking" : ""), style: blink || null },
    el("div", { class: "am-k", text: data.master === "normal" ? t("ALL SYSTEMS") : t(LEVEL[data.master]) }),
    el("div", { class: "am-v", text: data.master === "normal" ? t("NORMAL") : t("CHECK") }));
  const lamp = p => el("div", { class: "lamp " + p.level + (p.on ? " on" : ""), text: lampWord(p) + (p.probable ? "?" : ""),
    title: lampWord(p) + (p.why ? " – " + t(DANGER_WHY[p.why] || p.why) : "") });
  const more = el("button", { class: "ann-more", "aria-expanded": annAll ? "true" : "false",
    text: annAll ? t("ONE LINE") + " ▴" : t("ALL {n} LAMPS", { n: data.panel.length }) + " ▾",
    onclick: () => { annAll = !annAll; store("fis.ship.ann", annAll ? "all" : "line"); render(); } });
  const LV = ["warning", "caution", "advisory"];
  const lit = data.panel.filter(p => p.on).sort((a, b) => LV.indexOf(a.level) - LV.indexOf(b.level));
  const bands = annAll
    ? el("div", { class: "ann-bands" }, ...LV.map(lv => el("div", { class: "ann-band " + lv },
      el("div", { class: "ab-k", text: t(LEVEL[lv]) }),
      el("div", { class: "ab-lamps" }, ...data.panel.filter(p => p.level === lv).map(lamp)))), more)
    : el("div", { class: "ann-lit" }, el("span", { class: "ab-k c-dim", text: t("ACTIVE") }),
      ...(lit.length ? lit.map(lamp) : [el("span", { class: "c-dim", text: t("no lamp lit") })]), more);
  const id = el("div", { class: "ann-id" },
    el("div", { class: "c-cyan sh-name", text: (s.name || s.type || "?") }),
    el("div", { class: "c-dim", text: [s.type, s.ident].filter(Boolean).join(" · ") }),
    el("div", { class: "sh-hull " + hcls(s.hull), text: t("HULL") + " " + (pct(s.hull) ?? "–") + " %" }),
    // TH3: the hull as a meter too - hidden in the standard look, drawn by the other themes
    meter(pct(s.hull) ?? 0, 100, "sh-hull-m " + hcls(s.hull)),
    hullAge(s),
    el("div", { class: "c-dim small sh-live", text: liveText() }));
  // beside the lamps, as on a real panel next to the annunciator: the readings that go with them
  const L = data.logistics || {}, f = L.fuel || {}, integ = data.integrity || {};
  const reading = (label, v, max, text, cls) => el("div", { class: "ann-r" },
    el("span", { class: "c-dim", text: label }), meter(v || 0, max, cls), el("span", { class: "num", text }));
  const fuelPct = f.capacity ? 100 * (f.main || 0) / f.capacity : 0;
  const readings = el("div", { class: "ann-read" },
    reading(t("Hull"), pct(s.hull) ?? 0, 100, (pct(s.hull) ?? "–") + " %" + (s.hull_old ? " ?" : ""),
      "ann-r-hull " + (hcls(s.hull) === "ok" ? "" : "warn")),
    f.capacity ? reading(t("Fuel"), f.main, f.capacity, fmt(f.main, 1) + " / " + fmt(f.capacity, 0) + " t", fuelPct < 25 ? "warn" : "") : null,
    L.capacity ? reading(t("Cargo"), L.used, L.capacity, fmt(L.used, 0) + " / " + fmt(L.capacity, 0) + " t", "") : null,
    integ.min !== null && integ.min !== undefined ? reading(t("Modules"), pct(integ.min) ?? 0, 100,
      t("min {v} %", { v: pct(integ.min) ?? "–" }) + (s.modules_old ? " ?" : ""),
      hcls(integ.min) === "ok" ? "" : "warn") : null);
  return withPopout(frame(t("STATUS"), "", el("div", { class: "ann" + (annAll ? "" : " ann-line") }, master,
    ...(annAll ? [bands, el("div", { class: "ann-side" }, id, readings)] : [el("div", { class: "ann-mid" }, bands, readings), id])), { src: "ship.status", cls: "sh-ann", appear: false }), "ship");
}

// 19.12.2026: "live" said nothing about how fresh Status.json is (it stayed after the game closed) -
// now with the time the game last changed it; the game rewrites it only when something changes
function liveText() {
  if (!data.live) return t("game not running – last known state");
  return data.status_ts ? t("Status.json live · last change {t}", { t: clockTime(data.status_ts) }) : t("live");
}
const clockTime = (ts) => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });

// 19.12.2026: ammunition comes from the last Loadout or rearm - a "?" once kills or attacks followed it
const oldMark = () => (data.ship && data.ship.ammo_old ? " ?" : "");

// 19.12.2026: the game wrote no HullDamage in a whole war-zone fight - the hull says how old it is.
// From the Loadout: "as of"; shields down or limpets since its last reading: only the last known value.
function hullAge(s) {
  if (s.hull === null || s.hull === undefined) return null;
  if (s.hull_old) return el("div", { class: "c-amber small sh-hull-age", text: t("last known {t} – may differ since the fight", { t: stamp(s.hull_ts) }) });
  if (s.hull_src === "loadout") return el("div", { class: "c-dim small sh-hull-age", text: t("as of {t} (Loadout)", { t: stamp(s.hull_ts) }) });
  // 19.12.2026: from a HullDamage or a repair too - never live, so always with its time
  if (s.hull_src === "damage") return el("div", { class: "c-dim small sh-hull-age", text: t("as of {t} (hull damage)", { t: stamp(s.hull_ts) }) });
  if (s.hull_src === "repair") return el("div", { class: "c-dim small sh-hull-age", text: t("as of {t} (repair)", { t: stamp(s.hull_ts) }) });
  return null;
}

// ------------------------------------------------------------ cutaway
// Schematic top view: nose up. Hardpoints along the nose by size, utility on
// the spine, core modules on the centre line front to back, optional
// internals on both flanks by size. Colour = integrity, dashed = switched off.
function cutaway() {
  // 5.6: our own hull per pad size and task (hulls.js), drawn on its landing pad; a small
  // ship leaves room on the sheet, a large one fills it. The names stand beside it.
  const W = 420, H = 470, cx = W / 2, size = data.ship.size || "M", task = taskOf(data.ship.task);
  const len = { S: 372, M: 410, L: 430 }[size], top = (452 - len) / 2 + 6;
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 " + W + " " + H);
  svg.setAttribute("class", "sh-cut");
  const add = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    svg.append(n); return n;
  };
  const pw = { S: 158, M: 182, L: 206 }[size];
  add("rect", { x: cx - pw, y: top - 14, width: 2 * pw, height: len + 24, rx: 10, class: "cut-pad" });
  add("text", { x: cx - pw + 10, y: top + 10, class: "cut-pad-t" }, size);
  const wide = Math.min(1.1, (pw - 8) / Math.max(...halfHull(size, task, len).map((p) => p[1])));   // the wings stay on the pad
  drawHull(svg, cx, top, len, size, task, { detail: 1, wide, cls: "cut" });
  const flank = halfHull(size, task, len, wide).find((p) => p[1] >= 104);      // where the hull is wide enough for the flank modules
  add("path", { d: `M${cx} ${top + 20} L${cx} ${top + len - 20}`, class: "hull-axis" });
  const box = (x, y, w, h, m, label) => {
    const g = document.createElementNS(NS, "g");
    g.setAttribute("class", "mod " + hcls(m.health) + (m.on === false ? " off" : ""));
    const r = document.createElementNS(NS, "rect");
    Object.entries({ x, y, width: w, height: h, rx: 2 }).forEach(([k, v]) => r.setAttribute(k, v));
    const tt = document.createElementNS(NS, "title");
    tt.textContent = m.name + " · " + (pct(m.health) ?? "–") + " %" + (m.power ? " · " + fmt(m.power, 2) + " MW" : "")
      + " · P" + m.priority + (m.eng ? " · " + m.eng : "") + (m.ammo_pct !== undefined && m.ammo_pct !== null ? " · " + t("ammo") + " " + m.ammo_pct + " %" + oldMark() : "");
    g.append(r, tt);
    if (label) {
      const tx = document.createElementNS(NS, "text");
      tx.setAttribute("x", x + w / 2); tx.setAttribute("y", y + h / 2 + 3.5); tx.setAttribute("text-anchor", "middle");
      tx.textContent = label; g.append(tx);
    }
    svg.append(g);
  };
  const M = data.modules;
  // hardpoints: largest in the middle of the nose
  const hp = [...M.hardpoints].sort((a, b) => (b.size || 0) - (a.size || 0));
  const hpRow = []; hp.forEach((m, i) => (i % 2 ? hpRow.push(m) : hpRow.unshift(m)));
  hpRow.forEach((m, i) => {
    const n = hpRow.length, w = 20 + 6 * (m.size || 1), gap = 4;
    const tot = hpRow.reduce((s, x) => s + 20 + 6 * (x.size || 1) + gap, -gap);
    let x0 = cx - tot / 2; for (let j = 0; j < i; j++) x0 += 20 + 6 * (hpRow[j].size || 1) + gap;
    const dy = Math.abs(i - (n - 1) / 2) * 9;
    box(x0, 116 + dy, w, 16, m, ["", "S", "M", "L", "H"][m.size || 0] || "");
  });
  // utility on the spine
  M.utility.forEach((m, i) => box(cx - 13 - (i % 2 ? -26 : 0) - 13, 162 + Math.floor(i / 2) * 15, 24, 11, m, ""));
  // core along the centre line
  const order = ["Radar", "LifeSupport", "PowerDistributor", "PowerPlant", "FrameShiftDrive", "FuelTank", "MainEngines"];
  const short = { Radar: "SEN", LifeSupport: "LS", PowerDistributor: "PD", PowerPlant: "PP", FrameShiftDrive: "FSD", FuelTank: "FUEL", MainEngines: "THR" };
  let y = 162 + Math.ceil(M.utility.length / 2) * 15 + 8;
  for (const slot of order) {
    const m = M.core.find(x => x.slot === slot); if (!m) continue;
    box(cx - 30, y, 60, 24, m, short[slot]); y += 30;
  }
  const armour = M.core.find(x => x.slot === "Armour");
  if (armour) add("text", { x: cx, y: 468, "text-anchor": "middle", class: "cut-note" }, armour.name);
  // optional internals on both flanks, biggest first
  const opt = [...M.optional].sort((a, b) => (b.size || 0) - (a.size || 0));
  const side0 = Math.max(196, Math.min(256, top + (flank ? flank[0] : 0) + 6)), sideY = [side0, side0];
  opt.forEach((m, i) => {
    const side = i % 2, w = 22 + 7 * (m.size || 1), h = 12 + 2 * (m.size || 1);
    const x = side ? cx + 44 + (8 - (m.size || 1)) * 3 : cx - 44 - w - (8 - (m.size || 1)) * 3;
    box(x, sideY[side], w, h, m, String(m.size || ""));
    sideY[side] += h + 5;
  });
  const legend = el("div", { class: "cut-legend" },
    el("span", { class: "lg ok", text: "■ " + t("intact") }), el("span", { class: "lg warn", text: "■ < 80 %" }),
    el("span", { class: "lg bad", text: "■ < 50 %" }), el("span", { class: "lg off", text: "▭ " + t("off") }),
    el("span", { class: "c-dim", text: t("schematic – the game names slots, not positions") }));
  const sheet = el("div", { class: "cut-sheet" }, el("div", { class: "cut-side" }, fitList("hardpoints"), fitList("utility")), svg,
    el("div", { class: "cut-side" }, fitList("optional")));
  return frame(t("CUTAWAY"), stamp(data.ship.loadout_ts), [sheet, legend], { src: "ship.cutaway", cls: "sh-cutf", appear: false });
}

/** The names of a module group beside the drawing, equal modules in one line: "2× Abrasion Blaster". */
function fitList(group) {
  const rows = new Map();
  for (const m of [...data.modules[group]].sort((a, b) => (b.size || 0) - (a.size || 0))) {
    const k = m.name + "|" + (m.ammo_pct ?? "") + "|" + hcls(m.health) + "|" + (m.on === false), r = rows.get(k);
    if (r) r.n += 1; else rows.set(k, { m, n: 1 });
  }
  const badge = (m) => (group === "hardpoints" ? ["", "S", "M", "L", "H"][m.size || 0] : group === "utility" ? "" : String(m.size || ""));
  return el("div", { class: "fit" }, el("div", { class: "fit-h", text: t(GROUP[group]) }),
    ...(rows.size ? [...rows.values()].map(({ m, n }) => el("div", { class: "fit-r " + hcls(m.health) + (m.on === false ? " off" : "") },
      el("span", { class: "fit-b", text: badge(m) }), el("span", { class: "fit-n", text: (n > 1 ? n + "× " : "") + (group === "hardpoints" ? m.name.replace(/ [SMLH]$/, "") : m.name) }),
      m.ammo_pct !== null && m.ammo_pct !== undefined ? el("span", { class: "fit-a" + (m.ammo_pct < 25 ? " c-amber" : ""), text: m.ammo_pct + " %" + oldMark() }) : null))
      : [el("div", { class: "c-dim small", text: t("empty") })]));
}

// ------------------------------------------------------------ task (5.6)
// What the ship is made for: the pad size to scale, the ratings of the fitting as in
// CARRIER > AIR WING, what the role check misses for it, and a better ship aboard.
function taskFrame() {
  const r = data.ship.task;
  if (!r) return null;
  const main = taskOf(r), size = data.ship.size || "M";
  const order = Object.keys(TASK).sort((a, b) => r.roles[b] - r.roles[a]);
  const bars = order.map((k) => el("div", { class: "task-r" + (k === main ? " main" : "") + (r.roles[k] ? "" : " none") },
    el("span", { class: "task-n", text: t(TASK[k]) }),
    el("span", { class: "task-b" }, ...[1, 2, 3, 4, 5].map((i) => el("i", { class: i <= r.roles[k] ? "on" : "" }))),
    el("span", { class: "task-w c-dim", text: whyText(r.why[k]), title: whyText(r.why[k]) })));
  const miss = (r.missing || []).filter((m) => m.level !== "useful"), nice = (r.missing || []).filter((m) => m.level === "useful");
  const names = (l) => l.map((m) => t(RULE_TEXT[m.id] || m.id)).join(", ");
  return frame(t("SHIP TASK"), "", [el("div", { class: "task" },
    el("div", { class: "task-pic" }, sizeLadder(size, main),
      el("div", { class: "c-dim small", text: t("landing pad size {s}", { s: { S: t("small"), M: t("medium"), L: t("large") }[size] }) })),
    el("div", { class: "task-main" },
      el("div", { class: "task-h", text: main ? t(TASK[main]) : t("no clear task") }), ...bars)),
    el("div", { class: "task-gap" }, !main ? el("span", { class: "c-dim", text: t("no task stands out (3 dots or more)") }) : miss.length ? el("span", { class: "c-amber", text: t("missing for it: {l}", { l: names(miss) }) })
      : el("span", { class: "c-green", text: t("nothing needed is missing for it") }),
    main && nice.length ? el("span", { class: "c-dim", text: " · " + t("would help: {l}", { l: names(nice) }) }) : null)],
  { src: "ship.cutaway", cls: "sh-task", appear: false });
}

// ------------------------------------------------------------ engineer
function engineer() {
  const p = data.power;
  const cap = p.capacity || Math.max(p.draw, 1);
  const prio = el("div", { class: "pw-stack" });
  let prev = 0;
  p.by_priority.forEach((v, i) => {
    const w = Math.max(0, (v - prev) / cap * 100); prev = v;
    prio.append(el("i", { class: "p" + (i + 1), style: { width: w.toFixed(1) + "%" }, title: "P" + (i + 1) + ": " + fmt(v, 1) + " MW" }));
  });
  const pips = el("div", { class: "pips" }, ...["SYS", "ENG", "WEP"].map((k, i) => el("div", { class: "pip" },
    el("span", { class: "c-dim", text: k }),
    el("span", { class: "pip-bar" }, ...[0, 1, 2, 3].map(j => el("i", { class: (p.pips[i] || 0) > j ? "on" + ((p.pips[i] || 0) - j < 1 ? " half" : "") : "" }))))));
  const power = el("div", { class: "pw" },
    el("div", { class: "pw-head" },
      el("span", { text: t("POWER") }),
      el("span", { class: p.load_pct > 100 ? "c-red" : p.load_pct > 90 ? "c-amber" : "c-green",
        text: fmt(p.draw, 1) + (p.capacity ? " / " + fmt(p.capacity, 1) + " MW · " + p.load_pct + " %" : " MW · " + t("plant capacity unknown")) })),
    prio,
    el("div", { class: "c-dim small", text: t("stack by priority P1 … P5 (P1 switches off last)") }),
    pips);
  const groups = Object.entries(data.modules).map(([g, list]) => el("div", { class: "mg" },
    el("div", { class: "mg-h", text: t(GROUP[g]) + " · " + list.length }),
    ...list.map(m => el("div", { class: "mrow " + hcls(m.health) + (m.on === false ? " off" : ""), title: m.slot + (m.experimental ? " · " + m.experimental : "") },
      el("span", { class: "m-n", text: m.name }),
      el("span", { class: "m-h", style: "--p: " + (pct(m.health) ?? 0) }, el("i", { style: { width: (pct(m.health) ?? 0) + "%" } })),
      el("span", { class: "m-v", text: (pct(m.health) ?? "–") + "%" }),
      el("span", { class: "m-p", text: "P" + m.priority }),
      el("span", { class: "m-w", text: m.power ? fmt(m.power, 2) : "" }),
      el("span", { class: "m-a", text: m.ammo_pct !== undefined && m.ammo_pct !== null ? "▮" + m.ammo_pct + "%" + oldMark() : (m.eng || "") })))));
  const i = data.integrity;
  return frame(t("ENGINEER"), t("min {v} % · {d} damaged · {o} off", { v: pct(i.min) ?? "–", d: i.damaged, o: i.off }),
    [power, el("div", { class: "mgroups" }, ...groups)], { src: "ship.engineer", cls: "sh-eng", appear: false });
}

// ------------------------------------------------------------ report
function report() {
  const rows = data.report.map(r => el("div", { class: "rp " + r.level },
    el("span", { class: "rp-l", text: t(LEVEL[r.level]) }),
    el("span", { text: t(REPORT[r.key] || r.key, { w: r.what || "", v: r.value ?? "" }) })));
  const body = rows.length ? rows : [el("div", { class: "rp ok" }, el("span", { class: "rp-l", text: "OK" }),
    el("span", { text: t("All modules intact and switched on.") }))];
  body.push(el("div", { class: "c-dim small", text: t("Module state as of {t} – the game writes it at login, docking and outfitting.", { t: stamp(data.ship.loadout_ts) }) }));
  if (data.ship.modules_old) body.push(el("div", { class: "c-amber small", text: t("Since then: combat or repairs – the modules may differ.") }));
  const s = data.ship;
  body.push(el("div", { class: "kvline" },
    el("span", { class: "c-dim", text: t("Rebuy") }), el("span", { text: fmt(s.rebuy, 0) + " Cr" }),
    el("span", { class: "c-dim", text: t("Value") }), el("span", { text: fmt(s.value, 0) + " Cr" }),
    el("span", { class: "c-dim", text: t("Jump") }), el("span", { text: fmt(s.max_jump, 1) + " ly" })));
  return frame(t("DAMAGE & FUNCTION REPORT"), String(data.report.length), body, { src: "ship.report", cls: "sh-rep", appear: false });
}

// ------------------------------------------------------------ jumponium (B3)
// FSD injections from the raw materials on board; what limits them and the
// nearest bodies where you measured it
function jumponium() {
  const J = data.jumponium;
  if (!J && archiveLoading(data)) return frame(t("JUMPONIUM"), "", journalsLine(), { src: "ship.synthesis", cls: "sh-jump", appear: false });   // F9 (5.4)
  if (!J) return null;
  const mat = (k) => t(MAT[k] || k);
  const have = Object.fromEntries(J.materials.map(m => [m.key, m]));
  const rows = J.ready.map(r => el("div", { class: "jp-row" },
    el("span", { class: "c-dim", text: t(GRADE[r.grade]) + " +" + r.boost + " %" }),
    el("span", { class: "jp-n " + (r.can ? "c-green" : "c-amber"), text: fmt(r.can, 0) }),
    el("span", { class: "small c-dim", text: r.missing.length ? t("missing: {m}", { m: r.missing.map(mat).join(", ") })
      : t("limited by {m} ({n})", { m: mat(r.limit), n: have[r.limit] ? have[r.limit].count : 0 }) })));
  const stock = el("div", { class: "jp-mats" }, ...J.materials.map(m => el("span", {
    class: "chip " + (m.count === 0 ? "warn" : m.count >= m.cap * 0.9 ? "ok" : ""), title: "G" + m.grade + " · max " + m.cap,
    text: mat(m.key) + " " + m.count + "/" + m.cap })));
  const src = Object.entries(J.sources).filter(([, l]) => l.length).map(([k, l]) => el("div", { class: "small" },
    el("span", { class: "c-amber", text: mat(k) + ": " }),
    l.map(s => s.body + " " + fmt(s.pct, 1) + " %" + (s.ly === null ? "" : s.ly < 0.1 ? " · " + t("here") : " · " + fmt(s.ly, 1) + " ly")).join("  |  ")));
  const last = J.synthesised.length ? J.synthesised[J.synthesised.length - 1] : null;
  return frame(t("JUMPONIUM"), J.base_ts ? stamp(Date.parse(J.base_ts) / 1000) : "", [
    ...rows, stock,
    src.length ? el("div", { class: "c-dim small", text: t("Where you measured it (landable, nearest first):") }) : null, ...src,
    last ? el("div", { class: "c-dim small", text: t("Last synthesised: {g} · {d}", { g: t(GRADE[last.grade]), d: stamp(Date.parse(last.ts) / 1000) }) }) : null,
  ], { src: "ship.synthesis", cls: "sh-jump", appear: false });
}

// ------------------------------------------------------------ hazard log (B7)
function hazards() {
  const H = data.hazards;
  if (!H && archiveLoading(data)) return frame(t("HAZARD LOG"), "", journalsLine(), { src: "ship.hazard", appear: false });   // F9 (5.4)
  if (!H) return null;
  const c = H.counts || {};
  const tag = (c.danger ? c.danger + " ▲ " : "") + (c.warn ? c.warn + " △" : "");
  const short = (it) => it.body ? it.body : it.system || "";
  const items = H.items.slice(0, 14).map(it => el("div", { class: "hz-row " + it.level },
    el("span", { class: "c-dim", text: new Date(it.t * 1000).toDateString() === new Date().toDateString()
      ? new Date(it.t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : stamp(it.t) }),
    el("span", { text: t(HAZ[hazKey(it)] || it.kind, hazArgs(it))
      + (it.n > 1 ? "  ×" + it.n : "") + (it.kind === "UnderAttack" && it.v.target && it.v.target !== "You" ? " (" + it.v.target + ")" : "") }),
    el("span", { class: "c-dim small", text: short(it) })));
  return frame(t("HAZARD LOG"), tag || t("this session"), items.length ? items
    : el("div", { class: "c-dim", text: t("Nothing happened this session.") }), { src: "ship.hazard", cls: "sh-haz", appear: false });
}

// ------------------------------------------------------------ logistics
/** The hold as one bar, a piece per good in the order of the list under it. */
function holdBar(L) {
  return el("span", { class: "lbar meter hold" }, ...L.cargo.map((c, i) => el("i", { class: "h" + Math.min(i, 5), title: c.name + " " + fmt(c.count, 0) + " t",
    style: "width:" + (100 * c.count / Math.max(1, L.capacity || 1)).toFixed(2) + "%" })));
}
function logistics() {
  const L = data.logistics;
  const bar = (v, max, cls) => meter(v || 0, max, cls);       // TH3: the share for the themes too
  const f = L.fuel;
  const rows = [
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Cargo") }), holdBar(L),
      el("span", { text: fmt(L.used, 0) + " / " + fmt(L.capacity, 0) + " t" })),
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Fuel") }), bar(f.main, f.capacity, (f.main / (f.capacity || 1)) < 0.25 ? "warn" : ""),
      el("span", { text: fmt(f.main, 1) + " / " + fmt(f.capacity, 0) + " t" })),
    f.jumps ? el("div", { class: "lg-row", title: t("At the {d} ly you jump lately; the range is the fuel model's scatter.", { d: fmt(f.jumps.ly, 1) }) },
      el("span", { class: "c-dim", text: t("Jumps") }), el("span", { class: "c-dim small", text: t("at {d} ly", { d: fmt(f.jumps.ly, 1) }) + (f.jumps.n ? " · " + t("learned from {n}", { n: f.jumps.n }) : "") }),
      el("span", { class: f.jumps.thin ? "c-amber" : "", text: "~" + f.jumps.mid + " (" + f.jumps.lo + "–" + f.jumps.hi + ")" })) : null,
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Reservoir") }), bar(f.reservoir, f.reserve_cap),
      el("span", { text: fmt(f.reservoir, 2) + " / " + fmt(f.reserve_cap, 2) + " t" })),
  ];
  const inv = L.cargo.length ? el("div", { class: "cargo scroll" }, ...L.cargo.map((c, i) => el("div", { class: "cg" + (c.stolen ? " hot" : "") },
    el("i", { class: "hold-k h" + Math.min(i, 5) }), el("span", { class: "cg-n", text: c.name + (c.stolen ? " ⚠" : "") + (c.mission ? " ◆" : "") }), el("span", { class: "num", text: fmt(c.count, 0) + " t" }))))
    : el("div", { class: "c-dim", text: t("Hold empty.") });
  const lk = L.locker;
  const locker = el("div", { class: "c-dim small", text: t("Ship locker: {i} items · {c} components · {u} consumables · {d} data",
    { i: lk.Items, c: lk.Components, u: lk.Consumables, d: lk.Data }) });
  const bal = L.balance !== null && L.balance !== undefined ? el("div", { class: "small", text: t("Credits") + ": " + fmt(L.balance, 0) + " Cr" }) : null;
  return frame(t("LOGISTICS"), L.free !== null ? t("{n} t free", { n: fmt(L.free, 0) }) : "", [...rows.filter(Boolean), inv, locker, bal], { src: "ship.logistics", cls: "sh-log", appear: false });
}
