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
// flightplan (the sphere), debrief (the last systems and the session).
// Large type, the page fills the screen; no blinking.

import { getJSON, postJSON } from "../api.js";
import { el, fmt, classDe } from "../ui.js";
import { t, N_ } from "../i18n.js";

let root = null, data = null, busy = false;

// every text of the task model (systasks.MSG) - marked here so each has its
// German entry (tests/test_flow.py checks the list against the plugin)
export const TEMPLATES = [
  N_("FSS"), N_("DSS"), N_("Panel"), N_("Bodies"), N_("Jump"), N_("Hotspot"), N_("Prospector"), N_("Cargo"),
  N_("Carrier"), N_("Honk: discovery scan"), N_("Finish the FSS: {n} bodies open"), N_("Finish the FSS"),
  N_("DSS: map {body} · {why} · {ls} LS"),
  N_("Panel sweep: select each system in the NAV panel, then PANEL CHECKED (GALAXY)"),
  N_("Fly to {body}: {work} · {ls} LS"), N_("System done – jump: {name} · {ly} ly"),
  N_("System done – pick the next target"), N_("Fly to the hotspot: {name}"), N_("Pick a ring hotspot"),
  N_("Prospect the rocks"), N_("Fill the hold: {n} t free"), N_("Bring the tritium to the carrier"),
  N_("Hold full – back to the carrier or a market"), N_("Free flight – no task here"),
  N_("Free flight – no task here · today: {n} systems, {ly} ly"), N_("terraformable"), N_("valuable"),
  N_("bio {n}"), N_("undiscovered"), N_("planet"), N_("{n} selected"), N_("{n} cand."),
  // E2: before the jump
  N_("Fuel for {n} jumps"), N_("Fuel for the jump"), N_("Fuel for {have} of {n} jumps"), N_("The target star is scoopable"),
  N_("A scoop star on the next {n} jumps"), N_("No scoop star known on the next {n} jumps"),
  N_("Carrier {ly} ly after the jump – in fuel reach"),
  N_("Carrier {ly} ly after the jump – beyond the fuel reach of {r} ly"),
  N_("Tritium for the jump plan: {have} of {need} t"), N_("Tritium short for the jump plan: {have} of {need} t"),
  // E5: unsold data at stake
  N_("{cr} unsold · {ly} ly from the carrier"), N_("{cr} unsold"),
  // E1: the emergency lists
  N_("FUEL LOW"), N_("HEAT"), N_("HULL DAMAGED"), N_("FSD DAMAGED"), N_("SHIP LOST"),
  N_("{n} full-range jumps left"), N_("Less fuel than one full jump"), N_("Scoop star: {name} · {ly} ly"),
  N_("Scoop at a KGBFOAM star"), N_("Heat damage taken"), N_("The ship is overheating"),
  N_("More distance to the star cools the ship"), N_("Scooping: throttle back or stop"), N_("Hull {pct} %"),
  N_("AFMU on board: it repairs modules, not the hull"), N_("No AFMU on board"), N_("Own carrier {ly} ly away"),
  N_("A station or carrier repairs the hull"), N_("The jet cone damaged the FSD"),
  N_("Check the FSD in the modules panel"), N_("Synthesis FSD injection: FIS › VEHICLE"),
  N_("Unsold data lost: {cr} cr"), N_("LOSSES in the FIS lists what was lost"),
];

const PAGE_TITLE = { tasks: N_("TASKS"), jump: N_("NEXT JUMP"), fuel: N_("FUEL & SAFETY"), flightplan: N_("FLIGHT PLAN"),
  debrief: N_("DEBRIEF") };
const MODE = { sphere: N_("sphere"), free: N_("free exploration"), mining: N_("mining"), bubble: N_("bubble") };
const MARK = { done: "✓", active: "▸", open: "○", na: "—" };
const PROFILE = { full: N_("profile full"), bio: N_("profile bio"), mapping: N_("profile mapping"),
  quick: N_("profile quick"), custom: N_("profile custom") };
const SOURCE = { target: N_("selected"), sphere: N_("sphere"), route: N_("plotted route") };

/** A text of the task model in the display language: template + arguments. */
export function tm(m) {
  if (!m) return "";
  if (m.raw) return m.t;
  const a = {};
  for (const [k, v] of Object.entries(m.a || {})) a[k] = typeof v === "string" ? t(v) : v;
  return t(m.t, a);
}

/** The pages this display shows: pages=a,b,c - or the older card=x. */
export const PAGE_IDS = Object.keys(PAGE_TITLE);

export function pagesFromUrl(search = location.search) {
  const q = new URLSearchParams(search);
  const raw = q.get("pages") || q.get("card") || "tasks,jump,fuel";
  const ids = raw.split(",").map((s) => s.trim()).filter((s) => PAGE_TITLE[s]);
  return ids.length ? ids : ["tasks"];
}

export function mount(r) {
  root = r;
  root.classList.add("disp-view");
  const size = (new URLSearchParams(location.search).get("size") || "M").toUpperCase();
  root.classList.add("disp-" + (["S", "M", "L"].includes(size) ? size : "M"));
}

export async function update(ctx, reason) {
  if (!root || busy) return;
  busy = true;
  try { data = await getJSON("/api/display"); } catch (e) { data = { error: e.message }; }
  finally { busy = false; }
  render();
}

function note(head, text) {
  root.replaceChildren(el("div", { class: "disp-note" }, el("h2", { text: head }), el("p", { class: "c-dim", text })));
}

function render() {
  if (!data || data.error) return note(t("COCKPIT DISPLAYS"), t("No connection to the FIS service."));
  if (!data.available) return note(t("COCKPIT DISPLAYS"), t("The plugin is older than 5.3 - update SHBOXSEARCH."));
  if (!data.enabled) return note(t("COCKPIT DISPLAYS"), t("Off. Switch them on on the game PC: FIS › SETTINGS › COCKPIT DISPLAYS."));
  const ids = pagesFromUrl();
  const pages = Object.fromEntries((data.pages || []).map((p) => [p.id, p]));
  const id = ids[0];
  root.replaceChildren(el("div", { class: "disp-page" }, legend(id, ids), body(id, pages[id])));
}

function legend(id, ids) {
  return el("div", { class: "disp-legend" }, el("span", { class: "disp-title", text: t(PAGE_TITLE[id]) }),
    el("span", { class: "disp-dots", text: ids.map((x) => (x === id ? "●" : "○")).join(" ") }),
    el("span", { class: "disp-sys c-dim", text: data.system || "" }));
}

function body(id, page) {
  if (!page) return el("div", { class: "disp-empty c-dim", text: t("No data yet.") });
  if (id === "tasks") return tasksPage(page.tasks || {});
  if (id === "jump") return jumpPage(page.jump || {});
  if (id === "fuel") return fuelPage(page.fuel || {});
  if (id === "flightplan") return planPage(page.plan);
  if (id === "debrief") return debriefPage(page.debrief || {});
  return el("div");
}

// E1: an open emergency list stands in front of the normal one, which folds
// (smaller) and stays; danger red, warn amber - the only place a task is red
function nnBlock(nn) {
  return el("div", { class: "disp-nn disp-nn-" + (nn.level === "danger" ? "danger" : "warn") },
    el("div", { class: "disp-nn-title", text: "⚠ " + tm(nn.title) }),
    (nn.items || []).map((it) => el("div", { class: "disp-nn-item", text: "· " + tm(it) })));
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
    el("div", { class: "disp-big", text: p.done + " / " + p.total }),
    el("div", { class: "c-dim", text: t("systems of the sphere visited") }),
    el("div", { class: "bar disp-bar" }, el("i", { style: { width: Math.min(100, p.pct || 0).toFixed(1) + "%" } })),
    el("div", { class: "disp-kv" },
      el("span", { class: "disp-big", text: eta(p.hours) }),
      el("span", { class: "c-dim", text: p.hours === null || p.hours === undefined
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
    s.state === "active" && s.detail ? el("div", { class: "disp-det", text: tm(s.detail) }) : null,
    s.key === "jump" ? checkList(s.checks) : null));
  const next = r.next && r.next.text ? el("div", { class: "disp-next" }, el("span", { class: "disp-mark", text: "▸" }), tm(r.next.text)) : null;
  const nn = r.nn || [];
  const chips = (r.chips || []).map((c) => el("span", { class: "disp-chip disp-chip-" + c.key + (c.warn ? " disp-chip-warn" : ""), text: tm(c.text) }));
  return el("div", { class: "disp-tasks" + (nn.length ? " disp-folded" : "") },
    nn.map(nnBlock), planHead(r.plan),
    el("div", { class: "disp-head c-dim", text: [t(MODE[r.mode] || r.mode || ""), r.profile ? (PROFILE[r.profile] ? t(PROFILE[r.profile]) : t("profile {p}", { p: r.profile })) : ""].filter(Boolean).join(" · ") }),
    rows.length ? el("div", { class: "disp-list" }, rows) : null,
    chips.length ? el("div", { class: "disp-chips" }, chips) : null, nn.length ? null : next);
}

function jumpPage(j) {
  if (!j.name) return el("div", { class: "disp-empty c-dim", text: t("No target selected and no route plotted.") });
  return el("div", { class: "disp-jump" },
    el("div", { class: "disp-big", text: j.name }),
    el("div", { class: "disp-kv" },
      el("span", { text: j.ly !== null && j.ly !== undefined ? fmt(j.ly, 1) + " ly" : "– ly" }),
      el("span", { text: j.star_class ? t("star {c}", { c: j.star_class }) : t("star unknown") }),
      el("span", { class: j.scoop ? "c-green" : "c-amber", text: j.star_class ? (j.scoop ? t("scoopable") : t("not scoopable")) : "" }),
      el("span", { class: "c-dim", text: SOURCE[j.source] ? t(SOURCE[j.source]) : "" }),
      j.remaining ? el("span", { class: "c-dim", text: j.remaining === 1 ? t("1 jump on the route") : t("{n} jumps on the route", { n: j.remaining }) }) : null),
    checkList(j.checks));
}

function fuelPage(f) {
  const pct = f.pct ?? null;
  const cls = f.state === "critical" ? "alert" : f.state === "low" ? "warn" : "";
  return el("div", { class: "disp-fuel" },
    el("div", { class: "bar disp-bar " + cls }, el("i", { style: { width: pct !== null ? Math.min(100, pct).toFixed(1) + "%" : "0" } })),
    el("div", { class: "disp-kv" },
      el("span", { class: "disp-big", text: f.main !== null && f.main !== undefined ? fmt(f.main, 1) + " t" : "– t" }),
      el("span", { class: "c-dim", text: f.capacity ? t("of {c} t", { c: fmt(f.capacity, 0) }) : "" }),
      el("span", { text: f.jumps_left === null || f.jumps_left === undefined ? "" : f.jumps_left === 1 ? t("1 full jump") : t("{n} full jumps", { n: f.jumps_left }) }),
      el("span", { class: "c-dim", text: f.range_ly ? t("range {r} ly", { r: fmt(f.range_ly, 1) }) : "" })),
    f.state ? el("div", { class: f.state === "critical" ? "c-red" : "c-amber",
      text: (f.state === "critical" ? t("FUEL CRITICAL - scoop now") : t("Fuel low - find a KGBFOAM star")) }) : null);
}

// E6: each system folded into one log line, newest first; the session above
export function sysLine(r) {
  const parts = [r.fss ? "FSS ✓" : "FSS –"];
  if (r.dss && r.dss[1]) parts.push("DSS " + r.dss[0] + "/" + r.dss[1] + (r.skipped ? " " + t("({n} skipped)", { n: r.skipped }) : ""));
  if (r.bio) parts.push(t("Bio {n}", { n: r.bio }));
  if (r.minutes !== null && r.minutes !== undefined) parts.push(t("{m} min", { m: fmt(r.minutes, 0) }));
  if (r.first) parts.push(t("{n} first", { n: r.first }));
  if (r.value) parts.push(crText(r.value));
  return parts.join(" · ");
}

function sessionLine(s) {
  const parts = [s.systems === 1 ? t("1 system") : t("{n} systems", { n: s.systems }), fmt(s.ly || 0, 1) + " ly"];
  if (s.minutes !== null && s.minutes !== undefined) parts.push(t("{m} min", { m: s.minutes }));
  if (s.value) parts.push(crText(s.value));
  if (s.first) parts.push(t("{n} first", { n: s.first }));
  if (s.skipped) parts.push(t("{n} maps skipped", { n: s.skipped }));
  parts.push(s.dangers ? t("{n} emergencies", { n: s.dangers }) : t("no emergencies"));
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

function debriefPage(d) {
  const s = d.session;
  const rows = (d.systems || []).map((r) => el("div", { class: "disp-deb" + (r.open ? " st-active" : "") },
    el("span", { class: "disp-deb-name", text: (r.open ? "▸ " : "") + (r.name || "?") }),
    el("span", { class: "disp-deb-line c-dim", text: sysLine(r) })));
  if (!s && !rows.length) return el("div", { class: "disp-empty c-dim", text: t("No jumps in the journals yet.") });
  return el("div", { class: "disp-debrief" },
    s ? el("div", { class: "disp-deb-sess" }, el("span", { class: "disp-plan-k", text: s.closed ? t("LAST SESSION") : t("THIS SESSION") }),
      el("span", { text: sessionLine(s) })) : null,
    el("div", { class: "disp-list" }, rows),
    hintBox((d.hints || [])[0], hintOff));
}
