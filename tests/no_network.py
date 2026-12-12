# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS4 (5.4.0, review): no test may reach the internet. Neither this PC nor the
CI image has `requests`, so a test that leaves the plugin's gateway live
would send nothing here - and a real request wherever `requests` exists
(the 5.4 fuel stop lookup starts on its own, from the fuel worker).

Each hook-driving test below runs in its own process with a fake
`requests` module that records and refuses every call; it must still pass
and send nothing (worker threads included).

    python tests/no_network.py      (from the plugin folder)
"""
import os
import runpy
import subprocess
import sys
import threading
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = ("ship_sync.py", "ship_swap_fuel.py", "no_scoop.py", "refuel_guard.py", "refuel_route.py", "plugin_hooks.py")
MARK = "NO-NETWORK SENT:"


def _fake_requests(sent):
    """A `requests` module whose sessions record and refuse every call."""
    mod = types.ModuleType("requests")

    class Session:
        def __init__(self):
            self.headers = {}

        def request(self, method, url, **kw):
            sent.append((threading.current_thread().name, method, url))
            raise ConnectionError("no_network: blocked")

        def get(self, url, **kw):
            return self.request("GET", url, **kw)

        def post(self, url, **kw):
            return self.request("POST", url, **kw)

        def close(self):
            pass

    mod.Session = Session
    mod.RequestException = Exception
    mod.get = lambda url, **kw: Session().request("GET", url, **kw)
    mod.post = lambda url, **kw: Session().request("POST", url, **kw)
    return mod


def child(name):
    """Run one test script with the refusing `requests`; print what it sent."""
    sent = []
    sys.modules["requests"] = _fake_requests(sent)
    script = os.path.join(HERE, name)
    sys.argv = [script]
    sys.path.insert(0, HERE)
    os.chdir(ROOT)
    code = 0
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        code = e.code or 0
    end = time.time() + 5.0                  # the workers it started (SHBOX-fuel ...) finish
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.name.startswith("SHBOX"):
            t.join(max(0.0, end - time.time()))
    sys.stdout.write("\n%s %d %s\n" % (MARK, len(sent), sent[:3]))
    sys.stdout.flush()
    os._exit(int(code))


def main():
    fails = 0
    for name in SCRIPTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--run", name], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith(MARK)), "")
        ok = r.returncode == 0 and line.startswith(MARK + " 0 ")
        print("  [%s] %s with a refusing requests: exit %s, %s" % ("OK" if ok else "FAIL", name, r.returncode,
                                                                   line or "no report"))
        if not ok:
            fails += 1
            print("\n".join((r.stdout + r.stderr).splitlines()[-15:]))
    print("no network: %s" % ("all OK" if not fails else "%d FAILED" % fails))
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run":
        child(sys.argv[2])
    sys.exit(main())
