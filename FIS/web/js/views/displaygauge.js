// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// The big instruments of the cockpit display: a progress ring, the tank with a mark per full jump, the way
// to the next star. Shape only - every theme draws them its own way (fis.css, "cockpit display: instruments").

import { el } from "../ui.js";

function svg(tag, attrs, ...kids) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...kids.flat().filter(Boolean));
  return n;
}

const R = 50, C = 60;
const at = (pct) => { const a = 2 * Math.PI * pct / 100 - Math.PI / 2; return [C + R * Math.cos(a), C + R * Math.sin(a)]; };

/** The path of an arc from 0 to `pct` per cent, clockwise from the top ("" for nothing). */
export function arcPath(pct) {
  const p = Math.max(0, Math.min(99.99, pct || 0));
  if (!p) return "";
  const [x, y] = at(p);
  return "M" + C + " " + (C - R) + " A" + R + " " + R + " 0 " + (p > 50 ? 1 : 0) + " 1 " + x.toFixed(2) + " " + y.toFixed(2);
}

/** A ring: `pct` lit, the words in its middle. */
export function ring(pct, big, small) {
  const ticks = [];
  for (let i = 0; i < 40; i++) {
    const a = Math.PI * i / 20, r1 = i % 10 ? 57.5 : 59.5;
    ticks.push(svg("line", { class: "m-ring-tick", x1: C + 56 * Math.sin(a), y1: C - 56 * Math.cos(a), x2: C + r1 * Math.sin(a), y2: C - r1 * Math.cos(a) }));
  }
  const p = Math.max(0, Math.min(99.99, pct || 0));
  return el("div", { class: "m-ring" },
    svg("svg", { viewBox: "0 0 120 120", "aria-hidden": "true" }, ticks,
      svg("path", { class: "m-ring-track", d: arcPath(100), pathLength: 100 }),
      p ? svg("path", { class: "m-ring-arc", d: arcPath(p), pathLength: p.toFixed(2) }) : null),
    el("div", { class: "m-ring-in" }, el("b", { text: big }), small ? el("span", { text: small }) : null));
}

/** Where the tank's marks lie in per cent: one per full jump, from empty up. */
export function jumpMarks(capacity, jump) {
  const out = [];
  if (!(capacity > 0) || !(jump > 0) || capacity / jump > 24) return out;
  for (let v = jump; v < capacity - 0.01; v += jump) out.push(100 * v / capacity);
  return out;
}

/** The tank: filled to `pct`, a mark per full jump. */
export function tank(pct, marks, cls) {
  return el("div", { class: "m-tank" + (cls ? " " + cls : "") },
    el("div", { class: "m-fill" }, el("i", { style: { width: Math.max(0, Math.min(100, pct || 0)).toFixed(1) + "%" } })),
    marks.map((m, i) => el("b", { style: { left: m.toFixed(2) + "%" } }, el("span", { text: String(i + 1) }))));
}

const STAR = { O: "#9BB7FF", B: "#AFC6FF", A: "#DCE6FF", F: "#FFF8E8", G: "#FFE9A8", K: "#FFC27A", M: "#FF8A5C", L: "#C8553A",
  T: "#9A4A5E", Y: "#6E4A6A", N: "#BFE8FF", D: "#E8F4FF", H: "#3A3A48", W: "#8FD0FF" };

/** The way to the next star: the ship's end, the distance, the star in its colour. */
export function leg(cls, text) {
  const col = STAR[String(cls || "")[0]];
  return el("div", { class: "m-leg" }, el("i", { class: "m-leg-a" }), el("span", { class: "m-leg-l" }, el("b", { text })),
    el("i", { class: "m-leg-star" + (col ? "" : " unknown"), style: col ? { background: col, boxShadow: "0 0 1.1em " + col + "66" } : {} },
      cls ? el("span", { text: cls }) : null));
}
