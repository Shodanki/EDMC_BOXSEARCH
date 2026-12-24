// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// Scene preparation shared by the 3D view and the 2D fallback:
// scaling (log/linear), display sizes, colours, label layout with declutter.
//
// Coordinates: the server sends light seconds in the orbital frame
// (x, y in the reference plane, z out of it). The journal's angles run
// clockwise, so +z points BELOW the plane of the game's system map (measured
// on a screenshot, 23.12.2026; distances cannot tell). Scene space is Three.js
// style, Y up: scene = [x, -z, -y].

import { fixLabel, C, alpha } from "../ui.js";

export const COLOURS = {
  "star-o": "#9BB0FF", "star-b": "#AABFFF", "star-a": "#CAD7FF", "star-f": "#F8F7FF",
  "star-g": "#FFF4E8", "star-k": "#FFD2A1", "star-m": "#FFB27A",
  // brown dwarfs (SB2, 19.11.): deep red to magenta, darker than any M star
  "star-l": "#C4482E", "star-t": "#A3406E", "star-y": "#74405E",
  // more than a first letter (5.6.0): T Tauri and Herbig stars, carbon stars and their kin
  "star-tts": "#FFC070", "star-aebe": "#FFC070", "star-c": "#FF6A3A",
  "star-x": "#FFFFFF", "star-remnant": "#E6F0FF",
  elw: "#4FA3FF", water: "#3E7BFF", ammonia: "#C9B25A", gas: "#D9A46A", icy: "#BFE3F2",
  metal: "#C9C3B5", rocky: "#A88C74", rockyice: "#9FB3B8", other: "#8FA3A0",
  // 19.12.2026: metal rich darker than high metal content; gas giants by Sudarsky class or by their life
  metalrich: "#8F8A84", "gas-1": "#D9A46A", "gas-2": "#E6DDC4", "gas-3": "#8FB0DA", "gas-4": "#6A6F8C",
  "gas-5": "#B9B48E", "gas-water": "#7DB7A6", "gas-ammonia": "#D29A5C", "gas-helium": "#CFCFC8",
  watergiant: "#9CC7E0",
};
// the interface colours come from the theme tokens (ui.js C); the table above is physics
export const UI = C;
export const RING_COLOURS = { icy: "#CFE6F2", rocky: "#B79C80", metallic: "#B9B4AC", metalrich: "#D8B98A", other: "#DCC8AA" };
export const ringClass = (c) => String(c || "").replace("eRingClass_", "").replace(/[$; -]/g, "").toLowerCase().replace("metalic", "metallic");
// SB2: how strongly a star glows (1 = full); brown dwarfs barely shine
const GLOW = { "star-l": 0.35, "star-t": 0.18, "star-y": 0.1 };

const len = (v) => Math.hypot(v[0], v[1], v[2]);
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const toScene = (p) => [p[0], -p[2], -p[1]];

// log scale: units per decade of light seconds, by hierarchy level
const F0 = (r) => 12 * Math.log10(1 + r);               // around the arrival star
// around a distant star: spread from 10 LS on (own-5, 17.11.: 8·log10(1+r)
// drew 325 and 529 LS 1.7 units apart - two groups 203 LS apart nearly
// touched; now 2.9)
const FSTAR = (r) => 14 * Math.log10(1 + r / 10);
// around a planet (5.0): linear up to 20 LS outside the planet's sphere and
// rings, so 3 LS more is the same step for every moon (the log steps of 4.x
// drew 3 and 6 LS only 13 % apart); beyond 20 LS the old log steps go on.
// `a` is where 0 LS lies: clear of the planet, its drawn rings and the moon.
// own-5 (17.11.): plus 0.3·log10(1 + distance / planet radius) - a moon at
// 31 planet radii (C 2 a, 0.31 LS) nearly touched its planet; monotone, so
// the order and the linear steps between moons stay
const MOON_LIN = 20, MOON_K = 0.33, LS_KM = 299792.458;
const moonScale = (a, rp) => (r) => a + (rp ? 0.3 * Math.log10(1 + r * LS_KM / rp) : 0)
  + (r <= MOON_LIN ? MOON_K * r : MOON_K * MOON_LIN + 2.2 * Math.log10((1 + 20 * r) / (1 + 20 * MOON_LIN)));

// display size of a body in scene units (log mode)
function sizeOf(b) {
  const rk = b.radius_km || (b.kind === "Star" ? 500000 : 2000);
  const size = Math.min(2.6, Math.max(0.28, 0.22 + 0.36 * Math.log10(1 + rk / 1000)));
  return b.kind === "Star" ? size * 1.35 : size;
}

// how far a planet reaches in the drawing: its sphere or its widest ring
function reachOf(b) {
  const size = sizeOf(b);
  const rings = (b.rings || []).filter((r) => !r.belt && r.outer_km && b.radius_km);
  return Math.max(size, ...rings.map((r) => size * ringRatio(r.outer_km / b.radius_km)));
}

// ring radius in planet radii; very wide rings (some reach 15 LS) are
// compressed beyond 2.5 radii so they do not swallow the whole system
function ringRatio(r) {
  return r <= 2.5 ? r : 2.5 + 2 * Math.log10(r / 2.5);
}

function warp(vec, f) {
  const r = len(vec);
  if (r < 1e-9) return [0, 0, 0];
  return mul(vec, f(r) / r);
}

// SB1 (19.11.): a far companion star with bodies of its own is pushed out
// until its drawn group clears everything nearer to the arrival star. On the
// log scale alone B of Synuefe AZ-K b27-1 (163 000 LS) sat at 62.6 units, its
// planets up to 37 units around it - B 5 was drawn beside A 8 (2 510 LS).
// Returns body_id -> factor on the star's log position (only factors > 1).
// clear space between the groups: a quarter of their reach (the oblique view
// shortens the gap), at least 3 units
const farGap = (r) => Math.max(3, 0.25 * r);
function farPush(bodies, byId, topLevel) {
  const under = (x, b) => {                          // is x a descendant of b?
    for (let p = byId.get(x.parent_id), n = 0; p && n < 32; p = byId.get(p.parent_id), n++) {
      if (p.body_id === b.body_id) return true;
    }
    return false;
  };
  const drawn = bodies.filter((x) => x.kind === "Star" || x.kind === "Planet");
  const push = new Map();
  for (const b of drawn) {
    const d = len(b.pos);
    if (b.kind !== "Star" || d < 1 || !topLevel(b)) continue;
    const own = drawn.filter((x) => under(x, b));
    if (!own.length) continue;
    const reach = Math.max(...own.map((x) => FSTAR(len(sub(x.pos, b.pos))) + sizeOf(x)));
    const near = drawn.filter((x) => x !== b && !own.includes(x) && len(x.pos) < d);
    const r0 = Math.max(0, ...near.map((x) => F0(len(x.pos)) + sizeOf(x)));
    const k = (r0 + reach + farGap(r0 + reach)) / F0(d);
    if (k > 1) push.set(b.body_id, k);
  }
  return push;
}

/**
 * Build the scene model from /api/system/... JSON.
 * mode: "log" | "lin". Returns { bodies, byId, route, rings, extent, fix }.
 */
/** Stars, planets and moons - what the game's own body count counts; belt clusters and rings are no bodies. */
export const bodyCount = (bodies) => (bodies || []).filter((b) => b.kind === "Star" || b.kind === "Planet").length;

/** What the SYSTEM head says about the databases: "" (known), "none" (in no database), "proven" (none had it when
 *  it was checked, one has it now), "stub" (only its name known), "inhabited" or "unchecked". */
export function dbNote(sys) {
  const src = (sys.known_sources || []).length > 0, lvl = sys.info_level;
  if (lvl === "checked") return src ? "proven" : "none";
  if (lvl === "stub" || lvl === "unchecked") return lvl;
  if (src) return "";
  return lvl === "inhabited" ? "inhabited" : "none";
}

export function buildScene(sys, mode = "log") {
  const byId = new Map(sys.bodies.map((b) => [b.body_id, b]));
  const maxR = Math.max(1, ...sys.bodies.map((b) => len(b.pos)));
  const LIN = 60 / maxR;
  const memo = new Map();

  const moonFns = new Map();
  function moonFn(b, parent) {
    if (!moonFns.has(b.body_id)) {
      const clear = (parent && parent.kind === "Planet" ? reachOf(parent) : 0) + sizeOf(b) + 0.15;
      moonFns.set(b.body_id, moonScale(clear, parent && parent.kind === "Planet" ? parent.radius_km : 0));
    }
    return moonFns.get(b.body_id);
  }

  function levelFn(b, anchorLen, relLen) {
    const parent = byId.get(b.parent_id);
    if (parent && parent.kind === "Planet") return moonFn(b, parent);
    // SB1: equal lengths = the arrival star around an unscanned barycentre;
    // anchor + FSTAR drew it 4.5 units beside its own planets' centre
    if (anchorLen < 1e-3 || relLen > anchorLen * 0.999) return F0;
    if (relLen < 50) return moonFn(b, parent);
    return FSTAR;
  }

  function anchorOf(b) {
    const parent = byId.get(b.parent_id);
    if (parent) return S(parent);
    return warp(b.ppos || [0, 0, 0], F0);
  }

  function S(b) {
    if (memo.has(b.body_id)) return memo.get(b.body_id);
    memo.set(b.body_id, [0, 0, 0]);              // cycle guard
    let p;
    if (mode === "lin") p = mul(b.pos, LIN);
    else {
      const pp = b.ppos || [0, 0, 0];
      const rel = sub(b.pos, pp);
      const f = levelFn(b, len(pp), len(rel));
      // top level: warp the absolute position (log is not additive, so
      // anchor + warp(rel) would shift a binary's arrival star off the origin)
      p = f === F0 ? mul(warp(b.pos, F0), push.get(b.body_id) || 1) : add(anchorOf(b), warp(rel, f));
    }
    memo.set(b.body_id, p);
    return p;
  }

  function orbitPts(b) {
    if (!b.orbit) return null;
    if (mode === "lin") return b.orbit.map((q) => toScene(mul(q, LIN)));
    const pp = b.ppos || [0, 0, 0];
    const f = levelFn(b, len(pp), len(sub(b.pos, pp)));
    if (f === F0) return b.orbit.map((q) => toScene(mul(warp(q, F0), push.get(b.body_id) || 1)));
    const a = anchorOf(b);
    return b.orbit.map((q) => toScene(add(a, warp(sub(q, pp), f))));
  }

  const isTop = (b) => {
    const pp = b.ppos || [0, 0, 0];
    return levelFn(b, len(pp), len(sub(b.pos, pp))) === F0;
  };
  const push = mode === "lin" ? new Map() : farPush(sys.bodies, byId, isTop);

  const bodies = [];
  for (const b of sys.bodies) {
    // only stars and planets are drawn; belt clusters and barycentres have
    // no orbit of their own and would pile up on their parent
    if (b.kind !== "Star" && b.kind !== "Planet") continue;
    let size = sizeOf(b);
    if (mode === "lin") size *= 0.6;
    const ring = (b.rings || []).filter((r) => !r.belt && r.outer_km && b.radius_km);
    bodies.push({
      id: b.body_id, src: b, kind: b.kind, short: b.short, group: b.group, moon: b.moon,
      p: toScene(S(b)), size, colour: COLOURS[b.colour] || COLOURS.other,
      glow: b.kind === "Star" ? (GLOW[b.colour] || 1) : 0,
      // SB1: pushed out - the label says how far it really is
      far: push.has(b.body_id) ? len(b.pos) : 0,
      orbit: orbitPts(b),
      // the equator's pole in scene space: rings lie in that plane, like the moons (5.0, K2)
      pole: b.pole ? toScene(b.pole) : null,
      // HZ2: a star with jet cones (neutron star, white dwarf) - no direction
      jet: b.jet === "neutron" || b.jet === "white_dwarf" ? b.jet : null,
      rings: ring.map((r) => ({ inner: size * ringRatio(r.inner_km / b.radius_km),
                                outer: size * ringRatio(r.outer_km / b.radius_km), colour: RING_COLOURS[ringClass(r.cls)] || RING_COLOURS.other })),
      flags: b.flags || {},
    });
  }
  const sById = new Map(bodies.map((b) => [b.id, b]));

  // route polyline: from the arrival star through the stops
  const legs = (sys.route && sys.route.legs) || [];
  const route = [];
  // R3: a route that starts at the carrier's body, not at the arrival star
  const st = sys.route && sys.route.start ? sById.get(sys.route.start.body_id) : null;
  let prev = st ? st.p : [0, 0, 0];
  for (const l of legs) {
    const tb = sById.get(l.body_id);
    if (!tb) continue;
    route.push({ ...l, a: prev, b: tb.p, isNext: sys.route.next === l.n });
    prev = tb.p;
  }

  // distance rings 1, 10, 100 ... LS (only those inside the system extent)
  const rings = [];
  for (let r = 10; r <= maxR * 3 && r <= 1e6; r *= 10) {
    rings.push({ ls: r, radius: mode === "lin" ? r * LIN : F0(r) });
  }
  const extent = Math.max(10, ...bodies.map((b) => len(b.p)));
  // 5.6: what the overview looks at - the middle of all bodies and how far they reach from
  // it. A system that lies on one side of its star filled only that corner of the map.
  const mid = [0, 1, 2].map((k) => { const v = bodies.map((b) => b.p[k]); return v.length ? (Math.min(...v) + Math.max(...v)) / 2 : 0; });
  const whole = { c: mid, r: Math.max(6, ...bodies.map((b) => len([0, 1, 2].map((k) => b.p[k] - mid[k])) + (b.kind === "Star" ? 2 : 0) * b.size)) };
  let fix = null;
  if (sys.fix && sById.get(sys.fix.body_id)) fix = { ...sys.fix, p: sById.get(sys.fix.body_id).p };
  return { bodies, byId: sById, route, rings, extent, whole, fix, mode };
}

/** Centre and radius of a planetary group (planet + moons) in scene units. */
export function groupBounds(scene, group) {
  const m = scene.bodies.filter((b) => b.group === group);
  if (!m.length) return null;
  const c = [0, 0, 0];
  for (const b of m) for (let i = 0; i < 3; i++) c[i] += b.p[i] / m.length;
  let r = 0;
  for (const b of m) r = Math.max(r, len(sub(b.p, c)) + b.size);
  // a lone planet still gets some surroundings (its neighbours, the route line)
  return { c, r: Math.max(r, 4), n: m.length };
}

/**
 * How far back the overview's camera stands so that every body is in the picture (5.6, user
 * 24.12.2026: bodies far out on the near side were cut off). It looks at c from the direction
 * dir (scene axes, y up); fov: the vertical field of view in degrees; aspect: width / height.
 * A body nearer to the camera needs more room than one behind c, so each is asked.
 */
export function overviewDistance(bodies, c, dir, fov, aspect) {
  const n = len(dir) || 1, f = dir.map((v) => v / n);          // from c to the camera
  const s = Math.hypot(f[0], f[2]);
  const right = s > 1e-6 ? [f[2] / s, 0, -f[0] / s] : [1, 0, 0];
  const up = [f[1] * right[2] - f[2] * right[1], f[2] * right[0] - f[0] * right[2], f[0] * right[1] - f[1] * right[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const tv = Math.tan(fov * Math.PI / 360) * 0.88, th = tv * Math.max(0.2, aspect || 1);   // 0.88: the edge is for the labels
  let d = 6;
  for (const b of bodies) {
    const q = sub(b.p, c), r = b.size || 0;
    d = Math.max(d, dot(q, f) + Math.max((Math.abs(dot(q, right)) + r) / th, (Math.abs(dot(q, up)) + r) / tv));
  }
  return d;
}

// ---------------------------------------------------------------------------
// overlay: labels with hairlines, declutter, moon groups (shared by 2D and 3D)
// ---------------------------------------------------------------------------

function overlaps(a, b) {
  return !(a.x + a.w < b.x || b.x + b.w < a.x || a.y + a.h < b.y || b.y + b.h < a.y);
}

/**
 * Draw all labels on the 2D overlay canvas.
 * project(p) -> {x, y, ok, depth}; state: { selected, hover, fixAge }.
 */
// HZ2 (user 05.12.): a star with jet cones gets a hazard ring - red for a
// neutron star, violet for a white dwarf. Which way the cones point is not in
// the game data (the journal has the axial tilt, not its direction), so no
// direction is drawn.
export function jetRing(s) {
  return { r1: s.rad + 6, r2: s.rad + 10 };
}
function drawJets(ctx2d, scene, screen) {
  for (const b of scene.bodies) {
    const s = screen.get(b.id);
    if (!s || (b.jet !== "neutron" && b.jet !== "white_dwarf")) continue;
    const col = b.jet === "neutron" ? "red" : "violet", ring = jetRing(s);
    ctx2d.save();
    ctx2d.strokeStyle = alpha(col, .85); ctx2d.lineWidth = 1.5;
    ctx2d.setLineDash([4, 3]);
    ctx2d.beginPath(); ctx2d.arc(s.x, s.y, ring.r1, 0, Math.PI * 2); ctx2d.stroke();
    ctx2d.setLineDash([]);
    ctx2d.strokeStyle = alpha(col, .35);
    ctx2d.beginPath(); ctx2d.arc(s.x, s.y, ring.r2, 0, Math.PI * 2); ctx2d.stroke();
    ctx2d.restore();
  }
}

export function drawOverlay(ctx2d, w, h, scene, project, state) {
  ctx2d.clearRect(0, 0, w, h);
  const dpr = window.devicePixelRatio || 1;
  ctx2d.save();
  ctx2d.scale(dpr, dpr);
  const W = w / dpr, H = h / dpr;
  const placed = [];
  const screen = new Map();
  for (const b of scene.bodies) {
    const s = project(b.p);
    if (s.ok && s.x > -50 && s.y > -50 && s.x < W + 50 && s.y < H + 50) {
      s.rad = state.radius ? state.radius(b) : 4;
      screen.set(b.id, s);
    }
  }

  // markers: first discovery (violet), bio (amber, dashed), selection
  ctx2d.lineWidth = 1;
  for (const b of scene.bodies) {
    const s = screen.get(b.id);
    if (!s) continue;
    const r = s.rad + 3;
    if (b.flags.first) {
      ctx2d.strokeStyle = UI.violet;
      ctx2d.beginPath(); ctx2d.arc(s.x, s.y, r, 0, Math.PI * 2); ctx2d.stroke();
    }
    if (b.flags.bio) {
      ctx2d.strokeStyle = b.flags.organics >= b.flags.bio ? alpha("amber", .45) : UI.amber;
      ctx2d.setLineDash([2, 3]);
      ctx2d.beginPath(); ctx2d.arc(s.x, s.y, r + 3, 0, Math.PI * 2); ctx2d.stroke();
      ctx2d.setLineDash([]);
    }
    if (b.id === state.selected) {
      ctx2d.strokeStyle = UI.amber;
      const q = r + 7;
      for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {   // corner brackets
        ctx2d.beginPath();
        ctx2d.moveTo(s.x + sx * q, s.y + sy * (q - 5)); ctx2d.lineTo(s.x + sx * q, s.y + sy * q);
        ctx2d.lineTo(s.x + sx * (q - 5), s.y + sy * q); ctx2d.stroke();
      }
    }
  }

  drawJets(ctx2d, scene, screen);

  // moon groups: collapse when the group fits in a few pixels
  const collapsed = new Map();   // group -> head id
  const groups = new Map();
  for (const b of scene.bodies) {
    if (!screen.has(b.id) || !b.group) continue;
    if (!groups.has(b.group)) groups.set(b.group, []);
    groups.get(b.group).push(b);
  }
  for (const [g, members] of groups) {
    if (members.length < 2) continue;
    let spread = 0;
    const s0 = screen.get(members[0].id);
    for (const m of members) { const s = screen.get(m.id); spread = Math.max(spread, Math.hypot(s.x - s0.x, s.y - s0.y)); }
    if (spread < 26) {
      const head = members.find((m) => !m.moon) || members[0];
      collapsed.set(g, { head: head.id, n: members.length - 1 });
    }
  }

  const nextLeg = scene.route.find((l) => l.isNext);
  const routeIds = new Set(scene.route.map((l) => l.body_id));
  const items = [];
  for (const b of scene.bodies) {
    const s = screen.get(b.id);
    if (!s) continue;
    const col = collapsed.get(b.group);
    if (col && col.head !== b.id && b.id !== state.selected && !(nextLeg && nextLeg.body_id === b.id)) continue;
    let pri = 10 + Math.min(9, b.size * 3);
    if (b.kind === "Star") pri = 60;
    if (routeIds.has(b.id)) pri = 50;
    if (b.flags.first || b.flags.bio) pri = Math.max(pri, 40);
    if (nextLeg && nextLeg.body_id === b.id) pri = 90;
    if (b.id === state.selected) pri = 95;
    if (b.id === state.hover) pri = 99;
    const tags = [];
    if (b.flags.first) tags.push(["◆", UI.violet]);
    if (b.flags.bio) tags.push(["BIO" + b.flags.bio, UI.amber]);
    if (b.flags.geo) tags.push(["GEO", "#E8A06A"]);
    if (b.flags.mapped) tags.push(["✓", UI.green]);
    if (b.flags.footfall) tags.push(["FF", UI.violet]);
    if (b.flags.settlement) tags.push(["⌂" + (b.flags.settlement > 1 ? b.flags.settlement : ""), UI.text]);
    let text = b.short || "?";
    if (b.jet) tags.push(["⚠", b.jet === "neutron" ? UI.red : UI.violet]);
    if (b.far) text += "  ≈" + (b.far >= 1000 ? Math.round(b.far / 1000) + "k" : Math.round(b.far)) + " LS";
    if (col && col.head === b.id && b.id !== state.selected) text += "  +" + col.n;
    items.push({ s, text, tags, pri, b, colour: b.id === state.selected ? UI.amber : (pri >= 90 ? UI.cyan : UI.text) });
  }
  // route leg labels at the mid point
  for (const l of scene.route) {
    const a = project(l.a), c = project(l.b);
    if (!a.ok || !c.ok) continue;
    const m = { x: (a.x + c.x) / 2, y: (a.y + c.y) / 2, ok: true };
    if (Math.hypot(a.x - c.x, a.y - c.y) < 12 + 7.3 * (l.label || "").length && !l.isNext) continue;   // 5.6: shorter than its own label
    items.push({ s: m, text: l.label, tags: [], pri: l.isNext ? 85 : (l.done ? 15 : 30), leg: true,
                 colour: l.isNext ? UI.amber : (l.done ? UI.dim : "#8FCFC8") });
  }
  // ring hotspots beside the ringed body (no position in the ring is known)
  for (const b of scene.bodies) {
    const s = screen.get(b.id);
    const hs = (b.src && b.src.rings || []).flatMap((r) => r.hotspots || []);
    if (!s || !hs.length) continue;
    const text = "◎ " + hs.slice(0, 3).map((h) => h.material + (h.count > 1 ? " ×" + h.count : "")).join(" · ")
      + (hs.length > 3 ? " +" + (hs.length - 3) : "");
    items.push({ s, text, tags: [], pri: b.id === state.selected ? 92 : 35, colour: "#E8C27A" });
  }
  // LAST FIX
  if (scene.fix && scene.fix.p) {
    const s = project(scene.fix.p);
    if (s.ok) items.push({ s, text: fixLabel(scene.fix), tags: [], pri: 100, fix: true, colour: C.white });
  }
  // distance rings
  for (const r of scene.rings) {
    const s = project([r.radius, 0, 0]);
    if (s.ok) items.push({ s, text: r.ls >= 1000 ? (r.ls / 1000) + "k LS" : r.ls + " LS", tags: [], pri: 3, ring: true, colour: "#3C5755" });
  }

  // your carrier: hull with bridge beside the body it parks at (journal
  // BodyID; the main star when that body is not in the scene), and the body a
  // pending jump goes to
  const carrierAt = (bodyId) => {
    const b = (bodyId !== null && bodyId !== undefined && scene.byId.get(bodyId))
      || scene.bodies.find((x) => x.kind === "Star") || scene.bodies[0];
    const s = b && screen.get(b.id);
    return s ? { x: s.x + (s.rad || 4) + 9, y: s.y + (s.rad || 4) + 7, ok: true, rad: 6 } : null;
  };
  const hull = (p, dashed) => {
    ctx2d.save();
    ctx2d.strokeStyle = UI.amber; ctx2d.fillStyle = dashed ? alpha("panel", .5) : alpha("panel", .9);
    ctx2d.lineWidth = 1.4; if (dashed) ctx2d.setLineDash([2, 2]);
    ctx2d.fillRect(p.x - 8, p.y - 3, 16, 6); ctx2d.strokeRect(p.x - 8, p.y - 3, 16, 6);
    ctx2d.setLineDash([]); ctx2d.fillStyle = UI.amber; ctx2d.fillRect(p.x + 2, p.y - 7, 3, 4);
    ctx2d.restore();
  };
  if (scene.carrier) {
    const p = carrierAt(scene.carrier.body_id);
    if (p) { hull(p, scene.carrier.expected); items.push({ s: p, text: scene.carrier.name || "FC", tags: [], pri: 88, colour: UI.amber }); }
  }
  if (scene.carrierIn) {
    const p = carrierAt(scene.carrierIn.body_id);
    if (p) { hull(p, true); items.push({ s: p, text: "→ " + (scene.carrierIn.name || "FC"), tags: [], pri: 86, colour: UI.amber }); }
  }

  // S2: stations and carriers you docked at, beside the body whose distance
  // from the star matches theirs (the game names no parent body)
  const star = scene.bodies.find((x) => x.kind === "Star") || scene.bodies[0];
  let atStar = 0;
  for (const p of scene.places || []) {
    const b = (p.near && scene.byId.get(p.near.body_id)) || (p.here_now ? star : null);
    const s = b && screen.get(b.id);
    if (!s) continue;
    const below = p.near ? 0 : 14 * atStar++;        // several without a body: one under the other
    const q = { x: s.x - (s.rad || 4) - 10, y: s.y + (s.rad || 4) + 9 + below, ok: true };
    items.push({ s: q, text: (p.favourite ? "★ " : "") + (p.kind === "carrier" ? "◈ " : "▣ ") + p.name, tags: [],
                 pri: p.favourite ? 72 : 44, colour: p.kind === "carrier" ? UI.amber : UI.text });
  }

  items.sort((a, b) => b.pri - a.pri);
  ctx2d.font = "12px " + getComputedStyle(document.body).getPropertyValue("--font-mono");
  const OFFS = [[14, -16], [14, 8], [-14, -16], [-14, 8], [0, -28], [0, 20], [26, -30], [-26, 22]];
  const budget = 140;
  let drawn = 0;
  for (const it of items) {
    if (drawn > budget) break;
    const tw = ctx2d.measureText(it.text).width + it.tags.reduce((s, t) => s + ctx2d.measureText(t[0]).width + 6, 0);
    const lh = 14;
    let spot = null;
    const rr = Math.min(120, (it.s.rad || 0));
    const offs = it.leg || it.ring ? [[0, -7], [0, 6], [8, -16], [-8, 10]]
      : OFFS.map(([dx, dy]) => [dx + Math.sign(dx) * rr * 0.75, dy + Math.sign(dy) * rr * 0.75]);
    for (const [dx, dy] of offs) {
      const x = dx >= 0 ? it.s.x + dx : it.s.x + dx - tw;
      const r = { x: x - 2, y: it.s.y + dy - 1, w: tw + 4, h: lh + 2 };
      if (it.leg || it.ring) r.x = it.s.x - tw / 2 - 2 + dx;
      if (r.x < 0 || r.y < 0 || r.x + r.w > W || r.y + r.h > H) continue;
      if (!placed.some((p) => overlaps(p, r))) { spot = r; break; }
    }
    if (!spot) {
      if (it.pri < 85) continue;     // thin out: only the important ones are forced
      spot = { x: it.s.x + 14, y: it.s.y - 16, w: tw + 4, h: lh + 2 };
    }
    placed.push(spot);
    drawn++;
    // hairline from the object to the label
    if (!it.leg && !it.ring) {
      ctx2d.strokeStyle = it.fix ? alpha("white", .7) : alpha("cyan", .45);
      ctx2d.lineWidth = 1;
      ctx2d.beginPath();
      const lx = spot.x + (spot.x > it.s.x ? 0 : spot.w);
      const ly = spot.y + spot.h - 1;
      ctx2d.moveTo(it.s.x, it.s.y);
      ctx2d.lineTo(lx, ly);
      ctx2d.lineTo(spot.x + (spot.x > it.s.x ? spot.w : 0), ly);
      ctx2d.stroke();
    }
    if (it.fix) {   // diamond marker: a reference, not a position
      ctx2d.strokeStyle = C.white;
      ctx2d.beginPath();
      ctx2d.moveTo(it.s.x, it.s.y - 9); ctx2d.lineTo(it.s.x + 9, it.s.y);
      ctx2d.lineTo(it.s.x, it.s.y + 9); ctx2d.lineTo(it.s.x - 9, it.s.y); ctx2d.closePath();
      ctx2d.setLineDash([3, 3]); ctx2d.stroke(); ctx2d.setLineDash([]);
    }
    ctx2d.fillStyle = alpha("bg", .62);
    ctx2d.fillRect(spot.x, spot.y, spot.w, spot.h - 2);
    ctx2d.fillStyle = it.colour;
    ctx2d.textBaseline = "top";
    let x = spot.x + 2;
    ctx2d.fillText(it.text, x, spot.y + 1);
    x += ctx2d.measureText(it.text).width + 6;
    for (const [t, c] of it.tags) {
      ctx2d.fillStyle = c;
      ctx2d.fillText(t, x, spot.y + 1);
      x += ctx2d.measureText(t).width + 6;
    }
  }
  ctx2d.restore();
  return screen;
}

/** Screen-space pick: nearest body within r pixels. */
export function pick(screen, scene, x, y, r = 14) {
  let best = null, bd = r;
  for (const b of scene.bodies) {
    const s = screen.get(b.id);
    if (!s) continue;
    const d = Math.hypot(s.x - x, s.y - y) - Math.min(10, (s.rad || 0));
    if (d < bd) { bd = d; best = b; }
  }
  return best;
}
