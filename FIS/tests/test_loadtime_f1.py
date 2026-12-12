# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Load time F1 (5.4): the archive keeps a journal line through one compiled
filter instead of 148 ``in`` tests. The verdicts and the events read must be
the same as with the old ``any()``, which is kept here as the reference."""

import json
import os
import shutil
import tempfile
import unittest

from fis import fleet
from fis.fleet import EVENTS, Archive

NL = b"\r\n"


def old_seen_only(compact):
    """The filter before F1, verbatim: a line no needle is found in."""
    return not any(n in compact for n in fleet._NEEDLES)


def new_seen_only(compact):
    """The filter since F1, as ``Archive._read_from`` uses it."""
    return fleet._KEEP.search(compact) is None


class _OldKeep:
    """Stands in for ``fleet._KEEP`` and answers with the old ``any()``."""

    @staticmethod
    def search(compact):
        return None if old_seen_only(compact) else True


def compact_of(raw):
    """The compaction ``_read_from`` applies before the filter."""
    return raw.replace(b" ", b"")


def corpus():
    """Journal lines: every kept event, near misses, prefixes, other events,
    spacing variants and odd keys."""
    ts = '"timestamp":"2026-12-12T10:00:00Z"'
    names = set(EVENTS)
    for e in EVENTS:
        names.update({e + "X", e + "s", e[:-1], e[1:], e.lower(), e.upper(), "X" + e, e + "_Done"})
    names.update({"Music", "ReceiveText", "Fileheader", "Status", "FSDTarget", "Shutdown", "NavRoute",
                  "CrimeVictim", "BountyHunter", "PayFinesX", "", "FSD Jump", "Fuel Scoop"})
    lines = []
    for n in sorted(names):
        lines.append(('{%s,"event":"%s"}' % (ts, n)).encode())
        lines.append(('{ %s, "event":"%s", "A":1 }' % (ts, n)).encode())
        lines.append(('{ %s, "event" : "%s" }' % (ts, n)).encode())
        lines.append(('{ %s,  "event":  "%s"  }' % (ts, n)).encode())
        lines.append(('{%s,"event":"%s ","x":2}' % (ts, n)).encode())
        lines.append(('{%s,"Event":"%s"}' % (ts, n)).encode())
        lines.append(('{%s,"event":"Music","Note":"\\"event\\":\\"%s\\""}' % (ts, n)).encode())
        lines.append(('{%s,"event":"Music","Text":"\\"event\\":\\"%s\\""}' % (ts, n)).encode().replace(b'\\"', b'"'))
        lines.append(('{%s,"event":"%s"' % (ts, n)).encode())             # cut line
    lines += [b"", b"{}", b'"event"', b'"event":"', b'{"event":""}', b"\xff\xfe\"event\":\"Scan\"",
              b'{"event":"Scan\xc3\xa4"}', b'{"event":"\xc3\xa4Scan"}']
    return lines


class LoadTimeF1Test(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_filter_is_compiled_once(self):
        self.assertTrue(hasattr(fleet._KEEP, "search"))
        self.assertEqual(len(fleet._NEEDLES), len(EVENTS))

    def test_verdicts_equal_old_any(self):
        lines = corpus()
        self.assertGreater(len(lines), 1000)
        kept = 0
        for raw in lines:
            c = compact_of(raw)
            self.assertEqual(new_seen_only(c), old_seen_only(c), raw)
            kept += not old_seen_only(c)
        self.assertGreater(kept, len(set(EVENTS)))          # both verdicts are in the corpus
        self.assertLess(kept, len(lines))

    def test_every_event_kept_and_misses_not(self):
        for e in EVENTS:
            self.assertFalse(new_seen_only(compact_of(('{"event": "%s"}' % e).encode())), e)
        for e in ("Music", "FSDJumpX", "Scans", "Loadou", "CarrierJumpX"):
            if e not in EVENTS:
                self.assertTrue(new_seen_only(compact_of(('{"event":"%s"}' % e).encode())), e)

    def journal(self):
        """An invented journal: kept events, dropped ones, crime words,
        spacing as the game writes it, and a last line still being written."""
        rows = [("Fileheader", {"part": 1}), ("Commander", {"FID": "F7", "Name": "Test"}),
                ("LoadGame", {"FID": "F7", "Commander": "Test", "Credits": 1000, "ShipID": 3, "Ship": "dolphin"}),
                ("Music", {"MusicTrack": "Exploration"}), ("FSDJump", {"StarSystem": "Sol", "StarPos": [0, 0, 0],
                                                                       "SystemAddress": 10477373803}),
                ("FSDTarget", {"Name": "Achenar"}), ("Scan", {"BodyName": "Sol 3", "ScanType": "Detailed"}),
                ("CrimeVictim", {"Offender": "x", "CrimeType": "assault"}),
                ("CommitCrime", {"CrimeType": "speeding", "Fine": 400}),
                ("NewNotorietyEvent", {"Level": 1}), ("ReceiveText", {"Message": '"event":"Loadout"'}),
                ("Loadout", {"Ship": "dolphin", "ShipID": 3, "Modules": []}),
                ("MiningRefined", {"Type": "painite"}), ("FSDJumpX", {}), ("Docked", {"StationName": "Abe"})]
        data = b""
        for i, (ev, kw) in enumerate(rows):
            body = json.dumps(dict({"timestamp": "2026-12-12T10:%02d:00Z" % i, "event": ev}, **kw))
            data += body.encode() + NL
        data += b'{ "timestamp":"2026-12-12T11:00:00Z", "event":"Loadout", "Ship"'    # being written
        path = os.path.join(self.dir, "Journal.2026-12-12T100000.01.log")
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_read_from_equal_old_vs_new(self):
        path = self.journal()
        new = Archive._read_from(path, 0, None)
        real = fleet._KEEP
        fleet._KEEP = _OldKeep()
        try:
            old = Archive._read_from(path, 0, None)
        finally:
            fleet._KEEP = real
        self.assertEqual(new, old)
        self.assertEqual(Archive._read(path), old[0])
        names = [e["event"] for e in new[0]]
        self.assertIn("Loadout", names)
        self.assertIn("CommitCrime", names)
        self.assertNotIn("Music", names)
        self.assertNotIn("FSDJumpX", names)


if __name__ == "__main__":
    unittest.main()
