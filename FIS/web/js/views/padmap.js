// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// B3: the landing pad granted, large, and where it lies - in a starport as
// a clock face seen from the mail slot (green lights on the right), on a
// carrier as the deck from above. Layouts: the plugin's landingpad folder
// (LandingPad by bgol, GPL). One renderer (5.4): SHIP's LANDING PAD frame
// and the cockpit display's page LANDING PAD both draw it from here.

import { el } from "../ui.js";
import { t, N_ } from "../i18n.js";

const SVGNS = "http://www.w3.org/2000/svg";
function svgOf(viewBox, cls) {
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("viewBox", viewBox);
  svg.setAttribute("class", cls);
  const add = (tag, attrs, text) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    svg.append(n); return n;
  };
  return [svg, add];
}

const PAD_RING = { front: 80, middle: 58, back: 36 };
export function padClock(W) {
  const [svg, add] = svgOf("-6 -8 212 216", "pad-clock");
  for (const r of Object.values(PAD_RING)) add("circle", { cx: 100, cy: 100, r, class: "ring" });
  for (let h = 1; h <= 12; h++) {
    const a = h * Math.PI / 6, sx = Math.sin(a), cy = -Math.cos(a);
    add("line", { x1: 100 + 26 * sx, y1: 100 + 26 * cy, x2: 100 + 92 * sx, y2: 100 + 92 * cy, class: "spoke" });
    if (h % 3 === 0) add("text", { x: 100 + 99 * sx, y: 100 + 99 * cy + 3, class: "hour" }, String(h));
  }
  add("rect", { x: 88, y: 96, width: 24, height: 8, class: "slot" });
  add("line", { x1: 113, y1: 96, x2: 113, y2: 104, class: "green" });
  add("line", { x1: 87, y1: 96, x2: 87, y2: 104, class: "red" });
  const a = (W.clock % 12) * Math.PI / 6, r = PAD_RING[W.row] || 58;
  add("circle", { cx: 100 + r * Math.sin(a), cy: 100 - r * Math.cos(a), r: 7, class: "pad" });
  return svg;
}

export function padDeck(W) {
  const [w, h] = W.box;
  const [svg, add] = svgOf(`${-w / 2 - 2} ${-h / 2 - 2} ${w + 4} ${h + 4}`, "pad-deck");
  add("rect", { x: -w / 2, y: -h / 2, width: w, height: h, class: "hull" });
  W.deck.forEach(([x1, y1, x2, y2, size], i) => {
    add("rect", { x: x1, y: y1, width: x2 - x1, height: y2 - y1, class: "p" + (i === W.index ? " pad" : "") });
    if (size !== "S") add("text", { x: (x1 + x2) / 2, y: (y1 + y2) / 2 + 1.6, class: "no" + (i === W.index ? " on" : "") }, String(i + 1));
  });
  return svg;
}

export const PAD_DEPTH = { front: N_("front"), middle: N_("middle"), back: N_("back") };
export const PAD_DECK = { fleet: N_("Fleet carrier deck"), squadron: N_("Squadron carrier deck"), colonisation: N_("Colonisation ship deck") };

/** Where the pad lies in words: "11 o'clock, back" in a starport, the deck on a carrier, else "". */
export function padWhere(W) {
  if (W && W.kind === "starport") return t("{c} o'clock, {d}", { c: W.clock, d: t(PAD_DEPTH[W.row] || W.row) });
  if (W && W.deck) return t(PAD_DECK[W.kind] || W.kind);
  return "";
}

/** The picture of a granted pad (the live pad dict, fis/pads.py): the number, where it lies, the clock
 *  face or the deck, the notes - SHIP's LANDING PAD frame and the display's page LANDING PAD. */
export function padRows(P) {
  const W = P.where;
  const rows = [el("div", { class: "pad-no", text: String(P.pad) })];
  if (W && W.kind === "starport") {
    rows.push(el("div", { class: "pad-where", text: padWhere(W) }),
      padClock(W), el("div", { class: "c-dim small", text: t("Seen from the entrance, green lights on the right") }));
  } else if (W && W.deck) {
    rows.push(el("div", { class: "pad-where", text: padWhere(W) }), padDeck(W));
  } else if (P.surface) {
    rows.push(el("div", { class: "pad-where", text: t("No fixed pad layout here - the approach leads (PLANET, overlay)") }));
  } else {
    rows.push(el("div", { class: "c-dim small", text: t("{type} - pad position not known for this station type", { type: P.type || "?" }) }));
  }
  if (W) rows.push(el("div", { class: "c-dim small", text: t("Pad positions from LandingPad by bgol (GPL)") }));
  return rows;
}
