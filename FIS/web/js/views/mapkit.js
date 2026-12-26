// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// Shared drawing parts of the GALAXY maps, 2D and 3D: labels that never lie on
// each other, the numbered mark of a next hop, the outline of a boxel survey.

import { C, alpha } from "../ui.js";

const PLACES = [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [1, 1], [-1, -1], [-1, 1]];

/** Does the line [x0, y0, x1, y1] touch the box [left, top, right, bottom]? */
export function crosses(l, b) {
  let t0 = 0, t1 = 1;
  const dx = l[2] - l[0], dy = l[3] - l[1];
  for (const [p, q] of [[-dx, l[0] - b[0]], [dx, b[2] - l[0]], [-dy, l[1] - b[1]], [dy, b[3] - l[1]]]) {
    if (p === 0) { if (q < 0) return false; continue; }
    const r = q / p;
    if (p < 0) t0 = Math.max(t0, r); else t1 = Math.min(t1, r);
    if (t0 > t1) return false;
  }
  return true;
}

/** Labels of one frame: add(x, y, text, opts), then draw() puts them where no other label lies and as few
    lines as possible pass - the highest rank first. block() keeps a box free, line() names a drawn line.
    opts: colour, rank, gap (px from the point), size, must (drawn even without a free place). */
export function labels(g, W, H) {
  const list = [], taken = [], lines = [];
  const hits = (b) => taken.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
  return {
    add(x, y, text, o = {}) { if (text && x > -40 && y > -20 && x < W + 40 && y < H + 20) list.push(Object.assign({ x, y, text, rank: 0, gap: 9, size: 11, colour: C.dim }, o)); },
    block(x0, y0, x1, y1) { taken.push([x0, y0, x1, y1]); },
    line(x0, y0, x1, y1) { if (Math.max(x0, x1) > 0 && Math.min(x0, x1) < W && Math.max(y0, y1) > 0 && Math.min(y0, y1) < H) lines.push([x0, y0, x1, y1]); },
    draw() {
      list.sort((a, b) => b.rank - a.rank);
      let n = 0;
      for (const l of list) {
        g.font = (l.bold ? "600 " : "") + l.size + "px monospace";
        const w = g.measureText(l.text).width, h = l.size + 3;
        let best = null;
        const far = l.gap * 4.4 + w + h, about = [l.x - far, l.y - far, l.x + far, l.y + far], near = lines.filter((s) => crosses(s, about));
        for (const reach of [1, 2.6, 4.4]) {
          for (const [dx, dy] of PLACES) {
            const cx = l.x + dx * (l.gap * reach + (dx ? w / 2 : 0)), cy = l.y + dy * (l.gap * reach + h / 2);
            const b = [cx - w / 2 - 2, cy - h / 2, cx + w / 2 + 2, cy + h / 2];
            if (b[0] < 2 || b[1] < 2 || b[2] > W - 2 || b[3] > H - 2 || hits(b)) continue;
            // stepping aside costs as much as one line through the name: a far place only when it is clearly freer
            let cost = reach - 1; for (const s of near) if (crosses(s, b)) cost += 1.5;
            if (!best || cost < best.cost) best = { b, cx, cy, cost, far: reach > 1 };
          }
          if (best && best.cost <= reach - 1) break;
        }
        if (!best) { if (!l.must) continue; best = { b: [l.x + l.gap, l.y - h / 2, l.x + l.gap + w, l.y + h / 2], cx: l.x + l.gap + w / 2, cy: l.y }; }
        taken.push(best.b); n++;
        if (best.far) {                                    // a thin leader to a label that had to step aside
          g.strokeStyle = l.colour; g.globalAlpha = .45; g.lineWidth = 1; g.beginPath(); g.moveTo(l.x, l.y);
          g.lineTo(Math.max(best.b[0], Math.min(best.b[2], l.x)), Math.max(best.b[1], Math.min(best.b[3], l.y))); g.stroke(); g.globalAlpha = 1;
        }
        g.textBaseline = "middle"; g.lineWidth = 3.5; g.lineJoin = "round"; g.strokeStyle = alpha("panel", .85);
        g.strokeText(l.text, best.b[0] + 2, best.cy); g.fillStyle = l.colour; g.fillText(l.text, best.b[0] + 2, best.cy); g.textBaseline = "alphabetic";
      }
      return n;
    },
  };
}

/** The mark of next hop number i (0 = the best): brackets round the star, its number at the corner. */
export function hopMark(g, x, y, i, r = 11) {
  const c = i ? alpha("green", .7) : C.green, k = r * .55;
  g.strokeStyle = c; g.lineWidth = i ? 1.2 : 2; g.beginPath();
  for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { g.moveTo(x + sx * r, y + sy * (r - k)); g.lineTo(x + sx * r, y + sy * r); g.lineTo(x + sx * (r - k), y + sy * r); }
  g.stroke();
  g.font = "600 10px monospace"; g.fillStyle = i ? alpha("panel", .9) : C.green; g.fillRect(x + r - 4, y - r - 8, 12, 12);
  g.strokeStyle = c; g.lineWidth = 1; g.strokeRect(x + r - 3.5, y - r - 7.5, 11, 11);
  g.fillStyle = i ? C.green : C.ink || "#04110f"; g.textAlign = "center"; g.fillText(String(i + 1), x + r + 2, y - r + 1.5); g.textAlign = "start";
}

/** The edges of cubes of size s, each once: { hull, inner } as flat [x, y, z, x, y, z ...] by status.
    An edge four cubes share lies inside and is dropped, one on a flat face is inner, the rest is the hull. */
export function boxelEdges(boxels, s) {
  const seen = new Map(), h = s / 2, key = (v) => Math.round(v * 4);
  for (const b of boxels) {
    for (let ax = 0; ax < 3; ax++) for (const u of [-h, h]) for (const v of [-h, h]) {
      const c = [b.x, b.y, b.z], a1 = (ax + 1) % 3, a2 = (ax + 2) % 3;
      const p = c.slice(), q = c.slice(); p[ax] -= h; q[ax] += h; p[a1] += u; q[a1] += u; p[a2] += v; q[a2] += v;
      const k = p.map(key).join() + ">" + ax, e = seen.get(k);
      if (e) { e.n++; if (RANK[b.status] > RANK[e.st]) e.st = b.status; } else seen.set(k, { p, q, n: 1, st: b.status });
    }
  }
  const out = { hull: {}, inner: {} };
  for (const e of seen.values()) if (e.n < 4) { const t = out[e.n === 2 ? "inner" : "hull"]; (t[e.st] = t[e.st] || []).push(...e.p, ...e.q); }
  return out;
}
const RANK = { unchecked: 0, open: 1, closed: 2 };
