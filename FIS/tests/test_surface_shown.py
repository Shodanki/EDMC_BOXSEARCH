# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PLANET keeps the body it showed (user 20.12.2026): flying past a planet
showed it, then PLANET sprang back to the last body landed on. Off a body
the last one you were close to stays until you come close to another.

26.12.2026: it still sprang back when PLANET was not open during the orbit, or
the FIS was started after it - only a request remembered the body. Now the live
state keeps it (LiveTracker, last_near), from Status.json and the journal."""

import json
import os
import tempfile
import unittest

from fis import displaysurface
from fis.live import LiveTracker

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


class _Hub:
    def publish(self, event, data):
        pass


def _ev(event, ts="2026-12-26T13:28:56Z", **more):
    return dict({"timestamp": ts, "event": event}, **more)


def _approach(body, sid=SYS):
    return _ev("ApproachBody", StarSystem="S", SystemAddress=sid, Body=body, BodyID=7)


class _Flight:
    """A LiveTracker fed as the game writes; answer() is what PLANET gets."""

    def __init__(self, folder=None):
        self.app, self.tr = _App(), LiveTracker(folder or tempfile.gettempdir(), _Hub())

    def start(self):
        self.tr.feed(_ev("Location", StarSystem="S", SystemAddress=SYS, StarPos=[0, 0, 0]))
        return self

    def near(self, body):
        self.tr.feed_status(_ev("Status", Flags=16, BodyName=body, Latitude=12.5, Longitude=-40.0,
                                Altitude=900000, PlanetRadius=1e6))

    def away(self):
        self.tr.feed_status(_ev("Status", Flags=16))

    def answer(self, *asked):
        return displaysurface.surface_answer(self.app, self.tr.snapshot(), *asked)


class ShownBodyTest(unittest.TestCase):
    def test_a_planet_flown_past_stays(self):
        f = _Flight().start()
        f.near("Passed 1 d")
        self.assertEqual(f.answer()["body"], "Passed 1 d")
        f.away()                                                        # LeaveBody: no position in Status.json
        out = f.answer()
        self.assertEqual(out["body"], "Passed 1 d")
        self.assertEqual(out["id64"], SYS)
        self.assertFalse(out["here"])

    def test_the_next_planet_takes_over(self):
        f = _Flight().start()
        f.near("Passed 1 d")
        f.away()
        f.near("Orbited 1 e")
        self.assertEqual(f.answer()["body"], "Orbited 1 e")
        f.away()
        self.assertEqual(f.answer()["body"], "Orbited 1 e")

    def test_an_orbit_nobody_watched_stays_too(self):
        """26.12.2026: another page was open during the orbit - PLANET was never asked."""
        f = _Flight().start()
        f.near("Orbited 1 e")
        f.away()
        self.assertEqual((f.answer()["id64"], f.answer()["body"]), (SYS, "Orbited 1 e"))

    def test_an_fis_started_after_the_orbit_knows_it_from_the_journal(self):
        lines = [_ev("Location", StarSystem="S", SystemAddress=SYS, StarPos=[0, 0, 0]),
                 _ev("Touchdown", SystemAddress=SYS, Body="Landed 1 a", BodyID=3, PlayerControlled=True),
                 _approach("Orbited 1 e"),
                 _ev("LeaveBody", SystemAddress=SYS, Body="Orbited 1 e", BodyID=7),
                 _ev("SAAScanComplete", SystemAddress=SYS, BodyName="Probed 1 f", BodyID=8)]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Journal.2026-12-26T134318.01.log"), "w", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(x) + "\n" for x in lines))
            f = _Flight(d)
            f.tr.prime()
            self.assertEqual(f.answer()["body"], "Orbited 1 e")          # probes from afar are no orbit

    def test_landing_after_an_orbit_takes_over(self):
        f = _Flight().start()
        f.tr.feed(_approach("Orbited 1 e"))
        f.tr.feed(_ev("Location", SystemAddress=OTHER, StarSystem="T", StarPos=[1, 0, 0], Body="Woke Up 4",
                      BodyID=4, BodyType="Planet", Latitude=1.0, Longitude=2.0))
        self.assertEqual((f.answer()["id64"], f.answer()["body"]), (OTHER, "Woke Up 4"))

    def test_after_a_start_the_model_chooses(self):
        self.assertEqual(_Flight().start().answer()["body"], "Landed Before 2")

    def test_a_body_asked_for_wins(self):
        f = _Flight().start()
        f.near("Passed 1 d")
        f.away()
        self.assertEqual(f.answer(OTHER, "Asked 3")["body"], "Asked 3")


if __name__ == "__main__":
    unittest.main()
