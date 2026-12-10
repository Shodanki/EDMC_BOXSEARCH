# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Third-party files are what their SOURCE.md says (V-05, audit 05.12.2026).

Every SOURCE.md names the files it ships with their SHA-256; a file next to
the SOURCE.md that is named with a hash must still have that hash, and every
third-party folder has a SOURCE.md and a licence text.

    python tests/third_party.py      (from the plugin folder)
"""
import glob
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ("regionmap", "edts_pgnames", "landingpad", "FIS/fis/vendor", "FIS/web/vendor/three")
PAIR = re.compile(r"`([\w./-]+)`[^`\n]*?`([0-9a-f]{64})`")


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    fails, checked = [], 0
    for folder in FOLDERS:
        base = os.path.join(ROOT, *folder.split("/"))
        src = os.path.join(base, "SOURCE.md")
        if not os.path.isfile(src):
            fails.append("%s: no SOURCE.md" % folder)
            continue
        if not (glob.glob(os.path.join(base, "LICENSE*")) or folder == "FIS/fis/vendor"):
            fails.append("%s: no licence text" % folder)     # qrcodegen keeps it as its header
        with open(src, encoding="utf-8") as fh:
            text = fh.read()
        for name, want in PAIR.findall(text):
            path = os.path.join(base, *name.split("/"))
            if not os.path.isfile(path):
                continue                                     # an upstream file we took from, not shipped
            checked += 1
            if sha(path) != want:
                fails.append("%s/%s: SHA-256 differs from SOURCE.md" % (folder, name))
        if folder == "FIS/web/vendor/three" and "three.module.js" not in dict(PAIR.findall(text)):
            fails.append("three: SOURCE.md names no hash of three.module.js")
    for f in fails:
        print("  FAIL %s" % f)
    print("third party: %s (%d hashes checked)" % ("all OK" if not fails else "%d FAILED" % len(fails), checked))
    return 1 if fails or not checked else 0


if __name__ == "__main__":
    sys.exit(main())
