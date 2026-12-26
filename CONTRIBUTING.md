<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# Development rules

Every change to SHBOXSEARCH and SHBOX FIS follows these rules. They come from
three places:

* the [listing standards of the EDMC plugin browser](https://github.com/EDCD/EDMC-Plugin-Registry/blob/main/docs/STANDARDS.md);
* EDMC's [plugin documentation](https://github.com/EDCD/EDMarketConnector/blob/main/PLUGINS.md);
* the project's own promises to the community.

A change that breaks one of them is not merged.

The rules were last checked on 26.12.2026, against EDMC 6.1.2 and the pre-release 6.1.3-beta3, and PLUGINS.md at its last commit 8320209 (21.01.2026). Section 8 has the audit record. When EDMC releases a new version (pre-releases included), read its changelog and PLUGINS.md again. Then update this file and the plugin in time.

## 1. The game and the community services

* **Read and display only.** Nothing is sent to the game, no key presses, no input of any kind, nothing automated. That is Frontier's EULA.
* **One door to the internet:** every online request goes through `netgate.Gateway`. That covers:
  * one request at a time, with pauses per service;
  * Retry-After and rate-limit headers are followed;
  * at most 50 requests per service and UTC day (shared with the FIS);
  * the offline switch;
  * every attempt is logged.

  Never call `requests`, `urllib` or a socket to the internet anywhere else.
  The FIS, a program of its own without EDMC's `requests`, sends through the same gateway with the standard library's `urllib` as its transport (`FIS/fis/online.py`).
* **Local first.** Ask the network only for what the journal, the database and EDDiscovery's file cannot answer. Keep answers and do not ask twice.
* **The fuel state's automatic request.** The survey asks as it runs, the update check once a day, everything else only on a click. The fuel stop lookup (5.4) is the one request the fuel state starts on its own, only for a ship without a fuel scoop, on two triggers:
  * **low fuel:** at 5 jumps or fewer, when no own refuel point is in reach - at most once per low-fuel phase;
  * **a plotted route:** a route of 2 jumps or more that is one-way with every point known (no refuel stop beside it, no station behind) - whatever the fuel, at most once per plotted route (again after 24 h), asked at the route's last safe point;
  * service `spansh_fuel` in `netgate.py`, with its own cap of 50 per UTC day and Spansh's pause and Retry-After rests (`PACE_WITH`);
  * the switch `refuel_online` in the settings (on by default; off, the plugin sends no request and neither the plugin nor the FIS shows an online answer); the offline switch always wins (nothing is sent, a stored answer is still shown);
  * local first: only when the own refuel points give nothing;
  * a failed request counts too;
  * the answer is cached per 50 ly cell for 24 h (64 cells at most); a failed answer is never cached.

  A new automatic request needs the same: its own service and cap, a switch, local first, a gate and a cache.
* **Public APIs only, never scraping.** Use EDSM `api-v1`, the Spansh `api/...` endpoints and the GitHub REST API. Never parse a web page. A new service needs its API, its fair-use terms, a pause and a daily cap in `netgate.py`.
* **User-Agent:** EDMC's `config.user_agent` first, then `SHBOXSEARCH/<version> (+repository)`.
* There is no lookup of first discoverers at EDSM. Discovery comes from the commander's own journal.

## 2. EDMC's plugin rules

* **Entry points:**
  * `plugin_start3` returns quickly;
  * `plugin_stop` cleans up: it clears the overlay, closes the windows, stops the gateway and closes the database;
  * every hook catches its own errors and logs them, so nothing escapes to EDMC.
* **Only documented imports** from EDMC: `config` (for the plugin's own `shboxsearch_*` settings), `theme`, `myNotebook`, `l10n`, `monitor`, `companion`, `plug.show_error`, `timeout_session` and `ttkHyperlinkLabel`. Read `config` with `get_str` / `get_int` / `get_bool` and a `default=`.
* **Tk only on the main thread.** A background thread never touches a widget, a Tk variable or `after()`. It hands its update to `uithread._ui()`, which queues it and sends the one allowed call: `event_generate()` to the top-level window. While EDMC shuts down (`config.shutting_down`, a property) nothing is sent. `tests/ui_threads.py` checks this statically for every function a worker can reach, across all modules. Keep it green.
* **Never block the main thread.** Anything that may take more than a moment goes through `uithread._run_async`. That includes network requests, journal replays, reading EDDiscovery and scanning files. Hold the database lock only in short slices.
* **Logging:**
  * use the plugin's EDMC logger (`EDMarketConnector.<folder name>`), never `print()` in plugin code;
  * the FIS is a console program of its own, not part of EDMC: its console lines (start banner, addresses, the watchdog's restart note) are its user interface and are printed;
  * helper modules use `logging.getLogger(__name__)`, and `state.py` routes them to the plugin logger;
  * log messages are in English.
* The folder name stays importable (`SHBOXSEARCH`, no hyphen or dot), and every setting key starts with `shboxsearch_`.
* **Module names are shared by all plugins** (PLUGINS.md, "Common resources"). The plugin never puts its folder on `sys.path`; its modules import each other relatively, as members of the plugin's package (`from . import netgate`). The helpers keep a plain import only for running on their own (`if __package__: ... else: ...`). `tests/package_import.py` checks both of EDMC's ways to load a plugin. The one exception is the FIS: in its own Python process, never inside EDMC, it appends the plugin folder to its `sys.path` to use the plugin's pure modules (`FIS/fis/config.py`, `use_plugin_path`).
* **Where code lives:** `load.py` is only the layer EDMC talks to. The shared state and settings are in `state.py`; each part of the plugin has its own module (journal hooks, planning, survey, cockpit, panel, windows, settings page). A new feature gets a new module. A name from another module is used as `module.name`, so tests can replace it and import cycles stay harmless.

## 3. Least privilege

* The release ZIP holds only what the plugin and the FIS run with. Tests, CI, development scripts, logs and the dotfiles are `export-ignore` (see `.gitattributes`). A new file that is not needed at run time gets the same treatment. Code that is no longer used is removed; git history is the archive.
* No new Python package without a reason. EDMC's bundled standard library plus `requests` is the plugin's world; the FIS needs the standard library only. Third-party code is shipped only when it is needed, unchanged where possible, with its own licence (see below).
* Files are read only where they belong: the plugin folder, the journal folder, EDDiscovery's system database (read only), for the plugin and the FIS - only while the commander has the EDDiscovery archive switched on (each off by default) - the journal lines in EDDiscovery's user database (`EDDUser.sqlite`: `JournalEntries`, and of `Commanders` only id and name, never the EDSM API key kept there; read only), and, for the FIS, the plugin's own `shboxsearch_*` keys in EDMC's settings file and - only while the commander has the controls view switched on (off by default) - the game's key bindings (`Options\Bindings`, read only, never written). Nothing else on the PC is touched.
* **The FIS:**
  * By default it serves this PC only: it binds to 127.0.0.1 and accepts only a localhost Host.
  * The home-network mode is the user's choice. In that mode every request from another device needs the access token; the game PC itself (loopback address with a local Host header) does not.
  * The narrow firewall rule is created only after the user's explicit yes.
  * The FIS does not start with EDMC unless the user switches that on.
* No elevated rights, except that one firewall rule after the yes. No services, no autostart entries, no registry changes.

## 4. Licence

* Own code is under the **Mozilla Public License 2.0**. Every own file starts with the 5-line MPL header with SPDX identifier and copyright line (`#`, `//`, `;`, `rem` or `<!-- -->` as the file type needs).
* The notice **"Incompatible With Secondary Licenses" (MPL Exhibit B) is never used** in any file. Through it the code stays compatible with EDMC's GPL-2.0-or-later (MPL section 3.3).
* **Third-party parts** keep their own licence and file. They must be GPL-compatible: MIT, BSD, LGPL, GPL, MPL or Apache-2.0, never "no licence". Each part gets:
  * a `SOURCE.md` with origin, version and checksum;
  * a header naming the change;
  * a line in the README section *Third-party parts*.
* Frontier's data is credited as Frontier's. Data files of outfitting tools such as Coriolis or EDSY are not taken over.

## 5. Code standards

* **PEP 8** as EDMC checks it: `python -m flake8` with the project's `.flake8` (120 characters, third-party files excluded). CI runs it. New code adds no finding.
* **Complexity:** EDMC's limit is 15 (`--max-complexity 15 --select C901`). Every function of the plugin and the FIS keeps it (since 4.12 without exception); the project's `.flake8` sets the same limit and `tests/complexity.py` checks it too. CI enforces both.
* **Readable for a reviewer:** a docstring for every hook, every module and every public function and class (`tests/docstrings.py` checks the plugin and the FIS). Comments explain *why*, not what. Keep files and functions small; new features go into their own module.
* **Splitting code without changing it:** a refactoring that only moves code is checked against the code before it - same tests, and where a window draws, the same widget calls with Tk replaced by a recorder.
* **Tests:** every fix comes with a test that fails without it, and every CI step stays green:
  * the procgen self test (`python procgen.py`, also behind the *Self test* button);
  * `tests/*.py`;
  * `python -m unittest discover` in `FIS/`;
  * flake8 and `tests/complexity.py`;
  * `tests/manifest.py`: after any change to a shipped file run
    `python tests/manifest.py --write` (and in the release commit, after the
    version bump), so `SHBOXSEARCH.manifest` matches the files.

  A change the browser shows is also checked in a browser.
* Python 3.13 is the interpreter EDMC ships (32-bit). Do not use language features newer than that.

## 6. Versions and releases

* **SemVer, strict:** `VERSION` in `state.py` (re-exported by `load.py`) and `__version__` in `FIS/fis/__init__.py` are the same `Major.Minor.Patch` (`tests/package_import.py` checks it). Fixes raise the patch version, features the minor version, and only fundamental changes the major version. Tags carry a leading `v` (`v4.10.1`); the registry's `pluginVer` does not.
* **One commit per fix or feature.** The message says what and why. The version bump and the README section *What changed* come last, in a release commit of their own.
* **Every second release is audited** before its release commit (section 8, `tests/release_audit.py`).
* A release is merged to `main` first. Then it is tagged and published with the ZIP from `git archive` of the merge, with its SHA-256 and a VirusTotal check.
* **AI disclosure:** AI-assisted commits end with the `Co-Authored-By` trailer. Release notes end with the footer from [AI_TRANSPARENCY.md](AI_TRANSPARENCY.md). `AI_TRANSPARENCY.md` and `ai-disclosure.json` are updated before any AI feature runs inside the plugin (none does today).

## 7. For the user

* No command-line parameters for users. Settings live in EDMC's preferences or on the FIS settings page; the FIS asks on its first start and remembers the answers in `fis.ini`.
* The FIS speaks English and German. Every new text gets both (`FIS/web/js/i18n.js`, checked by `test_i18n`).
* The user's data is never overwritten by an update:
  * the database;
  * `fis.ini`;
  * `favourites.json`, `lost_hidden.json` and `vehicle_tanks.json`;
  * `learn_reset.json`, `market_means.json`, `jump_plan.json`, `fis_calls.json`, `panel_sweep.json`,
    `wayfinder_mode.json`, `permit_marks.json`, `return_points.json`, `stats_last.json` and `target_builds.json` (all in `FIS/`,
    written only by the FIS);
  * the saved carrier data.

## 8. Compliance and security audit

Every **second release** gets a compliance and security audit as part of
the pre-release. The audit checks everything against this file and against
EDMC's [PLUGINS.md](https://github.com/EDCD/EDMarketConnector/blob/main/PLUGINS.md)
at its **latest** state. One release may follow an audited one without an
audit; the next needs one. Every release counts, patch releases too.
`tests/release_audit.py` (CI) enforces this from the git tags and the
record below. A release commit cannot pass CI while an audit is due.

**The audit, before the release commit:**

1. Read EDMC's newest release, its pre-release and changelog, and the
   latest PLUGINS.md (note its last commit). If PLUGINS.md changed, update
   section 2 and the matrix below *before* anything else.
2. Go through the matrix: each rule is checked by its tests, and every rule
   marked *audit* is checked by hand against the code.
3. Security: review the changes since the last audit, and by hand the
   FIS's HTTP paths, token handling and file writers.
4. Check every finding against the code. Fix the confirmed ones, one
   commit and one test each. Anything that needs a decision goes to the
   maintainer.
5. Add a line to the record below, with the version, the date, PLUGINS.md's
   last commit and the EDMC versions read. Update the "checked against"
   sentence at the top of this file.

The audit report itself stays with the maintainer. The record and the
matrix are public.

### Rule matrix

Each rule names the CI test that checks it, or *audit* when a person checks
it in every audit. `tests/release_audit.py` checks that every named test
exists and runs in CI, and that no row is dropped.

| Id | Rule (source) | Checked by |
|---|---|---|
| E01 | `load.py` with `plugin_start3(plugin_dir)`, which returns the name (PLUGINS.md, Startup) | `tests/package_import.py`, `tests/integrity.py` |
| E02 | Folder name importable: no `-` or `.` (Avoiding pitfalls) | `tests/package_import.py` |
| E03 | Package plugin: `__init__.py` + `load.py`, relative imports, shared module names (Package plugins) | `tests/package_import.py` |
| E04 | SemVer in `VERSION` / `__version__` (Writing a plugin) | `tests/package_import.py` |
| E05 | Only documented core imports; `plug`, `companion`, `monitor` as documented (Available imports) | `tests/release_audit.py` |
| E06 | `config` only for the plugin's own, prefixed keys; `shutting_down` as a property (Available imports) | `tests/config_keys.py`, `tests/ui_threads.py` |
| E07 | HTTP with `requests`, `config.user_agent` and timeouts, never `urllib` (Available imports, pitfalls) | `tests/netgate_selftest.py`, `tests/release_audit.py` |
| E08 | Logger `appname.<folder>` at module level, no `print()` (Logging) | `tests/release_audit.py` |
| E09 | Anything over ~1 s off the main thread (pitfalls) | `tests/ui_threads.py`, `tests/wal_worker.py`, audit |
| E10 | Tk only through `event_generate()` from a thread, nothing during shutdown (pitfalls) | `tests/ui_threads.py` |
| E11 | Hook signatures and return values: prefs, app, events, CAPI (Plugin hooks) | `tests/package_import.py`, `tests/plugin_hooks.py`, `tests/prefs_layout.py` |
| E12 | Journal: synthetic `StartUp`, `ShutDown` vs `Shutdown`, `state` caveats (Events) | `tests/plugin_hooks.py`, `tests/journal_gap.py`, audit |
| E13 | Dashboard flags from `edmc_data` (Events) | audit - the plugin's own constants in `shipstate.py`, because its modules also run without EDMC (FIS, tests) |
| E14 | CAPI: only `data`, `source_host`, `request_cmdr`; code defensively (CAPI) | audit |
| E15 | Errors: return a string or `plug.show_error`; own widget for routine status (Error messages) | audit |
| E16 | `plugin_stop` stops and joins the worker threads (Shutdown) | `tests/wal_worker.py`, audit |
| E17 | Localisation through `L10n/*.strings`, when used (Localisation) | audit - not used, the FIS is bilingual |
| E18 | ZIP of the plugin folder with its dependencies, no `.pyc` (Distribution) | `tests/manifest.py`, `tests/integrity.py`, `tests/doc_links.py` |
| R01 | Read and display only; nothing sent to the game (section 1) | `tests/release_audit.py`, audit |
| R02 | One door to the internet, 50 a day per service, offline switch, local first (section 1) | `tests/netgate_selftest.py`, `tests/call_count.py`, `tests/localfirst_flow.py`, `tests/release_audit.py`, `tests/refuel_online.py` |
| R03 | No first-discoverer lookups, no scraping (section 1) | audit |
| R04 | Least privilege: ZIP only what runs, no new packages, files read only where they belong (section 3) | `tests/manifest.py`, `tests/release_audit.py`, audit |
| R05 | The FIS: localhost by default, the home network only with the token (section 3) | `FIS/tests/test_api.py` |
| R06 | MPL-2.0 header everywhere, third-party licences and sources (section 4) | `tests/licence_headers.py`, `tests/third_party.py`, `tests/ai_disclosure.py` |
| R07 | flake8, complexity 15, docstrings (section 5) | `tests/complexity.py`, `tests/docstrings.py` |
| R08 | Every fix with a test that fails without it (section 5) | audit |
| R09 | Plugin and FIS share one SemVer version (section 6) | `tests/package_import.py` |
| R10 | No command-line parameters for users; the FIS in English and German (section 7) | `FIS/tests/test_i18n.py`, audit |
| R11 | An audit every second release (this section) | `tests/release_audit.py` |
| S01 | FIS: no path traversal, no DNS rebinding, CSRF guard on POST, constant-time token, brakes (security) | `FIS/tests/test_api.py`, audit |
| S02 | SQL always with parameters; other databases read only (security) | audit |
| S03 | No secrets read: no EDSM key, no cAPI tokens, only the plugin's own EDMC keys (security) | `tests/config_keys.py`, audit |

### Audit record

| Version | Date | PLUGINS.md (last commit) | EDMC read | Scope |
|---|---|---|---|---|
| 4.10.1 | 13.11.2026 | 8320209 (21.01.2026) | 6.1.2 | EDMC plugin-browser listing standards, the whole plugin |
| 5.1.0 | 24.11.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | re-audit of the listing standards |
| 5.2.0 | 05.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | compliance (PLUGINS.md, own rules) and security, the whole plugin and FIS |
| 5.4.0 | 13.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | compliance (PLUGINS.md, own rules) and security, everything since 5.2.0: 5.3.0 and 5.4 (MFD, no-scoop fuel with spansh_fuel, foreign carrier page, LANDING PAD with bgol LandingPad, load time, stats_last.json) |
| 5.4.0 | 15.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | re-audit of the last 5.4 changes since 13.12. (target build, ship sync, threat warning, role check, Powerplay vouchers, ENGINEERS cards): compliance and security |
| 5.6.0 | 19.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | compliance and security, everything since the 15.12. audit: the approach aid that still went into 5.4.0, 5.5.0 (UI) and 5.6 (PLANET 3D, mission marks); by hand the FIS's HTTP paths, token and every file writer; the plugin registry's automated checks (05.12.2026) read |
| 5.5.1 | 19.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | compliance and security, everything since 5.5.0: the fixes from a combat zone (threat warning, hull and module age, ammunition, life support, TARGET and the cockpit displays in a fight, EDMC's config.toml read) and the security fixes of the 19.12. audit of 5.6 (user files never saved over as empty, connection timeout, Host check on the settings POST, '%' in read-only SQLite paths) |
| 5.6.0 | 20.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | re-audit of everything since 19.12. (search model, name-only level, STAR CHART NEARBY, conflict missions, faction standing, situation scan, GALAXY rework): compliance and security; every FIS endpoint and page by hand, desktop, tablet and phone |
| 5.6.0 | 22.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | re-audit of the limpet calibration and the fixes since 20.12.: compliance and security; the logic of the task flow, search, routes and mining replayed against own journals |
| 5.6.0 | 24.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | re-audit of everything since 22.12. (planets and rings in 3D, the cockpit display's instruments, the reworked GALAXY, BRIEFING and SHIP pages, the journal gap watch, map orientation, panel sweep notes) by two independent readers, compliance and security; the findings fixed with a test each; the changed pages by hand in all six themes |
| 5.6.0 | 26.12.2026 | 8320209 (21.01.2026) | 6.1.2, 6.1.3-beta3 | everything since 24.12. (plans built outside the lock, one database connection per FIS request, screenshots from space, themes across windows, the home-network brake) by an independent reader, compliance and security; its three findings fixed with a test each |
