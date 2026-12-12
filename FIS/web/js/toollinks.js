// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// Z5 (5.3): link instead of rebuild - a quiet "works well with" line at the
// foot of a view, pointing at community tools that do that job well.
// Fixed addresses only: never a parameter, never your name or position. A
// link loads nothing until it is clicked (no prefetch, no favicon) and opens
// in a new tab without referrer or opener (tests/test_toollinks.py).

import { el } from "./ui.js";
import { t } from "./i18n.js";

export const TOOLS = {
  spansh: ["Spansh", "https://spansh.co.uk/"],
  ardent: ["Ardent Insight", "https://ardent-insight.com/"],
  edomh: ["ED Odyssey Materials Helper", "https://github.com/jixxed/ed-odyssey-materials-helper"],
  bgstally: ["BGS-Tally", "https://github.com/aussig/BGS-Tally"],
  gravitas: ["GRAVITAS", "https://gravitasmap.com/"],
  orrery: ["ORRERY", "https://github.com/TerjeRu/orrery"],
};

export const PLACES = {
  trade: ["spansh", "ardent"],
  materials: ["edomh"],
  colony: ["bgstally"],
  system: ["gravitas", "orrery"],
};

export function toolLinks(place) {
  const keys = PLACES[place] || [];
  const links = [];
  keys.forEach((k, i) => {
    const [name, href] = TOOLS[k];
    if (i) links.push(" · ");
    links.push(el("a", { href, target: "_blank", rel: "noopener noreferrer", text: name }));
  });
  return el("div", { class: "tool-links c-dim small" }, t("Works well with:") + " ", ...links);
}
