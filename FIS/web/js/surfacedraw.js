// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// The surface map's drawing (5.4.0, moved out of views/surface.js): FIS PLANET
// and the cockpit display page PLANET CLOSE draw the same track, marks, colony
// circles, vehicles and you. drawMap gets the canvas context, /api/surface's
// answer, the view (zoom in px per metre, the centre in metres) and the size;
// opt.headingUp turns the map by opt.rot (radians, the heading) and draws a
// north mark instead of "N up" - at 0° too; without it north is up (PLANET).

import { fmt, C, alpha } from "./ui.js";
import { t } from "./i18n.js";

// the map's colours, mark icons and tones (PLANET's list of marks uses them too)
export const COL = { ship: C.cyan, srv: C.amber, foot: C.green, grid: alpha("cyan", .10),
  dim: C.dim, violet: C.violet, red: C.red, text: C.text };
export const ICON = { touchdown: "▼", liftoff: "▲", srv_out: "◆", srv_in: "◇", disembark: "●", embark: "○",
  bio_log: "✚", bio_sample: "✚", bio_analyse: "✔", material: "■", codex: "★", settlement: "⌂", screenshot: "◉",
  srv_parked: "◆", rig: "⬢", pad: "▣" };
export const TONE = { bio_log: C.amber, bio_sample: C.amber, bio_analyse: C.green, material: C.violet,
  codex: C.cyan, settlement: C.text, touchdown: C.cyan, liftoff: C.dim, rig: C.gold, pad: C.cyan };

export function niceStep(m) {
  const p = Math.pow(10, Math.floor(Math.log10(m)));
  for (const k of [1, 2, 5, 10]) if (k * p >= m) return k * p;
  return 10 * p;
}

export function vehicleLabel(key, v) {
  return key === "parked" ? (v.label || "SRV").toUpperCase() : t("SHIP");
}

// E10: true = belongs to the species being worked on (its samples, or a
// codex entry of the same genus/species), false = another bio/codex mark
// while one is active (drawn dimmed), null = not concerned
export function markActive(m, act) {
  if (!act || !(m.kind.startsWith("bio_") || m.kind === "codex")) return null;
  const lbl = (m.label || "").toLowerCase();
  if (m.kind.startsWith("bio_")) return lbl === (act.species || "").toLowerCase();
  return !!((act.species && lbl.includes(act.species.toLowerCase())) || (act.genus && lbl.includes(act.genus.toLowerCase())));
}

// the grid of a turned map: lines over the whole screen diagonal
function gridTurned(g, P, view, W, H, step) {
  const R = Math.hypot(W, H) / 2 / view.zoom;
  g.beginPath();
  for (let x = Math.floor((view.panX - R) / step) * step; x <= view.panX + R; x += step) {
    const [ax, ay] = P(x, view.panY - R), [bx, by] = P(x, view.panY + R);
    g.moveTo(ax, ay); g.lineTo(bx, by);
  }
  for (let y = Math.floor((view.panY - R) / step) * step; y <= view.panY + R; y += step) {
    const [ax, ay] = P(view.panX - R, y), [bx, by] = P(view.panX + R, y);
    g.moveTo(ax, ay); g.lineTo(bx, by);
  }
  g.stroke();
}

// heading up: where north is, top right
function northMark(g, W, rot) {
  const cx = W - 32, cy = 34, vx = -Math.sin(rot), vy = -Math.cos(rot);
  g.save();
  g.strokeStyle = COL.dim; g.lineWidth = 1;
  g.beginPath(); g.arc(cx, cy, 15, 0, Math.PI * 2); g.stroke();
  g.fillStyle = COL.red;
  g.beginPath(); g.moveTo(cx + vx * 12, cy + vy * 12);
  g.lineTo(cx - vx * 6 - vy * 5, cy - vy * 6 + vx * 5); g.lineTo(cx - vx * 6 + vy * 5, cy - vy * 6 - vx * 5);
  g.closePath(); g.fill();
  g.font = "bold 12px monospace"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText("N", cx + vx * 23, cy + vy * 23);
  g.restore();
}

/** Draw the surface map: grid and scale, colony circles, track, marks, the vehicles, you. */
// 18.12.2026: the landing pads learnt from own dockings - over the flight
// paths, a dark square that hides the lines beneath, its number inside and
// "Pad N" beside it at every zoom, on the first side free of the vehicles,
// 18.12.2026: the localizer's corridor from above - the course from where the glide began to the
// settlement, a wedge of one localizer dot (5°) each side, narrowing to the settlement as on an ILS
export const LOC_DOT_DEG = 5;
export function corridorPoints(ap) {
  const dx = ap.x - ap.course_x, dy = ap.y - ap.course_y, len = Math.hypot(dx, dy);
  if (len < 1) return null;
  const w = len * Math.tan(((ap.loc_dot_deg || LOC_DOT_DEG) * Math.PI) / 180);    // half width at the start
  const nx = -dy / len, ny = dx / len;
  return [[ap.course_x + nx * w, ap.course_y + ny * w], [ap.x, ap.y], [ap.course_x - nx * w, ap.course_y - ny * w]];
}

function drawCorridor(g, ap, P) {
  const pts = corridorPoints(ap);
  if (!pts) return;
  g.beginPath();
  pts.forEach(([x, y], i) => { const [px, py] = P(x, y); if (i) g.lineTo(px, py); else g.moveTo(px, py); });
  g.closePath();
  g.fillStyle = "rgba(255, 79, 216, 0.08)"; g.fill();
  g.strokeStyle = "rgba(255, 79, 216, 0.45)"; g.lineWidth = 1; g.stroke();
  const [sx, sy] = P(ap.course_x, ap.course_y), [tx, ty] = P(ap.x, ap.y);
  g.setLineDash([4, 6]); g.beginPath(); g.moveTo(sx, sy); g.lineTo(tx, ty); g.stroke(); g.setLineDash([]);
}

// the approach label and the other pads; a pad grows with the zoom (~40 m)
const PAD_M = 40;
function padAvoid(g, data, P) {
  const out = [];
  g.font = "bold 13px monospace";
  for (const key of ["parked", "ship"]) {
    const v = data[key];
    if (!v) continue;
    const [px, py] = P(v.x, v.y);
    out.push({ x: px - 18, y: py - 18, w: 36, h: 36 });
    out.push({ x: px + 20, y: py - 8, w: g.measureText("▼ " + vehicleLabel(key, v)).width, h: 14 });
  }
  const ap = data.approach;
  if (ap && data.me && ap.x !== null && ap.x !== undefined) {
    const [px, py] = P(ap.x, ap.y);
    out.push({ x: px + 14, y: py - 26, w: g.measureText(t("APPROACH") + " " + ap.name).width, h: 14 });
  }
  return out;
}
function drawPads(g, data, P, view, placed) {
  const pads = data.marks.filter((m) => m.kind === "pad" && m.x !== null);
  if (!pads.length) return;
  const h = Math.max(9, Math.min(28, PAD_M * view.zoom / 2));
  const avoid = placed.concat(padAvoid(g, data, P));
  const hit = (r) => avoid.some((q) => r.x < q.x + q.w && q.x < r.x + r.w && r.y < q.y + q.h && q.y < r.y + r.h);
  const at = pads.map((m) => P(m.x, m.y));
  at.forEach(([px, py]) => avoid.push({ x: px - h - 2, y: py - h - 2, w: 2 * h + 4, h: 2 * h + 4 }));
  pads.forEach((m, i) => {
    const [px, py] = at[i];
    g.fillStyle = C.bg; g.globalAlpha = 0.9;
    g.fillRect(px - h - 2, py - h - 2, 2 * h + 4, 2 * h + 4);
    g.globalAlpha = 1; g.strokeStyle = TONE.pad; g.lineWidth = 2;
    g.strokeRect(px - h, py - h, 2 * h, 2 * h);
    const num = (m.label || "").replace(/^Pad\s*/i, "");
    g.font = "bold " + Math.max(10, Math.round(h * 1.1)) + "px monospace";
    g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = TONE.pad;
    if (num) g.fillText(num, px, py + 1);
    g.textAlign = "left"; g.textBaseline = "alphabetic"; g.font = "bold 12px monospace";
    const txt = t("Pad {n}", { n: num || "?" }), w = g.measureText(txt).width;
    const spots = [[h + 6, 4], [-w - h - 6, 4], [-w / 2, h + 15], [-w / 2, -h - 6]];
    let [dx, dy] = spots[0];
    for (const [sx, sy] of spots) {
      if (!hit({ x: px + sx, y: py + sy - 11, w, h: 13 })) { [dx, dy] = [sx, sy]; break; }
    }
    avoid.push({ x: px + dx, y: py + dy - 11, w, h: 13 });
    g.lineWidth = 4; g.strokeStyle = C.bg; g.strokeText(txt, px + dx, py + dy);
    g.fillStyle = TONE.pad; g.fillText(txt, px + dx, py + dy);
    g.lineWidth = 1;
  });
}

// where the approach label goes (above right of the target's diamond) and the box it takes
function approachLabel(g, data, P) {
  const ap = data.approach;
  if (!ap || !data.me || ap.x === null || ap.x === undefined) return null;
  const [px, py] = P(ap.x, ap.y), txt = t("APPROACH") + " " + ap.name;
  const font = g.font;
  g.font = "bold 13px monospace";
  const w = g.measureText(txt).width;
  g.font = font;
  return { txt, x: px + 14, y: py - 14, box: { x: px + 14, y: py - 26, w, h: 15 } };
}

export function drawMap(g, data, view, W, H, opt = {}) {
  const turned = !!opt.headingUp, rot = turned ? (opt.rot || 0) : 0, cs = Math.cos(rot), sn = Math.sin(rot);
  const P = turned ? (x, y) => {
    const dx = x - view.panX, dy = y - view.panY;
    return [W / 2 + (dx * cs - dy * sn) * view.zoom, H / 2 - (dx * sn + dy * cs) * view.zoom];
  } : (x, y) => [W / 2 + (x - view.panX) * view.zoom, H / 2 - (y - view.panY) * view.zoom];
  // grid + scale
  const step = niceStep(80 / view.zoom);
  g.strokeStyle = COL.grid; g.lineWidth = 1;
  const x0 = view.panX - W / 2 / view.zoom, x1 = view.panX + W / 2 / view.zoom;
  const y0 = view.panY - H / 2 / view.zoom, y1 = view.panY + H / 2 / view.zoom;
  if (turned) gridTurned(g, P, view, W, H, step);
  else {
    g.beginPath();
    for (let x = Math.floor(x0 / step) * step; x <= x1; x += step) { const [px] = P(x, 0); g.moveTo(px, 0); g.lineTo(px, H); }
    for (let y = Math.floor(y0 / step) * step; y <= y1; y += step) { const [, py] = P(0, y); g.moveTo(0, py); g.lineTo(W, py); }
    g.stroke();
  }
  g.fillStyle = COL.dim; g.font = "11px monospace";
  g.fillText((step >= 1000 ? fmt(step / 1000, 1) + " km" : step + " m") + " / " + t("square") + (turned ? "" : "   N ↑"), 10, H - 10);
  if (turned) northMark(g, W, rot);
  // colony circles - E10: the species being worked on bright, others dimmed
  const act = data.active;
  for (const b of data.bio) {
    if (!b.range_m) continue;
    for (const [x, y] of b.points) {
      const [px, py] = P(x, y);
      g.setLineDash([4, 4]);
      g.lineWidth = b.active ? 2 : 1;
      g.strokeStyle = b.done ? alpha("green", .35) : b.active ? alpha("amber", .95)
        : act ? alpha("amber", .22) : alpha("amber", .55);
      g.beginPath(); g.arc(px, py, b.range_m * view.zoom, 0, Math.PI * 2); g.stroke();
      g.setLineDash([]); g.lineWidth = 1;
    }
  }
  // track
  for (const s of data.track) {
    g.strokeStyle = COL[s.mode] || COL.ship; g.lineWidth = s.mode === "ship" ? 1 : 2;
    g.globalAlpha = s.mode === "ship" ? 0.6 : 0.95;
    g.beginPath();
    s.pts.forEach(([x, y], i) => { const [px, py] = P(x, y); i ? g.lineTo(px, py) : g.moveTo(px, py); });
    g.stroke(); g.globalAlpha = 1;
  }
  // marks: icons always, labels only where they fit (newest first; the
  // same text at the same spot once - a Brain Tree codex entry and its
  // samples used to print on top of each other)
  g.font = "12px monospace";
  const placed = [], seen = new Set();
  const hit = (r) => placed.some((q) => r.x < q.x + q.w && q.x < r.x + r.w && r.y < q.y + q.h && q.y < r.y + r.h);
  // B1 (5.6): the approach label names the targeted settlement - its place is
  // kept free first, and the settlement's own label is left out
  const apAt = approachLabel(g, data, P);
  if (apAt) placed.push(apAt.box);
  for (const m of data.marks) {
    if (m.x === null || m.kind === "pad") continue;      // pads: drawn on top, below (drawPads)
    const [px, py] = P(m.x, m.y);
    const hi = markActive(m, act);
    g.globalAlpha = hi === false ? 0.3 : 1;
    g.fillStyle = TONE[m.kind] || COL.text;
    if (hi) { g.font = "bold 15px monospace"; g.fillText(ICON[m.kind] || "·", px - 5, py + 5); g.font = "12px monospace"; }
    else g.fillText(ICON[m.kind] || "·", px - 4, py + 4);
    g.globalAlpha = 1;
    placed.push({ x: px - 5, y: py - 6, w: 10, h: 12 });
  }
  if (view.zoom > 0.05) {
    for (const m of [...data.marks].reverse()) {
      if (m.x === null || !["bio_log", "bio_sample", "codex", "settlement", "material", "rig"].includes(m.kind)) continue;
      if (apAt && m.kind === "settlement" && m.label === data.approach.name) continue;
      const txt = (m.label || "").slice(0, 26);
      const [px, py] = P(m.x, m.y);
      const key = txt + "@" + Math.round(px / 24) + "," + Math.round(py / 24);
      if (!txt || seen.has(key)) continue;
      const w = g.measureText(txt).width;
      for (const [dx, dy] of [[8, -6], [8, 14], [-w - 8, -6], [-w - 8, 14], [-w / 2, -14], [-w / 2, 22]]) {
        const r = { x: px + dx, y: py + dy - 11, w, h: 13 };
        if (hit(r)) continue;
        placed.push(r); seen.add(key);
        const hi = markActive(m, act);
        g.globalAlpha = hi === false ? 0.4 : 1;
        g.fillStyle = hi ? COL.text : COL.dim; g.fillText(txt, px + dx, py + dy);
        g.globalAlpha = 1;
        break;
      }
    }
  }
  drawPads(g, data, P, view, placed);
  // the vehicles to get back to: ring, label, dashed line from you
  for (const [key, colr] of [["parked", COL.srv], ["ship", COL.ship]]) {
    const v = data[key];
    if (!v) continue;
    const [px, py] = P(v.x, v.y);
    if (data.me) {
      const [mx, my] = P(0, 0);
      g.setLineDash([6, 5]); g.strokeStyle = colr; g.globalAlpha = 0.7; g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(mx, my); g.lineTo(px, py); g.stroke();
      g.setLineDash([]); g.globalAlpha = 1;
    }
    g.strokeStyle = colr; g.lineWidth = 2;
    g.beginPath(); g.arc(px, py, 11, 0, Math.PI * 2); g.stroke();
    g.beginPath(); g.arc(px, py, 17, 0, Math.PI * 2); g.globalAlpha = 0.4; g.stroke(); g.globalAlpha = 1;
    g.fillStyle = colr; g.font = "bold 13px monospace";
    g.fillText((key === "parked" ? "◆ " : "▼ ") + vehicleLabel(key, v), px + 20, py + 4);
  }
  // 17.12.2026: the targeted settlement - dashed course line and a diamond
  const ap = data.approach;
  if (ap && data.me && ap.x !== null && ap.x !== undefined) {
    if (ap.course_x !== null && ap.course_x !== undefined) drawCorridor(g, ap, P);
    const [mx, my] = P(0, 0), [px, py] = P(ap.x, ap.y);
    const colr = ap.state === "high" || ap.state === "low" ? C.amber : COL.ship;
    g.setLineDash([10, 6]); g.strokeStyle = colr; g.globalAlpha = 0.8; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(mx, my); g.lineTo(px, py); g.stroke();
    g.setLineDash([]); g.globalAlpha = 1; g.lineWidth = 2;
    g.beginPath(); g.moveTo(px, py - 12); g.lineTo(px + 12, py); g.lineTo(px, py + 12); g.lineTo(px - 12, py); g.closePath(); g.stroke();
    g.fillStyle = colr; g.font = "bold 13px monospace";
    g.fillText(apAt.txt, apAt.x, apAt.y);   // above: vehicle labels sit at the right
  }
  // you
  if (data.me) {
    const [px, py] = P(0, 0);
    const h = ((data.me.heading || 0) * Math.PI) / 180;
    g.save(); g.translate(px, py); g.rotate(h - rot);
    g.fillStyle = COL[data.me.mode] || COL.ship;
    g.beginPath(); g.moveTo(0, -10); g.lineTo(6, 7); g.lineTo(0, 3); g.lineTo(-6, 7); g.closePath(); g.fill();
    g.restore();
  }
}
