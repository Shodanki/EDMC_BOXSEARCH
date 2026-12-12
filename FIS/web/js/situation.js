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
// Rules in rank order: lamps (level >= 2), surface, mining, a new FSD target (jump,
// DWELL_S), a stable new selection (target, not in FSS/DSS), else base().
// Gates: a called-up page, a touched display (IDLE_S), the page already shown, a page
// not on the device, the dwell since the layer's own last switch (lamps, surface exempt).

import { IDLE_S, DISPLAY_PAGES } from "./displayer.js";

export const DWELL_S = 8;
export const TARGET_STABLE_S = 3;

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
    this.busy = false;           // the last step wanted a situation page (not the base)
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
    if (this.lamps && (sit.lamps_level || 0) >= 2) return "lamps";
    if (sit.surface) return "surface";
    if (sit.mining) return "mining";
    if (this.jumpT !== null && t - this.jumpT < DWELL_S) return "jump";
    if (this.wantedTarget(sit, t, cur)) return "target";
    return this.base();
  }

  /** the page to turn to now, or null */
  step(sit, t, cur, pushed, touched) {
    sit = sit && typeof sit === "object" ? sit : {};
    const first = !this.inited;
    this.track(sit, t);
    const page = this.wanted(sit, t, cur);
    this.busy = page !== this.base() && this.has(page);    // the Displayer holds advisories meanwhile
    if (first || pushed || t - touched < IDLE_S) return null;
    if (page === cur || !this.has(page)) return null;
    if (page !== "lamps" && page !== "surface" && t - this.switchT < DWELL_S) return null;
    this.switchT = t;
    if (page === "target") this.targetKey = this.key;
    return page;
  }
}
