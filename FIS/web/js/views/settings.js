// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// SETTINGS – what fis_settings.bat asks, in the browser. Only on the game PC
// (the server answers nobody else): default language, open the browser at
// start, home network for a tablet - with the address to type there.

import { getJSON, postJSON, withToken } from "../api.js";
import { el, frame, fmt, helpText, guideLink } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { cockpitRows, DISPLAY_PRESETS, presetQuery } from "./cockpit.js";
import { hintBox } from "./display.js";

let root = null, data = null, msg = "", unsoldMsg = "", flowMsg = "", qrIndex = 0, dispQr = -1;
const PAGES = [["general", N_("GENERAL")], ["devices", N_("DEVICES")], ["cockpit", N_("COCKPIT")]];
let page = localStorage.getItem("fis.set.page") || "general";
// E6/P7: display links - one view alone, for OBS, a wall screen or a tablet
const LINK_VIEWS = [["briefing", "BRIEFING"], ["surface", "PLANET"], ["tactical", "SYSTEM"], ["galaxy", "GALAXY"],
  ["planet", "PLANET INFO"], ["atlas", "ATLAS"], ["ship", "SHIP"], ["vehicle", "VEHICLE"], ["carrier", "CARRIER"], ["mining", "MINING"],
  ["statistics", "STATISTICS"]];
const link = { view: "briefing", obs: false, kiosk: false, scale: "1" };

export function mount(r) { root = r; root.classList.add("settings-view"); }

export async function update(ctx, reason) {
  if (!root || (reason !== "show" && data)) return;
  try { data = await getJSON("/api/settings"); } catch (e) { data = { error: true }; }
  render();
}

async function renewToken() {
  if (!window.confirm(t("Create a new access token? Devices with the old one are locked out until they open the new address."))) return;
  try {
    const d = await postJSON("/api/settings", { new_token: true });
    const tok = d.lan_urls && d.lan_urls.length ? new URL(d.lan_urls[0]).searchParams.get("token") : null;
    // this page too needs the new token: reload with it (sets the cookie again)
    if (d.token_changed && tok) { location.href = location.pathname + "?token=" + encodeURIComponent(tok) + "#settings"; return; }
    data = d; msg = t("Saved.");
  } catch (e) { msg = t("Could not save: {e}", { e: e.message }); }
  render();
}

function render() {
  root.replaceChildren();
  if (!data || data.error) {
    root.append(frame(t("SETTINGS"), "", el("div", { class: "empty" }, t("Settings only on the game PC."), el("br"),
      el("span", { class: "c-dim", text: t("Open the FIS there (http://127.0.0.1:{p}/) or use fis_settings.bat.", { p: location.port || "8770" }) }))));
    return;
  }
  const lang = el("select", { class: "lay-pick" }, el("option", { value: "en", text: "English" }), el("option", { value: "de", text: "Deutsch" }));
  lang.value = data.language;
  const browser = el("input", { type: "checkbox", checked: data.open_browser ? true : null });
  const controlsBox = el("input", { type: "checkbox", checked: data.show_controls ? true : null });
  const eddBox = el("input", { type: "checkbox", checked: data.edd_archive ? true : null });
  const lan = el("input", { type: "checkbox", checked: data.lan ? true : null });
  // C1: main commander - survey and statistics; "" = automatic (plugin / suggestion)
  const cmdrs = data.commanders || [];
  const main = el("select", { class: "lay-pick" },
    el("option", { value: "", text: t("automatic ({n})", { n: data.main_auto || "–" }) }),
    ...cmdrs.map((c) => el("option", { value: c.fid, text: c.name + " (" + (c.carrier ? t("carrier") : t("{n} sessions", { n: c.logins })) + ")" })));
  main.value = data.main_cmdr || "";
  const save = async () => {
    try {
      const body = { language: lang.value, open_browser: browser.checked, lan: lan.checked, show_controls: controlsBox.checked, edd_archive: eddBox.checked };
      if (cmdrs.length > 1) body.main_cmdr = main.value;
      data = await postJSON("/api/settings", body);
      msg = data.restart ? t("Saved. Restart the FIS (or EDMC with autostart) for the home network change.") : t("Saved.");
    } catch (e) { msg = t("Could not save: {e}", { e: e.message }); }
    render();
  };
  const rows = [
    el("label", { class: "st-set" }, el("span", { text: t("Default language") }), lang),
    el("div", { class: "c-dim small", text: t("Each browser can still switch with EN / DE at the bottom.") }),
    el("label", { class: "st-set" }, el("span", { text: t("Open the browser when the FIS starts") }), browser),
    el("label", { class: "st-set" }, el("span", { text: t("Show my key bindings in SHIP") }), controlsBox),
    el("div", { class: "c-dim small", text: t("Reads the game's key bindings (Options\\Bindings) while on - read only, never written.") }),
    el("label", { class: "st-set" }, el("span", { text: t("Learn from the EDDiscovery archive") }), eddBox),
    el("div", { class: "c-dim small", text: t("Your older journals as EDDiscovery keeps them (EDDUser.sqlite): statistics, gain / loss and the learnt models then reach back years. Read only, only the journal lines - never the EDSM key stored beside them.") }),
    eddLine(),
    el("label", { class: "st-set" }, el("span", { text: t("Home network (tablet, second PC)") }), lan),
    el("div", { class: "c-dim small", text: t("Other devices need the address below with its token; the FIS then answers the home network too.") }),
    cmdrs.length > 1 ? el("label", { class: "st-set" }, el("span", { text: t("Main commander") }), main) : null,
    cmdrs.length > 1 ? el("div", { class: "c-dim small", text: t("Survey and statistics count for the main commander. Each commander's visits, scans and samples are kept apart; finds in rings and on planets are shared.") }) : null,
    el("button", { onclick: save, text: t("Save") }),
    msg ? el("div", { class: "c-green small", text: msg }) : null,
  ];
  const lanRows = [];
  if (data.lan && data.lan_urls && data.lan_urls.length) {
    lanRows.push(el("div", { class: "c-dim small", text: t("Type this on the tablet (same home network):") }));
    if (qrIndex >= data.lan_urls.length) qrIndex = 0;
    // QR code of the chosen address (with token) - drawn by the FIS itself,
    // only the game PC gets it; the tablet camera opens the address
    const qr = el("img", { class: "st-qr", alt: t("QR code of the address"), width: "180", height: "180",
      src: withToken("/api/settings/qr?i=" + qrIndex) });
    const list = el("div", { class: "st-urls" });
    data.lan_urls.forEach((u, i) => list.append(el("div", { class: "st-url" + (i === qrIndex ? " on" : "") }, el("code", { text: u }),
      el("button", { text: t("copy"), onclick: () => navigator.clipboard && navigator.clipboard.writeText(u) }),
      el("button", { text: "QR", title: t("Show this address as QR code"), onclick: () => { qrIndex = i; render(); } }))));
    lanRows.push(el("div", { class: "st-lan" }, el("figure", { class: "st-qrbox" }, qr,
      el("figcaption", { class: "c-dim small", text: t("Scan with the tablet camera") })), list));
    // E15: a new token locks out every device that has the old one
    lanRows.push(el("div", { class: "st-url" }, el("button", { text: t("New access token"), onclick: renewToken }),
      el("span", { class: "c-dim small", text: t("All devices then need the new address or QR code once.") })));
    if (data.running_lan === false) lanRows.push(el("div", { class: "c-amber small", text: t("Not active yet - restart the FIS.") }));
    if (data.firewall === "") lanRows.push(el("div", { class: "c-amber small", text: t("No firewall rule lets other devices in - fis_settings.bat can add one (Windows asks for permission).") }));
    else if (data.firewall) lanRows.push(el("div", { class: "c-green small", text: t("Firewall rule: {r}", { r: data.firewall }) }));
  }
  // 5.3 (user 06.12.): three pages instead of one long page - general,
  // devices (home network with QR, display links, app) and cockpit screens
  const pages = {
    general: [frame(t("SETTINGS"), t("only on this PC"), rows, { appear: false }),
      data.unsold ? frame(t("UNSOLD DATA"), t("your risk limits"), unsoldRows(), { appear: false }) : null],
    devices: [data.lan ? frame(t("HOME NETWORK"), "", lanRows.length ? lanRows : el("div", { class: "c-dim", text: t("Save to create the address.") }), { appear: false })
      : frame(t("HOME NETWORK"), t("off"), [el("div", { class: "c-dim small", text: t("Switch on \"Home network\" under GENERAL for a tablet or a second PC - then the address, its token and the QR code show here.") })], { appear: false }),
    frame(t("DISPLAY LINKS"), t("one view alone"), linkRows(), { appear: false }),
    frame(t("APP"), t("only on this PC"), appRows(), { appear: false })],
    cockpit: [frame(t("COCKPIT DISPLAYS"), t("add-on · off by default"), flowRows(), { appear: false }),
      frame(t("COCKPIT"), t("only on this PC"), cockpitRows((w) => linkUrl({ view: w.view, obs: false, kiosk: true, scale: w.scale })
        + (w.view === "display" ? "&" + presetQuery(w.preset) : ""), render), { appear: false })],
  };
  if (!pages[page]) page = "general";
  const tabs = el("div", { class: "kc-tabs st-pages" }, ...PAGES.map(([k, label]) => el("button", { class: page === k ? "on" : "",
    text: t(label), onclick: () => { page = k; localStorage.setItem("fis.set.page", k); render(); } })));
  root.append(el("div", { class: "st-grid scroll st-p-" + page }, tabs, ...pages[page],
    el("div", { class: "c-dim small st-ini", text: t("Stored in {f}.", { f: data.ini }) })));
}

// 5.0: what the EDDiscovery archive delivered
let eddTimer = null;
function eddLine() {
  const E = data.edd || {};
  if (!data.edd_archive) return null;
  if (E.state === "off") return el("div", { class: "c-amber small edd-line", text: t("EDDUser.sqlite not found - is EDDiscovery installed?") });
  if (E.state === "error") return el("div", { class: "c-amber small edd-line", text: t("Could not read the archive: {e}", { e: E.error || "?" }) });
  if (E.state !== "ready") {
    // still reading: ask again shortly and replace only this line (the form keeps what was typed)
    if (!eddTimer) eddTimer = setTimeout(async () => {
      eddTimer = null;
      try { data.edd = (await getJSON("/api/settings")).edd; } catch (e) { return; }
      const old = root && root.querySelector(".edd-line"), now = eddLine();
      if (old && now) old.replaceWith(now);
    }, 1500);
    return el("div", { class: "c-dim small edd-line", text: t("Reading the archive …") });
  }
  return el("div", { class: "c-green small edd-line", text: t("{n} older events added, since {d} ({s} s).",
    { n: fmt(E.added || 0, 0), d: E.first ? new Date(E.first).toLocaleDateString() : "–", s: fmt(E.seconds || 0, 1) }) });
}

// 4.11: the limits of UNSOLD DATA on the SHIP sheet - each commander's own
// taste for risk (the defaults are the developer's: 50 / 100 M Cr, 100 systems)
function unsoldRows() {
  const U = data.unsold, D = data.unsold_defaults || {};
  const num = (k) => el("input", { type: "number", min: "1", step: "1", class: "st-num", value: String(U[k]) });
  const f = { moderate_mcr: num("moderate_mcr"), high_mcr: num("high_mcr"), sell_mcr: num("sell_mcr"), sell_systems: num("sell_systems") };
  const save = async () => {
    const body = { unsold: {} };
    for (const k of Object.keys(f)) body.unsold[k] = f[k].value;
    try {
      data = await postJSON("/api/settings", body);
      unsoldMsg = t("Saved.");
    } catch (e) { unsoldMsg = t("Could not save: {e}", { e: e.message }); }
    render();
  };
  const reset = () => { for (const k of Object.keys(f)) if (D[k] !== undefined) f[k].value = String(D[k]); };
  return [
    el("div", { class: "c-dim small", text: t("When the SHIP sheet calls losing your unsold data a moderate or high risk, and when it advises to sell. Set them to your own taste for risk.") }),
    el("label", { class: "st-set" }, el("span", { text: t("Risk moderate from (M Cr)") }), f.moderate_mcr),
    el("label", { class: "st-set" }, el("span", { text: t("Risk high from (M Cr)") }), f.high_mcr),
    el("label", { class: "st-set" }, el("span", { text: t("Advise selling from (M Cr)") }), f.sell_mcr),
    el("label", { class: "st-set" }, el("span", { text: t("… or from this many systems") }), f.sell_systems),
    el("div", { class: "c-dim small", text: t("Systems you discovered first and species with the first-footfall bonus make the risk at least moderate, whatever their value. High is never below moderate.") }),
    el("div", { class: "st-url" }, el("button", { onclick: save, text: t("Save") }),
      el("button", { onclick: reset, title: t("50 / 100 M Cr, sell from 50 M Cr or 100 systems"), text: t("Defaults") })),
    unsoldMsg ? el("div", { class: "c-green small", text: unsoldMsg }) : null,
  ];
}

// FL (5.3.0): the task flow's add-on cockpit elements - the FIS tabs stay as
// they are. Overlay block and panel lines are switched in EDMC (shown here,
// read only); the cockpit displays (view `display`) here.
function flowRows() {
  const F = data.flow || {};
  const ext = el("input", { type: "checkbox", checked: data.display_auto_external ? true : null });
  const onOff = (v) => el("span", { class: v ? "c-green" : "c-dim", text: v ? t("on") : t("off") });
  const box = el("input", { type: "checkbox", checked: data.displays ? true : null });
  const save = async () => {
    try { data = await postJSON("/api/settings", { displays: box.checked, display_auto_external: ext.checked }); flowMsg = t("Saved."); }
    catch (e) { flowMsg = t("Could not save: {e}", { e: e.message }); }
    render();
  };
  return [
    el("div", { class: "c-dim small", text: t("The task flow of each system as add-on elements: FSS, DSS, bodies, panel sweep, next jump. The FIS tabs stay as they are.") }),
    // 5.6.0 (G5): what the steps and marks mean
    helpText(t("FSS: honk, then the Full Spectrum Scanner until every body is found. DSS: map the planets your profile counts. Bodies: the stops of the in-system route. Panel: look through the NAV panel - in a sphere with candidates in range, or while WAYFINDER is on. Jump: fuel, scoop star, carrier and tritium checked; an open check never holds the jump. ✓ done · ▸ next · ○ open · ◔ partly · — does not apply. It fills itself from the game; only at Panel you press Panel checked."), guideLink("tasks")),
    el("div", { class: "st-set" }, el("span", { text: t("TASKS block in the overlay") }), onOff(F.overlay)),
    el("div", { class: "st-set" }, el("span", { text: t("Tasks / Next lines in the EDMC panel") }), onOff(F.panel)),
    el("div", { class: "st-set" }, el("span", { text: t("What counts") }), el("span", { text: t(PROFILE_NAMES[F.profile] || "full") })),
    el("div", { class: "st-set" }, el("span", { text: t("Unsold data amber above") }), el("span", { text: t("{n} M Cr", { n: F.risk_mcr || 50 }) })),
    el("div", { class: "st-set" }, el("span", { text: t("A step hardly pays below") }), el("span", { text: t("{n} k Cr", { n: F.low_kcr || 50 }) })),
    el("div", { class: "c-dim small", text: F.readable === false ? t("EDMC's settings could not be read - the plugin's defaults are shown.")
      : t("Switched in EDMC: Settings › SHBOXSEARCH › Overlay › Task flow.") }),
    el("label", { class: "st-set" }, el("span", { text: t("Cockpit displays (tablet, own screen)") }), box),
    el("div", { class: "c-dim small", text: t("Pages for dedicated displays: tasks, next jump, fuel and more - with priority pages. Nothing opens by itself.") }),
    data.displays ? el("label", { class: "st-set" }, el("span", { text: t("Situation pages on devices over the home network") }), ext) : null,
    data.displays ? el("div", { class: "c-dim small", text: t("Warnings always come up") }) : null,
    el("button", { onclick: save, text: t("Save") }),
    flowMsg ? el("div", { class: "c-green small", text: flowMsg }) : null,
    // E7: the one profile hint, here too (the profile never changes by itself)
    data.displays && data.flow_hint ? hintBox(data.flow_hint, async (cls) => {
      try { data = await postJSON("/api/settings", { hint_off: cls }); flowMsg = t("Saved."); }
      catch (e) { flowMsg = t("Could not save: {e}", { e: e.message }); }
      render();
    }) : null,
    data.displays ? el("div", { class: "st-set" }, el("span", { text: t("Display links") })) : null,
    data.displays && !lanOn() ? el("div", { class: "c-dim small", text: t("For a tablet: switch on the home network in SETTINGS - the links then carry its address and a QR code.") }) : null,
    ...(data.displays ? DISPLAY_PRESETS.map((p, i) => displayLinkRow(p, i)) : []),
  ];
}

function lanOn() { return !!(data.lan && data.lan_urls && data.lan_urls.length); }

// One cockpit display link. With the home network on, the shown link and its
// QR code are the home-network address (with token) - the tablet's way in;
// "open" stays the address of this PC.
function displayLinkRow([, , label], i) {
  const q = presetQuery(i);
  const local = linkUrl({ view: "display", obs: false, kiosk: true, scale: "1" }) + "&" + q;
  const lan = lanOn();
  const shown = lan ? data.lan_urls[Math.min(qrIndex, data.lan_urls.length - 1)] + "&solo=display&kiosk=1&" + q : local;
  const row = el("div", { class: "st-url st-dlink" }, el("span", { class: "small", text: t(label) }), el("code", { text: shown }),
    el("button", { text: t("copy"), onclick: () => navigator.clipboard && navigator.clipboard.writeText(shown) }),
    lan ? el("button", { text: "QR", title: t("Show this address as QR code"), onclick: () => { dispQr = dispQr === i ? -1 : i; render(); } }) : null,
    el("button", { text: t("open"), onclick: () => window.open(local, "fis-display", "popup,width=1024,height=600") }));
  if (!lan || dispQr !== i) return row;
  const qr = el("img", { class: "st-qr", alt: t("QR code of the address"), width: "180", height: "180",
    src: withToken("/api/settings/qr?i=" + Math.min(qrIndex, data.lan_urls.length - 1) + "&q=" + encodeURIComponent("solo=display&kiosk=1&" + q)) });
  return el("div", {}, row, el("figure", { class: "st-qrbox" }, qr,
    el("figcaption", { class: "c-dim small", text: t("Scan with the tablet camera") })));
}

const PROFILE_NAMES = { full: N_("full: valuable, terraformable, bio"), bio: N_("bio hunting"),
  mapping: N_("mapping: every planet"), quick: N_("quick: the honk only"), custom: N_("custom") };

// M12: install the FIS as an app - own window and taskbar icon, nothing cached
function appRows() {
  const standalone = window.matchMedia && window.matchMedia("(display-mode: standalone)").matches;
  if (standalone) return [el("div", { class: "c-green small", text: t("Running as an app.") })];
  const rows = [el("div", { class: "c-dim small", text: t("Own window and taskbar icon; the FIS service must be running, as for the browser.") })];
  if (window.fisInstall) {
    rows.push(el("button", { text: t("install as app"), onclick: async () => {
      const p = window.fisInstall; window.fisInstall = null;
      try { await p.prompt(); } catch (e) { /* refused or gone */ }
      render();
    } }));
  } else {
    rows.push(el("div", { class: "c-dim small", text: t("If no button shows: the browser menu offers \"Install SHBOX FIS\" (Chrome, Edge).") }));
  }
  return rows;
}

// The address of one view with a display profile - made here so nobody has
// to type URL parameters. With the home network on, the game PC needs the
// token too (taken from the first home-network address).
function linkUrl(p = link) {
  const q = new URLSearchParams({ solo: p.view });
  if (p.obs) q.set("obs", "1");
  else if (p.kiosk) q.set("kiosk", "1");
  if (p.scale !== "1") q.set("scale", p.scale);
  if (data.lan && data.lan_urls && data.lan_urls.length) {
    const tok = new URL(data.lan_urls[0]).searchParams.get("token");
    if (tok) q.set("token", tok);
  }
  return "http://127.0.0.1:" + data.port + "/?" + q.toString();
}

function linkRows() {
  const view = el("select", { class: "lay-pick", onchange: (e) => { link.view = e.target.value; render(); } },
    ...LINK_VIEWS.map(([v, l]) => el("option", { value: v, text: t(l), selected: v === link.view ? true : null })));
  const obs = el("input", { type: "checkbox", checked: link.obs ? true : null, onchange: (e) => { link.obs = e.target.checked; render(); } });
  const kiosk = el("input", { type: "checkbox", checked: link.kiosk || link.obs ? true : null, disabled: link.obs ? true : null,
    onchange: (e) => { link.kiosk = e.target.checked; render(); } });
  const scale = el("select", { class: "lay-pick", onchange: (e) => { link.scale = e.target.value; render(); } },
    ...["0.75", "1", "1.25", "1.5", "2"].map(v => el("option", { value: v, text: Math.round(Number(v) * 100) + " %", selected: v === link.scale ? true : null })));
  const u = linkUrl();
  return [
    el("label", { class: "st-set" }, el("span", { text: t("View") }), view),
    el("label", { class: "st-set" }, el("span", { text: t("OBS browser source (transparent, no scanlines)") }), obs),
    el("label", { class: "st-set" }, el("span", { text: t("Without the window control (wall screen)") }), kiosk),
    el("label", { class: "st-set" }, el("span", { text: t("Size") }), scale),
    el("div", { class: "st-url" }, el("code", { text: u }),
      el("button", { text: t("copy"), onclick: () => navigator.clipboard && navigator.clipboard.writeText(u) }),
      el("button", { text: t("open link"), onclick: () => window.open(u, "_blank") })),
    el("div", { class: "c-dim small", text: link.obs
      ? t("In OBS: Sources → + → Browser, paste the address, set width and height (e.g. 800 × 600). Contains the token when the home network is on - do not show it on stream.")
      : t("Open it in a second window, on a second screen or bookmark it.") }),
  ];
}

