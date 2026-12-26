// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// STATISTICS – the game's own record of the commander (the Statistics event
// written at every login), research first: ranks with progress, exploration,
// exobiology, mining, the carrier, wealth - and the growth over a chosen
// period (the Statistics event from back then against the latest one).

import { getJSON, postJSON } from "../api.js";
import { archivePending, archiveRetry, el, frame, fmt, hbar, journalsWait, meter, staleMark, staleRetryMs, staleWaits, withPopout, helpText } from "../ui.js";
import { t, N_, lang, locale } from "../i18n.js";
import { carrierMoneyRows } from "../carriermoney.js";
import { colonyFrame, forget as forgetColony } from "./colony.js";
import * as cmdr from "./cmdrstatus.js";

const SPANS = [[0, N_("all time")], [90, N_("90 days")], [30, N_("30 days")], [7, N_("7 days")], [1, N_("24 hours")]];
const RANK_LABEL = { Explore: N_("Exploration"), Exobiologist: N_("Exobiology"), Trade: N_("Trade"),
  Combat: N_("Combat"), Soldier: N_("Mercenary"), CQC: N_("CQC"), Empire: N_("Empire"), Federation: N_("Federation") };
const REP_LABEL = { Federation: N_("Federation"), Empire: N_("Empire"), Alliance: N_("Alliance"), Independent: N_("Independent") };
// kinds: n number · cr credits · ly · t tonnes · h seconds as hours · km metres as km
const CARDS = [
  ["EXPLORATION", N_("EXPLORATION"), [
    ["Exploration", "Systems_Visited", N_("systems visited"), "n"],
    ["Exploration", "Total_Hyperspace_Jumps", N_("hyperspace jumps"), "n"],
    ["Exploration", "Total_Hyperspace_Distance", N_("hyperspace distance"), "ly"],
    ["derived", "avg_jump", N_("average jump"), "ly1"],
    ["Exploration", "Greatest_Distance_From_Start", N_("greatest distance from start"), "ly"],
    ["Exploration", "Planets_Scanned_To_Level_3", N_("bodies scanned"), "n"],
    ["Exploration", "Efficient_Scans", N_("efficient surface maps"), "n"],
    ["Exploration", "First_Footfalls", N_("first footfalls"), "n"],
    ["Exploration", "Planet_Footfalls", N_("planet footfalls"), "n"],
    ["Exploration", "OnFoot_Distance_Travelled", N_("on foot"), "km"],
    ["Exploration", "Exploration_Profits", N_("exploration data sold"), "cr"],
    ["Exploration", "Highest_Payout", N_("highest payout"), "cr"],
  ]],
  ["EXOBIOLOGY", N_("EXOBIOLOGY"), [
    ["Exobiology", "Organic_Genus_Encountered", N_("genera encountered"), "n"],
    ["Exobiology", "Organic_Species_Encountered", N_("species encountered"), "n"],
    ["Exobiology", "Organic_Variant_Encountered", N_("variants encountered"), "n"],
    ["Exobiology", "Organic_Systems", N_("systems with life"), "n"],
    ["Exobiology", "Organic_Planets", N_("planets with life"), "n"],
    ["Exobiology", "Organic_Data", N_("analyses sold"), "n"],
    ["Exobiology", "Organic_Data_Profits", N_("earned"), "cr"],
    ["Exobiology", "First_Logged", N_("first logged"), "n"],
    ["Exobiology", "First_Logged_Profits", N_("first logged bonus"), "cr"],
  ]],
  ["MINING", N_("MINING"), [
    ["Mining", "Quantity_Mined", N_("tonnes mined"), "t"],
    ["Mining", "Materials_Collected", N_("materials collected"), "n"],
    ["Mining", "Mining_Profits", N_("earned"), "cr"],
  ]],
  ["CARRIER", N_("CARRIER"), [
    ["FLEETCARRIER", "FLEETCARRIER_TOTAL_JUMPS", N_("jumps"), "n"],
    ["FLEETCARRIER", "FLEETCARRIER_DISTANCE_TRAVELLED", N_("distance travelled"), "ly"],
    ["FLEETCARRIER", "FLEETCARRIER_EXPORT_TOTAL", N_("goods sold"), "t"],
    ["FLEETCARRIER", "FLEETCARRIER_IMPORT_TOTAL", N_("goods bought"), "t"],
    ["FLEETCARRIER", "FLEETCARRIER_TRADEPROFIT_TOTAL", N_("market income"), "cr"],
    ["FLEETCARRIER", "FLEETCARRIER_VOUCHERS_PROFIT", N_("vouchers redeemed"), "cr"],
    ["FLEETCARRIER", "FLEETCARRIER_REFUEL_TOTAL", N_("refuels"), "n"],
    ["FLEETCARRIER", "FLEETCARRIER_REARM_TOTAL", N_("rearms"), "n"],
    ["FLEETCARRIER", "FLEETCARRIER_REPAIRS_TOTAL", N_("repairs"), "n"],
  ]],
  ["WEALTH", N_("WEALTH & TIME"), [
    ["Bank_Account", "Current_Wealth", N_("wealth"), "cr"],
    ["Exploration", "Time_Played", N_("time played"), "h"],
    ["Bank_Account", "Owned_Ship_Count", N_("ships owned"), "n"],
    ["Bank_Account", "Spent_On_Ships", N_("spent on ships"), "cr"],
    ["Bank_Account", "Spent_On_Outfitting", N_("spent on outfitting"), "cr"],
    ["Bank_Account", "Spent_On_Repairs", N_("spent on repairs"), "cr"],
    ["Bank_Account", "Spent_On_Fuel", N_("spent on fuel"), "cr"],
    ["Bank_Account", "Spent_On_Insurance", N_("spent on insurance"), "cr"],
    ["Bank_Account", "Insurance_Claims", N_("insurance claims"), "n"],
    ["Crew", "NpcCrew_TotalWages", N_("crew wages"), "cr"],
  ]],
  ["OTHER", N_("OTHER CAREERS"), [
    ["Trading", "Market_Profits", N_("trade profits"), "cr"],
    ["Trading", "Markets_Traded_With", N_("markets traded with"), "n"],
    ["Combat", "Bounties_Claimed", N_("bounties claimed"), "n"],
    ["Combat", "Bounty_Hunting_Profit", N_("bounty hunting"), "cr"],
    ["Passengers", "Passengers_Missions_Delivered", N_("passengers delivered"), "n"],
    ["Search_And_Rescue", "SearchRescue_Traded", N_("rescued and salvaged"), "n"],
    ["Crafting", "Count_Of_Used_Engineers", N_("engineers used"), "n"],
    ["Crafting", "Recipes_Generated", N_("engineering rolls"), "n"],
    ["Material_Trader_Stats", "Trades_Completed", N_("material trades"), "n"],
    ["Smuggling", "Black_Markets_Profits", N_("black market"), "cr"],
    ["Crime", "Total_Fines", N_("fines"), "cr"],
  ]],
];

let root = null, data = null, busy = false;
let drawn = null;           // final review (5.4): the answer on screen (render), not the last one fetched
let days = Number(localStorage.getItem("fis.stat.days") || "30");
// 5.0 (night 18.11.): sub-tabs instead of one long page - current state,
// then the course over time, then rates and times, then what the models
// learnt (its own sub-tab since 18.11., user: more width for every pane).
// Each pane is a list of rows, each row
// a list of columns, each column a list of frames: fixed columns that stack
// their frames, so a short frame no longer stretches to its tall neighbour.
const PANES = [
  // user 24.11.: OTHER CAREERS under EXPLORATION, MINING under WEALTH & TIME - columns of about equal length
  ["overview", N_("OVERVIEW"), [[["EXPLORATION", "OTHER"], ["EXOBIOLOGY", "WEALTH", "MINING"], ["ranks", "CARRIER", "carrierMoney"]]]],
  // ST7 (25.11.): play patterns beside the time over time - columns of about equal length (853/767/678 px)
  ["trends", N_("HISTORY"), [[["overTime", "playPatterns", "surfaceMaps"], ["travel", "firstFinds"], ["perSession"]]]],
  ["rates", N_("RATES & TIMES"), [[["bioRates"]], [["timePerSystem"]]]],
  ["learning", N_("LEARNING STATUS"), [[["learning"]]]],
  // ST2/ST6/ST8/ST9 (5.1.0, user 24.11.): records and the atlas of your travels, all time
  ["atlas", N_("RECORDS & ATLAS"), [[["records"], ["regions"], ["starsWorlds"]], [["journey", "ships"], ["bioCatalogue"], ["bioTop"]]]],
  // ST10/ST11 (5.1.0, user 25.11.): what you collected and what the engineers made of it
  ["craft", N_("ENGINEERING"), [[["engineering"], ["materialsFlow"]]]],
  // ST14 (5.1.0, user 25.11.): a span you pick, on one printable page
  ["trip", N_("TRIP REPORT"), [[["trip"]]]],
  // CMDR STATUS (5.3.0): the own crime record after game 4.5 (cmdrstatus.js)
  ["cmdrstatus", N_("CMDR STATUS"), [[["cmdrNow", "crimeLog", "onFoot"], ["crimeRecord", "lawNotes"], ["smuggling"]]]],   // 5.5: now and events | record and its rules | smuggling
  // Z2 (5.3): scanned systems that would make good colonies (colony.js)
  ["colony", N_("COLONISATION"), [[["colony"]]]],
];
let sub = localStorage.getItem("fis.stat.sub") || "overview";

// 5.3: '7A SCO, booster +10.5 ly' in the FIS language (as app.js fuelModelText)
function driveText(m) {
  return (m.drive_class || m.drive || "?") + (m.boost_ly ? ", " + t("booster +{b} ly", { b: fmt(m.boost_ly, 1) }) : "")
    + (m.calibrated ? ", " + t("from its own jumps") : "");      // no engineering: calibrated
}

export function mount(r) { root = r; root.classList.add("stat-view"); }

/** F7 review: the page is on screen (its view section not hidden). */
function shown() { return !!(root && root.isConnected && !(root.closest(".view") || {}).hidden); }

/** F7 review: the page shows stale numbers that wait for their rebuild (app.js's scan event). */
export function waitsForRebuild() { return shown() && staleWaits(data); }

/** Final review (5.4): a stale answer on the very part the page shows (the server's
 *  stale_base) - its numbers wait for the same rebuild, drawing it again changes nothing. */
function sameStaleBase(a, b) {
  return !!(a && b && a.stale === true && b.stale === true && typeof a.stale_base === "string"
    && a.stale_base === b.stale_base && (a.rebuild_failed === true) === (b.rebuild_failed === true));
}

/** Final review (5.4): a list, date or text field inside the page has the focus - a redraw
 *  would close the open list or drop what was typed. */
function editing() {
  const a = typeof document !== "undefined" ? document.activeElement : null;
  return !!(a && root && a !== root && root.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName || ""));
}

export async function update(ctx, reason) {
  if (!root || busy) return;
  if (reason !== "show" && reason !== "data" && reason !== "days" && data) return;
  if (reason === "show") forgetColony();          // Z2: read the scans again
  busy = true;
  try { data = await getJSON("/api/statistics" + (days ? "?days=" + days : "")); } catch (e) { data = null; }
  busy = false;
  // final review (5.4): asked again while stale ("data") the page is drawn only for new
  // numbers, never under an open list or a field being typed in - the answer is kept,
  // drawn when asked again (sub-tabs draw it too)
  if (reason === "data" && data && (sameStaleBase(drawn, data) || editing())) {
    archiveRetry("statistics-stale", () => { if (shown()) update(null, "data"); }, staleRetryMs(data) || 4000);
    return;
  }
  render();
}

function value(v, kind) {
  if (v === null || v === undefined) return "–";
  if (kind === "cr") return Math.abs(v) >= 1e9 ? fmt(v / 1e9, 2) + " " + t("bn Cr") : Math.abs(v) >= 1e6 ? fmt(v / 1e6, 1) + " M Cr" : fmt(v, 0) + " Cr";
  if (kind === "ly") return fmt(v, 0) + " ly";
  if (kind === "ly1") return fmt(v, 1) + " ly";
  if (kind === "t") return fmt(v, 0) + " t";
  if (kind === "h") return fmt(v / 3600, 0) + " h";
  if (kind === "km") return fmt(v / 1000, 1) + " km";
  return fmt(v, 0);
}

function render() {
  if (!root) return;
  root.replaceChildren();
  drawn = data;
  if (archivePending(data)) {       // F2: the journals are still read
    root.append(journalsWait(t("STATISTICS")));
    archiveRetry("statistics", () => { if (root && root.isConnected) update(null, "data"); });
    return;
  }
  if (!data || data.empty) {
    const none = frame(t("STATISTICS"), "", el("div", { class: "empty" }, t("NO STATISTICS YET"), el("br"),
      el("span", { class: "c-dim", text: t("The game writes them at every login.") })));
    // review 11.12.: CMDR STATUS needs no Statistics event - the history, the legal state and the 4.5 note
    root.append(data && data.crime ? el("div", { class: "stat-wrap solo" }, el("div", { class: "stat-main" }, none, pane("cmdrstatus"))) : none);
    const lr = data && learning();
    if (lr) root.append(el("div", { class: "stat-wrap" }, el("div"), el("div", { class: "stat-side scroll" }, lr)));
    return;
  }
  const sel = el("select", { class: "lay-pick", onchange: (e) => {
    days = Number(e.target.value); localStorage.setItem("fis.stat.days", String(days)); update(null, "days");
  } }, ...SPANS.map(([v, l]) => el("option", { value: String(v), text: t(l) })));
  sel.value = String(days);
  // F7: the last numbers while the new ones are built - the scan event (app.js) loads
  // them; asked again meanwhile (F7 review: only while shown) in case the event came
  // before this answer or the server's pause between two rebuilds turned it away
  const ms = staleRetryMs(data);
  if (ms) archiveRetry("statistics-stale", () => { if (shown()) update(null, "data"); }, ms);
  const since = data.since_ts ? new Date(data.since_ts * 1000).toLocaleDateString() : "";
  if (!PANES.some(([k]) => k === sub)) sub = "overview";
  const tabs = el("div", { class: "kc-tabs st-tabs" }, ...PANES.map(([k, label]) => el("button", { class: sub === k ? "on" : "",
    "aria-pressed": sub === k ? "true" : "false", "data-sub": k, text: t(label),
    onclick: () => { sub = k; localStorage.setItem("fis.stat.sub", k); render(); } })));
  // 5.5 STATISTICS A: one line - title, sub-tabs, growth; the explanation behind "?"
  const fr = frame(t("STATISTICS"), t("as of {d}", { d: new Date(data.ts * 1000).toLocaleString() }), null, { cls: "st-head", appear: false });
  fr.querySelector(".frame-title").append(
    el("div", { class: "gal-row st-headrow" }, el("span", { class: "c-dim", text: t("Growth over") }), sel,
      el("span", { class: "c-green small", text: since ? "+ " + t("since {d}", { d: since }) : "" }), staleMark(data)),
    helpText(t("The game's own numbers, written at every login; the journals reach back to {d}.",
      { d: new Date(data.first_ts * 1000).toLocaleDateString() })));
  const head = withPopout(fr, "statistics");
  root.append(tabs, el("div", { class: "stat-wrap solo" }, el("div", { class: "stat-main" }, head, pane(sub))));   // 5.5 G2: tabs first
}

const BUILD = { ranks: () => ranks(), overTime: () => overTime(), firstFinds: () => firstFinds(), surfaceMaps: () => surfaceMaps(),
  bioRates: () => bioRates(), perSession: () => perSession(), timePerSystem: () => timePerSystem(), learning: () => learning(),
  carrierMoney: () => carrierMoney(), records: () => records(), regions: () => regions(),
  starsWorlds: () => starsWorlds(), journey: () => journey(), travel: () => travel(), ships: () => shipsFlown(),
  bioCatalogue: () => bioCatalogue(), bioTop: () => bioTop(), playPatterns: () => playPatterns(), engineering: () => engineering(),
  materialsFlow: () => materialsFlow(), trip: () => tripReport(), colony: () => colonyFrame(render),
  cmdrNow: () => cmdr.cmdrNow(data.crime), crimeRecord: () => cmdr.crimeRecord(data.crime), onFoot: () => cmdr.onFoot(data.crime),
  smuggling: () => cmdr.smuggling(data.crime), crimeLog: () => cmdr.crimeLog(data.crime), lawNotes: () => cmdr.lawNotes() };
for (const c of CARDS) BUILD[c[0]] = () => card(c);

/** One sub-tab: its rows of columns; empty frames and columns drop out. */
function pane(key) {
  const rows = PANES.find(([k]) => k === key)[2].map((cols) => {
    const built = cols.map((col) => col.map((k) => BUILD[k]()).filter(Boolean)).filter((col) => col.length);
    return built.length ? el("div", { class: "st-cols", style: "--n: " + built.length },
      ...built.map((col) => el("div", { class: "st-col" }, ...col))) : null;
  }).filter(Boolean);
  return el("div", { class: "st-pane st-pane-" + key + " scroll" },
    ...(rows.length ? rows : [el("div", { class: "empty c-dim", text: t("Nothing here yet.") })]));
}

// CT2: the carrier's income and costs, Frontier's figures and the journal's
function carrierMoney() {
  const M = data.carrier_money;
  if (!M) return null;
  return frame(t("CARRIER MONEY"), M.frontier ? t("Frontier") : t("journal"), carrierMoneyRows(M, { crew: false }),
    { cls: "st-card", appear: false });
}

// EN1 (5.2.0): the probe candidates the plugin asked EDSM for by name; a
// name EDSM knows without coordinates exists - it becomes a flight target
function edsmNameRows(E, head) {
  const row = (label, value, cls) => el("div", { class: "st-row" },
    el("span", { text: label }), el("span", { class: "num " + (cls || ""), text: value }));
  const when = E.last_hit ? new Date(E.last_hit * 1000).toLocaleDateString(locale()) : t("none yet");
  const out = [head(t("EDSM by name: probe candidates looked up")),
    row(t("Requests · names asked"), E.requests + " · " + E.names),
    row(t("Known with coordinates"), String(E.pos)),
    row(t("Name only → flight targets"), String(E.name_only), E.name_only ? "c-green" : ""),
    row(t("Last name-only hit"), when)];
  if (E.unknown) out.push(el("div", { class: "c-dim small", text: t("{n} names asked before 5.2.0 - their answer was not kept", { n: E.unknown }) }));
  return out;
}

// L4: what the FIS has learnt from your own data - and where it is still thin
// 5.6.0: the limpet calibration per ship and mining tool - tonnes per rock by the prospector's
// share, your habit, the fields LIMPET LOAD plans for
const CAL_TOOL = { volley: N_("volley repeater"), laser: N_("mining lasers") };
function limpetCalRows(C, line, head) {
  const rows = [head(t("Limpet calibration per ship and mining tool (needs {n} rocks mined)", { n: C[0].need }))];
  for (const c of C) {
    const mat = c.mat.charAt(0).toUpperCase() + c.mat.slice(1);
    rows.push(line(c.ship + " · " + t(CAL_TOOL[c.tool] || c.tool) + " · " + mat,
      t("{m} rocks mined of {p} prospected · {c} collectors per rock (90 % {c90})",
        { m: c.mined, p: c.prospected, c: fmt(c.col, 1), c90: fmt(c.col90, 0) }), !c.learnt));
    rows.push(el("div", { class: "small c-dim st-cal-bands", text: t("t per rock by share") + ": " + c.bands.map(b =>
      (b.hi > 100 ? "≥" + fmt(b.lo, 0) : fmt(b.lo, 0) + "–" + fmt(b.hi, 0)) + " % " + fmt(b.t, 1) + " t (" + b.n + ")").join(" · ") }));
    for (const f of c.fields) rows.push(el("div", { class: "small c-dim", text: "  " + t("{f}: {n} rocks - {r} limpets per tonne",
      { f: f.ring.replace(/^.* Sector /, ""), n: f.rocks, r: fmt(f.ratio, 2) }) }));
  }
  return rows;
}

function learning() {
  const L = data.learning;
  if (!L) return null;
  const rows = [];
  const line = (label, value, thin) => el("div", { class: "st-row" + (thin ? " c-dim" : "") },
    el("span", { text: label }), el("span", { class: "num", text: value }), el("span", { class: "num small " + (thin ? "c-amber" : "c-green"), text: thin ? t("thin") : "✓" }));
  const head = (s) => el("div", { class: "c-cyan small st-learn-h", text: s });
  if (L.models) rows.push(...modelRows(L.models, line, head));
  if (L.finds) rows.push(...findRows(L.finds, line, head));
  if (L.edsm_names && L.edsm_names.requests) rows.push(...edsmNameRows(L.edsm_names, head));
  if (L.exist) rows.push(...existRows(L.exist, line, head));
  if (L.forecast) rows.push(...forecastRows(L.forecast, line, head));
  if (L.reality) rows.push(...realityRows(L.reality, head));
  if (L.scoop && L.scoop.rates.length) {          // B-15: what your scoop got per star class
    rows.push(head(t("Fuel scoop rate per star class (needs {n})", { n: L.scoop.min_n })));
    for (const r of L.scoop.rates) rows.push(line(t("Class {c}", { c: r.cls }),
      t("~{v} t/s ({lo}–{hi}) · learned from {n}", { v: fmt(r.t_s, 2), lo: fmt(r.lo, 2), hi: fmt(r.hi, 2), n: r.n }), r.thin));
  }
  if (L.rocks.length) {
    rows.push(head(t("Prospected rocks per ring class and hotspot (needs {n})", { n: L.min_rocks })));
    for (const r of L.rocks) rows.push(line(r.cls + (r.hotspot ? " · " + r.hotspot : " · " + t("all")),
      t(r.rings === 1 ? "{n} rocks · 1 ring" : "{n} rocks · {r} rings", { n: r.rocks, r: r.rings }), r.thin));
  }
  if (L.runs.length) {
    rows.push(head(t("Mining runs per ring class and material (needs {n})", { n: L.thin_runs })));
    for (const r of L.runs) rows.push(line(r.cls + " · " + (r.name || r.mat), (r.runs === 1 ? t("1 run") : t("{n} runs", { n: r.runs })) + " · " + fmt(r.t_h, 1) + " t/h", r.thin));
  }
  if (L.limpet_cal && L.limpet_cal.length) rows.push(...limpetCalRows(L.limpet_cal, line, head));
  if (L.rigs.length) {
    rows.push(head(t("Rhino rigs per planet class (needs {n})", { n: L.thin_rigs })));
    for (const r of L.rigs) rows.push(line(r.cls, t("{n} rigs", { n: r.rigs }) + " · " + fmt(r.t_per_rig, 1) + " t/rig", r.thin));
  }
  rows.push(head(t("Bio model: {b} bodies with analysed species, {g} genera", { b: L.bio.bodies, g: L.bio.genera.length })));
  for (const g of L.bio.genera) rows.push(line(g.genus, g.bodies === 1 ? t("1 body") : t("{n} bodies", { n: g.bodies }), g.thin));
  if (!L.rocks.length && !L.runs.length && !L.rigs.length && !L.bio.genera.length)
    rows.push(el("div", { class: "c-dim", text: t("Nothing learnt yet - prospect rocks, mine, collect rigs, analyse organisms.") }));
  const thin = L.thin.rocks + L.thin.runs + L.thin.rigs + L.thin.genera;
  rows.push(el("div", { class: "c-dim small", text: t("Counting and averages from your own journals and the plugin database (all commanders) - no AI. Thin groups lean on broader ones.") }));
  return frame(t("LEARNING STATUS"), thin ? t("{n} still thin", { n: thin }) : "", rows, { cls: "st-card st-learning", appear: false });
}

// SK3: the route, work and fuel models - what each learnt from, since when, and a reset
const MODEL_PARTS = { route: N_("route minutes"), work: N_("scan and sample times"), fuel: N_("fuel model of this ship"),
  value: N_("exploration values"), exist: N_("existence model"), approach: N_("approach learning") };

const G_BAND = { low: N_("below 1 g"), mid: N_("1–2 g"), high: N_("above 2 g") };

async function resetModel(part) {
  if (!window.confirm(t("Reset the {m}? What it learnt is forgotten; only journals from now on count - here and in the plugin at its next start.",
    { m: t(MODEL_PARTS[part]) }))) return;
  try { await postJSON("/api/learning/reset", { part }); } catch (e) { window.alert(t("Reset failed: {e}", { e: e.message })); return; }
  update(null, "data");
  setTimeout(() => update(null, "data"), 2500);      // the route and work models are measured again in the background
}

// LN1 (5.2.0): where a system exists - every slot test, "not there" and panel
// sweep counted per mass code; each value with "~", range and learned from n
function existRows(X, line, head) {
  // a value without tests of its own is the assumption it leans on - no 0–100 range
  const pc = (c) => c.n ? t("~{p} % ({lo}–{hi})", { p: fmt(c.p, c.p < 1 ? 2 : 1), lo: fmt(c.low, c.low < 1 ? 2 : 0), hi: fmt(c.high, 0) })
    : t("~{p} % (assumed)", { p: fmt(c.p, c.p < 1 ? 2 : 0) });
  const rows = [head(t("Where systems exist (learnt from {n} slot tests and \"not there\")", { n: X.outcomes }))];
  for (const r of X.rows) {
    if (!r.next.n && !r.empty.n && !r.gap.n && !r.boxels) continue;
    rows.push(line(t("Mass code {m} ({s} ly boxels)", { m: r.mc, s: fmt(r.size_ly, 0) }),
      t("probe {a} · learned from {n}", { a: pc(r.next), n: r.next.n }), !r.next.learnt));
    const sub = [t("empty boxel {b} · gap {c}", { b: pc(r.empty), c: pc(r.gap) })];
    if (r.boxels) sub.push(t("≥ {k} systems per boxel known (90 %: {q}) · {b} boxels", { k: r.median, q: r.q90, b: r.boxels }));
    // N3 (5.6.0): where this mass code's known systems lie in height - for a, the plan's band
    if (r.band) {
      const v = { lo: fmt(r.band.low, 1), hi: fmt(r.band.high, 1), m: fmt(r.band.margin || 0, 0), n: r.band.n,
                  l: r.band.layers || 1, e: r.band.probe_every || 10 };
      // P-5: one band per sector layer; a few empty boxels outside stay probes
      sub.push(r.band.used ? t("height band y {lo} … {hi} ± {m} ly from {n} systems, learnt per sector layer ({l}) – outside it the plan probes only every {e}th empty boxel", v)
        : t("known at y {lo} … {hi} ({n} systems)", v));
    }
    rows.push(el("div", { class: "c-dim small", text: sub.join(" · ") }));
  }
  const M = X.met;
  if (M && M.n) rows.push(line(t("Systems you met that no database knew"),
    t("~{p} % ({lo}–{hi}) · learned from {n}", { p: fmt(M.p, 1), lo: fmt(M.low, 1), hi: fmt(M.high, 1), n: M.n }), M.n < 30));
  const E = X.edsm;
  if (E && E.n) rows.push(line(t("Candidates EDSM knew by name"),
    t("~{p} % ({lo}–{hi}) · learned from {n}", { p: fmt(E.p, 1), lo: fmt(E.low, 1), hi: fmt(E.high, 1), n: E.n }), E.n < 30));
  const P = X.panel;
  rows.push(line(t("NAV panel range"), P && P.range ? t("~{r} ly (farthest exact pick) · learned from {n}", { r: fmt(P.range, 1), n: P.n })
    : t("not seen yet - pick systems in the NAV panel"), !(P && P.n >= 10)));
  rows.push(el("div", { class: "c-dim small st-row st-reset" },
    el("span", { text: X.since ? t("reset {d}", { d: new Date(X.since * 1000).toLocaleString() }) : t("never reset") }), el("span"),
    el("button", { class: "small", text: t("reset"), title: t("Forget what this model learnt"), onclick: () => resetModel("exist") })));
  return rows;
}

// FX3: the chance of a find predicted at each first arrival, against what the scans showed (V0)
function findRows(F, line, head) {
  const pc = (v) => v === null || v === undefined ? "–" : fmt(100 * v, 0) + " %";
  const base = (k) => F.base && F.base[k] ? t("{h} of {n}", { h: F.base[k].hits, n: F.base[k].n }) : "–";
  const rows = [head(t("Finds: predicted at arrival vs. scans (learnt from {n} systems)", { n: F.learnt }))];
  rows.push(line(t("Systems with an undiscovered body"), t("procgen {pg} · named {nm}", { pg: base("pg"), nm: base("named") }), F.learnt < 10));
  for (const b of F.bands) {
    if (!b.n) continue;
    const label = t("predicted {a}–{b}", { a: fmt(100 * b.from, 0), b: b.to === null ? "100" : fmt(100 * b.to, 0) }) + " %";
    rows.push(line(label, t("~{p} predicted · {r} found ({lo}–{hi} %) · n {n}",
      { p: pc(b.predicted), r: pc(b.rate), lo: fmt(b.low * 100, 0), hi: fmt(b.high * 100, 0), n: b.n }), b.thin));
  }
  rows.push(el("div", { class: "c-dim small", text: t("{l} predictions kept, {w} wait for a completed FSS", { l: F.logged, w: F.waiting }) }));
  return rows;
}

// V0: every learning model against your own journals - one error value each
const REALITY = { kepler: N_("Kepler positions"), kepler_moons: N_("Kepler: double moons"), orbit: N_("Orbit model hits"), fuel: N_("Fuel per jump"), route: N_("Time per system vs. route estimate"),
  work: N_("Surface scan / bio sample"), value: N_("Exploration value vs. sales"), finds: N_("Chance of a find vs. scans"),
  bio: N_("Bio prediction (genera in top 3)"), rocks: N_("Tonnes per rock (mining)"), collectors: N_("Collector lifetime"),
  scoop: N_("Fuel scoop rate per star class"), fields: N_("Field odds before mining (good / poor)"),
  exist: N_("Chance of a system in a probed slot") };

let realityWait = null;     // R1: one reload while the Kepler check is computed in the background

function realityRows(R, head) {
  const rows = [head(t("Reality check: each model against what happened"))];
  if (R.some((r) => r.pending) && !realityWait)
    realityWait = setTimeout(() => { realityWait = null; if (root && root.isConnected) update(null, "data"); }, 4000);
  for (const r of R) {
    const mark = r.pending ? "…" : r.good === true ? "✓" : r.good === false ? "✗" : t("thin");
    rows.push(el("div", { class: "st-row" + (r.value ? "" : " c-dim") },
      el("span", { text: t(REALITY[r.key] || r.label) }),
      el("span", { class: "num", text: realityValue(r) + (r.n ? " · n " + fmt(r.n, 0) : "") }),
      el("span", { class: "num small " + (r.good === true ? "c-green" : r.good === false ? "c-amber" : "c-dim"), text: mark })));
  }
  return rows;
}

// Z3c: the orbit model's row is worded in the FIS language; the others come as sent
function realityValue(r) {
  if (r.key === "orbit" && r.value && r.pct !== undefined)
    return t("{p} % within 1 % of the orbit · {s} systems · median {d} days later",
      { p: fmt(r.pct, 1), s: fmt(r.systems, 0), d: fmt(r.days, 1) });
  return r.value || t(r.pending ? "computing …" : "no data yet");
}

// B-24: what is still ahead, from your own data - each with "~", range and n
function forecastRows(F, line, head) {
  const rows = [head(t("Forecasts (from your own data)"))];
  const S = F.sphere, J = F.jumps;
  const hrs = (v) => fmt(v, v < 10 ? 1 : 0);
  if (S && S.hours) rows.push(line(t("Rest of the sphere"), t("{o} systems · ~{h} h ({lo}–{hi}) · learned from {n}",
    { o: S.open, h: hrs(S.hours.mid), lo: hrs(S.hours.lo), hi: hrs(S.hours.hi), n: S.hours.n }), S.thin));
  if (S && S.value) rows.push(line(t("Value still to gather"), t("~{v} M Cr ({lo}–{hi}) · ~{h} M Cr/h · learned from {n} sessions",
    { v: fmt(S.value.mid / 1e6, 0), lo: fmt(S.value.lo / 1e6, 0), hi: fmt(S.value.hi / 1e6, 0), h: fmt(S.value_h / 1e6, 2), n: S.value.n }), S.value.n < 3));
  if (S && S.finds) rows.push(line(t("Finds still to expect"), t("~{f} ({lo}–{hi}) · learned from {n} first visits",
    { f: fmt(S.finds.mid, 0), lo: fmt(S.finds.lo, 0), hi: fmt(S.finds.hi, 0), n: S.finds.n }), S.finds.n < 10));
  if (J) rows.push(line(t("Jumps until the tank is empty"), t("~{m} ({lo}–{hi}) at {d} ly · learned from {n} jumps",
    { m: J.mid, lo: J.lo, hi: J.hi, d: fmt(J.ly, 1), n: J.n }), J.thin));
  if (rows.length === 1) rows.push(el("div", { class: "c-dim small", text: t("No active sphere and no fuel data yet.") }));
  return rows;
}

function modelRows(M, line, head) {
  const rows = [head(t("Route and fuel models (learnt from your journals)"))];
  const reset = (part, since) => el("div", { class: "c-dim small st-row st-reset" },
    el("span", { text: since ? t("reset {d}", { d: new Date(since * 1000).toLocaleString() }) : t("never reset") }), el("span"),
    el("button", { class: "small", text: t("reset"), title: t("Forget what this model learnt"), onclick: () => resetModel(part) }));
  const r = M.route;
  rows.push(line(t("Supercruise per leg"), r.calibrated
    ? t("~{e} s + {k} × LS^{p} · learned from {n} legs", { e: fmt(r.entry_s, 0), k: fmt(r.k, 1), p: fmt(r.power ?? 0.5, 1), n: r.n })
    : t("default · {n} legs measured", { n: r.measured }), !r.calibrated), reset("route", r.since));
  const w = M.work;
  rows.push(line(t("Surface scan / bio sample"), t("~{d} s · ~{b} s · learned from {n} and {m}",
    { d: fmt(w.dss_s, 0), b: fmt(w.bio_s, 0), n: w.dss_n, m: w.bio_n }), w.dss_n < 3 || w.bio_n < 3), reset("work", w.since));
  const f = M.fuel;
  if (f && f.source === "drive") rows.push(line(t("Fuel") + " · " + (f.ship || "?"), f.n
    ? t("the drive's formula ({d}) · checked on {n} jumps, ±{s} %", { d: driveText(f), n: f.n, s: fmt(f.spread_pct, 1) })
    : t("the drive's formula ({d}) · from the ship's modules", { d: driveText(f) }), false), reset("fuel", null));
  else if (f) rows.push(line(t("Fuel") + " · " + (f.ship || "?"), f.source === "fit"
    ? t("~{x}^{b}, ±{s} % · learned from {n} jumps", { x: f.mass ? t("(distance × mass)") : t("distance"), b: fmt(f.power, 2), s: fmt(f.spread_pct, 1), n: f.n })
    : t("~distance^{b} from the FSD · {n} of 4 jumps", { b: fmt(f.power, 2), n: f.n }), f.source !== "fit"), reset("fuel", null));
  const v = M.value;      // B6
  if (v) rows.push(line(t("Exploration values"), v.factor !== null && v.factor !== undefined
    ? t("~{f} × formula ({lo}–{hi}) · learned from {n} sales", { f: fmt(v.factor, 2), lo: fmt(v.lo, 2), hi: fmt(v.hi, 2), n: v.n })
    : t("formula only · {n} of 3 sales over 1 M Cr", { n: v.n }), v.factor === null || v.factor === undefined), reset("value", v.since));
  const a = M.approach;     // 20.12.2026: the approach aid
  if (a) {
    rows.push(line(t("Approach · glide end"), a.glide_n
      ? t("~{h} km · learned from {n} glides", { h: fmt(a.glide_end_m / 1000, 1), n: a.glide_n })
      : t("default {h} km · no glide yet", { h: fmt(a.glide_default_m / 1000, 1) }), !a.glide_n));
    for (const s of a.sinks) {
      rows.push(line(t("Approach · sink after the glide") + " · " + (s.ship_name || s.ship) + " · " + t(G_BAND[s.band] || s.band),
        t("~{v} m/s · learned from {n} approaches", { v: fmt(s.sink, 0), n: s.n }), s.thin));
    }
    if (!a.sinks.length) rows.push(line(t("Approach · sink after the glide"),
      t("default {v} m/s · learned from your own landings", { v: fmt(a.sink_default, 0) }), true));
    rows.push(reset("approach", a.since));
  }
  return rows;
}

function ranks() {
  const rows = data.ranks.map(r => {
    const pct = r.progress === null || r.progress === undefined ? null : r.progress;
    const top = r.rank >= r.max;
    return el("div", { class: "st-rank" },
      el("span", { class: "c-dim", text: t(RANK_LABEL[r.key] || r.key) }),
      el("span", { class: top ? "c-amber" : "c-cyan", text: r.name + (top ? " ★" : ""),
        title: r.promoted ? t("promoted {d}", { d: new Date(r.promoted).toLocaleDateString() }) : "" }),
      meter(top ? 100 : pct || 0),
      el("span", { class: "num", text: top ? "" : pct === null ? "–" : pct + " %" }));
  });
  const rep = Object.entries(data.reputation || {});
  if (rep.length) rows.push(el("div", { class: "c-dim small", text: t("Reputation") + ": "
    + rep.map(([k, v]) => t(REP_LABEL[k] || k) + " " + fmt(v, 0) + " %").join(" · ") }));
  const lastUp = data.ranks.filter(r => r.promoted).sort((a, b) => (a.promoted < b.promoted ? 1 : -1))[0];
  if (lastUp) rows.push(el("div", { class: "c-dim small", text: t("Last promotion: {rank} {name} · {d}",
    { rank: t(RANK_LABEL[lastUp.key] || lastUp.key), name: lastUp.name, d: new Date(lastUp.promoted).toLocaleDateString() }) }));
  const F = data.fighters;            // J4 (5.6.0)
  if (F) rows.push(el("div", { class: "c-dim small", text: t("Fighters launched: {n} · flown by you {own} · last {d}",
    { n: fmt(F.launched, 0), own: fmt(F.flown, 0), d: F.last ? new Date(F.last).toLocaleDateString() : "?" }) }));
  return frame(t("RANKS"), "", rows, { cls: "st-ranks", appear: false });
}

// ---------------------------------------------------------------- ST1
// one value per day over the chosen period: a single line each (the label
// names it), hover a point for the day and the value
const SERIES = [["Exploration.Systems_Visited", N_("systems visited"), "n"], ["Exploration.Exploration_Profits", N_("exploration data sold"), "cr"],
  ["Exploration.Planets_Scanned_To_Level_3", N_("bodies scanned"), "n"], ["Exobiology.Organic_Data_Profits", N_("exobiology earned"), "cr"],
  ["Mining.Quantity_Mined", N_("tonnes mined"), "t"], ["Bank_Account.Current_Wealth", N_("wealth"), "cr"]];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ------------------------------------------------------------ RECORDS & ATLAS (ST2/ST6/ST8/ST9)
const RECORD = {
  star_biggest: [N_("Biggest star"), "R☉", 2], star_heaviest: [N_("Heaviest star"), "M☉", 2], star_hottest: [N_("Hottest star"), "K", 0],
  planet_biggest: [N_("Biggest planet (radius)"), "km", 0], planet_smallest: [N_("Smallest planet (radius)"), "km", 0],
  planet_heaviest: [N_("Heaviest planet"), "M⊕", 1], gravity_scanned: [N_("Highest gravity scanned"), "g", 2],
  gravity_landed: [N_("Highest gravity landed on"), "g", 2], planet_hottest: [N_("Hottest planet"), "K", 0],
  planet_coldest: [N_("Coldest planet"), "K", 0], spin_fastest: [N_("Fastest spin"), "s", 2],
  jump_longest: [N_("Longest jump"), "ly", 2], farthest_sol: [N_("Farthest from Sol"), "ly", 0], jumps_one_day: [N_("Most jumps in a day"), "", 0] };
const day = (ts) => ts ? new Date(ts * 1000).toLocaleDateString() : "–";
let showAllRegions = false;
function openSystem(id) {
  if (!id) return;
  const w = window.open(location.pathname + "?solo=tactical&system=" + id, "fis-detail", "popup,width=1280,height=860");
  if (w) w.focus();
}

function records() {
  const A = data.atlas;
  if (!A || !A.records.length) return null;
  const rows = A.records.map(r => {
    const [label, unit, dig] = RECORD[r.key] || [r.key, "", 0];
    const where = r.body || r.system || "";
    return el("tr", {},
      el("td", { class: "c-dim", text: t(label) }),
      el("td", { class: "num c-cyan", text: fmt(r.value, dig) + (unit ? " " + unit : "") }),
      el("td", {}, where ? el("button", { class: "linkish", text: where, title: r.id64 ? t("open the system") : "",
        onclick: () => openSystem(r.id64) }) : ""),
      el("td", { class: "small c-dim", text: day(r.ts) }));
  });
  return frame(t("PERSONAL RECORDS"), t("all time"), [el("table", { class: "mine-table st-records" }, ...rows),
    el("div", { class: "c-dim small", text: t("From your own scans, jumps and landings (with the EDDiscovery archive when it is on); each body counts once.") })],
  { cls: "st-card", appear: false });
}

function regions() {
  const R = data.atlas && data.atlas.regions;
  if (!R || !R.visited.length) return null;
  // user 24.11.: no long lists - the ten with most jumps, the rest on a click
  const shown = showAllRegions ? R.visited : R.visited.slice(0, 8);
  const rows = shown.map(r => el("tr", {},
    el("td", { text: r.name }), el("td", { class: "num", text: fmt(r.jumps, 0) }), el("td", { class: "num", text: fmt(r.systems, 0) }),
    el("td", { class: "num", text: r.bio ? fmt(r.bio, 0) : "–" }),
    el("td", { class: "small c-dim", text: day(r.first) + (r.last - r.first > 86400 ? " – " + day(r.last) : "") })));
  return frame(t("REGIONS"), t("{n} of {m} visited", { n: R.visited.length, m: R.total }), [
    meter(R.visited.length, R.total, "st-regions"),
    el("table", { class: "mine-table" }, el("tr", {}, ...[t("Region"), t("jumps"), t("systems"), t("bio codex"), t("visited")].map(h => el("th", { text: h }))), ...rows),
    R.visited.length > 8 ? el("button", { class: "linkish small", text: showAllRegions ? t("fewer") : t("show {n} more", { n: R.visited.length - 8 }),
      onclick: () => { showAllRegions = !showAllRegions; render(); } }) : null,
    R.unvisited && R.unvisited.length ? el("div", { class: "c-dim small", text: t("Not yet: {r}", { r: R.unvisited.join(", ") }) }) : null,
    el("div", { class: "c-dim small", text: t("Regions from the RegionMap; bio codex = biological codex entries there (the archive keeps no others).") }),
  ], { cls: "st-card", appear: false });
}

const WORLD = { "Earthlike body": N_("Earth-like worlds"), "Water world": N_("Water worlds"), "Ammonia world": N_("Ammonia worlds"),
  terraformable: N_("Terraformable planets") };
const STARG = { "brown dwarf": N_("brown dwarf"), "white dwarf": N_("white dwarf"), "neutron star": N_("neutron star"),
  "black hole": N_("black hole"), carbon: N_("carbon star"), exotic: N_("exotic") };
function starGroup(g) {
  if (g.endsWith(" giant")) return t("{c} giant", { c: g.slice(0, -6) });
  return STARG[g] ? t(STARG[g]) : g;
}
function starsWorlds() {
  const S = data.atlas && data.atlas.stars;
  if (!S || (!S.stars.length && !S.worlds.some(w => w.found))) return null;
  const max = Math.max(1, ...S.stars.map(s => s.n));
  const total = S.stars.reduce((a, s) => a + s.n, 0);
  return frame(t("STARS & WORLDS"), t("{n} arrival stars", { n: fmt(total, 0) }), [
    ...S.stars.map(s => hbar(starGroup(s.group), s.n, max, fmt(s.n, 0) + " · " + fmt(100 * s.n / total, 0) + " %")),
    el("table", { class: "mine-table" }, el("tr", {}, ...[t("World"), t("scanned"), t("first discovered")].map(h => el("th", { text: h }))),
      ...S.worlds.map(w => el("tr", {}, el("td", { text: t(WORLD[w.kind] || w.kind) }), el("td", { class: "num", text: fmt(w.found, 0) }),
        el("td", { class: "num" + (w.first ? " c-green" : " c-dim"), text: fmt(w.first, 0) })))),
    el("div", { class: "c-dim small", text: t("Arrival stars by class (the star you arrive at); first discovered = nobody had scanned it before you.") }),
  ], { cls: "st-card st-stars", appear: false });
}

function journey() {
  const J = data.atlas && data.atlas.journey;
  if (!J || !J.points.length) return null;
  const big = spark(J.points, "ly");
  big.classList.add("st-spark-wide");
  return frame(t("THE WAY THROUGH THE GALAXY"), t("{d} days of travel", { d: fmt(J.days, 0) }), [
    big,
    el("div", { class: "small" }, el("span", { class: "c-cyan", text: t("now {n} ly from Sol", { n: fmt(J.now, 0) }) }),
      el("span", { class: "c-dim", text: " · " + t("farthest {n} ly", { n: fmt(J.max, 0) }) + " · " + t("{n} ly jumped", { n: fmt(J.ly, 0) }) })),
    el("div", { class: "c-dim small", text: t("Distance to Sol at the last jump of each day you travelled; hover a point for the day.") }),
  ], { cls: "st-card", appear: false });
}

// ST3: travel per day / week / month, like EDDiscovery's grid
const TSPAN = [["day", N_("days")], ["week", N_("weeks")], ["month", N_("months")]];
let tspan = localStorage.getItem("fis.stat.tspan") || "week";
function travel() {
  const T = data.career && data.career.travel;
  if (!T) return null;
  const cells = T[tspan] || [];
  const label = (s) => tspan === "month" ? new Date(s * 1000).toLocaleDateString(undefined, { month: "short", year: "2-digit", timeZone: "UTC" })
    : new Date(s * 1000).toLocaleDateString(undefined, { day: "2-digit", month: "2-digit", timeZone: "UTC" });
  const max = Math.max(1, ...cells.map(c => c.ly));
  const D = T.since_dock;
  return frame(t("TRAVEL"), "", [
    el("div", { class: "kc-tabs st-tspan" }, ...TSPAN.map(([k, l]) => el("button", { class: tspan === k ? "on" : "", text: t(l),
      onclick: () => { tspan = k; localStorage.setItem("fis.stat.tspan", k); render(); } }))),
    el("table", { class: "mine-table st-travel" }, el("tr", {}, ...["", t("jumps"), "ly", t("new systems"), t("bodies scanned")].map(h => el("th", { text: h }))),
      ...cells.slice().reverse().map(c => el("tr", { class: c.jumps || c.scans ? "" : "c-dim" },
        el("td", { class: "small", text: label(c.start) }),
        el("td", { class: "num", text: fmt(c.jumps, 0) }),
        el("td", {}, el("div", { class: "st-tbar" }, el("i", { style: { width: (100 * c.ly / max).toFixed(1) + "%" } }), el("span", { text: fmt(c.ly, 0) }))),
        el("td", { class: "num", text: fmt(c.new, 0) }), el("td", { class: "num", text: fmt(c.scans, 0) })))),
    el("div", { class: "small c-dim", text: t("Since docking {d}: {j} jumps, {ly} ly, {n} new systems, {s} bodies scanned",
      { d: D.since ? new Date(D.since * 1000).toLocaleString() : "–", j: fmt(D.jumps, 0), ly: fmt(D.ly, 0), n: fmt(D.new, 0), s: fmt(D.scans, 0) }) }),
  ], { cls: "st-card", appear: false });
}

// ST4: ships compared - travel per ship (money per ship is in GAIN / LOSS)
let showAllShips = false;
function shipsFlown() {
  const S = data.career && data.career.ships;
  if (!S || !S.length) return null;
  const list = showAllShips ? S : S.slice(0, 8);
  return frame(t("SHIPS COMPARED"), t("{n} ships", { n: S.length }), [
    el("table", { class: "mine-table" }, el("tr", {}, ...[t("Ship"), "ly", t("jumps"), t("systems"), t("bodies scanned"), "h", t("lost")].map(h => el("th", { text: h }))),
      ...list.map(s => el("tr", {}, el("td", { title: s.type, text: s.name || s.type }), el("td", { class: "num", text: fmt(s.ly, 0) }),
        el("td", { class: "num", text: fmt(s.jumps, 0) }), el("td", { class: "num", text: fmt(s.systems, 0) }),
        el("td", { class: "num", text: fmt(s.scans, 0) }), el("td", { class: "num", text: fmt(s.hours, 1) }),
        el("td", { class: "num" + (s.lost ? " c-amber" : " c-dim"), text: fmt(s.lost, 0) })))),
    S.length > 8 ? el("button", { class: "linkish small", text: showAllShips ? t("fewer") : t("show {n} more", { n: S.length - 8 }),
      onclick: () => { showAllShips = !showAllShips; render(); } }) : null,
    el("div", { class: "c-dim small", text: t("Per ship from its Loadout on: h = time with the ship as your active one (pauses over 30 min left out), lost = deaths in it. What each ship earned and cost is in GAIN / LOSS.") }),
  ], { cls: "st-card", appear: false });
}

// ST5: the bio catalogue - what you analysed, per genus
let showAllGenera = false;
function bioCatalogue() {
  const B = data.career && data.career.bio;
  if (!B || !B.length) return null;
  const list = showAllGenera ? B : B.slice(0, 8);
  const nSp = B.reduce((a, g) => a + g.species.length, 0);
  return frame(t("BIO CATALOGUE"), t("{g} genera · {s} species", { g: B.length, s: nSp }), [
    ...list.map(g => el("div", { class: "st-bio" },
      el("div", {}, el("b", { class: "c-cyan", text: g.genus }), el("span", { class: "c-dim small", text: "  " + t("{s} species · analysed {n}×", { s: g.species.length, n: g.analysed }) })),
      el("div", { class: "small" }, ...g.species.map((s, i) => el("span", { title: (s.variants.length ? t("variants: {v}", { v: s.variants.join(", ") }) + "\n" : "")
        + t("first analysed {d}", { d: day(s.first) }), text: (i ? " · " : "") + s.species.replace(g.genus + " ", "")
        + (s.value ? " " + fmt(s.value / 1e6, 1) + " M" : "") }))))),
    B.length > 8 ? el("button", { class: "linkish small", text: showAllGenera ? t("fewer") : t("show {n} more", { n: B.length - 8 }),
      onclick: () => { showAllGenera = !showAllGenera; render(); } }) : null,
    el("div", { class: "c-dim small", text: t("Species you analysed (all three samples); value = your own sale price, where you sold it. Hover a species for its colour variants and the day you first analysed it.") }),
  ], { cls: "st-card", appear: false });
}

// BZ3 (5.2.0): where the most life was - per planet and per system, with the
// value of what you analysed at your own sale price (★ your first footfall, ×5)
let bioTopBy = "planets";
function bioTop() {
  const T = data.biotop;
  if (!T || (!T.planets.length && !T.systems.length)) return null;
  const val = (x) => x.value ? fmt(x.value / 1e6, 1) + " M Cr" + (x.unknown ? " +?" : "") : (x.analysed ? "?" : "–");
  const tab = (k, label) => el("button", { class: bioTopBy === k ? "on" : "", text: label, onclick: () => { bioTopBy = k; render(); } });
  const rows = bioTopBy === "planets"
    ? T.planets.map((p) => el("tr", {},
      el("td", { class: "num c-green", text: (p.at_least ? "≥" : "") + p.signals }),
      el("td", {}, el("span", { text: (p.first_footfall ? "★ " : "") + p.body }),
        p.species.length ? el("div", { class: "c-dim small", text: p.species.join(", ") }) : null),
      el("td", { class: "num", text: p.analysed + "/" + p.signals }), el("td", { class: "num", text: val(p) })))
    : T.systems.map((s) => el("tr", {},
      el("td", { class: "num c-green", text: String(s.signals) }),
      el("td", { text: (s.first_footfall ? "★ " : "") + s.system }),
      el("td", { class: "num", text: t("{n} planets", { n: s.planets }) }), el("td", { class: "num", text: val(s) })));
  return frame(t("MOST BIO SIGNALS"), t("{p} planets · {s} systems with life", { p: T.planets_total, s: T.systems_total }), [
    el("div", { class: "kc-tabs" }, tab("planets", t("per planet")), tab("systems", t("per system"))),
    el("table", { class: "mine-table st-records" },
      el("tr", {}, el("th", { text: t("signals") }), el("th", { text: bioTopBy === "planets" ? t("planet") : t("system") }),
        el("th", { text: bioTopBy === "planets" ? t("analysed") : t("planets") }), el("th", { text: t("value") })),
      ...rows),
    el("div", { class: "c-dim small", text: t("Biological signals from your scans, all time. Value: what you analysed there at your own sale price; ★ = your first footfall (×5); ? = a species you never sold; ≥ = no signal scan in the journal, at least what you analysed.") }),
  ], { cls: "st-card", appear: false });
}

function spark(pts, kind) {
  const W = 220, H = 44, P = 6;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const X = (x) => P + (x1 > x0 ? (x - x0) / (x1 - x0) : 0.5) * (W - 2 * P);
  const Y = (y) => H - P - (y1 > y0 ? (y - y0) / (y1 - y0) : 0.5) * (H - 2 * P);
  const line = pts.map(p => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" ");
  const dots = pts.map(p => '<circle class="sp-hit" cx="' + X(p[0]).toFixed(1) + '" cy="' + Y(p[1]).toFixed(1) + '" r="7"><title>'
    + esc(new Date(p[0] * 1000).toLocaleDateString() + ": " + value(p[1], kind)) + "</title></circle>").join("");
  const last = pts[pts.length - 1];
  const box = el("span", { class: "st-spark" });
  box.innerHTML = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(t("trend")) + '"><polyline points="' + line
    + '" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
    + '<circle cx="' + X(last[0]).toFixed(1) + '" cy="' + Y(last[1]).toFixed(1) + '" r="4" fill="currentColor"/>' + dots + "</svg>";
  return box;
}

function overTime() {
  const S = data.series || {};
  const rows = SERIES.filter(([k]) => S[k]).map(([k, label, kind]) => {
    const pts = S[k];
    return el("div", { class: "st-trend" }, el("span", { class: "c-dim", text: t(label) }), spark(pts, kind),
      el("span", { class: "num c-green small", text: (pts[pts.length - 1][1] - pts[0][1] >= 0 ? "+" : "") + value(pts[pts.length - 1][1] - pts[0][1], kind) }));
  });
  if (!rows.length) return null;
  rows.push(el("div", { class: "c-dim small", text: t("The game's numbers at the last login of each day; hover a point for the day.") }));
  return frame(t("OVER TIME"), "", rows, { cls: "st-card", appear: false });
}

// first discoveries per month: bodies you scanned first, as a share of all you scanned
function firstFinds() {
  const F = data.first_discoveries || [];
  if (!F.length) return null;
  const max = Math.max(1, ...F.map(f => f.first));
  const rows = F.map(f => el("div", { class: "st-row st-month", title: t("{f} of {n} bodies you scanned were undiscovered", { f: f.first, n: f.scanned }) },
    el("span", { class: "c-dim", text: f.month }),
    meter(f.first, max),
    el("span", { class: "num", text: fmt(f.first, 0) + " · " + fmt(f.pct, 1) + " %" })));
  rows.push(el("div", { class: "c-dim small", text: t("Your own scans (no nav beacon), each body once; only the active commander. Yours for good once sold.") }));
  return frame(t("FIRST DISCOVERIES PER MONTH"), "", rows, { cls: "st-card", appear: false });
}

function surfaceMaps() {
  const D = data.dss;
  if (!D) return null;
  const mm = (s) => s === null || s === undefined ? "–" : Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") + " min";
  const rows = [
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("surface maps") }), el("span", { class: "num", text: fmt(D.maps, 0) })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("efficient") }),
      el("span", { class: "num", text: D.efficient_pct === null ? "–" : fmt(D.efficient_pct, 1) + " % (" + fmt(D.efficient, 0) + "/" + fmt(D.rated, 0) + ")" })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("probes per map (median)") }), el("span", { class: "num", text: D.probes_median === null ? "–" : fmt(D.probes_median, 0) })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("time per map") }),
      el("span", { class: "num", text: "~" + mm(D.gap_median_s) + " (" + mm(D.gap_q1_s) + " – " + mm(D.gap_q3_s) + ", n " + fmt(D.gap_n, 0) + ")" })),
    el("div", { class: "c-dim small", text: t("Time per map: between two maps in one system less than 15 minutes apart - flying there and mapping; median with the middle half.") }),
  ];
  return frame(t("SURFACE MAPS"), "", rows, { cls: "st-card", appear: false });
}

// BQ1: how often a landable planet carried life, by atmosphere, planet class and
// main star - with the 95 % interval - and the bio model's own check (V0)
function bioRates() {
  const B = data.bio_rates;
  if (!B || !B.planets) return null;
  const rows = [];
  const sect = (title, list) => {
    if (!list.length) return;
    const box = el("div", { class: "st-rate-sect" }, el("div", { class: "c-cyan small st-learn-h", text: title }));
    groups.append(box);
    for (const g of list) box.append(el("div", { class: "st-row st-month st-rate", title: t("{b} of {n} landable planets with biological signals; 95 % interval {lo}–{hi} %", { b: g.bio, n: g.n, lo: fmt(g.lo, 1), hi: fmt(g.hi, 1) }) },
      el("span", { class: "c-dim", text: g.key === "none" ? t("no atmosphere") : g.key }),
      meter(g.pct),
      el("span", { class: "num", text: fmt(g.pct, 0) + " % · n " + fmt(g.n, 0) })));
  };
  const groups = el("div", { class: "st-rate-groups" });
  rows.push(groups);
  sect(t("by atmosphere"), B.atmo);
  sect(t("by planet class"), B.pclass);
  sect(t("by the system's main star"), B.star);
  if (B.v0 && B.v0.bodies) rows.push(el("div", { class: "small", text: t("Bio model check (leave one out, {n} sampled bodies): real genera among the top 3 predicted {r} %, the first one right {f} %",
    { n: B.v0.bodies, r: fmt(100 * B.v0.recall_top3, 0), f: fmt(100 * B.v0.top1_right, 0) }) }));
  rows.push(el("div", { class: "c-dim small", text: t("Every landable planet scanned on this PC; groups from {m} planets on. A rate, not a promise: hover for the interval.", { m: B.min_n }) }));
  if (B.from_archive) rows.push(el("div", { class: "c-dim small", text: t("{n} of them from the EDDiscovery archive (scans since Odyssey the plugin database does not have).", { n: fmt(B.from_archive, 0) }) }));
  return frame(t("BIO RATES"), t("{b} of {n} with life", { b: fmt(B.with_bio, 0), n: fmt(B.planets, 0) }), rows, { cls: "st-card", appear: false });
}

// RT1: systems and gathered value per hour, per game session
function perSession() {
  const P = data.sessions;
  if (!P || !P.sessions.length) return null;
  const rows = [el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("median of {n} sessions of 30 min or more", { n: P.n }) }),
    el("span", { class: "num", text: (P.jumps_h === null ? "–" : fmt(P.jumps_h, 1)) + " " + t("systems/h") }),
    el("span", { class: "num c-green", text: P.valued && P.value_h !== null ? "~" + value(P.value_h, "cr") + "/h" : "" }))];
  for (const s of P.sessions) rows.push(el("div", { class: "st-row",
    title: t("{m} min · {j} jumps · {b} bodies · exploration ~{e} · bio {o}", { m: s.minutes, j: s.jumps, b: s.bodies, e: value(s.explo, "cr"), o: value(s.bio, "cr") }) },
    el("span", { class: "c-dim", text: new Date(s.start * 1000).toLocaleDateString() + " · " + s.minutes + " min" }),
    el("span", { class: "num", text: fmt(s.jumps_h, 1) + " " + t("systems/h") }),
    el("span", { class: "num small", text: !P.valued ? "" : s.value_h === null ? "–" : "~" + value(s.value_h, "cr") + "/h" })));
  rows.push(el("div", { class: "c-dim small", text: t("Value gathered, not sold: the formula's estimate of every body you scanned or mapped, first discoveries or not, plus your own prices of the species analysed - hence ~. The value median takes only sessions with scans in the journals ({n} of them; the EDD archive keeps hardly any scans before 2023). A pause of 30 min or a login starts a new session.", { n: P.n_value === undefined ? P.n : P.n_value }) }));
  return frame(t("PER SESSION"), "", rows, { cls: "st-card", appear: false });
}

// ST7 (5.1.0): when you play - active minutes per weekday and hour, local time
const dur = (s) => s === null || s === undefined ? "–" : s >= 3600 ? fmt(s / 3600, 1) + " h" : fmt(s / 60, 0) + " min";
function weekday(d, form) { return new Date(2024, 0, 1 + d).toLocaleDateString(lang() === "de" ? "de-DE" : "en-GB", { weekday: form || "short" }); }
function playPatterns() {
  const P = data.career && data.career.patterns;
  if (!P || !P.max) return null;
  const cells = [el("span")];
  for (let h = 0; h < 24; h++) cells.push(el("b", { text: h % 6 ? "" : String(h) }));
  P.grid.forEach((row, d) => {
    cells.push(el("span", { class: "c-dim", text: weekday(d) }));
    row.forEach((m, h) => cells.push(el("i", { style: { opacity: m ? (0.15 + 0.85 * m / P.max).toFixed(2) : "0.04" },
      title: weekday(d, "long") + " " + h + ":00 · " + t("{m} min played", { m: m }) })));
  });
  const rows = [el("div", { class: "st-heat" }, ...cells),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("most often") }),
      el("span", { class: "num", text: (P.busy_day === null ? "–" : weekday(P.busy_day, "long")) + " · " + (P.busy_hour === null ? "–" : P.busy_hour + ":00") })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("{n} sessions · median", { n: P.sessions }) }), el("span", { class: "num", text: dur(P.median_s) })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("longest session") }), el("span", { class: "num", text: dur(P.longest_s) })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("typical pause between sessions") }), el("span", { class: "num", text: dur(P.pause_s) })),
    el("div", { class: "c-dim small", text: t("From the journals, all time, in this computer's local time: time between events less than 30 min apart counts as play; a longer silence ends a session.") })];
  return frame(t("PLAY PATTERNS"), t("{h} h active", { h: fmt(P.hours, 0) }), rows, { cls: "st-card", appear: false });
}

// ST11 (5.1.0): the engineers - crafts, blueprints with the highest grade, materials used
function engineering() {
  const E = data.craft && data.craft.engineering;
  if (!E || !E.crafts) return null;
  const rows = [];
  for (const g of E.engineers) {
    rows.push(el("div", { class: "st-row" }, el("span", { class: "c-cyan", text: g.engineer }),
      el("span", { class: "num", text: t("{n} crafts", { n: g.crafts }) }),
      el("span", { class: "num small c-dim", text: g.last ? new Date(g.last).toLocaleDateString() : "" })));
    rows.push(el("div", { class: "small c-dim st-sub", text: g.blueprints.map(b => b.name + " G" + b.grade).join(" · ") }));
  }
  if (E.top_used.length) rows.push(el("div", { class: "c-cyan small st-learn-h", text: t("Materials it took ({n})", { n: E.materials_used }) }),
    el("div", { class: "small", text: E.top_used.map(u => u.name + " ×" + u.n).join(" · ") }));
  if (E.last.length) {
    rows.push(el("div", { class: "c-cyan small st-learn-h", text: t("Last crafts") }));
    for (const c of E.last) rows.push(el("div", { class: "st-row small" }, el("span", { class: "c-dim", text: new Date(c.ts).toLocaleDateString() }),
      el("span", { text: c.blueprint + " G" + c.level + (c.effect ? " + " + c.effect : "") }), el("span", { class: "c-dim", text: c.engineer })));
  }
  return frame(t("ENGINEERING"), t("{n} crafts", { n: E.crafts }), rows, { cls: "st-card", appear: false });
}

// ST10 (5.1.0): the materials - collected where and when, and what went out again
const MSRC = { srv: N_("in the SRV"), mining: N_("mining"), raw: N_("raw"), manufactured: N_("manufactured"), encoded: N_("encoded") };
const MOUT = { engineering: N_("engineering"), synthesis: N_("synthesis"), trade: N_("trade"), broker: N_("broker"), discarded: N_("discarded") };
function materialsFlow() {
  const M = data.craft && data.craft.materials;
  if (!M || !M.collected) return null;
  const rows = [el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("collected · used") }),
    el("span", { class: "num", text: fmt(M.collected, 0) + " · " + fmt(M.used, 0) })),
    el("div", { class: "st-row" }, el("span", { class: "c-dim", text: t("last 30 days per hour played") }),
      el("span", { class: "num c-green", text: M.per_hour === null ? "–" : fmt(M.per_hour, 1) + " " + t("per h") + " (" + t("{n} in {h} h", { n: M.recent, h: fmt(M.recent_hours, 0) }) + ")" })),
    el("div", { class: "st-row st-mats c-cyan small" }, el("span", { text: t("material") }), el("span", { class: "num", text: t("got") }),
      el("span", { class: "num", text: t("used") }), el("span", { class: "num", text: t("last") }))];
  for (const m of M.rows) rows.push(el("div", { class: "st-row st-mats", title: t("mostly {s}", { s: t(MSRC[m.from] || m.from || "?") })
      + (Object.keys(m.out).length ? " · " + Object.entries(m.out).map(([k, n]) => t(MOUT[k] || k) + " " + n).join(", ") : "") },
    el("span", { text: m.name }), el("span", { class: "num", text: fmt(m.got, 0) }),
    el("span", { class: "num c-dim", text: m.used ? fmt(m.used, 0) : "" }),
    el("span", { class: "num small c-dim", text: m.last ? new Date(m.last).toLocaleDateString() : "" })));
  rows.push(el("div", { class: "c-dim small", text: t("From the journals: what you collected and what went out again (engineering, synthesis, trades, brokers, discarded). Hover a row for where it came from. The stock itself is under SHIP › MATERIALS.") }));
  return frame(t("MATERIALS FLOW"), t("{n} kinds", { n: M.kinds }), rows, { cls: "st-card", appear: false });
}

// ST14 (5.1.0, user 25.11.): the trip report - a span you pick, on one printable page
let tripFrom = null, tripTo = null, tripData = null, tripBusy = false;
// PoC A5: trips from sale to sale, offered as one-click spans
let tripSpans = null;
async function loadSpans() {
  tripSpans = [];
  try {
    const r = await getJSON("/api/trip/spans");
    tripSpans = (r && r.spans) || [];
    if (archivePending(r)) archiveRetry("trip-spans", () => { tripSpans = null; if (root && root.isConnected && sub === "trip") render(); });
  } catch (e) { tripSpans = []; }
  if (root && root.isConnected && sub === "trip") render();
}
function spanRow() {
  if (tripSpans === null) { loadSpans(); return null; }
  if (!tripSpans.length) return null;
  const day = (ts) => new Date(ts * 1000).toLocaleDateString();
  return el("div", { class: "gal-row trip-spans" }, el("span", { class: "c-dim", text: t("Trips from sale to sale:") }),
    ...tripSpans.slice(0, 6).map(S => el("button", { class: "linkish" + (S.from === tripFrom && S.to === tripTo ? " c-cyan" : ""),
      text: t("{a} – {b} · {cr}", { a: day(S.start), b: day(S.end), cr: value(S.paid, "cr") }),
      title: t("{d} days, the sale at the end paid {cr}", { d: fmt(S.days, 1), cr: value(S.paid, "cr") }),
      onclick: () => { tripFrom = S.from; tripTo = S.to; tripData = null; loadTrip(); render(); } })));
}
const isoDay = (d) => d.toISOString().slice(0, 10);

async function loadTrip() {
  if (tripBusy) return;
  tripBusy = true;
  try { tripData = await getJSON("/api/trip?from=" + tripFrom + "&to=" + tripTo); } catch (e) { tripData = { error: e.message }; }
  tripBusy = false;
  if (root && root.isConnected && sub === "trip") render();
}

function tripMap(route) {
  if (!route || route.length < 2) return el("div", { class: "c-dim small", text: t("Too few jumps for a map.") });
  const xs = route.map(p => p[0]), zs = route.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), z0 = Math.min(...zs), z1 = Math.max(...zs);
  const W = 520, H = 240, pad = 12, k = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1), (H - 2 * pad) / Math.max(z1 - z0, 1));
  const px = (p) => [pad + (p[0] - x0) * k, H - pad - (p[1] - z0) * k];          // galactic north (+z) up
  const pts = route.map(p => px(p).map(v => v.toFixed(1)).join(",")).join(" ");
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 " + W + " " + H);
  svg.setAttribute("class", "trip-map");
  const line = document.createElementNS(ns, "polyline");
  line.setAttribute("points", pts);
  svg.append(line);
  [[route[0], "start"], [route[route.length - 1], "end"]].forEach(([p, cls]) => {
    const c = document.createElementNS(ns, "circle"), q = px(p);
    c.setAttribute("cx", q[0].toFixed(1)); c.setAttribute("cy", q[1].toFixed(1)); c.setAttribute("r", "4"); c.setAttribute("class", cls);
    svg.append(c);
  });
  return svg;
}

function tripReport() {
  if (!tripFrom) { const now = new Date(); tripTo = isoDay(now); tripFrom = isoDay(new Date(now.getTime() - 14 * 86400000)); }
  if (!tripData && !tripBusy) loadTrip();
  const inp = (val, set) => el("input", { type: "date", class: "lay-pick", value: val, onchange: (e) => { set(e.target.value); tripData = null; loadTrip(); } });
  const head = el("div", { class: "gal-row trip-head" }, el("span", { class: "c-dim", text: t("from") }), inp(tripFrom, v => { tripFrom = v; }),
    el("span", { class: "c-dim", text: t("to") }), inp(tripTo, v => { tripTo = v; }),
    el("button", { class: "linkish", text: "⎙ " + t("print"), onclick: () => window.print() }));
  const D = tripData;
  if (archivePending(D)) {          // F2: asked again once the journals are read
    archiveRetry("trip", () => { if (archivePending(tripData)) tripData = null; if (root && root.isConnected && sub === "trip") render(); });
    return frame(t("TRIP REPORT"), "", [head, journalsWait("")], { cls: "st-card trip-report", appear: false });
  }
  if (!D) return frame(t("TRIP REPORT"), "", [head, el("div", { class: "c-dim", text: t("counting ...") })], { cls: "st-card trip-report", appear: false });
  if (D.error) return frame(t("TRIP REPORT"), "", [head, el("div", { class: "c-amber", text: t("Pick a span of up to ten years, the end after the start.") })], { cls: "st-card trip-report", appear: false });
  const W = D.way, F = D.finds, M = D.money;
  const r = (label, v, cls) => el("div", { class: "st-row" }, el("span", { class: "c-dim", text: label }), el("span", { class: "num " + (cls || ""), text: v }));
  const col = (title, rows) => el("div", { class: "trip-col" }, el("div", { class: "c-cyan small st-learn-h", text: title }), ...rows);
  const day = (ts) => ts ? new Date(ts * 1000).toLocaleDateString() : "–";
  const body = !D.events ? [el("div", { class: "c-dim", text: t("Nothing in the journals for this span.") })] : [
    el("div", { class: "trip-title", text: t("Expedition {a} – {b}", { a: day(D.start), b: day(D.end - 86400) }) }),
    el("div", { class: "trip-cols" },
      col(t("THE WAY"), [r(t("jumps"), fmt(W.jumps, 0)), r(t("light years"), fmt(W.ly, 0) + " ly"), r(t("systems"), fmt(W.systems, 0)),
        r(t("new to you"), fmt(W.new_systems, 0), "c-green"),
        r(t("farthest from Sol"), fmt(W.farthest.ly, 0) + " ly"), r(t("longest jump"), fmt(W.longest.ly, 1) + " ly"),
        r(t("played"), fmt(D.hours, 0) + " h")]),
      col(t("THE FINDS"), [r(t("bodies scanned"), fmt(F.bodies, 0)), r(t("first discovered"), fmt(F.first_discovered, 0), "c-green"),
        r(t("mapped"), fmt(F.maps, 0)), r(t("first mapped"), fmt(F.first_maps, 0), "c-green"),
        r(t("organisms analysed"), fmt(F.analysed, 0)), r(t("species"), fmt(F.species, 0))]),
      col(t("THE MONEY"), [r(t("Income"), value(M.income, "cr"), "c-green"), r(t("Running costs"), value(M.costs, "cr"), "c-amber"),
        r(t("Net"), value(M.net, "cr"), M.net >= 0 ? "c-green" : "c-red")])),
    W.regions.length ? el("div", { class: "small", text: t("Regions: {r}", { r: W.regions.join(" · ") }) }) : null,
    W.farthest.system ? el("div", { class: "small c-dim", text: t("Farthest: {f} · longest jump to {j}", { f: W.farthest.system, j: W.longest.system || "–" }) }) : null,
    tripMap(W.route),
    el("div", { class: "c-dim small", text: t("From the journals: the way from your jumps, the finds from your scans, the money as GAIN / LOSS books it (sales, not data still unsold). The map looks down on the galaxy, north (towards the core) up; green the start, amber the end.") }),
  ];
  return frame(t("TRIP REPORT"), day(D.first) + " – " + day(D.last), [spanRow(), head, ...body.filter(Boolean)], { cls: "st-card trip-report", appear: false });
}

// own-4 (17.11.): how long each system took and on what, against the route's
// first estimate after the FSS (kept by the plugin since 5.0)
const hm = (min) => min === null || min === undefined ? "–" : Math.floor(min / 60) + ":" + String(Math.round(min % 60)).padStart(2, "0");

function timePerSystem() {
  const T = data.systime;
  if (!T || !T.systems.length) return null;
  const rows = [el("div", { class: "st-row" },
    el("span", { class: "c-dim", text: t("median per system") }),
    el("span", { class: "num", text: hm(T.median_min) + " h" }),
    el("span", { class: "num " + (T.ratio === null ? "c-dim" : "c-green"), text: T.ratio === null ? "" : "×" + fmt(T.ratio, 2) })),
    el("div", { class: "c-dim small", text: T.ratio === null ? t("No estimate kept yet - from 5.0 on the plugin keeps the route's first estimate once your FSS is complete.")
      : t("You take {r} × the route's estimate (median of {n} systems).", { r: fmt(T.ratio, 2), n: T.ratio_n }) }),
    el("div", { class: "st-row st-systime c-cyan small" }, el("span", { text: t("system") }), el("span", { class: "num", text: t("time") }),
      el("span", { class: "num", text: t("estimate") }), el("span", { class: "num", text: "×" }))];
  for (const s of T.systems.slice(0, 15)) {
    const work = [s.maps ? t("{n} maps", { n: s.maps }) : "", s.bio ? t("{n} species", { n: s.bio }) : "",
      s.landings ? t("{n} landings", { n: s.landings }) : ""].filter(Boolean).join(" · ") || t("scans only");
    rows.push(el("div", { class: "st-row st-systime", title: t("{v} visits · {b} bodies scanned · FSS {h}×", { v: s.visits, b: s.scans, h: s.honk }) },
      el("span", {}, el("div", { text: new Date(s.first * 1000).toLocaleDateString() + " · " + s.name }), el("div", { class: "c-dim small", text: work })),
      el("span", { class: "num", text: hm(s.survey_min ?? s.minutes) }),
      el("span", { class: "num c-dim", text: s.estimate === null ? "–" : "~" + hm(s.estimate) }),
      el("span", { class: "num " + (s.ratio === null ? "c-dim" : s.ratio > 1.5 ? "c-amber" : "c-green"), text: s.ratio === null ? "" : fmt(s.ratio, 1) })));
  }
  rows.push(el("div", { class: "c-dim small", text: t("Time in a system from the arrival to the next jump; a pause of 30 min, docked and mining time do not count. Systems you only passed through are left out. Active commander.") }));
  return frame(t("TIME PER SYSTEM"), t("{n} systems · {h} h", { n: T.n, h: fmt(T.hours, 0) }), rows, { cls: "st-card", appear: false });
}

function card([key, title, fields]) {
  const rows = [];
  for (const [sec, f, label, kind] of fields) {
    const src = sec === "derived" ? data.derived || {} : (data.sections[sec] || {});
    if (src[f] === undefined) continue;
    const d = sec === "derived" ? null : ((data.delta[sec] || {})[f]);
    // the first figure of a card is its lead (a theme may show it large)
    rows.push(el("div", { class: rows.length ? "st-row" : "st-row st-lead" },
      el("span", { class: "c-dim", text: t(label) }),
      el("span", { class: "num", text: value(src[f], kind) }),
      el("span", { class: "num c-green small", text: d ? (d > 0 ? "+" : "") + value(d, kind) : "" })));
  }
  if (!rows.length) return null;
  return frame(t(title), "", rows, { cls: "st-card st-" + key.toLowerCase(), appear: false });
}
