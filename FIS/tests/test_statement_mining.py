# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4 activity time: mined rock brought back aboard from the carrier keeps
the flight to the sale a mining trip; a sale to the own carrier ends it."""

import unittest

from fis import statement

from .test_ledger_mining import MINER, ORBIS, OWN, PANTHER, at, fly, refined, sell, stats


class MiningContextTest(unittest.TestCase):
    """statement._Context: rock brought back aboard from the carrier keeps the flight a mining trip."""

    def trip(self, typ="tritium", bought=False):
        evs = ([fly(14, "10:00", MINER, 1_000_000)] + refined(14, "10:01", "tritium", 3)
               + [at(14, "10:10", "Docked", MarketID=OWN, StationType="FleetCarrier"),
                  at(14, "10:11", "CargoTransfer", Transfers=[{"Type": "tritium", "Count": 3, "Direction": "tocarrier"}]),
                  fly(15, "09:00", MINER, 2_000_000),
                  at(15, "09:01", "ShipyardSwap", ShipID=PANTHER, ShipType="panthermkii")])
        if bought:
            evs.append(at(15, "09:01", "MarketBuy", MarketID=OWN, Type=typ, Count=3, TotalCost=3))
        return evs + [at(15, "09:02", "CargoTransfer", Transfers=[{"Type": typ, "Count": 3, "Direction": "toship"}]),
                      at(15, "09:03", "Undocked"), at(15, "09:05", "FSDJump"), at(15, "09:10", "FSDJump"),
                      at(15, "09:15", "FSDJump"), at(15, "09:20", "Docked", MarketID=ORBIS),
                      sell(15, "09:21", typ, 3, 30_000)]

    def test_transfer_to_ship_keeps_mining_context(self):
        sec = statement.activity_time(self.trip())
        self.assertEqual(sec.get("mining"), 10 * 60 + 16 * 60)              # mining and the dock, the way to the sale
        self.assertNotIn("exploration", sec)

    def test_transfer_of_other_goods_is_no_mining(self):
        self.assertEqual(statement.activity_time(self.trip("gold")).get("exploration"), 16 * 60)
        self.assertEqual(statement.activity_time(self.trip("tritium", bought=True)).get("exploration"), 16 * 60)

    def test_sale_to_own_carrier_ends_mining_context(self):
        evs = ([fly(30, "08:00", MINER, 1_000_000), stats(30, "08:00")] + refined(30, "08:01", "tritium", 3)
               + [sell(30, "08:05", "tritium", 3, 30_000, paid=1, market=OWN),
                  at(30, "08:06", "Undocked"), at(30, "08:10", "FSDJump"), at(30, "08:15", "FSDJump")])
        self.assertEqual(statement.activity_time(evs).get("exploration"), 5 * 60)


if __name__ == "__main__":
    unittest.main()
