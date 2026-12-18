# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
PoC B1 - new to your codex in this region: the genus of a label, the genera
logged per region, the bio hint marked, and the route's hint marked from
the commander's own analyses in the database (Sol: Inner Orion Spur).

    python tests/codex_new.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import cockpit, codexnew, routewin, state  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, CURRENT, SystemDB  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


print("pure")
check(codexnew.genus_of("Stratum Tectonicas - Green") == "Stratum", "genus of a codex label")
check(codexnew.genus_of("bacterium") == "Bacterium" and codexnew.genus_of(None) == "", "a genus, nothing")
regions = {1: (18, "Inner Orion Spur"), 2: (18, "Inner Orion Spur"), 3: (7, "Norma Expanse")}
logged = codexnew.logged_genera([(1, "Stratum"), (2, "Bacterium Aurasus"), (3, "Tussock"), (4, "Osseus")],
                                regions.get)
check(logged == {18: {"Stratum", "Bacterium"}, 7: {"Tussock"}}, "per region, unknown systems left out: %s" % logged)
check(codexnew.mark_hint("Stratum?, Tussock?", 18, logged) == "Stratum?, Tussock? (new)", "before the DSS")
check(codexnew.mark_hint("Stratum, Tussock", 7, logged) == "Stratum (new), Tussock", "after the DSS")
check(codexnew.mark_hint("unknown here", 18, logged) == "unknown here", "no prediction: untouched")
check(codexnew.mark_hint("Stratum?", None, logged) == "Stratum?", "no region: untouched")

print("the route")
if cockpit.regionmap is None:
    check(False, "regionmap available")
else:
    ST = state.ST
    ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
    ST.db.set_meta(CMDR_READY, "test")
    ST.db.set_commander("F1", "Cmdr")
    SOL = 10477373803
    ST.db.ingest_journal_event({"event": "ScanOrganic", "timestamp": "2027-01-15T10:00:00Z", "ScanType": "Analyse",
                                "SystemAddress": SOL, "Body": 3, "Genus": "$Codex_Ent_Stratum_Genus_Name;",
                                "Genus_Localised": "Stratum", "Species": "$Codex_Ent_Stratum_07_Name;",
                                "Species_Localised": "Stratum Tectonicas", "Variant_Localised": "Stratum Tectonicas - Green"})
    rows = ST.db.logged_genera_rows(ST.db.view_fid(CURRENT))
    check(rows == [(SOL, "Stratum")], "the analysis is kept per commander: %s" % rows)
    bodies = {3: type("B", (), {"bio_hint": "Stratum?, Bacterium?"})()}
    ST.cur_id64 = SOL
    routewin._mark_codex_new(bodies)
    check(bodies[3].bio_hint == "Stratum?, Bacterium? (new)", "Sol: Bacterium is new here - %s" % bodies[3].bio_hint)
    # damaged JSON in the column (not a list, not JSON): skipped, no error
    fid = ST.db.view_fid(CURRENT)
    for i, bad in enumerate(('{"genus": "X"}', "5", "not json", '["x", null]')):
        ST.db.cx.execute("INSERT INTO cmdr_bodies (fid, sys_id64, body_id, bio_species) VALUES (?, ?, ?, ?)",
                         (fid, 77 + i, 1, bad))
    rows = ST.db.logged_genera_rows(fid)
    check(rows == [(SOL, "Stratum")], "damaged rows are skipped: %s" % rows)

print("codex new: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
