<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# landingpad - third-party data

* **Project:** LandingPad, an EDMC plugin by **Bernd Gollesch** (bgol) -
  <https://github.com/bgol/LandingPad>
* **Licence:** GNU General Public License, version 2 or (at your option) any
  later version, "Copyright © 2018-2026 Bernd Gollesch" (its README) - full
  text in [`LICENSE`](LICENSE), unchanged. It must stay with these files.
  `__init__.py` stays under GPL-2.0-or-later; the rest of SHBOXSEARCH is
  MPL-2.0 without the notice of the MPL's Exhibit B, so the GPL is a
  Secondary License for it and both can be shipped together.
* **Revision:** tag `v2.6.0`, commit `3029c0a4c9eda80fc32da7aaa56f308463d2e7d6`
  (10.10.2026), read on 09.12.2026. SHA-256 of the files taken from:
  * `lpads/starport.py` `bfb510f2f2e382de0ce0a136a7c65881d8459ca6eef06118709849de372b56a8` - the pad pattern (`pad_list`) and the sector order (`pad_sectors`, `get_pad_coords`)
  * `lpads/fleetcarrier.py` `ec3ca7cf22a238e2cfbc69604155bc3a68cc39a93eb9eed7ad4d2930ca53401b` - the deck rectangles (`calc_values`) and the squadron carrier offset
  * `load.py` `d312f9fc37ef77c5941c838a1fa00a40ac68f60d1682ab42fa60fd96daa28595` - the starport types, the colonisation ship IDs and name, how a squadron carrier is told apart
  * `LICENSE` `ead06c5e9b243275923928f60659a759507ab7ce56abebdefbcf6fcd22dba96c` (shipped **unchanged**)
* **Derived and modified:** `__init__.py` `0b48e9de158a98adf527745e50d98f5592c7341a7c368a853223fc45fa28bcb1`
  holds only that data, as plain tuples and pure functions; bgol's drawing
  code, Tk, the overlay and the settings are not taken over. Nothing here
  reads files or goes to the network.
* **Game data:** pad numbers, station types and the layouts are Frontier
  Developments plc's; Frontier's own rule is that pads are numbered front to
  back, then clockwise.

Used by the FIS (`fis/pads.py`, SHIP view) to show where the pad granted by
DockingGranted lies. To update: compare the files above at a newer tag, carry
over changed data into `__init__.py`, and change revision and hashes here.
