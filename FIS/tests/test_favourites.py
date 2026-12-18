# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""K2: carrier favourites - the store, the API and its locks (invented names)."""

import glob
import json
import os
import tempfile
import threading
import unittest
import urllib.error
from unittest import mock
import urllib.request

from fis import userfile
from fis.favourites import FavouriteStore, MAX_NOTE
from fis.server import App, Handler, make_server
from tests.test_api import _Base, fed_tracker
from tests.test_carriers import EVS
from tests.test_userfile import busy, snapshot


def _journal(d, fid="F7", name="Tester"):
    lines = [{"timestamp": "2026-11-01T09:00:00Z", "event": "Commander", "FID": fid, "Name": name}] + EVS
    with open(os.path.join(d, "Journal.2026-11-01T090000.01.log"), "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(x) + "\n" for x in lines))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "favourites.json")

    def test_star_note_unstar_per_commander(self):
        st = FavouriteStore(self.path)
        f = st.set_favourite("F1", "Q2W-3ER", True, note="tritium\nrun " + "x" * 300,
                             info={"system": "Test Beta", "ts": "2026-11-01T10:30:00Z", "pos": [1, 2, 3]})
        self.assertEqual(len(f["note"]), MAX_NOTE)
        self.assertNotIn("\n", f["note"])
        # another commander has their own list; a new store reads the file
        self.assertEqual(FavouriteStore(self.path).get("F2")["favourites"], {})
        got = FavouriteStore(self.path).get("F1")["favourites"]["Q2W-3ER"]
        self.assertEqual((got["system"], got["pos"]), ("Test Beta", [1, 2, 3]))
        self.assertIsNone(st.set_favourite("F1", "Q2W-3ER", False))
        self.assertEqual(FavouriteStore(self.path).get("F1")["favourites"], {})
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_save_retries_while_the_plugin_reads(self):
        """Final review M9: on Windows os.replace fails with PermissionError while the
        plugin (refuelguard) has the file open; the store tries again shortly."""
        from unittest import mock
        from fis import favourites as favmod
        real, calls = os.replace, []

        def busy(src, dst):
            calls.append(dst)
            if len(calls) <= 2:
                raise PermissionError(13, "The process cannot access the file", dst)
            return real(src, dst)
        st = FavouriteStore(self.path)
        with mock.patch.object(favmod.os, "replace", busy), mock.patch.object(favmod.time, "sleep", lambda s: None):
            st.set_favourite("F1", "Q2W-3ER", True, info={"system": "Test Beta", "pos": [1, 2, 3]})
        self.assertEqual(len(calls), 3)
        self.assertIn("Q2W-3ER", FavouriteStore(self.path).get("F1")["favourites"])

        def always(src, dst):
            raise PermissionError(13, "busy", dst)
        with mock.patch.object(favmod.os, "replace", always), mock.patch.object(favmod.time, "sleep", lambda s: None):
            with self.assertRaises(PermissionError):           # still busy: the old file stays, the error is told
                st.set_favourite("F1", "Q2W-3ER", False)
        self.assertIn("Q2W-3ER", FavouriteStore(self.path).get("F1")["favourites"])

    def test_bad_input(self):
        st = FavouriteStore(self.path)
        for cs in ("", "Q2W3ER", "../x", "q2w-3er"):
            with self.assertRaises(ValueError):
                st.set_favourite("F1", cs, True)

    def test_broken_file_is_kept_aside(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        st = FavouriteStore(self.path)
        self.assertEqual(st.get("F1")["favourites"], {})
        self.assertEqual(len(glob.glob(self.path + ".bad-*")), 1)
        self.assertFalse(os.path.exists(self.path))

    def test_busy_file_untouched_and_nothing_written(self):
        FavouriteStore(self.path).set_favourite("F1", "Q2W-3ER", True, note="keep")
        before = snapshot(self.path)
        fresh = FavouriteStore(self.path)
        with busy(self.path):
            with self.assertRaises(userfile.FileBusy):
                fresh.get("F1")
            with self.assertRaises(userfile.FileBusy):
                fresh.set_favourite("F1", "ABC-123", True)
        self.assertEqual(snapshot(self.path), before)
        self.assertEqual(os.listdir(self.d), ["favourites.json"], "no .tmp, no .bad")
        self.assertEqual(list(fresh.get("F1")["favourites"]), ["Q2W-3ER"], "nothing was cached as empty")

    def test_online_positions_newest_and_not_older_than_90_days(self):
        st = FavouriteStore(self.path)
        now = 1793577600.0
        row = {"callsign": "Q2W-3ER", "system": "A", "id64": 1, "pos": [1, 2, 3], "updated": "2026-11-01T10:00:00+00:00",
               "access": "All", "services": ["repair"]}
        self.assertEqual(st.note_online("F1", [row, dict(row, callsign="bad"),
                                               dict(row, callsign="OLD-111", updated="2026-05-01T00:00:00Z")], now=now), 1)
        on = FavouriteStore(self.path).get("F1")["online"]
        self.assertEqual(list(on), ["Q2W-3ER"])
        self.assertEqual((on["Q2W-3ER"]["ts"], on["Q2W-3ER"]["services"]), ("2026-11-01T10:00:00Z", ["repair"]))
        self.assertEqual(st.note_online("F1", [dict(row, system="Older", updated="2026-10-01T00:00:00Z")], now=now), 0)
        self.assertEqual(st.get("F1")["online"]["Q2W-3ER"]["system"], "A")
        st.note_online("F1", [], now=now + 100 * 86400)                     # 100 days on: it ages out
        self.assertEqual(st.get("F1")["online"], {})

    def test_position_only_moves_forward(self):
        st = FavouriteStore(self.path)
        st.set_favourite("F1", "Q2W-3ER", True, info={"system": "A", "ts": "2026-11-02T00:00:00Z"})
        self.assertFalse(st.remember_position("F1", "Q2W-3ER", {"system": "Old", "ts": "2026-11-01T00:00:00Z"}))
        self.assertTrue(st.remember_position("F1", "Q2W-3ER", {"system": "New", "ts": "2026-11-03T00:00:00Z"}))
        self.assertEqual(st.get("F1")["favourites"]["Q2W-3ER"]["system"], "New")


class TestApi(_Base):
    lan = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jd = tempfile.mkdtemp()
        _journal(cls.jd)
        cls.cfg.journal_dir = cls.jd
        cls.cfg.lan = cls.lan
        cls.cfg.token = "secret-token" if cls.lan else ""
        cls.app = App(cls.cfg, live=fed_tracker(cls.tmp), db=cls.db)
        cls.app.favourites = FavouriteStore(os.path.join(cls.jd, "favourites.json"))
        cls.srv = make_server(cls.app, host="127.0.0.1", port=0)
        cls.port = cls.srv.server_address[1]
        from fis import carriers
        cls._clock, carriers._clock = carriers._clock, lambda: 1793577600.0     # the fixtures' journal is fresh
        cls.base = "http://127.0.0.1:%d" % cls.port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.cfg.lan = False
        from fis import carriers
        carriers._clock = cls._clock

    def _post(self, body, headers):
        req = urllib.request.Request(self.base + "/api/carriers/favourite", data=json.dumps(body).encode(),
                                     headers=dict({"Content-Type": "application/json"}, **headers), method="POST")
        return urllib.request.urlopen(req, timeout=5)

    def _code(self, body, headers):
        try:
            with self._post(body, headers) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def _known(self, headers=None):
        req = urllib.request.Request(self.base + "/api/carriers/known", headers=headers or {})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())


class TestApiLocal(TestApi):
    def test_locks(self):
        star = {"callsign": "Q2W-3ER", "on": True}
        self.assertEqual(self._code(star, {}), 403)                                        # no header
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1", "Origin": "http://evil.example"}), 403)
        # DNS rebinding: a foreign name pointing at 127.0.0.1 - same "origin", wrong host
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1", "Host": "evil.example:%d" % self.port,
                                           "Origin": "http://evil.example:%d" % self.port}), 403)
        self.assertEqual(self._code({"callsign": "nope"}, {"X-FIS-Settings": "1"}), 400)

    def test_busy_file_answers_503_and_stays_untouched(self):
        hdr = {"X-FIS-Settings": "1", "Origin": self.base}
        self.assertEqual(self._code({"callsign": "Q2W-3ER", "on": True, "note": "keep"}, hdr), 200)
        path = self.app.favourites.path
        before = snapshot(path)
        self.app.favourites._data = None                        # as after a restart
        with busy(path):
            self.assertEqual(self._code({"callsign": "ABC-123", "on": True}, hdr), 503)
            with self.assertRaises(urllib.error.HTTPError) as got:
                self._known()
            got.exception.close()
            self.assertEqual(got.exception.code, 503)
        self.assertEqual(snapshot(path), before)
        self.assertEqual([i["callsign"] for i in self._known()["favourites"]], ["Q2W-3ER"])
        self.assertEqual(self._code({"callsign": "Q2W-3ER", "on": False}, hdr), 200)

    def test_star_and_list(self):
        k = self._known()
        self.assertEqual(k["commander"], "Tester")
        self.assertEqual([i["callsign"] for i in k["met"]], ["Q2W-3ER"])
        with self._post({"callsign": "Q2W-3ER", "on": True, "note": "gold run"},
                        {"X-FIS-Settings": "1", "Origin": self.base}) as r:
            self.assertTrue(json.loads(r.read())["favourite"])
        k = self._known()
        self.assertEqual([i["callsign"] for i in k["favourites"]], ["Q2W-3ER"])
        f = k["favourites"][0]
        self.assertEqual((f["note"], f["system"], f["favourite"], f["name"]), ("gold run", "Test Beta", True, "BLUE HERON"))
        self.assertEqual(k["met"], [])
        # a favourite the journal no longer has keeps its stored position
        stored = self.app.favourites.get("F7")["favourites"]["Q2W-3ER"]
        self.assertEqual(stored["system"], "Test Beta")
        # SYSTEM points of interest: the star travels with the system data
        out = self.app._with_favourites({"poi": [{"kind": "carrier", "name": "BLUE HERON Q2W-3ER"}]})
        self.assertTrue(out["poi"][0]["favourite"])
        # GALAXY: the star at the last known position
        with urllib.request.urlopen(self.base + "/api/galaxy", timeout=10) as r:
            fc = json.loads(r.read())["fav_carriers"]
        self.assertEqual([(f["callsign"], f["system"], f["x"]) for f in fc], [("Q2W-3ER", "Test Beta", 10.0)])
        with self._post({"callsign": "Q2W-3ER", "on": False}, {"X-FIS-Settings": "1"}) as r:
            self.assertFalse(json.loads(r.read())["favourite"])


class TestMarketSnapshot(TestApi):
    def test_k3_market_of_a_visited_carrier(self):
        from tests.test_visiting import TRIT, GOLD, _market
        m = _market(4711, [TRIT, GOLD])
        m["StationName"], m["timestamp"] = "Q2W-3ER", "2026-11-01T12:00:30Z"
        with open(os.path.join(self.jd, "Market.json"), "w", encoding="utf-8") as fh:
            json.dump(m, fh)
        docked = {"status": {"flags": 1}}
        # the journal ends docked at the own carrier: that market is not the
        # last docking -> nothing kept; once the archive says we are docked
        # there, it is
        self.assertFalse(self.app.snapshot_market(docked))
        with open(os.path.join(self.jd, "Journal.2026-11-01T120000.01.log"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"timestamp": "2026-11-01T12:00:00Z", "event": "Docked", "StationName": "Q2W-3ER",
                                 "StationType": "FleetCarrier", "MarketID": 4711, "StarSystem": "Test Alpha",
                                 "SystemAddress": 1}) + "\n")
        self.app.archive.refresh(force=True)
        with mock.patch.object(self.app.favourites, "note_market", side_effect=userfile.FileBusy("x")):
            with self.assertRaises(userfile.FileBusy):
                self.app.snapshot_market(docked)
        self.assertTrue(self.app.snapshot_market(docked), "a busy file: this docking is tried again")
        self.assertFalse(self.app.snapshot_market(docked))                  # nothing new
        snap = self.app.favourites.get("F7")["markets"]["Q2W-3ER"]
        self.assertEqual(([b["key"] for b in snap["buys"]], [s["key"] for s in snap["sells"]]),
                         (["tritium"], ["gold"]))
        self.assertEqual(self._known()["met"][0]["market"]["ts"], "2026-11-01T12:00:30Z")

    def test_k3_older_market_never_replaces(self):
        st = self.app.favourites
        self.assertTrue(st.note_market("F9", {"callsign": "A1A-1AA", "market_ts": "2026-11-02T00:00:00Z",
                                              "buys": [], "sells": []}))
        self.assertFalse(st.note_market("F9", {"callsign": "A1A-1AA", "market_ts": "2026-11-01T00:00:00Z",
                                               "buys": [], "sells": []}))


class TestApiLan(TestApi):
    lan = True

    def test_tablet_needs_the_token(self):
        star = {"callsign": "Q2W-3ER", "on": True}
        old, Handler.LOCAL = Handler.LOCAL, ()      # every caller a LAN device (the tablet)
        self.addCleanup(setattr, Handler, "LOCAL", old)
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1"}), 403)
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1", "X-FIS-Token": "wrong"}), 403)
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1", "X-FIS-Token": "secret-token"}), 200)
        self.assertEqual(self._code(star, {"X-FIS-Settings": "1", "Cookie": "fis_token=secret-token"}), 200)
        k = self._known({"X-FIS-Token": "secret-token"})
        self.assertEqual(k["counts"]["favourites"], 1)


del TestApi

if __name__ == "__main__":
    unittest.main()
