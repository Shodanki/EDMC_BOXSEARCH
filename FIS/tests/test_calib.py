# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Cost model calibration from journals (run 2)."""

import os
import tempfile
import unittest

from tests import fixtures as fx

from fis.config import Config
from fis import calib


def _ts(sec):
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return "2026-11-01T%02d:%02d:%02dZ" % (h, m, s)


def _sysroute():
    cfg = Config()
    cfg.plugin_dir = fx.PLUGIN_DIR
    cfg.use_plugin_path()
    from fis import model
    return model.plugin().sysroute


class MeasureTest(unittest.TestCase):
    def test_brackets(self):
        ev = [
            {"timestamp": _ts(0), "event": "FSDJump", "SystemAddress": 1},
            # first leg after the jump: holds honk/FSS - NOT a travel sample
            {"timestamp": _ts(200), "event": "SupercruiseExit", "SystemAddress": 1,
             "Body": "A 1", "BodyID": 5},
            {"timestamp": _ts(210), "event": "SAAScanComplete", "SystemAddress": 1,
             "BodyName": "A 1"},
            # body-to-body hop A 1 -> A 2: this is the travel sample
            {"timestamp": _ts(300), "event": "SupercruiseEntry", "SystemAddress": 1},
            {"timestamp": _ts(400), "event": "SupercruiseExit", "SystemAddress": 1,
             "Body": "A 2", "BodyID": 6},
            {"timestamp": _ts(550), "event": "SAAScanComplete", "SystemAddress": 1,
             "BodyName": "A 2"},
            {"timestamp": _ts(600), "event": "ScanOrganic", "ScanType": "Log",
             "SystemAddress": 1, "Body": 6, "Species": "x"},
            {"timestamp": _ts(700), "event": "ScanOrganic", "ScanType": "Sample",
             "SystemAddress": 1, "Body": 6, "Species": "x"},
            {"timestamp": _ts(800), "event": "ScanOrganic", "ScanType": "Analyse",
             "SystemAddress": 1, "Body": 6, "Species": "x"},
        ]
        seen = []

        def leg(id64, a, b, at):
            seen.append((a, b))
            return 1000.0

        m = calib.measure(ev, leg)
        self.assertEqual(m.sc, [(1000.0, 100.0)])
        self.assertEqual(seen, [("A 1", "A 2")])
        # first DSS (10 s) is too short for the arrival bracket and has no
        # previous mapping; second: 150 s after arrival
        self.assertEqual(m.dss, [150.0])
        self.assertEqual(m.bio, [200.0])

    def test_fit_needs_enough_samples(self):
        sr = _sysroute()
        m = calib.Measurements()
        self.assertIs(calib.fit(sr, m), sr.DEFAULT_MODEL)
        m.dss = [120.0] * 6
        # plugin 4.3 fits only with >= 20 legs of 100 LS or more
        m.sc = [(d, 60 + 5 * d ** 0.5) for d in range(150, 5000, 200)]
        cm = calib.fit(sr, m)
        self.assertIsNot(cm, sr.DEFAULT_MODEL)
        self.assertEqual(round(cm.dss), 120)
        for d in (200.0, 1000.0, 4000.0):
            self.assertAlmostEqual(cm.hop(d), 60 + 5 * d ** 0.5, delta=30.0, msg="%d LS" % d)

    def test_fit_learns_a_long_entry_time(self):
        """22.12.2026: legs that need about 170 s before the distance counts ended on the edge of the
        grid - every fit was thrown away, the shown times stayed the generic ones."""
        sr = _sysroute()
        real = [(d, 170.0 + 8.0 * d ** 0.4) for d in (
            120, 160, 210, 280, 350, 420, 510, 640, 800, 990, 1200, 1500,
            1800, 2200, 2600, 3100, 3900, 5200, 9000, 40000, 160000, 400000)]
        cm = sr.calibrate_from_journal(real)
        self.assertEqual(cm.samples, 22)
        for d, t in real:
            self.assertAlmostEqual(cm.hop(d), t, delta=2.0, msg="%d LS" % d)
        self.assertGreater(sr.DEFAULT_MODEL.hop(400000.0), 4 * cm.hop(400000.0))
        # a third of the legs stretched by scans and breaks: the shown time hardly moves
        dirty = [(d, t + (1500.0 if i % 3 == 0 else 0.0)) for i, (d, t) in enumerate(real)]
        self.assertAlmostEqual(sr.calibrate_from_journal(dirty).hop(1000.0), cm.hop(1000.0), delta=60.0)
        # times that do not grow with the distance teach nothing
        self.assertIs(sr.calibrate_from_journal([(d, 400.0) for d, _ in real]), sr.DEFAULT_MODEL)

    def test_order_as_in_the_plugin(self):
        """The order of the stops uses what the plugin has after its start: both parts measured."""
        sr = _sysroute()
        m = calib.Measurements()
        m.dss, m.sc = [120.0] * 6, [(d, 150 + 5 * d ** 0.4) for d in range(150, 5000, 200)]
        self.assertEqual(calib.fit_like_plugin(sr, m).as_dict(), calib.fit(sr, m).as_dict())

    def test_calibrator_reads_folder(self):
        sr = _sysroute()
        with tempfile.TemporaryDirectory() as d:
            lines = ['{"timestamp":"%s","event":"FSDJump","SystemAddress":1}' % _ts(0),
                     '{"timestamp":"%s","event":"SupercruiseExit","SystemAddress":1,'
                     '"Body":"B0","BodyID":2}' % _ts(100)]
            t = 100
            for i in range(24):        # plugin 4.3 needs >= 20 legs
                dist = 400 + 100 * i
                t += 60
                lines.append('{"timestamp":"%s","event":"SupercruiseEntry","SystemAddress":1}' % _ts(t))
                t += int(50 + 6 * dist ** 0.5)
                lines.append('{"timestamp":"%s","event":"SupercruiseExit","SystemAddress":1,'
                             '"Body":"B%d","BodyID":2}' % (_ts(t), i + 1))
            with open(os.path.join(d, "Journal.2026-11-01T000000.01.log"), "w") as f:
                f.write("\n".join(lines) + "\n")
            dists = {"B%d" % (i + 1): 400.0 + 100 * i for i in range(24)}
            c = calib.Calibrator(d, sr, lambda sysid, a, b, at: dists.get(b))
            self.assertIs(c.model, sr.DEFAULT_MODEL)
            c.run_once()
            self.assertEqual(c.info["measured"]["sc"], 24)
            self.assertTrue(c.info["calibrated"])
            self.assertIn("k", c.info["model"])


if __name__ == "__main__":
    unittest.main()
