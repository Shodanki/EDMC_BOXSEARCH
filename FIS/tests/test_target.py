# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""E5: the selected target - Status.json destination, FSD target, locked ship."""

import os
import unittest

from fis import shipview
from fis.live import LiveTracker

TS = "2026-11-10T12:00:00Z"


def ev(name, **kw):
    return dict({"timestamp": TS, "event": name}, **kw)


class TestShipTargeted(unittest.TestCase):
    def setUp(self):
        self.lt = LiveTracker(".")
        self.lt.feed(ev("FSDJump", StarSystem="Sol", SystemAddress=10477373803, StarPos=[0, 0, 0]))

    def test_stages_add_up_and_clear(self):
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="anaconda", Ship_Localised="Anaconda", ScanStage=0))
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="anaconda", ScanStage=1,
                        PilotName="$npc_name_decorate:#name=Ray;", PilotName_Localised="Ray", PilotRank="Elite"))
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="anaconda", ScanStage=3,
                        PilotName="$npc_name_decorate:#name=Ray;", PilotName_Localised="Ray", PilotRank="Elite",
                        ShieldHealth=80.0, HullHealth=55.5, Faction="Pirates", LegalStatus="Wanted",
                        Bounty=120000, Subsystem="$int_powerplant_size8_class5_name;",
                        Subsystem_Localised="Power Plant", SubsystemHealth=97.0))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual((t["ship"], t["pilot"], t["rank"], t["stage"]), ("Anaconda", "Ray", "Elite", 3))
        self.assertAlmostEqual(t["shield"], 0.80)
        self.assertAlmostEqual(t["hull"], 0.555)
        self.assertEqual((t["legal"], t["bounty"], t["subsystem"]), ("Wanted", 120000, "Power Plant"))
        self.assertAlmostEqual(t["subsystem_health"], 0.97)
        # lock lost
        self.lt.feed(ev("ShipTargeted", TargetLocked=False))
        self.assertIsNone(self.lt.snapshot()["ship_target"])

    def test_game_45_bounty_fields_f1(self):
        # Law & Disorder (4.5): stage 3 drops "Bounty" and sends GlobalBounty,
        # GlobalFine and the local unconfirmed values instead.
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="viper", ScanStage=3,
                        PilotName="B", PilotRank="Expert", Faction="Some Pirates", LegalStatus="Hunter",
                        GlobalBounty=52000, GlobalFine=300, LocalUnconfirmedFactionBounty=1500,
                        LocalUnconfirmedFactionFine=0, LocalUnconfirmedPowerBounty=2000,
                        LocalUnconfirmedPowerFine=100))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual((t["legal"], t["bounty"], t["fine"], t["unconfirmed"]), ("Hunter", 52000, 300, 3600))

    def test_game_45_zero_values_stay_quiet(self):
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="eagle", ScanStage=3, LegalStatus="Unknown",
                        GlobalBounty=0, GlobalFine=0, LocalUnconfirmedFactionBounty=0,
                        LocalUnconfirmedFactionFine=0))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual((t["legal"], t["bounty"], t.get("fine"), t.get("unconfirmed")), ("Unknown", 0, 0, 0))

    def test_old_bounty_field_wins(self):
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="eagle", ScanStage=3, LegalStatus="Wanted",
                        Bounty=900, GlobalBounty=5))
        self.assertEqual(self.lt.snapshot()["ship_target"]["bounty"], 900)

    def test_target_card_shows_45_values(self):
        import os
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "views", "ship.js"), encoding="utf-8") as f:
            js = f.read()
        for key in ("sh.fine", "sh.unconfirmed", 't("fine {n} Cr"', 't("unconfirmed here {n} Cr"'):
            self.assertIn(key, js)
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as f:
            de = f.read()
        for key in ('"fine {n} Cr":', '"unconfirmed here {n} Cr":'):
            self.assertIn(key, de)

    def test_other_ship_starts_fresh(self):
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="anaconda", ScanStage=1,
                        PilotName="A", PilotRank="Elite"))
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="python", ScanStage=0))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual(t["ship"], "Python")
        self.assertNotIn("pilot", t)

    def test_lower_stage_is_another_ship(self):
        """T4 (live flight 11.12.): two ships of the same type - the second
        one's stage 1 does not inherit the first one's pilot and bounty."""
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="python", ScanStage=3,
                        PilotName="$npc_name_decorate:#name=Ray;", PilotName_Localised="Ray", PilotRank="Deadly",
                        Faction="Red Co", LegalStatus="Wanted", GlobalBounty=7000, GlobalFine=0))
        self.assertEqual(self.lt.snapshot()["ship_target"]["global_bounty"], 7000)
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="python", ScanStage=1, Faction="Blue Co"))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual((t["stage"], t["faction"]), (1, "Blue Co"))
        for k in ("pilot", "pilot_key", "rank", "legal", "global_bounty", "global_fine"):
            self.assertNotIn(k, t, k)
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="python", ScanStage=2, LegalStatus="Clean"))
        self.assertEqual(self.lt.snapshot()["ship_target"]["faction"], "Blue Co", "a higher stage still adds up")

    def test_music_for_autodock(self):
        """A1: the latest Music track, kept until a Docked or Undocked - the
        docking computer's own track lights AUTODOCK (shipview)."""
        def music(e):
            self.lt.feed(e)
            return self.lt.snapshot()["music"]
        self.assertIsNone(self.lt.snapshot()["music"])
        self.assertEqual(music(ev("Music", MusicTrack="DockingComputer")), "DockingComputer")
        self.assertIsNone(music(ev("Docked", StationName="Ray Port", MarketID=1)), "docked: done")
        self.assertIsNone(music(ev("Undocked", StationName="Ray Port", MarketID=1)))
        self.assertEqual(music(ev("Music", MusicTrack="DockingComputer")), "DockingComputer", "the launch")
        self.assertEqual(music(ev("Music", MusicTrack="NoTrack")), "NoTrack", "another track ends it")
        self.assertIsNone(self.lt.feed(ev("Music", MusicTrack="NoTrack")), "the same track again: nothing new")
        for end in (ev("LoadGame", Commander="Jameson", Ship="python"), ev("Died"), ev("Shutdown")):
            music(ev("Music", MusicTrack="DockingComputer"))
            self.assertIsNone(music(end), "review 1: %s ends it" % end["event"])

    def test_game_45_bounty_fields(self):
        """5.4.0: game 4.5 writes bounties and fines by scope (scan stage 3) -
        read as keys of their own, the old ones unchanged."""
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="python", ScanStage=3,
                        PilotName="$cmdr_decorate:#name=Jameson;", PilotName_Localised="CMDR Jameson",
                        LegalStatus="Wanted", Bounty=900, GlobalBounty=5000, GlobalFine=0,
                        LocalUnconfirmedFactionBounty=200, LocalUnconfirmedFactionFine=0,
                        LocalUnconfirmedPowerBounty=0, LocalUnconfirmedPowerFine=300))
        t = self.lt.snapshot()["ship_target"]
        self.assertEqual((t["global_bounty"], t["global_fine"], t["unconfirmed_faction_bounty"],
                          t["unconfirmed_faction_fine"], t["unconfirmed_power_bounty"], t["unconfirmed_power_fine"]),
                         (5000, 0, 200, 0, 0, 300))
        self.assertEqual((t["pilot"], t["pilot_key"], t["legal"], t["bounty"]),
                         ("CMDR Jameson", "$cmdr_decorate:#name=Jameson;", "Wanted", 900))
        self.assertEqual(shipview.build_target(self.lt.snapshot())["ship"]["global_bounty"], 5000,
                         "the SHIP view gets them too")
        self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="sidewinder", ScanStage=3, GlobalBounty="x"))
        self.assertNotIn("global_bounty", self.lt.snapshot()["ship_target"], "no number: not kept")

    def test_jump_and_supercruise_clear_the_lock(self):
        for clear in (ev("SupercruiseEntry", StarSystem="Sol"),
                      ev("FSDJump", StarSystem="Alpha Centauri", SystemAddress=1, StarPos=[1, 0, 0])):
            self.lt.feed(ev("ShipTargeted", TargetLocked=True, Ship="sidewinder", ScanStage=0))
            self.assertIsNotNone(self.lt.snapshot()["ship_target"])
            self.lt.feed(clear)
            self.assertIsNone(self.lt.snapshot()["ship_target"], clear["event"])


class TestDestinationTime(unittest.TestCase):
    """5.4.0: when the destination was picked (Status.json has no own time
    for it) - for the TARGET page's newest-first order."""

    def status(self, lt, stamp, dest):
        st = {"timestamp": stamp, "event": "Status", "Flags": 1 << 24}
        if dest:
            st["Destination"] = dest
        lt.feed_status(st)
        return lt.snapshot()["status"]

    def test_stamped_on_change_only(self):
        from fis.live import parse_ts
        lt = LiveTracker(".")
        port = {"System": 5, "Body": 12, "Name": "Ray Port"}
        self.assertEqual(self.status(lt, "2026-12-11T10:00:00Z", port)["dest_ts"], parse_ts("2026-12-11T10:00:00Z"))
        self.assertEqual(self.status(lt, "2026-12-11T10:05:00Z", port)["dest_ts"], parse_ts("2026-12-11T10:00:00Z"),
                         "the same destination keeps its time")
        other = {"System": 5, "Body": 3, "Name": "Testia 3"}
        self.assertEqual(self.status(lt, "2026-12-11T10:06:00Z", other)["dest_ts"], parse_ts("2026-12-11T10:06:00Z"))
        uss = {"System": 5, "Body": 2, "Name": "$USS_HighGradeEmissions;", "Name_Localised": "Unidentified signal source"}
        d = self.status(lt, "2026-12-11T10:06:30Z", uss)["destination"]
        self.assertEqual((d["name"], d["name_key"]), ("Unidentified signal source", "$USS_HighGradeEmissions;"),
                         "T3: the raw key kept - a USS's type is only there")
        self.assertEqual(self.status(lt, "2026-12-11T10:06:40Z", other)["destination"]["name_key"], "Testia 3")
        st = self.status(lt, "2026-12-11T10:07:00Z", None)
        self.assertIsNone(st["dest_ts"])
        self.assertEqual(st["destination"], None, "the old key unchanged")


class TestVehicle(unittest.TestCase):
    """M2: which surface vehicle is out (LaunchSRV / LaunchVessel)."""
    def test_launch_and_dock(self):
        lt = LiveTracker(".")
        lt.feed(ev("LaunchSRV", SRVType="mev_rhino", SRVType_Localised="SRV Rhino"))
        self.assertEqual(lt.snapshot()["vehicle"], "SRV Rhino")
        lt.feed(ev("DockSRV", SRVType="mev_rhino"))
        self.assertIsNone(lt.snapshot()["vehicle"])
        lt.feed(ev("LaunchVessel", VesselType="lander01", VesselType_Localised="Nomad"))
        self.assertEqual(lt.snapshot()["vehicle"], "Nomad")
        lt.feed(ev("SRVDestroyed"))
        self.assertIsNone(lt.snapshot()["vehicle"])


class TestSuit(unittest.TestCase):
    """M5: suit and weapons from SuitLoadout, backpack from Backpack.json."""
    def test_suit_names_mods_weapons(self):
        lt = LiveTracker(".")
        # the journal sometimes leaves the localised name as a "$...;" key
        lt.feed(ev("SuitLoadout", SuitName="explorationsuit_class5", SuitName_Localised="$ExplorationSuit_Class1_Name;",
                   SuitMods=["suit_nightvision", "suit_somethingnew"], LoadoutName="Genetics A5",
                   Modules=[{"SlotName": "PrimaryWeapon1", "ModuleName": "wpn_m_assaultrifle_plasma_fauto",
                             "ModuleName_Localised": "Manticore Oppressor", "Class": 2, "WeaponMods": ["x"]}]))
        s = lt.snapshot()["suit"]
        self.assertEqual((s["name"], s["class"], s["loadout"]), ("Artemis Suit", 5, "Genetics A5"))
        self.assertEqual(s["mods"], ["Night Vision", "somethingnew"])
        self.assertEqual(s["weapons"], [{"slot": "PrimaryWeapon1", "name": "Manticore Oppressor", "class": 2, "mods": 1}])

    def test_backpack(self):
        import json
        import os
        import tempfile
        from fis.config import Config
        from tests import fixtures as fx
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import model
        d = tempfile.mkdtemp(prefix="fis-bp-")
        with open(os.path.join(d, "Backpack.json"), "w", encoding="utf-8") as fh:
            json.dump({"timestamp": TS, "event": "Backpack", "Items": [{"Name": "x", "Count": 2}],
                       "Components": [], "Data": [{"Name": "y", "Count": 1}],
                       "Consumables": [{"Name": "healthpack", "Name_Localised": "Medkit", "Count": 1},
                                       {"Name": "energycell", "Name_Localised": "Energy Cell", "Count": 3}]}, fh)
        b = model.backpack(d)
        self.assertEqual(b["consumables"], [{"name": "Medkit", "count": 1}, {"name": "Energy Cell", "count": 3}])
        self.assertEqual((b["items"], b["components"], b["data"]), (2, 0, 1))
        self.assertIsNone(model.backpack(os.path.join(d, "missing")))


class FakeDb:
    def body(self, id64, body_id):
        return {"name": "Sol 3", "arrival_ls": 499.0} if (id64, body_id) == (10477373803, 3) else None


class TestBuildTarget(unittest.TestCase):
    def test_destination_in_this_system_named_from_db(self):
        live = {"system": {"name": "Sol", "id64": 10477373803},
                "status": {"destination": {"system": 10477373803, "body": 3, "name": "Earth"}}}
        d = shipview.build_target(live, FakeDb())["destination"]
        self.assertTrue(d["here"])
        self.assertEqual((d["name"], d["body"], d["arrival_ls"]), ("Earth", "Sol 3", 499.0))

    def test_destination_elsewhere_takes_the_fsd_name(self):
        live = {"system": {"name": "Sol", "id64": 10477373803},
                "target": {"name": "Alpha Centauri", "id64": 1, "star_class": "G"},
                "status": {"destination": {"system": 1, "body": 0, "name": "Alpha Centauri"}}}
        T = shipview.build_target(live, FakeDb())
        self.assertFalse(T["destination"]["here"])
        self.assertEqual(T["destination"]["system"], "Alpha Centauri")
        self.assertEqual(T["fsd"]["name"], "Alpha Centauri")

    def test_nothing_selected(self):
        T = shipview.build_target({"system": {"name": "Sol", "id64": 5}, "status": {}})
        self.assertEqual((T["destination"], T["fsd"], T["ship"]), (None, None, None))


class TestHunterExplained(unittest.TestCase):
    def test_hunter_is_explained(self):
        """5.4: the game's word 'Hunter' gets a tooltip in the SHIP target info and the DISPLAY page."""
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        def read(*rel):
            with open(os.path.join(base, "web", "js", *rel), encoding="utf-8") as fh:
                return fh.read()
        ship, disp, i18n = read("views", "ship.js"), read("views", "display.js"), read("i18n.js")
        self.assertRegex(ship, r"export const LEGAL_TIP = \{ Hunter: N_\(\"Hunter: wanted across systems \(global bounty\)\"\) \}")
        tip = "title: LEGAL_TIP[sh.legal] ? t(LEGAL_TIP[sh.legal]) : null"
        self.assertIn(tip, ship)
        self.assertIn(tip, disp)
        self.assertRegex(disp, r"import \{[^}]*\bLEGAL_TIP\b[^}]*\} from \"\./ship\.js\"")
        self.assertIn('"Hunter: wanted across systems (global bounty)": '
                      '"Hunter: systemübergreifend gesucht (globales Kopfgeld)"', i18n)


if __name__ == "__main__":
    unittest.main()
