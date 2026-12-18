// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// 18.12.2026: the approach to a known settlement drawn like an instrument approach (the plugin's
// approach.py; the `approach` of /api/surface). One renderer for FIS PLANET and the cockpit display's
// page APPROACH:
//   ilsSvg     - the glide slope scale (right) and the localizer scale (below) as on an airliner's
//                primary flight display: the magenta diamond is the beam - below the middle when the
//                ship is high, left of it when the ship is right of the course;
//   profileSvg - the approach from the side, distance and altitude at one scale (angles are true):
//                the corridor (the 30-degree path's band in the glide, the 15-55 degree band after
//                it), the glide gate, the glide end, where the glide ends at this sink rate, the ship;
//   approachWords - the state in words.

import { fmt } from "../ui.js";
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

export const SAY = { on: N_("ON PATH"), high: N_("HIGH – DESCEND"), low: N_("LOW – HOLD ALTITUDE"),
  steep: N_("TOO HIGH – EXTEND"), final: N_("FINAL – DOWN OVER THE PADS"), unknown: N_("ALTITUDE NOT KNOWN") };
// after the glide: any direct line to the pads between 15 and 55 degrees is fine
export const SAY_AFTER = { on: N_("DIRECT – FINE"), steep: N_("TOO HIGH – CIRCLE"), low: N_("LOW – HOLD ALTITUDE") };
export const PHASE = { orbit: N_("orbital cruise"), coarse: N_("orbital cruise"), glide: N_("glide"),
  approach: N_("direct to the pads") };
export const GATE = { glide: N_("glide gate"), faf: N_("glide end") };
const END = { ok: N_("about right"), steeper: N_("steeper"), shallower: N_("shallower") };

const has = (v) => v !== null && v !== undefined;
export const km = (m) => (Math.abs(m) >= 1000 ? fmt(m / 1000, 1) + " km" : fmt(m, 0) + " m");

/** The state in words: after the glide its own words for the direct band. */
export function sayOf(a) {
  return t(a.phase === "approach" && SAY_AFTER[a.state] ? SAY_AFTER[a.state] : SAY[a.state] || SAY.on);
}

/** "ON" / "WARN" / "FINAL" / "DIM": the state's tone class. */
export function toneOf(a) {
  return a.state === "high" || a.state === "low" || a.state === "steep" ? "c-amber"
    : a.state === "final" ? "c-cyan" : a.state === "coarse" ? "c-dim" : "c-green";
}

/** Where the glide ends at this sink rate, in words - null outside the glide or without a speed. */
export function glideEndWords(a) {
  if (!a.glide_end) return null;
  const e = a.glide_end_m;
  const where = e >= 0 ? t("glide ends {d} out", { d: km(e) }) : t("glide ends {d} past", { d: km(-e) });
  return where + " · " + t(END[a.glide_end] || a.glide_end);
}

const clampDots = (v) => Math.max(-2.4, Math.min(2.4, v));

/** The two scales and the state between them (viewBox 220 x 170). */
export function ilsSvg(a) {
  const [svg, add] = svgOf("0 0 220 170", "appr-ils");
  const cy = 72, gx = 196, lx = 92, ly = 156, dot = 26;
  add("text", { x: gx, y: 12, class: "appr-lbl" }, "G/S");
  add("line", { x1: gx, y1: cy - 2.4 * dot, x2: gx, y2: cy + 2.4 * dot, class: "appr-axis" });
  for (const k of [-2, -1, 1, 2]) add("circle", { cx: gx, cy: cy + k * dot, r: 4, class: "appr-dot" });
  add("line", { x1: gx - 12, y1: cy, x2: gx + 12, y2: cy, class: "appr-mid" });
  add("text", { x: 10, y: ly + 4, class: "appr-lbl", "text-anchor": "start" }, "LOC");
  add("line", { x1: lx - 2.4 * dot, y1: ly, x2: lx + 2.4 * dot, y2: ly, class: "appr-axis" });
  for (const k of [-2, -1, 1, 2]) add("circle", { cx: lx + k * dot, cy: ly, r: 4, class: "appr-dot" });
  add("line", { x1: lx, y1: ly - 12, x2: lx, y2: ly + 12, class: "appr-mid" });
  const live = a.state !== "final" && a.state !== "coarse";
  if (live && has(a.gs_dots)) {
    const y = cy + clampDots(a.gs_dots) * dot;
    add("polygon", { points: `${gx},${y - 9} ${gx + 7},${y} ${gx},${y + 9} ${gx - 7},${y}`, class: "appr-beam" });
  }
  if (live && has(a.loc_deg)) {
    const x = lx - clampDots(a.loc_deg / (a.loc_dot_deg || 5)) * dot;
    add("polygon", { points: `${x - 9},${ly} ${x},${ly - 7} ${x + 9},${ly} ${x},${ly + 7}`, class: "appr-beam" });
  }
  // between the scales: the angle now against the path, the distance (the state stands beside it as text)
  if (has(a.angle_now_deg) && live)
    add("text", { x: lx, y: 66, class: "appr-big " + toneOf(a) }, fmt(a.angle_now_deg, 0) + "°");
  add("text", { x: lx, y: 98, class: "appr-sub" }, a.phase === "approach"
    ? t("band {lo}–{hi}°", { lo: fmt((a.direct_band_deg || [15])[0], 0), hi: fmt((a.direct_band_deg || [0, 55])[1], 0) })
    : t("path {s}°", { s: fmt(a.slope_deg, 0) }));
  add("text", { x: lx, y: 122, class: "appr-sub" }, km(a.dist_m));
  return svg;
}

/** The approach from the side (viewBox 320 x 170): one scale for both axes, the settlement at the right. */
export function profileSvg(a) {
  const [svg, add] = svgOf("0 0 320 170", "appr-prof");
  const W = 296, H = 140, x0 = 306, y0 = 152;               // the settlement at (x0, y0)
  const far = Math.max(a.dist_m * 1.12, (a.faf_m || 6000) * 2.2);
  const tan = (deg) => Math.tan((deg * Math.PI) / 180);
  const top = Math.max(has(a.alt_m) ? a.alt_m * 1.15 : 0, far * tan(a.slope_deg || 30) * 0.75, 1000);
  const k = Math.min(W / far, H / top);                      // px per metre, the same on both axes
  const X = (d) => x0 - d * k, Y = (h) => y0 - h * k;
  const band = (from, to, lo, hi, cls) => {
    const pts = [[to, to * tan(lo)], [from, from * tan(lo)], [from, from * tan(hi)], [to, to * tan(hi)]];
    add("polygon", { points: pts.map(([d, h]) => `${X(d)},${Y(Math.min(h, top * 1.2))}`).join(" "), class: cls });
  };
  const fd = a.faf_m || 6000, gb = a.glide_band_deg || [25.5, 34.5], db = a.direct_band_deg || [15, 55];
  band(far, fd, gb[0], gb[1], "appr-band");
  band(fd, 0, db[0], db[1], "appr-band appr-direct");
  add("line", { x1: X(far), y1: Y(Math.min(far * tan(a.slope_deg || 30), top * 1.2)), x2: x0, y2: y0, class: "appr-path" });
  add("line", { x1: 0, y1: y0, x2: 320, y2: y0, class: "appr-ground" });
  if (a.gate_m && a.gate_m < far) {
    add("line", { x1: X(a.gate_m), y1: y0, x2: X(a.gate_m), y2: Y(a.gate_top_m), class: "appr-gate" });
    add("text", { x: X(a.gate_m), y: Y(a.gate_top_m) - 4, class: "appr-tag" }, t("GLIDE"));
  }
  const fx = X(fd), fy = Y(a.faf_alt_m || fd * tan(30));
  add("polygon", { points: `${fx},${fy - 5} ${fx + 5},${fy} ${fx},${fy + 5} ${fx - 5},${fy}`, class: "appr-faf" });
  add("text", { x: fx, y: fy - 8, class: "appr-tag" }, t("END"));
  if (has(a.glide_end_m) && a.glide_end) {                  // where the glide ends at this sink rate
    const ex = X(Math.max(-far * 0.05, a.glide_end_m)), ey = Y(a.faf_alt_m || 3500);
    add("path", { d: `M${ex - 5},${ey - 5} L${ex + 5},${ey + 5} M${ex - 5},${ey + 5} L${ex + 5},${ey - 5}`,
      class: "appr-aim " + (a.glide_end === "ok" ? "" : "warn") });
  }
  add("polygon", { points: `${x0},${y0 - 7} ${x0 + 6},${y0} ${x0},${y0 + 7} ${x0 - 6},${y0}`, class: "appr-pads" });
  if (has(a.alt_m)) {
    const sx = X(a.dist_m), sy = Y(Math.max(0, a.alt_m));
    add("circle", { cx: sx, cy: Math.max(4, sy), r: 5, class: "appr-ship " + toneOf(a) });
  }
  return svg;
}
