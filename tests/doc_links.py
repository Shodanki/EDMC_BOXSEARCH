# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
No dead links in the download (V-01, audit 05.12.2026).

Every relative link or image in a shipped .md file (a file of
SHBOXSEARCH.manifest) must point at a file the download carries. Screenshots
and the rule book are export-ignore, so the shipped texts name them by
their GitHub address instead.

    python tests/doc_links.py      (from the plugin folder)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|<img[^>]+src=\"([^\"]+)\"|^\[[^\]]+\]:\s*(\S+)",
                  re.M)


def shipped():
    """The paths SHBOXSEARCH.manifest lists - what the download carries."""
    with open(os.path.join(ROOT, "SHBOXSEARCH.manifest"), encoding="utf-8") as fh:
        return {ln.split("  ", 1)[1].strip() for ln in fh if ln.strip() and not ln.startswith("#")}


def dead_links(files):
    """(file, link) for every relative link that leaves the download."""
    out = []
    for rel in sorted(f for f in files if f.endswith(".md")):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            text = fh.read()
        text = re.sub(r"```.*?```", "", text, flags=re.S)        # code blocks are no links
        for m in LINK.finditer(text):
            target = next(g for g in m.groups() if g)
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                continue                                      # https:, mailto:, an anchor
            path = target.split("#", 1)[0].split("?", 1)[0]
            if not path:
                continue
            norm = os.path.normpath(os.path.join(os.path.dirname(rel), path)).replace(os.sep, "/")
            if norm not in files and not any(f.startswith(norm.rstrip("/") + "/") for f in files):
                out.append((rel, target))
    return out


def main():
    files = shipped()
    dead = dead_links(files)
    for rel, target in dead:
        print("  dead link in %s: %s" % (rel, target))
    ok = not dead and "README.md" in files
    print("doc links: %s (%d shipped .md files)" % ("all OK" if ok else "%d dead" % len(dead),
                                                    sum(f.endswith(".md") for f in files)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
