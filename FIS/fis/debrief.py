# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (E6, E7): the debrief of the cockpit displays - read from the
commander's journal archive, no new table and no new file.

E6, per system: when the ship jumps on, the system's list folds into one
log line - "FSS ✓ · DSS 2/3 (1 skipped) · Bio 3 · 6 min · 2 first · ~7.1M".
Per session (since the last LoadGame; a jump after a pause of more than
PAUSE_S starts a new one): systems, light years, time played (gaps over
PAUSE_S left out), worth, first discoveries, emergencies (the danger events
of hazards.LEVEL), skipped maps.

E7: which planets the profile counts that the commander keeps skipping -
per planet class, at least HINT_MIN cases and HINT_SHARE skipped: one hint.
The profile never changes by itself; "don't ask again" is kept in fis.ini.

Worth is an estimate from the plugin's bodyvalue ("~"); bio only from the
commander's own sale prices (a species never sold is counted, not valued).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

PAUSE_S = 30 * 60               # no jump for this long: a new session
REPEAT_S = 90                   # hazards.REPEAT_S: repeats of one danger fold into one
HINT_MIN = 20                   # cases before a hint
HINT_SHARE = 0.8                # skipped share before a hint
KEEP = 8                        # system lines on the page
BIO = "$SAA_SignalType_Biological;"


class _Sys:
    """One system of the journal, as it was worked."""

    def __init__(self, name: Any, id64: Any, t: Optional[float], ly: float) -> None:
        self.name, self.id64, self.t_in, self.t_out, self.ly = name, id64, t, None, ly
        self.planets: Dict[Any, Dict[str, Any]] = {}
        self.signals: Dict[Any, int] = {}      # bio signals by BodyID - the FSS names them before the Scan
        self.mapped: set = set()
        self.fss_done = False
        self.bio = 0
        self.first = 0
        self.known = False          # 19.12.2026: known before the discovery tags (_known)
        self.value = 0.0
        self.bio_value = 0
        self.rows: Dict[Any, Dict[str, Any]] = {}


def _row(e: Dict[str, Any]) -> Dict[str, Any]:
    """A Scan event as a bodyvalue row."""
    star = bool(e.get("StarType"))
    return {"kind": "Star" if star else "Planet" if e.get("PlanetClass") else "Other",
            "star_type": e.get("StarType"), "stellar_mass": e.get("StellarMass"),
            "planet_class": e.get("PlanetClass"), "terraform": e.get("TerraformState") or "",
            "mass_em": e.get("MassEM"), "was_discovered": 1 if e.get("WasDiscovered", True) else 0,
            "was_mapped": 1 if e.get("WasMapped", True) else 0, "mapped": 0}


def _bio_count(e: Dict[str, Any]) -> int:
    for s in e.get("Signals") or []:
        if isinstance(s, dict) and s.get("Type") == BIO:
            try:
                return int(s.get("Count") or 0)
            except (TypeError, ValueError):
                return 0
    return 0


class Replay:
    """The journal folded into worked systems and sessions."""

    def __init__(self, parse_ts: Any, bv: Any = None, valuable: Any = (), prices: Optional[Dict[str, Any]] = None):
        self.parse_ts, self.bv, self.valuable, self.prices = parse_ts, bv, set(valuable or ()), prices or {}
        self.systems: List[_Sys] = []
        self.cur: Optional[_Sys] = None
        self.session_start: Optional[int] = None        # index into systems
        self.session_t: Optional[float] = None
        self.last_t: Optional[float] = None
        self.active = 0.0                               # seconds played this session (pauses left out)
        self.dangers = 0
        self.levels: Dict[str, str] = {}
        self._danger_t: Dict[str, float] = {}

    def feed(self, e: Dict[str, Any]) -> None:
        """One journal event."""
        ev = e.get("event")
        t = self.parse_ts(e.get("timestamp"))
        if ev == "LoadGame" or (t is not None and self.last_t is not None and t - self.last_t > PAUSE_S
                                and ev in ("FSDJump", "CarrierJump")):
            self._new_session(t)
        if t is not None:
            if self.last_t is not None and 0 < t - self.last_t <= PAUSE_S:
                self.active += t - self.last_t          # a longer gap is a pause, not time played
            self.last_t = t if self.last_t is None else max(self.last_t, t)
        fn = _HANDLERS.get(ev)
        if fn is not None:
            fn(self, e, t)
        elif self.levels.get(ev) == "danger":
            last = self._danger_t.get(ev)
            if t is None or last is None or t - last > REPEAT_S:
                self.dangers += 1
            if t is not None:
                self._danger_t[ev] = t

    def _new_session(self, t: Optional[float]) -> None:
        self.session_start, self.session_t, self.dangers, self.active = len(self.systems), t, 0, 0.0

    def _arrive(self, e: Dict[str, Any], t: Optional[float]) -> None:
        if self.cur is not None and self.cur.t_out is None:
            self.cur.t_out = t
        try:
            ly = float(e.get("JumpDist") or 0)
        except (TypeError, ValueError):
            ly = 0.0
        self.cur = _Sys(e.get("StarSystem"), e.get("SystemAddress"), t, ly)
        self.systems.append(self.cur)
        if self.session_start is None:
            self._new_session(t)

    def _leave(self, e: Dict[str, Any], t: Optional[float]) -> None:
        if self.cur is not None and e.get("JumpType") == "Hyperspace":
            self.cur.t_out = t

    def _scan(self, e: Dict[str, Any], t: Optional[float]) -> None:
        c = self.cur
        if c is None or e.get("SystemAddress") not in (None, c.id64) or e.get("BodyID") in c.rows:
            return
        r = _row(e)
        if not c.known and e.get("WasDiscovered") is False and e.get("WasMapped") is True:
            self._known(c)
        if c.known:
            r["was_discovered"] = 1
        c.rows[e.get("BodyID")] = r
        if not r["was_discovered"] and r["kind"] in ("Star", "Planet"):
            c.first += 1
        if self.bv is not None and r["kind"] in ("Star", "Planet"):
            c.value += self.bv.scan_value(r)
        if r["kind"] == "Planet":
            c.planets[e.get("BodyID")] = {"cls": r["planet_class"], "terraform": r["terraform"],
                                          "bio": c.signals.get(e.get("BodyID"), 0),
                                          "valuable": r["planet_class"] in self.valuable,
                                          "first": not r["was_discovered"]}

    def _known(self, c: Any) -> None:
        """19.12.2026 (Muang): a body others mapped but nobody "discovered" -
        the game knew the system before the discovery tags, no first
        discovery on any of its bodies: the ones scanned before lose it too
        (count, planets, value without the bonus)."""
        c.known = True
        for r in c.rows.values():
            if r["was_discovered"] == 0 and r["kind"] in ("Star", "Planet"):
                c.first -= 1
                if self.bv is not None:
                    c.value -= self.bv.scan_value(r) - self.bv.scan_value(dict(r, was_discovered=1))
            r["was_discovered"] = 1
        for p in c.planets.values():
            p["first"] = False

    def _signals(self, e: Dict[str, Any], t: Optional[float]) -> None:
        c, bid = self.cur, e.get("BodyID")
        if c is None or e.get("SystemAddress") not in (None, c.id64):
            return
        c.signals[bid] = max(c.signals.get(bid, 0), _bio_count(e))
        if bid in c.planets:
            c.planets[bid]["bio"] = c.signals[bid]

    def _map(self, e: Dict[str, Any], t: Optional[float]) -> None:
        c = self.cur
        bid = e.get("BodyID")
        if c is None or bid in c.mapped:
            return
        c.mapped.add(bid)
        r = c.rows.get(bid)
        if r is not None and self.bv is not None and r["kind"] == "Planet":
            r = dict(r, mapped=1)
            c.value += self.bv.body_values(r)["mapped"] - self.bv.scan_value(r)

    def _fss_done(self, e: Dict[str, Any], t: Optional[float]) -> None:
        if self.cur is not None:
            self.cur.fss_done = True

    def _honk(self, e: Dict[str, Any], t: Optional[float]) -> None:
        """A honk that answers with progress 1: every body was found on an
        earlier visit - the game writes no FSSAllBodiesFound again."""
        if self.cur is not None and float(e.get("Progress") or 0) >= 1.0:
            self.cur.fss_done = True

    def _organic(self, e: Dict[str, Any], t: Optional[float]) -> None:
        if self.cur is None or e.get("ScanType") != "Analyse":
            return
        self.cur.bio += 1
        v = self.prices.get(e.get("Species_Localised") or e.get("Species") or "")
        if v:
            self.cur.bio_value += int(v.get("value") or 0)


_HANDLERS = {"FSDJump": Replay._arrive, "CarrierJump": Replay._arrive, "StartJump": Replay._leave,
             "Scan": Replay._scan, "FSSBodySignals": Replay._signals, "SAASignalsFound": Replay._signals,
             "SAAScanComplete": Replay._map, "FSSAllBodiesFound": Replay._fss_done, "FSSDiscoveryScan": Replay._honk,
             "ScanOrganic": Replay._organic}


def _counted(s: _Sys, st: Any, prof: Dict[str, Any]) -> List[Any]:
    """The planets of a system the profile counts for DSS."""
    want = tuple(prof.get("dss") or ())
    return [bid for bid, p in s.planets.items() if st.counts_for_dss(p, want)]


def system_line(s: _Sys, st: Any, prof: Dict[str, Any]) -> Dict[str, Any]:
    """One system folded into its log line."""
    counted = _counted(s, st, prof)
    done = sum(1 for b in counted if b in s.mapped)
    mins = (s.t_out - s.t_in) / 60.0 if s.t_in is not None and s.t_out is not None else None
    return {"name": s.name, "fss": s.fss_done, "dss": [done, len(counted)], "skipped": len(counted) - done,
            "bio": s.bio, "minutes": round(mins, 1) if mins is not None and 0 <= mins < 24 * 60 else None,
            "first": s.first, "value": int(s.value + s.bio_value), "ly": round(s.ly, 1), "open": s.t_out is None}


def session_sum(rp: Replay, st: Any, prof: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """The tally of the session: systems, ly, time, worth, first, emergencies, skipped."""
    rows = [system_line(s, st, prof) for s in rp.systems[rp.session_start or 0:]]
    tail = 0.0                                          # still playing: the time since the last event
    if now is not None and rp.last_t is not None and 0 < now - rp.last_t <= PAUSE_S:
        tail = now - rp.last_t
    return {"systems": len(rows), "ly": round(sum(r["ly"] for r in rows), 1),
            "minutes": round((rp.active + tail) / 60.0) if rp.session_t is not None else None,
            "value": sum(r["value"] for r in rows), "first": sum(r["first"] for r in rows),
            "skipped": sum(r["skipped"] for r in rows), "dangers": rp.dangers,
            "closed": now is not None and rp.last_t is not None and now - rp.last_t > PAUSE_S,
            "last": rp.last_t}


def hints(rp: Replay, st: Any, prof: Dict[str, Any], off: Any = ()) -> List[Dict[str, Any]]:
    """E7: per planet class the profile counts, how often its map was skipped -
    the strongest case over HINT_MIN and HINT_SHARE (one hint at most)."""
    want = tuple(prof.get("dss") or ())
    seen: Dict[str, List[int]] = {}
    for s in rp.systems:
        if s.t_out is None:
            continue                                    # still here: not skipped yet
        for bid, p in s.planets.items():
            if st.counts_for_dss(p, want) and p.get("cls"):
                n = seen.setdefault(p["cls"], [0, 0])
                n[0] += 1
                n[1] += 0 if bid in s.mapped else 1
    best = [{"cls": c, "cases": n, "skipped": k, "mapped": n - k} for c, (n, k) in seen.items()
            if c not in set(off or ()) and n >= HINT_MIN and k >= HINT_SHARE * n]
    best.sort(key=lambda h: (-h["skipped"] / h["cases"], -h["cases"]))
    return best[:1]


def build(events: List[Dict[str, Any]], st: Any, prof: Dict[str, Any], parse_ts: Any, bv: Any = None,
          valuable: Any = (), prices: Optional[Dict[str, Any]] = None, levels: Optional[Dict[str, str]] = None,
          off: Any = (), now: Optional[float] = None) -> Dict[str, Any]:
    """The page debrief: the last KEEP systems (newest first), the session, one hint."""
    rp = Replay(parse_ts, bv, valuable, prices)
    rp.levels = dict(levels or {})
    for e in events or []:
        if isinstance(e, dict):
            rp.feed(e)
    lines = [system_line(s, st, prof) for s in rp.systems[-KEEP:]][::-1]
    return {"systems": lines, "session": session_sum(rp, st, prof, now) if rp.systems else None,
            "hints": hints(rp, st, prof, off)}


__all__ = ["build", "Replay", "system_line", "session_sum", "hints", "PAUSE_S", "HINT_MIN", "HINT_SHARE"]
