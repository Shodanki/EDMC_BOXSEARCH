// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// SHBOX FIS – application shell: state, view switching, ship bar, live push.

import { getJSON, subscribe } from "./api.js";
import { archiveLoading, archiveRetry, blinkFor, fmt, el } from "./ui.js";
import { VIEW_SOURCES, SOURCES, linesOf, srcParts } from "./sources.js";
import { initLang, t, N_, lang, setLang, locale, applyStatic } from "./i18n.js";
import * as layout from "./layout.js";
import * as fullscreen from "./fullscreen.js";
import * as briefing from "./views/briefing.js";
import * as tactical from "./views/tactical.js";
import * as planet from "./views/planet.js";
import * as surface from "./views/surface.js";
import * as atlas from "./views/atlas.js";
import * as ship from "./views/ship.js";
import * as vehicle from "./views/vehicle.js";
import * as carrier from "./views/carrier.js";
import * as galaxy from "./views/galaxy.js";
import * as statistics from "./views/statistics.js";
import * as ledger from "./views/ledger.js";
import * as trade from "./views/trade.js";
import * as cg from "./views/cg.js";
import * as engineers from "./views/engineers.js";
import * as mining from "./views/mining.js";
import * as settings from "./views/settings.js";
import * as display from "./views/display.js";

// display (FL, 5.3.0): the cockpit displays - no tab, only ?solo=display
const VIEWS = { briefing, tactical, planet, surface, atlas, ship, vehicle, carrier, galaxy, statistics, ledger, trade, cg, engineers, mining, settings, display };
// ?solo=ship: one view alone in its own window (second screen, tablet)
// ?system=<id64> pins another system (detail window from GALAXY, review)
const PINNED = (/^\d+$/.exec(new URLSearchParams(location.search).get("system") || "") || [null])[0];
// 20.12.2026: a system opened from GALAXY shows in this window, pinned; "back"
// returns to the view it was opened from, as it was left (views are only hidden)
const pin = { id: null, from: null };
const pinnedId = () => pin.id || PINNED;
const BASE_TITLE = document.title;
const SOLO = (() => { const v = new URLSearchParams(location.search).get("solo"); return v && VIEWS[v] ? v : null; })();
if (SOLO) document.body.classList.add("solo");
// E6/P7 display profile - links made on the settings page, never typed:
// obs=1 transparent background for an OBS browser source, kiosk=1 without
// the solo control, scale=0.75..2 text and frame size
const PROFILE = (() => {
  const q = new URLSearchParams(location.search);
  const sc = Number(q.get("scale"));
  return { obs: q.get("obs") === "1", kiosk: q.get("kiosk") === "1" || q.get("obs") === "1",
    follow: q.get("follow") === "1",      // PoC B4: the view follows the activity
    scale: sc >= 0.5 && sc <= 3 ? sc : null };
})();
if (PROFILE.obs) document.body.classList.add("obs");
// M12: the FIS as an installed app (own window, taskbar icon) - only on the
// game PC: browsers allow it on localhost, not on plain http in the home
// network. No service worker: nothing is cached, an update is live at once.
const ON_THIS_PC = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
if (ON_THIS_PC && !SOLO && !PROFILE.obs) {
  const link = document.createElement("link");
  link.rel = "manifest"; link.href = "/manifest.webmanifest";
  link.crossOrigin = "use-credentials";        // LAN mode: the token cookie goes along
  document.head.append(link);
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); window.fisInstall = e; });
  window.addEventListener("appinstalled", () => { window.fisInstall = null; });
}
if (PROFILE.kiosk) document.body.classList.add("kiosk");
if (PROFILE.scale) document.documentElement.style.zoom = String(PROFILE.scale);

// language first: every view renders its texts through t()
await initLang();
applyStatic();
// 19.12.2026: the ship bar's labels say where each value comes from (sources.js)
for (const [cell, key] of [["sb-system", "bar.system"], ["sb-fuel", "bar.fuel"], ["sb-target", "bar.target"], ["sb-focus", "bar.focus"]]) {
  const k = document.querySelector("#shipbar ." + cell + " .k");
  if (k) k.title = linesOf(SOURCES[key]).join("\n");
}
// H1: theme per browser - theme-boot.js applied it before the views loaded,
// so a change reloads the page (canvas colours are read on load)
{
  const THEMES = [["standard", N_("Theme: standard")], ["console", N_("Theme: Federation classic")],
    ["bridge", N_("Theme: Federation bridge")],
    ["industrial", N_("Theme: Belt industrial")], ["station", N_("Theme: Station era")],
    ["next", N_("Theme: Next (own accent)")]];
  const sel = document.getElementById("opt-theme"), acc = document.getElementById("opt-accent");
  const cur = document.documentElement.getAttribute("data-theme") || "standard";
  for (const [k, label] of THEMES) sel.append(el("option", { value: k, text: t(label) }));
  sel.value = cur;
  acc.hidden = cur !== "next";
  try { acc.value = (localStorage.getItem("fis.accent") || "#ff8a2a").toLowerCase(); } catch (e) { /* default */ }
  const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } };
  sel.addEventListener("change", () => { save("fis.theme", sel.value); location.reload(); });
  acc.addEventListener("change", () => { save("fis.accent", acc.value); location.reload(); });
}

for (const b of document.querySelectorAll("#lang button")) {
  b.setAttribute("aria-pressed", b.dataset.lang === lang() ? "true" : "false");
  b.addEventListener("click", () => setLang(b.dataset.lang));
}
const FOOT = N_("Reads game files only · no input to the game · no AI at runtime");

// screen size -> layout (desktop / tablet / phone), choosable in the footer
// and - with no footer in a solo window - in a small control at the top right
layout.apply();
document.querySelector("#foot .foot-opts").prepend(layout.picker("lay-pick"));
document.getElementById("shipbar").append(fullscreen.button());
// phone (user 21.12.2026): the footer options fold away behind "⋯"
const footMore = document.getElementById("foot-more");
footMore.addEventListener("click", () => {
  footMore.setAttribute("aria-expanded", String(document.getElementById("foot").classList.toggle("open")));
});
if (SOLO) {
  const ctl = document.createElement("div");
  ctl.id = "solo-ctl";
  const langs = document.createElement("span");
  langs.className = "lang";
  for (const l of ["en", "de"]) {
    const b = document.createElement("button");
    b.textContent = l.toUpperCase();
    b.setAttribute("aria-pressed", l === lang() ? "true" : "false");
    b.addEventListener("click", () => setLang(l));
    langs.append(b);
  }
  const full = document.createElement("a");
  full.href = location.pathname + "#" + SOLO;
  full.textContent = "FIS";
  full.title = t("all views");
  if (PINNED) {
    const tag = document.createElement("span");
    tag.className = "solo-detail";
    tag.textContent = t("DETAIL VIEW");
    tag.title = t("this window shows one system - live data stays in the main window");
    ctl.append(tag);
  }
  ctl.append(fullscreen.button(), layout.picker("lay-pick"), langs, full);
  document.body.append(ctl);
}
// 4.12: files of the plugin missing or not as released - a banner on top
function filesBanner(f) {
  if (!f || f.ok) return;
  const bits = [];
  if (f.n_missing) bits.push(t("{n} missing", { n: f.n_missing }));
  if (f.n_changed) bits.push(t("{n} changed or damaged", { n: f.n_changed }));
  const head = f.manifest === false
    ? t("File check: SHBOXSEARCH.manifest or integrity.py is missing.")
    : t("Files of {v}: {what}.", { v: f.version || "?", what: bits.join(", ") });
  const b = el("div", { id: "files-banner", class: "files-banner", role: "alert" });
  b.append(el("strong", {}, head + " "),
    t("Copy the plugin folder from the release ZIP again - your database and settings are separate files and stay."));
  const names = [...(f.missing || []), ...(f.changed || [])];
  if (names.length) b.title = names.join(" · ");
  document.body.prepend(b);
}

// 5.3 (H1): EDMC loses the ship's Loadouts - the plugin read them from the
// journal, its overlay is right again; the fix is an EDMC setting. The note
// goes when EDMC passes a Loadout on again (the plugin clears it).
function notesBanner(n) {
  const old = document.getElementById("edmc-banner");
  const lo = n && n.loadout;
  if (!lo) { if (old) old.remove(); return; }
  const b = el("div", { id: "edmc-banner", class: "files-banner", role: "alert" });
  b.append(el("strong", {}, t("EDMC did not pass on the ship's loadout ({n}x, last: {ship}).", { n: lo.n, ship: lo.ship }) + " "),
    t("SHBOXSEARCH read it from the journal. Fix in EDMC: Settings > Output - switch off 'Ship Loadout' or set an output folder, then restart EDMC."));
  if (old) old.replaceWith(b);
  else if (document.getElementById("ship-banner")) document.getElementById("ship-banner").before(b);   // above the ship line
  else document.body.prepend(b);
}
// 5.4 (H3): the overlay names another ship than the journal - its own banner line
function shipBanner(n) {
  const old = document.getElementById("ship-banner");
  const edmc = document.getElementById("edmc-banner");
  const sh = n && n.ship;
  if (!sh) { if (old) old.remove(); return; }
  const b = el("div", { id: "ship-banner", class: "files-banner", role: "alert" });
  b.append(t("Overlay sees {o} - FIS sees {f}. The plugin's ship is out of date - see the EDMC note above or relog.",
    { o: sh.overlay, f: sh.fis }));
  if (old) old.replaceWith(b);
  else if (edmc) edmc.after(b);          // its text points up to the EDMC note: always below it
  else document.body.prepend(b);
}
const loadNotes = () => getJSON("/api/notes").then((n) => { notesBanner(n); shipBanner(n); }).catch(() => {});
loadNotes();

// home network: show where other devices find the page (never the token)
getJSON("/api/config").then((c) => {
  if (c) filesBanner(c.files);
  if (!c || !c.lan || !c.lan_urls || !c.lan_urls.length) return;
  const f = document.getElementById("foot-lan");
  f.textContent = t("Home network: {u}", { u: c.lan_urls[0] });
  f.title = c.lan_urls.join(" · ");
}).catch(() => {});

const store = {
  live: null, system: null, briefing: null, ship: null,
  selected: null,           // { id64, body_id }
  view: null,
  connected: false,
};

const ctx = {
  store,
  select(id64, bodyId, open = false) {
    store.selected = { id64, body_id: bodyId };
    planet.load(ctx);
    if (open) show("planet");
    else tactical.update(ctx, "select");
  },
  show: (v) => show(v),
  refresh: (what) => refresh(what),
  openSystem: (id, from) => openSystem(id, from),
  // 20.12.2026: a body from the SYSTEM map as a globe in PLANET, with the way back
  openBody: (sys, body) => surface.openBody(ctx, sys, body),
  pin: () => (pin.id ? { id: pin.id, from: pin.from, label: viewLabel(pin.from) } : null),
  unpin: (goBack) => unpin(goBack),
};

/** Open another system in this window (pinned) - from a view that "back" returns to.
 *  A display window (?solo=) keeps the old way: its own detail window. */
function openSystem(id, from) {
  if (!/^\d+$/.test(String(id || ""))) return;
  if (SOLO) {
    const w = window.open(location.pathname + "?solo=tactical&system=" + id, "fis-detail", "popup,width=1280,height=860");
    if (w) w.focus();
    return;
  }
  pin.id = String(id);
  pin.from = from && VIEWS[from] ? from : null;
  store.system = null;
  store.selected = null;
  show("tactical");
  refresh("system");
}
/** End the pin: the live system again, and with goBack the view it came from. */
function unpin(goBack) {
  const from = pin.from;
  pin.id = null;
  pin.from = null;
  document.title = BASE_TITLE;
  store.selected = null;
  refresh("system");
  if (goBack && from) show(from);
}
/** The name on a view's tab (GALAXY, ...), for "back to ...". */
function viewLabel(name) {
  const b = name && document.querySelector('#tabs button[data-view="' + name + '"]');
  return b ? b.textContent.trim() : "";
}

// ------------------------------------------------------------- settings
const OPTS = { scan: "fis.scanlines", motion: "fis.motion", autoview: "fis.autoview" };
function loadOpt(k, def) { const v = localStorage.getItem(OPTS[k]); return v === null ? def : v === "1"; }
function applyOpts() {
  // OBS: never scanlines or vignette over the stream picture
  document.body.classList.toggle("scanlines", !PROFILE.obs && document.getElementById("opt-scan").checked);
  document.body.classList.toggle("motion", document.getElementById("opt-motion").checked);
}
for (const [k, id] of [["scan", "opt-scan"], ["motion", "opt-motion"], ["autoview", "opt-autoview"]]) {
  const box = document.getElementById(id);
  box.checked = loadOpt(k, true);
  box.addEventListener("change", () => { localStorage.setItem(OPTS[k], box.checked ? "1" : "0"); applyOpts(); });
}
applyOpts();
const autoView = () => !SOLO && document.getElementById("opt-autoview").checked;   // never in a cockpit display window

// ---------------------------------------------------------------- views
const mounted = new Set();

// 19.12.2026: at the foot, where the page shown gets its values (sources.js VIEW_SOURCES) - a click
// opens the explanation above the foot
function footSources(name) {
  const box = document.getElementById("foot-src");
  if (!box) return;
  const old = document.getElementById("foot-src-pop");
  if (old) old.remove();
  box.replaceChildren();
  const [chip, note] = srcParts(name, VIEW_SOURCES);
  if (!chip) return;
  note.id = "foot-src-pop";
  box.append(el("span", { text: t("This page:") }), chip);
  document.body.append(note);
}
function show(name) {
  if (!VIEWS[name]) name = "tactical";
  store.view = name;
  for (const sec of document.querySelectorAll(".view")) sec.hidden = sec.dataset.view !== name;
  for (const b of document.querySelectorAll("#tabs button"))
    b.setAttribute("aria-selected", b.dataset.view === name ? "true" : "false");
  const root = document.getElementById("view-" + name);
  if (!mounted.has(name)) { VIEWS[name].mount(root, ctx); mounted.add(name); }
  VIEWS[name].update(ctx, "show");
  footSources(name);
  if (location.hash !== "#" + name) history.replaceState(null, "", location.pathname + location.search + "#" + name);
}
// a tab click ends a pinned system (PLANET keeps it: the body picked belongs to it);
// the address and the keys 1-0 go the same way (audit 20.12.2026, W-10: the keys skipped it)
function goTab(name) {
  if (pin.id && name !== "planet") unpin(false);
  surface.unpick();                         // PLANET by its tab: the body you are on again
  show(name);
}
for (const b of document.querySelectorAll("#tabs button")) b.addEventListener("click", () => goTab(b.dataset.view));
// hand-edited URL hash / bookmarks (#briefing, #tactical, #planet)
// the names on the tabs work as addresses too (#system, #planetinfo)
const ALIAS = { system: "tactical", planetinfo: "planet", stats: "statistics", pnl: "ledger", guv: "ledger", handel: "trade", communitygoals: "cg", ingenieure: "engineers", srv: "vehicle", nomad: "vehicle" };
window.addEventListener("hashchange", () => {
  const name = ALIAS[location.hash.slice(1)] || location.hash.slice(1);
  if (!SOLO && VIEWS[name] && name !== store.view) goTab(name);
});
window.addEventListener("keydown", (e) => {
  if (e.target && e.target.matches && e.target.matches("input, textarea, select")) return;
  if ((e.key === "f" || e.key === "F") && !e.ctrlKey && !e.metaKey && !e.altKey) { fullscreen.toggle(); return; }
  if (SOLO) return;
  // keys follow the tab order (5.5): briefing, system, planet info, planet, galaxy ...
  const map = { "1": "briefing", "2": "tactical", "3": "planet", "4": "surface", "5": "galaxy",
    "6": "atlas", "7": "ship", "8": "carrier", "9": "mining", "0": "statistics" };
  if (map[e.key]) goTab(map[e.key]);
});

// ------------------------------------------------------------ refreshing
const timers = {};
function later(key, ms, fn) {
  if (timers[key]) return;
  timers[key] = setTimeout(() => { timers[key] = null; fn(); }, ms);
}

async function refresh(what) {
  try {
    if (what === "system" || what === "all") {
      // ?system=<id64> pins another system (review, second screen)
      // Z3a: "Positions: scan time | now" as chosen on this device (none: the FIS decides)
      const pos = localStorage.getItem("fis.sys.pos");
      const pid = pinnedId();
      const sys = await getJSON((pid ? "/api/system/" + pid : "/api/system/current") + (pos ? "?pos=" + pos : ""));
      // pinned or unpinned meanwhile: the newer request decides - and this answer is never stored
      // (audit 20.12.2026, W-1: it was stored first, so an old system could stand in SYSTEM)
      if (pid !== pinnedId()) return;
      store.system = sys;
      if (pid && store.system && store.system.name) document.title = store.system.name + " · " + t("DETAIL VIEW") + " · SHBOX FIS";
      if (store.system && (!store.selected || store.selected.id64 !== store.system.id64)) {
        store.selected = null;
      }
      if (mounted.has("tactical")) tactical.update(ctx, "data");
      if (mounted.has("planet")) planet.update(ctx, "fix");      // follows the last fix
      // F9 (5.4): the journal parts are still read - ask once more, in case the archive event came first
      if (archiveLoading(store.system)) archiveRetry("system", () => { refresh("system"); refresh("planet"); });
    }
    if (what === "briefing" || what === "all") {
      store.briefing = await getJSON("/api/briefing");
      try { store.survey = await getJSON("/api/survey"); } catch (e) { store.survey = null; }
      if (mounted.has("briefing")) briefing.update(ctx, "data");
      if (archiveLoading(store.briefing) || archiveLoading(store.survey)) archiveRetry("briefing", () => refresh("briefing"));   // F9
    }
    if (what === "ship" || what === "all") {
      store.ship = await getJSON("/api/ship");
      renderShipBar();
      if (mounted.has("briefing") && store.view === "briefing") briefing.update(ctx, "ship");
    }
    if ((what === "planet" || what === "all") && store.selected && mounted.has("planet")) {
      planet.load(ctx);
    }
  } catch (err) {
    setFoot(t("Loading failed: {e}", { e: err.message }), true);
  }
}

function setFoot(msg, bad = false) {
  const f = document.getElementById("foot-msg");
  f.textContent = msg;
  f.className = bad ? "c-red" : "";
  if (bad) later("foot", 6000, () => setFoot(t(FOOT)));
}

// --------------------------------------------------------------- ship bar
const FOCUS = { "NONE": N_("COCKPIT"), "GALAXY MAP": N_("GALAXY MAP"), "SYSTEM MAP": N_("SYSTEM MAP"),
  "INTERNAL": N_("INTERNAL"), "EXTERNAL": N_("EXTERNAL"), "COMMS": N_("COMMS"), "ROLE": N_("ROLE"),
  "STATION": "STATION", "ORRERY": "ORRERY", "FSS": "FSS", "SAA": "DSS", "CODEX": N_("CODEX") };

// 5.3: '7A SCO, booster +10.5 ly' in the FIS language
function driveText(m) {
  return (m.drive_class || m.drive || "?") + (m.boost_ly ? ", " + t("booster +{b} ly", { b: fmt(m.boost_ly, 1) }) : "")
    + (m.calibrated ? ", " + t("from its own jumps") : "");      // no engineering: calibrated
}

// SK2: what the fuel forecast stands on - the ship's own fit with its
// scatter and the jumps it learnt from, or the FSD's power as a prior
function fuelModelText(m) {
  if (!m || m.source === "none") return "";
  if (m.source === "drive") return m.n
    ? t("fuel model: the drive's formula ({d}) · checked on {n} jumps, ±{s} %", { d: driveText(m), n: m.n, s: fmt(m.spread_pct, 1) })
    : t("fuel model: the drive's formula ({d}) · from the ship's modules", { d: driveText(m) });
  if (m.source === "fit") return t("fuel model: ~{x}^{b}, ±{s} % · learned from {n} jumps",
    { x: m.mass ? t("(distance × mass)") : t("distance"), b: fmt(m.power, 2), s: fmt(m.spread_pct, 1), n: m.n });
  return t("fuel model: ~distance^{b} from the FSD · {n} of 4 jumps to learn", { b: fmt(m.power, 2), n: m.n });
}

function renderShipBar() {
  const s = store.ship || {};
  const sys = s.system || {};
  document.getElementById("sb-system").textContent = sys.name || "–";
  const f = s.fuel || {};
  const bar = document.getElementById("sb-fuel-bar");
  const pct = f.pct ?? (f.capacity ? 100 * (f.main || 0) / f.capacity : null);
  bar.style.width = pct !== null && pct !== undefined ? Math.min(100, pct).toFixed(1) + "%" : "0";
  // KOMFORT: a low tank with a scoop star ahead (f.calm) is no warning: the bar stays plain, the value dim
  bar.parentElement.className = "bar" + (f.warning && !f.calm ? (f.jumps_left <= 2 ? " alert" : " warn") : "");
  let txt = f.main !== null && f.main !== undefined ? fmt(f.main, 1) + " t" : "–";
  if (f.jumps_left !== null && f.jumps_left !== undefined) txt += " · " + t("{n} jmp", { n: f.jumps_left });
  const fv = document.getElementById("sb-fuel");
  fv.textContent = txt;
  fv.title = (f.calm ? t("Fuel low - a scoop star lies ahead") + " · " : "") + (fuelModelText(f.model) || f.summary || "");
  fv.className = "v " + (f.calm ? "c-dim" : f.warning ? (f.jumps_left <= 2 ? "c-red" : "c-amber") : "c-green");
  renderFuelCalib(f.calib);
  const tgt = s.target;
  const tEl = document.getElementById("sb-target");
  if (s.jumping) tEl.textContent = "⟫ " + (s.jumping.name || t("Jump"));
  else tEl.textContent = tgt ? (tgt.name || "–") + (tgt.star_class ? " [" + tgt.star_class + "]" : "") : "–";
  const flags = s.flags || [];
  let focus = FOCUS[s.gui_focus_name] ? t(FOCUS[s.gui_focus_name]) : (s.gui_focus_name || "–");
  if (flags.includes("docked")) focus += " · " + t("DOCKED");
  else if (flags.includes("landed")) focus += " · " + t("LANDED");
  else if (flags.includes("supercruise")) focus += " · SC";
  if (flags.includes("scooping")) focus += " · SCOOP";
  document.getElementById("sb-focus").textContent = focus;
  renderCombat(s.combat);
  renderServer(s.server);
  renderWayfinder(s.wayfinder);
}

// CAL1 (5.3): next to FUEL, "calibrating k/n" while the fuel figures stand on
// assumptions (a new ship, a new or refitted drive, no Loadout yet);
// "calibrated ✓" for 20 s after the jump that calibrated this ship + drive
// for the first time - timed by the server's age of that jump, so a reload
// repeats nothing; then the cell goes until another ship or a refit. Short
// on purpose (1024 px, tablets): the sentence is in the tooltip. No blinking.
const calibNote = { since: null, until: 0 };
function renderFuelCalib(c) {
  const cell = document.getElementById("sb-fuelcal");
  if (!cell) return;
  const done = !!(c && c.state === "calibrated" && c.since !== null && c.since !== undefined);
  if (done && c.since !== calibNote.since) {
    calibNote.since = c.since;
    calibNote.until = Date.now() + Math.max(0, (c.notice_s || 20) - (c.age || 0)) * 1000;
  }
  const fresh = done && Date.now() < calibNote.until;
  const assumed = !!(c && c.state === "assumed");
  cell.hidden = !assumed && !fresh;
  if (cell.hidden) return;
  const v = document.getElementById("sb-fuelcal-v");
  v.className = "v " + (assumed ? "c-amber" : "c-green");
  v.textContent = assumed ? t("calibrating {k}/{n}", { k: c.k, n: c.need }) : t("calibrated ✓");
  cell.title = assumed
    ? t("Fuel figures are estimates until {n} of the ship's own jumps confirm its drive ({k}/{n} so far) - after a new ship or a refit.", { k: c.k, n: c.need })
    : t("Fuel use calibrated on the ship's own jumps - shown again only after another ship or a refit.");
  if (fresh) later("fuelcal", calibNote.until - Date.now() + 50, () => renderFuelCalib(((store.ship || {}).fuel || {}).calib));
}

// WF3 (5.2.0): WAYFINDER on - the goal in the header (switched in GALAXY);
// "goal reached" for a while after it went off by itself. No blinking.
function renderWayfinder(w) {
  const cell = document.getElementById("sb-wayfinder");
  if (!cell) return;
  const on = !!(w && w.active), note = !!(w && !w.active && w.note === "reached");
  cell.hidden = !on && !note;
  if (cell.hidden) return;
  const v = document.getElementById("sb-wayfinder-v");
  v.className = "v " + (on ? "c-amber" : "c-green");
  v.textContent = on ? t("WAYFINDER (experimental)") + " · " + (w.kind === "region" ? t("out of the region") : (w.goal || "?"))
    : t("Goal reached – Wayfinder off");
  cell.title = t("WAYFINDER navigation - switched in GALAXY") + "\n" + t("experimental - relies on the cockpit NAV panel; galaxy map blocked regions");
}

// SV1b (5.1.0): the game wrote its journal anew - what a lost connection to
// its servers leaves; amber, for half an hour, no blinking
function renderServer(v) {
  const cell = document.getElementById("sb-server");
  if (!cell) return;
  cell.hidden = !v;
  if (!v) return;
  const hhmm = new Date(v.since * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
  document.getElementById("sb-server-v").textContent = t("GAME SERVER: journal rewritten {t}", { t: hhmm });
  cell.title = t("The game wrote its journal anew - after a lost connection to its servers. EDMC may have missed events; the plugin warns and fetches them itself.");
}

// M8: combat mode - ALERT (shot at, interdicted), COMBAT MODE (hardpoints out,
// combat HUD) or READY (hardpoints out, analysis HUD - scanners, no weapons).
// The body class lets a theme repaint the whole FIS (T1 tokens); the state
// ends by itself at `until`, so a quiet game still calms the display down.
const COMBAT_WHY = { attacked: N_("under attack"), shields_down: N_("shields down"), hull_hit: N_("hull hit"),
  interdicted: N_("interdicted"), interdicted_now: N_("interdiction"), danger: N_("danger"),
  hardpoints: N_("hardpoints out"), threat: N_("threat"), target: N_("target locked"),
  combat_hud: N_("HUD in combat mode"), analysis_hud: N_("HUD in analysis mode") };
const COMBAT_LABEL = { alert: N_("COMBAT"), combat: N_("COMBAT MODE"), ready: N_("READY · ANALYSIS") };
// 5.4: THREAT WARNING - the title and the first two lines of the open warning, beside COMBAT; class warn (2)
// or alert (3), hidden without one. The texts go through the cockpit display's template rule (display.tm).
function renderThreat(th) {
  const cell = document.getElementById("threat-banner");
  if (!cell) return;
  cell.hidden = !th;
  if (!th) { cell.replaceChildren(); return; }
  cell.className = "sb-cell threat-banner " + (th.level >= 3 ? "alert" : "warn");
  const items = (th.items || []).slice(0, 2).map((it) => display.tm(it));
  cell.replaceChildren(el("span", { class: "v tb-title", text: display.tm(th.title) }),
    el("span", { class: "v tb-items", text: items.join(" · ") }));
  cell.title = (th.items || []).map((it) => display.tm(it)).join("\n");
}

function renderCombat(c) {
  renderThreat(c && c.threat);
  const level = c && c.level;
  document.body.classList.toggle("combat-alert", level === "alert");
  document.body.classList.toggle("combat-ready", level === "ready");
  document.body.classList.toggle("combat-mode", level === "combat");
  const cell = document.getElementById("sb-combat");
  if (!cell) return;
  cell.hidden = !level;
  const blink = blinkFor("combat-alert", level === "alert");          // 8 s from the onset, then steady
  cell.className = "sb-cell sb-combat " + (level || "") + (blink ? " blinking" : "");
  if (level) {
    const v = document.getElementById("sb-combat-v");
    v.textContent = t(COMBAT_LABEL[level] || level);
    v.style.animationDelay = blink ? blink.split(": ")[1] : "";
    cell.title = (c.reasons || []).map(r => t(COMBAT_WHY[r] || r)).join(" · ") + "\n\n" + linesOf(SOURCES["bar.combat"]).join("\n");
  }
  if (c && c.until) {                // also ends a threat banner: the warning goes quiet by itself
    const ms = c.until * 1000 - Date.now() + 500;
    if (ms > 0 && ms < 120000) later("combat", ms, () => refresh("ship"));
  }
}

function tickClock() {
  const d = new Date();
  document.getElementById("sb-clock").textContent =
    d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}
setInterval(tickClock, 10000);
tickClock();

function setLed(state) {
  const led = document.getElementById("sb-led");
  led.className = "led " + state;
  led.title = t({ "": N_("connected"), wait: N_("connecting …"), off: N_("no connection to the FIS service") }[state] || "");
}

// ---------------------------------------------------------------- live push
let lastFix;
let jumpTargetPending = false;     // an FSDTarget arrived, BRIEFING may come to the front
setLed("wait");
subscribe({
  open() { store.connected = true; setLed(""); },
  error(rs) { store.connected = false; setLed(rs === 0 ? "wait" : "off"); },
  snapshot(data) { store.live = data; refresh("all"); },
  // the link went silent and is opened again (api.js watchdog)
  stale() { store.connected = false; setLed("wait"); },
  // the server's watchdog state: a reader that stalled shows as a dim LED
  ping(data) {
    if (data && data.poll_age_s !== null && data.poll_age_s > 20) setLed("off");
    else if (store.connected) setLed("");
  },
  jump() {
    refresh("all");
    if (mounted.has("display")) later("display", 800, () => display.update(ctx, "data"));
    if (mounted.has("galaxy") && store.view === "galaxy") later("galaxy", 1500, () => galaxy.update(ctx, "data"));
    if (autoView() && store.view !== "planet") show("tactical");
  },
  target(data) {
    // E5: the SHIP sheet shows destination and locked ship - follow them
    if (mounted.has("ship") && store.view === "ship") later("shipview", 400, () => ship.update(ctx, "data"));
    // 4.10.1: BRIEFING comes to the front only for a new jump target (FSDTarget:
    // a system picked or a route plotted in the galaxy map). A body or station
    // picked in the system (Status.json Destination), a locked ship, NavRoute
    // or StartJump update the data but leave the view alone - in system flight
    // the switch got in the way more than it helped.
    // later() keeps the first call of a burst and drops the rest, and picking
    // a jump target also changes Status.json - so the FSDTarget is remembered
    // until the refresh runs, whichever event of the burst came first
    if (data && data.event === "FSDTarget") jumpTargetPending = true;
    if (mounted.has("display")) later("display", 600, () => display.update(ctx, "data"));
    later("target", 250, async () => {
      await refresh("briefing"); await refresh("ship");
      const jump = jumpTargetPending;
      jumpTargetPending = false;
      if (jump && autoView() && store.briefing && store.briefing.target && store.view !== "planet") {
        show("briefing");
      }
    });
  },
  scan(data) {
    // F7 (5.4): STATISTICS' new numbers are built - only a page that shows stale ones loads
    // them (F7 review: not a hidden one - that would start the next rebuild - and nothing
    // else refreshes on this event)
    if (data && data.source === "statistics") {
      if (mounted.has("statistics") && store.view === "statistics" && statistics.waitsForRebuild()) {
        statistics.update(ctx, "data");
      }
      return;
    }
    // F2 (5.4): the journals are read - the pages that waited for them load again
    if (data && data.source === "archive") {
      for (const v of ["statistics", "ledger", "carrier", "trade", "cg", "engineers", "mining", "ship"]) {
        if (mounted.has(v) && (v !== "ship" || store.view === "ship")) VIEWS[v].update(ctx, "data");
      }
      // F9 (5.4): the live pages' journal parts ("reading your journals") - SYSTEM, PLANET
      // and the cockpit displays follow below, BRIEFING with its sphere here
      for (const v of ["vehicle", "surface", "galaxy"]) {
        if (mounted.has(v) && store.view === v) VIEWS[v].update(ctx, "data");
      }
      later("archive-briefing", 300, () => refresh("briefing"));
    }
    later("scan", 1200, () => { refresh("system"); refresh("planet"); });
    later("notes", 3000, loadNotes);          // H1: the plugin's note comes with its database
    if (mounted.has("display")) later("display", 1500, () => display.update(ctx, "data"));
  },
  status(data) {
    later("status", 400, () => refresh("ship"));
    if (mounted.has("display")) later("display", 2000, () => display.update(ctx, "data"));
    // the ship panel follows Status.json (lamps, pips, fuel) about once a second
    if (mounted.has("ship") && store.view === "ship") later("shipview", 900, () => ship.update(ctx, "data"));
    // V1: the vehicle sheet follows Status.json (tank, position, switches)
    if (mounted.has("vehicle") && store.view === "vehicle") later("vehicleview", 900, () => vehicle.update(ctx, "data"));
    if (mounted.has("surface")) later("surface", 1000, () => surface.update(ctx, "data"));
    // mining: cargo changes with every tonne (Status.json Cargo) - the live block follows
    if (mounted.has("mining") && store.view === "mining") later("mininglive", 1200, () => mining.update(ctx, "live"));
    // landed, in the SRV or on foot: the surface map is what matters now
    if (autoView() && store.view === "tactical" && data && data.on_surface) show("surface");
    // a new reference body (Status.json near a planet) moves LAST FIX at once
    const fix = data && data.fix;
    if (fix !== undefined && fix !== lastFix) {
      lastFix = fix;
      later("fix", 600, () => refresh("system"));
      later("approach", 700, () => refresh("briefing"));   // known points on the body ahead
    }
    later("status-sys", 15000, () => refresh("system"));    // LAST FIX ageing
  },
});

// minute tick: fix age labels; carrier sheet every minute while shown
setInterval(() => {
  if (store.view === "tactical") refresh("system");
  if (store.view === "carrier") carrier.update(ctx, "data");
  if (store.view === "mining") mining.update(ctx, "data");
}, 60000);

show(SOLO || ALIAS[location.hash.slice(1)] || (location.hash || "#tactical").slice(1));
// PoC B4: ?follow=1 (with obs=1 for a stream) - the view follows what you do:
// exploring BRIEFING, mining MINING, trading TRADE, a fight SHIP
if (PROFILE.follow && !SOLO) {
  const follow = async () => {
    try {
      const A = (await getJSON("/api/live")).activity;
      if (A && A.view && VIEWS[A.view] && A.view !== store.view) show(A.view);
    } catch (e) { /* the next round */ }
  };
  follow();
  setInterval(follow, 10000);
}
