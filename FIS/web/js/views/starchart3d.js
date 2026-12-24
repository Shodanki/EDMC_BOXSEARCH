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
// a/b never checked, and your own flight list as a dashed
// amber line. What a jump cannot reach now is dimmed; createSky is the Milky Way band.
// Galactic coordinates as galaxy3d.js: Three.js (x, y, -z).

const STAR = [                 // first match wins: the names longer than a letter come first
  [/^(TTS|AeBe)/, 0xffc070, 1.0], [/^(C|S(?!uper)|MS)/, 0xff6a3a, 1.2],
  [/^O/, 0x9bb0ff, 1.6], [/^B/, 0xaabfff, 1.45], [/^A/, 0xcad7ff, 1.3], [/^F/, 0xf8f7ff, 1.2], [/^G/, 0xfff1d8, 1.15],
  [/^K/, 0xffcf96, 1.05], [/^M/, 0xff9f5a, 0.95], [/^L/, 0xff7a4a, 0.8], [/^T/, 0xd05a5a, 0.72], [/^Y/, 0x8a4a5a, 0.65],
  [/^D/, 0xe8f0ff, 0.7], [/^N/, 0x7fd8ff, 0.9], [/^(H|Super)/, 0x9a7cff, 1.0], [/^W/, 0x9fd0ff, 1.3]];
const HOLO = 0x3ef2e0, GREEN = 0x7cff6b, GREY = 0x8aa3a0, AMBER = 0xffb23e, AFTER = 0xb38a4a;
const SEEN = 14;        // a star keeps the size it has at this distance (ly) when farther away ...
const GROW = 2.5;       // ... but grows at most this much, so the chart stays readable from outside

/** Colour and size of a star class; unknown class: a grey glow. */
export function starOf(cls) {
  if (!cls) return [GREY, 0.8];
  for (const [re, col, s] of STAR) if (re.test(cls)) return [col, s];
  return [GREY, 0.9];
}

function tex(THREE, draw, n = 64) {
  const c = document.createElement("canvas"); c.width = c.height = n;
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
const ring = (THREE, dash) => tex(THREE, (g) => { g.strokeStyle = "#fff"; g.lineWidth = 3; if (dash) g.setLineDash([9, 13]); g.beginPath(); g.arc(64, 64, 56, 0, Math.PI * 2); g.stroke(); }, 128);
// the bright classes (O to F, neutron stars) with a fine cross of light
const spikes = (THREE) => tex(THREE, (g) => {
  for (const [w, h] of [[128, 2.2], [2.2, 128]]) {
    const r = w > h ? g.createLinearGradient(0, 0, 128, 0) : g.createLinearGradient(0, 0, 0, 128);
    r.addColorStop(0, "rgba(255,255,255,0)"); r.addColorStop(.5, "rgba(255,255,255,.9)"); r.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = r; g.fillRect(64 - w / 2, 64 - h / 2, w, h);
  }
}, 128);
const diamond = (THREE) => tex(THREE, (g) => {
  g.strokeStyle = "#fff"; g.lineWidth = 3; g.beginPath(); g.moveTo(32, 6); g.lineTo(58, 32); g.lineTo(32, 58); g.lineTo(6, 32); g.closePath(); g.stroke();
  g.fillStyle = "rgba(255,255,255,.25)"; g.fill();
});

/** Build the chart for data c (cartography.build). Returns { group, tick(camPos), centroid }. */
export function createStarChart(THREE, c, { range = null, far = [] } = {}) {
  const V = (o) => new THREE.Vector3(o.x, o.y, -o.z);
  const group = new THREE.Group();
  const you = V(c.you), R = c.radius || 20;
  const T = { glow: glow(THREE, false), core: glow(THREE, true), ring: ring(THREE), stub: ring(THREE, true), spikes: spikes(THREE), diamond: diamond(THREE) };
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
    dome.add(line(pts, HOLO, 0.05));
  }
  for (let m = 0; m < 12; m++) {
    const a = m / 12 * Math.PI * 2, pts = [];
    for (let i = 0; i <= 48; i++) { const b = -Math.PI / 2 + i / 48 * Math.PI; pts.push(new THREE.Vector3(R * Math.cos(b) * Math.cos(a), R * Math.sin(b), R * Math.cos(b) * Math.sin(a))); }
    dome.add(line(pts, HOLO, 0.05));
  }
  for (let r = 10; r < R; r += 10) {
    const pts = []; for (let i = 0; i <= 128; i++) { const a = i / 128 * Math.PI * 2; pts.push(new THREE.Vector3(r * Math.cos(a), 0, r * Math.sin(a))); }
    dome.add(line(pts, HOLO, 0.28));
  }
  for (let m = 0; m < 8; m++) { const a = m / 8 * Math.PI * 2; dome.add(line([new THREE.Vector3(), new THREE.Vector3(R * Math.cos(a), 0, R * Math.sin(a))], HOLO, 0.09)); }
  const reach = range || c.panel;               // your jump range now, laden as you are
  if (reach && reach < R) {
    const pts = []; for (let i = 0; i <= 128; i++) { const a = i / 128 * Math.PI * 2; pts.push(new THREE.Vector3(reach * Math.cos(a), 0, reach * Math.sin(a))); }
    dome.add(line(pts, GREEN, 0.45));
  }
  // the known systems beyond the chart: faint points, the real ones, not a painted sky
  const back = [];
  for (const s of far) { const d = Math.hypot(s.x - c.you.x, s.y - c.you.y, s.z - c.you.z); if (d > R && d < 600) back.push(s.x, s.y, -s.z); }
  if (back.length) {
    const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(back, 3));
    const p = new THREE.Points(geo, new THREE.PointsMaterial({ size: 2.2, map: T.glow, sizeAttenuation: false, color: 0xcfe0ff, transparent: true, opacity: 0.55, depthWrite: false }));
    group.add(p);
  }

  const drops = []; let dropL = null;
  // known systems: glow + core in the class colour, rings for visited / name only, a drop line to your plane
  for (const s of c.systems) {
    if (c.you.name && s.n === c.you.name) continue;
    const [col, sz] = starOf(s.star), p = V(s);
    const near = !reach || s.ly <= reach;                         // within one jump: full light, the rest steps back
    const op = (s.level === "stub" ? 0.6 : 1) * (s.star ? 1 : 0.6) * (near ? 1 : 0.42);   // class unknown: fainter
    const g = new THREE.Group(); g.position.copy(p);
    g.add(sprite(T.glow, col, op, 2.4 * sz, true), sprite(T.core, 0xffffff, op * 0.9, 0.55 * sz, true));
    if (/^([OBFNW]|A(?!eBe))/.test(s.star || "")) g.add(sprite(T.spikes, col, op * 0.55, 3.4 * sz, true));
    if (s.level === "visited") g.add(sprite(T.ring, GREEN, near ? 0.55 : 0.3, 1.25 * sz));
    if (s.level === "stub") g.add(sprite(T.stub, GREY, near ? 0.6 : 0.3, 1.1));
    group.add(g); scaled.push([g, 1]);
    if (near) drops.push(p.x, p.y, p.z, p.x, you.y, p.z);
  }
  if (drops.length) {                    // height over your plane, for the stars you can reach
    const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(drops, 3));
    dropL = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: HOLO, transparent: true, opacity: 0.16 })); group.add(dropL);
  }
  // numbers missing in a known boxel (gap), and the next after the highest
  for (const q of c.gaps) {
    const s = sprite(T.diamond, q.kind === "gap" ? AMBER : AFTER, (q.kind === "gap" ? 0.9 : 0.45) * (!reach || q.ly <= reach ? 1 : 0.45), q.kind === "gap" ? 0.8 : 0.55);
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
  if (c.order && c.order.source === "plugin" && c.order.points.length) {      // only a list you made: NEXT HOP names the rest
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([you, ...c.order.points.slice(0, 5).map(V)]),
      new THREE.LineDashedMaterial({ color: AMBER, dashSize: 0.8, gapSize: 0.5, transparent: true, opacity: 0.35 }));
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
    tick(cam, room) { if (dropL) dropL.visible = !room; for (const [o, base] of scaled) { const d = cam.distanceTo(o.position); o.scale.setScalar(base * (room ? Math.min(GROW, Math.max(0.35, d / SEEN)) : Math.min(GROW, Math.max(1, d / SEEN)))); } },
    dispose() { for (const m of Object.values(T)) m.dispose(); group.traverse((n) => { if (n.geometry) n.geometry.dispose(); if (n.material) { if (n.material.map) n.material.map.dispose(); n.material.dispose(); } }); },
  };
}

/** The Milky Way as a soft band behind everything: the galactic plane and the direction to the core are the
    real ones from where you are; its texture is no map. set(you, k): your place and the strength 0..1. */
export function createSky(THREE) {
  const mat = new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, depthTest: false, transparent: true,
    uniforms: { core: { value: new THREE.Vector3(0, 0, -1) }, k: { value: 0 }, tilt: { value: 0 } },
    vertexShader: "varying vec3 d; void main() { d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: `uniform vec3 core; uniform float k, tilt; varying vec3 d;
      float hash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
      float n3(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
                   mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
      float fbm(vec3 p) { return 0.5 * n3(p) + 0.25 * n3(p * 2.1) + 0.125 * n3(p * 4.3) + 0.0625 * n3(p * 8.7); }
      void main() {
        vec3 v = normalize(d); float to = dot(v, core), lat = v.y - tilt, c = smoothstep(-0.6, 1.0, to);
        float w = mix(0.10, 0.24, c), f = fbm(v * 5.0);
        float band = exp(-lat * lat / (w * w)) * (0.25 + 0.75 * c) * (0.55 + 0.9 * f);
        float bulge = exp(-(1.0 - to) * 9.0) * 0.55;
        float dl = (lat + 0.03 * (f - 0.45)) / 0.035;      // squared by hand: GLSL's power of a negative number is undefined
        float dust = exp(-dl * dl) * smoothstep(0.35, 0.6, fbm(v * 9.0 + 4.0)) * (0.4 + 0.6 * c);
        float a = (band + bulge) * (1.0 - 0.75 * dust);
        vec3 col = mix(vec3(0.26, 0.42, 0.86), vec3(1.0, 0.72, 0.42), clamp(c * 0.8 + bulge, 0.0, 1.0));
        gl_FragColor = vec4(col, a * 0.6 * k);
        #include <colorspace_fragment>
      }` });
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(1000, 48, 32), mat);
  mesh.renderOrder = -10; mesh.frustumCulled = false;
  return { mesh,
    set(you, k) {
      if (you) { mat.uniforms.core.value.set(25.2 - you.x, 0, -(25900 - you.z)).normalize(); mat.uniforms.tilt.value = Math.max(-0.4, Math.min(0.4, -(you.y + 21) / 8000)); }
      mat.uniforms.k.value = you ? k : 0;
    },
    dispose() { mesh.geometry.dispose(); mat.dispose(); } };
}
