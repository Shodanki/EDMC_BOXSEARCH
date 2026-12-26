<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# SHBOXSEARCH v5.6.0

> **AI disclosure (Art. 50 EU AI Act):** developed with the help of the AI
> assistant Claude (Anthropic); every change is reviewed and tested in the game
> by the developer. The plugin and its FIS companion contain no AI system, send
> no data to any AI service, and their output is not AI-generated.
> Details: [AI_TRANSPARENCY.md](AI_TRANSPARENCY.md) ·
> machine-readable: [ai-disclosure.json](ai-disclosure.json)

Systematic, exhaustive sphere survey for Elite Dangerous. EDMC plugin.

**New to it?** The [step-by-step guide](https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/docs/GUIDE.md)
shows how to plan, fly and finish a sphere search, with pictures - Deutsch:
[Anleitung](https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/docs/GUIDE.de.md).

![SHBOX FIS - the SYSTEM view: every orbit, the in-system route and the system report (demo data)](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_system.png)
*SHBOX FIS, SYSTEM view: the bodies on their real orbits, the in-system route leg by leg, and the system report (demo data).*

**SHBOX FIS** (since 4.4), a flight information system for a second screen,
tablet or phone - planet surface, system in 3D, galaxy in 2D and 3D, planet
info, atlas, ship status, carrier, mining and statistics - in the `FIS`
folder of this plugin. See [FIS/README.md](FIS/README.md) - with
screenshots (demo data).
**New in 4.12:** a situation column in the cockpit overlay - a dangerous
star ahead, unsold data at stake, a landing card, what the system is worth,
your carrier's countdown and a session tally after a sale. Ground mining in
the Rhino shows what still fits in the Rhino and in the ship, and the
compass tells you when the ship has flown off. The cockpit overlay can draw
into a window of the plugin's own (beta, Windows) - no extra plugin needed. Probe candidates
EDSM knows by name become flight targets; the FIS finds carriers near you
and shows your key bindings, both on request. Brain Trees with several
species per signal and belt clusters in the FSS count are no longer
miscounted, and the surface compass, mining block and bio distance are
back on the overlay - see [What changed in 4.12](#what-changed-in-412).

**5.0** puts finding systems no database knows first, draws every orbit
where the game has it, checks every learnt value against what really
happened, and plans your carrier's jumps - with it the plugin and the FIS
are feature-complete. See [What changed in 5.0](#what-changed-in-50).

**5.2** warns before a jump with no way back and before the fuel runs out, learns where unknown
systems are from every probe and NAV panel selection, and guides you where the galaxy map is
blocked (WAYFINDER, experimental). See [What changed in 5.2](#what-changed-in-52).

**5.3** adds the task flow: what is left to do in this system, step by step, with what it is
worth and what goes first in an emergency - as extra lines in the EDMC panel, an extra overlay
block and cockpit pages for a tablet or an own screen, all off until you switch them on. The FIS
tabs stay as they are. Besides: pause a survey sphere and come back to it, return points, a CG
tab, colonisation candidates, and an overlay that shows only what fits the scene. See
[What changed in 5.3](#what-changed-in-53).

**5.4** flies you down to a settlement you know like an instrument approach: one path through
the game's glide, glide slope and localizer scales, after the glide the speed that fits - learnt
per ship type and gravity - and the pad. Besides: a threat warning, a target build from a
Coriolis export, a role check per ship, a daily P&L and fuel stops for ships without a fuel
scoop. See [What changed in 5.4](#what-changed-in-54).

**5.5** lays the FIS out by when you need it: the tabs in the order of a flight, the sub-tabs
in one place, SHIP by task. See [What changed in 5.5](#what-changed-in-55).

**5.6** shows planets as a globe, says why the search sends you somewhere, plans a mining
trip that ends with a full hold, and gives the cockpit displays one big instrument per page.
See [What changed in 5.6](#what-changed-in-56).

**Licence:** [Mozilla Public License 2.0](LICENSE) since 4.7 - use, change and
share it freely; whoever passes on a changed file of this project keeps that
file open under the same licence (files of your own next to it are yours).
4.6 and earlier were released under MIT and stay MIT. The MPL is compatible
with EDMC's GPL-2.0-or-later: its section 3.3 names the GPL as a "Secondary
License", and no file of this project carries the "Incompatible With
Secondary Licenses" notice. Third-party parts keep their own licence:
Three.js 0.170.0 (MIT, `FIS/web/vendor/three`),
Project Nayuki's QR Code generator (MIT, `FIS/fis/vendor`), EDTS's sector
name algorithm by Andy Martin (BSD 3-Clause, `edts_pgnames`), Ben
Peddell's region map (MIT, `regionmap`) and the landing pad layouts of
Bernd Gollesch's LandingPad (GPL-2.0-or-later, `landingpad`) - origin and licence text in the
`SOURCE.md` / `LICENSE` files there; all of them in
[Third-party parts](#third-party-parts).

Repository: <https://github.com/Shodanki/EDMC_BOXSEARCH>

Provided **as is**. The plugin checks once a day whether a newer release is
tagged and says so - it never replaces its own files. Updating stays a
deliberate act, because the thing worth protecting here is a database that
grows over months, and a half-applied update in the same folder is the one
failure that actually hurts.

**Contents**

0. [What you get](#what-you-get) - the plugin and the FIS in short, and
   [what works well with it](#works-well-with)
1. [Operation](#operation) - what you need, install, update, files, first
   start and maintenance, preferences, known limits
2. [Third-party parts](#third-party-parts) - what is shipped with it, what
   it reads and asks, Frontier's data
3. [How it works: the why and the maths](#how-it-works-the-why-and-the-maths) -
   names, gap logic, existence checks, sources, routing, fuel, learning
4. [Version history](#version-history) - every release, oldest first
5. [For maintainers](#for-maintainers) - releasing

## What you get

**SHBOXSEARCH – EDMC plugin for exploration**

- **Finds systems no database knows:** it plans a survey sphere boxel by boxel and computes the game's own system names. Each candidate gets a chance of a find, and galaxy-map probes come in the order that pays. Where the galaxy map cannot plot a route, NEXT HOP lists the systems within one jump.
- **WAYFINDER (experimental):** where the galaxy map shows systems as permit-locked and selects nothing, it guides you through the cockpit's NAV panel (about 20 ly a pick). You switch it on in FIS › GALAXY with a goal, or in the BRIEFING where a pick gets no route ("out of the region"); it goes off by itself at the goal. You can mark such systems yourself ("Report as permit locked" in the BRIEFING). Experimental: it relies on the NAV panel and on regions where the galaxy map is blocked.
- **In-system route:** it puts the bodies worth scanning, mapping and sampling in the best order, with a time estimate. Stops are ticked off by themselves as you go.
- **Cockpit overlay:**
  - next targets, the star ahead, unsold data at risk, fuel and the carrier countdown;
  - a surface compass to your samples, SRV and ship;
  - warnings for gear or hardpoints still out, life support off, suit temperature, and a ship that has flown off.
- **Task flow (off until you switch it on):** what is left to do in this system, in the order it pays - FSS, DSS, bodies, panel sweep, jump - with what each step is worth and an emergency list in front when fuel, heat or hull call for it. As extra lines in the EDMC panel, an overlay block and cockpit pages.
- **Threat warning:** pirate messages, a cargo scan, an interdiction or an attack raise a warning - NPC or player, your shields and hull, the help to expect in this system, a rough danger estimate. SHIP › RISK › HAZARD LOG keeps one line per attack.
- **Approach to a known settlement:** target a settlement whose place you know and it guides you down like an instrument approach - one 30-degree path through the game's glide, glide slope and localizer scales, after the glide the speed that fits (`SLOW TO ~129`), learnt per ship type and gravity band, then the pad, with pads learnt from your own dockings. In the overlay, on FIS PLANET and on the cockpit displays; read and display only.
- **Fuel you can trust:** every jump priced from the ship's own drive, laden or empty; *calibrating* until the first jumps confirm it. A plotted route says where to scoop at the latest; a calm, dimmed warning while a scoop star is ahead. A ship without a fuel scoop is sent to a station or carrier with a pad it fits, never to a star.
- **Biology and mining:** bio predictions and the signals still open; tonnes per rock and limpet use; mining fields rated from your own runs.
- **Pause a sphere** for a trip to the bubble and resume it exactly there; **return points** to come back to.
- **Learns from your own journals:** fuel use, exploration values and times, each with a range and "learned from n". Optionally it also reads your older EDDiscovery history, read only.
- **Fair and safe:** it only reads and displays, and never sends input to the game. Online it uses public APIs only, capped per day and with an offline switch.

**SHBOX FIS – flight information system in your browser** (local, also on a tablet or second screen)

- **BRIEFING:** the next target and the sphere ahead, with time, value and the chance of finds; without a target the three best next hops; the plotted route with its fuel and refuel stops, the target system's security.
- **SYSTEM and GALAXY:** the system in 3D with real orbits, seen like the game's own system map, bodies where they are now; the survey sphere in 3D, a star chart of your neighbourhood, also seen from your ship, codex regions, WAYFINDER and return points.
- **PLANET, PLANET INFO and ATLAS:** the body as a 3D globe with your points on it, up close the surface with bio finds and each species' colony range; the approach to a settlement with glide slope and localizer, a speed tape and the path from the side, learnt landing pads as numbered boxes; datasheets, biology, rings and signals.
- **SHIP and VEHICLE:** annunciator, damage and modules, the task your ship is fitted for, materials, synthesis, the target you lock, the landing pad you were given, the hazard log; SRV, Nomad and Scarab.
- **CARRIER:** tritium and range, a jump plan with the time per jump, carrier trade, carriers near you and every carrier you met; EQUIPMENT with a TARGET BUILD from a Coriolis export; AIR WING with a role check per ship.
- **MINING:** live rocks and hold, the limpets each ship should take, history with every field rated, places with the chance of a good field.
- **STATISTICS:** trends, rates, forecasts, records and the codex atlas, play patterns, engineering, a trip report, CMDR STATUS (your crime record), colonisation candidates, and a reality check of every learnt model.
- **LEDGER and TRADE:** gain and loss like a company's books, a DAILY P&L with a month calendar; your prices against the galactic mean.
- **CG and ENGINEERS:** the community goals you joined; per module of your ship which engineer can roll it further (Remote Workshop or only at the workshop), the pinned blueprints and the shortest trip to the workshops.
- **Cockpit displays:** MFD pages for a tablet or a phone that come up by themselves when the situation calls for them - approach, landing pad, lamps, planet, mining, target, next jump, fuel, emergency.
- Six themes, English and German, an OBS source, and it installs as an app.

## Works well with

SHBOXSEARCH stays with exploration, exobiology, mining and the carrier.
For the rest, these community tools do it well - we link to them instead
of building them again. They are separate projects with their own terms;
SHBOXSEARCH sends them nothing.

| For | Tool |
|---|---|
| Trade routes, market prices | [Spansh](https://spansh.co.uk/) · [Ardent Insight](https://ardent-insight.com/) |
| Engineering, materials, Odyssey upgrades | [ED Odyssey Materials Helper](https://github.com/jixxed/ed-odyssey-materials-helper) |
| BGS, Powerplay, colonisation reports | [BGS-Tally](https://github.com/aussig/BGS-Tally) (EDMC plugin) |
| Voice announcements | [EDDI](https://github.com/EDCD/EDDI) |
| A live orrery with planets where they are now | [GRAVITAS](https://gravitasmap.com/) · [ORRERY](https://github.com/TerjeRu/orrery) |
| Galaxy maps and statistics | [EDAstro](https://edastro.com/mapcharts/) · [EDDiscovery](https://github.com/EDDiscovery/EDDiscovery) |

---

# Operation

## What you need

| | | |
|---|---|---|
| **EDMC** (Elite Dangerous Market Connector) 5.10 or newer | required | the plugin runs inside it; tested against 6.1.2 / Python 3.13 |
| **Elite Dangerous: Odyssey** | required | the plugin reads its journals and status files |
| **EDDiscovery** | recommended | its system database is the local source: while it is current the plugin reads Spansh's systems from it and asks Spansh only once per shell for which of them have no body yet, EDSM once per shell (see [Fair use](#7-external-sources)). Open it now and then so its data stays current, then close it |
| **Python 3.11 or newer** (python.org) | for SHBOX FIS only | the flight information system runs on it; the plugin itself needs nothing beyond EDMC |
| **EDMCModernOverlay** | optional | backup for the cockpit overlay (route targets, surface compass, mining block, situation column) - by default the plugin draws it in a window of its own (5.2.0) |

> **Updating from 4.0?** Unpack the release ZIP over the plugin folder and
> start EDMC - that is all. On the first start 4.1 repairs boxel records written under a wrong
> naming rule and replays your journals once in the background to fill the
> new per-body fields. See [What changed in 4.1](#what-changed-in-41).

## Install

1. Download this repository (green **Code** button -> **Download ZIP**, or
   `git clone`).
2. Copy the folder into EDMC's plugin directory and name it `SHBOXSEARCH`:

   | OS | Path |
   |---|---|
   | Windows | `%LOCALAPPDATA%\EDMarketConnector\plugins\SHBOXSEARCH` |
   | macOS | `~/Library/Application Support/EDMarketConnector/plugins/SHBOXSEARCH` |
   | Linux | `$XDG_DATA_HOME/EDMarketConnector/plugins/SHBOXSEARCH` |

   The `.py` files must sit directly in that folder, not in a subfolder.
3. Restart EDMC.

On first start the plugin reads your existing journals and builds its database.
That takes a few minutes with a long flight history; EDMC stays usable. Watch
the plugin's status line, or the EDMC log for `first-run import finished`.

No Python installation is needed - EDMC ships its own interpreter. There are no
third-party dependencies.

## Update

The plugin tells you when a release is newer than the one running:

```
update v4.1.0 available - click to open GitHub
```

Clicking opens the release page. Then:

1. Close EDMC.
2. Unpack the release ZIP over the plugin folder and let it replace every
   file; do not delete the folder. The ZIP carries none of your files, and
   `shboxsearch.sqlite` stays where it is - that is your survey data.
3. Start EDMC.

The database migrates itself: new columns are added in place, nothing is
dropped. When an update adds new per-body data, the plugin replays your
journals once on its own (4.1 does); *Preferences -> SHBOXSEARCH -> Maintenance ->
Replay journals* repeats that at any time and is safe to run as often as you like.
Since 4.6 the plugin copies the database to `shboxsearch.sqlite.schema<N>-<time>.bak`
before it changes the schema or repairs records (the last three are kept).

**File check (4.12).** The release carries `SHBOXSEARCH.manifest`, the
SHA-256 of every file of that version. At every EDMC start the plugin
checks that all of them are there and as released (in the background;
line endings do not count), and so does the FIS at every start of its own.
When a file is missing or damaged:

* the EDMC window shows a line `FILES: ... missing, ... changed or damaged`
  (click: release page), and the EDMC log names every file;
* when a file the plugin needs to start is gone, it still loads - with one
  red line in the EDMC window instead of a traceback;
* the FIS prints the files in its window (English and German) and shows a
  red banner on every page.

The remedy is always the same: copy the plugin folder from the release ZIP
again. Your database, settings and the FIS's own files are not part of the
check and are never touched by it.

SHBOX FIS keeps running when EDMC is closed: after an update close its
window (or end `python -m fis`) so it starts with the new files. Keep
`FIS/fis.ini`, `FIS/favourites.json`, `FIS/lost_hidden.json`,
`FIS/vehicle_tanks.json`, `FIS/learn_reset.json`, `FIS/market_means.json`,
`FIS/jump_plan.json`, `FIS/fis_calls.json`, `FIS/panel_sweep.json`,
`FIS/wayfinder_mode.json`, `FIS/permit_marks.json`, `FIS/return_points.json`,
`FIS/stats_last.json` and `FIS/target_builds.json` - your settings, favourites, hidden losses, the tank
sizes the FIS learnt, when you reset a learnt model (STATISTICS > LEARNING
STATUS), the galactic mean prices of the markets you opened (TRADE), your
carrier's jump plan with your "target full" reports (CARRIER > JUMP PLAN),
today's count of the FIS's own online requests (one cap of 50 with the
plugin), your last NAV panel sweep, the WAYFINDER switch, your own permit
marks, your return points (GALAXY), your last STATISTICS numbers (shown at
once while the FIS starts) and your target builds (EQUIPMENT).

## Files

All `.py` files go in the plugin folder. `shboxsearch.sqlite` is created
on first run and is **your data** - never overwrite it on an update.

| File | Lines | What it does | Depends on |
|---|---|---|---|
| `load.py` | 232 | EDMC entry point: start, stop, carrier data; hands the other hooks to the modules below | the plugin layer |
| `__init__.py` | 12 | Makes the folder a Python package (runs nothing) | — |
| `state.py` | 342 | Version, settings keys, the shared state of the survey | the helpers below |
| `uithread.py` | 159 | Worker threads, and their one way to the window (EDMC's threading rule) | `state`, `panel` |
| `journal.py` | 1204 | EDMC's journal and Status.json hooks: one handler per event | the plugin layer |
| `planning.py` | 1003 | Local-first data flow, online shells, EDD lookups, the plan | the plugin layer |
| `survey.py` | 894 | Start and stop, targets, galaxy map checks, queues, work timings | the plugin layer |
| `cockpit.py` | 423 | Briefing, route check, fuel-scoop plan, cockpit overlay | the plugin layer |
| `panel.py` | 457 | The panel in EDMC's window | the plugin layer |
| `taskstrip.py` | 562 | The task flow in the plugin: its facts from the database and the journal, the Tasks / Next panel lines and the TASKS overlay block, all off by default (5.3.0) | the plugin layer, `systasks` |
| `threatwarn.py` | 970 | The threat warning, pure: signs, encounter, danger estimate, texts (5.4.0) | `refuel` |
| `threatlive.py` | 140 | The threat warning in the plugin: feeds `threatwarn` from the journal and Status.json, shows it in the situation column and hands it to the task flow's emergency list (5.4.0) | `threatwarn`, `cockpitinfo` |
| `spherepause.py` | 408 | Pause a survey sphere and resume it later: the panel's Pause / Resume, the return message and the one-time control hint (5.3.0) | `sysdb` |
| `flightshare.py` | 81 | The head of the flight list (25 targets) for the FIS star chart, written to the database from a worker thread (5.6.0) | `uithread` |
| `overlayscene.py` | 185 | Which overlay blocks the scene allows - in flight, docked, on foot aboard, on a planet - from Status.json (5.3.0) | — |
| `routewin.py` | 891 | In-system route and its window with the system map | the plugin layer |
| `statswin.py`, `probewin.py`, `miningwin.py` | 696 | The statistics, probe and mining/atlas windows | the plugin layer |
| `probehelp.py` | 102 | The probe window's "?": every button in plain words, and the step-by-step guide | the plugin layer |
| `prefs.py` | 402 | The plugin's page in EDMC's settings | the plugin layer |
| `skin.py`, `updater.py`, `fislaunch.py`, `maintenance.py` | 728 | Window colours; update check; starting the FIS; journal import, export | the plugin layer |
| `sysdb.py` | 4275 | SQLite store: systems, bodies, boxels, hotspots, earnings, spheres | `procgen` |
| `sysroute.py` | 1491 | In-system routing: Kepler positions, 2-opt tour, cost model | — |
| `boxelplan.py` | 1280 | Sphere planner: gaps, probes, prospecting score, statistics, labels of named sectors | `procgen`, `sysdb` |
| `sources.py` | 875 | External data: EDDiscovery, Spansh, EDSM | `netgate`, `shells` |
| `netgate.py` | 407 | The one door to the internet: pacing, Retry-After, rate-limit headers, call log | — |
| `shells.py` | 248 | Local-first: shells nearest first, coverage, 5-14 day validity, EDSM sphere cover | — |
| `procgen.py` | 788 | Name ↔ id64 ↔ boxel maths, sector registry, computed sector names, named sectors over a boxel, self test | `edts_pgnames` |
| `deepspace.py` | 1050 | Fuel model, tritium rings, carrier staging | — |
| `fsdmodel.py` | 268 | The drive's own fuel formula from the Loadout: optimal mass, max fuel per jump, guardian booster, SCO Mk II; drives without engineering calibrated on their own jumps (5.3.0) | — |
| `fuelsafe.py` | 344 | Fuel safety rules: jumps left, the nearest scoop star in reach, the fuel stop at 2 jumps, the overlay's fuel line (5.2.0; the FIS uses it too) | `deepspace` |
| `fuelguard.py` | 365 | Fuel safety, plugin side: the fuel worker thread after a jump, a game start or a new loadout, the overlay's fuel line, the flight target at 2 jumps, the panel's scoop / refuel button (5.2.0) | `fuelsafe`, `refuelguard` |
| `refuel.py` | 677 | Fuel without a scoop: the pad each ship needs, refuel points from `Docked` and the favourites, the nearest usable one, the Spansh request and its cell cache, the plotted route: enough fuel, a refuel stop or one-way (5.4.0) | `fuelsafe` |
| `refuelguard.py` | 421 | Fuel without a scoop, plugin side: the own refuel points first - stations and carriers docked at, the own carrier, the favourites' known carriers - then one Spansh lookup (`spansh_fuel`); the plan of the plotted route; in the fuel worker thread (5.4.0) | `refuel`, `fuelsafe` |
| `eddstars.py` | 118 | Main star types from EDDiscovery's file: scoop stars, the nearest neutron star (5.2.0) | `eddcheck`, `fuelsafe` |
| `wayfinder.py` | 167 | WAYFINDER: hops through the NAV panel (20 ly) where the galaxy map selects nothing - the chain, the rating of a selection (5.2.0) | `procgen`, `fuelsafe` |
| `wayfinderlive.py` | 221 | WAYFINDER live: the region from panel selections, the rating by id64, the next pick after a jump (5.2.0) | `wayfinder`, `eddstars` |
| `overlay.py` | 726 | Cockpit overlay through EDMCModernOverlay (optional); the approach's glide slope and localizer scales as shapes | — |
| `overlaywin.py` | 247 | The cockpit overlay in a window of the plugin's own (the default since 5.2.0), with rectangles for the approach's scales | — |
| `biopredict.py` | 212 | Genus prediction learned from your own samples | — |
| `surfacenav.py` | 456 | Surface compass: parked SRV, open samples, known points, the ship flown off | — |
| `approach.py` | 927 | Descent profile to the targeted settlement, coarse then fine: one 30-degree path through the glide (to the local horizon, the body's size taken in), where the glide ends at this sink rate (the glide end learnt), 15 to 55 degrees direct after it, the course locked as a localizer, next gate and dive, sink rate; after the glide the speed that fits (the sink rate learnt per ship type and gravity band); when it shows, the docking call, the pad block, pads learnt from own dockings (overlay and FIS) | `surfacenav` |
| `miningstat.py` | 599 | Mining block for the overlay: last rock, hold, rate, session, limpets | — |
| `minecal.py` | 366 | Mining calibration from your own journals, per ship and mining tool: tonnes per rock by the prospector's share, prospectors and collectors per rock, the load for a field (FIS and overlay) | — |
| `groundmine.py` | 172 | Ground mining in the Rhino: the rig being collected, the Rhino's and the ship's hold, what still fits (overlay and FIS) | — |
| `integrity.py` | 169 | File check at every start: every file of this version there and as released (`SHBOXSEARCH.manifest`) | — |
| `SHBOXSEARCH.manifest` | | SHA-256 of every file of the release, for the file check | — |
| `bodyvalue.py` | 171 | What a body's exploration data is worth - an estimate from the community formula | — |
| `situation.py` | 623 | The overlay's situation column: the board and its short texts (warnings, landing card, system value, ring, boxel, route fuel, carrier, session) | — |
| `padhint.py` | 147 | **Experimental:** where the granted landing pad lies - one overlay line from DockingGranted until docked (setting *landing pad*) | `landingpad` |
| `leavecheck.py` | 111 | Work left behind: open surface scans and bio, once when a hyperspace jump starts (setting *work left behind*) | — |
| `habzone.py` | 112 | The habitable zones of the arrival star - where Earth-like, water and ammonia worlds and terraformables can orbit | — |
| `codexnew.py` | 75 | Genera new to your codex in this galactic region, marked in the route's bio hint | — |
| `cockpitinfo.py` | 621 | Feeds the situation column from the journal and Status.json, draws it every 5 s | `situation`, `bodyvalue` |
| `shipstate.py` | 90 | Out of supercruise: landing gear, lights, hardpoints, cargo scoop still out in the ship, SRV or Nomad - one overlay line on the left | — |
| `suittemp.py` | 89 | On foot in heat or cold: the suit's health and the time left at the rate it falls now | — |
| `biosig.py` | 170 | Open biological signals: one signal per genus, but Brain Trees can be several species on one body | — |
| `journalscan.py` | 378 | Reading the journal files: last location and body, bodies approached, work timings (live and replay), fuel replay | — |
| `systasks.py` | 1329 | The task flow as a pure model: the steps of one system and the next action, emergency lists, checks before the jump, flight plan, worth, the pages' priority (5.3.0; the plugin and the FIS use it) | — |
| `callcount.py` | 171 | The FIS's own online requests per UTC day, so plugin and FIS share one daily cap (5.1.0) | — |
| `deadend.py` | 211 | Dead-end check before a boosted jump: can the ship get out again under its own power? The rules (5.2.0) | — |
| `oneway.py` | 66 | The dead-end check in the plugin: the overlay's ONE-WAY? line (5.2.0) | `deadend` |
| `eddcheck.py` | 193 | Systems never looked up are asked in EDDiscovery's file by id64, read only (5.0) | the plugin layer |
| `eddhistory.py` | 126 | Older journal lines from EDDiscovery's archive for the learnt models, off by default, read only (5.0) | — |
| `existmodel.py` | 435 | What each kind of evidence says about a system name existing, counted per mass code and region (5.2.0) | `procgen` |
| `findodds.py` | 309 | How likely a system still holds an undiscovered body, counted from your own visits (5.0) | — |
| `findlog.py` | 177 | Keeps the chance of a find worked out before each first visit, to check the model against the outcome (5.0) | the plugin layer, `findodds` |
| `journalgap.py` | 365 | When EDMC stops passing on journal events: tells you and stores what is missing (4.12.1) | the plugin layer |
| `learnreset.py` | 245 | When a learnt model was reset; plugin and FIS start from there (5.0) | — |
| `lifesupport.py` | 153 | Life support switched off, worked out from the files the game writes (5.0) | — |
| `miningfields.py` | 460 | Mining fields rated and predicted from your own runs, for overlay and FIS (5.1.0) | — |
| `panelsweep.py` | 330 | The NAV panel as proof that a system exists: selections and finished sweeps (5.2.0) | the plugin layer |
| `permitmarks.py` | 278 | Your own permit marks from the FIS (5.2.0) | `procgen` |
| `rebuywarn.py` | 75 | Overlay warning when the credits would not pay the rebuy, off by default (5.1.0) | — |
| `shipsync.py` | 319 | The ship you really fly, when EDMC does not pass on its Loadout (5.3.0) | the plugin layer |
| `vouchers.py` | 166 | Bounty vouchers and combat bonds not redeemed yet (5.1.0) | — |
| `walkeeper.py` | 179 | Keeps the database's housekeeping off EDMC's main thread (5.1.1) | — |
| `wayfindermode.py` | 207 | The WAYFINDER switch the FIS sets and the plugin reads (5.2.0) | — |
| `edts_pgnames/` | | Sector names computed with EDTS's algorithm, hand-authored sector table (third-party, BSD 3-Clause, see its `SOURCE.md`) | — |
| `regionmap/` | | Codex regions of the galaxy (third-party, MIT, see its `SOURCE.md`) | — |
| `landingpad/` | | Where a landing pad lies in starports and on carriers (third-party, GPL-2.0-or-later, see its `SOURCE.md`) | — |
| `FIS/` | | SHBOX FIS, the flight information system (own Python process, see [FIS/README.md](FIS/README.md)) | the modules above |

Only the plugin layer (`load.py` and the modules split from it in 4.11, from
`state.py` to `maintenance.py`) touches tkinter or the EDMC API; the helpers
from `sysdb.py` on are plain Python with no third-party dependencies and can
be run and tested on its own. The plugin imports its modules relatively, as
members of its own package, so no module name can clash with another
plugin's.
`python procgen.py` runs the maths self test and should print `failures: 0`
(the *Self test* button in the settings runs the same); the other modules'
self tests are in `tests/` (`python tests/sysdb_selftest.py` ...).

### Suggested `.gitignore`

```
shboxsearch.sqlite*
__pycache__/
*.pyc
neareststars.json
survey_state.json
capi_fleetcarrier.json*
```

`neareststars.json` and `survey_state.json` are legacy import sources and
personal data - they belong on your disk, not in the repository. So does
`capi_fleetcarrier.json` (see below).

### Requirements

* EDMC 5.10 or newer (tested against 6.1.2 / Python 3.13)
* Elite Dangerous: Odyssey journals
* Optional: EDDiscovery, for a fast local system database
* Optional, for the FIS: Python 3.11 or newer

### Uninstall

Delete the folder. `shboxsearch.sqlite` goes with it, so copy it out first if
you want to keep the survey record.

## First start and maintenance

**No Python installation is required.** EDMC ships its own interpreter and the
migration runs inside the plugin.

1. Copy the whole folder from the release ZIP to
   `%LOCALAPPDATA%\EDMarketConnector\plugins\SHBOXSEARCH\` (see
   [Install](#install) at the top). If you come from v3 and still have
   `neareststars.json` and `survey_state.json`, leave them in place for the
   first import; they are read once and never modified.
2. Restart EDMC.

On first start the **initial import runs automatically in the background**:

* `neareststars.json` and `survey_state.json` are read (never modified),
* every existing journal is replayed to rebuild the scan state,
* a marker is then stored so it never runs again unasked.

Progress appears in the plugin status line (`first-run import: journals`,
`journals 12/340`) and in full in the EDMC log. With years of flight history
this can take a few minutes; EDMC stays usable throughout.

3. Open Preferences → SHBOXSEARCH and check:
   * **Maintenance**, *Journal folder* — must show a path, not `NOT FOUND`; if
     the game writes its journals somewhere else, set the folder on the *Data* tab
   * **Maintenance**, *First import* — shows the timestamp of the run
   * **Data**, *EDDSystem.sqlite* — set the path via `...` if needed
   * **Data**, per-source status — `ok`, or the reason it is not
4. Press **Self test**. It verifies the procgen maths and writes the result to
   the EDMC log (`selftest | failures: 0`).
5. Fly to the start system, pick a radius, press **Start**.

### Maintenance buttons

| Button | Effect |
|---|---|
| **Run first import** | repeats the whole initial import (idempotent, loses nothing) |
| **Replay journals** | re-reads the journals only |
| **Import JSON** | re-reads the two JSON files only |
| **Export plan (CSV)** | writes the full target list |
| **Boxel prefixes** | writes the prefix list for the galaxy map search |
| **Check for update** | asks GitHub now whether a newer release is there |
| **Self test** | verifies maths and reports database statistics |

The plugin imports the old JSON files itself on first start. The 4.0 helper
scripts `migrate.py` and `diagnostics.py` were removed in 4.10.1; they stay in
the git history.

## Preferences

Since 4.12 the plugin's settings page has tabs of its own - all options at
once had grown taller than a 1080p screen.

**Survey** — radius (50/100/150), active mass codes, probe depth above the
boxel maximum, probing of unexplored boxels on/off, queue outstanding scans
on/off, carrier start on/off, what counts as needing a visit, the range of the
cockpit's NAV panel (20 ly), and the order of the flight list: nearest first,
or the best chance of a find per ly first (5.6, off by default).

**Data** — EDDiscovery / Spansh / EDSM individually switchable, offline,
fuel stops online (5.4, on by default: the one Spansh lookup for a ship
without a fuel scoop, see section 7), path to `EDDSystem.sqlite` with a
file picker, the journal folder (empty = the game's default folder; EDMC's
own setting is not read), per-source status line; learn from EDDiscovery's
archive (off by default, read only); read NavRoute, read
target selection, auto-copy; the update check; the main commander when
several fly on this PC.

**Overlay** — draw in the plugin's own window (the default) or with
EDMCModernOverlay, position, the blocks (route targets, briefing, surface
compass, mining) and the situation column (warnings, places, session tally);
the warnings one by one: gear, lights or hardpoints still out, suit too hot or
cold, credits below the rebuy (off by default), work left behind; the landing
pad (experimental); hide finished bio signals (off by default); the task flow (5.3, off by
default): the TASKS block, the Tasks / Next panel lines, what counts (full,
bio, mapping, quick or your own choice), from how much unsold data the
risk turns amber and below what a step "hardly pays".

**Windows** — on top, system map, route every body (always), whether a
finished system still gets the full tour (on by default; off: no route
where nothing is left, the panel says *all done here*), start at the
arrival star, plan with the bodies where they are now (5.3, on by default;
off: the route uses the positions at the scan), map size; the panel's route line, fuel and queue
counters, jump range.

**FIS** — start, open in the browser, start together with EDMC.

**Maintenance** — run first import, replay journals, import JSON, export plan
as CSV, export boxel prefixes, self test, update check; journal folder, first
import, carrier; verbose logging.

## Known limits

* **Sectors without a name.** Sector names are computed (since 4.10). Only
  without the folder `edts_pgnames` does the plugin fall back to names learnt
  from systems it has seen; the plan summary then counts the sectors without a
  name. Unpacking the release ZIP again brings the folder back.
* **WAYFINDER is experimental.** It relies on the cockpit's NAV panel and on
  regions where the galaxy map is blocked; the panel's range is learnt from
  your own selections. It is off by default and changes nothing until you
  switch it on in FIS › GALAXY.
* **Mass code h** has culling gaps; the gap logic does not apply there.
* **Spansh** lags by up to 48 hours.
* **Position uncertainty** for unconfirmed candidates is half the boxel space
  diagonal (a ±9 ly, b ±17 ly, c ±35 ly, d ±69 ly). After the first jump the
  position is exact.
* **EDDiscovery's file** holds the systems' id64 only when EDDiscovery built it
  from Spansh's data; without them boxels are counted by name.

---

# Third-party parts

What in this project comes from others, and how it is used. To run the
plugin you need nothing of it beyond EDMC and the game.

**Shipped with SHBOX FIS, unchanged, under their own licence:**

| Part | Licence | Where | Used for |
|---|---|---|---|
| Three.js 0.170.0 (three.js authors) | MIT | `FIS/web/vendor/three` - `three.module.js`, `addons/controls/OrbitControls.js` | the 3D views, also offline |
| QR Code generator by Project Nayuki | MIT | `FIS/fis/vendor/qrcodegen.py` | the QR code on the FIS settings page |

**Shipped with the plugin, under their own licence** (since 4.10):

| Part | Licence | Where | Used for |
|---|---|---|---|
| Sector name algorithm and hand-authored sector table from **EDTS** by Andy Martin (with research by CMDR Jackie Silver; CMDR furrycat) | BSD 3-Clause | `edts_pgnames/` - derived and modified (ported to the plugin's sector indices); the tables unchanged | sector names where no system is known yet; boxels inside and at the edge of named sectors ([Named sectors over the grid](#named-sectors-over-the-grid)) |
| **EliteDangerousRegionMap** by Ben Peddell (klightspeed) | MIT | `regionmap/` - `RegionMapData.py` unchanged, `__init__.py` derived (without the original's EDSM lookup) | the codex region in the briefing and in the FIS |
| **LandingPad** by Bernd Gollesch (bgol) | GPL-2.0-or-later | `landingpad/` - `__init__.py` derived: the pad layout data and the station / carrier detection of v2.6.0, the drawing code left out; `LICENSE` unchanged | where the landing pad lies, after docking is granted (FIS, SHIP) |

Origin, version and checksum are in the `SOURCE.md` next to each; the licence
texts stay with the files (`LICENSE` / `LICENSE.txt` there, the header of
`qrcodegen.py`). The names, the name fragments, the region map, the
region names and the landing pad layouts are Frontier's game data (see *Frontier's data* below).

**Figures, not code:** the black-body temperature bands of the habitable
zones (`habzone.py`) are the community's figures - CMDR Jackie Silver's
Hab-Zone Calculator and the Frontier forums; the formula is plain physics.
Checked against the developer's own journals; no code or text is taken.

**Ideas, not code:** the [systematic-boxel-survey](https://github.com/Oberonmeister/systematic-boxel-survey)
project by Oberonmeister documented that named sectors overlap procedural
boxels and that one physical boxel can carry two labels. The plugin's own
handling of that is described in *How it works*. The project has no
licence, so none of its code or text is used.

**Used, not included** - no code of these is part of this project:

* **EDMC** (Elite Dangerous Market Connector) - the host the plugin runs in,
  through its plugin interface; it also hands over Frontier's Companion API
  answer for your fleet carrier.
* **EDMCModernOverlay** (or the older EDMCOverlay) - optional, the backup;
  the cockpit overlay is drawn in the plugin's own window by default, and
  through its `edmcoverlay` interface when you choose it or the own window
  cannot be made.
* **EDDiscovery** - its system database `EDDSystem.sqlite` is read as the
  local source; nothing is written to it. With *learn from EDDiscovery's
  archive* (settings, Data; off by default) the fuel model and the tonnes
  per rock also learn from your older journal lines in `EDDUser.sqlite`,
  and the FIS has the same switch (*Learn from the EDDiscovery archive*)
  for its statistics, gain / loss and models - read only, only the asked
  events, never the EDSM API key stored in the same file.
* **Spansh** and **EDSM** - asked over their public web interfaces, in shells
  and only when needed, at most 50 requests per service and UTC day, one at a
  time through one polite gateway (`netgate.py`). The rules are in
  [External sources](#7-external-sources) under *Fair use*.

**Frontier's data.** Elite Dangerous is a game by Frontier Developments plc.
The plugin and the FIS read the game's own journal and state files on your PC
(`Status.json`, `NavRoute.json`, `Cargo.json`, ...) and, through EDMC, the
Companion API answer for your carrier. They only display: nothing is sent to
the game and nothing is automated. SHBOXSEARCH is a free fan project, not
affiliated with or endorsed by Frontier.

**Ship data.** Ship values (mass, tank, jump range, cargo) come from the
game's own `Loadout` event; no data files of outfitting tools such as Coriolis
or EDSY are included.

---

# How it works: the why and the maths

Goal: completely explore a chosen radius (50 / 100 / 150 ly) around a start
point — find every system, fly there, scan it and map it, with particular
weight on systems that appear in no public database.

Tested against EDMC 6.1.2 / Python 3.13.

## 1. Why this is necessary

EDSM, Spansh, EDAstro, EDDB, Inara and the EDDiscovery database are all
**aggregators of EDDN uploads**. They only know what players have uploaded.
Frontier operates no public galaxy API, and the Stellar Forge has not been
reimplemented.

That makes the **game client the only authority on which systems exist**. A
genuinely complete sphere survey has to ask it.

SHBOXSEARCH does exactly that: it derives from the procedural naming rules
which systems *must* exist, and lets the client confirm them.

## 2. How a system name is built

```
Synuefe   VA-I   b2   -1
   |        |     |    |
   |        |     |    +--  n2: running number inside the boxel, starts at 0
   |        |     +-------  mass code b + high part of the boxel number
   |        +-------------  letters = low part of the boxel number
   +----------------------  sector, a 1280 ly cube
```

The maths:

```
boxel id = n1·26³ + L3·26² + L2·26 + L1
boxel id = bx | (by << 7) | (bz << 14)          (7 bits per axis)
boxel size = 10 · 2^masscode  ly                (a=10 … h=1280)
```

The same information sits in the `SystemAddress` (id64):

```
[3 bit masscode][14-mc bit Z][13-mc bit Y][14-mc bit X][n2][9 bit body id]
```

Verified against `Eol Prou RS-T d3-94` (Colonia, id64 3238296097059) and
against every procgen system in the supplied journals and JSON files —
**no mismatches**.

Consequence: any name yields a position accurate to the boxel size, and any
id64 yields the full name back - where the boxel has only one name (see
below).

### Sector names, computed (since 4.10)

Up to 4.9 the plugin learnt the name of a sector from the first system it
saw there, so boxels in a sector without any known system could not be
planned. Since 4.10 the name is computed from the sector's place in the
128 x 128 x 128 grid with **EDTS's algorithm** (Andy Martin, BSD 3-Clause,
in `edts_pgnames/` - see [Third-party parts](#third-party-parts)). A name
the plugin saw itself still comes first. Checked against EDDiscovery's
database: 399 013 procedural systems from all over the galaxy, all correct.

### Named sectors over the grid

About 470 **hand-authored sectors** - *Col 285 Sector*, *NGC 2232 Sector*,
*Col 70 Sector* ... - are spheres laid over the grid. A star inside one is
named after the sphere, with boxel letters counted from the sphere's own
corner. The physical boxel and the number `n2` stay the same; only the
label changes:

```
Pyurks FH-J d10-0  and  NGC 2244 Sector GW-M d7-0  ->  same boxel, n2 = 0
```

Where the surface of such a sphere cuts a boxel, its systems carry either
label, depending on where each star lies. The planner therefore:

* names a boxel that lies inside a sphere only after the sphere. Before
  4.10 such boxels got procedural names the galaxy map never finds - in a
  test sphere inside NGC 2232 Sector that meant 540 useless probes and no
  gap found;
* counts `n2` across all labels of a cut boxel, so a gap is a gap whatever
  the name of its neighbours;
* tries the label of the boxel's centre first, or a label it has already
  seen there; *not there* under one label brings up the other, and only
  when both are ruled out is the number gone. The probe window says
  `edge  also named: ...`;
* closes a cut boxel only when every label's list was seen to its end.

An id64 alone gives a name only where the boxel has one label; at a
sphere's edge the plugin no longer guesses. The idea of keeping the
physical boxel apart from its labels comes from the
[systematic-boxel-survey](https://github.com/Oberonmeister/systematic-boxel-survey)
project (Oberonmeister), which documented the *Pyurks / NGC 2244* case. No
code or text of it is used - it has no licence.

### Catalogue stars hold a number too (since 4.10)

Every system has an **id64** that names its boxel and its number `n2`,
whatever the system is called. Real stars from catalogues keep their
catalogue name but still fill a number of their boxel:

```
Synuefe RH-U c19-   galaxy map lists 1, 2, 3 ... 21 - no "-0"
HIP 33254           id64 84791923370 = slot 0 of Synuefe RH-U c19
```

So a missing `-0` (or any missing number below the highest one) is not a
gap and not the end of the boxel. Since 4.10 the plugin counts the numbers
of a boxel by **id64** as well as by name, so a catalogue star fills its
slot. EDDiscovery's file holds the id64 of every system (its `edsmid`
column, in the files EDDiscovery builds from Spansh's data); the plugin
takes it only where the position lies inside the boxel that number names.

### Candidates looked up in EDDiscovery by id64 (since 4.10)

A boxel of mass code c is 40 ly wide; one that meets the edge of a 50 ly
sphere reaches up to 70 ly from its centre. EDDiscovery is read only to the
radius, so up to 4.10 most "gaps" were systems EDDiscovery knew - just
outside it. In the developer's sphere 945 of 950 gaps were such systems.

Since 4.10 every plan looks its candidates up in EDDiscovery's file by
id64 - local, read only, by primary key, no network. What is there is stored
with its position and the candidate is gone; a boxel whose maximum rises
that way gets its next probes looked up too (three rounds at most). The
same sphere then held 939 candidates instead of 1 859, and 5 gaps instead of
942: the 5 are systems really in no database.

A sphere restored at EDMC start reads EDDiscovery's file again once after
the update to 4.10 (the rows read before carry no id64), and afterwards
whenever its last reading has expired - so an old sphere plans on the same
data as a new one.

## 3. The gap logic

Within a boxel, `n2` runs **contiguously from 0** (true for mass codes a–g;
mass code h has culling gaps, which is why h is off by default). A number
can carry a catalogue name instead of the procedural one - see
[Catalogue stars hold a number too](#catalogue-stars-hold-a-number-too-since-410).

Three kinds of candidate follow from that:

| Kind | Meaning |
|---|---|
| **gap** | `n2` missing between 0 and the known maximum → almost certainly exists, but is in no database |
| **probe** | `n2` above the known maximum → finds the end of the boxel |
| **empty** | boxel with no known system at all → one lookup on `-0` decides whether it holds any stars |

## 4. Gap logic, re-checked

Verified against the current database:

```
boxels total: 44 | contiguous: 18 | with gaps: 26 | missing n2 values: 231

Synuefe KV-M b40   missing [0, 1, 2, 3, 4]  (highest known 5)
Synuefe MG-L b41   missing [0, 1, 2, 3, 4]  (highest known 5)
Synuefe OB-L b41   missing [2]              (highest known 4)
```

Those 231 names are systems that must exist - `n2` runs contiguously from 0 -
and that no database has. The negative cache is still empty because none have
been checked yet, which is consistent: nothing has been ruled out because
nothing has been looked at. The logic is doing what it should; it just needs
the galaxy map work to convert candidates into finds.

## 5. Existence checks without guesswork

**There is no journal event that lists nearby systems.** Every one of the
250-plus events in the Odyssey journal schema was checked against
`jixxed/ed-journal-schemas`; the only ones that ever carry a system name are
`FSDJump`, `Location`, `CarrierJump`, `CarrierLocation`, `FSDTarget`,
`StartJump`, `NavRoute`, `Scan`/`FSS*`/`SAA*`, `CodexEntry` and the
`Destination` field of `Status.json` — all of which this plugin already reads.
Nothing enumerates what is around you. The galaxy map remains the only oracle,
so the job is to ask it as few times as possible.

### The cheap path: one search per boxel

Galaxy map search matches on **prefixes**. Instead of testing
`Synuefe SH-N a6-2`, then `-3`, then `-4`, you paste `Synuefe SH-N a6-` once
and the result list shows every system that boxel contains.

That is what the probe bar is built around:

| Button | What it does |
|---|---|
| **copy prefix** | copies `Synuefe SH-N a6-` — one paste lists the whole boxel |
| **list ends at [n]** + **list end** | type the highest number the list shows (the field starts with the highest one the plugin knows) → the boxel ends there, every probe above it goes at once (since 4.10; was **boxel done**) |
| **not there** | a single name is missing → above the highest known number it closes the boxel from there up; below it, only that name goes (a catalogue star holds the number) |
| **later** | move this boxel to the back |

**list ends at** also works when the list is longer than what the plugin
knows: type `21` where it knew `19`, and `-20` and `-21` become certain
gaps - they exist, and no database has them. A number smaller than one the
plugin knows is refused: the list was cut off, scroll it to its end.

Any system you click in that result list sets it as target, which fires
`FSDTarget` and writes `Destination` — the plugin picks both up on its own, so
new finds land in the database without you typing anything. Since 4.10 that
takes the name out of the queue wherever it stands, not only at the head:
work the list from top to bottom, the window shows the next open one.
Plotting a route there also writes its exact position (`NavRoute`).

The probe queue is grouped **per boxel**, not by raw distance, so you work one
search at a time instead of hopping between boxels:

```
Synuefe SH-N a6-2   Synuefe SH-N a6    5.0 ly
Synuefe SH-N a6-3   Synuefe SH-N a6    5.0 ly
Synuefe OB-P a5-2   Synuefe OB-P a5    5.9 ly
Synuefe OB-P a5-3   Synuefe OB-P a5    5.9 ly
```

The probe line shows how many candidates the current boxel still has, so you
know what a single **list end** is worth.

**What this changes in practice.** At r=50 ly a sphere holds roughly 800 open
candidates spread over about 600 boxels. Candidate by candidate that is 800
searches. Prefix plus **list end** turns it into about 600 — and every boxel
that turns out empty is retired by one click instead of two or three.

### Prospecting: which boxel first

600 unprobed boxels is a lot of searches, so they are not worked in plain
distance order. Each boxel gets a score from two things that can actually be
measured — no model of the galaxy involved:

1. **Neighbourhood density.** The Stellar Forge places stars by mass density,
   so a boxel surrounded by populated boxels is far more likely to hold
   something than one sitting in a void. Counted over the 26 adjacent boxels.
2. **Source disagreement.** A system that only one of the three databases
   knows is a symptom of thin reporting — and thin reporting is exactly where
   undiscovered systems survive. Counted over the same neighbourhood.

The queue then sorts by **distance divided by the expected finds**: the learnt
chance of a find in the boxel, raised by this score (without learnt chances,
the score and your own results per mass code). So a boxel twice as far but three
times as likely comes first. Names you marked as permit-locked come last. Since
5.6 unknown boxels of mass code a at heights where no a-system was ever seen are
left out, but for a few that are kept as probes:

```
probe  Synuefe SH-N a6-2    5.0 ly  score 2.33
probe  Synuefe OB-P a5-2    5.9 ly  score 2.64
empty  Synuefe SK-I b2-0   13.9 ly  score 3.73   <- jumps the queue
probe  Synuefe UF-I b2-2   18.5 ly  score 4.64
```

The probe line shows it as plain words: `odds high` / `fair` / `low` / `void`.
A boxel scoring `void` has no known system anywhere near it and is almost
certainly empty — worth leaving for last.

### Reading the source coverage

```
sources: EDDiscovery 412, Spansh 425, EDSM 422 | only one knows it: 11 (9%)
promising boxels: 139  (top: Synuefe UF-I b2 4.6, Synuefe TF-I b2 4.6, ...)
```

Three databases that agree closely means the region is well reported and the
remaining unknowns are mostly in genuinely unprobed boxels. A disagreement rate
above 15% flags the opposite — the plugin says so explicitly:
`thin reporting here - good odds for systems no database knows`. That is the cue to
probe hard here before moving the carrier.

## 6. Automatic harvesting

These channels run in the background without any action from you:

| Source | What it yields | Accuracy |
|---|---|---|
| `FSDJump` / `Location` / `CarrierJump` | name, id64, exact coordinates | exact |
| **`NavRoute`** | **every hop of a plotted route** with name, id64, exact position and star class | exact |
| `FSDTarget` | name + id64 of any targeted system | existence proven |
| `Status.json` → `Destination` | id64 of any selected target; the name is rebuilt from it | existence proven |
| `FSSDiscoveryScan` / `FSSAllBodiesFound` | body count, FSS completeness | — |
| `Scan` | body kind, class, `WasDiscovered`, `WasMapped` | — |
| `SAAScanComplete` | mapped bodies | — |
| `SAASignalsFound` / `FSSBodySignals` | bio and geo signals, genus | — |
| `ScanOrganic` | samples analysed | — |

**`NavRoute` is the strongest lever.** The in-game route planner works against
the real galaxy. Plot a route across the sphere and dozens of systems land in
the database with exact coordinates — regardless of whether anyone ever
uploaded them. One action, a large haul.

## 7. External sources

| Source | Priority | Notes |
|---|---|---|
| **EDDiscovery** (`EDDSystem.sqlite`) | 10 | local, no rate limit, very complete. Found automatically under `%LOCALAPPDATA%\EDDiscovery`. The current EDD layout (`SystemTable` + `Sectors` + `Names`, names packed into `nameid`, catalogue names such as `HIP 31330` included) is decoded directly; older layouts fall back to runtime detection. The coordinate scale is verified against the system you are in; the status line reports `verified` or `unverified`. EDD only needs to have been run once with its system database downloaded; it may be running at the same time. |
| **Spansh** | 20 | `POST /api/systems/search`, paged at 500. Index is rebuilt daily from the galaxy dump → up to 48 h behind. |
| **EDSM** | 30 | `sphere-systems` with `minRadius`/`radius`, 100 ly cap. Shells beyond 100 ly are covered by a few 100 ly spheres and cut back to the shell. Leaky-bucket rate limit, followed through its headers. |

**Fair use.** EDSM and Spansh are community services under heavy load; the
plugin asks them as gently as it can.

*Local first, in shells.* When you start a survey, the EDDiscovery file
(local, no network) is read for the whole sphere. EDSM and Spansh are asked
in shells around the centre, nearest first - 0-25, 25-50, 50-75, 75-100 ly
and so on - and both get exactly the same shell. The next shell is only
fetched when it is needed: when you come within 10 ly of the edge of what
has been fetched, or when nothing is left to fly to inside it. The planner
plans only inside the fetched shells, so it never sends you to a system the
next shell would show as known (the statistics window says how far the
online data reaches). A fetched shell is remembered per service for 5 to 14
days, the exact time drawn at random so that many installations do not ask
again at the same moment; a shell lying 90 % inside remembered ones - also
from an earlier survey nearby - is not asked again. Restarting EDMC asks
nothing. *reload online data* in the statistics window asks again on
purpose, paced like everything else. With both online sources switched off
or unreachable, the plan uses the local data for the whole sphere.

*EDDiscovery first.* EDDiscovery's system database is a copy of Spansh's
galaxy dump. When it was updated within the last two days, the systems are
read from the local file instead, shell by shell. The file does not say
which systems have no body yet, so Spansh is still asked once per shell for
that (through the same gateway and daily limit); EDSM is still asked,
because not everyone reports to every network. Tip: open EDDiscovery once before you start a survey (it fetches
the latest changes), then close it - while it runs, its file can be locked.
The plugin notices a locked file and reads it again later.

*FIS.* The flight information system asks Spansh only on your click in
CARRIER - *online* at a favourite carrier (where it was last reported, at
most once per carrier every six hours), *find carriers near me* (the
carriers within 100 ly - the one request reaches 5000 ly, so with none that
close it lists the nearest you may dock at that repair - at most once a day
per region) and, in JUMP PLAN for
a target in the bubble, *known carriers in the target* (the same request
and cache) - through the same gateway and daily cap. The jump plan itself
is planned on your PC (your systems, then EDDiscovery's file); Spansh's
fleet carrier router is only opened in your own browser, and the route you
export there is read back from the page - the FIS sends it nothing.

*Route check.* When you plot a route of two jumps or more through space no
source was asked about (outside the fetched shells), its systems are checked
once: first in EDDiscovery's file (local), then the rest - at most 40 - with
ONE EDSM request by name, through the same gateway, daily cap, offline switch
and EDSM switch. Every system asked is remembered for 14 days, so plotting
the same route again asks nothing, and the briefing can tell *known* from
*in no database (checked: EDSM)* there instead of *not checked*. A single
jump is never checked.

*Probe names at EDSM (4.12).* Some systems are on EDSM with their name only -
reported before the game wrote a journal, without a position (what the
EDSM-RSE plugin shows). After EDDiscovery's file, the plan's probe
candidates are asked by name: ONE EDSM request with at most 40 names per
plan, at most 10 such requests a day (EDSM's other 40 stay for the shells) -
and one a day once 200 names were answered and EDSM knew none (5.6) -, same gateway, offline switch and EDSM switch. A name asked is not asked
again for 14 days - also when EDSM did not know it, which does not make it
absent. A name EDSM knows without a position is certain to exist: it
becomes a flight target at the centre of its boxel (the galaxy map finds it
by name).

*Fuel stops (5.4).* This is the first request the fuel state starts on its
own - not a survey shell, not a click, not the daily update check. It
happens only for a ship without a fuel scoop, in two cases. **Low fuel:**
the ship runs low (5 full-range jumps or fewer) and no station or carrier
it can land at is known in reach from your own journal or the FIS's known
carriers - at most once per low-fuel phase. **A plotted route:** a route
of two jumps or more is one-way with everything known (no refuel stop
beside it, no station behind you) - whatever the fuel, at most once per
plotted route; the same route plotted again asks again only after 24 h. It
is ONE Spansh `stations/search` for the 50 stations nearest to you within
the fuel's reach (at most 500 ly) - for a route, those within two
full-range jumps of its last safe point. The request has a service of its
own in the gateway, `spansh_fuel`, with its own cap of 50 a UTC day, so it
never uses up the survey's Spansh requests; it keeps Spansh's 1 s pause,
and while Spansh asks the plugin to wait, it waits too. A low-fuel phase
ends when you refuel or change ship; a failed request counts too. The
answer is kept for 24 h per 50 ly cell and still counts after a jump into
the next cell; a refuel stop it gives is always shown with its age in the
panel, the log and the FIS. *fuel stops online* in the plugin's settings
(on by default) switches it off; then neither the plugin nor
the FIS shows an online answer. *offline*
sends nothing; a stored answer is still shown.

*Limits.* At most 50 requests per service and UTC day (a 50 ly survey needs
about five), at most 20 Spansh pages (10 000 systems) per shell. The
statistics window shows *external today: EDSM n of 50 · Spansh n of 50 ·
Spansh fuel n of 50*.
*offline* in the plugin's settings sends nothing at all - not even the
update check.

*One polite gateway.* Every request goes through `netgate.py`:

* one request at a time, never in parallel, with a pause between two requests
  to the same service (EDSM 2 s, Spansh 1 s);
* EDSM's rate-limit headers are followed - when few requests are left before
  its reset, the pauses grow; at zero, EDSM is left alone until the reset;
* HTTP 429/503: the wait from `Retry-After` (or 5 s, 10 s), at most three
  tries; then the service is left alone until EDMC (or the FIS) restarts. A wait longer
  than two minutes is not slept through - the service rests until then;
* the User-Agent names the plugin version and this repository;
* every request is logged with time, status and duration in the database
  (table `external_calls`, kept 30 days) and summed up in the EDMC log.

Deliberately **not** used:

* **EDDN live stream** — would need `pyzmq`, which EDMC does not ship; hit rate
  in a remote sphere is effectively zero.
* **Spansh galaxy dumps** — hundreds of gigabytes, not viable inside a plugin.
* **`ImportStars.txt`** as a bulk existence oracle — elegant in theory,
  unreliable since Odyssey, and it overwrites the real visited-stars cache.
  Too risky for data integrity.
* **Frontier cAPI** — commander, ship and station data only.

## 8. Data integrity

Every coordinate carries a quality level. **A lower-quality write never
overwrites a higher-quality one.**

```
40  JOURNAL    FSDJump / Location / NavRoute        exact, game client
30  EXTERNAL   EDSM / Spansh / EDDiscovery          exact, community
20  CONFIRMED  FSDTarget / Destination              existence proven
10  ESTIMATE   derived from name or id64            boxel centre
 0  UNKNOWN
```

No API and no estimate can degrade data you flew for. A confirmed find
automatically clears any stale negative-cache entry for that name.

Everything lives in `shboxsearch.sqlite` in the plugin folder (WAL mode). The
legacy `neareststars.json` and `survey_state.json` are **read only** during
import and left untouched.

Before an update changes the database layout or repairs stored data, the
plugin first copies the database to `shboxsearch.sqlite.schema<N>-<time>.bak`
in the same folder (the newest three copies are kept). To go back, close EDMC
and rename a copy to `shboxsearch.sqlite`.

When EDMC is logged in to Frontier, it fetches your fleet carrier from the
Companion API (at most every 15 minutes) and hands it to plugins. The plugin
keeps the latest answer as it is in `capi_fleetcarrier.json` in the plugin
folder - nothing is sent anywhere. SHBOX FIS reads it for what the journal does
not say: the goods in the carrier's hold, above all the tritium.

## 9. The two work queues

There are two, because these are two different activities.

**Fly** — go there and work the system:

| Kind | Meaning |
|---|---|
| `new` | known system inside the sphere, never visited |
| `scan` | visited, but the FSS sweep is incomplete |
| `dss` | body with a bio signal or of value, not yet mapped |
| `bio` | bio signal present, no sample taken yet |

**Probe** — check in the galaxy map: `gap`, `probe`, `empty`.

Ordering: nearest first, in 5 ly steps. That keeps the flight path short
without letting outstanding work rot. With the setting *flight list: best chance
of a find per ly first* (5.6, off by default) the chance of a find per light year
decides instead. No jump is planned to a system you marked as permit-locked.

### Names without a dash: `Synuefe XV-C d12`

Up to 4.0 this section claimed that such a name means "the boxel holds exactly
one system". **That was wrong**, and 4.1 fixes it.

The boxel number has a high part `n1` and Frontier simply leaves out `0-` when
`n1` is zero. `Synuefe XV-C d12` is system **n2 = 12** of boxel `XV-C d`, and
that boxel can hold `d0`, `d1`, `d2` … like any other. The game says so
itself: the SystemAddress of `Synuefe XV-C d12` (422810994947) decodes to
n2 = 12, and all 58 such names with a known SystemAddress agree. A plain
example in the data: `NGC 2232 Sector AQ-Y d10`, `d11`, `d13`, `d14`, `d15`,
`d16`, `d19` are seven systems in one boxel - and `d12`, `d17`, `d18` and
`d0` … `d9` are real gap candidates.

What the old reading broke, and what 4.1 does about it:

| Problem in 4.0 | 4.1 |
|---|---|
| Probes for n1 = 0 boxels were written `XV-C d-3`, a name that cannot exist | written `XV-C d3` |
| Such boxels could be closed by a galaxy map search that never had a chance | records rebuilt once on start |
| `XV-C d12` closed the unrelated boxel `XV-C d12` (`d12-0`, `d12-1` …) | records rebuilt once on start |
| Gaps below a dash-less name were never proposed | planned like any other boxel |

The search prefix for an n1 = 0 boxel is `Synuefe XV-C d` (no dash). The
galaxy map then also lists `XV-C d1-…`, `d2-…` - those belong to other boxels,
so count only the names without a dash. The probe window says so.

n1 = 0 occurs in the bottom two boxel layers (lowest z) of every sector, and
always for mass code h.

## 10. In-system routing

Arriving in a 40-body system, which order do you fly it in? The journal has
everything needed to answer that properly.

### The data is there, and it is exact

Every `Scan` event carries a full set of Kepler elements. Measured across the
supplied journals:

| Field | Present |
|---|---|
| `SemiMajorAxis`, `Eccentricity`, `OrbitalInclination` | 100% |
| `Periapsis`, `AscendingNode`, `MeanAnomaly`, `OrbitalPeriod` | 100% |
| `Parents`, `DistanceFromArrivalLS` | 98% (the exception is the arrival star, which is the origin anyway) |

That is enough to place every body in real 3D space instead of sorting by
radial distance. It matters: two moons can both read "1090 LS" and still sit
nowhere near each other, while a planet at 1666 LS and one at 1090 LS can be
neighbours if they are on the same side of the star.

Positions are resolved recursively through the `Parents` chain — a moon
relative to its planet, the planet relative to its star — and then shifted so
the **arrival star** is the origin. That last step is essential: in a binary
system the star you drop out at orbits a barycentre thousands of light seconds
away, and without the shift the whole system comes out wrong.

**Verified against the game's own figures.** Comparing the computed radius of
each body with the `DistanceFromArrivalLS` the game reports:

| System | Bodies | Mean error | Worst |
|---|---|---|---|
| Synuefe TH-J b42-5 | 40 | 0.10% | 0.9% |
| Synuefe VC-J b42-3 | 33 | 0.18% | 1.0% |
| Synuefe AH-X b20-0 | 41 | 1.00% | 7.6% |

The larger error in the third is a binary with a distant barycentre, where a
few bodies were scanned at different orbital epochs. Still well inside what
route ordering cares about.

### The route

Nearest neighbour builds a first tour, then 2-opt removes the crossings. Moons
are clustered with their planet, since they sit a few light seconds apart and
splitting them is always a loss. For the 10 to 40 stops a system has this runs
in well under a millisecond.

```
Synuefe VC-J b42-3: 29 stops, 11408 LS, about 82 min
 1. (main star)             0 LS  + 1 min
 2. 2 e                  1666 LS  + 9 min
 3. 2                       7 LS  + 2 min   DSS, bio x2
 4. 2 b                     3 LS  + 1 min
 5. 2 a                     1 LS  + 1 min
 ...
```

By default only bodies that still need something are routed — DSS outstanding,
bio signals unsampled, first discovery. A preference switches to routing every
body. The run starts at the arrival star, so its start is a deliberate step;
*start the route at the arrival star* switched off leaves it out and the
route begins with the first planned body (the FIS follows the same setting).

### The route window

**route** opens a separate window with the full list. Copy and paste has no
place here: bodies are picked in the system map, not typed. Only the external
jump target is ever copied, from the main panel.

The list is built to be read at a glance while flying:

```
Synuefe AH-X b20-0   32 of 32 stops left   16 planetary systems
97391 LS remaining, roughly 178 min

     A
[ ]   1. A                      0 LS   1 min
->  A 1
[ ]   2. A 1                    8 LS   2 min   DSS, High metal content body
->  AB 1                9 bodies    372 LS transit
[ ]   4. AB 1                 372 LS   5 min
[ ]   5.    AB 1 a              1 LS   1 min
[ ]   6.    AB 1 b              2 LS   1 min
...
->  AB 3                2 bodies   1787 LS transit
[ ]  14. AB 3                1787 LS   9 min
[ ]  15.    AB 3 a              2 LS   1 min
```

* **A switch to another planetary system gets its own header** in a larger bold
  font, with an arrow, the number of bodies waiting there and the transit
  distance. That switch is what costs real time — dropping out of orbital
  cruise, crossing thousands of light seconds, dropping back in — and it was
  the thing a flat list hid completely.
* **Moons are indented and set one size smaller** than their planet, so nine
  moons of `AB 1` read as one block instead of nine equal rows.

#### Grouping is by name, not by parent

Moons frequently orbit an unnamed barycentre between themselves, and those
barycentres are usually never scanned — so the `Parents` chain has holes.
Measured on real data, grouping by parent split the ten moons of `AB 1` into
six separate "systems" and produced a route that bounced between them.

Frontier names bodies strictly hierarchically (`AB 1 d` is moon `d` of planet
`AB 1`), so the name is the reliable source. Everything up to the first single
lower-case token is the planetary system. That took the same system from **22
groups down to 16** and put the nine moons of `AB 1` into one consecutive block.

### The system map

The window carries a top-down map drawn on a plain tkinter Canvas — no extra
dependency, redraws in about a millisecond. The projection is the plane
the orbits lie in, seen from above and turned like the in-game system map.

Distances in one system span four orders of magnitude (a moon 2 LS out, a gas
giant 4000 LS out), so the **radius is drawn on a log scale**: angles are exact,
only radial spacing is compressed. Ticked-off stops turn hollow with a dashed
leg, arrows mark the jumps between planetary systems, and range rings give the
scale. **map** toggles it.

### Feedback from the journal

Ticking stops off by hand while flying is busywork, so the plugin does it
itself. `ApproachBody`, `Touchdown`, `SAAScanComplete` and `ScanOrganic` all
name the body directly:

```
route | reached AB 1 c (approach), 5 of 32 done
route | reached AB 1 c (mapped), 6 of 32 done
```

The manual checkbox stays for what the journal cannot see — a body you looked
at and decided to skip.

From the first tick the plugin also measures itself, leg by leg: the time
from one tick to the next against the planned time of the stop just reached
(taken at the tick, while it still holds its work - mapping, samples). The
median of those ratios gives an honest correction for the rest:

```
actual pace 1.4x the estimate - remaining is more like 61 min
```

The median keeps one odd leg - repairs, a landing, a body mapped on the
side - from deciding it; it needs two legs. That line appears in the window
header and in the log. It is the only check the plugin can make on its own
model without guessing, and it is the one that tells you whether the
remaining minutes mean anything. Ticks and the clock reset when you jump to a
different system; after an EDMC restart the clock starts again at the next
tick.

### Systems you were already in

The route does not depend on catching a jump live. On start-up the plugin reads
the newest journal backwards for the last `FSDJump`, `Location` or
`CarrierJump` and takes the system name, id64 and coordinates from there. That
covers the normal case of launching EDMC while already parked somewhere.

If that system has no bodies stored — scanned before the plugin existed, or
while it was not running — the recent journals are replayed once and the route
is built from that. Both paths are logged:

```
current system read from journal: Synuefe TH-J b42-4
route | no bodies stored for Synuefe TH-J b42-4, replaying recent journals
route | Synuefe TH-J b42-4: 17 stops, 55821 LS, about 114 min
```

### What counts as needing a visit

"Work it" means different things on different runs, so it is a set of ticks in
the preferences. Any one of them is enough to put a body on the route:

| Option | Meaning |
|---|---|
| every body | always fly the lot |
| not discovered by anyone yet | `WasDiscovered: false` - the actual prize |
| not surface-scanned by anyone yet | `WasMapped: false` |
| has bio or geo signals | anything the FSS flagged |
| landable | you can set down on it |
| high value | ELW, water world, ammonia, terraformable |
| has rings | |
| DSS or bio still open | what our own records say is unfinished |

On a 46-body system the difference is the whole trip:

```
every body   32 stops   97390 LS   182 min
landable     17 stops   86264 LS   119 min
high value    1 stop         8 LS     5 min
still open    1 stop         8 LS     5 min
```

Your two criteria for "valuable" — no external database entry, and never
surface-scanned — are the first two ticks. They come straight from the
journal's own `WasDiscovered` and `WasMapped` flags, which the game sets
against Frontier's records, so they are authoritative in a way an EDSM lookup
can never be.

### About the minutes

The estimate is now two separate things, because they behave differently:

* **Travel** — an entry time plus `k * distance^0.4`, since supercruise is
  dominated by acceleration rather than cruise speed. Until 20 of your own legs
  are measured it is a generic `40 s + 11 * sqrt(distance)`.
* **On station** — what you do once you arrive. A detailed surface scan and a
  biological sample take very different times, and both are measured.

Both are calibrated from your own journals, and the panel says how many
measurements back them.

**Measuring travel honestly is hard; measuring work is not.** Of eleven
`SupercruiseEntry` → `SupercruiseExit` pairs in the test journals, exactly one
had nothing else happening inside it — the rest contain scans, approaches and
mapping, which is why the same 2961 LS shows up as both 37 and 393 seconds.
Work intervals have no such problem: a sample is bracketed by its own `Log` and
`Analyse` events, and mapping by consecutive `SAAScanComplete` events in one
system, which covers the transfer plus the probe run and is exactly the
per-body rate the estimate needs.

Measured on the test journals:

```
work model from 195 DSS and 12 bio measurements:
  dss 194 s, bio 193 s, approach 45 s
```

Both land near three minutes, which matches the feel of it. The defaults were
150 and 205 seconds, so the calibration moved them by a sensible amount rather
than wildly — a good sign that the brackets are measuring what they claim to.

Timings are filtered with a **trimmed median**, not a mean: journal intervals
are contaminated in one direction only, since the commander can walk away mid-
scan but cannot finish faster than the game allows. The upper tail is noise,
the lower tail is real.

The route summary splits the two so the balance is visible:

```
Synuefe AH-X b20-0: 32 stops in 16 planetary systems, 97390 LS,
about 182 min (178 travel + 4 on station)
```

In a spread-out system almost all of it is transit. The statistics block adds
the other half of the picture — how big the systems around here actually are:

```
systems: 7.5 bodies each on average (2 measured)
```

### Route quality

The optimiser was checked against brute force on every system small enough to
enumerate exhaustively:

| System | Clusters | 2-opt | Optimal | Gap |
|---|---|---|---|---|
| Synuefe TH-J b42-5 | 6 | 2010 s | 2010 s | 0.0% |
| Synuefe VC-J b42-3 | 6 | 2859 s | 2859 s | 0.0% |
| Synuefe TH-J b42-1 | 6 | 1721 s | 1721 s | 0.0% |
| Synuefe TH-J b42-2 | 8 | 3185 s | 3185 s | 0.0% |

Exactly optimal in each case, in under a millisecond. Clustering moons with
their planet is what makes this work: it collapses a 46-body tour into 16
decisions, which is small enough that 2-opt reliably finds the best answer.
There is no gain to be had from a smarter solver here.

## 11. Interface

EDMC's window is shared with every other plugin, so the main panel shows only
what you act on between jumps:

```
Fly     Synuefe QM-N a6-0        7.3 ly
        NEW known, not yet visited
Probe   Synuefe SH-N a6-2   5.0 ly  +-9   [2 in boxel]  odds fair
Here    Synuefe SH-N a6-0   FSS 11/11 | DSS 1 | Bio 1
[Start] [Pause] [50 v] [copy] [route] [info] [probe] [atlas] [scoop]
```

Everything else opens in its own window. A fuel **warning** always appears in
the panel; the full fuel line and the queue counters are off by default and
switchable in the preferences.

| Button | Opens |
|---|---|
| **Pause** / **Resume** | puts the sphere aside for a trip and takes it up again exactly there |
| **copy** | puts the flight target on the clipboard |
| **route** | the in-system route with map and checklist |
| **info** | statistics, fuel, all-time totals |
| **probe** | the galaxy map checking controls |
| **atlas** | ring hotspots and materials, nearest first |
| **scoop** / **refuel** | copies the nearest scoop star in reach - for a ship without a fuel scoop the nearest refuel point |

### The probe window

```
check this name in the galaxy map:
    Synuefe DZ-S a42-0
prefix       Synuefe DZ-S a42-
distance     4.2 ly   uncertainty +-9 ly
this boxel   1 candidate   odds void   known to -
queue        973 probes (gap 0, probe 2, empty 971)

[copy prefix] [copy bundle] [not there]  list ends at [  ] [list end] [later]
[replan] [copy route target] [copy FC] [carrier spot] [x] carrier start   [?]
```

Clicking **Fly** or **Probe** in the main panel copies that name.
**copy bundle** copies one prefix for several of the next probe boxels when
they share sector, letters and mass code - `Synuefe VA-I b` lists b2, b3 and
b17 (and the other b boxels of VA-I) in one galaxy-map search.

## 12. Orders of magnitude

Measured on a live survey (sector `Synuefe`, mass codes a–d):

| Radius | Boxels total | Without a known system | Flight targets | Probes |
|---|---|---|---|---|
| 50 ly | 984 | 620 | 111 | 842 |
| 100 ly | 6 154 | 5 038 | ~190 | ~5 300 |
| 150 ly | 19 142 | 13 380 | ~190 | ~13 600 |

At 100 and 150 ly the empty-probe list is not workable by hand. Recommended:

* Work the empty probes through the **boxel prefix list** — one search per
  boxel instead of one per candidate.
* For large radii restrict mass codes to `b`–`d`; mass code a boxels are only
  10 ly across and dominate the list.
* Do gaps and probes first — they have by far the highest hit rate.

## 13. Deep space operations

Three things decide how far out you can work, and all three are measured from
the journal rather than assumed.

### Ship fuel

Consumption is strongly non-linear — the drive burns roughly `dist ** 2.7`, so
a 64 ly jump costs hundreds of times what a 6 ly hop does. Averaging the last
few jumps is therefore useless on its own: after a run of short hops it claims
thousands of jumps of range, which is how the first version of this got it
wrong by a factor of 400.

Instead a curve `used = a * dist ** b` is fitted to your own
(`JumpDist`, `FuelUsed`) pairs in log space. On the test journals that gives
**b = 2.75**, which matches the drive's documented fuel power of 2.6 to 2.8 —
strong evidence the fit is measuring the real thing rather than noise.

Range is then quoted for both cases that matter:

```
fuel 171/176t (97%) | 12 jumps at max 64 ly | 7449 at your usual 7 ly
  | burn ~dist^2.8 (15 jumps)
```

Twelve jumps if you range out, effectively unlimited if you keep hopping short.
The panel switches to a warning when it gets tight:

```
FUEL CRITICAL - 1 full-range jumps left, scoop now
fuel low - 4 full-range jumps left, find a KGBFOAM star
```

A ship without a fuel scoop (5.4) is sent to a station or carrier with a
pad it fits, never to a star. The stations and carriers you docked at,
your own carrier and the FIS's known carriers come first; with WAYFINDER
on, *in reach* means the NAV panel's 20 ly, in the plugin and the FIS
alike. Only when none of them is in reach at 5 jumps or fewer does the
plugin ask Spansh once - and once per plotted route that is one-way with
what is known, at any fuel level - over its own capped service
`spansh_fuel` (see *Fuel stops* in section 7). An answer with no station
the ship fits says so: *no fitting station in the online
answer (Spansh, n h ago)*.

### Tritium

Tritium is mined from **icy rings**, so an icy ring is what makes a carrier
staging point viable. Ring classes come straight from the `Scan` event and are
stored per body, with the icy ring mass carried through — a bigger ring means a
longer usable seam, which matters if the carrier is going to sit there a while.

The statistics block reports what is available where you are:

```
tritium: 1 system with icy rings here (nearest Synuefe AH-X b20-0 at 0 ly)
```

Measured on the test journals: 29 bodies with rings, 15 of them icy, the
largest at 2.4 × 10¹⁶ MT.

### Where the carrier goes next

**carrier spot** answers the question the `AREA COMPLETE` message raises. It
scores every known tritium system in a volume three spheres wide against three
things that pull against each other:

* overlap with ground already surveyed — wasted effort
* unexplored boxels in the new sphere — the reason to go at all
* tritium on site

Tritium is a **hard gate**, not a weighting: a staging point you cannot refuel
at is not a staging point.

```
next carrier position (tritium on site):
  Synuefe QT-K b41-2    112 ly | 2 icy rings | overlap  3% |
                        847 boxels unexplored | score 3.21
```

It only ever proposes somewhere an icy ring has been seen with our own eyes.
Guessing at unvisited systems would risk sending the carrier somewhere it
cannot refuel — so when nothing qualifies yet it says so plainly:
`no tritium system known far enough out yet - scan icy rings as you go`.

That is also the practical argument for keeping the **has rings** filter on
while working a sphere: every icy ring you scan becomes a candidate for the
next hop.

## 14. Orbital drift, and when the route goes stale

Bodies keep orbiting while the game is paused, while you sit landed, and while
it is shut down. The orbital elements in a `Scan` event are a snapshot taken at
that moment, so every body is now advanced along its orbit by the time elapsed
since - the scan timestamp is stored per body for exactly that.

Since 5.3 that is a choice. The FIS SYSTEM view has **Positions: scan time |
now** and takes *now* by itself only once the orbit check (STATISTICS ›
LEARNING STATUS › *Orbit model hits*) has 10 later sightings and 90 % of them
within 1 % of their orbit; the plugin's route moves the bodies on only with
*plan with the bodies where they are now* (Windows tab, on by default; off,
the route uses the positions at the scan).

**How much does it actually matter?** Measured across every body on record:

| Elapsed | Worst drift | Body |
|---|---|---|
| 20 min | 0.53 LS | a moon with a 32 h period |
| 2 h | 3.19 LS | same |
| 12 h | 15.24 LS | same |

Small over a coffee break, real overnight. On a tight cluster where moons sit
2 LS apart, 15 LS is enough to genuinely reorder them.

So rather than rebuild blindly, the plugin **compares and only replaces when
the order actually changed**:

```
route | lift-off: order still optimal (8 LS)
route | game restart: order changed, 11412 LS -> 11208 LS (-204)
```

It triggers on `Liftoff` - which is what ends a surface pause - and on the
synthesised `StartUp` after a game restart, whenever tasks are still open.

## 15. The map

Three sizes via the **size** button (340 / 480 / 640 px), because a dense
system needs the room. The default is now medium rather than small.

The **last body you approached** is drawn as a blue ring with a filled centre
and a `last here` label. The live position is in no journal event, so this is
the closest thing to "you are here" that the data allows - and it is deliberately
a colour that never appears in the theme, so it cannot be confused with a route
marker.

## 16. Statistics window

**info** opens its own window, in the host's colours, as labelled tables
rather than a wall of text. Only figures that inform the next decision are
included.

```
Progress in this sphere
  Systems known           146
  Visited                 41  (28.1%)
  Fully surveyed          17  (11.6%)
  Still to fly            109
  Still to check          811

Systems in no database
  Certain (boxel gaps)    27
  Estimated further       412
  Estimated total here    ~585
  Boxels closed           7 of 984  (0.7%)
  Boxels never probed     585

What we contributed
  Bodies scanned          164
  Bodies mapped           104
  First discoveries       7

Database coverage
  EDDiscovery             412
  Spansh                  425
  EDSM                    422
  Only one source knows it  11  (9.0%)

This sphere
  Centre                  Synuefe TH-J b42-4  r=50 ly
  Bodies per system       7.5 average over 12 systems
  Time per system         14 min average (9 measured)
  Time in this sphere     2.1 h over 9 systems
  Fuel                    fuel 171/176t (97%) | 12 jumps at max 64 ly

All time
  Systems visited         38
  Distance flown          973 ly
  Bodies scanned          462
  Bodies mapped           231
  First discoveries       13
  First to map            192
  Bio sampled             11
  Boxels closed           14
  Names ruled out         31
  Spheres surveyed        3
```

**Percentages are clamped to 100.** Coverage is measured against an estimate,
and an estimate that turns out low must never produce "112% explored" - that
would destroy confidence in every other number on the page.

Time per system comes from measured intervals between jumps, discarding
anything under 30 seconds or over three hours so that pauses and instant hops
do not distort it.

## 17. What the survey actually pays

Sales are recorded from `MultiSellExplorationData`, `SellExplorationData` and
`SellOrganicData`, and reported in the info window:

```
Earnings
  Exploration data      11.8 M cr from 556 bodies
    per body            21 255 cr
  Biological data      228.7 M cr from 31 samples
    per sample       7 376 423 cr
  Total earned         240.5 M cr over 5 sales
  Bio vs mapping           347x more per unit
```

**That ratio is the most useful number the plugin produces.** Scanning and
mapping 556 bodies earned 11.8 M; thirty-one biological samples earned 228.7 M.
Per unit of effort, bio is over three hundred times ahead - and the bonus is
where it comes from: 164 M of the 228 M was first-discovery bonus, paid only
because nobody had logged those species before.

Two practical consequences:

* Keep **has bio or geo signals** ticked in the visit filters. On the numbers
  above, one sample is worth more than a whole system of mapping.
* First-discovery bonus is the whole game. It is paid for being first, which
  is exactly what the boxel gap hunting is for - a system no database knows
  has never had its organics logged either.

The figures are yours, not estimates: they come from what the game actually
paid at the counter.

## 18. Mining hotspots

Ring scans report their mining materials in `SAASignalsFound`, right next to
the biological ones:

```json
{"BodyName": "Synuefe CC-G b3-0 5 A Ring",
 "Signals": [{"Type": "Rhodplumsite", "Count": 2}, {"Type": "Monazite", "Count": 3},
             {"Type": "Platinum", "Count": 3}, {"Type": "Painite", "Count": 1}]}
```

Those were being discarded - the ingest only looked for Biological and
Geological. Keeping them turns the survey into a mining atlas of your own
making. From the test journals alone:

```
Monazite              7 rings, 17 hotspots
Low Temp. Diamonds    5 rings, 14 hotspots
Rhodplumsite          3 rings, 13 hotspots
Platinum              4 rings,  8 hotspots
Tritium               3 rings,  3 hotspots
```

**atlas** opens a searchable list, nearest first:

```
material [Platinum v] [refresh] [close]

system                     ring                        x  ring type  distance
Synuefe ZB-J d10-61        13 A Ring                   3  Icy             12 ly
Synuefe ZB-J d10-61        13 B Ring                   1  Icy             12 ly
Synuefe TH-J b42-2         D 4 A Ring                  1  MetalRich       21 ly
Synuefe CC-G b3-0          5 A Ring                    3  MetalRich      981 ly
```

Clicking a row copies the system name. Choose `(all)` to see everything with
the material named in the last column. The point is the months-later case:
when the carrier needs tritium or you want a platinum run, the answer is
already in your own data rather than a forum search.

## 19. Learning, fuel and commanders

Some later parts are described where they arrived, in the version history:

* **Learning from your own data** (4.7) - counting, averages and 95 % ranges
  from your own prospected rocks, mining runs and Rhino rigs; a thin group
  leans on the broader one (that ring, else rings of its class, else any
  ring), and a value resting on little data is marked as thin. See
  [Learning from your own data](#learning-from-your-own-data); the genus
  forecast from your own samples is in
  [Bio prediction from your own finds](#bio-prediction-from-your-own-finds).
* **Limpets per ship and mining tool** (5.6) - how many limpets a session
  takes, from your own prospected rocks: the tonnes a rock of a given share
  gives, the prospectors and collectors you use per rock and the shares of
  each field you mined, learnt per ship and tool (a Type-11 with the volley
  repeater apart from a Type-10 with lasers). FIS LIMPET LOAD plans for the
  field you are at, the balance in MINING STATUS, the MFD and the overlay's
  LIMPETS line use it from the first rock; LEARNING STATUS shows what it
  rests on. Prospectors that never report a rock and the by-catch you keep
  count too. Replayed on 44 own sessions, each with only what was known
  before it: the balance is off by about 75 limpets in the first three rocks
  and 40 later on, so read it as a direction that firms up as you mine.
* **Fuel** - the model is in [Deep space operations](#13-deep-space-operations).
  The burn curve is learnt per ship and commander (4.7, [Plugin](#plugin)); on
  a plotted route the briefing names the star to scoop at the latest, with one
  jump in hand (4.8, [Scoop at the latest](#scoop-at-the-latest)).
* **Commanders** - exploration per commander, knowledge shared, a main
  commander for the survey (4.8,
  [Several commanders on one PC](#several-commanders-on-one-pc)); the first
  route after a carrier ride starts at the carrier
  ([First route from the carrier](#first-route-from-the-carrier)).

---

# Version history

Oldest first: the versions at a glance, the fixes of 3.x and 4.0, then
what changed in each release from 4.1 on.

## Version numbers so far

| Version | Notes |
|---|---|
| 4.0.0 | first release: sphere survey, boxel gaps, in-system routing, deep space, mining atlas |
| 4.1.0 | n1 = 0 naming rule fixed, EDDiscovery source working again, bio counter fixed, physical body data stored |
| 4.2.0 | cockpit overlay, bio prediction from own finds, route plot targets through unprobed boxels |
| 4.3.0 | discovery filters fixed, supercruise timing on real legs, atlas for body signals and materials, 30 s briefing |
| 4.4.0 | surface track and finds on bodies, exobiology sample distance in the overlay, SHBOX FIS |
| 4.5.0 | mining block in the overlay, carrier hold from Frontier's Companion API, FIS: galaxy 3D, mining, statistics |
| 4.5.1 | fixes: FIS keeps following a journal the game rewrote, live-link watchdog; mining block only from a prospector in a mining ship |
| 4.6.0 | local first: online sources in shells when needed, daily cap, offline switch, EDDiscovery first; FIS: Rhino rigs and hold, open bio signals, data at risk, on foot, QR code, OBS mode |
| 4.7.0 | Mozilla Public License 2.0; honest information levels in the briefing; fuel model per ship; FIS: known and favourite carriers with docking access, learning from your own mining, themes, combat mode, cockpit configuration, ATLAS SYSTEMS |
| 4.8.0 | exploration per commander with a main commander; first route from the carrier; latest scoop on a plotted route; data lost with the ship planned again; FIS: VEHICLE tab, deeper themes, unsold data with risk level and the first-footfall bonus |
| 4.9.0 | README in a new order; overlay: absolute course, "lost - redo"; route check of a plotted route (one EDSM request); prospecting learnt from your probes; FIS: synthesis per tier and tank size in VEHICLE, docked stations in the SYSTEM map, plot corridor in GALAXY |
| 4.9.1 | fixes: live DSS timing, own carrier after a jump aboard, damaged StarPos, pre-release tags in the update check; journal reading in its own module `journalscan.py` |
| 4.10.0 | sector names computed (EDTS) and hand-authored sectors planned under their own names; codex region in the briefing and the FIS (region map); galaxy map list: catalogue stars fill their number, *list ends at* replaces *boxel done*; probe candidates looked up in EDDiscovery by id64 |
| 4.10.1 | fixes: worker threads reach the window only through EDMC's one allowed call; FIS: BRIEFING comes to the front only for a jump target, reads only for this PC's own address, only the plugin's keys from EDMC's settings; EDMC's User-Agent; flake8 by EDMC's rules; the 4.0 helper scripts removed |
| 4.11.0 | load.py split into modules, relative imports, EDMC's complexity limit kept (journal handling 69 -> 7); FIS: your own limits for unsold data; EDMC closes after the plugin's work; settings through EDMC 5's API; FIS: Python found by itself, no error details to the browser, damaged positions skipped |
| 4.12.0 | overlay situation column (star ahead, data at stake, landing card, system value, ring, boxel, route fuel, carrier countdown, session tally); ground mining: Rhino and ship hold; ship flown off - recall it; the hovering ship waits, SHIP AWAY from 2.3 km; surface compass stays on the ground, not on foot aboard the carrier; FIS PLANET follows you; settings on tabs; a finished system can get no route; mining overlay: limpets, full in, spare limpets; cockpit overlay in a window of its own (beta); file check at every start; probe names EDSM knows become flight targets; FIS: carriers near you (Spansh, on a click), your key bindings in SHIP; fixes: surface compass, mining block, bio distance and the self test button work again (broken since 4.11), Brain Trees - one signal, several species, belt clusters no longer fill up the FSS count; every function within EDMC's complexity limit, documented, self tests out of the download |
| 4.12.1 | fix: when EDMC passes on no journal events (the game wrote its journal anew), the plugin warns, stores the missed landings, samples and finds itself and places them by the stored track; a replay fills in positions marks were stored without |
| 5.0.0 | finding unknown systems first: chance of a find per candidate, probes in the order that pays, proofs of absence, NEXT HOP; orbits in their parent's frame (94 % within 1 %), far companions and brown dwarfs drawn right; a reality check of every learnt model; faster pages; STATISTICS in sub-tabs, forecasts, GAIN / LOSS as a company's books, TRADE, CARRIER TRADE and JUMP PLAN; themes on every page; LIFE SUPPORT lamp; fixes |
| 5.0.1 | fixes: in-system route reaches the best order; EDDiscovery's archive read in short pieces; false "lost in a crash" marks taken back; ships stored after the hangar list keep their place; FIS header, tables and BRIEFING readable at 1600 px; FIS hardening (token, writing calls, fis.ini) |
| 5.1.0 | mining fields rated and their chance before mining, self-learning; SPOT in the overlay on a hotspot target; vouchers at stake; unexplained credits; statistics: records & atlas, play patterns, engineering, materials flow, trip report; carrier equipment; LEDGER and PLANET INFO as reports; source and age, codex region outlines, legend switches; 'not in the galaxy map' expires, phantoms; probe order from misses; first finds on a route; FIS answers 2-3x faster |
| 5.2.0 | fuel safety (warning at 5 jumps, fuel stop at 2), ONE-WAY? before a boosted jump, stars that hurt, QRH emergency lists and the Fuel Rats card; one learnt existence model, probes ordered by expected finds, the NAV panel as proof (panel sweep), NEXT HOP by expected value; WAYFINDER (experimental) with own permit marks; BIO TARGET, VALUABLE BIO, MOST BIO SIGNALS; the overlay's own window is the default; compliance and security audit; fixes |
| 5.3.0 | fuel management from the drive's own formula (modules and engineering, laden or empty, calibrating/calibrated, ships without a scoop, Loadouts EDMC did not pass on); the game's 4.5 Law & Disorder update (target bounty, CMDR STATUS); the task flow as add-on elements, all off by default: Tasks / Next panel lines, the TASKS overlay block, cockpit pages for a tablet or own screen (tasks, next jump, fuel, flight plan, debrief, emergency) with a page ring and priority like an airliner's system display; emergency lists first, checks before the jump, the time left in the sphere, the worth of each step, unsold data at stake, a debrief per system and session, one profile hint; `/api/display` schema v1 for other devices; pause and return points; CG tab; colonisation candidates; the overlay follows the scene; planets where they are now |
| 5.4.0 | approach to a known settlement like an instrument approach (one path through the game's glide, glide slope and localizer scales, the speed after the glide from the sink rate learnt per ship type and gravity band, the pad block, pads learnt from your own dockings); threat warning and HAZARD LOG; TARGET BUILD from a Coriolis export; ROLE CHECK; DAILY P&L; fuel without a fuel scoop (own refuel points, one capped Spansh lookup, route check); a calmer low-fuel warning at scoop stars; CARRIER TRADE of someone else's carrier; carrier cooldown in the overlay; cockpit displays as an MFD (overview, situation pages, MINING, APPROACH, LANDING PAD, SYSTEM); the modules of Law & Disorder; load time; two compliance and security audits; fixes |
| 5.5.0 | the FIS laid out by when you need it: tabs in the order of a flight in five groups (FLIGHT, SHIP, WORK, MONEY, LOG) with the keys 1 to 0 in that order, sub-tabs in one place, SHIP by task (LIVE, FLIGHT ENGINEER, RISK, SYNTHESIS, MATERIALS, QRH), a calmer BRIEFING, GALAXY, SYSTEM, STATISTICS and ATLAS; the data and calculations of 5.4 |
| 5.5.1 | fixes from a combat zone: the threat warning stays through a long fight and ignores police stops; hull, modules and ammunition say how old they are, a rearm or ammunition synthesis refills; life support; TARGET and the cockpit displays in a fight; security fixes for the FIS's own files, connections and settings page |
| 5.6.0 | planets in 3D (PLANET, PLANET INFO with a situation scan); STAR CHART NEARBY in GALAXY; the three best next hops without a target; the NAV panel sweep where it pays, height bands and find odds learnt, a step-by-step guide; SYSTEM turned like the game's map; limpets, collectors and tonnes per rock learnt per ship and tool, LIMPET LOAD; cockpit displays with one instrument per page and six themes; the source of every value; journals the game writes anew told at once; safer files |

## Fixed since v3.0.8

* **Preferences tab crashed.** `myNotebook.Entry` was removed in EDMC 6.0
  (`AttributeError: module 'myNotebook' has no attribute 'Entry'`, line 1287).
  Now `nb.EntryMenu`, with `tk.Button` for buttons.
* **Preferences tab crashed again in 4.0.0-rc.** Nested `nb.Frame` containers
  used `pack()` inside a grid-managed notebook frame
  (`TclError: cannot use geometry manager pack inside ... managed by grid`).
  The whole tab is now laid out with `grid()` and no nested containers.
* **EDDiscovery hook pointed nowhere.** It looked for `EDDUser.sqlite`; the
  system data lives in `EDDSystem.sqlite`.
* **Wasteful cube tiling.** 27 tiles of 200 ly edge length for a 50 ly radius.
  Replaced by a single sphere query, or a clean 100 ly decomposition.
* **id64 was thrown away.** `survey_state.json` had `id64` null throughout,
  making the exact boxel geometry unusable.
* **Boxel designations were treated as untargetable.** Names like
  `Synuefe XV-C d12` were held back entirely. With exact coordinates behind
  them they are real systems, and their boxels need no probing at all.
* **No durable knowledge store.** `neareststars.json` was rewritten on every
  run and `survey_state.json` was throwaway state.

## Fitting on a 1080p screen

A 29-body system produces a route taller than the monitor. Three changes:

* **The stop list scrolls.** It sits in a canvas with a scrollbar and a mouse
  wheel binding, capped at 360 px. Without it the bottom of a long route -
  including the buttons under it - was simply unreachable.
* **Windows are capped to the screen.** `_fit_to_screen` measures the monitor
  and clamps width and height, leaving a margin. Tk will otherwise place a
  window whose bottom edge is off-screen with no way to get at it.
* **The map got smaller**: 260 / 340 / 460 px instead of 340 / 480 / 640,
  since it now shares the height with a scrolling list. The **size** button
  still cycles it.

### The blank map

The map stopped drawing in large systems. The cause was a one-character class
of bug:

```python
w = int(_route_map.winfo_width()) or _MAP_W
```

Tk reports a width of **1** for a widget it has not laid out yet, and `1` is
truthy - so `w` became 1 instead of the fallback, `span` went negative, and
the function returned without drawing anything. It looked intermittent because
it depended on whether the window happened to be mapped before the first draw.

Fixed by testing the value rather than its truthiness, plus a retry once the
window is mapped:

```python
if w < 40 or h < 40:
    w, h = _MAP_W, _MAP_H
    _route_win.after(150, _route_map_draw)
```

Verified by forcing `winfo_width()` to return 1: the map now draws 3479
elements where it previously drew none.

### The main panel

The statistics block is gone from the panel entirely. It was twelve lines in a
window shared with every other plugin, and every one of those lines is in the
info window already. What remains is four lines and one row of buttons; the
fuel line and queue counters stay off unless switched on, and a fuel **warning**
always shows regardless.

## Ticks are remembered

Working a 30-body system takes longer than one sitting. The ticks are therefore
stored per body in the database, not in a session list - fly out, come back
days later, and they are still there.

```
Synuefe ZB-J d10-61   24 of 29 stops left in 16 planetary systems
10820 LS remaining, roughly 89 min
5 ticked off - kept across restarts
```

Two ways a stop gets ticked:

* **Automatically**, when the journal says you were there - `ApproachBody`,
  `SAAScanComplete`, `Touchdown` and `ScanOrganic` all name the body, so
  normal flying needs no clicking at all.
* **By hand**, for what the journal cannot see: a body you looked at and
  decided to skip.

**reset ticks** clears them for the current system only, and says how many it
removed. The database also tracks which systems are part-worked, which is the
list you want when deciding where to go back to.

## Why the map was a straight line

Early versions projected every system onto the X/Z plane, on the assumption
that orbits sit near the galactic plane. Measured across real systems, that is
wrong most of the time:

| System | spread X | spread Y | spread Z |
|---|---|---|---|
| Synuefe ZB-J d10-61 | 662 | 668 | 615 |
| Synuefe VC-J b42-3 | 1457 | 1276 | **8** |
| Synuefe TH-J b42-1 | 571 | 761 | **3** |
| Synuefe OB-L b41-3 | 1623 | 1280 | **13** |
| Synuefe AH-X b20-0 | 22350 | **10255** | 20161 |

In five of six systems Z is within a few light seconds of zero while X and Y
span thousands - so an X/Z projection collapsed the whole system onto one
horizontal line, which is exactly what it looked like. The one binary in the
set is the other way round, so no fixed plane works either.

The plane is now picked per system by dropping whichever axis varies least.
Every system then spreads across both dimensions:

```
Synuefe AH-X b20-0   plane X/Z   spread u=25332 v=22867  (dropped Y, 11661)
Synuefe ZB-J d10-61  plane X/Y   spread u=  705 v=  662  (dropped Z,   660)
Synuefe VC-J b42-3   plane X/Y   spread u= 1341 v= 1278  (dropped Z,     8)
```

### Labels

Two changes on top of that:

* **Only planets are named.** Moons sit a few light seconds from their planet
  and their labels only piled more text into the same spot.
* **Labels are nudged apart.** They are drawn after all the bodies and each
  one looks for a free slot - right, left, above, below - rather than
  overprinting a neighbour.

On the 29-stop system that takes the map from 29 overlapping labels to 17
readable ones.

## "last here" pointed at the wrong body

`BodyID` is only unique **within a system**. The marker recorded the id but
not which system it came from, so on arriving somewhere new it happily pointed
at whatever body happened to share that number - which is why it stuck to a
plausible-looking but wrong planet.

The system address is now stored alongside, and the marker is drawn only when
the two agree.

## Two fixes

### "last here" stopped moving

The marker was updated only on `ApproachBody`. In a real session that fires 11
times while `Touchdown`, `Liftoff` and `SAAScanComplete` together fire 180 -
so it usually pointed at wherever it had last happened to be set.

Worse, the update sat inside the event dispatch chain, where an earlier
`elif ev in ("ApproachBody", "Touchdown")` branch matched first and swallowed
it. Adding more branches further down could never have worked.

Position tracking now runs **before** the chain, for every event that carries
a `BodyID`, and is cleared on jumping to a different system:

```
FSDJump          -> body=None  (new system, marker cleared)
SupercruiseExit  -> body=4     sys=11673049507177
ApproachBody     -> body=7     sys=84724781754
SAAScanComplete  -> body=16    sys=84724781754
```

### Black on black in the mining dropdown

An `OptionMenu` popup is a separate Tk `Menu` hanging off the button, not a
child in the widget tree - so walking children to apply the theme never
reached it, and it kept Tk's defaults. It is now fetched through the widget's
`menu` option and configured directly, including the highlight colours. The
radius picker in the main panel got the same treatment.

## What changed in 4.1

### Fixes

* **Names without a dash** (`Synuefe XV-C d12`) are now read correctly as
  system n2 of an n1 = 0 boxel - see
  [Names without a dash](#names-without-a-dash-synuefe-xv-c-d12). Candidates
  are generated in the form the game actually uses, and boxel records written
  under the old rule are rebuilt once on start (logged as
  `database repair (n1=0 naming rule)`). Closures backed by a real *not there*
  click are kept.
* **EDDiscovery returned nothing.** Current EDDiscovery stores names packed
  into a `nameid` column and has no SystemAddress column; the plugin took
  `edsmid` for an id64 and every row was dropped. The current layout is now
  decoded directly - tested on a 19 GB `EDDSystem.sqlite`: 723 systems for a
  50 ly sphere in 0.4 s, every name identical to Spansh/EDSM, no position
  differences. A database locked by a running EDDiscovery is reported as
  `busy` instead of raising.
* **Bio samples were counted again on every journal replay** - including the
  automatic one behind the route window. Bodies looked sampled when they were
  not (79 of 91 bodies had more samples than signals on the test data). The
  counter is now the number of distinct species analysed, and the one-time
  replay after the update sets it right.
* **Route window replayed the journals over and over** when arriving in an
  unscanned system. Now once per system and session.
* **Update check** logs why it did or did not run.

### New data per body

Stored from every `Scan` from now on (and from your history by the one-time
replay): radius, mass, surface gravity, temperature, pressure, atmosphere and
its composition, volcanism, material composition, tidal lock, axial tilt,
rotation period, `WasFootfalled`, full ring list with inner and outer radius;
for stars mass, absolute magnitude, age, luminosity class and subclass. Every
`ScanOrganic` analysis records species, genus and variant per body.

Nothing is shown with it yet. It is the groundwork for bio predictions
(which genera are possible on a body before landing) and for features to
come.

## What changed in 4.2

### Fix: options that were on by default were off

EDMC 6 keeps its settings in `config.toml`, and a switch that was never
saved there reads as *off*. The plugin applied its own "on" default only
after asking, so it never took effect: the **update check** has not run since
4.0 for anyone who had not saved the preferences since then, and the new
overlay would have stayed dark. The default now goes to EDMC directly.

### Cockpit overlay

With [EDMCModernOverlay](https://github.com/SweetJonnySauce/EDMCModernOverlay)
installed (or the older EDMCOverlay), two small blocks appear over the game:

```
SHBOX > NEXT TARGETS
1  A 1 d                 1646 LS  BIO 1 Brain Trees
2  B 1                  74714 LS  DSS
3 of 4 left  ~95 min
```

* **NEXT TARGETS** - the next three stops of the in-system route, with the
  distance and what is to be done there; refreshed on every route change and
  every tick. Violet = never discovered, amber = biology still open.
* **BRIEFING** - for thirty seconds after selecting a jump target, and on
  arrival: star class and whether it can be scooped, which databases know the
  system - `IN NO DATABASE - first discovery likely` in violet when none
  does -, open candidates in its boxel, fuel.

The overlay steps aside while the game shows a full-screen view of its own -
galaxy map, system map, orrery, FSS, DSS, codex, station services - and comes
back when you return to the cockpit. Selecting a jump target happens in the
galaxy map, so its briefing is held back and shown the moment you close the
map, instead of covering the map's system panel.

**Situation column (4.12).** In the corner across from the other blocks
(left and right swap), a few lines that the game's own HUD does not give -
each only while it matters, warnings first:

```
! NEUTRON STAR ahead - jet cones hurt
RISK  interdiction - unsold ~48.2 M Cr
      14 systems · 212 bodies · 61 first
LANDING  2 a 2.55 g !
         905 K ! · thin ammonia atmosphere
BIO  Stratum 19.0 M · Bacterium 1.0 M
SYSTEM  12/24 scanned · ~3.1 M Cr · 9 new
*  1 ELW · 2 terraformable
DSS  3 to map ~+9.8 M Cr · 3 first
```

* **star ahead** - into hyperspace towards a neutron star, white dwarf or
  black hole.
* **unsold data at stake** - while in danger, interdicted, overheating,
  under attack or with the hull below 60 %: what you carry unsold (bodies,
  first discoveries, species) and about what it is worth.
* **landing card** - approaching a body: gravity (amber from 2 g, red from
  3 g), temperature, atmosphere, the genera still open with the best price
  you were paid for each, and what else was found there.
* **system value** - after the honk, when all bodies are found and after a
  map: what your scans are worth, the earth-likes, water and ammonia worlds,
  terraformables, and what mapping the worthwhile ones adds. An estimate
  from the formula players worked out from the game's payouts.
* **ring** - dropping at a ring (or mapping it): its hotspots and what you
  last sold each material for.
* **boxel** - on arrival during a survey: how much of the boxel is known.
* **route fuel** - when a route is plotted: where to scoop at the latest.
* **carrier** - your carrier's jump: countdown, distance and tritium.
* **session** - after a sale or on docking: `SOLD 4.0 M Cr - well done`
  and what this session brought.

What you were paid is read once from your journals at the start; nothing
leaves your computer.

**Still out (5.0).** Out of supercruise and neither docked nor landed, one
blue line on the left, half way down, names what is still out - `SHIP
GEAR DOWN · HARDPOINTS OUT · LIGHTS ON` (and an open cargo scoop); in the
SRV and the Nomad lander their gear, hardpoints, lights or high beam
(`NOMAD GEAR DOWN · LIGHTS ON`). The game shows these as small icons; this is the
second look. On foot in heat or cold the same place shows `SUIT VERY HOT
812 K`, the suit's health and - once it falls - `~0:40 left` at the rate
it falls now (measured live from Status.json, with the seconds it rests
on). Each on/off in the settings.

*Preferences -> SHBOXSEARCH -> Overlay*: on/off, briefing on/off,
the situation column's warnings, places and session tally each on/off,
the "still out" line and the suit warning on/off,
**landing pad (experimental)** on/off - after docking is granted one line
(on top of the "still out" lines, until you are down) says where the pad lies ("Pad 23 · 11 o'clock, back", on carriers size,
side and row of the deck as the FIS draws it; layouts from LandingPad by
bgol, GPL; outposts and megaships: "Pad 3 · position not known"; at stations on
the ground no pad line - the approach's pad block leads there, see below),
position (four corners). The preferences show whether an overlay plugin was
found. Without one nothing happens. The overlay is a separate transparent
window drawn by the overlay plugin - it only displays, nothing is sent to the
game.

*Own window (the default since 5.2.0).* *Draw with* in the same section
chooses *own window* (the default) or EDMCModernOverlay, the backup - also
used by itself when the own window cannot be made: the plugin draws the same
blocks into a transparent window of its own - no extra plugin, no extra
package. The window has no frame, stays on top, lets every mouse click
through to the game and never takes the focus; it shows only while the game
is the window in front, so Alt+Tab hides it. The game must run in a
*borderless window* - an exclusive full screen covers every other window
(ModernOverlay's too). It uses the primary screen.

### Bio prediction from your own finds

Before a DSS probe the game only says "2 biological signals". 4.2 learns from
every organism you have analysed which conditions each genus was found under
(atmosphere type, planet class, gravity, temperature - the data 4.1 started
storing) and names the likely genera for a body you have not probed yet:

```
Wregoe GI-A c14-6 A 5    SulphurDioxide 0.51 g 282 K  ->  Bacterium?, Stratum?
```

The `?` marks a prediction. After the DSS probe the game names the genera
itself and the plugin shows those instead. Shown in the route list and in the
overlay; the EDMC log states what it learned from
(`bio | bio model from 79 sampled bodies, 12 genera ...`).

How good is it? Measured on the test data by hiding one body at a time and
learning from the rest: the first genus named is right for **89 %** of the
bodies, and 72 % of all genera actually present are among the three named.
No rule table from elsewhere is used - it is your own data, so it improves
with every sample and knows nothing about genera you have never found.

### Route plotting as a probe

Every route plotted in the game writes all its hops - name and exact
position, straight from the game's galaxy - to `NavRoute.json`, which the
plugin harvests. That includes systems no database knows. 4.2 picks a plot
target whose straight line crosses the most unprobed, promising boxels:

```
plot route   Synuefe PG-L b41-4  79 ly, 68 unprobed boxels on the way
             (economical route = more hops = more systems)
```

**copy route target** in the probe window puts the name on the clipboard;
paste it into the galaxy map and plot. Plotting as an *economical* route makes
more, shorter jumps and therefore lands more systems in the database. The
suggestion is recomputed after every jump. You do not have to fly the route -
the plot alone harvests it.

### AI disclosure

The bio prediction compares value ranges and counts from your own samples -
simple statistics, no trained model. Like the rest of the plugin it is not an
AI system under the EU AI Act; see [AI_TRANSPARENCY.md](AI_TRANSPARENCY.md).

## What changed in 4.3

### Fix: "not discovered by anyone yet" never matched

The route filters **not discovered by anyone yet** and **not surface-scanned
by anyone yet**, and the **first** label in the route list, compared the
journal flags with `False`. The database hands them over as `0`, so the test
never succeeded - since 4.0, these filters routed nothing. Measured on the
test data, in the 15 systems that hold undiscovered bodies:

| | before | after |
|---|---|---|
| not discovered by anyone yet | 0 | 207 (all of them) |
| not surface-scanned by anyone yet | 0 | 135 |
| "first" label in the route list | 0 | 207 |

Undiscovered bodies are what the survey is for, so this is the most important
fix since the naming rule in 4.1.

### Fix: supercruise timing measured on the wrong distance

Each supercruise flight was paired with the *arrival distance* of the target
(its distance from the arrival star) - not the distance flown when you hop
from one planet to the next. 4.3 measures body-to-body flights, with the
distance between the two bodies taken from their orbits at the time of the
flight, and also reads them from your existing journals at start-up.

It is deliberately cautious: only flights of 100 LS or more count (shorter
ones are mostly approach and landing), at least 20 are needed, and a fit that
ends on the edge of its range is rejected. Most mapping happens from
supercruise without dropping out, which leaves few clean flights - on the
test data 28, not yet enough - so the defaults stay until enough have been
flown. The EDMC log says which: `supercruise model unchanged: ...` or
`supercruise model from N body-to-body legs: ...`. The live pace correction
in the route window (`actual pace 0.4x the estimate`) is unaffected.

### Atlas: body signals and materials, searchable like ring hotspots

The **mining** button is now **atlas**. Its window has three views, each
searchable, nearest first, a click copies the system name:

* **ring hotspots** - as before.
* **body signals** - everything FSS and DSS report on a body: planetary
  mining locations, geological, biological, thargoid, guardian and human
  signals, the genera the DSS names (**Brain Trees** has its own entry),
  codex sites such as fumaroles and lava spouts.
* **materials picked up** - every `MaterialCollected`, with the body you were
  at (from touchdown / approach; "in space" otherwise). Raw, manufactured and
  encoded, so "where did I get Sensor Fragments" has an answer.

Non-human and Guardian sites on the surface are found with the SRV wave
scanner and leave **no journal event** - only the pickup does. So a body is
also marked as **Non-human site (from pickup)** when Thargoid material
(`unknown...`, `tg_...`, e.g. Sensor Fragment) is collected there, and as a
**Guardian site** for `guardian_...` / `ancient...` material.

The atlas is filled from your history by one automatic journal replay after
the update (logged as `upgrade finished - atlas: N signal kinds, M materials`).

### Smaller fixes

* **Briefing** in the cockpit overlay stays 30 seconds instead of 12.
* **Phantom systems.** Selecting a catalogue system (HIP, HD ...) in the
  galaxy map created a second, procedurally named "system" with the same
  address - one that cannot be found by that name and showed up as a flight
  target. Known addresses are no longer duplicated, the game's own name is
  used for a targeted system, and existing phantoms are removed once
  (`database repair (destination phantoms)`).
* **not discovered by anyone yet** no longer routes to rings as separate
  stops - they are discovered together with their planet.

## What changed in 4.4

### Surface track and finds

On or near a body the game writes latitude, longitude, altitude and heading
to `Status.json`. 4.4 keeps them as a **track per body** - a point every 25 m,
or every 10 s once you have moved a little, split into ship, SRV and on foot.
No journal holds this, so the track only exists from now on and only while
the plugin runs.

Every place where something happened on a body is kept as a **mark**:
touchdown and lift-off, SRV out and in, leaving the ship on foot, each
biological log / sample / analysis with its species, materials picked up,
codex finds, settlements and screenshots. Touchdown, lift-off, codex,
settlement and screenshot carry their own position and are also read back
from your journals (on the test journals: 341 landings, 221 codex finds, 30
settlements on 96 bodies). Samples and pickups have no position in the
journal; they take the last `Status.json` position - only when it belongs to
the same body and the same moment, so replaying an old journal never stamps
today's position on an old sample.

### Exobiology: distance to the last sample

While you sample a species, the cockpit overlay shows the distance to the
previous samples of that species against the minimum distance of its genus:

```
BIO > Bacterium Cerbrus  2/3
580 m / 500 m  OK - sample here
```

The minimum distances are community values (Bacterium 500 m, Osseus 800 m,
Tussock 200 m ...), not published by Frontier - the measured distance is
shown next to them so a wrong value is easy to spot. Brain Trees can be
sampled since the Nomad arrived; their range is 100 m (community value; in
our own samples the game accepted the next sample at 102 m).

### Surface compass in the overlay

On a body - and already in orbital cruise, where `Status.json` reports the
position too - the overlay lists what you may want to get back to, with the
distance and the direction relative to your heading:

```
NAV  bio 2 done, 1 open
NOMAD PARKED                359 m  ^ ahead
Lividum Brain Tree 1/3       46 m  v behind
Gypseeum Brain Tree         903 m  < 13
```

* **the parked SRV** - where you left it on foot, until you get back in
* **the parked ship** - where it touched down, until it lifts off or is sent away.
  The Nomad gives no such point: the ship flies along at some 2-3 km.
* **the hovering ship** (4.12) - an SRV dropped from a hovering ship (no
  touchdown before) leaves the ship waiting at the drop point, `SHIP (hover)`.
  It flies off once the SRV is 2.1 km away (measured in the Rhino); the line
  turns red from 1.8 km, so you see it coming.
* **the ship flown off** (4.12) - `SHIP AWAY 12 min    flew off - recall it`.
  The journal writes nothing when a hovering ship leaves, so the plugin
  marks the moment you pass 2.01 km itself. A landed ship sent away (or
  leaving on its own) says `dismissed`. The line goes when you dock the SRV
  in the recalled ship, board it, or it lands again; flying the ship
  yourself it never shows.
* **species not finished yet**, with the samples taken (a new Log restarts the
  count, as in the game)
* **earlier finds on this body** - codex entries, settlements, screenshots;
  take a screenshot to keep any spot as a waypoint (not one from orbital
  cruise or the surface scanner - its position is the ship's)
* genera the detailed surface scan named that you have not started yet

Switch it off under "surface compass" in the settings.

*Rhino mining rigs.* Placing a rig writes nothing to the journal; collecting
it - driving over the folded rig - writes one MiningRefined per tonne. Where
those are written is where the rig stood, so the FIS PLANET view shows the
collected rigs numbered per Rhino launch (*Rig 1 · 11 t Deuterium*). Tonnes
more than 8 s or 25 m apart count as another rig. Journals from before this
version are read once more after the update, so earlier rigs appear too.

*Rhino hold.* Out in the Rhino, PLANET and MINING show its hold (72 t) and how
many full rigs (12 t each) still fit. A rig only goes in whole, so with less
than 12 t free the line turns amber: make room before you collect. Which
rigs are out the game does not say - this is room, not a rig count.

### Approach to a known settlement

Target a settlement in the game whose place the plugin already knows (you
approached it once before - `ApproachSettlement` records where it lies) and
up to five lines on top of the surface compass fly you down like an
instrument approach, coarse first, then fine:

```
APPROACH Demolition Unlimited
GLIDE 30 DEG 20.0 km brg 358
ALT ~13.0 km / 11.6 km  ON PATH
GLIDE END ~6.4 km OUT  OK
SINK 700 m/s ASK 681 m/s  GS 1.0 km/s
G/S LO[----|-o--]HI LOC L[----|o---]R
```

The profile follows real approaches. One straight line of 30 degrees runs
from orbital cruise to the settlement: it meets the game's glide at about
25 km altitude, some 43 km out, nose down at the angle the glide likes, and
carries on through the glide to where the glide ends - about 3.5 km up and
6 km out at first, then the median of your own glides (the plugin learns
where the game's glide really ended, "approach | glide end learnt ..." in the
EDMC log).

*In the glide* the angle to the settlement is held at 30 degrees, and the
plugin works out where the glide will end at your sink rate: `GLIDE END ~6.4
km OUT OK`, or `... PAST STEEPER` when it would carry you over the settlement,
or `SHALLOWER` when it ends far short. *After the glide* there is no single
right angle any more: any direct line to the pads between 15 and 55 degrees is
fine (`DIRECT OK`), steeper is `TOO HIGH - CIRCLE`, flatter `LOW - HOLD ALT`.
In the last kilometre: `FINAL - DOWN OVER THE PADS`.

Each line is worked out from where you are: the altitude the profile asks for
at your distance and your own (approximate: the game measures it from the
ground below you, high up from the mean radius, and the settlement's own
height is not known); the next gate (glide gate, glide end, pads) and the dive
from here to it. ON PATH, HIGH, LOW - HOLD ALT (stay level and meet the path
from below, as an airliner meets its glide slope) or TOO HIGH - EXTEND (the
gate would need a dive over 60 degrees, which aborts the glide: fly a wider
arc). The game reports no speed, so ground speed and sink rate come from your
last positions, with the sink rate the dive asks for (ground speed x tan of
the angle, the pilot's rule).

*Speed after the glide.* After the glide the sink line gives way to the
speed over ground and the speed that fits where you are:

```
GS 179 m/s  SLOW TO ~129  SINK 98 m/s
```

The speed that fits is the sink rate you hold times distance over height:
at it the height is gone when the distance is, and you arrive over the pads,
not above them. It is never more than the target in 15 s and 250 m/s. The
sink rate starts at 100 m/s and is then learnt per ship type from your own
approaches ("approach | sink rate learnt ..." in the EDMC log): from where the
glide ends until you are over the station, the last kilometre and a hop to
another pad left out. More than 20 %
too fast is amber: `SLOW TO`. Far too slow is pale: `SPEED UP TO`. The pad
block carries the same line, to the pad once an own docking taught where it
lies.

*Size and gravity of the body.* Distances run along the sphere and the
altitude is the one over the ground, so the arrival needs no correction for
the body's size. The path holds 30 degrees to the local horizon all the way;
on a small moon that asks a little more height far out (25.6 instead of 25.0
km at the glide gate on a 500 km moon). The gravity counts above 1 g, where
the thrusters first carry the ship's weight before they can stop a descent.
Below 1 g twenty own descents (0.06 to 0.64 g) showed no link between gravity
and sink rate, so nothing changes there. The sink rate is learnt per gravity
band (below 1 g, 1 to 2 g, above 2 g). In a band without own approaches the
one learnt below 1 g is divided by the gravity, and the line shows it:
`GS 179 m/s  SLOW TO ~39  2.3G` - an estimate until you have flown there.

*Glide slope and localizer.* Where the glide began, the plugin locks the
course to the settlement, like an instrument landing system's localizer, and
measures how far you drift to its side. The last line shows both as scales:
`G/S` where you are against the path (LO ... HI), `LOC` where you are against
the course (L ... R). With EDMCModernOverlay or the plugin's own overlay
window the scales are drawn instead, as on an airliner's display: the magenta
diamond is the beam - below the middle when you are high, left of it when you
are right of the course; fly towards the diamond. Status.json reports no
pitch, so there is no tunnel to fly through.

A coarse stage comes first, farther out - as soon as the game reports your
position near the body: course and distance, and a pale line where the
profile begins ("PATH FROM 200 km AT ~117 km"). A settlement on the body you
approach for the first time gets one pale line, "not known yet". FIS PLANET
shows the same as an APPROACH card with the two scales and the approach from
the side (the corridor, the glide gate, the glide end, where your glide will
end, the ship), and the corridor from above on the map: the locked course as
a wedge narrowing to the settlement. The cockpit displays get the same as the
page APPROACH, which the situation pages show by themselves during an
approach. Read and display only: it flies nothing. Switched with the surface
compass.

*When it shows.* Once you are down at the target (within 10 km of it), the
approach is done. Flying out of those 10 km ends it too, whatever the height -
after the start, or an approach given up. For the same target it comes back
only after you were 30 km away or 30 km up once; another target, or the target
chosen anew, brings it at once. At 7.5 km - the game takes a docking request
from there - a short call for 15 s: `IN RANGE - REQUEST DOCKING`. From the
docking grant (a pad assigned, with or without the docking computer) the pad
block takes its place until you are down:

```
PAD 5 - Demolition Unlimited
ALT ~420 m  SINK 5 m/s
PAD 340 m brg 040 30 >
```

*Pads learnt.* Every docking at a station on the ground (crater outposts and
ports, settlements) leaves a pad mark where the ship stands: the pad number
from the grant, the place from Status.json - or, in a journal replay, from the
stored track. FIS PLANET draws each learnt pad over the flight paths as a box
with its number and "Pad 5" beside it, clear of the vehicle labels (the mean of
its dockings), and the pad block shows the way to it. A pad not learnt yet gets the
way to the settlement's point and "pad position not known yet". On the ground
the approach is the one source: the overlay's pad line stays away, the panel
says "Pad 3 · no fixed layout - the approach leads", and the cockpit display
does not switch to LANDING PAD by itself (opened by hand, it says the same).

### The Nomad

The flying SRV is launched with `LaunchVessel` and lands with its own
`Touchdown` / `Liftoff`. 4.4 records its launch, tells its landings apart from
the ship's and marks where it is parked. Marks recorded before are repaired
once: leaving the SRV becomes "SRV parked", and landings get their vehicle
from the track.

### SHBOX FIS - flight information system

A companion in your browser, shipped in the `FIS` folder: eight views (briefing,
planet, system, galaxy, planet info, atlas, ship, carrier), English and German,
for a desktop, a 10" tablet or a phone, each view also in a window of its own.
It reads the plugin database and the game's files only. Start it with
`FIS\start_fis.bat` (Python 3.11+); the first start asks a few questions and
remembers them. In EDMC's settings (section SHBOX FIS) you can start it, open it
in the browser, or tick **start the FIS together with EDMC**. Everything else:
[FIS/README.md](FIS/README.md).

### Atlas: tabs and finds on the ground

The atlas window now has one **tab** per kind - **rings**, **signals**,
**materials** and the new **finds**: codex entries, analysed species,
settlements and screenshots, each with the body and the latitude / longitude
where it was, nearest system first. The same thing logged several times on
one body (the codex writes an entry per sighting) is one row with a count.
A screenshot is the simplest way to keep any spot as a waypoint; one taken
from space is none.

Rings in a system known under two names (a catalogue name and a procedural
one) no longer show up twice.

A **distance** picker (25 ly ... 2000 ly, or any distance) keeps the list to
what is around you - far from the bubble, finds thousands of light years back
would otherwise fill it.

### Route: no detours to other stars

Stars other than the one you arrive at are no longer route stops, whatever
the filter: the FSS from the arrival point already discovers them, flying out
to them only made the route longer. On the test systems with "every body"
this saves one stop and 4-5 minutes each; more where a companion star sits
far out.

### Fix: binary moons drawn thousands of LS from their planet

Two moons that circle each other orbit a common barycentre, which orbits the
planet. The journal reports that barycentre (`ScanBaryCentre`) with its orbit
but without saying what it orbits, so the plugin placed it around the
system's origin - in the route map the pair ended up far out in the system.
The parent is now taken from the moons' own `Parents` chain. On the test data
164 barycentres were affected; a pair like "3 d / 3 e" moves from 2141 LS to
4.7 LS from its planet. Existing data is repaired by one automatic journal
replay after the update.

## What changed in 4.5

### Mining in the overlay

While you mine in a ship with mining tools - from the first prospector
limpet (collectors serve other work too); refining alone (ground mining in
the Rhino SRV) starts nothing; gone when you dock, jump, or ten minutes after the last mining
event - the overlay shows five lines:

```
ROCK  Tritium 18.3 % | low | GOOD
HOLD  122 limpets | 59 t ore | 141 t free
RATE  336 t/h | 0.40 limpets/t
SESSION  59 t Tritium | 36 min | full ~25 min
LIMPETS  +28 spare at full - ~4.5 collectors/rock (now 3.0)
```

In a ring the SESSION line becomes `HOTSPOT  Tritium Hotspot targeted | 59 t
in 36 min | full ~25 min`, or an amber `HOTSPOT  not targeted (nav panel)`
when the hotspot is not your target: then the game's own HUD compass points to the hotspot's centre, which
keeps you oriented in the field. The game reports no position inside a ring
(no latitude, longitude or heading in `Status.json`, no coordinates for a
hotspot), so the plugin cannot draw a map or a compass of its own there.
While the mining block is up, the route targets block steps aside; it returns
ten minutes after the last mining event.

* **ROCK** - the last prospector report: the share of the material you mine
  (the hotspot you target, else what you refine most), its content, and a
  verdict against the best rock of this session (GOOD / FAIR / MOVE ON);
  a motherlode is named
* **HOLD** - limpets and ore on board, free space
* **RATE** - tonnes refined in the last ten minutes, per hour, and the
  limpets this session uses per tonne (the game writes nothing about the
  refinery's bins, only each finished tonne)
* **SESSION / HOTSPOT** - refined so far, how long, and when the hold is
  full at this pace (4.12)
* **LIMPETS** - steers to a hold that ends full of ore with no limpet left
  and nothing thrown out: the limpets over or short of that end, at the
  rate this session uses them per tonne kept (every limpet launched leaves
  the hold, so its tonne is free for ore again; the collectors out now
  still bring ore and count in) - rich or poor rocks change the rate a
  lot. The rate comes from the prospector's share from the first rock on:
  your own journals say how many tonnes a rock of that share gives and how
  many prospectors and collectors you use per rock, learnt per ship and
  mining tool (a Type-11 with the volley repeater apart from a Type-10 with
  lasers); without that, from the third finished rock on. Nothing needs
  dumping, and you mine on until the hold is full: the line names the
  collectors per rock you mine that use the limpets up as the hold fills -
  `+28 spare at full - ~4.5 collectors/rock (now 3.0)`, `12 short - good
  rocks only - ~2.4 collectors/rock (now 3.0)`, `on target - full with none
  left`; when even the most collectors you ever send to a rock would leave
  limpets, `+86 spare - over your 10 collectors/rock; rocks this rich: ~34
  fewer`; and with the hold full and limpets aboard `launch as collectors,
  refinery fills` - the refinery's last tonnes take the room a launched
  limpet frees (5.6)

Switch it off under "mining" in the settings.

### Your carrier from Frontier's data

With EDMC logged in to Frontier, the plugin keeps the Companion API's answer
for your fleet carrier in `capi_fleetcarrier.json` (see [Data integrity](#8-data-integrity)). SHBOX FIS
reads the goods in the hold from it - above all the tritium, so the carrier's
range counts the hold too - and the upkeep per week as Frontier bills it.

### SHBOX FIS

Galaxy in 2D and 3D with a replay of your flight path and your carrier,
MINING and STATISTICS views, the carrier in the system map with its ring
hotspots and a system report, jumponium readiness, a hazard log, life
support on foot, a big surface compass, known points on approach, the
search-and-rescue role for the air wing and a settings page. Details:
[FIS/README.md](FIS/README.md).

### 4.5.1 - fixes

* **SHBOX FIS stayed silent after a lost connection.** The game had written
  its journal anew under the same name; the FIS read on past the new end. It
  now reads such a file from its start, a watchdog restarts a stopped reader,
  and a page whose connection went silent reconnects by itself.
* **Mining block only when you mine with a mining ship.** It starts with the
  first prospector limpet in a ship with mining tools; collector limpets (they
  serve other work too), refining in the Rhino SRV and the refinery's last
  tonnes after docking start nothing. A jump ends it, like docking.
* FIS CARRIER: hovering a role column explains how its dots are earned; a
  commander without a carrier of their own sees the ships without a hint that
  assumes one.

## What changed in 4.6

### Local first - fair use of EDSM and Spansh

Both are community services under heavy load. 4.6 asks them as little as
the survey allows (details in "External sources", *Fair use*):

* **In shells, when needed.** The sphere is fetched in 25 ly shells, nearest
  first, and the next shell only when the plan reaches it - after a jump
  close to the edge of what is known, or when nothing is left to do inside.
  A restart of EDMC asks nothing.
* **Remembered, spread out.** Each shell a source delivered stays valid for
  a random 5 to 14 days, so many installations do not ask at the same time.
  *reload online data* asks again on purpose.
* **EDDiscovery first.** Its system database is a copy of Spansh's dump;
  when it was updated within two days, the systems are read from the local
  file shell by shell, and Spansh is asked once per shell only for which of
  them have no body yet. A locked file (EDDiscovery running) is
  read again later. Catalogue names (`HIP 12345`) are now read from it too.
* **One polite gateway** for every request, the update check included:
  pacing per service, the services' own rate-limit headers, back-off and a
  rest for the session after repeated errors, an honest User-Agent, at most
  50 requests per service and UTC day, at most 20 Spansh pages per shell.
  The statistics show *external today: EDSM n of 50 · Spansh n of 50*.
* **offline** in the settings sends nothing at all.
* **Backups.** The database is copied before a schema change or a repair.
* **copy bundle** copies one galaxy-map prefix for several of the next probe
  boxels of one sector, letter group and mass code.
* The FIS brings its own Three.js - the 3D views work without the internet.

### SHBOX FIS

* **Rhino** - the PLANET view numbers the mining rigs where you collected
  them (*Rig 2 · 11 t Deuterium*), shows the Rhino's hold and how many full
  rigs still fit, and the ship hovering at the drop point (the Rhino leaves
  a ship that hovers; no touchdown). Ground mining is a MINING session of
  its own, and the carrier's air wing counts Rhino and exobiology hangars.
* **Biology** - ATLAS BIOLOGY lists the open and the finished bio signals;
  the SYSTEM view folds finished species; the surface map highlights the
  species you are working on.
* **SHIP** - unsold data at risk (exobiology valued, exploration counted)
  and the selected target (destination, FSD target, locked ship).
* **On foot** - suit, mods, weapons and backpack in PLANET.
* **PLANET INFO** - science report under the datasheet, ring hotspots under
  each ring, no more reload on every scan.
* **CARRIER** - the air wing sorts by any column and filters the ship list.
* **Settings page** - a QR code of the home-network address for the tablet,
  display links and an OBS mode, a new access token at a click, and a brake
  for home-network devices (rate and wrong tokens).
* Screenshots from demo data in [FIS/README.md](FIS/README.md).

### Fixes

* The NEXT TARGETS block in the overlay vanished after 15 minutes without a
  route change (a long supercruise leg, on foot, in the SRV); it is now sent
  again in time.
* The route pace said "0.0x, 0 min left" after an EDMC restart halfway
  through a system; only stops ticked since the restart are compared now.

After the update the plugin replays your journals once (Rhino rigs from
earlier outings). Close the FIS window once so it starts with the new files.

## What changed in 4.7

### Licence: Mozilla Public License 2.0

From 4.7 on SHBOXSEARCH and SHBOX FIS are under the **Mozilla Public
License 2.0** (file `LICENSE`). Use, change and share it freely; whoever
passes on a changed file of this project keeps that file open under the same
licence - files of your own next to it stay yours. Every source file carries
the MPL header with an SPDX identifier; the "Incompatible With Secondary
Licenses" notice is not used, so the code stays GPL-compatible for EDMC.
4.6 and earlier were released under MIT and stay MIT. Three.js and the QR
code generator keep their MIT licence.

### Honest information levels

The briefing (overlay and FIS) used to say *in no database - first discovery
likely* for every system the plugin had no source for - also far outside the
survey, where nobody was ever asked. Now it tells apart:

* **known** - EDDiscovery, Spansh or EDSM report it;
* **inhabited** - population, factions or a station seen in your journal:
  every database knows it, no request needed;
* **in no database** - only where a source really delivered that region
  (a fetched shell, still valid) and none of them has it, with *checked:
  EDSM, Spansh*;
* **not checked** - outside our data frame: nobody was asked.

The same rule decides "only known to us" in ATLAS SYSTEMS, GALAXY and the
sphere tile. No new online request.

### Carriers

* **Known carriers** (CARRIER) - also without a carrier of your own: every
  carrier you docked at, started a mission or community goal from, rode
  along with or saw in the FSS, with its last known system and how old that
  is, what you started there and its market when you last opened it.
* **Favourites** - mark carriers with ☆ and a note (also from the tablet);
  they come first, get a ★ in SYSTEM and on the GALAXY map (2D and 3D).
  *online* at a favourite asks Spansh once - on your click, at most every
  six hours, through the plugin's gateway and daily cap, never while
  *offline* is on.
* **BRIEFING: carriers at the target** - your own carrier and your
  favourites whose newest known position is the jump target (without a
  target: the current system), with source and age.
* **Docking access** - SYSTEM's points of interest (one line per carrier,
  with name and callsign) show whether you may dock
  at a carrier (from its market, your own docking requests or the Spansh
  answer): *dockable*, *friends/squadron only*; carriers that refuse you are
  left out.
* **KNOWN CARRIERS tab** - with a carrier of your own the known carriers get
  a tab of their own in CARRIER: docking access, the services found when you
  docked, the last market to unfold with its date, the system to copy, and
  *open system* where the database knows its bodies.
* **Docked at someone else's carrier** - CARRIER shows what its market buys
  (what you carry first, tritium next) and sells.
* Fixes: docking at, or riding along on, someone else's carrier no longer
  moves "your" carrier (plugin and FIS); loading the game on a carrier's pad
  counts as docked.

### Learning from your own data

Counting, averages and ranges from your own journals and the plugin
database - no AI, nothing sent anywhere. What rings and planets yield is
shared knowledge of every commander on this PC; the exploration stays per
commander.

* **PLANET INFO** under each ring: what your prospected rocks held there
  (with a 95 % range), what rocks of rings of the same class held at such a
  hotspot (a thin group leans on the broader one), your tonnes per hour in
  that ring, and what to expect at its hotspots. GROUND MINING: what your
  Rhino rigs yielded here and on bodies of the same class, tonnes per rig
  and rigs per hour.
* **MINING: best hotspots for you** - the nearby hotspots ranked by your own
  tonnes per hour there (that ring, else rings of its class, else any ring).
* **STATISTICS: learning status** - how many rocks, runs, rigs and analysed
  bodies each part rests on, and where it is still thin.

### SHBOX FIS

* **Themes** - standard, Federation console, Belt industrial, Station era and
  Next with an accent colour of your own, per browser (footer).
* **Combat mode** - hardpoints out: *READY · ANALYSIS* in the analysis HUD,
  *COMBAT MODE* in the combat HUD, with shields, hull and interdictions.
* **Cockpit configuration** (settings): views for extra screens, opened and
  closed with one click; the FIS can be installed as an app on the game PC.
* **ATLAS SYSTEMS** - the survey sphere by state (not visited, visited,
  surveyed, known to no online source, checked and not existing), export as
  CSV or JSON.
* **SYSTEM** - points of interest from your own journals (stations,
  settlements, fleet carriers, nav beacons); *nav beacon scanned - all bodies
  known*; *back to the current system* from a pinned one.
* **PLANET INFO** opens on the body of your last fix and follows it.
* **GALAXY** - *copy name* for the game's galaxy map.
* **SHIP: unsold data** counts the bodies you scanned or mapped since you
  last sold that system - honking a system you sold before is no new data.
* **Tablets** - pages and modules are kept by the browser and only checked
  for changes, so a reload no longer fetches Three.js again; the 3D views
  load at the first try.

### Plugin

* **Route** - the arrival star as first stop is optional ("start the route
  at the arrival star"); the pace is taken leg by leg as a median, so a
  repair stop or side work no longer decides it.
* **System map** in the route window pulls apart bodies that land on one
  spot.
* **Fuel** - the burn curve is learnt per ship and commander (another
  ship's jumps made a long-range explorer look short of fuel); no "fuel low"
  in the briefing when the jump target is a scoopable star.
* The panel names the **open bio signals**; partly done bodies count.
* A **commander switch** drops the previous commander's system and route.
* **Nav beacons** - the body data a beacon hands over is stored, but it is
  not your scan (no discovery, no exploration data): mapping and bio are
  still planned.
* No shell is fetched while the commander is far outside the sphere.
* Code scanning findings fixed (static files, sanitising), the self-test
  workflow reads the repository only.

After the update close the FIS window once so it starts with the new files.

## What changed in 4.8

### Several commanders on one PC

Two commanders sharing one PC used to share one "visited / scanned / mapped"
record, so the second commander's route skipped bodies the first had mapped.
Now each commander (by their Frontier ID) keeps their **own exploration** -
visited, FSS complete, bodies scanned and mapped, first discoveries as their
own scan saw them, species analysed - while the **knowledge stays shared**:
body classes, orbits, signals, rings, hotspots, finds and the bio model.

* **Main commander** - a setting in the plugin and in the FIS settings;
  *automatic* picks the commander with a fleet carrier of their own, else the
  one with the most sessions. The survey sphere, its work queue, the
  statistics and GALAXY count for that commander.
* The **in-system route**, the panel line and the briefing show what the
  commander playing still has to do; *also explored by ...* where another
  commander of this PC has been.
* The database gets schema 5. On the first start the plugin makes a backup
  next to the database and replays the journals once in the background
  (about 15-20 s) to sort the history by commander.

### First route from the carrier

Riding along on a fleet carrier you start at the carrier, not at the main
star. Arriving by carrier jump - or loading the game docked at a carrier -
in a system you have not explored yet, the route of this visit starts at
the carrier's body (its position on its orbit, the arrival star left out).
Every other arrival starts at the main star as before. Plugin and FIS.

### Scoop at the latest

On a plotted route of two or more jumps the briefing (overlay and FIS
NAVPOINTS) says at which star you must scoop **at the latest** - from your
tank, your own fuel curve for this ship and the scoopable stars (KGBFOAM) on
the route, with one jump in hand. Stretches without a scoopable star that
need more than a full tank are named; *fuel runs low / out by jump n* when
no star on the way is left.

### Data lost with the ship

When the ship is destroyed, every scan, map and analysed species you had not
sold yet is gone. The plugin now undoes them for that commander - the route
plans those bodies again, the bio counts as open - and marks them lost
until you redo them. FIS SYSTEM says *data lost in the crash: n bodies to
redo*; SHIP lists the systems (with a copy button for the galaxy map); with
more than ten they move to a **LOST DATA** tab, where you can hide systems,
single items or everything farther than 100 / 250 / 500 / 1000 ly from the
list (asked twice; the tasks stay planned).

### SHBOX FIS

* **VEHICLE tab** - the SRV (Scarab, Rhino) or Nomad out now, or the last
  trip: the edition it was bought in, state (driving, flying, landed, you on
  foot), its own tank and what it used, cargo and refined tonnes per
  material, position and heading with an arrow and the distance to where you
  left the ship, the switches (lights, drive assist, turret ...), bio scans
  and landings. Hull, ammunition and modules of a vehicle are in no game
  file. Fix: in the SRV the ship's tank no longer shows 0 t.
* **Themes** change shapes, not only colours: *Federation console* rounded
  panels and pill bars, *Belt industrial* notched plates with rivets and
  hazard stripes, *Station era* phosphor glow, a fine grid and tube-dark
  edges. Same layout and sizes.
* **Unsold data** - a risk level: low below 50 M Cr, moderate from 50 M,
  high from 100 M; systems you discovered first and species on bodies of
  your first footfall are named apart and make it at least moderate. The
  first-discovery bonus (x5) is counted only on a body of your first
  footfall - checked against real sales; "first logged" alone pays the base
  value.

## What changed in 4.9

### This README in a new order

Operation first - what you need, install, update, files, first start,
preferences, known limits -, then the third-party parts, then how it works
with the maths, the version history oldest first and the part for
maintainers. Nothing was dropped; the chapters of "How it works" are
numbered anew. The FIS README follows the same order.

### Overlay: course and losses

* Every point in NAV / KNOWN POINTS names its **absolute course** next to
  the turn - *brg 255 < 30* - to compare with the game's own compass.
* A species **lost in a crash** no longer counts as done: the head says
  *n lost - redo*, and a line points to where it was sampled until it is
  analysed again.
* The head line keeps to the block's width; the genera the DSS named and
  nobody found yet are listed as *to find:*.

### Synthesis and tank in the VEHICLE tab

* **SYNTHESIS** - refuel, ammunition and repair by tier, learnt only from
  your own synthesis: what each needs and what is on board, how often it can
  still be made and what limits it; a tier not made yet is named as such.
  Anything else made while a vehicle is out (the Rhino's rig) is learnt the
  same way under its own name. Nothing is copied from a wiki.
* **Tank size** - no game file names it. Right after a refuel synthesis the
  tank is full, so that reading is kept as the size of the vehicle type
  (`FIS/vehicle_tanks.json`) and the tank shows its fill against it.

### Places in the SYSTEM map

Stations you docked at stand beside their body in the map. The game names
no parent body for a station, so it is matched on its distance from the
arrival star against the scanned bodies; without a match it stays in the
list. Your own carrier is always drawn where the game says it parks; your
favourite carriers stay in the map as long as their newest known position -
your journal or the Spansh lookup - is this system (beside their body, else
beside the main star); other carriers for a day after docking.

### Finding unknown systems

* **Route check** - a plotted route of two jumps or more through space no
  source was asked about is checked once: EDDiscovery's file first, then
  the rest with ONE EDSM request by name. The briefing then says *known* or
  *in no database (checked: EDSM)* there instead of *not checked*; the same
  route plotted again asks nothing (see *Fair use*).
* **Prospecting learnt from your probes** - the statistics window shows how
  often boxels of each score band really held a system. From five such
  finds on, the probe order follows what actually paid.
* **Corridor in GALAXY** - the plugin's plot suggestion (where a route
  crosses the most boxels never probed) as a layer of its own, 2D and 3D.
  Plotting stays yours.

After the update close the FIS window once so it starts with the new files,
and keep `FIS/vehicle_tanks.json` like `favourites.json`.

### 4.9.1 - fixes

* **Live DSS timing never measured anything.** A second branch for
  `ApproachBody` in the journal handling came after one that already took
  the event, so the arrival at a body was never stored and the work model
  learnt mapping times only from the journal replay at start. Live and
  replay now share one meter, so a session measures the same way the
  replay does (arrival at a supercruise exit included).
* **Own carrier stayed in the old system after a jump aboard.** The panel
  showed the new system only after the next carrier location; the database
  was right. It now follows the jump at once.
* **A damaged position no longer breaks the next survey start.** A
  `StarPos` that is not three numbers is ignored instead of being stored
  as the position. The game always writes three numbers; this guards
  against damaged lines and other tools.
* **Update check:** a pre-release tag such as `5.0.0-beta1` no longer
  looks newer than `5.0.0`.
* FIS: a request that is too large is read before it is refused, so the
  answer arrives instead of a reset connection.
* Inside: the journal file reading moved from `load.py` to the new
  `journalscan.py`, and the plugin's journal handling has tests of its
  own. **Copy `journalscan.py` together with `load.py`** when you update
  by hand - without it the plugin does not start. Nothing new is stored;
  no replay is needed.

## What changed in 4.10

4.10 is about one thing: fewer galaxy map searches for every system no
database knows. Measured in the developer's sphere (r = 50 ly): the probe
queue went from 1 902 to 856 candidates, and the "certain" gaps from 959 to
5 - the other 954 were systems EDDiscovery knew all along.

### Sector names computed, named sectors planned under their names

* The name of a sector comes from its place in the grid, computed with
  EDTS's algorithm (Andy Martin, BSD 3-Clause, in `edts_pgnames/`). Boxels
  in a sector where no system is known yet are planned too. Checked against
  EDDiscovery: 399 013 procedural systems all correct.
* About 470 hand-authored sectors (*NGC 2232*, *Col 70*, *Col 285* ...) lie
  over the grid. Inside them the planner probes under the sector's own
  name; before, a test sphere in NGC 2232 Sector gave 540 probes the galaxy
  map can never find and not one gap. A boxel cut by a sphere's surface
  carries both labels; its numbers are counted across them, and the probe
  window says `edge  also named: ...`. See
  [Named sectors over the grid](#named-sectors-over-the-grid).

### Codex region

Ben Peddell's region map (MIT, in `regionmap/`) names the codex region of a
position: a `REGION` line in the cockpit briefing, a REGION row in FIS
BRIEFING (with *new region - you leave ...* when the jump leaves yours) and
the region in the GALAXY focus. Local, no network; 41 of 41 codex entries
from the developer's journals match.

### The galaxy map list

* **Catalogue stars hold a number.** `Synuefe RH-U c19-` lists 1 to 21 and
  no `-0`: slot 0 is HIP 33254. The plugin counts a boxel's numbers by id64
  as well as by name, so a missing number below the highest one is neither
  a gap nor the end. See
  [Catalogue stars hold a number too](#catalogue-stars-hold-a-number-too-since-410).
* **list ends at [n]** replaces **boxel done**: type the highest number the
  list shows (the field starts with the highest one known) and press
  **list end** or Enter. Probes above it go; numbers above what was known
  become certain gaps; a smaller number than a known one is refused.
* **not there** below the highest known number only rules out that name.
  Before, it closed the boxel there and dropped every candidate.
* A name known meanwhile - a target picked in the list, a plotted route -
  leaves the probe queue wherever it stands.

### Candidates looked up in EDDiscovery by id64

A boxel reaches beyond the sphere, and EDDiscovery was read only to its
radius. Every plan now looks its candidates up in EDDiscovery's file by
id64 - local, read only, by primary key, no network - and walks each boxel
upwards until EDDiscovery has no number. A row counts only where its
position lies in the boxel its number names. See
[Candidates looked up in EDDiscovery by id64](#candidates-looked-up-in-eddiscovery-by-id64-since-410).

### Updating to 4.10

* Copy the two **new folders** `edts_pgnames` and `regionmap` with the
  `.py` files - without `edts_pgnames` sector names fall back to what the
  plugin has seen.
* The first start makes a backup of the database and runs one repair: a
  boxel closed at or below a system that exists in it is opened again (in
  the developer's database: none). A running sphere then reads
  EDDiscovery's file once more (the rows read before carry no id64).
* No new column, no journal replay. Close the FIS window once so it starts
  with the new files.

### 4.10.1 - fixes

Checked against the listing rules of the EDMC plugin browser; nothing new
to learn, everything works as before - only steadier and tidier.

* **Window updates from background work follow EDMC's rule.** The plugin
  reads journals, EDDiscovery and the online sources in background threads.
  They used to schedule their panel updates on the window themselves; EDMC
  allows a background thread exactly one call, a virtual event, and none
  while EDMC closes. Now they queue the update and send that one event, and
  the main thread draws. During EDMC's shutdown nothing is drawn any more.
* **FIS: BRIEFING only for a jump target.** With *Auto view* on, the FIS
  switched to BRIEFING whenever a target changed - also when you picked a
  body or a station inside the system, or locked a ship. In system flight
  that got in the way. Now only a new jump target (a system picked, a route
  plotted) brings BRIEFING to the front; arriving still shows SYSTEM, and
  landing still shows PLANET.
* **FIS: this PC only means this PC.** Without the home-network option the
  FIS now answers only requests addressed to `127.0.0.1`, `localhost` or
  `[::1]`. A web page of another site can no longer read it by pointing its
  own name at your PC (DNS rebinding). With the home network the access
  token works as before.
* **FIS: only the plugin's own settings.** The FIS reads EDMC's settings
  file for the plugin's route filters and offline switch; it now keeps only
  the `shboxsearch_*` entries, not EDMC's or other plugins' (API keys among
  them).
* **EDMC's User-Agent.** Requests to EDSM, Spansh and GitHub name EDMC
  first, as EDMC asks of plugins, then SHBOXSEARCH with version and address.
  Limits, pauses and the offline switch are unchanged.
* **Log:** the gateway's pauses, retries and failed requests now reach the
  EDMC log (they went to a logger EDMC does not write). A failed commander
  switch in the journal handling is logged instead of skipping the event.
* **Tidier download:** the 4.0 helper scripts `diagnostics.py` and
  `migrate.py` are gone (the plugin imports the old files itself), and so
  are `.gitignore`/`.gitattributes`. The code passes flake8 with EDMC's own
  line length; the README says up front why the MPL fits EDMC's GPL.

**Updating to 4.10.1:** copy `load.py`, `netgate.py`, `sysdb.py`,
`sources.py`, `sysroute.py`, `procgen.py`, `boxelplan.py`, `biopredict.py`,
`miningstat.py`, `surfacenav.py` and the `FIS` folder (keep your
`FIS/fis.ini`, `favourites.json`, `lost_hidden.json`, `vehicle_tanks.json`).
You may delete `diagnostics.py` and `migrate.py`. No database change, no
replay. Close the FIS window once so it starts with the new files.

## What changed in 4.11

The plugin inside was taken apart and put together again, cleanly - for
the EDMC plugin browser and for everything that comes next. On the outside
everything works as before; one new setting in the FIS.

* **Your own limits for unsold data (FIS).** SHIP calls losing unsold data
  a moderate risk from 50 M Cr, a high one from 100 M, and advises selling
  from 50 M Cr or 100 systems. Those were the developer's taste for risk;
  now the settings page (game PC) has **UNSOLD DATA** with the four values
  and a *Defaults* button. Stored in `FIS/fis.ini`.
* **`load.py` split up.** It had grown to almost 5 000 lines; now it is the
  thin layer EDMC talks to (170 lines), and the code lives in modules of
  its own - journal hooks, planning, survey, cockpit, panel, the windows,
  the settings page. The code was moved by a tool and checked against the
  old one statement by statement; every function that was split up gave
  the same results, calls and log lines as before in several thousand
  simulated cases.
* **No module name can clash with another plugin's.** The plugin folder is
  a package now and its modules import each other within it; it no longer
  puts its folder on Python's search path.
* **Every function of the plugin keeps EDMC's complexity limit** (15). The
  biggest, the journal handling, went from 69 to 7: one small handler per
  event. Older functions of the helpers and the FIS may not grow; a test in
  CI sees to that.
* **Closing EDMC** waits up to 2 seconds for work still running before the
  database closes.
* **Settings** are read only through EDMC's current interface (5.0 and
  newer).
* **FIS:**
  * the start scripts find Python by itself (py launcher, your python.org
    install, the PATH) and the FIS says plainly when it needs 3.11;
  * an unexpected error tells the browser no details (paths, names) - they
    stay in the FIS window;
  * a damaged position in a journal line is skipped instead of breaking
    GALAXY.

**Updating to 4.11.0:** the plugin has many new files. Close EDMC, then
copy **all `.py` files and `__init__.py`** and the `FIS` folder (keep
`shboxsearch.sqlite`, `FIS/fis.ini`, `FIS/favourites.json`,
`FIS/lost_hidden.json`, `FIS/vehicle_tanks.json`). Simplest: unpack the ZIP
over the old folder - it carries none of your files. No database change, no
replay. Close the FIS window once so it starts with the new files.

## What changed in 4.12
* **The overlay's situation column.** In the corner across from the other
  blocks, a few lines the game's own HUD does not give - each only while it
  matters, warnings first: a neutron star, white dwarf or black hole ahead;
  your unsold data at stake (value, first discoveries, species) while in
  danger, interdicted, overheating, under attack or with a low hull; on
  approach a landing card - gravity, temperature, atmosphere, the open
  genera by the best price you were paid, other finds; after the honk the
  system's value and what mapping adds; a ring's hotspots with your last
  price; the boxel on arrival; fuel along a plotted route; your carrier's
  jump countdown with distance and tritium; and after a sale or on docking
  *SOLD 4.0 M Cr - well done* with the session's tally. Warnings, places
  and the tally can each be switched off in the settings.
* **Settings on tabs.** The plugin's settings page had grown taller than a
  1080p screen; it now has tabs - Survey, Data, Overlay, Windows, FIS,
  Maintenance - and fits easily.
* **Fix: no compass on foot aboard your carrier.** Parked beside a planet,
  the carrier makes the game report the planet's position; walking in the
  hangar brought up the surface compass and left an "on foot" mark on the
  planet. Not any more.
* **Ground mining in the Rhino.** The overlay's mining block and the FIS
  show the rig being collected, what still fits in the Rhino (72 t) and -
  just as important - what the ship can still take once the Rhino's load
  is aboard, and which of the two is the limit.
* **The hovering ship, and when it has flown off.** A ship that dropped
  the Rhino in a hover waits there until the SRV is 2.1 km away, then
  leaves - the journal writes nothing for either. The compass shows
  *SHIP (hover)* with the distance, red from 1.8 km, and from 2.01 km
  *SHIP AWAY 12 min - flew off, recall it* (and *dismissed* for a landed
  ship sent away) until you are aboard again; FIS PLANET the same.
* **A finished system can get no route.** Windows: with "show the full tour
  anyway" off, a system with nothing left gets no route; the panel says
  *all done here*.
* **Mining overlay.** HOLD reads limpets | ore | free, RATE shows your
  limpets per tonne, the session (or hotspot) line says when the hold is
  full, and with the hold filling up it names the limpets you will not
  need - eject them for more ore.

* **The cockpit overlay in a window of its own (beta).** Until now the
  overlay needed the plugin EDMCModernOverlay. *Preferences -> Cockpit
  overlay -> Draw with* now offers **own window (beta)** (Windows only):
  the same blocks - briefing, next targets, surface compass, bio distance,
  mining - in a transparent window of the plugin's own. It stays on top,
  lets every click through to the game, never takes the focus and hides
  while the game is not the window in front. The game has to run in a
  borderless window (an exclusive full screen covers every window,
  ModernOverlay's too). EDMCModernOverlay stays the default.
* **Probe names EDSM knows become flight targets.** A probe candidate
  neither the plugin nor EDDiscovery knows is asked at EDSM by its exact
  name - in bundles of up to 40, at most 10 requests a day out of the 50,
  each name at most every 14 days, all through the daily cap and the
  offline switch. A name EDSM knows without coordinates becomes a flight
  target at the centre of its boxel; "EDSM does not know it" never marks a
  system as absent.
* **FIS: carriers near you.** CARRIER -> KNOWN CARRIERS has *find carriers
  near me*: one Spansh search on your click for the 15 nearest fleet
  carriers within 100 ly, with services, docking access and when they were
  last reported. ☆ makes one a favourite. Answers are kept 24 hours per
  50-ly cell; offline mode or no known position sends nothing.
* **FIS: your key bindings in SHIP (off by default).** On the settings page
  *Show my key bindings in SHIP* adds a CONTROLS frame - the keys for
  ship, SRV and on foot, read from the game's active binding preset, plus
  the fire group from Status.json. Only while it is switched on does the
  FIS read the game's `Options\Bindings` folder, and only reads it. What a
  fire group holds is not in any file the game writes, so it is not shown.
* **Fix: on the ground the compass stays.** In the SRV the compass to the
  ship and the SRV ran out after 4 s when you stood still (Status.json
  writes nothing then) and came back only when a side panel was opened. It
  is now redrawn every 2 s while you are near the body; the route block
  steps aside on the ground (landed, SRV, on foot) and returns on lift-off.
* **FIS: the surface map follows you.** PLANET keeps you in the middle
  while you drive (Follow; off: the ground stays still). Me, Ship and SRV
  centre on you, the ship and the parked SRV.
* **Fix: surface compass, mining block and bio distance are back.** Since
  4.11 the plugin is a package; six imports inside functions still asked
  for plugin modules by their plain names and found nothing in EDMC. The
  overlay's surface compass, its mining block, the bio sample distance and
  the "analysed" line stayed away, and the *Self test* button in the
  settings failed - quietly, the error went to the debug log only. A test
  now reads every module and fails on such an import.
* **Fix: Brain Trees - one signal, several species.** The game reports one
  biological signal for Brain Trees, but a body can hold up to three Brain
  Tree species, each one sampled and paid on its own. A body with one
  species analysed read "done" while the others were still there. Now
  every species the codex saw on the body and nobody has analysed counts
  as open - in the panel, ATLAS, SYSTEM and PLANET INFO. Brain Trees can be
  sampled, so the FIS no longer lists them as codex only.
* **Fix: belt clusters no longer fill up the FSS count.** The game counts
  stars and planets only; belt clusters come as scans too and were counted
  as bodies. A system with a planet still missing could read "FSS 11/10",
  drop out of the unfinished systems, and a scan target in the flight plan
  was ticked off too early. The FIS counted right already.

* **File check at every start.** The release carries a list of its files
  with their checksums. EDMC and the FIS check them at every start; a
  missing or damaged file is named (EDMC window and log, FIS window and a
  banner on every page, English and German) with the remedy: copy the
  plugin folder from the release ZIP again. When a file the plugin needs to
  start is gone, it still loads with one red line instead of a traceback.
* **Tidier inside, for the EDMC plugin browser.** Every function of the
  plugin and the FIS now keeps EDMC's complexity limit (15) - the 35 older
  ones above it were split up, each checked against the old code on real
  journals (the same database rows, routes, plans and FIS answers before
  and after). Every module and public function says what it does. The
  helper modules' self tests moved out of the download into `tests/`
  (netgate, sysdb, surfacenav ... are up to 300 lines shorter); procgen
  keeps its own, because the *Self test* button runs it.

**Updating to 4.12.0:** new files `overlaywin.py`, `biosig.py`,
`groundmine.py`, `integrity.py`, `bodyvalue.py`, `situation.py`,
`cockpitinfo.py`, `SHBOXSEARCH.manifest`, `FIS/fis/bindings.py`,
`FIS/fis/files.py` and `FIS/web/js/views/rhino.js`. Close EDMC, then copy all `.py` files and
`__init__.py` and the `FIS` folder (keep `shboxsearch.sqlite`,
`FIS/fis.ini`, `FIS/favourites.json`, `FIS/lost_hidden.json`,
`FIS/vehicle_tanks.json`). Simplest: unpack the ZIP over the old folder -
it carries none of your files. One new table (EDSM name lookups) is
created by itself; no journal replay. Close the FIS window once so it
starts with the new files.

### 4.12.1 - fixes

* **When EDMC stops passing on journal events.** After a lost connection
  the game can write its journal anew under the same name. EDMC then reads
  on at its old place in the file and passes nothing on - for many minutes,
  or until it is restarted. The plugin stored no landing, sample or find
  meanwhile, and the FIS's PLANET showed only the track. Now the plugin
  notices it: Status.json keeps coming, EDMC has been quiet for a minute,
  and the newest journal file holds events EDMC never passed on. Then
  - EDMC's window and the overlay say *EDMC gets no journal events -
    restart EDMC*;
  - the plugin stores the missed events itself, in their order, and leaves
    them out should EDMC pass them on later after all;
  - the warning goes when EDMC passes on a new event again.

  Only the newest journal file is read, only while EDMC is quiet and the
  file has changed, at most every 30 s.
* **Late events in the right place.** A landing, a parked SRV or a sample
  stored late is placed by the track the plugin kept, where it happened,
  not where you are when it is stored. *Replay journals* now also fills in
  the position of a mark that was stored without one - for example the
  samples of a session in which EDMC passed nothing on.

**Updating to 4.12.1:** new file `journalgap.py`; changed `journal.py`,
`sysdb.py`, `panel.py`, `situation.py`, `cockpitinfo.py`, `state.py`,
`SHBOXSEARCH.manifest` and `FIS/fis/__init__.py`. Close EDMC and unpack
the ZIP over the old folder (it carries none of your files). No database
change. If marks of an earlier session have no position, press *Replay
journals* once in the settings (Maintenance).

---

# For maintainers

The rules every change follows - EDMC's plugin rules, fair use of the
community services, least privilege, licence, code style, versions - are in
[CONTRIBUTING.md](https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/CONTRIBUTING.md).

## What changed in 5.0

**The focus of 5.0**

1. **Finding unknown systems** - systems that no database knows yet: a
   chance of a find for every candidate, probes in the order that pays,
   proofs where nothing is, and a log that checks every prediction.
2. **A better system display** - the SYSTEM page with orbits where the
   game has them: moons, rings, planets around star pairs, double moons.
3. **Every calculation checked and faster** - each learning model is
   measured against what really happened, every learnt value shows its
   range and "learned from n", and the pages load faster.

Next to these: broader statistics, a GAIN / LOSS that reads like a
company's books, carrier trade and money, forecasts, and themes on every
page.

**With 5.0 the plugin and the FIS are feature-complete.** From here on
they change only when needed: fixes, and what new game updates require.

### 1. Finding unknown systems
* **Chance of a find per system.** On arrival each candidate gets a chance
  that a body nobody has reported is there, with its reason - in the
  overlay, BRIEFING and GALAXY. The chance is kept at the first arrival and
  compared with what the scans showed.
* **Probes in the order that pays.** Galaxy map probes are sorted by how
  systems of the same mass code turned out for you.
* **Proof of absence.** A sphere's prospect learns from systems checked
  and found empty, not from sources that simply had nothing.
* **Nothing left unchecked.** Systems that were never looked up are asked
  in EDDiscovery's file by their id; a hint shows when a sphere starts near
  the galactic plane, where finds are rarer.
* **NEXT HOP.** Where the galaxy map cannot plot a route - regions it
  wrongly shows as permit-locked - GALAXY lists the systems within one
  jump and the boxel name prefixes to search, so you go hop by hop.

### 2. A better system display
* **Orbits where the game has them.** Every orbit is computed in its
  parent's frame: moons in their planet's equator, rings too, planets
  around a star pair in the plane of the pair. 94 % of all bodies lie
  within 1 % of their orbit - in the plugin's database and in the
  EDDiscovery archive alike.
* **A Kepler watch.** Every scan checks its body against the game's own
  distance and says "position checked n/m". Double moons are placed
  right: all of them within 1 % of their tiny orbits, measured beyond the
  error their planet already carries.
* **A clearer map.** Near bodies and moons are drawn apart, a far
  companion star clear of the arrival group, brown dwarfs dim; SYSTEM
  shows the time spent here against the route's estimate.

### 3. Every calculation checked and faster
* **Reality check.** STATISTICS > LEARNING STATUS judges every model
  against what happened - Kepler positions, double moons, fuel per jump,
  time per system, surface scan and sample times, exploration value
  against your sales, the chance of a find, the bio prediction, tonnes per
  rock, collector lifetime and the fuel scoop rate per star class - each
  with ok / off / thin and n.
* **Learnt from your own data.** The fuel model learns per ship and mass;
  exploration values are calibrated on your sales; tonnes per rock, how
  long collector waves work, the scoop rate per star class and Brain Trees
  species per signal come from your journals - each with "~", range and
  "learned from n", and a reset per model. Optionally also from the older
  journals EDDiscovery keeps (read only).
* **Faster pages.** GAIN / LOSS 1.2 s -> 0.2 s, MINING 0.7 s -> 0.2 s, the
  first STATISTICS 2.6 s -> 0.8 s; the Kepler check runs in the background.

### Statistics, GAIN / LOSS and carrier
* **STATISTICS in sub-tabs** - overview, over time, rates and times,
  learning status: daily trends, first discoveries per month, surface maps,
  bio rates by atmosphere, planet class and main star, systems and value
  per hour per session.
* **Forecasts** - the rest of the active sphere in hours, value and finds;
  jumps until the tank is empty; the chance of life on a landable body.
* **GAIN / LOSS as a company's books** - income statement per week, month
  and year, balance sheet, segments, outlook; trade at its full sale, ship
  running costs per segment.
* **TRADE and CARRIER TRADE** - your prices against the galactic mean;
  what your carrier buys and sells, its income, costs and upkeep.
* **CARRIER > JUMP PLAN** - pick a body or ring in SYSTEM ("carrier
  target") or type a system: the carrier's jumps are planned on your PC from
  your own systems, checked and extended with EDDiscovery's star database
  (permit-locked systems left out), each with tritium, the tank after it,
  when to move tritium from the hold into the tank, time and arrival, and
  ticked off when the carrier gets there. Countdown learnt from your own
  jumps, cooldown 5 min; TRITIUM & RANGE says how long the jumps take.
  Without a route: the values Spansh's fleet carrier router asks for, ready
  to copy, and its exported route (JSON or CSV) read back. TARGET FULL?: an
  estimate learnt from your reports and arrivals, and alternatives within a
  laden jump of a transporter on board ("fewest ship jumps" switchable).

### Themes
* Every page drawn by each theme through shared building blocks; new:
  **Federation bridge** next to Federation classic, Belt industrial
  reworked; no scanlines in classic, bridge and Belt; alarms blink only at
  their onset.

### Also new and fixed
* **Ship and overlay** - a compact annunciator; a LIFE SUPPORT lamp and a
  red overlay line when life support is (probably) off (the game writes no
  event for it); what is still out (gear, hardpoints, scoop, lights) for
  ship, SRV and Nomad; on foot in heat or cold the suit's health and time
  left; synthesis in its own sub-tab; FSD grade per ship.
* **Unsold data** - where it can be sold (stations from 20 ly, a carrier
  with Universal Cartographics at any distance); a first discovery is only
  possible until it is sold.
* **Surface** - the ship waiting in a hover counts as gone from 2.01 km
  (measured: it leaves at 2.1 km), for both SRVs and the Rhino.
* **Fixes** - thrusters count as on while the ship flies; a stop with bio
  found by the DSS stays on the route, and is ticked off right after its
  last species is analysed; a sale the game did not log can be marked as
  sold; versions compare after SemVer.

### 5.0.1 - fixes

* **In-system route: the best order.** The route got stuck in a good but
  not the best order and could fly out far and back again; in one system
  of 30 bodies 22 % of the distance was wasted. It now also moves the
  first stop and whole groups of stops, from several starts. In five real
  systems it finds the best order; the FIS's SYSTEM route uses the same
  code.
* **EDDiscovery keeps writing.** EDDiscovery's database has no write-ahead
  log, so a long read blocks its writes. The plugin and the FIS read its
  archive in short pieces now - milliseconds instead of up to 3 s.
* **No false "lost in a crash".** After a lost connection the game can
  write its journal anew; *Replay journals* then met an old, real death
  again and marked data gathered long after it as lost - even after it
  was sold. A replayed death now takes only what was open before it, and
  on every start and replay the plugin takes back every mark no real
  death carries (*n false loss marks taken back* in the panel and the
  log). The work counts as done again: sold if the system was sold since.
* **Ships stored after the hangar list.** A ship swapped, bought or
  transferred after the game's last hangar list showed "?" as its place;
  it now shows the station - also your carrier.
* **FIS readable at 1600 px.** The ship bar (SYS, FUEL, TARGET, FOCUS) gets
  a row of its own below 2560 px; tables centre their numbers; BRIEFING
  keeps distances and sphere counts on one line.
* **FIS hardening.** A token with non-ASCII characters gets a plain
  "wrong token"; writing calls answer with an error instead of dropping
  the connection; `fis.ini` is written in one step and a damaged one still
  loads; a `#` in a folder name no longer breaks reading the database; the
  plugin starts the FIS without a shell; the game PC opens the FIS without
  the token when LAN is on.
* **Texts.** The survey statistics say *in no database* where a system is
  only unknown to the databases, not undiscovered; two German spellings.

**Updating to 5.0.1:** close EDMC and the FIS and unpack the ZIP over the
old folder (it carries none of your files). No database change you have to
make: the new column for open work is added on the first start, and false
loss marks are taken back by themselves.

## What changed in 5.1

**The focus of 5.1** - what daily play asked for after 5.0: mining that
learns which fields pay, money that is at stake or unexplained, statistics
of the whole career, and every page faster.

### Mining that learns
* **Fields rated.** MINING > HISTORY > FIELDS rates each ring and the
  material you mostly refined there: purity (rocks that held it),
  prospectors per good rock (one with at least your typical share of it)
  and by-catch - good, fair or poor against your own average for that
  material.
* **The chance of a good field, before mining.** Learnt from your rated
  fields by what a ring is known by before the first shot - ring class,
  reserve level, a hotspot of the material, overlapping hotspots, the
  material; counting, no AI. Every field you mine teaches it. Shown in
  MINING > PLACES beside every hotspot, under LIVE for the ring ahead, and
  checked in LEARNING STATUS (each field left out and predicted from the
  others).
* **SPOT in the overlay.** Set a ring hotspot as target and the overlay
  shows the chance and what you got there before, in three short lines.
  PLANET INFO shows the same under each ring, and in a MINING FIELD block
  for a ring opened itself, with a note on where the numbers come from.
* **Mining methods compared** - laser, core and ground mining from your own
  sessions; MINING in sub-tabs LIVE / HISTORY / PLACES.
* **The hold.** The overlay's HOLD line shows the free room also while
  flying, and reads the hold again when EDMC started after the game. The
  limpet count per ship is learnt from your last sessions, robust against
  odd ones, and says when it is learnt.

### Money at stake
* **Vouchers.** Bounty vouchers, combat bonds and codex vouchers not
  redeemed yet are lost with the ship, like unsold data: the overlay's RISK
  line names them when you are in danger, LEDGER > OPEN lists them with
  where to redeem them and the last loss at a death.
* **Unexplained credits.** LEDGER lists the largest balance moves no
  journal event explains (missions, community goals, gifts, or journals
  missing for a stretch), with date and amount.
* **Rebuy per ship** in AIR WING, and an optional overlay warning when your
  credits are below the rebuy of the ship you fly.

### Statistics of the whole career
* **RECORDS & ATLAS** - personal records, the codex regions visited and not
  visited, stars and worlds, the way through the galaxy, ships compared, a
  bio catalogue per genus.
* **HISTORY** - travel per day, week and month; PLAY PATTERNS: when you
  play, as a weekday x hour map in your local time, sessions and pauses.
* **ENGINEERING** - per engineer the crafts and the highest grade per
  blueprint, the materials they took; MATERIALS FLOW: what you collected,
  where, and what went out again.
* **TRIP REPORT** - pick a span and get one page: the way, the finds, the
  money, the hours, and a map of the route; printable on its own.

### Ship, carrier and pages
* **CARRIER > EQUIPMENT** - every module in storage, at stations or on your
  carrier, what it fits, with choices for module, class, engineering and
  place. **SHIP > MATERIALS** - everything collected, with the count.
* **Themes per page** - MINING, VEHICLE, PLANET, PLANET INFO, SETTINGS,
  GALAXY and ATLAS in each theme's own look; the ATLAS radar also in
  standard; NEXT HOP in GALAXY can be switched off.
* **Bio** - PLANET lists every bio signal of the body with its value;
  finished species are shown dim (and optionally hidden) in the compass.

### Faster, and fair to the services
* **The FIS** keeps what only the journals decide between answers: with
  EDDiscovery's archive on, MINING 0.87 -> 0.35 s, MINING LIVE 0.3 -> 0.13 s,
  CARRIER 0.60 -> 0.30 s; answers are gzip-compressed (GALAXY 615 -> 120 KB);
  a growing journal is read only from where it ended.
* **The plugin** finds the Rhino for a refined tonne by an index (0.66 ->
  0.20 ms a tonne on EDMC's main thread).
* **One daily cap** of 50 requests per service for the plugin and the FIS
  together; the pause before a request is waited without holding others up.

### Exploration: fewer wasted probes
* **"Not in the galaxy map" no longer lasts for ever.** Each entry keeps its
  date and the game's version; after a patch or 90 days the name is asked
  again, and a boxel it closed opens. A name a database knows but the map
  cannot find is a map bug in that region (as where NEXT HOP helps), not a
  missing system - it closes nothing.
* **Probes in the order that pays, also without hits.** Mass codes probed
  often without a find (in the developer's sphere: 317 probes in mass code a,
  none found) go behind the others - the first 20 probes were a 4 / b 13 /
  c 3, now b 16 / c 3 / d 1.
* **In passing:** after the route check of a plotted route the overlay's
  ROUTE item says how many hops no database knows - first finds at no extra
  flight.

### Pages that read like a report
* **LEDGER** in reading order - the result, the money's ways, the ships, what
  is open - in balanced columns: all time fits one 1920 x 1080 screen; PER
  SHIP one line a ship.
* **PLANET INFO** as one report - what the body is, the science and life,
  what it holds, its rings - in columns that fill, whatever is shown.
* **Source and age** in SYSTEM and PLANET INFO ("known: Spansh · updated 3
  days ago · your scans: journal, 12 min ago").
* **GALAXY:** the 42 codex regions as outlines with their names (from the
  bundled region map), and legend entries that switch their layer. Ideas
  seen in StellarCartography (MIT) - ideas only, no code.

### Game server
* The FIS ship bar shows **GAME SERVER: journal rewritten hh:mm** for half
  an hour after the game wrote its journal anew - what a lost connection
  to its servers leaves; the plugin's overlay already warns when EDMC gets
  no journal events. The game's network log was looked at and left out: in
  every session it reads the same, the outage day included.

### Also fixed
* "LIFE SUPPORT OFF?" no longer lights when the modules panel is opened
  while mining (only an AFMU repair counts).
* Ids above 2^53 are passed as text, so the browser does not round them;
  a chunked POST gets a clean refusal; the request brake and the nearby
  cache forget old entries; STATISTICS is cached and only takes the spans
  the page offers.

**Updating to 5.1.0:** close EDMC and the FIS and unpack the ZIP over the
old folder (it carries none of your files). Nothing to replay: the new
index and columns are added on the first start, and the mining fields and
vouchers are read from your journals in the background after every start
(a few seconds). "Not in the galaxy map" entries older than 90 days are
asked again once - the probe list grows by those.

## What changed in 5.2

**The focus of 5.2:** getting there safely, and finding more with fewer probes. The plugin warns before a jump with no way back and before you run out of fuel. It helps where the galaxy map cannot plot a route. Every probe, panel selection and miss now feeds one learnt model of where unknown systems are.

### Safety
* **Fuel safety.** The overlay warns in amber at 5 jumps of fuel left and in red at 2. It names the nearest scoopable star you can still reach, from the plugin database and EDDiscovery's systems file (read only). At 2 jumps or fewer that star becomes the flight target, and FIS NEXT HOP puts it first. Far from the arrival star (over 20 000 ls) a scoop star one jump away comes before a long supercruise back. A **scoop** button in the plugin panel copies the star's name.
* **ONE-WAY?** A single jump beyond the ship's normal range is checked before you make it:
  * does the target boost the next jump?
  * how many systems are known within normal range of it?
  * does the jumponium on board pay for the way back?
  * is a known carrier within 500 ly?

  Without a way out, the overlay and the FIS BRIEFING say "ONE-WAY?" with the first reason. A plotted route of several jumps is the game's own plot and gets no verdict.
* **Stars that hurt.** The BRIEFING warns of a neutron star, white dwarf or black hole ahead. The SYSTEM map draws a hazard ring around jet-cone stars; the game data gives no direction for the cone.
* **QRH in FIS › SHIP.** This is a quick reference handbook, like an airliner's. It has one tickable list per emergency: fuel low, hull or modules damaged, life support off, stranded, FSD damaged. "?" writes the answer into the line: jumps left, the nearest scoop star, a carrier or station nearby, AFMU and repair limpets, and what can be synthesised from the materials on board. The game's journal does not report an AFMU's ammunition, so it shows as unknown; the check is ok when an AFM refill can be synthesised. Repair limpets count from a repair controller or from a Rescue, Xeno or Universal multi-limpet controller. The **Fuel Rats** card is beside it.

### Finding more with fewer probes
* **One learnt existence model.** Every piece of evidence counts, per mass code and codex region:
  * a galaxy map pick;
  * a target;
  * a NAV panel selection;
  * "not there";
  * a panel sweep;
  * a name only EDSM knew.

  Route systems and free picks are not counted as finds; as hits they made a probe look 50 % likely, against 4 of 332 probes that paid. LEARNING STATUS shows the model and checks it.
* **Probes ordered by expected finds.** The queue goes boxel by boxel by distance per expected find, and it is ordered again after every jump. On a copy of the developer's database that gives about twice the expected finds per look; gaps are left out of the measurement.
* **The NAV panel as proof.** Every system you select in the cockpit's NAV panel exists. A system the plugin did not know is stored, and a probe candidate of that name is confirmed. Press "Panel checked" after looking through the panel (probe window or FIS BRIEFING) and the candidates whose whole boxel lies inside the panel's range are ruled out. Like "not there", that expires after 90 days or a game patch. The panel is never read from the screen.
* **NEXT HOP by expected value.** Each hop within reach gets the chance of at least one find in the boxels it brings into the panel's range. Safety comes first: a dead end goes last, and at low fuel a scoopable star goes first.
* **Boxels cut by a hand-authored sector.** Such a boxel carries the same slots under two names; both are offered and its gaps are listed.
* **Main star types from EDDiscovery's file** (read only, short reads): scoop stars and neutron stars the plugin has never seen.
* **EDSM name-only hits:** a system EDSM knows by name only exists, so it becomes a flight target. LEARNING STATUS counts them.

### WAYFINDER (experimental)
In some regions the galaxy map shows systems as permit-locked and selects nothing, though they are not locked (seen in Col 132 Sector). There you can only pick systems in the cockpit's NAV panel, about 20 ly at a time.
* **Switched on in FIS › GALAXY only,** with a goal: a system, a carrier, or "out of the region". It is off by default and goes off by itself at the goal.
* **It rates every NAV panel pick** against the goal and names the next pick, in the overlay and in the FIS BRIEFING. NEXT HOP and the fuel stop keep to the panel's 20 ly. For a far goal the next pick heads toward it in steps of 100 ly.
* **Your own permit marks.** "Report as permit locked" in the BRIEFING marks the target you selected, never the system you are in. GALAXY can mark a system or its whole sector, shades marked ones and copies the list as text for a bug report to Frontier; nothing is sent. Real permits (from EDDiscovery) are never marked. Marked probes and hops beyond the panel go last, and the flight list plans no jump to a marked system (the system you are in keeps its scans).
* **Experimental:** it relies on the NAV panel and on regions where the galaxy map is blocked. Tell us how it goes.

### Biology
* **BIO TARGET in GALAXY.** Choose a species or genus and a radius. The known planets nobody sampled it on are ranked by a chance learnt from your own finds (planet class, atmosphere, main star), with a range, n and the distance.
* **VALUABLE BIO in the BRIEFING:** the chance of a species worth at least 10 M Cr at your own sale price, on the jump target.
* **MOST BIO SIGNALS** in RECORDS & ATLAS, per planet and per system. First footfalls are marked.

### Overlay and FIS
* **The overlay's own window is the default** on Windows; EDMCModernOverlay is the backup. A saved choice is kept.
* The GALAXY region names were one id off: Sol's Inner Orion Spur showed as "Temple".
* "Still out" lines are logged at most every 10 minutes, so mining no longer floods the log.
* The FIS asks Spansh about nearby carriers in a worker, not in the request handler. Fair use is unchanged.

### Also fixed
* Route pace: a game restart starts a fresh leg clock. A three-hour break no longer reads "pace 23x".
* Find odds: the kept prediction uses the arrival star, which the journal names before FSDJump.
* The plugin database's WAL checkpoint runs in its own thread, so EDMC's main thread no longer has the rare 200 ms stall.
* A journal the game wrote without a login (it happens when it rewrites a session) now counts for the commander logged in before it. With two commanders, the other one's LEDGER showed those trades as "unexplained" credits.

### Compliance and security audit (05.12.)
Every second release now gets an audit before its release commit (CONTRIBUTING §8). The one for 5.2 fixed:
* only the plugin's own settings in EDMC's config;
* no dead links in the download;
* a daily cap for the GitHub update check too;
* the MPL header in every own file;
* SHA-256 for the shipped three.js files;
* the FIS token compared as bytes;
* the FIS started from its folder;
* EDMC's synthetic `ShutDown` handled like the game's;
* the FIS's requests counted in the plugin's daily cap while EDMC runs.

**New user files** (never in the download, keep them when updating): `FIS/panel_sweep.json`, `FIS/wayfinder_mode.json`, `FIS/permit_marks.json`.

**Updating to 5.2.0:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries none of your files. Nothing to replay: the new tables are added on the first start, and the learnt model is built from what the database already holds. If you used EDMCModernOverlay without choosing it in the settings, the plugin's own window now draws instead; choose ModernOverlay in the settings to keep it.

## What changed in 5.3

**The focus of 5.3:** fuel figures you can trust, the game's 4.5 *Law & Disorder* update, and what is left to do in this system.

* **Fuel management:** every jump is priced from the ship's own drive - its modules and engineering - laden or empty, from the first jump on; a new or refitted drive says *calibrating* until its first jumps have confirmed it; a ship without a scoop is sent to a station, never to a star.
* **Law & Disorder:** checked against real journals from before and after the update; the target's bounty, your own crime record and the new security names read as the game writes them now.
* **Task flow:** what is left to do in this system, in the order it pays - an add-on of extra panel lines, an overlay block and cockpit pages for a tablet or an own screen. **Every part is off** until you switch it on, and the FIS tabs stay exactly as they were.

### Fuel management
* **The drive's own formula:** its size and rating, the optimal mass and max fuel per jump from the engineering, the guardian booster - prices every jump from the first one on, laden or empty. The size-8 SCO Mk II has its own constants. A drive without engineering (the journal names no optimal mass) is calibrated on its own jumps from the second one on - plain drive, SCO or SCO with a booster. Checked exact on the developer's ships; after a refit it is judged only on the jumps made with the new drive, and where it misses them by more than 5 % the learnt curve stays. Jumps supercharged by FSD injection or a neutron star are not learnt. FIS ship bar and STATISTICS › LEARNING STATUS say which one is in use.
* **Fuel use: calibrating / calibrated.** As long as the fuel figures rest on assumptions - a new ship, a new or refitted drive, a ship not flown yet - the overlay's left line says "CALIBRATING FUEL USE - 1 of 2 jumps" in flight and the FIS ship bar "calibrating 1/2" next to FUEL (the full sentence in its tooltip). The jump that calibrates a ship and drive for the first time shows "FUEL USE CALIBRATED" (overlay) and "calibrated ✓" (FIS) once for 20 seconds. After that it stays calibrated - short hops, a missed check, a restart, a swap back or a refit back to a fit flown before bring nothing back; only a ship or drive not calibrated yet does. A drive from the Loadout needs 2 jumps with at least 0.5 t burnt; a drive the fuel model has no formula for needs 4 jumps of its own (the learnt curve). The plugin keeps calibrated ships and drives in its database, the FIS reads them there. Fuel warnings and the ship reminders go first; EDMC's start shows nothing.
* **A full hold:** the warning priced the longest jump at the range of the empty ship, a jump a laden ship cannot make, and said "fuel low - 3 jumps" with the tank 94 % full. The longest jump now costs what the drive burns at most in one jump - laden or empty, at least what your dearest jump used (a guardian FSD booster bends the curve) - and the range left counts the shorter laden jumps.
* **A ship without a fuel scoop** is never sent to a scoop star any more: the fuel warning, the overlay line ("NO SCOOP: DOCK TO REFUEL"), the plotted route ("FUEL LOW by jump 4 - no scoop: dock to refuel first"), the panel's scoop button, the task flow and the FIS (NEXT HOP, the emergency checklist, the route, the cockpit display) say to refuel at a station or carrier. The Loadout says whether a scoop is fitted; with one, everything is as before.
* **After a ship swap:** the new ship showed the old ship's level ("fuel 15/128t" with a full tank) until the game sent its status. The level is now unknown until then, and the tank at login comes from the game's LoadGame.
* **Ship data EDMC did not pass on.** With EDMC's "Ship Loadout" export switched on but no output folder set, EDMC passes no Loadout on to the plugins, and the overlay kept the old ship's fuel and range. The plugin now reads a missed Loadout from the journal, warns once (log, panel, overlay) and the FIS shows a banner with the fix (EDMC Settings › Output: switch the export off or set a folder). A jump another ship made is no longer learnt as this ship's.
* Fuel also leads the task flow and the cockpit displays: *fuel low* opens the emergency list, the jump step checks fuel for the plotted jumps and a scoop star on the route (see below).

### Law & Disorder (game 4.5)
* 5.3 was checked against the game's 4.5 update with real journals from before and after it: no journal event was added or removed; the new fields are read where they matter, the rest is left alone.
* **Target info:** 4.5 no longer sends a locked ship's `Bounty`; SHIP › TARGET now shows the bounty from the new global value, the fine, and what is still unconfirmed here. The game's new legal state *Unknown* shows dim.
* **CMDR STATUS** in FIS › STATISTICS: your own record - the legal state now (live from Status.json), the system's security and government in the game's own words (*Low Criminal*, *Criminal* for the former anarchies), fines, bounties and payoffs, smuggling and on-foot offences from the game's Statistics event (for the period and in all), the crimes and payments in your journals, and a short note on what 4.5 changed. Zeros stay quiet; read from the journals only.
* Bounties handed in after 4.5 (at an Administrative Contact, per faction) clear the vouchers at stake in LEDGER as before; the LEDGER text no longer names Interstellar Factors, which the game removed.

### The task flow
* **One list per system:** FSS, DSS, panel sweep, bodies, jump - each done ✓, next ▸ or open ○, with the next action spelled out ("DSS: map 3 · terraformable · 512 LS"). Without a sphere it follows free exploration; mining (hotspot, prospector, hold) and the bubble get lists of their own.
* **What counts** is a profile: *full* (valuable, terraformable, bio), *bio*, *mapping* (every planet), *quick* (the honk only), or your own choice of what DSS counts and whether the honk is enough.
* **Where it shows**, each switched on its own in EDMC › Settings › SHBOXSEARCH › Overlay › *Task flow*:
  * **Tasks / Next** at the bottom of the EDMC panel;
  * the **TASKS** block in the cockpit overlay, at the situation column (below it, above it when the overlay sits low);
  * the **cockpit displays** of the FIS (below), switched on in FIS › SETTINGS › COCKPIT DISPLAYS.

### Emergencies first
* Fuel low (the game's own flag), heat, hull, FSD damaged by a jet cone, ship lost: an open emergency list stands in front of the task list - red for danger, amber for caution - with what helps: the nearest scoop star, the AFMU on board or not, the own carrier's distance, a synthesis. The list closes by itself when the cause is over.

### Before the jump
* The jump step ticks its own checks: fuel for the plotted jumps, a scoop star on the route, the own carrier still in fuel reach after the jump, tritium for an open carrier jump plan. An open check never holds the jump; only fuel is amber.

### Flight plan and worth
* **SPHERE 37/120 · ~1h52** above the list: systems visited of all known, and the time left from your own minutes per system - shown once five are learnt.
* **What each step is worth:** the scans and what mapping adds, as an estimate ("~4.2M") from the plugin's body values. A step below the threshold (50 k Cr, your option) is shown dim as "hardly pays" - never skipped, never moved.
* **Unsold data at stake:** the SHIP sheet's sum and the own carrier's distance as a chip, amber above your threshold (50 M Cr), and in the hull and heat lists.

### Cockpit displays (FIS)
* **Pages for dedicated screens:** TASKS, NEXT JUMP, FUEL & SAFETY, FLIGHT PLAN, DEBRIEF, EMERGENCY - large type, every theme, English and German, no blinking, no sound.
* **A ring of pages** per display, switched by the buttons at the edge (big enough for gloves), a swipe or the arrow keys. A page that matters calls itself up, like an airliner's system display: warnings on the main display, cautions and advisories on a side display if there is one; **CLR** acknowledges and goes back, a chip at the edge stays. A fixed page is never taken over.
* **Each device keeps its own setup** (pages, role, page turning, keeping the screen awake) in its browser - nothing is stored on the PC. The settings page lists ready links.
* **DEBRIEF:** one line per system ("FSS ✓ · DSS 2/3 (1 skipped) · Bio 3 · 6 min · 2 first · ~7.1M") and the session's tally - from the journals, no new table. After 20 or more planets of a class your profile counts, with at least 80 % skipped, it asks once whether to adjust the profile. It never changes the profile itself; "Don't ask again" is remembered.
* **For devices we do not build:** `/api/display` (schema v1, read only) gives every page with its level, its causes, titles in English and German and plain text lines - for an e-ink panel or a button box with a screen. Described in [FIS/README.md](FIS/README.md); what we could not test is listed there.

### Pause a sphere, come back to it
* **Pause** (next to Start in the EDMC panel) keeps the running sphere - centre, radius, mass codes - and stops the survey; **Resume** takes it up again exactly there, without re-centring. Stop while paused discards the pause. For a trip to the bubble, a community goal, a carrier run.
* **Coming back:** with a carrier, the carrier is the anchor - once it (or your ship with it) is back in the sphere, the panel and the overlay say *Paused sphere reached - continue exploring?*. Without a carrier the first system inside the sphere counts. Only your click resumes; nothing pauses or resumes by itself.
* **Control hint:** you jump out of the sphere with the ship, the carrier stays behind and no carrier jump is announced - once, the overlay and the panel say so. No question, just the state.
* **RETURN POINTS (FIS):** remember a system to come back to - in BRIEFING (here or the jump target), SYSTEM and GALAXY. GALAXY lists them with the paused sphere and its distance, and hands one to CARRIER › JUMP PLAN when you have a carrier. Kept per commander in `FIS/return_points.json`.

### Community goals and colonies (FIS)
* **CG** is a tab of its own - a goal can be trade, combat, data or anything else: the goals you joined from the journal, tier, your contribution and percentile, time left, the system to copy; ended goals stay a few days. The tab says so: a running goal you have not joined is not in the journal, so it is not there.
* **COLONISATION** in STATISTICS: systems you scanned that would make good colonies, with the reasons and their points (Earth-like, water and ammonia worlds, terraformable bodies, rings, life in gas giants, signals, landable bodies, size) - from your own data only.

### The overlay follows the scene
* **In flight** everything as before. **Docked** (carrier or station): the route and the next jump only while a sphere is active - for trading or other work you use other tools; warnings stay; a briefing chosen while docked waits and shows on undock. **On foot aboard** (hangar, social area, taxi, multicrew): the suit line and notices. **On a planet** (landed, SRV, Nomad, on foot): compass, bio, ground mining and the TASKS of the body. Only the overlay hides blocks; the FIS shows everything.

### Planets where they are now
* **Orbit model hits** in FIS › STATISTICS › LEARNING STATUS: every later scan of a body in your journals (a second visit, a rescan, the EDDiscovery archive) is a check of the Kepler model carried forward in time - the share within 1 % of the body's own orbit, with the count. On the developer's data: 832 sightings in 268 systems, 95.7 %, steady from one day to a year.
* **Positions: scan time | now** in the bar of FIS › SYSTEM: *scan time* shows each body where its scan saw it, *now* carries all orbits to the present, moons with their planet. Each device keeps its choice; without one the FIS takes *now* only once the orbit check has 10 sightings and 90 % of them hit. The tooltip shows the current rate. The FIS route follows the switch. No time slider, no animation - for that see [Works well with](#works-well-with).
* The plugin's route window has its own setting (Windows tab, **on by default**): *plan with the bodies where they are now*. Off, the route uses the positions at the scan.

### Works well with
* A new README section [Works well with](#works-well-with) links community tools for what SHBOXSEARCH does not build (trade, engineering, BGS, voice, a live orrery, galaxy maps). The FIS shows a quiet *Works well with* line at the foot of TRADE, SHIP › MATERIALS, COLONISATION and SYSTEM. Plain links: fixed addresses, a new tab, nothing loaded before a click, nothing sent.

### Smaller things
* FIS SETTINGS in three pages - GENERAL, DEVICES (home network with the QR codes, display links, the app), COCKPIT - and the page scrolls when it is taller than the screen.
* The tab bar wraps on a tablet instead of cutting off the last tab (one scrolling row on a phone).
* Cockpit displays over the home network: the links carry the address with the token and show as a QR code; on the game PC a cockpit display opens in a window of its own on another screen.
* GALAXY stacked on a phone or a tablet held upright: the side column was 0 px high.
* SYSTEM says why its map is empty: no body scanned yet. The discovery scan only counts the bodies, and after a carrier jump not even the arrival star is scanned - resolve them in the FSS, or scan the nav beacon when the system has one (every body at once).
* **Cockpit displays on a tablet or phone:** a full-screen key ⛶ next to the gear (display links run without the window control), and the bottom key row stays on screen - on a 10" Android tablet it lay under the address bar, in landscape the whole row.
* **Mining block only in a mining ship:** a Pulse Wave Analyser alone (explorers fit it too) no longer makes a mining ship - an explorer with one and a cargo rack got the HOLD line. The block also moves below an ARRIVED card that is still on screen instead of covering its last line.
* **WAYFINDER:** a route target or the same target picked again is no panel selection; the false "galaxy map blocked here?" in a trade loop is gone.
* **SHIP lamps:** in supercruise the game's hardpoints flag means the analysis scanner (FSS, DSS) - no HARDPOINTS lamp and no *READY · ANALYSIS* for it any more.

**New user files:** `FIS/return_points.json` (your return points). `FIS/fis.ini` gains `displays` (off) and `hint_off`.

**Updating to 5.3.0:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries none of your files. Nothing to replay. The task flow and the cockpit displays stay off until you turn them on. One setting does switch on: the plugin's route plans with the bodies where they are now (Windows tab); a choice of "off" saved before 5.3 is not carried over - switch it off again to keep the positions at the scan.

## What changed in 5.4

* **Threat warning:** the plugin and the FIS warn when your journal shows that an attack is coming or under way. Level 2 (amber) comes from pirate messages and a cargo scan or a hostile bounty hunter; level 3 (red) from an interdiction, an attack on you, or your shields going down during a threat (a shield drop alone - an AFMU repair, a liftoff, a bump - warns of nothing). The warning says NPC or PLAYER with the name; ship and rank follow once you lock the target ("Lock target for details" until then), with your own shields and hull. Help reads as police on the way, the system's security, or "you are alone" in anarchy and criminal systems. A rough danger estimate gives its reasons, always "without guarantee", and uses no weapon or damage numbers. It shows in the overlay's situation column (the overlay is off by default), on the cockpit displays on every device, like other warnings, and in the FIS status bar. It ends 60 s after the last sign, at the next jump, on docking, at death or at a relog. SHIP › HAZARD LOG keeps one line per attack: escaped, damage with the repair cost, attacker destroyed (your kill reward closes it), or ship destroyed. Read only; nothing is asked online, and old journals replayed never raise a warning.
* **TARGET BUILD (FIS):** in CARRIER › EQUIPMENT paste a Coriolis export (JSON) as the target of the ship you fly - one per ship, a different ship type is refused. The FIS compares it with your fitting: what fits, what is missing or wrong, what lies in storage, the engineering still open; the materials per roll against your stock (an estimate, without guarantee) and the engineers who did that blueprint for you, from your journals only. A missing module is bought through the export's own Coriolis link in your browser. Kept per ship in `FIS/target_builds.json`; nothing is sent anywhere.
* **ROLE CHECK** in CARRIER › AIR WING (MY SHIPS without a carrier): per ship and role what is fitted and what is missing - required, recommended, useful - and where a missing module is: in storage, in another of your ships, or last seen for sale (Outfitting, and EDDiscovery's archive when switched on; older than 30 days grey). From your journals only, nothing asked online; hull-specific rules and power are not checked; without guarantee, as a first help.
* **SEGMENTS** now assigns travel to the activity it serves: jumps with goods in the hold count as trade, with mined rock as mining, with an open mission as missions, and a fight gets its own short time of two minutes.
* **DAILY P&L** is a new sub-tab of LEDGER: per UTC day every income and every expense stands in two separate lists with their sums and the day's balance. Goods count as an expense on the day they are bought (cash view); investments and transfers to or from the carrier are listed apart and stay out of the balance, and carrier upkeep shows every day, also on days not flown, marked "~" as an estimate. Each day also carries an activity balance (time, result, per hour) and a trade balance (time, bought, sold, fuel, repairs), with running costs going to the activity flown at the time. A month calendar coloured by the day's balance opens a day with a click, a year table shows the best and worst day, and the month shows how it reconciles with the INCOME STATEMENT.
* **Carrier cooldown in the overlay:** after a jump of your own carrier the overlay shows `CARRIER COOLDOWN mm:ss`, dimmed, for the public 5 minutes until it can jump again. Aboard (docked or on foot) it counts from the jump itself; when you are not aboard it is an estimate from the announced departure and shown with a `~`. A cancelled jump or another commander clears it; another commander's carrier you ride on never starts it.
* **A calmer low-fuel warning (overlay, task flow and FIS):** with a fuel scoop fitted, a low tank (3 to 5 full jumps) is shown dimmed ("scoop star ahead", no flicker, no alarm, the cockpit displays are not called up) while the star you are at or one of the next jumps of the plotted route is a scoop star (K, G, B, F, O, A or M); the FIS status bar's FUEL value and the FUEL and EMERGENCY pages follow. Without a scoop star in that window, without a scoop, without a plotted route (unless you are at a scoop star) or with no scoop known, the warning stays as it was, and 2 jumps or fewer is never dimmed.
* **LEDGER:** mined goods are credited to the ship that mined them, also when another ship sells them; selling to your own carrier's market is a transfer from the carrier, not income.
* **CARRIER TRADE of someone else's carrier (FIS):** in CARRIER › KNOWN CARRIERS a carrier's name opens a page of its own with everything your journals say about it - profile (last system, docking access, services, landing pads, distance from the arrival star, your visits), the last market you opened there with what you carry marked, and your sales and purchases there with totals and profit. Read only, nothing is asked online.
* **Fuel without a fuel scoop:** a ship without a fuel scoop is sent to a station or carrier with a landing pad it fits, never to a star.
  * **The pad:** each ship type needs its pad size; a ship the plugin does not know counts as large. Outposts have medium pads and carriers large ones; a station whose largest pad is unknown is never recommended.
  * **Your own refuel points first:** the stations and carriers you docked at that sell fuel, your own carrier where it is parked now, and the FIS's known carriers. Another commander's carrier counts for 7 days after it was seen, and only if it is open to all or you docked there.
  * **One Spansh lookup:** only when none of them is in reach at 5 full-range jumps or fewer, the plugin asks Spansh once per low-fuel phase, and once per plotted route that is one-way with what is known (at any fuel level), over its own capped service (50 a UTC day). The answer is kept for 24 h. *fuel stops online* in the plugin's settings (on by default) switches it off, and *offline* always wins. See *Fuel stops* in section 7.
  * **Low fuel:** the overlay's fuel line reads `FUEL LOW ~5 JUMPS - REFUEL <system> <n> LY` (or FUEL CRITICAL); only the system name is shortened to fit. The station, its pad, the source and the age of an online answer are in the panel, the log and the FIS. At 2 jumps or fewer the refuel point is the flight target.
  * **A plotted route** of two jumps or more, planned with a reserve of two full-range jumps: `FUEL OK`, `REFUEL before jump k` at a station or carrier within 20 ly of the route, `REFUEL FIRST` at one behind you, or `ONE-WAY: fuel ends at jump k`. Your own refuel points come first; a stored Spansh answer counts only when they give no stop beside the route. One-way, the plugin asks Spansh once for that route. The overlay's route line shows no age; the log line and the FIS show it.
  * **FIS:** the QRH's FUEL LOW and STRANDED lists ask for a station or carrier with a fitting pad instead of a scoop star, and FUEL LOW ends with the plotted route. BRIEFING › NAVPOINTS shows the route's refuel stop or ONE-WAY, with the best alternative or the Fuel Rats. The cockpit displays' FUEL LOW list names the refuel point. The FIS never asks online: it reads your journals, the plugin's database and the known carriers, and shows the plugin's stored Spansh answers for up to 24 h (none while the plugin's switch is off).
* **Approach to a known settlement** (overlay, FIS PLANET, cockpit displays): target a settlement whose place you know and the plugin flies you down like an instrument approach - one 30-degree path through the game's glide, where your glide will end at this sink rate, after the glide any direct line of 15 to 55 degrees, the glide end learnt from your own flights, and the course locked where the glide began. After the glide the speed that fits where you are (`SLOW TO ~129`), from the sink rate learnt per ship type and gravity band; the body's size and gravity taken in. Glide slope and localizer scales in the overlay (drawn with EDMCModernOverlay or the plugin's overlay window, as text otherwise), on FIS PLANET with the approach from the side and the corridor on the map, and on the cockpit displays' new page APPROACH. In range for a docking request a short call; from the grant the pad block, with pads learnt from your own dockings. Read and display only; see *Approach to a known settlement*.
* **Cockpit displays (FIS) as an MFD** for a tablet or a phone:
  * **Overview:** the ◂ OVERVIEW key shows an overview of the display's pages as tiles, each with its first lines and a red or amber border while a warning or caution is open; a tap opens the page, ALL PAGES lists every page.
  * **Situation pages:** the display picks the page that fits the situation by itself - LANDING PAD from docking granted until you are down, LAMPS on a ship event, APPROACH during an approach to a known settlement, PLANET CLOSE when landed or in the SRV, MINING while mining, NEXT JUMP after a new jump target, TARGET once a selection has stood for 3 s (not in the FSS or DSS), else SYSTEM or TASKS - any page the device can show, not only those in its ring. A page it picked stays at least 8 s (a pad, a ship event, an approach or a landing comes at once); it pauses for 10 s after a touch - the overview too, which a situation page then closes - and never switches away from a warning or caution that called itself up; an advisory waits while a situation page is due and comes up afterwards. A fixed display is never switched, and while the ⚙ turns the pages by itself the situation pages pause. On by default on the game PC; on devices over the home network only when switched on in FIS › SETTINGS › COCKPIT DISPLAYS or in the device's ⚙. Warnings and cautions always come up, on every device.
  * **Advisories no longer switch the page by default on devices over the home network** (they still do on the game PC): a tablet set up in 5.3 without a saved ⚙ profile now stays on its page; switch them on in its ⚙, or for all such devices in FIS › SETTINGS › COCKPIT DISPLAYS.
  * **MINING:** the hold as one bar (limpets, ore, free), the rate per hour and the last prospected rock, as in MINING LIVE.
  * **APPROACH:** the approach to a known settlement as an instrument approach - the glide slope and localizer scales with the beam in magenta, the approach from the side with the corridor, and below it the state, the altitude the path asks for, where your glide will end and the sink rate. The situation pages show it during an approach, under LAMPS and LANDING PAD, above PLANET CLOSE.
  * **LANDING PAD:** from docking granted until you are down, the pad number large with the station's name and type, and SHIP's picture of where it lies - the clock position and row in a starport, the deck with your pad marked on a carrier; outposts and megaships show the number alone. At stations on the ground the approach leads (PLANET, overlay): the display does not switch to LANDING PAD there, and the page says so. The situation pages show it first, above LAMPS; warnings and cautions still come before it.
  * **SYSTEM:** the SYSTEM tab's 3D map on tablets, framing your last position fix and the next stop of the route; it reads the system again only when the system or its records change (a scan, a jump or any other new entry in the database) and takes no input. Without WebGL, on a phone or with "3D off" in the ⚙ the page is left out and the display rests on TASKS.
  * **German:** the pages' lines and the tiles show in the display's language.
* **New modules of the game's 4.5 update (Law & Disorder):** EQUIPMENT names them (Scanner Scrambler, Manifest Scan Neutraliser, FSD Destabiliser Mine Launcher, Emissions Sink Stabiliser) and files the two scanners under utilities, not weapons.
* **Smaller changes:**
  * **BRIEFING:** an amber SECURITY row when the jump target was a criminal or anarchy system on your last visit there - no police help to expect. Where a pick gets no route, WAYFINDER is switched on right there ("out of the region") and off again.
  * **Ship sync:** a ship known only from an older journal stays "ship unconfirmed" (panel, overlay, a "?" in the fuel warning) until the next login, and its jumps are not learnt; the FIS shows a banner when the overlay names another ship than the journal.
  * **FIS user files:** one that cannot be read (locked by another program) is left alone and nothing is written to it; a broken one is set aside as `<name>.bad-<UTC time>` and never overwritten. `fis.ini` ignores network paths (`\\server\...`) for the plugin, database and journal folders.
  * **FIS:** SHIP › TARGET and the display's target page explain the game's word *Hunter* (wanted across systems) in a tooltip; STATISTICS asks again every 30 s after a failed update.
  * **Names:** EQUIPMENT and the other fleet lists say Enhanced, Mk II Agile and Mk II Gravity Thrusters and Large Cargo Rack, no longer plain "Thrusters" and "Cargo Rack".

**New user files** (never in the download, keep them when updating): `FIS/target_builds.json` (the target build per ship) and `FIS/stats_last.json` (the last STATISTICS answer, for a quick start).

**Updating to 5.4.0:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries none of your files. On the first start the plugin replays your journals once in the background, to find the stations and carriers where you could refuel (fuel without a fuel scoop); the new tables are added by themselves. On devices over the home network advisories no longer switch the cockpit display's page; switch them on again in the device's ⚙ or in FIS › SETTINGS › COCKPIT DISPLAYS.

## What changed in 5.5

**The focus of 5.5:** the FIS laid out by when you need it. The data and the
calculations are those of 5.4; 5.5 changes how the FIS shows them, and it
contains everything of [5.4](#what-changed-in-54).

* **Tabs in the order of a flight:** five groups - FLIGHT (BRIEFING, SYSTEM, PLANET INFO, PLANET, GALAXY, ATLAS), SHIP (SHIP, ENGINEERS, VEHICLE), WORK (CARRIER, MINING), MONEY (LEDGER, TRADE, CG) and LOG (STATISTICS). The keys 1 to 0 follow that order: BRIEFING, SYSTEM, PLANET INFO, PLANET, GALAXY, ATLAS, SHIP, CARRIER, MINING, STATISTICS. On a phone the tab names stay on one line in the swipe bar.
* **Sub-tabs in one place:** on every page they are the first row, top left. Long explanations wait behind a **?**.
* **SHIP by task:** LIVE, FLIGHT ENGINEER, RISK, SYNTHESIS (with the jumponium), MATERIALS and QRH; a tab that needs a look is marked. The annunciator is one line, hull, fuel and cargo are bars, and the cutaway shows a wireframe hull per size class.
* **BRIEFING:** the target line runs over the full width, the find and the route stand side by side; a note in brackets goes small under its label instead of into the value.
* **GALAXY:** NEXT HOP comes first; REGIONS are drawn in 3D too and named when you zoom in; CORRIDOR says when it has nothing to show.
* **SYSTEM:** on a revisit a hint says that a DSS map, the nav beacon or an FSS rescan checks the orbits. On a phone or tablet the system report under the map can be reached again, and the phone's map is smaller.
* **STATISTICS:** title, sub-tabs and growth in one line, the growth drawn on its value's baseline, records in their own case. CMDR STATUS in three columns by subject; rows without figures are folded into one line.
* **ATLAS on a tablet or phone:** a flatter map, so the list gets the room.
* **Smaller things:** form fields are dark in every theme, not the browser's white; in DAILY P&L the estimate mark stands before the sign (`~ -3.8 M`); MINING PLACES fills the right column when there is no hotspot ranking; VEHICLE shows no empty TANK, POSITION or SWITCHES cards after a trip.

**Updating to 5.5.0:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries none of your files. Coming from 5.3 or older, read [What changed in 5.4](#what-changed-in-54) too: the first start replays your journals once in the background.

### 5.5.1 - fixes

Fixes from a flight through a combat zone, and from the security audit.

* **Threat warning through a long fight.** While the game plays combat music, a running fight
  stays open between two hits, so the warning no longer goes out mid-fight; the log says when an
  encounter resumes. A stop by police, military or system security (an interdiction for a scan)
  is no attack. When the journal has not named the system yet - EDMC restarted mid-session -
  the warning takes it from EDMC.
* **Hull and modules say how old they are.** The game writes the hull with the Loadout, at a
  repair and sometimes as hull damage; in one 14-minute fight it wrote none. SHIP now shows
  "as of" with the time of the value, and "last known ... - may differ since the fight" with a
  "?" once shields fell or limpets flew; the module minimum too. The threat overlay says
  "Hull last ..." then, and an old hull is no reason in its danger estimate. A hull repair sets
  the hull whole again.
* **Ammunition.** A rearm fills every weapon whose full load is known, and an ammunition
  synthesis the weapons it feeds (standard ammunition the multi-cannons, cannon ammunition the
  cannons and fragment cannons); a kill or an attack after it makes the count an upper bound
  ("?"). The QRH names the time of the Loadout its answers rest on.
* **Life support.** In a fight "LIFE SUPPORT OFF?" lasts only while the AFMU repairs it.
* **TARGET in a fight.** The locked ship comes first: its side (ally or enemy, from your last
  kill bond in this system), a rough danger from its rank and size, and how old its shield and
  hull are - the game writes them only when you lock it or a scan stage changes.
* **Cockpit displays hold still in a fight.** In a fight and in a combat zone (from the drop
  into it until you leave in supercruise, jump, dock or die) the displays turn no page by
  themselves; only a locked ship brings TARGET up. Warnings stay as chips at the edge, and a
  page a warning had called up before the fight is let go.
* **EDMC's settings.** The FIS reads EDMC's `config.toml` only once a save has settled, so the
  plugin's settings are never blocked while EDMC writes them; a file dated in the future is read
  at once.
* **Repairs.** A repair of a single module no longer sets the threat warning's hull to 100 %
  (older journals name one repaired item); a repair of the hull does, in the FIS too.
* **From the security audit.** A damaged or locked file of the FIS (permit marks, learning reset,
  WAYFINDER mode, market means, the daily call count) is never saved over as empty - it is kept
  as `.bad-<time>`, or nothing is written; a broken call count of today counts as used up. A
  connection to the FIS that sends nothing is dropped after 30 s. The settings page checks the
  address like every other writing call. A `%` in a folder name opens the right database.

**Updating to 5.5.1:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries
none of your files. No database change.

## What changed in 5.6

**The focus of 5.6:** planets in 3D, a search that says why it sends you somewhere, a mining trip that ends with a full hold, and cockpit displays you can read at a glance. It contains everything of [5.5](#what-changed-in-55) and 5.5.1.

* **PLANET in 3D:** the body as a globe with its settlements, marks and your ship, beside the close 2D map; 3D, 2D or by altitude. Planets and rings are drawn from their scan. Every planet and moon in SYSTEM opens as a globe, and back. It stays on the body you orbited last until you come close to another.
* **PLANET INFO:** a situation scan with a turning globe and the figures around it; a ring has its own data sheet. Genera are named only where a bio signal was reported.
* **GALAXY:** STAR CHART NEARBY shows the stars around your ship in 3D, with a view from the cockpit (room); the next hops stand on the map; the layer switches lie under it.
* **BRIEFING without a target:** the three best next hops with their chance and the name to copy, the fuel stop first when fuel is low.
* **Sphere search:** the NAV panel sweep is a step of its own where it pays - with the reason when it does not; the height band of each mass code is learnt; systems known by name only count as such; the find odds know the place. A [step-by-step guide](https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/docs/GUIDE.md) in English and [German](https://github.com/Shodanki/EDMC_BOXSEARCH/blob/main/docs/GUIDE.de.md) opens from the FIS and the probe window.
* **SYSTEM and the route map** are turned like the game's system map; the overview shows every body.
* **Mining:** limpets, collectors and tonnes per rock are learnt from your own journals per ship and tool. LIMPET LOAD and the balance aim at a full hold with no limpet left. REFINED and the last rock are bars.
* **SHIP:** a hull per pad size and task, and the ship's role with its reasons.
* **Cockpit displays:** one big instrument per page, six themes told apart by shape, a warning's colour on the frame. TARGET names the sides of your conflict missions.
* **Where a value comes from:** every block says whether it is live, from events, the journals, the database or a file.
* **Journals the game writes anew** are told at once, and the plugin stores what EDMC did not pass on.
* **Screenshots as waypoints:** only those taken near or on the ground count; one from orbital cruise or the surface scanner no longer does.
* **On a phone:** no page wider than the screen, a compact header and footer.
* **EDMC stays responsive:** the plugin no longer holds up EDMC's window while it works out the plan of a sphere; scans, jumps and targets are handled several times faster.
* **Faster FIS:** a page opens the database once per request, not once per question - the cockpit displays are built several times faster.
* **Keep the screen awake** now also works on a tablet in the home network, not only on the game PC (option of each cockpit display).
* **Themes:** a change reaches every FIS window open in the same browser, and changing back and forth quickly no longer leaves the page empty on a tablet in the home network.
* **Safer files:** a broken or busy file of yours is never saved over as empty.

**Updating to 5.6.0:** close EDMC and the FIS and unpack the ZIP over the old folder; it carries none of your files. Coming from 5.3 or older, read [What changed in 5.4](#what-changed-in-54) too: the first start replays your journals once in the background.

## Releasing (for whoever maintains this)

The update check compares the running `VERSION` against the newest release
tag, so the two have to be set together or the notice lies.

### Checklist

1. **Bump `VERSION` in `state.py`** (`load.py` re-exports it; up to 4.10 it
   lived in `load.py`) and `__version__` in `FIS/fis/__init__.py` to the same
   number - `tests/package_import.py` checks that they match:

   ```python
   VERSION = "4.1.0"
   ```

2. **Decide the number by what changed**, since the notice is the only thing
   the user reads before updating:

   | Change | Bump | Note in the release |
   |---|---|---|
   | fix, no new data stored | patch, `4.0.1` | — |
   | new feature, new database column | minor, `4.1.0` | **say to run *Replay journals*** |
   | database rebuilt, settings reset | major, `5.0.0` | say what is lost |

   The migration adds columns by itself, but it cannot fill them from history -
   only the commander can decide to replay. If an update adds per-body data
   and the note omits that, the new fields silently stay empty.

3. **Run the self test** - `python procgen.py` must print `failures: 0`.

4. **Commit, tag and push.** The tag has to match `VERSION`; a leading `v` is
   optional because the comparison strips it (4.0.0 was tagged `4.0.0`). Stick
   to one style - `v4.1.0` from now on:

   ```
   git add -A
   git commit -m "4.1.0: <what changed>"
   git tag -a v4.1.0 -m "4.1.0"
   git push && git push --tags
   ```

5. **Create the release on GitHub** from that tag. The description becomes the
   `body` the plugin writes into the log, so write it for a reader deciding
   whether to bother - the first eight lines are what get logged.

6. **AI disclosure.** End the release notes with the footer from
   [AI_TRANSPARENCY.md](AI_TRANSPARENCY.md), section 4, and end every commit
   the AI assistant took part in with the `Co-Authored-By: Claude …` trailer.
   If a release adds an AI feature that runs inside the plugin, update
   `AI_TRANSPARENCY.md` and `ai-disclosure.json` first (section 3 there says
   what changes).

### How the check behaves

* Once per start, and at most once per 24 hours; the timestamp is remembered.
* `Preferences -> Check for update` forces one, and reports `up to date` when
  there is nothing new.
* Every failure is swallowed, and every way out of the check - switched off,
  checked less than 24 h ago, rate limited, no network - is logged at INFO
  (from 4.1; 4.0 left no trace at all). Rate limiting (GitHub
  allows 60 unauthenticated calls per hour per address), no network, no
  release published yet - none of it produces an error the user sees. An
  update check must never be the reason something appears broken.
* Version comparison is numeric per component, so `v4.10.0` correctly beats
  `v4.9.0`. Anything unparseable sorts lowest and therefore never triggers a
  false notice.
* Switchable off in the preferences.

After a release, add its row to
[Version numbers so far](#version-numbers-so-far).
