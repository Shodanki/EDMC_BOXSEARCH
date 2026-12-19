// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// STATISTICS › CMDR STATUS (5.3.0): the commander's own crime record after
// game 4.5 "Law & Disorder" - the legal state now, the Statistics event's
// Crime and Smuggling figures over the period, the crimes and payments in
// the journals, and a short note on what 4.5 changed. Mostly zeros for a
// law-abiding commander: zeros are dimmed, nothing is drawn as an alarm.
// The data is /api/statistics `crime` (fis/stats.py crime_status / crime_live).

import { el, frame, fmt } from "../ui.js";
import { t, N_, locale } from "../i18n.js";

const SOURCE = "https://www.elitedangerous.com/news/updates/4-5-0-0";
// Status.json LegalState in words; an unknown value is shown as it is
const LEGAL = { Clean: N_("Clean"), IllegalCargo: N_("illegal cargo aboard"), Speeding: N_("speeding"),
  Wanted: N_("wanted"), Hostile: N_("hostile"), PassengerWanted: N_("wanted passenger aboard"),
  Warrant: N_("warrant (wanted elsewhere)"), Allied: N_("allied"), Thargoid: N_("Thargoid") };
// [label, [[Statistics key, kind], ...]] - kinds: n number · cr credits · t tonnes
const CRIME_ROWS = [
  [N_("fines"), [["Fines", "n"], ["Total_Fines", "cr"]]],
  [N_("bounties on you"), [["Bounties_Received", "n"], ["Total_Bounties", "cr"]]],
  [N_("highest bounty on you"), [["Highest_Bounty", "cr"]]],
  [N_("Powerplay fines"), [["PP2_Fines", "n"], ["PP2_Total_Fines", "cr"]]],
  [N_("Powerplay bounties on you"), [["PP2_Bounties_Received", "n"], ["PP2_Total_Bounties", "cr"]]],
  [N_("highest Powerplay bounty on you"), [["PP2_Highest_Bounty", "cr"]]],
  [N_("Pilots' Federation bounties on you"), [["pfb_received", "n"], ["pfb_total", "cr"]]],
  [N_("highest Pilots' Federation bounty on you"), [["pfb_highest", "cr"]]],
  [N_("unconfirmed bounties escaped"), [["Total_Cleared_Unclaimed_Bounties", "n"]]],
  [N_("unconfirmed crimes escaped"), [["Total_Cleared_Unclaimed_Crimes", "n"]]],
  [N_("paid when scanned"), [["Payoff_shipscan_Count", "n"], ["Payoff_shipscan_Total", "cr"]]],
  [N_("paid at an Administrative Contact"), [["Payoff_contact_Count", "n"], ["Payoff_contact_Total", "cr"]]],
  [N_("paid to a Record Cleaner"), [["Payoff_underworld_Count", "n"], ["Payoff_underworld_Total", "cr"]]],
  [N_("cargo demands"), [["Piracy_Demands_Total", "n"]]],
  [N_("of them honoured"), [["Piracy_Demands_Trustworthy", "n"]]],
];
const FOOT_ROWS = [
  [N_("murders"), "Total_Murders"], [N_("citizens murdered"), "Citizens_Murdered"],
  [N_("Omnipol murdered"), "Omnipol_Murdered"], [N_("guards murdered"), "Guards_Murdered"],
  [N_("data stolen"), "Data_Stolen"], [N_("goods stolen"), "Goods_Stolen"], [N_("samples stolen"), "Sample_Stolen"],
  [N_("thefts in all"), "Total_Stolen"], [N_("turrets destroyed"), "Turrets_Destroyed"],
  [N_("turrets overloaded"), "Turrets_Overloaded"], [N_("turrets in all"), "Turrets_Total"],
  [N_("malware uploaded"), "Malware_Uploaded"], [N_("settlements shut down"), "Settlements_State_Shutdown"],
  [N_("production sabotaged"), "Production_Sabotage"], [N_("production stolen"), "Production_Theft"],
  [N_("profiles cloned"), "Profiles_Cloned"], [N_("thefts that changed a settlement"), "Value_Stolen_StateChange"],
];
const SMUGGLING_ROWS = [
  [N_("black markets traded with"), [["Black_Markets_Traded_With", "n"]]],
  [N_("stolen goods sold"), [["stolenGoods_Qty", "t"], ["stolenGoods_Profits", "cr"]]],
  [N_("stolen goods: best sale"), [["stolenGoods_Highest_Single_Transaction", "cr"]]],
  [N_("stolen goods: best profit per tonne"), [["stolenGoods_Highest_ProfitPerItem", "cr"]]],
  [N_("stolen goods: average profit"), [["stolenGoods_Average_Profit", "cr"]]],
  [N_("illegal goods sold"), [["illegalGoods_Qty", "t"], ["illegalGoods_Profits", "cr"]]],
  [N_("illegal goods: best sale"), [["illegalGoods_Highest_Single_Transaction", "cr"]]],
  [N_("illegal goods: best profit per tonne"), [["illegalGoods_Highest_ProfitPerItem", "cr"]]],
  [N_("illegal goods: average profit"), [["illegalGoods_Average_Profit", "cr"]]],
  // the older fields, while the game still writes them
  [N_("black market profits"), [["Black_Markets_Profits", "cr"]]],
  [N_("goods smuggled"), [["Resources_Smuggled", "t"]]],
  [N_("average profit"), [["Average_Profit", "cr"]]],
  [N_("best sale"), [["Highest_Single_Transaction", "cr"]]],
];
const PAID = { PayFines: N_("fines paid"), PayBounties: N_("bounties paid"), PayLegacyFines: N_("legacy fines paid") };
const OPTS = { cls: "st-card st-cmdr", appear: false };

const none = (v) => v === null || v === undefined;
const day = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(locale()) : "–";

function num(v, kind) {
  if (none(v)) return "–";
  if (kind === "cr") return Math.abs(v) >= 1e6 ? fmt(v / 1e6, 1) + " M Cr" : fmt(v, 0) + " Cr";
  if (kind === "t") return fmt(v, 0) + " t";
  return fmt(v, 0);
}

/** The figures of one row, "total" or "period": "2 · 15,000 Cr"; no
 * "in the period" for a highest or average value (no sum). */
function cellText(F, keys, part) {
  if (part === "period" && keys.every(([k]) => /highest|average/i.test(k))) return "";
  const vals = keys.map(([k, kind]) => [(F[k] || {})[part], kind]);
  if (vals.every(([v]) => none(v))) return "–";
  return vals.map(([v, kind]) => num(v, kind)).join(" · ");
}

/** label | in the period | total. Every row whose keys the server sends
 * shows - CRIME_KEYS and the 4.5 smuggling keys always come, "–" where the
 * event lacks them; only the older smuggling rows are left out when the
 * game no longer writes them. A row of zeros is dimmed. */
function figTable(F, rows) {
  // 5.5 (user 16.12.): a row the game wrote nothing for ("–" in both columns) folds into one line
  const blank = (keys) => keys.every(([k]) => none((F[k] || {}).total) && none((F[k] || {}).period));
  const shown = rows.filter(([, keys]) => keys.some(([k]) => F[k]));
  const empty = shown.filter(([, keys]) => blank(keys)).map(([label]) => t(label));
  const trs = shown.filter(([, keys]) => !blank(keys)).map(([label, keys]) => {
    const quiet = keys.every(([k]) => !(F[k] || {}).total);
    return el("tr", { class: quiet ? "c-dim" : "" }, el("td", { text: t(label) }),
      el("td", { class: "num", text: cellText(F, keys, "period") }),
      el("td", { class: "num", text: cellText(F, keys, "total") }));
  });
  const table = el("table", { class: "mine-table st-crime" },
    el("tr", {}, el("th", { text: "" }), el("th", { text: t("in the period") }), el("th", { text: t("total") })), ...trs);
  if (!empty.length) return table;
  return el("div", {}, table, el("details", { class: "st-blank small c-dim" },
    el("summary", { text: t("{n} more without figures in the game's data", { n: empty.length }) }),
    el("div", { text: empty.join(" · ") })));
}

// 19.12.2026: the totals come from the Statistics event the game writes at login - say of which day they are
const since = (C) => [C.since_ts ? t("since {d}", { d: day(C.since_ts) }) : "",
  C.ts ? t("as of {d}", { d: day(C.ts) }) : ""].filter(Boolean).join(" · ");
const line = (label, value, cls) => el("div", { class: "st-row" },
  el("span", { class: "c-dim", text: label }), el("span", { class: "num " + (cls || ""), text: value }), el("span"));

/** A Statistics frame before the game wrote any Statistics event. */
function noStats(title) {
  return frame(title, "", el("div", { class: "empty" }, t("NO STATISTICS YET"), el("br"),
    el("span", { class: "c-dim", text: t("The game writes them at every login.") })), OPTS);
}

/** The legal state now and where you are; new crime data the game writes. */
export function cmdrNow(C) {
  if (!C) return null;
  const L = C.live || {};
  const legal = L.legal ? t(LEGAL[L.legal] || L.legal) : "–";
  const where = [L.security, L.government].filter(Boolean).join(" · ") || "–";
  const rows = [line(t("legal state"), legal, L.legal === "Clean" || L.legal === "Allied" ? "c-green" : ""),
    line(t("system"), L.system || "–"), line(t("security · government"), where)];
  const seen = Object.entries(C.new_events || {}).map(([k, n]) => k + " ×" + n)
    .concat(Object.entries(L.status_keys || {}).map(([k, v]) => k + " = " + JSON.stringify(v)));
  if (seen.length) rows.push(el("div", { class: "c-dim small", text: t("new data seen: {list}", { list: seen.join(", ") }) }));
  rows.push(el("div", { class: "c-dim small", text: t("Legal state from the game's status file, security and government as the game names them.") }));
  return frame(t("CMDR STATUS"), t("as of opening"), rows, { ...OPTS, src: "cmdr.status" });
}

/** Fines, bounties and payoffs from the Statistics event. */
export function crimeRecord(C) {
  if (!C) return null;
  if (!C.has_stats) return noStats(t("CRIME RECORD"));
  return frame(t("CRIME RECORD"), since(C), [figTable(C.crime, CRIME_ROWS),
    el("div", { class: "c-dim small", text: t("From the game's Statistics event. – : not in it (written before game 4.5).") })], { ...OPTS, src: "cmdr.record" });
}

/** On foot: one line when every offence is 0, else the ones that are not. */
export function onFoot(C) {
  if (!C || !C.has_stats) return null;
  if (C.on_foot_clean) return frame(t("ON FOOT"), "", el("div", { class: "c-dim", text: t("no offences on foot") }), OPTS);
  const F = C.on_foot || {};
  const keys = FOOT_ROWS.filter(([, k]) => (F[k] || {}).total).map(([label, k]) => [label, [[k, "n"]]]);
  if (!keys.length) return null;
  return frame(t("ON FOOT"), since(C), [figTable(F, keys),
    el("div", { class: "c-dim small", text: t("Only the figures above 0.") })], { ...OPTS, src: "cmdr.record" });
}

export function smuggling(C) {
  if (!C) return null;
  if (!C.has_stats) return noStats(t("SMUGGLING"));
  return frame(t("SMUGGLING"), since(C), figTable(C.smuggling || {}, SMUGGLING_ROWS), { ...OPTS, src: "cmdr.record" });
}

// "collidedAtSpeedInNoFireZone" -> "collided at speed in no fire zone"; a localised name stays
const crimeName = (s) => !s ? "?" : /^[a-z][A-Za-z]*$/.test(s) ? s.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase() : s;

/** Crimes and payments from the journals, newest first. */
export function crimeLog(C) {
  if (!C) return null;
  const H = C.history || [];
  if (!H.length) return frame(t("CRIMES & PAYMENTS"), "", el("div", { class: "c-dim", text: t("none in the journals") }), OPTS);
  const cr = (v) => num(v, "cr");
  const rows = H.map(r => {
    const crime = r.event === "CommitCrime";
    const amount = crime ? (!none(r.fine) ? t("fine") + " " + cr(r.fine) : !none(r.bounty) ? t("bounty") + " " + cr(r.bounty) : "–")
      : cr(r.amount);
    return el("tr", {}, el("td", { class: "small c-dim", text: day(r.ts) }),
      el("td", { text: crime ? crimeName(r.crime) : t(PAID[r.event] || r.event) }),
      el("td", { class: "small c-dim", text: r.system || "" }),
      el("td", { class: "small", text: r.faction || "" }),
      el("td", { class: "num", text: amount }));
  });
  return frame(t("CRIMES & PAYMENTS"), t("newest {n}", { n: H.length }), el("table", { class: "mine-table st-crime-log" },
    el("tr", {}, ...[t("date"), t("what"), t("system"), t("faction"), t("paid")].map(h => el("th", { text: h }))), ...rows), { ...OPTS, src: "cmdr.record" });
}

/** What game 4.5 changed, in short, with the source. */
export function lawNotes() {
  const p = (s) => el("div", { class: "small st-explain", text: s });
  return frame(t("SINCE GAME 4.5"), "", [
    p(t("Crime tiers: 0 clean · 1 fines · 2 low: pay at once when scanned · 3 medium: surrender and prison, or a fight · 4 high: combat at once · 5 extreme: combat and reinforcements.")),
    p(t("A crime first gives an unconfirmed bounty; leave the scene without being scanned and it is cleared.")),
    p(t("Clearing your name: tiers 1-2 at an Administrative Contact, tier 3 by surrender and prison, tiers 4-5 at a Record Cleaner - found only in criminal systems with security -2 or -3.")),
    p(t("Notoriety now stays with the ship; a Record Cleaner removes it.")),
    p(t("Interstellar Factors is gone; bounties are handed in at any Administrative Contact.")),
    el("div", { class: "small" }, el("a", { href: SOURCE, target: "_blank", rel: "noopener noreferrer",
      text: t("Source: Frontier's update notes 4.5") })),
  ], { ...OPTS, src: "cmdr.record" });
}
