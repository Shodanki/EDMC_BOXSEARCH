// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// COMMUNITY GOALS (5.3, Z1) – one card per goal you joined, from the
// journal's CommunityGoal event (fis/cgoals.py): title, system and station,
// expiry, your contribution, tier reached of the top tier, percentile band
// and top rank. Active goals first; ended ones of the last 30 days after
// them. Shown in its own tab CG (cg.js); nothing is sent anywhere.

import { getJSON } from "../api.js";
import { el, frame, fmt, kv, meter, chip, copyText } from "../ui.js";
import { t, N_ } from "../i18n.js";

export async function fetchGoals() {
  try { return await getJSON("/api/cgoals"); } catch (e) { return null; }
}

const day = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "?";

function leftText(s) {
  if (s === null || s === undefined) return t("expiry not known yet");
  if (s <= 0) return t("ended");
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  // no-break spaces: "3 d 23 h left" stays on one line on a phone
  return (d ? t("{d} d {h} h left", { d, h }) : t("{h} h left", { h: Math.max(1, h) })).replace(/ /g, "\u00a0");
}

const STATE = {
  active: ["c-green", N_("ACTIVE")],
  complete: ["c-cyan", N_("COMPLETE")],
  expired: ["c-amber", N_("EXPIRED")],
  left: ["c-dim", N_("LEFT")],
};

function tierLine(g) {
  if (g.tier === null && g.top_tier === null) return null;
  const txt = g.top_tier ? t("tier {a} of {b}", { a: g.tier ?? 0, b: g.top_tier }) : (g.tier_name || "–");
  return el("span", {}, g.top_tier ? meter(g.tier || 0, g.top_tier, "cg-meter") : null, " ", txt);
}

function rankLine(g) {
  if (g.percentile === null && g.top_rank_size === null) return null;
  const band = g.percentile !== null ? t("top {p} %", { p: g.percentile }) : "";
  const top = g.top_rank_size ? (g.in_top_rank ? t("in the top {n}", { n: g.top_rank_size })
    : t("not in the top {n}", { n: g.top_rank_size })) : "";
  return [band, top].filter(Boolean).join(" · ");
}

function goalCard(g) {
  const [cls, label] = STATE[g.state] || STATE.active;
  const where = el("div", { class: "small" },
    el("span", { text: g.system || "?" }), g.station ? el("span", { class: "c-dim", text: " · " + g.station }) : null,
    g.system ? el("button", { class: "sh-copy", text: "⧉", title: t("copy system name"),
      onclick: (e) => copyText(g.system, e.currentTarget) }) : null);
  return el("div", { class: "cg-goal" + (g.state === "active" ? "" : " c-dim") },
    el("div", { class: "cg-head" }, el("b", { text: g.title || t("community goal") }), " ", chip(t(label), cls)),
    where,
    kv([
      [t("expires"), g.expiry ? day(g.expiry) + " · " + leftText(g.state === "active" ? g.left_s : 0) : leftText(null)],
      [t("your contribution"), g.contribution !== null ? fmt(g.contribution, 0) : null],
      [t("contributors"), g.contributors !== null ? fmt(g.contributors, 0) : null],
      [t("progress"), tierLine(g)],
      [t("your rank"), rankLine(g)],
      [t("reward collected"), g.reward ? fmt(g.reward, 0) + " Cr" : null],
      [t("as of"), g.seen ? day(g.seen) : null],
    ]));
}

/** Where the goals come from (user 11.12.): only the journal, and only goals
 *  you signed up for - a running goal you have not joined is not in it. */
export function cgNote(data) {
  return el("div", { class: "cg-note small" },
    el("div", { text: t("Only from your journal: a goal appears here once you have signed up for it at a station.") }),
    el("div", { text: t("Goals you have not joined are not in the journal, so a running goal only shows here after you join it.") }),
    el("div", { text: t("The game then updates it when you log in or open its panel at a station; \"as of\" says when. Ended goals stay {d} days.", { d: (data && data.keep_days) || 30 }) }));
}

/** The COMMUNITY GOALS frame for the CG tab, or null while nothing was joined. */
export function cgFrame(data) {
  const goals = (data && data.goals) || [];
  if (!goals.length) return null;
  const tag = t("{a} active · {e} ended", { a: data.active || 0, e: data.ended || 0 });
  return frame(t("COMMUNITY GOALS"), tag, [...goals.map(goalCard), cgNote(data)], { appear: false });
}
