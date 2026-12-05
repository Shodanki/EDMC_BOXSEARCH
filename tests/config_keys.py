# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Only the plugin's own settings in EDMC's config (E-01, audit 05.12.2026).

PLUGINS.md: "Intended use of config classes and functions is only for
managing a plugin's own configuration." So:

  1. a scan of every plugin module: ``config`` is used only for get_str /
     get_int / get_bool / set (and only in state.py's cfg_* helpers), and for
     the documented ``shutting_down`` and ``user_agent``;
  2. every cfg_str / cfg_int / cfg_bool / cfg_set call names a key of CFG,
     and every key in CFG starts with the plugin's name;
  3. the journal folder: the own setting wins, then the game's default
     folder, and EDMC's ``journaldir`` is never asked for.

    python tests/config_keys.py      (from the plugin folder)
"""
import ast
import glob
import os
import sys
import tempfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

GETTERS = {"get_str", "get_int", "get_bool", "set"}
DOCUMENTED = {"shutting_down", "user_agent"}
CFG_HELPERS = {"cfg_str", "cfg_int", "cfg_bool", "cfg_set"}

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def config_uses(tree):
    """(line, attribute) for every config.<attr> and getattr(config, "<attr>")."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "config":
            out.append((node.lineno, node.attr))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
              and len(node.args) >= 2 and isinstance(node.args[0], ast.Name) and node.args[0].id == "config"):
            a = node.args[1]
            out.append((node.lineno, a.value if isinstance(a, ast.Constant) else "<dynamic>"))
    return out


def helper_keys(tree):
    """(line, ok) for every cfg_* call: ok when its key is CFG[...]."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CFG_HELPERS:
            k = node.args[0] if node.args else None
            ok = (isinstance(k, ast.Subscript) and isinstance(k.value, ast.Name) and k.value.id == "CFG")
            out.append((node.lineno, ok))
    return out


# 1 + 2: the source of every plugin module
bad_use, bad_key = [], []
for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for line, attr in config_uses(tree):
        if attr in DOCUMENTED or (attr in GETTERS and name == "state.py"):
            continue
        bad_use.append("%s:%d config.%s" % (name, line, attr))
    if name != "state.py":
        bad_key += ["%s:%d" % (name, line) for line, ok in helper_keys(tree) if not ok]
check(not bad_use, "config only for the own settings and documented attributes %s" % (bad_use or ""))
check(not bad_key, "every cfg_* call names a key of CFG %s" % (bad_key or ""))

import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()
from SHBOXSEARCH import maintenance, state  # noqa: E402

foreign = [k for k in state.CFG.values() if not k.startswith(state.PLUGIN_NAME + "_")]
check(not foreign, "every key in CFG starts with %s_ %s" % (state.PLUGIN_NAME, foreign or ""))

# 3: the journal folder
cfg = {}
plugin_pkg.use_settings(cfg)
from config import config as edmc_config  # noqa: E402
asked = []
real_get_str = edmc_config.get_str.side_effect
edmc_config.get_str.side_effect = lambda k, default="": asked.append(k) or real_get_str(k, default=default)
with tempfile.TemporaryDirectory() as own, tempfile.TemporaryDirectory() as home:
    cfg["journaldir"] = home                      # EDMC's own key: must not be used
    game = os.path.join(home, "Saved Games", "Frontier Developments", "Elite Dangerous")
    os.makedirs(game)
    with mock.patch.object(maintenance, "DEFAULT_JOURNAL_DIRS", (game,)):
        check(maintenance._journal_dir() == game, "no own setting: the game's default folder")
        cfg[state.CFG["journal_dir"]] = own
        check(maintenance._journal_dir() == own, "the own setting wins")
        cfg[state.CFG["journal_dir"]] = os.path.join(own, "gone")
        check(maintenance._journal_dir() == game, "an own setting that is no folder: the default again")
    with mock.patch.object(maintenance, "DEFAULT_JOURNAL_DIRS", (os.path.join(home, "nowhere"),)):
        cfg[state.CFG["journal_dir"]] = ""
        check(maintenance._journal_dir() is None, "nothing found: None (the panel says so)")
check("journaldir" not in asked and all(k.startswith(state.PLUGIN_NAME + "_") for k in asked),
      "EDMC's journaldir never asked for (%s)" % sorted(set(asked)))

print("config keys: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
