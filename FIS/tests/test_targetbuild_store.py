# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD T1: the user file FIS/target_builds.json and its store."""
import glob
import json
import os
import tempfile
import unittest
from unittest import mock

from fis import targetbuild, userfile
from tests import test_userfiles


def _entry(name="Test Hawk (PvE)"):
    return {"name": name, "pasted_at": 1.0, "ship": "hawk", "export": {"name": name}}


class TargetStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, targetbuild.FILE)
        self.store = targetbuild.TargetStore(self.path)

    def test_unwritable_entry_leaves_the_store_untouched(self):
        self.store.set("F1", 7, _entry())
        before = open(self.path, "rb").read()
        for bad in (float("nan"), float("inf"), "\ud800"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    self.store.set("F1", 8, dict(_entry("Bad"), export={"x": bad}))
                with self.assertRaises(ValueError):
                    self.store.set("F1", 7, dict(_entry("Bad"), export={"x": bad}))
                self.assertEqual(list(self.store.get("F1")), ["7"])
                self.assertEqual(self.store.get("F1")["7"]["name"], "Test Hawk (PvE)")
                self.assertEqual(open(self.path, "rb").read(), before)
                self.assertEqual(glob.glob(self.path + "*"), [self.path], "no .tmp left")
        self.store.set("F1", 8, _entry("Fine"))
        self.assertEqual(sorted(self.store.get("F1")), ["7", "8"])

    def test_failed_write_rolls_back_and_leaves_no_tmp(self):
        self.store.set("F1", 7, _entry())
        with mock.patch("fis.favourites._replace", side_effect=PermissionError("locked")):
            with self.assertRaises(OSError):
                self.store.set("F1", 7, _entry("New"))
            with self.assertRaises(OSError):
                self.store.remove("F1", 7)
        self.assertEqual(self.store.get("F1")["7"]["name"], "Test Hawk (PvE)")
        self.assertEqual(glob.glob(self.path + "*"), [self.path])

    def test_max_bytes(self):
        self.assertEqual(targetbuild.MAX_BYTES, 524288)

    def test_set_get_replace_remove(self):
        self.store.set("F1", 7, _entry())
        self.assertEqual(self.store.get("F1")["7"]["name"], "Test Hawk (PvE)")
        self.store.set("F1", 7, _entry("Test Hawk (PvP)"))
        got = self.store.get("F1")
        self.assertEqual(list(got), ["7"])
        self.assertEqual(got["7"]["name"], "Test Hawk (PvP)")
        got["7"]["name"] = "changed"                       # a copy
        self.assertEqual(self.store.get("F1")["7"]["name"], "Test Hawk (PvP)")
        self.assertIsNotNone(self.store.mtime())
        self.assertTrue(self.store.remove("F1", 7))
        self.assertEqual(self.store.get("F1"), {})
        self.assertFalse(self.store.remove("F1", 7))

    def test_per_commander(self):
        self.store.set("F1", 7, _entry())
        self.assertEqual(self.store.get("F2"), {})
        self.store.set("../x", 3, _entry("Odd"))
        self.assertEqual(self.store.get("_")["3"]["name"], "Odd")
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["commanders"]), ["F1", "_"])

    def test_atomic_and_bad_file_kept_aside(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(self.store.get("F1"), {})
        self.assertEqual(len(glob.glob(self.path + ".bad*")), 1)
        self.assertFalse(os.path.exists(self.path))
        self.store.set("F1", 7, _entry())
        self.assertFalse(os.path.exists(self.path + ".tmp"))
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], 1)

    def test_wrong_layout_kept_aside(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("[1, 2]")
        self.assertEqual(self.store.get("F1"), {})
        self.assertEqual(len(glob.glob(self.path + ".bad*")), 1)

    def test_hand_edited_values_kept_aside(self):
        for bad in ({"version": 1, "commanders": {"F1": [1]}},
                    {"version": 1, "commanders": {"F1": {"ships": {"7": "x"}}}},
                    {"version": 1, "commanders": {"F1": {"ships": [1]}}}):
            with self.subTest(bad=bad):
                for f in glob.glob(self.path + ".bad*"):
                    os.remove(f)
                with open(self.path, "w", encoding="utf-8") as fh:
                    json.dump(bad, fh)
                store = targetbuild.TargetStore(self.path)
                self.assertEqual(store.get("F1"), {})
                self.assertEqual(len(glob.glob(self.path + ".bad*")), 1)
                self.assertFalse(os.path.exists(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "commanders": {"F1": {}, "F2": {"ships": {"7": _entry()}}}}, fh)
        store = targetbuild.TargetStore(self.path)
        self.assertEqual(list(store.get("F2")), ["7"])
        self.assertEqual(store.get("F1"), {})

    def test_unreadable_file_is_busy_and_untouched(self):
        self.store.set("F1", 7, _entry())
        with open(self.path, "rb") as fh:
            before = fh.read()
        other = targetbuild.TargetStore(self.path)
        with mock.patch("builtins.open", side_effect=PermissionError("locked")):
            with self.assertRaises(userfile.FileBusy):
                other.get("F1")
            with self.assertRaises(userfile.FileBusy):
                other.set("F1", 8, _entry())
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual(glob.glob(self.path + ".bad*"), [])

    def test_replace_retry_on_permission_error(self):
        real = os.replace
        calls = []

        def flaky(a, b):
            calls.append(1)
            if len(calls) <= 2:
                raise PermissionError("busy")
            real(a, b)
        with mock.patch("os.replace", flaky), mock.patch("time.sleep"):
            self.store.set("F1", 7, _entry())
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.store.get("F1")["7"]["name"], "Test Hawk (PvE)")

    def test_user_file_registered(self):
        self.assertIn("target_builds.json", test_userfiles.fis_user_files())
        # the git-ignore (.json, .tmp, .bad) and README checks of the same list
        # run in test_userfiles; it covers this name now that it is listed


if __name__ == "__main__":
    unittest.main()
