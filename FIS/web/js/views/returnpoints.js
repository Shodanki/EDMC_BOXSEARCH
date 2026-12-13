// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// RETURN POINTS (5.3) - places to come back to after a trip elsewhere:
// the paused sphere (the plugin keeps it; Pause / Resume / Stop are in the
// EDMC panel, shown here only) and systems remembered by hand
// (FIS/return_points.json). Each entry: name, distance to you and to the
// carrier, when, a short note; copy the name, the carrier's jump plan to it
// (CARRIER > JUMP PLAN, only with a carrier), remove. Nothing goes to the
// game: the jump plan stays a plan, the commander enters every jump.

import { getJSON, postJSON } from "../api.js";
import { archiveLoading, el, frame, fmt, copyText, journalsLine } from "../ui.js";
import { t } from "../i18n.js";
import { handOver } from "./jumpplan.js";

let rp = null;               // the last answer of /api/returnpoints

/** Load the list (GALAXY calls this with its own data). */
export async function loadReturnPoints() {
  try { rp = await getJSON("/api/returnpoints"); } catch (e) { rp = null; }
  return rp;
}

function when(ts) { return ts ? new Date(ts * 1000).toLocaleString() : ""; }

function distText(p) {
  const bits = [];
  if (p.dist_you !== null && p.dist_you !== undefined) bits.push(t("{d} ly from you", { d: fmt(p.dist_you, 1) }));
  if (p.dist_carrier !== null && p.dist_carrier !== undefined) bits.push(t("{d} ly from the carrier", { d: fmt(p.dist_carrier, 1) }));
  return bits.length ? bits.join(" · ") : t("position unknown");
}

/** "Remember as return point" for one system - anywhere a system is shown. */
export function rememberButton(name, id64, after) {
  const b = el("button", { class: "rp-remember", text: "⚑ " + t("Remember as return point"),
    title: t("{n}: keep it in GALAXY › RETURN POINTS", { n: name }) });
  b.onclick = async () => {
    b.disabled = true;
    try {
      rp = await postJSON("/api/returnpoints", { action: "add", name, id64: id64 || null });
      b.textContent = "✓ " + t("Return point");
      if (after) after();
    } catch (e) {
      b.textContent = t("not sent: {e}", { e: e.message || e });
      b.disabled = false;
    }
  };
  return b;
}

/** The return hint while a sphere is paused (BRIEFING, GALAXY); null otherwise. */
export function pausedHint(sp) {
  if (!sp) return null;
  if (sp.returned_at) return el("div", { class: "c-green rp-hint",
    text: t("Paused sphere {l} reached – continue exploring? Resume in the EDMC panel.", { l: sp.label || "?" }) });
  return el("div", { class: "c-amber rp-hint", text: t("Sphere {l} paused – Resume in the EDMC panel continues it there.", { l: sp.label || "?" }) });
}

function planButton(name, id64, ctx) {
  return el("button", { text: t("Carrier jump plan to here"), title: t("plan your carrier's jumps to {n} - CARRIER > JUMP PLAN; you enter every jump yourself", { n: name }),
    onclick: () => { handOver({ id64: id64 || null, name }); ctx.show("carrier"); } });
}

function copyButton(name) {
  const b = el("button", { text: "⧉ " + t("copy name"), title: t("copy the name for the galaxy map's search") });
  b.onclick = () => copyText(name, b);
  return b;
}

function pausedRow(sp, ctx, opts) {
  const btns = [copyButton(sp.label || "")];
  if (rp.carrier && sp.label) btns.push(planButton(sp.label, null, ctx));
  if (opts.onShow && sp.center) btns.push(el("button", { text: t("show on map"),
    onclick: () => opts.onShow({ name: sp.label, x: sp.center[0], y: sp.center[1], z: sp.center[2] }) }));
  return el("div", { class: "rp-row rp-paused" },
    el("div", {}, el("span", { class: "c-cyan", text: "⏸ " + (sp.label || "?") }),
      el("span", { class: "c-dim", text: " · r " + fmt(sp.radius, 0) + " ly · " + t("paused {w}", { w: when(sp.paused_at) }) })),
    pausedHint(sp),
    el("div", { class: "c-dim small", text: (sp.inside ? t("you are inside the sphere") + " · " : "")
      + t("centre: {d}", { d: distText(sp) }) }),
    el("div", { class: "row-btns" }, ...btns));
}

function pointRow(p, ctx, redraw) {
  const msg = el("span", { class: "c-dim small" });
  const note = el("input", { type: "text", class: "lay-pick rp-note", maxlength: "120", value: p.note || "",
    placeholder: t("note (optional)"), "aria-label": t("note (optional)") });
  note.onchange = async () => {
    try { rp = await postJSON("/api/returnpoints", { action: "add", name: p.name, id64: p.id64 || null, note: note.value }); msg.textContent = " ✓"; }
    catch (e) { msg.textContent = " " + t("not sent: {e}", { e: e.message || e }); }
  };
  const rm = el("button", { text: t("Remove") });
  rm.onclick = async () => {
    rm.disabled = true;
    try { rp = await postJSON("/api/returnpoints", { action: "remove", name: p.name, id64: p.id64 || null }); redraw(); }
    catch (e) { msg.textContent = " " + t("not sent: {e}", { e: e.message || e }); rm.disabled = false; }
  };
  const btns = [copyButton(p.name)];
  if (rp.carrier) btns.push(planButton(p.name, p.id64, ctx));
  btns.push(rm);
  return el("div", { class: "rp-row" },
    el("div", {}, el("span", { class: "c-cyan", text: "⚑ " + p.name }), el("span", { class: "c-dim", text: " · " + when(p.added) })),
    el("div", { class: "c-dim small", text: distText(p) }),
    el("div", { class: "rp-note-row" }, note, msg),
    el("div", { class: "row-btns" }, ...btns));
}

/**
 * The GALAXY block. opts: here {name, id} (where you are), focus {name, id}
 * (the system chosen on the map), onShow(point), redraw().
 */
export function returnFrame(ctx, opts) {
  if (!rp) return frame(t("RETURN POINTS"), "", el("div", { class: "empty", text: t("no data yet") }), { appear: false });
  const parts = [];
  if (rp.paused) parts.push(pausedRow(rp.paused, ctx, opts));
  for (const p of rp.points || []) parts.push(pointRow(p, ctx, opts.redraw));
  if (!parts.length) parts.push(el("div", { class: "empty", text: t("No return point yet.") }));
  if (archiveLoading(rp)) parts.push(journalsLine("◆ "));     // F9 (5.4): the carrier and its distances follow
  const add = [];
  const known = (n) => (rp.points || []).some((p) => String(p.name).toLowerCase() === String(n).toLowerCase());
  for (const s of [opts.here, opts.focus]) {
    if (s && s.name && s.name !== "?" && !known(s.name) && !add.some((b) => b.dataset.n === s.name)) {
      const b = rememberButton(s.name, s.id, opts.redraw);
      b.dataset.n = s.name;
      b.textContent = "⚑ " + t("Remember {n}", { n: s.name });
      add.push(b);
    }
  }
  if (add.length) parts.push(el("div", { class: "row-btns rp-add" }, ...add));
  parts.push(el("div", { class: "c-dim small", text: rp.carrier
    ? t("The paused sphere comes from the EDMC panel (Pause / Resume / Stop). Remember systems here, in the BRIEFING or in SYSTEM. The jump plan opens CARRIER › JUMP PLAN - you enter every jump yourself.")
    : t("The paused sphere comes from the EDMC panel (Pause / Resume / Stop). Remember systems here, in the BRIEFING or in SYSTEM.") }));
  const n = (rp.points || []).length + (rp.paused ? 1 : 0);
  return frame(t("RETURN POINTS"), n ? String(n) : "", parts, { appear: false });
}
