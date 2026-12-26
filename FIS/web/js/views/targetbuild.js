// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// TARGET BUILD (5.4): the section for CARRIER > EQUIPMENT. A Coriolis export is
// pasted as the target of the ship you fly; the FIS shows what fits, what is
// missing or wrong, what lies in storage, the engineering still open, the
// materials per roll against your stock and the engineers your journals know.
// Read only: the export is kept in FIS/target_builds.json, nothing is sent
// anywhere; the Coriolis link opens in your browser on a click.

import { getJSON, postJSON, failText } from "../api.js";
import { archivePending, archiveRetry, chip, el, fmt, frame, journalsWait } from "../ui.js";
import { t, N_ } from "../i18n.js";

const MAX_BYTES = 524288;                  // 512 KB, as targetbuild.MAX_BYTES on the server
const COUNTS = [["fit", "✓", N_("fit"), "mapped"], ["eng", "↑", N_("engineering"), "warn"],
  ["missing", "✗", N_("missing"), "alert"], ["stored", "▣", N_("in storage"), "val"],
  ["unchecked", "?", N_("not checkable"), "off"]];
const GROUP = { core: N_("core"), armour: N_("armour"), hardpoint: N_("hardpoints"), utility: N_("utility"),
  optional: N_("optional") };
const MISSING = { blueprint: N_("blueprint"), grade: N_("grade"), experimental: N_("experimental") };
const ERRORS = {
  not_json: N_("This is not JSON."), not_coriolis: N_("This is not a Coriolis export."),
  too_large: N_("The export is larger than 512 KB."), no_ship: N_("No ship fitting in the journal yet."),
  unknown_ship: N_("The ship of this export is not known - nothing was saved."),
};
const STATS = [["unladenRange", N_("jump range, unladen"), "MaxJumpRange", " ly"],
  ["fullTankRange", N_("jump range, full tank"), null, " ly"], ["hullMass", N_("hull mass"), null, " t"],
  ["ladenMass", N_("laden mass"), null, " t"], ["shield", N_("shield"), null, " MJ"],
  ["armour", N_("armour"), null, ""], ["totalDps", N_("damage per second"), null, ""]];

let box = null, data = null, busy = false, pasting = false, draft = "", problem = "", lastJSON = "", fetchedAt = 0, failed = false;
const FRESH_MS = 5000;

/** The section for EQUIPMENT: one element; call refreshTargetBuild() when the page is shown again. */
export function targetBuildSection() {
  if (!box) box = el("div", { class: "tb" });
  if (Date.now() - fetchedAt > FRESH_MS) refreshTargetBuild();    // not on every filter click of EQUIPMENT
  if (!box.childNodes.length) draw();
  return box;
}

/** Ask the server again (the compare follows the last Loadout and the journals). */
export function refreshTargetBuild() {
  if (busy) return;
  busy = true;
  fetchedAt = Date.now();
  getJSON("/api/targetbuild").then((d) => {
    failed = false;
    if (!pasting) problem = "";                    // an old message of a failed write goes with the next answer
    const now = JSON.stringify(d), same = now === lastJSON && !!box && box.childNodes.length > 0;
    lastJSON = now;
    data = d;
    return same;                                  // unchanged: keep the paste box, its focus and caret
  }, () => { failed = true; return !!data; } /* keep what was shown, if anything */).then((same) => {
    busy = false;
    if (!same) draw();
    else if (archivePending(data)) askAgainLater();    // C-m5: the same pending answer asks again too
  });
}

function askAgainLater() {
  archiveRetry("targetbuild", () => { if (box && box.isConnected) refreshTargetBuild(); });
}

function draw() {
  if (!box) return;
  if (!data) {
    const msg = failed ? el("div", { class: "c-amber small", role: "alert", text: t("The target build could not be loaded.") }) : el("div", { class: "c-dim", text: t("loading …") });
    box.replaceChildren(frame(t("TARGET BUILD"), "", msg, { appear: false }));
    return;
  }
  if (archivePending(data)) {            // the journals are still read
    box.replaceChildren(journalsWait(t("TARGET BUILD")));
    askAgainLater();
    return;
  }
  if (data.empty || !data.target) clearTripFlag();
  if (data.empty) {
    box.replaceChildren(frame(t("TARGET BUILD"), "", el("div", { class: "empty", text: t("No ship fitting in the journal yet.") }), { appear: false }));
    return;
  }
  const parts = [head()];
  if (pasting) parts.push(pasteBox());
  else if (problem) parts.push(el("div", { class: "c-amber small tb-problem", role: "alert", text: problem }));
  if (data.target) parts.push(...targetParts());
  if ((data.others || []).length) parts.push(others());
  parts.push(el("div", { class: "c-dim small tb-note", text: t("Estimate, without guarantee. Only your export and your journals - nothing is sent anywhere.") }));
  box.replaceChildren(frame(t("TARGET BUILD"), shipTitle(data.ship), parts, { cls: "tb-frame", appear: false }));
}

// B5 (5.6.0): the frame names the ship as you named it, not only its type ("Kestrel Mk II · NIGHTJAR")
function shipTitle(ship) {
  if (!ship) return "";
  const name = String(ship.name || "").trim();
  return [ship.type_name || "", name].filter(Boolean).join(" · ");
}

function clearTripFlag() {         // without a target ENGINEERS must not keep the TARGET BUILD VISITS frame
  try { sessionStorage.removeItem("fis.eng.target"); } catch (e) { /* private window */ }
}

function targetParts() {
  return [summary(), table(), materialsBlock(), engineersBlock(), statsBlock(), unreadNote()];
}

// ---- head: paste, replace, remove, link ---------------------------------------------------------

function head() {
  const tg = data.target;
  const row = el("div", { class: "tb-head" });
  if (!tg) {
    if (data.target_unreadable) row.append(el("span", { class: "c-amber small", text: t("Saved target could not be read - paste it again or remove it") }),
      el("button", { class: "tb-remove", text: t("remove"), onclick: removeTarget }));
    row.append(el("span", { class: "c-dim small", text: t("No target build for this ship yet. In Coriolis: Export > Detailed export (JSON), then paste it here.") }),
      pasteButton(t("Paste Coriolis export")));
    return row;
  }
  row.append(el("b", { text: tg.name || "?" }),
    el("span", { class: "c-dim small", text: " · " + t("pasted {d}", { d: day(tg.pasted_at) }) }),
    pasteButton(t("replace")),
    el("button", { class: "tb-remove", text: t("remove"), onclick: removeTarget }),
    link(tg.link));
  return row;
}

function pasteButton(label) {
  return el("button", { class: "tb-paste", text: label, onclick: () => { pasting = true; problem = ""; draw(); } });
}

function link(url) {
  if (typeof url !== "string" || !url.startsWith("https://coriolis.io/")) return null;
  return el("a", { class: "tb-link", href: url, target: "_blank", rel: "noopener noreferrer", text: t("open in Coriolis") });
}

function day(ts) {
  const d = typeof ts === "number" ? new Date(ts * 1000) : null;
  return d && !isNaN(d) ? d.toISOString().slice(0, 10) : "?";
}

function pasteBox() {
  const area = el("textarea", { class: "tb-text", rows: "8", spellcheck: "false", "aria-label": t("Paste Coriolis export"),
    placeholder: t("Paste the Coriolis export here") });
  area.value = draft;
  area.addEventListener("input", () => { draft = area.value; });
  return el("div", { class: "tb-paste-box" }, area,
    problem ? el("div", { class: "c-amber small tb-problem", role: "alert", text: problem }) : null,
    el("div", { class: "tb-actions" },
      el("button", { text: t("Save as target"), onclick: () => save(area.value) }),
      el("button", { text: t("Cancel"), onclick: () => { pasting = false; problem = ""; draw(); } })));
}

// ---- writes (postJSON only: the settings header) -------------------------------------------------

async function save(text) {
  draft = text;
  if (new Blob([text]).size > MAX_BYTES) { problem = t(ERRORS.too_large); draw(); return; }
  try {
    data = await postJSON("/api/targetbuild", { text });
    pasting = false; draft = ""; problem = "";
  } catch (e) { problem = saveProblem(e, text); }      // the text is kept
  draw();
}

function exportShip(text) {
  try { const s = JSON.parse(text.replace(/^\uFEFF/, "")).ship; return typeof s === "string" && s ? s : "?"; } catch (e) { return "?"; }
}

function saveProblem(e, text) {
  if (e && e.archive) return e.message;
  const code = e && e.data && e.data.code;
  if (code === "wrong_ship") return t("This export is for a {a}; you fly a {b}.", { a: exportShip(text), b: data.ship ? data.ship.type_name : "?" });
  if (ERRORS[code]) return t(ERRORS[code]);
  if (e && e.message === "HTTP 503") return t("The target file is busy - try again in a moment.");
  return failText(e, N_("Could not save the target: {e}"));
}

async function removeTarget() {
  if (!data || !data.ship || !window.confirm(t("Remove the target build of this ship?"))) return;
  try { data = await postJSON("/api/targetbuild/remove", { ship_id: data.ship.id }); problem = ""; }
  catch (e) { problem = failText(e, N_("Could not remove the target: {e}")); }
  draw();
}

// ---- compare ------------------------------------------------------------------------------------

function summary() {
  const c = data.counts || {};
  const n = (k) => k === "missing" ? (c.missing || 0) + (c.wrong || 0) : (c[k] || 0);
  return el("div", { class: "tb-chips" }, ...COUNTS.map(([k, sym, label, cls]) =>
    chip(sym + " " + n(k) + " " + t(label), n(k) ? cls : "off")),
  c.remove ? chip("– " + c.remove + " " + t("to remove"), "warn") : null);
}

function table() {
  const rows = (data.rows || []).map(row);
  const th = [t("SLOT GROUP"), t("TARGET"), t("NOW"), t("STATE")].map((h) => el("th", { text: h }));
  return el("div", { class: "scroll tb-list" }, el("table", { class: "ns-tab tb-tab" }, el("tr", {}, ...th), ...rows));
}

function row(r) {
  const [label, cls] = stateOf(r);
  return el("tr", { class: "tbr-" + r.state },      // tbr-: never one of the section's own tb- classes
    el("td", { class: "small", text: t(GROUP[r.group] || r.group || "") }),
    el("td", { text: r.target || "–" }),
    el("td", { class: r.now ? "" : "c-dim", text: r.now ? r.now + (r.grade_now ? " G" + r.grade_now : "") : "–" }),
    el("td", { class: "small" }, el("span", { class: cls, text: label }), ...detail(r)));
}

function stateOf(r) {
  switch (r.state) {
    case "fit": return ["✓ " + t("fits"), "c-green"];
    case "eng": return ["↑ " + t("engineering open") + missingText(r), "c-amber"];
    case "wrong": return ["✗ " + t("wrong module"), "c-red"];
    case "missing": return ["✗ " + t("missing"), "c-red"];
    case "remove": return ["– " + t("not in the target"), "c-dim"];
    default: return ["? " + t("not checkable - compare yourself"), "c-dim"];
  }
}

function missingText(r) {
  const m = (r.missing || []).map((k) => t(MISSING[k] || k));
  return m.length ? ": " + m.join(", ") : "";
}

function detail(r) {
  const out = [];
  if (r.state === "eng" && r.step) out.push(note(t("now G{a}, wanted G{b}", { a: r.step.from_grade || 0, b: r.step.to_grade || "?" })));
  if (r.stored) out.push(note("▣ " + t("in storage") + ": " + placeOf(r.stored), "c-cyan"));
  if ((r.state === "missing" || r.state === "wrong") && r.fits_known === false) out.push(note(t("no known slot of this ship takes it"), "c-amber"));
  return out;
}

const note = (text, cls) => el("div", { class: "small " + (cls || "c-dim"), text });

function placeOf(s) {
  const where = s.where === "carrier" ? t("on your carrier") : t("at a station");
  return s.system ? where + " · " + s.system : where;
}

// ---- materials ----------------------------------------------------------------------------------

function materialsBlock() {
  const rows = data.materials || [];
  if (!rows.length) return null;
  const th = [t("Material"), t("have"), t("per roll"), t("need"), t("short")].map((h) => el("th", { text: h }));
  return el("div", { class: "tb-mats" },
    el("h3", { text: t("MATERIALS (per roll, estimate)") }),
    el("div", { class: "c-dim small", text: t("estimate, without guarantee") }),
    el("table", { class: "ns-tab tb-tab" }, el("tr", {}, ...th), ...rows.map(matRow)));
}

function matRow(m) {
  const unknown = m.short === null || m.short === undefined;
  const need = unknown || m.need_est === null || m.need_est === undefined ? "–" : "~" + fmt(m.need_est, 0);
  const why = !unknown && m.samples ? t("from {n} rolls", { n: m.samples }) : "";
  return el("tr", { class: unknown ? "tb-unknown" : m.short ? "tb-short" : "" },
    el("td", {}, el("span", { text: m.name }), unknown ? el("span", { class: "c-amber small", text: " · " + t("not matched") }) : null,
      m.found ? el("div", { class: "c-dim small", text: foundText(m.found) }) : null),
    el("td", { class: "num", text: unknown ? "–" : fmt(m.have, 0) }),
    el("td", { class: "num", text: fmt(m.per_roll, 0) }),
    el("td", { class: "num", title: why, text: need }),
    el("td", { class: "num" + (m.short ? " c-red" : ""), text: unknown ? "?" : m.short ? "! " + fmt(m.short, 0) : "0" }));
}

function foundText(f) {
  const bits = [];
  if (f.from) bits.push(t("mostly from {s}", { s: f.from }));
  if (f.trader && f.trader.station) bits.push(t("traded at {s}", { s: f.trader.station }));
  return bits.join(" · ");
}

// ---- engineers ----------------------------------------------------------------------------------

function engineersBlock() {
  const list = data.engineers || [];
  if (!list.length) return null;
  const trip = list.some((e) => e.in_person);
  return el("div", { class: "tb-engs" },
    el("h3", { text: t("ENGINEERS") }),
    ...list.map(engRow),
    trip ? el("button", { class: "tb-trip", text: t("plan the trip"), onclick: planTrip }) : null);
}

function engRow(e) {
  const what = String(e.blueprint_name || e.blueprint || "").replace(/_/g, " ") + " G" + (e.to_grade || "?")
    + (e.exp ? " · " + String(e.exp_name || e.exp).replace(/_/g, " ") : "");
  const body = e.known ? e.who.map(who) : [el("span", { class: "c-amber small", text: t("not known - look up in Coriolis/EDSY") })];
  return el("div", { class: "tb-eng" },
    el("div", {}, el("b", { text: e.label || what }), el("span", { class: "c-dim small", text: " · " + what }),
      chip(e.in_person ? t("in person") : t("Remote Workshop"), e.in_person ? "warn" : "mapped")),
    el("div", { class: "small" }, ...body));
}

function who(w) {
  return el("span", { class: "tb-who" + (w.unlocked ? "" : " c-dim"), text: w.name + " · " + t("at least G{n}", { n: w.grade })
    + (w.remote ? " · " + t("Remote Workshop") : "") + (w.unlocked ? "" : " · " + t("not unlocked")) + "  " });
}

function planTrip() {
  try { sessionStorage.setItem("fis.eng.target", "1"); } catch (e) { /* private window */ }
  location.hash = "#engineers";
}

// ---- stats, other ships, unread ------------------------------------------------------------------

function statsBlock() {
  const co = (data.stats && data.stats.coriolis) || {}, lo = (data.stats && data.stats.loadout) || {};
  const rows = STATS.filter(([k, , lk]) => co[k] !== undefined || (lk && lo[lk] !== undefined && lo[lk] !== null))
    .map(([k, label, lk, unit]) => el("tr", {}, el("td", { text: t(label) }),
      el("td", { class: "num", text: lk && lo[lk] != null ? fmt(lo[lk], 2) + unit : "–" }),
      el("td", { class: "num", text: co[k] !== undefined ? fmt(co[k], 2) + unit : "–" })));
  if (!rows.length) return null;
  return el("div", { class: "tb-stats" }, el("h3", { text: t("STATS") }),
    el("table", { class: "ns-tab tb-tab" }, el("tr", {}, el("th", { text: "" }), el("th", { text: t("your Loadout") }),
      el("th", { text: t("from Coriolis") })), ...rows));
}

function others() {
  const rows = data.others.map((o) => el("div", { class: "small", text: t("{n} for {s}", { n: o.target_name || "?", s: ((o.type_name || "") + " " + (o.name || "")).trim() }) }));
  return el("div", { class: "tb-others" }, el("h3", { text: t("Targets of other ships") }), ...rows);
}

function unreadNote() {
  const u = (data.target && data.target.unread) || [];
  if (!u.length) return null;
  return el("details", { class: "tb-unread c-dim small" }, el("summary", { text: t("not read ({n})", { n: u.length }) }),
    ...u.map((x) => el("div", { text: x })));
}
