# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PLANET keeps the body it showed (user 20.12.2026): flying past a planet
showed it, then PLANET sprang back to the last body landed on. Off a body
the last one shown stays until you come close to another."""

import unittest

from fis import displaysurface

SYS, OTHER = 3721001, 3721002


class _Model:
    def __init__(self):
        self.asked = []

    def build_surface(self, db, live, id64=None, body=None, archive=None, fid=None):
        self.asked.append((id64, body))
        st = (live or {}).get("status") or {}
        if not body:                    # the model's own choice: below you, else the last landed
            if st.get("body_name") and st.get("lat") is not None:
                return {"id64": (live.get("system") or {}).get("id64"), "body": st["body_name"], "here": True}
            return {"id64": OTHER, "body": "Landed Before 2", "here": False}
        return {"id64": id64, "body": body, "here": False}


class _App:
    def __init__(self):
        self.model = _Model()
        self.db = None
        self.archive = None

    def cached(self, key, sig, build):
        return build()


def _near(body):
    return {"system": {"id64": SYS}, "status": {"body_name": body, "lat": 12.5, "lon": -40.0, "alt": 900000}}


def _away():
    return {"system": {"id64": SYS}, "status": {"flags": 16}}


class ShownBodyTest(unittest.TestCase):
    def test_a_planet_flown_past_stays(self):
        app = _App()
        self.assertEqual(displaysurface.surface_answer(app, _near("Passed 1 d"))["body"], "Passed 1 d")
        out = displaysurface.surface_answer(app, _away())               # LeaveBody: no position in Status.json
        self.assertEqual(out["body"], "Passed 1 d")
        self.assertEqual(out["id64"], SYS)
        self.assertFalse(out["here"])

    def test_the_next_planet_takes_over(self):
        app = _App()
        displaysurface.surface_answer(app, _near("Passed 1 d"))
        displaysurface.surface_answer(app, _away())
        self.assertEqual(displaysurface.surface_answer(app, _near("Orbited 1 e"))["body"], "Orbited 1 e")
        self.assertEqual(displaysurface.surface_answer(app, _away())["body"], "Orbited 1 e")

    def test_after_a_start_the_model_chooses(self):
        app = _App()
        self.assertEqual(displaysurface.surface_answer(app, _away())["body"], "Landed Before 2")

    def test_a_body_asked_for_wins(self):
        app = _App()
        displaysurface.surface_answer(app, _near("Passed 1 d"))
        self.assertEqual(displaysurface.surface_answer(app, _away(), OTHER, "Asked 3")["body"], "Asked 3")


if __name__ == "__main__":
    unittest.main()
