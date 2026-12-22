// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// 5.6 PLANET 3D – the body as a globe beside the 2D close view (surface.js).
//
// The /api/surface answer carries every known place with its latitude and
// longitude and the globe's facts (fis/planet3d.py). Drawn here:
// * the body to scale (radius 1), north up, a grid of latitude and
//   longitude, coloured by its class; a thin veil for an atmosphere and the
//   scan's rings. No terrain (in no game file) and no day and night (the
//   rotation phase is not in the data either): an even light;
// * every known place on the surface, grouped where they crowd, in layers;
// * you at your real altitude over your point, a stalk to the ground, the
//   heading; during an approach a thin line to the target - no flown tracks.
// Labels and marks live on a 2D overlay over the WebGL canvas, as in SYSTEM.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { C, alpha, fmt } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { LAYERS, markName, missionText } from "./globemode.js";
import { ICON, TONE } from "../surfacedraw.js";
import { COLOURS, RING_COLOURS, ringClass } from "./scene.js";

const D2R = Math.PI / 180;
// P1 (5.6.0): ring labels - the game's ring class names
const RING_CLS = { Icy: N_("icy"), Rocky: N_("rocky"), Metalic: N_("metallic"), MetalRich: N_("metal-rich") };

/** "A Ring · metal-rich · ◆ Painite ×2, Monazite" - a ring's label line on the globe. */
export function ringLabel(r) {
  const k = String(r.cls || "").replace("eRingClass_", "").replace(/[$;]/g, "");
  const cls = RING_CLS[k] ? t(RING_CLS[k]) : k;
  const hs = (r.hotspots || []).map(h => h.material + (h.count > 1 ? " ×" + h.count : "")).join(", ");
  return [r.name || t("Ring"), cls].filter(Boolean).join(" · ") + (hs ? " · ◆ " + hs : "");
}

/** Latitude/longitude to a point on the unit sphere: north is +y, longitude 0 is +x, east turns to -z. */
export function unit(lat, lon) {
  const a = lat * D2R, b = lon * D2R;
  return [Math.cos(a) * Math.cos(b), Math.sin(a), -Math.cos(a) * Math.sin(b)];
}

/** The direction along the ground for a heading (degrees from north, clockwise) at lat/lon. */
export function headingDir(lat, lon, hdg) {
  const a = lat * D2R, b = lon * D2R, h = (hdg || 0) * D2R;
  const n = [-Math.sin(a) * Math.cos(b), Math.cos(a), Math.sin(a) * Math.sin(b)];
  const e = [-Math.sin(b), 0, -Math.cos(b)];
  return [0, 1, 2].map(i => n[i] * Math.cos(h) + e[i] * Math.sin(h));
}

/** The body's colour: the server's colour class (`key`, the same as SYSTEM) or, without one, from its class. */
export function bodyColour(cls, main, colourKey) {
  if (colourKey && colourKey !== "other" && COLOURS[colourKey]) return COLOURS[colourKey];
  const c = String(cls || "").toLowerCase();
  const key = c.includes("earth") ? "elw" : c.includes("water") ? "water" : c.includes("ammonia") ? "ammonia"
    : c.includes("gas") ? "gas" : c.includes("rocky ice") ? "rockyice" : c.includes("icy") ? "icy"
      : c.includes("metal") ? "metal" : c.includes("rocky") ? "rocky"
        : main === "Ice" ? "icy" : main === "Metal" ? "metal" : main === "Rock" ? "rocky" : "other";
  return COLOURS[key] || COLOURS.other;
}

// the atmosphere's rim in the colour of its gas (19.12.2026); first match wins
const VEILS = [[/helium|neon|argon/i, "#C9B8FF"], [/methane/i, "#5FD4D0"], [/carbondioxide/i, "#E8D2A6"],
  [/sulphur/i, "#E8D44A"], [/ammonia/i, "#B9C46A"], [/silicate/i, "#FF8A3D"], [/water/i, "#D8EEFF"],
  [/oxygen|earthlike/i, "#6FB2FF"], [/nitrogen/i, "#9DB8FF"]];
const VEIL_OTHER = "#4FA3FF";
const HOT = "#FF6A2A";

/** The colour of the atmosphere's rim; null without one. */
export function veilColour(atmo) {
  if (!atmo) return null;
  const hit = VEILS.find(([re]) => re.test(atmo));
  return hit ? hit[1] : VEIL_OTHER;
}

/** How far a hot solid body turns red-orange (0..0.45): from 600 K, full at 1 680 K; gas giants never
 *  (their class already tells their heat). */
export function heat(tempK, key) {
  if (!Number.isFinite(tempK) || String(key || "").startsWith("gas") || key === "watergiant") return 0;
  return Math.max(0, Math.min(0.45, (tempK - 600) / 2400));
}

// ---- 5.6: the surface from what the scan says - no terrain, no invented places ----
const NOISE = `
float hash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float vnoise(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
float fbm(vec3 p) { return 0.5 * vnoise(p) + 0.25 * vnoise(p * 2.03) + 0.125 * vnoise(p * 4.1) + 0.0625 * vnoise(p * 8.3); }`;
const MATERIAL = { Ice: "#DDF0F8", Rock: "#8C7460", Metal: "#6F6A66" };

/** What the surface is drawn from: gas giants in bands, solid bodies mottled in the shares of their make-up. */
export function surfaceKind(look) {
  const key = String((look && look.key) || "");
  if (key.startsWith("gas") || key === "watergiant") return "bands";
  const c = (look && look.comp) || {};
  return (c.Ice || 0) + (c.Rock || 0) + (c.Metal || 0) > 0 ? "mottled" : "plain";
}

/** The air's rim from the surface pressure (Pa): height over the ground (radii) and strength 0..1. */
export function airOf(pressurePa) {
  if (!Number.isFinite(pressurePa) || pressurePa <= 0) return { h: 0.05, k: 0.7 };
  const x = Math.max(0, Math.min(1, (Math.log10(pressurePa) - 1.5) / 6));     // 30 Pa .. 30 MPa
  return { h: 0.025 + 0.075 * x, k: 0.45 + 0.55 * x };
}

/** A ring's colour from its class, its density (0.12..0.6) from mass over area. */
export function ringLook(r) {
  const area = Math.PI * (r.outer_m * r.outer_m - r.inner_m * r.inner_m) / 1e6;       // km2
  const d = r.mass_mt > 0 && area > 0 ? r.mass_mt / area : null;                       // Mt per km2
  const x = d === null ? 0.4 : Math.max(0, Math.min(1, (Math.log10(d) + 1.5) / 3));
  return { colour: RING_COLOURS[ringClass(r.cls)] || RING_COLOURS.other, density: 0.14 + 0.46 * x };
}

const LAYER_OF = { settlement: "places", pad: "places", touchdown: "landings", liftoff: "landings",
  bio_log: "bio", bio_sample: "bio", bio_analyse: "bio", codex: "codex", rig: "mining", material: "mining",
  screenshot: "shots" };
// what wins in a group: the most telling kind
const RANK = { settlement: 9, pad: 8, rig: 7, bio_analyse: 6, bio_sample: 5, bio_log: 5, codex: 4, material: 4,
  screenshot: 3, touchdown: 2, liftoff: 1 };

/** The places the globe can show: positioned marks of a shown layer, plus the parked SRV and the ship. */
export function places(d, layers) {
  const out = [];
  for (const m of d.marks || []) {
    const layer = LAYER_OF[m.kind];
    if (!layer || !layers.has(layer) || m.lat === undefined || m.lat === null) continue;
    out.push({ kind: m.kind, label: m.label, detail: m.detail, mission: m.mission, lat: m.lat, lon: m.lon });
  }
  if (layers.has("vehicles")) {
    if (d.parked && d.parked.lat !== undefined) out.push({ kind: "srv", label: d.parked.label || "SRV", lat: d.parked.lat, lon: d.parked.lon });
    if (d.ship && d.ship.lat !== undefined) out.push({ kind: "ship", label: t("Ship"), lat: d.ship.lat, lon: d.ship.lon });
  }
  return out;
}

/** Group screen points closer than `cell` px: the group keeps its most telling member and the count. */
export function clusters(pts, cell) {
  const bins = new Map();
  for (const p of pts) {
    const key = Math.floor(p.x / cell) + ":" + Math.floor(p.y / cell);
    const b = bins.get(key);
    if (!b) bins.set(key, { top: p, n: 1, x: p.x, y: p.y });
    else {
      b.n += 1;
      if ((RANK[p.kind] || 0) > (RANK[b.top.kind] || 0) || p.kind === "ship" || p.kind === "srv") b.top = p;
    }
  }
  return [...bins.values()];
}

/** A click, not the end of a drag: the pointer moved at most 4 px since it went down. */
export function isClick(down, e) {
  return !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) <= 4;
}

// how far the camera stands when the globe opens (radius 1): the whole body in the picture
const OVERVIEW = 3.2;
// 20.12.2026 PLANET INFO scan: the globe turns by itself, no controls - one turn in 40 s
const SPIN = (2 * Math.PI) / 40000, SPIN_DIST = 3.4;

/** The globe in `box`. opts.spin (PLANET INFO): turns by itself, takes no input. */
export function createGlobe(box, opts = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.domElement.className = "sf-gl";
  const over = document.createElement("canvas");
  over.className = "sf-gl-over";
  box.append(renderer.domElement, over);
  if (opts.spin) renderer.domElement.style.pointerEvents = "none";     // a picture to look at, not to handle
  const g2 = over.getContext("2d");
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, 0.0002, 200);
  camera.position.set(0, 0.8, 3.2);
  scene.add(camera);
  scene.add(new THREE.AmbientLight(0xffffff, 0.55));
  const head = new THREE.DirectionalLight(0xffffff, 0.75);   // a headlight: roundness, not a sun
  head.position.set(0.4, 0.6, 1);
  camera.add(head);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.enableDamping = true;
  controls.dampingFactor = 0.12;
  controls.minDistance = 1.0015;
  controls.maxDistance = 14;
  const spin = !!opts.spin && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  let spinAt = 0;
  if (opts.spin) controls.enabled = false;
  const world = new THREE.Group();
  scene.add(world);
  const api = { layers: new Set(LAYERS.map(l => l[0])), follow: true, onPick: null };
  let W = 1, H = 1, dirty = true, running = true, tween = null, d = null, bodyKey = null, pts = [];
  let raf = 0, active = false, fromDir = null, downAt = null;
  const meGroup = new THREE.Group();
  scene.add(meGroup);

  function disposeAll(group) {
    for (const o of [...group.children]) {
      group.remove(o);
      o.traverse((n) => { if (n.geometry) n.geometry.dispose(); if (n.material) n.material.dispose(); });
    }
  }

  function line(points, colour, opacity) {
    const geo = new THREE.BufferGeometry().setFromPoints(points.map(p => new THREE.Vector3(p[0], p[1], p[2])));
    return new THREE.Line(geo, new THREE.LineBasicMaterial({ color: colour, transparent: true, opacity }));
  }

  function circle(fn, steps) {
    const p = [];
    for (let i = 0; i <= steps; i++) p.push(fn(i / steps));
    return p;
  }

  function segments(flat, colour, opacity) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(flat, 3));
    return new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: colour, transparent: true, opacity }));
  }

  /** The air seen from space: brightest at the body's edge, fading out to its own top and thin over the face. */
  function rimMaterial(hex, air) {
    return new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { c: { value: new THREE.Color(hex) }, top: { value: 1 + air.h }, k: { value: air.k } },
      vertexShader: "varying vec3 vP; void main() { vP = (modelMatrix * vec4(position, 1.0)).xyz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: `uniform vec3 c; uniform float top; uniform float k; varying vec3 vP;
        void main() {
          vec3 d = normalize(vP - cameraPosition);
          float t = -dot(cameraPosition, d);
          float b = length(cameraPosition + d * t);              // how close the ray passes the centre
          float a = b < 1.0 ? 0.55 * pow(b, 9.0) + 0.05 : pow(max(0.0, (top - b) / (top - 1.0)), 1.6);
          gl_FragColor = vec4(c * a * k, a * k);
          #include <colorspace_fragment>
        }`,
    });
  }

  /** The body itself, evenly lit from the viewer's side (no sun: the rotation phase is not in the data). */
  function surfaceMaterial(look, col, hot, seedM) {
    const kind = surfaceKind(look), c = look.comp || {}, sum = (c.Ice || 0) + (c.Rock || 0) + (c.Metal || 0) || 1;
    const mc = (k) => new THREE.Color(MATERIAL[k]).lerp(col, 0.7);
    return new THREE.ShaderMaterial({
      uniforms: { col: { value: col }, glow: { value: new THREE.Color(HOT).multiplyScalar(hot * 0.6) },
        kind: { value: kind === "bands" ? 2 : kind === "mottled" ? 1 : 0 },
        ice: { value: mc("Ice") }, rock: { value: mc("Rock") }, metal: { value: mc("Metal") },
        share: { value: new THREE.Vector2((c.Ice || 0) / sum, ((c.Ice || 0) + (c.Rock || 0)) / sum) },
        seed: { value: ((seedM || 1) % 9973) / 97 } },
      vertexShader: "varying vec3 vO; varying vec3 vN; void main() { vO = position; vN = normalize(normalMatrix * normal);"
        + " gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: `uniform vec3 col, glow, ice, rock, metal; uniform vec2 share; uniform int kind; uniform float seed;
        varying vec3 vO; varying vec3 vN; ${NOISE}
        void main() {
          vec3 p = normalize(vO), s = vec3(seed, seed * 1.7, seed * 0.6), base = col;
          if (kind == 2) {
            float y = p.y + 0.035 * (fbm(p * vec3(3.0, 9.0, 3.0) + s) - 0.47);
            float b = fbm(vec3(y * 11.0, 0.0, 0.0) + s), f = vnoise(vec3(y * 46.0, 3.0, 1.0) + s);
            base = mix(col * 0.55, min(col * 1.28, vec3(1.0)), smoothstep(0.25, 0.68, b)) * (0.93 + 0.14 * f);
          } else if (kind == 1) {
            // the scan's make-up as one even mix, a fine soft grain on it: nothing that reads as a coast or a crater
            vec3 mixed = ice * share.x + rock * (share.y - share.x) + metal * (1.0 - share.y);
            float g1 = fbm(p * 9.0 + s) - 0.47, g2 = fbm(p * 38.0 + s) - 0.47;
            base = mixed * (1.0 + 0.34 * g1 + 0.30 * g2);
          }
          vec3 n3 = normalize(vN);
          float l = 0.20 + 0.72 * max(0.0, dot(n3, normalize(vec3(0.4, 0.6, 1.0))));
          gl_FragColor = vec4(base * l + glow, 1.0);
          #include <colorspace_fragment>
        }`,
    });
  }

  /** One ring in its class's colour, denser the more mass it holds on its area; fine lanes, crisp edges. */
  function ringMesh(r, radiusM) {
    const a = r.inner_m / radiusM, b = r.outer_m / radiusM, lk = ringLook(r);
    const m = new THREE.Mesh(new THREE.RingGeometry(a, b, 192, 1), new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, side: THREE.DoubleSide,
      uniforms: { c: { value: new THREE.Color(lk.colour) }, d: { value: lk.density }, a: { value: a }, b: { value: b } },
      vertexShader: "varying vec2 vO; void main() { vO = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: `uniform vec3 c; uniform float d, a, b; varying vec2 vO; ${NOISE}
        void main() {
          float r = length(vO), k = (r - a) / (b - a), w = fwidth(k) * 1.5;
          float lane = 0.55 + 0.9 * (fbm(vec3(k * 34.0, a * 7.0, 0.5)) - 0.2);
          float edge = 1.0 - smoothstep(0.0, w, min(k, 1.0 - k));
          gl_FragColor = vec4(c, clamp(d * lane + edge * 0.35, 0.0, 0.9));
          #include <colorspace_fragment>
        }` }));
    m.rotation.x = -Math.PI / 2;            // in the equator's plane (~: the game names no ring tilt)
    return m;
  }

  function buildBody(gl) {
    disposeAll(world);
    const hot = heat(gl.look.temp_k, gl.look.key);
    const col = new THREE.Color(bodyColour(gl.look.cls, gl.look.main, gl.look.key)).lerp(new THREE.Color(HOT), hot);
    world.add(new THREE.Mesh(new THREE.SphereGeometry(1, 192, 128), surfaceMaterial(gl.look, col, hot, gl.radius_m)));
    const grid = new THREE.Color(C.cyan);
    const faint = [], strong = [];
    const add = (pts, to) => { for (let i = 1; i < pts.length; i++) to.push(...pts[i - 1], ...pts[i]); };
    for (let lat = -75; lat <= 75; lat += 15) add(circle(k => unit(lat, k * 360).map(v => v * 1.0008), 120), lat === 0 ? strong : faint);
    for (let lon = 0; lon < 360; lon += 15) add(circle(k => unit(-90 + k * 180, lon).map(v => v * 1.0008), 90), lon === 0 ? strong : faint);
    world.add(segments(faint, grid, 0.16), segments(strong, grid, 0.6));
    const veil = veilColour(gl.look.atmo);
    if (veil) {
      const air = airOf(gl.look.pressure_pa);
      world.add(new THREE.Mesh(new THREE.SphereGeometry(1 + air.h, 96, 64), rimMaterial(veil, air)));
    }
    for (const r of gl.rings || []) world.add(ringMesh(r, gl.radius_m));
  }

  // you: a stalk from the ground to your altitude, and during an approach a line to the target
  function buildMe() {
    disposeAll(meGroup);
    const me = d && d.globe && d.globe.me;
    if (!me) return;
    const u = unit(me.lat, me.lon), r = (me.centre_m || d.globe.radius_m) / d.globe.radius_m;
    meGroup.add(line([u, u.map(v => v * Math.max(1.0001, r))], new THREE.Color(C.white), 0.8));
    const a = d.approach;
    if (a && a.target_lat !== undefined && a.target_lat !== null) {
      const v0 = new THREE.Vector3(...u), v1 = new THREE.Vector3(...unit(a.target_lat, a.target_lon));
      const ang = v0.angleTo(v1), pts3 = [];
      for (let i = 0; i <= 48; i++) {
        const k = i / 48, s = Math.sin(ang) || 1;
        const w0 = ang > 1e-6 ? Math.sin((1 - k) * ang) / s : 1 - k, w1 = ang > 1e-6 ? Math.sin(k * ang) / s : k;
        const rr = Math.max(1.0004, r + (1.0004 - r) * k);
        pts3.push([0, 1, 2].map(j => (v0.getComponent(j) * w0 + v1.getComponent(j) * w1) * rr));
      }
      meGroup.add(line(pts3, new THREE.Color(C.cyan), 0.9));
    }
  }

  // M-1: frames only while something moves; new data, a redraw, the controls or a resize start them again
  function kick() { if (running && !raf) raf = requestAnimationFrame(loop); }

  function look(u, dist, instant) {
    const to = new THREE.Vector3(...u).normalize().multiplyScalar(dist);
    if (instant || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      tween = null; camera.position.copy(to); controls.update(); dirty = true; kick(); return;
    }
    tween = { t0: performance.now(), a: camera.position.clone(), b: to, ms: 650, done: null };
    kick();
  }

  // the globe stops following you; the page's Follow button says so (M-3)
  function stopFollow() { api.follow = false; if (api.onFollow) api.onFollow(false); }

  // a place, or with `closer` a cluster: then the camera halves its height, so the group splits (M-4)
  api.lookAt = (lat, lon, closer) => {
    stopFollow();
    const dist = camera.position.length();
    look(unit(lat, lon), closer ? 1 + Math.max(0.002, (dist - 1) * 0.4) : Math.max(1.25, dist));
  };
  api.centreMe = () => {
    const me = d && d.globe && d.globe.me;
    api.follow = true;
    if (me) look(unit(me.lat, me.lon), Math.max(1.2, camera.position.length()));
  };
  api.overview = () => look(camera.position.clone().normalize().toArray(), 3.6);
  // the change to 2D: a short flight down to you, then `done`; afterwards the camera stands back
  // at the overview, so the next 3D view opens on the globe, not on the ground (I-2)
  api.dive = (done) => {
    const me = d && d.globe && d.globe.me;
    if (!me || matchMedia("(prefers-reduced-motion: reduce)").matches) { done(); return; }
    const restore = (tween && tween.restore) || Math.max(OVERVIEW, camera.position.length());
    tween = { t0: performance.now(), a: camera.position.clone(), b: new THREE.Vector3(...unit(me.lat, me.lon)).multiplyScalar(1.01),
      ms: 600, done, restore };
    kick();
  };
  // M-2: a view picked during the dive wins - no `done`, back up to where the dive began
  api.cancelDive = () => {
    if (!tween || !tween.restore) return;
    const back = tween.restore;
    tween = null;
    look(camera.position.clone().normalize().toArray(), back);
  };

  api.setData = (data) => {
    d = data;
    const gl = d && d.globe;
    if (!gl) { disposeAll(world); disposeAll(meGroup); bodyKey = null; dirty = true; kick(); return; }
    const key = d.id64 + "/" + d.body;
    if (key !== bodyKey) {
      bodyKey = key;
      buildBody(gl);
      const me = gl.me;
      const first = me ? unit(me.lat, me.lon) : (places(d, api.layers)[0] ? unit(places(d, api.layers)[0].lat, places(d, api.layers)[0].lon) : [0.3, 0.5, 1]);
      // the scan looks from 20 degrees above the equator, towards you or the first known point
      const p0 = me || places(d, api.layers)[0];
      look(opts.spin ? unit(20, p0 ? p0.lon : 30) : first, opts.spin ? SPIN_DIST : me ? OVERVIEW : 3.6, true);
    } else if (!opts.spin && api.follow && gl.me && !tween && !active) {
      // following keeps the distance, but never below you: your marker stays in front of the camera
      const r = (gl.me.centre_m || gl.radius_m) / gl.radius_m;
      look(unit(gl.me.lat, gl.me.lon), Math.max(camera.position.length(), r * 1.003), true);
    }
    buildMe();
    dirty = true;
    kick();
  };
  api.redraw = () => { dirty = true; kick(); };

  // a point is seen when it lies on the camera's side of the horizon
  const cam = new THREE.Vector3(), pv = new THREE.Vector3();
  function project(p, r) {
    pv.set(p[0] * r, p[1] * r, p[2] * r);
    const seen = pv.dot(cam) > 1.0;
    pv.project(camera);
    return { x: (pv.x + 1) / 2 * W, y: (1 - pv.y) / 2 * H, seen: seen && pv.z < 1 };
  }

  function overlay() {
    g2.setTransform(over.width / W, 0, 0, over.height / H, 0, 0);
    g2.clearRect(0, 0, W, H);
    if (!d || !d.globe) return;
    cam.copy(camera.position);
    const list = [];
    for (const p of places(d, api.layers)) {
      const s = project(unit(p.lat, p.lon), 1);
      if (s.seen) list.push(Object.assign(s, p));
    }
    pts = clusters(list, 22);
    g2.textBaseline = "middle";
    for (const c of pts) {
      const p = c.top;
      const colr = p.kind === "ship" ? C.cyan : p.kind === "srv" ? C.amber : p.mission === "open" ? C.gold : TONE[p.kind] || C.text;
      g2.font = "bold 13px monospace"; g2.textAlign = "center";
      g2.fillStyle = alpha("panel", 0.7); g2.beginPath(); g2.arc(c.x, c.y, 8, 0, Math.PI * 2); g2.fill();
      g2.fillStyle = colr;
      g2.fillText(p.kind === "ship" ? "▼" : p.kind === "srv" ? "◆" : ICON[p.kind] || "·", c.x, c.y + 1);
      g2.textAlign = "left"; g2.font = "11px monospace";
      let label = c.n > 1 ? "×" + c.n : "";
      if (p.kind === "settlement" || p.kind === "ship" || p.kind === "srv" || c.n === 1) {
        const name = markName(p) || p.label || "";
        label = name + (p.mission ? " · " + missionText(p.mission) : "") + (c.n > 1 ? " ×" + c.n : "");
      }
      if (label) {
        g2.fillStyle = alpha("panel", 0.75); g2.fillRect(c.x + 10, c.y - 7, g2.measureText(label).width + 6, 14);
        g2.fillStyle = colr; g2.fillText(label, c.x + 13, c.y);
      }
    }
    // the small turning globe of PLANET INFO carries no ring names: they were cut off at its edge,
    // and the ring lines stand beside it (audit 20.12.2026, W-7)
    if (!opts.spin) ringLabels();
    const me = d.globe.me;
    if (me) {
      const r = (me.centre_m || d.globe.radius_m) / d.globe.radius_m;
      const u = unit(me.lat, me.lon), s = project(u, Math.max(1.0001, r));
      if (s.seen) {
        const h = headingDir(me.lat, me.lon, me.heading), ahead = project(u.map((v, i) => v + h[i] * 0.02), Math.max(1.0001, r));
        const ang = Math.atan2(ahead.y - s.y, ahead.x - s.x);
        g2.save(); g2.translate(s.x, s.y); g2.rotate(ang + Math.PI / 2);
        g2.fillStyle = C.white; g2.beginPath(); g2.moveTo(0, -10); g2.lineTo(6, 7); g2.lineTo(0, 3); g2.lineTo(-6, 7); g2.closePath(); g2.fill();
        g2.restore();
        const alt = me.alt_m === null || me.alt_m === undefined ? "" : (me.exact ? "" : "~") + (Math.abs(me.alt_m) >= 1000 ? fmt(me.alt_m / 1000, 1) + " km" : fmt(me.alt_m, 0) + " m");
        g2.font = "bold 11px monospace"; g2.textAlign = "left";
        const txt = t("YOU") + (alt ? " · " + alt : "");
        g2.fillStyle = alpha("panel", 0.8); g2.fillRect(s.x + 12, s.y - 18, g2.measureText(txt).width + 6, 14);
        g2.fillStyle = C.white; g2.fillText(txt, s.x + 15, s.y - 11);
      }
    }
  }

  // P1: each ring named at its outer edge, beside the globe as the camera sees it
  function ringLabels() {
    const rings = d.globe.rings || [];
    if (!rings.length) return;
    let dx = -cam.z, dz = cam.x;
    const n = Math.hypot(dx, dz);
    if (n < 1e-6) { dx = 1; dz = 0; } else { dx /= n; dz /= n; }
    g2.font = "11px monospace"; g2.textAlign = "left"; g2.textBaseline = "middle";
    rings.forEach((r, i) => {
      const R = r.outer_m / d.globe.radius_m;
      // the edge that lies to the right on screen; a label never leaves the view
      const ends = [1, -1].map(k => { pv.set(k * dx * R, 0, k * dz * R).project(camera); return { x: pv.x, y: pv.y, z: pv.z }; });
      const e = ends[0].x >= ends[1].x ? ends[0] : ends[1];
      if (e.z >= 1 || Math.abs(e.x) > 1 || Math.abs(e.y) > 1) return;   // its edge out of view: no label
      const txt = ringLabel(r), wTxt = g2.measureText(txt).width;
      const y = Math.max(10, Math.min(H - 10, (1 - e.y) / 2 * H + i * 15));
      const left = Math.max(4, Math.min((e.x + 1) / 2 * W - wTxt - 6, W - wTxt - 8));
      g2.fillStyle = alpha("panel", 0.75); g2.fillRect(left - 3, y - 7, wTxt + 6, 14);
      g2.fillStyle = (r.hotspots || []).length ? C.amber : C.dim; g2.fillText(txt, left, y);
    });
  }

  function resize() {
    W = Math.max(1, box.clientWidth); H = Math.max(1, box.clientHeight);
    renderer.setSize(W, H, false);
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    over.width = W * dpr; over.height = H * dpr;
    camera.aspect = W / H; camera.updateProjectionMatrix();
    dirty = true;
    kick();
  }

  // I-3: zooming (wheel, pinch) keeps following - only turning the globe ends it
  controls.addEventListener("start", () => { active = true; fromDir = camera.position.clone().normalize(); kick(); });
  controls.addEventListener("end", () => {
    active = false;
    if (fromDir && fromDir.angleTo(camera.position.clone().normalize()) > 1e-3) stopFollow();
    fromDir = null;
  });
  controls.addEventListener("change", () => {
    const dist = camera.position.length();
    controls.rotateSpeed = Math.min(1, Math.max(0.02, (dist - 1) * 0.9));   // near the ground the globe turns slower
    dirty = true;
    kick();
  });
  renderer.domElement.addEventListener("pointerdown", (e) => { downAt = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener("click", (e) => {
    if (!isClick(downAt, e)) return;                // the end of a drag picks nothing (M-4)
    const rc = renderer.domElement.getBoundingClientRect(), x = e.clientX - rc.left, y = e.clientY - rc.top;
    const hit = pts.find(c => Math.hypot(c.x - x, c.y - y) < 12);
    if (hit && api.onPick) api.onPick(hit);
  });
  document.addEventListener("visibilitychange", kick);

  // one step of the camera flight; hidden, it ends at once
  function step(now, seen) {
    if (!tween) return false;
    const k = seen ? Math.min(1, (now - tween.t0) / tween.ms) : 1, e = 1 - Math.pow(1 - k, 3);
    const la = tween.a.length(), lb = tween.b.length();
    const dir = tween.a.clone().normalize().lerp(tween.b.clone().normalize(), e).normalize();
    camera.position.copy(dir.multiplyScalar(la * Math.pow(lb / la, e)));
    dirty = true;
    if (k >= 1) {
      const done = tween.done, back = tween.restore;
      tween = null;
      if (back) camera.position.setLength(back);
      if (done) done();
    }
    return true;
  }

  function loop(now) {
    raf = 0;
    if (!running) return;
    const seen = !document.hidden && box.offsetParent !== null;
    const flying = step(now, seen);
    if (!seen) { spinAt = 0; return; }              // 2D or another view: no frames until shown again
    let spun = false;
    if (spin && !tween && d && d.globe) {           // PLANET INFO: a slow turn round the pole
      if (spinAt) camera.position.applyAxisAngle(new THREE.Vector3(0, 1, 0), Math.min(100, now - spinAt) * SPIN);
      spinAt = now; dirty = true; spun = true;
    }
    const moved = controls.update();                // damping still turning
    if (dirty) {
      renderer.render(scene, camera);
      overlay();
      dirty = false;
    }
    if (flying || moved || spun) kick();
  }
  kick();
  const ro = new ResizeObserver(resize);
  ro.observe(box);
  resize();
  api.destroy = () => { running = false; cancelAnimationFrame(raf); ro.disconnect(); document.removeEventListener("visibilitychange", kick);
    disposeAll(world); disposeAll(meGroup); renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove(); over.remove(); };
  return api;
}
