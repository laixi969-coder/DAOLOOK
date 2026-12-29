"""Regression fixtures from hiccai-idea ec1fd2b, with no external CLI or network at test time."""
import hashlib
import json
import unittest
from pathlib import Path

from server import idea_library


class IdeaLibraryTests(unittest.TestCase):
    def test_pinned_assets_and_coverage(self):
        folder = Path(idea_library.__file__).parent / "resources" / "hiccai-idea"
        source = json.loads((folder / "source.json").read_text(encoding="utf-8"))
        for name, digest in source["references"].items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest)

        cases = json.loads((folder / "cases-66.json").read_text(encoding="utf-8"))["cases"]
        self.assertEqual(len({c["id"] for c in cases}), 66)
        regions = {c["creative_leap"]: c["region"] for c in cases}
        expected = {oid for c in cases for oid in c["operator_ids"]}
        self.assertEqual(len(expected), 47)

        seen = set()
        for batch, case in enumerate(cases, start=1):
            with self.subTest(case=case["id"]):
                query = case["title"] + " " + case["industry"]
                plan = idea_library.retrieve(query, case["primary_medium"], batch)
                self.assertEqual(len(set(plan["traps"])), 3)
                self.assertEqual(len({r["key"] for r in plan["routes"]}), 3)
                used_industries = {trap.split(" · ", 1)[0] for trap in plan["traps"]}
                for route in plan["routes"]:
                    self.assertTrue(route["name"])
                    self.assertEqual(len(route["operators"]), 6)
                    self.assertEqual(len({op["id"] for op in route["operators"]}), 6)
                    for op in route["operators"]:
                        self.assertTrue(op["name"] and op["question"])
                        seen.add(op["id"])
                    self.assertEqual(len(route["examples"]), 2)
                    origins = set()
                    for example in route["examples"]:
                        industry, leap = example.split(" · ", 1)
                        origins.add(regions[leap])
                        self.assertNotIn(industry, used_industries)
                        used_industries.add(industry)
                    self.assertEqual(origins, {"domestic", "international"})
        self.assertEqual(seen, expected)

    def test_route_order_and_first_pair_match_upstream_seeds(self):
        fixtures = [
            ("咖啡 新品 小预算", "video", 1, ["C OP-S10 OP-N04", "E OP-V05 OP-N08", "D OP-M04 OP-V06"]),
            ("咖啡 新品 小预算", "video", 2, ["C OP-S10 OP-I06", "E OP-V05 OP-S05", "A OP-V07 OP-C02"]),
            ("Heinz 番茄 非赞助商", "visual", 1, ["A OP-V01 OP-C03", "D OP-V08 OP-V06", "E OP-A01 OP-N08"]),
            ("汽车 续航", "copy", 1, ["B OP-I04 OP-I01", "E OP-N08 OP-A03", "C OP-S08 OP-N04"]),
            ("电商 促销", "integrated", 3, ["D OP-M05 OP-V08", "E OP-S05 OP-A02", "C OP-I06 OP-S04"]),
            ("", "all", 1, ["A OP-V02 OP-C03", "D OP-V08 OP-M04", "E OP-A01 OP-N08"]),
        ]
        for query, medium, batch, pairs in fixtures:
            with self.subTest(query=query, medium=medium, batch=batch):
                plan = idea_library.retrieve(query, medium, batch)
                self.assertEqual([" ".join([r["key"], *(o["id"] for o in r["operators"][:2])])
                                  for r in plan["routes"]], pairs)

    def test_deterministic_private_query_and_isolated_results(self):
        args = ("Heinz 番茄 非赞助商 客户内部编号-123456", "visual", 1)
        first = idea_library.retrieve(*args)
        self.assertIn("番茄炒蛋运动会", first["traps"][0])
        self.assertIn("商业权衡", first["traps"][0])
        self.assertNotIn("内部编号", str(first))
        copy = idea_library.retrieve(*args)
        self.assertEqual(copy, first)
        copy["routes"][0]["operators"][0]["question"] = ""
        self.assertEqual(idea_library.retrieve(*args), first)

    def test_rejects_invalid_parameters(self):
        for args in ((None, "all", 1), ("咖啡", "poster", 1), ("咖啡", "video", 0), ("咖啡", "video", True)):
            with self.assertRaises(ValueError):
                idea_library.retrieve(*args)
