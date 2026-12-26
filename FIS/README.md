<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# SHBOX FIS – flight information system

> **AI disclosure (Art. 50 EU AI Act):** developed with the help of the AI
> assistant Claude (Anthropic); every change is reviewed and tested in the game
> by the developer. The FIS contains no AI system, sends no data to any AI
> service, and what it shows is not AI-generated. Details:
> [../AI_TRANSPARENCY.md](../AI_TRANSPARENCY.md)

A browser-based companion to the SHBOXSEARCH plugin: a second screen, a tablet
or a phone shows your ship, your system, your survey and your way through the
galaxy while you fly. It ships inside the plugin folder and uses the plugin's
own database and maths.

**It only reads.** The plugin database (opened read-only), the game's journal
and its state files (`Status.json`, `NavRoute.json`, `ModulesInfo.json`,
`Cargo.json`, ...). It sends nothing to the game and automates nothing. It asks
a service on the internet only on your click:
*online* at a favourite carrier - where someone last reported it, at most once
per carrier every six hours - and *find carriers near me* - the carriers
within 100 ly of you, at most once a day per region of space (the same
request reaches 5000 ly for a rescue list, see below; SHIP › QRH asks it
too) - and, in CARRIER › JUMP PLAN, *known carriers in the target*. Each is
one request to Spansh, through the plugin's polite gateway (pacing, the daily cap
shared with the plugin, the plugin's *offline* switch).

The FIS itself is under the Mozilla Public License 2.0 like the plugin
(`LICENSE` in the plugin folder).

**Contents:** [Start](#start) · [Views](#views) ·
[Third-party parts](#third-party-parts) ·
[Notes on what the files allow](#notes-on-what-the-files-allow) ·
[History](#history) · [For developers](#for-developers)

## Start

You need **Python 3.11 or newer** (python.org; the FIS says so and stops on
an older one). EDMC's built-in Python cannot run the FIS. The start scripts
look for the `py` launcher first, then a python.org install, then `python`.

Double-click **`start_fis.bat`** in `SHBOXSEARCH\FIS`. The first start asks a
few questions in the console, once:

* language (English / Deutsch - the browser can switch any time, footer EN | DE)
* who may open the FIS: only this PC, or also devices in your home network
* open the browser when the FIS starts
* port (default 8770); whether the plugin database and journal folder are found

The answers are kept in `fis.ini` next to `start_fis.bat`. Change them on the
**settings page** - the gear at the bottom of the FIS, on the game PC only
(default language, open the browser at start, home network with the address
for your tablet) - or with **`fis_settings.bat`** (which can also add the
firewall rule). No command-line parameters needed.

Or from EDMC: *File > Settings > SHBOXSEARCH*, tab **FIS** -
**start FIS**, **open in browser**, and the tick **start the FIS together with
EDMC** (off by default; the console window then opens minimised, a few seconds
after EDMC). The FIS keeps running when EDMC closes; the next EDMC start sees
it running and leaves it alone.

Updating: replace the plugin folder's files with the new release as usual
(do not delete the folder) - `fis.ini` and the plugin database stay.

### Home network (tablet, second PC, phone)

Choose "this PC and devices in the home network" in the first-start questions.

* A random **access token** is created and kept in `fis.ini`. Each other device
  needs it once (the address with `?token=...`); afterwards a cookie remembers
  it for 30 days. This PC itself opens the FIS without the token, as before.
* What the token does **not** do: the FIS speaks plain HTTP, so in the home
  network the pages and the token travel unencrypted - use it only in a home
  network you trust, never on a public or shared Wi-Fi. The address with
  `?token=...` stays in that device's browser history. When a device is lost
  or passed on, press **New access token** on the settings page.
* At every start the console prints the addresses of this PC, e.g.
  `http://192.168.1.20:8770/?token=...`. The footer in the browser shows the
  address (never the token).
* The **settings page** (on the game PC) shows the addresses with a **QR
  code** next to them - point the tablet camera at it instead of typing the
  token. Only the game PC gets the QR code; other devices are refused.
  **New access token** there locks out every device with the old one.
* Devices in the home network are braked: at most 120 data requests in 10 s
  (the page's own files apart, up to 1000, so several windows can reload at once),
  and after 20 wrong tokens in 10 minutes nothing for 10 minutes. The game
  PC itself is never braked.
* **Firewall:** the FIS checks - read only - whether an enabled Windows
  Firewall rule allows TCP on its port (any rule, whatever its name). If not, it
  asks **once** whether to create the rule "SHBOX FIS": only with your yes,
  through Windows' own admin prompt (UAC), limited to the FIS port, the
  *private* profile and the *local subnet*. A "no" is remembered;
  `fis_settings.bat` asks again.

### Screens

The layout follows the window: **desktop**, **tablet** (e.g. 10", portrait or
landscape) or **phone**. Pick it by hand in the footer if you like. Every view
also opens **on its own** (button ⧉, or the address `/?solo=ship`) - without
header and footer, for a second screen or a tablet. **⛶** or key **F** goes
full screen (browsers allow that only after a click or key press). On an iPad
or iPhone, "Add to Home Screen" opens the FIS without browser bars.

On the game PC the FIS can also be **installed as an app** (Chrome, Edge):
settings page → APP → *install as app*, or the browser menu. It then opens in
its own window with a taskbar icon. Nothing is stored offline - the FIS
service has to run as usual, and an update shows at the next start. Browsers
offer this only on the PC itself (localhost), not over the home network.

While you fight, the status bar says so - from Status.json and the journal:
**READY · ANALYSIS** (amber: hardpoints out with the HUD in analysis mode -
the scanners are out, not the weapons), **COMBAT MODE** (red outline:
hardpoints out with the HUD in combat mode) or **COMBAT** (red, blinking:
under attack, shields down, hull hit, interdiction - whatever the HUD); it
calms down by itself 30 s after the last hit.

### Your key bindings (optional)

The settings page has *Show my key bindings in SHIP* (off by default). While
it is on, SHIP has a block CONTROLS with the keys for what an explorer
reaches for - jump, FSS, HUD mode, fire groups, hardpoints, gear, scoop,
lights, maps, the SRV and on foot the genetic sampler and the composition
scanner - read from the game's own files in `Options\Bindings` (the preset
in use per part, read only, never written) - and the active fire group from
`Status.json`. What is in a fire group is in no game file the FIS reads.
A preset that comes with the game keeps its bindings in the game folder,
which the FIS does not read; the block says so.

### The EDDiscovery archive (optional)

The journals on disk are rarely the whole story: a new PC, a cleaned
folder or a rewritten journal, and the years before are gone - but
EDDiscovery keeps every journal line it ever read in its user database,
`EDDUser.sqlite`. The settings page has *Learn from the EDDiscovery
archive* (off by default). While it is on, the FIS reads those lines once
in the background (a few seconds; again at most hourly while EDDiscovery
adds to the file) and adds what the journals on disk do not have: the
same moment and event counts once. STATISTICS, GAIN / LOSS, TRADE,
MINING and the learnt models then reach back as far as EDDiscovery does.
The bio rates (STATISTICS) add the landable planets the plugin database
does not have (scans since Odyssey, when FSS signals began), and the
species per Brain Trees signal the archive's codex entries and analyses.

* The file is found beside the `EDDSystem.sqlite` the plugin is set to, or
  in EDDiscovery's own folder (`%LOCALAPPDATA%\EDDiscovery`).
* It is opened read only and never written. Only the journal lines are
  read, and of EDDiscovery's commanders only id and name - the EDSM API
  key stored in the same file is never read.
* Every line counts for the commander its own login names; lines of a
  commander that never logged in there are left out. As everywhere in
  the FIS, statistics count for the active commander only.
* Events that only matter live (signals, cargo, damage, market lists)
  are not taken; of the body signals only the biological count is kept,
  of the codex only the biological entries. Nothing is copied, stored or sent: the events stay in
  the FIS's memory. Switching it off drops them at once.
* The settings page says how many older events were added and since when.

EDDiscovery is Apache-2.0 software by the EDDiscovery Team; no part of it
ships with the FIS, only its file is read.

### Unsold data: your own limits

SHIP calls losing your unsold data a low, moderate or high risk and, from a
certain amount, advises to sell. The limits are a matter of taste: the
settings page (game PC) has **UNSOLD DATA** - risk moderate from (default
50 M Cr), high from (100 M Cr), advise selling from (50 M Cr) or from this
many systems (100). **Defaults** puts the developer's values back. Systems
you discovered first and species with the first-footfall bonus make the risk
at least moderate whatever their value. Stored in `fis.ini` (`unsold_*`).

### Surface map (PLANET)

PLANET has two views. **3D** shows the whole body as a globe with your points
on it, in layers you switch: settlements and pads, landings, biology, codex,
mining and data, ship and SRV, screenshots. **2D** is the close map. **Auto**
(the default) picks by altitude: 3D above 8 km, 2D below 5 km and on the
ground; in between the view stays as it is. A browser without WebGL keeps the
2D map.

The map of the body you are on follows you while you drive or walk
(**Follow**, on by default). Switched off, the ground stays still and your
marker moves across it; dragging the map switches it off too. **Me**,
**Ship** and **SRV** centre on you, the landed ship and the parked SRV -
the last two appear only when their position is known. A ship that dropped
the Rhino in a hover waits there (*SHIP HOVERING 1240 m · leaves at 2.1 km*); once
it has flown off (the SRV went too far, or the ship was sent away) it shows
as *SHIP AWAY · 12 min ago · flew off - recall it* until you are aboard again.
Double-click resets the view.

### Ground mining (Rhino)

Out in the SRV Rhino, MINING and PLANET show the rig being collected, the
Rhino's hold (72 t) and the ship's: when the Rhino docks its load goes
into the ship, so what still fits is the smaller of the Rhino's free room
and what the ship has free with the Rhino's load aboard. The cockpit
overlay shows the same block below the compass.

### Cockpit

For extra screens on the game PC: the settings page has **COCKPIT** - a list
of windows, each with a view, a screen, position, size and zoom, stored in
this browser. **open cockpit** opens them all at once, each without the window
control; **close cockpit** closes them again. Chrome and Edge place windows on
another screen after **detect screens** (the browser asks once whether the
page may manage windows); other browsers open them on this screen. If some
stay closed, allow pop-ups for the FIS page and click again.

### Themes

The footer picks a theme for this browser (the tablet and the PC can differ):
*standard*, *Federation classic* (warm console colours, rounded panels and
pill bars), *Federation bridge* (near-black glass, lavender frames with rounded
caps, flat and without glow), *Belt industrial* (worn metal, teal and brass, notched plates with
rivets and hazard stripes), *Station era* (blue consoles, phosphor glow and a
fine grid) and *Next* with an accent colour of your own. A theme repaints the
interface only - stars and planets keep their real colours. Changing it
reloads the page, and every other FIS window open in the same browser with it.

### Display links and OBS

The settings page (game PC) has **DISPLAY LINKS**: pick a view, tick **OBS
browser source** (transparent background, no scanlines, no window control)
or **without the window control** (a wall screen), choose the size (75-200 %)
and copy or open the address. In OBS: *Sources → + → Browser*, paste the
address, set width and height. With the home network on, the address
contains the access token - keep it out of the stream picture.

### Cockpit displays (tablet, own screen)

Optional add-on pages for dedicated screens - a tablet beside the
HOTAS, a small second monitor, an old phone. They are **off** until you
switch them on in SETTINGS › COCKPIT DISPLAYS on the game PC, never open by
themselves and are no tab: the FIS tabs stay as they are.

Pages: **TASKS** (the checklist of this system: FSS, DSS, bodies, panel
sweep, next jump, with what each step is worth), **NEXT JUMP** (with the
checks before the jump: fuel, scoop star, carrier, tritium), **FUEL &
SAFETY**, **FLIGHT PLAN** (the sphere and the time left), **DEBRIEF** (one
line per system, the session's tally, and at most one hint about the
profile), **EMERGENCY** (the open emergency lists), **LAMPS**, **TARGET** (the
ship, station or jump you target), **PLANET CLOSE**, **MINING**, **SYSTEM** (in
3D on devices with WebGL), **LANDING PAD** and **APPROACH**. **OVERVIEW** shows
all pages of the display as tiles.

Each display has a ring of pages: the buttons along the edge, a swipe, or
the arrow keys switch them. A page that matters calls itself up, like an
airliner's system display: a warning (hull, FSD, ship lost) on the main
display, a caution (heat, fuel, unsold data above your threshold) and an
advisory (arrival, a new target, sphere done, session over) on a side
display if there is one. **CLR** (or Esc) acknowledges and goes back; a chip
at the edge stays until the cause is over, and it comes back only when it
gets worse. An advisory waits until the display was left alone for 10 s.
Nothing blinks and nothing makes a sound.

The display also turns to the page that fits the situation: LANDING PAD while
a pad is granted, LAMPS on a caution or a warning, APPROACH, PLANET CLOSE near
the ground, MINING, NEXT JUMP after a new target, TARGET. In a fight it goes to
TARGET for the ship you locked and stays put otherwise. This is on at the game
PC; for devices in the home network switch on *Situation pages on devices over
the home network* in SETTINGS. A display with a fixed page never turns, and
**⚙** switches it per display.

The settings page lists ready links (main display, side display, single
pages). For a tablet, switch on the home network first: the links then
carry its address with the token, and **QR** shows each one as a code for
the tablet camera. On the game PC, SETTINGS › COCKPIT can open a cockpit
display in its own window on another screen (view COCKPIT DISPLAY, with
the pages to show). Its ready sets: the main display, the side display
(next jump · fuel · emergency), single pages (each a fixed page, since
5.4.0 also lamps, target and planet close) and target · lamps · planet
close (switch by hand) - a fixed page of three the commander turns like an
MFD, never switched by itself. The **⚙** button on a display sets its own ring, its role (main,
side or fixed page - a fixed page is never taken over), whether advisories
switch pages, page turning (off by default) and keeping the screen awake
(while the page is in front; a tablet in the home network may ask for one tap).
This is kept in the device's browser,
nothing is stored on the PC.

### Files

```
start_fis.bat      start (first start asks, then remembers)
fis_settings.bat   change the settings
fis.ini.example    every setting, explained
fis/               the server (Python standard library only)
web/               the pages (no build step)
tests/             python -m unittest discover -s tests -t .  (not needed to run)
```

Settings beyond the questions (all optional) are listed in `fis.ini.example`.

At every start the FIS checks the plugin's files against
`SHBOXSEARCH.manifest` (4.12, `fis/files.py` with the plugin's
`integrity.py`): what is missing or damaged is printed in the FIS window
in English and German, and every page shows a red banner until the plugin
folder is copied from the release ZIP again.

## Views

| Key | View | What it shows |
|---|---|---|
| 1 | **BRIEFING** | the jump target: distance, star and scoopable, its codex region (and *new region* when the jump leaves yours), whether any database knows it - *in no database* only where a source was asked, *inhabited* or *not checked* otherwise -, what the neighbours in its boxel held, fuel after the jump, open boxel candidates, the plotted route, the chance of a find and of valuable bio, the target's factions with your standing and its last known security; *NAME ONLY* where Spansh knows the name but no body; the panel sweep - *Panel checked*, or why none is needed here and where the next one pays; without a target the three best next hops and the nearest fuel stop; *carriers here*: your own carrier and your favourites last known in this system, with source and age |
| 2 | **SYSTEM** | the current system in 3D at its Kepler positions, seen like the game's own system map; *Overview* shows every body at once, *3D globe* on a planet or moon opens it in PLANET and comes back; the course line in the plugin's order with leg times, your last position fix, biology per body, points of interest from your own journals (stations, settlements with a ⌂ on their body, fleet carriers seen there - the latest eight, with *dockable* or *friends/squadron only* where their access is known, those that refuse you left out -, nav beacons); stations you docked at also in the map beside the body whose distance from the star matches theirs (the game names no parent body; with no match they stay in the list); your own carrier always where the game says it parks, your favourite carriers as long as their newest known position - your journal or the Spansh lookup - is this system (beside their body, else beside the main star), other carriers for a day after docking; *nav beacon scanned - all bodies known*; **Positions: scan time | now** (5.3) in the bar - *now* by default once the orbit model hits 90 %; a *Works well with* line (GRAVITAS, ORRERY) at the foot |
| 3 | **PLANET INFO** | SITUATION SCAN - the body as a turning globe with your known points, its figures around it; a ring has a data sheet of its own; datasheet of a body: gravity, temperature, atmosphere, volcanism, materials, rings and hotspots, signals, species, genus forecast; opens on the body of your last fix; under each ring what your prospected rocks held there and what rocks of rings like it held at such hotspots, your tonnes per hour there and what to expect at its hotspots; GROUND MINING: what your Rhino rigs yielded here and on bodies of the same class, tonnes per rig and rigs per hour |
| 4 | **PLANET** | the body as a 3D globe with your points in layers, close to the ground the flat map (see [Surface map](#surface-map-planet)); the surface of a body: your track (ship, SRV, on foot), finds, colony circles for exobiology sampling, where the SRV is parked or the ship waits, Rhino mining rigs (Rig 1, 2 ... per launch, with tonnes); APPROACH - the descent profile to a targeted settlement you visited before as an instrument approach (one 30-degree path through the glide, where your glide will end, 15 to 55 degrees direct after it, then the speed that fits; glide slope and localizer scales, a speed tape, the approach from the side, the corridor and a course line on the map); the landing pads learnt from own dockings at ground stations |
| 5 | **GALAXY** | your flight path through the galaxy over time, the carrier's path and where it is now (with a pending jump), the plugin's plot suggestion as a corridor (where a route would run through the most boxels never probed - plotting stays yours), survey spheres with the status of every boxel, visited systems, notable finds; flat map or 3D with a replay of the flight path; starts on your system, a click moves the focus, a double click (or *details*) opens the system in SYSTEM, with the way back; the layers are switched under the map; **NEXT HOP** - the systems within one jump, the best chance of a find first, the best five numbered on the map; **STAR CHART NEARBY** (3D, off until switched on) - the known systems around you by star class, visited or known by name only, the gaps and the boxels never checked, and *room* puts the camera into your ship; the focus names the codex region of a known system; *copy name* copies the focused system for the game's galaxy map (on a tablet over the home network the browser may refuse the clipboard - then the name shows selected, to copy by hand); **WAYFINDER (experimental)** - where the galaxy map shows systems as permit-locked and selects nothing: choose a goal (a system on the map, your carrier, or out of the region) and switch it on; NEXT HOP, the fuel stop and the overlay then work within the cockpit's NAV panel range, and it goes off by itself at the goal. It relies on the NAV panel and on regions where the galaxy map is blocked. Your own permit marks ("the galaxy map shows permit here", for a system or its sector; also "Report as permit locked" in the BRIEFING) shade the map and can be copied as a list for a bug report - nothing is sent |
| 6 | **ATLAS** | everything found, by kind - ring hotspots, body signals, materials picked up, finds on the ground, bio signals - nearest first, within a chosen distance, with a map AROUND YOU; a ring where the material is only a by-catch of another hotspot is faint and marked as no hotspot; SYSTEMS lists the survey sphere by state (not visited, visited, surveyed, known to no online source, checked and not existing) and exports it as CSV or JSON |
| 7 | **SHIP** | the status panel (warning / caution / advisory lamps) over six sub-tabs: **LIVE** - schematic cutaway in a hull drawn for the landing pad size and the task, with the modules beside it; SHIP TASK - how well the fitting serves six tasks, with the reasons and what is missing; target, landing pad, the hold; **FLIGHT ENGINEER** - power by priority, modules with integrity and ammunition next to the damage and function report; **RISK** - unsold data with a risk level (low / moderate from 50 M / high from 100 M Cr - your own limits on the settings page, **UNSOLD DATA**), first discoveries and first-footfall species named apart; data lost with the ship to redo (with more than ten systems a LOST DATA list: copy a name, hide systems, items or everything beyond 100-1000 ly from the list), the hazard log; **SYNTHESIS** with JUMPONIUM, **MATERIALS**, **QRH**; **LANDING PAD (experimental)** - from docking granted until you are down: the pad number large and where it lies, in a starport as a clock face seen from the entrance (front, middle, back), on fleet carriers, squadron carriers and colonisation ships as the deck from above; outposts the number alone; on the ground "no fixed pad layout here - the approach leads" (layouts from LandingPad by bgol, GPL) |
| | **VEHICLE** | the SRV or Nomad out now, or the last trip: edition, state, its own tank and use (against the full tank once a refuel synthesis showed its size), cargo and refined tonnes, position and heading with distance and direction to the ship, switches, bio scans and landings; SYNTHESIS: refuel, ammunition and repair per tier as you made them (learnt from your own synthesis, nothing copied), with how often each can still be made from the materials on board and what limits it |
| 8 | **CARRIER** | sub-tabs MY CARRIER, JUMP PLAN (the carrier's route jump by jump with tritium and time), CARRIER TRADE, EQUIPMENT (what is stored, with a TARGET BUILD from a Coriolis export) and KNOWN CARRIERS; your fleet carrier as a ship's sheet: position and jumps, tritium and range (with the tritium in your ship and - from EDMC's Frontier data - in the carrier's hold, what you mined and the trip to your route's end), hold with its goods, finances, services - and the air wing: every ship in the hangar with role ratings (combat, mining, transport, exploration, passengers, search and rescue); docked at someone else's carrier: what its market buys (what you carry first, tritium next) and sells, from the market you opened; **known carriers** - also without a carrier of your own: the carriers you docked at, started a mission or community goal from, rode along with or saw in the FSS, with their last known system, how old that is and how far from you, what you started there and what their market bought when you last opened it. Mark the ones you want to find again with ☆ (and a note); favourites come first, get a ★ in SYSTEM's points of interest and on the GALAXY map. With a carrier of your own the known carriers have a tab of their own; each shows whether you may dock, the services it offered when you docked, its last market to unfold (with its date), the system name to copy - and *open system* when the plugin database knows that system's bodies; a click on a known carrier's name opens its **CARRIER TRADE** page as a tab of its own (5.4): its profile (last known system and how it is known, docking access, services, landing pads, distance from the arrival star, your visits), the last market you opened there - what it buys, with what you carry marked green, and what it sells - and your own sales and purchases there, newest first, with totals and the profit where the game knew what you paid; only what your own journals say, nothing is asked online |
| 9 | **MINING** | everything about mining, tritium first, in three sub-tabs LIVE, HISTORY and PLACES; LIMPET LOAD - how many limpets each ship should take so that the hold comes back full and the limpets are used up, learnt per hull and for a field you mined before, and while you mine the balance says whether that will work out; the session (yield per hour, limpets, best and last rock), tritium for the carrier (tank, in your ship, mined, delivered), the best hotspots for you (nearby hotspots ranked by your own tonnes per hour), ring hotspots near you, mining ships, goods with what selling them earned against the carrier's upkeep, every session so far |
| 0 | **STATISTICS** | nine sub-tabs: OVERVIEW, HISTORY, RATES & TIMES, LEARNING STATUS, RECORDS & ATLAS, ENGINEERING, TRIP REPORT, CMDR STATUS (your crime record), COLONISATION; COLONISATION (5.3): systems you scanned that would make good colonies, with the reasons; the game's own record of you (written at every login): ranks with progress, exploration, exobiology, mining, the carrier, wealth and time played - with the growth over 24 h, 7, 30 or 90 days; *learning status*: how many rocks, mining runs, rigs and analysed bodies the FIS has learnt from, and where it is still thin - with *Orbit model hits* (5.3): the Kepler orbits carried to every later scan of a body; *time per system* (5.0): how long each system took and on what (maps, species, landings), against the plugin's first route estimate after your FSS (kept from 5.0 on) |
| | **ENGINEERS** | per module of your ship which engineer can roll it further, the pinned blueprints, the shortest trip to the workshops |
| | **LEDGER** | gain and loss like a company's books: OVERVIEW, INCOME STATEMENT, BALANCE SHEET, SEGMENTS, OUTLOOK, DAILY P&L |
| | **TRADE** | your own prices against the galactic mean, from the markets you opened |
| | **CG** | the community goals you joined |

The tabs come in five groups in the order of a flight: FLIGHT, SHIP, WORK, MONEY, LOG.
Planet, system, galaxy: the same place at three scales. Addresses work with the
names too (`/#system`, `/#planetinfo`, `/#stats`).

**Where a value comes from.** Each block names its source in its title bar; a click opens the
explanation. The same line stands at the foot of each page ("This page:"), under each cockpit
display page ("Source:") and as the tooltip of the ship bar's labels:

| Label | What it means |
|---|---|
| LIVE | `Status.json` - the game rewrites it about once a second while you fly; the FIS reads it twice a second (fuel, flags, position, pips, fire group, balance, legal state) |
| EVENTS | journal events, named in the explanation - between two of them the value stays as it was |
| JOURNALS | counted from all your journals, read again at most every 20 s while the page is shown |
| DATABASE | the plugin's database: your scans and visits |
| FILE | a file the game writes beside the journal (`Cargo.json`, `ModulesInfo.json`, `ShipLocker.json`, `FCMaterials.json`, your key bindings) - read when the page asks |
| cAPI | Frontier's companion API through EDMC - at most every 15 minutes |

The hull is never live: `Status.json` has no hull, and in a fight the game often writes no `HullDamage`.
SHIP therefore shows the time of the hull value - from the Loadout, a hull damage or a repair - and a
"?" once shields fell or limpets flew since then.

### Screenshots

Demo data, retaken for 5.6: a copy of real journals and a real plugin
database, with commander, ships and carrier renamed DEMO, the current area,
the carrier's position and the surface tracks removed and the balances
shifted; the commander sits in the Col 132 sector. The pages that need a
situation (threat, landing pad, target build, fuel plan, approach, the globe
in PLANET) come from small invented fixtures, named "Testsys", "Fixture Hub"
and "Fixture Camp"; the target build and the fuel plan are still the pictures
of 5.4. 1600 × 900, English, theme standard.

#### New in 5.6

**GALAXY, STAR CHART NEARBY** - the known systems around your ship in 3D, by star class.

![GALAXY, STAR CHART NEARBY](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo56_star_chart.png)

**GALAXY, room** - the same star chart seen from the cockpit; drag to look around.

![GALAXY, room](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo56_room.png)

**BRIEFING without a target** - the three best next hops with their chance, and the name to copy.

![BRIEFING without a target](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo56_next_hops.png)

#### New in 5.3 and 5.4

**Threat warning (cockpit display)** - an attack under way: NPC or player, your shields and hull, the help to expect, a rough danger estimate.

![Threat warning (cockpit display)](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_threat_display.png)

**SHIP › RISK › HAZARD LOG** - the warning in the status bar and one line per attack: escaped, damage with the repair cost, attacker destroyed, or ship destroyed.

![SHIP › RISK › HAZARD LOG](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_threat_ship.png)

**Cockpit display, PLANET CLOSE** - an MFD page for a tablet or a phone that comes up by itself when you land - here with the colony range of each species.

![Cockpit display, PLANET CLOSE](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_display.png)

**Cockpit display, LANDING PAD** - from docking granted until you are down: the pad number, its clock position and row.

![Cockpit display, LANDING PAD](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_landing_pad.png)

**PLANET with an approach** - a settlement you know as the target, after the game's glide and too fast: the speed tape with the speed that fits in magenta (`slow to ~129 m/s`), glide slope and localizer, the path from the side with the corridor, and the learnt pads on the map.

![PLANET with an approach](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_approach.png)

**Cockpit display, APPROACH** - the same approach as an MFD page for a tablet or a phone; it comes up by itself during an approach.

![Cockpit display, APPROACH](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_approach_display.png)

**BRIEFING with a fuel plan** - where the plotted route runs out of fuel, and which jumps go to stars you cannot scoop.

![BRIEFING with a fuel plan](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_fuel_plan.png)

**CARRIER › EQUIPMENT › TARGET BUILD** - a Coriolis export as the target of your ship: what fits, what is missing, the engineering and materials still open.

![CARRIER › EQUIPMENT › TARGET BUILD](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_target_build.png)

**CARRIER › AIR WING role check** - per ship and role what is fitted and what is missing - required, recommended, useful - and where the missing module is.

![CARRIER › AIR WING role check](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_role_check.png)

**CARRIER › JUMP PLAN** - your carrier's route jump by jump, with tritium and the time per jump.

![CARRIER › JUMP PLAN](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_jump_plan.png)

**LEDGER › DAILY P&L** - every income and expense per UTC day; the month calendar coloured by the day's balance.

![LEDGER › DAILY P&L](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_daily_pnl.png)

**ENGINEERS** - per module which engineer can roll it further, the shortest trip to the workshops, and a card per engineer with everything they did for you: each blueprint with its grade and rolls, the pin, the experimental effects.

![ENGINEERS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_engineers.png)

**STATISTICS › CMDR STATUS** - your legal state, crime record, smuggling and what the game's 4.5 update changed.

![STATISTICS › CMDR STATUS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_cmdr_status.png)

**STATISTICS › COLONISATION** - systems you scanned that would make good colonies, with the reasons.

![STATISTICS › COLONISATION](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_colonisation.png)

**STATISTICS › LEARNING STATUS** - every learnt model with its reality check: fuel, times, values, orbits.

![STATISTICS › LEARNING STATUS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_learning.png)

**MINING › PLACES** - the chance of a good field before you mine there.

![MINING › PLACES](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo54_mining_places.png)

#### New in 5.1

**MINING › HISTORY** - every mining field rated (purity, prospectors per good rock, by-catch).

![MINING › HISTORY](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_mining_history.png)

**CARRIER › EQUIPMENT** - every module in storage, where it is, what it fits.

![CARRIER › EQUIPMENT](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_equipment.png)

**SHIP › MATERIALS** - everything collected, with the count.

![SHIP › MATERIALS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_materials.png)

**STATISTICS › RECORDS & ATLAS** - records, the codex regions, stars and worlds, ships compared, the bio catalogue.

![STATISTICS › RECORDS & ATLAS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_records_atlas.png)

**STATISTICS › HISTORY** - travel per day, week and month, and PLAY PATTERNS: when you play, weekday by hour.

![STATISTICS › HISTORY](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_play_patterns.png)

**STATISTICS › ENGINEERING** - the engineers' crafts and grades, and the materials flow.

![STATISTICS › ENGINEERING](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_engineering.png)

**STATISTICS › TRIP REPORT** - pick a span: the way, the finds, the money, the route as a map; printable.

![STATISTICS › TRIP REPORT](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo51_trip_report.png)

#### Every page, in the order of the tabs

**BRIEFING** - the next target and the sphere ahead: what is left, the chance of a find, the time and value still to come.

![BRIEFING](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_briefing.png)

**PLANET** - the body as a globe with your points on it, its size beside other bodies, and the approach to a settlement; close to the ground the flat map takes over.

![PLANET](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_planet.png)

**SYSTEM** - the system in 3D with Kepler orbits, flight plan legs, bio and first-footfall marks, and a rule-based system report.

![SYSTEM](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_system.png)

**GALAXY** - the survey sphere and its boxels, flight path, known systems, the next hops numbered on the map, the layers under it; the focus panel and flight log on the right.

![GALAXY](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_galaxy.png)

**PLANET INFO** - the situation scan with the turning globe, science report, atmosphere and surface, biology of the selected body.

![PLANET INFO](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_planetinfo.png)

**ATLAS** - signals, rings, materials and finds of every known body, nearest first, with a top view around you.

![ATLAS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_atlas.png)

**SHIP** - the annunciator from `Status.json`, the cutaway with its modules, the task the ship is fitted for, target and logistics.

![SHIP](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_ship.png)

**VEHICLE** - SRV, Nomad and Scarab: tanks, cargo, synthesis.

![VEHICLE](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_vehicle.png)

**CARRIER** - your fleet carrier: position, tritium and range with the time per jump, jump plan, carrier trade, known carriers.

![CARRIER](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_carrier.png)

**MINING** - rocks, tonnes and limpets, learnt from your own runs.

![MINING](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_mining.png)

**STATISTICS** - overview, history, rates and times, and the learning status with the reality check of every model.

![STATISTICS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_statistics.png)

**LEDGER** - gain and loss like a business statement: segments, balance, outlook.

![LEDGER](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_ledger.png)

**TRADE** - commodity trades against the galactic mean.

![TRADE](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_trade.png)

**CG** - the community goals you joined: tier, contribution, time left (5.3).

**SETTINGS** - three pages: GENERAL (language, unsold-data limits), DEVICES (home network with QR, display links, the app), COCKPIT.

![SETTINGS](https://raw.githubusercontent.com/Shodanki/EDMC_BOXSEARCH/main/FIS/docs/screenshots/demo_settings.png)

## Third-party parts

The 3D library Three.js (0.170.0, MIT) ships with it in `web/vendor/three` -
licence and origin in `SOURCE.md` there - so the 3D views work offline too. The
QR code on the settings page is drawn with Project Nayuki's QR Code generator
(`fis/vendor/qrcodegen.py`, MIT, licence header kept - origin in
`fis/vendor/SOURCE.md`). The codex regions come from the plugin's
`regionmap` folder (Ben Peddell's region map, MIT).

The FIS reads the game's own journal and state files and, from EDMC's
Frontier data (Companion API), what the journal does not say about your
carrier; Spansh is asked only on your click (*online*, *find carriers near me*, *known carriers in the target* - above). All
third-party parts of the project, and Frontier's data:
[Third-party parts](../README.md#third-party-parts) in the plugin README.

## Notes on what the files allow

* Module integrity and ammunition are written by the game at login, docking
  and outfitting - the SHIP view shows them with that time, not live in combat.
  Shield strength and heat in percent are not in the files.
* The cutaway is a schematic: the game names slots, not their positions on the
  hull.
* Ship fittings are known for ships flown since your journals begin.
* The carrier's tritium use per jump is computed with a formula fitted on
  real jumps (within 1 t). Tritium in the carrier's hold and the exact weekly
  upkeep come from EDMC's Frontier data (Companion API) once EDMC has fetched
  it; without it the weekly cost is an estimate from the balance over time.
* The live link watches itself: if the game writes its journal anew under the
  same name (seen after a lost connection), the FIS reads the new file from
  its start; a reader that stopped is started again; a page whose connection
  went silent (tablet asleep, Wi-Fi) reconnects within about 40 seconds.
* The route uses the same filters as the plugin (read from EDMC's settings).
* If one journal folder holds several commanders, the FIS shows the one who
  logged in last - with their own exploration (visited, scanned, mapped,
  species); survey and GALAXY count for the main commander (settings). What
  rings and planets yield (prospecting, mining runs, Rhino rigs, the bio
  model) is learnt from all of them together.
* What the FIS learns is counting, averages and ranges from your own data -
  a value resting on few rocks, runs or rigs is marked as thin.
* Known carriers come from your own journals - a carrier's position is
  where *you* last saw it, unless you click *online* at a favourite (one
  Spansh request, shown with its date). *Find carriers near me* lists the
  carriers Spansh knows within 100 ly - callsign, system, distance, who may
  dock, services, when it was reported; a carrier starred there keeps that
  position without a second request. It is a rescue anchor too: the one
  request reaches 5000 ly; with nothing within 100 ly it shows the three
  nearest carriers anyone may dock at that repair - Vista Genomics and
  Universal Cartographics first. With none at all it points to Spansh and
  Inara. Favourites,
  notes and the last market of each visited carrier are kept per commander
  in `favourites.json` next to `fis.ini` (personal - keep it out of anything
  you share), and with them where Spansh placed the carriers *find carriers
  near me* showed - KNOWN CARRIERS lists those too. A position not seen for
  90 days is stale: such a carrier leaves the list; a favourite stays, its
  position marked outdated. Starring works from the tablet too (with the
  home-network token); the settings stay on the game PC.
* Entries you hide from the list of data lost with the ship are kept per
  commander in `lost_hidden.json` next to `fis.ini` - like `favourites.json`
  keep it when you update.
* A vehicle's tank size is in no game file. Right after a refuel synthesis
  the tank is full, so the FIS takes that reading as the size of this vehicle
  type and keeps it in `vehicle_tanks.json` next to `fis.ini` - keep it too.

## History

The FIS arrived with SHBOXSEARCH 4.4. What changed in each version - the
FIS under *SHBOX FIS* in every chapter - is in the plugin README,
[Version history](../README.md#version-history).

## For developers

`python -m fis --help` lists parameters for development (`--db`, `--journal`,
`--port`, `--no-setup` ...). `/api/health` reports the state of database,
journal, live connections and the watchdog (reader alive, last poll, journal
rewrites, restarts); `/api/config` the language and home-network
addresses. Tests: `python -m unittest discover -s tests -t .` from this folder.

### Someone else's carrier (5.4.0)

`/api/carriers/visit?cs=<callsign>` - the CARRIER TRADE page of a carrier
of KNOWN CARRIERS, read only from the journals, `favourites.json` and
`Cargo.json`: `callsign`, `name`, `market_id`, `position` (`system`, `ts`,
`how`), `profile` (only what the journals gave: `services`, `pads`,
`dist_ls`, `access`), `visits` (`n`, `first`, `last`), `market` (the last
market opened there, `buys` with `carry`, `sells`, each with `value`) and
`trade` (`rows`, the newest 50 sales and purchases with `profit` where
`AvgPricePaid` was known, and `totals` over all of them). The carrier is
matched by its MarketID, else by its callsign. 400 for a bad callsign, 404
for an unknown carrier or your own.

### Fuel without a fuel scoop (5.4.0)

For a ship without a fuel scoop, two answers carry the fuel plan. The rules
are the plugin's (`refuel.py`); the FIS reads your journals, the plugin's
database and the known carriers, and never asks online. A refuel point is
`{"name", "system", "dist", "pad", "kind", "source", "age_s"}`. `kind` is
`station` or `carrier`, and `source` is `journal` or `Spansh`. `age_s` is
the age in seconds: of the Spansh answer for a Spansh station, else of the
point's own time - the time of the last `Docked` for a journal station or
carrier, the sighting for a Spansh carrier; `null` when unknown.

- `/api/briefing` - `fuel_route.refuel` is the plan of the plotted route.
  It is only there without a fuel scoop, with a route of two jumps or more,
  and with plugin 5.4 or later. Its fields:
  - `jumps` and `ok`;
  - `arrive_t` and `jumps_left_end` (when `ok`);
  - `critical` `{"n", "name", "idx"}`, the first jump that ends below the
    reserve of two full-range jumps;
  - `last_safe` `{"n", "pos", "idx"}`;
  - `stops` `[{"n", "idx", "point", "detour_ly"}]` (at most 3), a refuel
    point within 20 ly of the route before the critical jump; the jump
    `n + 1` leaves its route point, and a stop's `point.dist` is measured
    from that stop's route point (for `back` and `alt` from here);
  - `back`, a refuel point within reach behind you when there is no stop;
  - `one_way`, `alt` (the nearest of the points loaded for the plan - the
    docked-at ones in the box along the route and within reach, the
    journals', the known carriers and the stored online answers - at any
    range) and `rats` (one-way with no point known).

  `n` counts route points from here (0); `idx` is the route index the
  `navroute` entries carry as `n`. A navpoint beside a stop has
  `refuel_stop`. The stored Spansh answers join only when the local points
  give no stop beside the route (one-way, or only a station behind you) -
  the plugin plans the route in the same order.
- `/api/shipstatus` - `emergency` holds the QRH. Without a fuel scoop the scoop
  steps are swapped:
  - `fuel.3n` and `stranded.3n` (check `refuel`) ask for a station or
    carrier with a fitting pad;
  - `fuel.4n` and `stranded.4n` change their wording;
  - the FUEL LOW list ends with `fuel.6n` (check `route`). It answers from
    `fuel_route.refuel` with `ok` (enough fuel, a refuel stop, a station
    behind you), `bad` (one-way, with the best alternative or the Fuel Rats)
    or `open` without a plan, saying why: no route plotted, not on it, fewer
    than 2 jumps ahead, no fuel curve yet, or a plugin older than 5.4.

  `stranded` is true only with no jump left and no such station or carrier
  in reach.

### /api/display - schema v1

The data of the cockpit displays, for the FIS's own view and for devices
we do not build (an e-ink panel, a microcontroller screen, a button box with
a display). Read only, JSON, `GET /api/display`, the same locks as every
page (127.0.0.1, with the home network the token). Updates: listen to
`/api/events` (server-sent events) and fetch again on any event but `ping`.
A change of the schema raises `v`.

Switched off (the default) the answer carries no data:
`{"v": 1, "generated": <unix time>, "available": true, "enabled": false, "settings": {...}}`.

Switched on, besides those:

| key | what |
|---|---|
| `v` | schema version, `"v": 1` |
| `generated` | unix time of the answer |
| `available` | the plugin is new enough (5.3 or later) |
| `enabled` | the displays are switched on |
| `settings` | the task flow's settings as the plugin keeps them (read only) |
| `system` | the current system's name |
| `tasks` | the whole task model (steps, next, emergency lists, chips, plan, risk) |
| `pages` | the pages, in this order: tasks, jump, fuel, flightplan, debrief, nn, lamps, target, surface, mining, system, pad, approach |
| `recommended` | the page with the highest level now (`tasks` when nothing is raised) |
| `situation` | the facts the display picks a page by: `surface`, `gui_focus`, `destination` (`name`, `key`: a body or station in the current system only - a system, picked in the galaxy map or the next one of a route, is none), `ship_locked`, `fsd_target` (`system`, `ts`: the time of the last FSDTarget, unix seconds), `mining`, `lamps_level` (the highest lit lamp: 3 warning, 2 caution, 1 advisory, 0 none), `sys_sig`, `pad` (docking granted with a known pad, until you are down or the permission ends), `approach` (an approach to a known settlement under way, closer than the profile's 200 km; false while a pad is granted), `combat` (a fight now: a stay in a combat zone - from the drop into it until supercruise -, combat music, shot at, or hardpoints out with the combat HUD. Meanwhile the display turns no page by itself but to TARGET for a locked ship, at once: no warning or caution calls its page up - it stays a chip at the edge and comes up after the fight -, a page called up before is released, the page turning pauses) |
| `auto_external` | whether the situation layer and advisories call pages up on other devices (sent even when the displays are off) |

Every page has `id`, `level` (0 normal, 1 advisory, 2 caution, 3 warning),
`causes` (`[{"key", "level"}]` - what raises it; one key per cause wherever
it shows, e.g. `fuel` on `fuel` and on `nn`), `title` (`{"en", "de"}`) and
`lines` - the page as plain English text, `[{"state", "mark", "text"}]`
with `state` one of done ✓, active ▸, open ○, part ◔, na —, warn ▲. A
device that only shows text needs nothing else. Since 5.4.0 a line may also
carry `msg`, the same text as a template the FIS translates: `{"t", "a"}`
(the English template with `{name}` placeholders and its arguments), plus
`"d"` (`{name: decimals}`) for a float argument and `"raw": true` for a name.
`t` filled in with `a` gives exactly `text`. The change only adds a key, so
the schema stays `"v": 1`. The page's own data follows
under its id (`tasks`, `jump`, `fuel`, `plan`, `debrief`, `nn`, `lamps`, and
`jump`, `ship`, `station`, `order` on `target`, `here`, `body`, `heading`,
`near` on `surface`, `pad` on `pad`, `approach` on `approach`); its
texts are templates (`{"t", "a"}`) the FIS translates.

Since 5.4.0 there are more pages. They are added, nothing else changes, so
the schema stays `"v": 1`; a device reads the pages it knows by their `id`.
These pages always have `level` 0 and no `causes`: no warning calls them up.
The commander switches to them, or the situation layer does (see `situation`).

- `lamps` (LAMPS): the SHIP annunciator. `lamps` is
  `[{"key", "level", "on", "probable"}]` in fixed order: every `warning`
  lamp, every `caution` lamp, then the advisories `gear`, `hardpoints`,
  `scoop`, `mass_locked`, `fsd_charging`, `scooping`, `autodock`,
  `sc_assist`. `probable` marks a lamp the FIS only infers (life support).
  A lit `fsd_charging` has `detail`: `jump` (Flags2 bit 19, the hyperdrive)
  or `sc` (supercruise). `autodock` is lit while a docking computer is
  fitted and on and the game plays its docking-computer music (the latest
  Music event, with no Docked, Undocked, LoadGame, Died or Shutdown after
  it); `sc_assist` is Flags2 bit 21. `live` is false until the game has
  written Status.json; then all lamps are dark. The `lines` list only the lit
  lamps, or "All clear.".
- `target` (TARGET): what is selected, in up to three blocks, each `null`
  when there is nothing. `order` lists the blocks that are there, the newest
  selection first; in a fight (`combat` true: a combat zone, combat music, being
  shot at, or the hardpoints out with the combat HUD) the locked ship always first.
  - `jump`: the jump target, with `name`, `ly`, `star_class`, `scoop` and
    `remaining`. It also has what the commander knows of the system:
    `visited`, `visited_ts`, `bodies`, `body_count` and `first` (bodies the
    commander discovered).
  - `ship`: the locked ship as far as it is scanned (`stage` 0-3). `kind` is
    `cmdr` or `npc`. Shield, hull and subsystem health are 0-1. `fines` holds
    the game 4.5 bounties and fines that are not zero, as `[{"key", "value"}]`.
    `age_s` is the seconds since the game wrote the lock or scan - it writes
    shield and hull only then, never live. `side` is `ally` or `enemy` when the
    ship's faction is a side of this system's conflict, as your own last kill
    bond here tells it, or else as an open conflict mission names it. `danger` is the threat warning's attacker rule for it
    (`level` low/medium/high, `why`, `args`: rank, ship size, CMDR or NPC,
    your own shields, and one level more for heavy weapons seen), `null` without
    the plugin. `modules` lists what the commander saw while cycling the ship's
    subsystems - the game names another ship's modules only then, one per
    ShipTargeted, by type and not by slot: `weapons` (`label`, `size` S/M/L/H,
    `mount`, `damage`, `health`), `defence` (chaff, ECM, point defence, heat
    sink, shield booster, shield cell bank) and `core`, and `heavy` when a
    plasma accelerator, rail gun, torpedo or a huge weapon was among them;
    `null` without cycling.
  - `station`: Status.json's destination. Its details come from the
    commander's own docking history only. `known` tells whether there is any.
    `kind` is `station`, `settlement`, `body`, `signal` (with `threat`) or
    `place` (never docked there, with `body_id` when the destination has a
    body), or `construction` (a colonisation construction site). The game
    gives the PARENT body of a site, beacon, signal source or carrier, so
    `body` is that destination's kind only when the names agree; a `place` or
    `construction` with a known parent has its name in `body` ("place at"). A
    drop at the destination with a MarketID makes it a station even when the
    commander never docked there: `known` false, `market_id`, and `type` from
    the signals the FSS found here. A station or carrier the FSS found here
    under that exact name is a station as well (a carrier's name carries no
    type: `FleetCarrier`, `SquadronCarrier`); a name ending in a carrier
    callsign (`XXX-XXX`) without such a signal is a `place` with `type`
    `carrier` ("carrier?"). `last_docked` is a unix time. `pad` is the landing
    pad granted, as the SHIP view has it. `threat` comes from the drop at the
    destination after it was picked; before the drop, from the signal sources
    of that type found since the arrival, and only when they all agree. The
    time of the pick is kept while the FIS runs: after a FIS restart the
    destination counts as just picked. Every USS is named "Unidentified signal
    source"; its type is only in the destination's key (`$USS_<Type>;`), so a
    USS is a `signal` with `uss`, that type, when the FIS has a word for it,
    and its threat is found by the key and the type the FSS saw under it.
  - `missions`: your open conflict missions, `null` without any - `name`,
    `for` (the faction that gave it), `against` (its target faction),
    `kills`, `expiry`, and `done` once the game redirected it to where it is
    handed in (`station`, `system`). They come from the journal: accepted,
    redirected, completed, abandoned or failed, the login's mission list.
- `surface` (PLANET CLOSE): `here` is true on or near a body (Status.json
  has its name and a latitude); then `body` (as PLANET names it), `heading`
  and `near`, the nearest open bio mark: the closest earlier sample of a
  species not analysed yet, as `{"species", "samples", "dist_m", "bearing",
  "range_m", "ok"}` (`ok`: far enough for the next sample), or `null`. The
  map is not in the page: the FIS's own display draws it from
  `/api/surface`, the answer FIS PLANET draws, close up (1 km across a small
  screen, 3 km on a tablet, 10 km on a large one), heading up. It asks for
  the map again only when `sig` (the place and the database state) changed,
  at most every 2 s.
- `mining` (MINING): `mining` is `null` unless the mining gate is open (a
  prospector report in the last minutes, or a hotspot as the target);
  then `{"limpets", "ore", "free", "capacity", "per_hour", "last"}` (tonnes
  and counts; `last`: `{"name", "content", "best", "pct"}` of the last
  prospected rock, or `null`). A value the journal does not give is `null`.
- `system` (SYSTEM): `sig` only, the system and the database state; the
  display draws the system from the system record. The FIS's own display
  shows it on tablets with WebGL as the SYSTEM tab's 3D map without
  controls, and reads `/api/system/current` only while the page is shown
  and `sig` changed.
- `pad` (LANDING PAD): `pad` is the landing pad granted, from docking
  granted until you are down or the permission ends (cancelled, timed out,
  denied, undocked, a jump, supercruise, the ship lost, a relog or the game
  closed), or `null`: as SHIP
  has it, `{"pad", "station", "type", "ts", "where"}`. `where` is `null`
  where the layout is not known (outposts, surface ports, megaships); in a
  starport `{"kind": "starport", "clock", "row"}` (the clock position seen
  from the entrance, the row `front`, `middle` or `back`); on a carrier
  `{"kind", "deck", "box", "index"}` (`fleet`, `squadron` or
  `colonisation`, the deck's pads as rectangles, yours at `index`). The
  FIS's own display draws SHIP's picture of it large; the situation layer
  shows the page while a pad is granted, before LAMPS (warnings and cautions
  still come first). Without a grant the page asks to request docking.
- `approach` (APPROACH, 18.12.2026): `approach` is the approach to the
  targeted settlement as `/api/surface` has it, or `null` (not on or near a
  body, no settlement targeted, or one whose place is not known). Besides
  PLANET's keys (`name`, `dist_m`, `bearing`, `turn`, `phase` - `orbit`,
  `glide` or `approach` (after the glide) -, `state`, `alt_m`,
  `target_alt_m`, `angle_now_deg`, `gate`, `gate_dist_m`, `gate_alt_m`,
  `need_deg`, `gs_ms`, `sink_ms`, `sink_ask_ms`) it has `gs_dots` (the glide
  slope deviation in dots, + when the ship is high), `loc_deg` (degrees right
  of the course locked where the glide began, `null` without one),
  `loc_dot_deg`, `glided`, `faf_m` and `faf_alt_m` (where the glide ends:
  the median of the plugin's learnt glide ends), `gate_m` and `gate_top_m`
  (the glide gate), `glide_end_m` and `glide_end` (`ok`, `steeper` or
  `shallower`: where the glide ends at this sink rate, in the glide only),
  `glide_band_deg` and `direct_band_deg` (the corridor's edges),
  `radius_m` (the body's: the path curves with it), and after the glide
  `speed_want_ms` (the speed over ground that fits) and `speed` (`slow`,
  `faster` or `ok` against `gs_ms`), with `sink_plan_ms` (the sink rate it
  plans with: learnt per ship type and gravity band), `gravity_g` and
  `sink_scaled` (above 1 g without own approaches there: divided by the
  gravity, an estimate). The FIS's
  own display draws the glide slope and localizer scales, the speed tape and
  the approach from the side; the situation layer shows the page during an approach,
  after LAMPS and LANDING PAD, before PLANET CLOSE.

What a display does with the levels (rules 1-4: call up, go back, CLR,
advisories only after 10 s untouched) is up to the device;
`web/js/displayer.js` is the FIS's own, `systasks.Displayer` its reference.

A display with one page has no page buttons (since 5.4.0, for the older
one-page links too): a page's own link stays on its page. The ⚙ button, CLR
and the keys still work there.

**Not tested - feedback welcome:** real tablets and phones beyond the
browser's emulation, e-ink panels, a Raspberry Pi kiosk browser, TV
browsers, button boxes with displays, the screen wake lock on a device. A
fault there is fixed as a patch.
