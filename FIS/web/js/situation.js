// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// 5.4.0: the situation layer - the page that fits the situation, below the Displayer.
// The same as systasks.SituationLayer (the Python reference); FIS/tests/test_flow.py
// runs both through the same flows. Pure: no DOM, no clock, times passed in (seconds).
//
// 19.12.2026 first: in a fight or a combat zone (combatHold) the locked ship (target, at once), else the
// page shown stays - no other page turns by itself, nothing is called up, no page turning (user: the pilot
// fights). Then the rules in rank order: a landing pad granted (pad, 5.4), lamps (level >= 2), a locked ship in a fight
// (target, 19.12.2026, without the dwell), an approach to a known
// settlement (approach, 18.12.2026), surface, mining, a new FSD target (jump, DWELL_S), a stable new
// selection (target, not in FSS/DSS), else base().
// Gates: a called-up page, a touched display (IDLE_S), the page already shown, a page
// not on the device, the dwell since the layer's own last switch (DWELL_FREE exempt).
//
// tickDisplay: one tick of a cockpit display - the page turning, the Displayer and the layer
// in their order (systasks.tick_display); display.js runs it on every fetch and every second.

import { IDLE_S, DISPLAY_PAGES } from "./displayer.js";

export const DWELL_S = 8;
export const TARGET_STABLE_S = 3;
// pages the layer shows at once, without the dwell (systasks.DWELL_FREE)
export const DWELL_FREE = ["pad", "lamps", "approach", "surface"];

/** 19.12.2026: a fight now or a stay in a combat zone (the situation's `combat`, displaytarget.in_combat) -
 *  the display changes no page by itself but to TARGET (systasks.combat_hold) */
export function combatHold(sit) { return !!(sit && typeof sit === "object" && sit.combat); }

export class SituationLayer {
  constructor(avail = [], lamps = true, tablet3d = true) {
    this.avail = (avail || []).filter((p) => DISPLAY_PAGES.includes(p));
    this.lamps = !!lamps;
    this.tablet3d = !!tablet3d;
    this.inited = false;
    this.key = null;             // the selection now
    this.keyT = 0;               // since when
    this.ts = null;              // the last fsd_target.ts seen
    this.jumpT = null;           // when a new ts was first seen
    this.switchT = -Infinity;    // the layer's last switch
    this.targetKey = null;       // the selection the layer last switched to target for
    this.busy = false;           // the last observation wants a situation page (not the base)
    this.want = null;            // the page the last observation or decision wants
    this.first = true;           // the last observation was the first call
  }

  has(page) { return this.avail.includes(page) && (page !== "system" || this.tablet3d); }

  base() { return this.has("system") ? "system" : "tasks"; }

  track(sit, t) {
    const dest = sit.destination;
    const key = ((dest && typeof dest === "object" && dest.key) || sit.ship_locked) || null;
    const ft = sit.fsd_target;
    const ts = ft && typeof ft === "object" && ft.ts !== undefined ? ft.ts : null;
    if (!this.inited) {        // the first call: what is there is already seen
      this.inited = true; this.key = key; this.keyT = t; this.ts = ts; this.targetKey = key;
      return;
    }
    if (key !== this.key) { this.key = key; this.keyT = t; }
    if (ts !== null && ts !== this.ts) { this.ts = ts; this.jumpT = t; }
  }

  wantedTarget(sit, t, cur) {
    if (this.key === null || t - this.keyT < TARGET_STABLE_S || sit.gui_focus === 9 || sit.gui_focus === 10) return false;
    return this.key !== this.targetKey || cur === "target";
  }

  wanted(sit, t, cur) {
    if (combatHold(sit)) return sit.ship_locked ? "target" : cur;   // 19.12.2026: a fight changes nothing else
    if (sit.pad) return "pad";
    if (this.lamps && (sit.lamps_level || 0) >= 2) return "lamps";
    if (sit.approach) return "approach";
    if (sit.surface) return "surface";
    if (sit.mining) return "mining";
    if (this.jumpT !== null && t - this.jumpT < DWELL_S) return "jump";
    if (this.wantedTarget(sit, t, cur)) return "target";
    return this.base();
  }

  /** what the situation is now: tracks the selection and the FSD target, sets `busy` - before the
   *  Displayer's tick, so it holds advisories in the same tick */
  observe(sit, t, cur) {
    sit = sit && typeof sit === "object" ? sit : {};
    this.first = !this.inited;
    this.track(sit, t);
    this.want = this.wanted(sit, t, cur);
    this.busy = this.want !== this.base() && this.has(this.want);    // the Displayer holds advisories meanwhile
  }

  /** the page to turn to now, or null - after the Displayer's tick, with the page it left (no tracking) */
  decide(sit, t, cur, pushed, touched) {
    sit = sit && typeof sit === "object" ? sit : {};
    const page = this.want = this.wanted(sit, t, cur);
    if (this.first || pushed || t - touched < IDLE_S) return null;
    if (page === cur || !this.has(page)) return null;
    if (!DWELL_FREE.includes(page) && !(page === "target" && sit.combat) && t - this.switchT < DWELL_S) return null;
    this.switchT = t;
    if (page === "target") this.targetKey = this.key;
    return page;
  }

  /** observe and decide in one: the page to turn to now, or null */
  step(sit, t, cur, pushed, touched) {
    this.observe(sit, t, cur);
    return this.decide(sit, t, cur, pushed, touched);
  }
}

/** The situation layer runs on this display: the profile's `sit`, never on a fixed display -
 *  a fixed page is never taken over (cockpit.js presets, user 11.12.) - and not while the pages
 *  turn by themselves (`cycle`): the turning wins. */
export function layerOn(prof) { return !!(prof && prof.sit && prof.role !== "fixed" && !(prof.cycle > 0)); }

/** The view state tickDisplay keeps across ticks (display.js holds one): the overview open,
 *  its list of all pages, the ⚙ panel open, the pushed set last seen, the last page turning. */
export function newView(overview = false) {
  return { overview: !!overview, allPages: false, panel: false, pushedKey: null, lastCycle: 0 };
}

// the page turning (an option): the next page of the ring, never over a called-up page, not while touched
function cyclePage(disp, prof, view, t) {
  if (!(prof.cycle > 0) || disp.pushed !== null || t - view.lastCycle < prof.cycle || t - disp.touched < prof.cycle) return;
  const i = disp.ring.indexOf(disp.cur);
  disp.turn(disp.ring[(i + 1) % disp.ring.length]);
  view.lastCycle = t;
}

// a page the Displayer calls up (a new pushed set) leaves the overview
function syncOverview(disp, view) {
  const key = disp.pushed !== null ? JSON.stringify([...disp.pushed].sort()) : null;
  if (key !== null && key !== view.pushedKey) { view.overview = false; view.allPages = false; }
  view.pushedKey = key;
}

// the layer's turn; over the overview only for a situation page (busy) after IDLE_S untouched (spec 5) -
// then the overview closes, also when the page it wants is already the one below; the base page alone keeps it
function layerTurn(disp, layer, view, sit, t) {
  if (view.overview && !(layer.busy && t - disp.touched >= IDLE_S)) return;
  const p = layer.decide(sit, t, disp.cur, disp.pushed !== null, disp.touched);
  if (p) disp.turn(p);
  if (view.overview && disp.pushed === null && (p || (!layer.first && layer.want === disp.cur))) {
    view.overview = false; view.allPages = false;
  }
}

/**
 * One tick of a cockpit display (pure; times in seconds): on a clock tick the page turning, the
 * layer's observation (busy now), the Displayer (rules 1-4, advisories held while the layer is
 * busy), the overview, then the situation layer's turn - which closes the overview for a situation
 * page after IDLE_S untouched. Nothing while the ⚙ panel is open (null). Returns the Displayer's
 * {page, back, chips} after the turn. The reference is systasks.tick_display.
 */
export function tickDisplay(disp, layer, prof, view, sit, causes, t, clock = false) {
  if (view.panel) return null;
  const fight = combatHold(sit);
  if (clock && !fight) cyclePage(disp, prof, view, t);     // 19.12.2026: no page turning in a fight
  const on = !!layer && layerOn(prof);
  if (on) layer.observe(sit, t, disp.cur);
  disp.holdAdvisories = on && layer.busy;
  disp.holdAll = fight;
  disp.tick(causes, t);
  syncOverview(disp, view);
  if (on) layerTurn(disp, layer, view, sit, t);
  return { page: disp.cur, back: disp.back, chips: disp.chips(disp.causes) };
}
