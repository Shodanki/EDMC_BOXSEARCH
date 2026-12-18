# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD (5.4): the API - GET, paste, remove, the engineers trip. Invented journal, no personal data."""

import copy
import glob
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from fis import server
from fis import targetbuild as tb
from fis.data import Database
from fis.server import App, make_server
from tests import fixtures as fx
from tests import targetbuild_fixture as tf
from tests.test_api import fed_tracker, make_cfg
from tests.test_loadtime_f2 import FILE, _Held

FID = "F7"
HEADERS = {"Content-Type": "application/json", "X-FIS-Settings": "1"}


def _e(ts, ev, **kw):
    return dict({"timestamp": "2026-12-01T%sZ" % ts, "event": ev}, **kw)


def journal(loadout):
    return [
        _e("09:00:00", "Fileheader", gameversion="4.2", part=1),
        _e("09:00:01", "Commander", FID=FID, Name="Tester"),
        _e("09:00:02", "Materials", Raw=[{"Name": "sulphur", "Count": 3}], Encoded=[],
           Manufactured=[{"Name": "conductivecomponents", "Name_Localised": "Conductive Components", "Count": 2}]),
        _e("09:00:03", "LoadGame", FID=FID, Commander="Tester", Ship=loadout["Ship"], ShipID=7,
           ShipName="TEST", ShipIdent="TS-01", Credits=5000000, FuelLevel=10.0, FuelCapacity=16.0),
        _e("09:00:05", "EngineerProgress", Engineers=[
            {"Engineer": "Test Engineer A", "EngineerID": 300100, "Progress": "Unlocked", "Rank": 5}]),
        _e("09:10:00", "EngineerCraft", Engineer="Test Engineer A", EngineerID=300100,
           BlueprintName="PowerPlant_Boosted", Level=3, Quality=1.0, Slot="PowerPlant",
           Module="int_powerplant_size5_class5", Ingredients=[]),
        dict(loadout),
    ]


class _Srv:
    def __init__(self, loadout=None):
        self.tmp = tempfile.mkdtemp(prefix="fis-tb-")
        self.loadout = copy.deepcopy(loadout or tf.LOADOUT)
        self.write(journal(self.loadout))
        db = fx.make_db(os.path.join(self.tmp, "db.sqlite"))
        cfg = make_cfg(db, self.tmp)
        cfg.edmc_config = os.path.join(self.tmp, "no-config.toml")
        cfg.ini_path = os.path.join(self.tmp, "fis.ini")
        cfg.lan, cfg.token = False, ""
        self.app = App(cfg, live=fed_tracker(self.tmp), db=Database(db))
        self.srv = make_server(self.app, host="127.0.0.1", port=0)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.path = os.path.join(self.tmp, "target_builds.json")

    def write(self, events):
        with open(os.path.join(self.tmp, FILE), "w", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\r\n")

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, path, body=None, headers=HEADERS, raw=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(self.base + path, data=data, method="POST" if data is not None else "GET",
                                     headers=dict(headers) if data is not None else {})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"{}")

    def paste(self, text, **kw):
        return self.call("/api/targetbuild", {"text": text}, **kw)

    def file(self):
        with open(self.path, "rb") as fh:
            return fh.read()


class _Case(unittest.TestCase):
    def setUp(self):
        self.s = _Srv()
        self.addCleanup(self.s.close)


class TestBasics(_Case):
    def test_empty_and_no_target(self):
        code, out = self.s.call("/api/targetbuild")
        self.assertEqual(code, 200)
        self.assertIsNone(out["target"])
        self.assertEqual((out["rows"], out["materials"], out["engineers"], out["others"]), ([], [], [], []))
        self.assertEqual((out["ship"]["id"], out["ship"]["type"]), (7, "smallcombat01_nx"))
        self.assertTrue(out["estimate"])
        self.assertEqual(out["stats"]["loadout"], {"MaxJumpRange": None, "UnladenMass": None})
        bare = _Srv()
        self.addCleanup(bare.close)
        bare.write(journal(tf.LOADOUT)[:-1])                     # a journal without a Loadout
        bare.app.archive.refresh(force=True)
        self.assertEqual(bare.call("/api/targetbuild"), (200, {"empty": True}))

    def test_paste_compare_replace_remove(self):
        code, out = self.s.paste(tf.text())
        self.assertEqual(code, 200)
        self.assertEqual(out["target"]["name"], "Test Hawk (PvE)")
        self.assertEqual(out["counts"]["unchecked"], 1)
        self.assertTrue(out["target"]["link"].startswith("https://coriolis.io/"))
        self.assertTrue(out["materials"] and out["engineers"], "the open steps have materials and engineers")
        self.assertEqual(out["stats"]["coriolis"]["unladenMass"], 350.0)
        with open(self.s.path, encoding="utf-8") as fh:
            ships = json.load(fh)["commanders"][FID]["ships"]
        self.assertEqual(list(ships), ["7"])
        self.assertEqual(self.s.call("/api/targetbuild")[1]["target"]["name"], "Test Hawk (PvE)")
        other = copy.deepcopy(tf.EXPORT)
        other["name"] = "Test Hawk B"
        self.assertEqual(self.s.paste(tf.text(other))[1]["target"]["name"], "Test Hawk B")
        with open(self.s.path, encoding="utf-8") as fh:
            self.assertEqual(list(json.load(fh)["commanders"][FID]["ships"]), ["7"], "replaced, not added")
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 99})[1]["removed"], False)
        code, out = self.s.call("/api/targetbuild/remove", {"ship_id": 7})
        self.assertEqual((code, out["removed"]), (200, True))
        self.assertIsNone(self.s.call("/api/targetbuild")[1]["target"])
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": "x"})[0], 400)
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": True})[0], 400)

    def test_others_list_targets_of_other_ships(self):
        self.s.app.target_builds.set(FID, 3, {"name": "Elsewhere", "pasted_at": 1, "ship": "cobramkiii",
                                              "export": tf.EXPORT})
        out = self.s.call("/api/targetbuild")[1]
        self.assertEqual([(o["id"], o["target_name"]) for o in out["others"]], [(3, "Elsewhere")])
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 3})[1]["others"], [])

    def test_a_target_of_another_ship_type_is_no_target(self):
        self.s.app.target_builds.set(FID, 7, {"name": "Old Kestrel", "pasted_at": 1, "ship": "kestrelmkii",
                                              "export": tf.EXPORT})
        out = self.s.call("/api/targetbuild")[1]
        self.assertIsNone(out["target"])
        self.assertTrue(out["target_other_ship"])
        self.assertNotIn("target_unreadable", out)
        self.assertEqual((out["rows"], out["materials"], out["engineers"]), ([], [], []))
        trip = self.s.call("/api/engineers?target=1")[1]["target_trip"]
        self.assertEqual((trip["legs"], trip["open"]), ([], []))
        self.assertEqual(self.s.paste(tf.text())[1]["target"]["name"], "Test Hawk (PvE)")
        self.assertNotIn("target_other_ship", self.s.call("/api/targetbuild")[1])

    def test_others_skip_a_target_of_a_sold_ship(self):
        fl = {"ships": [{"id": 3, "type": "python", "name": "NEW", "type_name": "Python"},
                        {"id": 4, "type": "cobramkiii", "name": "C", "type_name": "Cobra Mk III"}]}
        saved = {"3": {"name": "Old Kestrel", "ship": "kestrelmkii"}, "4": {"name": "Cobra T", "ship": "cobramkiii"},
                 "5": {"name": "Unknown", "ship": "hawk"}}
        self.assertEqual([(o["id"], o["target_name"]) for o in tb._others(saved, fl, 7)],
                         [(4, "Cobra T"), (5, "Unknown")])

    def test_deeply_nested_body_is_400(self):
        raw = b"[" * 200000 + b"]" * 200000                      # within the 1 MiB limit of the paste
        self.assertEqual(self.s.call("/api/targetbuild", raw=raw)[0], 400)
        raw = b'{"a":' * 150000 + b"1" + b"}" * 150000
        self.assertEqual(self.s.call("/api/targetbuild", raw=raw)[0], 400)
        self.assertFalse(os.path.exists(self.s.path))

    def test_event_parts_read_the_events_inside_the_memo(self):
        class Arch:
            inside = False
            reads = []

            def events(self):
                self.reads.append(self.inside)
                return []

            def memo(self, name, build, clone=None):
                self.inside = True
                try:
                    return build()
                finally:
                    self.inside = False
        a = Arch()
        parts = tb._event_parts(a)
        self.assertEqual(set(parts), {"scan", "have", "known", "history"})
        self.assertEqual(a.reads, [True, True, True], "the state key first, then the events (F4)")

    def test_stored_modules_on_the_carrier_are_marked(self):
        stored = [{"item": "hpt_multicannon_turret_small", "eng": None, "system": "Test Alpha",
                   "market": 3700000001}, {"item": "int_sensors_size2_class5", "eng": None, "system": "Test Beta",
                                           "market": 555}]
        with mock.patch("fis.equipment.stored_now", return_value=stored), \
                mock.patch.object(type(self.s.app.archive), "carrier",
                                  return_value={"stats": {"CarrierID": 3700000001}}):
            lo = copy.deepcopy(tf.LOADOUT)
            lo["Modules"] = [m for m in lo["Modules"] if m["Slot"] not in ("SmallHardpoint1", "Radar")]
            self.s.write(journal(lo))
            self.s.app.archive.refresh(force=True)
            out = self.s.paste(tf.text())[1]
        where = {r["target"]: r["stored"]["where"] for r in out["rows"] if r.get("stored")}
        self.assertEqual(sorted(where.values()), ["carrier", "station"])


class TestPaste(_Case):
    def test_paste_size_bom_wrong_ship_and_schema(self):
        pad = copy.deepcopy(tf.EXPORT)
        pad["pad"] = [""] * (160 * 1024)                     # 3 bytes each: about 480 KiB, two quotes each
        text = json.dumps(pad, separators=(",", ":"))
        self.assertLess(len(text.encode()), tb.MAX_BYTES)
        self.assertGreater(len(json.dumps({"text": text}).encode()), tb.MAX_BYTES, "over 512 KiB after escaping")
        self.assertLess(len(json.dumps({"text": text}).encode()), server._POST_LIMITS["/api/targetbuild"])
        self.assertEqual(server._POST_LIMITS["/api/targetbuild"], 2 * tb.MAX_BYTES + 4096)
        self.assertEqual(self.s.paste(text)[0], 200)
        before = self.s.file()
        code, out = self.s.paste(text + " " * (tb.MAX_BYTES + 1 - len(text.encode())))
        self.assertEqual((code, out["code"]), (400, "too_large"))
        over = b'{"text": "' + b"a" * (server._POST_LIMITS["/api/targetbuild"] + 1000) + b'"}'
        self.assertEqual(self.s.call("/api/targetbuild", raw=over)[0], 400)
        self.assertEqual(self.s.call("/api/targetbuild", raw=b'{"text": "\xff"}')[1]["code"], "not_json")
        self.assertEqual(self.s.file(), before, "nothing written by the refused pastes")
        self.assertEqual(self.s.paste("\ufeff" + tf.text())[0], 200)
        self.assertEqual(self.s.paste("  \n" + tf.text())[0], 200)
        edsy = copy.deepcopy(tf.EXPORT)
        edsy["$schema"] = "https://edsy.org/schemas/loadout.json"
        self.assertEqual(self.s.paste(tf.text(edsy))[1]["code"], "not_coriolis")
        self.assertEqual(self.s.paste("not json")[1]["code"], "not_json")
        self.assertEqual(self.s.call("/api/targetbuild", {"text": 5})[1]["code"], "not_json")
        unknown = copy.deepcopy(tf.EXPORT)
        unknown["ship"] = "Testship Mk IX"
        self.assertEqual(self.s.paste(tf.text(unknown))[1]["code"], "unknown_ship")
        os.remove(self.s.path)
        wrong = _Srv(dict(tf.LOADOUT, Ship="mandalay"))
        self.addCleanup(wrong.close)
        code, out = wrong.paste(tf.text())
        self.assertEqual((code, out["code"]), (400, "wrong_ship"))
        self.assertFalse(os.path.exists(wrong.path), "nothing written")
        nothing = _Srv()
        self.addCleanup(nothing.close)
        nothing.write(journal(tf.LOADOUT)[:-1])
        nothing.app.archive.refresh(force=True)
        self.assertEqual(nothing.paste(tf.text())[1]["code"], "no_ship")
        self.assertFalse(os.path.exists(nothing.path))

    def test_poisoned_pastes_are_refused_and_nothing_is_left(self):
        base = tf.text()[:-1]
        for bad in (', "bad": Infinity}', ', "bad": -Infinity}', ', "bad": NaN}', ', "bad": 1e999}',
                    ', "bad": "\\ud800"}', ', "bad": ["\\udfff"]}'):
            with self.subTest(bad=bad):
                code, out = self.s.paste(base + bad)
                self.assertEqual((code, out["code"]), (400, "not_json"))
                self.assertFalse(os.path.exists(self.s.path))
                self.assertEqual(glob.glob(self.s.path + "*"), [], "no file, no .tmp")
        self.assertEqual(self.s.paste(tf.text())[0], 200, "a later valid paste still works")
        self.assertEqual(self.s.call("/api/targetbuild")[1]["target"]["name"], "Test Hawk (PvE)")

    def test_write_errors_answer_500_and_keep_the_state(self):
        with mock.patch("fis.favourites._replace", side_effect=PermissionError("locked")):
            code, out = self.s.paste(tf.text())
        self.assertEqual((code, out["error"]), (500, "could not write the target build"))
        self.assertIsNone(self.s.call("/api/targetbuild")[1]["target"], "what is not on disk is not shown")
        self.assertEqual(self.s.paste(tf.text())[0], 200)

    def test_unreadable_stored_export(self):
        self.s.app.target_builds.set(FID, 7, {"name": "Broken", "pasted_at": 1, "ship": "smallcombat01_nx",
                                              "export": {"$schema": "https://coriolis.io/schemas/x"}})
        out = self.s.call("/api/targetbuild")[1]
        self.assertTrue(out["target_unreadable"])
        self.assertIsNone(out["target"])
        self.assertNotIn("target_unreadable", self.s.paste(tf.text())[1])

    def test_archive_loading_message_is_not_about_the_commander(self):
        held = _Held(self.s.app.archive)
        try:
            out = self.s.paste(tf.text())[1]
            self.assertNotIn("commander", out["error"])
            self.assertEqual(out["reason"], "archive")
        finally:
            held.done()

    def test_own_ship_names_resolve(self):
        own = copy.deepcopy(tf.EXPORT)
        own["ship"] = "Testship Mk IX"
        self.s.write(journal(tf.LOADOUT) + [_e("12:30:00", "ShipyardSwap", ShipType="smallcombat01_nx",
                                               ShipType_Localised="Testship Mk IX", ShipID=7)])
        self.s.app.archive.refresh(force=True)
        self.assertEqual(self.s.paste(tf.text(own))[0], 200)

    def test_write_guard(self):
        bare = {"Content-Type": "application/json"}
        self.assertEqual(self.s.paste(tf.text(), headers=bare)[0], 403)
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 7}, headers=bare)[0], 403)
        self.assertEqual(self.s.paste(tf.text(), headers=dict(HEADERS, Origin="http://evil.test"))[0], 403)
        self.assertEqual(self.s.paste(tf.text(), headers=dict(HEADERS, Host="evil.test"))[0], 403)
        self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 7},
                                     headers=dict(HEADERS, Host="evil.test"))[0], 403)
        self.assertFalse(os.path.exists(self.s.path))

    def test_busy_file_answers_503(self):
        self.assertEqual(self.s.paste(tf.text())[0], 200)
        before = self.s.file()
        with mock.patch("fis.userfile.read_json", side_effect=tb.userfile.FileBusy("target_builds.json")):
            self.s.app.target_builds._data = None
            self.assertEqual(self.s.paste(tf.text())[0], 503)
            self.s.app.forget_target_build()
            self.assertEqual(self.s.call("/api/targetbuild")[0], 503)
            self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 7})[0], 503)
        self.assertEqual(self.s.file(), before)


class TestPending(_Case):
    def test_pending_while_journals_read(self):
        self.assertIn("/api/targetbuild", server._COMMANDER_POSTS)
        self.assertIn("/api/targetbuild/remove", server._COMMANDER_POSTS)
        self.assertIn("/api/targetbuild", server._ARCHIVE_ROUTES)
        held = _Held(self.s.app.archive)
        try:
            self.assertEqual(self.s.call("/api/targetbuild"), (200, {"pending": True, "reason": "archive"}))
            code, out = self.s.paste(tf.text())
            self.assertEqual((code, out.get("pending")), (409, True))
            self.assertEqual(self.s.call("/api/targetbuild/remove", {"ship_id": 7})[0], 409)
            self.assertFalse(os.path.exists(self.s.path))
        finally:
            held.done()


class TestCache(_Case):
    def test_cache_key(self):
        calls = []
        real = tb.build

        def counting(*a, **kw):
            calls.append(1)
            return real(*a, **kw)
        with mock.patch.object(tb, "build", counting):
            self.s.paste(tf.text())
            n = len(calls)
            first = self.s.call("/api/targetbuild")[1]
            self.assertEqual(len(calls), n, "the paste's own answer is the cached one")
            self.s.call("/api/targetbuild")
            self.assertEqual(len(calls), n)
            os.utime(self.s.path, (1, 1_900_000_000))                       # a new mtime
            self.s.call("/api/targetbuild")
            self.assertEqual(len(calls), n + 1)
            self.s.write(journal(tf.LOADOUT) + [_e("13:00:00", "MaterialCollected", Category="Raw", Name="sulphur", Count=1)])
            self.s.app.archive.refresh(force=True)                          # one more journal line: rev + 1
            second = self.s.call("/api/targetbuild")[1]
            self.assertEqual(len(calls), n + 2)
        self.assertEqual(first, second)
        fresh = real(self.s.app.archive, self.s.app.cfg.journal_dir, self.s.app.target_builds.get(FID), 0.0)
        self.assertEqual(second, json.loads(json.dumps(fresh)), "the cached answer is the uncached one")


class TestEngineers(_Case):
    def test_engineers_target_trip(self):
        plain = self.s.call("/api/engineers")[1]
        self.assertNotIn("target_trip", plain)
        self.assertEqual(self.s.call("/api/engineers?target=0")[1], plain)
        self.s.paste(tf.text())
        self.assertEqual(self.s.call("/api/engineers")[1], plain, "without target the answer is unchanged")
        out = self.s.call("/api/engineers?target=1")[1]
        self.assertIn("target_trip", out)
        for key in plain:
            self.assertEqual(out[key], plain[key])
        trip = out["target_trip"]
        self.assertEqual(set(trip) >= {"stops", "legs", "open"}, True)
        tgt = self.s.call("/api/targetbuild")[1]
        in_person = [e["label"] for e in tgt["engineers"] if e["in_person"]]
        shown = [w for leg in trip["legs"] for w in leg["work"]] + trip["open"]
        self.assertEqual(sorted(shown), sorted(in_person), "only the in-person steps are planned")

    def test_trip_without_a_target_is_empty(self):
        trip = self.s.call("/api/engineers?target=1")[1]["target_trip"]
        self.assertEqual((trip["legs"], trip["open"]), ([], []))


class TestLargeBodyCaller(_Case):
    """Audit 15.12. I-01: a large body is only read for a caller who may write."""

    def _ask(self, path, header):
        import socket
        host, port = self.s.srv.server_address[:2]
        head = ("POST %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
                "Content-Length: 200000\r\n%s\r\n" % (path, port, header))
        with socket.create_connection((host, port), timeout=5) as sock:
            sock.sendall(head.encode() + b"{")                   # the rest of the 200 KB never comes
            try:
                return sock.recv(64)
            except (ConnectionResetError, ConnectionAbortedError):
                return b"reset"                                  # refused at once, before any read

    def test_refused_before_the_body_is_read(self):
        for path in ("/api/targetbuild", "/api/jumpplan/import"):
            with self.subTest(path=path):
                got = self._ask(path, "")                        # without X-FIS-Settings: a foreign page
                self.assertTrue(got == b"reset" or got.startswith(b"HTTP/1.0 403")
                                or got.startswith(b"HTTP/1.1 403"), got)

    def test_page_caller_still_read(self):
        import socket
        with self.assertRaises(socket.timeout):                  # the server waits for the body as before
            self._ask("/api/targetbuild", "X-FIS-Settings: 1\r\n")


if __name__ == "__main__":
    unittest.main()
