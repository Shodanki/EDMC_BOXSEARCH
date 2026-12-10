# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Every own file carries the MPL-2.0 header with SPDX (V-04, audit 05.12.2026).

CONTRIBUTING.md: every own file has the 5-line MPL-2.0 header - in .md files
as an HTML comment, in YAML and git files as # lines. Not checked: files
that cannot hold a comment (JSON, images, the generated manifest), licence
texts, and third-party code shipped unchanged or derived (those carry their
own licence; their SOURCE.md files are our text and are checked). Derived
third-party files must name their own SPDX licence.

    python tests/licence_headers.py      (from the plugin folder)
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_COMMENT = (".json", ".webmanifest", ".png", ".jpg", ".ico", ".gz", ".sqlite")
NOT_OURS = {
    "LICENSE", "SHBOXSEARCH.manifest",
    "FIS/fis/vendor/qrcodegen.py",                              # MIT, full licence as its header
    "FIS/web/vendor/three/LICENSE",
    "FIS/web/vendor/three/three.module.js",                     # MIT, unchanged, own licence line
    "FIS/web/vendor/three/addons/controls/OrbitControls.js",    # MIT, unchanged, LICENSE next to it
    "regionmap/LICENSE", "regionmap/RegionMapData.py",          # MIT, unchanged, LICENSE next to it
    "edts_pgnames/LICENSE.txt",
    "landingpad/LICENSE",                                       # GPL-2.0, unchanged
}
DERIVED = {"regionmap/__init__.py": "MIT", "edts_pgnames/pgnames.py": "BSD-3-Clause",
           "edts_pgnames/pgdata.py": "BSD-3-Clause", "edts_pgnames/_geom.py": "BSD-3-Clause",
           "edts_pgnames/__init__.py": "BSD-3-Clause", "landingpad/__init__.py": "GPL-2.0-or-later"}


def head(path, n=20):
    with open(os.path.join(ROOT, path), encoding="utf-8", errors="replace") as fh:
        return "".join(fh.readline() for _ in range(n))


def main():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                           check=True).stdout.split()
    fails = []
    for f in files:
        if f.endswith(NO_COMMENT) or f in NOT_OURS:
            continue
        top = head(f)
        if f in DERIVED:
            want = DERIVED[f]
            if want and "SPDX-License-Identifier: %s" % want not in top:
                fails.append("%s: derived, no SPDX %s" % (f, want))
            continue
        if "SPDX-License-Identifier: MPL-2.0" not in head(f, 8) or "Mozilla Public" not in top:
            fails.append(f)
        if "Incompatible With Secondary Licenses" in top:
            fails.append("%s: the forbidden notice" % f)
    for f in fails:
        print("  no MPL-2.0 header: %s" % f)
    print("licence headers: %s (%d files)" % ("all OK" if not fails else "%d FAILED" % len(fails), len(files)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
