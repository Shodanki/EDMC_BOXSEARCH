# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The audit cycle and the rule matrix (CONTRIBUTING.md, section 8; user
05.12.2026: a compliance and security audit every second release, as part
of the pre-release).

  1. Cadence: one release may follow an audited one; the next needs an
     audit first. Releases are the v* tags plus the version being prepared
     (VERSION when it has no tag yet), patch releases included.
  2. The record: every line well-formed; the "checked against" sentence at
     the top of CONTRIBUTING.md names the newest audit's PLUGINS.md commit.
  3. The matrix: every rule of PLUGINS.md and of our own rules has a row;
     every test a row names exists and runs in CI.
  4. The scans the matrix relies on (E05, E07, E08, R01, R02, R04): which
     modules the plugin imports and where, no print(), no game input.
  5. The workflow file parses: GitHub refused selftest.yml from 5.1.0 on
     for one step name that began with a quote, and the CI never ran.

    python tests/release_audit.py      (from the plugin folder; needs the git tags)
"""
import ast
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, "CONTRIBUTING.md")
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "selftest.yml")
# every rule the matrix must keep (a row may change, never disappear)
REQUIRED = (["E%02d" % i for i in range(1, 19)] + ["R%02d" % i for i in range(1, 12)]
            + ["S01", "S02", "S03"])
# what plugin code may import besides the standard library and itself
CORE_DOCUMENTED = {"config", "theme", "myNotebook"}     # PLUGINS.md "Available imports" in use
OTHER_ALLOWED = {"requests", "edmcoverlay"}             # EDMC's bundle; the optional overlay plugin
# modules that reach outside the PC or into other programs - only where reviewed
ONLY_IN = {
    "requests": {"netgate.py"},                         # the one door to the internet
    "urllib": set(), "http": set(), "ssl": set(), "ftplib": set(), "smtplib": set(),
    "socket": {"fislaunch.py"},                         # is the FIS up on 127.0.0.1?
    "subprocess": {"fislaunch.py"},                     # starts the FIS (argument list)
    "ctypes": {"overlaywin.py"},                        # click-through window, game in front?
}
GAME_INPUT = re.compile(r"\b(SendInput|keybd_event|mouse_event|PostMessage\w*|SendMessage\w*|pyautogui|"
                        r"pynput|keyboard\.press|vgamepad)\b")
PRINT_OK = {"procgen.py"}                               # its self test, run from the command line

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def vtuple(v):
    return tuple(int(x) for x in v.split("."))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def section8(text):
    return text[text.index("## 8. Compliance and security audit"):]


# ------------------------------------------------------------------ record
def audit_record(text):
    """[(version, date, plugins_commit, edmc)] from the audit record table."""
    part = text[text.index("### Audit record"):]
    rows = re.findall(r"^\| (\d+\.\d+\.\d+) \| (\d\d\.\d\d\.\d{4}) \| ([0-9a-f]{7,40}) \(([\d.]+)\) \| ([^|]+) \|",
                      part, re.M)
    return [(v, d, c, cd, e.strip()) for v, d, c, cd, e in rows]


def releases():
    """Released versions from the v* tags (None when git or the tags are missing)."""
    try:
        out = subprocess.run(["git", "tag", "--list", "v*"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return None
    tags = sorted({t[1:] for t in out if re.fullmatch(r"v\d+\.\d+\.\d+", t)}, key=vtuple)
    return tags or None


def current_version():
    return re.search(r'^VERSION = "([^"]+)"', read(os.path.join(ROOT, "state.py")), re.M).group(1)


def unaudited(audited, tags, version):
    """The releases since the newest audit, the one being prepared included."""
    after = [t for t in tags if vtuple(t) > vtuple(audited)]
    if version not in tags and vtuple(version) > vtuple(audited):
        after.append(version)
    return after


def check_cadence(text):
    rec = audit_record(text)
    check(len(rec) >= 1, "the audit record has lines (%d)" % len(rec))
    if not rec:
        return
    newest = max(rec, key=lambda r: vtuple(r[0]))
    tags = releases()
    check(tags is not None, "git tags found (CI: checkout with fetch-depth 0)")
    if tags is None:
        return
    version = current_version()
    after = unaudited(newest[0], tags, version)
    check(len(after) <= 1, "an audit every second release: last audited %s, since then %s"
          % (newest[0], after or "none"))
    # the rule itself, on made-up histories
    check(unaudited("5.2.0", ["5.1.0", "5.2.0"], "5.2.1") == ["5.2.1"]
          and len(unaudited("5.2.0", ["5.2.0", "5.2.1"], "5.3.0")) == 2
          and unaudited("5.3.0", ["5.2.0", "5.2.1"], "5.3.0") == [],
          "cadence: one release without an audit, the second needs one, an audited release passes")
    top = text[:text.index("## 1.")]
    check(newest[2] in top and newest[3] in top,
          "the 'checked against' sentence names PLUGINS.md %s (%s)" % (newest[2], newest[3]))


# ------------------------------------------------------------------ matrix
def check_matrix(text):
    part = section8(text)
    part = part[part.index("### Rule matrix"):part.index("### Audit record")]
    rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| ([ERS]\d\d) \| [^|]+ \| (.+) \|$", part, re.M)}
    missing = [r for r in REQUIRED if r not in rows]
    check(not missing, "every rule has a row in the matrix (%d rows) %s" % (len(rows), missing or ""))
    ci = read(WORKFLOW)
    bad = []
    for rid, checked_by in sorted(rows.items()):
        paths = re.findall(r"`((?:FIS/)?tests/[\w/]+\.py)`", checked_by)
        if not paths and not checked_by.startswith("audit"):
            bad.append("%s: neither a test nor audit" % rid)
        for p in paths:
            if not os.path.isfile(os.path.join(ROOT, *p.split("/"))):
                bad.append("%s: %s missing" % (rid, p))
            elif p.startswith("tests/") and "python %s" % p not in ci:
                bad.append("%s: %s not in CI" % (rid, p))
    check(not bad, "every test the matrix names exists and runs in CI %s" % (bad or ""))


# ------------------------------------------------------------------ scans
def plugin_files():
    out = sorted(glob.glob(os.path.join(ROOT, "*.py")))
    for pkg in ("regionmap", "edts_pgnames"):
        out += sorted(glob.glob(os.path.join(ROOT, pkg, "*.py")))
    return out


def imports(tree):
    """(line, top-level module) of every absolute import."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                yield n.lineno, a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
            yield n.lineno, n.module.split(".")[0]


def check_scans():
    own = {os.path.splitext(os.path.basename(f))[0] for f in glob.glob(os.path.join(ROOT, "*.py"))}
    own |= {"regionmap", "edts_pgnames", "_geom", "pgdata", "pgnames", "RegionMapData"}
    allowed = set(sys.stdlib_module_names) | CORE_DOCUMENTED | OTHER_ALLOWED | own
    foreign, misplaced, printed, game_input = [], [], [], []
    for path in plugin_files():
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        src = read(path)
        tree = ast.parse(src, path)
        for line, mod in imports(tree):
            if mod not in allowed:
                foreign.append("%s:%d %s" % (rel, line, mod))
            if mod in ONLY_IN and rel not in ONLY_IN[mod]:
                misplaced.append("%s:%d %s" % (rel, line, mod))
        if rel not in PRINT_OK:
            printed += ["%s:%d" % (rel, n.lineno) for n in ast.walk(tree)
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"]
        game_input += ["%s: %s" % (rel, m) for m in GAME_INPUT.findall(src)]
    check(not foreign, "only the standard library, documented EDMC imports, requests and edmcoverlay %s"
          % (foreign or ""))
    check(not misplaced, "network, process and ctypes modules only where reviewed %s" % (misplaced or ""))
    check(not printed, "no print() in plugin code (EDMC's logger) %s" % (printed or ""))
    check(not game_input, "nothing that could send input to the game %s" % (game_input or ""))
    state = read(os.path.join(ROOT, "state.py"))
    check(re.search(r'^logger = logging\.getLogger\("%s\.%s" % \(appname, PLUGIN_NAME\)\)', state, re.M)
          is not None, "the logger is appname.<folder>, set up at module level")


# ------------------------------------------------------------------ workflow
KEY_LINE = re.compile(r"^(\s*)(?:- )?([\w-]+):(?: +(.*))?$")
QUOTED = (re.compile(r"^'(?:[^']|'')*'(?:\s+#.*)?$"), re.compile(r'^"(?:[^"\\]|\\.)*"(?:\s+#.*)?$'))
BLOCK = re.compile(r"^[|>][-+0-9]*(?:\s+#.*)?$")


def yaml_problems(text):
    """(line, why) for every key: value line of the workflow a YAML parser refuses:
    a value that opens a quote and goes on after it, a reserved first character,
    ': ' inside a plain value. Block scalars (run: |) are skipped. No new package:
    the workflow keeps to these simple forms."""
    bad, block = [], None
    for no, line in enumerate(text.splitlines(), 1):
        indent = len(line) - len(line.lstrip())
        if block is not None and (not line.strip() or indent > block):
            continue
        block = None
        m = KEY_LINE.match(line)
        if line.lstrip().startswith("#") or not m or not m.group(3):
            continue
        v = m.group(3).strip()
        if BLOCK.match(v):
            block = len(m.group(1))
        elif v[0] in "'\"":
            if not QUOTED[v[0] == '"'].match(v):
                bad.append((no, "a quoted value that goes on after its quote"))
        elif v[0] in "%@`":
            bad.append((no, "a value that starts with a reserved character"))
        elif ": " in v.split(" #")[0]:
            bad.append((no, "': ' inside a plain value"))
    return bad


def check_workflow():
    check(yaml_problems("      - name: 'not in the map' kept (F2)\n") != []
          and yaml_problems("      - name: \"'not in the map' kept (F2)\"\n") == []
          and yaml_problems("  x: '3.13'   # note\n  run: |\n    a: 'b' c\n") == []
          and yaml_problems("  run: a: b\n") != [], "the YAML check knows the forms it guards")
    bad = yaml_problems(read(WORKFLOW))
    check(not bad, "the workflow file parses - GitHub runs the CI %s" % (bad or ""))


def main():
    text = read(RULES)
    print("audit cycle")
    check_cadence(text)
    print("rule matrix")
    check_matrix(text)
    print("scans")
    check_scans()
    print("workflow")
    check_workflow()
    print("release audit: %s" % ("all OK" if not fails else "%d FAILED" % fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
