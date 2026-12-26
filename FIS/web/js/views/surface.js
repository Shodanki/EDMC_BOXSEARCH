// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// SURFACE – where you went on a body and what you found there.
// Track from Status.json (plugin 4.4), marks from the journal, colony
// circles for exobiology. Local map in metres around you / the last fix.

import { getJSON } from "../api.js";
import { el, frame, fmt, C, alpha, archiveLoading, journalsLine } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { rhinoHold } from "./rhino.js";
import { drawMap, COL, ICON, TONE, vehicleLabel } from "../surfacedraw.js";
import { ilsSvg, profileSvg, sayOf, toneOf, glideEndWords, speedWords, km, PHASE, GATE } from "./approachmap.js";
import { autoMode, LAYERS, markName, missionText } from "./globemode.js";
import { hasWebGL } from "./displaysystem.js";

let root = null, cv = null, g = null, data = null, info = null, list = null;
let view = { zoom: null, panX: 0, panY: 0 };
let drag = null;
// 4.12: follow you while you move (default), or keep the ground still;
// focus buttons for you, the ship and the parked SRV
let follow = (() => { try { return localStorage.getItem("fis.surface.follow") !== "0"; } catch (e) { return true; } })();
let lastCenter = null;          // the centre of the previous answer (lat, lon, body)
let btn = {};
// 5.6 PLANET 3D: the globe (planet3d.js, loaded on first use), the view shown
// ("3d" / "2d"), the choice ("auto" or the view picked by hand - it holds
// until you leave the body) and the layer chips
let globe = null, globeBox = null, globeLoading = null, shown = "2d", choice = { mode: "auto", body: null };
let layerBar = null, wasHere = false;
// 20.12.2026: a body opened from the SYSTEM map ({sys, body}) - shown instead of
// the one you are on, as a globe, until "back" or a tab click
let pick = null, ctxRef = null;
const LAYER_KEY = "fis.globe.layers";
// I-1: without WebGL, with ?2d or when Three.js does not load, PLANET stays on the 2D map; why, once it
// failed (no new try until the page is reloaded)
let globeFailed = null;
let importGlobe = () => import("./planet3d.js");
const GLOBE_WAIT_MS = 30000;                         // a tablet on Wi-Fi
const OFFLINE = N_("2D · offline (Three.js not reachable)"), NO_GL = N_("2D · no WebGL in this browser");
// M-2: the dive to 2D under way (its number; 0 = none) - a view picked by hand cancels it
let diving = 0, diveSeq = 0;

const KIND = { touchdown: N_("Touchdown"), liftoff: N_("Lift-off"), srv_out: N_("SRV out"), srv_in: N_("SRV in"),
  disembark: N_("On foot"), embark: N_("Boarded"), srv_parked: N_("SRV parked"), bio_log: N_("Bio 1/3"),
  bio_sample: N_("Bio 2/3"), bio_analyse: N_("Bio 3/3"), material: N_("Material"), codex: N_("Codex"),
  settlement: N_("Settlement"), screenshot: N_("Screenshot"), rig: N_("Mining rig"), pad: N_("Landing pad") };

export function mount(r) {
  root = r;
  root.classList.add("surface-view");
  const wrap = el("div", { class: "sf-wrap" });
  cv = el("canvas", { class: "sf-map" });
  info = el("div", { class: "sf-info" });
  list = el("div", { class: "sf-list scroll" });
  btn.follow = el("button", { onclick: () => setFollow(!follow), title: t("Keep the map centred on you while you move") });
  btn.me = el("button", { onclick: () => focusOn(0, 0), text: t("Me"), title: t("Centre on your position") });
  btn.ship = el("button", { onclick: () => focusVehicle("ship"), text: t("Ship"), title: t("Centre on the ship") });
  btn.srv = el("button", { onclick: () => focusVehicle("parked"), text: t("SRV"), title: t("Centre on the parked SRV") });
  btn.v3 = el("button", { onclick: () => choose("3d"), text: "3D", title: t("Show the body as a globe") });
  btn.v2 = el("button", { onclick: () => choose("2d"), text: "2D", title: t("Show the close map") });
  btn.auto = el("button", { onclick: () => choose("auto"), text: t("Auto"),
    title: t("3D above 8 km, 2D below 5 km and on the ground") });
  btn.no3d = el("span", { class: "sf-no3d c-amber", hidden: true });
  globeBox = el("div", { class: "sf-globe", hidden: true });
  layerBar = el("div", { class: "sf-layers", hidden: true });
  const box = el("div", { class: "sf-mapbox" }, cv, globeBox,
    el("div", { class: "sf-bar" }, el("span", { class: "sf-seg" }, btn.v3, btn.v2, btn.auto), btn.no3d,
      btn.follow, btn.me, btn.ship, btn.srv), layerBar);
  wrap.append(box, el("div", { class: "sf-side" }, info, list));
  root.append(frame(t("PLANET · SURFACE"), "", wrap, { src: "planet.surface", cls: "sf-frame" }));
  g = cv.getContext("2d");
  cv.addEventListener("wheel", (e) => { e.preventDefault(); zoomBy(e.deltaY < 0 ? 1.25 : 0.8); }, { passive: false });
  cv.addEventListener("mousedown", (e) => {
    drag = { x: e.clientX, y: e.clientY, px: view.panX, py: view.panY };
    if (follow) setFollow(false, false);            // moving the map yourself: stop following
  });
  window.addEventListener("mouseup", () => { drag = null; });
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    view.panX = drag.px - (e.clientX - drag.x) / view.zoom;
    view.panY = drag.py + (e.clientY - drag.y) / view.zoom;
    draw();
  });
  cv.addEventListener("dblclick", () => { view = { zoom: null, panX: 0, panY: 0 }; draw(); });
  window.addEventListener("resize", () => draw());
}

// ------------------------------------------------------------ 5.6 3D / 2D
function choose(mode) {
  choice = { mode, body: data ? data.body : null };
  apply(true);
  bar();
}

function wantMode() {
  if (!data || !data.globe || globeFailed) return "2d";
  return choice.mode === "auto" ? autoMode(data, shown) : choice.mode;
}

// why 3D cannot even be tried: ?2d, or no WebGL in this browser
function no3d() {
  if (new URLSearchParams(location.search).has("2d")) return N_("2D · chosen with ?2d");
  return hasWebGL() ? null : NO_GL;
}

function startGlobe(mod) {
  const made = mod.createGlobe(globeBox);
  try { const s = JSON.parse(localStorage.getItem(LAYER_KEY) || "null"); if (Array.isArray(s)) made.layers = new Set(s); } catch (e) { /* private window */ }
  made.onFollow = (on) => setFollow(on, false);       // saved like the button's choice (I-3)
  made.onPick = (c) => { if (c.n > 1) made.lookAt(c.top.lat, c.top.lon, true); };   // a cluster: closer, so it splits
  globe = made;
  layers();
}

// the import raced against a timeout; WebGL failing in createGlobe counts as well
function loadGlobe() {
  if (globe || globeLoading) return globeLoading || Promise.resolve();
  const why = no3d();
  let timer = 0, stage = OFFLINE;
  const late = new Promise((_, rej) => { timer = setTimeout(() => rej(new Error("timeout")), GLOBE_WAIT_MS); });
  globeLoading = (why ? Promise.reject(new Error(why)) : Promise.race([importGlobe(), late]))
    .then((mod) => { stage = NO_GL; startGlobe(mod); })
    .catch(() => globeLost(why || stage))
    .finally(() => clearTimeout(timer));
  return globeLoading;
}

function globeLost(why) {
  globeFailed = why;
  globeLoading = null;
  if (shown === "3d") to2d(false); else bar();
}

// show the view wanted; going down from 3D to 2D is a short flight to you first
function apply(byHand) {
  const want = wantMode();
  if (byHand || want === "3d") stopDive();
  if (want === shown) { if (shown === "3d" && globe) globe.setData(data); return; }
  if (want === "2d") toward2d(byHand); else to3d();
}

function stopDive() {
  if (!diving) return;
  diving = 0;
  if (globe) globe.cancelDive();
}

function toward2d(byHand) {
  if (diving) return;                               // already on its way down
  if (!globe || globeBox.hidden || byHand) { to2d(false); return; }
  const id = ++diveSeq;
  diving = id;
  globe.dive(() => { if (diving === id) { diving = 0; to2d(true); } });
}

// the dive ends over you: the 2D map opens on you, not on an old spot (I-3)
function to2d(dived) {
  shown = "2d";
  globeBox.hidden = true; layerBar.hidden = true; cv.style.visibility = "";
  if (dived && data && data.me) { view.panX = 0; view.panY = 0; }
  bar(); render();
}

// the 2D map stays until the globe is there: never an empty map (I-1)
function to3d() {
  shown = "3d";
  loadGlobe().then(() => {
    if (!globe || shown !== "3d") return;
    globeBox.hidden = false; layerBar.hidden = false; cv.style.visibility = "hidden";
    globe.follow = follow; globe.setData(data); globe.redraw();
  });
  render();
}

function layers() {
  if (!layerBar) return;
  layerBar.replaceChildren(...LAYERS.map(([key, name]) => {
    const on = !globe || globe.layers.has(key);
    return el("button", { class: on ? "on" : "", "aria-pressed": on ? "true" : "false", text: t(name),
      onclick: () => {
        if (!globe) return;
        if (globe.layers.has(key)) globe.layers.delete(key); else globe.layers.add(key);
        try { localStorage.setItem(LAYER_KEY, JSON.stringify([...globe.layers])); } catch (e) { /* private window */ }
        layers(); globe.redraw();
      } });
  }));
}

function zoomBy(f) { view.zoom = Math.max(0.002, Math.min(50, (view.zoom || 0.1) * f)); draw(); }

function setFollow(on, recentre = true) {
  follow = on;
  try { localStorage.setItem("fis.surface.follow", on ? "1" : "0"); } catch (e) { /* private window */ }
  if (on && recentre && data && data.me) { view.panX = 0; view.panY = 0; }
  if (globe && shown === "3d") { if (on) globe.centreMe(); else globe.follow = false; }
  bar(); draw();
}

function focusOn(x, y) {
  if (shown === "3d" && globe) { if (x === 0 && y === 0) globe.centreMe(); return; }
  view.panX = x; view.panY = y; draw();
}

function focusVehicle(key) {
  const v = data && data[key];
  if (!v) return;
  setFollow(false, false);                          // else the next update centres on you again
  if (shown === "3d" && globe && v.lat !== undefined) { globe.lookAt(v.lat, v.lon); return; }
  focusOn(v.x, v.y);
}

// 3D / 2D / Auto; without the globe (I-1) 3D and Auto are off and a short note says why
function viewButtons(has3d) {
  for (const [b, m] of [[btn.v3, "3d"], [btn.v2, "2d"], [btn.auto, "auto"]]) {
    b.hidden = !has3d;
    b.disabled = !!globeFailed && m !== "2d";
    const on = globeFailed ? m === "2d" : choice.mode === m;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  if (has3d && choice.mode === "auto" && !globeFailed) btn.auto.textContent = t("Auto") + " · " + shown.toUpperCase();
  else btn.auto.textContent = t("Auto");
  btn.no3d.hidden = !(has3d && globeFailed);
  btn.no3d.textContent = globeFailed ? t(globeFailed) : "";
}

function bar() {
  if (!btn.follow) return;
  btn.follow.textContent = (follow ? "◉ " : "○ ") + t("Follow");
  btn.follow.setAttribute("aria-pressed", follow ? "true" : "false");
  viewButtons(!!(data && data.globe));
  btn.me.hidden = !(data && data.me);
  btn.ship.hidden = !(data && data.ship);
  btn.srv.hidden = !(data && data.parked);
}

// the map's metres are around your position of each answer: following, you
// stay in the middle; not following, the view moves by what you moved, so
// the ground stays still and your marker travels
function recentre() {
  const c = data && data.center;
  if (!c || !data.radius_m) { lastCenter = null; return; }
  if (lastCenter && lastCenter.body !== data.body) view = { zoom: null, panX: 0, panY: 0 };
  else if (lastCenter && view.zoom && !follow) {
    const dx = data.radius_m * Math.cos(lastCenter.lat * Math.PI / 180) *
      ((((c.lon - lastCenter.lon) + 540) % 360) - 180) * Math.PI / 180;
    const dy = data.radius_m * (c.lat - lastCenter.lat) * Math.PI / 180;
    view.panX -= dx; view.panY -= dy;
  }
  if (follow && data.me && view.zoom) { view.panX = 0; view.panY = 0; }
  lastCenter = { lat: c.lat, lon: c.lon, body: data.body };
}

/** SYSTEM map: show this body as a globe here, with the way back. */
export function openBody(ctx, sys, body) {
  pick = { sys: sys ? String(sys) : null, body };
  choice = { mode: "3d", body };
  ctx.show("surface");
}
/** A tab click: PLANET shows the body you are on again. */
export function unpick() { if (pick) { pick = null; choice = { mode: "auto", body: null }; } }

function surfaceUrl() {
  if (!pick) return "/api/surface";
  const q = new URLSearchParams({ body: pick.body });
  if (pick.sys) q.set("sys", pick.sys);
  return "/api/surface?" + q.toString();
}

export async function update(ctx, reason) {
  if (!root) return;
  ctxRef = ctx || ctxRef;
  const asked = pick;
  let got = null;
  try { got = await getJSON(surfaceUrl()); } catch (e) { got = null; }
  if (asked !== pick) return;                       // another body was picked meanwhile
  data = got;
  // a view picked by hand holds until you leave the body
  if (choice.mode !== "auto" && (!data || data.body !== choice.body || (wasHere && !data.here))) choice = { mode: "auto", body: null };
  wasHere = !!(data && data.here);
  recentre();
  apply(false);
  bar();
  render();
}

function extent() {
  const xs = [0], ys = [0];
  for (const s of data.track) for (const [x, y] of s.pts) { xs.push(x); ys.push(y); }
  for (const m of data.marks) if (m.x !== null) { xs.push(m.x); ys.push(m.y); }
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
}

function shipAway(a) {
  const t0 = Date.parse(a.ts);
  const min = isNaN(t0) ? null : Math.max(0, Math.floor((Date.now() - t0) / 60000));
  const why = a.why === "dismissed" ? t("sent away") : t("flew off");
  return el("div", { class: "sf-park c-amber" },
    "▲ " + t("SHIP AWAY") + (min !== null ? " · " + t("{n} min ago", { n: Math.max(1, min) }) : "") + " · " + why + " – " + t("recall it"));
}

function draw() {
  if (!cv || !data) return;
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = Math.max(1, W * dpr); cv.height = Math.max(1, H * dpr);
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  if (!data.center) {
    g.fillStyle = COL.dim; g.font = "13px var(--mono, monospace)";
    g.fillText(data.body ? t("no positions for this body") : t("no landing recorded yet"), 20, 30);
    return;
  }
  if (!view.zoom) {
    const e = data.focus || extent();
    const span = Math.max(200, e.maxX - e.minX, e.maxY - e.minY) * 1.25;
    view.zoom = Math.min(W, H) / span;
    view.panX = (e.minX + e.maxX) / 2; view.panY = (e.minY + e.maxY) / 2;
    if (follow && data.me) { view.panX = 0; view.panY = 0; }
  }
  drawMap(g, data, view, W, H);
}

// 17.12.2026: the approach to the targeted settlement (plugin approach.py); 18.12. one 30° path
// through the game's glide, then direct to the pads between 15 and 55° - drawn like an instrument
// approach (approachmap.js: the glide slope and localizer scales, the profile with the corridor)
function approachCard(a) {
  const tone = toneOf(a);
  const turn = a.turn === null || a.turn === undefined ? ""
    : " · " + (Math.abs(a.turn) <= 8 ? t("ahead")
      : t(a.turn < 0 ? "turn left {n}°" : "turn right {n}°", { n: fmt(Math.abs(a.turn), 0) }));
  const seg = a.phase === "approach" ? t("{p} {lo}–{hi}°", { p: t(PHASE.approach),
    lo: fmt((a.direct_band_deg || [15])[0], 0), hi: fmt((a.direct_band_deg || [0, 55])[1], 0) })
    : t("{p} {s}°", { p: t(PHASE[a.phase] || PHASE.glide), s: fmt(a.slope_deg, 0) });
  const rows = [el("div", { class: "sf-park c-cyan", text: "➘ " + t("APPROACH") + " " + a.name }),
    el("div", { class: "small", text: seg + " · " + km(a.dist_m) + " · " + t("course {b}°", { b: fmt(a.bearing, 0) }) + turn })];
  if (a.state === "coarse") {     // far out: course first, the profile begins at 200 km
    rows.push(el("div", { class: "sf-park " + tone, text: t("COARSE – the profile begins at 200 km, ~{a} up",
      { a: km(a.target_alt_m) }) }));
    return el("div", { class: "sf-approach" }, ...rows);
  }
  if (a.alt_m !== null && a.alt_m !== undefined && a.state !== "final")
    rows.push(el("div", { class: "small", text: t("altitude ~{a} · path asks {p} · angle now {n}°",
      { a: km(Math.max(0, a.alt_m)), p: km(a.target_alt_m), n: fmt(a.angle_now_deg, 1) }) }));
  const dev = a.state === "high" && !a.autodock && a.dev_m !== null ? " +" + km(Math.abs(a.dev_m)) : "";
  rows.push(el("div", { class: "sf-park " + tone, text: sayOf(a) + dev }));
  const end = glideEndWords(a);
  if (end) rows.push(el("div", { class: "small " + (a.glide_end === "ok" ? "c-green" : "c-amber"), text: end }));
  else if (a.need_deg !== null && a.need_deg !== undefined && a.state !== "final" && !a.autodock) {   // 19.12.: no orders while the docking computer flies
    const where = a.gate === "pads" ? t("next: the pads")
      : t("next: {g} {a} at {d}", { g: t(GATE[a.gate] || a.gate), a: km(a.gate_alt_m), d: km(a.gate_dist_m) });
    const how = a.state === "low" || a.need_deg < 0 ? t("hold the altitude") : t("dive {n}°", { n: fmt(a.need_deg, 0) });
    rows.push(el("div", { class: "small " + (a.state === "steep" ? "c-amber" : ""), text: where + " · " + how }));
  }
  const sp = speedWords(a);          // 18.12.: after the glide the speed that fits
  if (sp) rows.push(el("div", { class: "small " + sp.tone, text: sp.text }));
  if (a.state !== "final") rows.push(el("div", { class: "sf-appr-pic" }, ilsSvg(a), profileSvg(a)));
  rows.push(el("div", { class: "small c-dim", text: t("altitude approximate – the settlement's own height is not known") }));
  return el("div", { class: "sf-approach" }, ...rows);
}

// 5.6 PLANET 3D: a feel for the size - what it orbits, how it ranks among your
// landable bodies, and three discs to scale (this body, the Moon, the Earth)
const TIER = [N_("very small body"), N_("small body"), N_("medium-sized body"), N_("large body"), N_("very large body")];
function sizeDiscs(gl) {
  const items = [[gl.radius_m, t("this body"), C.cyan]];
  if (gl.parent && gl.parent.kind === "planet" && gl.parent.radius_m) items.push([gl.parent.radius_m, t("its planet"), C.dim]);
  items.push([gl.compare.moon_m, t("Moon"), C.text], [gl.compare.earth_m, t("Earth"), C.blue]);
  const W = 260, H = 92, max = Math.max(...items.map(i => i[0]));
  const c = el("canvas", { class: "sf-size", width: String(W * 2), height: String(H * 2) });
  c.style.width = W + "px"; c.style.height = H + "px";
  const x = c.getContext("2d");
  x.scale(2, 2);
  const slot = W / items.length;
  items.forEach(([r, name, colr], i) => {
    const rr = Math.max(1.5, (r / max) * 30), cx = slot * i + slot / 2;
    x.fillStyle = colr; x.globalAlpha = 0.85;
    x.beginPath(); x.arc(cx, 38, rr, 0, Math.PI * 2); x.fill(); x.globalAlpha = 1;
    x.font = "10px monospace"; x.textAlign = "center"; x.fillStyle = C.dim;
    x.fillText(name, cx, 80, slot - 6);          // squeezed, never over its neighbour
  });
  return el("div", { class: "sf-size-box", title: t("to scale") }, c);
}

function sizeCard(d) {
  const gl = d.globe, rows = [];
  const p = gl.parent;
  const where = !p ? "" : p.kind === "planet" ? t("Moon of {p}", { p: p.name || "?" })
    : p.kind === "star" ? t("Planet of {s}", { s: p.name || "?" }) : t("orbits a barycentre (a pair)");
  rows.push(el("div", { class: "sf-park c-cyan", text: "◍ " + t("SIZE") + (where ? " · " + where : "") }));
  rows.push(el("div", { class: "small", text: t("radius {r} km · {x} × Moon · {g} g",
    { r: fmt(gl.radius_m / 1000, 0), x: fmt(gl.compare.moon_x, 2), g: gl.gravity_g === null ? "–" : fmt(gl.gravity_g, 2) }) }));
  if (gl.rank) rows.push(el("div", { class: "small", text: t("{tier} – larger than {p} % of your {n} landable bodies",
    { tier: t(TIER[gl.rank.tier]), p: gl.rank.pct, n: fmt(gl.rank.n, 0) }) }));
  rows.push(sizeDiscs(gl));
  rows.push(el("div", { class: "small c-dim", text: t("circumference {c} km · 1° = {k} km",
    { c: fmt(gl.circumference_m / 1000, 0), k: fmt(gl.km_per_deg, 1) }) }));
  const me = gl.me;
  if (me && me.alt_m !== null && me.alt_m !== undefined) {
    const a = (me.alt_m < 0 ? "−" : "") + km(Math.abs(me.alt_m));
    rows.push(el("div", { class: "small", text: (me.exact ? t("altitude {a} above the mean radius", { a })
      : t("altitude ~{a} above the ground", { a })) + (me.horizon_m ? " · " + t("horizon {h}", { h: km(me.horizon_m) }) : "") }));
  }
  rows.push(el("div", { class: "small c-dim", text: t("Surface drawn plain: the game's data hold no terrain and not where day and night are.") }));
  return el("div", { class: "sf-sizecard" }, ...rows);
}

// P2 (5.6.0): what the scans found on this body - bio and geo counts, the genera, other signals
const SIG_TONE = { violet: "c-violet", cyan: "c-cyan", amber: "c-amber", green: "c-green" };
function signalCard(gl) {
  const sg = gl.signals;
  if (!sg) return null;
  const rows = [el("div", { class: "sf-park c-cyan", text: "◉ " + t("SIGNALS") })];
  if (sg.bio !== null && sg.bio !== undefined) {
    rows.push(el("div", { class: "small c-green", text: t("Biological: {n}", { n: sg.bio })
      + (sg.genera.length ? " · " + sg.genera.join(", ") : " · " + t("genera not known yet - DSS map the body")) }));
  }
  if (sg.geo !== null && sg.geo !== undefined) rows.push(el("div", { class: "small", text: t("Geological: {n}", { n: sg.geo }) }));
  for (const o of sg.other || []) {
    rows.push(el("div", { class: "small " + (SIG_TONE[o.tone] || ""), text: o.label + (o.count > 1 ? " ×" + o.count : "") }));
  }
  return el("div", { class: "sf-sizecard" }, ...rows);
}

function kindText(m) {
  return markName(m) || (KIND[m.kind] ? t(KIND[m.kind]) : m.kind);
}

function pickRow(m) {
  if (shown === "3d" && globe && m.lat !== undefined && m.lat !== null) {
    setFollow(false, false);                        // the globe stops following: the button says so (M-3)
    globe.lookAt(m.lat, m.lon);
    return;
  }
  if (m.x !== null && m.x !== undefined) { setFollow(false, false); focusOn(m.x, m.y); }
}

// B5: suit oxygen, health and temperature while on foot (Status.json)
function lifeSupport(L) {
  const bar = (v, warn) => el("span", { class: "lbar " + (warn ? "warn" : "") },
    el("i", { style: { width: Math.round(100 * (v || 0)) + "%" } }));
  const tempTag = L.very_cold ? t("very cold") : L.very_hot ? t("very hot") : L.cold ? t("cold") : L.hot ? t("hot") : "";
  const temp = L.temp_k !== null && L.temp_k !== undefined ? fmt(L.temp_k, 0) + " K · " + fmt(L.temp_k - 273.15, 0) + " °C" : "–";
  return el("div", { class: "sf-life" },
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Oxygen") }), bar(L.oxygen, L.low_oxygen),
      el("span", { class: L.low_oxygen ? "c-amber" : "", text: L.oxygen === null || L.oxygen === undefined ? "–" : Math.round(L.oxygen * 100) + " %" })),
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Health") }), bar(L.health, L.low_health),
      el("span", { class: L.low_health ? "c-amber" : "", text: L.health === null || L.health === undefined ? "–" : Math.round(L.health * 100) + " %" })),
    el("div", { class: "small " + (L.very_cold || L.very_hot ? "c-amber" : ""), text: t("Temperature") + ": " + temp + (tempTag ? " · " + tempTag : "") }),
    el("div", { class: "small c-dim", text: (L.breathable ? t("breathable atmosphere") : t("no breathable atmosphere"))
      + (L.gravity !== null && L.gravity !== undefined ? " · " + fmt(L.gravity, 2) + " g" : "") }),
    ...suitRows(data.suit, data.backpack));
}

// M5: suit, its mods and weapons (SuitLoadout) and the backpack on foot
function suitRows(S, B) {
  const rows = [];
  if (S) {
    rows.push(el("div", { class: "small" }, el("span", { class: "c-cyan", text: S.name + (S.class ? " G" + S.class : "") }),
      el("span", { class: "c-dim", text: S.loadout ? " · " + S.loadout : "" })));
    if (S.mods && S.mods.length) rows.push(el("div", { class: "small c-dim", text: S.mods.join(" · ") }));
    for (const w of S.weapons || []) rows.push(el("div", { class: "small" }, "▸ " + (w.name || "?") + (w.class ? " G" + w.class : ""),
      el("span", { class: "c-dim", text: w.mods ? " · " + t("{n} mods", { n: w.mods }) : "" })));
  }
  if (B) {
    const cons = (B.consumables || []).filter(c => c.count).map(c => c.name + " ×" + c.count);
    rows.push(el("div", { class: "small" }, el("span", { class: "c-dim", text: t("Backpack") + " " }),
      cons.length ? cons.join(" · ") : t("no consumables")));
    if (B.items || B.components || B.data) rows.push(el("div", { class: "small c-dim",
      text: t("goods {i} · components {c} · data {d}", { i: B.items, c: B.components, d: B.data }) }));
  }
  return rows;
}

// big compass, heading up: where the parked SRV, the ship and the earlier
// samples lie from here - for a tablet beside the game (solo window)
function compass(d) {
  const size = 220;
  const c = el("canvas", { class: "sf-compass", width: String(size * 2), height: String(size * 2) });
  c.style.width = c.style.height = size + "px";
  const x = c.getContext("2d");
  x.scale(2, 2);
  const R = size / 2 - 14, cx = size / 2, cy = size / 2;
  const head = ((d.me && d.me.heading) || 0) * Math.PI / 180;
  const at = (bearingDeg, r) => { const a = bearingDeg * Math.PI / 180 - head; return [cx + Math.sin(a) * r, cy - Math.cos(a) * r]; };
  x.strokeStyle = alpha("cyan", .35); x.lineWidth = 1;
  x.beginPath(); x.arc(cx, cy, R, 0, Math.PI * 2); x.stroke();
  x.beginPath(); x.arc(cx, cy, R * 0.5, 0, Math.PI * 2); x.globalAlpha = 0.4; x.stroke(); x.globalAlpha = 1;
  for (let b = 0; b < 360; b += 30) {
    const [ax, ay] = at(b, R), [bx, by] = at(b, R - (b % 90 ? 5 : 10));
    x.beginPath(); x.moveTo(ax, ay); x.lineTo(bx, by); x.stroke();
  }
  x.font = "bold 12px monospace"; x.textAlign = "center"; x.textBaseline = "middle";
  for (const [b, s] of [[0, "N"], [90, "E"], [180, "S"], [270, "W"]]) {
    const [tx, ty] = at(b, R + 8); x.fillStyle = b ? C.dim : C.red; x.fillText(s, tx, ty);
  }
  // earlier samples: dots, the ring is 1000 m (log scale), green when far enough
  const logr = (m) => Math.min(1, Math.log10(1 + m) / 3) * (R - 6);
  for (const b of d.bio || []) {
    if (b.done) continue;
    for (const [px, py] of b.points) {
      const dist = Math.hypot(px, py), brg = (Math.atan2(px, py) * 180 / Math.PI + 360) % 360;
      const [dx, dy] = at(brg, logr(dist));
      x.fillStyle = b.range_m && dist >= b.range_m ? C.green : C.amber;
      x.globalAlpha = d.active && !b.active ? 0.3 : 1;
      x.beginPath(); x.arc(dx, dy, b.active ? 4 : 3, 0, Math.PI * 2); x.fill();
      x.globalAlpha = 1;
    }
  }
  // the vehicles: arrows to the rim, with the distance
  for (const [key, colr, sym] of [["parked", C.amber, "SRV"], ["ship", C.cyan, "SHIP"]]) {
    const v = d[key];
    if (!v || v.bearing === undefined) continue;
    const [tx, ty] = at(v.bearing, R - 4), [sx, sy] = at(v.bearing, 18);
    x.strokeStyle = colr; x.lineWidth = 3; x.beginPath(); x.moveTo(sx, sy); x.lineTo(tx, ty); x.stroke();
    const a = v.bearing * Math.PI / 180 - head;
    x.fillStyle = colr; x.beginPath();
    x.moveTo(tx + Math.sin(a) * 6, ty - Math.cos(a) * 6);
    x.lineTo(tx + Math.sin(a + 2.5) * 9, ty - Math.cos(a + 2.5) * 9);
    x.lineTo(tx + Math.sin(a - 2.5) * 9, ty - Math.cos(a - 2.5) * 9); x.closePath(); x.fill();
    const [lx, ly] = at(v.bearing, R * 0.62);
    x.font = "bold 11px monospace";
    const txt = sym + " " + (v.dist_m >= 1000 ? fmt(v.dist_m / 1000, 1) + " km" : fmt(v.dist_m, 0) + " m");
    const w = x.measureText(txt).width + 6;
    x.fillStyle = alpha("panel", .85); x.fillRect(lx - w / 2, ly - 8, w, 16);
    x.fillStyle = colr; x.fillText(txt, lx, ly);
  }
  // you, nose up
  x.fillStyle = C.white; x.beginPath(); x.moveTo(cx, cy - 10); x.lineTo(cx + 6, cy + 7); x.lineTo(cx, cy + 3); x.lineTo(cx - 6, cy + 7); x.closePath(); x.fill();
  x.font = "11px monospace"; x.fillStyle = C.dim;
  x.fillText(fmt((d.me && d.me.heading) || 0, 0) + "°", cx, cy + 22);
  return el("div", { class: "sf-compass-box", title: t("heading up · dots: earlier samples (green = far enough) · ring 1 km") }, c);
}


// a species being sampled: samples, distance to the last one, the colony range
function begunRow(b, d) {
  const n = b.samples !== undefined ? b.samples : b.points.length;
  const txt = b.nearest_m !== undefined
    ? b.species + " " + n + "/3 · " + fmt(b.nearest_m, 0) + " m / " + (b.range_m || "?") + " m"
    : b.species + " · " + n + "/3";
  return el("div", { class: (b.ok ? "c-green" : "c-amber") + (b.active ? " sf-active" : d.active ? " sf-dim" : ""),
    title: b.active ? t("species being worked on - bright on the map") : "",
    text: (b.active ? "▶ " : "") + (b.ok ? "OK  " : "▲  ") + txt });
}

function bioValue(r) {
  if (!r.value) return el("span", { class: "sf-val" });
  return el("span", { class: "sf-val", text: (r.est ? "~" : "") + fmt(r.value / 1e6, 1) + " M",
    title: r.est ? t("estimated from your sales of this genus") : t("paid in your own sales") });
}

// 5.1.0 (bio display, variant 1): every collectable bio of the body, with
// its value - finished paler, begun as before, not started violet
function bioRows(d) {
  const all = d.bio_all;
  if (!all || !all.rows.length) {
    return (d.bio || []).map(b => b.done
      ? el("div", { class: "c-green small", text: "✔ " + t("{s} analysed", { s: b.species }) }) : begunRow(b, d));
  }
  const live = new Map((d.bio || []).map(b => [b.species, b]));
  const out = [el("div", { class: "sf-bio-h", text: t("BIO · {n} SIGNALS", { n: Math.max(all.signals, all.rows.length) }) })];
  if (archiveLoading(d)) out.push(journalsLine("Cr · "));        // F9 (5.4): what your sales paid follows
  for (const r of all.rows) {
    const name = r.species || r.genus;
    if (r.state === "begun" && live.has(r.species)) {
      out.push(el("div", { class: "sf-bio" }, begunRow(live.get(r.species), d), bioValue(r)));
    } else if (r.state === "begun") {
      out.push(el("div", { class: "sf-bio c-amber" }, el("span", { text: "▲  " + name + " " + r.samples + "/3" }), bioValue(r)));
    } else if (r.state === "done") {
      out.push(el("div", { class: "sf-bio sf-done" }, el("span", { text: "✔ " + name + " 3/3" }), bioValue(r)));
    } else {
      out.push(el("div", { class: "sf-bio c-violet" }, el("span", { text: "○ " + name + " 0/3" }), bioValue(r)));
    }
  }
  if (all.signals > all.rows.length) {
    out.push(el("div", { class: "small c-dim", text: t("{n} more signals - map the body (DSS) for the genera",
      { n: all.signals - all.rows.length }) }));
  }
  return out;
}

// a body from the SYSTEM map: back there first, or to the body you are on
function pickBack() {
  return el("div", { class: "sys-back-row" },
    el("button", { class: "sys-back sys-back-main", text: "← " + t("back to SYSTEM"),
      title: t("back to the system map where you opened this body"),
      onclick: () => { unpick(); if (ctxRef) ctxRef.show("tactical"); } }),
    el("button", { class: "sys-back", text: "⟲ " + t("the body you are on"),
      onclick: () => { unpick(); if (ctxRef) update(ctxRef, "data"); } }));
}

function render() {
  if (!root) return;
  info.replaceChildren(); list.replaceChildren();
  if (pick) info.append(pickBack());
  if (!data || !data.body) {
    info.append(el("div", { class: "empty" }, t("NO SURFACE DATA"), el("br"),
      el("span", { class: "c-dim", text: t("Land on a body – your track and finds appear here.") })));
    draw(); return;
  }
  info.append(el("div", { class: "sf-title" }, el("span", { class: "c-cyan", text: data.short || data.body }),
    el("span", { class: "c-dim", text: " · " + (data.system || "") + (data.gravity_g !== undefined && data.gravity_g !== null ? " · " + fmt(data.gravity_g, 2) + " g" : "") })));
  info.append(el("div", { class: "c-dim small", text: data.here ? t("LIVE · you are here") : t("last visit – not live") }));
  if (shown === "3d" && data.globe) {
    info.append(sizeCard(data));
    const sig = signalCard(data.globe);
    if (sig) info.append(sig);
  }
  if (data.here && data.me && data.me.vehicle) info.append(el("div", { class: "small c-amber", text: t("in the {v}", { v: data.me.vehicle }) }));
  if (data.here && data.rhino) info.append(rhinoHold(data.rhino));
  if (data.life) info.append(lifeSupport(data.life));
  if (data.here && data.me && (data.parked || data.ship || (data.bio || []).some(b => !b.done && b.points.length)))
    info.append(compass(data));
  if (data.me && data.me.alt !== null && data.me.alt !== undefined)
    info.append(el("div", { class: "small", text: t("Altitude {a} m · heading {h}°", { a: fmt(data.me.alt, 0), h: fmt(data.me.heading, 0) }) }));
  if (data.here && data.approach) info.append(approachCard(data.approach));
  for (const [key, colr] of [["parked", "c-amber"], ["ship", "c-cyan"]]) {
    const v = data[key];
    if (!v) continue;
    const where = v.dist_m !== undefined ? fmt(v.dist_m, 0) + " m · " + fmt(v.bearing, 0) + "°" : t("position saved");
    const what = key === "parked" ? t("{v} PARKED", { v: vehicleLabel(key, v) })
      : v.hover ? t("SHIP HOVERING") : t("SHIP LANDED");
    const leaves = v.hover ? " · " + t("leaves at 2.1 km") : "";
    info.append(el("div", { class: "sf-park " + colr }, (key === "parked" ? "◆ " : "▼ ") + what + "  " + where + leaves));
  }
  // 4.12: dropped from a hover or sent away - the ship has flown off
  if (data.here && data.ship_away && !(data.me && data.me.mode === "ship")) info.append(shipAway(data.ship_away));
  info.append(...bioRows(data));
  const ms = [...data.marks].reverse().slice(0, 60);
  for (const m of ms) {
    list.append(el("div", { class: "sf-row" + (m.x === null ? "" : " sf-pick"), onclick: () => pickRow(m),
      title: m.x === null ? "" : t("show on the map") },
      el("span", { class: "sf-ic", text: ICON[m.kind] || "·", style: { color: TONE[m.kind] || "" } }),
      el("span", { class: "sf-k", text: kindText(m) }),
      el("span", { class: "sf-l", text: (m.label || "") + (m.mission ? " · " + missionText(m.mission) : "") }),
      el("span", { class: "sf-d c-dim", text: m.dist_m !== undefined ? fmt(m.dist_m, 0) + " m · " + fmt(m.bearing, 0) + "°" : (m.x === null ? t("no position") : "") })));
  }
  draw();
}
