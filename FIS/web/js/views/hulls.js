// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// HULLS (5.6): the ship drawings of SHIP and CARRIER > AIR WING. Our own
// silhouettes, no game models: the length says the landing pad size (S, M, L),
// the form and its fittings say the task the ratings find in the fitting
// (fleet.rate_loadout). The cockpit is the same size on every hull, so a
// large ship reads as large.

import { t, N_ } from "../i18n.js";
import { fmt } from "../ui.js";

const NS = "http://www.w3.org/2000/svg";
export const TASK = { combat: N_("Combat"), mining: N_("Mining"), transport: N_("Transport"),
  exploration: N_("Exploration"), passengers: N_("Passengers"), sar: N_("SAR") };
/** Typical length per pad size, in drawing metres: the ratio of the three classes. */
export const LENGTH = { S: 32, M: 62, L: 112 };
const CLEAR = 3;                       // dots from which a ship counts as made for a task

/** The task a rating shows clearly, or "" (all-rounder or no fitting known). */
export function taskOf(rating) {
  const p = rating && rating.primary;
  return p && rating.roles[p] >= CLEAR ? p : "";
}

// The reasons come from the server in English ("2 weapons, no scoop"): the parts that are words, not module names.
const WHY = new Set([N_("no shield"), N_("no mining tools"), N_("ground mining (SRV Rhino)"), N_("no scoop"), N_("scoop"), N_("no DSS"),
  N_("Nomad hangar"), N_("SRV hangar"), N_("no vehicle hangar"), N_("no cabins"), N_("repair limpets"), N_("fuel transfer limpets"),
  N_("no repair or fuel limpets")]);
const COUNT = [[/^(\d+) weapons$/, N_("weapons: {n}")], [/^(\d+) boosters$/, N_("shield boosters: {n}")], [/^(\d+) HRP$/, N_("hull reinforcements: {n}")], [/^(\d+) cabins$/, N_("cabins: {n}")],
  [/^(\d+) t cargo$/, N_("{n} t cargo")], [/^(\d+) t fuel$/, N_("{n} t fuel")]];
/** Why a ship has its dots, in the page's language. */
export function whyText(why) {
  return String(why || "").split(", ").map((p) => {
    for (const [rx, text] of COUNT) { const m = rx.exec(p); if (m) return t(text, { n: m[1] }); }
    return WHY.has(p) ? t(p) : /^\d+\.\d ly$/.test(p) ? fmt(parseFloat(p), 1) + " ly" : p;
  }).join(", ");
}

// Half outlines from the nose (0) to the stern (1): [along, half width], both in ship lengths.
const BODY = {
  combat: [[0, .02], [.10, .055], [.27, .11], [.36, .24], [.40, .42], [.50, .47], [.80, .45], [.88, .29], [1, .22]],
  mining: [[.11, 0], [.11, .09], [0, .12], [0, .20], [.17, .25], [.30, .34], [.82, .36], [.92, .29], [1, .21]],
  transport: [[0, .11], [.06, .16], [.15, .19], [.21, .36], [.90, .38], [.96, .31], [1, .27]],
  exploration: [[0, .012], [.16, .05], [.30, .11], [.44, .25], [.84, .45], [.95, .46], [.90, .25], [1, .15]],
  passengers: [[0, .03], [.03, .09], [.10, .16], [.23, .24], [.42, .30], [.66, .32], [.82, .29], [.89, .38], [.97, .38], [1, .17]],
  sar: [[.07, 0], [.07, .13], [.13, .20], [.27, .22], [.27, .32], [.12, .34], [.12, .41], [.50, .42], [.62, .34], [.90, .34], [1, .22]],
  "": [[0, .035], [.11, .11], [.28, .19], [.48, .34], [.84, .40], [.92, .38], [.94, .23], [1, .20]],
};
const SLIM = { S: 1.06, M: 1, L: .9 };        // small hulls are stubby, large ones long

/** The half outline of a hull of `len` drawing units: [y, half width] from the nose. */
export function halfHull(size, task, len, wide = 1) {
  const w = (SLIM[size] || 1) * wide;
  return (BODY[task] || BODY[""]).map(([a, b]) => [a * len, b * len * w]);
}

const node = (parent, tag, attrs) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, typeof v === "number" ? Math.round(v * 100) / 100 : v);
  parent.append(n);
  return n;
};

// what the task adds, on both sides (sd) of the centre line; u = one drawing metre
const FIT = {
  combat(g, x, y, len, w, u) {                  // two barrels on each wing, armour chines
    for (const sd of [-1, 1]) for (const [f, a] of [[.30, .16], [.42, .24]]) {
      node(g, "rect", { x: x + sd * f * w - u * .5, y: y + a * len, width: Math.min(u, 4), height: .2 * len, class: "hf-solid" });
    }
    for (const sd of [-1, 1]) node(g, "path", { d: `M${x + sd * .1 * w} ${y + .3 * len} L${x + sd * .36 * w} ${y + .52 * len} L${x + sd * .3 * w} ${y + .8 * len}`, class: "hf-line" });
  },
  mining(g, x, y, len, w, u) {                  // two laser beams from the jaws, limpets, the ore hold
    for (const sd of [-1, 1]) {
      node(g, "path", { d: `M${x + sd * .16 * w} ${y} L${x + sd * .05 * w} ${y - Math.min(.13 * len, 20)}`, class: "hf-beam" });
      node(g, "circle", { cx: x + sd * .30 * w, cy: y - .02 * len, r: Math.min(3, Math.max(1, u * .8)), class: "hf-solid" });
      node(g, "circle", { cx: x + sd * .38 * w, cy: y + .07 * len, r: Math.min(3, Math.max(1, u * .8)), class: "hf-solid" });
      node(g, "path", { d: `M${x + sd * .27 * w} ${y + .36 * len} V${y + .80 * len}`, class: "hf-line" });
    }
  },
  transport(g, x, y, len, w, u) {               // container rows
    const n = Math.max(2, Math.round(len / u / 16)), h = .62 * len / n;
    for (let i = 0; i < n; i++) for (const sd of [-1, 1]) {
      node(g, "rect", { x: x + sd * .235 * w - .095 * w, y: y + .25 * len + i * h, width: .19 * w, height: h * .78, class: "hf-box" });
    }
  },
  exploration(g, x, y, len, w, u) {             // scanner dish, scoop mouth, swept panel lines
    node(g, "circle", { cx: x, cy: y + .42 * len, r: .07 * len, class: "hf-line" });
    node(g, "circle", { cx: x, cy: y + .42 * len, r: .025 * len, class: "hf-solid" });
    for (const sd of [-1, 1]) {
      node(g, "path", { d: `M${x + sd * .1 * w} ${y + .5 * len} L${x + sd * .38 * w} ${y + .88 * len}`, class: "hf-line" });
      node(g, "path", { d: `M${x + sd * .04 * w} ${y + .12 * len} L${x + sd * .15 * w} ${y + .02 * len}`, class: "hf-line" });
    }
  },
  passengers(g, x, y, len, w, u) {              // rows of windows
    const n = Math.max(3, Math.round(len / u / 9));
    for (let i = 0; i < n; i++) for (const sd of [-1, 1]) for (const f of [.13, .22]) {
      node(g, "circle", { cx: x + sd * f * w, cy: y + (.26 + .52 * i / (n - 1)) * len, r: Math.min(3, Math.max(.7, u * .7)), class: "hf-solid" });
    }
  },
  sar(g, x, y, len, w, u) {                     // a lifebuoy on the back, lamps on the arms
    node(g, "circle", { cx: x, cy: y + .52 * len, r: .13 * len, class: "hf-buoy" });
    for (const sd of [-1, 1]) node(g, "circle", { cx: x + sd * .38 * w, cy: y + .12 * len, r: Math.min(4, Math.max(1, u)), class: "hf-solid" });
  },
};

/** Draw one hull into the SVG node `parent`: nose up, its nose at (x, y), `len` units long.
    detail = 0 outline and task, 1 with panel lines; wide stretches the width. */
export function drawHull(parent, x, y, len, size, task, { detail = 0, wide = 1, cls = "", fit = true } = {}) {
  const g = node(parent, "g", { class: "hull hull-" + (size || "M") + (cls ? " " + cls : "") });
  const half = halfHull(size, task, len, wide), u = len / (LENGTH[size] || LENGTH.M), w = len * (SLIM[size] || 1) * wide;
  const R = half.map(([a, b]) => [x + b, y + a]), L = half.map(([a, b]) => [x - b, y + a]);
  node(g, "polygon", { points: [...R, ...L.reverse()].map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" "), class: "hull-line" });
  if (detail) {
    for (const [a, b] of half) if (b > .1 * len && a > .1 * len) node(g, "path", { d: `M${x - b} ${y + a} H${x + b}`, class: "hull-facet" });
    for (const sd of [-1, 1]) node(g, "path", { d: `M${x} ${y + .06 * len} L${x + sd * .09 * len} ${y + .22 * len} V${y + .97 * len}`, class: "hull-spine" });
  }
  // the cockpit has one size on every ship: tiny on a large hull
  const cw = 2.6 * u, ch = 6 * u, cy = y + (half[0][1] < 1e-6 ? half[0][0] : 0) + .045 * len;
  node(g, "path", { d: `M${x} ${cy} L${x + cw} ${cy + ch * .55} L${x + cw * .7} ${cy + ch} H${x - cw * .7} L${x - cw} ${cy + ch * .55} Z`, class: "hull-canopy" });
  const n = { S: 2, M: 2, L: 4 }[size] || 2, stern = half[half.length - 1][1], ew = Math.min(8 * u, 1.7 * stern / n);
  for (let i = 0; i < n; i++) node(g, "rect", { x: x + (i - (n - 1) / 2) * (2 * stern / n) - ew / 2, y: y + len - Math.min(4, 1.4 * u), width: ew, height: Math.min(8, 2.8 * u), class: "hull-engine" });
  if (fit && FIT[task]) FIT[task](node(g, "g", { class: "hf hf-" + task }), x, y, len, w, u);
  return g;
}

const svgBox = (w, h, cls, label) => {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", `0 0 ${w} ${h}`);
  s.setAttribute("class", cls);
  if (label) { s.setAttribute("role", "img"); s.setAttribute("aria-label", label); } else s.setAttribute("aria-hidden", "true");
  return s;
};

/** One small ship picture for a table row: every class to the same scale. */
export function hullIcon(size, task) {
  const s = svgBox(64, 34, "hull-ico"), len = { S: 15, M: 23, L: 32 }[size] || 23;
  const g = node(s, "g", { transform: "rotate(90 32 17)" });
  drawHull(g, 32, 17 - len / 2, len, size, task, { fit: false });
  return s;
}

/** The three pad sizes side by side to one scale, the ship's own class lit. */
export function sizeLadder(size, task) {
  const s = svgBox(330, 150, "hull-ladder", t("landing pad size {s}", { s: size }));
  let x = 40;
  for (const k of ["S", "M", "L"]) {
    const len = LENGTH[k], on = k === size, w = len * .5 + 10;
    node(s, "rect", { x: x - w, y: 128 - len - 8, width: 2 * w, height: len + 14, rx: 3, class: "ladder-pad" + (on ? " on" : "") });
    drawHull(s, x, 128 - len - 1, len, k, on ? task : "", { cls: on ? "lit" : "dark", fit: on });
    const tx = node(s, "text", { x, y: 146, "text-anchor": "middle", class: "ladder-t" + (on ? " on" : "") });
    tx.textContent = k;
    x += { S: 80, M: 114, L: 0 }[k];
  }
  return s;
}

/** Several ships in one row to one scale (AIR WING): [{size, current, title}]. */
export function lineUp(ships, task, height = 62) {
  const gap = 5, f = .5, ws = ships.map((s) => LENGTH[s.size] * f * .92 + gap), W = Math.max(150, ws.reduce((a, b) => a + b, 0) + 6);
  const s = svgBox(W, height, "hull-row", t(TASK[task] || "no clear task"));
  let x = 3;
  ships.forEach((sh, i) => {
    const len = LENGTH[sh.size] * f;
    const g = drawHull(s, x + ws[i] / 2, height - len - 3, len, sh.size, task, { cls: sh.current ? "lit" : sh.away ? "dark" : "", fit: true });
    const tt = node(g, "title", {}); tt.textContent = sh.title;
    x += ws[i];
  });
  return s;
}
