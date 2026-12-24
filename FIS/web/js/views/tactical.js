// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// SYSTEM – the current system in 3D (view id "tactical").
// Three.js (shipped) where WebGL works, otherwise the 2D canvas fallback.

import { el, frame, fmt, chip, ago, classDe, fixLabel, ageText, archiveLoading, journalsLine } from "../ui.js";
import { t, N_ } from "../i18n.js";

// SYSTEM REPORT: the server sends facts (fis/science.system_report), the words are here
const SYS_SECTION = { class: N_("Classification"), record: N_("Record"), biology: N_("Biology"), geology: N_("Geology"),
  resources: N_("Resources"), notable: N_("Notable"), hazards: N_("Hazards"), advice: N_("Recommendation") };
const SYS_REPORT = {
  sys_bodies: N_("{stars} star(s) of class {types} and {planets} planets and moons in the database ({known} bodies in the system)."),
  sys_fss_done: N_("FSS complete - every body found."),
  sys_fss_open: N_("FSS not complete - there is more to find."),
  sys_first: N_("{n} bodies discovered first by you."),
  sys_valuable: N_("Valuable: {list}."),
  sys_bio: N_("{n} biological signals on {p} planets, {done} analysed."),
  sys_geo: N_("{n} geological signals on {p} bodies."),
  sys_rings: N_("{n} ringed planets: {list}."),
  sys_jumponium: N_("Every premium FSD injection material on: {list}."),
  sys_eccentric: N_("Highly eccentric orbits: {list}."),
  sys_fast_orbit: N_("Around their parent in under 6 hours: {list}."),
  sys_fast_spin: N_("Days shorter than an hour: {list}."),
  sys_close: N_("Moons close above their planet: {list}."),
  sys_many_moons: N_("Many moons: {list}."),
  sys_nested: N_("Moons of moons: {list}."),
  sys_landable_atmo: N_("Landable with an atmosphere: {list}."),
  sys_far: N_("Far out (over 100,000 LS): {list}."),
  sys_neutron: N_("Neutron star {name}: its jet cones damage the FSD - and supercharge it (range ×4)."),
  sys_white_dwarf: N_("White dwarf {name}: its jet cones supercharge the FSD (range ×1.5), at a cost to the FSD."),
  sys_black_hole: N_("Black hole {name}: mind the lensing on approach."),
  sys_heavy: N_("Heavy landings: {list}."),
  sys_next_fss: N_("Next: finish the FSS."),
  sys_next_dss: N_("Next: map {n} with the DSS ({list})."),
  sys_next_bio: N_("Next: {n} biological signals still to analyse."),
  sys_next_done: N_("Nothing left to do here - jump on."),
};
const SYS_LEVEL = { good: "c-green", warn: "c-amber", danger: "c-red", info: "" };
const REVISIT_DAYS = 7;      // 5.5: older own scans - a new one checks the orbit model over that time
import { bodyCount, buildScene, dbNote, drawOverlay, groupBounds, pick } from "./scene.js";
import { create2D } from "./render2d.js";
import { handOver } from "./jumpplan.js";
import { rememberButton } from "./returnpoints.js";
import { toolLinks } from "../toollinks.js";

let root, stage, overlay, side, ctxRef;
let renderer = null;
let scene = null;
let screen = new Map();
let hover = null;
let lastSysId = null, lastNext = null;
const prefs = {
  mode: localStorage.getItem("fis.tac.mode") || "log",
  autofocus: localStorage.getItem("fis.tac.autofocus") !== "0",
};

export function mount(r, ctx) {
  root = r; ctxRef = ctx;
  root.classList.add("tac-view");
  stage = el("div", { class: "tac-stage" });
  overlay = el("canvas", { class: "tac-overlay" });
  // 5.3: why the map is empty - no body scanned yet (model.map_note)
  stage.append(overlay, el("div", { id: "tac-note", class: "tac-note", hidden: true }));
  side = el("aside", { class: "tac-side" });
  const bar = el("div", { class: "tac-bar" },
    el("button", { id: "tac-mode", onclick: toggleMode, title: t("Distance scale") }),
    el("button", { id: "tac-auto", onclick: toggleAuto, title: t("Focus the planet group of the next stop automatically") }),
    el("button", { onclick: () => renderer && renderer.overview(false), text: t("Overview") }),
    el("button", { id: "tac-pos", onclick: togglePos }),
    el("span", { id: "tac-engine", class: "c-dim" }),
    el("span", { id: "tac-fix", class: "tac-fix" }));
  root.append(el("div", { class: "tac-main" }, bar, stage), side);
  syncButtons();
  initRenderer();
  stage.addEventListener("pointermove", onMove);
  stage.addEventListener("click", onClick);
  stage.addEventListener("dblclick", onDbl);
  new ResizeObserver(sizeOverlay).observe(stage);
  sizeOverlay();
}

async function initRenderer() {
  const eng = () => document.getElementById("tac-engine");
  try {
    // ?2d forces the canvas view (weak tablets, or to test the fallback)
    if (new URLSearchParams(location.search).has("2d")) throw new Error("2d requested");
    const mod = await Promise.race([
      import("./render3d.js"),
      new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), 30000)),   // a tablet on Wi-Fi
    ]);
    renderer = mod.create3D(stage);
    eng().textContent = "3D · Three.js";
  } catch (err) {
    renderer = create2D(stage);
    eng().textContent = err.message === "2d requested" ? t("2D · chosen with ?2d") : t("2D · offline (Three.js not reachable)");
    eng().className = "c-amber";
  }
  renderer.onFrame = redrawOverlay;
  if (scene) renderer.setScene(scene, false);
  focusNext(true);
}

function sizeOverlay() {
  const dpr = window.devicePixelRatio || 1;
  overlay.width = Math.max(1, stage.clientWidth * dpr);
  overlay.height = Math.max(1, stage.clientHeight * dpr);
  overlay.style.width = stage.clientWidth + "px";
  overlay.style.height = stage.clientHeight + "px";
  redrawOverlay();
}

function redrawOverlay() {
  if (!renderer || !scene) { overlay.getContext("2d").clearRect(0, 0, overlay.width, overlay.height); return; }
  const sel = ctxRef.store.selected;
  screen = drawOverlay(overlay.getContext("2d"), overlay.width, overlay.height, scene, renderer.project, {
    selected: sel && scene && ctxRef.store.system && sel.id64 === ctxRef.store.system.id64 ? sel.body_id : null,
    hover: hover,
    radius: (b) => renderer.radiusPx(b.size, b.p),
  });
}

function syncButtons() {
  const m = document.getElementById("tac-mode");
  if (m) m.textContent = prefs.mode === "log" ? t("Scale: LOG") : t("Scale: LINEAR");
  const a = document.getElementById("tac-auto");
  if (a) { a.textContent = t("Auto focus"); a.setAttribute("aria-pressed", prefs.autofocus ? "true" : "false"); }
  syncPos();
}
function toggleMode() {
  prefs.mode = prefs.mode === "log" ? "lin" : "log";
  localStorage.setItem("fis.tac.mode", prefs.mode);
  syncButtons(); rebuild(false);
}
// Z3a: where the bodies stand - at their scan, or carried along their orbits to now
function syncPos() {
  const b = document.getElementById("tac-pos"), P = ctxRef && ctxRef.store.system && ctxRef.store.system.positions;
  if (!b) return;
  b.hidden = !P;
  if (!P) return;
  b.textContent = P.mode === "now" ? t("Positions: now") : t("Positions: scan time");
  b.setAttribute("aria-pressed", P.mode === "now" ? "true" : "false");
  const O = P.orbit;
  b.title = (O ? t("Orbit model hits {p} % (n {n}).", { p: fmt(O.ok_pct, 1), n: fmt(O.n, 0) })
    : t("Orbit model: no later sightings yet.")) + " "
    + t("Default: now from 90 % hits, else scan time.") + (P.auto ? " " + t("(default)") : "");
}
function togglePos() {
  const P = ctxRef.store.system && ctxRef.store.system.positions;
  if (!P) return;
  const next = P.mode === "now" ? "scan" : "now";
  if (next === P.default) localStorage.removeItem("fis.sys.pos");
  else localStorage.setItem("fis.sys.pos", next);
  ctxRef.refresh("system");
}
function toggleAuto() {
  prefs.autofocus = !prefs.autofocus;
  localStorage.setItem("fis.tac.autofocus", prefs.autofocus ? "1" : "0");
  syncButtons();
  if (prefs.autofocus) focusNext(true);
}

function rebuild(keepView) {
  const sys = ctxRef.store.system;
  scene = sys && sys.bodies && sys.bodies.length ? buildScene(sys, prefs.mode) : null;
  if (scene) {
    scene.carrier = sys.carrier || null; scene.carrierIn = sys.carrier_incoming || null;
    // S2: stations you docked at beside their body; carriers: your favourites
    // as long as their newest known position is here (beside the main star
    // when no docking placed them), other carriers for a day after docking
    scene.places = (sys.poi || []).filter((p) => p.map).concat(sys.fav_here || []);
  }
  if (renderer) {
    if (scene) renderer.setScene(scene, keepView);
    else renderer.setScene({ bodies: [], route: [], rings: [], extent: 10, byId: new Map() }, false);
  }
  redrawOverlay();
}

function focusGroupOf(bodyId) {
  if (!scene || !renderer) return;
  const b = scene.byId.get(bodyId);
  if (!b) return;
  const g = groupBounds(scene, b.group);
  if (g) renderer.focus(g.c, g.r);
}

function focusNext(force) {
  const sys = ctxRef.store.system;
  if (!prefs.autofocus || !sys || !sys.route || !renderer || !scene) return;
  const nx = sys.route.next;
  if (!force && nx === lastNext) return;
  lastNext = nx;
  const leg = nx ? sys.route.legs[nx - 1] : null;
  if (leg) focusGroupOf(leg.body_id);
}

// ------------------------------------------------------------ interaction
function localXY(e) { const r = stage.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
function onMove(e) {
  if (!scene) return;
  const [x, y] = localXY(e);
  const b = pick(screen, scene, x, y);
  const id = b ? b.id : null;
  stage.style.cursor = b ? "pointer" : "";
  if (id !== hover) { hover = id; redrawOverlay(); }
}
function onClick(e) {
  if (!scene || (renderer && renderer.dragged)) return;
  const [x, y] = localXY(e);
  const b = pick(screen, scene, x, y);
  if (b) ctxRef.select(ctxRef.store.system.id64, b.id, false);
}
function onDbl(e) {
  if (!scene) return;
  const [x, y] = localXY(e);
  const b = pick(screen, scene, x, y);
  if (b) focusGroupOf(b.id);
}

// ------------------------------------------------------------- side panel
const RING_CLS = { Icy: N_("icy"), Rocky: N_("rocky"), Metalic: N_("metallic"), MetalRich: N_("metal-rich") };
function ringClass(c) {
  const k = String(c || "").replace("eRingClass_", "").replace(/[$;]/g, "");
  return RING_CLS[k] ? t(RING_CLS[k]) : (k || "?");
}

// HZ2 (user 05.12.): the stars with jet cones, under the star's hazard line.
// Which way the cones point is not in the game data (only the axial tilt is),
// so no direction is drawn - the map marks the star with a hazard ring.
function jetLines(sys, kind, rows, done) {
  for (const b of sys.bodies || []) {
    const j = b.jet;
    if (j !== kind || done.has(b.body_id)) continue;
    done.add(b.body_id);
    rows.push(el("div", { class: "sr-line c-amber", title: t("jet cones – direction not in the game data") },
      t("◌ Jet cones of {name}: marked on the map, direction not in the game data", { name: b.short || b.name || "?" })));
  }
}

function systemReport(sys) {
  if (!sys.report || !sys.report.length) return null;
  const rows = [], jetSeen = new Set();
  let last = null;
  for (const f of sys.report) {
    if (f.section !== last) { rows.push(el("div", { class: "sr-h", text: t(SYS_SECTION[f.section] || f.section) })); last = f.section; }
    const v = {};
    for (const [k, x] of Object.entries(f.v || {})) v[k] = typeof x === "number" ? fmt(x, 0) : (x ?? "–");
    rows.push(el("div", { class: "sr-line " + (SYS_LEVEL[f.level] || "") }, t(SYS_REPORT[f.id] || f.id, v)));
    if (f.id === "sys_neutron" || f.id === "sys_white_dwarf") jetLines(sys, f.id.slice(4), rows, jetSeen);
  }
  rows.push(el("div", { class: "c-dim small", text: t("Rule-based from the journal and the plugin database – no AI.") }));
  return frame(t("SYSTEM REPORT"), "", rows, { src: "system.map", cls: "sr-frame", appear: false });
}

// M10: points of interest - stations, settlements, carriers, beacons
const POI_ICON = { station: "▣", settlement: "⌂", carrier: "◈", extraction: "⛏", beacon: "◎" };
const POI_KIND = { station: N_("station"), settlement: N_("settlement"), carrier: N_("fleet carrier"),
  extraction: N_("extraction site"), beacon: N_("nav beacon") };
// A1: may we dock at this carrier? Where the access is known, with source and date
const ACCESS_SRC = { market: N_("its market"), journal: N_("your docking"), Spansh: "Spansh" };
function accessTag(p) {
  if (!p.access) return null;
  const tip = t("docking access: {a}", { a: p.access_word || "–" }) + " · " + t(ACCESS_SRC[p.access_src] || p.access_src || "")
    + (p.access_ts ? " · " + String(p.access_ts).slice(0, 10) : "");
  return p.access === "dock"
    ? el("span", { class: "chip mapped", title: tip, text: t("dockable") })
    : el("span", { class: "chip", title: tip, text: t("friends/squadron only") });
}

function poiFrame(sys) {
  // F9 (5.4): the places come from your journals - "reading" until they are read
  if (sys.poi === null && archiveLoading(sys)) return frame(t("POINTS OF INTEREST"), "", journalsLine(), { src: "system.poi", cls: "sr-frame", appear: false });
  const list = sys.poi || [];
  if (!list.length) return null;
  const CARRIERS_SHOWN = 8;                // the latest sightings; the bubble has dozens
  const nCar = list.filter(p => p.kind === "carrier").length;
  let car = 0;
  const shown = list.filter(p => p.kind !== "carrier" || car++ < CARRIERS_SHOWN);
  const rows = shown.map(p => {
    const bits = [t(POI_KIND[p.kind] || p.kind)];
    if (p.body) bits.push(p.body);
    if (p.near && !p.own) bits.push(t("near {b}", { b: p.near.short }));   // own carrier: its own BodyID counts
    if (p.here_now && p.here_source === "Spansh") bits.push(t("here per Spansh {d}", { d: String(p.here_ts || "").slice(0, 10) }));
    if (p.dist_ls !== undefined && p.dist_ls !== null) bits.push(fmt(p.dist_ls, 0) + " LS");
    if (p.docked) bits.push(t("docked"));
    if (p.seen) bits.push(t("seen {d}", { d: String(p.seen).slice(0, 10) }));
    return el("div", { class: "sr-line" },
      p.favourite ? el("span", { class: "poi-fav", title: t("favourite"), text: "★ " }) : null,
      el("span", { class: "c-cyan", text: (POI_ICON[p.kind] || "·") + " " + p.name }),
      accessTag(p),
      el("span", { class: "c-dim small", text: "  " + bits.join(" · ") }));
  });
  if (sys.poi_hidden) rows.push(el("div", { class: "c-dim small", text: t("{n} carriers that refuse docking hidden", { n: sys.poi_hidden }) }));
  if (nCar > CARRIERS_SHOWN) rows.push(el("div", { class: "c-dim small", text: t("+{n} more fleet carriers seen here", { n: nCar - CARRIERS_SHOWN }) }));
  rows.push(el("div", { class: "c-dim small", text: t("From your own journals - carriers move on.") }));
  return frame(t("POINTS OF INTEREST"), String(list.length), rows, { src: "system.poi", cls: "sr-frame", appear: false });
}

// another system pinned (?system=, from ATLAS, GALAXY, MINING): one click
// back to the live system you are in - the rest of the address stays
function backToCurrent() {
  const p = ctxRef.pin && ctxRef.pin();
  if (p) return pinnedBack(p);
  const q = new URLSearchParams(location.search);
  if (!/^\d+$/.test(q.get("system") || "")) return null;
  return el("button", { class: "sys-back", text: "⟲ " + t("back to the current system"),
    title: t("show the system you are in, live"),
    onclick: () => { q.delete("system"); const s = q.toString(); location.href = location.pathname + (s ? "?" + s : "") + "#tactical"; } });
}

// 20.12.2026: a system opened in this window from GALAXY - back to the map as it
// was left (open the next one from there), or to the live system, or its own window
function pinnedBack(p) {
  const row = el("div", { class: "sys-back-row" });
  if (p.from) row.append(el("button", { class: "sys-back sys-back-main", text: "← " + t("back to {v}", { v: p.label || p.from }),
    title: t("back to the map where you opened this system"), onclick: () => ctxRef.unpin(true) }));
  row.append(el("button", { class: "sys-back", text: "⟲ " + t("back to the current system"),
    title: t("show the system you are in, live"), onclick: () => ctxRef.unpin(false) }));
  row.append(el("button", { class: "sys-back", text: "↗ " + t("own window"),
    title: t("open this system in a window of its own"),
    onclick: () => { const w = window.open(location.pathname + "?solo=tactical&system=" + p.id, "fis-detail", "popup,width=1280,height=860"); if (w) w.focus(); } }));
  return row;
}

// 5.3: the FSS discovery scan only counts bodies - their place comes with a scan
function mapNoteText(n) {
  if (!n.known) return t("No map yet: no body scanned. The FSS discovery scan finds the bodies, resolving them in the FSS places them.");
  return t("No map yet: {s} of {k} bodies scanned. The discovery scan only counts them.", { s: n.scanned, k: n.known }) + " "
    + (n.beacon ? t("Scan the nav beacon here (every body at once) or resolve them in the FSS.")
      : t("Resolve them in the FSS (zoom in on each)."));
}
const MAP_NOTE_TIP = N_("A body's place comes with its scan. After a carrier jump the game scans not even the arrival star.");
function syncNote(sys) {
  const box = document.getElementById("tac-note"), n = sys && sys.map_note;
  if (!box) return;
  box.hidden = !n;
  box.textContent = n ? mapNoteText(n) : "";
  box.title = n ? t(MAP_NOTE_TIP) : "";
}

function renderSide() {
  const sys = ctxRef.store.system;
  syncPos();
  syncNote(sys);
  side.replaceChildren();
  if (!sys) {
    // a pinned system still loading (or failed): the way back stands already, and it says loading
    // (audit 20.12.2026, W-11: it said "reading the journal" and had no way back but a tab)
    const back = backToCurrent();
    side.append(frame("SYSTEM", "", [back, el("div", { class: "empty",
      text: t(back ? "loading …" : "No system known yet – reading the journal …") })].filter(Boolean)));
    return;
  }
  const head = [
    el("div", { class: "tac-sys" }, sys.name || "?"),
    el("div", { class: "c-dim" }, (sys.star_class ? t("Star") + " " + sys.star_class + " · " : "") +
      t("{n} bodies", { n: sys.body_count ? bodyCount(sys.bodies) + "/" + sys.body_count : bodyCount(sys.bodies) }) +
      (sys.fss_complete ? " · " + t("FSS complete") : "")),
  ];
  // SK1: the Kepler watch - positions the game's own arrival distances confirm
  const kw = sys.kepler;
  if (kw && kw.checked) head.push(el("div", { class: kw.trusted ? "c-amber" : "c-dim",
    title: t("Each scan says how far the body is from the arrival star. Within 1 % of its own orbit counts as confirmed; more than 5 % off, the body is placed at the game's distance."),
    text: t("positions checked {n}/{m}", { n: kw.ok, m: kw.checked })
      + (kw.trusted ? " · " + t("{k} placed by the game's distance", { k: kw.trusted }) : "") }));
  // 5.5 (user 16.12.): on a revisit a new scan checks the orbits over the time since - your journals show
  // the game writes a new Scan with the distance after a DSS map, a nav beacon scan or an FSS rescan
  if (sys.scanned_ts && Date.now() / 1000 - sys.scanned_ts > REVISIT_DAYS * 86400) head.push(el("div", { class: "c-cyan small",
    title: t("Each new scan records the body's distance at that moment; the FIS compares it with the orbit from your first scan (STATISTICS > LEARNING STATUS, orbit model hits). The nav beacon covers every body at once."),
    text: t("last scan {a} · a DSS map, the nav beacon or an FSS rescan checks the orbits over that time", { a: ageText(t, sys.scanned_ts) }) }));
  // F9 (5.4): time here, your carrier, the nav beacon and the places follow once the journals are read
  if (archiveLoading(sys)) head.push(journalsLine("◌ "));
  // own-4: the time spent here so far against the route's first estimate after the FSS
  const th = sys.time_here;
  if (th && (th.minutes || th.estimate)) {
    const hm = (m) => Math.floor(m / 60) + ":" + String(Math.round(m % 60)).padStart(2, "0");
    head.push(el("div", { class: th.ratio > 1.5 ? "c-amber" : "c-dim",
      title: t("From your journals: arrival to the next jump, pauses of 30 min left out. The estimate is the route's first one after your FSS (STATISTICS > TIME PER SYSTEM)."),
      text: t("here {h} h", { h: hm(th.minutes) }) + (th.estimate ? " · " + t("estimate ~{e} h", { e: hm(th.estimate) }) : "")
        + (th.ratio ? " · ×" + fmt(th.ratio, 1) : "") }));
  }
  if (sys.carrier) {
    const c = sys.carrier, at = c.body_id !== null && c.body_id !== undefined && sys.bodies.find((b) => b.body_id === c.body_id);
    head.push(el("div", { class: "c-amber", text: (c.expected ? t("Your carrier {n} should be here", { n: c.name || "" })
      : t("Your carrier {n} is here", { n: c.name || "" })) + (at ? " · " + (at.short || at.name) : "") }));
  }
  if (sys.carrier_incoming) {
    const c = sys.carrier_incoming;
    head.push(el("div", { class: "c-amber", text: t("Your carrier {n} jumps here · {t}", { n: c.name || "",
      t: c.departure ? new Date(c.departure * 1000).toLocaleString() : "?" }) }));
  }
  if (sys.map_note) head.push(el("div", { class: "c-amber", title: t(MAP_NOTE_TIP), text: "◌ " + mapNoteText(sys.map_note) }));
  if (sys.nav_beacon) head.push(el("div", { class: "c-cyan",
    title: t("The beacon hands over every body: data, but no discovery and no exploration data of your own – mapping and bio still count."),
    text: "◈ " + (sys.nav_beacon.bodies ? t("nav beacon scanned – all {n} bodies known", { n: sys.nav_beacon.bodies })
      : t("nav beacon scanned – all bodies known")) + (sys.nav_beacon.ts ? " · " + String(sys.nav_beacon.ts).slice(0, 10) : "") }));
  // lost with the ship: what to redo here
  if (sys.lost) head.push(el("div", { class: "c-red",
    title: t("Unsold data went down with the ship - these bodies are planned again."),
    text: "✖ " + t("data lost in the crash: {n} bodies to redo", { n: sys.lost.bodies })
      + (sys.lost.bio.length ? " · " + t("bio: {s}", { s: sys.lost.bio.join(", ") }) : "") }));
  // C1: what is shown is your own exploration; the knowledge is shared
  if (sys.also_by && sys.also_by.length) head.push(el("div", { class: "c-dim",
    title: t("Scans, maps and samples are kept per commander; what was found here is shared."),
    text: t("also explored by {n}", { n: sys.also_by.join(", ") }) }));
  // I1: "in no database" only where a source was really asked
  const note = dbNote(sys);
  // SC1 (5.1.0): each source with its age - the databases' report, your own scans
  const known = sys.known_sources.length ? t("known: {s}", { s: sys.known_sources.join(", ") })
    + (sys.known_updated ? " · " + t("updated {a}", { a: ageText(t, sys.known_updated) }) : "") : "";
  const own = sys.scanned_ts ? t("your scans: journal, {a}", { a: ageText(t, sys.scanned_ts) }) : "";
  if (known || own) head.push(el("div", { class: "c-dim small", text: [known, own].filter(Boolean).join(" · ") }));
  if (note === "inhabited") head.push(el("div", { class: "c-dim", text: t("inhabited – known to the databases") }));
  else if (note === "unchecked") head.push(el("div", { class: "c-dim", text: t("not checked – outside our data frame") }));
  else if (note === "stub") head.push(el("div", { class: "c-dim", text: t("name only") }));
  else if (note === "proven") head.push(el("div", { class: "c-dim", text: t("was in no database when it was checked") }));
  else if (note === "none") head.push(el("div", {}, chip(t("in no database"), "first")));
  // 5.3 RETURN POINTS: a system not in the plugin's database has its name only in the journal
  const live = ctxRef.store.live && ctxRef.store.live.system;
  const rpName = sys.name || (live && live.id64 && live.id64 === sys.id64 ? live.name : null);
  if (rpName) head.push(el("div", { class: "row-btns rp-add" }, rememberButton(rpName, sys.id64)));
  const back = backToCurrent();
  if (back) side.append(back);
  side.append(frame("SYSTEM", sys.visited ? t("visited") : "", head, { src: "system.map", kind: note === "none" ? "disc" : "", appear: false }));

  const report = systemReport(sys);                        // null: no report - append(null) would write "null"
  if (report) side.append(report);
  const poi = poiFrame(sys);
  if (poi) side.append(poi);

  // flight plan
  const r = sys.route;
  if (r && r.legs.length) {
    const list = el("ol", { class: "legs" });
    for (const l of r.legs) {
      const cls = ["leg", l.done ? "done" : "", l.lost ? "lost" : "", r.next === l.n ? "next" : "", l.group_start && l.n > 1 ? "gs" : "",
        ctxRef.store.selected && ctxRef.store.selected.body_id === l.body_id ? "sel" : ""].join(" ");
      list.append(el("li", { class: cls, onclick: () => { ctxRef.select(sys.id64, l.body_id, false); focusGroupOf(l.body_id); },
                              ondblclick: () => ctxRef.select(sys.id64, l.body_id, true) },
        el("span", { class: "lg-n", text: String(l.n).padStart(2, "0") }),
        el("span", { class: "lg-name", text: (l.moon ? "  " : "") + l.short }),
        el("span", { class: "lg-ls", text: fmt(l.leg_ls, 0) + " LS" }),
        el("span", { class: "lg-min", text: "~" + fmt(Math.max(1, l.leg_min), 0) + "′" }),
        el("div", { class: "lg-work", text: l.work || "" })));
    }
    const tag = "~" + fmt(r.total_min, 0) + " min";      // the head is narrow: the rest is the first line
    const plan = [el("div", { class: "c-dim small", text: (r.full_tour ? t("all done · full tour") + " · " : "")
      + fmt(r.total_ls, 0) + " LS · " + (r.calibrated ? t("times: journal") : t("times: default")) })];
    if (r.start) plan.push(el("div", { class: "c-cyan small", text: "◇ " + t("starts at your carrier ({b}) – you arrived on board", { b: r.start.short || r.start.name || "?" }) }));
    plan.push(el("div", { class: "scroll legs-box" }, list));
    side.append(frame(t("FLIGHT PLAN"), tag, plan, { src: "system.map", appear: false }));
  } else if (sys.bodies && sys.bodies.length) {
    // never just gone: say why there is nothing to fly to
    side.append(frame(t("FLIGHT PLAN"), (r && r.filters ? r.filters.join(", ") : ""),
      el("div", { class: "c-dim small", text: t("No stop under the route filter – nothing left to do here, or only stars known so far (FSS).") }),
      { src: "system.map", appear: false }));
  }

  // biology of the system: what is done, being sampled, still to find
  if (sys.bio && sys.bio.length) {
    const box = el("div", { class: "scroll bio-box" });
    let nDone = 0, nOpen = 0;
    for (const b of sys.bio) {
      const rows = [];
      // M1: what is still to do comes first; analysed species fold into one
      // line (names on hover) so finished work does not crowd the list
      const done = b.species.filter(s => s.state === "done");
      for (const s of b.species) {
        if (s.state === "done") { nDone++; continue; }
        nOpen++;
        rows.push(el("div", { class: "bio-sp c-amber", text: "◐ " + s.samples + "/3 " + s.species }));
      }
      for (const g of b.missing) { nOpen++; rows.push(el("div", { class: "bio-sp c-violet", text: "? " + t("{g} – not found yet", { g }) })); }
      // 4.11.1: Brain Trees report one signal, but a body can carry several species
      for (const g of b.multi || []) {
        rows.push(el("div", { class: "bio-sp c-dim small", text: "ⓘ " + t("{g}: one signal, can be several species - scan the trees nearby", { g }) }));
        // BT2: how many it was on the bodies found so far - a lower bound
        const ms = (sys.bio_multi || {})[g];
        if (ms && ms.n) rows.push(el("div", { class: "bio-sp c-dim small",
          title: t("Species per signal on the bodies found so far (codex and samples) - trees out of sight are missing, so it is a lower bound."),
          text: "  " + t("so far ~{m} species per signal ({lo}–{hi}, {n} bodies)", { m: fmt(ms.mean, 1), lo: ms.lo, hi: ms.hi, n: ms.n }) }));
      }
      if (done.length) rows.push(el("div", { class: "bio-sp c-green" + (rows.length ? " small" : ""), title: done.map(s => s.species).join(", "),
        text: "✔ " + (done.length === 1 ? done[0].species : t("{n} analysed", { n: done.length })) }));
      if (!b.species.length && !b.missing.length)
        rows.push(el("div", { class: "bio-sp c-dim", text: b.hint || t("FSS count only – the DSS names the genera") }));
      const finished = done.length && done.length === b.species.length && !b.missing.length && done.length >= b.signals;
      box.append(el("div", { class: "bio-body" + (finished ? " bio-done" : ""), onclick: () => { ctxRef.select(sys.id64, b.body_id, false); focusGroupOf(b.body_id); } },
        el("div", { class: "bio-h" }, el("span", { class: "c-cyan", text: b.short }),
          el("span", { class: "c-dim", text: "  Bio ×" + b.signals + " · " + fmt(b.arrival_ls, 0) + " LS" })),
        ...rows));
    }
    side.append(frame("BIO", t("{d} analysed · {o} open", { d: nDone, o: nOpen }), box, { src: "system.map", appear: false }));
  }

  // selection
  const sel = ctxRef.store.selected;
  const b = sel && sys.bodies.find((x) => x.body_id === sel.body_id);
  if (b) {
    const chips = [];
    if (b.flags.first) chips.push(chip(t("first discovery"), "first"));
    if (b.flags.bio) chips.push(chip("Bio ×" + b.flags.bio + (b.flags.organics ? " (" + b.flags.organics + " ✓)" : ""), "bio"));
    if (b.flags.geo) chips.push(chip("Geo ×" + b.flags.geo, "geo"));
    if (b.flags.mapped) chips.push(chip(t("mapped"), "mapped"));
    if (b.flags.footfall) chips.push(chip(t("first footfall"), "ff"));
    if (b.flags.valuable) chips.push(chip(t("valuable"), "val"));
    side.append(frame(t("SELECTION"), b.kind === "Star" ? t("Star") : (b.moon ? t("Moon") : t("Planet")), [
      el("div", { class: "tac-sys" }, b.short),
      el("div", { class: "c-dim", text: (b.kind === "Star" ? (/^[LTY]$/.test(b.cls) ? t("Brown dwarf") : t("Star")) + " " + b.cls : classDe(b.cls)) + " · " + fmt(b.arrival_ls, 0) + " LS" + (b.landable ? " · " + t("landable") : "") }),
      el("div", {}, ...chips),
      b.bio_hint ? el("div", { class: "c-amber", text: b.bio_hint }) : null,
      ...(b.rings || []).filter((r) => !r.belt).map((r) => el("div", { class: "small" },
        el("span", { class: "c-cyan", text: (r.name || "").replace(sys.name || "", "").trim() }),
        el("span", { class: "c-dim", text: " · " + ringClass(r.cls) + (r.inner_km && r.outer_km ? " · " + fmt(r.inner_km, 0) + "–" + fmt(r.outer_km, 0) + " km" : "") }),
        r.hotspots && r.hotspots.length ? el("span", { class: "c-amber", text: " · ◎ " + r.hotspots.map((h) => h.material + (h.count > 1 ? " ×" + h.count : "")).join(", ") }) : null)),
      el("button", { onclick: () => ctxRef.show("planet"), text: t("Datasheet") + " ⟶" }),
      // 20.12.2026: every planet and moon as a globe in PLANET, with all known points - and back
      b.kind !== "Star" && ctxRef.openBody ? el("button", { onclick: () => ctxRef.openBody(sys.id64, b.name || b.short),
        title: t("this body as a globe in PLANET, with every known point - the back button returns here"), text: t("3D globe") + " ⟶" }) : null,
      // 5.0 JUMP PLAN: this body (or its ring) as the carrier's target - planned in CARRIER
      sys.id64 || sys.name ? el("button", { title: t("plan your carrier's jumps to this body - CARRIER > JUMP PLAN"),
        onclick: () => { handOver({ id64: sys.id64 || null, name: sys.name || null, body: b.name || b.short, body_id: b.body_id });
          ctxRef.show("carrier"); }, text: t("carrier target") + " ⟶" }) : null,
    ], { src: "system.map", kind: "hot", appear: false }));
  }

  side.append(el("div", { class: "legend" },
    el("span", { class: "c-violet", text: "○ " + t("first discovery") }), el("span", { class: "c-amber", text: "◌ Bio" }),
    el("span", { class: "c-green", text: "✓ " + t("mapped") }), el("span", { class: "c-violet", text: "FF " + t("first footfall") }),
    el("span", { class: "c-dim", text: t("Sizes not to scale · positions from Kepler orbits") })));
  side.append(toolLinks("system"));
}

export function update(ctx, reason) {
  if (!root) return;
  const sys = ctx.store.system;
  const fixEl = document.getElementById("tac-fix");
  if (fixEl) {
    fixEl.textContent = sys && sys.fix ? fixLabel(sys.fix) : "";
    fixEl.title = t("Last reference point from the journal – not an exact ship position");
  }
  if (reason === "data" || reason === "show") {
    const newSys = sys ? sys.id64 : null;
    const changed = newSys !== lastSysId;
    lastSysId = newSys;
    if (reason === "data" || !scene) rebuild(!changed);
    if (changed) { lastNext = null; if (renderer && scene) renderer.overview(true); }
    focusNext(changed);
  }
  if (reason === "show" && renderer) { renderer.resize(); sizeOverlay(); }
  renderSide();
  redrawOverlay();
  if (renderer) renderer.redraw();
}

// read-only debugging handle (browser console): window.__fisTac.scene / .renderer
window.__fisTac = { get scene() { return scene; }, get renderer() { return renderer; } };
