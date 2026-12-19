# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""A4 (5.1.0): the FIS's own online requests per UTC day in fis_calls.json -
counted across FIS restarts, and the plugin counts them into its cap."""
import builtins
import glob
import json
import os
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import callcount as cc  # noqa: E402


_REAL_OPEN = builtins.open


def _locked(path):
    """open() of `path` fails like a file held by a virus scanner; other files work."""
    def fake(file, *a, **kw):
        if os.path.abspath(str(file)) == os.path.abspath(path):
            raise PermissionError(13, "locked")
        return _REAL_OPEN(file, *a, **kw)
    return mock.patch("builtins.open", side_effect=fake)


def _bytes(path):
    with _REAL_OPEN(path, "rb") as fh:
        return fh.read()


def fails_closed():
    """Audit 5.6 S-1: the count feeds the daily cap, so a file that cannot
    be read or is broken counts as the cap used up - never as 0."""
    sys.path.insert(0, os.path.join(HERE, "tests"))
    import plugin_pkg
    plugin_pkg.import_plugin()
    from SHBOXSEARCH import netgate

    def shut(got):
        """Every capped service at its cap or above: nothing may be sent today."""
        return all(got.get(k, 0) >= cap for k, cap in netgate.DAILY_CAP.items())
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, cc.FILE_NAME)
        t = [86400.0 * 20000 + 3600]
        clock = lambda: t[0]                               # noqa: E731
        cc.add(path, {"spansh": 3}, clock)
        before = _bytes(path)
        with _locked(path):
            assert shut(cc.today(path, clock)), "cannot be read now: closed"
            assert shut(cc.add(path, {"spansh": 1}, clock)), "add while busy: closed"
        assert _bytes(path) == before, "the busy file was not written"
        assert cc.today(path, clock) == {"spansh": 3}
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('{"day": 20000, "counts": {"spansh": 4')       # cut off
        assert shut(cc.today(path, clock)), "a broken file: closed, not 0"
        after = cc.add(path, {"spansh": 1}, clock)
        assert shut(after) and after["spansh"] == netgate.DAILY_CAP["spansh"] + 1, after
        bad = glob.glob(path + ".bad-*")
        assert len(bad) == 1 and _bytes(bad[0]) == b'{"day": 20000, "counts": {"spansh": 4', bad
        assert shut(cc.today(path, clock)), "the day stays closed once the broken file is set aside"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"day": 20000, "counts": {"spansh": "many"}}, fh)
        assert shut(cc.today(path, clock)), "a wrong layout: closed"
        t[0] += 86400                                      # next UTC day: the file is old, from 0
        cc.add(path, {"spansh": 1}, clock)
        assert cc.today(path, clock) == {"spansh": 1}, "the next day starts at 0"
        # a broken file nobody rewrote since an earlier UTC day closes nothing today
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        os.utime(path, (t[0] - 86400, t[0] - 86400))
        assert cc.today(path, clock) == {}, "yesterday's broken file: no count of today"
        assert cc.add(path, {"spansh": 2}, clock) == {"spansh": 2}, "set aside, today from 0"
        assert len(glob.glob(path + ".bad-*")) == 2, "the earlier .bad file is kept"
        with _locked(path):
            os.utime(path, (t[0] - 86400, t[0] - 86400))
            assert cc.today(path, clock) == {}, "yesterday's file that cannot be read: no count of today"
            os.utime(path, (t[0], t[0]))
            assert shut(cc.today(path, clock)), "today's file that cannot be read: closed"
        # the plugin's gateway: the FIS's broken count keeps the cap shut
        gw = netgate.Gateway("t", clock=clock)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        gw.seed_today({k: cc.today(path, clock).get(k, 0) for k in netgate.DAILY_CAP})
        assert all(gw._capped(k) for k in netgate.DAILY_CAP), "no service may send today"
    assert set(cc.SERVICES) >= set(netgate.DAILY_CAP) and cc.CLOSED >= max(netgate.DAILY_CAP.values()), \
        "CLOSED reaches every capped service's cap"
    print("call count fails closed: ok")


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
        assert cc.today(path, clock) != {}, "a broken file does not count as none (audit 5.6 S-1)"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"day": "x"}, fh)
        assert cc.today(path, clock) != {}
    assert cc.plugin_path("P").replace("\\", "/") == "P/FIS/fis_calls.json"
    with open(os.path.join(HERE, "load.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert "ST.db.external_calls_since(day0, k) + fis_calls.get(k, 0)" in src, "plugin seeds with the FIS's count"
    seeded_at_start()
    fails_closed()
    print("call count: ok")


if __name__ == "__main__":
    main()
