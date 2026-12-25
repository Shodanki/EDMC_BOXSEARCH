// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
// SPDX-License-Identifier: MPL-2.0
// Copyright (c) 2025-2026 Shodanki
// Keep the screen awake while the page is in front. On this PC the browser's own
// wake lock does it. It exists only on localhost or over HTTPS, so a tablet in the
// home network (http) has none: there a tiny silent video of a blank canvas plays -
// a browser keeps the screen on while a video runs. Nothing is loaded for it.

import { t } from "./i18n.js";

let want = false, lock = null, video = null, timer = null, note = "";

/** Why the screen may still go dark, "" when all is well. */
export const why = () => note;

/** Switch it on or off; call it again when the page comes back to the front. */
export async function set(on) {
  want = !!on;
  note = "";
  if (!want) return release();
  if ("wakeLock" in navigator) return native();
  return stream();
}

async function native() {
  if (lock && !lock.released) return;
  try {
    lock = await navigator.wakeLock.request("screen");
    if (!want) await release();                  // switched off while the browser was asked
  } catch (e) { note = t("The browser did not keep the screen awake."); }
}

async function stream() {
  if (!video && !build()) { note = t("The browser did not keep the screen awake."); return; }
  try {
    await video.play();
  } catch (e) {
    if (!want) return;
    note = t("Tap the display once - then the screen stays awake.");
    document.addEventListener("pointerdown", tapped, true);
  }
}

function tapped() {
  document.removeEventListener("pointerdown", tapped, true);
  set(want);
}

function build() {
  const canvas = document.createElement("canvas");
  if (!canvas.captureStream) return false;
  canvas.width = canvas.height = 16;
  const pen = canvas.getContext("2d");
  const draw = () => pen.fillRect(0, 0, 16, 16);
  video = document.createElement("video");
  video.className = "keep-awake";
  video.muted = true;
  video.playsInline = true;
  video.setAttribute("aria-hidden", "true");
  video.srcObject = canvas.captureStream();
  document.body.append(video);
  draw();
  timer = setInterval(draw, 1000);               // a frame a second, or the stream runs dry
  return true;
}

async function release() {
  document.removeEventListener("pointerdown", tapped, true);
  if (video) {
    clearInterval(timer);
    video.pause();
    video.srcObject.getTracks().forEach((track) => track.stop());
    video.remove();
    video = timer = null;
  }
  const held = lock;
  lock = null;
  if (held) try { await held.release(); } catch (e) { /* gone already */ }
}
