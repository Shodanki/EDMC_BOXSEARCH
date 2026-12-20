// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// Small DOM and formatting helpers shared by all views.

import { t, locale, lang } from "./i18n.js";

// ------------------------------------------------------------ colour tokens
// T1: the interface colours live as CSS variables in fis.css (:root); canvas
// drawing reads the same tokens here, so a theme changes both. The values
// below are only the fallback while the stylesheet is not there. Stars and
// planet classes keep their physical colours (scene.js) - no theme repaints
// a G star. A theme switch reloads the page (themeChanged() for tests).
const TOKENS = { cyan: "#3EF2E0", green: "#7CFF6B", amber: "#FFB23E", red: "#FF4D4D",
  violet: "#B57CFF", dim: "#6E8F8B", text: "#CFEFEB", faint: "#2A3D3B", blue: "#4FA3FF",
  gold: "#FFD23E", white: "#FFFFFF", panel: "#050C0D", bg: "#05080A", ink: "#071214" };
let tokenCache = null;
function readTokens() {
  const out = Object.assign({}, TOKENS);
  try {
    const cs = getComputedStyle(document.documentElement);
    for (const k of Object.keys(TOKENS)) {
      const v = cs.getPropertyValue("--" + k).trim();
      if (/^#[0-9a-f]{6}$/i.test(v)) out[k] = v;
    }
  } catch (e) { /* no document (tests): the fallback values */ }
  return out;
}
/** C.cyan, C.amber ... - the theme's colour for canvas drawing. */
export const C = new Proxy({}, { get(_t, k) { if (!tokenCache) tokenCache = readTokens(); return tokenCache[k]; } });
/** alpha("cyan", .25) -> "rgba(62,242,224,0.25)" in the theme's colour. */
export function alpha(token, a) {
  const h = C[token] || token;
  const n = parseInt(String(h).slice(1), 16);
  return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")";
}
export function themeChanged() { tokenCache = null; }

// 5.5 G3: a long explanation folds behind "?" - the readings stay in view, the help is one click
// away; once opened it stays open across re-renders until closed again (per text, this page load)
const HELP_OPEN = new Set();
export function helpText(text, ...more) {
  return el("details", { class: "help-d", open: HELP_OPEN.has(text) ? true : null,
    ontoggle: (e) => { if (e.target.open) HELP_OPEN.add(text); else HELP_OPEN.delete(text); } },
  el("summary", { title: t("explanation"), "aria-label": t("explanation"), text: "?" }),
  el("div", { class: "c-dim small" }, text, ...(more.length ? [" ", ...more] : [])));
}

// 5.6.0 (G5): the step-by-step guide of the sphere search (docs/ in the repository), in the
// FIS language, opened in the commander's browser - the FIS fetches nothing. Section anchors
// per language: tests/guide_help.py checks that each one is a heading of its guide.
export const GUIDE_URL = "https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/docs/";
export const GUIDE_ANCHORS = {
  sphere: ["3-start-pause-and-stop-a-sphere", "3-eine-sphere-starten-pausieren-beenden"],
  probe: ["6-probing-in-the-galaxy-map", "6-prüfen-in-der-galaxiekarte-probe"],
  tasks: ["8-in-the-system-the-task-flow", "8-im-system-der-task-flow"],
  nexthop: ["9-when-the-galaxy-map-plots-nothing-next-hop-and-wayfinder",
    "9-wenn-die-galaxiekarte-nichts-plottet-next-hop-und-wayfinder"],
};
export function guideLink(part) {
  const de = lang() === "de";
  const a = (GUIDE_ANCHORS[part] || [])[de ? 1 : 0];
  return el("a", { class: "guide-link", href: GUIDE_URL + (de ? "GUIDE.de.md" : "GUIDE.md") + (a ? "#" + a : ""),
    target: "_blank", rel: "noopener noreferrer", text: t("Step-by-step guide") + " ↗" });
}

export function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k === "html") n.innerHTML = v;      // only for trusted static markup
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") Object.assign(n.style, v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    n.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return n;
}

/**
 * Copy text to the clipboard. The Clipboard API exists only in a secure
 * context - on the game PC (localhost) - so a tablet over plain http in the
 * home network falls back to a selected text field and the old copy
 * command; if even that is refused, the text stays selected in the field
 * for a long press. Returns true when the text was copied.
 */
export async function copyText(text, btn) {
  const mark = (s) => { if (!btn) return; const old = btn.dataset.label || btn.textContent;
    btn.dataset.label = old; btn.textContent = s; setTimeout(() => { btn.textContent = old; }, 1400); };
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      mark("✓"); return true;
    }
  } catch (e) { /* fall back below */ }
  const ta = el("textarea", { readonly: true, class: "copy-buf",
    style: { position: "fixed", left: "0", bottom: "0", width: "1px", height: "1px", opacity: "0" } });
  ta.value = text;
  document.body.append(ta);
  ta.focus(); ta.select(); ta.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  if (ok) { ta.remove(); mark("✓"); return true; }
  // last resort: show the text, selected, to copy by hand
  Object.assign(ta.style, { width: "min(90vw, 420px)", height: "2.4em", opacity: "1", left: "50%",
    bottom: "12px", transform: "translateX(-50%)", zIndex: "9999" });
  ta.focus(); ta.select();
  const gone = () => ta.remove();
  ta.addEventListener("blur", gone, { once: true });
  setTimeout(gone, 30000);
  mark("…");
  return false;
}

// 19.12.2026: where a block's values come from - sources.js registers the maker of the chip in a
// frame's title bar here (ui.js stays free of other imports: the node tests load it alone)
let srcMaker = null;
export function setSrcMaker(fn) { srcMaker = fn; }

/** A chamfered frame: <div.frame><div.frame-in>title + body</div></div>; opts.src: a sources.js key */
export function frame(title, tag, body, opts = {}) {
  const cls = ["frame", opts.kind || "", opts.appear === false ? "" : "appear", opts.cls || ""].join(" ");
  const inner = el("div", { class: "frame-in" });
  const [chip, note] = opts.src && srcMaker ? srcMaker(opts.src) : [null, null];
  if (title) inner.append(el("div", { class: "frame-title" },
    el("h2", { text: title }), chip, tag ? el("span", { class: "tag", text: tag }) : null));
  if (title && note) inner.append(note);
  if (body) inner.append(...[body].flat().filter((x) => x !== null && x !== undefined && x !== false));
  return el("div", { class: cls, style: opts.style }, inner);
}

// F2 (5.4): while the FIS still reads the journals (start-up), the pages
// built from them alone answer {"pending": true, "reason": "archive"}; the
// hub's scan event with source "archive" (app.js) loads them again.
/** True for the answer of an archive page while the journals are still read. */
export function archivePending(d) { return !!(d && d.pending === true && d.reason === "archive"); }

/** The frame an archive page shows instead, until the journals are read. */
export function journalsWait(title) {
  return frame(title, "", el("div", { class: "empty" }, t("Reading your journals …"), el("br"),
    el("span", { class: "c-dim", text: t("This page fills in by itself once they are read.") })), { appear: false });
}

const archiveRetries = new Map();
/** Ask once more after `ms` (once per key at a time) - in case the archive
 *  event came while the pending answer was still on its way. */
export function archiveRetry(key, fn, ms = 4000) {
  if (archiveRetries.has(key)) return;
  archiveRetries.set(key, setTimeout(() => { archiveRetries.delete(key); fn(); }, ms));
}

// F7 (5.4): STATISTICS answers its last numbers at once while the FIS builds
// the new ones ({"stale": true}; at start-up the saved ones, {"saved": true}
// too) and publishes a scan event with source "statistics" when done.
// F7 review: a rebuild that failed at this state is not tried again by the
// server ({"rebuild_failed": true}) - the page says so and asks again every
// 30 s: a new journal state is tried again.
/** The small "updating" mark of a stale answer, or null for a current one. */
export function staleMark(d) {
  if (!d || d.stale !== true) return null;
  const text = d.rebuild_failed === true ? t("could not update – older numbers")
    : d.saved === true ? t("saved numbers – updating …") : t("updating …");
  return el("span", { class: "c-amber small stale-mark", text });
}

/** True while a stale answer waits for its rebuild (the page asks again). */
export function staleWaits(d) { return !!(d && d.stale === true && d.rebuild_failed !== true); }

const FAILED_RETRY_MS = 30000;
/** How long until a stale page asks again: 4 s while it waits for the rebuild, 30 s after a
 *  failed rebuild (a new journal state is tried again), 0 for a current answer. */
export function staleRetryMs(d) {
  if (staleWaits(d)) return 4000;
  return d && d.stale === true && d.rebuild_failed === true ? FAILED_RETRY_MS : 0;
}

// F9 (5.4): the live pages answer at once while the journals are read - their
// journal parts are null and the answer says {"archive": "loading"}; those
// boxes show journalsLine() instead of "none" or 0 until the archive event.
/** True for a live page's answer while the journals are still read. */
export function archiveLoading(d) { return !!(d && d.archive === "loading"); }

/** The line a box shows while its part waits for the journals. */
export function journalsLine(prefix = "") {
  return el("div", { class: "c-dim small", text: prefix + t("Reading your journals …") });
}

export function kv(pairs) {
  const box = el("div", { class: "kv" });
  for (const [k, v] of pairs) {
    if (v === null || v === undefined || v === "") continue;
    box.append(el("div", { class: "k", text: k }), el("div", { class: "v" }, v));
  }
  return box;
}

export function num(v, digits = 0, unit = "") {
  if (v === null || v === undefined || Number.isNaN(v)) return el("span", { class: "c-dim", text: "–" });
  const s = fmt(v, digits);
  return el("span", {}, el("span", { class: "num", "data-count": v, "data-digits": digits, text: s }),
            unit ? el("span", { class: "unit", text: unit }) : null);
}

/** Number in the display language (1,234.5 / 1.234,5). */
export function fmt(v, digits = 0) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return Number(v).toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** A "⧉" button in a frame's title bar: the view alone in its own window
 *  (second screen; on a tablet just open the same address). Not shown when
 *  the page already is such a window. */
export function withPopout(fr, view) {
  if (new URLSearchParams(location.search).get("solo")) return fr;
  const title = fr.querySelector(".frame-title");
  if (title) title.append(el("button", { class: "popout", text: "⧉",
    title: t("open in its own window (second screen, tablet)"),
    onclick: () => window.open(location.pathname + "?solo=" + view, "fis-" + view, "popup,width=1280,height=860") }));
  return fr;
}

export function chip(text, cls) { return el("span", { class: "chip " + (cls || ""), text }); }

// 5.0 TH: a share drawn the way the theme likes it. The standard look is the
// plain bar; the share also sits on the element (--p and data-p, 0-100), so a
// theme can draw segments, dots or a ring from CSS alone. The number itself is
// always written beside it by the caller - a meter never replaces the figure.
export function meterPct(value, max = 100) {
  const v = Number(value), m = Number(max);
  if (!Number.isFinite(v) || !Number.isFinite(m) || m <= 0) return 0;
  return Math.max(0, Math.min(100, 100 * v / m));
}

export function meter(value, max = 100, cls = "") {
  const p = meterPct(value, max), r = String(Math.round(p));
  return el("span", { class: "lbar meter" + (cls ? " " + cls : ""), style: "--p: " + p.toFixed(1),
    "data-p": r, role: "meter", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": r },
  el("i", { style: "width: " + p.toFixed(1) + "%" }));
}

// 5.0 (user 18.11.2026): an alarm may blink, but only when it starts - it is there to
// draw the eye to an acute problem, not to flash for as long as the problem lasts.
// blinkFor() remembers when `key` came on and returns the style that lets a finite CSS
// blink run on from that moment, so a redraw does not start it again; "" once it is
// over or while the key is off (the next onset blinks anew).
const blinkStart = new Map();
export function blinkFor(key, on, seconds = 8, now = Date.now()) {
  if (!on) { blinkStart.delete(key); return ""; }
  if (!blinkStart.has(key)) blinkStart.set(key, now);
  const gone = now - blinkStart.get(key);
  return gone < seconds * 1000 ? "animation-delay: -" + gone + "ms" : "";
}

export function hbar(label, value, max, valText, cls = "") {
  const pct = max > 0 ? Math.max(0, Math.min(100, 100 * value / max)) : 0;
  return el("div", { class: "hbar " + cls },
    el("span", { class: "c-dim", text: label }),
    el("div", { class: "track", style: "--p: " + pct.toFixed(1) }, el("i", { style: { width: pct.toFixed(1) + "%" } })),
    el("span", { class: "val", text: valText ?? fmt(value, 1) }));
}

export function tile(k, v, unit) {
  return el("div", { class: "tile" }, el("div", { class: "k", text: k }),
    el("div", { class: "v" }, v, unit ? el("small", { text: " " + unit }) : null));
}

/** Count numbers up from zero when a view appears (toggle: body.motion). */
export function countUp(root) {
  if (!document.body.classList.contains("motion")) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const nodes = root.querySelectorAll(".num[data-count]");
  const t0 = performance.now(), dur = 550;
  const items = [...nodes].map(n => ({ n, to: Number(n.dataset.count), d: Number(n.dataset.digits || 0) }))
    .filter(x => Number.isFinite(x.to) && Math.abs(x.to) > 0);
  if (!items.length) return;
  const step = (tm) => {
    const k = Math.min(1, (tm - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    for (const x of items) x.n.textContent = fmt(x.to * e, x.d);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

export function ago(ts) {
  if (!ts) return "";
  return minutesAgo(Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)));
}

export function minutesAgo(m) {
  if (m < 1) return t("just now");
  if (m < 90) return t("{n} min ago", { n: m });
  return t("{n} h ago", { n: Math.round(m / 60) });
}

/** "LAST FIX · A 1 d · 3 min ago" from the server's fix record. */
export function fixLabel(fix) {
  if (!fix) return "";
  let s = "LAST FIX · " + (fix.short || "?");
  if (fix.age_min !== null && fix.age_min !== undefined) s += " · " + minutesAgo(Math.floor(fix.age_min));
  return s;
}

/** Planet classes: the journal's English names, short German ones in DE. */
const CLASS_DE = {
  "Earthlike body": "Erdähnlich", "Water world": "Wasserwelt", "Ammonia world": "Ammoniakwelt",
  "High metal content body": "Metallreich (hoch)", "Metal rich body": "Metallreich",
  "Rocky body": "Gestein", "Rocky ice body": "Gestein/Eis", "Icy body": "Eis",
  "Water giant": "Wasserriese", "Gas giant with water based life": "Gasriese (Wasserleben)",
  "Gas giant with ammonia based life": "Gasriese (Ammoniakleben)", "Helium rich gas giant": "Gasriese (heliumreich)",
  "Helium gas giant": "Heliumriese",
};
export function classDe(c) {
  if (!c) return "–";
  if (lang() !== "de") return c;
  if (CLASS_DE[c]) return CLASS_DE[c];
  const m = /^Sudarsky class (\w+) gas giant$/.exec(c);
  return m ? "Gasriese Kl. " + m[1] : c;
}

// SC1 (5.1.0, StellarCartography idea): how old a piece of data is
export function ageText(tr, ts) {
  const ms = typeof ts === "number" ? ts * 1000 : Date.parse(String(ts || "").replace(" ", "T") + (/Z|[+-]\d\d:?\d\d$/.test(String(ts)) ? "" : "Z"));
  if (!ms || isNaN(ms)) return "";
  const min = Math.max(0, (Date.now() - ms) / 60000);
  return min < 60 ? tr("{n} min ago", { n: Math.round(min) }) : min < 2880 ? tr("{n} h ago", { n: Math.round(min / 60) })
    : tr("{n} days ago", { n: Math.round(min / 1440) });
}
