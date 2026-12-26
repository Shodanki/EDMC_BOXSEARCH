# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6.0 (G5): the step-by-step guide (docs/GUIDE.md, docs/GUIDE.de.md) and the
help that points at it stay in step:

  every button of the probe window is explained in its "?" help;
  every link into the guide - the probe help's and the FIS's per language -
  ends at a heading that exists;
  every picture the guides show is there, and both guides show the same ones.

    python tests/guide_help.py      (from the plugin folder)
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import plugin_pkg  # noqa: E402
plugin_pkg.stub_edmc()
plugin_pkg.package()
from SHBOXSEARCH import probehelp  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def read(*parts: str) -> str:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def anchors(md: str) -> set:
    """GitHub's heading anchors: lower case, punctuation out, spaces to hyphens."""
    out = set()
    for line in md.splitlines():
        m = re.match(r"#{1,6}\s+(.*)", line)
        if m:
            a = re.sub(r"[^\w\- ]", "", m.group(1).strip().lower()).replace(" ", "-")
            out.add(a)
    return out


guides = {"en": read("docs", "GUIDE.md"), "de": read("docs", "GUIDE.de.md")}
heads = {k: anchors(v) for k, v in guides.items()}

print("probe window: every button explained")
src = read("probewin.py")
labels = set(re.findall(r'tk\.(?:Button|Checkbutton|Label)\(\w+, text="([^"]+)"', src)) - {"?"}
explained = set()
for name, _ in probehelp.BUTTONS:
    explained.update(p.strip() for p in name.split("+"))
check(labels and labels <= explained, "explained: %s" % sorted(labels - explained or labels))
check(max(len(x) for line in probehelp.help_lines() for x in line.split("\n")) <= 100,
      "the help fits a 100-column window")

print("links into the guide end at a heading")
base, _, anchor = probehelp.GUIDE_URL.partition("#")
check(base.endswith("/blob/main/docs/GUIDE.md") and anchor in heads["en"], "probe help -> #%s" % anchor)
ui = read("FIS", "web", "js", "ui.js")
pairs = re.findall(r'(\w+): \[\s*"([^"]+)",\s*"([^"]+)"\]', ui[ui.index("GUIDE_ANCHORS"):ui.index("export function guideLink")])
check(len(pairs) == 4, "four FIS guide places: %s" % [p[0] for p in pairs])
for part, en, de in pairs:
    check(en in heads["en"] and de in heads["de"], "FIS %s -> #%s / #%s" % (part, en, de))
for view in ("briefing.js", "galaxy.js", "settings.js"):
    used = re.findall(r'guideLink\("(\w+)"\)', read("FIS", "web", "js", "views", view))
    check(used and all(u in {p[0] for p in pairs} for u in used), "%s links to %s" % (view, used))

print("pictures")
imgs = {k: re.findall(r"!\[[^\]]*\]\((img/[^)]+)\)", v) for k, v in guides.items()}
check(imgs["en"] and imgs["en"] == imgs["de"], "both guides show the same pictures: %s" % imgs["en"])
for rel in imgs["en"]:
    check(os.path.isfile(os.path.join(ROOT, "docs", rel)), "docs/%s is there" % rel)
check("docs export-ignore" in read(".gitattributes"), "the guide stays out of the download")

print("failures: %d" % fails)
raise SystemExit(1 if fails else 0)
