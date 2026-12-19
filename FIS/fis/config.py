# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Paths, port, language and LAN token. Values come from fis.ini, otherwise defaults.

fis.ini is written by the first-start dialogue (fis/setup.py); the user never
needs command-line parameters."""

from __future__ import annotations

import configparser
import logging
import os
import secrets
import sys
import threading
import time
from typing import Any, Dict, List, Optional

log = logging.getLogger("fis.config")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INI_PATH = os.path.join(ROOT, "fis.ini")
WEB_DIR = os.path.join(ROOT, "web")

_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
DEFAULT_DB = os.path.join(_LOCAL, "EDMarketConnector", "plugins", "SHBOXSEARCH",
                          "shboxsearch.sqlite")
DEFAULT_JOURNAL = os.path.join(os.path.expanduser("~"), "Saved Games",
                               "Frontier Developments", "Elite Dangerous")
# The plugin source the FIS imports its maths from (sysroute, biopredict ...).
# Shipped inside the plugin as SHBOXSEARCH/FIS, so normally the parent folder.
_PARENT = os.path.dirname(ROOT)
DEFAULT_PLUGIN = (_PARENT if os.path.exists(os.path.join(_PARENT, "load.py"))
                  else os.path.join(_PARENT, "SHBOXSEARCH"))

DEFAULT_PORT = 8770
# Same default as the plugin: "DSS or bio still open"
DEFAULT_FILTERS = "todo"
# EDMC's own settings file - the plugin's route filters live there
EDMC_CONFIG = os.path.join(_LOCAL, "EDMarketConnector", "config.toml")
CONFIG_SETTLE_S = 2.0      # read EDMC's config.toml only once it is this long unchanged (a save in progress)
PLUGIN_PREFIX = "shboxsearch_"     # the only keys of that file the FIS keeps
PLUGIN_FILTERS = ("all", "new", "unmapped", "signals", "landable", "valuable", "rings", "todo")
LANGUAGES = ("en", "de")
# UNSOLD DATA on the SHIP sheet (4.11): the commander's own risk limits,
# fis.ini key -> (default, lowest, highest). M Cr, or systems.
UNSOLD_LIMITS = {
    "sell_mcr": (50, 1, 100_000),        # "consider selling" from this value ...
    "sell_systems": (100, 1, 100_000),   # ... or this many systems unsold
    "moderate_mcr": (50, 1, 100_000),    # risk moderate from here
    "high_mcr": (100, 1, 100_000),       # risk high from here (never below moderate)
}


def _bool(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _path(raw: str) -> str:
    """Expand %VARS% and ~; relative paths count from the FIS folder."""
    p = os.path.expanduser(os.path.expandvars(raw.strip()))
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(ROOT, p))


def is_network_path(raw: str) -> bool:
    """S-B1: True for a UNC or device path (``\\\\server``, ``//server``, ``\\\\?\\UNC``) after
    %VARS% and ~ are expanded. The FIS never reads its database, journals or
    plugin code from a share. Drive letters and relative paths are local."""
    p = os.path.expanduser(os.path.expandvars((raw or "").strip()))
    return p.replace("/", "\\").startswith("\\\\")


def _local_path(key: str, raw: str, default: str) -> str:
    """A path from fis.ini: the default (and a warning naming only the key)
    for a network path, else the expanded path."""
    if is_network_path(raw):
        log.warning("fis.ini: %s is a network path - ignored, the default is used", key)
        return default
    return _path(raw or default)


_SAVE_LOCK = threading.Lock()     # A3: one writer of fis.ini at a time


def _read_ini(path: str) -> configparser.ConfigParser:
    """fis.ini as a parser; a file that cannot be read or parsed counts as
    empty (A3: every value keeps its default instead of the FIS not starting)."""
    cp = configparser.ConfigParser(interpolation=None)
    if os.path.exists(path):
        try:
            cp.read(path, encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError, OSError):
            cp = configparser.ConfigParser(interpolation=None)
    return cp


_LINE_BREAKS = str.maketrans("", "", "\r\n\x00")


def _ini_value(v: Any) -> str:
    """A value for fis.ini without line breaks (audit 5.4 S-B1):
    configparser writes a carriage return raw, and reading it back starts a
    new line - a new key such as plugin_dir, or a file that no longer
    parses. Only \\r and \\n split a line when it is read (universal
    newlines), plus NUL; every other character stays - a folder name may
    hold a no-break or ideographic space. The strict check of what a page
    sends is at the entry (server._hint_class)."""
    return str(v).translate(_LINE_BREAKS)


def _port(raw: Any, default: int) -> int:
    """The port from fis.ini; the default when it is missing or no port."""
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return n if 0 < n < 65536 else default


class Config:
    """The FIS settings: host, port, home network and token, paths, route
    filters, language and views - read from and written to fis.ini."""
    def __init__(self) -> None:
        self.host = "127.0.0.1"
        self.port = DEFAULT_PORT
        self.lan = False
        self.token = ""
        self.db_path = DEFAULT_DB
        self.journal_dir = DEFAULT_JOURNAL
        self.plugin_dir = DEFAULT_PLUGIN
        self.route_filters = DEFAULT_FILTERS
        # "plugin": the route uses the filters set in the plugin (EDMC settings),
        # so FIS and plugin show the same stops; "ini": route_filters below
        self.route_source = "plugin"
        self.edmc_config = EDMC_CONFIG
        self._pf_cache = None
        self.language = "en"        # browser default; each browser may switch
        self.open_browser = True
        self.setup_done = False     # first-start questions answered
        self.firewall = ""          # "", "ok" or "declined" (LAN rule offer)
        self.poll_s = 0.5
        self.ini_path = INI_PATH
        self.main_cmdr = ""         # C1: FID of the main commander, "" = automatic
        self.unsold = {k: v[0] for k, v in UNSOLD_LIMITS.items()}
        # FG1 (4.12): show the game's key bindings in SHIP - reads
        # Options\Bindings only while on; off by default
        self.show_controls = False
        self.displays = False       # FL (5.3.0): the cockpit displays (view `display`), off by default
        self.display_auto_external = False   # 5.4.0: advisories + situation pages on other devices (off by default)
        self.hint_off: List[str] = []   # E7 (5.3.0): planet classes whose profile hint is "don't ask again"
        # 5.0: learn from the older journals EDDiscovery keeps (EDDUser.sqlite,
        # read only, fis/eddarchive.py); off by default
        self.edd_archive = False

    @property
    def filters(self) -> List[str]:
        """The route filters in use: the plugin's when chosen and set, else the
        FIS's own."""
        if self.route_source == "plugin":
            pf = self.plugin_filters()
            if pf:
                return pf
        return [f.strip() for f in self.route_filters.split(",") if f.strip()]

    def _plugin_settings(self) -> Optional[Dict[str, Any]]:
        """The plugin's settings in EDMC's config.toml - read only, cached
        while the file is unchanged. None if not readable.

        19.12.2026: while EDMC saves the settings it renames a new file over
        config.toml once per key; a file open here makes that rename fail on
        Windows ("config.set ... failed: Zugriff verweigert"). So a file
        changed less than CONFIG_SETTLE_S ago is not read while a cached copy
        exists, and the file is read in one go and closed at once."""
        try:
            st = os.stat(self.edmc_config)
        except OSError:
            return None
        sig = (st.st_mtime, st.st_size)
        age = time.time() - st.st_mtime          # audit 5.5.1 F-2: a time in the future is no save in progress
        if self._pf_cache and (self._pf_cache[0] == sig or 0 <= age < CONFIG_SETTLE_S):
            return self._pf_cache[1]
        try:
            import tomllib
            with open(self.edmc_config, "rb") as fh:
                raw = fh.read()
            data = tomllib.loads(raw.decode("utf-8"))
        except Exception:
            return None
        # EDMC 6 keeps everything under [settings]; older files at the top level
        if isinstance(data.get("settings"), dict):
            data = data["settings"]
        # keep only the plugin's own keys: the file also holds EDMC's and other
        # plugins' settings, API keys among them, which the FIS has no use for
        data = {k: v for k, v in data.items() if str(k).lower().startswith(PLUGIN_PREFIX)}
        self._pf_cache = (sig, data)
        return data

    def plugin_filters(self) -> Optional[List[str]]:
        """
        The plugin's route filters, combined like the plugin does: "route
        every body" wins, otherwise the chosen filters, otherwise "still
        outstanding". None if EDMC's config is not readable.
        """
        data = self._plugin_settings()
        if data is None:
            return None
        if str(data.get("shboxsearch_route_all", "")).lower() in ("true", "1"):
            return ["all"]
        raw = str(data.get("shboxsearch_filters", "") or "")
        return [f.strip() for f in raw.split(",") if f.strip() in PLUGIN_FILTERS] or ["todo"]

    def edd_user_db(self) -> Optional[str]:
        """5.0: EDDiscovery's EDDUser.sqlite while the archive is switched on -
        beside the EDDSystem.sqlite the plugin is set to, else in EDDiscovery's
        default folder. None when off or not found."""
        if not self.edd_archive:
            return None
        from . import eddarchive
        return eddarchive.find((self._plugin_settings() or {}).get(PLUGIN_PREFIX + "edd_path") or None)

    @property
    def skip_arrival(self) -> bool:
        """R2: the plugin's "start the route at the arrival star" switched
        off - the route then starts with the first planned body."""
        data = self._plugin_settings() if self.route_source == "plugin" else None
        return str((data or {}).get("shboxsearch_route_arrival", "true")).lower() in ("false", "0")

    # ------------------------------------------------------------------ ini
    def load(self, path: Optional[str] = None) -> "Config":
        """Read fis.ini (missing values keep their defaults); returns self."""
        path = path or self.ini_path
        self.ini_path = path
        cp = _read_ini(path)
        s = cp["fis"] if cp.has_section("fis") else {}
        self.port = _port(s.get("port"), self.port)
        self.lan = _bool(s.get("lan", "false"))
        self.token = (s.get("token", "") or "").strip()
        self.db_path = _local_path("db_path", s.get("db_path", ""), self.db_path)
        self.journal_dir = _local_path("journal_dir", s.get("journal_dir", ""), self.journal_dir)
        self.plugin_dir = _local_path("plugin_dir", s.get("plugin_dir", ""), self.plugin_dir)
        self.route_filters = s.get("route_filters", self.route_filters) or DEFAULT_FILTERS
        src = (s.get("route_source", "") or "plugin").strip().lower()
        self.route_source = src if src in ("plugin", "ini") else "plugin"
        lang = (s.get("language", "") or "").strip().lower()
        self.language = lang if lang in LANGUAGES else "en"
        self.open_browser = _bool(s.get("open_browser", "true"))
        self.setup_done = _bool(s.get("setup_done", "false"))
        self.firewall = (s.get("firewall", "") or "").strip().lower()
        self.main_cmdr = (s.get("main_cmdr", "") or "").strip()
        self.set_unsold_limits({k: s.get("unsold_" + k) for k in UNSOLD_LIMITS})
        self.show_controls = _bool(s.get("show_controls", "false"))
        self.displays = _bool(s.get("displays", "false"))
        self.display_auto_external = _bool(s.get("display_auto_external", "false"))
        self.hint_off = [c.strip() for c in s.get("hint_off", "").split("|") if c.strip()]
        self.edd_archive = _bool(s.get("edd_archive", "false"))
        if self.lan:
            self.host = "0.0.0.0"
        return self

    def set_unsold_limits(self, raw: Dict[str, Any]) -> bool:
        """Take the UNSOLD DATA limits from ``raw`` (a form or fis.ini): whole
        numbers within UNSOLD_LIMITS; a key that is missing or not a number
        keeps its value, one out of range is clamped. High risk never lies
        below moderate. True if every given value was a usable number."""
        ok = True
        for k, (_default, lo, hi) in UNSOLD_LIMITS.items():
            v = raw.get(k)
            if v is None or v == "":
                continue
            try:
                n = int(float(str(v).strip()))
            except (ValueError, OverflowError):     # A2: 1e400 is inf, int(inf) overflows
                ok = False
                continue
            self.unsold[k] = min(hi, max(lo, n))
        if self.unsold["high_mcr"] < self.unsold["moderate_mcr"]:
            self.unsold["high_mcr"] = self.unsold["moderate_mcr"]
        return ok

    def ensure_token(self, save: bool = True) -> bool:
        """Create a random LAN token (stored in fis.ini). True if new."""
        if self.token:
            return False
        self.token = secrets.token_urlsafe(18)
        if save:
            self.save()
        return True

    def new_token(self) -> str:
        """E15: replace the LAN token (a device that should no longer get in,
        a token that was shown on stream). Every device needs the new
        address once; the caller saves."""
        old = self.token
        while self.token == old:
            self.token = secrets.token_urlsafe(18)
        return self.token

    def save(self) -> None:
        """Write fis.ini: the dialogue's answers plus whatever else was set.
        Keys the FIS does not know are kept."""
        with _SAVE_LOCK:
            self._save()

    def _save(self) -> None:
        """save() under the lock: written to a temporary file and moved over
        fis.ini (A3, 5.0.1), like every other file the FIS writes - a crash
        while writing used to leave a cut file without the token, and load()
        then died on the port."""
        cp = _read_ini(self.ini_path)
        if not cp.has_section("fis"):
            cp.add_section("fis")
        vals = {
            "language": self.language, "port": str(self.port),
            "lan": "true" if self.lan else "false", "token": self.token,
            "open_browser": "true" if self.open_browser else "false",
            "setup_done": "true" if self.setup_done else "false",
            "firewall": self.firewall, "route_filters": self.route_filters,
            "route_source": self.route_source, "main_cmdr": self.main_cmdr,
        }
        vals.update({"unsold_" + k: str(v) for k, v in self.unsold.items()})
        vals["show_controls"] = "true" if self.show_controls else "false"
        vals["displays"] = "true" if self.displays else "false"
        vals["display_auto_external"] = "true" if self.display_auto_external else "false"
        vals["hint_off"] = "|".join(self.hint_off)
        vals["edd_archive"] = "true" if self.edd_archive else "false"
        for k, v in vals.items():
            cp.set("fis", k, _ini_value(v))
        for k, v, d in (("db_path", self.db_path, DEFAULT_DB),
                        ("journal_dir", self.journal_dir, DEFAULT_JOURNAL),
                        ("plugin_dir", self.plugin_dir, DEFAULT_PLUGIN)):
            if is_network_path(v):
                log.warning("fis.ini: %s is a network path - ignored, the default is used", k)
                v = d
                setattr(self, k, d)
            if os.path.normcase(os.path.normpath(v)) != os.path.normcase(os.path.normpath(d)):
                cp.set("fis", k, _ini_value(v))
            elif is_network_path(cp.get("fis", k, fallback="")):
                cp.remove_option("fis", k)
        tmp = "%s.%d.tmp" % (self.ini_path, os.getpid())
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write("; SHBOX FIS settings - written by the first-start dialogue.\n"
                         "; Change them on the settings page (gear at the bottom of the FIS, on this PC),\n"
                         "; with fis_settings.bat, or by hand.\n\n")
                cp.write(fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.ini_path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def use_plugin_path(self) -> None:
        """Make the plugin's pure modules importable (sysroute, biopredict ...)."""
        if self.plugin_dir and self.plugin_dir not in sys.path:
            # appended, never prepended: plugin files must not shadow stdlib
            sys.path.append(self.plugin_dir)
