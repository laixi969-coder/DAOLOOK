"""End-to-end regressions for the domestic brand-memory & differentiation methodology upgrade.

Uses the synthetic coffee-class brief ("学员可在同一杯咖啡加奶前后分别试喝") across:
- reference creation, autonomous/original creation, regenerate ("再来一批"), single-draft rewrite/edit
- normal, insufficient-material, and inapplicable/internal-only scenarios
- asset authorization revocation & cross-project isolation
- team review boundaries, CSV/XLSX export, advisory hints, and overseas non-regression
"""
import csv
import importlib
import io
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

D = importlib.import_module("server.db")
from server import adapters, app, content_quality, jobs, skills
from tests.test_app import Client

COFFEE_FACT = "学员可在同一杯咖啡加奶前后分别试喝。周六下午店内咖啡体验课，限招6人，每人128元。店里提供器具和咖啡豆。"
THIN_FACT = "周末咖啡体验课，氛围很好，欢迎了解。"
INTERNAL_FACT = "内部成本每人35元，暂定计划下月拟推出拉花进阶班，禁止对外宣传。"


class BrandMemoryUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = D.DB_PATH
        D.DB_PATH = str(Path(self.temp.name) / "db.sqlite")
        D.init()
        app.RATE.clear()
        self.queue = patch.object(jobs.Q, "put")
        self.queue.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.c = Client(self.base)
        self.c.req("/api/auth/demo", "POST", {})
        self.p = self.c.req("/api/bootstrap")[1]["projects"][0]["id"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.queue.stop()
        D.DB_PATH = self.original_db
        self.temp.cleanup()

    def post(self, path, data, project=None):
        return self.c.req(path, "POST", {"project_id": project or self.p, **data})

    def ws(self, project=None):
        return self.c.req(f"/api/workspace?project_id={project or self.p}")[1]

    def add_asset(self, name, content, kind="产品信息", project=None):
        status, res = self.post("/api/assets", {"name": name, "kind": kind, "content": content}, project=project)
        self.assertEqual(status, 200, res)
        return res["id"]

    def test_release_published_for_domestic_only_and_preserves_admin_edits(self):
        release_keys = [k for k, _ in skills.RELEASES]
        self.assertIn("skill_release_2026_12_24_brand_memory", release_keys)
        new_release = dict(skills.RELEASES)["skill_release_2026_12_24_brand_memory"]
        for overseas_name in ("tiktok_original", "instagram_original", "youtube_original", "overseas_original"):
            self.assertNotIn(overseas_name, new_release)
        for p in ("xhs", "douyin"):
            for kind in ("creation", "original"):
                raw = new_release[f"{p}_{kind}"]
                cleaned = skills.creation_prompt(raw, p)
                self.assertIn("brand_memory", cleaned)
                self.assertNotIn("埋一个明确的评论区话题", cleaned)
                if p == "xhs":
                    self.assertNotIn("300-600 字", cleaned)
                    self.assertIn("空行", cleaned)
                self.assertNotRegex(cleaned, "用「XX」|唯一钥匙|点击率稳定|时代集体情绪锚点")
                custom = raw + "\n管理员自定义规则"
                self.assertEqual(skills.creation_prompt(custom, p), custom)

    def test_coffee_class_original_reference_regenerate_and_single_draft_edit(self):
        asset_id = self.add_asset("咖啡体验课资料", COFFEE_FACT)

        # 1. Autonomous / original creation (XHS + Douyin)
        for platform in ("xhs", "douyin"):
            status, r = self.post(
                "/api/original",
                {
                    "platform": platform,
                    "topic": "咖啡体验课",
                    "goal": "leads",
                    "assets": [asset_id],
                    "skip_question": True,
                },
            )
            self.assertEqual(status, 202, r)
            jobs.run(r["task_ids"][0])
            batch1 = [x for x in self.ws()["creations"] if x["task_id"] == r["task_ids"][0]]
            self.assertTrue(6 <= len(batch1) <= 8)
            self.assertEqual({x["data"]["direction"] for x in batch1}, set(adapters.DIRECTIONS[platform]))
            self.assertEqual(len({x["data"]["cover_text"] for x in batch1}), len(batch1))
            for item in batch1:
                d = item["data"]
                self.assertIn("加奶前后分别试喝", d["brand_memory"]["claim"])
                self.assertIn("无需出镜", d["brand_memory"]["visual_anchor"])
                self.assertIn("无需", d["brand_memory"]["shoot_mode"])
                self.assertEqual(d["evidence"][0]["asset_id"], asset_id)
                self.assertIn("加奶前后分别试喝", d["evidence"][0]["quote"])
                self.assertNotIn("brand_memory", d["body"])
                self.assertNotIn("内部假设", d["body"])
                self.assertNotRegex(content_quality.public_text(d), "名额仅剩|作为学员|学员们都说")
                if platform == "douyin":
                    self.assertTrue(d["hook"] and d["storyboard"] and d["shooting_list"])
                    self.assertIn("无需", " ".join(d["shooting_list"]))
                else:
                    self.assertTrue(d["comment_layout"]["pinned"]["text"])
                    self.assertRegex(" ".join(d["image_suggestions"]), "无出镜|无需出镜")

            # 2. Regenerate ("再来一批") on the same brief keeps brand memory while changing angles & covers
            brief_id = batch1[0]["source_id"]
            status, r2 = self.post(
                "/api/original",
                {
                    "platform": platform,
                    "topic": "咖啡体验课",
                    "goal": "leads",
                    "brief_id": brief_id,
                    "assets": [asset_id],
                    "skip_question": True,
                },
            )
            self.assertEqual(status, 202, r2)
            jobs.run(r2["task_ids"][0])
            batch2 = [x for x in self.ws()["creations"] if x["task_id"] == r2["task_ids"][0]]
            self.assertEqual(len(batch2), len(batch1))
            pairs1 = {(x["data"]["direction"], x["data"]["angle"]) for x in batch1}
            pairs2 = {(x["data"]["direction"], x["data"]["angle"]) for x in batch2}
            self.assertFalse(pairs1 & pairs2)
            covers1 = {x["data"]["cover_text"] for x in batch1}
            covers2 = {x["data"]["cover_text"] for x in batch2}
            self.assertFalse(covers1 & covers2)
            self.assertEqual(batch2[0]["data"]["brand_memory"]["claim"], batch1[0]["data"]["brand_memory"]["claim"])
            self.assertEqual(
                batch2[0]["data"]["brand_memory"]["visual_anchor"],
                batch1[0]["data"]["brand_memory"]["visual_anchor"],
            )

        # 3. Reference creation (analyze -> create)
        status, ar = self.post("/api/analyze", {"entry": "single", "platform": "xhs", "text": "https://www.xiaohongshu.com/explore/coffee1"})
        self.assertEqual(status, 202, ar)
        jobs.run(ar["task_ids"][0])
        source_id = self.ws()["sources"][0]["id"]
        status, cr = self.post(
            "/api/create",
            {"source_id": source_id, "assets": [asset_id], "requirements": "咖啡体验课", "goal": "leads", "skip_question": True},
        )
        self.assertEqual(status, 202, cr)
        jobs.run(cr["task_ids"][0])
        ref_batch = [x for x in self.ws()["creations"] if x["task_id"] == cr["task_ids"][0]]
        self.assertTrue(6 <= len(ref_batch) <= 8)
        self.assertIn("加奶前后分别试喝", ref_batch[0]["data"]["brand_memory"]["claim"])

        # 4. Single-draft edit + targeted rewrite preserve brand_memory and revision history
        cid = ref_batch[0]["id"]
        status, edited = self.post(
            f"/api/creations/{cid}/edit",
            {"revision": 0, "changes": {"cover_text": "加奶前后差在哪？"}},
        )
        self.assertEqual(status, 200, edited)
        self.assertEqual(edited["revision"], 1)
        self.assertIn("加奶前后分别试喝", edited["data"]["brand_memory"]["claim"])

        status, rw = self.post(
            f"/api/creations/{cid}/rewrite",
            {"revision": 1, "instruction": "只改正文，更口语一些"},
        )
        self.assertEqual(status, 202, rw)
        jobs.run(rw["task_ids"][0])
        after_rw = next(x for x in self.ws()["creations"] if x["id"] == cid)
        self.assertEqual(after_rw["revision"], 2)
        self.assertIn("加奶前后分别试喝", after_rw["data"]["brand_memory"]["claim"])

    def test_insufficient_and_inapplicable_materials_preserve_gaps_without_fabrication(self):
        thin_id = self.add_asset("简短资料", THIN_FACT)
        internal_id = self.add_asset("内部备忘", INTERNAL_FACT, kind="其他")

        for aid, forbidden in [(thin_id, "名额仅剩"), (internal_id, "35元")]:
            status, r = self.post(
                "/api/original",
                {"platform": "xhs", "topic": "咖啡体验课", "goal": "leads", "assets": [aid], "skip_question": True},
            )
            self.assertEqual(status, 202, r)
            jobs.run(r["task_ids"][0])
            batch = [x for x in self.ws()["creations"] if x["task_id"] == r["task_ids"][0]]
            for item in batch:
                d = item["data"]
                self.assertEqual(d["brand_memory"].get("claim", ""), "")
                self.assertTrue(d["brand_memory"].get("gap"))
                self.assertTrue(any("品牌专属依据" in m for m in d["missing"]))
                pub = content_quality.public_text(d)
                self.assertNotIn(forbidden, pub)
                self.assertNotIn("拉花进阶班", pub)
                self.assertNotIn("内部成本", pub)
                self.assertNotRegex(pub, "作为学员|学员们都说|名额仅剩")

    def test_impersonation_spots_and_preachy_checks(self):
        assets = [{"id": "a", "kind": "产品信息", "content": COFFEE_FACT}]
        # Legitimate grounded course description is NOT flagged as impersonation
        legit = {
            "title": "咖啡课怎么试味道",
            "cover_text": "加奶前后差在哪？",
            "body": "学员可在同一杯咖啡加奶前后分别试喝。周六下午店内咖啡体验课，限招6人，每人128元。你平时更常喝黑咖还是拿铁？",
            "cta": "你平时更常喝黑咖还是拿铁？",
            "audience": "咖啡新手",
            "value": "用同一杯加奶前后对比风味",
            "evidence": [{"asset_id": "a", "quote": "学员可在同一杯咖啡加奶前后分别试喝"}],
            "missing": [],
            "goal": "leads",
            "titles": ["咖啡课怎么试味道", "加奶前后差在哪？", "先尝黑咖再加奶"],
            "tags": ["咖啡课"],
            "comment_layout": {"atmosphere": ["你常喝黑咖还是拿铁？"], "knowledge": ["同一杯加奶前后分别试喝"], "pinned": {"text": "留言你的常喝口味"}},
        }
        res_legit = content_quality.assess(legit, assets, "xhs")
        self.assertFalse(any("冒充学员" in i for i in res_legit["issues"]), res_legit["issues"])

        # Impersonating a student + fake remaining spots MUST be caught by assess and stripped by filter
        bad = {
            **legit,
            "body": "作为学员我刚上完这门课，学员们都说超值，名额仅剩2个。学员可在同一杯咖啡加奶前后分别试喝。你平时更常喝黑咖还是拿铁？",
        }
        res_bad = content_quality.assess(bad, assets, "xhs")
        self.assertTrue(any("冒充学员" in i for i in res_bad["issues"]), res_bad["issues"])
        self.assertTrue(any("限时或库存" in i for i in res_bad["issues"]), res_bad["issues"])
        filtered = json.loads(json.dumps(bad))
        content_quality.annotate([filtered], assets, "xhs", "leads")
        self.assertNotIn("作为学员", filtered["body"])
        self.assertNotIn("学员们都说", filtered["body"])
        self.assertNotIn("名额仅剩2个", filtered["body"])

        # Preachy tone triggers advisory hint only (<=3 hints, never blocks delivery)
        preachy = {
            **legit,
            "body": "听我一句劝，真正聪明的人都懂怎么喝。学员可在同一杯咖啡加奶前后分别试喝。你平时更常喝黑咖还是拿铁？",
        }
        hints = content_quality.methodology_hints(preachy, "xhs")
        self.assertLessEqual(len(hints), 3)
        self.assertTrue(any("说教" in h for h in hints), hints)

    def test_asset_revocation_team_review_export_cross_project_and_overseas_isolation(self):
        asset_id = self.add_asset("咖啡体验课资料", COFFEE_FACT)
        status, r = self.post(
            "/api/original",
            {"platform": "xhs", "topic": "咖啡体验课", "goal": "leads", "assets": [asset_id], "skip_question": True},
        )
        self.assertEqual(status, 202, r)
        jobs.run(r["task_ids"][0])
        item = next(x for x in self.ws()["creations"] if x["task_id"] == r["task_ids"][0])
        cid = item["id"]
        digest = item["source_digest"]

        # Confirm readiness and send to team reviewer
        status, _ = self.post(f"/api/creations/{cid}/ready", {"revision": 0, "source_digest": digest})
        self.assertEqual(status, 200)
        reviewer = Client(self.base)
        reviewer.req("/api/auth/demo", "POST", {})
        reviewer_id = reviewer.req("/api/bootstrap")[1]["user"]["id"]
        self.assertEqual(self.post("/api/workbench", {"action": "member", "id": reviewer_id, "name": "审稿同事"})[0], 200)
        self.assertEqual(
            self.post(
                "/api/workbench",
                {"action": "assign", "id": cid, "kind": "creation", "reviewer": reviewer_id, "revision": 0, "digest": digest},
            )[0],
            200,
        )
        inbox = reviewer.req("/api/reviews")[1]
        self.assertEqual(len(inbox), 1)
        review_id = inbox[0]["id"]
        review_detail = reviewer.req(f"/api/reviews/{review_id}")[1]
        # Safe creative & shooting fields are visible; private evidence/assets/gaps are NOT leaked
        self.assertIn("cover_text", review_detail["copy"])
        self.assertIn("direction", review_detail["copy"])
        self.assertIn("brand_memory", review_detail["copy"])
        self.assertNotIn("evidence", review_detail["copy"])
        self.assertNotIn("topic_basis", review_detail["copy"])
        self.assertNotIn("gap", review_detail["copy"].get("brand_memory", {}))

        # Export CSV includes brand memory columns
        status, raw_csv = self.c.req(f"/api/export?project_id={self.p}", raw=True)
        self.assertEqual(status, 200)
        rows = list(csv.DictReader(io.StringIO(raw_csv.decode("utf-8-sig"))))
        row = next(x for x in rows if x["稿件ID"] == cid)
        self.assertIn("加奶前后分别试喝", row["品牌主张"])
        self.assertIn("无需出镜", row["共用视觉记忆"])
        self.assertTrue(row["拍摄方式"])

        # Revoke asset authorization (delete asset) -> invalidates readiness & pending team review
        status, _ = self.c.req(f"/api/assets/{asset_id}?project_id={self.p}", "DELETE")
        self.assertEqual(status, 200)
        fresh = next(x for x in self.ws()["creations"] if x["id"] == cid)
        self.assertTrue(fresh["readiness_stale"])
        self.assertIsNone(fresh["ready_at"])
        self.assertNotEqual(fresh["source_digest"], digest)
        self.assertEqual(reviewer.req(f"/api/reviews/{review_id}")[0], 409)
        self.assertEqual(reviewer.req("/api/reviews")[1], [])

        # Cross-project isolation
        status, proj2 = self.c.req("/api/projects", "POST", {"name": "第二个项目"})
        self.assertEqual(status, 200, proj2)
        p2 = proj2["id"]
        self.assertEqual(self.ws(p2)["creations"], [])
        self.assertEqual(self.ws(p2)["assets"], [])
        other_asset = self.add_asset("项目二资料", "茶艺体验课每人99元。", project=p2)
        self.assertEqual(
            self.post("/api/original", {"platform": "xhs", "topic": "越权测试", "assets": [other_asset], "skip_question": True}, project=self.p)[0],
            400,
        )

        # Overseas flow stays completely unaffected
        status, ov = self.post(
            "/api/original",
            {"platform": "tiktok", "topic": "Pour-over coffee workshop", "temporary": "Hand-brewed coffee tasting", "skip_question": True},
            project=p2,
        )
        self.assertEqual(status, 202, ov)
        jobs.run(ov["task_ids"][0])
        ov_items = [x for x in self.ws(p2)["creations"] if x["task_id"] == ov["task_ids"][0]]
        self.assertTrue(ov_items)
        self.assertTrue(ov_items[0]["data"].get("overseas"))
        self.assertNotIn("brand_memory", ov_items[0]["data"])

    def test_live_pipeline_carries_brand_memory_across_batches_and_rewrite(self):
        from server import access
        user = app.new_user("live@brand-memory.test", "test-password-123")
        self.c.req("/api/auth/login", "POST", {"email": "live@brand-memory.test", "password": "test-password-123"})
        p = self.c.req("/api/bootstrap")[1]["projects"][0]["id"]
        admin = app.new_user("admin@brand-memory.test", "test-admin-password", "admin")
        with D.db() as c:
            c.execute("BEGIN IMMEDIATE")
            access.approve(c, user, admin, "test_admin", preserve_balance=True)
            c.execute("UPDATE settings SET value='\"live\"' WHERE key='mode'")
        asset_id = self.add_asset("咖啡体验课资料", COFFEE_FACT, project=p)
        seen_payloads = []
        route = [("test", {"base_url": "https://example.invalid", "api_key": "test"}, "model")]
        batch_num = [0]

        def fake_request(url, key, payload, timeout, billing=None):
            user_msg = json.loads(payload["messages"][1]["content"])
            seen_payloads.append({"system": payload["messages"][0]["content"], "user": user_msg})
            if "draft" in user_msg:
                return {"choices": [{"message": {"content": json.dumps({"output": {"cover_text": "加奶前后差在哪？"}}, ensure_ascii=False)}}]}
            batch_num[0] += 1
            items = adapters.demo_outputs("xhs", "咖啡体验课", batch_num[0], [{"id": asset_id, "kind": "产品信息", "content": COFFEE_FACT}], "leads")
            for item in items:
                item.pop("demo", None)
                item["body"] = item["body"].replace("【演示稿】", "")
                item["missing"] = []
                item["topic_plan"]["answer"] = COFFEE_FACT
            return {"choices": [{"message": {"content": json.dumps({"outputs": items}, ensure_ascii=False)}}]}

        with patch.object(adapters, "candidates", return_value=route), patch.object(
            adapters, "request_json", side_effect=fake_request
        ), patch.object(adapters, "fetch_benchmark", return_value={"keyword": "咖啡体验课", "examples": [], "note": "无"}):
            # Batch 1
            st, r1 = self.post("/api/original", {"platform": "xhs", "topic": "咖啡体验课", "goal": "leads", "assets": [asset_id], "skip_question": True}, project=p)
            self.assertEqual(st, 202, r1)
            jobs.run(r1["task_ids"][0])
            b1 = [x for x in self.ws(p)["creations"] if x["task_id"] == r1["task_ids"][0]]
            self.assertEqual(len(b1), 8)
            source_id = b1[0]["source_id"]

            # Batch 2 ("再来一批") must pass brand_memory & cover_text in previous_outputs
            st, r2 = self.post("/api/original", {"platform": "xhs", "topic": "咖啡体验课", "goal": "leads", "brief_id": source_id, "assets": [asset_id], "skip_question": True}, project=p)
            self.assertEqual(st, 202, r2)
            jobs.run(r2["task_ids"][0])
            self.assertEqual(len(seen_payloads), 2)
            prev = seen_payloads[1]["user"]["previous_outputs"]
            self.assertEqual(len(prev), 8)
            self.assertIn("加奶前后分别试喝", prev[0]["brand_memory"]["claim"])
            self.assertTrue(prev[0]["cover_text"])

            # Single-draft targeted rewrite passes brand_memory in context and updates only cover_text
            cid = b1[0]["id"]
            st, rw = self.post(f"/api/creations/{cid}/rewrite", {"revision": 0, "instruction": "只改封面文案，更贴近日常选择"}, project=p)
            self.assertEqual(st, 202, rw)
            jobs.run(rw["task_ids"][0])
            self.assertIn("brand_memory", seen_payloads[2]["user"]["context"])
            updated = next(x for x in self.ws(p)["creations"] if x["id"] == cid)
            self.assertEqual(updated["data"]["cover_text"], "加奶前后差在哪？")
            self.assertEqual(updated["data"]["body"], b1[0]["data"]["body"])
            self.assertEqual(updated["data"]["brand_memory"]["claim"], b1[0]["data"]["brand_memory"]["claim"])

            # Published result feedback carries direction, cover_text and brand_memory into history_results
            st, acc = self.post("/api/assets", {"name": "主账号", "kind": "账号", "content": "@coffee"}, project=p)
            self.assertEqual(st, 200, acc)
            st, _ = self.post(f"/api/tracking/{cid}", {"status": "published", "account_id": acc["id"], "published_at": "2026-12-20T10:00:00Z"}, project=p)
            self.assertEqual(st, 200)
            st, _ = self.post(f"/api/results/{cid}", {"results": {"views": 1200, "leads": 18, "note": "问加奶前后区别的人多"}}, project=p)
            self.assertEqual(st, 200)
            hist = jobs.history_results(p, "xhs", "leads")
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["direction"], updated["data"]["direction"])
            self.assertEqual(hist[0]["cover_text"], "加奶前后差在哪？")
            self.assertIn("加奶前后分别试喝", hist[0]["brand_memory"]["claim"])

    def test_no_quota_asset_catches_fabricated_seats_and_student_quotes(self):
        no_quota_asset = [{"id": "a_nq", "kind": "产品信息",
                           "content": "手冲与拿铁风味体验课：学员可在同一杯咖啡加奶前后分别试喝，对比黑咖底味与加奶后的顺口度。现场提供器具与咖啡豆。"}]
        fabricated = {
            "title": "咖啡体验课每期仅限6席",
            "cover_text": "上期学员喝完直呼绝了",
            "body": "上期学员反馈喝完加奶前后差别太大了，每期仅限6席，名额不多抓紧预约。你想先试哪一杯？",
            "cta": "你想先试哪一杯？",
            "audience": "咖啡新手",
            "value": "了解试喝",
            "evidence": [{"asset_id": "a_nq", "quote": "学员可在同一杯咖啡加奶前后分别试喝"}],
            "tags": ["咖啡课"],
            "titles": ["咖啡体验课每期仅限6席", "加奶前后试喝", "手冲体验"],
            "missing": [],
            "goal": "leads",
            "comment_layout": {
                "atmosphere": ["上期学员都说好喝"],
                "knowledge": ["现场提供器具与咖啡豆"],
                "pinned": {"goal": "咨询", "text": "每期仅限6席，欢迎私信", "keep_on_top": "置顶"},
                "first_hour": "先置顶",
            },
        }
        res = content_quality.assess(fabricated, no_quota_asset, "xhs")
        self.assertTrue(any("冒充学员" in i for i in res["issues"]), res["issues"])
        self.assertTrue(any("名额" in i for i in res["issues"]), res["issues"])
        self.assertTrue(any("限时或库存" in i for i in res["issues"]), res["issues"])
        cleaned = json.loads(json.dumps(fabricated))
        content_quality.annotate([cleaned], no_quota_asset, "xhs", "leads")
        self.assertNotIn("上期学员反馈", cleaned["body"])
        self.assertNotIn("名额不多", cleaned["body"])
        self.assertNotIn("上期学员都说好喝", " ".join(cleaned["comment_layout"]["atmosphere"]))


if __name__ == "__main__":
    unittest.main()
