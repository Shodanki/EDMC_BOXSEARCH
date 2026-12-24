<!--
This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.
SPDX-License-Identifier: MPL-2.0
Copyright (c) 2025-2026 Shodanki
-->
# Die Sphere-Suche, Schritt für Schritt

**English:** [GUIDE.md](GUIDE.md)

Diese Anleitung ist für alle Commander, die SHBOXSEARCH nutzen - bei der
ersten Sphere wie bei der zehnten. Sie zeigt, wie man eine systematische Suche plant,
fliegt und abschließt, mit allen Werkzeugen von Plugin und FIS. Die Technik
dahinter steht in der [README](../README.md#how-it-works-the-why-and-the-maths)
(englisch); für den Anfang braucht man sie nicht.

Die Namen von Knöpfen und Anzeigen stehen so da, wie sie im Programm heißen.
Das Plugin im EDMC-Fenster ist englisch; das FIS kann man unten auf **DE**
umstellen.

Alle Bilder zeigen Demodaten.

**Inhalt**

1. [Die Idee in drei Sätzen](#1-die-idee-in-drei-sätzen)
2. [Vor dem Start](#2-vor-dem-start)
3. [Eine Sphere starten, pausieren, beenden](#3-eine-sphere-starten-pausieren-beenden)
4. [Das Panel lesen](#4-das-panel-lesen)
5. [Die drei Arten von Arbeit](#5-die-drei-arten-von-arbeit)
6. [Prüfen in der Galaxiekarte (Probe)](#6-prüfen-in-der-galaxiekarte-probe)
7. [Routen plotten als Probe](#7-routen-plotten-als-probe)
8. [Im System: der Task-Flow](#8-im-system-der-task-flow)
9. [Wenn die Galaxiekarte nichts plottet: NEXT HOP und WAYFINDER](#9-wenn-die-galaxiekarte-nichts-plottet-next-hop-und-wayfinder)
10. [Was wann hilft](#10-was-wann-hilft)
11. [Sicher bleiben, Daten behalten](#11-sicher-bleiben-daten-behalten)
12. [Häufige Fehler](#12-häufige-fehler)

---

## 1. Die Idee in drei Sätzen

Die öffentlichen Datenbanken (EDSM, Spansh, EDDiscovery) kennen nur die
Systeme, die Spieler hochgeladen haben. Das Spiel selbst kennt jedes System, und
seine Systemnamen folgen festen Regeln. Das Plugin rechnet aus, welche Namen es
um dich herum **geben muss**, und du prüfst sie im Spiel: in der Galaxiekarte,
mit einer geplotteten Route oder indem du hinfliegst.

Eine **Sphere** ist das Gebiet, das du absuchst: eine Kugel mit 50, 100 oder
150 Lichtjahren Radius um einen Mittelpunkt. Das Plugin teilt sie in kleine
Würfel (**Boxel**). Jedes Boxel hat einen Namensanfang wie `Synuefe SH-N a6-`.
Jedes System darin trägt diesen Anfang plus eine Nummer.

## 2. Vor dem Start

**Was du brauchst**

- EDMC mit installiertem SHBOXSEARCH (siehe [Install](../README.md#install)).
- Ein Schiff mit guter Sprungweite, Treibstoffsammler (Fuel Scoop) und
  Detailed Surface Scanner. Für Bio-Proben den Genetic Sampler und ein
  landefähiges Schiff.
- Optional: das **SHBOX FIS** auf einem zweiten Bildschirm, Tablet oder Handy
  (EDMC › Settings › SHBOXSEARCH › FIS › start). Es zeigt dieselben Daten größer
  und hat die Task-Seiten.
- Optional: ein **Flottenträger** (Carrier). Er macht lange Reisen einfach: Der
  Carrier ist der Mittelpunkt der Sphere, deine Tankstelle und dein sicherer Ort
  zum Verkaufen der Daten.

**Einmal prüfen** (EDMC › Settings › SHBOXSEARCH)

| Reiter | Einstellung | Unser Rat |
|---|---|---|
| Survey | Radius | **50 ly** für die erste Sphere. 100 und 150 ly ergeben Tausende Probes. |
| Survey | Mass codes | Standard lassen. Masse-Klasse **a** lohnt selten (siehe [Abschnitt 10](#10-was-wann-hilft)). Klasse **h** ist absichtlich aus. |
| Survey | *probe unexplored boxels* | An. So findest du ganze Boxel, in die noch niemand geschaut hat. |
| Data | EDDiscovery / Spansh / EDSM | An, wenn du online bist. Das Plugin hält eine Tagesgrenze ein und arbeitet auch offline. |
| Overlay | Task flow | Schalte die Zeilen **Tasks / Next** und den Block **TASKS** ein, wenn du pro System eine Checkliste willst. |

## 3. Eine Sphere starten, pausieren, beenden

![Das EDMC-Panel während einer laufenden Sphere](img/guide_panel.png)

*Die Zeilen des Plugins im EDMC-Fenster, während eine Sphere läuft.*

**Starten**

1. Flieg in das System, das der Mittelpunkt sein soll - oder dock dort an
   deinem Carrier.
2. Mit dem Carrier als Mittelpunkt: **probe** öffnen und **carrier start**
   ankreuzen. Die Sphere bleibt dann beim Carrier, auch wenn du herumfliegst.
3. In der kleinen Liste neben **Start** den Radius wählen (50).
4. **Start** drücken. Das Plugin plant die Sphere im Hintergrund. Überlappt sie
   mit einer alten, sagt die Statuszeile, wie viel schon erledigt ist.

**Pausieren und fortsetzen**

- **Pause** behält die Sphere (Mittelpunkt, Radius, Masse-Klassen) und hält
  die Suche an - für einen Ausflug in die Bubble, ein Community Goal oder eine
  Carrier-Fahrt.
- Bist du zurück (mit dem Carrier oder im ersten System innerhalb der Sphere),
  fragt das Panel *Paused sphere reached - continue exploring?*. Drück
  **Resume**. Nichts pausiert oder läuft von selbst weiter.

**Beenden**

- **Stop** beendet die Sphere. Was du gefunden hast, bleibt in der Datenbank.
  Stop während der Pause verwirft die Pause.

**Rückkehrpunkte** (FIS › BRIEFING, SYSTEM oder GALAXY): Merk dir ein System,
zu dem du zurückwillst, zum Beispiel einen guten Bio-Planeten oder einen
Tritium-Ring.

## 4. Das Panel lesen

| Zeile | Was sie bedeutet | Was du tust |
|---|---|---|
| **Fly** | Das nächste System, das sich zum Hinfliegen lohnt, mit Entfernung und Grund (`NEW known, not yet visited`, `scan`, `dss`, `bio`). | Zeile anklicken oder **copy**, Namen in die Galaxiekarte einfügen, springen. |
| **Probe** | Der nächste Name zum Prüfen in der Galaxiekarte, mit Entfernung, Unsicherheit (`+-35` ly), wie viele Kandidaten das Boxel noch hat, und der Chance (`high`, `fair`, `low`, `void`). | **probe** öffnen und abarbeiten (Abschnitt 6). |
| **Here** | Das System, in dem du bist: FSS-Fortschritt (`FSS 11/11`: gefundene von allen Körpern), Erstentdeckungen. | Scannen (Abschnitt 8). |
| **in-system** | Die Route durch die lohnenden Körper: offene Stopps, Minuten, der nächste Stopp. `(all done)` heißt: hier gibt es nichts Neues mehr zu verdienen; die volle Runde wird trotzdem angeboten. | **route** öffnen für Karte und Checkliste. |

| Knopf | Was er tut |
|---|---|
| **Start / Stop**, **Pause** | Sphere starten, beenden oder pausieren. |
| **50** | Radius für den nächsten Start. |
| **copy** | Kopiert das Fly-Ziel. |
| **route** | Die Route im System mit Karte und Checkliste. Stopps haken sich selbst ab. |
| **info** | Statistik, Treibstoff, Summen. |
| **probe** | Das Fenster zum Prüfen in der Galaxiekarte. |
| **atlas** | Ringe, Hotspots und Signale, die du kennst. |
| **scoop** | Kopiert den nächsten erreichbaren Stern zum Tanken (**refuel** bei einem Schiff ohne Sammler: die nächste Station oder der nächste Carrier). |

## 5. Die drei Arten von Arbeit

Das Plugin führt zwei Listen und eine Route. Das sind verschiedene Aufgaben;
du kannst sie mischen, wie du willst.

**Fly** - hinfliegen und das System abarbeiten

| Art | Bedeutung |
|---|---|
| `new` | Ein bekanntes System in der Sphere, in dem du noch nie warst. |
| `scan` | Besucht, aber der FSS ist nicht vollständig. |
| `dss` | Ein Körper mit Bio-Signal oder von Wert, noch nicht kartiert. |
| `bio` | Ein Bio-Signal, noch keine Probe genommen. |

![FIS BRIEFING zu einem Sprungziel](img/guide_briefing.png)

*FIS › BRIEFING, sobald du ein Ziel wählst: ist es bekannt, die Fundchance
dort, der Treibstoff nach dem Sprung, sein Boxel, und wo du in der Sphere
stehst (SPHERE rechts; ihr "?" erklärt die Balken).*

**Probe** - einen Namen in der Galaxiekarte prüfen, ohne hinzufliegen

| Art | Bedeutung | Chance |
|---|---|---|
| `gap` | Zwischen 0 und der höchsten bekannten Nummer eines Boxels fehlt eine Nummer. Die Nummern laufen lückenlos, also **gibt es dieses System fast sicher** - und keine Datenbank kennt es. | sehr hoch |
| `probe` | Eine Nummer über der höchsten bekannten. Findet, wo das Boxel endet. | gering bis mittel |
| `empty` | Ein Boxel ohne ein einziges bekanntes System. Eine Prüfung auf `-0` entscheidet. | hängt von der Gegend ab |

**Route** - im System, in dem du gerade bist: die Körper, die sich zum
Scannen, Kartieren und Proben lohnen, in sinnvoller Reihenfolge, mit
Zeitschätzung.

Das Plugin sortiert die Probe-Liste nach **erwarteten Funden pro Lichtjahr**:
Ein Boxel, das doppelt so weit weg, aber dreimal so vielversprechend ist,
kommt zuerst. Es lernt aus deinen eigenen Ergebnissen, welche Masse-Klassen
und Regionen sich lohnen.

## 6. Prüfen in der Galaxiekarte (Probe)

![Das Probe-Fenster](img/guide_probe.png)

*Das Probe-Fenster: der Name zum Prüfen, der Boxel-Anfang und die Knöpfe.*

Die Suche der Galaxiekarte findet Namen über ihren **Anfang**. Du prüfst also
nicht Name für Name - du fügst den Boxel-Anfang einmal ein und siehst jedes
System darin.

**Schritt für Schritt**

1. Im Panel **probe** drücken. Das Fenster zeigt das nächste Boxel.
2. **copy prefix** drücken (zum Beispiel `Col 132 Sector YA-M c8-`).
3. Galaxiekarte öffnen, ins Suchfeld klicken, einfügen (Strg+V).
4. Die Ergebnisliste ansehen. Dann **eins** davon tun:

| Was die Liste zeigt | Was du drückst | Was passiert |
|---|---|---|
| Systeme mit diesem Anfang | **Jedes System** in der Ergebnisliste anklicken. | Jeder Klick setzt es als Ziel. Das Plugin liest das aus dem Spiel und speichert das System - nichts abtippen. Das Fenster springt zum nächsten offenen Namen. |
| Die Liste endet bei einer Nummer, z. B. `-6` | `6` in **list ends at** eintragen, **list end** drücken. | Das Boxel ist bei 6 abgeschlossen: Alle Probes darüber verschwinden auf einmal. Trägst du eine höhere Nummer ein, als das Plugin kannte, werden die Nummern dazwischen sichere Funde. |
| Gar nichts | **not there** | Über der höchsten bekannten Nummer wird das Boxel ab dort geschlossen. Darunter fällt nur dieser eine Name weg (ein Katalogstern hält die Nummer). |
| Du willst es später machen | **later** | Das Boxel wandert ans Ende der Liste. |

**Weitere Knöpfe**

| Knopf | Was er tut |
|---|---|
| **copy bundle** | Ein Anfang für mehrere der nächsten Boxel, die Sektor, Buchstaben und Masse-Klasse teilen (z. B. `Synuefe VA-I b`). Eine Suche, mehrere Boxel. |
| **replan** | Plant die Sphere neu (nach einer langen Pause oder vielen neuen Quellen). |
| **copy route target** | Siehe Abschnitt 7. |
| **copy FC** | Kopiert das System deines Carriers - der Weg nach Hause. |
| **carrier spot** | Schlägt vor, wohin der Carrier als Nächstes soll (ein System mit Eisringen für Tritium, weit genug draußen). |
| **carrier start** | Der nächste **Start** nimmt den Carrier als Mittelpunkt. |

**Gut zu wissen**

- Zu einer Probe musst du nie hinfliegen. Die Prüfung in der Karte reicht.
- "not there" gilt nicht für immer: Nach 90 Tagen oder einem Spiel-Patch wird
  der Name wieder gefragt, falls die Karte sich geirrt hat.
- Eine Nummer, die kleiner ist als eine schon bekannte, lehnt **list ends at**
  ab: Die Liste in der Karte war abgeschnitten. Scroll sie bis zum Ende.
- Die Chance-Wörter helfen beim Auswählen: Erst `high` und `fair`, `void` zum
  Schluss. Ein `void`-Boxel hat weit und breit kein bekanntes System.

![Die Hilfe des Probe-Fensters](img/guide_probe_help.png)

*Das **?** rechts im Probe-Fenster: jeder Knopf in einer Zeile, und ein Knopf,
der diese Anleitung öffnet (englisch).*

## 7. Routen plotten als Probe

Jede Route, die du in der Galaxiekarte plottest, schreibt das Spiel mit allen
Stopps - Namen und genaue Position - in eine Datei, die das Plugin liest. Da
sind auch Systeme dabei, die keine Datenbank kennt. **Du musst die Route nicht
fliegen; das Plotten reicht.**

Das Probe-Fenster hat eine Zeile **plot route** mit einem Ziel, dessen gerade
Linie durch viele ungeprüfte Boxel führt.

1. **copy route target** drücken.
2. In der Galaxiekarte die Route auf **economical** stellen (mehr, kürzere
   Sprünge = mehr Systeme).
3. Namen einfügen, Route plotten. Fertig - die Stopps landen in der Datenbank.
4. Route löschen oder dein echtes Ziel wieder plotten.

**Das ist das stärkste Werkzeug.** In einer echten Sphere
kamen 144 der 290 bekannten Systeme aus geplotteten Routen, und 26 der 28
bisher besuchten Systeme kannte man nur durch sie. Nach dem Routencheck sagt
die ROUTE-Zeile im Overlay, wie viele Stopps keine Datenbank kennt -
Erstfunde ohne einen Sprung extra.

## 8. Im System: der Task-Flow

![Die Seite TASKS der FIS-Cockpit-Displays](img/guide_tasks.png)

*Die Seite TASKS: FSS fertig, DSS als Nächstes (Planet 3 b mit 3 Bio-Signalen
kartieren), die Körper noch offen, der Sprung schon geprüft.*

Der Task-Flow ist eine Checkliste pro System. Er füllt sich aus dem Spiel; nur
beim Schritt **Panel** drückst du selbst. Er ist **aus, bis du ihn einschaltest**:

- Zeilen **Tasks / Next** im EDMC-Panel und der Block **TASKS** im Overlay:
  EDMC › Settings › SHBOXSEARCH › Overlay › *Task flow*.
- Die Seite **TASKS** für ein Tablet oder einen zweiten Bildschirm:
  FIS › EINSTELLUNGEN › COCKPIT-ANZEIGEN.

**Die Schritte, der Reihe nach**

Im deutschen FIS heißt die Seite **AUFGABEN**, und **Bodies** und **Jump** heißen
**Körper** und **Sprung**. Im EDMC-Panel und im Overlay bleiben die englischen Namen.

| Schritt | Was er bedeutet | Wann er fertig ist |
|---|---|---|
| **FSS** | Honk (Discovery Scan), dann der Full Spectrum Scanner, bis jeder Körper gefunden ist. | Alle Körper gefunden - oder im Profil *quick* schon der Honk. |
| **DSS** | Die Planeten, die zählen, mit dem Detailed Surface Scanner (Sonden) kartieren. Welche zählen, bestimmt das Profil. | Jeder zählende Planet ist kartiert. |
| **Bodies** | Die Stopps der Route im System: Bio-Planeten zum Proben, Planeten zum Kartieren. | Jeder Stopp besucht. |
| **Panel** | Das NAV-Panel im Cockpit durchsehen. Nur wo es sich lohnt: in einer laufenden Sphere mit eigenen Kandidaten in Reichweite des Panels, oder solange WAYFINDER an ist (Abschnitt 9). | Du drückst im FIS **Panel durchgesehen**. |
| **Jump** | Das nächste System, mit seinen Prüfungen: Treibstoff, ein Stern zum Tanken, der Carrier noch in Reichweite, Tritium für einen Carrier-Sprungplan. | Es ist eine Erinnerung; eine offene Prüfung hält den Sprung nie auf. Nur Treibstoff ist gelb. |

**Die Zeichen**

| Zeichen | Bedeutung |
|---|---|
| ✓ | erledigt |
| ▸ | als Nächstes zu tun (die Zeile **Next** schreibt es aus, z. B. `DSS: map 3 b · bio 3 · 1,420 LS`) |
| ○ | noch offen |
| ◔ | teilweise erledigt |
| — | gilt hier nicht |

**Profile - was zählt** (EDMC › Settings › SHBOXSEARCH › Overlay)

| Profil | FSS | DSS zählt |
|---|---|---|
| *full* (Standard) | alle Körper | wertvolle, terraformbare und Bio-Planeten |
| *bio* | alle Körper | Bio-Planeten |
| *mapping* | alle Körper | jeden Planeten |
| *quick* | nur Honk | nichts |
| *custom* | deine Wahl | deine Wahl |

Jeder Schritt zeigt, was er wert ist (`~1.4 Mcr`). Ein Schritt unter deiner
Schwelle (50 kCr) wird blass als "lohnt kaum" gezeigt - nie versteckt, nie
übersprungen. Die besuchten von allen bekannten Systemen und die Restzeit stehen
im Overlay über der Liste (**SPHERE 7/215 · ~271h26**) und auf der Seite TASKS
als Ring daneben. Die Zeit ist gelernt aus deinen eigenen Minuten
pro System - ohne Andock- und Miningzeit.

**Wenn etwas schiefgeht**, steht eine Notfall-Liste vor der Task-Liste:
ein Angriff, Treibstoff knapp, Hitze, Hülle, FSD beschädigt, Schiff verloren. Sie nennt,
was hilft (den nächsten Stern zum Tanken, das AFMU, deinen Carrier), und
schließt sich von selbst, wenn die Ursache vorbei ist.

## 9. Wenn die Galaxiekarte nichts plottet: NEXT HOP und WAYFINDER

![FIS GALAXY mit der Sphere und NEXT HOP](img/guide_galaxy.png)

*FIS › GALAXY: die Karte mit der Sphere-Ebene und rechts daneben NEXT HOP. Im
deutschen FIS heißen sie **GALAXIE** und **NÄCHSTER HOP**.*

In manchen Regionen zeigt die Galaxiekarte Systeme als gesperrt (Permit) und
plottet keine Route, obwohl sie gar nicht gesperrt sind. Dann:

- **NEXT HOP** (FIS › GALAXY) listet die unbesuchten Systeme in einem Sprung
  mit deiner jetzigen Beladung, die beste Fundchance zuerst, und die
  Boxel-Anfänge, die du dort suchen kannst. ⧉ kopiert einen Namen. Es wird
  nach jedem Sprung neu berechnet. Die besten fünf stehen mit Nummern auf der
  Karte, und BRIEFING zeigt die besten drei, solange kein Ziel gesetzt ist.
- **WAYFINDER (experimentell, standardmäßig aus)** führt dich über das
  NAV-Panel im Cockpit (etwa 20 ly pro Auswahl). Einschalten in FIS › GALAXY
  mit einem Ziel (ein System, dein Carrier oder "aus dem Gebiet"). Am Ziel
  geht er von selbst aus. Im BRIEFING kannst du ein Ziel als gesperrt melden, in
  GALAXY ein System oder seinen ganzen Sektor; die Fly-Liste plant dann keinen
  Sprung dorthin.
- **Panel durchgesehen**: Wenn du das NAV-Panel durchgesehen hast, drück das (FIS ›
  BRIEFING oder GALAXY). Kandidaten, deren ganzes Boxel in der Reichweite des
  Panels liegt, fallen dann weg.

## 10. Was wann hilft

Die Zahlen stammen aus echten Flügen mit dem Plugin - Journale und Datenbank
der Sphere eines Commanders (seit 19. November 2026: 265 Sprünge, 998 Körper und 29 Systeme als
Erster entdeckt).

| Lage | Das tun | Warum |
|---|---|---|
| Neue Sphere, noch nichts getan | **Routen** durch sie plotten (Abschnitt 7) und zuerst die **gaps** abarbeiten. | Routen haben die Hälfte aller bekannten Systeme gefunden; gaps gibt es fast immer. |
| Viele Probes übrig | **copy prefix** und **list end** nehmen, keine einzelnen Namen. Erst die Chancen `high` und `fair`. | Eine Suche pro Boxel statt einer pro Name. |
| Probes in Masse-Klasse **a** | Zum Schluss machen oder a abschalten. | In dieser Sphere fanden 317 Probes in Klasse a nichts; insgesamt lohnten sich 4 von 332 Probes. a-Boxel in Höhen, in denen nie ein a-System gesehen wurde, lässt das Plugin schon selbst weg. |
| Du willst Tempo | Profil *quick*: Honk, Sprung. | Etwa 3 Minuten pro System. |
| Du willst Wert | Profil *full*: FSS, DSS auf wertvollen, terraformbaren und Bio-Planeten. | Etwa 4 Minuten pro System mit vollem FSS; Systeme mit Kartieren und Proben dauern etwa eine Stunde. |
| Dünne Datenlage (das Plugin sagt "good odds for systems no database knows") | Hier gründlich prüfen, bevor der Carrier weiterzieht. | Wo die Datenbanken sich widersprechen, überleben unbekannte Systeme. |
| Galaxiekarte plottet nichts | NEXT HOP, dann WAYFINDER. | Das NAV-Panel funktioniert weiter. |
| Carrier braucht einen neuen Platz | **carrier spot** im Probe-Fenster. | Ein System mit Eisringen für Tritium, weit genug draußen. |

## 11. Sicher bleiben, Daten behalten

- **Treibstoff:** Das Overlay warnt gelb bei 5 Sprüngen Treibstoff und rot bei
  2, und nennt den nächsten Stern zum Tanken. **scoop** kopiert ihn.
- **ONE-WAY?** vor einem Sprung über deine normale Reichweite: Das Plugin
  prüft, ob du wieder zurückkommst.
- **Unverkaufte Daten:** Die Seite TASKS zeigt, was du dabeihast
  (`~11.9M unsold`); über deiner Schwelle (50 MCr) wird es gelb. Verkauf oft
  an deinem Carrier - die Daten sterben mit dem Schiff.
- **Nur lesen:** Plugin und FIS lesen nur die Dateien des Spiels. Sie drücken
  nie eine Taste und senden nichts ans Spiel.

## 12. Häufige Fehler

| Problem | Ursache | Was tun |
|---|---|---|
| **list end** nimmt meine Nummer nicht | Die Nummer ist kleiner als eine schon bekannte: Die Liste in der Karte war abgeschnitten. | Ergebnisliste bis zum Ende scrollen und die höchste Nummer eintragen. |
| Das Panel sagt `position unknown - jump first` | Das Plugin hat in dieser Sitzung noch keinen Sprung gesehen. | Einmal springen, dann Start. |
| Eine Probe, die ich "not there" gemeldet habe, ist wieder da | 90 Tage oder ein Spiel-Patch sind vergangen. | Noch einmal prüfen; die Karte kann sich geirrt haben. |
| Der Plan meldet Sektoren ohne Namen (`no name mapping`) | Der Ordner `edts_pgnames` fehlt oder ist beschädigt. | Das Release-ZIP noch einmal über den Plugin-Ordner entpacken. |
| Spansh kennt meinen neuen Fund nicht | Spansh hängt bis zu 48 Stunden hinterher. | Nichts - das Plugin hat ihn schon. |
| Der Task-Flow erscheint nicht | Er ist standardmäßig aus. | EDMC › Settings › SHBOXSEARCH › Overlay › *Task flow*. |
