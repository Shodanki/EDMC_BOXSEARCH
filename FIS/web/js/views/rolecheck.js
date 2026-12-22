// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// ROLE CHECK (5.4): the detail row under a ship of CARRIER > AIR WING. Per role
// its checks (present, missing, not known) and, under a missing one, where it
// can be had: in storage, in another own ship, last seen for sale. Only what
// your journals, your storage and the outfitting lists seen show - without
// guarantee. Read only; every text of the answer goes into the page as text,
// the EDSY / Coriolis links open in your browser on a click.

import { getJSON, failText } from "../api.js";
import { archivePending, archiveRetry, chip, el } from "../ui.js";
import { t, N_ } from "../i18n.js";

const LEVEL = { required: N_("required"), recommended: N_("recommended"), useful: N_("useful") };
const ROLE = { combat: N_("Combat"), mining: N_("Mining"), transport: N_("Transport"),
  exploration: N_("Exploration"), passengers: N_("Passengers"), sar: N_("SAR") };
export const RULE_TEXT = {
  "exploration.scoop": N_("fuel scoop"), "exploration.dss": N_("detailed surface scanner"),
  "exploration.fsd_a": N_("frame shift drive class A"), "exploration.fsd_eng": N_("frame shift drive engineered"),
  "exploration.afmu": N_("auto field maintenance unit"), "exploration.heatsink": N_("heat sink launcher"),
  "exploration.booster": N_("guardian FSD booster"), "exploration.hangar": N_("vehicle hangar (for exobiology)"),
  "mining.tool": N_("mining laser or tool"), "mining.refinery": N_("refinery"),
  "mining.collector": N_("collector limpet controller"), "mining.cargo": N_("cargo space"),
  "mining.limpets": N_("limpets aboard"), "mining.prospector": N_("prospector limpet controller"),
  "mining.pulsewave": N_("pulse wave analyser"), "mining.hangar": N_("vehicle hangar (ground mining)"),
  "transport.cargo": N_("cargo space (8 t or more)"), "transport.scoop": N_("fuel scoop"),
  "combat.weapon": N_("a weapon on a hardpoint"), "combat.shield": N_("shield generator"),
  "combat.booster": N_("shield booster"), "combat.hullreinf": N_("hull reinforcement"),
  "combat.heatsink": N_("heat sink launcher"),
  "passengers.cabin": N_("passenger cabin"), "passengers.scoop": N_("fuel scoop"),
  "sar.function": N_("fuel transfer or repair limpet controller"), "sar.limpets": N_("limpets aboard"),
  "sar.scoop": N_("fuel scoop"), "sar.decon": N_("decontamination or hatch breaker limpet controller"),
  "sar.collector": N_("collector limpet controller (escape pods)"), "sar.cargo": N_("cargo space"),
};
const MARK = { ok: ["✓", "c-green"], unknown: ["?", "c-dim"] };
const PLANNERS = [["edsy", "EDSY", "https://edsy.org/"], ["coriolis", "Coriolis", "https://coriolis.io/"]];

let serial = 0;                       // one retry key per row: two rows of one ship never share a retry

/** The detail row of one ship: a <tr class="rc-row"> spanning `colspan` columns; it fills in by itself. */
export function roleCheckRow(ship, firstRole, colspan) {
  const cell = el("td", { colspan: String(colspan || 1), class: "rc-cell", "data-state": "loading" },
    el("div", { class: "c-dim", text: t("loading …") }));
  const row = el("tr", { class: "rc-row" }, cell);
  load(cell, ship, firstRole, "rolecheck:" + ship.id + ":" + (++serial));
  return row;
}

/** True while the row waits for its first answer (not while the journals are read): ignore a click on another ship then. */
export function roleCheckBusy(row) {
  const cell = row && row.firstChild;
  return !!cell && cell.getAttribute("data-state") === "loading";
}

function load(cell, ship, firstRole, key) {
  getJSON("/api/rolecheck?ship=" + encodeURIComponent(ship.id)).then((d) => {
    if (archivePending(d)) {
      cell.setAttribute("data-state", "waiting");        // C-m7: not busy - the row can be closed or switched
      cell.replaceChildren(el("div", { class: "c-dim", text: t("Reading your journals …") }));
      archiveRetry(key, () => { if (cell.isConnected) load(cell, ship, firstRole, key); });
      return;
    }
    if (d && d.error === "unknown ship") { settle(cell, el("div", { class: "c-amber small", role: "alert", text: t("This ship is not in your fleet (any more).") })); return; }
    if (!d || d.error) throw new Error((d && d.error) || "no answer");
    settle(cell, ...parts(d, firstRole));
  }).catch((e) => {
    settle(cell, el("div", { class: "c-amber small", role: "alert", text: failText(e, N_("The role check could not be loaded: {e}")) }));
  });
}

function settle(cell, ...kids) {
  cell.setAttribute("data-state", "done");
  cell.replaceChildren(...kids);
}

function parts(d, firstRole) {
  const roles = (d.roles || []).slice();
  const at = roles.findIndex((r) => r.role === firstRole);
  if (at > 0) roles.unshift(roles.splice(at, 1)[0]);       // the picked role first, the rest keeps the order of the dots
  const out = [];
  if (!d.known) out.push(el("div", { class: "c-amber small", text: t("No fitting of this ship is known yet - nothing can be checked.") }));
  out.push(...roles.map((r) => roleBlock(r, d)));
  if (d.not_rated) out.push(el("div", { class: "c-dim small", text: t("{n} modules are not rated by any check.", { n: d.not_rated }) }));
  const links = linkRow(d);
  if (links) out.push(links);
  out.push(el("div", { class: "c-dim small rc-note", text: t("Hints only from what your journals, your storage and the outfitting lists seen show (EDDiscovery's archive when switched on). Hull-specific rules and power are not checked. Without guarantee, as a first help.") }));
  return out;
}

function roleBlock(r, d) {
  return el("div", { class: "rc-role" },
    el("h3", { text: t(ROLE[r.role] || r.role) + " · " + "●".repeat(r.dots || 0) + "○".repeat(Math.max(0, 5 - (r.dots || 0))) }),
    ...(r.checks || []).map((c) => checkRow(c, d)));
}

function checkRow(c, d) {
  const missing = c.status === "missing";
  const [sym, cls] = missing ? ["✗", c.level === "required" ? "c-red" : "c-amber"] : (MARK[c.status] || MARK.unknown);
  const head = el("div", { class: "rc-check" },
    el("span", { class: "rc-mark " + cls, text: sym }), " ",
    el("span", { text: t(RULE_TEXT[c.id] || c.id) }), " ",
    chip(t(LEVEL[c.level] || c.level), "rc-lvl rc-lvl-" + c.level),
    c.have && c.have.length ? el("span", { class: "c-dim small", text: " · " + c.have.join(", ") }) : null);
  if (!missing) return el("div", { class: "rc-item rc-" + c.status }, head);
  return el("div", { class: "rc-item rc-missing" }, head, findBlock(c, d));
}

function findBlock(c, d) {
  const f = c.find;
  const out = [];
  if (c.id === "exploration.fsd_eng") out.push(el("a", { class: "small", href: "#engineers", text: t("ENGINEERS") }));
  if (!f) return el("div", { class: "rc-find" }, ...out);
  for (const h of f.stored || []) out.push(storedLine(h));
  for (const h of f.ships || []) out.push(shipLine(h));
  for (const h of f.seen || []) out.push(seenLine(h));
  if (!out.length && c.findable) out.push(el("div", { class: "c-dim small", text: t("not found in your storage, your other ships or the lists seen") }));
  return el("div", { class: "rc-find" }, ...out);
}

const line = (text, cls) => el("div", { class: "small rc-line " + (cls || ""), text });

function storedLine(h) {
  const bits = ["▣ " + t("in storage") + ": " + (h.name || "?") + " · " + (h.where || "?"),
    h.fits ? t("fits by slot and size") : t("no known slot of this ship takes it")];
  if (h.transit_s > 0) bits.push(t("in transit, {m} min", { m: Math.ceil(h.transit_s / 60) }));
  return line(bits.join(" · "), h.fits ? "c-cyan" : "c-dim");
}

function shipLine(h) {
  const bits = ["⇄ " + t("in your ship {n}", { n: h.name || "?" }) + ": " + (h.module || "?")];
  if (h.current) bits.push(t("flown now"));
  else if (h.where) bits.push(h.where);
  bits.push(h.fits ? t("fits by slot and size") : t("no known slot of this ship takes it"));
  return line(bits.join(" · "), h.fits ? "c-cyan" : "c-dim");
}

function seenLine(h) {
  const bits = ["⌖ " + t("last seen for sale") + ": " + (h.station || "?") + " · " + (h.system || "?"), day(h.ts)];
  if (typeof h.ly === "number") bits.push(h.ly + " ly");
  if (h.stale) bits.push(t("older than 30 days"));
  if ((h.items || []).length) bits.push(h.items.join(", "));
  return line(bits.join(" · "), h.stale ? "c-dim rc-stale" : "");
}

function day(ts) {
  const d = typeof ts === "number" ? new Date(ts * 1000) : null;
  return d && !isNaN(d) ? d.toISOString().slice(0, 10) : "?";
}

function linkRow(d) {
  if (!d.links) return null;
  const a = PLANNERS.map(([k, name, prefix]) => {
    const url = d.links[k];
    return typeof url === "string" && url.startsWith(prefix)
      ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: name }) : null;
  }).filter(Boolean);
  if (!a.length) return null;
  const row = el("div", { class: "small rc-links" }, t("Open the fitting in"), " ");
  a.forEach((x, i) => row.append(i ? " · " : "", x));
  return row;
}
