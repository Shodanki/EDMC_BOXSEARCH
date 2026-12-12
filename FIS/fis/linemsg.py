# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4.0: the cockpit displays' plain lines as messages.

A line of /api/display keeps its English `text` (EDMC panels, overlays and
text-only devices read it, E8c) and carries the same text as a message,
`{"t": template, "a": arguments}` - the shape the FIS's tm() already shows
in the display language. A float argument also says its decimals
(`"d": {name: n}`), so the display writes 140,0 in German, not 140.

The text is always the template filled in (Python format semantics), so the
two never drift. A template joined by " · " is translated part by part where
the whole has no entry (display.js tm()).
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Tuple

SEP = " · "


def _decimals(v: float) -> Optional[int]:
    s = str(v)
    if "." not in s or "e" in s:
        return None
    return len(s.split(".")[1])


def msg(tpl: str, **a: Any) -> Dict[str, Any]:
    """A message: the English template, its arguments, a float's decimals."""
    out: Dict[str, Any] = {"t": tpl, "a": a}
    d = {k: _decimals(v) for k, v in a.items() if isinstance(v, float)}
    d = {k: n for k, n in d.items() if n is not None}
    if d:
        out["d"] = d
    return out


def task(m: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A text of the task model (systasks.msg / raw) as a line's message."""
    if not m:
        return msg("")
    out = msg(str(m.get("t") or ""), **dict(m.get("a") or {}))
    if m.get("raw"):
        out["raw"] = True
    return out


def text(m: Dict[str, Any]) -> str:
    """The message in English."""
    return m["t"].format(**m["a"])


def join(parts: Iterable[Dict[str, Any]], sep: str = SEP) -> Dict[str, Any]:
    """Messages joined by " · " into one (their argument names differ)."""
    parts = list(parts)
    a: Dict[str, Any] = {}
    for p in parts:
        a.update(p["a"])
    return msg(sep.join(p["t"] for p in parts), **a)


def wrap(tpl: str, inner: Optional[Dict[str, Any]], **extra: Any) -> Dict[str, Any]:
    """A task-model text inside a template ("Next: {msg}", "{msg} {have}/{of}"): one without
    arguments goes in as the argument `msg` (the display translates it), one with arguments
    makes the template its own (which then needs its own German entry)."""
    m = task(inner)
    if m["a"] and not m.get("raw"):
        return msg(tpl.replace("{msg}", m["t"]), **dict(m["a"], **extra))
    return msg(tpl, msg=m["t"], **extra)


def line(state: str, m: Dict[str, Any]) -> Tuple[str, str, Dict[str, Any]]:
    """(state, English text, message)."""
    return state, text(m), m


__all__ = ["msg", "task", "text", "join", "wrap", "line", "SEP"]
