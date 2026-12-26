// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// BRIEFING – the next jump, Wing-Commander style.

import { archiveLoading, blinkFor, el, frame, fmt, chip, countUp, hbar, journalsLine, helpText, guideLink } from "../ui.js";
import { t, N_, locale } from "../i18n.js";
import { postJSON, failText } from "../api.js";
import { hopKey, hopTiles, loadHops } from "./nexttiles.js";
import { pausedHint, rememberButton } from "./returnpoints.js";

let root = null;

export function mount(r) {
  root = r;
  root.classList.add("briefing-view");
}

function row(k, ...v) {
  // 5.5: a note in brackets ("WAYFINDER (experimental)") goes small under the label - it ran into the value
  const i = k.indexOf(" (");
  const key = i > 0 ? el("div", { class: "br-k" }, k.slice(0, i), el("span", { class: "br-k-note", text: k.slice(i + 1) })) : el("div", { class: "br-k", text: k });
  return el("div", { class: "br-row" }, key, el("div", { class: "br-v" }, ...v));
}

// 5.5 BRIEFING A: the target line on top, what you can find on the left, route and place on the right
function mark(r, cls) {
  if (r) r.classList.add(...cls.split(" "));
  return r;
}

function layout(main, cards, side) {
  root.append(el("div", { class: "br-area" }, main, cards.some(Boolean) ? el("div", { class: "br-pair" }, ...cards) : null),
    el("div", { class: "br-side" }, ...side));
}

function card(title, rows, appear) {
  return rows.length ? frame(title, "", el("div", { class: "br-rows" }, ...rows), { appear }) : null;
}

// status code from the server -> headline and explanation
const STATUS = {
  only_us: [N_("ONLY KNOWN TO US"), N_("You were there, but neither EDSM, Spansh nor EDDiscovery know the system (according to the plugin database)")],
  unknown: [N_("IN NO DATABASE"), N_("Neither EDSM, Spansh nor EDDiscovery report the system (according to the plugin database) – first discovery possible")],
  // 5.6.0 (user 20.12.2026): a route upload put the name into the databases, nobody scanned there
  stub: [N_("NAME ONLY"), N_("Spansh knows the name but no body – nobody has scanned the system yet; a find is likely")],
  // I1: say "in no database" only where a source was asked
  inhabited: [N_("INHABITED"), N_("Population or a station seen in the journal – the databases know the system")],
  unchecked: [N_("NOT CHECKED"), N_("Outside our data frame – no database was asked about this system")],
  visited: [N_("ALREADY VISITED"), N_("known in {s}")],
  known: [N_("KNOWN"), N_("known in {s}")],
};

// 5.4: the last known security of a target visited before (syssecurity.py)
const SEC_LEVEL = { low: N_("Low Criminal"), medium: N_("Medium Criminal"), high: N_("High Criminal"), anarchy: N_("Anarchy") };
function securityRow(s) {
  if (!s) return null;
  const when = new Date(s.ts);
  const d = Number.isNaN(when.getTime()) ? "" : when.toLocaleDateString(locale());   // no "Invalid Date"
  const text = s.level === "anarchy"
    ? (d ? t("Anarchy (last visit {d}) - no police", { d }) : t("Anarchy - no police"))
    : (d ? t("Criminal security (last visit {d}) - no police help", { d }) : t("Criminal security - no police help"));
  return row(t("SECURITY"), el("span", { class: "c-amber", title: t(SEC_LEVEL[s.level] || "Low Criminal"), text: "⚠ " + text }));
}

// FX5: the cell of the find odds that decided (findodds "why": root/height/kind/star/level)
const WHY = { high: N_("off-plane"), low: N_("near plane"), named: N_("named system"), rest: N_("other star"),
  known: N_("in a database"), checked: N_("in no database"), unchecked: N_("not checked"), inhabited: N_("inhabited"),
  stub: N_("name only") };
// R1 (5.6.0): the target's factions, your standing (journal MyReputation) and what each already gave you
const FAC_CLS = { friendly: "c-green", neutral: "c-dim", unfriendly: "c-red" };
const FAC_BANDS = [N_("Allied"), N_("Friendly"), N_("Cordial"), N_("Neutral"), N_("Unfriendly"), N_("Hostile")];   // the game's bands, for t()
void FAC_BANDS;
function gainText(g) {
  if (!g) return "";
  const parts = [];
  if (g.missions) parts.push(t("{n} missions · {cr} cr", { n: g.missions, cr: fmt(g.credits, 0) }));
  if (g.vouchers) parts.push(t("vouchers {cr} cr", { cr: fmt(g.vouchers, 0) }));
  if (g.materials && g.materials.length) parts.push(g.materials.map(m => m.name + " ×" + m.count).join(", "));
  return parts.join(" · ");
}
function factionRow(F) {
  if (!F || !F.rows || !F.rows.length) return null;
  const list = el("div", { class: "br-factions" }, ...F.rows.map(r => el("div", {},
    el("span", { class: r.controlling ? "c-cyan" : "", text: (r.controlling ? "◆ " : "") + r.name }), " ",
    el("span", { class: FAC_CLS[r.group] || "c-dim", text: r.band ? t(r.band) + " " + fmt(r.rep, 0) : "?" }),
    r.gain ? el("span", { class: "c-amber small", text: " · " + t("gave you: {s}", { s: gainText(r.gain) }) }) : null)),
    el("div", { class: "c-dim small", text: t("standing as of your visit {d} · bonus: missions and vouchers of all your journals",
      { d: String(F.ts || "").slice(0, 10) }) }));
  return row(t("FACTIONS"), list);
}

export function oddsReason(o) {
  const w = String(o.why || "prior").split(" x ")[0].split("/");      // " x level 2.10" is a factor, no words
  const parts = o.near && o.near[1] ? [t("{h} of {n} visits nearby paid", { h: o.near[0], n: o.near[1] })] : [];
  if (w[0] === "prior") return parts[0] || t("no own data yet");
  w.slice(1).forEach((s, i) => {
    if (s === "?") return;
    if (i === 1 && s !== "named") parts.push(t("mass code {m}", { m: s }));
    else if (i === 2 && !WHY[s]) parts.push(t("{s} star", { s }));
    else parts.push(WHY[s] ? t(WHY[s]) : s);
  });
  return parts.join(", ") || t("all own visits");
}

export function oddsText(o) {
  return t("~{p} % chance of an undiscovered body", { p: fmt(o.p, 0) });
}

function expectation(x) {
  if (x.key === "avg_bodies") return t("~{n} bodies (average of {k} known systems in the boxel)", { n: x.n, k: x.of });
  if (x.key === "bio_neighbours") return t("Bio: {n} of {k} visited neighbours", { n: x.n, k: x.of });
  return x.text || "";
}

let lastSig = null, lastTarget = undefined;

export function update(ctx, reason) {
  if (!root) return;
  const b = ctx.store.briefing;
  const ship = ctx.store.ship || {};
  const tg = b && b.target;
  // 5.6: no target - the best next hops instead of an empty page; asked only while the page is open
  if (!tg && !root.hidden) loadHops(hopKey(ctx.store.live, ctx.store.survey, archiveLoading(b), b && b.panel_sweep), () => { lastSig = null; if (!root.hidden) update(ctx, "hops"); });
  // re-render only when something visible changed; animate only a new target
  const sig = JSON.stringify([b && { ...b, generated: 0 }, ship.jumping, ctx.store.survey]);
  if (sig === lastSig && reason !== "show") return;
  lastSig = sig;
  const tname = tg ? tg.name : null;
  const appear = reason === "show" || tname !== lastTarget;
  lastTarget = tname;
  root.replaceChildren();
  const ap = approach(b && b.approach, appear);
  const here = ctx.store.live && ctx.store.live.system;      // 5.3 RETURN POINTS
  if (!tg) {
    const ret = returnRow(b, here, null);
    // 22.12.2026: the sweep is due before a target is chosen - TASKS sends you here for it
    const nav = b ? [wayfinderRow(b.wayfinder, b.wayfinder_offer, ctx), panelSweepRow(b.panel_sweep)].filter(Boolean) : [];
    layout(frame("BRIEFING", t("no target"),
      [el("div", { class: "empty" },
        t("NO JUMP TARGET SET"), el("br"),
        el("span", { class: "c-dim", text: t("Pick a target in the galaxy map – the briefing appears by itself.") })),
      ...(nav.length ? [el("div", { class: "br-rows" }, ...nav)] : [])],
      { cls: "br-main", appear }),
    [hopTiles(here && here.name, hopReason, appear), ret ? frame(t("RETURN POINTS"), "", el("div", { class: "br-rows" }, ret), { appear }) : null],
    [ap, carriersTile(b && b.carriers_here, appear, "here", archiveLoading(b)),
      b && b.navroute && b.navroute.length ? navList(b.navroute, null, appear, b.fuel_route) : null,
      surveyTile(ctx.store.survey, appear)]);
    return;
  }
  const unknown = b.status === "unknown" || b.status === "only_us";
  const st = STATUS[b.status] || [b.status || "", ""];
  const known = (tg.known_sources || []).join(", ");
  const np = tg.navpoint ? "NAVPOINT " + tg.navpoint[0] + "/" + tg.navpoint[1] : (tg.source || "");
  const star = tg.star_class
    ? [el("span", { class: "c-cyan", text: tg.star_class }), " · ",
       tg.scoopable ? el("span", { class: "c-green", text: t("scoopable") }) : el("span", { class: "c-amber", text: t("NOT scoopable") }),
       tg.boost ? el("span", { class: "c-violet", text: " · ⚡ " + (tg.boost === "neutron" ? t("neutron star: FSD boost ×4 in the jet cone")
         : t("white dwarf: FSD boost ×1.5 in the jet cone")) }) : null,
       tg.hazard ? " " : null, hazardChip(tg.hazard, blinkFor("br-haz:" + (tg.name || ""), !!tg.hazard, 5))]
    : [el("span", { class: "c-dim", text: t("unknown (only at StartJump)") })];
  // a new target never seen anywhere pulses a few times, not for as long as it is targeted
  const discBlink = blinkFor("br-disc:" + (tg.name || ""), unknown, 5);
  const statusEl = el("div", {},
    el("div", { class: unknown ? "br-status disc" + (discBlink ? " blinking" : "") : "br-status", style: discBlink || null,
      text: (unknown ? "■ " : "") + t(st[0]) }),
    el("div", { class: "c-dim", text: st[1] ? t(st[1], { s: known }) : "" }),
    b.status === "unknown" && tg.checked_by && tg.checked_by.length
      ? el("div", { class: "c-dim", text: t("checked: {s}", { s: tg.checked_by.join(", ") }) }) : null);
  const rows = [
    row(t("TARGET"), el("span", { class: "br-name", text: tg.name || "?" }),
      tg.distance_ly !== null && tg.distance_ly !== undefined ? el("span", { class: "br-dist" }, el("span", { class: "num", "data-count": tg.distance_ly, "data-digits": 1, text: fmt(tg.distance_ly, 1) }), el("span", { class: "unit", text: "ly" })) : null),
    row(t("STAR"), ...star),
    row("STATUS", statusEl),
  ].map(r => mark(r, "br-hd"));
  const wf = wayfinderRow(b.wayfinder, b.wayfinder_offer, ctx);                   // WAYFINDER (5.2.0)
  if (wf) rows.splice(1, 0, wf);
  const de = oneWayRow(b.dead_end);                       // SG1 (5.2.0)
  if (de) rows.splice(2, 0, de);
  const ps = panelSweepRow(b.panel_sweep);                // WF2 (5.2.0): after WAYFINDER
  if (ps) rows.splice(wf ? 2 : 1, 0, ps);
  const bt = bioTargetRow(b.bio_target);                  // BZ2 (5.2.0)
  if (bt) rows.push(bt);
  if (archiveLoading(b)) rows.push(journalsLine("◌ "));    // F9 (5.4): one-way, valuable bio follow
  const pmr = mark(permitRow(b.permit_mark, ctx), "br-rt");   // WF4b (5.2.0)
  if (pmr) rows.push(pmr);
  const ret = mark(returnRow(b, here, tg), "br-rt");          // 5.3 RETURN POINTS
  if (ret) rows.push(ret);
  // 4.10: codex region (region map by klightspeed); the region names are Frontier's
  if (tg.region) rows.push(mark(row(t("REGION"), el("span", { class: "c-cyan", text: tg.region }),
    tg.region_from ? el("span", { class: "c-amber", text: " · " + t("new region – you leave {r}", { r: tg.region_from }) }) : null), "br-rt"));
  const sec = mark(securityRow(b.security), "br-rt");     // 5.4: criminal / anarchy target
  if (sec) rows.push(sec);
  const fac = mark(factionRow(b.factions), "br-rt");      // R1 (5.6.0): standing and what each gave you
  if (fac) rows.push(fac);
  if (tg.visited) rows.push(row(t("VISITED"), el("span", { class: "c-dim", text: t("You have been there") + (tg.body_count ? " · " + t("{n} bodies", { n: tg.body_count }) : "") })));
  // C1: another commander on this PC was there - your own exploration is still open
  // visited, yes - but what was done there went down with the ship
  if (tg.lost) rows.push(row(t("LOST"), el("span", { class: "c-red", text: t("lost in a crash {d}: {w} - redo", { d: String(tg.lost.ts || "").slice(0, 10),
    w: [tg.lost.scan ? t("{n} scans", { n: tg.lost.scan }) : null, tg.lost.map ? t("{n} maps", { n: tg.lost.map }) : null,
      tg.lost.bio && tg.lost.bio.length ? t("bio: {s}", { s: [...new Set(tg.lost.bio)].join(", ") }) : null].filter(Boolean).join(" · ") }) })));
  if (tg.also_by && tg.also_by.length) rows.push(row(t("ALSO"), el("span", { class: "c-dim", text: t("also explored by {n}", { n: tg.also_by.join(", ") }) })));
  if (tg.odds) {
    const o = tg.odds, cls = o.p >= 15 ? "c-green" : o.p >= 5 ? "" : "c-dim";
    rows.push(row(t("FIND"), el("span", { class: cls, text: oddsText(o) }),
      el("div", { class: "c-dim", text: t("{r} · learnt from {n} visits (range {a}–{b} %)",
        { r: oddsReason(o), n: o.n, a: fmt(o.low, 0), b: fmt(o.high, 0) }) })));
  }
  if (b.expectation && b.expectation.length)
    rows.push(row(t("EXPECTED"), el("div", {}, ...b.expectation.map(x => el("div", { text: expectation(x) })))));
  const f = b.fuel;
  if (f) {
    const parts = [];
    const maxJumps = (n) => " · " + t("{n} max jumps", { n });
    if (f.beyond_range) {
      parts.push(el("span", { class: "c-dim", text: t("Target beyond one jump – {l}/{c} t on board", { l: fmt(f.level, 1), c: fmt(f.capacity, 0) }) }));
      if (f.jumps_left !== null && f.jumps_left !== undefined) parts.push(maxJumps(f.jumps_left));
    } else if (f.after_t !== undefined) {
      parts.push(el("span", { class: f.warning ? "c-amber" : "c-green", text: t("after the jump {a}/{c} t", { a: fmt(f.after_t, 1), c: fmt(f.capacity, 0) }) }));
      if (f.jumps_after !== null && f.jumps_after !== undefined) parts.push(maxJumps(f.jumps_after));
      if (f.cost_t !== undefined) parts.push(el("span", { class: "c-dim", text: "  (" + t("uses ~{c} t", { c: fmt(f.cost_t, 2) }) + ")" }));
    } else {
      parts.push(fmt(f.level, 1) + "/" + fmt(f.capacity, 0) + " t");
      if (f.jumps_left !== null && f.jumps_left !== undefined) parts.push(maxJumps(f.jumps_left));
    }
    if (f.warning) parts.push(el("div", { class: "c-red", text: f.warning }));
    else if (f.scoop_at_target) parts.push(el("span", { class: "c-green", text: " · " + t("refuel at the target") }));
    rows.push(mark(row(t("FUEL"), ...parts), "br-rt br-rt1"));
  }
  const bx = b.boxel;
  if (bx) {
    const bits = [el("span", { class: "c-cyan", text: bx.key }), " · " + bx.size_ly + " ly"];
    if (bx.complete) bits.push(" · ", chip(t("closed"), "mapped"));
    else if (bx.candidates_open !== null && bx.candidates_open !== undefined)
      bits.push(" · ", el("span", { class: bx.candidates_open ? "c-amber" : "c-dim", text: t("{n} candidates open", { n: bx.candidates_open }) }));
    else bits.push(el("span", { class: "c-dim", text: " · " + t("boxel not measured yet") }));
    bits.push(el("div", { class: "c-dim", text: t("{k} known · {v} visited · {a} checked as non-existent", { k: bx.known, v: bx.visited, a: bx.absent }) }));
    rows.push(mark(row("BOXEL", ...bits), "br-rt br-rt1"));
  }
  if (b.signals && b.signals.length) {
    const parts = b.signals.slice(0, 6).map(s => el("div", { class: "c-" + s.tone,
      text: "◆ " + s.label + (s.bodies > 1 ? " · " + t("{n} bodies", { n: s.bodies }) : "") + (s.total > s.bodies ? " · ×" + s.total : "") }));
    rows.push(row(t("SIGNALS"), el("div", {}, ...parts)));
  }
  if (b.materials_found && b.materials_found.length)
    rows.push(row(t("COLLECTED"), el("div", {}, ...b.materials_found.slice(0, 4).map(m =>
      el("div", { class: "c-green", text: m.label + " ×" + m.count + (m.body ? " · " + m.body.replace((tg.name || "") + " ", "") : "") })))));
  const sp = b.sphere;
  if (sp) rows.push(mark(row(t("SPHERE"), sp.inside
    ? el("span", { class: "c-green", text: t("inside the sphere") })
    : el("span", { class: "c-amber", text: t("outside the sphere") }),
    el("span", { class: "c-dim", text: " · " + t("{d} ly from the centre (r {r})", { d: fmt(sp.from_centre_ly, 1), r: fmt(sp.radius, 0) }) })), "br-rt br-rt1"));
  if (tg.remaining_jumps) rows.push(mark(row("ROUTE", t(tg.remaining_jumps === 1 ? "{n} jump to the target" : "{n} jumps to the target", { n: tg.remaining_jumps })), "br-rt br-rt1"));
  const jumpBlink = blinkFor("br-jump", !!ship.jumping, 4);
  if (ship.jumping) rows.push(mark(row(t("JUMP"), el("span", { class: "c-amber" + (jumpBlink ? " blink" : ""), style: jumpBlink || null,
    text: t("FSD ACTIVE") + " ⟫ " + (ship.jumping.name || "") })), "br-rt br-rt1"));

  const has = (r, c) => r.classList.contains(c);
  layout(frame("BRIEFING", np, el("div", { class: "br-rows br-headrow" }, ...rows.filter(r => has(r, "br-hd"))),
    { src: "briefing.target", kind: unknown ? "disc" : "hot", cls: "br-main", appear }),
  [card(t("WHAT YOU CAN FIND"), rows.filter(r => !has(r, "br-hd") && !has(r, "br-rt")), appear),
    card(t("ROUTE & PLACE"), rows.filter(r => has(r, "br-rt")).sort((x, y) => has(y, "br-rt1") - has(x, "br-rt1")), appear)],
  [ap, carriersTile(b.carriers_here, appear, b.carriers_where, archiveLoading(b)),
    b.navroute && b.navroute.length ? navList(b.navroute, tg.name, appear, b.fuel_route) : null,
    surveyTile(ctx.store.survey, appear)]);
  if (appear) countUp(root);
}

// 5.3 RETURN POINTS: the paused sphere's hint, and "remember" for the
// system you are in and the jump target
function returnRow(b, here, tg) {
  const btns = [];
  if (here && here.name) btns.push(rememberButton(here.name, here.id64));
  if (tg && tg.name && !(here && here.name === tg.name)) btns.push(rememberButton(tg.name, tg.id64));
  if (btns.length === 2) {
    btns[0].textContent = "⚑ " + t("here: {n}", { n: here.name });
    btns[1].textContent = "⚑ " + t("target: {n}", { n: tg.name });
  }
  const hint = pausedHint(b && b.sphere_paused);
  if (!hint && !btns.length) return null;
  return row(t("RETURN"), hint, btns.length ? el("div", { class: "row-btns rp-add" }, ...btns) : null);
}

// B1: your own and favourite carriers known in this system - with where that
// comes from and how old it is (never a live position)
const CAR_HOW = { location: N_("your journal"), expected: N_("your journal – jump time passed"),
  docked: N_("docked there"), sighted: N_("seen in the FSS"), jump: N_("jumped with you aboard"),
  spansh: N_("Spansh lookup") };
function carAge(s) {
  if (s === null || s === undefined) return "?";
  return s < 3600 ? t("{n} min ago", { n: Math.max(1, Math.round(s / 60)) }) : s < 172800 ? t("{n} h ago", { n: Math.round(s / 3600) })
    : t("{n} days ago", { n: Math.round(s / 86400) });
}
function carriersTile(list, appear, where, reading = false) {
  // F9 (5.4): your carriers come from your journals - "reading", never "none", until they are read
  if (!list && reading) return frame(where === "target" ? t("CARRIERS AT THE TARGET") : t("CARRIERS HERE"), t("last known"),
    journalsLine(), { src: "briefing.carriers", cls: "br-carriers", appear });
  if (!list || !list.length) return null;
  const rows = list.map((c) => el("div", { class: "br-car" },
    el("span", { class: c.kind === "own" ? "c-amber" : "c-cyan", text: (c.kind === "own" ? "◆ " : "★ ") + [c.name, c.callsign].filter(Boolean).join(" ") }),
    el("span", { class: "c-dim", text: " · " + (c.kind === "own" ? t("your carrier") : t("favourite")) + " · "
      + t(CAR_HOW[c.how] || "your journal") + (c.source === "stored" ? " (" + t("stored") + ")" : "") + " · " + carAge(c.age_s) }),
    c.note ? el("div", { class: "small c-dim", text: c.note }) : null));
  return frame(where === "target" ? t("CARRIERS AT THE TARGET") : t("CARRIERS HERE"), t("last known"),
    el("div", {}, ...rows), { src: "briefing.carriers", cls: "br-carriers", appear });
}

// Sphere progress (/api/survey) – a small tile beside the briefing.
// near a body: what you already know there (finds, open species, the SRV)
const FIND_ICON = { codex: "★", settlement: "⌂", screenshot: "◉", material: "■" };
function approach(a, appear) {
  if (!a) return null;
  const rows = [];
  const facts = [];
  if (a.gravity_g) facts.push(fmt(a.gravity_g, 2) + " g");
  if (a.bio) facts.push("Bio ×" + a.bio + (a.analysed ? " (" + a.analysed + " ✓)" : ""));
  if (a.geo) facts.push("Geo ×" + a.geo);
  if (facts.length) rows.push(el("div", { class: "c-dim", text: facts.join(" · ") }));
  if (a.parked) rows.push(el("div", { class: "c-amber", text: "◆ " + t("your SRV is parked here") }));
  for (const s of a.species) rows.push(el("div", { class: "c-amber", text: "◐ " + s.species + " " + s.samples + "/3" }));
  for (const f of a.finds) rows.push(el("div", {}, el("span", { class: "c-cyan", text: (FIND_ICON[f.kind] || "·") + " " }), f.label || f.kind));
  return frame(t("APPROACH"), a.short || a.body, rows, { src: "briefing.approach", cls: "br-approach", appear });
}

// B-24: the sphere's rest - hours, value and finds ahead, each with its range and n
function forecastRows(F) {
  if (!F || !F.open || !F.hours) return null;
  const h = (v) => fmt(v, v < 10 ? 1 : 0) + " h";
  const parts = [t("{n} open", { n: F.open }), "~" + h(F.hours.mid) + " (" + h(F.hours.lo) + "–" + h(F.hours.hi) + ")"];
  if (F.value) parts.push("~" + fmt(F.value.mid / 1e6, 0) + " M Cr (" + fmt(F.value.lo / 1e6, 0) + "–" + fmt(F.value.hi / 1e6, 0) + ")");
  if (F.finds) parts.push(t("~{f} finds", { f: fmt(F.finds.mid, 0) }));
  const from = (F.minutes_from === "sphere" ? t("{n} systems of this sphere", { n: F.hours.n }) : t("{n} of your systems", { n: F.hours.n }))
    + (F.value ? " · " + t("{n} sessions", { n: F.value.n }) : "") + (F.finds ? " · " + t("{n} first visits", { n: F.finds.n }) : "");
  return el("div", { class: "sv-forecast" },
    el("div", { class: F.thin ? "c-amber" : "c-cyan", text: t("AHEAD") + "  " + parts.join(" · ") }),
    el("div", { class: "c-dim small", text: t("learned from {s}", { s: from }) }));
}

function surveyTile(s, appear) {
  if (!s || !s.center || !s.systems) return null;
  const n = s.systems;
  const body = [
    el("div", { class: "sv-head" },
      el("span", { class: "c-cyan", text: s.start_system || "?" }),
      el("span", { class: "c-dim", text: " · r " + fmt(s.radius, 0) + " ly" + (s.masscodes ? " · " + t("mass") + " " + s.masscodes.split(",").map((c) => "abcdefgh"[+c] || c).join("") : "") })),
    hbar(t("VISITED"), n.visited, Math.max(1, n.known), n.visited + "/" + n.known + (n.pct_visited !== null && n.pct_visited !== undefined ? " · " + fmt(n.pct_visited, 1) + " %" : "")),
    hbar("FSS ✓", n.fss_complete, Math.max(1, n.known), n.fss_complete + "/" + n.known),
  ];
  if (s.boxels && s.boxels.total)
    body.push(hbar("BOXEL ✓", s.boxels.complete, s.boxels.total, s.boxels.complete + "/" + s.boxels.total));
  const fc = forecastRows(s.forecast);
  if (fc) body.push(fc);
  else if (archiveLoading(s)) body.push(journalsLine(t("AHEAD") + "  "));      // F9 (5.4): the forecast learns from your journals
  const extra = [];
  // C1: the survey counts for the main commander
  if (s.commander) extra.push(el("span", { class: "c-dim", text: t("for {n}", { n: s.commander }) +
    (s.also_by && s.also_by.length ? " · " + t("also explored by {n}", { n: s.also_by.map((a) => a.name + " (" + a.visited + ")").join(", ") }) : "") }));
  if (n.only_us) extra.push(el("span", { class: "c-violet", text: t("{n} only known to us", { n: n.only_us }) }));
  if (s.carrier && s.carrier.system) extra.push(el("span", { class: "c-dim", text: "Carrier " + (s.carrier.callsign || s.carrier.name || "") + " · " + s.carrier.system }));
  if (extra.length) body.push(el("div", { class: "sv-extra" }, ...extra));
  // 5.6.0 (G5): what the bars mean and where the sphere is worked
  body.push(helpText(t("VISITED: systems of the sphere you have flown to, of all known in it. FSS ✓: systems with every body found. BOXEL ✓: boxels whose systems are all known or ruled out. AHEAD: what is left, with time, value and finds learnt from your own flights. Start, Pause and Stop are in the EDMC panel; the galaxy map checks in its probe window."), guideLink("sphere")));
  const tag = s.active ? t("active") : t("resting");
  return frame(t("SPHERE"), tag, el("div", { class: "sv-body" }, ...body), { src: "system.map", cls: "br-survey", appear });
}

// I1: a hop no database reports - unknown only where someone was asked
function levelTag(level) {
  if (level === "unchecked") return el("span", { class: "c-dim", text: t("not checked"), title: t("Outside our data frame – no database was asked about this system") });
  if (level === "inhabited") return el("span", { class: "c-dim", text: t("inhabited") });
  return chip(t("unknown"), "first");
}

// F1: where to scoop at the latest along the plotted route - one line
// SG1 (5.2.0): a jump beyond the normal range - is there a way back? Blinks
// only when it appears (blinkFor), then stays. The plugin words its reasons in
// English with numbers; each form has its own translation here.
const DE_PAT = [
  [/^(\d+) known systems? in range$/, (m) => t("{n} known systems in range", { n: m[1] })],
  [/^target (\S+) boosts x([\d.]+)$/, (m) => t("target {s} boosts ×{f}", { s: m[1], f: m[2] })],
  [/^FSD injection (\w+) covers the way back$/, (m) => t("FSD injection {g} covers the way back", { g: t(m[1]) })],
  [/^carrier (\d+) ly away can fetch you$/, (m) => t("carrier {d} ly away can fetch you", { d: m[1] })],
  [/^jumponium (\w+) too weak \(needs \+(\d+) %\)$/, (m) => t("jumponium {g} too weak (needs +{p} %)", { g: t(m[1]), p: m[2] })],
  [/^no known carrier within (\d+) ly$/, (m) => t("no known carrier within {d} ly", { d: m[1] })],
];
const DE_FIXED = [N_("~ little known around the target"), N_("no known system in range"),
  N_("no jumponium for the way back"), N_("jumponium not known yet")];
export const INJ_GRADES = [N_("basic"), N_("standard"), N_("premium")];     // t(grade) above

export function deText(s) {
  for (const [re, f] of DE_PAT) { const m = String(s).match(re); if (m) return f(m); }
  return DE_FIXED.includes(s) ? t(s) : s;
}

export function oneWayText(d) {
  const why = (d.missing || []).map(deText).join(" · ");
  return d.one_way === null ? t("ONE-WAY? little is known around the target (~)") + (why ? " · " + why : "")
    : t("ONE-WAY?") + " " + why;
}

// BZ2 (5.2.0): suited for valuable bio? From what was learnt on this PC.
const BT_WHY = [N_("already found there"), N_("no landable planet there fits a valuable species"),
  N_("too little learnt for this star class")];
function bioTargetRow(v) {
  if (!v) return null;
  if (v.p === undefined || v.p === null) {
    const m = String(v.why || "").match(/^no own sale of a species worth (\d+) M Cr yet$/);
    return row(t("VALUABLE BIO"), el("span", { class: "c-dim", text: m ? t("no own sale of a species worth {n} M Cr yet", { n: m[1] }) : t(v.why || "") }));
  }
  const why = String(v.why || "");
  const m1 = why.match(/^(.+) on a (.+)$/), m2 = why.match(/^by the main star (.+)$/);
  const reason = m1 ? t("{s} on {b}", { s: m1[1], b: m1[2] }) : m2 ? t("by the main star {s}", { s: m2[1] }) : t(why);
  const cls = v.p >= 30 ? "c-green" : v.p >= 10 ? "" : "c-dim";
  return row(t("VALUABLE BIO"), el("span", { class: cls, text: "~" + fmt(v.p, 0) + " %" }),
    el("span", { class: "c-dim", text: " · " + reason + (v.lo != null ? " · " + t("range {a}–{b} %", { a: fmt(v.lo, 0), b: fmt(v.hi, 0) }) : "")
      + (v.n ? " · " + t("learnt from {n}", { n: v.n }) : "") }));
}

function oneWayRow(d) {
  if (!d || !d.boosted) return null;
  const head = t("{d} ly at {r} ly range – the way back needs ×{n}", { d: fmt(d.dist, 1), r: fmt(d.range, 1), n: fmt(d.need, 2) });
  if (d.one_way === false)
    return row(t("BOOST"), el("span", { class: "c-green", text: t("way back known") + ": " + (d.ok || []).map(deText).join(" · ") }),
      el("div", { class: "c-dim", text: head }));
  const bl = blinkFor("br-oneway:" + (d.target || ""), true, 5);
  return row(t("BOOST"), el("span", { class: (d.level === "alert" ? "c-red" : "c-amber") + (bl ? " blink" : ""), style: bl || null, text: oneWayText(d) }),
    (d.ok || []).length ? el("div", { class: "c-green", text: (d.ok || []).map(deText).join(" · ") }) : null,
    el("div", { class: "c-dim", text: head }));
}

// NS6 (5.4): a ship without a fuel scoop - the plugin's refuel plan on the route
// (fuel_route.refuel): enough, a refuel stop, a station behind us, or one-way
function spanshAge(p) {
  return p && p.source === "Spansh" && p.age_s != null ? " · " + t("Spansh {h} h ago", { h: Math.floor(p.age_s / 3600) }) : "";
}
function refuelLine(r) {
  const line = (cls, text) => el("div", { class: cls + " small", text: "⛽ " + text });
  if (r.ok) return line("c-dim", t("Fuel enough – arrive with {t} t ({n} jumps left)", { t: fmt(r.arrive_t, 0), n: r.jumps_left_end }));
  if (r.stops && r.stops.length) {
    const s = r.stops[0], p = s.point || {};
    return line("c-amber", t("Refuel before jump {k}: {station}, {system}, +{d} ly detour, {p} pad",
      { k: s.n + 1, station: p.name, system: p.system, d: fmt(s.detour_ly, 0), p: p.pad }) + spanshAge(p));
  }
  if (r.back) {
    return line("c-amber", t("Refuel first: {station}, {system}, {d} ly back",
      { station: r.back.name, system: r.back.system, d: fmt(r.back.dist, 0) }) + spanshAge(r.back));
  }
  const a = r.alt;
  return el("div", {}, line("c-red", t("ONE-WAY: fuel ends at jump {k}", { k: (r.critical || {}).n })),
    a ? line("c-dim", t("Best alternative: {station}, {system}, {d} ly", { station: a.name, system: a.system, d: fmt(a.dist, 0) }) + spanshAge(a))
      : line("c-red", t("No refuel stop known – the Fuel Rats help for free")));
}

function fuelLine(fr) {
  if (!fr) return null;
  if (fr.refuel) return refuelLine(fr.refuel);
  if (fr.refuel === null) return journalsLine("⛽ ");     // F9 (5.4): the refuel plan needs your journals' stations
  // NS1 (10.12.2026): without a fuel scoop only a station or carrier refuels
  if (fr.stranded && fr.scoop === false) return el("div", { class: "c-red small", text: "⛽ " + t(fr.stranded.hard
    ? "Fuel runs out at jump {n} – no fuel scoop: refuel at a station or carrier before"
    : "Fuel runs low at jump {n} – no fuel scoop: refuel at a station or carrier before", { n: fr.stranded.n }) });
  if (fr.stranded) return el("div", { class: "c-red small", text: "⛽ " + t(fr.stranded.hard ? "Fuel runs out at jump {n} – plot via scoopable stars"
    : "Fuel runs low at jump {n} – plot via scoopable stars", { n: fr.stranded.n }) });
  if (fr.gaps && fr.gaps.length) {
    const g = fr.gaps[0];
    return el("div", { class: "c-red small", text: "⛽ " + t("No scoopable star on jumps {a}–{b}: {need} t needed, tank {cap} t", { a: g.from, b: g.to, need: fmt(g.need, 0), cap: fmt(g.cap, 0) }) });
  }
  if (fr.latest && fr.latest.length) {
    const m = fr.latest[0];
    const more = fr.latest.length > 1 ? " · " + t("{n} more stops", { n: fr.latest.length - 1 }) : "";
    return el("div", { class: "c-amber small", text: "⛽ " + (m.n === 0 ? t("Scoop here at the latest")
      : t("Scoop at the latest at {s} (jump {n} of {m})", { s: m.name || "?", n: m.n, m: fr.jumps })) + more });
  }
  return el("div", { class: "c-dim small", text: "⛽ " + t("Fuel lasts all {n} jumps (~{f} t left)", { n: fr.jumps, f: fmt(fr.arrive, 0) }) });
}

// HZ1 (user 05.12.): the stars that hurt, as the overlay warns of them
const HAZARD = {
  neutron: N_("NEUTRON STAR – jet cones hurt, heat"),
  white_dwarf: N_("WHITE DWARF – jet cones hurt, heat"),
  black_hole: N_("BLACK HOLE – no fuel scoop there"),
};
function hazardChip(kind, blink) {
  if (!HAZARD[kind]) return null;
  const c = chip("⚠ " + t(HAZARD[kind]), kind === "neutron" ? "alert" : "warn");
  if (blink) { c.classList.add("blinking"); c.setAttribute("style", blink); }
  c.title = t(HAZARD[kind]);
  return c;
}

// WAYFINDER (5.2.0): where the galaxy map selects nothing, the pick in the
// NAV panel rated, and the next pick by name
// 5.4: the switch by hand - on with the goal "out of the region", or off again
function wayfinderSwitch(body, label, ctx) {
  const msg = el("span", { class: "c-dim small" });
  const btn = el("button", { class: body.action === "on" ? "btn-primary" : "", text: label });
  btn.onclick = async () => {
    btn.disabled = true;
    try {
      await postJSON("/api/wayfinder", body);
      ctx.refresh("briefing");
      ctx.refresh("ship");                                // the header shows WAYFINDER at once
    } catch (e) {
      msg.textContent = " " + failText(e, "not sent: {e}");
      btn.disabled = false;
    }
  };
  return el("div", { class: "row-btns" }, btn, msg);
}
function wayfinderRow(w, offer, ctx) {
  if (offer && !(w && w.active)) {
    return row(t("WAYFINDER (experimental)"), el("div", { title: t("experimental - relies on the cockpit NAV panel; galaxy map blocked regions") },
      el("div", { class: "c-amber", text: t("The galaxy map seems to select nothing here (picks without a route). Choose a goal and switch WAYFINDER on.") }),
      wayfinderSwitch({ action: "on", goal: { kind: "region" } },
        t("Activate Wayfinder navigation → {n}", { n: t("out of the region") }), ctx)));
  }
  if (!w || !w.active) return null;
  const parts = [];
  if (w.rating) parts.push(el("div", { class: "c-amber", text: wayRating(w.rating) }));
  if (w.next) {
    const v = { n: w.next.name, d: fmt(w.next.dist, 1), h: w.next.hops, g: w.goal || "?" };
    parts.push(el("div", { class: "c-cyan", text: w.next.hops === 1
      ? t("select in NAV panel: {n} ({d} ly) - the goal", v)
      : t("select in NAV panel: {n} ({d} ly), {h} hops to {g}", v) }));
  }
  if (w.best) {                                         // LN3 (5.2.0): the best hop for the search
    const b = w.best;
    parts.push(el("div", { class: "c-green", text: t("best for the search: {n} ({d} ly)",
      { n: b.name, d: (b.approx ? "~" : "") + fmt(b.ly, 1) }) + " · " + hopReason(b, { alone: true }) }));
  }
  if (!parts.length) parts.push(el("div", { class: "c-dim", text: t("NAV panel only here - no system known on the way") }));
  parts.push(wayfinderSwitch({ action: "off" }, t("Deactivate Wayfinder navigation"), ctx));
  // user 05.12.: an experimental feature - said in the label and the tooltip
  return row(t("WAYFINDER (experimental)"), el("div", { title: t("experimental - relies on the cockpit NAV panel; galaxy map blocked regions") + "\n" +
    t("Here the galaxy map selects nothing: pick systems in the cockpit's NAV panel (up to 20 ly). '~' = position from the system's boxel.") }, ...parts));
}
// LN3 (5.2.0): why a hop is worth it - "+3 unswept boxels in panel range,
// together ~22 % find": the chance of at least one find there (the hop's own
// body odds and the boxels newly inside the NAV panel's range together);
// opts.alone: also the chance when no boxel comes in (WAYFINDER's line)
export function hopReason(h, opts = {}) {
  const parts = [];
  const g = h.gain || {};
  const p = h.value != null ? Math.round(100 * h.value) : null;
  if (g.boxels) {
    parts.push(t(g.boxels === 1 ? "+1 unswept boxel in panel range" : "+{b} unswept boxels in panel range",
      { b: g.boxels }) + (g.n ? "" : " " + t("(assumed)")));
    if (p != null) parts.push(t("together ~{p} % find", { p }));
  } else if (p != null && opts.alone) parts.push(t("~{p} % find", { p }));
  if (h.dead_end) parts.push(t("no onward system known - only back"));
  // WF4: an own permit mark - the galaxy map shows it locked
  if (h.beyond_panel) parts.push(t("map shows permit (own mark) - beyond the NAV panel, cannot be plotted"));
  else if (h.permit_mark) parts.push(t("map shows permit (own mark) - select it in the NAV panel"));
  return parts.join(", ");
}
// WF4b (user 05.12.): "Report as permit locked" - the galaxy map shows the
// target just selected in the NAV panel as locked (never the current system:
// you are in it, so it is not locked). Our
// own local mark (the same as in GALAXY, same undo); nothing is sent. Real
// permits (EDDiscovery) are named, never marked.
function permitRow(p, ctx) {
  if (!p || !p.name) return null;
  const msg = el("span", { class: "c-dim small" });
  const send = async (body, btn) => {
    btn.disabled = true;
    try {
      await postJSON("/api/permitmarks", body);
      ctx.refresh("briefing");
    } catch (e) {
      msg.textContent = " " + t("not sent: {e}", { e: e.message || e });
      btn.disabled = false;
    }
  };
  if (p.real) return row(t("PERMIT"), el("span", { class: "c-red", text: t("a real permit (EDDiscovery)") }));
  if (p.mark) {
    const undo = el("button", { text: t("Undo mark") });
    undo.onclick = () => send({ action: "remove", name: p.name, id64: p.id64 || null }, undo);
    return row(t("PERMIT"), el("span", { class: "c-amber", text: p.mark === "sector"
      ? t("marked: map shows permit (whole sector)") : t("marked: map shows permit") }), " ", undo, msg);
  }
  const rep = el("button", { text: t("Report as permit locked"),
    title: t("the galaxy map shows {n} as permit-locked: an own mark, kept here only - nothing is sent", { n: p.name }) });
  rep.onclick = () => send({ action: "add", scope: "system", name: p.name, id64: p.id64 || null, pos: p.pos || null }, rep);
  return row(t("PERMIT"), rep, msg);
}
// WF2 (5.2.0): the NAV panel as an existence oracle - select every system the
// panel lists once, then "Panel checked": the plugin rules out the own probe
// candidates not selected whose whole boxel lies inside the panel range
function panelSweepRow(p) {
  if (p && !p.active && p.idle) return row(t("PANEL SWEEP"), el("div", {}, sweepIdleLine(p), sweepNextLine(p)));
  if (!p || !p.active) return null;
  return row(t("PANEL SWEEP"), el("div", { title: t("Every selected system exists. A candidate not selected counts as absent only when its whole boxel lies 2 ly inside the panel range.") }, ...panelSweepParts(p)));
}
// the sweep's controls - also in GALAXY's WAYFINDER frame (WF3)
export function panelSweepParts(p) {
  const msg = el("span", { class: "c-dim small" });
  const btn = el("button", { class: "btn-primary", text: t("Panel checked"), onclick: async () => {
    btn.disabled = true;
    try {
      await postJSON("/api/panelsweep/close", {});
      msg.textContent = " " + t("sent - the plugin rules out the candidates not selected");
    } catch (e) {
      msg.textContent = " " + t("not sent: {e}", { e: e.message || e });
      btn.disabled = false;
    }
  } });
  const parts = [
    p.sphere && p.due ? el("div", { class: "c-amber", text: t("Survey sphere: a sweep here can rule out {n} own candidates", { n: p.due }) }) : null,
    el("div", { class: "c-cyan", text: t("Select every system the NAV panel lists, then:") }),
    // UI (5.2.0): the primary action, lit in the theme's accent, the progress beside it
    el("div", {}, btn, el("span", { class: "btn-progress c-cyan", text: t("{n} selected here", { n: p.selected }) }), msg)];
  if (p.range_seen) parts.push(el("div", { class: "c-dim small", text: t("panel range seen: {r} ly", { r: fmt(p.range_seen, 1) }) }));
  if (p.last) parts.push(el("div", { class: "c-dim small", text: t("last sweep ({s}): {o} candidates ruled out, {c} boxels closed",
    { s: p.last.system || "?", o: p.last.ruled_out, c: p.last.closed }) }));
  return parts.filter(Boolean);
}
// 5.6.0 (user 24.12.2026): in a running sphere, why no sweep - and so no button - is due here
export function sweepIdleLine(p) {
  if (!p || p.active || !p.idle) return null;
  const c = p.covered;
  return el("div", { class: "c-dim small", text: p.idle === "covered" && c
    ? t("Not needed here: the sweep in {s}, {d} ly away, covers it.", { s: c.system || "?", d: fmt(c.ly, 1) })
    : t("Not needed here: no own candidate within the panel's range.") });
}
// N4 (5.6.0): the next flight target where a sweep pays - GALAXY's sphere frame
export function sweepNextLine(p) {
  const nx = p && p.next;
  if (!nx) return null;
  return el("div", { class: "c-cyan small", title: t("A flight target with own candidates inside the NAV panel range and no sweep within one range."),
    text: t("Next sweep point: {s} · {d} ly · {n} candidates", { s: nx.name, d: fmt(nx.ly, 1), n: nx.candidates }) });
}

// one rated pick: "Name 14.3 ly | 7.3 ly closer (21.7 to go) | class M, scoopable"
function wayRating(r) {
  const a = r.approx ? "~" : "";
  const p = [r.name + " " + a + fmt(r.dist, 1) + " ly"];
  if (r.closer != null) {
    p.push(r.closer > 0.05 ? t("{a}{c} ly closer ({l} to go)", { a, c: fmt(r.closer, 1), l: fmt(r.left, 1) })
      : t("leads away {a}{c} ly", { a, c: fmt(-r.closer, 1) }));
  }
  if (r.star_class) {
    p.push(r.scoop ? t("class {c}, scoopable", { c: r.star_class }) : t("class {c}", { c: r.star_class }));
  }
  if (!r.in_panel) p.push(t("beyond the panel's {p} ly", { p: fmt(r.panel, 1) }));
  return p.join(" | ");
}
function hazardTitle(kind, boost) {
  return [HAZARD[kind] ? t(HAZARD[kind]) : "", boost ? t("jet cone: FSD boost") : ""].filter(Boolean).join(" · ");
}

function navList(hops, target, appear, fr) {
  const list = el("ol", { class: "navlist" });
  for (const h of hops) {
    const unknown = !(h.known_sources && h.known_sources.length);
    const fuel = h.fuel_out ? chip(t("fuel out"), "alert") : h.refuel_stop ? chip(t("refuel stop"), "warn")
      : h.scoop_latest ? chip(t("scoop at the latest"), "warn") : h.fuel_gap ? chip(t("no scoop"), "alert") : null;
    list.append(el("li", { class: (h.name === target ? "cur" : "") + (h.scoop_latest ? " scoop-latest" : "") },
      el("span", { class: "nl-n", text: String(h.n).padStart(2, "0") }),
      el("span", { class: "nl-name", text: h.name }),
      // HZ1: a star that hurts is marked in its own column - the row keeps its layout
      el("span", { class: "nl-star " + (h.hazard === "neutron" ? "c-red" : h.hazard ? "c-amber"
        : h.boost ? "c-violet" : h.scoopable === false ? "c-amber" : "c-cyan"),
        text: (h.star_class || "?") + (h.boost ? " ⚡" : "") + (h.hazard ? " ⚠" : ""),
        title: hazardTitle(h.hazard, h.boost) }),
      el("span", { class: "nl-ly", text: h.jump_ly ? fmt(h.jump_ly, 1) + " ly" : "" }),
      unknown ? levelTag(h.level) : (h.visited ? chip(t("visited"), "mapped") : el("span", { class: "c-dim", text: h.known_sources.join(" ") })),
      h.lost ? chip(t("lost"), "alert") : null,
      fuel));
  }
  return frame("NAVPOINTS", t("{n} jumps plotted", { n: hops.length }), [fuelLine(fr), el("div", { class: "scroll" }, list)], { src: "briefing.target", cls: "br-nav", appear });
}
