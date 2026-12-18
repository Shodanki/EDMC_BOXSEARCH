// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// CG (5.3, Z1, user 06.12.): community goals in their own tab. A goal can be
// trade, combat, data, exploration or anything new - the journal does not say
// which kind, so every goal is shown the same way (cgcard.js) and nothing is
// guessed. Read from the journal only; nothing is sent anywhere.

import { archivePending, archiveRetry, el, frame, journalsWait, withPopout } from "../ui.js";
import { t } from "../i18n.js";
import { fetchGoals, cgFrame, cgNote } from "./cgcard.js";

let root = null, data = null, busy = false;

export function mount(r) { root = r; root.classList.add("stat-view"); }

export async function update(ctx, reason) {
  if (!root || busy) return;
  if (reason !== "show" && reason !== "data" && data) return;
  busy = true;
  data = await fetchGoals();
  busy = false;
  render();
}

function empty() {
  return frame(t("COMMUNITY GOALS"), "", [
    el("div", { class: "empty", text: t("No community goal yet.") }),
    cgNote(data),
    el("div", { class: "c-dim small", text: t("Trade, combat, data and every other kind look the same here - the journal does not say which kind a goal is.") }),
  ], { appear: false });
}

function render() {
  if (!root) return;
  if (archivePending(data)) {       // F2: the journals are still read
    root.replaceChildren(journalsWait(t("COMMUNITY GOALS")));
    archiveRetry("cg", () => { if (root && root.isConnected) update(null, "data"); });
    return;
  }
  root.replaceChildren(el("div", { class: "stat-wrap solo" }, el("div", { class: "stat-grid scroll cg-grid" },
    withPopout(cgFrame(data) || empty(), "cg"))));
}
