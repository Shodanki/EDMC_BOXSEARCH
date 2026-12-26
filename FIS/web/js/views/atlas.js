// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// ATLAS – everything found, of one kind, nearest first.
// Tabs: ring hotspots · body signals · materials picked up · finds on the
// ground. Second picker narrows to one kind, the search box filters system,
// body and name. Click a row: datasheet of the body (PLANET); rows without a
// known body open the system in a new tab. The small map is a top view of the
// hits around you (galactic x/z, ly).

import { getJSON, withToken } from "../api.js";
import { el, frame, fmt, copyText, C, alpha } from "../ui.js";
import { t, N_ } from "../i18n.js";

const TABS = [["rings", N_("RINGS")], ["signals", N_("SIGNALS")], ["materials", N_("MATERIALS")], ["finds", N_("FINDS")],
  ["bio", N_("BIOLOGY")], ["systems", N_("SYSTEMS")]];
// M6: the survey sphere's systems by state
const SYS_KIND = { unvisited: N_("not visited yet"), visited: N_("visited"), surveyed: N_("surveyed (FSS complete)"),
  only_us: N_("known to no online source"), absent: N_("checked - does not exist") };
const SYS_SHORT = { unvisited: N_("not visited"), visited: N_("visited"), surveyed: N_("surveyed"), absent: N_("does not exist") };
// M1: bodies with bio signals from all your journals - open first by default
const BIO_KIND = { open: N_("still open"), done: N_("all analysed") };
const FIND_KIND = { codex: N_("codex finds"), bio_analyse: N_("biology analysed"),
  settlement: N_("settlements"), screenshot: N_("screenshots / waypoints") };
const FIND_SHORT = { codex: N_("codex"), bio_analyse: N_("bio ✔"), settlement: N_("settlement"), screenshot: N_("screenshot") };
const TONE = { rings: C.amber, signals: C.cyan, materials: C.violet, finds: C.green, bio: "#C6FF4D", systems: C.cyan };

let root = null, ctxRef = null, list = null, info = null, cv = null, pick = null, search = null, tabBar = null, range = null,
  exportBar = null;
const RANGES = [25, 50, 100, 250, 500, 1000, 2000, 0];     // ly, 0 = everything
let state = { view: localStorage.getItem("fis.atlas.view") || "signals", kind: "", q: "",
  max: Number(localStorage.getItem("fis.atlas.max") || "0") };
let data = null, hover = -1, timer = null, dots = [], at = null;

export function mount(r, ctx) {
  root = r; ctxRef = ctx;
  root.classList.add("atlas-view");
  tabBar = el("div", { class: "at-tabs" });
  for (const [v, label] of TABS)
    tabBar.append(el("button", { "data-v": v, text: t(label), onclick: () => setView(v) }));
  pick = el("select", { class: "at-pick", onchange: () => { state.kind = pick.value; saveKind(); load(); } });
  range = el("select", { class: "at-pick at-range", title: t("only finds within this distance"),
    onchange: () => { state.max = Number(range.value); localStorage.setItem("fis.atlas.max", String(state.max)); load(); } },
    ...RANGES.map(r => el("option", { value: String(r), text: r ? "≤ " + fmt(r, 0) + " ly" : t("any distance") })));
  range.value = String(RANGES.includes(state.max) ? state.max : 0);
  search = el("input", { class: "at-search", type: "search", placeholder: t("search system, body, name …"),
    oninput: () => { clearTimeout(timer); timer = setTimeout(() => { state.q = search.value.trim(); load(); }, 250); } });
  info = el("div", { class: "at-info c-dim" });
  // M14: the survey sphere as a file
  exportBar = el("div", { class: "row-btns small", style: { display: "none" } },
    el("span", { class: "c-dim", text: t("export the survey sphere:") + " " }),
    el("a", { class: "btn", href: withToken("/api/survey/export?format=csv"), download: "", text: "CSV" }),
    el("a", { class: "btn", href: withToken("/api/survey/export?format=json"), download: "", text: "JSON" }));
  list = el("div", { class: "at-list scroll" });
  cv = el("canvas", { class: "at-map" });
  cv.addEventListener("mousemove", onMapMove);
  cv.addEventListener("mouseleave", () => { setHover(-1); });
  cv.addEventListener("click", () => { if (hover >= 0 && data) open(data.items[hover]); });
  new ResizeObserver(() => drawMap()).observe(cv);
  root.append(el("div", { class: "at-grid" },
    frame("ATLAS", "", [tabBar, el("div", { class: "at-bar" }, pick, range, search), exportBar, info, list], { cls: "at-main" }),
    frame(t("AROUND YOU"), t("top view · ly"), cv, { cls: "at-side" })));
}

export function update(ctx, reason) {
  if (!root) return;
  const here = ((ctx.store.live || {}).system || {}).id64;
  if (reason === "show") setView(state.view, true);
  else if (here && at && here !== at) load();          // a jump: the distances and the map are from here now
  at = here || at;
}

function saveKind() { localStorage.setItem("fis.atlas.kind." + state.view, state.kind); }

async function setView(v, keepQuery) {
  state.view = v;
  localStorage.setItem("fis.atlas.view", v);
  for (const b of tabBar.querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.v === v ? "true" : "false");
  const savedKind = localStorage.getItem("fis.atlas.kind." + v);
  state.kind = savedKind !== null ? savedKind : (v === "bio" ? "open" : "");
  if (!keepQuery) { state.q = ""; search.value = ""; }
  let kinds = [];
  try { kinds = (await getJSON("/api/atlas/kinds?view=" + v)).kinds || []; } catch (e) { kinds = []; }
  pick.replaceChildren(el("option", { value: "", text: t("(all)") }),
    ...kinds.map(k => el("option", { value: k.key,
      text: (v === "finds" && FIND_KIND[k.key] ? t(FIND_KIND[k.key]) : v === "bio" && BIO_KIND[k.key] ? t(BIO_KIND[k.key])
        : v === "systems" && SYS_KIND[k.key] ? t(SYS_KIND[k.key]) : k.label) + " (" + k.count + ")" })));
  exportBar.style.display = v === "systems" ? "" : "none";
  if (![...pick.options].some(o => o.value === state.kind)) state.kind = "";
  pick.value = state.kind;
  load();
}

async function load() {
  const qs = new URLSearchParams({ view: state.view, limit: "120" });
  if (state.kind) qs.set("kind", state.kind);
  if (state.q) qs.set("q", state.q);
  if (state.max) qs.set("max", String(state.max));
  try { data = await getJSON("/api/atlas?" + qs.toString()); } catch (e) { data = null; }
  render();
}

function where(it) {
  if (state.view === "finds") {
    // which kind of find, when the list shows all of them
    const kind = state.kind ? "" : t(FIND_SHORT[it.key] || it.key) + " · ";
    return kind + (it.lat !== null && it.lat !== undefined ? fmt(it.lat, 4) + " / " + fmt(it.lon, 4) : t("no position"));
  }
  if (state.view === "rings") return it.secondary ? secondaryNote(it) : (it.ring_class || "");
  if (state.view === "bio") {
    const parts = [];
    if (it.missing && it.missing.length) parts.push(t("to find: {g}", { g: it.missing.join(", ") }));
    // 4.11.1: seen in the codex, not sampled (Brain Trees: one signal, several species)
    if (it.open_species && it.open_species.length) parts.push(t("to sample: {g}", { g: it.open_species.join(", ") }));
    if (it.species && it.species.length) parts.push("✔ " + it.species.join(", "));
    if (it.codex_only && it.codex_only.length) parts.push(t("codex only: {g}", { g: it.codex_only.join(", ") }));
    return parts.join(" · ");
  }
  if (state.view === "materials") return it.category ? it.category + (it.last ? " · " + it.last : "") : (it.last || "");
  if (state.view === "systems") {
    const parts = [];
    if (it.bodies) parts.push(t("{n} bodies", { n: it.bodies }));
    if (it.key !== "absent") parts.push(it.only_us ? t("known to no online source") : it.sources.join(", "));
    return parts.join(" · ");
  }
  return "";
}

// user 20.12.2026: a ring where the material came only beside another hotspot
// (LTD primary, tritium secondary) - what your prospector and refinery saw there
function secondaryNote(it) {
  const parts = [t("primary: {h}", { h: (it.primary || []).join(", ") })];
  if (it.rocks) parts.push(t("in {k} of {n} rocks, Ø {p} %", { k: it.rocks, n: it.of_rocks, p: fmt(it.avg, 1) }));
  if (it.refined) parts.push(t("{t} t refined", { t: it.refined }));
  return parts.join(" · ");
}

function render() {
  list.replaceChildren();
  hover = -1;
  if (!data || !data.items.length) {
    info.textContent = "";
    const hint = { rings: N_("Map a ring with the DSS – its hotspots land here."),
      signals: N_("Scan bodies with the FSS / DSS – their signals land here."),
      materials: N_("Pick up materials – where you were lands here."),
      finds: N_("Land, log codex entries, sample or take a screenshot – the places land here."),
      systems: N_("Jump, plot routes and check names – the systems land here."),
      bio: N_("Scan bodies with the FSS / DSS – bodies with biological signals land here.") }[state.view];
    const why = !data ? t("No answer from the FIS server – open the tab again.") : state.q ? t("nothing matches “{q}”", { q: state.q })
      : state.max ? t("nothing within {n} ly – pick a larger distance", { n: fmt(state.max, 0) }) : t(hint);
    list.append(el("div", { class: "empty" }, why));
    drawMap(); return;
  }
  info.textContent = t("{n} of {total} · nearest first · click opens the datasheet", { n: data.items.length, total: data.total });
  if (data.secondary) info.textContent += " · " + t("{n} only secondary – no hotspot, far less yield", { n: data.secondary });
  if (data.totals) info.textContent += " · " + t("bio: {o} open signals on {b} bodies · {a} of {s} analysed",
    { o: data.totals.open, b: data.totals.bodies_open, a: data.totals.analysed, s: data.totals.signals });
  data.items.forEach((it, i) => {
    const row = el("div", { class: "at-row" + (it.secondary ? " at-sec" : ""), "data-i": i, onclick: () => open(it),
      onmouseenter: () => setHover(i), onmouseleave: () => setHover(-1) },
      el("span", { class: "at-d", text: it.dist_ly !== null && it.dist_ly !== undefined ? fmt(it.dist_ly, 1) + " ly" : "–" }),
      el("span", { class: "at-sys", text: it.system }),
      el("span", { class: "at-body c-cyan", text: it.body_short || "" }),
      el("span", { class: "at-lab" + (state.view === "bio" ? (it.open ? " c-amber" : " c-green")
        : state.view === "systems" ? (it.key === "surveyed" ? " c-green" : it.key === "visited" ? " c-cyan" : it.key === "absent" ? " c-dim" : " c-amber") : ""),
        text: state.view === "bio"
        ? (it.open ? t("{o} of {n} open", { o: it.open, n: it.signals }) : t("all {n} done", { n: it.signals }))
        : state.view === "systems" ? t(SYS_SHORT[it.key] || it.key) + (it.only_us ? " ★" : "")
        : it.secondary ? (it.label || "") + " · " + t("secondary – no hotspot")
        : (it.label || "") + (it.count > 1 ? " ×" + it.count : "") }),
      el("span", { class: "at-w c-dim", text: where(it), title: it.secondary ? where(it) : null }),
      el("button", { class: "at-copy", title: t("copy system name"), text: "⧉",
        onclick: (e) => { e.stopPropagation(); copy(it.system, e.target); } }));
    list.append(row);
  });
  drawMap();
}

function open(it) {
  if (!it || !it.id64) return;            // a name checked as not existing has no system to open
  if (it.body_id !== undefined && it.body_id !== null) ctxRef.select(it.id64, it.body_id, true);
  else window.open("/?system=" + it.id64 + "#tactical", "_blank");
}

function copy(text, btn) { return copyText(text, btn); }

function setHover(i) {
  if (i === hover) return;
  hover = i;
  for (const r of list.querySelectorAll(".at-row")) r.classList.toggle("hot", Number(r.dataset.i) === i);
  if (i >= 0) { const r = list.querySelector('.at-row[data-i="' + i + '"]'); if (r) r.scrollIntoView({ block: "nearest" }); }
  drawMap();
}

function onMapMove(e) {
  const rc = cv.getBoundingClientRect();
  const x = e.clientX - rc.left, y = e.clientY - rc.top;
  let best = -1, bd = 12 * 12;
  for (const d of dots) { const q = (d.x - x) ** 2 + (d.y - y) ** 2; if (q < bd) { bd = q; best = d.i; } }
  cv.style.cursor = best >= 0 ? "pointer" : "";
  setHover(best);
}

// TH8 (5.1.0) map styles: radar (standard, station: phosphor rings and spokes,
// glowing hits), scope (Federation classic: a bearing bezel), survey (Belt: a
// survey grid, hits as crosses), tactical (bridge: dashed rings, full axes,
// hits as diamonds), plain (next: as it was). Nothing moves.
const MAP_STYLE = { standard: "radar", station: "radar", console: "scope", industrial: "survey", bridge: "tactical" };

function mapGrid(g, style, m) {
  const { W, H, R, cx, cy, rings, scale } = m;
  g.fillStyle = C.dim; g.font = "10px monospace"; g.lineWidth = 1;
  g.strokeStyle = style === "radar" ? alpha("green", .30) : style === "plain" ? alpha("cyan", .14) : alpha("cyan", .22);
  g.setLineDash(style === "tactical" ? [4, 4] : []);
  if (style === "radar") {
    g.beginPath();
    for (let a = 0; a < 8; a++) { g.moveTo(cx, cy); g.lineTo(cx + R * Math.cos(a * Math.PI / 4), cy + R * Math.sin(a * Math.PI / 4)); }
    g.stroke();
  } else if (style === "survey") surveyGrid(g, W, H, cx, cy, rings.length ? scale(rings[0]) : R / 4);
  else if (style === "tactical") {
    g.beginPath(); g.moveTo(0, cy); g.lineTo(W, cy); g.moveTo(cx, 0); g.lineTo(cx, H); g.stroke();
  }
  for (const r of rings) {
    const rr = scale(r);
    g.beginPath(); g.arc(cx, cy, rr, 0, Math.PI * 2); g.stroke();
    g.fillText(fmt(r, 0) + " ly", cx + rr * 0.71 + 3, cy - rr * 0.71 - 3);
  }
  g.setLineDash([]);
  if (style === "scope") bezel(g, cx, cy, R);
}

// Federation classic: ticks every 10° round the edge, longer every 30°, the
// bearing from the core direction (000) clockwise
function bezel(g, cx, cy, R) {
  g.strokeStyle = alpha("amber", .55); g.fillStyle = C.amber;
  g.beginPath();
  for (let a = 0; a < 360; a += 10) {
    const r0 = R + (a % 30 ? 4 : 0), rad = (a - 90) * Math.PI / 180;
    g.moveTo(cx + r0 * Math.cos(rad), cy + r0 * Math.sin(rad)); g.lineTo(cx + (R + 9) * Math.cos(rad), cy + (R + 9) * Math.sin(rad));
  }
  g.stroke();
  g.textAlign = "center";
  for (const [a, txt] of [[0, "000"], [90, "090"], [180, "180"], [270, "270"]]) {
    const rad = (a - 90) * Math.PI / 180;
    g.fillText(txt, cx + (R - 10) * Math.cos(rad), cy + (R - 10) * Math.sin(rad) + 3);
  }
  g.textAlign = "start"; g.fillStyle = C.dim;
}

// Belt: a survey grid at the first range step, from the centre out
function surveyGrid(g, W, H, cx, cy, step) {
  if (!(step > 6)) return;
  const save = g.strokeStyle;
  g.strokeStyle = alpha("amber", .10);
  g.beginPath();
  for (let x = cx % step; x < W; x += step) { g.moveTo(x, 0); g.lineTo(x, H); }
  for (let y = cy % step; y < H; y += step) { g.moveTo(0, y); g.lineTo(W, y); }
  g.stroke();
  g.strokeStyle = save;
}

function mapHit(g, style, x, y, s) {
  g.beginPath();
  if (style === "survey") {
    g.lineWidth = 2; g.moveTo(x - s, y - s); g.lineTo(x + s, y + s); g.moveTo(x + s, y - s); g.lineTo(x - s, y + s); g.stroke(); g.lineWidth = 1;
  } else if (style === "tactical") {
    g.moveTo(x, y - s - 1); g.lineTo(x + s + 1, y); g.lineTo(x, y + s + 1); g.lineTo(x - s - 1, y); g.closePath(); g.fill();
  } else if (style === "scope") {
    g.arc(x, y, s, 0, Math.PI * 2); g.fill(); g.beginPath(); g.arc(x, y, s + 3, 0, Math.PI * 2); g.stroke();
  } else { g.arc(x, y, s, 0, Math.PI * 2); g.fill(); }
}

function drawMap() {
  if (!cv) return;
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = Math.max(1, W * dpr); cv.height = Math.max(1, H * dpr);
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  dots = [];
  if (W < 60 || H < 60) return;           // view hidden or too small
  const items = (data && data.items) || [];
  const pts = items.map((it, i) => ({ it, i })).filter(p => p.it.rel);
  const far = Math.max(10, ...pts.map(p => Math.hypot(p.it.rel[0], p.it.rel[2])));
  const maxd = state.max ? state.max : far;
  const R = Math.min(W, H) / 2 - 16, cx = W / 2, cy = H / 2;
  // linear within a chosen range; square-root for "any distance" (near finds
  // keep room, the far ones still fit)
  const sq = !state.max && far > 250;
  const scale = (d) => R * (sq ? Math.sqrt(d / maxd) : d / maxd);
  // TH8 (5.1.0): a map style per theme, all still (user 24.11.: the radar
  // also in standard; something of their own for the others; next as it was)
  const style = MAP_STYLE[document.documentElement.dataset.theme] || "plain";
  const rings = sq ? [25, 100, 250, 500, 1000, 2000, 5000, 10000, 20000].filter(r => r <= maxd * 1.05)
    : (() => { const st = maxd > 400 ? 200 : maxd > 150 ? 50 : maxd > 60 ? 25 : 10; const a = []; for (let r = st; r <= maxd * 1.05; r += st) a.push(r); return a; })();
  mapGrid(g, style, { W, H, R, cx, cy, rings, scale });
  g.beginPath(); g.moveTo(cx - 6, cy); g.lineTo(cx + 6, cy); g.moveTo(cx, cy - 6); g.lineTo(cx, cy + 6);
  g.strokeStyle = C.text; g.setLineDash([]); g.stroke();
  // hits: galactic x to the right, z up (towards the core)
  const col = style === "radar" ? C.green : TONE[state.view] || C.cyan;
  if (style === "radar") { g.shadowColor = C.green; g.shadowBlur = 6; }
  for (const p of pts) {
    const d = Math.hypot(p.it.rel[0], p.it.rel[2]) || 1e-9;
    const k = Math.min(scale(d), R + 4) / d;
    const x = cx + p.it.rel[0] * k, y = cy - p.it.rel[2] * k;
    dots.push({ x, y, i: p.i });
    const hot = p.i === hover;
    g.fillStyle = hot ? C.white : col; g.strokeStyle = hot ? C.white : col;
    g.globalAlpha = hot ? 1 : p.it.secondary ? 0.35 : 0.75;     // secondary: no hotspot, faint
    mapHit(g, style, x, y, hot ? 5 : p.it.secondary ? 2 : 3);
    if (hot) { g.fillStyle = C.white; g.font = "11px monospace"; g.fillText(p.it.system + (p.it.body_short ? " " + p.it.body_short : ""), x + 8, y - 6); }
  }
  g.globalAlpha = 1;
  g.shadowBlur = 0;
  g.fillStyle = C.dim; g.font = "10px monospace";
  g.fillText(t("you") + " +   " + t("core") + " ↑" + (sq ? "   " + t("√ scale") : ""), 8, H - 8);
}
