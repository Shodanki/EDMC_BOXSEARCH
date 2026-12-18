# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PoC B2: one key bound to two actions of the same game context."""

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET

from fis import bindings

BINDS = """<?xml version="1.0" encoding="UTF-8" ?>
<Root PresetName="Mine" MajorVersion="4" MinorVersion="1">
  <YawAxisRaw><Binding Device="ThrustMasterTFlightHOTASX" Key="Joy_XAxis" /></YawAxisRaw>
  <MouseSensitivity Value="1.0" />
  <LandingGearToggle>
    <Primary Device="Keyboard" Key="Key_L" />
    <Secondary Device="{NoDevice}" Key="" />
  </LandingGearToggle>
  <ToggleCargoScoop>
    <Primary Device="Keyboard" Key="Key_Home" />
    <Secondary Device="Keyboard" Key="Key_L" />
  </ToggleCargoScoop>
  <CamZoomIn>
    <Primary Device="Keyboard" Key="Key_L" />
    <Secondary Device="{NoDevice}" Key="" />
  </CamZoomIn>
  <ShipSpotLightToggle>
    <Primary Device="Keyboard" Key="Key_L"><Modifier Device="Keyboard" Key="Key_LeftShift" /></Primary>
    <Secondary Device="{NoDevice}" Key="" />
  </ShipSpotLightToggle>
  <HumanoidToggleFlashlightButton>
    <Primary Device="Keyboard" Key="Key_L" />
    <Secondary Device="{NoDevice}" Key="" />
  </HumanoidToggleFlashlightButton>
</Root>
"""


class TestConflicts(unittest.TestCase):
    def test_same_context_only(self):
        found = bindings.conflicts(ET.fromstring(BINDS))
        self.assertEqual(len(found), 1, found)
        c = found[0]
        self.assertEqual(c["context"], "ship")
        self.assertEqual(c["keys"], "L")
        self.assertEqual(c["actions"], ["LandingGearToggle", "ToggleCargoScoop"])

    def test_contexts(self):
        self.assertEqual(bindings.context_of("CamZoomIn"), "map")
        self.assertEqual(bindings.context_of("HumanoidToggleFlashlightButton"), "foot")
        self.assertEqual(bindings.context_of("ExplorationFSSZoomIn"), "fss")
        self.assertEqual(bindings.context_of("LandingGearToggle"), "ship")
        self.assertEqual(bindings.conflicts(None), [])

    def test_read_with_conflicts(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "StartPreset.4.start"), "w", encoding="utf-8") as fh:
            fh.write("Mine\nMine\nMine\nMine\n")
        with open(os.path.join(d, "Mine.4.1.binds"), "w", encoding="utf-8") as fh:
            fh.write(BINDS)
        res = bindings.read_with_conflicts(d)
        self.assertEqual(len(res["conflicts"]), 1)
        self.assertEqual(res["conflicts"][0]["preset"], "Mine")
        self.assertIn("parts", res)
        self.assertIn("error", bindings.read_with_conflicts(tempfile.mkdtemp()))


if __name__ == "__main__":
    unittest.main()
