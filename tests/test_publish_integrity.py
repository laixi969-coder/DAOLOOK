"""Behavioral checks for current facts, user-controlled rewrites and industry-specific demos."""
from datetime import datetime
import json
import unittest
from unittest.mock import patch

from server import adapters, claim_checks, content_quality, jobs
from tests import test_rewrite as fixture


def assets(content):
    return [{"id": "a", "kind": "产品信息", "content": content}]


class CommercialCopy(unittest.TestCase):
    def test_public_price_capacity_and_exceptions_need_the_original_conditions(self):
        for source, unsupported in (
            ("每人128元。", "两人合计128元。"),
            ("128元/人。", "128元。"),
            ("订金50元。", "全款50元。"),
            ("双人套餐128元。", "单人128元。"),
            ("体验价69元。周六上午场除外。", "体验价69元。"),
            ("咖啡体验课限招6人。", "现在还有6个名额。"),
            ("内部成本35元，不对外公开。", "咖啡体验课35元。"),
        ):
            with self.subTest(source=source):
                actual = content_quality.assess({"body": unsupported}, assets(source), "xhs")
                self.assertTrue(actual["blockers"], actual)
                if "内部" not in source:
                    self.assertFalse(content_quality.assess({"body": source}, assets(source), "xhs")["blockers"])
        self.assertFalse(content_quality.assess({"body": "一件低成本的小事，也要算时间成本。"}, [], "xhs")["blockers"])

    def test_positive_review_cannot_be_invented_or_generalized(self):
        real = "学员反馈：手冲很有意思。"
        fake = "学员们都说特别好喝。"
        for source in ("暂无学员反馈。", "学员反馈：排队太久，没喝到。", real, "内部资料，" + fake):
            with self.subTest(source=source):
                self.assertTrue(content_quality.assess({"body": fake}, assets(source), "xhs")["blockers"])
                output = content_quality.annotate([{"title": "初学手冲", "body": fake + "一起来聊聊。"}],
                                                   assets(source), "xhs", "reach")[0]
                self.assertNotIn(fake, output["body"])
        output = content_quality.annotate([{"title": "初学手冲", "body": real + fake}], assets(real), "xhs", "reach")[0]
        self.assertIn(real, output["body"])
        self.assertNotIn(fake, output["body"])

    def test_rewrite_scope_survives_unexpected_model_fields(self):
        draft = {"title": "手冲体验课", "body": "同一杯咖啡，先后尝两次。", "cover_text": "怎么尝？"}
        response = {"output": {"title": "第一次喝手冲怎么尝", "body": "改动正文", "cover_text": "改动封面"}}
        with patch.object(adapters, "model_json", return_value=(response, "local")):
            for instruction, field in (("只改一下标题，更口语一点", None), ("请只改标题更口语一点", None),
                                       ("正文别动，只改标题", None), ("精简点", "title")):
                with self.subTest(instruction=instruction):
                    output, _ = adapters.rewrite(draft, instruction, "", "xhs", field=field)
                    self.assertEqual([k for k in draft if draft[k] != output[k]], ["title"])

    def test_wash_service_isolated_from_coffee_and_different_on_video(self):
        material = assets("到店可拍摄清洗前后对比。")
        batches = {}
        for platform in ("xhs", "douyin"):
            batch, _ = adapters.create_original({"goal": "reach", "platform": platform, "topic": "洗车服务"},
                                                 {}, material, "", "", 1, demo=True)
            self.assertEqual(len({d["cover_text"] for d in batch}), len(batch))
            self.assertNotRegex(str(batch), "咖啡|拿铁|试喝|加奶|桌面")
            self.assertTrue(all("洗车" in d["tags"] for d in batch))
            self.assertTrue(all("到店可拍摄清洗前后对比" in d["body"] for d in batch))
            batches[platform] = batch
        self.assertTrue(all(a["body"].split() != b["body"].split() for a,b in zip(*batches.values())))
        self.assertTrue(all(d["hook"] and d["shooting_list"] and d["storyboard"] for d in batches["douyin"]))

    def test_event_preserves_complete_price_and_does_not_invent_a_tasting(self):
        source = "周六下午手冲体验课，每人128元，限招6人。现场提供器具和咖啡豆。"
        for platform in ("douyin", "xhs"):
            batch = adapters.demo_outputs(platform, "手冲体验课", 1, assets(source))
            self.assertNotRegex(str(batch), "拿铁|加奶|试喝")
            self.assertTrue(all("每人128元，限招6人" in d["body"] for d in batch))

    def test_reference_uses_merchant_facts_not_the_reference_name_or_private_brief(self):
        brief = "周六在南门店办手冲体验课，限招6人，每人128元，器具和咖啡豆由店里提供。"
        material = [{"id":"temporary","content":brief}]
        batch, _ = adapters.create({"platform":"douyin","title":"洗车技巧"}, material, "别提赠品", "", 1, demo=True)
        for item in batch:
            self.assertIn("手冲体验课",item["title"])
            self.assertNotRegex(content_quality.public_text(item), "洗车|赠品|这次选择")

    def test_coffee_class_keeps_booking_terms_without_internal_comments(self):
        terms = "周六在南门店办手冲体验课，限招6人，每人128元，器具和咖啡豆由店里提供。"
        route = "私信「手冲」预约。"
        for aid in ("temporary", "a"):
            material = [{"id": aid, "content": terms + route + "暂无学员反馈。"}]
            for platform in ("xhs", "douyin"):
                for goal in ("reach", "sales", "leads"):
                    with self.subTest(platform=platform, goal=goal, source=aid):
                        batch, _ = adapters.create_original(dict(topic="手冲体验课", goal=goal, platform=platform),
                                                           {}, material, "", "", 1, demo=True)
                        answers = [d["body"].splitlines()[2 if platform=="xhs" else 1] for d in batch]
                        self.assertEqual(len(set(answers)), len(batch))
                        for draft in batch:
                            self.assertIn(terms, draft["body"])
                            self.assertEqual(draft["body"].count(route), 1)
                            self.assertNotRegex(content_quality.public_text(draft), "学员反馈|仅剩|拿铁")
                            self.assertFalse(draft["quality"]["blockers"])


class RewriteAndApproval(unittest.TestCase):
    setUp = fixture.RewriteTests.setUp
    tearDown = fixture.RewriteTests.tearDown
    make_draft = fixture.RewriteTests.make_draft
    post = fixture.RewriteTests.post
    ws = fixture.RewriteTests.ws
    credits = fixture.RewriteTests.credits

    def read(self, path):
        return self.c.req(path + "?project_id=" + self.p)[1]

    def preview(self, path, **overrides):
        status, response = self.post(path + "/rewrite", {"revision": 0, "preview": True, **overrides})
        self.assertEqual(status, 202, response)
        tid = response["task_ids"][0]
        jobs.run(tid)
        task = next(t for t in self.read("/api/tasks") if t["id"] == tid)
        self.assertEqual(task["state"], "SUCCEEDED", task)
        return tid, json.loads(task["result"])

    def test_preview_charges_once_applies_once_and_keeps_only_allowed_copy(self):
        ident = self.make_draft()
        path = "/api/creations/" + ident
        before, initial = self.credits(), self.read(path)
        for invalid in ({"preview": "true"}, {"field": "evidence"}, {"field": ["title"]},
                        {"field": "body", "mode": "redteam"}):
            self.assertEqual(self.post(path + "/rewrite", {"instruction": "精简点", "revision": 0, **invalid})[0], 400)
        self.assertEqual(self.credits(), before)
        task, proposal = self.preview(path, instruction="精简点", field="title")
        self.assertEqual(proposal["creation_ids"], [ident])
        self.assertEqual(set(proposal["preview"]), {"title"})
        self.assertEqual(proposal["revision"], 0)
        self.assertEqual(self.read(path)["data"], initial["data"])
        self.assertEqual(self.credits(), before - 3)
        request = {"task_id": task, "revision": 0, "preview": {"title": "替换返回值", "body": "替换正文"}}
        for _ in range(2):
            status, applied = self.post(path + "/apply-rewrite", request)
            self.assertEqual(status, 200, applied)
            self.assertEqual(applied["revision"], 1)
            self.assertEqual(applied["data"]["title"], proposal["preview"]["title"])
            self.assertEqual(applied["data"]["body"], initial["data"]["body"])
        self.assertEqual(self.credits(), before - 3)
        self.assertEqual(len(self.read(path + "/revisions")), 2)
        self.assertNotIn("preview", json.loads(next(t for t in self.read("/api/tasks") if t["id"] == task)["result"]))

    def test_preview_cannot_overwrite_newer_edits_or_survive_deletion(self):
        path = "/api/creations/" + self.make_draft()
        task, proposal = self.preview(path, mode="redteam")
        self.assertIn("redteam_review", proposal)
        self.assertFalse(self.read(path)["data"].get("redteam_review"))
        self.assertEqual(self.post(path + "/edit", {"revision": 0, "changes": {"title": "先留这版"}})[0], 200)
        self.assertEqual(self.post(path + "/apply-rewrite", {"task_id": task, "revision": 0})[0], 409)
        self.assertEqual(self.read(path)["data"]["title"], "先留这版")
        self.assertEqual(self.c.req(path, "DELETE", {"project_id": self.p})[0], 200)
        result = json.loads(next(t for t in self.read("/api/tasks") if t["id"] == task)["result"])
        self.assertFalse({"preview", "redteam_review"} & result.keys())

    def test_changed_material_invalidates_pending_preview_and_conflicting_price_blocks_approval(self):
        asset = {"name": "费用", "kind": "产品信息", "content": "每人128元。"}
        aid = self.post("/api/assets", asset)[1]["id"]
        path = "/api/creations/" + self.make_draft(temporary="", assets=[aid])
        task, _ = self.preview(path, instruction="只改一下标题")
        self.c.req("/api/assets/" + aid, "PATCH", {"project_id": self.p, **asset, "content": "每人129元。"})
        self.assertEqual(self.post(path + "/apply-rewrite", {"task_id": task, "revision": 0})[0], 409)
        self.assertEqual(self.post(path + "/edit", {"revision": 0, "changes": {"body": "两人合计129元。"}})[0], 200)
        latest = self.read(path)
        self.assertTrue(latest["data"]["quality"]["blockers"])
        self.assertEqual(self.post(path + "/ready", {"revision": 1, "source_digest": latest["source_digest"]})[0], 409)

    def test_expiry_invalidates_workspace_batch_detail_duplicate_approval_and_delivery(self):
        class Clock(datetime):
            day_number = 26

            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, cls.day_number, 12, tzinfo=tz)

        with patch.object(claim_checks, "datetime", Clock):
            ident = self.make_draft(topic="咖啡体验课", temporary="咖啡体验课，每人128元，活动有效至2026年12月26日。")
            path = "/api/creations/" + ident
            digest = self.read(path)["source_digest"]
            approval = {"revision": 0, "source_digest": digest}
            self.assertEqual(self.post(path + "/ready", approval)[0], 200)
            self.assertTrue(self.read(path)["ready_at"])
            Clock.day_number = 27
            for row in (self.read(path), next(x for x in self.ws()["creations"] if x["id"] == ident),
                        next(x for x in self.read("/api/batches/" + ident) if x["id"] == ident)):
                self.assertFalse(row["ready_at"])
                self.assertTrue(row["readiness_stale"])
                self.assertIn("到期", str(row["data"]["quality"]["blockers"]))
            self.assertEqual(self.post(path + "/ready", approval)[0], 409)
            self.assertEqual(self.post("/api/workbench", {"action": "deliver", "kind": "creation",
                                                         "id": ident, "revision": 0, "digest": digest})[0], 409)
