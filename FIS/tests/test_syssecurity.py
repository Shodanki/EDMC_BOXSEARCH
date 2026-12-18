# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4 (user 13.12.2026): the BRIEFING warns of a jump target whose last
known security was criminal - and (controller ruling R2) of anarchy, where
no police comes either. The last visit counts; the symbols are matched
case-insensitively (the game writes ``$GAlAXY_MAP_INFO_state_anarchy;``)."""

import os
import unittest
from unittest import mock

from fis import syssecurity as ss
from tests import fixtures as fx
from tests import test_loadtime_f9 as f9

LOW = "$GALAXY_MAP_SECURITY_low_criminal;"
HIGH_LAWFUL = "$SYSTEM_SECURITY_high;"
ANARCHY = "$GAlAXY_MAP_INFO_state_anarchy;"
T1, T2 = "2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z"


def _ev(event, ts, sec, sid=77, name="Invented Sys"):
    return {"event": event, "timestamp": ts, "StarSystem": name, "SystemAddress": sid, "SystemSecurity": sec}


class IndexTest(unittest.TestCase):
    def test_last_visit_counts(self):
        idx = ss.index([_ev("FSDJump", T1, LOW), _ev("Location", T2, HIGH_LAWFUL)])
        self.assertIsNone(ss.criminal(idx, 77, "Invented Sys"))
        idx = ss.index([_ev("Location", T1, HIGH_LAWFUL), _ev("FSDJump", T2, LOW)])
        self.assertEqual(ss.criminal(idx, 77, "Invented Sys"), {"level": "low", "ts": T2})

    def test_levels_and_case(self):
        for sym, level in (("$GALAXY_MAP_SECURITY_medium_criminal;", "medium"),
                           ("$GALAXY_MAP_SECURITY_high_criminal;", "high"),
                           ("$GAlAXY_MAP_SECURITY_low_criminal;", "low")):
            with self.subTest(sym=sym):
                idx = ss.index([_ev("CarrierJump", T1, sym)])
                self.assertEqual(ss.criminal(idx, 77, None), {"level": level, "ts": T1})
        self.assertIsNone(ss.criminal(ss.index([]), 99, "Never Seen"))

    def test_anarchy_and_odd_case_symbol(self):
        """R2: anarchy is warned of too - also in the game's odd spelling."""
        for sym in (ANARCHY, "$GALAXY_MAP_INFO_state_anarchy;"):
            with self.subTest(sym=sym):
                idx = ss.index([_ev("FSDJump", T1, sym)])
                self.assertEqual(ss.criminal(idx, 77, "Invented Sys"), {"level": "anarchy", "ts": T1})
        idx = ss.index([_ev("FSDJump", T1, ANARCHY), _ev("FSDJump", T2, HIGH_LAWFUL)])
        self.assertIsNone(ss.criminal(idx, 77, None), "a later lawful visit clears it")

    def test_name_fallback(self):
        idx = ss.index([_ev("FSDJump", T1, LOW)])
        self.assertEqual(ss.criminal(idx, None, "INVENTED sys"), {"level": "low", "ts": T1})
        self.assertIsNone(ss.criminal(idx, None, "Other"))

    def test_ignores_other_events_and_non_strings(self):
        idx = ss.index([_ev("Docked", T1, LOW), _ev("FSDJump", T1, None), {"event": "FSDJump"}])
        self.assertEqual(idx, {})


class BriefingTest(unittest.TestCase):
    """/api/briefing over an invented journal: the target (fx.NEXT) was
    visited before with a criminal security, then a jump away."""

    def _server(self, sec):
        extra = f9._e("01T09:30:00", "FSDJump", StarSystem=fx.NEXT, SystemAddress=fx.NEXT_ID,
                      StarPos=[101.0, -20.0, 50.0], JumpDist=3.0, FuelUsed=0.2, FuelLevel=10.0,
                      SystemSecurity=sec)
        with mock.patch.object(f9, "EVS", f9.EVS[:7] + [extra] + f9.EVS[7:]):
            s = f9._Server()
        self.addCleanup(s.close)
        return s

    def test_briefing_field(self):
        s = self._server(LOW)
        code, b = s.get("/api/briefing")
        self.assertEqual(code, 200)
        self.assertEqual(b["security"]["level"], "low")
        self.assertTrue(b["security"]["ts"].startswith("2026-12-01T09:30"))

    def test_briefing_anarchy(self):
        _c, b = self._server(ANARCHY).get("/api/briefing")
        self.assertEqual(b["security"]["level"], "anarchy")

    def test_lawful_and_loading(self):
        s = self._server(HIGH_LAWFUL)
        self.assertIsNone(s.get("/api/briefing")[1]["security"])
        s2 = self._server(LOW)
        held = f9._Held(s2.app.archive)
        try:
            self.assertIsNone(s2.get("/api/briefing")[1]["security"], "None while the archive loads")
        finally:
            held.done()


class PageTest(unittest.TestCase):
    def test_briefing_row(self):
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "views", "briefing.js"), encoding="utf-8") as fh:
            b = fh.read()
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            i = fh.read()
        self.assertIn("securityRow(b.security)", b)
        self.assertIn('t("Criminal security (last visit {d}) - no police help"', b)
        self.assertIn('t("Anarchy (last visit {d}) - no police"', b)
        self.assertIn("c-amber", b[b.index("function securityRow"):b.index("// FX5")])
        self.assertIn("SEC_LEVEL[s.level]", b)
        for n in ("Low Criminal", "Medium Criminal", "High Criminal"):
            self.assertIn('N_("%s")' % n, b)
        for de in ("Kriminelles System (letzter Besuch {d}) - keine Hilfe der Polizei",
                   "Anarchie (letzter Besuch {d}) - keine Polizei", "Niedrig kriminell", "Mittel kriminell",
                   "Hoch kriminell", "SICHERHEIT"):
            self.assertIn(de, i)
        self.assertIn("Number.isNaN(when.getTime())", b, "no Invalid Date")
        self.assertIn('t("Anarchy - no police")', b)
        self.assertIn('t("Criminal security - no police help")', b)
        self.assertIn("Kriminelles System - keine Hilfe der Polizei", i)
        self.assertIn("Anarchie - keine Polizei", i)
        self.assertLess(b.index("securityRow(b.security)"), b.index('row(t("VISITED")'))


if __name__ == "__main__":
    unittest.main()
