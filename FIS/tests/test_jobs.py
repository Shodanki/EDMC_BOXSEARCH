# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Befund 6 (5.2.0): an online lookup waits in a worker, not in the request
handler; one job per key at a time; a failing lookup is a 500 answer, not a
dead thread; an answer is kept KEEP_S for the page to fetch."""

import os
import threading
import time
import unittest

from fis import jobs

FIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def wait(j, key):
    for _ in range(200):
        g = j.get(key)
        if g and not g["pending"]:
            return g
        time.sleep(0.01)
    raise AssertionError("job %s never finished" % key)


class JobsTest(unittest.TestCase):
    def test_start_does_not_wait_and_runs_once(self):
        j, go, runs = jobs.Jobs(), threading.Event(), []

        def slow():
            runs.append(1)
            go.wait(5)                       # Spansh takes its time
            return 200, {"carriers": ["X"]}
        t0 = time.time()
        self.assertTrue(j.start("nearby", slow))
        self.assertLess(time.time() - t0, 0.5, "the handler is free at once")
        self.assertFalse(j.start("nearby", slow), "a second click while it runs starts nothing")
        self.assertEqual(j.get("nearby"), {"pending": True, "code": None, "result": None})
        go.set()
        self.assertEqual(wait(j, "nearby"), {"pending": False, "code": 200, "result": {"carriers": ["X"]}})
        self.assertEqual(len(runs), 1)

    def test_failure_is_an_answer(self):
        j = jobs.Jobs()

        def broken():
            raise RuntimeError("boom")
        j.start("lookup-ABC-123", broken)
        self.assertEqual(wait(j, "lookup-ABC-123")["code"], 500)

    def test_old_answers_go(self):
        now = [1000.0]
        j = jobs.Jobs(clock=lambda: now[0])
        j.start("nearby", lambda: (200, {}))
        wait(j, "nearby")
        now[0] += jobs.KEEP_S + 1
        self.assertIsNone(j.get("nearby"))
        self.assertIsNone(j.get("never"))

    def test_handlers_use_jobs(self):
        with open(os.path.join(FIS, "fis", "server.py"), encoding="utf-8") as f:
            src = f.read()
        for key in ('self._job("nearby", work)', 'self._job("jumpplan-online", work)',
                    'self._job("lookup-" + cs, work)', '"/api/jobs": Handler._get_jobs'):
            self.assertIn(key, src)
        for name in ("carrier.js", "ship.js"):
            with open(os.path.join(FIS, "web", "js", "views", name), encoding="utf-8") as f:
                self.assertNotIn('postJSON("/api/carriers/nearby"', f.read(), name)


if __name__ == "__main__":
    unittest.main()
