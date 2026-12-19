# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""NS1 (5.2.0): main star types from EDDiscovery's file - the EDStar codes,
the short star read (fetch_stars), scoop stars in growing balls, the nearest
neutron star, and the fuel lookup taking EDD's stars after our own."""
import os
import sqlite3
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import eddstars, fuelguard  # noqa: E402
from SHBOXSEARCH.sources import EDDiscoverySource  # noqa: E402

FAILS = 0
CENTER = (100.0, 0.0, 100.0)


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


def std(n2):
    """Demo AB-C d1-n2 in EDD's packed name (letters 1-based, mass code d)."""
    return (1 << 61) | n2 | (1 << 16) | (3 << 24) | (3 << 28) | (2 << 33) | (1 << 38)


def edd_file(path):
    cx = sqlite3.connect(path)
    cx.executescript(
        "CREATE TABLE SystemTable (edsmid INTEGER PRIMARY KEY NOT NULL, sectorid INTEGER,"
        " nameid INTEGER, x INTEGER, y INTEGER, z INTEGER, info INTEGER);"
        "CREATE TABLE Sectors (id INTEGER PRIMARY KEY, gridid INTEGER, name TEXT);")
    cx.execute("INSERT INTO Sectors VALUES (1, 0, 'Demo')")
    rows = [(1, 7, (105.0, 0.0, 100.0)),       # M, 5 ly
            (2, 40, (130.0, 0.0, 100.0)),      # neutron star, 30 ly
            (3, 26, (100.0, 12.0, 100.0)),     # DA, 12 ly
            (4, 5, (100.0, 0.0, 145.0)),       # G, 45 ly
            (5, 12, (100.0, 3.0, 100.0)),      # TTS, 3 ly - not scoopable
            (6, None, (101.0, 0.0, 100.0))]    # no type
    for n2, info, pos in rows:
        cx.execute("INSERT INTO SystemTable VALUES (?,?,?,?,?,?,?)",
                   (1000 + n2, 1, std(n2)) + tuple(int(round(v * 128)) for v in pos) + (info,))
    cx.commit()
    cx.close()


def codes():
    print("EDStar codes (read from EDD's EliteDangerous.dll, matched to our arrival stars)")
    want = {2: "B", 3: "A", 4: "F", 5: "G", 6: "K", 7: "M", 8: "L", 9: "T", 10: "Y", 12: "TTS",
            25: "D", 26: "DA", 39: "DX", 40: "N", 41: "H", 47: "K_OrangeGiant",
            51: "SupermassiveBlackHole", 53: "G_WhiteSuperGiant"}
    check(all(eddstars.star_class(k) == v for k, v in want.items()), "codes name the journal's StarType")
    check([eddstars.star_class(v) for v in (0, None, "x", 54, -1)] == [None] * 5, "unknown codes give None")
    check((eddstars.jet_kind("N"), eddstars.jet_kind("DAV"), eddstars.jet_kind("K"), eddstars.jet_kind("H"))
          == ("neutron", "white_dwarf", None, None), "jet kinds: N and D* only")


def read_file(tmp):
    print("fetch_stars: one short read, read only")
    path = os.path.join(tmp, "EDDSystem.sqlite")
    edd_file(path)
    e = EDDiscoverySource(path)
    check(e.calibrate()[0], "fake EDD file calibrates")
    rows = e.fetch_stars(CENTER, 20.0)
    got = {r["name"]: r.get("info") for r in rows}
    check(got == {"Demo AB-C d1-1": 7, "Demo AB-C d1-3": 26, "Demo AB-C d1-5": 12, "Demo AB-C d1-6": None},
          "ball of 20 ly with the type codes (%s)" % got)
    plug = eddstars.with_class(rows)
    check(sorted((r["name"], r["star_class"], r["source"]) for r in plug)
          == [("Demo AB-C d1-1", "M", "edd"), ("Demo AB-C d1-3", "DA", "edd"), ("Demo AB-C d1-5", "TTS", "edd")],
          "rows without a type are dropped")
    e.cols["info"] = ""
    check(e.fetch_stars(CENTER, 20.0) is None, "a file without the column gives None")
    odd = os.path.join(tmp, "EDD 100%41")             # audit 5.6 (H-3): '%' in the folder name
    os.makedirs(odd)
    edd_file(os.path.join(odd, "EDDSystem.sqlite"))
    check(EDDiscoverySource(os.path.join(odd, "EDDSystem.sqlite")).calibrate()[0],
          "a folder name with '%' opens the right file")
    return path


def growing(path):
    print("scoop stars and the nearest neutron star in growing balls")
    e = EDDiscoverySource(path)
    e.calibrate()
    asked = []

    def read(pos, r):
        asked.append(r)
        return eddstars.with_class(e.fetch_stars(pos, r))
    hit = eddstars.scoop_rows(CENTER, 60.0, read=read)
    check([r["star_class"] for r in hit] == ["M"] and asked == [20.0], "the first ball with one stops (%s)" % asked)
    asked.clear()
    far = (100.0, 0.0, 120.0)            # M is 20.6 ly, G 25 ly away
    hit = eddstars.scoop_rows(far, 60.0, read=read)
    check(sorted(r["star_class"] for r in hit) == ["G", "M"] and asked == [20.0, 50.0],
          "grows to 50 ly when 20 holds none (%s)" % asked)
    check(eddstars.scoop_rows(CENTER, 60.0, read=lambda p, r: None) == [], "no EDD: nothing")
    asked.clear()
    ns = eddstars.nearest_jet(CENTER, read=read)
    check(ns and ns["name"] == "Demo AB-C d1-2" and ns["dist"] == 30.0 and asked == [30.0],
          "nearest neutron star 30 ly (%s)" % (ns,))
    wd = eddstars.nearest_jet(CENTER, kinds=("white_dwarf",), read=read)
    check(wd and wd["star_class"] == "DA" and wd["dist"] == 12.0, "nearest white dwarf 12 ly")


def merged():
    print("fuel lookup: our own rows first, EDD adds the rest")
    own = [{"name": "Demo AB-C d1-1", "star_class": "M", "source": "journal"}]
    edd = [{"name": "demo ab-c d1-1", "star_class": "M", "source": "edd"},
           {"name": "Demo AB-C d1-4", "star_class": "G", "source": "edd"}]
    out = fuelguard.merge_rows(own, edd)
    check([r["source"] for r in out] == ["journal", "edd"] and out[1]["name"].endswith("d1-4"),
          "a name we know is not taken twice")
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fuelguard.py"),
              encoding="utf-8") as fh:
        src = fh.read()
    i, j = src.index("rows = fuelsafe.scoop_rows("), src.index("rows = merge_rows(rows, _edd_scoop(")
    k = src.index("here_ls = _here_ls()")
    check(i < k < j and "with ST.lock" not in src[k:j], "EDD is read after ST.lock is released")


def main():
    codes()
    with tempfile.TemporaryDirectory() as tmp:
        path = read_file(tmp)
        growing(path)
    merged()
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
