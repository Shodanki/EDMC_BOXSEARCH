# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""No "null" on the page: DOM append(null) writes the text "null".

A view function that can `return null` (nothing to show) must not go
straight into .append() / .prepend() - the result is checked first. Found
20.12.2026: SYSTEM showed "null" for a system without a system report.
"""

import pathlib
import re
import unittest

WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
TOP_NULL = re.compile(r"^  (?:if \([^\n]*\) )?return null;", re.M)        # a return null in the function itself
DIRECT = re.compile(r"\.(?:append|prepend)\((\w+)\([^()]*(?:\([^()]*\)[^()]*)*\)\);")


def null_functions(files):
    """Names of top-level functions that return null at their own level."""
    out = {}
    for f in files:
        s = f.read_text(encoding="utf-8")
        for m in re.finditer(r"^(?:export )?function (\w+)\(", s, re.M):
            body = s[m.end():]
            end = re.search(r"^}", body, re.M)
            if TOP_NULL.search(body[: end.start()] if end else body):
                out.setdefault(m.group(1), f.name)
    return out


class AppendNullTest(unittest.TestCase):
    def test_no_direct_append_of_a_maybe_null(self):
        files = sorted(WEB.rglob("*.js"))
        nulls = null_functions(files)
        self.assertIn("systemReport", nulls)          # the check sees the case it was written for
        bad = []
        for f in files:
            s = f.read_text(encoding="utf-8")
            for m in DIRECT.finditer(s):
                if m.group(1) in nulls:
                    bad.append("%s:%d %s" % (f.name, s.count("\n", 0, m.start()) + 1, m.group(0)))
        self.assertEqual(bad, [], "append(null) writes 'null' on the page - check the result first")


if __name__ == "__main__":
    unittest.main()
