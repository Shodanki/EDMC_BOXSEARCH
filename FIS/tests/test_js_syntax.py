# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Every own FIS script parses (05.12.: a raw line break inside a string
would have stopped the whole page). With Node.js on the PATH each module is
checked by `node --check`; without it, a string ending at the line end is
looked for (the common slip). The vendor files are not ours."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")


def _scripts():
    for top, dirs, files in os.walk(WEB):
        dirs[:] = [d for d in dirs if d != "vendor"]
        for f in sorted(files):
            if f.endswith(".js"):
                yield os.path.join(top, f)


class TestSyntax(unittest.TestCase):
    def test_no_string_broken_by_a_line_end(self):
        bad = re.compile(r'\+ "\r?$')                # `... + "` and the string goes on next line
        for path in _scripts():
            with open(path, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    self.assertIsNone(bad.search(line.rstrip("\n")), "%s:%d" % (path, n))

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_node_check(self):
        with tempfile.TemporaryDirectory() as d:
            for path in _scripts():
                tmp = os.path.join(d, "check.mjs")         # an ES module, checked on its own
                shutil.copyfile(path, tmp)
                r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, "%s: %s" % (path, r.stderr[-400:]))


if __name__ == "__main__":
    unittest.main()
