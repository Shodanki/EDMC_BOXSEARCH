# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Package import test (4.11, S3): the plugin's modules load as members of
the plugin's package, never as top-level modules with generic names that
other plugins could shadow or be shadowed by (EDMC PLUGINS.md, "Common
resources"), and the plugin folder is not put on sys.path.

Both ways EDMC loads a plugin are checked, each in a fresh interpreter:
  1. the normal one: import_module(".load", "<folder>")
  2. the fallback for a folder name that is no Python name: the file by
     path, without a package - load.py registers a package of its own.

    python tests/package_import.py      (from the plugin folder)
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_MODULES = ["load", "state", "uithread", "panel", "planning", "cockpit", "routewin", "skin",
                  "survey", "updater", "fislaunch", "statswin", "journal", "probewin", "miningwin",
                  "prefs", "maintenance", "procgen", "sysdb", "sources", "netgate", "shells",
                  "deepspace", "sysroute", "boxelplan", "overlay", "biopredict", "surfacenav",
                  "miningstat", "journalscan", "biosig", "overlaywin", "integrity", "groundmine", "regionmap", "edts_pgnames",
                  "learnreset"]
HOOKS = ["plugin_start3", "plugin_stop", "plugin_app", "plugin_prefs", "prefs_changed",
         "journal_entry", "dashboard_entry", "capi_fleetcarrier"]

COMMON = r'''
import importlib, importlib.util, sys
sys.path.insert(0, HERE)
import plugin_pkg
plugin_pkg.stub_edmc()
sys.path.remove(HERE)
'''

NORMAL = COMMON + r'''
# EDMC (plug.py 6.1.2): sys.path.append(<plugins folder>), then
# importlib.import_module(".load", "<folder>"). The checkout may have any
# name, so the plugin's runtime files are copied to a folder SHBOXSEARCH.
import os, shutil, tempfile
plugins = tempfile.mkdtemp()
PLUGDIR = os.path.join(plugins, "SHBOXSEARCH")
shutil.copytree(ROOT, PLUGDIR, ignore=shutil.ignore_patterns(
    ".git", "tests", "FIS", "__pycache__", "*.sqlite*", "LOGS", "3rd_party"))
sys.path.append(plugins)
mod = importlib.import_module(".load", "SHBOXSEARCH")
pkg = "SHBOXSEARCH"
assert sys.modules[pkg].__file__ and sys.modules[pkg].__file__.endswith("__init__.py"), "a regular package"
'''

FALLBACK = COMMON + r'''
# EDMC's fallback (plug.py): load the file by path under a safe name.
spec = importlib.util.spec_from_file_location("plugin_SHBOXSEARCH_main", ROOT + "/load.py")
mod = importlib.util.module_from_spec(spec)
sys.modules[mod.__name__] = mod
spec.loader.exec_module(mod)
pkg = "shboxsearch_plugin"
'''

CHECK = r'''
missing = [h for h in HOOKS if not callable(getattr(mod, h, None))]
generic = sorted(m for m in PLUGIN_MODULES if m in sys.modules)
members = sorted(m for m in PLUGIN_MODULES if pkg + "." + m in sys.modules)
plugin_dirs = {ROOT, globals().get("PLUGDIR", ROOT)}
on_path = [p for p in sys.path if p and __import__("os").path.abspath(p) in plugin_dirs]
print("missing hooks:", missing)
print("generic top-level modules:", generic)
print("package members:", len(members))
print("plugin folder on sys.path:", bool(on_path))
sys.exit(1 if missing or generic or on_path or len(members) < 25 else 0)
'''

fails = 0


def run(name, script):
    global fails
    code = "ROOT = %r\nHERE = %r\nPLUGIN_MODULES = %r\nHOOKS = %r\n" % (ROOT, HERE, PLUGIN_MODULES, HOOKS)
    r = subprocess.run([sys.executable, "-c", code + script + CHECK], capture_output=True, text=True,
                       cwd=os.path.dirname(ROOT))
    ok = r.returncode == 0
    fails += 0 if ok else 1
    print("  [%s] %s" % ("OK" if ok else "FAIL", name))
    for ln in (r.stdout + r.stderr).strip().splitlines()[-8:]:
        print("        " + ln)


def absolute_sibling_imports():
    """Every import of a plugin module by its plain name, outside the
    "if __package__: ... else:" fallback that runs only without a package.
    In EDMC such an import finds nothing (the plugin folder is not on
    sys.path) - or another plugin's module of the same name. 4.12: imports
    inside functions had come along unchanged when load.py was split."""
    import ast
    names = set(PLUGIN_MODULES)
    found = []
    for m in PLUGIN_MODULES:
        path = os.path.join(ROOT, m + ".py")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        fallback = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.If) and isinstance(n.test, ast.Name) and n.test.id == "__package__":
                fallback.update(id(x) for e in n.orelse for x in ast.walk(e))
        for n in ast.walk(tree):
            if id(n) in fallback:
                continue
            if isinstance(n, ast.Import):
                hit = [a.name for a in n.names if a.name.split(".")[0] in names]
            elif isinstance(n, ast.ImportFrom) and not n.level:
                hit = [n.module] if (n.module or "").split(".")[0] in names else []
            else:
                hit = []
            found += ["%s.py:%d %s" % (m, n.lineno, h) for h in hit]
    return found


bad = absolute_sibling_imports()
fails += 1 if bad else 0
print("  [%s] no plugin module imported by its plain name" % ("FAIL" if bad else "OK"))
for b in bad:
    print("        " + b)


def start_returns():
    """W3 (audit 05.12.2026): plugin_start3 returns the folder name
    (PLUGIN_NAME, as the logger and the settings keys) - never a literal."""
    import ast
    bad = []
    for m in ("load", "integrity"):
        with open(os.path.join(ROOT, m + ".py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and fn.name == "plugin_start3":
                bad += ["%s.py:%d" % (m, r.lineno) for r in ast.walk(fn)
                        if isinstance(r, ast.Return) and isinstance(r.value, ast.Constant)]
    return bad


bad = start_returns()
fails += 1 if bad else 0
print("  [%s] plugin_start3 names the plugin by its folder %s" % ("FAIL" if bad else "OK", bad or ""))
run("EDMC's normal import: <folder>.load as a package", NORMAL)
run("EDMC's fallback: load.py by path registers its own package", FALLBACK)

# the plugin and the FIS are released together: one version number
with open(os.path.join(ROOT, "state.py"), encoding="utf-8") as fh:
    plugin_v = re.search(r'^VERSION = "([^"]+)"', fh.read(), re.M).group(1)
with open(os.path.join(ROOT, "FIS", "fis", "__init__.py"), encoding="utf-8") as fh:
    fis_v = re.search(r'^__version__ = "([^"]+)"', fh.read(), re.M).group(1)
same = plugin_v == fis_v and re.fullmatch(r"\d+\.\d+\.\d+", plugin_v) is not None
fails += 0 if same else 1
print("  [%s] plugin %s and FIS %s: the same SemVer version" % ("OK" if same else "FAIL", plugin_v, fis_v))
# the README's title names the version too (it stood at v4.10.1 through 4.11)
# (V-04: after the licence header, an HTML comment GitHub does not show)
with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
    title = re.sub(r"\A<!--.*?-->\n", "", fh.read(), flags=re.S).split("\n", 1)[0].strip()
titled = title == "# SHBOXSEARCH v%s" % plugin_v
fails += 0 if titled else 1
print("  [%s] README title '%s' names v%s" % ("OK" if titled else "FAIL", title, plugin_v))
# "Version numbers so far" runs oldest first and ends at this version (5.2.0 to
# 5.5.0 stood newest first at the bottom of the table until 18.12.2026)
with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
    table = fh.read().split("## Version numbers so far", 1)[1].split("\n## ", 1)[0]
rows = re.findall(r"^\| (\d+\.\d+\.\d+) \|", table, re.M)
ordered = bool(rows) and rows == sorted(rows, key=lambda v: tuple(int(x) for x in v.split("."))) \
    and rows[-1] == plugin_v
fails += 0 if ordered else 1
print("  [%s] version table oldest first, ending at %s (%s)" % ("OK" if ordered else "FAIL", plugin_v,
                                                                ", ".join(rows[-4:])))
print("package import: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
