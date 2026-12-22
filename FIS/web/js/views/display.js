// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// FL (5.3.0): COCKPIT DISPLAYS - the view `display`, an add-on for dedicated
// screens and tablets (?solo=display&pages=tasks,jump,fuel&size=M). Off until
// switched on in SETTINGS > COCKPIT DISPLAYS; it never opens by itself and
// is no tab. The FIS tabs stay as they are. Reads /api/display only.
//
// Pages: tasks (the checklist of this system), jump (the next system), fuel,
// flightplan (the sphere), debrief (the last systems and the session), nn
// (the open emergency lists); since 5.4.0 lamps (the SHIP annunciator),
// target (jump target, locked ship, station) and surface (PLANET CLOSE, the
// PLANET map close up), pages only the commander switches to - nothing calls
// them up. Large type, the page fills the
// screen; no blinking, no sound, no animation over 150 ms. Reads /api/display
// only - and /api/surface while PLANET CLOSE is shown.
//
// E8: each display has a ring of pages, switched by the buttons at the edge
// (OSB), by swiping or by the arrow keys; a page of a higher level calls
// itself up and the display returns when its cause is over (displayer.js,
// rules 1-4). The device profile (ring, role, auto ...) lives in this
// browser's localStorage - no file on the PC; the URL's pages=/role=/auto=
// set it, the old card=x means pages=x&role=fixed.
//
// 5.4.0: below the Displayer a situation layer (situation.js) picks the page that fits -
// landed, mining, a new jump target, a stable selection, else SYSTEM (TASKS without it) -
// while the profile's `sit` is on, never over a warning or caution (advisories wait). Each tick -
// a fetch and the 1 s clock - is situation.js tickDisplay. SYSTEM is the 3D map (displaysystem.js)
// on tablets with WebGL; elsewhere the page is dropped. LANDING PAD (pad) shows the pad granted with
// SHIP's picture (padmap.js), and the situation layer shows it, above all, from docking granted until down.

import { getJSON, postJSON } from "../api.js";
import { PAGE_SOURCES, labelOf, linesOf } from "../sources.js";
import { archiveLoading, archiveRetry, el, fmt, classDe } from "../ui.js";
import { t, N_, locale } from "../i18n.js";
import { Displayer } from "../displayer.js";
import { SituationLayer, tickDisplay } from "../situation.js";
import { systemAvailable, hasWebGL, mount as mountSystem } from "./displaysystem.js";
import { lampWord, LEGAL_BAD, LEGAL_TIP } from "./ship.js";
import { padRows, padWhere } from "./padmap.js";
import { ilsSvg, profileSvg, sayOf, toneOf, glideEndWords, km, PHASE as APPR_PHASE, speedWords } from "./approachmap.js";
import { drawMap, COL } from "../surfacedraw.js";
import * as fullscreen from "../fullscreen.js";
import { ring as ringGauge, tank, jumpMarks, leg } from "./displaygauge.js";

let root = null, data = null, busy = false, disp = null, prof = null, timer = null, shownSig = "", fetchedAt = 0;
// the view state of the ticks, as situation.js newView() makes it (a literal: the node tests load this file alone)
const view = { overview: false, allPages: false, panel: false, pushedKey: null, lastCycle: 0 };
let wakeLock = null, wakeNote = "", swipeX = null;
// 5.4.0: the situation layer; SYSTEM 3D - shown on this device?, WebGL (null: not probed yet), the page's element and view
let layer = null, sysOk = false, webgl = null, sysHost = null, sysView = null;
// PLANET CLOSE: the map (/api/surface), when and for which place it was asked, the page, the size
let surf = null, surfBusy = false, surfAt = 0, surfSig = null, surfBody = null, surfPage = null, lastId = null, dsize = "M";

// every text of the task model (systasks.MSG) - marked here so each has its
// German entry (tests/test_flow.py checks the list against the plugin)
export const TEMPLATES = [
  N_("FSS"), N_("DSS"), N_("Panel"), N_("Bodies"), N_("Jump"), N_("Hotspot"), N_("Prospector"), N_("Cargo"),
  N_("Carrier"), N_("Honk: discovery scan"), N_("Finish the FSS: {n} bodies open"), N_("Finish the FSS"),
  N_("DSS: map {body} · {why} · {ls} LS"),
  N_("Panel sweep: select each system in the NAV panel, then PANEL CHECKED (FIS)"),
  N_("Fly to {body}: {work} · {ls} LS"), N_("System done – jump: {name} · {ly} ly"),
  N_("System done – pick the next target"), N_("Fly to the hotspot: {name}"), N_("Pick a ring hotspot"),
  N_("Prospect the rocks"), N_("No room left: launch the {n} limpets as collectors, the ore takes their place"),
  N_("Fill the hold: {n} t free"), N_("Bring the tritium to the carrier"),
  N_("Hold full – back to the carrier or a market"), N_("Free flight – no task here"),
  N_("Free flight – no task here · today: {n} systems, {ly} ly"), N_("terraformable"), N_("valuable"),
  N_("bio {n}"), N_("undiscovered"), N_("planet"), N_("{n} selected"), N_("{n} cand."),
  // E2: before the jump
  N_("Fuel for {n} jumps"), N_("Fuel for the jump"), N_("Fuel for {have} of {n} jumps"), N_("Fuel for {have} of {n} jumps · scoop star ahead"), N_("The target star is scoopable"),
  N_("A scoop star on the next {n} jumps"), N_("No scoop star known on the next {n} jumps"),
  N_("Carrier {ly} ly after the jump – in fuel reach"),
  N_("Carrier {ly} ly after the jump – beyond the fuel reach of {r} ly"),
  N_("Tritium for the jump plan: {have} of {need} t"), N_("Tritium short for the jump plan: {have} of {need} t"),
  // E5: unsold data at stake
  N_("{cr} unsold · {ly} ly from the carrier"), N_("{cr} unsold"),
  // E1: the emergency lists
  N_("FUEL LOW"), N_("HEAT"), N_("HULL DAMAGED"), N_("FSD DAMAGED"), N_("SHIP LOST"),
  N_("{n} full-range jumps left"), N_("Less fuel than one full jump"), N_("Scoop star: {name} · {ly} ly"),
  N_("Scoop at a KGBFOAM star"), N_("A scoop star lies ahead"), N_("No fuel scoop: refuel at a station or carrier"), N_("Refuel: {name} · {system} · {ly} ly"),
  N_("No refuel stop known in reach"), N_("Heat damage taken"), N_("The ship is overheating"),
  N_("More distance to the star cools the ship"), N_("Scooping: throttle back or stop"), N_("Hull {pct} %"),
  N_("AFMU on board: it repairs modules, not the hull"), N_("No AFMU on board"), N_("Own carrier {ly} ly away"),
  N_("A station or carrier repairs the hull"), N_("The jet cone damaged the FSD"),
  N_("Check the FSD in the modules panel"), N_("Synthesis FSD injection: FIS › VEHICLE"),
  N_("Unsold data lost: {cr} cr"), N_("LOSSES in the FIS lists what was lost"),
];

const PAGE_TITLE = { tasks: N_("TASKS"), jump: N_("NEXT JUMP"), fuel: N_("FUEL & SAFETY"), flightplan: N_("FLIGHT PLAN"),
  debrief: N_("DEBRIEF"), nn: N_("EMERGENCY"), lamps: N_("LAMPS"), target: N_("TARGET"), surface: N_("PLANET CLOSE"),
  mining: N_("MINING"), system: N_("SYSTEM"), pad: N_("LANDING PAD"), approach: N_("APPROACH") };
// the keys at the edge, short as on a cockpit's MFD: with many pages the full titles were cut off
const PAGE_CODE = { tasks: N_("TASK"), jump: N_("JUMP"), fuel: N_("FUEL"), flightplan: N_("PLAN"), debrief: N_("LOG"),
  nn: N_("EMER"), lamps: N_("LAMP"), target: N_("TGT"), surface: N_("SURF"), mining: N_("MINE"), system: N_("SYS"),
  pad: N_("PAD"), approach: N_("APPR") };
const LONG_KEYS = 6;                                   // up to so many keys carry the full title
/** The label of a page's key in a ring of `n` pages. */
export function keyLabel(p, n) { return (n > LONG_KEYS ? PAGE_CODE : PAGE_TITLE)[p]; }
// LAMPS: the rows - SHIP's WARNING lamps are the ALARM row, its CAUTION ones the WARNING row
const LAMP_ROWS = [["warning", N_("ALARM")], ["caution", N_("WARNING")], ["advisory", N_("INFORMATION")]];
// the edge chips: what calls a page up (systasks.page_causes keys)
const CAUSE = { fuel: N_("FUEL"), heat: N_("HEAT"), hull: N_("HULL"), fsd: N_("FSD"), loss: N_("SHIP LOST"),
  risk: N_("DATA AT STAKE"), threat: N_("THREAT") };
const ROLE = { main: N_("main display"), side: N_("side display"), fixed: N_("fixed page") };
const STORE = "fis.display";
const MODE = { sphere: N_("sphere"), free: N_("free exploration"), mining: N_("mining"), bubble: N_("bubble") };
const CONTENT = { low: N_("low"), medium: N_("medium"), high: N_("high") };
const MARK = { done: "✓", active: "▸", open: "○", na: "—" };
const PROFILE = { full: N_("profile full"), bio: N_("profile bio"), mapping: N_("profile mapping"),
  quick: N_("profile quick"), custom: N_("profile custom") };
const SOURCE = { target: N_("selected"), sphere: N_("sphere"), route: N_("plotted route") };

// 5.4.0: the plain lines' own templates (flowdisplay, displaytarget, displaysurface: linemsg) - a template
// joined by " · " without an entry of its own is translated part by part (tm)
export const LINE_TEMPLATES = [
  N_("Next: {msg}"), N_("Next: Finish the FSS: {n} bodies open"), N_("Next: DSS: map {body} · {why} · {ls} LS"),
  N_("Next: Fly to {body}: {work} · {ls} LS"), N_("Next: System done – jump: {name} · {ly} ly"),
  N_("Next: Fly to the hotspot: {name}"), N_("Next: Fill the hold: {n} t free"),
  N_("Next: No room left: launch the {n} limpets as collectors, the ore takes their place"),
  N_("Next: Free flight – no task here · today: {n} systems, {ly} ly"),
  N_("{ly} ly"), N_("{ls} LS"), N_("star {star}"), N_("scoopable"), N_("No target selected and no route plotted."),
  N_("Fuel unknown."), N_("{main} t of {cap} t"), N_("{jumps} full jumps"), N_("Fuel critical"), N_("Fuel low"), N_("Fuel low, a scoop star lies ahead"),
  N_("No active sphere."), N_("Sphere {done}/{total}"), N_("Session: {systems} systems"), N_("{min} min"), N_("{n} first"),
  N_("FSS {fss}"), N_("DSS {dss}/{dss_of}"), N_("No ship status yet."), N_("All clear."),
  N_("{n} jump left"), N_("{n} jumps left"), N_("Visited {day}"), N_("Not visited yet"), N_("{n} bodies known"),
  N_("{first} discovered by you"), N_("Shield {shield} %"), N_("hull {hull} %"), N_("scan {n}/3"), N_("{word} {cr} Cr"),
  N_("bounty"), N_("construction site"), N_("place at {body}"), N_("body {n}"), N_("threat {threat}"), N_("Pad {pad}"),
  N_("Last docked {day}"), N_("Details after the first docking."), N_("Nothing selected."), N_("No body below you."),
  N_("heading {heading}°"), N_("No open bio mark."), N_("BIO"), N_("{dist} m"), N_("far enough"), N_("too close ({m} m)"),
  N_("Hold: {limpets} limpets"), N_("{ore} t ore"), N_("{free} t free"), N_("Rate: {rate} t/h"),
  N_("Last rock: {name} {pct} %"),
  // APPROACH (18.12.2026): displayapproach.msg_lines - the state words, the gates, where the glide ends
  N_("{dist} km"), N_("ORBITAL CRUISE"), N_("altitude {alt} km"), N_("angle {deg}°"), N_("glide ends {d} km out"),
  N_("glide ends {d} km past"), N_("next: glide gate at {d} km"), N_("next: glide end at {d} km"),
  N_("speed {gs} m/s"), N_("{g} g – sink rate estimated"),
  // threat warning (5.4): threatwarn.MSG, the argument words (kind) and the reason parts
  N_("THREAT"), N_("UNDER ATTACK"), N_("Pirate \"{name}\" ({kind}) scanning cargo"),
  N_("Pirate \"{name}\" ({kind}) is hunting you"), N_("Pirate \"{name}\" ({kind}) starts an interdiction"),
  N_("Pirate \"{name}\" ({kind}) declares an attack"), N_("Pirate \"{name}\" ({kind}) demands cargo"),
  N_("Bounty hunter \"{name}\" ({kind}) is hostile"), N_("+{more} more"), N_("PLAYER"),
  N_("{kind}: {name}"), N_("Attacker unknown"), N_("{ship} · {rank}"), N_("{ship} · rank unknown"),
  N_("Lock target for details"), N_("Shields up · Hull {hull} %"), N_("Shields DOWN · Hull {hull} %"),
  N_("Shields up"), N_("Shields DOWN"), N_("Hull {hull} %"), N_("Shields up · Hull last {hull} %"),
  N_("Shields DOWN · Hull last {hull} %"), N_("Hull last {hull} %"), N_("Threat: sender unknown"), N_("Police on the way"),
  N_("Security high – police likely"), N_("Security medium – police may come"), N_("Security low – police unlikely"),
  N_("Criminal / anarchy – you are alone"), N_("Security unknown"), N_("Solo – no other players"),
  N_("Private group – only its players"), N_("Danger low – without guarantee"),
  N_("Danger medium – without guarantee"), N_("Danger high – without guarantee"), N_("player"), N_("rank {rank}"),
  N_("small ship"), N_("medium ship"), N_("large ship"), N_("shields down"), N_("hull {hullpct} %"),
  N_("{n} attackers"), N_("rank unknown"), N_("ship unknown"), N_("Attack by {who} ({kind}): escaped"),
  N_("Attack by {who} ({kind}): damage"), N_("Attack by {who} ({kind}): damage · repair {cr} cr"),
  N_("Attack by {who} ({kind}): ship destroyed"), N_("Attack by {who} ({kind}): attacker destroyed"),
  N_("Attack by {who} ({kind}): attacker destroyed · repair {cr} cr"),
];

// a template in the display language: whole, or - joined by " · " and without an entry of its own - part by part
function tmText(s, a) {
  if (t(s) !== s || !s.includes(" · ")) return t(s, a);
  return s.split(" · ").map((x) => t(x, a)).join(" · ");
}

// the plugin writes credits and distances as English text ("~6.8M", "1,204"): here as the display's own numbers
function ownNumber(s) {
  const m = /^~(\d+(?:\.\d+)?)M$/.exec(s);
  if (m) return t("~{v} Mcr", { v: fmt(Number(m[1]), 1) });
  return /^\d{1,3}(,\d{3})+$/.test(s) ? fmt(Number(s.replace(/,/g, "")), 0) : t(s);
}

/** A text of the task model (or a plain line's msg) in the display language: template + arguments;
 *  a float argument with its decimals (`d`) in the display's own number format. */
export function tm(m) {
  if (!m) return "";
  if (typeof m === "string") return t(m);
  if (typeof m.t !== "string") return "";
  if (m.raw) return m.t;
  const a = {}, d = m.d || {};
  for (const [k, v] of Object.entries(m.a || {})) {
    a[k] = typeof v === "string" ? ownNumber(v) : typeof v === "number" && Number.isInteger(d[k]) ? fmt(v, d[k]) : v;
  }
  return tmText(m.t, a);
}

/** A plain line of /api/display on a tile: its msg in the display language, else its English text.
 *  Never throws - a line without text or msg is empty. */
export function tileLine(l) {
  if (!l) return "";
  const text = typeof l.text === "string" ? l.text : "";
  if (!l.msg || typeof l.msg.t !== "string") return text;
  try { return tm(l.msg); } catch (e) { return text; }
}

/** The pages this display shows: pages=a,b,c - or the older card=x. */
export const PAGE_IDS = Object.keys(PAGE_TITLE);

export function pagesFromUrl(search = location.search) {
  const q = new URLSearchParams(search);
  const raw = q.get("pages") || q.get("card") || "tasks,jump,fuel";
  const ids = raw.split(",").map((s) => s.trim()).filter((s) => PAGE_TITLE[s]);
  return ids.length ? ids : ["tasks"];
}

/** The game PC's own browser: 5.4.0 treats every other host as an external device (a tablet, a phone). */
export function isLocal(hostname) { return ["127.0.0.1", "localhost", "[::1]", "::1"].includes(hostname); }

/** A tablet: its shorter screen side is at least 600 CSS px (layout.detect() is not used). */
export function isTablet(w, h) { return Math.min(w, h) >= 600; }

/** The pages of `ids` this device can show: without SYSTEM where the 3D map cannot show. */
export function devicePages(ids, sysShown) {
  return (Array.isArray(ids) ? ids : []).filter((p) => p !== "system" || sysShown);
}

// the ring this device pages through by hand: the profile's, without SYSTEM where it cannot show
function ring() {
  const r = devicePages(prof.pages, sysOk);
  return r.length ? r : ["tasks"];
}

/** The Displayer pages the device's ring `r`: its own fallbacks (a cause over, CLR) then land on
 *  its first page - TASKS on a device without SYSTEM. A SYSTEM page shown where SYSTEM went (WebGL failed,
 *  3D off) moves there too, nothing acknowledged. */
export function fitRing(d, r, sysShown) {
  d.ring = r.length ? [...r] : ["tasks"];
  if (!sysShown && d.cur === "system") d.cur = d.ring[0];
  if (!sysShown && d.back === "system") d.back = d.ring[0];
  return d.ring;
}

/** The pages the situation layer may show (spec 12.6): every page the device can, not only the ring -
 *  the ring is for paging by hand. */
export function layerAvail(sysShown) { return devicePages(PAGE_IDS, sysShown); }

/**
 * The device profile: the URL's settings over the stored ones over the defaults.
 * env: {local, autoExternal} - advisories (auto) and the situation pages (sit) are on at the game PC,
 * off on other devices unless switched on in SETTINGS; a stored value always wins. A profile stored
 * before 5.4 has no `sit`, so it gets the default, and keeps its `auto`. A fixed display gets no
 * situation pages by default (it is never taken over; tickDisplay keeps the layer off there anyway).
 */
export function profileFrom(search = location.search, stored = null, env = { local: true, autoExternal: false }) {
  const q = new URLSearchParams(search);
  const st = stored && typeof stored === "object" ? stored : {};
  const dflt = !!(env.local || env.autoExternal);
  const p = { pages: Array.isArray(st.pages) && st.pages.length ? st.pages.filter((x) => PAGE_TITLE[x]) : ["tasks", "jump", "fuel"],
    role: ["main", "side", "fixed"].includes(st.role) ? st.role : "main",
    auto: typeof st.auto === "boolean" ? st.auto : dflt, side: !!st.side,
    cycle: [0, 10, 20, 30, 60].includes(st.cycle) ? st.cycle : 0, wake: !!st.wake,
    sit: typeof st.sit === "boolean" ? st.sit : null, lampsAuto: st.lampsAuto !== false, no3d: st.no3d === true,
    start: st.start === "overview" ? "overview" : "page" };
  if (q.get("pages") || q.get("card")) p.pages = pagesFromUrl(search);
  if (q.get("card") && !q.get("role")) p.role = "fixed";
  if (["main", "side", "fixed"].includes(q.get("role"))) p.role = q.get("role");
  if (q.has("auto")) p.auto = q.get("auto") !== "0";
  if (q.has("side")) p.side = q.get("side") === "1";
  if (q.has("cycle")) p.cycle = Math.max(0, parseInt(q.get("cycle"), 10) || 0);
  if (q.has("wake")) p.wake = q.get("wake") === "1";
  if (q.has("sit")) p.sit = q.get("sit") === "1";
  if (p.sit === null) p.sit = dflt && p.role !== "fixed";
  if (q.has("no3d")) p.no3d = q.get("no3d") === "1";
  if (["overview", "page"].includes(q.get("start"))) p.start = q.get("start");
  if (!p.pages.length) p.pages = ["tasks"];
  return p;
}

/** The SETTINGS default for home-network devices changed: the new profile `p`'s auto and sit go
 *  into the running profile and Displayer - no new Displayer, so a CLR given stays given. */
export function applyEnv(pr, d, p) {
  pr.auto = p.auto; pr.sit = p.sit;
  d.auto = !!p.auto;
}

function loadStored() {
  try { return JSON.parse(localStorage.getItem(STORE) || "null"); } catch (e) { return null; }
}

// where this display runs (5.4.0): the host decides the defaults; /api/display brings the SETTINGS switch
const env = { local: true, autoExternal: false };    // mount() sets local from the host

function setProfile(p) {
  prof = p;
  shownSig = "";
  setLayer();                                        // sysOk first: the Displayer gets the device's ring
  disp = new Displayer(ring(), p.role, p.auto, p.side);
  if (!hasOverview(p, ring())) { view.overview = false; view.allPages = false; }
  wake();
}

// the layer, made again with the profile and when WebGL fails; the tablet by the device's screen, not the window
function setLayer() {
  const tablet = isTablet(screen.width, screen.height);
  if (tablet && !prof.no3d && webgl === null) webgl = hasWebGL();
  sysOk = systemAvailable({ tablet, no3d: prof.no3d, webgl: webgl === true });
  layer = new SituationLayer(layerAvail(sysOk), prof.lampsAuto, sysOk);
  if (!sysOk && sysView) { sysView.destroy(); sysView = null; sysHost = null; }
  if (disp) fitRing(disp, ring(), sysOk);            // WebGL failed or 3D off: SYSTEM leaves the Displayer's ring
}

// create3D threw: no WebGL on this device for this visit - SYSTEM goes, the base page is TASKS
function webglFailed() {
  webgl = false;
  setLayer();
  if (!view.panel) render(true);
}

const now = () => Date.now() / 1000;

export function mount(r) {
  root = r;
  root.classList.add("disp-view");
  const size = (new URLSearchParams(location.search).get("size") || "M").toUpperCase();
  dsize = ["S", "M", "L", "XL"].includes(size) ? size : "M";
  root.classList.add("disp-" + dsize);
  window.addEventListener("resize", () => drawSurface());
  env.local = isLocal(location.hostname);
  setProfile(profileFrom(location.search, loadStored(), env));
  view.overview = prof.start === "overview" && hasOverview(prof, ring());
  root.addEventListener("pointerdown", () => disp && disp.touch(now()), true);
  root.addEventListener("touchstart", (e) => { swipeX = e.touches && e.touches[0] ? e.touches[0].clientX : null; }, { passive: true });
  root.addEventListener("touchend", (e) => {
    const x = e.changedTouches && e.changedTouches[0] ? e.changedTouches[0].clientX : null;
    if (swipeX !== null && x !== null && Math.abs(x - swipeX) > 60 && !view.panel) step(x < swipeX ? 1 : -1);
    swipeX = null;
  }, { passive: true });
  document.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") wake(); });
  if (!timer) timer = setInterval(second, 1000);
}

export async function update(ctx, reason) {
  if (!root || busy) return;
  busy = true;
  try { data = await getJSON("/api/display"); fetchedAt = now(); } catch (e) { data = { error: e.message }; }
  finally { busy = false; }
  if (archiveLoading(data)) archiveRetry("display", () => { if (root && root.isConnected) update(ctx, "data"); });   // F9 (5.4)
  if (data && typeof data.auto_external === "boolean" && data.auto_external !== env.autoExternal && !view.panel) {
    env.autoExternal = data.auto_external;
    applyEnv(prof, disp, profileFrom(location.search, loadStored(), env));
  }
  render(true);
}

// rule 4 needs a clock: once a second, without fetching - so do the page turning and the situation
// layer (IDLE_S, DWELL_S): a quiet ship sends no change for minutes. A clock tick uses the cached data.
function second() {
  if (!root || !data || !data.enabled || view.panel) return;
  render(false, true);
  if (lastId === "surface") maybeSurface();          // a move held back by the 2 s
}

function onKey(e) {
  if (!root || !data || !data.enabled || view.panel || e.target && /INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName)) return;
  disp.touch(now());
  if (e.key === "ArrowRight" || e.key === " ") { step(1); e.preventDefault(); }
  else if (e.key === "ArrowLeft") { step(-1); e.preventDefault(); }
  else if (e.key === "Escape") clr();
  else if (/^[1-9]$/.test(e.key) && ring()[+e.key - 1]) goto(ring()[+e.key - 1]);
}

function goto(page) { view.overview = false; view.allPages = false; disp.go(page, now()); render(false); }

// the overview key: on the overview it is lit and returns to the page (from the list of all pages: to the tiles)
function overviewKey() {
  return el("button", { class: "disp-osb disp-ovkey" + (view.overview ? " on" : ""), text: t("◂ OVERVIEW"), onclick: () => {
    if (view.overview && view.allPages) view.allPages = false; else { view.overview = !view.overview; view.allPages = false; }
    render(true);
  } });
}

// a tile: the page title and its first two lines, the border by the page's level (3 red, 2 amber)
function tile(id, page) {
  const lvl = page && page.level >= 3 ? " disp-tile-3" : page && page.level === 2 ? " disp-tile-2" : "";
  const lines = ((page && page.lines) || []).slice(0, 2).map((l) => el("div", { class: "disp-tile-line st-" + (l.state || "open") }, el("span", { class: "disp-mark", text: l.mark || "" }), " " + tileLine(l)));
  return el("button", { class: "disp-tile" + lvl, onclick: () => goto(id) }, el("span", { class: "disp-tile-title", text: t(PAGE_TITLE[id]) }), lines);
}

function overviewBody(pages) {
  const ids = view.allPages ? devicePages(PAGE_IDS, sysOk) : ring();
  const tiles = ids.map((id) => tile(id, pages[id]));
  if (!view.allPages) tiles.push(el("button", { class: "disp-tile disp-tile-all", onclick: () => { view.allPages = true; render(true); } }, el("span", { class: "disp-tile-title", text: t("ALL PAGES") })));
  return el("div", { class: "disp-tiles" }, tiles);
}

/** The page of ring `r` one step from `cur` in `dir` (1 or -1); from a page outside the ring (a
 *  situation page) forward is the ring's first page, back its last. */
export function ringStep(r, cur, dir) {
  const i = r.indexOf(cur);
  if (i < 0) return dir > 0 ? r[0] : r[r.length - 1];
  return r[(i + dir + r.length) % r.length];
}

function step(dir) { goto(ringStep(ring(), disp.cur, dir)); }

// CLR: acknowledge the page that called itself up and go back
function clr() { if (disp.pushed !== null) goto(disp.back || ring()[0]); }

// keep the screen awake (an option): the browser allows it only on this PC or over HTTPS
async function wake() {
  wakeNote = "";
  if (!prof || !prof.wake) { if (wakeLock) { try { await wakeLock.release(); } catch (e) { /* gone */ } wakeLock = null; } return; }
  if (!("wakeLock" in navigator) || !window.isSecureContext) {
    wakeNote = t("Keeping the screen awake works on this PC or over HTTPS only.");
    return;
  }
  try { wakeLock = await navigator.wakeLock.request("screen"); } catch (e) { wakeNote = t("The browser did not keep the screen awake."); }
}

function note(head, text) {
  root.replaceChildren(el("div", { class: "disp-note" }, el("h2", { text: head }), el("p", { class: "c-dim", text })));
}

// one tick (tickDisplay) and the page it leaves; `clock`: the 1 s clock (the page turning)
// 19.12.2026: where the page's values come from (sources.js) - one quiet line under the page,
// the explanation as its tooltip
function srcLine(id) {
  const e = PAGE_SOURCES[id];
  if (!e) return null;
  return el("div", { class: "disp-src", title: linesOf(e).join("\n"), text: t("Source: {s}", { s: labelOf(e) }) });
}

function render(fresh, clock = false) {
  if (!data || data.error) return note(t("COCKPIT DISPLAYS"), t("No connection to the FIS service."));
  if (!data.available) return note(t("COCKPIT DISPLAYS"), t("The plugin is older than 5.3 - update SHBOXSEARCH."));
  if (!data.enabled) return note(t("COCKPIT DISPLAYS"), t("Off. Switch them on on the game PC: FIS › SETTINGS › COCKPIT DISPLAYS."));
  const pages = Object.fromEntries((data.pages || []).map((p) => [p.id, p]));
  const r = tickDisplay(disp, layer, prof, view, data.situation,
    Object.fromEntries(Object.values(pages).map((p) => [p.id, p.causes || []])), now(), clock);
  if (!r) return;                                    // the ⚙ panel is open
  // 19.12.2026: TARGET in a fight counts the scan's age - redrawn every 5 s without a fetch
  const tick = r.page === "target" && ((pages.target || {}).combat) ? Math.floor(now() / 5) : 0;
  const sig = JSON.stringify([r.page, r.back, r.chips, disp.pushed ? [...disp.pushed] : null, view.overview, view.allPages, tick]);
  if (!fresh && sig === shownSig) return;
  shownSig = sig;
  const id = r.page, page = pages[id];
  if (view.overview) return showOverview(id, pages);
  const called = disp.pushed !== null ? " disp-called disp-called-" + ((page && page.level) || 1) : "";
  root.replaceChildren(el("div", { class: "disp-page" + called },
    legend(id, r.chips), el("div", { class: "disp-body" }, body(id, page), srcLine(id)), osb(id)));
  if (id === "surface" && page && page.here) {
    if (lastId !== id || page.body !== surfBody) {   // entered, or another body: no old map
      surf = null; surfSig = null; surfAt = 0; surfBody = page.body;
    }
    surfPage = page;
    drawSurface();                                   // the map at the new heading at once
    maybeSurface();
  }
  if (id === "system" && sysView) sysView.update((page && page.sig) || (data.situation && data.situation.sys_sig) || "");
  lastId = id;
}

function showOverview(id, pages) {
  const called = disp.pushed !== null ? " disp-called disp-called-" + ((pages[id] && pages[id].level) || 1) : "";
  root.replaceChildren(el("div", { class: "disp-page" + called },
    el("div", { class: "disp-legend" }, el("span", { class: "disp-title", text: t(view.allPages ? "ALL PAGES" : "OVERVIEW") }),
      el("span", { class: "disp-sys c-dim", text: data.system || "" })),
    el("div", { class: "disp-body" }, overviewBody(pages)), osb(id)));
  lastId = null;
}

function legend(id, chips) {
  return el("div", { class: "disp-legend" }, el("span", { class: "disp-title", text: t(PAGE_TITLE[id]) }),
    el("span", { class: "disp-sys c-dim", text: data.system || "" }),
    chips.length ? el("span", { class: "disp-edges" }, chips.map((c) => el("button", {
      class: "disp-edge disp-edge-" + (c.level >= 3 ? "danger" : "warn"), text: "▲ " + t(CAUSE[c.key] || PAGE_TITLE[c.page] || c.key),
      title: t(PAGE_TITLE[c.page] || ""), onclick: () => goto(c.page) }))) : null);
}

/** The pages that get a button at the edge: none on a one-page display (a page's own link). */
export function osbPages(pages) { return pages && pages.length > 1 ? pages : []; }

/** The overview (its key, start=overview): only where there is more than one page to pick and the
 *  display is not fixed. */
export function hasOverview(p, r) { return !!(p && p.role !== "fixed" && Array.isArray(r) && r.length > 1); }

// FS1 (5.3.0, user 11.12.): display links run with kiosk=1, which hides the
// window control and its ⛶ - so the page carries its own small key. Made
// once: osb() runs on every redraw and the key listens on the document.
let fsKey = null;

// the buttons at the edge (OSB): one per page of the ring, CLR while a page called itself up, full screen, the device profile
function osb(id) {
  const keys = hasOverview(prof, ring()) ? [overviewKey()] : [];
  const pages = osbPages(ring());
  keys.push(...pages.map((p) => el("button", { class: "disp-osb" + (p === id && !view.overview ? " on" : ""), title: t(PAGE_TITLE[p]),
    text: t(keyLabel(p, pages.length)), onclick: () => goto(p) })));
  if (disp.pushed !== null) keys.push(el("button", { class: "disp-osb disp-clr", text: t("CLR"), title: t("acknowledge and go back"), onclick: clr }));
  if (!fsKey) fsKey = fullscreen.button("disp-osb disp-fs");      // hidden where the browser cannot (iPhone)
  keys.push(fsKey);
  keys.push(el("button", { class: "disp-osb disp-gear", text: "⚙", title: t("this display"), onclick: openPanel }));
  return el("div", { class: "disp-osbs" }, keys);
}

// the device profile, kept in this browser only
function openPanel() {
  view.panel = true;
  const ring = new Set(prof.pages);
  const boxes = Object.keys(PAGE_TITLE).map((p) => {
    const b = el("input", { type: "checkbox", checked: ring.has(p) ? true : null });
    return [p, b, el("label", { class: "disp-set" }, b, el("span", { text: t(PAGE_TITLE[p]) }))];
  });
  const role = el("select", {}, Object.keys(ROLE).map((k) => el("option", { value: k, selected: prof.role === k ? true : null, text: t(ROLE[k]) })));
  const auto = el("input", { type: "checkbox", checked: prof.auto ? true : null });
  const side = el("input", { type: "checkbox", checked: prof.side ? true : null });
  const wakeBox = el("input", { type: "checkbox", checked: prof.wake ? true : null });
  const sit = el("input", { type: "checkbox", checked: prof.sit ? true : null });
  const lampsAuto = el("input", { type: "checkbox", checked: prof.lampsAuto ? true : null });
  const no3d = el("input", { type: "checkbox", checked: prof.no3d ? true : null });
  const start = el("input", { type: "checkbox", checked: prof.start === "overview" ? true : null });
  const cycle = el("select", {}, [0, 10, 20, 30, 60].map((n) => el("option", { value: String(n), selected: prof.cycle === n ? true : null,
    text: n ? t("every {n} s", { n }) : t("off") })));
  const save = () => {
    const pages = Object.keys(PAGE_TITLE).filter((p) => boxes.find((x) => x[0] === p)[1].checked);
    const p = { pages: pages.length ? pages : ["tasks"], role: role.value, auto: auto.checked, side: side.checked,
      cycle: parseInt(cycle.value, 10) || 0, wake: wakeBox.checked,
      sit: sit.checked, lampsAuto: lampsAuto.checked, no3d: no3d.checked, start: start.checked ? "overview" : "page" };
    try { localStorage.setItem(STORE, JSON.stringify(p)); } catch (e) { /* private mode: for this visit only */ }
    const q = new URLSearchParams(location.search);
    for (const k of ["pages", "card", "role", "auto", "side", "cycle", "wake", "sit", "no3d", "start"]) q.delete(k);
    history.replaceState(null, "", location.pathname + "?" + q.toString() + location.hash);
    setProfile(p);
    closePanel();
  };
  root.replaceChildren(el("div", { class: "disp-page disp-panel" },
    el("div", { class: "disp-legend" }, el("span", { class: "disp-title", text: t("THIS DISPLAY") })),
    el("div", { class: "c-dim", text: t("Kept in this browser only - nothing is stored on the PC.") }),
    el("div", { class: "disp-set-h", text: t("Pages (the first is the start page)") }),
    el("div", { class: "disp-sets" }, boxes.map((x) => x[2])),
    el("label", { class: "disp-set" }, el("span", { text: t("Role") }), role),
    el("label", { class: "disp-set" }, auto, el("span", { text: t("Advisories switch the page (after 10 s untouched)") })),
    el("label", { class: "disp-set" }, side, el("span", { text: t("There is a side display (main display: warnings only)") })),
    el("label", { class: "disp-set" }, el("span", { text: t("Turn the pages") }), cycle,
      el("span", { class: "c-dim small", text: t("(the situation pages pause meanwhile)") })),
    el("label", { class: "disp-set" }, wakeBox, el("span", { text: t("Keep the screen awake") })),
    el("label", { class: "disp-set" }, sit, el("span", { text: t("Situation pages: the display picks the page by itself") })),
    el("label", { class: "disp-set" }, lampsAuto, el("span", { text: t("Ship events show the LAMPS page") })),
    el("label", { class: "disp-set" }, no3d, el("span", { text: t("3D off (slow devices)") })),
    el("label", { class: "disp-set" }, start, el("span", { text: t("Start with the overview") })),
    wakeNote ? el("div", { class: "c-amber small", text: wakeNote }) : null,
    el("div", { class: "disp-osbs" }, el("button", { class: "disp-osb", text: t("Save"), onclick: save }),
      el("button", { class: "disp-osb", text: t("Cancel"), onclick: closePanel }))));
}

function closePanel() { view.panel = false; render(true); }

function body(id, page) {
  if (!page) return el("div", { class: "disp-empty c-dim", text: t("No data yet.") });
  if (id === "tasks") return tasksPage(page.tasks || {});
  if (id === "jump") return jumpPage(page.jump || {});
  if (id === "fuel") return fuelPage(page.fuel || {});
  if (id === "flightplan") return planPage(page.plan);
  if (id === "debrief") return archiveLoading(page) && !page.debrief ? journalsEmpty() : debriefPage(page.debrief || {});
  if (id === "nn") return nnPage(page.nn || []);
  if (id === "lamps") return lampsPage(page);
  if (id === "target") return targetPage(page);
  if (id === "surface") return surfacePage(page);
  if (id === "mining") return miningPage(page.mining);
  if (id === "system") return systemPage();
  if (id === "pad") return padPage(page);
  if (id === "approach") return approachPage(page);
  return el("div");
}

// MINING (5.4.0): the hold as one bar (limpets | ore | free, as the overlay's HOLD line), the rate, the last rock;
// a value that is not known shows "—"
export function holdWidths(m) {
  const cap = m && m.capacity > 0 ? m.capacity : 0;
  if (!cap) return null;
  const w = (v) => Math.max(0, Math.min(100, ((v || 0) / cap) * 100));
  const l = w(m.limpets), o = Math.min(w(m.ore), 100 - l);
  return { limpets: l, ore: o, free: Math.max(0, 100 - l - o) };
}

// 21.12.2026 (user): REFINED - each tonne of the last ten minutes as a tick (−10 min … now), the rate beside it
function refinedBar(m, n) {
  const ticks = m.ticks || [];
  return el("div", { class: "disp-ref" },
    el("div", { class: "disp-ref-head" }, el("span", { class: "disp-tgt-k", text: t("Refined") }),
      el("span", { class: "disp-big", text: m.per_hour === null || m.per_hour === undefined ? "—" : t("{n} t/h", { n: n(m.per_hour) }) })),
    el("div", { class: "disp-ref-bar", title: t("each tonne refined in the last 10 minutes") },
      ticks.filter((s) => s >= 0 && s <= 600).map((s) => el("b", { style: { left: (100 - 100 * s / 600).toFixed(2) + "%" } }))),
    el("div", { class: "disp-ref-key c-dim" }, el("span", { text: "−10 min" }),
      el("span", { text: ticks.length ? t("{n} t in 10 min", { n: fmt(ticks.length, 0) }) : t("nothing refined in 10 min") }),
      el("span", { text: t("now") })));
}

// 21.12.2026 (user): the last rock's materials as bars (50 % fills the bar), the one followed marked
function rockMats(last) {
  const mats = last.mats || [];
  if (!mats.length) return null;
  return el("div", { class: "disp-rock-mats" }, mats.map((x) => el("div", { class: "disp-rock-mat" + (x.key ? " key" : "") },
    el("span", { class: "disp-rock-mn", text: x.name || "—" }),
    el("span", { class: "disp-rock-bar" }, el("i", { style: { width: Math.min(100, (x.pct || 0) * 2).toFixed(1) + "%" } })),
    el("span", { class: "disp-rock-pct", text: fmt(x.pct || 0, 1) + " %" }))));
}

// 21.12.2026: steer to a hold that ends full with no limpet left (the MINING view's words)
const LIMPET_BAL = {
  full: [N_("hold full, {n} limpets aboard - launch them as collectors, the refinery fills the room"), "c-amber"],
  ok: [N_("limpets on target: hold full with none left"), "c-green"],
  over: [N_("+{n} limpets over full - more collectors per rock"), "c-amber", N_("+{n} limpets spare at full - about {c} collectors per rock mined (so far {c0})"),
    N_("+{n} limpets spare at full - more than the {c90} collectors per rock you ever send; for rocks this rich load about {f} fewer")],
  short: [N_("{n} limpets short of full - good rocks only, fewer collectors"), "c-amber", N_("{n} limpets short of full - good rocks only, about {c} collectors per rock mined (so far {c0})")],
  learning: [N_("limpet balance from {need} finished rocks ({d} so far)"), "c-dim"],
};
function limpetBalance(B) {
  const b = B && LIMPET_BAL[B.state];
  if (!b) return null;
  const key = b[3] && B.fewer !== null && B.fewer !== undefined ? b[3]
    : b[2] && B.per_rock !== null && B.per_rock !== undefined ? b[2] : b[0];
  return el("div", { class: "disp-bal " + b[1], text: t(key, { n: Math.abs(B.n || 0), c: fmt(B.per_rock, 1), c0: fmt(B.now, 1),
    need: B.need, d: B.rocks, c90: fmt(B.cap, 0), f: B.fewer }) });
}

function miningPage(m) {
  const dash = "—", n = (v) => (v === null || v === undefined ? dash : fmt(v, 0));
  if (!m) return el("div", { class: "disp-mining" }, el("div", { class: "disp-empty c-dim", text: dash }),
    el("div", { class: "c-dim", text: t("hold not read yet") }));
  const wd = holdWidths(m);
  const last = m.last;
  const note = last ? [last.content ? t(CONTENT[last.content] || last.content) : "",
    last.remaining !== null && last.remaining !== undefined && last.remaining < 100 ? t("{r} % left", { r: fmt(last.remaining, 0) }) : "",
    last.motherlode ? "◆ " + t("motherlode") + ": " + last.motherlode : ""].filter(Boolean).join(" · ") : "";
  return el("div", { class: "disp-mining m-cols m-even" }, el("div", { class: "m-main" },
    el("div", { class: "disp-hold" },
      el("div", { class: "disp-hold-bar" }, wd ? [["limpets", wd.limpets], ["ore", wd.ore], ["free", wd.free]].map(([k, w]) =>
        el("i", { class: "disp-hold-" + k, style: { width: w.toFixed(1) + "%" } })) : null),
      el("div", { class: "disp-hold-key" },
        el("span", { class: "disp-hold-l", text: m.limpets === null || m.limpets === undefined ? dash : t("{n} limpets", { n: n(m.limpets) }) }),
        el("span", { class: "disp-hold-o", text: m.ore === null || m.ore === undefined ? dash : t("{n} t ore", { n: n(m.ore) }) }),
        el("span", { class: "disp-hold-f", text: m.free === null || m.free === undefined ? dash : t("{n} t free", { n: n(m.free) }) })),
      limpetBalance(m.balance)),
    refinedBar(m, n)),
    el("div", { class: "disp-rock m-side" },
      el("div", { class: "disp-tgt-k", text: t("Last rock") }),
      last ? [el("div", { class: "disp-rock-name", text: (last.name || dash) + (last.pct === null || last.pct === undefined ? "" : " " + fmt(last.pct, 1) + " %") }),
        rockMats(last),
        el("div", { class: "c-dim", text: note || dash })]
        : el("div", { class: "disp-rock-name", text: dash })));
}

// SYSTEM (5.4.0): the 3D map, made once and kept across redraws (one WebGL context); it reads
// the system again only when the page's sig changed - render() hands it over while shown
function systemPage() {
  if (!sysOk) return el("div", { class: "disp-empty c-dim", text: t("SYSTEM 3D needs a tablet with WebGL and 3D on (⚙).") });
  if (!sysHost) {
    sysHost = el("div", { class: "disp-sysmap" });
    sysView = mountSystem(sysHost, { onFail: webglFailed });
  }
  return sysHost;
}

// E1: an open emergency list stands in front of the normal one, which folds
// (smaller) and stays; danger red, warn amber - the only place a task is red
function nnBlock(nn) {
  const calm = nn.level === "calm";       // KOMFORT: quiet, no ⚠
  return el("div", { class: "disp-nn disp-nn-" + (nn.level === "danger" ? "danger" : calm ? "calm" : "warn") },
    el("div", { class: "disp-nn-title", text: (calm ? "" : "⚠ ") + tm(nn.title) }),
    (nn.items || []).map((it) => el("div", { class: "disp-nn-item" + (it.big === true ? " disp-nn-big" : ""), text: "· " + tm(it) })));
}

// E2: the checks before the jump - ticked green, an open one plain (amber for fuel)
function checkList(checks) {
  if (!checks || !checks.length) return null;
  return el("div", { class: "disp-checks" }, checks.map((c) => el("div", { class: "disp-check st-" + c.state + (c.warn ? " c-amber" : "") },
    el("span", { class: "disp-mark", text: c.state === "done" ? "✓" : "○" }), tm(c.text))));
}

// E4: an estimate in credits, "~"
export function crText(v) {
  if (v === null || v === undefined) return "";
  if (v >= 1e6) return t("~{v} Mcr", { v: fmt(v / 1e6, 1) });
  if (v >= 1e3) return t("~{v} kcr", { v: fmt(v / 1e3, 0) });
  return t("~{v} cr", { v: fmt(v, 0) });
}

// E3: the sphere above the system's list - systems done, the time left
function eta(h) {
  if (h === null || h === undefined) return "–";
  const m = Math.round(h * 60);
  return m < 60 ? t("~{m} min", { m }) : "~" + Math.floor(m / 60) + "h" + String(m % 60).padStart(2, "0");
}

function planHead(p) {
  if (!p) return null;
  return el("div", { class: "disp-plan" },
    el("span", { class: "disp-plan-k", text: t("SPHERE {d}/{n}", { d: p.done, n: p.total }) }),
    el("div", { class: "bar disp-plan-bar" }, el("i", { style: { width: Math.min(100, p.pct || 0).toFixed(1) + "%" } })),
    el("span", { class: "disp-plan-eta", text: eta(p.hours) }));
}

function planPage(p) {
  if (!p) return el("div", { class: "disp-empty c-dim", text: t("No active sphere.") });
  return el("div", { class: "disp-flight" },
    ringGauge(p.pct, fmt(p.pct || 0, 0) + " %"),
    el("div", { class: "m-read" },
      el("div", { class: "m-num" }, el("b", { text: fmt(p.done, 0) }), el("span", { text: "/ " + fmt(p.total, 0) })),
      el("div", { class: "c-dim", text: t("systems of the sphere visited") }),
      el("div", { class: "m-num" }, el("b", { text: eta(p.hours) })),
      el("div", { class: "c-dim", text: p.hours === null || p.hours === undefined
        ? t("time left once {k} systems are learnt (now {n})", { k: 5, n: p.n || 0 })
        : t("time left · {n} open × {m} min · learnt from {k}", { n: p.open, m: fmt(p.min_per_system, 1), k: p.n }) })));
}

function tasksPage(r) {
  const rows = (r.steps || []).filter((s) => s.state !== "na").map((s) => el("div", { class: "disp-row st-" + s.state + (s.low ? " disp-low" : ""),
    title: s.low ? t("hardly pays - still on the list") : "" },
    el("span", { class: "disp-mark", text: MARK[s.state] || "○" }),
    el("span", { class: "disp-lbl", text: tm(s.label) }),
    el("span", { class: "disp-cnt", text: s.count && s.state !== "done" ? s.count[0] + "/" + s.count[1] : "" }),
    el("span", { class: "disp-val", text: crText(s.value) }),
    el("span", { class: "disp-kind", text: s.kind === "you" ? t("YOU") : t("AUTO") }),
    s.state === "active" && s.detail && !(r.next && tm(r.next.text) === tm(s.detail)) ? el("div", { class: "disp-det", text: tm(s.detail) }) : null,
    s.key === "jump" ? checkList(s.checks) : null));
  const next = r.next && r.next.text ? el("div", { class: "disp-next m-now" }, el("span", { class: "m-now-k", text: t("NOW") }), el("span", { text: tm(r.next.text) })) : null;
  const nn = r.nn || [];
  const chips = (r.chips || []).map((c) => el("span", { class: "disp-chip disp-chip-" + c.key + (c.warn ? " disp-chip-warn" : ""), text: tm(c.text) }));
  return el("div", { class: "disp-tasks" + (nn.length ? " disp-folded" : "") },
    nn.map(nnBlock), nn.length ? null : next,
    el("div", { class: "m-cols" }, el("div", { class: "m-main" }, rows.length ? el("div", { class: "disp-list" }, rows) : null),
      el("div", { class: "m-side" }, r.plan ? [ringGauge(r.plan.pct, r.plan.done + "/" + r.plan.total, t("sphere")),
        el("div", { class: "m-side-k", text: eta(r.plan.hours) })] : null,
      el("div", { class: "disp-head c-dim", text: [t(MODE[r.mode] || r.mode || ""), r.profile ? (PROFILE[r.profile] ? t(PROFILE[r.profile]) : t("profile {p}", { p: r.profile })) : ""].filter(Boolean).join(" · ") }),
      chips.length ? el("div", { class: "disp-chips" }, chips) : null)));
}

function jumpPage(j) {
  if (!j.name) return el("div", { class: "disp-empty c-dim", text: t("No target selected and no route plotted.") });
  return el("div", { class: "disp-jump" },
    el("div", { class: "disp-big m-name", text: j.name }),
    leg(j.star_class, j.ly !== null && j.ly !== undefined ? fmt(j.ly, 1) + " ly" : "– ly"),
    el("div", { class: "disp-kv" },
      el("span", { text: j.star_class ? t("star {c}", { c: j.star_class }) : t("star unknown") }),
      el("span", { class: j.scoop ? "c-green" : "c-amber", text: j.star_class ? (j.scoop ? t("scoopable") : t("not scoopable")) : "" }),
      el("span", { class: "c-dim", text: SOURCE[j.source] ? t(SOURCE[j.source]) : "" }),
      j.remaining ? el("span", { class: "c-dim", text: j.remaining === 1 ? t("1 jump on the route") : t("{n} jumps on the route", { n: j.remaining }) }) : null),
    checkList(j.checks));
}

function fuelPage(f) {
  const pct = f.pct ?? null;
  const calm = f.calm && f.state === "low";      // KOMFORT: a scoop star lies ahead - dim, no alarm
  const cls = f.state === "critical" ? "alert" : calm ? "" : f.state === "low" ? "warn" : "";
  return el("div", { class: "disp-fuel" },
    el("div", { class: "m-num m-hero " + cls }, el("b", { text: f.jumps_left === null || f.jumps_left === undefined ? "–" : String(f.jumps_left) }),
      el("span", { text: f.jumps_left === 1 ? t("full jump") : t("full jumps") }),
      el("span", { class: "m-num-r c-dim", text: f.range_ly ? t("range {r} ly", { r: fmt(f.range_ly, 1) }) : "" })),
    tank(pct, jumpMarks(f.capacity, f.jump_t), cls),
    el("div", { class: "disp-kv" },
      el("span", { class: "disp-big", text: f.main !== null && f.main !== undefined ? fmt(f.main, 1) + " t" : "– t" }),
      el("span", { class: "c-dim", text: f.capacity ? t("of {c} t", { c: fmt(f.capacity, 0) }) : "" })),
    f.state ? el("div", { class: f.state === "critical" ? "c-red" : calm ? "c-dim" : "c-amber",
      text: calm ? t("Fuel low - a scoop star lies ahead") : f.scoop === false      // NS1: no fuel scoop fitted
        ? (f.state === "critical" ? t("FUEL CRITICAL - no fuel scoop: dock now") : t("Fuel low - no fuel scoop: refuel at a station or carrier"))
        : (f.state === "critical" ? t("FUEL CRITICAL - scoop now") : t("Fuel low - find a KGBFOAM star")) }) : null);
}

// E6: each system folded into one log line, newest first; the session above

function sessionLine(s) {
  const parts = [s.systems === 1 ? t("1 system") : t("{n} systems", { n: s.systems }), fmt(s.ly || 0, 1) + " ly"];
  if (s.minutes !== null && s.minutes !== undefined) parts.push(t("{m} min", { m: s.minutes }));
  if (s.value) parts.push(crText(s.value));
  if (s.first) parts.push(t("{n} first", { n: s.first }));
  if (s.skipped) parts.push(t("{n} maps skipped", { n: s.skipped }));
  parts.push(!s.dangers ? t("no emergencies") : s.dangers === 1 ? t("1 emergency") : t("{n} emergencies", { n: s.dangers }));
  return parts.join(" · ");
}

// E7: one hint at most; the profile never changes by itself
export function hintBox(h, onOff) {
  if (!h) return null;
  return el("div", { class: "disp-hint" },
    el("div", { text: t("You skipped {k} of {n} maps of {cls} - the profile counts them. Adjust the profile?", { k: h.skipped, n: h.cases, cls: classDe(h.cls) }) }),
    el("div", { class: "c-dim small", text: t("Adjust: EDMC › Settings › SHBOXSEARCH › Overlay › Task flow (What counts).") }),
    onOff ? el("button", { text: t("Don't ask again"), onclick: () => onOff(h.cls) }) : null);
}

async function hintOff(cls) {
  try { await postJSON("/api/display/hint_off", { cls }); } catch (e) { /* the next update shows it again */ }
  update();
}

// F9 (5.4): a page part from the journals while they are still read
function journalsEmpty() { return el("div", { class: "disp-empty c-dim", text: t("Reading your journals …") }); }

// a system's line as columns: what was scanned, mapped, sampled, the time, the firsts, the worth
function debCells(r) {
  const c = (text, cls, title) => el("span", { class: "m-c" + (cls ? " " + cls : text ? "" : " c-dim"), text: text || "–", title: title || "" });
  return [c(r.fss ? "✓" : "", r.fss ? "c-green" : ""), 
    c(r.dss && r.dss[1] ? r.dss[0] + "/" + r.dss[1] : "", "", r.skipped ? t("({n} skipped)", { n: r.skipped }) : ""), c(r.bio ? String(r.bio) : ""),
    c(r.minutes !== null && r.minutes !== undefined ? fmt(r.minutes, 0) : ""), c(r.first ? String(r.first) : ""), c(crText(r.value || null), r.value ? "m-cr" : "")];
}

function debriefPage(d) {
  const s = d.session;
  const rows = (d.systems || []).map((r) => el("div", { class: "disp-deb" + (r.open ? " st-active" : "") },
    el("span", { class: "disp-deb-name", text: (r.open ? "▸ " : "") + (r.name || "?") }),
    ...debCells(r)));
  if (!s && !rows.length) return el("div", { class: "disp-empty c-dim", text: t("No jumps in the journals yet.") });
  return el("div", { class: "disp-debrief" },
    s ? el("div", { class: "disp-deb-sess" }, el("span", { class: "disp-plan-k", text: s.closed ? t("LAST SESSION") : t("THIS SESSION") }),
      el("span", { text: sessionLine(s) })) : null,
    el("div", { class: "disp-list" }, rows.length ? el("div", { class: "disp-deb m-deb-h" }, el("span", { text: t("System") }),
      ["FSS", "DSS", "Bio", "min", t("firsts"), "Cr"].map((x) => el("span", { class: "m-c", text: x }))) : null, rows),
    hintBox((d.hints || [])[0], hintOff));
}

// E1/E8: the open emergency lists as a page of their own
function nnPage(nn) {
  if (!nn.length) return el("div", { class: "disp-empty c-dim", text: t("No emergency open.") });
  return el("div", { class: "disp-tasks" }, nn.map(nnBlock));
}

// LAMPS (5.4.0): the SHIP annunciator, larger - three rows, each lamp in its
// fixed place, dark when off; the server's order (flowdisplay.page_lamps) kept
export function lampRows(lamps) {
  const all = Array.isArray(lamps) ? lamps : [];
  return LAMP_ROWS.map(([lv, label]) => [lv, label, all.filter((p) => p && p.level === lv)]);
}

function lampsPage(page) {
  const lamps = page.lamps || [];
  const note = page.live === false ? t("no ship status yet") : lamps.some((p) => p.on) ? "" : t("all clear");
  return el("div", { class: "disp-lampsp" },
    lampRows(lamps).map(([lv, label, row]) => el("div", { class: "disp-lamp-row " + lv },
      el("div", { class: "disp-lamp-k", text: t(label) }),
      el("div", { class: "disp-lamps" }, row.map((p) => el("div", { class: "disp-lamp " + lv + (p.on ? " on" : ""),
        text: lampWord(p) + (p.probable ? "?" : "") }))))),
    note ? el("div", { class: "disp-lamp-note c-dim", text: note }) : null);
}

// TARGET (5.4.0): the jump target, the locked ship, the station or destination -
// each only when there, the newest selection on top (the server's order).
// Neutral: no alarm colour; a Wanted or Enemy ship gets the caution colour.
// the services in plain words (displaytarget.SERVICES, its order)
const SERVICE = { refuel: N_("Refuel"), repair: N_("Repair"), rearm: N_("Rearm"), outfitting: N_("Outfitting"),
  shipyard: N_("Shipyard"), commodities: N_("Market"), blackmarket: N_("Black market"),
  exploration: N_("Universal Cartographics"), vistagenomics: N_("Vista Genomics"), searchrescue: N_("Search and rescue"),
  materialtrader: N_("Material trader"), techbroker: N_("Technology broker"), engineer: N_("Engineer"),
  pioneersupplies: N_("Pioneer Supplies"), missions: N_("Missions") };
// game 4.5: a scanned ship's bounties and fines by scope (displaytarget.FINES)
const FINE = { global_bounty: N_("reward on kill"), global_fine: N_("global fine"),
  unconfirmed_faction_bounty: N_("unconfirmed bounty (faction)"), unconfirmed_faction_fine: N_("unconfirmed fine (faction)"),
  unconfirmed_power_bounty: N_("unconfirmed bounty (power)"), unconfirmed_power_fine: N_("unconfirmed fine (power)") };
const PILOT = { cmdr: N_("CMDR"), npc: N_("NPC") };
// the station types in plain words (displaytarget.STATION_TYPES); an unknown one stays as the game writes it
const STATION_TYPE = { Coriolis: N_("Coriolis starport"), Orbis: N_("Orbis starport"), Ocellus: N_("Ocellus starport"),
  Bernal: N_("Ocellus starport"),
  Outpost: N_("outpost"), AsteroidBase: N_("asteroid base"), MegaShip: N_("megaship"), FleetCarrier: N_("fleet carrier"),
  CraterOutpost: N_("surface outpost"), CraterPort: N_("surface port"), OnFootSettlement: N_("settlement"),
  SurfaceStation: N_("surface station"), PlanetaryConstructionDepot: N_("planetary construction site"),
  SpaceConstructionDepot: N_("orbital construction site"), Dodec: N_("Dodec starport"),
  SquadronCarrier: N_("squadron carrier"), carrier: N_("carrier?") };
const STATION_STATE = { UnderRepairs: N_("under repairs"), Damaged: N_("damaged"), Construction: N_("under construction"),
  UnderAttack: N_("under attack") };
// T3: the USS types in plain words, by the destination key (displaytarget.USS_TYPES); an unknown one keeps its name
const USS_TYPE = { HighGradeEmissions: N_("High grade emissions"), DegradedEmissions: N_("Degraded emissions"),
  ConvoyDispersalPattern: N_("Convoy dispersal pattern"), WeaponsFire: N_("Weapons fire"), PowerEmissions: N_("Power emissions"),
  EncodedEmissions: N_("Encoded emissions"), Distress: N_("Distress call"), DistressSignal: N_("Distress call"),
  Ceremonial: N_("Ceremonial comms"), TradingBeacon: N_("Trading beacon"), MissionTarget: N_("Mission target"),
  NonHuman: N_("Non-human signal source") };
// T2: kinds whose body is the parent body - a place AT it (displaytarget.PLACES)
const PLACES = ["place", "construction"];
const has = (v) => v !== null && v !== undefined;
const day = (ts) => (ts ? new Date(ts * 1000).toLocaleDateString(locale()) : "–");

/** The blocks to show, in the server's order (newest first), only those present. */
export function targetOrder(page) {
  const order = page && Array.isArray(page.order) ? page.order : [];
  return order.filter((k) => ["jump", "ship", "station"].includes(k) && page[k]);
}

function targetPage(page) {
  const blocks = { jump: tgtJump, ship: tgtShip, station: tgtStation };
  const order = targetOrder(page);
  const reading = archiveLoading(page) ? journalsEmpty() : null;       // F9 (5.4): what you know of a station follows
  const ms = tgtMissions(page && page.missions);                     // 5.6.0: open conflict missions, last
  if (!order.length && !ms) return reading || el("div", { class: "disp-empty c-dim", text: t("Nothing selected - pick a target in the game.") });
  return el("div", { class: "disp-target" }, order.map((k) => blocks[k](page[k])), ms, reading);
}

/** 5.6.0: the open conflict missions - for whom, against whom; a done one says where to hand it in. */
export function tgtMissions(ms) {
  if (!Array.isArray(ms) || !ms.length) return null;
  return tgtBlock(t("MISSION"), ms.map((m) => el("div", { class: "disp-tgt-mission" },
    el("div", { class: m.done ? "c-amber" : "", text: (m.done ? t("MISSION DONE") + " · " : "") + (m.name || "?") }),
    el("div", { class: "c-dim small", text: m.done
      ? t("hand in at {station}, {system}", { station: m.station || "?", system: m.system || "?" })
      : t("for {who} · against {enemy}", { who: m.for || "?", enemy: m.against || "?" }) }))));
}

function tgtBlock(title, kids) {
  return el("div", { class: "disp-tgt" }, el("div", { class: "disp-tgt-k", text: title }), kids);
}

function tgtJump(j) {
  return tgtBlock(t("JUMP TARGET"), [el("div", { class: "disp-tgt-name", text: j.name }),
    el("div", { class: "disp-kv" },
      el("span", { text: has(j.ly) ? fmt(j.ly, 1) + " ly" : "– ly" }),
      el("span", { text: j.star_class ? t("star {c}", { c: j.star_class }) : t("star unknown") }),
      j.star_class ? el("span", { class: j.scoop ? "c-green" : "c-amber", text: j.scoop ? t("scoopable") : t("not scoopable") }) : null,
      j.remaining ? el("span", { class: "c-dim", text: j.remaining === 1 ? t("1 jump on the route") : t("{n} jumps on the route", { n: j.remaining }) }) : null),
    has(j.visited) ? el("div", { class: "disp-kv c-dim" },
      el("span", { text: j.visited ? t("visited {d}", { d: day(j.visited_ts) }) : t("not visited yet") }),
      el("span", { text: t("{n} bodies known", { n: j.bodies || 0 }) + (j.body_count ? " / " + j.body_count : "") }),
      j.first ? el("span", { class: "c-green", text: t("{n} discovered by you", { n: j.first }) }) : null) : null]);
}

function tgtBar(label, v) {
  if (!has(v)) return null;
  const p = Math.max(0, Math.min(100, Math.round(v * 100)));
  return el("div", { class: "disp-tgt-bar" }, el("span", { class: "c-dim", text: label }),
    el("div", { class: "bar" }, el("i", { style: { width: p + "%" } })), el("span", { class: "num", text: p + " %" }));
}

// 19.12.2026: the locked ship in a fight - its side (own kill bonds here), the danger (threatwarn's
// attacker rule, its reasons in plain words) and the scan's age: shield and hull come only with a new scan
const TGT_SIDE = { enemy: [N_("ENEMY"), "c-red"], ally: [N_("ALLY – hold fire"), "c-green"] };
const TGT_DANGER = { low: [N_("Danger low – without guarantee"), "c-dim"], medium: [N_("Danger medium – without guarantee"), "c-amber"],
  high: [N_("Danger high – without guarantee"), "c-red"] };
const TGT_WHY = { why_player: N_("player"), why_rank: N_("rank {rank}"), why_size_s: N_("small ship"), why_size_m: N_("medium ship"),
  why_size_l: N_("large ship"), why_shields: N_("your shields down"), why_rank_unknown: N_("rank unknown"),
  why_ship_unknown: N_("ship unknown"), why_heavy: N_("heavy weapons") };
// 5.6.0: the modules seen while cycling the ship's subsystems (targetmods.py) - weapons with size and
// mount, the defence that counters your own weapons, the core modules with their health
const TGT_MOD = { "Plasma accelerator": N_("Plasma accelerator"), "Rail gun": N_("Rail gun"), Torpedoes: N_("Torpedoes"),
  "Beam laser": N_("Beam laser"), "Pulse laser": N_("Pulse laser"), "Burst laser": N_("Burst laser"),
  "Multi-cannon": N_("Multi-cannon"), Cannon: N_("Cannon"), "Fragment cannon": N_("Fragment cannon"),
  Missiles: N_("Missiles"), "Seeker missiles": N_("Seeker missiles"), "Pack-hound missiles": N_("Pack-hound missiles"),
  Mines: N_("Mines"), "Remote flak": N_("Remote flak"), Chaff: N_("Chaff"), ECM: N_("ECM"),
  "Point defence": N_("Point defence"), "Heat sink": N_("Heat sink"), "Shield booster": N_("Shield booster"),
  "Shield cell bank": N_("Shield cell bank"), Drive: N_("Drive"), "Power plant": N_("Power plant"), FSD: N_("FSD"),
  "Life support": N_("Life support"), "Power distributor": N_("Power distributor"),
  "Shield generator": N_("Shield generator"), Sensors: N_("Sensors"), Interdictor: N_("Interdictor"),
  "Cargo hatch": N_("Cargo hatch"), "Fuel tank": N_("Fuel tank") };
const TGT_MOUNT = { fixed: N_("fixed"), gimbal: N_("gimballed"), turret: N_("turret") };
const TGT_DEF_TIP = { chafflauncher: N_("Chaff: gimballed and turreted weapons lose their aim"),
  electroniccountermeasure: N_("ECM: breaks missile locks"), plasmapointdefence: N_("Point defence: shoots down missiles"),
  shieldcellbank: N_("Shield cell bank: refills its shields during the fight") };

function modHealth(m) {
  return has(m.health) && m.health < 1 ? " " + Math.round(m.health * 100) + " %" : "";
}

function modName(m) {
  const lab = m.label && TGT_MOD[m.label] ? t(TGT_MOD[m.label]) : m.label || m.name || "?";
  return [lab, m.size, m.mount && TGT_MOUNT[m.mount] ? t(TGT_MOUNT[m.mount]) : null].filter(Boolean).join(" ") + modHealth(m);
}

/** the seen modules of the locked ship, or the hint how to see them once it is fully scanned */
export function tgtModules(sh) {
  const M = sh.modules;
  if (!M) return (sh.stage ?? 0) >= 3 ? el("div", { class: "c-dim small", text: t("Cycle its subsystems to see its weapons.") }) : null;
  const row = (head, items, cls) => items.length ? el("div", { class: "disp-tgt-mods" + (cls ? " " + cls : "") },
    el("b", { text: head + " " }), items.flatMap((x, i) => (i ? [el("span", { class: "c-dim", text: " · " }), x] : [x]))) : null;
  return el("div", null,
    row(t("WEAPONS"), M.weapons.map((w) => el("span", { class: w.size === "H" || w.damage === "heavy" ? "c-amber" : "", text: modName(w) }))),
    row(t("DEFENCE"), M.defence.map((d) => el("span", { text: modName(d), title: TGT_DEF_TIP[d.kind] ? t(TGT_DEF_TIP[d.kind]) : null }))),
    row(t("CORE"), M.core.map((c) => el("span", { text: modName(c) })), "c-dim"));
}
export const SCAN_OLD_S = 20;

/** the scan's age now: age_s at the fetch plus the time since (null when unknown) */
export function scanAge(ageS, fetched, t) {
  return has(ageS) ? Math.max(0, Math.round(ageS + Math.max(0, t - fetched))) : null;
}

function dangerLine(d) {
  if (!d || !TGT_DANGER[d.level]) return null;
  const why = (d.why || []).map((k, i) => (TGT_WHY[k] ? t(TGT_WHY[k], (d.args || [])[i] || {}) : null)).filter(Boolean);
  return el("div", { class: "disp-tgt-danger " + TGT_DANGER[d.level][1],
    title: t("A rough estimate from rank, ship size, CMDR or NPC and the heavy weapons seen when you cycle its subsystems.") },
  el("b", { text: t(TGT_DANGER[d.level][0]) }), why.length ? el("span", { class: "c-dim", text: " · " + t("why: {w}", { w: why.join(" · ") }) }) : null);
}

function tgtShip(sh) {
  const money = (sh.bounty ? [[t("bounty"), sh.bounty]] : []).concat((sh.fines || []).map((f) => [t(FINE[f.key] || f.key), f.value]));
  const age = scanAge(sh.age_s, fetchedAt, now());
  const old = age !== null && age > SCAN_OLD_S;
  const side = TGT_SIDE[sh.side];
  return tgtBlock(t("SHIP"), [
    side ? el("div", { class: "disp-tgt-side " + side[1], text: t(side[0]) }) : null,
    el("div", { class: "disp-tgt-name", text: sh.ship }),
    el("div", { class: "disp-kv" },
      sh.pilot ? el("span", { text: sh.pilot }) : null,
      sh.kind ? el("span", { class: "disp-tgt-tag", text: t(PILOT[sh.kind]) }) : null,
      sh.rank ? el("span", { class: "c-dim", text: sh.rank }) : null,
      sh.legal ? el("span", { class: LEGAL_BAD.has(sh.legal) ? "c-amber" : "", text: sh.legal,
        title: LEGAL_TIP[sh.legal] ? t(LEGAL_TIP[sh.legal]) : null }) : null),
    el("div", { class: "disp-kv c-dim" }, [sh.faction, sh.power, sh.squadron ? t("squadron {s}", { s: sh.squadron }) : null]
      .filter(Boolean).map((x) => el("span", { text: x }))),
    money.length ? el("div", { class: "disp-kv" }, money.map(([k, v]) => el("span", { text: k + " " + fmt(v, 0) + " Cr" }))) : null,
    el("div", { class: old ? "disp-tgt-old" : "" }, tgtBar(t("Shield"), sh.shield), tgtBar(t("Hull"), sh.hull),
      old ? el("div", { class: "c-dim small", text: t("shield and hull as of the scan {s} s ago", { s: age }) }) : null),
    sh.subsystem ? el("div", { class: "c-dim", text: sh.subsystem + (has(sh.subsystem_health) ? " " + Math.round(sh.subsystem_health * 100) + " %" : "") }) : null,
    tgtModules(sh),
    sh.side === "ally" ? null : dangerLine(sh.danger),
    el("div", { class: "c-dim small", text: age === null ? t("scan {n}/3", { n: sh.stage ?? 0 })
      : t("scan {n}/3 · {s} s ago", { n: sh.stage ?? 0, s: age }) })]);
}

function padWords(pad) {
  const where = padWhere(pad.where);
  return t("pad {n}", { n: pad.pad }) + (where ? " · " + where : "");
}

function tgtStation(st) {
  const svc = (st.services || []).filter((k) => SERVICE[k]).map((k) => t(SERVICE[k]));
  const pads = st.pads ? ["S", "M", "L"].filter((k) => has(st.pads[k])).map((k) => k + " " + st.pads[k]).join(" · ") : "";
  return tgtBlock(st.kind === "station" || st.kind === "settlement" ? t("STATION") : t("DESTINATION"), [
    el("div", { class: "disp-tgt-name", text: st.uss && USS_TYPE[st.uss] ? t(USS_TYPE[st.uss]) : st.name || "?" }),
    st.pad ? el("div", { class: "disp-tgt-pad", text: padWords(st.pad) }) : null,
    el("div", { class: "disp-kv" },
      st.kind === "construction" ? el("span", { text: t("construction site") }) : null,
      st.type ? el("span", { text: STATION_TYPE[st.type] ? t(STATION_TYPE[st.type]) : st.type }) : null,
      st.body ? el("span", { text: PLACES.includes(st.kind) ? t("place at {body}", { body: st.body }) : st.body }) : null,
      has(st.body_id) ? el("span", { text: t("body {n}", { n: st.body_id }) }) : null,
      has(st.dist_ls) ? el("span", { text: fmt(st.dist_ls, 0) + " LS" }) : null,
      st.state ? el("span", { class: "c-amber", text: t(STATION_STATE[st.state] || st.state) }) : null,
      has(st.threat) ? el("span", { class: st.threat > 0 ? "c-amber" : "", text: t("threat {n}", { n: st.threat }) }) : null),
    el("div", { class: "disp-kv c-dim" }, [st.faction ? st.faction + (st.faction_state ? " (" + st.faction_state + ")" : "") : null,
      st.government, st.economy].filter(Boolean).map((x) => el("span", { text: x }))),
    svc.length ? el("div", { class: "c-dim", text: svc.join(" · ") }) : null,
    pads ? el("div", { class: "c-dim", text: t("pads {p}", { p: pads }) }) : null,
    st.last_docked ? el("div", { class: "c-dim small", text: t("last docked {d}", { d: day(st.last_docked) }) })
      : !st.known && (PLACES.includes(st.kind) || st.kind === "station")
        ? el("div", { class: "c-dim small", text: t("details after the first docking") }) : null]);
}

// LANDING PAD (5.4.0): the pad granted, as SHIP's LANDING PAD frame shows it (padmap.js padRows) - the
// number, where it lies, the clock face or the deck - made large, under the station's name and type.
// Without a grant one sentence.
export function padPage(page) {
  const P = page && page.pad;
  if (!P) return el("div", { class: "disp-empty c-dim", text: t("No landing pad granted - request docking.") });
  return el("div", { class: "disp-pad" },
    el("div", { class: "disp-pad-head" }, el("span", { class: "disp-pad-st", text: P.station || "" }),
      P.type ? el("span", { class: "c-dim", text: STATION_TYPE[P.type] ? t(STATION_TYPE[P.type]) : P.type }) : null),
    el("div", { class: "disp-pad-pic" + (padWhere(P.where) ? " disp-pad-map" : "") }, padRows(P)));
}

// APPROACH (18.12.2026): the approach to a known settlement as an instrument approach - the glide
// slope and localizer scales with the state between them, the profile from the side with the
// corridor (approachmap.js, the same drawing as FIS PLANET), and below the numbers. The situation
// layer shows it while an approach is active, until a pad is granted or the ship is down.
export function approachPage(page) {
  const a = page && page.approach;
  if (!a) return el("div", { class: "disp-empty c-dim", text: t("No approach - target a known settlement on this body.") });
  const turn = a.turn === null || a.turn === undefined ? ""
    : " · " + (Math.abs(a.turn) <= 8 ? t("ahead") : t(a.turn < 0 ? "turn left {n}°" : "turn right {n}°", { n: fmt(Math.abs(a.turn), 0) }));
  const rows = [];
  if (a.alt_m !== null && a.alt_m !== undefined && a.state !== "final" && a.state !== "coarse")
    rows.push(el("div", { text: t("altitude ~{a} · path asks {p}", { a: km(Math.max(0, a.alt_m)), p: km(a.target_alt_m) }) }));
  const end = glideEndWords(a);
  if (end) rows.push(el("div", { class: a.glide_end === "ok" ? "c-green" : "c-amber", text: end }));
  const sp = speedWords(a);          // 18.12.: after the glide the speed that fits, in place of the sink line
  if (sp) rows.push(el("div", { class: sp.tone, text: sp.text }));
  else if (a.sink_ms !== null && a.sink_ms !== undefined && a.state !== "final" && !a.autodock)
    rows.push(el("div", { class: "c-dim", text: t("sink {s} m/s · asked {k} · ground {g} m/s", { s: fmt(a.sink_ms, 0),
      k: a.sink_ask_ms === null || a.sink_ask_ms === undefined ? "–" : fmt(a.sink_ask_ms, 0) + " m/s", g: fmt(a.gs_ms, 0) }) }));
  return el("div", { class: "disp-appr" },
    el("div", { class: "disp-appr-head" }, el("span", { class: "disp-appr-st", text: a.name || "" }),
      el("span", { class: "c-dim", text: t(APPR_PHASE[a.phase] || APPR_PHASE.glide) + " · " + km(a.dist_m) + " · "
        + t("course {b}°", { b: fmt(a.bearing, 0) }) + turn })),
    el("div", { class: "disp-appr-pic" }, ilsSvg(a), profileSvg(a)),
    el("div", { class: "disp-appr-rows " + toneOf(a) }, el("div", { class: "disp-appr-say", text: sayOf(a) }), ...rows));
}

// PLANET CLOSE (5.4.0): the PLANET map close up, following you, heading up
// (surfacedraw.js, the same drawing as FIS PLANET); the span across the
// shorter side by the display size. Below it the nearest open bio mark (the
// server's page). Off a body: a note, no map.
const SPAN = { S: 1000, M: 3000, L: 10000, XL: 10000 };

/** The metres across the shorter side of the map for a display size. */
export function surfaceSpan(size) { return SPAN[size] || SPAN.M; }

const SURF_EVERY_MS = 2000;
const ARROW = ["↑", "↗", "→", "↘", "↓", "↙", "←", "↖"];
const SIDE = [N_("ahead"), N_("ahead right"), N_("right"), N_("behind right"), N_("behind"), N_("behind left"),
  N_("left"), N_("ahead left")];

/** Where a bearing lies from the heading (the map is heading up): arrow, side, degrees - null without a heading. */
export function relBearing(bearing, heading) {
  if (!has(bearing) || !has(heading)) return null;
  const rel = (((bearing - heading) % 360) + 360) % 360, i = Math.round(rel / 45) % 8;
  return { arrow: ARROW[i], side: SIDE[i], rel: Math.round(rel) % 360 };
}

/** The nearest open bio mark in words: species, samples, distance, where (from the
 *  heading when there is one, with the bearing), far enough or not. */
export function nearText(n, heading = null) {
  if (!n) return t("no open bio mark");
  const r = relBearing(n.bearing, heading);
  const where = r ? r.arrow + " " + t(r.side) + " (" + fmt(n.bearing, 0) + "°)" : fmt(n.bearing, 0) + "°";
  return "BIO · " + (n.species || "?") + " " + (n.samples || 0) + "/3 · " + fmt(n.dist_m, 0) + " m · " + where + " · "
    + (n.ok ? t("far enough") : t("too close ({m} m)", { m: n.range_m || "?" }));
}

/** Fetch the map again? Only when the place or the database moved (the page's sig), at most every 2 s. */
export function surfaceDue(last, sig, nowMs) {
  if (!sig || JSON.stringify(sig) === JSON.stringify(last.sig)) return false;
  return nowMs - last.at >= SURF_EVERY_MS;
}

function surfacePage(page) {
  if (!page.here) return el("div", { class: "disp-empty c-dim", text: t("no body below you") });
  const n = page.near;
  return el("div", { class: "disp-surface" },
    el("div", { class: "disp-sf-head" }, el("span", { class: "disp-sf-body", text: page.body || "" }),
      has(page.heading) ? el("span", { class: "c-dim", text: fmt(page.heading, 0) + "°" }) : null),
    el("canvas", { class: "disp-sf-map" }),
    el("div", { class: "disp-sf-near " + (!n ? "c-dim" : n.ok ? "c-green" : "c-amber"), text: nearText(n, page.heading) }));
}

// the map: you in the middle, the heading up - the page's heading (fresh with
// every /api/display), the map's contents from the last /api/surface;
// nothing until it answered
function drawSurface() {
  const cv = root && root.querySelector(".disp-sf-map");
  if (!cv || !surf) return;
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = Math.max(1, W * dpr); cv.height = Math.max(1, H * dpr);
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  if (!surf.center || !surf.me) {
    g.fillStyle = COL.dim; g.font = "13px monospace";
    g.fillText(t("no positions for this body"), 12, 24);
    return;
  }
  const head = surfPage && has(surfPage.heading) ? surfPage.heading : surf.me.heading || 0;
  drawMap(g, Object.assign({}, surf, { me: Object.assign({}, surf.me, { heading: head }) }),
    { zoom: Math.min(W, H) / surfaceSpan(dsize), panX: 0, panY: 0 }, W, H, { headingUp: true, rot: (head * Math.PI) / 180 });
}

function maybeSurface() {
  const p = surfPage;
  if (!p || !p.here || surfBusy || !surfaceDue({ sig: surfSig, at: surfAt }, p.sig, Date.now())) return;
  surfSig = p.sig; surfAt = Date.now();
  loadSurface(p.body);
}

async function loadSurface(body) {
  surfBusy = true;
  let got = null;
  try { got = await getJSON("/api/surface"); } catch (e) { got = null; } finally { surfBusy = false; }
  if (!got) surfSig = null;                          // failed: ask again after the 2 s
  if (body === surfBody) { surf = got; drawSurface(); }   // not a map of the body left meanwhile
}
