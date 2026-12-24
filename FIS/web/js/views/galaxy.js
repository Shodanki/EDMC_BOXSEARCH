// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// GALAXY – your way through the galaxy and the survey around it.
// Top view: galactic x to the right, z up (towards the core); y (height)
// shows in the tooltip. Layers can be switched; the path is coloured by age
// (old = violet, new = cyan). Wheel zooms at the cursor, drag pans, double
// click fits everything. The map starts on the focus - the current system, or
// the last one of the log - and a click moves the focus elsewhere; a double
// click (or "details") opens that system in SYSTEM in its own popup window.
// 2D | 3D: the same data in Three.js (galaxy3d.js), loaded on demand; if the
// CDN is not reachable the view stays 2D. The replay slider draws the path
// jump by jump, in both modes.

import { labels, hopMark } from "./mapkit.js";
import { failText, getJSON, postJSON } from "../api.js";
import { archiveLoading, archiveRetry, el, frame, fmt, withPopout, copyText, C, alpha, journalsLine, helpText, guideLink } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { oneWayText, hopReason, panelSweepParts, sweepIdleLine, sweepNextLine } from "./briefing.js";
import { HOP_LEVEL } from "./nexttiles.js";
import { loadReturnPoints, returnFrame } from "./returnpoints.js";

const LAYERS = [["path", N_("flight path")], ["carrier", N_("carrier")], ["systems", N_("systems")],
  ["boxels", N_("boxels")], ["spheres", N_("spheres")], ["finds", N_("finds")], ["navroute", N_("route")],
  ["corridor", N_("corridor")], ["nexthop", N_("next hop")],    // 5.1.0: NEXT HOP can be switched off (user 24.11.)
  ["regions", N_("regions")],                                   // SC3 (5.1.0): the codex regions' outlines
  ["cartography", N_("star chart nearby")]];                    // 5.6.0: 3D only, off until switched on
const SPANS = [[0, N_("all time")], [90, N_("90 days")], [30, N_("30 days")], [7, N_("7 days")], [1, N_("24 hours")]];
const MC = "abcdefgh";
// interface colours: C / alpha() from ui.js (theme tokens)
const FIND_COL = { guardian: C.blue, nonhuman: C.green, brain: C.violet };
const FIND_NAME = { guardian: N_("Guardian site"), nonhuman: N_("non-human site"), brain: N_("Brain Trees") };
const BOX_NAME = { closed: N_("closed"), open: N_("open"), unchecked: N_("never checked") };

function corridorText(tg) {
  const s = t("plot to {n} · {b} boxels never probed · ~{j} jumps", { n: tg.name, b: tg.boxels, j: tg.jumps });
  // FX5: the chance of a find at its end, learnt from n own visits
  return tg.odds ? s + " · " + t("find ~{p} % ({n})", { p: Math.round(tg.odds.p), n: tg.odds.n }) : s;
}

// on the map itself only what tells the targets apart; the whole sentence stands in the tooltip
function corridorShort(tg, i) {
  return i ? t("corridor {i}", { i: i + 1 }) + (tg.odds ? " · ~" + Math.round(tg.odds.p) + " %" : "")
    : tg.name + " · " + t("{b} boxels", { b: tg.boxels }) + (tg.odds ? " · ~" + Math.round(tg.odds.p) + " %" : "");
}
// NEXT HOP on the maps: the panel's best hops, i = their number there
function hopRows() { return (hop && hop.rows || []).slice(0, HOP_TOP).map((h, i) => Object.assign({ i }, h)).filter((h) => h.x !== undefined); }
// the first hop carries its name already: the focus on it writes no second one
function marked(name) { const h = on.nexthop !== false && hopRows()[0]; return !!h && h.i === 0 && h.name === name; }
function track(lab, pts) { for (let i = 1; i < pts.length; i++) lab.line(...toScreen(pts[i - 1].x, pts[i - 1].z), ...toScreen(pts[i].x, pts[i].z)); }
function hopText(h) { return h.name + " · " + (h.approx ? "~" : "") + fmt(h.ly, 1) + " ly" + (h.odds ? " · ~" + Math.round(h.odds.p) + " %" : ""); }

let root = null, cv = null, g = null, side = null, data = null, hover = null;
let view = { scale: null, cx: 0, cz: 0 };
let drag = null, picks = [];
const on = JSON.parse(localStorage.getItem("fis.gal.layers") || "null") ||
  { path: true, carrier: true, systems: true, boxels: true, spheres: true, finds: true, navroute: true };
// a layer added later (H3 #2 corridor) starts switched on, also with saved settings -
// except the star chart (5.6.0, user 20.12.): it loads its own data, so only by choice
for (const [k] of LAYERS) if (on[k] === undefined) on[k] = k !== "cartography";
let chartData = null, chartRoom = false;     // 5.6.0 STAR CHART NEARBY: /api/cartography, room view on
let days = Number(localStorage.getItem("fis.gal.days") || "0");
let mc = localStorage.getItem("fis.gal.mc") || "";
let mode = new URLSearchParams(location.search).has("2d") ? "2d" : (localStorage.getItem("fis.gal.mode") || "2d");
let g3 = null, g3load = null, ov = null, stage = null, replay = 1, playTimer = null;
let ui = {};                     // toolbar elements
let focus = null, focusMe = true;  // what the map turns around; focusMe: follows you

// TH8 (5.1.0): a colour between two theme tokens (0..1), with alpha
function mixRGBA(a, b, k, al) {
  const rgb = (tok) => { const n = parseInt(String(C[tok]).slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const x = rgb(a), y = rgb(b);
  return "rgba(" + x.map((v, i) => Math.round(v + (y[i] - v) * k)).join(",") + "," + al + ")";
}

export function mount(r) {
  root = r;
  root.classList.add("galaxy-view");
  cv = el("canvas", { class: "gal-map" });
  ov = el("canvas", { class: "gal-ov", style: { display: "none" } });
  stage = el("div", { class: "gal-stage" }, cv, ov);
  side = el("div", { class: "gal-side scroll" });
  // 20.12.2026: the layers sit right under the map they change, as switches with their colour
  ui.layers = el("div", { class: "gal-layerbar", role: "group", "aria-label": t("LAYERS") });
  root.append(el("div", { class: "gal-grid" }, withPopout(frame(t("GALAXY"), "", [tools(), stage, ui.layers], { cls: "gal-main", appear: false }), "galaxy"), side));
  g = cv.getContext("2d");
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const [wx, wz] = toWorld(e.offsetX, e.offsetY);
    view.scale *= e.deltaY < 0 ? 1.25 : 0.8;
    view.scale = Math.max(0.0005, Math.min(400, view.scale));
    const [nx, nz] = toWorld(e.offsetX, e.offsetY);       // keep the point under the cursor
    view.cx += wx - nx; view.cz += wz - nz; draw();
  }, { passive: false });
  cv.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, cx: view.cx, cz: view.cz, moved: false }; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener("pointermove", (e) => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      view.cx = drag.cx - dx / view.scale; view.cz = drag.cz + dy / view.scale; draw(); return;
    }
    const p = nearest(e.offsetX, e.offsetY);
    if (p !== hover) { hover = p; cv.style.cursor = p ? "pointer" : ""; draw(); }
  });
  cv.addEventListener("pointerup", (e) => {
    if (drag && !drag.moved) {
      const p = nearest(e.offsetX, e.offsetY, e.pointerType === "touch" ? 22 : 12);
      if (p) { hover = p; pickFocus(p); }
    }
    drag = null;
  });
  cv.addEventListener("dblclick", (e) => {
    const p = nearest(e.offsetX, e.offsetY, 14);
    if (p && p.id) openDetail(p.id); else { fit(); draw(); }
  });
  new ResizeObserver(() => draw()).observe(cv);
  if (mode === "3d") setMode("3d"); else applyMode();
}

// the detail view: SYSTEM alone in one popup window, pinned to that system
function openDetail(id) {
  if (!id) return;
  // 20.12.2026: in this window, with "back to GALAXY" to this very spot
  if (gctx && gctx.openSystem) { gctx.openSystem(id, "galaxy"); return; }
  const w = window.open(location.pathname + "?solo=tactical&system=" + id, "fis-detail", "popup,width=1280,height=860");
  if (w) w.focus();
}

// ------------------------------------------------------------ focus
function meFocus() { return data && data.you ? Object.assign({ kind: "you" }, data.you) : null; }
function fromPick(p) {
  if (p.kind === "system") return { kind: "system", name: p.s.n, id: p.s.id, x: p.s.x, y: p.s.y, z: p.s.z };
  if (p.kind === "jump") return { kind: "jump", name: p.p.name, id: p.p.id64, x: p.p.x, y: p.p.y, z: p.p.z, t: p.p.t };
  if (p.kind === "find") return { kind: "find", name: p.f.name, id: p.f.id, x: p.f.x, y: p.f.y, z: p.f.z, kinds: p.f.kinds };
  if (p.kind === "carrier") return { kind: "stop", name: p.c.name, id: p.c.id, x: p.c.x, y: p.c.y, z: p.c.z, t: p.c.t };
  if (p.kind === "carriernow") return carrierFocus();
  if (p.kind === "favcarrier") return { kind: "system", name: p.c.system, id: p.c.id, x: p.c.x, y: p.c.y, z: p.c.z };
  if (p.kind === "hop") return { kind: "system", name: p.h.name, id: p.h.id || null, x: p.h.x, y: p.h.y, z: p.h.z };
  if (p.kind === "corridor") return { kind: "system", name: p.tg.name, id: null, x: p.tg.x, y: p.tg.y, z: p.tg.z };
  if (p.kind === "chart") return { kind: "system", name: p.s.n, id: p.s.id, x: p.s.x, y: p.s.y, z: p.s.z };
  if (p.kind === "chartgap") return { kind: "system", name: p.q.n, id: null, x: p.q.x, y: p.q.y, z: p.q.z };
  return null;
}
function carrierFocus() {
  const c = data && data.carrier_now;
  return c ? { kind: "carrier", name: c.system, id: c.id, x: c.x, y: c.y, z: c.z, carrier: c } : null;
}
// "EAS NAME · system · since 3.11." and "-> target · 14:30" for a pending jump
function carrierTexts(c) {
  const when = c.expected ? t("expected there") : c.since ? t("since {d}", { d: new Date(c.since * 1000).toLocaleDateString() }) : "";
  const main = (c.name || t("carrier")) + (when ? " · " + when : "");
  const jump = c.jump ? t("jump to {s} · {t}", { s: c.jump.to, t: new Date(c.jump.departure * 1000).toLocaleString() }) : null;
  return [main, jump, when];
}
function pickFocus(p) {
  const f = fromPick(p);
  if (!f) return;
  const me = data.you && f.id && f.id === data.you.id;
  setFocus(me ? meFocus() : f, me);
}
function setFocus(f, me, opts = {}) {
  if (!f) return;
  focus = f; focusMe = !!me; hover = null;
  view.cx = f.x; view.cz = f.z;
  if (opts.zoom || view.scale === null) view.scale = 4;
  if (g3) g3.focusOn(f, { me: focusMe, instant: opts.instant, dist: opts.zoom ? g3.meDistance() : null });
  draw(); renderSide();
}

// ------------------------------------------------------------ toolbar: 2D | 3D, camera, replay
function tools() {
  const pick = (m) => () => { localStorage.setItem("fis.gal.mode", m); setMode(m); };
  ui.b2 = el("button", { text: "2D", onclick: pick("2d") });
  ui.b3 = el("button", { text: "3D", onclick: pick("3d") });
  ui.cams = el("span", { class: "gal-cams" },
    el("button", { text: t("above"), title: t("look down on the galactic plane"), onclick: () => g3 && g3.view("top") }),
    el("button", { text: t("side"), title: t("look along the galactic plane"), onclick: () => g3 && g3.view("side") }));
  ui.room = el("button", { text: "◉ " + t("room"), title: t("camera in your ship - drag to look around"), "aria-pressed": "false", onclick: goRoom });
  ui.play = el("button", { text: "▶", title: t("replay the flight path"), onclick: togglePlay });
  ui.slider = el("input", { type: "range", min: "0", max: "1000", value: "1000", class: "gal-replay",
    title: t("replay the flight path"), oninput: (e) => { stopPlay(); setReplay(Number(e.target.value) / 1000); } });
  ui.head = el("span", { class: "gal-head small c-dim" });
  ui.eng = el("span", { class: "gal-eng small c-dim" });
  const bar = el("div", { class: "gal-tools" }, el("span", { class: "gal-seg" }, ui.b2, ui.b3, ui.room), ui.cams, ui.play, ui.slider, ui.head, ui.eng);
  return bar;
}

// one click into the ship: 3D and the star chart come along when they are not on yet
async function goRoom() {
  if (g3 && g3.inRoom()) { g3.room(false); return; }
  if (!on.cartography) { on.cartography = true; localStorage.setItem("fis.gal.layers", JSON.stringify(on)); if (g3) g3.setLayers(on); }
  if (!view3d()) { localStorage.setItem("fis.gal.mode", "3d"); await setMode("3d"); }
  if (!g3) return;
  await loadChart();                       // always: with the layer off the last chart may be of another system
  if (!g3.room(true)) ui.head.textContent = t("no position yet");      // no star chart, no ship to sit in
  renderSide();
}

async function setMode(m) {
  mode = m;
  if (m !== "3d" && g3 && g3.inRoom()) g3.room(false);          // 2D has no room to sit in
  if (m === "3d" && !g3) {
    ui.eng.textContent = t("loading 3D …"); ui.eng.className = "gal-eng small c-dim";
    try {
      g3load = g3load || Promise.race([import("./galaxy3d.js"),
        new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), 30000))]);   // a tablet on Wi-Fi
      const mod = await g3load;
      if (!g3) {
        g3 = mod.createGalaxy3D(stage, ov, { t, label, carrierTexts, corridorText: corridorShort, hops: hopRows, hopText, range: () => hop && hop.range_ly, pick: pickFocus, open: (p) => openDetail(p.id),
          chart: () => chartData, roomChanged: (r) => { chartRoom = r; ui.room.setAttribute("aria-pressed", r ? "true" : "false"); renderSide(); } });
        chartText = null;                                     // a new map holds no chart yet
        if (on.cartography) loadChart().then(renderSide);      // fresh: in 2D it was not asked
        if (regionSegs) g3.setRegions(regionSegs, regions.labels, regions.names);
        else if (on.regions) loadRegions();
      }
      g3.setReplay(replay);
      if (data) { g3.setData(data, on); if (focus) g3.focusOn(focus, { me: focusMe, instant: true, dist: g3.meDistance() }); }
      ui.eng.textContent = "";
    } catch (err) {
      g3load = null; mode = "2d";
      ui.eng.textContent = t("2D · offline (Three.js not reachable)"); ui.eng.className = "gal-eng small c-amber";
    }
  } else if (m === "3d" && on.cartography) loadChart().then(renderSide);     // back in 3D: since then you may have jumped
  applyMode();
}

function applyMode() {
  const three = mode === "3d" && !!g3;
  ui.b2.setAttribute("aria-pressed", three ? "false" : "true");
  ui.b3.setAttribute("aria-pressed", three ? "true" : "false");
  ui.cams.style.display = three ? "" : "none";
  if (!cv) return;
  cv.style.display = three ? "none" : "";
  ov.style.display = three ? "" : "none";
  if (g3) { g3.canvas.style.display = three ? "" : "none"; if (three) g3.redraw(); }
  if (!three) draw();
  if (side && data) renderSide();
}

function view3d() { return mode === "3d" && g3; }
function refit(what) {
  if (what === "you") { setFocus(meFocus(), true, { zoom: true }); return; }
  if (view3d()) g3.view(what || "all"); else { fit(what); draw(); }
}

function setReplay(k) {
  replay = Math.max(0, Math.min(1, k));
  ui.slider.value = String(Math.round(replay * 1000));
  if (g3) g3.setReplay(replay);
  const h = head();
  ui.head.textContent = replay < 1 && h ? h.name + (h.t ? " · " + new Date(h.t * 1000).toLocaleDateString() : "") : "";
  if (!view3d()) draw();
}
function stopPlay() { if (playTimer) { clearInterval(playTimer); playTimer = null; ui.play.textContent = "▶"; } }
function togglePlay() {
  if (playTimer) { stopPlay(); return; }
  if (replay >= 1) setReplay(0);
  const start = performance.now(), k0 = replay;
  ui.play.textContent = "❚❚";
  playTimer = setInterval(() => {                       // the whole period in 20 s
    const k = k0 + (performance.now() - start) / 20000;
    setReplay(k);
    if (k >= 1) stopPlay();
  }, 50);
}
function head() {
  if (!data || !data.path.length) return null;
  return data.path[Math.round((data.path.length - 1) * replay)];
}

export async function update(ctx, reason) {
  if (!root) return;
  gctx = ctx;
  if (reason !== "show" && reason !== "data" && data) return;
  const qs = new URLSearchParams();
  if (days) qs.set("days", String(days));
  if (mc !== "") qs.set("mc", mc);
  const before = data && data.you ? data.you.id : null;
  try { data = await getJSON("/api/galaxy?" + qs.toString()); } catch (e) { data = null; }
  // F9 (5.4): while the journals are read the map comes from the database, your path and
  // carrier follow - empty layers until then, the FLIGHT LOG says "reading"
  if (archiveLoading(data)) data = Object.assign({}, data, { path: data.path || [], carrier: data.carrier || [] });
  if (archiveLoading(bioT)) loadBio();   // F9: asked again, the old box stays until the answer
  try { hop = await getJSON("/api/nexthop"); } catch (e) { hop = null; }
  // final review (5.4): NEXT HOP's dead end and refuel stop follow the journals too
  if (archiveLoading(data) || archiveLoading(hop)) archiveRetry("galaxy", () => { if (root && root.isConnected && (!gctx || gctx.store.view === "galaxy")) update(gctx, "data"); });
  try { way = await getJSON("/api/wayfinder"); } catch (e) { way = null; }      // WF3
  try { setMarks(await getJSON("/api/permitmarks")); } catch (e) { setMarks(null); }   // WF4
  await loadReturnPoints();                                                     // 5.3 RETURN POINTS
  if (data && g3) g3.setData(data, on);
  if (on.cartography && view3d()) await loadChart();                            // 5.6.0 STAR CHART: a 3D layer
  // start on the focus (you, or the last system of the log); while it is
  // you, it follows your jumps
  if (data && (!focus || (focusMe && data.you && data.you.id !== before))) {
    const first = !focus;
    setFocus(meFocus() || focus, true, { zoom: first, instant: first });
  } else if (data && view.scale === null) setFocus(focusMe ? meFocus() || focus : focus, focusMe, { zoom: true, instant: true });
  if (replay < 1) setReplay(replay);
  renderSide(); draw();
}

// ------------------------------------------------------------ geometry
function size() { return [cv.clientWidth || 1, cv.clientHeight || 1]; }
function toScreen(x, z) { const [W, H] = size(); return [W / 2 + (x - view.cx) * view.scale, H / 2 - (z - view.cz) * view.scale]; }
function toWorld(px, py) { const [W, H] = size(); return [view.cx + (px - W / 2) / view.scale, view.cz - (py - H / 2) / view.scale]; }

function fit(what) {
  if (!data) return;
  let pts = [];
  if (what === "you" && data.you) { view.cx = data.you.x; view.cz = data.you.z; view.scale = 4; return; }
  if (what === "sphere" && data.active) {
    const [W, H] = size(); view.cx = data.active.x; view.cz = data.active.z;
    view.scale = Math.min(W, H) / (data.active.r * 2.6); return;
  }
  pts = data.path.map(p => [p.x, p.z]);
  if (data.you) pts.push([data.you.x, data.you.z]);
  for (const s of data.spheres) pts.push([s.x - s.r, s.z - s.r], [s.x + s.r, s.z + s.r]);
  if (!pts.length) pts = data.systems.map(s => [s.x, s.z]);
  if (!pts.length) { view.cx = 0; view.cz = 0; view.scale = 0.05; return; }
  const xs = pts.map(p => p[0]), zs = pts.map(p => p[1]);
  const [W, H] = size();
  const w = Math.max(20, Math.max(...xs) - Math.min(...xs)), h = Math.max(20, Math.max(...zs) - Math.min(...zs));
  view.cx = (Math.max(...xs) + Math.min(...xs)) / 2; view.cz = (Math.max(...zs) + Math.min(...zs)) / 2;
  view.scale = Math.min(W / (w * 1.15), H / (h * 1.15));
}

function nearest(px, py, rad = 12) {
  let best = null, bd = rad * rad;
  // later = drawn on top: wins a tie
  for (const p of picks) { const d = (p.sx - px) ** 2 + (p.sy - py) ** 2; if (d <= bd) { bd = d; best = p; } }
  return best;
}

function niceStep(ly) { const p = Math.pow(10, Math.floor(Math.log10(ly))); for (const k of [1, 2, 5, 10]) if (k * p >= ly) return k * p; return 10 * p; }

// ------------------------------------------------------------ drawing
function draw() {
  if (!cv) return;
  const dpr = window.devicePixelRatio || 1, [W, H] = size();
  cv.width = Math.max(1, W * dpr); cv.height = Math.max(1, H * dpr);
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  picks = [];
  if (!data || W < 40 || H < 40 || view3d()) return;
  if (view.scale === null) fit();
  const vis = (x, z, m = 20) => { const [sx, sy] = toScreen(x, z); return sx > -m && sx < W + m && sy > -m && sy < H + m; };
  const lab = labels(g, W, H);                       // all names of the frame, placed without lying on each other
  // grid
  const step = niceStep(90 / view.scale);
  const [x0, z1] = toWorld(0, 0), [x1, z0] = toWorld(W, H);
  g.strokeStyle = alpha("cyan", .07); g.lineWidth = 1; g.beginPath();
  for (let x = Math.floor(x0 / step) * step; x <= x1; x += step) { const [sx] = toScreen(x, 0); g.moveTo(sx, 0); g.lineTo(sx, H); }
  for (let z = Math.floor(z0 / step) * step; z <= z1; z += step) { const [, sy] = toScreen(0, z); g.moveTo(0, sy); g.lineTo(W, sy); }
  g.stroke();
  if (on.regions) drawRegions(W, H);
  // boxels of the active sphere
  if (on.boxels && data.boxels.length && data.boxel_size) {
    // seen from above, the boxels of one column (different heights) lie on
    // top of each other: one square per column, coloured by its share of
    // closed / open boxels, "closed/total" written in when there is room
    const s = data.boxel_size * view.scale;
    const cols = new Map();
    for (const b of data.boxels) {
      const k = b.x + "," + b.z;
      let c = cols.get(k);
      if (!c) { c = { x: b.x, z: b.z, closed: 0, open: 0, unchecked: 0, list: [] }; cols.set(k, c); }
      c[b.status]++; c.list.push(b);
    }
    for (const c of cols.values()) {
      if (!vis(c.x, c.z, s)) continue;
      const [sx, sy] = toScreen(c.x, c.z), n = c.list.length;
      const gF = c.closed / n, aF = c.open / n;
      // TH8 (5.1.0): the theme's green and amber, not standard's fixed values
      if (gF) { g.fillStyle = alpha("green", (.08 + .32 * gF).toFixed(3)); g.fillRect(sx - s / 2, sy - s / 2, s, s); }
      if (aF) { g.fillStyle = alpha("amber", (.03 + .11 * aF).toFixed(3)); g.fillRect(sx - s / 2, sy - s / 2, s, s); }
      g.strokeStyle = c.open ? alpha("amber", .22) : c.closed === n ? alpha("green", .5) : alpha("dim", .22);
      g.lineWidth = 1; g.strokeRect(sx - s / 2 + .5, sy - s / 2 + .5, s - 1, s - 1);
      if (s > 34 && c.closed) { g.fillStyle = c.closed === n ? C.green : c.open ? C.amber : C.dim; g.font = "10px monospace"; g.fillText(c.closed + "/" + n, sx - s / 2 + 4, sy + s / 2 - 4); }
      if (s > 10) picks.push({ sx, sy, kind: "boxel", c });
    }
  }
  // spheres
  if (on.spheres) {
    for (const sp of data.spheres) {
      const act = data.active && Math.abs(sp.x - data.active.x) < .01 && Math.abs(sp.z - data.active.z) < .01;
      const [sx, sy] = toScreen(sp.x, sp.z);
      g.setLineDash(act ? [] : [5, 5]); g.strokeStyle = act ? C.cyan : alpha("cyan", .4); g.lineWidth = act ? 1.6 : 1;
      g.beginPath(); g.arc(sx, sy, sp.r * view.scale, 0, Math.PI * 2); g.stroke(); g.setLineDash([]);
      lab.add(sx + sp.r * view.scale * .71, sy - sp.r * view.scale * .71, sp.label, { colour: act ? C.cyan : C.dim, rank: act ? 4 : 0, gap: 6 });
    }
  }
  // systems
  if (on.systems) {
    const small = view.scale < 1.2;
    for (const s of data.systems) {
      if (!s.v && small) continue;                 // far out: only where you have been
      if (!vis(s.x, s.z)) continue;
      const [sx, sy] = toScreen(s.x, s.z);
      g.fillStyle = s.u ? C.violet : s.v ? (s.f ? C.green : alpha("green", .6)) : alpha("dim", .45);
      const r = s.v ? 2.2 : 1.3;
      g.beginPath(); g.arc(sx, sy, r, 0, Math.PI * 2); g.fill();
      if (permitMark(s.n, s.id)) {                // WF4: own permit mark - an amber box with a slash
        const q = r + 3;
        g.strokeStyle = alpha("amber", .85); g.lineWidth = 1;
        g.strokeRect(sx - q + .5, sy - q + .5, 2 * q - 1, 2 * q - 1);
        g.beginPath(); g.moveTo(sx - q, sy + q); g.lineTo(sx + q, sy - q); g.stroke();
      }
      picks.push({ sx, sy, kind: "system", s, id: s.id });
    }
  }
  // carrier path
  if (on.carrier && data.carrier.length) {
    if (data.carrier.length > 1) {
      g.strokeStyle = alpha("amber", .75); g.lineWidth = 1.2; g.setLineDash([2, 4]); g.beginPath();
      data.carrier.forEach((c, i) => { const [sx, sy] = toScreen(c.x, c.z); i ? g.lineTo(sx, sy) : g.moveTo(sx, sy); });
      g.stroke(); g.setLineDash([]); track(lab, data.carrier);
    }
    for (const c of data.carrier) { const [sx, sy] = toScreen(c.x, c.z); g.fillStyle = C.amber; g.fillRect(sx - 2.5, sy - 2.5, 5, 5); picks.push({ sx, sy, kind: "carrier", c, id: c.id }); }
  }
  // flight path, coloured by age
  if (on.path && data.path.length > 1) {
    const t0 = data.path[0].t || 0, t1 = data.path[data.path.length - 1].t || 1, span = Math.max(1, t1 - t0);
    g.lineWidth = 1.3;
    const last = Math.round((data.path.length - 1) * replay);
    for (let i = 1; i <= last; i++) {
      const a = data.path[i - 1], b = data.path[i];
      if (b.kind === "login" && Math.hypot(b.x - a.x, b.z - a.z) > 100) continue;   // other session, no flight
      const k = ((b.t || t0) - t0) / span;
      g.strokeStyle = mixRGBA("violet", "cyan", k, .35 + .6 * k);   // old flights violet, new ones the accent
      const [ax, ay] = toScreen(a.x, a.z), [bx, by] = toScreen(b.x, b.z);
      g.beginPath(); g.moveTo(ax, ay); g.lineTo(bx, by); g.stroke(); lab.line(ax, ay, bx, by);
    }
    data.path.forEach((p, i) => { if (i > last) return; const [sx, sy] = toScreen(p.x, p.z); picks.push({ sx, sy, kind: "jump", p, id: p.id64 }); });
    if (replay < 1) {                       // replay head
      const [sx, sy] = toScreen(data.path[last].x, data.path[last].z);
      g.strokeStyle = C.white; g.lineWidth = 1.5; g.beginPath(); g.arc(sx, sy, 6, 0, Math.PI * 2); g.stroke();
    }
  }
  // finds
  if (on.finds) {
    for (const f of data.finds) {
      if (!vis(f.x, f.z)) continue;
      const [sx, sy] = toScreen(f.x, f.z);
      f.kinds.forEach((k, i) => { g.fillStyle = FIND_COL[k] || C.text; g.font = "13px monospace"; g.fillText("◆", sx - 5 + i * 9, sy - 6); });
      picks.push({ sx, sy, kind: "find", f, id: f.id });
    }
  }
  // H3 #2: where to plot - the plugin's suggestion through unprobed boxels
  if (on.corridor !== false && data.corridor) {
    const cr = data.corridor, [fx, fy] = toScreen(cr.from.x, cr.from.z);
    cr.targets.forEach((tg, i) => {
      const [tx, ty] = toScreen(tg.x, tg.z);
      const w = Math.max(2, Math.min(40, 2 * (cr.half || 10) * view.scale));
      g.strokeStyle = alpha("violet", i ? .07 : .14); g.lineWidth = w; g.lineCap = "round";
      g.beginPath(); g.moveTo(fx, fy); g.lineTo(tx, ty); g.stroke(); g.lineCap = "butt";
      g.strokeStyle = alpha("violet", i ? .45 : .9); g.lineWidth = 1.2; g.setLineDash([3, 5]);
      g.beginPath(); g.moveTo(fx, fy); g.lineTo(tx, ty); g.stroke(); g.setLineDash([]); lab.line(fx, fy, tx, ty);
      lab.add(tx, ty, corridorShort(tg, i), { colour: i ? alpha("violet", .75) : C.violet, rank: i ? 1 : 5 });
      picks.push({ sx: tx, sy: ty, kind: "corridor", tg });
    });
  }
  // NEXT HOP on the map: the panel's best hops with the same numbers
  if (on.nexthop !== false && view.scale > 1.2) for (const h of hopRows().reverse()) {
    const [hx, hy] = toScreen(h.x, h.z);
    if (!h.i && data.you) { const [ax, ay] = toScreen(data.you.x, data.you.z); g.strokeStyle = alpha("green", .7); g.lineWidth = 1.5; g.setLineDash([5, 4]); g.beginPath(); g.moveTo(ax, ay); g.lineTo(hx, hy); g.stroke(); g.setLineDash([]); lab.line(ax, ay, hx, hy); }
    hopMark(g, hx, hy, h.i, 9);
    lab.block(hx - 10, hy - 18, hx + 22, hy + 10);
    if (!h.i) lab.add(hx, hy, hopText(h), { colour: C.green, rank: 9, gap: 15, size: 13, bold: true, must: true });
    picks.push({ sx: hx, sy: hy, kind: "hop", h, id: h.id || null });
  }
  // plotted route
  if (on.navroute && data.navroute.length > 1) {
    g.strokeStyle = C.amber; g.lineWidth = 1.5; g.setLineDash([6, 4]); g.beginPath();
    data.navroute.forEach((h, i) => { const [sx, sy] = toScreen(h.x, h.z); i ? g.lineTo(sx, sy) : g.moveTo(sx, sy); });
    g.stroke(); g.setLineDash([]); track(lab, data.navroute);
  }
  // Sol: in view a point, otherwise an arrow at the edge
  const [solx, soly] = toScreen(0, 0);
  g.font = "11px monospace";
  if (solx > 0 && solx < W && soly > 0 && soly < H) { g.fillStyle = "#FFF4E8"; g.beginPath(); g.arc(solx, soly, 3, 0, Math.PI * 2); g.fill(); lab.add(solx, soly, "Sol", { colour: "#FFF4E8", rank: 2, gap: 6 }); }
  else {
    const ang = Math.atan2(soly - H / 2, solx - W / 2), ex = W / 2 + Math.cos(ang) * (W / 2 - 24), ey = H / 2 + Math.sin(ang) * (H / 2 - 24);
    g.fillStyle = C.dim; g.save(); g.translate(ex, ey); g.rotate(ang); g.beginPath(); g.moveTo(8, 0); g.lineTo(-6, -5); g.lineTo(-6, 5); g.closePath(); g.fill(); g.restore();
    const d = data.you ? Math.hypot(data.you.x, data.you.y, data.you.z) : null;
    g.fillText("Sol" + (d ? " " + fmt(d, 0) + " ly" : ""), ex + (Math.cos(ang) > 0 ? -70 : 10), ey + (Math.sin(ang) > 0 ? -10 : 16));
  }
  // the carrier where it is now (hull with bridge), and a jump still to come
  if (on.carrier && data.carrier_now) {
    const cn = data.carrier_now, [main, jump] = carrierTexts(cn);
    const [sx, sy] = toScreen(cn.x, cn.z);
    if (jump && cn.jump.x !== undefined) {
      const [jx, jy] = toScreen(cn.jump.x, cn.jump.z);
      g.strokeStyle = C.amber; g.lineWidth = 1.5; g.setLineDash([6, 4]);
      g.beginPath(); g.moveTo(sx, sy); g.lineTo(jx, jy); g.stroke(); g.setLineDash([]); lab.line(sx, sy, jx, jy);
      g.beginPath(); g.arc(jx, jy, 6, 0, Math.PI * 2); g.stroke();
      lab.add(jx, jy, jump, { colour: C.amber, rank: 6 });
    }
    g.fillStyle = alpha("panel", .9); g.strokeStyle = C.amber; g.lineWidth = 1.5;
    g.fillRect(sx - 9, sy - 3, 18, 7); g.strokeRect(sx - 9, sy - 3, 18, 7);
    g.fillStyle = C.amber; g.fillRect(sx + 2, sy - 8, 4, 5);
    lab.add(sx, sy, main, { colour: C.amber, rank: 6, gap: 13 });
    picks.push({ sx, sy, kind: "carriernow", c: cn, id: cn.id });
  }
  // K4: favourite carriers at their last known position - a star
  if (on.carrier && data.fav_carriers) {
    g.font = "13px monospace"; g.fillStyle = C.amber;
    for (const f of data.fav_carriers) {
      const [sx, sy] = toScreen(f.x, f.z);
      g.fillText("★", sx - 5, sy + 5);
      picks.push({ sx, sy, kind: "favcarrier", c: f, id: f.id });
    }
  }
  // you
  if (data.you) {
    const [sx, sy] = toScreen(data.you.x, data.you.z);
    g.strokeStyle = C.white; g.lineWidth = 1.5;
    g.beginPath(); g.arc(sx, sy, 7, 0, Math.PI * 2); g.moveTo(sx - 11, sy); g.lineTo(sx + 11, sy); g.moveTo(sx, sy - 11); g.lineTo(sx, sy + 11); g.stroke();
    lab.block(sx - 9, sy - 9, sx + 9, sy + 9);
  }
  // the focus, when it is not you: amber ring and name
  if (focus && !focusMe) {
    const [sx, sy] = toScreen(focus.x, focus.z);
    g.strokeStyle = C.amber; g.lineWidth = 1.5; g.beginPath(); g.arc(sx, sy, 9, 0, Math.PI * 2); g.stroke();
    if (focus.kind !== "carrier" && !marked(focus.name)) lab.add(sx, sy, focus.name, { colour: C.amber, rank: 7, gap: 13 });
  }
  lab.draw();
  // hover label
  if (hover) {
    const txt = label(hover);
    g.font = "12px monospace"; const w = g.measureText(txt).width + 10;
    const x = Math.min(W - w - 4, hover.sx + 10), y = Math.max(16, hover.sy - 12);
    g.fillStyle = alpha("panel", .88); g.fillRect(x, y - 13, w, 18);
    g.strokeStyle = alpha("cyan", .4); g.strokeRect(x, y - 13, w, 18);
    g.fillStyle = C.text; g.fillText(txt, x + 5, y);
  }
  // scale bar
  const bar = niceStep(120 / view.scale);
  g.fillStyle = C.dim; g.font = "11px monospace";
  g.fillRect(12, H - 14, bar * view.scale, 2);
  g.fillText(fmt(bar, 0) + " ly   ↑ " + t("core"), 12, H - 20);
}

function label(p) {
  const y = (o) => " · y " + fmt(o.y, 0);
  if (p.kind === "system") return p.s.n + y(p.s) + (p.s.u ? " · " + t("only known to us") : p.s.v ? " · " + t("visited") : "");
  if (p.kind === "jump") return p.p.name + y(p.p) + (p.p.t ? " · " + new Date(p.p.t * 1000).toLocaleDateString() : "");
  if (p.kind === "carrier") return t("carrier") + ": " + p.c.name + (p.c.t ? " · " + new Date(p.c.t * 1000).toLocaleDateString() : "");
  if (p.kind === "carriernow") return p.c.system + " · " + carrierTexts(p.c)[0];
  if (p.kind === "favcarrier") return "★ " + [p.c.name, p.c.callsign].filter(Boolean).join(" ") + " · " + (p.c.system || "?")
    + (p.c.ts ? " · " + t("last seen {d}", { d: String(p.c.ts).slice(0, 10) }) : "");
  if (p.kind === "find") return p.f.name + " · " + p.f.kinds.map(k => t(FIND_NAME[k] || k)).join(", ");
  if (p.kind === "hop") return (p.h.i + 1) + " · " + hopText(p.h) + (p.h.star_class ? " · " + p.h.star_class : "") + (hopReason(p.h) ? " · " + hopReason(p.h) : "");
  if (p.kind === "corridor") return corridorText(p.tg);
  if (p.kind === "chart") return p.s.n + (p.s.star ? " · " + p.s.star : "") + " · " + t(CHART_LEVEL[p.s.level]) + " · " + fmt(p.s.ly, 1) + " ly";
  if (p.kind === "chartgap") return p.q.n + " · " + (p.q.kind === "gap" ? t("number missing in a known boxel") : t("next number after the highest"))
    + " · " + fmt(p.q.ly, 1) + " ly";
  if (p.kind === "boxel") {
    const keys = p.c.list.filter(b => b.key).map(b => b.key);
    return (keys[0] || t("boxel")) + (keys.length > 1 ? " +" + (keys.length - 1) : "") + " · "
      + t("{c} closed · {o} open · {u} never checked", { c: p.c.closed, o: p.c.open, u: p.c.unchecked });
  }
  return "";
}

// ------------------------------------------------------------ side panel
// WF3 (5.2.0, user 05.12.): WAYFINDER only by choice - choose a goal (the
// focus on the map, the own carrier, or out of the region), switch it on;
// it drives the overlay lines, NEXT HOP, the fuel stop and the panel sweep,
// and goes off by hand or by itself at the goal. Picks without a route only
// give a hint here. Nothing goes to the game.
let way = null, gctx = null;
// 5.5: why the CORRIDOR switch shows nothing most of the time
const CORRIDOR_TIP = N_("The plugin suggests a plot target through unprobed boxels while a survey sphere is active; the corridor shows that suggestion for 24 hours.");
const WAY_TIP = N_("experimental - relies on the cockpit NAV panel; galaxy map blocked regions");
async function setWayfinder(body, btn, msg) {
  btn.disabled = true;
  try {
    way = await postJSON("/api/wayfinder", body);
    try { hop = await getJSON("/api/nexthop"); } catch (e) { hop = null; }
    try { way = await getJSON("/api/wayfinder"); } catch (e) { /* keep the answer */ }
    renderSide();
    if (gctx) gctx.refresh("ship");               // the header shows WAYFINDER at once
  } catch (e) {
    msg.textContent = " " + failText(e, "not sent: {e}");
    btn.disabled = false;
  }
}
// WF4 (user 05.12.): the commander's own permit marks - "the galaxy map shows
// permit here" for a system or its whole sector, kept apart from real permits
// (EDDiscovery); shading on the map, NEXT HOP and the probes respect them
let pm = { marks: [], text: "" }, pmIdx = { ids: new Set(), names: new Set(), sectors: new Set() };
const SECTOR_RE = /^(.*\S) [A-Za-z]{2}-[A-Za-z] [a-hA-H](?:\d+-)?\d+$/;
function sectorOf(n) { const m = SECTOR_RE.exec(String(n || "")); return m ? m[1] : null; }
function setMarks(got) {
  pm = got && Array.isArray(got.marks) ? got : { marks: [], text: "" };
  pmIdx = { ids: new Set(), names: new Set(), sectors: new Set() };
  for (const m of pm.marks) {
    if (m.scope === "sector" && m.sector) pmIdx.sectors.add(m.sector.toLowerCase());
    else { pmIdx.names.add(String(m.name).toLowerCase()); if (m.id64) pmIdx.ids.add(String(m.id64)); }
  }
}
function permitMark(name, id) {
  if (!pm.marks.length) return null;
  if ((id && pmIdx.ids.has(String(id))) || pmIdx.names.has(String(name || "").toLowerCase())) return "system";
  const s = sectorOf(name);
  return s && pmIdx.sectors.has(s.toLowerCase()) ? "sector" : null;
}
async function setMark(body, btn, msg) {
  btn.disabled = true;
  try {
    setMarks(await postJSON("/api/permitmarks", body));
    try { hop = await getJSON("/api/nexthop"); } catch (e) { hop = null; }
    draw(); renderSide();
  } catch (e) {
    msg.textContent = " " + t("not sent: {e}", { e: e.message || e });
    btn.disabled = false;
  }
}
function permitParts(msg) {
  // never the system you are in: you are there, so it is not locked (user 05.12.)
  const f = focus && !focusMe && focus.name && focus.name !== "?" && !(data.you && focus.id && focus.id === data.you.id) ? focus : null;
  const out = [el("div", { class: "gal-sub c-dim", text: t("OWN PERMIT MARKS") })];
  if (!f) out.push(el("div", { class: "c-dim small", text: t("Click another system on the map - or select it in the NAV panel and report it in the BRIEFING. The system you are in is never locked.") }));
  if (f) {
    const mark = permitMark(f.name, f.id), sec = sectorOf(f.name);
    if (mark) {
      out.push(el("div", { class: "c-amber", text: mark === "sector"
        ? t("Own mark: the galaxy map shows permit in sector {s} - reachable through the NAV panel", { s: sec })
        : t("Own mark: the galaxy map shows permit at {n} - reachable through the NAV panel", { n: f.name }) }));
      const undo = el("button", { text: t("Undo mark") });
      undo.onclick = () => setMark({ action: "remove", name: f.name, id64: f.id || null }, undo, msg);
      out.push(el("div", { class: "row-btns" }, undo));
    } else {
      const one = el("button", { text: t("Galaxy map shows permit here"), title: t("{n}: an own mark, not a real permit", { n: f.name }) });
      one.onclick = () => setMark({ action: "add", scope: "system", name: f.name, id64: f.id || null, pos: [f.x, f.y, f.z] }, one, msg);
      const btns = [one];
      if (sec) {
        const all = el("button", { text: t("… the whole sector {s}", { s: sec }) });
        all.onclick = () => setMark({ action: "add", scope: "sector", name: f.name, id64: f.id || null, pos: [f.x, f.y, f.z] }, all, msg);
        btns.push(all);
      }
      out.push(el("div", { class: "row-btns" }, ...btns));
    }
  }
  if (pm.marks.length) {
    const cp = el("button", { text: t("Copy list ({n}) for a bug report", { n: pm.marks.length }),
      title: t("names, system addresses and dates as text - you file the report, nothing is sent") });
    cp.onclick = (e) => copyText(pm.text, e.currentTarget);
    out.push(el("div", { class: "row-btns" }, cp));
  }
  out.push(el("div", { class: "c-dim small", text: t("Real permits come from EDDiscovery and are never marked here.") }));
  return out;
}
function focusGoal(f) {
  return { kind: f.kind === "carrier" ? "carrier" : "system", name: f.name, id64: f.id || null, pos: [f.x, f.y, f.z] };
}
// N4 (5.6.0, user 20.12.2026): the NAV panel sweep as a standard step of the sphere
function sphereSweep() {
  const ps = way && way.panel_sweep;
  if (!ps || (way && way.active)) return [];              // with WAYFINDER on, its own frame shows the sweep
  const idle = sweepIdleLine(ps), nx = sweepNextLine(ps);
  const parts = ps.active && ps.sphere ? panelSweepParts(ps) : idle ? [idle] : [];
  const out = parts.length ? [el("div", { class: "gal-sub c-cyan", text: t("PANEL SWEEP") }), ...parts] : [];
  if (nx) out.push(nx);
  return out;
}
function wayFrame() {
  const msg = el("span", { class: "c-dim small" });
  const parts = [];
  if (way.active) {
    const g = way.goal || {};
    const goal = g.kind === "region" ? t("out of the region") : (g.name || "?");
    const r = hop && hop.range_ly ? fmt(hop.range_ly, 1) : "20";
    parts.push(el("div", { class: "c-amber", text: t("ON · goal {g} · NAV panel up to {r} ly", { g: goal, r }) }));
    const off = el("button", { text: t("Deactivate Wayfinder navigation") });
    off.onclick = () => setWayfinder({ action: "off" }, off, msg);
    parts.push(el("div", { class: "row-btns" }, off, msg));
    if (way.panel_sweep && way.panel_sweep.active) parts.push(...panelSweepParts(way.panel_sweep));
  } else {
    if (way.note === "reached") parts.push(el("div", { class: "c-green", text: t("Goal reached – Wayfinder off") }));
    if (way.blocked) parts.push(el("div", { class: "c-amber", text: t("The galaxy map seems to select nothing here (picks without a route). Choose a goal and switch WAYFINDER on.") }));
    else if (data.you && permitMark(data.you.name, data.you.id)) parts.push(el("div", { class: "c-amber", text: t("Own permit mark here - switch WAYFINDER on?") }));
    const f = focus && !focusMe && focus.name && focus.name !== "?" ? focus : null;
    const on = el("button", { class: "btn-primary", text: f ? t("Activate Wayfinder navigation → {n}", { n: f.name }) : t("Activate Wayfinder navigation"),
      disabled: f ? null : true, title: f ? "" : t("choose the goal first: click a system on the map") });
    on.onclick = () => setWayfinder({ action: "on", goal: focusGoal(f) }, on, msg);
    const btns = [on];
    if (data.carrier_now && (!f || f.kind !== "carrier")) {
      const cb = el("button", { text: t("→ own carrier") });
      cb.onclick = () => setWayfinder({ action: "on", goal: focusGoal(carrierFocus()) }, cb, msg);
      btns.push(cb);
    }
    const rb = el("button", { text: t("→ out of the region") });
    rb.onclick = () => setWayfinder({ action: "on", goal: { kind: "region" } }, rb, msg);
    btns.push(rb);
    parts.push(el("div", { class: "row-btns" }, ...btns, msg));
    if (!f) parts.push(el("div", { class: "c-dim small", text: t("Goal: click a system on the map, or choose the carrier or the way out of the region.") }));
  }
  parts.push(helpText(t("Where the galaxy map selects nothing, systems are picked in the cockpit's NAV panel. On: the overlay's WAYFINDER lines, NEXT HOP and the fuel stop within the panel range, the panel sweep. Off by itself at the goal.")));
  parts.push(...permitParts(msg));                           // WF4
  const fr = frame(t("WAYFINDER (experimental)"), way.active ? t("on") : t("off"), parts);
  fr.title = t(WAY_TIP);                                     // user 05.12.: experimental
  return fr;
}
// NH1 (user 19.11.): where the galaxy map plots no route (systems wrongly
// shown as permit-locked) - the systems within one jump, best chance of a
// find first; the name copied for the map's search (nothing goes to the game)
let hop = null;

// 20.12.2026: NEXT HOP shows the best five hops and three boxels; "all" opens the rest
const HOP_TOP = 5, BOX_TOP = 3;
let hopAll = false;
function hopFrame() {
  const allRows = hop.rows || [], allBox = hop.boxels || [];
  const rows = (hopAll ? allRows : allRows.slice(0, HOP_TOP)).map((h, i) => {
    const btn = el("button", { class: "hop-copy", text: "⧉", title: t("copy the name for the galaxy map's search"),
      onclick: () => copyText(h.name, btn) });
    const why = hopReason(h);                               // LN3 (5.2.0): the value and its reason
    return el("div", { class: "hop-card" + (h.dead_end ? " c-dim" : "") }, btn,
      el("span", { class: "hop-name " + (h.dead_end ? "c-amber" : h.level === "known" ? "" : "c-green") }, i < HOP_TOP ? el("b", { class: "hop-no", text: String(i + 1) }) : null, h.name),
      el("span", { class: "hop-ly num", text: (h.approx ? "~" : "") + fmt(h.ly, 1) + " ly" }),
      el("div", { class: "hop-meta c-dim small", text: t(HOP_LEVEL[h.level] || h.level)
        + (h.odds ? " · " + t("find ~{p} % ({n})", { p: Math.round(h.odds.p), n: h.odds.n }) : "")
        + (hop.fuel && h.scoop ? " · " + t("scoopable") : "") }),
      ...(why ? [el("div", { class: "hop-why c-dim small", text: why })] : []));
  });
  const box = (hopAll ? allBox : allBox.slice(0, BOX_TOP)).map((b) => {
    const btn = el("button", { class: "hop-copy", text: "⧉", title: t("copy the search prefix - the map lists every system of this boxel"),
      onclick: () => copyText(b.prefix, btn) });
    return el("div", { class: "hop-card" }, btn, el("span", { class: "hop-name " + (b.known ? "" : "c-green"), text: b.prefix + "…" }),
      el("span", { class: "hop-ly num" }),
      el("div", { class: "hop-meta c-dim small", text: t("centre ~{d} ly (±{h})", { d: fmt(b.ly, 0), h: fmt(b.half, 0) })
        + " · " + (b.known ? t("{n} known", { n: b.known }) : t("none known")) }));
  });
  // SG2 (5.2.0): at 2 jumps of fuel or fewer the fuel stop comes first
  const fuel = [];
  if (hop.fuel_stop) {
    const fsb = el("button", { class: "hop-copy", text: "⧉", title: t("copy the name for the galaxy map's search"),
      onclick: () => copyText(hop.fuel_stop.name, fsb) });
    fuel.push(el("div", { class: "hop-row c-red" }, fsb, el("span", { class: "c-red", text: " " + t("FUEL STOP") + " " + hop.fuel_stop.name }),
      el("span", { class: "c-dim", text: " · " + fmt(hop.fuel_stop.dist, 1) + " ly · "
        + (hop.fuel_stop.station ? hop.fuel_stop.station + " · " + t("{p} pad", { p: hop.fuel_stop.pad || "?" })   // NS6
          : (hop.fuel_stop.star_class || "?"))
        + " · " + t("full-range jumps left: {n}", { n: hop.fuel.jumps_left }) })));
  } else if (hop.fuel) {
    const f = hop.fuel;
    fuel.push(el("div", { class: f.level === "critical" ? "c-red" : "c-amber",
      text: (f.level === "critical" ? t("FUEL CRITICAL") : t("FUEL LOW")) + " · " + t("full-range jumps left: {n}", { n: f.jumps_left }) + " · "
        + (f.scoop === false ? t("no fuel scoop fitted - refuel at a station or carrier")
          : f.near ? t("scoop star {s} in {d} ly", { s: f.near.name, d: fmt(f.near.dist, 1) })
          : f.est ? t("no known scoop star - ~{p} % scoopable here (seen {n})", { p: Math.round(100 * f.est.p), n: f.est.n })
            : t("no known scoop star")) }));
  }
  const de = hop.dead_end;                                  // SG1 (5.2.0)
  if (de && de.boosted && de.one_way !== false)
    fuel.push(el("div", { class: de.level === "alert" ? "c-red" : "c-amber", text: (de.target || "") + " · " + oneWayText(de) }));
  if (archiveLoading(hop)) fuel.push(journalsLine());       // final review (5.4): ONE-WAY? and the refuel stop follow
  const why = { "no position": N_("no position yet"), "no range": N_("jump range not known yet (Loadout)") }[hop.why];
  const tag = !hop.range_ly ? "" : hop.panel ? t("within {r} ly (NAV panel)", { r: fmt(hop.range_ly, 1) })
    : t("within {r} ly", { r: fmt(hop.range_ly, 1) });                 // WAYFINDER region (5.2.0)
  return frame(t("NEXT HOP"), tag, [
    ...fuel,
    ...(rows.length ? rows : [el("div", { class: "empty", text: why ? t(why) : t("no unvisited system known within one jump") })]),
    ...(box.length ? [el("div", { class: "c-dim small hop-sub", text: t("Boxels within reach, survey not complete - search prefix:") }), ...box] : []),
    allRows.length > HOP_TOP || allBox.length > BOX_TOP
      ? el("button", { type: "button", class: "hop-more", "aria-expanded": hopAll ? "true" : "false",
        text: hopAll ? t("show the best only") : t("show all ({n})", { n: allRows.length + allBox.length }),
        onclick: () => { hopAll = !hopAll; renderSide(); } }) : null,
    helpText(t("Unvisited systems within your jump range, the best chance of a find first: the body odds at the hop and the unswept boxels that come wholly into the NAV panel's range there. A hop with no known onward system comes last, at low fuel a scoopable star first. ⧉ copies the name - paste it into the galaxy map's search, select, jump. Worked out again after every jump and sweep; ~ = position estimated from the name."), guideLink("nexthop")),
  ]);
}

// BZ1 (5.2.0): a targeted search for a species - where it fits (planet class
// and atmosphere, main star) and the known planets with the best chance
let bioT = null, bioPick = "", bioRadius = 0;
try { bioPick = localStorage.getItem("fis.gal.bio") || ""; bioRadius = Number(localStorage.getItem("fis.gal.bior") || 0); } catch (e) { /* private window */ }
async function loadBio() {
  try { bioT = await getJSON("/api/biotarget" + (bioPick ? "?target=" + encodeURIComponent(bioPick) + (bioRadius ? "&radius=" + bioRadius : "") : "")); }
  catch (e) { bioT = null; }
  renderSide();
}

function bioTargetFrame() {
  if (bioT === null) { loadBio(); return frame(t("BIO TARGET"), "", el("div", { class: "c-dim", text: t("no data yet") })); }
  const pick = el("select", { class: "lay-pick", onchange: (e) => { bioPick = e.target.value; try { localStorage.setItem("fis.gal.bio", bioPick); } catch (x) { /* private window */ } loadBio(); } },
    el("option", { value: "", text: t("choose a species") }),
    ...(bioT.targets || []).slice(0, 60).map((s) => el("option", { value: s.name, text: s.name + (s.value ? " · " + fmt(s.value / 1e6, 1) + " M" : "") })));
  pick.value = bioPick;
  const rad = el("select", { class: "lay-pick", onchange: (e) => { bioRadius = Number(e.target.value); try { localStorage.setItem("fis.gal.bior", String(bioRadius)); } catch (x) { /* private window */ } loadBio(); } },
    ...[[0, t("any distance")], [100, "100 ly"], [250, "250 ly"], [500, "500 ly"], [1000, "1000 ly"]].map(([v, l]) => el("option", { value: String(v), text: l })));
  rad.value = String(bioRadius);
  const R = bioT.result;
  const body = [el("div", { class: "gal-row bio-pick" }, pick, rad)];
  if (archiveLoading(bioT)) body.push(journalsLine("Cr · "));     // F9 (5.4): what your sales paid follows
  if (R) {
    body.push(el("div", { class: "c-dim small", text: t("found on {k} of {n} landable planets on this PC", { k: R.found, n: R.planets }) }));
    const fit = (R.fits.pair || []).slice(0, 3).map((f) => f.key[0] + (f.key[1] && f.key[1] !== "None" ? " · " + f.key[1] : "") + " ~" + fmt(f.p, 0) + " % (" + f.n + ")");
    const fitS = (R.fits.star || []).slice(0, 4).map((f) => f.key + " ~" + fmt(f.p, 0) + " % (" + f.n + ")");
    if (fit.length) body.push(el("div", { class: "small" }, el("span", { class: "c-dim", text: t("fits") + ": " }), fit.join(" · ")));
    if (fitS.length) body.push(el("div", { class: "small" }, el("span", { class: "c-dim", text: t("main star") + ": " }), fitS.join(" · ")));
    for (const s of R.systems.slice(0, 8)) {
      const b = el("button", { class: "hop-copy", text: "⧉", title: t("copy the name for the galaxy map's search"), onclick: () => copyText(s.system, b) });
      body.push(el("div", { class: "hop-row" }, b, el("span", { class: s.visited ? "" : "c-green", text: " " + s.system }),
        el("span", { class: "c-dim", text: " · ~" + fmt(s.p, 0) + " % (" + fmt(s.lo, 0) + "–" + fmt(s.hi, 0) + ") · " + t("learnt from {n}", { n: s.n })
          + (s.ly != null ? " · " + fmt(s.ly, 0) + " ly" : "") })));
    }
    if (!R.systems.length) body.push(el("div", { class: "empty", text: t("no known planet fits - fly to the conditions above") }));
  }
  body.push(helpText(t("From every landable planet scanned on this PC: how often the species was found by planet class and atmosphere, and by the main star. ~ = learnt chance with its 95 % range; ⧉ copies the system.")));
  return frame(t("BIO TARGET"), R ? t("{n} candidates", { n: R.candidates }) : "", body, { appear: false });
}

function renderSide() {
  side.replaceChildren();
  if (!data) { side.append(frame(t("GALAXY"), "", el("div", { class: "empty", text: t("no data yet") }))); return; }
  const st = data.stats || {};
  renderLayers();
  const add = (f) => { if (f) side.append(f); };      // a frame that is not there leaves no "null"
  // 20.12.2026: in the order of the work - the next step (5.5 GALAXY A: first), where you are, the
  // survey, the search tools, the log; every frame folds by its title (kept per frame)
  if (hop && on.nexthop) add(foldable("hop", hopFrame()));
  if (focus) add(foldable("focus", focusFrame()));
  add(foldable("sphere", sphereFrame()));
  add(foldable("bio", bioTargetFrame()));                                  // BZ1 (5.2.0)
  add(foldable("return", returnFrame(gctx, {         // 5.3 RETURN POINTS
    here: data.you ? { name: data.you.name, id: data.you.id } : null,
    focus: focus && !focusMe && focus.name ? { name: focus.name, id: focus.id } : null,
    onShow: (p) => setFocus(Object.assign({ kind: "system", id: null }, p), false, { zoom: true }),
    redraw: () => { loadReturnPoints().then(renderSide); } })));
  if (on.cartography) add(foldable("chart", chartFrame()));   // 5.6.0, while its layer is on
  if (way) add(foldable("way", wayFrame()));                  // WF3 (5.2.0)
  const period = st.first ? new Date(st.first * 1000).toLocaleDateString() + " – " + new Date(st.last * 1000).toLocaleDateString() : "";
  const daySel = el("select", { class: "lay-pick", onchange: (e) => { days = Number(e.target.value); localStorage.setItem("fis.gal.days", String(days)); view.scale = null; update(null, "data"); } },
    ...SPANS.map(([v, l]) => el("option", { value: String(v), text: t(l) })));
  daySel.value = String(days);
  add(foldable("log", frame(t("FLIGHT LOG"), period, [
    archiveLoading(data) ? journalsLine()
      : el("div", { class: "gal-big" }, el("span", { class: "c-cyan", text: fmt(st.ly, 0) + " ly" }), el("span", { class: "c-dim", text: "  " + t("{n} jumps · {s} systems", { n: st.jumps, s: st.systems }) })),
    el("div", { class: "gal-row" }, el("span", { class: "c-dim", text: t("Period") }), daySel),
    data.you ? el("div", { class: "small c-dim", text: t("You: {n} · {d} ly from Sol", { n: data.you.name, d: fmt(Math.hypot(data.you.x, data.you.y, data.you.z), 0) }) }) : null,
  ], { appear: false })));
}

// survey sphere: its boxels by state, the mass code, the sweep (null without an active sphere)
function sphereFrame() {
  if (data.active) {
    const n = { closed: 0, open: 0, unchecked: 0 };
    for (const b of data.boxels) n[b.status]++;
    const mcSel = el("select", { class: "lay-pick", onchange: (e) => { mc = e.target.value; localStorage.setItem("fis.gal.mc", mc); update(null, "data"); } },
      el("option", { value: "", text: t("auto") }), ...(data.active.masscodes.length ? data.active.masscodes : [0, 1, 2, 3, 4, 5, 6, 7]).map(m =>
        el("option", { value: String(m), text: MC[m] + " · " + fmt(10 * (1 << m), 0) + " ly" })));
    mcSel.value = mc;
    return frame(t("SURVEY SPHERE"), data.active.label, [
      el("div", { class: "gal-row" }, el("span", { class: "c-dim", text: t("Mass code") }), mcSel,
        el("span", { class: "c-dim", text: data.mc !== undefined ? MC[data.mc] : "" })),
      el("div", { class: "gal-boxbar" },
        el("i", { class: "closed", style: { flex: String(n.closed || 0.0001) } }), el("i", { class: "open", style: { flex: String(n.open || 0.0001) } }),
        el("i", { class: "unchecked", style: { flex: String(n.unchecked || 0.0001) } })),
      el("div", { class: "gal-legend" },
        el("span", { class: "c-green", text: "■ " + t("closed") + " " + n.closed }), el("span", { class: "c-amber", text: "■ " + t("open") + " " + n.open }),
        el("span", { class: "c-dim", text: "□ " + t("never checked") + " " + n.unchecked })),
      el("div", { class: "row-btns" },
        el("button", { text: t("sphere"), onclick: () => refit("sphere") }),
        el("button", { text: t("me"), onclick: () => refit("you") }),
        el("button", { text: t("all"), onclick: () => refit() })),
      ...sphereSweep(),
      // 5.6.0 (G5): what the states mean and how a boxel gets closed
      helpText(t("Closed: every system of the boxel is known or ruled out. Open: candidates still to check. Never checked: nothing looked up yet. Check a boxel in the galaxy map: paste its prefix from the plugin's probe window, click every system the list shows, or close it with \"list ends at\" or \"not there\". An economical route plotted through the sphere finds the most systems for the least work."), guideLink("probe")),
    ], { appear: false });
  }
  return null;
}

// 20.12.2026: the layer switches under the map - each with the colour it draws in (SC2: the legend
// switches its layer); the legend and the mouse help fold behind "?"
const SWATCH = { path: "linear-gradient(90deg, var(--violet), var(--cyan))", carrier: "var(--amber)", systems: "var(--green)",
  boxels: "var(--amber)", spheres: "var(--cyan)", finds: "var(--violet)", navroute: "var(--amber)", corridor: "var(--violet)",
  nexthop: "var(--green)", regions: "var(--dim)", cartography: "var(--violet)" };
function renderLayers() {
  if (!ui.layers) return;
  const chips = LAYERS.map(([k, l]) => el("button", { type: "button", class: "gal-chip" + (on[k] ? " on" : ""),
    "aria-pressed": on[k] ? "true" : "false", title: t(on[k] ? "click: hide this layer" : "click: show this layer"),
    onclick: () => setLayer(k, !on[k]) },
  el("i", { class: "sw", style: { background: SWATCH[k] || "var(--dim)" } }), t(l),
  k === "corridor" && data && !data.corridor ? el("span", { class: "c-dim", title: t(CORRIDOR_TIP), text: " · " + t("none now") }) : null));
  const legend = el("details", { class: "gal-legend-d help-d", open: legendOpen ? true : null,
    ontoggle: (e) => { legendOpen = e.target.open; } },
  el("summary", { title: t("legend and mouse"), "aria-label": t("legend and mouse"), text: "?" }),
  el("div", { class: "legend" },
    el("span", { class: "c-violet", text: "■ " + t("only known to us") }), el("span", { class: "c-green", text: "■ " + t("visited") }),
    el("span", { class: "c-amber", text: "┄ " + t("carrier") }),
    pm.marks.length ? el("span", { class: "c-amber", text: "▨ " + t("map shows permit (own mark)") }) : null,
    ...Object.entries(FIND_COL).map(([k, c]) => el("span", { style: { color: c }, text: "◆ " + t(FIND_NAME[k]) })),
    el("span", { class: "c-cyan", text: "━ " + t("flight path") }),
    el("span", { class: "c-dim", text: view3d()
      ? t("path: violet = old, cyan = recent · drag turns · right drag or two fingers pan · wheel zooms")
      : t("path: violet = old, cyan = recent · wheel zoom · drag · double click fits") }),
    el("span", { class: "c-dim", text: t("click: focus there · double click: details in SYSTEM, ← back here") })));
  ui.layers.replaceChildren(...chips, legend);
}
let legendOpen = false;

// 20.12.2026: a side frame folds by its title - the button keeps it reachable by keyboard
const FOLD_KEY = "fis.gal.fold";
const folded = (() => {
  try { return new Set(JSON.parse(localStorage.getItem(FOLD_KEY) || "null") || ["way", "log"]); } catch (e) { return new Set(["way", "log"]); }
})();
function toggleFold(id) {
  if (folded.has(id)) folded.delete(id); else folded.add(id);
  try { localStorage.setItem(FOLD_KEY, JSON.stringify([...folded])); } catch (e) { /* private window */ }
  renderSide();
}
function foldable(id, f) {
  const title = f && f.querySelector(".frame-title");
  if (!title) return f;
  const shut = folded.has(id);
  f.classList.add("foldable");
  f.classList.toggle("folded", shut);
  // a screen reader names the frame, not the glyph (audit 20.12.2026, W-8)
  const what = t(shut ? "open this frame" : "fold this frame"), name = (title.querySelector("h2") || title).textContent.trim();
  title.prepend(el("button", { type: "button", class: "fold", "aria-expanded": shut ? "false" : "true",
    title: what, "aria-label": name ? what + " – " + name : what, text: shut ? "▸" : "▾",
    onclick: (e) => { e.stopPropagation(); toggleFold(id); } }));
  title.addEventListener("click", (e) => { if (!e.target.closest("button, select, input, a, summary")) toggleFold(id); });
  return f;
}

// SC3 (5.1.0, StellarCartography idea): the 42 codex regions as outlines on
// the galactic plane - fetched once, the borders found once, drawn per frame
let regions = null, regionSegs = null, regionsAsked = false, regionGrid = null;
async function loadRegions() {
  if (regionsAsked) return;
  regionsAsked = true;
  try { regions = await getJSON("/api/regions"); } catch (e) { regions = null; return; }
  const { step, x0, z0, w, h, rows } = regions, grid = new Uint8Array(w * h);
  rows.forEach((row, j) => { let i = 0; for (let k = 0; k < row.length; k += 2) { grid.fill(row[k], j * w + i, j * w + i + row[k + 1]); i += row[k + 1]; } });
  const segs = [];
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    const a = grid[j * w + i], x = x0 + (i + 0.5) * step, z = z0 + (j + 0.5) * step;
    if (i + 1 < w && grid[j * w + i + 1] !== a && (a || grid[j * w + i + 1])) segs.push(x, z - step, x, z);
    if (j + 1 < h && grid[(j + 1) * w + i] !== a && (a || grid[(j + 1) * w + i])) segs.push(x - step, z, x, z);
  }
  regionSegs = new Float32Array(segs);
  regionGrid = grid;
  if (g3) g3.setRegions(regionSegs, regions.labels, regions.names);
  draw();
}
function drawRegions(W, H) {
  if (!regionSegs) { loadRegions(); return; }
  g.strokeStyle = alpha("violet", .28); g.lineWidth = 1; g.beginPath();
  for (let k = 0; k < regionSegs.length; k += 4) {
    const [ax, ay] = toScreen(regionSegs[k], regionSegs[k + 1]), [bx, by] = toScreen(regionSegs[k + 2], regionSegs[k + 3]);
    if ((ax < 0 && bx < 0) || (ay < 0 && by < 0) || (ax > W && bx > W) || (ay > H && by > H)) continue;
    g.moveTo(ax, ay); g.lineTo(bx, by);
  }
  g.stroke();
  g.fillStyle = alpha("violet", .55); g.font = "11px " + getComputedStyle(document.body).fontFamily; g.textAlign = "center";
  for (const [id, x, z] of regions.labels) {
    const [sx, sy] = toScreen(x, z);
    if (sx > 0 && sx < W && sy > 0 && sy < H) g.fillText(regions.names[String(id)] || "", sx, sy);
  }
  g.textAlign = "start";
  // 5.5: zoomed in, no border is in sight - name the region in the middle of the map
  const [cx, cz] = toWorld(W / 2, H / 2), here = regionAt(cx, cz);
  if (here) { g.fillStyle = alpha("violet", .8); g.fillText(t("REGION") + " · " + here, 10, 16); }
}

/** 5.5: the codex region's name at a point of the galactic plane, "" outside the map. */
function regionAt(x, z) {
  if (!regionGrid) return "";
  const i = Math.floor((x - regions.x0) / regions.step), j = Math.floor((z - regions.z0) / regions.step);
  if (i < 0 || j < 0 || i >= regions.w || j >= regions.h) return "";
  const id = regionGrid[j * regions.w + i];
  return id ? (regions.names[String(id)] || "") : "";
}

/** SC2: switch a layer from the LAYERS list or a legend entry - remembered,
 *  the 2D and 3D map and the side updated. */
function setLayer(k, v) {
  on[k] = v;
  try { localStorage.setItem("fis.gal.layers", JSON.stringify(on)); } catch (e) { /* private window */ }
  if (k === "regions" && v) loadRegions();      // 5.5: the 3D map needs them too
  if (k === "cartography" && v && view3d()) loadChart().then(renderSide);   // 5.6.0: its data only when wanted, in 3D
  if (g3) g3.setLayers(on);
  renderSide();
  draw();
}


// ------------------------------------------------------------ 5.6.0 STAR CHART NEARBY
// The layer around your ship (fis/cartography.py, drawn by starchart3d.js):
// stars by class, visited / name only, gaps in known boxels, boxels never
// checked, the flight order. Tasks stay in BRIEFING - this frame only counts.
const CHART_LEVEL = { visited: N_("visited"), known: N_("known"), stub: N_("name only") };
// audit 20.12.2026 (W-5): asked only in 3D (in 2D the frame says "only in 3D"), and the chart
// is built again only when the answer changed - each build makes textures and a line per system
let chartText = null;
async function loadChart() {
  try { chartData = await getJSON("/api/cartography"); } catch (e) { chartData = null; }
  const text = JSON.stringify([chartData, hop && hop.range_ly]);         // the range too: it dims what a jump cannot reach
  if (g3 && text !== chartText) { chartText = text; g3.setChart(chartData); }
}
function chartFrame() {
  if (!view3d()) {
    return frame(t("STAR CHART"), "", [el("div", { class: "small c-dim", text: t("only in 3D") }),
      el("div", { class: "row-btns" }, el("button", { text: t("switch to 3D"), onclick: () => { localStorage.setItem("fis.gal.mode", "3d"); setMode("3d"); } }))],
      { appear: false });
  }
  const c = chartData;
  if (!c || !c.you) return frame(t("STAR CHART"), "", el("div", { class: "empty", text: t("no position yet") }), { appear: false });
  const n = c.counts, cell = (v, l, cls) => el("div", { class: "chart-n" }, el("b", { class: cls, text: String(v) }), el("span", { class: "c-dim", text: t(l) }));
  // only a list you made is drawn as a line; without one the numbered hops say where to go
  const order = c.order && c.order.source === "plugin" && c.order.points.length
    ? t("dashed line: your flight list, {n} targets", { n: c.order.points.length }) : t("no flight order");
  return frame(t("STAR CHART"), t("radius {r} ly", { r: fmt(c.radius, 0) }), [
    el("div", { class: "chart-grid" }, cell(n.known + n.visited + n.stub, "known", "c-cyan"), cell(n.visited, "visited", "c-green"),
      cell(n.stub, "name only", "c-dim"), cell(n.gaps, N_("gaps"), "c-amber"), cell(n.unchecked, "never checked", "c-violet")),
    el("div", { class: "gal-legend small" },
      el("span", { class: "c-green", text: "○ " + t("visited") }), el("span", { class: "c-dim", text: "○ " + t("name only") }),
      el("span", { class: "c-amber", text: "◇ " + t("gap") }), el("span", { class: "c-violet", text: "· " + t("never checked") })),
    el("div", { class: "small c-dim", text: order }),
    el("div", { class: "row-btns" },
      el("button", { text: t("room"), "aria-pressed": chartRoom ? "true" : "false", title: t("camera in your ship - drag to look around"),
        onclick: () => { if (g3) g3.room(true); } }),
      el("button", { text: t("outside"), "aria-pressed": chartRoom ? "false" : "true", title: t("back to the view from outside"),
        onclick: () => { if (g3) g3.room(false); } })),
  ], { appear: false });
}

function focusFrame() {
  const f = focus, you = data.you;
  const tag = focusMe ? (f.live === false ? t("last system") : t("you are here")) : "";
  const known = f.id ? data.systems.find(s => s.id === f.id) : null;
  const facts = [t("y {y} ly", { y: fmt(f.y, 0) }), t("{d} ly from Sol", { d: fmt(Math.hypot(f.x, f.y, f.z), 0) })];
  if (!focusMe && you) facts.push(t("{d} ly from you", { d: fmt(Math.hypot(f.x - you.x, f.y - you.y, f.z - you.z), 1) }));
  if (known) facts.push(known.u ? t("only known to us") : known.v ? t("visited") : "");
  // 4.10: codex region of the focused system (region map by klightspeed)
  const rid = (known && known.r) || (focusMe && you && f.id === you.id ? you.r : null);
  if (rid && data.region_names && data.region_names[rid]) facts.push(t("region {r}", { r: data.region_names[rid] }));
  if (f.kinds) facts.push(f.kinds.map(k => t(FIND_NAME[k] || k)).join(", "));
  if (f.carrier) facts.push(t("carrier") + " " + [f.carrier.name, f.carrier.callsign].filter(Boolean).join(" ") + " · " + carrierTexts(f.carrier)[2]);
  if (f.kind === "stop") facts.push(t("carrier stop") + (f.t ? " " + new Date(f.t * 1000).toLocaleDateString() : ""));
  if (f.live === false && f.t) facts.push(new Date(f.t * 1000).toLocaleString());
  return frame(t("FOCUS"), tag, [
    el("div", { class: "gal-big c-amber", text: f.name || "?" }),
    el("div", { class: "small c-dim", text: facts.filter(Boolean).join(" · ") }),
    el("div", { class: "row-btns" },
      el("button", { text: t("details") + " ›", title: t("open this system in SYSTEM - the back button returns to this spot"),
        disabled: f.id ? null : true, onclick: () => openDetail(f.id) }),
      // G1: the name for the game's galaxy map - paste it there to plot the jump
      el("button", { text: t("copy name"), title: t("copy the system name - paste it in the galaxy map to plot the jump"),
        disabled: f.name && f.name !== "?" ? null : true, onclick: (e) => copyText(f.name, e.currentTarget) }),
      focusMe ? null : el("button", { text: t("back to me"), onclick: () => refit("you") }),
      data.carrier_now && f.kind !== "carrier" ? el("button", { text: t("carrier"), onclick: () => setFocus(carrierFocus(), false, { zoom: true }) }) : null),
  ], { appear: false });
}
