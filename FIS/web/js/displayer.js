// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
//
// E8 (5.3.0): the rules 1-4 of the cockpit displays, in the device's browser.
// The same as systasks.Displayer (the Python reference); FIS/tests/test_flow.py
// runs both through the same flows. Pure: no DOM, times passed in (seconds).
//
// 1. a page of a higher level calls itself up: 3 on `main`, 2 and 1 on `side`
//    (on `main` too when it has no side display); `fixed` never - a chip only
// 2. when the cause is over, back to the page before
// 3. switching away acknowledges (CLR) until the level rises; a chip stays
// 4. an advisory (1) only after IDLE_S untouched and with `auto` on
// 5.4.0 (spec 5): while holdAdvisories is set (the situation layer wants a situation page)
//    no advisory calls itself up, and a page called up by advisories only is released - not
//    acknowledged and not marked seen, so it comes up again once the layer is back at its base page
// 19.12.2026 (user: in a fight the display changes nothing by itself): while holdAll is set (a fight
//    or a combat zone, situation.js combatHold) no page calls itself up and a called-up page is released
//    where it stands - nothing acknowledged, its causes stay as chips and come up again after the fight

// 5.4.0: + lamps, target, surface, mining, system, pad - switched to by the commander or the situation layer, never
// raised (systasks.DISPLAY_PAGES)
export const DISPLAY_PAGES = ["tasks", "jump", "fuel", "flightplan", "debrief", "nn", "lamps", "target", "surface", "mining",
  "system", "pad", "approach"];       // 18.12.2026: + APPROACH
export const IDLE_S = 10;

export class Displayer {
  constructor(ring = ["tasks"], role = "main", auto = true, side = false) {
    this.ring = (ring || []).filter((p) => DISPLAY_PAGES.includes(p));
    if (!this.ring.length) this.ring = ["tasks"];
    this.role = ["main", "side", "fixed"].includes(role) ? role : "main";
    this.auto = !!auto;
    this.side = !!side;
    this.cur = this.ring[0];
    this.back = null;
    this.pushed = null;          // Set of the cause keys that called the page up
    this.acked = new Map();      // cause key -> level acknowledged
    this.seen = new Set();       // advisories shown once
    this.touched = -Infinity;
    this.causes = {};
    this.holdAdvisories = false;
    this.holdAll = false;        // 19.12.2026: a fight - nothing calls itself up
  }

  takes(level) {
    if (this.role === "fixed" || level <= 0) return false;
    if (this.role === "side") return level === 1 || level === 2;
    return level === 3 || !this.side;
  }

  touch(t) { this.touched = t; }

  go(page, t) {
    for (const c of this.causes[this.cur] || []) {
      if (c.level >= 2) this.acked.set(c.key, Math.max(c.level, this.acked.get(c.key) || 0));
      this.seen.add(c.key);
    }
    this.cur = page; this.back = null; this.pushed = null;
    this.touch(t);
  }

  /** auto cycling (an option, off by default): no acknowledgement, never over a called-up page */
  turn(page) { if (this.pushed === null) this.cur = page; }

  quiet(c) { return this.acked.has(c.key) || (c.level === 1 && this.seen.has(c.key)); }

  pick(causes, t) {
    if (this.holdAll) return null;
    let here = 0;
    for (const c of causes[this.cur] || []) if (!this.quiet(c)) here = Math.max(here, c.level);
    let best = null;
    DISPLAY_PAGES.forEach((page, i) => {
      for (const c of causes[page] || []) {
        const lv = c.level;
        if (page === this.cur || this.quiet(c) || !this.takes(lv) || lv <= here) continue;
        if (lv === 1 && (this.holdAdvisories || !this.auto || t - this.touched < IDLE_S)) continue;
        const rank = [lv, this.ring.includes(page) ? 1 : 0, -i];
        if (!best || cmp(rank, best.rank) > 0) best = { rank, page, level: lv };
      }
    });
    return best;
  }

  tick(causes, t) {
    const cs = {};
    const ok = causes && typeof causes === "object" && !Array.isArray(causes);
    for (const p of DISPLAY_PAGES) {
      cs[p] = ok && Array.isArray(causes[p]) ? causes[p].filter((c) => c && typeof c === "object" && c.key)
        .map((c) => ({ key: String(c.key), level: parseInt(c.level, 10) || 0 })) : [];
    }
    const live = new Map();
    for (const p of DISPLAY_PAGES) for (const c of cs[p]) live.set(c.key, c.level);
    for (const [k, lv] of [...this.acked]) if (!live.has(k) || live.get(k) > lv) this.acked.delete(k);
    for (const k of [...this.seen]) if (!live.has(k)) this.seen.delete(k);
    if (this.pushed !== null && ![...this.pushed].some((k) => live.has(k))) {
      this.cur = this.back || this.ring[0]; this.back = null; this.pushed = null;
    }
    const released = this.yieldAdvisories(live);
    const pick = this.pick(cs, t);
    if (pick) {
      if (this.pushed === null) this.back = this.cur;
      this.cur = pick.page;
      this.pushed = new Set(cs[pick.page].filter((c) => c.level === pick.level).map((c) => c.key));
    }
    for (const c of cs[this.cur]) if (c.level === 1 && !released.has(c.key)) this.seen.add(c.key);
    this.causes = cs;
    return { page: this.cur, back: this.back, chips: this.chips(cs) };
  }

  /** a page called up by advisories only gives way to the situation layer - released where it stands,
   *  nothing acknowledged; the keys released (not marked seen in this tick) - in a fight (holdAll) any */
  yieldAdvisories(live) {
    if (this.pushed !== null && (this.holdAll || (this.holdAdvisories && [...this.pushed].every((k) => live.get(k) === 1)))) {
      const out = this.pushed;
      this.back = null; this.pushed = null;
      return out;
    }
    return new Set();
  }

  chips(cs) {
    const shown = new Set((cs[this.cur] || []).map((c) => c.key));
    const out = new Map();
    for (const page of DISPLAY_PAGES) {
      for (const c of cs[page] || []) {
        if (c.level < 2 || shown.has(c.key)) continue;
        const old = out.get(c.key);
        if (!old || (this.ring.includes(page) && !this.ring.includes(old.page))) out.set(c.key, { key: c.key, page, level: c.level });
      }
    }
    return [...out.values()].sort((a, b) => b.level - a.level || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  }
}

function cmp(a, b) {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] > b[i] ? 1 : -1;
  return 0;
}
