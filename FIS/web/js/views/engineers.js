// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// ENGINEERS (5.4, experimental): what is left on the ship you fly, what the
// Remote Workshop does with a pinned blueprint, and the trip to the workshops
// that must be visited in person (experimental effects, a new pin). Only from
// your own journals (fis/engineers.py) - an engineer whose workshop you never
// docked at has no position and is not routed. Nothing is sent anywhere.

import { getJSON } from "../api.js";
import { archivePending, archiveRetry, el, frame, fmt, chip, copyText, journalsWait, withPopout } from "../ui.js";
import { t, N_ } from "../i18n.js";

let root = null, data = null, busy = false;

const STATE = {
  done: [N_("done"), "mapped"],
  remote: [N_("Remote Workshop up to G5"), "mapped"],
  visit: [N_("visit: blueprint not pinned"), "warn"],
  experimental: [N_("experimental only at the workshop"), "warn"],
  unknown: [N_("no engineer known for it"), "off"],
};
const PROGRESS = { Unlocked: N_("unlocked"), Invited: N_("invited"), Known: N_("known") };

export function mount(r) { root = r; root.classList.add("stat-view"); }

export async function update(ctx, reason) {
  if (!root || busy) return;
  if (reason !== "show" && reason !== "data" && data) return;
  busy = true;
  try { data = await getJSON(targetTrip() ? "/api/engineers?target=1" : "/api/engineers"); } catch (e) { data = null; }
  busy = false;
  render();
}

const bp = (s) => String(s || "").replace(/_/g, " ");

function names(ids) {
  const by = Object.fromEntries(((data && data.engineers) || []).map((e) => [e.id, e.name]));
  return ids.map((i) => by[i] || "#" + i).join(", ");
}

function shipFrame() {
  const ship = data && data.ship;
  if (!ship) return frame(t("THIS SHIP"), "", el("div", { class: "empty", text: t("No ship fitting in the journal yet.") }));
  const rows = ship.modules.map((m) => {
    const [label, cls] = STATE[m.state] || STATE.unknown;
    return el("div", { class: "eng-row" },
      el("div", { class: "eng-mod" }, el("b", { text: m.name }), el("span", { class: "c-dim small", text: " · " + bp(m.blueprint) + " G" + m.grade + (m.experimental ? " · " + m.experimental : "") })),
      el("div", { class: "eng-state" }, chip(t(label), cls),
        m.engineers.length ? el("span", { class: "c-dim small", text: " " + names(m.engineers) }) : null));
  });
  return frame(t("THIS SHIP"), ship.name || ship.type || "", rows.length ? rows
    : el("div", { class: "empty", text: t("No engineered module on this ship.") }));
}

/** The rows of a trip's legs (VISITS and, for a target build, TARGET BUILD VISITS). */
function legRows(trip) {
  return trip.legs.map((l, i) => el("div", { class: "eng-row" },
    el("div", { class: "eng-mod" }, el("b", { text: (i + 1) + ". " + l.name }),
      el("span", { class: "c-dim small", text: " · " + l.station + " · " + l.work.join(", ") })),
    el("div", { class: "eng-state" },
      el("button", { text: l.system, title: t("copy the system name"),
        onclick: (e) => copyText(l.system, e.currentTarget) }),
      el("span", { class: "c-dim small", text: " " + fmt(l.leg, 0) + " ly · Σ " + fmt(l.total, 0) + " ly" }))));
}

function tripFrame() {
  const trip = (data && data.trip) || { legs: [], open: [] };
  const body = [];
  if (!trip.legs.length && !trip.open.length) body.push(el("div", { class: "empty", text: t("No visit needed - the rest goes over the Remote Workshop.") }));
  body.push(...legRows(trip));
  if (trip.open.length) body.push(el("div", { class: "c-amber small",
    text: t("No workshop position known for: {s}. Dock there once and the FIS knows it.", { s: trip.open.join(", ") }) }));
  if (trip.legs.length) body.push(el("div", { class: "c-dim small",
    text: (trip.exact ? t("Shortest trip") : t("Best trip found, not proven shortest"))
      + " · " + t("from {s}, one stop fewer is worth {n} ly", { s: data.start || "?", n: fmt(data.stop_ly, 0) }) }));
  return frame(t("VISITS"), trip.legs.length ? fmt(trip.ly, 0) + " ly" : "", body);
}

// 5.4 TARGET BUILD: "plan the trip" on the EQUIPMENT page sets the flag; the trip for the open steps
// of the target build that need a visit in person (the same legs as VISITS)
function targetTrip() { try { return sessionStorage.getItem("fis.eng.target") === "1"; } catch (e) { return false; } }

function targetFrame() {
  const trip = (data && data.target_trip) || { legs: [], open: [] };
  const body = [];
  if (!trip.legs.length && !trip.open.length) body.push(el("div", { class: "empty", text: t("No visit needed - the rest goes over the Remote Workshop.") }));
  body.push(...legRows(trip));
  if (trip.open.length) body.push(el("div", { class: "c-amber small",
    text: t("No workshop position known for: {s}. Dock there once and the FIS knows it.", { s: trip.open.join(", ") }) }));
  return frame(t("TARGET BUILD VISITS"), trip.legs.length ? fmt(trip.ly, 0) + " ly" : "", body);
}

// 14.12.2026 (user: "not really readable"): one card per engineer - status, workshop, pin, every
// blueprint they did for you with a grade bar and the rolls, the experimental effects, the last craft.
// Unlocked first, the one who worked for you last on top; engineers only known or invited, with
// nothing done, share one line at the end.
const SPLIT = { "Light Weight": "Lightweight" };
/** "FSD_LongRange" -> "FSD Long Range", "Misc_LightWeight" -> "Misc Lightweight". */
function bpName(s) {
  let out = String(s || "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
  for (const [a, b] of Object.entries(SPLIT)) out = out.replace(a, b);
  return out;
}

function gradeBar(g) {
  return el("span", { class: "pip-bar eng-grade", title: "G" + g },
    ...[1, 2, 3, 4, 5].map((i) => el("i", { class: i <= g ? "on" : "" })));
}

function card(e) {
  const unlocked = e.progress === "Unlocked";
  const pin = e.pinned && e.pinned.blueprint;
  const done = (e.done || []).map((d) => el("div", { class: "eng-bp" + (d.blueprint === pin ? " is-pin" : "") },
    el("span", { class: "eng-bp-name", text: bpName(d.blueprint), title: d.blueprint }),
    gradeBar(d.grade),
    el("span", { class: "eng-bp-g", text: "G" + d.grade }),
    el("span", { class: "eng-bp-n c-dim", text: d.rolls ? d.rolls + "×" : "–",
      title: d.rolls ? t("rolled {n} times", { n: d.rolls }) : t("seen only on a fitted module") })));
  const fx = (e.effects || []).length ? el("div", { class: "eng-fx" },
    el("span", { class: "c-dim small", text: t("experimental") + ":" }), ...e.effects.map((x) => chip(x, "ff"))) : null;
  return el("div", { class: "eng-card" + (unlocked ? "" : " is-off") },
    el("div", { class: "eng-card-head" },
      el("b", { text: e.name }),
      chip(t(PROGRESS[e.progress] || "-") + (e.rank ? " · " + t("rank {n}", { n: e.rank }) : ""), unlocked ? "mapped" : "off")),
    el("div", { class: "c-dim small", text: e.base ? e.base.system + " · " + e.base.station : t("workshop not seen") }),
    pin ? el("div", { class: "small" }, chip(t("pinned"), "val"), " " + bpName(pin)) : null,
    done.length ? el("div", { class: "eng-bps" }, ...done)
      : el("div", { class: "c-dim small", text: t("nothing done for you yet") }),
    fx,
    e.last ? el("div", { class: "c-dim small eng-last", text: t("last craft {d}", { d: new Date(e.last).toLocaleDateString() }) }) : null);
}

function engineersFrame() {
  const list = ((data && data.engineers) || []).slice();
  const busy = (e) => e.progress === "Unlocked" || (e.done || []).length || e.pinned;
  const cards = list.filter(busy).sort((a, b) => (a.progress !== "Unlocked") - (b.progress !== "Unlocked")
    || String(b.last || "").localeCompare(String(a.last || "")) || String(a.name).localeCompare(String(b.name)));
  const rest = list.filter((e) => !busy(e));
  const body = cards.length ? [el("div", { class: "eng-cards" }, ...cards.map(card))]
    : [el("div", { class: "empty", text: t("No engineer in the journal yet.") })];
  if (rest.length) body.push(el("div", { class: "c-dim small eng-rest", text: t("Not unlocked yet: {s}", {
    s: rest.map((e) => e.name + " (" + t(PROGRESS[e.progress] || "-") + ")").join(", ") }) }));
  return frame(t("ENGINEERS"), t("{n} unlocked", { n: list.filter((e) => e.progress === "Unlocked").length }), body);
}

function howFrame() {
  return frame(t("HOW IT WORKS"), t("experimental"), [
    el("div", { class: "small", text: t("One blueprint per engineer can be pinned at the workshop; its grades are then crafted at any station with a Remote Workshop. Experimental effects, a new pin and rank need the workshop itself.") }),
    el("div", { class: "c-dim small", text: t("Only your own journals: an engineer shows what they did for you, the pin is the blueprint crafted away from the workshop, the workshop is where an experimental effect was applied or the engineer was unlocked.") }),
  ]);
}

function render() {
  if (!root) return;
  if (archivePending(data)) {       // F2: the journals are still read
    root.replaceChildren(journalsWait(t("ENGINEERS")));
    archiveRetry("engineers", () => { if (root && root.isConnected) update(null, "data"); });
    return;
  }
  root.replaceChildren(el("div", { class: "stat-wrap solo" }, el("div", { class: "eng-page scroll" },
    el("div", { class: "eng-top" }, withPopout(shipFrame(), "engineers"),
      el("div", { class: "eng-col" }, targetTrip() ? targetFrame() : null, tripFrame())),
    engineersFrame(), howFrame())));
}
