// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// 5.6 PLANET 3D: what PLANET decides before the globe (planet3d.js, with
// Three.js) is loaded - which view Auto shows, the layers, the names of marks.

import { t, N_ } from "../i18n.js";

/**
 * 5.6 (user 18.12.): which view "Auto" shows. 2D on the ground, in the SRV
 * or on foot and below 5 km; 3D without a position and above 8 km; between,
 * the view stays as it was, so it does not flicker.
 */
export function autoMode(d, prev) {
  const g = d && d.globe;
  if (!g) return "2d";
  const me = g.me;
  if (!d.here || !me) return "3d";
  if ((d.me && d.me.mode && d.me.mode !== "ship") || me.down) return "2d";
  if (me.alt_m === null || me.alt_m === undefined) return prev || "3d";
  if (me.alt_m < g.auto.to_2d_below_m) return "2d";
  if (me.alt_m > g.auto.to_3d_above_m) return "3d";
  return prev || "3d";
}

// the layers, as in GALAXY: a mark's kind -> its layer
export const LAYERS = [["places", N_("Settlements & pads")], ["landings", N_("Landings")], ["bio", N_("Biology")],
  ["codex", N_("Codex")], ["mining", N_("Mining & data")], ["vehicles", N_("Ship & SRV")], ["shots", N_("Screenshots")]];

/** A data point and the like: what the game's material category means on the ground. */
export function markName(m) {
  if (m.kind === "material" && m.detail === "Encoded") return t("Data point");
  return null;
}

// a settlement a mission sends you to: open, or how it ended
const MISSION_WORD = { open: N_("MISSION"), ended: N_("mission ended") };
export function missionText(state) {
  return state ? t(state === "open" ? MISSION_WORD.open : MISSION_WORD.ended) : "";
}
