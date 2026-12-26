# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Audit 20.12.2026, S-2: the read-only EDDiscovery user database opens the
right file when its folder name holds '%' or '#' (the H-3 fix of 19.12.
covered data.py and sources.py, not eddarchive.py and eddhistory.py)."""

import importlib.util
import os
import sqlite3
import tempfile
import unittest

from fis import eddarchive

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ReadOnlyUriTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, folder):
        d = os.path.join(self.tmp.name, folder)
        os.makedirs(d)
        p = os.path.join(d, "EDDUser.sqlite")
        cx = sqlite3.connect(p)
        cx.execute("CREATE TABLE marker (v TEXT)")
        cx.execute("INSERT INTO marker VALUES ('right file')")
        cx.commit()
        cx.close()
        return p

    def _check(self, connect):
        for folder in ("EDD 100%41", "EDD #1"):              # "?" is no valid Windows file name
            p = self._file(folder)
            cx = connect(p)
            try:
                self.assertEqual(cx.execute("SELECT v FROM marker").fetchone()[0], "right file", folder)
                with self.assertRaises(sqlite3.OperationalError):
                    cx.execute("INSERT INTO marker VALUES ('x')")        # still read only
            finally:
                cx.close()

    def test_fis_archive(self):
        self._check(eddarchive._connect)

    def test_plugin_history(self):
        """eddhistory.py imports only the standard library: loaded straight from the plugin folder."""
        spec = importlib.util.spec_from_file_location("eddhistory_ro", os.path.join(ROOT, "eddhistory.py"))
        eddhistory = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(eddhistory)
        self._check(eddhistory.connect)


if __name__ == "__main__":
    unittest.main()
