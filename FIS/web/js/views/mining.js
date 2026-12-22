// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// MINING – everything about mining in one place. Tritium first (deep space:
// the carrier's fuel), then goods to sell (what pays the carrier's upkeep).
// Left: the session (live or the last one), tritium for the carrier, the
// mining ships. Right: ring hotspots nearby, goods and income, all sessions.

import { getJSON } from "../api.js";
import { archiveLoading, archivePending, archiveRetry, el, frame, fmt, journalsLine, journalsWait, withPopout, C, helpText } from "../ui.js";
import { t, N_ } from "../i18n.js";
import { rhinoHold } from "./rhino.js";

const CONTENT = { low: N_("low"), medium: N_("medium"), high: N_("high") };
const VERDICT = { good: N_("good rock"), fair: N_("fair"), poor: N_("poor - move on") };
let root = null, data = null, busy = false, live = null, liveBusy = false, liveBox = null;
let material = localStorage.getItem("fis.mine.material") || "tritium";
// TH8 (5.1.0): sub-tabs LIVE | HISTORY | PLACES (KONZEPT 2.2) - one long page before
let tab = (() => { try { return localStorage.getItem("fis.mine.tab") || "live"; } catch (e) { return "live"; } })();

export function mount(r) {
  root = r;
  root.classList.add("mine-view");
  window.addEventListener("fis-layout", () => { if (data) render(); });
}

export async function update(ctx, reason) {
  if (!root) return;
  if (reason === "live") { if (data) await updateLive(); return; }   // Status.json: cheap, often
  if (busy) return;
  busy = true;
  try { data = await getJSON("/api/mining"); } catch (e) { data = null; }
  try { live = await getJSON("/api/mining/live"); } catch (e) { live = null; }
  busy = false;
  render();
}

async function updateLive() {
  if (liveBusy) return;
  liveBusy = true;
  try { live = await getJSON("/api/mining/live"); } catch (e) { /* keep the last */ }
  liveBusy = false;
  if (liveBox) { const n = liveStatus(); liveBox.replaceWith(n); liveBox = n; }
}

function stamp(ts) {
  return ts ? new Date(ts * 1000).toLocaleString(undefined, { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
}
function age(s) {
  if (s === null || s === undefined) return "?";
  return s < 3600 ? t("{n} min ago", { n: Math.max(1, Math.round(s / 60)) }) : s < 172800 ? t("{n} h ago", { n: Math.round(s / 3600) })
    : t("{n} days ago", { n: Math.round(s / 86400) });
}
function cr(v) { return v === null || v === undefined ? "–" : Math.abs(v) >= 1e6 ? fmt(v / 1e6, 1) + " M Cr" : fmt(v, 0) + " Cr"; }
function row(k, ...v) { return el("div", { class: "ns-row" }, el("div", { class: "ns-k", text: k }), el("div", { class: "ns-v" }, ...v)); }
function detail(id) {
  if (!id) return;
  const w = window.open(location.pathname + "?solo=tactical&system=" + id, "fis-detail", "popup,width=1280,height=860");
  if (w) w.focus();
}

function render() {
  if (!root) return;
  root.replaceChildren();
  if (!data) { root.append(frame(t("MINING"), "", el("div", { class: "empty", text: t("no data yet") }))); return; }
  if (archivePending(data)) {       // F2: the journals are still read
    root.append(journalsWait(t("MINING")));
    archiveRetry("mining", () => { if (root && root.isConnected) update(null, "data"); });
    return;
  }
  const tb = (k, label) => el("button", { class: tab === k ? "on" : "", "aria-pressed": tab === k ? "true" : "false", text: label,
    onclick: () => { tab = k; try { localStorage.setItem("fis.mine.tab", k); } catch (e) { /* private window */ } render(); } });
  root.append(el("div", { class: "kc-tabs" }, tb("live", t("LIVE")), tb("history", t("HISTORY")), tb("places", t("PLACES"))));
  liveBox = null;
  if (tab === "history") {
    root.append(el("div", { class: "mine-grid" }, el("div", { class: "mine-col" }, history()),
      el("div", { class: "mine-col" }, fields(), methods(), goods())));          // TRITIUM only under LIVE (user 24.11.)
  } else if (tab === "places") {
    const rank = hotspotRank();       // 5.5 M1: without a ranking the ships fill the right column
    root.append(el("div", { class: "mine-grid" }, el("div", { class: "mine-col" }, hotspots(), rank ? ships() : null),
      el("div", { class: "mine-col" }, rank || ships())));
  } else {
    root.append(el("div", { class: "mine-grid" },
      el("div", { class: "mine-col" }, withPopout(liveBox = liveStatus(), "mining"), session()),
      el("div", { class: "mine-col" }, limpets(), tritium())));
  }
}

// ------------------------------------------------------------ live status
// two bars: the hold (limpets | goods | free, with the advised limpet load
// marked) and the refining of the last 10 minutes (one tick per tonne - the
// game writes nothing about the refinery's bins, only each finished tonne)
const GOOD_COL = [C.green, C.amber, C.violet, C.blue, "#E8A06A"];

// TH8: a number as one element per digit - plain text in most themes, counter
// segments in Belt industrial
function counter(n) {
  return el("span", { class: "mh-count", title: String(n) }, ...String(n).split("").map(d => el("b", { text: d })));
}

// 21.12.2026 (user): steer to a hold that ends full with no limpet left -
// over: more collectors per rock, short: good rocks only; the collectors out
// now still bring ore (pending_t), counted in
const BALANCE = {
  full: [N_("hold full, {n} limpets aboard - launch them as collectors, the refinery fills the room"), "c-amber"],
  ok: [N_("limpets on target: hold full with none left"), "c-green"],
  over: [N_("+{n} limpets over full - more collectors per rock"), "c-amber", N_("+{n} limpets spare at full - about {c} collectors per rock mined (so far {c0})"),
    N_("+{n} limpets spare at full - more than the {c90} collectors per rock you ever send; for rocks this rich load about {f} fewer")],
  short: [N_("{n} limpets short of full - good rocks only, fewer collectors"), "c-amber", N_("{n} limpets short of full - good rocks only, about {c} collectors per rock mined (so far {c0})")],
  learning: [N_("limpet balance from {need} finished rocks ({d} so far)"), "c-dim"],
};
// 5.6.0: which words - more collectors than you ever send (b[3]), the aim per rock (b[2]) or plain
function balanceKey(b, B) {
  if (b[3] && B.fewer !== null && B.fewer !== undefined) return b[3];
  return b[2] && B.per_rock !== null && B.per_rock !== undefined ? b[2] : b[0];
}
function balanceArgs(B) {
  return { n: Math.abs(B.n || 0), c: fmt(B.per_rock, 1), c0: fmt(B.now, 1), need: B.need, d: B.rocks,
    c90: fmt(B.cap, 0), f: B.fewer };
}
function balanceLine(B, pending, cal) {
  const b = B && BALANCE[B.state];
  if (!b) return null;
  const why = [];
  if (cal) why.push(t("rate from the prospectors' shares: about {t} t per rock, {r} limpets per tonne", { t: fmt(cal.t_rock, 1), r: fmt(cal.ratio, 2) }));
  if (pending) why.push(t("counts {p} t the collectors out now still bring", { p: fmt(pending, 0) }));
  return el("div", { class: "small " + b[1], text: t(balanceKey(b, B), balanceArgs(B)), title: why.join(" · ") });
}

// ore thrown out before is refined again: purge the bin instead
function junkLines(L) {
  return (L.junk || []).map(j => el("div", { class: "small c-amber",
    text: t("{m}: thrown out before - purge its refinery bin instead of refining it ({n} t so far)", { m: j.name, n: j.refined }) }));
}

// how far cargo space and limpets go - F9 (5.4): learnt from your sessions, so
// "reading" while the journals are read
function reach(L) {
  if (archiveLoading(L)) return journalsLine();
  const est = [];
  if (L.full_in_min !== undefined) est.push(t("full in ~{m} min at this rate", { m: fmt(L.full_in_min, 0) }));
  if (L.limpets_out_min !== undefined) est.push(t("limpets out in ~{m} min at this rate", { m: fmt(L.limpets_out_min, 0) }));
  const short = L.limpets_for_t !== null && L.limpets_for_t !== undefined && L.room_t !== undefined && L.limpets_for_t < L.room_t;
  if (L.room_t !== undefined)
    est.push(short ? t("limpets last for ~{t} t - room for {f} t", { t: fmt(L.limpets_for_t, 0), f: fmt(L.room_t, 0) })
      : t("room for ~{f} t, limpets last for ~{t} t - enough", { f: fmt(L.room_t, 0), t: fmt(L.limpets_for_t, 0) }));
  return est.length ? el("div", { class: "small " + (short ? "c-amber" : "c-dim"), text: est.join(" · ") }) : null;
}

function liveStatus() {
  const L = live;
  if (!L || !L.capacity) return frame(t("MINING STATUS"), "", el("div", { class: "c-dim", text: t("no data yet") }), { appear: false });
  const cap = L.capacity, pct = (n) => (100 * n / cap).toFixed(2) + "%";
  const segs = [el("i", { class: "mh-limpets", style: { width: pct(L.limpets) }, title: t("Limpets") + " " + L.limpets })];
  L.goods.forEach((g, i) => segs.push(el("i", { style: { width: pct(g.count), background: GOOD_COL[i % GOOD_COL.length] }, title: g.name + " " + g.count + " t" })));
  const hold = el("div", { class: "mh-bar" }, ...segs,
    L.advice ? el("b", { class: "mh-mark", style: { left: pct(L.advice.limpets) }, title: t("advised: {n} limpets", { n: L.advice.limpets }) }) : null);
  const legend = el("div", { class: "mh-legend small" },
    el("span", { class: "c-cyan" }, "■ " + t("Limpets") + " ", counter(L.limpets)),
    ...L.goods.map((g, i) => el("span", { style: { color: GOOD_COL[i % GOOD_COL.length] }, text: "■ " + g.name + " " + g.count + " t" })),
    el("span", { class: "c-dim", text: "□ " + t("free") + " " + fmt(L.free, 0) + " / " + fmt(cap, 0) + " t" }));
  const ticks = el("div", { class: "mh-bar mh-ticks", title: t("each tonne refined in the last 10 minutes") },
    ...(L.ticks || []).map(s => el("b", { style: { left: (100 - 100 * s / 600).toFixed(2) + "%" } })));
  const rows = [
    el("div", { class: "mh-row" }, el("span", { class: "c-dim", text: t("Hold") }), hold), legend,
    el("div", { class: "mh-row" }, el("span", { class: "c-dim", text: t("Refined") }), ticks),
    el("div", { class: "mh-legend small" }, el("span", { class: "c-dim", text: "−10 min" }),
      el("span", { class: L.rate_h ? "c-green" : "c-dim", text: L.rate_h ? t("{r} t/h now", { r: fmt(L.rate_h, 0) }) : t("nothing refined in 10 min") }),
      el("span", { class: "c-dim", text: t("now") })),
  ];
  if (L.rhino) rows.unshift(rhinoHold(L.rhino));
  if (L.target_name) rows.push(el("div", { class: "small", text: t("Target") + ": " + L.target_name }));
  const O = L.odds;
  if (O && O.p !== null && O.p !== undefined)            // MP4: before the first laser shot
    rows.push(el("div", { class: "small " + (O.thin ? "c-dim" : ODDS_CLS[O.verdict] || ""), title: oddsTitle(O),
      text: t("{r}: {p} % chance of a good field ({n} fields)", { r: O.ring.replace(/^.* Sector /, ""), p: fmt(100 * O.p, 0), n: O.n }) }));
  const re = reach(L);
  if (re) rows.push(re);
  if (!archiveLoading(L)) {
    const bl = balanceLine(L.balance, L.pending_t, L.calib);
    if (bl) rows.push(bl);
    rows.push(...junkLines(L));
  }
  // ML1: collectors out - how long waves were seen working so far
  const CL = L.collectors;
  if (CL && CL.life && CL.last_wave_ago !== null && CL.last_wave_ago !== undefined) {
    const old = CL.last_wave_ago > CL.life.max_s;
    rows.push(el("div", { class: "small " + (old ? "c-amber" : "c-dim"),
      text: t(CL.life.n === 1 ? "collectors out for {a} - waves seen working up to {m} (median {d}, {n} wave)"
        : "collectors out for {a} - waves seen working up to {m} (median {d}, {n} waves)",
        { a: mmss(CL.last_wave_ago), m: mmss(CL.life.max_s), d: mmss(CL.life.median_s), n: CL.life.n })
        + (old ? " · " + t("longer than ever seen - they may be gone") : "") }));
  }
  // prospector reports: the last one large, a few before it
  const rocks = L.rocks || [];
  if (rocks.length) {
    const r = rocks[0], key = L.key;
    rows.push(el("div", { class: "sr-h", text: t("Prospector") + " · " + (r.ago < 90 ? t("{s} s ago", { s: r.ago }) : t("{n} min ago", { n: Math.round(r.ago / 60) })) }));
    rows.push(el("div", { class: "pr-rock" }, ...r.materials.map(m => el("div", { class: "pr-mat" + (m.key === key ? " key" : "") },
      el("span", { text: m.name }), el("span", { class: "lbar" }, el("i", { style: { width: Math.min(100, m.pct * 2) + "%" } })),
      el("span", { class: "num", text: fmt(m.pct, 1) + " %" })))));
    rows.push(el("div", { class: "small " + (r.verdict === "good" ? "c-green" : r.verdict === "poor" ? "c-amber" : ""),
      text: [r.content ? t(CONTENT[r.content]) : "", r.motherlode ? "◆ " + t("motherlode") + ": " + r.motherlode : "",
        r.remaining < 100 ? t("{r} % left", { r: fmt(r.remaining, 0) }) : "",
        r.verdict ? t(VERDICT[r.verdict]) + (L.best_share ? " (" + t("best {b} %", { b: fmt(L.best_share, 1) }) + ")" : "") : ""].filter(Boolean).join(" · ") }));
    if (rocks.length > 1) rows.push(el("div", { class: "pr-list small c-dim" }, ...rocks.slice(1).map(x =>
      el("div", { class: x.verdict === "good" ? "c-green" : "", text: fmt(Math.round(x.ago / 60), 0) + " min · " + (key ? fmt(x.share, 1) + " % " : "")
        + (x.content ? t(CONTENT[x.content]) : "") + (x.motherlode ? " · ◆ " + x.motherlode : "") }))));
  }
  return frame(t("MINING STATUS"), L.active ? t("live") + " · " + (L.ship || "") : (L.ship || ""), rows, { cls: "mine-live", appear: false });
}

// ------------------------------------------------------------ session
function session() {
  const m = data.session;
  if (!m) return frame(t("MINING"), "", el("div", { class: "c-dim", text: t("No mining in the journals yet.") }), { appear: false });
  const rock = (a) => a.materials.slice(0, 3).map(x => x.name + " " + fmt(x.pct, 1) + " %").join(" · ")
    + (a.content ? " · " + t(CONTENT[a.content]) : "") + (a.motherlode ? " · ◆ " + a.motherlode : "");
  // M2: ground mining (SRV Rhino) has no limpets and no asteroids
  const ground = m.kind === "ground";
  return frame(t("MINING"), (ground ? t("ground · {v}", { v: m.vehicle || "SRV" }) + " · " : "") + (m.active ? t("active") : stamp(m.end)), [
    el("div", { class: "mine-rate-big", text: fmt(m.per_hour, 1) + " t/h" }),
    el("div", { class: "gal-big" }, el("span", { class: "c-cyan", text: fmt(m.total, 0) + " t" }),
      el("span", { class: "c-dim", text: "  " + t("{h} t/h · {m} per minute · {n} min", { h: fmt(m.per_hour, 1), m: fmt(m.per_min, 2), n: m.minutes }) })),
    ...m.refined.map(r => el("div", { class: "cg" }, el("span", { text: r.name }),
      el("span", { class: "num", text: fmt(r.count, 0) + " t · " + fmt(r.per_hour, 1) + " t/h" }))),
    ground ? el("div", { class: "small c-dim", text: t("Ground mining from the surface vehicle - no limpets; not counted in the limpet advice.") }) : null,
    ground ? null : el("div", { class: "small", text: t("Limpets: {p} prospector · {c} collector launched · {l} on board",
      { p: m.drones.prospector, c: m.drones.collection, l: data.limpets }) }),
    ground ? null : el("div", { class: "small c-dim", text: t("{n} asteroids prospected · {ml} motherlodes · {c} cracked",
      { n: m.asteroids, ml: m.motherlodes, c: m.cracked }) }),
    m.last ? el("div", { class: "small", text: t("Last rock") + ": " + rock(m.last)
      + (m.last.remaining !== null && m.last.remaining !== undefined && m.last.remaining < 100 ? " · " + t("{r} % left", { r: fmt(m.last.remaining, 0) }) : "") }) : null,
    m.best ? el("div", { class: "small c-green", text: t("Best rock") + ": " + rock(m.best) }) : null,
    m.carrier_jumps ? el("div", { class: "small c-amber", text: t("Tritium mined: ≈ {j} carrier jumps of 500 ly", { j: fmt(m.carrier_jumps, 1) }) }) : null,
  ], { appear: false });
}

const mmss = (s) => Math.floor(s / 60) + ":" + String(Math.round(s % 60)).padStart(2, "0") + " min";
const CTRL = { collector: N_("collector limpet controller"), mining: N_("mining multi-limpet controller"),
  universal: N_("universal multi-limpet controller") };

// ML1: collector waves seen working, per controller - no expiry event exists
function collectorLife(P) {
  return (P.collector_life || []).map(c => el("div", { class: "c-dim small",
    title: t("From a launch wave to the last tonne refined before the next wave or the end of the session. The journal writes no expiry, so this is only what was seen."),
    text: t(c.n === 1 ? "Collectors ({c} {g}): seen working up to {m}, median {d}, 90 % {p} ({n} wave)"
      : "Collectors ({c} {g}): seen working up to {m}, median {d}, 90 % {p} ({n} waves)",
      { c: c.label ? t(CTRL[c.label.kind]) : "?", g: c.label ? c.label.grade : "", m: mmss(c.max_s), d: mmss(c.median_s), p: mmss(c.p90_s), n: c.n }) }));
}

// ------------------------------------------------------------ limpet load
// cargo = limpets + ore; your sessions say how many limpets a tonne takes
function limpets() {
  const P = data.limpet_plan;
  if (!P || !P.ships.length) return null;
  const a = P.ratio.all;
  const basis = a ? t("Your sessions: {r} limpets per tonne kept ({n} sessions, {t} t) · per rock {p} prospector, {c} collector, {tr} t",
    { r: fmt(a.ratio, 2), n: a.sessions, t: fmt(a.tonnes, 0), p: fmt(a.per_rock_prospector, 1), c: fmt(a.per_rock_collector, 1), tr: fmt(a.tonnes_per_rock, 1) })
    : t("No mining session yet - assumed {r} limpets per tonne.", { r: fmt(P.default, 2) });
  const rows = P.ships.map(s => el("tr", { class: s.current ? "c-cyan" : "" },
    el("td", { text: s.name + (s.current ? " ◂" : "") }), el("td", { class: "num", text: fmt(s.cargo, 0) + " t" }),
    el("td", { class: "num c-amber", text: fmt(s.limpets, 0) }), el("td", { class: "num", text: fmt(s.ore, 0) + " t" }),
    el("td", { class: "num c-dim", text: fmt(s.ratio, 2) + (s.own ? "" : " *") })));
  // 21.12.2026: while a session runs, MINING STATUS's balance (this session's rate) says what to
  // leave or take - "take N more" at the plan's rate beside it gave a second number
  const cur = (data.sessions || []).some(s => s.active) ? null : P.ships.find(s => s.current);
  const mining = !cur && P.ships.some(s => s.current);
  return frame(t("LIMPET LOAD"), "", [
    el("table", { class: "mine-table" },
      el("tr", {}, ...[t("Ship"), t("Cargo"), t("Limpets"), t("Ore"), t("per t")].map(h => el("th", { text: h }))), ...rows),
    cur ? el("div", { class: "small " + (Math.abs(cur.diff) <= 2 ? "c-green" : "c-amber"),
      text: t("On board {h}", { h: cur.on_board }) + (cur.ore_aboard ? " · " + t("{t} t ore aboard", { t: cur.ore_aboard }) : "") + " · " + (Math.abs(cur.diff) <= 2 ? t("about right")
        : cur.diff > 0 ? t("take {n} more", { n: cur.diff }) : t("{n} too many - room for ore", { n: -cur.diff })) })
      : mining ? el("div", { class: "small c-dim", text: t("While you mine, the balance in MINING STATUS says how many collectors per rock use the limpets up as the hold fills.") }) : null,
    el("div", { class: "c-dim small", text: basis }),
    ...fieldLine(P),
    ...learning(P),
    ...collectorLife(P),
    helpText(t("Limpets = r × cargo, r the median of the last {w} sessions with this hull (until {m} sessions: recent sessions + {p} %): every limpet launched frees its tonne, so the hold can end full of ore. Ore = what the hold holds at the end. Rich or poor rocks change r - while you mine, the balance says how many collectors per rock use the limpets up as the hold fills. * no session with this hull - your average.",
      { w: P.window || 10, m: P.learn_sessions || 5, p: Math.round(P.reserve * 100) })),
  ], { appear: false });
}

// 5.6.0: the ship you are in plans for the field it mined in this system (the hotspot you target first)
function fieldLine(P) {
  const s = P.ships.find(x => x.current && x.field);
  if (!s) return [];
  const F = s.field;
  return [el("div", { class: "small c-cyan", text: t("{s}: planned for {f} - {n} rocks you mined there, median share {p} %, {r} limpets per tonne",
    { s: s.name, f: F.ring.replace(/^.* Sector /, ""), n: F.rocks, p: fmt(F.share, 1), r: fmt(F.ratio, 2) }) })];
}

// MO2 (5.1.0): from when the limpet count is learnt, per hull with own sessions
function learning(P) {
  return P.ships.filter(s => s.own && s.sessions).map(s => s.learnt
    ? el("div", { class: "small c-green", text: s.name + ": " + t("limpet count learnt from {n} sessions - median of the last {w}, spread ±{s} %",
        { n: s.sessions, w: s.spread_of || s.sessions, s: Math.round((s.spread || 0) * 100) }) })
    : el("div", { class: "small c-amber", text: s.name + ": " + t("limpet count still learning - {n} of {m} sessions, until then {p} % reserve",
        { n: s.sessions, m: P.learn_sessions || 5, p: Math.round(s.reserve * 100) }) }));
}

// ------------------------------------------------------------ tritium -> carrier
function tritium() {
  const tr = data.tritium;
  if (tr.tank === undefined) return null;
  const pct = Math.round(100 * tr.tank / tr.tank_max);
  return frame(t("TRITIUM → CARRIER"), pct + " %", [
    el("div", { class: "lg-row" }, el("span", { class: "c-dim", text: t("Tank") }),
      el("span", { class: "lbar " + (pct < 25 ? "warn" : "") }, el("i", { style: { width: pct + "%" } })),
      el("span", { text: fmt(tr.tank, 0) + " / " + fmt(tr.tank_max, 0) + " t" })),
    row(t("Range"), el("span", { class: "c-green", text: fmt(tr.range.ly, 0) + " ly" }),
      el("span", { class: "c-dim", text: "  " + t("{n} full jumps of 500 ly", { n: tr.range.jumps }) })),
    row(t("Per 500 ly"), fmt(tr.per_jump, 0) + " t"),
    row(t("To a full tank"), fmt(tr.to_full, 0) + " t"),
    row(t("In your ship"), fmt(tr.ship, 0) + " t",
      tr.with_ship ? el("span", { class: "c-dim", text: "  → " + t("tank filled: {ly} ly", { ly: fmt(tr.with_ship.ly, 0) }) }) : null),
    tr.mined ? row(tr.mined.active ? t("Mining now") : t("Last mining"),
      el("span", { class: "c-green", text: "+" + fmt(tr.mined.t, 0) + " t" }),
      el("span", { class: "c-dim", text: "  ≈ " + t("{j} jumps · {ly} ly", { j: fmt(tr.mined.jumps, 1), ly: fmt(tr.mined.ly, 0) }) })) : null,
    row(t("Delivered"), t("{a} t into the hold · {d} t into the tank (30 days: {a30} t · {d30} t)", {
      a: fmt(tr.to_carrier.all, 0), d: fmt(tr.deposited.all, 0), a30: fmt(tr.to_carrier["30d"], 0), d30: fmt(tr.deposited["30d"], 0) })),
    tr.hold ? row(t("In the carrier's hold"), fmt(tr.hold.t, 0) + " t",
      tr.with_hold ? el("span", { class: "c-green", text: "  → " + t("with it: {ly} ly · {n} jumps", { ly: fmt(tr.with_hold.ly, 0), n: tr.with_hold.jumps }) }) : null,
      el("span", { class: "c-dim small", text: "  " + t("Frontier data, {a}", { a: age(tr.hold.age_s) }) }))
      : el("div", { class: "c-dim small", text: t("Tritium in the carrier's hold comes with EDMC's Frontier data (Companion API) - none yet.") }),
  ], { appear: false });
}

// ------------------------------------------------------------ ships
function ships() {
  if (!data.ships.length) return null;
  const dots = (n) => "●".repeat(n) + "○".repeat(5 - n);
  return frame(t("MINING SHIPS"), String(data.ships.length), data.ships.map(s => el("div", { class: "cg" },
    el("span", { text: (s.name || s.type) + (s.ident ? " · " + s.ident : "") + (s.current ? " ◂" : "") }),
    el("span", { class: "num", text: dots(s.rating) + "  " + fmt(s.cargo, 0) + " t · " + (s.location || "?") }))), { appear: false });
}

// ------------------------------------------------------------ hotspots
function hotspots() {
  const all = data.hotspots;
  const kinds = [...new Map(all.map(h => [h.key, h.material])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  const sel = el("select", { class: "lay-pick", onchange: (e) => { material = e.target.value; localStorage.setItem("fis.mine.material", material); render(); } },
    el("option", { value: "", text: t("all") }), ...kinds.map(([k, n]) => el("option", { value: k, text: n })));
  sel.value = kinds.some(([k]) => k === material) ? material : "";
  const list = all.filter(h => !sel.value || h.key === sel.value).slice(0, 14);
  return frame(t("RING HOTSPOTS"), data.from ? t("from {s}", { s: data.from }) : "", [
    el("div", { class: "gal-row" }, el("span", { class: "c-dim", text: t("Material") }), sel),
    list.length ? el("div", { class: "mine-list" }, ...list.map(h => el("div", { class: "cg mine-hs", title: h.system, onclick: () => detail(h.id) },
      el("span", { text: h.ring + (h.count > 1 ? "  ×" + h.count : "") + (sel.value ? "" : " · " + h.material) }),
      oddsSpan(h.odds),
      el("span", { class: "num", text: h.ly === null ? "?" : h.ly < 0.1 ? t("here") : fmt(h.ly, 1) + " ly" }))))
      : el("div", { class: "c-dim", text: t("No hotspots known for this material - scan rings with the DSS.") }),
    el("div", { class: "c-dim small", text: t("Rings you mapped (plugin database). A click opens the system.") }),
    oddsNote(),
  ], { appear: false });
}

// MP4: the chance of a good field before mining, learnt from your rated fields
const ODDS_CLS = { good: "c-green", open: "", poor: "c-amber" };
function oddsTitle(o) {
  return t("chance of a good field (not poor) from {n} rated fields, {m} of this material - known: {k}",
    { n: o.n, m: o.n_mat, k: o.known.map(k => t(ODDS_FEAT[k])).join(", ") });
}
const ODDS_FEAT = { cls: N_("ring class"), reserve: N_("reserve"), spot: N_("hotspot"), overlap: N_("overlapping hotspots"), mat: N_("material") };
function oddsSpan(o) {
  if (!o || o.p === null || o.p === undefined) return el("span", { class: "num c-dim", text: "" });
  return el("span", { class: "num " + (o.thin ? "c-dim" : ODDS_CLS[o.verdict] || ""), title: oddsTitle(o),
    text: fmt(100 * o.p, 0) + " %" });
}

function oddsNote() {
  const F = data.field_odds;
  if (!F) return null;
  return el("div", { class: "c-dim small", text: F.fields < F.min
    ? t("Chance of a good field: learning - {n} of {m} rated fields (MINING › HISTORY › FIELDS).", { n: F.fields, m: F.min })
    : t("% = chance of a good field before mining, learnt from your {n} rated fields (all commanders, {g} good or fair); it learns from every field you mine. Dim: fewer than {t} fields or the material not mined yet.",
      { n: F.fields, g: F.good, t: F.thin }) });
}

// L3: the nearby hotspots by what YOU refined there per hour
const RANK_LEVEL = { ring: N_("your runs in this ring"), class: N_("your runs in rings of its class"), all: N_("your runs in any ring") };
function hotspotRank() {
  const list = data.hotspot_rank || [];
  if (!list.length) return null;
  return frame(t("BEST HOTSPOTS FOR YOU"), t("expected t/h"), [
    el("div", { class: "mine-list" }, ...list.map(h => el("div", { class: "cg mine-hs", title: h.system + " · " + t(RANK_LEVEL[h.rate.level] || ""), onclick: () => detail(h.id) },
      el("span", { text: h.ring + " · " + h.material }),
      el("span", { class: "num" + (h.rate.thin ? " c-dim" : " c-green"), text: fmt(h.rate.t_h, 1) + " t/h"
        + (h.rate.runs > 1 ? " (" + fmt(h.rate.lo, 0) + "–" + fmt(h.rate.hi, 0) + ")" : "") }),
      oddsSpan(h.odds),
      el("span", { class: "num", text: h.ly === null ? "?" : h.ly < 0.1 ? t("here") : fmt(h.ly, 1) + " ly" })))),
    helpText(t("From your own mining runs (all commanders): the main refined material per hour - in that ring, else rings of its class, else any ring. Dim: fewer than 3 runs.")),
  ], { appear: false });
}

// ------------------------------------------------------------ goods and income
function goods() {
  const inc = data.income;
  const rows = data.goods.map(g => el("tr", {},
    el("td", { text: g.name }), el("td", { class: "num", text: fmt(g.refined, 0) }), el("td", { class: "num", text: fmt(g.refined_30d, 0) }),
    el("td", { class: "num", text: fmt(g.sold, 0) }), el("td", { class: "num", text: cr(g.revenue) }),
    el("td", { class: "num", text: g.avg_price ? fmt(g.avg_price, 0) : "–" })));
  const table = el("table", { class: "mine-table" },
    el("tr", {}, ...[t("Good"), t("mined t"), t("30 days"), t("sold t"), t("earned"), t("Cr/t")].map(h => el("th", { text: h }))), ...rows);
  return frame(t("GOODS & INCOME"), "", [
    table,
    el("div", { class: "small " + (inc.covers_pct >= 100 ? "c-green" : "c-amber"), text: t("Sold in 30 days: {r} ≈ {w} per week", { r: cr(inc.revenue_30d), w: cr(inc.per_week) })
      + (inc.upkeep_per_week ? " · " + t("{p} % of the carrier's upkeep ({u} per week)", { p: inc.covers_pct, u: cr(inc.upkeep_per_week) }) : "") }),
    el("div", { class: "c-dim small", text: t("Sales to your own carrier are not income - they fill its hold.") }),
  ], { appear: false });
}

// ------------------------------------------------------------ sessions
// MP2 (5.1.0): the mining methods compared, from your own sessions
const METHOD = { laser: N_("Laser"), core: N_("Core"), ground: N_("Ground (SRV)") };
const TOOL = { laser: N_("mining laser"), abrasion: N_("abrasion blaster"), seismic: N_("seismic charges"),
  subsurface: N_("sub-surface missiles") };
function methods() {
  const M = data.methods || [];
  if (!M.length) return null;
  const best = Math.max(...M.map(m => m.cr_per_hour || 0));
  const rows = M.map(m => el("tr", { class: best && m.cr_per_hour === best && M.length > 1 ? "c-green" : "" },
    el("td", { title: m.tools.length ? t("tools aboard: {t}", { t: m.tools.map(x => t(TOOL[x])).join(", ") }) : "", text: t(METHOD[m.method]) }),
    el("td", { class: "num", text: fmt(m.sessions, 0) }), el("td", { class: "num", text: fmt(m.hours, 1) }),
    el("td", { class: "num", text: m.per_hour !== null ? fmt(m.per_hour, 0) : "–" }),
    el("td", { class: "num", text: m.per_rock !== null ? fmt(m.per_rock, 1) : "–" }),
    el("td", { class: "num", text: m.limpets_per_t !== null ? fmt(m.limpets_per_t, 2) : "–" }),
    el("td", { class: "num", text: m.cr_per_hour ? cr(m.cr_per_hour) : "–" }),
    el("td", { class: "small c-dim", text: m.top.map(g => g.name).join(", ") })));
  return frame(t("METHODS"), t("{n} sessions", { n: M.reduce((s, m) => s + m.sessions, 0) }), [
    el("table", { class: "mine-table" },
      el("tr", {}, ...[t("Method"), t("Sessions"), "h", "t/h", t("t/rock"), t("limpets/t"), t("Cr/h"), t("mostly")].map(h => el("th", { text: h }))), ...rows),
    helpText(t("From your own sessions: Core = a core was cracked in the session (it mines with lasers too), Ground = from the SRV, Laser = the rest. Cr/h at your own average sale price, only where it is known for most of the tonnes. The journal does not say which tool brought which tonne - the tools aboard show on hover.")),
  ], { appear: false });
}

// MP3 (5.1.0, user 24.11.): the fields rated - purity, prospectors per good rock, by-catch
const RATING = { good: [N_("good field"), "c-green"], fair: [N_("fair field"), "c-dim"], poor: [N_("poor field"), "c-amber"] };
let showAllFields = false;
function fields() {
  const F = data.fields || [];
  if (!F.length) return null;
  const list = showAllFields ? F : F.slice(0, 6);
  const short = (ring) => ring.replace(/^.* Sector /, "").replace(/ Ring$/, "");
  const rows = list.map(f => el("tr", {},
    el("td", { title: f.ring }, el("div", { text: f.mat_name }), el("div", { class: "c-dim small", text: short(f.ring) })),
    el("td", { class: "num", text: fmt(f.sessions, 0) }),
    el("td", { class: "num", title: t("{n} of {m} rocks held it, {s} % on average", { n: Math.round(f.rocks * (f.purity || 0) / 100), m: f.rocks, s: fmt(f.mean_share, 1) }),
      text: f.purity !== null ? f.purity + " %" : "–" }),
    el("td", { class: "num", title: f.good_pct ? t("good rock: at least {p} % (your typical rock of it); your average {a} prospectors", { p: fmt(f.good_pct, 1), a: fmt(f.avg_per_good, 1) }) : "",
      text: f.per_good !== null ? fmt(f.per_good, 1) : "–" }),
    el("td", { class: "num", title: f.bycatch.map(b => b.name + " " + b.t + " t").join(", "), text: f.bycatch_pct + " %" }),
    el("td", { class: (RATING[f.rating] || ["", "c-dim"])[1], text: f.rating ? t(RATING[f.rating][0]) : "–" })));
  return frame(t("FIELDS"), t("{n} rated", { n: F.length }), [
    el("table", { class: "mine-table" }, el("tr", {}, ...[t("Field"), t("Sessions"), t("purity"), t("prosp./good"), t("by-catch"), ""].map(h => el("th", { text: h }))), ...rows),
    F.length > 6 ? el("button", { class: "linkish small", text: showAllFields ? t("fewer") : t("show {n} more", { n: F.length - 6 }),
      onclick: () => { showAllFields = !showAllFields; render(); } }) : null,
    helpText(t("Per ring and the material you mostly refined there: purity = rocks that held it; prosp./good = prospectors per rock with at least your typical share of it; by-catch = the other tonnes. Rated against your own average for that material.")),
  ], { appear: false });
}

function history() {
  if (!data.sessions.length) return null;
  return frame(t("SESSIONS"), String(data.sessions.length), el("table", { class: "mine-table" },
    el("tr", {}, ...[t("Date"), "min", t("Good"), "t", "t/h"].map(h => el("th", { text: h }))),
    ...data.sessions.map(s => el("tr", { class: s.active ? "c-cyan" : "" },
      el("td", { text: stamp(s.start) }), el("td", { class: "num", text: fmt(s.minutes, 0) }),
      el("td", { text: (s.main_name || "–") + (s.kind === "ground" ? " · " + (s.vehicle || "SRV") : "") }), el("td", { class: "num", text: fmt(s.total, 0) }),
      el("td", { class: "num", text: fmt(s.per_hour, 0) })))), { appear: false });
}
