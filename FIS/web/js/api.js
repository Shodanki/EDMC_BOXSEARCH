// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// JSON API and Server-Sent Events. The LAN token (if any) travels as a
// cookie set when the page was opened with ?token=..., so nothing here
// needs to know it; it is still forwarded as a header when present in the URL.

import { t } from "./i18n.js";

const token = new URLSearchParams(location.search).get("token");

export async function getJSON(path) {
  const headers = token ? { "X-FIS-Token": token } : {};
  const r = await fetch(path, { headers, cache: "no-store" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(path + " → HTTP " + r.status);
  return r.json();
}

/** A same-site URL for <img> and links, with the LAN token when the page has one. */
export function withToken(path) {
  return token ? path + (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(token) : path;
}

/** POST to the settings endpoint: the custom header keeps other sites out. */
export async function postJSON(path, body) {
  const headers = { "Content-Type": "application/json", "X-FIS-Settings": "1" };
  if (token) headers["X-FIS-Token"] = token;
  const r = await fetch(path, { method: "POST", headers, body: JSON.stringify(body), cache: "no-store" });
  if (r.status === 409) {
    let d = null;
    try { d = await r.clone().json(); } catch (e) { /* no body */ }
    if (journalsBusy(d)) throw journalsError();
  }
  if (!r.ok) {
    const e = new Error("HTTP " + r.status);       // the message stays; the parsed error body rides along
    try { e.data = await r.json(); } catch (x) { e.data = null; }
    throw e;
  }
  return r.json();
}

// F9 review (5.4): while the FIS still reads the journals the commander is not
// known - a write kept per commander answers 409 {"pending": true, "reason":
// "archive"} and writes nothing; the page says so and keeps what was typed
/** True for that answer's body. */
export function journalsBusy(d) { return !!(d && d.pending === true && d.reason === "archive"); }

/** The Error for it: its message is "Reading your journals …" (EN/DE), e.archive is true. */
export function journalsError() {
  const e = new Error(t("Reading your journals …"));
  e.archive = true;
  return e;
}

/** The text for a failed write: "Reading your journals …" alone, else the caller's message with {e}. */
export function failText(e, msg) {
  return e && e.archive ? e.message : t(msg, { e: (e && e.message) || e });
}

/**
 * Befund 6 (5.2.0): an online lookup runs in the server's worker. The POST
 * answers "202 {job}" at once; this asks /api/jobs until the answer is there
 * and then behaves like postJSON (the answer, or an Error "HTTP <code>").
 */
export async function postJob(path, body, every = 1000, limit = 120) {
  const r = await postJSON(path, body);
  if (!r || !r.job || !r.pending) return r;
  return waitJob(r.job, every, limit);
}

/** The answer of a running job as {status, data} - for callers that read error bodies. */
export async function jobStatus(key, every = 1000, limit = 120) {
  for (let i = 0; i < limit; i++) {
    await new Promise((ok) => setTimeout(ok, every));
    const s = await getJSON("/api/jobs?key=" + encodeURIComponent(key));
    if (!s) return { status: 404, data: { error: "no such job" } };    // the server restarted
    if (!s.pending) return { status: s.code, data: s.result || {} };
  }
  return { status: 504, data: { error: "no answer yet" } };
}

async function waitJob(key, every, limit) {
  const s = await jobStatus(key, every, limit);
  if (s.status >= 400) throw new Error("HTTP " + s.status + (s.data.error ? " - " + s.data.error : ""));
  return s.data;
}

/**
 * Subscribe to /api/events. handlers: { snapshot, jump, target, scan, status,
 * open, error }. EventSource reconnects on its own; we only report the state.
 */
export function subscribe(handlers) {
  const url = "/api/events" + (token ? "?token=" + encodeURIComponent(token) : "");
  let es = null, last = Date.now();
  const connect = () => {
    es = new EventSource(url);
    es.onopen = () => { last = Date.now(); handlers.open && handlers.open(); };
    es.onerror = () => handlers.error && handlers.error(es.readyState);
    for (const ev of ["snapshot", "jump", "target", "scan", "status", "ping"]) {
      es.addEventListener(ev, (m) => {
        last = Date.now();
        let data = null;
        try { data = JSON.parse(m.data); } catch { /* ignore broken frame */ }
        handlers[ev] && handlers[ev](data);
      });
    }
  };
  connect();
  // watchdog: the server sends something at least every 15 s (a ping when
  // the game is quiet). A link that went silent - tablet asleep, Wi-Fi, a
  // half-open connection - is dropped and opened again; the new snapshot
  // brings every view up to date.
  setInterval(() => {
    if (Date.now() - last < STALE_MS) return;
    last = Date.now();
    try { es.close(); } catch { /* already gone */ }
    handlers.stale && handlers.stale();
    connect();
  }, 5000);
  return { close: () => es.close() };
}

const STALE_MS = 40000;
