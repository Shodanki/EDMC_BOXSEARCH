# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6.0 (G5): the "?" of the probe window - what each button does, in plain
words, and a link to the step-by-step guide (docs/GUIDE.md in the
repository). Opened on the commander's click only, on the main thread; the
guide opens in the commander's own browser, the plugin fetches nothing.
"""

from __future__ import annotations

import tkinter as tk
from typing import List, Optional, Tuple

from .state import REPO_URL, logger
from . import skin

GUIDE_URL = REPO_URL + "/blob/main/docs/GUIDE.md#6-probing-in-the-galaxy-map"

INTRO = ("Check names in the galaxy map instead of flying there. Paste the boxel prefix\n"
         "into the galaxy map search once: the list shows every system of that boxel.")

# (button, what it does) - every button and field of the probe window (tests/probe_help.py)
BUTTONS: Tuple[Tuple[str, str], ...] = (
    ("copy prefix", "copies the boxel prefix - paste it into the galaxy map search"),
    ("click a system", "in the map's result list: sets it as target, the plugin stores it by itself"),
    ("list ends at + list end", "type the highest number the list shows: the boxel ends there,\n"
                                "every probe above it goes at once"),
    ("not there", "the map lists nothing: closes the boxel from this number up\n"
                  "(below the highest known number only this name goes)"),
    ("later", "moves this boxel to the end of the list"),
    ("copy bundle", "one prefix for several of the next boxels - one search, several boxels"),
    ("replan", "plans the sphere again"),
    ("copy route target", "plot an ECONOMICAL route there: every hop lands in the database,\n"
                          "no need to fly it"),
    ("copy FC", "copies your carrier's system - the way home"),
    ("carrier spot", "where the carrier could go next (icy rings for tritium)"),
    ("carrier start", "the next Start centres the sphere on your carrier"),
)

KINDS = ("gap = a missing number below the highest known one: almost certainly there\n"
         "probe = above the highest known number    empty = no system known in the boxel\n"
         "odds high / fair first, void last. You never have to fly to a probe.")

_win: Optional[tk.Toplevel] = None


def help_lines() -> List[str]:
    """The help text as lines - intro, one line per button, the kinds."""
    width = max(len(b) for b, _ in BUTTONS)
    lines = [INTRO, ""]
    for button, what in BUTTONS:
        parts = what.split("\n")
        lines.append("%-*s  %s" % (width, button, parts[0]))
        lines.extend(" " * (width + 2) + p for p in parts[1:])
    lines += ["", KINDS]
    return lines


def _open_guide() -> None:
    import webbrowser
    try:
        webbrowser.open(GUIDE_URL)
    except Exception:
        logger.exception("could not open the browser")


def toggle(parent: tk.Misc) -> None:
    """Open the help next to the probe window, or close it if it is open."""
    global _win
    if _win is not None:
        close()
        return
    _win = tk.Toplevel(parent)
    _win.title("SHBOXSEARCH - how to probe")
    _win.protocol("WM_DELETE_WINDOW", close)
    try:
        _win.attributes("-topmost", bool(parent.winfo_toplevel().attributes("-topmost")))
    except Exception:
        pass
    tk.Label(_win, text="\n".join(help_lines()), anchor=tk.W, justify=tk.LEFT,
             font=skin._MONO).pack(fill=tk.BOTH, padx=10, pady=(8, 6))
    bar = tk.Frame(_win)
    bar.pack(fill=tk.X, padx=10, pady=(0, 8))
    tk.Button(bar, text="step-by-step guide (browser)", command=_open_guide).pack(side=tk.LEFT)
    tk.Button(bar, text="close", command=close).pack(side=tk.RIGHT)
    skin._theme_tree(_win, skin._theme_colours())


def close() -> None:
    """Close the help window and forget it."""
    global _win
    if _win is not None:
        try:
            _win.destroy()
        except Exception:
            pass
    _win = None
