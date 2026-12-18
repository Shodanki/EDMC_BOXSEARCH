# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""A4 (5.1.0): the FIS's own online requests per UTC day in fis_calls.json -
counted across FIS restarts, and the plugin counts them into its cap."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import callcount as cc  # noqa: E402


def seeded_at_start():
    """The plugin's start-up seeding for real (audit 05.12.2026): the call
    log plus the FIS's file, for every capped service, and what the FIS
    sends later counts too - a missing import there would only log."""
    from unittest import mock
    sys.path.insert(0, os.path.join(HERE, "tests"))
    import plugin_pkg
    load = plugin_pkg.import_plugin()
    from SHBOXSEARCH import netgate, state
    from SHBOXSEARCH.sysdb import SystemDB
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "FIS"))
        fis_file = cc.plugin_path(d)
        cc.add(fis_file, {"spansh": 5})
        db = SystemDB(os.path.join(d, "t.sqlite"))
        errors = []
        with mock.patch.object(load, "_PLUGIN_DIR", d), mock.patch.object(state.ST, "db", db),                 mock.patch.object(state.ST, "net", netgate.Gateway("t")),                 mock.patch.object(load.logger, "exception", lambda *a, **k: errors.append(a)):
            db.external_calls_since = lambda day0, k: {"edsm": 3}.get(k, 0)
            load._seed_daily_caps()
            gw = state.ST.net
            seeded = {k: gw.today(k) for k in netgate.DAILY_CAP}
            cc.add(fis_file, {"spansh": 2})
            gw._take_others("spansh")
            later = gw.today("spansh")
        db.cx.close()
    assert not errors, errors
    assert seeded == {"edsm": 3, "spansh": 5, "spansh_fuel": 0, "github": 0}, seeded
    assert later == 7, "the FIS's 2 later requests count too (%d)" % later


def main():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, cc.FILE_NAME)
        t = [86400.0 * 20000 + 3600]                       # a day, 01:00 UTC
        clock = lambda: t[0]                               # noqa: E731
        assert cc.today(path, clock) == {} and cc.today(None) == {}
        assert cc.add(path, {"spansh": 2}, clock) == {"spansh": 2}
        assert cc.add(path, {"spansh": 1, "edsm": 0}, clock) == {"spansh": 3}
        assert cc.today(path, clock) == {"spansh": 3}, "kept across a restart (read back from the file)"
        t[0] += 86400                                      # next UTC day: from 0
        assert cc.today(path, clock) == {}
        assert cc.add(path, {"spansh": 1}, clock) == {"spansh": 1}
        assert [f for f in os.listdir(d) if f.endswith(".tmp")] == [], "no temporary file left"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        assert cc.today(path, clock) == {}, "a broken file counts as none"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"day": "x"}, fh)
        assert cc.today(path, clock) == {}
    assert cc.plugin_path("P").replace("\\", "/") == "P/FIS/fis_calls.json"
    with open(os.path.join(HERE, "load.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert "ST.db.external_calls_since(day0, k) + fis_calls.get(k, 0)" in src, "plugin seeds with the FIS's count"
    seeded_at_start()
    print("call count: ok")


if __name__ == "__main__":
    main()
