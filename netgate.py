# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
netgate.py - the plugin's one door to the internet
==================================================
EDSM and Spansh are community services under heavy load. Every request the
plugin makes goes through one Gateway, which keeps them polite:

* one request at a time, never in parallel;
* a minimum pause between two requests to the same service
  (EDSM 2 s, Spansh 1 s, GitHub 60 s), with a little random spread;
* the service's own rate-limit headers are followed: when EDSM says only a
  few requests are left until its reset, the pause grows to spread them
  over the rest of the window, and at zero the service rests until then;
* 429 / 503 answers: wait as long as Retry-After says (or 5 s, 10 s, 20 s
  ... up to 120 s), at most 3 tries - then the service rests for the rest
  of the EDMC session. A wait longer than 120 s is not slept through: the
  service rests until then and the caller gets nothing;
* an honest User-Agent: EDMC's own (config.user_agent, as EDMC asks of
  plugins) followed by the plugin version and the repository address, so
  the operators can see who asks and reach us;
* at most DAILY_CAP requests per service and UTC day (EDSM, Spansh: 50 -
  a 50 ly survey needs about 5; GitHub's update check: 50 too, though it
  asks once a day); then the service rests until midnight UTC;
* NS4 (5.4): "spansh_fuel", the one automatic lookup (refuel stops for a
  ship without a fuel scoop), has its own cap of 50 but shares Spansh's
  pace (PACE_WITH): one Spansh server, one pause between two requests, and
  a rest Spansh asked for (Retry-After, rate limit) holds both - the
  daily-cap rest and a rest until the restart stay each service's own;
* an offline switch: nothing is sent at all;
* every attempt is recorded (time, service, endpoint, HTTP status, ok,
  duration) for the call log in the database.

Standard library only (plus `requests` when EDMC provides it).
"""

from __future__ import annotations

import email.utils
import logging
import random
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore

REPO_URL = "https://github.com/Shodanki/EDMC_BOXSEARCH"

# minimum seconds between two requests to the same service
MIN_INTERVAL = {"edsm": 2.0, "spansh": 1.0, "spansh_fuel": 1.0, "github": 60.0}
DEFAULT_INTERVAL = 2.0
JITTER = 0.2              # pause * (1 .. 1.2)
MAX_ATTEMPTS = 3          # tries on 429 / 503
BACKOFF_BASE = 5.0        # 5, 10, 20 ... seconds
MAX_WAIT = 120.0          # longer waits are not slept through
MAX_REST = 3600.0         # a rate-limit reset further away than this is capped
RETRY_STATUS = (429, 503)
SESSION_REST = float("inf")
# requests per UTC day (user, 10.11.); every service with a pause has a cap (V-03, audit 05.12.)
DAILY_CAP = {"edsm": 50, "spansh": 50, "spansh_fuel": 50, "github": 50}
# NS4 (5.4): services that keep the pause of another one (the same server); their caps stay apart
PACE_WITH = {"spansh_fuel": "spansh"}


CAP_WHY = "daily cap"       # the reason of the daily-cap rest (never shared, see _shared_rest)


def _pace_key(service: str) -> str:
    """The key of the pause clock (_next_ok) a service waits on."""
    return PACE_WITH.get(service, service)


def user_agent(version: str, base: str = "") -> str:
    """Ours, appended to EDMC's own (config.user_agent) when there is one."""
    own = "SHBOXSEARCH/%s (EDMC plugin; +%s)" % (version or "?", REPO_URL)
    return ("%s %s" % (base.strip(), own)) if base and base.strip() else own


def _retry_after(value: Optional[str], now: float) -> Optional[float]:
    """Seconds from a Retry-After header (delta seconds or HTTP date)."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    return max(0.0, when.timestamp() - now)


def _header_int(headers: Any, name: str) -> Optional[int]:
    try:
        v = headers.get(name)
    except Exception:
        return None
    if v is None:
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


class Gateway:
    """
    request(service, method, url, endpoint=..., **kw) -> response or None.

    None means: no answer to use - offline, the service is resting, or the
    network failed. The caller stops asking that service for now; its local
    and cached data still count.
    """

    def __init__(self, version: str = "",
                 session_factory: Optional[Callable[[], Any]] = None,
                 clock: Callable[[], float] = time.time,
                 rand: Callable[[], float] = random.random,
                 base_ua: str = ""):
        self.ua = user_agent(version, base_ua)
        self._factory = session_factory or (requests.Session if requests else None)
        self._clock = clock
        self._rand = rand
        self._lock = threading.Lock()          # one request at a time
        self._rec_lock = threading.Lock()
        self._stop = threading.Event()
        self._sessions: Dict[str, Any] = {}
        self._next_ok: Dict[str, float] = {}   # earliest time of the next request
        self._rest_until: Dict[str, float] = {}
        self._rest_why: Dict[str, str] = {}
        self.records: List[Tuple[float, str, str, int, bool, int]] = []
        self.calls: Dict[str, int] = {}       # this session, per service
        self._day: Dict[str, Tuple[int, int]] = {}  # service -> (UTC day, count)
        self._others: Optional[Callable[[], Dict[str, int]]] = None
        self._others_seen: Dict[str, Tuple[int, int]] = {}  # service -> (UTC day, count taken)
        self.offline = False

    # ----------------------------------------------------------- status
    @property
    def usable(self) -> bool:
        """False when the requests module is missing: then nothing is ever
        sent."""
        return self._factory is not None

    def resting(self, service: str) -> Optional[str]:
        """Why the service is resting, or None when it may be asked - its own
        rest, or a timed rest of a service it shares the pace with (PACE_WITH)."""
        return self._own_rest(service) or self._shared_rest(service)

    def _shared_rest(self, service: str) -> Optional[str]:
        """A timed rest (not the daily cap, not until restart) of another
        service on the same pace clock, e.g. Spansh's Retry-After."""
        key = _pace_key(service)
        for other in [s for s in list(self._rest_until) if s != service and _pace_key(s) == key]:
            if self._rest_until.get(other) == SESSION_REST or self._rest_why.get(other, "").startswith(CAP_WHY):
                continue
            why = self._own_rest(other)
            if why:
                return "%s: %s" % (other, why)
        return None

    def _own_rest(self, service: str) -> Optional[str]:
        """Why the service itself is resting, or None."""
        until = self._rest_until.get(service)
        if until is None:
            return None
        if until != SESSION_REST and self._clock() >= until:
            self._rest_until.pop(service, None)
            self._rest_why.pop(service, None)
            return None
        why = self._rest_why.get(service, "resting")
        if until == SESSION_REST:
            # M4: the same gateway runs in EDMC and in the FIS - say neither
            return "%s - resting until the program restarts" % why
        return "%s - resting until %s UTC" % (
            why, time.strftime("%H:%M", time.gmtime(until)))

    def today(self, service: str) -> int:
        """Requests to the service on the current UTC day."""
        day, n = self._day.get(service, (-1, 0))
        return n if day == int(self._clock() // 86400) else 0

    def seed_today(self, counts: Dict[str, int]) -> None:
        """Counts from the database call log, so an EDMC restart does not
        reset the daily cap."""
        day = int(self._clock() // 86400)
        for svc, n in counts.items():
            self._day[svc] = (day, max(int(n), self.today(svc)))

    def watch_others(self, counts: Callable[[], Dict[str, int]]) -> None:
        """
        Another program's requests today (the FIS's fis_calls.json) that
        share the daily cap.

        A4 gap (audit 05.12.2026): the start-up seed holds what the other
        program had sent by then; what it sends later is added before each
        request here, so plugin and FIS keep one cap while both run.
        """
        self._others = counts
        day = int(self._clock() // 86400)
        self._others_seen = {k: (day, int(n)) for k, n in self._others_now().items()}

    def _others_now(self) -> Dict[str, int]:
        if self._others is None:
            return {}
        try:
            return dict(self._others() or {})
        except Exception:
            return {}

    def _take_others(self, service: str) -> None:
        """Add what the other program sent since the last look."""
        if self._others is None:
            return
        day = int(self._clock() // 86400)
        n = int(self._others_now().get(service, 0))
        seen_day, seen = self._others_seen.get(service, (day, 0))
        if seen_day != day:
            seen = 0
        if n > seen:
            self._day[service] = (day, self.today(service) + n - seen)
            self._others_seen[service] = (day, n)

    def status(self, service: str) -> Tuple[bool, str]:
        """(ready, why) for one service - for the settings page: requests
        missing, offline, resting, or how many calls today (against the
        daily cap)."""
        if not self.usable:
            return False, "requests module missing"
        if self.offline:
            return False, "offline mode"
        why = self.resting(service)
        if why:
            return False, why
        cap = DAILY_CAP.get(service)
        if cap:
            return True, "ready (%d of %d today)" % (self.today(service), cap)
        return True, "ready (%d calls this session)" % self.calls.get(service, 0)

    def drain(self) -> List[Tuple[float, str, str, int, bool, int]]:
        """Recorded attempts since the last drain: (ts, service, endpoint,
        http status or 0, ok, milliseconds)."""
        with self._rec_lock:
            out, self.records = self.records, []
        return out

    def stop(self) -> None:
        """Wake every waiting request; nothing more is sent."""
        self._stop.set()

    # ----------------------------------------------------------- internals
    def _rest(self, service: str, until: float, why: str) -> None:
        self._rest_until[service] = until
        self._rest_why[service] = why
        logger.warning("%s: %s", service, self.resting(service) or why)

    def _wait(self, seconds: float) -> bool:
        """Sleep, but wake on stop(). False when stopped."""
        if seconds > 0:
            self._stop.wait(seconds)
        return not self._stop.is_set()

    def _session(self, service: str) -> Any:
        s = self._sessions.get(service)
        if s is None:
            s = self._factory()
            try:
                s.headers.update({"User-Agent": self.ua})
            except Exception:
                pass
            self._sessions[service] = s
        return s

    def _record(self, service: str, endpoint: str, status: int, ok: bool,
                started: float) -> None:
        ms = int(max(0.0, self._clock() - started) * 1000)
        with self._rec_lock:
            self.records.append((self._clock(), service, endpoint, int(status),
                                 bool(ok), ms))
        self.calls[service] = self.calls.get(service, 0) + 1
        self._day[service] = (int(self._clock() // 86400), self.today(service) + 1)

    def _pace_from_headers(self, service: str, resp: Any) -> None:
        """Follow X-Rate-Limit-Remaining / -Reset (EDSM sends them)."""
        headers = getattr(resp, "headers", None)
        if headers is None:
            return
        remaining = _header_int(headers, "X-Rate-Limit-Remaining")
        reset = _header_int(headers, "X-Rate-Limit-Reset")
        if remaining is None or reset is None or reset <= 0:
            return
        now = self._clock()
        # EDMC reads Reset as a Unix time, EDDI as seconds to go - accept both
        if reset > 1_000_000_000:
            reset = int(reset - now)
            if reset <= 0:
                return
        reset = min(reset, MAX_REST)
        if remaining <= 0:
            self._rest(service, now + reset, "rate limit used up")
            return
        spread = reset / float(remaining)
        if spread > MAX_WAIT:
            # too slow to wait for in a worker: rest instead of sleeping
            self._rest(service, now + spread, "rate limit nearly used up")
            return
        if spread > MIN_INTERVAL.get(service, DEFAULT_INTERVAL):
            self._next_ok[_pace_key(service)] = max(self._next_ok.get(_pace_key(service), 0.0),
                                                    now + spread)

    # ----------------------------------------------------------- request
    def request(self, service: str, method: str, url: str, endpoint: str = "",
                **kw: Any) -> Any:
        """Send one request to a community service, or return None without
        sending: offline, stopped, resting or the daily cap reached. Paces
        the calls (minimum interval with jitter), records every call,
        follows Retry-After and the rate-limit headers, retries 429/5xx a
        few times and rests the service when it keeps refusing. Returns the
        response; the caller checks its content."""
        if not self.usable or self.offline or self._stop.is_set():
            return None
        if self.resting(service):
            return None
        endpoint = endpoint or url
        attempt = 0
        waited_for = None                          # the _next_ok this thread has waited out
        while True:
            # A6 (5.1.0): one request at a time still (the lock is held while
            # a request is out), but the pause before it is waited OUTSIDE the
            # lock - a service waiting its turn (up to MAX_WAIT) no longer
            # holds up the others. After the wait it sends, unless another
            # request to the service went out meanwhile (then it waits again).
            with self._lock:
                if self._stop.is_set() or self.resting(service) or self._capped(service):
                    return None
                due = self._next_ok.get(_pace_key(service), 0.0)
                gap = due - self._clock()
                if gap <= 0 or due == waited_for:
                    waited_for = None
                    done, resp, attempt = self._attempt(service, method, url, endpoint, attempt, kw)
                    if done:
                        return resp
                    continue                       # a retry: its wait is set in _next_ok
                waited_for = due
            if not self._wait(gap):
                return None

    def _capped(self, service: str) -> bool:
        """The daily cap is reached: the service rests until midnight UTC."""
        cap = DAILY_CAP.get(service)
        if cap:
            self._take_others(service)
        if cap and self.today(service) >= cap:
            midnight = (int(self._clock() // 86400) + 1) * 86400.0
            self._rest(service, midnight, "%s of %d requests reached" % (CAP_WHY, cap))
            return True
        return False

    def _attempt(self, service: str, method: str, url: str, endpoint: str, attempt: int,
                 kw: Dict[str, Any]) -> Tuple[bool, Any, int]:
        """Under the lock: send one request. (True, response or None, n) when
        the caller is answered; (False, None, n) for a retry after the wait
        set in _next_ok."""
        started = self._clock()
        pause = MIN_INTERVAL.get(service, DEFAULT_INTERVAL)
        self._next_ok[_pace_key(service)] = started + pause * (1.0 + JITTER * self._rand())
        try:
            resp = self._session(service).request(method, url, **kw)
        except Exception as e:
            self._record(service, endpoint, 0, False, started)
            logger.warning("%s %s failed: %s", service, endpoint, e)
            return True, None, attempt
        status = int(getattr(resp, "status_code", 0) or 0)
        self._record(service, endpoint, status, status == 200, started)
        if status not in RETRY_STATUS:
            self._pace_from_headers(service, resp)
            return True, resp, attempt
        attempt += 1
        if attempt >= MAX_ATTEMPTS:
            self._rest(service, SESSION_REST, "HTTP %d after %d tries" % (status, attempt))
            return True, None, attempt
        headers = getattr(resp, "headers", None) or {}
        wait = _retry_after(headers.get("Retry-After"), self._clock())
        if wait is None:
            wait = BACKOFF_BASE * (2 ** (attempt - 1))
            wait *= 1.0 + JITTER * self._rand()
        if wait > MAX_WAIT:
            self._rest(service, self._clock() + wait, "HTTP %d, asked to wait %d s" % (status, wait))
            return True, None, attempt
        logger.info("%s: HTTP %d, waiting %.0f s (try %d of %d)",
                    service, status, wait, attempt + 1, MAX_ATTEMPTS)
        self._next_ok[_pace_key(service)] = self._clock() + wait
        return False, None, attempt
