// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// 5.4.0: SYSTEM on the cockpit displays - the 3D map of the SYSTEM tab (scene.js,
// render3d.js) without controls: nothing reacts to a drag, the camera is placed at
// once (no animation) on the ship's last fix and the next stop of the FIS route,
// or on the whole system. Reads /api/system/current only while the page is shown
// and only when the page's sig (the system and the database state) changed.
// Tablets with WebGL only (systemAvailable); a failed 3D calls opts.onFail and
// the display drops the page for this visit.

import { getJSON } from "../api.js";
import { el } from "../ui.js";
import { t } from "../i18n.js";
import { buildScene, drawOverlay, overviewDistance } from "./scene.js";

/** SYSTEM shows on a tablet with WebGL, unless 3D is switched off (⚙ or no3d=1). */
export function systemAvailable(o) {
  const x = o && typeof o === "object" ? o : {};
  return x.tablet === true && x.no3d !== true && x.webgl === true;
}

/** Can this browser draw WebGL at all? (a quick probe; create3D failing later counts as well) */
export function hasWebGL() {
  try {
    const c = document.createElement("canvas");
    const gl = window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl"));
    if (!gl) return false;
    const lose = gl.getExtension("WEBGL_lose_context");     // the probe's context goes at once
    if (lose) lose.loseContext();
    return true;
  } catch (e) { return false; }
}

/** Where the camera looks and from how far: the midpoint of the fix and the next stop,
 *  both in the picture; without one of them the whole system. null without a scene.
 *  aspect: the stage's width / height - narrower than high (portrait) steps back, as the
 *  vertical field of view is fixed. */
export function frameView(scene, aspect = 1) {
  if (!scene) return null;
  const k = 1 / Math.min(1, aspect > 0 ? aspect : 1);
  // the whole system: fitted like the SYSTEM tab's overview (render3d.js: this direction, 45 degrees)
  const w = scene.whole, whole = w && (scene.bodies || []).length
    ? { c: w.c, d: overviewDistance(scene.bodies, w.c, [0, 0.545, 0.839], 45, aspect > 0 ? aspect : 1) }
    : { c: [0, 0, 0], d: (scene.extent || 10) * 2.2 * k };
  const route = Array.isArray(scene.route) ? scene.route : [];
  const stop = route.find((l) => l && l.isNext) || route.find((l) => l && !l.done);
  const a = scene.fix && scene.fix.p, b = stop && stop.b;
  if (!a || !b) return whole;
  const c = [0, 1, 2].map((i) => (a[i] + b[i]) / 2);
  const half = Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / 2;
  return { c, d: Math.min(whole.d, Math.max(6, half * 3) * k) };
}

// the SYSTEM tab's empty-map hint (tactical.js mapNoteText), its texts
function noteText(sys) {
  if (!sys) return t("No system known yet – reading the journal …");
  const n = sys.map_note || { known: 0 };
  if (!n.known) return t("No map yet: no body scanned. The FSS discovery scan finds the bodies, resolving them in the FSS places them.");
  return t("No map yet: {s} of {k} bodies scanned. The discovery scan only counts them.", { s: n.scanned, k: n.known }) + " "
    + (n.beacon ? t("Scan the nav beacon here (every body at once) or resolve them in the FSS.")
      : t("Resolve them in the FSS (zoom in on each)."));
}

const EMPTY = { bodies: [], route: [], rings: [], extent: 10, byId: new Map() };

/** The page in `host`: update(sig) when it is shown, destroy() when the display drops it. */
export function mount(host, opts = {}) {
  const stage = el("div", { class: "disp-sysmap-stage" });
  const overlay = el("canvas", { class: "tac-overlay" });
  const note = el("div", { class: "disp-sysmap-note c-dim", hidden: true });
  stage.append(overlay, note);
  host.append(stage);
  let r3 = null, scene = null, shown = null, busy = false, dead = false, aspect = 0;

  const stageAspect = () => (stage.clientWidth > 0 && stage.clientHeight > 0 ? stage.clientWidth / stage.clientHeight : 0);

  function labels() {
    const a = stageAspect();
    if (r3 && scene && a && Math.abs(a - aspect) > 0.01) { frame(); return; }   // turned or resized: frame again
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, stage.clientWidth * dpr), h = Math.max(1, stage.clientHeight * dpr);
    if (overlay.width !== w || overlay.height !== h) { overlay.width = w; overlay.height = h; }
    const g = overlay.getContext("2d");
    if (!r3 || !scene) { g.clearRect(0, 0, w, h); return; }
    drawOverlay(g, w, h, scene, r3.project, { selected: null, hover: null, radius: (b) => r3.radiusPx(b.size, b.p) });
  }

  // the camera at once, for the stage's shape now (none while the stage has no size yet)
  function frame() {
    aspect = stageAspect();
    const f = frameView(scene, aspect || 1);
    if (f) r3.view(f.c, f.d);
  }

  function place() {
    if (!r3) return;
    r3.setScene(scene || EMPTY, false);
    frame();
    labels();
  }

  function fail() {
    if (dead) return;
    note.hidden = false;
    note.textContent = t("SYSTEM 3D needs a tablet with WebGL and 3D on (⚙).");
    if (opts.onFail) opts.onFail();
  }

  async function start() {
    try {
      const mod = await import("./render3d.js");
      if (dead) return;
      r3 = mod.create3D(stage, { controls: false });      // throws without WebGL
      r3.onFrame = labels;
      place();
    } catch (e) { fail(); }
  }

  function show(sys) {
    scene = sys && Array.isArray(sys.bodies) && sys.bodies.length ? buildScene(sys, localStorage.getItem("fis.tac.mode") || "log") : null;
    if (scene) {           // as the SYSTEM tab: the carrier, docked stations and favourite carriers beside their body
      scene.carrier = sys.carrier || null; scene.carrierIn = sys.carrier_incoming || null;
      scene.places = (sys.poi || []).filter((p) => p.map).concat(sys.fav_here || []);
    }
    const empty = !scene || (sys && sys.map_note);
    note.hidden = !empty;
    note.textContent = empty ? noteText(sys) : "";
    place();
  }

  async function load(sig) {
    busy = true;
    const pos = localStorage.getItem("fis.sys.pos");     // Z3a: positions as chosen on this device
    let sys = null, ok = true;
    try { sys = await getJSON("/api/system/current" + (pos ? "?pos=" + pos : "")); } catch (e) { ok = false; } finally { busy = false; }
    if (dead || !ok) return;                            // failed: asked again at the next update
    shown = sig;
    show(sys);
  }

  start();
  return {
    update(sig) {
      if (dead || busy || document.hidden || sig === shown) return;
      load(sig);
    },
    destroy() {
      if (dead) return;
      dead = true;
      if (r3) r3.destroy();
      r3 = null;
      host.replaceChildren();
    },
  };
}
