<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# The sphere search, step by step

**Deutsch:** [GUIDE.de.md](GUIDE.de.md)

This guide is for every commander who uses SHBOXSEARCH - on a first sphere or a
tenth. It shows how to plan a systematic search, fly it and finish it, with every tool
the plugin and the FIS have. The technical background is in the
[README](../README.md#how-it-works-the-why-and-the-maths); you do not need it to start.

All pictures show demo data.

**Contents**

1. [The idea in three sentences](#1-the-idea-in-three-sentences)
2. [Before you start](#2-before-you-start)
3. [Start, pause and stop a sphere](#3-start-pause-and-stop-a-sphere)
4. [Reading the panel](#4-reading-the-panel)
5. [The three kinds of work](#5-the-three-kinds-of-work)
6. [Probing in the galaxy map](#6-probing-in-the-galaxy-map)
7. [Plotting routes as a probe](#7-plotting-routes-as-a-probe)
8. [In the system: the task flow](#8-in-the-system-the-task-flow)
9. [When the galaxy map plots nothing: NEXT HOP and WAYFINDER](#9-when-the-galaxy-map-plots-nothing-next-hop-and-wayfinder)
10. [What helps when](#10-what-helps-when)
11. [Staying safe and keeping your data](#11-staying-safe-and-keeping-your-data)
12. [Common mistakes](#12-common-mistakes)

---

## 1. The idea in three sentences

The public databases (EDSM, Spansh, EDDiscovery) only know the systems that
players have uploaded. The game itself knows every system, and its system names
follow fixed rules. The plugin works out which names **must** exist around you,
and you check them in the game: in the galaxy map, by plotting a route, or by
flying there.

A **sphere** is the area you search: a ball of 50, 100 or 150 light years
around a centre. The plugin cuts it into small cubes (**boxels**), and each
boxel has a name prefix such as `Synuefe SH-N a6-`. Every system in that boxel
carries that prefix plus a number.

## 2. Before you start

**What you need**

- EDMC with SHBOXSEARCH installed (see [Install](../README.md#install)).
- A ship with a good jump range, a fuel scoop and a Detailed Surface Scanner.
  Bio sampling needs the Genetic Sampler and a landable ship.
- Optional: the **SHBOX FIS** on a second screen, tablet or phone
  (EDMC › Settings › SHBOXSEARCH › FIS › start). It shows the same data larger
  and has the task pages.
- Optional: a **fleet carrier**. It makes long trips easy: the carrier is
  the centre of the sphere, your fuel stop and your safe place to sell data.

**Settings to check once** (EDMC › Settings › SHBOXSEARCH)

| Tab | Setting | Our advice |
|---|---|---|
| Survey | Radius | **50 ly** for your first sphere. 100 and 150 ly produce thousands of probes. |
| Survey | Mass codes | Leave the defaults. Mass code **a** rarely pays (see [section 10](#10-what-helps-when)). Mass code **h** is off on purpose. |
| Survey | *probe unexplored boxels* | On. They find whole boxels nobody has looked at. |
| Data | EDDiscovery / Spansh / EDSM | On, if you are online. The plugin keeps to a daily limit and works offline too. |
| Overlay | Task flow | Switch on the **Tasks / Next** lines and the **TASKS** block if you want a checklist per system. |

## 3. Start, pause and stop a sphere

![The EDMC panel during a running sphere](img/guide_panel.png)

*The plugin's lines in the EDMC window while a sphere runs.*

**Start**

1. Fly to the system that should be the centre - or dock at your carrier
   there.
2. With a carrier as the centre: open **probe** and tick **carrier start**.
   The sphere then stays where the carrier is, even if you fly around.
3. Pick the radius in the small list next to **Start** (50).
4. Press **Start**. The plugin plans the sphere in the background. If the new
   sphere overlaps an old one, the status line says how much is already done.

**Pause and resume**

- **Pause** keeps the sphere (centre, radius, mass codes) and stops the
  search - for a trip to the bubble, a community goal or a carrier run.
- When you are back (with the carrier, or the first system inside the sphere),
  the panel asks *Paused sphere reached - continue exploring?*. Press
  **Resume**. Nothing pauses or resumes by itself.

**Stop**

- **Stop** ends the sphere. What you found stays in the database. Stop while
  paused throws the pause away.

**Return points** (FIS › BRIEFING, SYSTEM or GALAXY): remember a system you
want to come back to, for example a good bio planet or a tritium ring.

## 4. Reading the panel

| Line | What it means | What you do |
|---|---|---|
| **Fly** | The next system worth flying to, with its distance and why (`NEW known, not yet visited`, `scan`, `dss`, `bio`). | Click the line or **copy**, paste the name into the galaxy map, jump. |
| **Probe** | The next name to check in the galaxy map, with distance, uncertainty (`+-35` ly), how many candidates the boxel still has and the odds (`high`, `fair`, `low`, `void`). | Open **probe** and work it (section 6). |
| **Here** | The system you are in: FSS progress (`FSS 11/11`: bodies found of all), first discoveries. | Scan it (section 8). |
| **in-system** | The route through the bodies worth visiting: stops left, minutes, the next stop. `(all done)` means nothing new is left to earn; the full tour is still offered. | Open **route** for the map and the checklist. |

| Button | What it does |
|---|---|
| **Start / Stop**, **Pause** | Start, end or pause the sphere. |
| **50** | Radius for the next start. |
| **copy** | Copies the Fly target. |
| **route** | The in-system route with map and checklist. Stops tick off by themselves. |
| **info** | Statistics, fuel, totals. |
| **probe** | The galaxy map checking window. |
| **atlas** | Rings, hotspots and signals you know. |
| **scoop** | Copies the nearest scoopable star you can reach (**refuel** for a ship without a scoop: the nearest station or carrier). |

## 5. The three kinds of work

The plugin keeps two lists and a route. They are different jobs; you can mix
them as you like.

**Fly** - go there and work the system

| Kind | Meaning |
|---|---|
| `new` | A known system in the sphere that you have never visited. |
| `scan` | Visited, but the FSS is not complete. |
| `dss` | A body with a bio signal or of value, not yet mapped. |
| `bio` | A bio signal, no sample taken yet. |

![FIS BRIEFING for a jump target](img/guide_briefing.png)

*FIS › BRIEFING as soon as you pick a target: is it known, the chance of a find
there, the fuel after the jump, its boxel, and where you are in the sphere
(SPHERE, right; its "?" explains the bars).*

**Probe** - check a name in the galaxy map, no flying needed

| Kind | Meaning | Chance |
|---|---|---|
| `gap` | A number is missing between 0 and the highest known number of a boxel. Numbers run without holes, so this system **almost certainly exists** - and no database has it. | very high |
| `probe` | A number above the highest known one. Finds where the boxel ends. | low to fair |
| `empty` | A boxel where no system is known at all. One check on `-0` decides. | depends on the area |

**Route** - inside the system you are in: the bodies worth scanning, mapping
and sampling, in a sensible order, with a time estimate.

The plugin sorts the probe list by **expected finds per light year**: a boxel
twice as far but three times as promising comes first. It learns from your own
results which mass codes and regions pay.

## 6. Probing in the galaxy map

![The probe window](img/guide_probe.png)

*The probe window: the name to check, the boxel prefix and the buttons.*

The galaxy map search matches the **beginning** of a name. So you do not test
names one by one - you paste the boxel prefix once and see every system in it.

**Step by step**

1. Press **probe** in the panel. The window shows the next boxel.
2. Press **copy prefix** (for example `Col 132 Sector YA-M c8-`).
3. Open the galaxy map, click into the search field, paste (Ctrl+V).
4. Look at the result list. Then pick **one** of these:

| What the list shows | What you press | What happens |
|---|---|---|
| Systems with this prefix | **Click each system** in the result list. | Each click sets it as your target. The plugin reads that from the game and stores the system - nothing to type. The window moves on to the next open name. |
| The list ends at a number, e.g. `-6` | Type `6` into **list ends at**, press **list end**. | The boxel is closed at 6: every probe above it goes away at once. If you type a higher number than the plugin knew, the numbers in between become certain finds. |
| Nothing at all | **not there** | Above the highest known number, the boxel is closed from there. Below it, only this one name goes (a catalogue star holds that number). |
| You want to do it later | **later** | The boxel moves to the end of the list. |

**More buttons**

| Button | What it does |
|---|---|
| **copy bundle** | One prefix for several of the next boxels that share sector, letters and mass code (e.g. `Synuefe VA-I b`). One search, several boxels. |
| **replan** | Plans the sphere again (after a long break or many new sources). |
| **copy route target** | See section 7. |
| **copy FC** | Copies your carrier's system - the way home. |
| **carrier spot** | Suggests where the carrier should go next (a system with icy rings for tritium, far enough out). |
| **carrier start** | The next **Start** uses the carrier as the centre. |

**Good to know**

- You never have to fly to a probe. The check in the map is enough.
- "not there" does not last for ever: after 90 days or a game patch the name
  is asked again, in case the map was wrong.
- A number smaller than one the plugin already knows is refused in **list
  ends at**: the list in the map was cut off. Scroll it to its end.
- The odds words help you choose: do `high` and `fair` first, leave `void`
  for last. A `void` boxel has no known system anywhere near.

![The probe window's help](img/guide_probe_help.png)

*The **?** at the right of the probe window: every button in one line, and a
button that opens this guide.*

## 7. Plotting routes as a probe

Every route you plot in the galaxy map tells the game to write all its stops -
names and exact positions - into a file the plugin reads. That includes systems
no database knows. **You do not have to fly the route; plotting is enough.**

The probe window has a line **plot route** with a target whose straight line
crosses many unprobed boxels.

1. Press **copy route target**.
2. In the galaxy map, set the route to **economical** (more, shorter jumps = more
   systems).
3. Paste the name, plot the route. Done - the stops land in the database.
4. Clear the route or plot your real target again.

**This is the strongest tool.** In one real sphere, 144 of the
290 known systems came from plotted routes, and 26 of the 28 systems visited so
far were known only through them. After the route check, the overlay's ROUTE
line says how many stops no database knows - first finds for no extra flight.

## 8. In the system: the task flow

![The TASKS page of the FIS cockpit displays](img/guide_tasks.png)

*The TASKS page: FSS done, DSS next (map planet 3 b with 3 bio signals), the
bodies still open, the jump already checked.*

The task flow is a checklist per system. It fills itself from the game; only
the **Panel** step needs a press from you. It is **off until you switch it on**:

- **Tasks / Next** lines in the EDMC panel and the **TASKS** block in the
  overlay: EDMC › Settings › SHBOXSEARCH › Overlay › *Task flow*.
- The **TASKS** page for a tablet or a second screen: FIS › SETTINGS ›
  COCKPIT DISPLAYS.

**The steps, in order**

| Step | What it means | When it is done |
|---|---|---|
| **FSS** | Honk (discovery scan), then the Full Spectrum Scanner until every body is found. | All bodies found - or, in the profile *quick*, the honk alone. |
| **DSS** | Map the planets that count with the Detailed Surface Scanner (probes). Which ones count depends on the profile. | Every planet that counts is mapped. |
| **Bodies** | The stops of the in-system route: bio planets to sample, planets to map. | Every stop visited. |
| **Panel** | Look through the cockpit's NAV panel. Only where it pays: in a running sphere with own candidates in the panel's range, or while WAYFINDER is on (section 9). | You press **Panel checked** in the FIS. |
| **Jump** | The next system, with its checks: fuel, a scoop star, the carrier still in reach, tritium for a carrier jump plan. | It is a reminder; an open check never blocks the jump. Only fuel is amber. |

**The marks**

| Mark | Meaning |
|---|---|
| ✓ | done |
| ▸ | the next thing to do (the **Next** line spells it out, e.g. `DSS: map 3 b · bio 3 · 1,420 LS`) |
| ○ | still open |
| ◔ | partly done |
| — | does not apply here |

**Profiles - what counts** (EDMC › Settings › SHBOXSEARCH › Overlay)

| Profile | FSS | DSS counts |
|---|---|---|
| *full* (default) | all bodies | valuable, terraformable and bio planets |
| *bio* | all bodies | bio planets |
| *mapping* | all bodies | every planet |
| *quick* | honk only | nothing |
| *custom* | your choice | your choice |

Each step shows what it is worth (`~1.4 Mcr`). A step that pays below your
threshold (50 kCr) is shown dim as "hardly pays" - never hidden, never
skipped. The systems visited of all known and the time left stand above the list
in the overlay (**SPHERE 7/215 · ~271h26**) and as a ring beside it on the TASKS
page. The time is learnt from your own minutes per system - without
docked time and mining.

**When something goes wrong**, an emergency list stands in front of the task
list: an attack, fuel low, heat, hull, FSD damaged, ship lost. It names what helps (the
nearest scoop star, the AFMU, your carrier) and closes by itself when the
cause is over.

## 9. When the galaxy map plots nothing: NEXT HOP and WAYFINDER

![FIS GALAXY with the sphere and NEXT HOP](img/guide_galaxy.png)

*FIS › GALAXY: the map with the sphere layer, and NEXT HOP on the right.*

In some regions the galaxy map shows systems as permit-locked and plots no
route, though they are not locked. Then:

- **NEXT HOP** (FIS › GALAXY) lists the unvisited systems within one jump
  of the ship as it is loaded now, the best chance of a find first, plus the boxel prefixes to search there.
  ⧉ copies a name. It is worked out again after every jump. The best five stand
  numbered on the map, and BRIEFING shows the best three while no target is set.
- **WAYFINDER (experimental, off by default)** guides you through the
  cockpit's NAV panel (about 20 ly per pick). Switch it on in FIS › GALAXY
  with a goal (a system, your carrier, or "out of the region"). It goes off by
  itself at the goal. In the BRIEFING you can mark a target as permit-locked,
  in GALAXY a system or its whole sector; the flight list then plans no jump there.
- **Panel checked**: after you looked through the NAV panel, press it (FIS ›
  BRIEFING or GALAXY). Candidates whose whole boxel lies inside the panel's
  range are then ruled out.

## 10. What helps when

The numbers come from real flights with the plugin - journals and database of
one commander's sphere (since 19 November 2026: 265 jumps, 998 bodies and 29 systems first discovered).

| Situation | Do this | Why |
|---|---|---|
| New sphere, nothing done yet | **Plot routes** through it (section 7) and work the **gaps** first. | Routes found half of all known systems; gaps almost always exist. |
| Many probes left | Use **copy prefix** and **list end**, not single names. Work `high` and `fair` odds first. | One search per boxel instead of one per name. |
| Probes in mass code **a** | Leave them for last or switch a off. | In that sphere 317 probes in mass code a found nothing; 4 of 332 probes paid in all. The plugin already leaves out a-boxels at heights where no a-system was ever seen. |
| You want speed | Profile *quick*: honk, jump. | About 3 minutes per system. |
| You want value | Profile *full*: FSS, DSS on valuable, terraformable and bio planets. | About 4 minutes per system with a full FSS; systems with mapping and sampling take about an hour. |
| Thin reporting (the plugin says "good odds for systems no database knows") | Probe hard here before you move the carrier. | Where databases disagree, unknown systems survive. |
| Galaxy map plots nothing | NEXT HOP, then WAYFINDER. | The NAV panel still works. |
| Carrier needs a new spot | **carrier spot** in the probe window. | A system with icy rings for tritium, far enough out. |

## 11. Staying safe and keeping your data

- **Fuel:** the overlay warns in amber at 5 jumps of fuel left and in red at 2,
  and names the nearest scoopable star. **scoop** copies it.
- **ONE-WAY?** before a jump beyond your normal range: the plugin checks
  whether you can get back.
- **Unsold data:** the TASKS page shows what you carry (`~11.9M unsold`);
  above your threshold (50 MCr) it turns amber. Sell at your carrier often -
  data dies with the ship.
- **Read only:** the plugin and the FIS only read the game's files. They never
  press a key or send input to the game.

## 12. Common mistakes

| Problem | Cause | What to do |
|---|---|---|
| **list end** refuses my number | The number is smaller than one already known: the map list was cut off. | Scroll the result list to its end and type the highest number. |
| The panel says `position unknown - jump first` | The plugin has not seen a jump yet in this session. | Jump once, then press Start. |
| A probe I marked "not there" is back | 90 days or a game patch passed. | Check it once more; the map may have been wrong. |
| The plan says sectors have no name mapping | The folder `edts_pgnames` is missing or damaged. | Unpack the release ZIP over the plugin folder again. |
| Spansh does not know my new find | Spansh is up to 48 hours behind. | Nothing - the plugin already has it. |
| The task flow does not show | It is off by default. | EDMC › Settings › SHBOXSEARCH › Overlay › *Task flow*. |
