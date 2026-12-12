// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// COLONY CANDIDATES (5.3, Z2) – the systems you scanned that would make
// good colonies, scored from the plugin's own database (fis/colony.py):
// every point has a reason shown beside it. Filter and sort in the browser;
// a page of STATISTICS. Nothing is sent; "copy" only puts the name on the
// clipboard.

import { getJSON } from "../api.js";
import { el, frame, fmt, copyText } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { toolLinks } from "../toollinks.js";

let data = null, loading = false, failed = false;
const st = { q: "", near: false, minScore: 0, need: "", sort: "score", dir: -1 };

const WHY = {
  elw: N_("{n}× Earth-like"), ww: N_("{n}× water world"), aw: N_("{n}× ammonia world"), terra: N_("{n}× terraformable"),
  lifegg: N_("{n}× gas giant with life"), rings: N_("{n}× ringed planet"), belts: N_("{n}× belt"), bio: N_("{n}× bio"),
  geo: N_("{n}× geo"), land: N_("{n}× landable"), bodies: N_("{n}+ bodies"), scoop: N_("scoopable star"),
  near: N_("≤ {ly} ly to populated"),
};
const NEEDS = [["", N_("any")], ["worlds", N_("ELW / water / ammonia")], ["terra", N_("terraformable")],
  ["rings", N_("rings")], ["bio", N_("bio signals")]];
const NEED_KEYS = { worlds: ["elw", "ww", "aw"], terra: ["terra"], rings: ["rings", "belts"], bio: ["bio"] };

/** Loads once per visit of the page; `redraw` is the statistics view's render. */
function load(redraw) {
  if (loading) return;
  loading = true;
  getJSON("/api/colony").then((d) => { data = d; failed = false; }).catch(() => { failed = true; })
    .finally(() => { loading = false; redraw(); });
}

export function forget() { data = null; }

function keep(r) {
  if (st.q && !r.name.toLowerCase().includes(st.q)) return false;
  if (st.near && !r.within) return false;
  if (r.score < st.minScore) return false;
  return !st.need || r.reasons.some((x) => NEED_KEYS[st.need].includes(x.k));
}

const SORTS = {
  score: (r) => r.score, name: (r) => r.name.toLowerCase(), near: (r) => (r.near ? r.near.ly : 1e9),
  bodies: (r) => r.bodies,
};

function sorted(rows) {
  const f = SORTS[st.sort];
  return rows.slice().sort((a, b) => (f(a) < f(b) ? -1 : f(a) > f(b) ? 1 : 0) * st.dir);
}

function why(r, ly) {
  return el("span", { class: "col-why" }, ...r.reasons.map((x) => el("span", {
    class: "chip " + (x.k === "near" ? "c-green" : ["elw", "ww", "aw", "terra"].includes(x.k) ? "c-cyan" : ""),
    title: "+" + x.p, text: t(WHY[x.k], { n: x.k === "bodies" ? x.n * 3 : x.n, ly }) })));
}

function nearCell(r, ly) {
  if (!r.pos_known) return el("td", { class: "c-dim", text: t("position estimated") });
  if (!r.near) return el("td", { class: "c-dim", text: t("no populated system known") });
  return el("td", { class: "num " + (r.within ? "c-green" : "c-dim"),
    title: r.within ? t("within {ly} ly of {s}", { ly, s: r.near.name })
      : t("{s} is the nearest populated system you know - another one may be closer", { s: r.near.name }),
    text: (r.within ? "" : "≤ ") + fmt(r.near.ly, 1) + " ly" });
}

function head(redraw) {
  const th = (key, label, num) => el("th", { class: (num ? "num " : "") + "col-sort" + (st.sort === key ? " on" : ""),
    text: t(label) + (st.sort === key ? (st.dir < 0 ? " ▼" : " ▲") : ""),
    onclick: key ? () => { st.dir = st.sort === key ? -st.dir : (key === "name" || key === "near" ? 1 : -1); st.sort = key; redraw(); } : null });
  return el("tr", {}, th("name", N_("system")), th("score", N_("score"), true), th("", N_("why")),
    th("near", N_("nearest populated"), true), th("", N_("star")), th("bodies", N_("bodies"), true));
}

function controls(redraw) {
  const search = el("input", { type: "search", class: "lay-pick col-q", placeholder: t("filter system name"), value: st.q,
    oninput: (e) => { st.q = e.target.value.trim().toLowerCase(); redraw(true); } });
  const near = el("label", { class: "small" }, el("input", { type: "checkbox", checked: st.near || null,
    onchange: (e) => { st.near = e.target.checked; redraw(); } }), " " + t("only within {ly} ly", { ly: data.rule_ly }));
  const min = el("select", { class: "lay-pick", onchange: (e) => { st.minScore = Number(e.target.value); redraw(); } },
    ...[0, 20, 40, 60, 80].map((v) => el("option", { value: String(v), text: t("score ≥ {n}", { n: v }) })));
  min.value = String(st.minScore);
  const need = el("select", { class: "lay-pick", onchange: (e) => { st.need = e.target.value; redraw(); } },
    ...NEEDS.map(([v, l]) => el("option", { value: v, text: t(l) })));
  need.value = st.need;
  return el("div", { class: "gal-row col-ctl" }, search, min, need, near);
}

function table(rows) {
  const ly = data.rule_ly;
  return rows.map((r) => el("tr", {},
    el("td", {}, el("span", { text: r.name }), el("button", { class: "sh-copy", text: "⧉", title: t("copy system name"),
      onclick: (e) => copyText(r.name, e.currentTarget) })),
    el("td", { class: "num c-cyan", text: String(r.score) }),
    el("td", {}, why(r, ly)),
    nearCell(r, ly),
    el("td", { text: r.star || "–" }),
    el("td", { class: "num", text: r.scanned < r.bodies ? fmt(r.scanned, 0) + " / " + fmt(r.bodies, 0) : fmt(r.bodies, 0) })));
}

/** The frame for STATISTICS › COLONISATION. */
export function colonyFrame(redraw) {
  if (!data && !failed) {
    load(redraw);
    return frame(t("COLONY CANDIDATES"), "", el("div", { class: "c-dim", text: t("reading your scans …") }), { appear: false });
  }
  if (!data) return frame(t("COLONY CANDIDATES"), "", el("div", { class: "empty", text: t("No database.") }), { appear: false });
  const keepFocus = (focus) => { redraw(); if (focus) { const q = document.querySelector(".col-q"); if (q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); } } };
  const rows = sorted(data.rows.filter(keep));
  const body = data.rows.length
    ? el("div", { class: "scroll" }, el("table", { class: "mine-table col-table" }, head(keepFocus), ...table(rows)))
    : el("div", { class: "empty", text: t("No scanned system with anything worth a colony yet.") });
  const notes = [
    el("div", { class: "c-dim small", text: t("Only your own scans. Points: Earth-like 30, water or ammonia world 15, terraformable 8, gas giant with life 4, ringed planet 5, belt 2, bio 3, geo 2, landable 1, per 3 bodies 1, scoopable star 5, near 15 - each counted only a few times.") }),
    el("div", { class: "c-dim small", text: t("Near: the game lets you claim a system within about {ly} ly of a populated system (the figure the guides give; check in game). The plugin knows {n} populated systems - those you visited. A larger distance is only an upper bound; a system colonised since your visit still shows as free; permit locks are not known.",
      { ly: data.rule_ly, n: fmt(data.populated_known, 0) }) }),
    toolLinks("colony"),
  ];
  const tag = t("{a} of {b} systems", { a: fmt(rows.length, 0), b: fmt(data.total, 0) });
  return frame(t("COLONY CANDIDATES"), tag, [controls(keepFocus), body, ...notes], { cls: "st-card", appear: false });
}
