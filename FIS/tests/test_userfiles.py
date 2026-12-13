# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The FIS's user files (CONTRIBUTING.md section 7): git never takes them
into a commit (audit 5.4 C-01: jump_plan.json was missing in .gitignore)."""

import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def fis_user_files():
    """The FIS's user files as CONTRIBUTING.md section 7 lists them."""
    with open(os.path.join(ROOT, "CONTRIBUTING.md"), encoding="utf-8") as fh:
        text = fh.read()
    part = text[text.index("## 7. For the user"):text.index("## 8.")]
    part = part[part.index("never overwritten"):]
    return sorted(set(re.findall(r"`([\w.]+\.(?:json|ini))`", part)))


class UserFilesTest(unittest.TestCase):
    def test_the_list_is_read(self):
        names = fis_user_files()
        for n in ("fis.ini", "favourites.json", "jump_plan.json", "fis_calls.json", "stats_last.json"):
            self.assertIn(n, names)

    def test_git_ignores_every_one(self):
        if not shutil.which("git") or not os.path.isdir(os.path.join(ROOT, ".git")) \
                and not os.path.isfile(os.path.join(ROOT, ".git")):
            self.skipTest("no git checkout")
        for n in fis_user_files():
            for rel in ["FIS/" + n] + (["FIS/%s.tmp" % n, "FIS/%s.bad" % n] if n.endswith(".json") else []):
                res = subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", "--no-index", rel],
                                     capture_output=True)
                self.assertEqual(res.returncode, 0, "%s is not in .gitignore" % rel)


if __name__ == "__main__":
    unittest.main()
