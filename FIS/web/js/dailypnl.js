// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// 5.4 DAILY P&L: what came in and went out per UTC day - the day as two
// lists, the month as a calendar, the year as a table (fis/dailypnl.py,
// /api/dailypnl). Cash view: goods bought are expenses here.

import { getJSON } from "./api.js";
import { archivePending, archiveRetry, el, frame, fmt, journalsWait } from "./ui.js";
import { t, N_, locale } from "./i18n.js";
import { SEG } from "./ledgerbook.js";

const VIEWS = [["day", N_("DAY")], ["month", N_("MONTH")], ["year", N_("YEAR")]];
const LEN = { day: 10, month: 7, year: 4 };
const KEY = { repairs: N_("Repairs"), fuel: N_("Fuel"), ammo: N_("Ammunition and vehicles"), limpets: N_("Limpets"),
  crew: N_("Crew"), fines: N_("Fines"), exploration: N_("Exploration data"), exobiology: N_("Exobiology"),
  trade: N_("Goods sold"), trade_buy: N_("Goods bought"), mining: N_("Mined goods sold"), missions: N_("Missions"),
  tritium: N_("Tritium"), codex: N_("Codex"), rescue: N_("Search and rescue"), community_goals: N_("Community goals"),
  combat: N_("Bounties and bonds"), sales: N_("Sales (limpets, gear)"), other: N_("Other"), cogs: N_("Cost of goods sold (trade)"),
  ship_loss: N_("Ship lost (rebuy)"), ships: N_("Ships"), modules: N_("Modules"), transfers: N_("Transfers"),
  onfoot: N_("On-foot gear"), carrier: N_("Carrier") };
const SOURCE = { frontier: N_("Frontier's weekly figure"), pl2: N_("estimate from the carrier's balance"),
  estimate: N_("long-term estimate") };
const WEEKDAYS = [N_("MO"), N_("TU"), N_("WE"), N_("TH"), N_("FR"), N_("SA"), N_("SU")];

const today = () => new Date().toISOString().slice(0, 10);
const utc = (label) => { const p = label.split("-").map(Number); return new Date(Date.UTC(p[0], (p[1] || 1) - 1, p[2] || 1)); };
const pad = (n) => String(n).padStart(2, "0");
const dayKey = (d) => d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate());
const NUM = (view, at) => /^\d{4}(-\d{2}(-\d{2})?)?$/.test(at || "") && at.length === LEN[view];

/** The label one step on: a day, a month or a year (dir = -1 | 1). */
export function stepLabel(view, at, dir) {
  const d = utc(at);
  if (view === "day") d.setUTCDate(d.getUTCDate() + dir);
  else if (view === "month") d.setUTCMonth(d.getUTCMonth() + dir, 1);
  else d.setUTCFullYear(d.getUTCFullYear() + dir, 0, 1);
  return dayKey(d).slice(0, LEN[view]);
}

/** The label to show when the view changes: keep the date if it has one, else today when inside, else the first. */
function carryOver(from, to, at) {
  if (LEN[to] <= LEN[from]) return at.slice(0, LEN[to]);
  const now = today();
  if (now.slice(0, LEN[from]) === at) return now.slice(0, LEN[to]);
  return at + "-01-01".slice(0, LEN[to] - LEN[from]);
}

function money(v, sign, est) {
  if (v === null || v === undefined) return t("unknown");
  const s = sign && v > 0 ? "+ " : v < 0 ? "− " : "";
  return s + (est ? "~" : "") + fmt(Math.abs(v), 0);
}
const cls = (v) => (v > 0 ? "c-green" : v < 0 ? "c-red" : "c-dim");
const short = (v, est) => {
  const a = Math.abs(v), s = v > 0 ? "+" : v < 0 ? "−" : "";
  // (5.5, L2) the mark before the sign: "−~3.8 M" read as "--3.8 M" in the narrow calendar cells
  return (est ? "~" : "") + s + (a >= 1e6 ? fmt(a / 1e6, 1) + " M" : a >= 1e3 ? fmt(a / 1e3, 0) + " k" : fmt(a, 0));
};
function dur(s) {
  if (!s) return "–";
  return t("{h} h {m} min", { h: Math.floor(s / 3600), m: Math.floor((s % 3600) / 60) });
}
const hhmm = (ts) => (ts === null || ts === undefined ? "–" : new Date(ts * 1000).toISOString().slice(11, 16));
// the date as the header writes it, in the language's own form (UTC)
const when = (ts) => new Date(ts * 1000).toLocaleDateString(locale(), { timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric" });

function heading(view, label) {
  const o = { timeZone: "UTC" };
  if (view === "day") return utc(label).toLocaleDateString(locale(), { ...o, weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" });
  if (view === "month") return utc(label).toLocaleDateString(locale(), { ...o, month: "long", year: "numeric" });
  return t("YEAR") + " " + label;
}

/** The text of an item row, by its key where the journal text is no name (carrier, balance, keys as text). */
function itemText(it) {
  if (it.key === "from_balance") {
    return t("from the balance, not booked") + (it.since ? " · " + t("since {d}", { d: when(it.since) }) : "");
  }
  if (it.key === "carrier_upkeep") return t("Carrier upkeep");
  if (it.key === "carrier_transfer") return it.side === "carrier_in" ? t("from carrier") : t("to carrier");
  if (it.key === "carrier_market") {
    // a sale to or a buy at the own carrier's market names its goods
    const dir = it.side === "carrier_in" ? t("sold to own carrier") : t("bought from own carrier");
    return it.text ? dir + " · " + it.text : dir;
  }
  if (it.key === "exploration") {
    const m = /^(\d+) systems$/.exec(it.text || "");
    return m ? t("%d systems").replace("%d", m[1]) : t("Exploration data");
  }
  if (!it.text || it.text === it.key) return KEY[it.key] ? t(KEY[it.key]) : it.key;
  return it.text;
}

/** Money leaving: expenses, goods bought (cash_out), an investment not sold, a transfer to the carrier. */
const isOut = (it) => ["costs", "cash_out", "carrier_out"].includes(it.side) || (it.side === "invest" && !it.sold);

function itemRow(it) {
  const costs = isOut(it);
  const v = it.cr === null || it.cr === undefined ? null : (costs ? -it.cr : it.cr);
  const tip = it.key === "carrier_upkeep" ? t(SOURCE[it.source] || "unknown") : null;
  const dim = it.key === "from_balance" || it.key === "carrier_upkeep";
  return el("div", { class: "pnl-item" + (dim ? " c-dim" : ""), title: tip },
    el("span", { class: "c-dim", text: hhmm(it.ts) }),
    el("span", { class: "pnl-txt", text: itemText(it) }),
    el("span", { class: "num " + (v === null ? "c-dim" : cls(v)), text: money(v, true, it.est) }));
}

function kpi(label, text, c) {
  return el("div", { class: "pnl-kpi" }, el("small", { text: label }), el("span", { class: c || "", text: text }));
}

function column(title, c, items, sum, est) {
  const rows = items.map(itemRow);
  if (!rows.length) rows.push(el("div", { class: "c-dim", text: t("none") }));
  rows.push(el("div", { class: "pnl-item pnl-sum" }, el("span"), el("span", { text: t("Total") }),
    el("span", { class: "num " + c, text: money(c === "c-red" ? -sum : sum, true, est) })));
  return el("div", { class: "pnl-box" }, el("h3", { class: c, text: title + " · " + items.length }), ...rows);
}

/** The balance per activity; its results are an allocation (~). With `total` (the month) a sum row of the
 * activities and a line why that sum is not the month's (cash) balance. */
function activityTable(rows, total) {
  const used = rows.filter(r => r.seconds || r.income || r.costs);
  if (!used.length) return null;
  const line = (name, secs, net, ph, c) => el("tr", { class: c || "" }, el("td", { text: name }),
    el("td", { class: "num2", text: dur(secs) }), el("td", { class: "num2 " + cls(net), text: money(net, true, true) }),
    el("td", { class: "num2 c-dim", text: ph === null || ph === undefined ? "–" : money(ph, false, true) }));
  const body = used.map(r => line(t(SEG[r.seg] || r.seg), r.seconds, r.net, r.per_hour));
  if (total) {
    const sum = (k) => rows.reduce((a, r) => a + (r[k] || 0), 0);
    body.push(line(t("Activities"), sum("seconds"), sum("net"), null, "pnl-sum"));
  }
  return el("div", { class: "pnl-box" }, el("h3", { class: "c-amber", text: t("ACTIVITIES") }),
    el("table", { class: "pnl-tab" }, el("tr", {}, ...[t("Activity"), t("Time"), t("Result"), t("Per hour")].map((h, i) =>
      el("th", { class: i ? "num2" : "", text: h }))), ...body),
    total ? el("div", { class: "c-dim small", text: t("Activities count goods at their purchase price when sold; the month balance above is the cash view.") }) : null);
}

/** The day's trade: Result = Sold − Cost of goods sold − Fuel − Repairs − other costs; Bought is cash only. */
function tradeBox(rows) {
  const r = rows.find(x => x.seg === "trade");
  if (!r || !(r.buy || r.sell || r.seconds)) return null;
  const cell = (label, text, c) => el("div", {}, el("small", { text: label }), el("span", { class: c || "", text }));
  return el("div", { class: "pnl-trade" }, el("h3", { text: t("TRADE BALANCE OF THE DAY") }),
    el("div", { class: "pnl-tgrid" }, cell(t("Time"), dur(r.seconds)), cell(t("Bought"), money(-r.buy, true), "c-red"),
      cell(t("Sold"), money(r.sell, true), "c-green"), cell(t("Cost of goods sold"), money(-(r.cogs || 0), true), "c-red"),
      cell(t("Fuel"), money(-r.fuel, true), "c-red"), cell(t("Repairs"), money(-r.repairs, true), "c-red"),
      r.other ? cell(t("Other trade costs"), money(-r.other, true), "c-red") : null,
      cell(t("Result · per hour"), money(r.net, true, true) + (r.per_hour === null ? "" : " · " + money(r.per_hour, false, true)), cls(r.net))),
    el("div", { class: "c-dim small", text: t("Result counts the goods sold at their purchase price; goods still in the hold are not in it.") }));
}

function movesLine(d) {
  const inv = d.invest || [], mv = d.carrier_moves || [];
  if (!inv.length && !mv.length) return null;
  const part = (it) => itemText(it) + " " + money(isOut(it) ? -it.cr : it.cr, true);
  const kids = [];
  if (inv.length) kids.push(el("span", { text: t("Investments (not in the balance)") + ": " }), el("b", { text: inv.map(part).join(" · ") }));
  if (inv.length && mv.length) kids.push(el("span", { text: "  ·  " }));
  if (mv.length) kids.push(el("span", { text: t("Carrier transfer (neither gain nor loss)") + ": " }), el("b", { text: mv.map(part).join(" · ") }));
  return el("div", { class: "pnl-moves c-dim" }, ...kids);
}

function dayBody(d) {
  // a flown day without a booking still shows its time and activities (KPIs 0)
  const empty = !d.flown && !d.income.length && !d.costs.length && !d.invest.length && !(d.carrier_moves || []).length;
  if (empty) return [el("div", { class: "empty", text: t("No bookings on this day.") })];
  return [
    el("div", { class: "pnl-kpis" }, kpi(t("INCOME"), money(d.income_sum, true, d.income_est), "c-green"),
      kpi(t("EXPENSES"), money(-d.costs_sum, true, d.costs_est), "c-red"),
      kpi(t("BALANCE OF THE DAY"), money(d.net, true, d.est), cls(d.net)),
      kpi(t("ACTIVE TIME"), d.flown ? dur(d.active_s) : t("not flown"), "c-cyan")),
    el("div", { class: "pnl-cols" }, column(t("INCOME"), "c-green", d.income, d.income_sum, d.income_est),
      column(t("EXPENSES"), "c-red", d.costs, d.costs_sum, d.costs_est)),
    tradeBox(d.activities || []), activityTable(d.activities || [], null), movesLine(d)];
}

function calCell(d, go) {
  const c = d.carrier_only ? "carrier" : d.flown ? (d.level > 0 ? "p" + d.level : d.level < 0 ? "n" + -d.level : "z") : "idle";
  return el("button", { class: "pnl-cell " + c + (d.label === today() ? " today" : ""), "data-day": d.label, title: money(d.net, true, d.est),
    onclick: () => go(d.label) }, el("b", { text: String(Number(d.label.slice(8))) }),
  el("span", { class: d.net > 0 ? "c-green" : d.net < 0 ? "c-red" : "c-dim", text: d.flown || d.carrier_only ? short(d.net, d.est) : "" }));
}

function calendar(m, go) {
  const first = utc(m.label + "-01").getUTCDay();
  const cells = WEEKDAYS.map(w => el("div", { class: "pnl-wd", text: t(w) }));
  for (let i = 0; i < (first + 6) % 7; i++) cells.push(el("div", { class: "pnl-cell out" }));
  m.days.forEach(d => cells.push(calCell(d, go)));
  return el("div", { class: "pnl-box" }, el("h3", { class: "c-cyan", text: t("CALENDAR · A CLICK OPENS THE DAY") }),
    el("div", { class: "pnl-cal" }, ...cells), el("div", { class: "c-dim small", text: t("Pale red: only carrier upkeep, not flown.") }));
}

/** From the month's cash balance to the income statement's result, adding up from top to bottom (spec 5.2). */
function bridge(m) {
  const b = m.bridge;
  const row = (label, v, est, c) => el("div", { class: "pnl-item" + (c ? " " + c : "") }, el("span"), el("span", { text: label }),
    el("span", { class: "num " + (v === null || v === undefined ? "c-dim" : cls(v)), text: money(v, true, est) }));
  return el("div", { class: "pnl-box" }, el("h3", { class: "c-dim", text: t("BRIDGE TO THE INCOME STATEMENT") }),
    row(t("Balance (cash view)"), m.net, m.est),
    row(t("Goods bought (not in the income statement)"), b.goods_bought),
    row(t("Cost of goods sold (income statement)"), -b.cost_of_sales),
    row(t("Carrier: daily shares against the income statement estimate"), b.carrier_vs_statement, b.est),
    row(t("= Result in the INCOME STATEMENT"), b.statement_result, m.est || b.est, "pnl-sum"));
}

function monthBody(m, go) {
  return [
    el("div", { class: "pnl-kpis five" }, kpi(t("INCOME"), money(m.income_sum, true, m.income_est), "c-green"),
      kpi(t("EXPENSES"), money(-m.costs_sum, true, m.costs_est), "c-red"), kpi(t("BALANCE"), money(m.net, true, m.est), cls(m.net)),
      kpi(t("FLOWN"), t("{n} of {m} days", { n: m.flown_days, m: m.days_in_month }), "c-cyan"),
      kpi(t("INVESTMENTS"), money(-m.invest_sum, true), "c-dim")),
    el("div", { class: "pnl-split" }, calendar(m, go), activityTable(m.activities || [], true)), m.bridge ? bridge(m) : null];
}

function barCell(net, top) {
  const w = top ? Math.min(100, Math.round(50 * Math.abs(net) / top)) : 0;
  return el("div", { class: "pnl-mb" }, el("i", { class: net < 0 ? "neg" : "pos", style: { width: w + "%" } }));
}

function bestWorst(x) {
  return x ? el("td", { class: "num2 " + cls(x.net), text: x.label.slice(8) + ". " + short(x.net, x.est) }) : el("td", { class: "num2 c-dim", text: "–" });
}

function yearBody(y, go) {
  if (!y.months.length) return [el("div", { class: "empty", text: t("Nothing booked in this period.") })];
  const top = Math.max(1, ...y.months.map(m => Math.abs(m.net)));
  const rows = y.months.slice().reverse().map(m => el("tr", { class: "pnl-click", "data-month": m.label, onclick: () => go(m.label) },
    el("td", { text: utc(m.label + "-01").toLocaleDateString(locale(), { timeZone: "UTC", month: "long" }) }),
    el("td", { class: "num2 c-green", text: money(m.income_sum, true, m.income_est) }),
    el("td", { class: "num2 c-red", text: money(-m.costs_sum, true, m.costs_est) }),
    el("td", { class: "num2 " + cls(m.net), text: money(m.net, true, m.est) }), el("td", {}, barCell(m.net, top)),
    el("td", { class: "num2", text: m.flown_days }), bestWorst(m.best), bestWorst(m.worst),
    el("td", { class: "num2 c-dim", text: money(-m.invest_sum, true) })));
  rows.push(el("tr", { class: "pnl-sum" }, el("td", { text: t("Year") }), el("td", { class: "num2 c-green", text: money(y.income_sum, true, y.income_est) }),
    el("td", { class: "num2 c-red", text: money(-y.costs_sum, true, y.costs_est) }), el("td", { class: "num2 " + cls(y.net), text: money(y.net, true, y.est) }),
    el("td"), el("td", { class: "num2", text: y.flown_days }), el("td"), el("td"), el("td", { class: "num2 c-dim", text: money(-y.invest_sum, true) })));
  return [el("div", { class: "pnl-box" }, el("table", { class: "pnl-tab" }, el("tr", {}, ...[t("Month"), t("INCOME"), t("EXPENSES"),
    t("BALANCE"), "", t("Flown days"), t("Best day"), t("Worst day"), t("INVESTMENTS")].map((h, i) =>
    el("th", { class: i > 0 ? "num2" : "", text: h }))), ...rows))];
}

function nav(state, data, rerender) {
  const set = (view, at) => { state.view = view; state.at = at; rerender(); };
  const n = LEN[state.view], now = today().slice(0, n), first = data && data.first_day ? data.first_day.slice(0, n) : null;
  const step = (dir, sym, off) => el("button", { class: "pnl-step", text: sym, disabled: off, title: dir < 0 ? t("previous") : t("next"),
    onclick: () => set(state.view, stepLabel(state.view, state.at, dir)) });
  return el("div", { class: "pnl-head" }, el("b", { text: heading(state.view, state.at) }),
    el("span", { class: "pnl-nav" }, step(-1, "◀", !first || state.at <= first),
      ...VIEWS.map(([k, label]) => el("button", { class: state.view === k ? "on" : "", "aria-pressed": state.view === k ? "true" : "false",
        "data-pnl": k, text: t(label), onclick: () => set(k, carryOver(state.view, k, state.at)) })),
      step(1, "▶", state.at >= now)));
}

function save(state) {
  try { localStorage.setItem("fis.ledger.pnl.view", state.view); localStorage.setItem("fis.ledger.pnl.at", state.at); } catch (e) { /* private window */ }
}

async function load(state) {
  if (!VIEWS.some(([k]) => k === state.view)) state.view = "day";
  if (!NUM(state.view, state.at)) state.at = today().slice(0, LEN[state.view]);
  try { return await getJSON("/api/dailypnl?view=" + state.view + "&at=" + state.at); } catch (e) { return null; }
}

let asked = 0;          // I4: the newest request wins; an answer to an older one (a quick ◀ ▶) is dropped
let lastFirst = null;   // the first day of the last answer, so ◀ still works after a failed request

/** The DAILY P&L sub-tab. state = {view, at}, kept in localStorage; rerender() draws again after a click.
 * null when a newer call was made meanwhile - the caller keeps what it shows. */
export async function pnlPane(state, rerender) {
  const mine = ++asked;
  const data = await load(state);
  if (mine !== asked) return null;
  save(state);
  const go = (label) => { state.view = label.length > 7 ? "day" : "month"; state.at = label; rerender(); };
  const title = t("DAILY P&L"), note = el("div", { class: "c-dim small", text: t("Cash view, per UTC day (00:00-24:00). Goods bought are expenses here; ~ marks an estimate.") });
  if (!data) {
    return el("div", { class: "st-pane scroll" }, frame(title, "", [nav(state, { first_day: lastFirst || "0000" }, rerender),
      el("div", { class: "empty c-red", text: t("Could not load the DAILY P&L.") })], { cls: "pnl", appear: false }));
  }
  if (archivePending(data)) {       // F2: the journals are still read - rerender() asks again
    archiveRetry("dailypnl", rerender);
    return journalsWait(title);
  }
  lastFirst = data.first_day;
  if (!data.first_day) return frame(title, "", [nav(state, data, rerender), el("div", { class: "empty", text: t("No bookings in the journal yet.") })], { appear: false });
  const body = state.view === "day" ? dayBody(data) : state.view === "month" ? monthBody(data, go) : yearBody(data, go);
  return el("div", { class: "st-pane scroll" }, frame(title, "", [nav(state, data, rerender), note, ...body.filter(Boolean)],
    { cls: "pnl", appear: false }));
}
