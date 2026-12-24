// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// NEXT TILES (5.6, user 22.12.2026): without a jump target BRIEFING answers
// "where to next?" - the three best hops of GALAXY > NEXT HOP side by side,
// the name ready to copy for the galaxy map's search. Nothing is asked online:
// /api/nexthop reads the plugin's own database.

import { copyText, el, fmt, frame, hbar } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { getJSON } from "../api.js";

/** What the databases know of a hop (GALAXY > NEXT HOP uses the same words). */
export const HOP_LEVEL = { unchecked: N_("not checked"), checked: N_("in no database"), stub: N_("name only"),
  known: N_("in a database"), inhabited: N_("inhabited") };
const TOP = 3;

let hops = null, asked = null;

/** What the answer depends on: the place, the visits, what is in the tank and
 *  the hold (the range), the NAV panel sweep, and whether the journals are still being read. */
export function hopKey(live, survey, loading, sweep) {
  const l = live || {}, st = l.status || {}, fuel = (l.fuel || {}).main;
  return JSON.stringify([(l.system || {}).name || null, survey ? survey.visited : null,
    fuel === undefined || fuel === null ? null : Math.round(fuel), st.cargo === undefined || st.cargo === null ? null : Math.round(st.cargo / 10), !!loading,
    sweep ? [sweep.last || null, sweep.due || 0, sweep.next || null] : null]);
}

/** Ask again at the next update: something the key does not hold has changed (an own permit mark). */
export function forgetHops() { asked = null; }

/** Where a fuel stop is refuelled: the station and its pad (NS6, a ship without a scoop) or the star. */
export function stopPlace(fs) {
  return fs.station ? fs.station + " · " + t("{p} pad", { p: fs.pad || "?" }) : (fs.star_class || "?");
}

/** Ask once per key; done() when a new answer is there. A failed call is asked again with the next update. */
export function loadHops(key, done) {
  if (key === asked) return;
  asked = key;
  getJSON("/api/nexthop").then((r) => { if (key === asked) { hops = r; done(); } },
    () => { if (key === asked) asked = null; });
}

/** The hops worth a tile: of this system only (never those of the last one), none without a way on. */
export function topHops(answer, here) {
  if (!answer || !here || answer.from !== here) return [];
  return (answer.rows || []).filter((h) => !h.dead_end && !h.beyond_panel).slice(0, TOP);
}

function tile(h, i, reason) {
  const copy = el("button", { class: "btn-primary", text: "⧉ " + t("Copy name"), title: t("copy the name for the galaxy map's search"),
    onclick: () => copyText(h.name, copy) });
  return el("div", { class: "br-hop" + (i ? "" : " best") },
    el("div", { class: "br-hop-top" }, el("b", { text: String(i + 1) }), el("span", { class: "br-hop-n", text: h.name }),
      el("span", { class: "c-cyan", text: (h.approx ? "~" : "") + fmt(h.ly, 1) + " ly" })),
    h.odds ? hbar(t("find"), h.odds.p, 100, "~" + Math.round(h.odds.p) + " %", i ? "" : "green") : null,
    el("div", { class: "small " + (h.level === "known" || h.level === "inhabited" ? "c-dim" : "c-green"),
      text: t(HOP_LEVEL[h.level] || h.level) + (h.star_class ? " · " + t("Star") + " " + h.star_class : "") + (h.scoop ? " · " + t("scoopable") : "") }),
    el("div", { class: "small c-dim", text: reason(h) }), copy);
}

/** The frame, or null while there is nothing to offer here. reason(h) says why a hop is worth it. */
export function hopTiles(here, reason, appear) {
  const rows = topHops(hops, here), fs = hops && here && hops.from === here ? hops.fuel_stop : null;
  if (!rows.length && !fs) return null;                     // little fuel: the stop comes before any find
  return frame(t("NEXT HOP"), t("within {r} ly", { r: fmt(hops.range_ly, 1) }), [
    fs ? el("div", { class: "c-red", text: t("FUEL STOP") + " " + fs.name + " · " + fmt(fs.dist, 1) + " ly · " + stopPlace(fs) }) : null,
    !rows.length ? null : el("div", { class: "br-hops" }, ...rows.map((h, i) => tile(h, i, reason)))], { appear });
}
