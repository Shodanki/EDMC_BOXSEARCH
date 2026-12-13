# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4 (audit S-B5): userfile.read_json / set_aside - a file that cannot be read
is left alone, a broken one is kept aside per time and never overwritten
(temp dirs only)."""

import builtins
import contextlib
import glob
import os
import tempfile
import unittest
from unittest import mock

from fis import userfile

_REAL_OPEN = builtins.open


@contextlib.contextmanager
def busy(path):
    """open() of `path` fails like a file locked by a scanner; others work."""
    def fake(file, *a, **kw):
        if os.path.abspath(str(file)) == os.path.abspath(path):
            raise PermissionError("locked")
        return _REAL_OPEN(file, *a, **kw)
    with mock.patch("builtins.open", side_effect=fake):
        yield


def snapshot(path):
    """bytes and mtime of a file - to prove that nothing touched it."""
    with _REAL_OPEN(path, "rb") as fh:
        return fh.read(), os.stat(path).st_mtime_ns


def is_dict(d):
    return isinstance(d, dict)


class TestUserFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "x.json")

    def _write(self, text, path=None):
        with open(path or self.path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_missing_is_none(self):
        self.assertIsNone(userfile.read_json(self.path, is_dict))

    def test_valid_is_returned(self):
        self._write('{"a": 1}')
        self.assertEqual(userfile.read_json(self.path, is_dict), {"a": 1})

    def test_busy_raises_and_keeps_the_file(self):
        self._write('{"a": 1}')
        before = snapshot(self.path)
        with busy(self.path):
            with self.assertRaises(userfile.FileBusy):
                userfile.read_json(self.path, is_dict)
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(glob.glob(self.path + ".bad*"), [])

    def test_broken_is_set_aside_with_utc_stamp(self):
        self._write("{not json")
        self.assertIsNone(userfile.read_json(self.path, is_dict, now=0))
        self.assertTrue(os.path.exists(self.path + ".bad-19700101T000000Z"))
        self.assertFalse(os.path.exists(self.path))

    def test_wrong_layout_and_bad_encoding_are_set_aside(self):
        self._write("[1, 2]")
        self.assertIsNone(userfile.read_json(self.path, is_dict, now=0))
        with _REAL_OPEN(self.path, "wb") as fh:
            fh.write(b"\xff\xfe{")
        self.assertIsNone(userfile.read_json(self.path, is_dict, now=0))
        self.assertEqual(len(glob.glob(self.path + ".bad-*")), 2)

    def test_second_failure_never_overwrites_the_first(self):
        self._write("{first")
        userfile.read_json(self.path, is_dict, now=0)
        self._write("{second")
        userfile.read_json(self.path, is_dict, now=0)
        first = self.path + ".bad-19700101T000000Z"
        with open(first, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "{first")
        with open(first + "-2", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "{second")

    def test_set_aside_failure_leaves_the_file(self):
        self._write("{x")
        with mock.patch("os.replace", side_effect=PermissionError):
            self.assertIsNone(userfile.set_aside(self.path, 0))
        self.assertTrue(os.path.exists(self.path))

    def test_broken_and_cannot_be_set_aside_is_busy(self):
        self._write("{x")
        with mock.patch("os.replace", side_effect=PermissionError):
            with self.assertRaises(userfile.FileBusy):
                userfile.read_json(self.path, is_dict, now=0)
        self.assertEqual(snapshot(self.path)[0], b"{x")


if __name__ == "__main__":
    unittest.main()
