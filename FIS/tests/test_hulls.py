# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (user 22.12.2026): the ship drawings by landing pad size and task
(hulls.js) and the task of the ship flown (shipview.ship_task)."""
import json
import pathlib
import shutil
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fis import fleet, shipview  # noqa: E402

RUN = r"""
import fs from "fs";
const src = fs.readFileSync(process.argv[2] + "/hulls.js", "utf8").replace(/^import .*$/gm, "").replace(/^export /gm, "");
const node = (tag) => ({ tag, a: {}, kids: [], setAttribute(k, v) { this.a[k] = String(v); }, append(n) { this.kids.push(n); } });
const document = { createElementNS: (_ns, tag) => node(tag) };
const t = (s, v) => "<" + s.replace("{n}", v ? v.n : "") + ">";
const m = new Function("document", "t", "N_", "fmt", src + "; return { taskOf, whyText, halfHull, drawHull, hullIcon, sizeLadder, lineUp, TASK, LENGTH };")(
  document, t, (s) => s, (v, d) => v.toFixed(d).replace(".", ","));
const all = (n, out = []) => { out.push(n); n.kids.forEach((k) => all(k, out)); return out; };
const numbers = (n) => all(n).flatMap((k) => Object.values(k.a)).filter((v) => /NaN|undefined|Infinity/.test(v)).length;
const tasks = [...Object.keys(m.TASK), ""], sizes = ["S", "M", "L"];
const shape = (size, task) => m.halfHull(size, task, 100).map((p) => p.join()).join(" ");
let bad = 0, extra = [];
for (const s of sizes) for (const k of tasks) {
  const g = m.drawHull(node("svg"), 50, 10, 100, s, k, { detail: 1 }); bad += numbers(g);
  if (all(g).some((n) => n.a.class === "hf hf-" + k) !== (k !== "")) extra.push(s + k);
}
const icons = sizes.map((s) => { const g = m.hullIcon(s, "mining"); return all(g).find((n) => n.tag === "polygon").a.points.split(" ").map((p) => +p.split(",")[1]); });
const ladder = all(m.sizeLadder("M", "sar"));
const row = m.lineUp([{ size: "L", title: "one" }, { size: "S", current: true, title: "two" }, { size: "S", away: true, title: "three" }], "combat");
const r = (p, n) => ({ primary: p, roles: { [p]: n } });
console.log(JSON.stringify({
  bad, extra, forms: new Set(tasks.map((k) => shape("M", k))).size, tasks: tasks.length,
  jaws: m.halfHull("M", "mining", 100)[0], length: [m.LENGTH.S < m.LENGTH.M, m.LENGTH.M < m.LENGTH.L],
  iconLen: icons.map((y) => Math.round(Math.max(...y) - Math.min(...y))),
  ladder: ladder.filter((n) => n.tag === "g" && /^hull /.test(n.a.class)).map((n) => n.a.class), pads: ladder.filter((n) => /ladder-pad/.test(n.a.class || "")).map((n) => n.a.class),
  row: row.kids.map((n) => [n.a.class, all(n).find((k) => k.tag === "title").textContent]),
  task: [m.taskOf(r("mining", 5)), m.taskOf(r("combat", 3)), m.taskOf(r("combat", 2)), m.taskOf(null), m.taskOf({ primary: null, roles: {} })],
  why: [m.whyText("2 weapons, Shield Generator 4A, 1 boosters, 3 HRP"), m.whyText("28.7 ly, no scoop, DSS, Nomad hangar"), m.whyText("322 t cargo"), m.whyText(null)] }));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class HullsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "--input-type=module", "-", str(ROOT / "web" / "js" / "views")], input=RUN,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, r.stderr
        cls.r = json.loads(r.stdout)

    def test_every_task_has_its_own_form_in_every_size(self):
        self.assertEqual((self.r["bad"], self.r["extra"]), (0, []))
        self.assertEqual(self.r["forms"], self.r["tasks"])

    def test_the_length_says_the_pad_size(self):
        self.assertEqual(self.r["length"], [True, True])
        s, m, lg = self.r["iconLen"]
        self.assertTrue(s < m < lg, self.r["iconLen"])

    def test_only_the_own_size_is_lit(self):
        self.assertEqual(self.r["ladder"], ["hull hull-S dark", "hull hull-M lit", "hull hull-L dark"])
        self.assertEqual(self.r["pads"], ["ladder-pad", "ladder-pad on", "ladder-pad"])

    def test_the_line_up_names_and_marks_its_ships(self):
        self.assertEqual(self.r["row"], [["hull hull-L", "one"], ["hull hull-S lit", "two"], ["hull hull-S dark", "three"]])

    def test_a_task_needs_three_dots(self):
        self.assertEqual(self.r["task"], ["mining", "combat", "", "", ""])

    def test_the_reasons_speak_the_page_language(self):
        self.assertEqual(self.r["why"], [
            "<weapons: 2>, Shield Generator 4A, <shield boosters: 1>, <hull reinforcements: 3>",
            "28,7 ly, <no scoop>, DSS, <Nomad hangar>", "<322 t cargo>", ""])


class ServerWords(unittest.TestCase):
    """The reasons the server writes are the ones hulls.js can translate."""

    def test_every_word_is_known(self):
        js = (ROOT / "web" / "js" / "views" / "hulls.js").read_text(encoding="utf-8")
        for lo in ({"Modules": []}, {"Modules": [{"Slot": "Slot01_Size6", "Item": i} for i in (
                "int_fuelscoop_size4_class1", "int_buggybay_size4_class1", "int_dronecontrol_repair_size5_class1",
                "int_dronecontrol_fueltransfer_size5_class1")]}):
            for part in ", ".join(fleet.rate_loadout(lo)["why"].values()).split(", "):
                if part[:1].isdigit() or part == "DSS":
                    continue
                self.assertIn('N_("%s")' % part, js)


class ShipTaskTest(unittest.TestCase):
    MINER = {"ShipID": 7, "Ship": "lakonminer", "CargoCapacity": 322, "MaxJumpRange": 28.0, "Modules": [
        {"Slot": "MediumMiningHardpoint1", "Item": "hpt_mininglaser_fixed_medium"},
        {"Slot": "MediumMiningHardpoint2", "Item": "hpt_mininglaser_fixed_medium"},
        {"Slot": "Slot01_Size3", "Item": "int_refinery_size3_class5"},
        {"Slot": "Slot02_Size1", "Item": "int_dronecontrol_prospector_size1_class5"}]}

    class Ar:
        def __init__(self, vehicles):
            self.vehicles = vehicles

        def fleet(self):
            return {"ships": [{"id": 3, "vehicles": ["SRV Rhino"]}, {"id": 7, "vehicles": self.vehicles}]}

    def test_the_task_and_what_it_misses(self):
        got = shipview.ship_task(self.Ar([]), self.MINER)
        self.assertEqual(got["primary"], "mining")
        self.assertIn({"id": "mining.collector", "level": "required"}, got["missing"])
        self.assertNotIn("mining.limpets", [m["id"] for m in got["missing"]])       # not known is not missing

    def test_vehicles_are_those_of_this_ship(self):
        lo = {"ShipID": 7, "Modules": [{"Slot": "Slot01_Size4", "Item": "int_buggybay_size4_class1"}]}
        self.assertEqual(shipview.ship_task(self.Ar([]), lo)["roles"]["mining"], 0)
        self.assertEqual(shipview.ship_task(self.Ar(["SRV Rhino"]), lo)["roles"]["mining"], 2)

    def test_while_the_journals_are_read(self):
        self.assertEqual(shipview.ship_task(None, self.MINER)["primary"], "mining")

    def test_every_missing_check_has_a_text(self):
        js = (ROOT / "web" / "js" / "views" / "rolecheck.js").read_text(encoding="utf-8")
        self.assertIn("export const RULE_TEXT", js)
        for m in shipview.ship_task(None, self.MINER)["missing"]:
            self.assertIn('"%s": N_(' % m["id"], js)


if __name__ == "__main__":
    unittest.main()
