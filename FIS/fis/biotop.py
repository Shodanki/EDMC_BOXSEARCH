# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
BZ3 (5.2.0, user 28.11.2026): the systems and planets with the most
biological signals, for STATISTICS > RECORDS & ATLAS. From the commander's
own journals (with the EDDiscovery archive when it is switched on), read
only, all time.

* per planet: the biological signals (FSSBodySignals / SAASignalsFound,
  the higher count wins), the species analysed there (ScanOrganic,
  "Analyse"), their value at the commander's own sale price
  (SellOrganicData) - x5 where the planet was the commander's first footfall
  (Scan WasFootfalled false, then a Touchdown or disembark there);
* per system: the signals of all its planets, the planets with life, the
  value of what was analysed.

A value is given only where the commander sold that species once; else "?".
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Tuple

__all__ = ["build"]

TOP = 10
FOOTFALL_X = 5
BIO = "$SAA_SignalType_Biological;"

Key = Tuple[Any, Any]


def _signals(e: Dict[str, Any]) -> Optional[int]:
    for s in e.get("Signals") or []:
        if s.get("Type") == BIO:
            return int(s.get("Count") or 0)
    return None


class _Book:
    """Planets with life seen in the journal."""

    def __init__(self) -> None:
        self.p: Dict[Key, Dict[str, Any]] = {}
        self.sysname: Dict[Any, str] = {}
        self.names: Dict[Key, str] = {}  # body names from Scan events
        self.untouched: set = set()      # scanned with WasFootfalled false
        self.footfall: set = set()       # ... and then landed on by you

    def planet(self, a: Any, b: Any) -> Dict[str, Any]:
        """The record of one planet, made on first use."""
        return self.p.setdefault((a, b), {"system_address": a, "body_id": b, "body": None, "signals": 0,
                                          "species": []})

    def feed(self, e: Dict[str, Any]) -> None:
        """One journal event: signals, the first footfall, an analysed species."""
        ev = e.get("event")
        a = e.get("SystemAddress")
        if e.get("StarSystem") and a is not None:
            self.sysname[a] = e["StarSystem"]
        if ev in ("FSSBodySignals", "SAASignalsFound"):
            n = _signals(e)
            if n:
                p = self.planet(a, e.get("BodyID"))
                p["signals"] = max(p["signals"], n)
                p["body"] = e.get("BodyName") or p["body"]
        elif ev == "Scan":
            if e.get("BodyName"):
                self.names[(a, e.get("BodyID"))] = e["BodyName"]
            if e.get("WasFootfalled") is False:
                self.untouched.add((a, e.get("BodyID")))
        elif ev in ("Touchdown", "Disembark") and (a, e.get("BodyID")) in self.untouched:
            if ev == "Touchdown" and e.get("PlayerControlled") is False:
                return
            self.footfall.add((a, e.get("BodyID")))
        elif ev == "ScanOrganic" and e.get("ScanType") == "Analyse":
            sp = e.get("Species_Localised") or e.get("Species")
            p = self.planet(a, e.get("Body"))
            if sp and sp not in p["species"]:
                p["species"].append(sp)


def _value(p: Dict[str, Any], values: Dict[str, Dict[str, int]], first: bool) -> Tuple[Optional[int], int]:
    """(value of the species analysed, species without a known value)."""
    tot, unknown = 0, 0
    for sp in p["species"]:
        v = (values.get(sp) or {}).get("value")
        if v:
            tot += v * (FOOTFALL_X if first else 1)
        else:
            unknown += 1
    return (tot or None), unknown


def build(evs: Iterable[Dict[str, Any]], values: Optional[Dict[str, Dict[str, int]]] = None,
          top: int = TOP) -> Dict[str, Any]:
    """{planets: [...], systems: [...], planets_total, systems_total}, most
    signals first (then value)."""
    values = values or {}
    book = _Book()
    for e in evs:
        book.feed(e)
    planets, systems = [], {}
    for k, p in book.p.items():
        if not p["signals"] and not p["species"]:
            continue
        first = k in book.footfall
        val, unknown = _value(p, values, first)
        sysn = book.sysname.get(p["system_address"]) or "?"
        body = p["body"] or book.names.get(k) or "%s #%s" % (sysn, p["body_id"])
        # no signal scan in the journal (FSS/DSS older than its window): at
        # least what was analysed there, marked as a lower bound
        planets.append({"system": sysn, "body": body, "signals": max(p["signals"], len(p["species"])),
                        "at_least": not p["signals"], "analysed": len(p["species"]), "species": p["species"],
                        "value": val, "unknown": unknown, "first_footfall": first})
        s = systems.setdefault(p["system_address"], {"system": sysn, "signals": 0, "planets": 0, "analysed": 0,
                                                     "value": 0, "first_footfall": 0})
        s["signals"] += max(p["signals"], len(p["species"]))
        s["planets"] += 1 if p["signals"] else 0
        s["analysed"] += len(p["species"])
        s["value"] += val or 0
        s["first_footfall"] += 1 if first else 0
    rank = (lambda x: (-x["signals"], -(x["value"] or 0)))
    planets.sort(key=rank)
    sl = sorted(systems.values(), key=rank)
    for s in sl:
        s["value"] = s["value"] or None
    return {"planets": planets[:top], "systems": sl[:top], "planets_total": len(planets),
            "systems_total": len(sl)}
