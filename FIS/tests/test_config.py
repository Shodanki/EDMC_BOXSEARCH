# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""fis.ini handling and the LAN token."""

import os
import tempfile
import time
import unittest
from unittest import mock

from fis.config import DEFAULT_DB, DEFAULT_JOURNAL, DEFAULT_PLUGIN, ROOT, Config


def native(path):
    """A Windows test path as an absolute path of this platform: the GitHub
    CI runs on Linux, where ``C:\\x`` is a relative name and the FIS joins
    it to its own folder (18.12.2026)."""
    if os.name == "nt":
        return path
    return "/" + path[2:].replace("\\", "/").lstrip("/")


class TestPluginFilters(unittest.TestCase):
    """The FIS routes with the plugin's own filters (EDMC config.toml, read only)."""

    def _cfg(self, toml):
        d = tempfile.mkdtemp()
        c = Config().load(os.path.join(d, "none.ini"))
        c.edmc_config = os.path.join(d, "config.toml")
        if toml is not None:
            with open(c.edmc_config, "w", encoding="utf-8") as fh:
                fh.write(toml)
        return c

    def test_route_every_body_wins(self):
        c = self._cfg('[settings]\nshboxsearch_route_all = true\nshboxsearch_filters = "new"\n')
        self.assertEqual(c.filters, ["all"])

    def test_chosen_filters(self):
        c = self._cfg('[settings]\nshboxsearch_route_all = false\nshboxsearch_filters = "new,signals,bogus"\n')
        self.assertEqual(c.filters, ["new", "signals"])

    def test_only_the_plugins_keys_are_kept(self):
        # 4.10.1: EDMC's file also holds other plugins' settings and API keys
        c = self._cfg('[settings]\nshboxsearch_offline = true\nedsm_apikeys = ["secret"]\n'
                      'inara_apikeys = ["secret"]\nSHBOXSEARCH_Radius = 50\n')
        data = c._plugin_settings()
        self.assertEqual(sorted(data), ["SHBOXSEARCH_Radius", "shboxsearch_offline"])
        self.assertNotIn("secret", repr(c.__dict__))

    def test_a_save_in_progress_is_not_read(self):
        """19.12.2026: the FIS read config.toml while EDMC saved the settings key by key - EDMC's rename
        failed ("config.set(SHBOXSEARCH_pad_hint) failed: Zugriff verweigert"). A file changed less than
        CONFIG_SETTLE_S ago is left alone while a cached copy exists."""
        from fis import config as cfgmod
        c = self._cfg('[settings]\nshboxsearch_offline = false\n')
        old = time.time() - 60
        os.utime(c.edmc_config, (old, old))
        self.assertIs(c._plugin_settings()["shboxsearch_offline"], False)
        with open(c.edmc_config, "w", encoding="utf-8") as fh:
            fh.write('[settings]\nshboxsearch_offline = true\n')
        real_open = open
        opened = []

        def spy(path, *a, **kw):
            opened.append(path)
            return real_open(path, *a, **kw)
        import builtins
        builtins.open = spy
        try:
            self.assertIs(c._plugin_settings()["shboxsearch_offline"], False, "just written: the cached copy")
        finally:
            builtins.open = real_open
        self.assertNotIn(c.edmc_config, opened, "the file is not opened during a save")
        settled = time.time() - cfgmod.CONFIG_SETTLE_S - 1
        os.utime(c.edmc_config, (settled, settled))
        self.assertIs(c._plugin_settings()["shboxsearch_offline"], True, "settled: read again")
        # audit 5.5.1 F-2: a file time in the future (clock set back, a synced folder) is read, not waited for
        with open(c.edmc_config, "w", encoding="utf-8") as fh:
            fh.write('[settings]\nshboxsearch_offline = false\n')
        ahead = time.time() + 3600
        os.utime(c.edmc_config, (ahead, ahead))
        self.assertIs(c._plugin_settings()["shboxsearch_offline"], False, "a future file time: read")

    def test_first_read_does_not_wait(self):
        c = self._cfg('[settings]\nshboxsearch_offline = true\n')
        self.assertIs(c._plugin_settings()["shboxsearch_offline"], True)

    def test_arrival_star(self):
        # R2: default on (the run starts at the arrival star); off in EDMC skips it
        self.assertFalse(self._cfg('[settings]\nother = 1\n').skip_arrival)
        self.assertFalse(self._cfg(None).skip_arrival)
        self.assertTrue(self._cfg('[settings]\nshboxsearch_route_arrival = false\n').skip_arrival)
        self.assertTrue(self._cfg('[settings]\nshboxsearch_route_arrival = 0\n').skip_arrival)
        c = self._cfg('[settings]\nshboxsearch_route_arrival = false\n')
        c.route_source = "ini"
        self.assertFalse(c.skip_arrival)                              # fixed in fis.ini

    def test_fallbacks(self):
        self.assertEqual(self._cfg('[settings]\nother = 1\n').filters, ["todo"])
        self.assertEqual(self._cfg(None).filters, ["todo"])          # no EDMC: fis.ini value
        c = self._cfg('[settings]\nshboxsearch_route_all = true\n')
        c.route_source, c.route_filters = "ini", "landable"
        self.assertEqual(c.filters, ["landable"])                    # explicitly fixed in fis.ini


class TestConfig(unittest.TestCase):
    def test_defaults_without_ini(self):
        d = tempfile.mkdtemp()
        c = Config().load(os.path.join(d, "none.ini"))
        c.edmc_config = os.path.join(d, "no-edmc.toml")      # not this PC's EDMC
        self.assertEqual((c.host, c.port, c.lan), ("127.0.0.1", 8770, False))
        self.assertEqual(c.route_source, "plugin")
        self.assertEqual(c.filters, ["todo"])

    def test_ini_values_and_relative_paths(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        with open(ini, "w", encoding="utf-8") as fh:
            # os.sep: the FIS is made for Windows, the CI runs on Linux
            fh.write("[fis]\nport = 9001\nlan = yes\nplugin_dir = .." + os.sep + "SHBOXSEARCH\n"
                     "route_source = ini\nroute_filters = new, signals\n")
        c = Config().load(ini)
        self.assertEqual((c.port, c.lan, c.host), (9001, True, "0.0.0.0"))
        self.assertEqual(c.filters, ["new", "signals"])
        self.assertEqual(c.plugin_dir, os.path.normpath(os.path.join(ROOT, "..", "SHBOXSEARCH")))

    @unittest.skipUnless(os.name == "nt", "%VARIABLE% expansion is a Windows feature")
    def test_env_vars_in_paths(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        with open(ini, "w", encoding="utf-8") as fh:
            fh.write("[fis]\ndb_path = %LOCALAPPDATA%\\x\\db.sqlite\n")
        c = Config().load(ini)
        self.assertTrue(c.db_path.startswith(os.environ.get("LOCALAPPDATA", "%LOCALAPPDATA%")))

    def test_unsold_limits_in_ini(self):
        """4.11: the commander's own UNSOLD DATA limits, defaults 50 / 100 M Cr,
        sell advice from 50 M Cr or 100 systems; kept across save and load."""
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        self.assertEqual(c.unsold, {"sell_mcr": 50, "sell_systems": 100, "moderate_mcr": 50, "high_mcr": 100})
        with open(ini, "w", encoding="utf-8") as fh:
            fh.write("[fis]\nunsold_moderate_mcr = 20\nunsold_high_mcr = 10\nunsold_sell_systems = x\n"
                     "unsold_sell_mcr = 999999999\n")
        c = Config().load(ini)
        # high never below moderate; not a number keeps the default; clamped
        self.assertEqual(c.unsold, {"sell_mcr": 100_000, "sell_systems": 100, "moderate_mcr": 20, "high_mcr": 20})
        self.assertFalse(c.set_unsold_limits({"high_mcr": "many"}))
        self.assertTrue(c.set_unsold_limits({"high_mcr": "75", "moderate_mcr": ""}))
        c.save()
        self.assertEqual(Config().load(ini).unsold["high_mcr"], 75)

    def test_token_created_once(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        self.assertTrue(c.ensure_token())
        tok = c.token
        self.assertGreaterEqual(len(tok), 20)
        c2 = Config().load(ini)
        self.assertEqual(c2.token, tok)
        self.assertFalse(c2.ensure_token())

    def test_save_is_atomic_and_load_survives_a_cut_file(self):
        """A3 (audit 21.11.): fis.ini was written in place - a crash while
        writing left a cut file, and load() then died on int(port)."""
        import configparser
        from unittest import mock
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        c.ensure_token()
        tok, port = c.token, c.port

        def cut(self, fh, *a, **k):
            fh.write("[fis]\nport = 80")
            raise OSError("disk full")
        c.language = "de"
        with mock.patch.object(configparser.ConfigParser, "write", cut):
            with self.assertRaises(OSError):
                c.save()
        self.assertEqual(Config().load(ini).token, tok, "the old fis.ini is still whole")
        self.assertEqual(os.listdir(d), ["fis.ini"], "no temporary file left")
        for bad in ("[fis]\nport = 80x\ntoken = t\n", "[fis]\nport\n", "\x00\xff[[[", "[fis]\nport = 99999\n"):
            with open(ini, "w", encoding="latin-1") as fh:
                fh.write(bad)
            self.assertEqual(Config().load(ini).port, port, repr(bad))
        with open(ini, "wb") as fh:
            fh.write(b"[fis]\nport = 1\xff\xfe\n")
        self.assertEqual(Config().load(ini).port, port)

    def test_control_characters_never_reach_the_ini(self):
        """Audit 5.4 S-B1: configparser writes a carriage return raw, and
        reading it back started a new key (plugin_dir: code loaded from
        anywhere) or broke the whole file (LAN and token gone)."""
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        c.lan = True
        c.ensure_token(save=False)
        tok = c.token
        for bad in ("a\rb = c", "Icy body\rplugin_dir = X", "x\ny", "Icy\rport = 1", "t\tab\x00\x1b\x85"):
            c.hint_off = [bad]
            c.main_cmdr = bad
            c.save()
            with open(ini, encoding="utf-8", newline="") as fh:
                raw = fh.read()
            self.assertNotIn("\r", raw.replace("\r\n", "\n"), "no bare carriage return: " + repr(bad))
            back = Config().load(ini)
            self.assertEqual((back.lan, back.token, back.port), (True, tok, c.port), "still readable: " + repr(bad))
            self.assertEqual(back.plugin_dir, Config().plugin_dir, "no new key: " + repr(bad))
            self.assertEqual(len(back.hint_off), 1, repr(bad))
            for v in (back.hint_off[0], back.main_cmdr):
                self.assertFalse(set(v) & {"\r", "\n", "\x00"}, repr(bad))
        import configparser
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(ini, encoding="utf-8")
        self.assertNotIn("b", cp["fis"])
        self.assertNotIn("plugin_dir", cp["fis"])

    def test_paths_with_unusual_spaces_stay_as_they_are(self):
        """Audit 5.4 S-B1 review: only line breaks leave a value - a folder name with an ideographic or a
        no-break space, a soft hyphen or a joiner is a valid path and must survive save and load."""
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        names = {"db_path": native("D:\\Spiel\u3000Daten\\shboxsearch.sqlite"),
                 "journal_dir": native("D:\\Saved\u00a0Games\\Frontier Developments"),
                 "plugin_dir": native("D:\\EDMC\\plug\u00adins\\SHBOX\u200dSEARCH")}
        for k, v in names.items():
            setattr(c, k, v)
        c.save()
        back = Config().load(ini)
        for k, v in names.items():
            self.assertEqual(getattr(back, k), v, k)

    def test_network_paths_rejected_on_load(self):
        """Audit 5.4 S-B1 extra: a UNC path in fis.ini never becomes a folder the FIS reads."""
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        with open(ini, "w", encoding="utf-8") as fh:
            fh.write("[fis]\nplugin_dir = \\\\10.0.0.9\\share\ndb_path = //host/s/db.sqlite\n"
                     "journal_dir = \\\\?\\UNC\\h\\s\n")
        with self.assertLogs("fis.config", "WARNING") as cm:
            c = Config().load(ini)
        self.assertEqual((c.plugin_dir, c.db_path, c.journal_dir), (DEFAULT_PLUGIN, DEFAULT_DB, DEFAULT_JOURNAL))
        self.assertEqual(len(cm.output), 3)
        for key in ("plugin_dir", "db_path", "journal_dir"):
            self.assertEqual(sum(key in m for m in cm.output), 1, key)
        for m in cm.output:
            self.assertNotIn("10.0.0.9", m)
            self.assertNotIn("host", m)

    def test_network_paths_rejected_on_save(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        c.plugin_dir = "\\\\h\\s"
        c.db_path = "//h/s/x"
        with self.assertLogs("fis.config", "WARNING"):
            c.save()
        self.assertEqual((c.plugin_dir, c.db_path), (DEFAULT_PLUGIN, DEFAULT_DB))
        import configparser
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(ini, encoding="utf-8")
        self.assertNotIn("plugin_dir", cp["fis"])
        self.assertNotIn("db_path", cp["fis"])
        # a value written by hand is removed too
        with open(ini, "a", encoding="utf-8") as fh:
            fh.write("plugin_dir = \\\\h\\s\n")
        with self.assertLogs("fis.config", "WARNING"):
            Config().load(ini).save()
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(ini, encoding="utf-8")
        self.assertNotIn("plugin_dir", cp["fis"])

    @unittest.skipUnless(os.name == "nt", "%VARIABLE% expansion is a Windows feature")
    def test_env_var_to_a_share_rejected(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        with open(ini, "w", encoding="utf-8") as fh:
            fh.write("[fis]\ndb_path = %SHBX_SHARE%\\db.sqlite\n")
        with mock.patch.dict(os.environ, {"SHBX_SHARE": "\\\\h\\s"}):
            with self.assertLogs("fis.config", "WARNING"):
                c = Config().load(ini)
        self.assertEqual(c.db_path, DEFAULT_DB)

    def test_local_paths_kept(self):
        d = tempfile.mkdtemp()
        ini = os.path.join(d, "fis.ini")
        c = Config().load(ini)
        names = {"db_path": native("C:\\x\\db.sqlite"), "journal_dir": native("D:/games/journal"),
                 "plugin_dir": native("D:\\EDMC\\plug\u00adins\\SHBOX\u3000SEARCH")}
        for k, v in names.items():
            setattr(c, k, v)
        c.save()
        back = Config().load(ini)
        for k, v in names.items():
            self.assertEqual(getattr(back, k), v, k)
        with open(ini, "w", encoding="utf-8") as fh:
            fh.write("[fis]\nplugin_dir = .." + os.sep + "SHBOXSEARCH\n")
        self.assertEqual(Config().load(ini).plugin_dir, os.path.normpath(os.path.join(ROOT, "..", "SHBOXSEARCH")))


if __name__ == "__main__":
    unittest.main()
