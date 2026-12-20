// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// STAR CHART NEARBY (5.6.0): the GALAXY 3D layer around your ship - built here,
// shown by galaxy3d.js. Data from /api/cartography (fis/cartography.py).
//
// A holo dome over the near range (rings every 10 ly in the galactic plane,
// the panel range as a faint globe), stars as glows in the colour of their
// class, a green ring for visited, a grey one for "name only", amber diamonds
// for numbers missing in a known boxel, violet points for boxels of mass code
// a/b never checked, and the flight order as a dashed amber line.
// Galactic coordinates as galaxy3d.js: Three.js (x, y, -z).

const STAR = [
  [/^O/, 0x9bb0ff, 1.6], [/^B/, 0xaabfff, 1.45], [/^A/, 0xcad7ff, 1.3], [/^F/, 0xf8f7ff, 1.2], [/^G/, 0xfff1d8, 1.15],
  [/^K/, 0xffcf96, 1.05], [/^M/, 0xff9f5a, 0.95], [/^L/, 0xff7a4a, 0.8], [/^T/, 0xd05a5a, 0.72], [/^Y/, 0x8a4a5a, 0.65],
  [/^D/, 0xe8f0ff, 0.7], [/^N/, 0x7fd8ff, 0.9], [/^H/, 0x9a7cff, 1.0], [/^W/, 0x9fd0ff, 1.3], [/^(C|S|MS)/, 0xff6a3a, 1.2],
  [/^(TTS|AeBe)/, 0xffc070, 1.0]];
const HOLO = 0x3ef2e0, GREEN = 0x7cff6b, GREY = 0x8aa3a0, AMBER = 0xffb23e, AFTER = 0xb38a4a;
const SEEN = 14;        // a star keeps the size it has at this distance (ly) when farther away ...
const GROW = 2.5;       // ... but grows at most this much, so the chart stays readable from outside

/** Colour and size of a star class; unknown class: a grey glow. */
export function starOf(cls) {
  if (!cls) return [GREY, 0.8];
  for (const [re, col, s] of STAR) if (re.test(cls)) return [col, s];
  return [GREY, 0.9];
}

function tex(THREE, draw) {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  draw(c.getContext("2d"));
  return new THREE.CanvasTexture(c);
}
function glow(THREE, hard) {
  return tex(THREE, (g) => {
    const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    r.addColorStop(0, "rgba(255,255,255,1)"); r.addColorStop(hard ? 0.25 : 0.12, "rgba(255,255,255,.85)");
    r.addColorStop(hard ? 0.45 : 0.35, "rgba(255,255,255,.18)"); r.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = r; g.fillRect(0, 0, 64, 64);
  });
}
const ring = (THREE) => tex(THREE, (g) => { g.strokeStyle = "#fff"; g.lineWidth = 3; g.beginPath(); g.arc(32, 32, 26, 0, Math.PI * 2); g.stroke(); });
const diamond = (THREE) => tex(THREE, (g) => {
  g.strokeStyle = "#fff"; g.lineWidth = 3; g.beginPath(); g.moveTo(32, 6); g.lineTo(58, 32); g.lineTo(32, 58); g.lineTo(6, 32); g.closePath(); g.stroke();
  g.fillStyle = "rgba(255,255,255,.25)"; g.fill();
});

/** Build the chart for data c (cartography.build). Returns { group, tick(camPos), centroid }. */
export function createStarChart(THREE, c) {
  const V = (o) => new THREE.Vector3(o.x, o.y, -o.z);
  const group = new THREE.Group();
  const you = V(c.you), R = c.radius || 20;
  const T = { glow: glow(THREE, false), core: glow(THREE, true), ring: ring(THREE), diamond: diamond(THREE) };
  const scaled = [];                      // [object, base scale] kept readable by distance
  const sprite = (map, colour, opacity, size, additive) => {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map, color: colour, transparent: true, opacity, depthWrite: false,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending }));
    s.scale.setScalar(size);
    return s;
  };
  const line = (pts, colour, opacity) => new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color: colour, transparent: true, opacity }));

  // holo dome: latitude and meridian rings over the radius, plane rings every 10 ly
  const dome = new THREE.Group(); dome.position.copy(you); group.add(dome);
  for (let k = -3; k <= 3; k++) {
    const y = R * k / 4, r = Math.sqrt(R * R - y * y), pts = [];
    for (let i = 0; i <= 96; i++) { const a = i / 96 * Math.PI * 2; pts.push(new THREE.Vector3(r * Math.cos(a), y, r * Math.sin(a))); }
    dome.add(line(pts, HOLO, 0.10));
  }
  for (let m = 0; m < 12; m++) {
    const a = m / 12 * Math.PI * 2, pts = [];
    for (let i = 0; i <= 48; i++) { const b = -Math.PI / 2 + i / 48 * Math.PI; pts.push(new THREE.Vector3(R * Math.cos(b) * Math.cos(a), R * Math.sin(b), R * Math.cos(b) * Math.sin(a))); }
    dome.add(line(pts, HOLO, 0.10));
  }
  for (let r = 10; r < R; r += 10) {
    const pts = []; for (let i = 0; i <= 128; i++) { const a = i / 128 * Math.PI * 2; pts.push(new THREE.Vector3(r * Math.cos(a), 0, r * Math.sin(a))); }
    dome.add(line(pts, HOLO, 0.16));
  }
  for (let m = 0; m < 8; m++) { const a = m / 8 * Math.PI * 2; dome.add(line([new THREE.Vector3(), new THREE.Vector3(R * Math.cos(a), 0, R * Math.sin(a))], HOLO, 0.16)); }
  if (c.panel && c.panel < R) {
    dome.add(new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.SphereGeometry(c.panel, 24, 12)),
      new THREE.LineBasicMaterial({ color: HOLO, transparent: true, opacity: 0.07 })));
  }

  // known systems: glow + core in the class colour, rings for visited / name only, a drop line to your plane
  for (const s of c.systems) {
    if (c.you.name && s.n === c.you.name) continue;
    const [col, sz] = starOf(s.star), p = V(s);
    const op = (s.level === "stub" ? 0.35 : s.level === "visited" ? 1 : 0.7) * (s.star ? 1 : 0.6);   // class unknown: fainter
    const g = new THREE.Group(); g.position.copy(p);
    g.add(sprite(T.glow, col, op, 2.4 * sz, true), sprite(T.core, 0xffffff, op * 0.9, 0.55 * sz, true));
    if (s.level === "visited") g.add(sprite(T.ring, GREEN, 0.8, 1.9 * sz));
    if (s.level === "stub") g.add(sprite(T.ring, GREY, 0.55, 1.5));
    group.add(g); scaled.push([g, 1]);
    group.add(line([p, new THREE.Vector3(p.x, you.y, p.z)], col, 0.12));
  }
  // numbers missing in a known boxel (gap), and the next after the highest
  for (const q of c.gaps) {
    const s = sprite(T.diamond, q.kind === "gap" ? AMBER : AFTER, q.kind === "gap" ? 0.95 : 0.6, q.kind === "gap" ? 1.1 : 0.85);
    s.position.copy(V(q)); group.add(s); scaled.push([s, s.scale.x]);
  }
  // boxels never checked: points, a brighter violet for mass code a
  if (c.unchecked.length) {
    const pos = [], col = [];
    for (const u of c.unchecked) { pos.push(u.x, u.y, -u.z); col.push(...(u.mc === "a" ? [0.6, 0.45, 0.95] : [0.42, 0.36, 0.7])); }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    group.add(new THREE.Points(g, new THREE.PointsMaterial({ size: 3, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.6 })));
  }
  // the flight order from you
  if (c.order && c.order.points.length) {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([you, ...c.order.points.map(V)]),
      new THREE.LineDashedMaterial({ color: AMBER, dashSize: 0.8, gapSize: 0.5, transparent: true, opacity: c.order.source === "plugin" ? 0.6 : 0.35 }));
    l.computeLineDistances(); group.add(l);
  }
  // where most known systems are: the first look in the room
  const centroid = new THREE.Vector3();
  for (const s of c.systems) centroid.add(V(s).sub(you));
  if (centroid.lengthSq() === 0) centroid.set(0, 0, -1);

  return {
    group,
    you,
    radius: R,
    centroid: centroid.normalize(),
    /** keep the stars readable: beyond SEEN ly they grow with the distance, up to GROW */
    tick(cam) { for (const [o, base] of scaled) o.scale.setScalar(base * Math.min(GROW, Math.max(1, cam.distanceTo(o.position) / SEEN))); },
    dispose() { group.traverse((n) => { if (n.geometry) n.geometry.dispose(); if (n.material) { if (n.material.map) n.material.map.dispose(); n.material.dispose(); } }); },
  };
}
