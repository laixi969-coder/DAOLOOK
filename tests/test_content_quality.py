"""Outcome selection, grounding, repetition and the real-results feedback loop."""
import copy
import csv
import io
import datetime
import json
import unittest
from unittest.mock import patch
from server import adapters, content_quality as quality, jobs
from tests import test_original as fixture


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.assets = [{"id": "product", "kind": "产品信息", "content": "冷萃挂耳每包12克，每盒10包。"}]
        self.output = {
            "title": "通勤咖啡怎么选", "body": "冷萃挂耳每包12克。你每天在哪喝咖啡？",
            "hook": "", "cover_text": "通勤怎么选", "titles": [], "tags": [], "missing": [],
            "audience": "通勤上班族", "value": "了解包装规格", "cta": "你每天在哪喝咖啡？",
            "evidence": [{"asset_id": "product", "quote": "冷萃挂耳每包12克"}],
        }
    def test_model_tag_markers_are_not_part_of_the_topic(self):
        output = {**self.output, "tags": ["#冷萃", "冷萃", "＃ 通勤咖啡", "##", "C#"]}
        draft = quality.annotate([output], self.assets, "xhs", "reach")[0]
        self.assertEqual(draft["tags"], ["冷萃", "通勤咖啡", "C#"])

    def test_basic_checks_do_not_claim_to_verify_effect(self):
        result = quality.assess(self.output, self.assets, "xhs")
        self.assertEqual(result["status"], "checked")
        self.assertIn("仍需核对", result["note"])
        self.assertNotIn("score", result)

    def test_placeholders_in_public_fields_and_comments_are_flagged(self):
        for field in ("body", "hook", "title", "cover_text", "cta"):
            output = {**self.output, field: "购买入口 XX"}
            self.assertTrue(any("未填写" in x for x in quality.assess(output, self.assets, "xhs")["issues"]))
        output = {**self.output, "comment_layout": {"pinned": {"text": "到XX店购买"}}}
        self.assertEqual(quality.assess(output, self.assets, "xhs")["status"], "needs_input")

    def test_reference_or_unselected_evidence_cannot_pass(self):
        for evidence in ([{"asset_id": "reference", "quote": "冷萃挂耳每包12克"}],
                         [{"asset_id": "product", "quote": "一周卖出一万盒"}], []):
            output = {**self.output, "evidence": evidence}
            self.assertFalse(quality.evidence_valid(output, self.assets))
            self.assertEqual(quality.assess(output, self.assets, "xhs")["status"], "needs_input")
        self.assertFalse(quality.evidence_valid(self.output, [{**self.assets[0], "kind": "图片"}]))

    def test_cta_must_be_in_the_public_body(self):
        output = {**self.output, "cta": "在评论告诉我你需要几盒"}
        self.assertTrue(any("下一步" in x for x in quality.assess(output, self.assets, "xhs")["issues"]))

    def test_reach_requires_a_takeaway_in_the_copy_not_a_sale(self):
        output = {**self.output, "body": "这款真的太棒了。记得收藏。", "cta": "记得收藏。"}
        draft = quality.annotate([output], self.assets, "xhs", "reach")[0]
        self.assertIn("收获", "".join(draft["missing"]))
        for body in ("冷萃挂耳每包12克。", "把每天喝的包数乘以出差天数，再按结果装进背包。"):
            good = {**self.output, "body": body + self.output["cta"]}
            quality.annotate([good], self.assets, "xhs", "reach")
            self.assertEqual(good["quality"]["status"], "checked", good)
            self.assertFalse(good["missing"])

    def test_leads_checks_the_actual_question_answer_and_citation_separately(self):
        from server import questions
        obs = [{"id": "q", "text": "每包多少克？", "source": "customer_quote"}]
        output = {**self.output, "title": "每包多少克？", "cta": "欢迎留言咨询。",
                  "topic_plan": {**questions.example(), "problem": "每包多少克？", "answer": "每包12克。",
                                 "refs": [{"id": "q", "quote": "每包多少克？"}]}}
        for body, quote, source, gap in [
            ("每包多少克？", "冷萃挂耳每包12克", "customer_quote", "回答"),
            ("每盒10包。", "每盒10包", "customer_quote", "回答"),
            ("冷萃挂耳每包12克。", "每盒10包", "customer_quote", "回答"),
            ("冷萃挂耳每包12克。", "冷萃挂耳每包12克", "hypothesis", "问题来源"),
            ("冷萃挂耳每包12克。", "冷萃挂耳每包12克", "customer_quote", ""),
        ]:
            with self.subTest(body=body, quote=quote, source=source):
                draft = {**output, "body": body + output["cta"], "missing": [],
                         "evidence": [{"asset_id": "product", "quote": quote}]}
                questions.attach([draft], [{**obs[0], "source": source}])
                quality.annotate([draft], self.assets, "xhs", "leads")
                if gap:
                    self.assertIn(gap, "".join(draft["missing"]))
                    self.assertEqual(draft["quality"]["status"], "needs_input")
                else:
                    self.assertEqual(draft["quality"]["status"], "checked", draft)
                    self.assertFalse(draft["missing"])

    def test_reference_trial_is_removed_and_not_used_as_evidence(self):
        reference = {"platform": "xhs", "title": "挂耳怎么选", "body": "支持七天试用。"}
        def model(prompt, schema, version, kind, validate):
            outputs = adapters.demo_outputs("xhs", "挂耳", 1)
            for i, item in enumerate(outputs):
                item.update(missing=[], evidence=self.output["evidence"], cta="欢迎留言。",
                            body=f"出差第{i+1}天。冷萃挂耳每包12克。支持七天试用。欢迎留言。")
            outputs[0].update(title="七天试用", cover_text="免费试用7天", hook="七天试用！")
            outputs[0]["titles"][0] = "7天试用"
            outputs[0]["comment_layout"]["pinned"]["text"] = "可以七天试用"
            outputs[1]["body"] = outputs[1]["body"].replace("支持七天试用。", "")
            validate({"outputs": outputs})
            return {"outputs": outputs}, "fixture"
        with patch.object(adapters, "model_json", side_effect=model):
            drafts, _ = adapters.create(reference, self.assets, "", "", 1, goal="reach", observations=[])
        for i, draft in enumerate(drafts):
            self.assertNotIn("试用", quality.public_text(draft))
            self.assertIn("冷萃挂耳每包12克", draft["body"])
            self.assertTrue(draft["title"] and draft["cover_text"])
            if i == 1:
                # A draft that never borrowed the offer needs no competitor policy.
                self.assertFalse(draft["missing"])
            else:
                self.assertIn("试用政策", "".join(draft["missing"]))
            self.assertEqual(draft["evidence"], self.output["evidence"])
        adapters.validate_creation({"outputs": drafts}, "xhs")

    def test_price_inquiry_is_not_a_reason_for_losing_a_customer(self):
        from server import questions
        obs = [{"id": "q", "source": "merchant_record", "text": "问多少钱，没再回复。"}]
        draft = {**self.output, "title": "顾客为什么嫌贵？", "body": "顾客因为嫌贵放弃购买。冷萃挂耳每包12克。欢迎留言。",
                 "cta": "欢迎留言。", "topic_plan": {**questions.example(), "problem": "多少钱？",
                  "answer": "每包12克。", "refs": [{"id": "q", "quote": "问多少钱"}]}}
        questions.attach([draft], obs)
        quality.annotate([draft], self.assets, "xhs", "leads")
        self.assertIn("询价", "".join(draft["missing"]))
        self.assertIn("价格", "".join(draft["missing"]))
        self.assertNotIn("嫌贵", quality.public_text(draft))
        self.assertEqual(draft["topic_basis"]["sources"][0]["text"], obs[0]["text"])

    def test_demo_goals_keep_their_label_and_no_internal_directions(self):
        demo = {}
        for goal in quality.GOALS:
            drafts, _ = adapters.create_original({"platform": "xhs", "topic": "挂耳", "goal": goal}, {},
                                                  [{**self.assets[0], "id": "temporary"}], "", "", 1, demo=True)
            draft = drafts[0]
            self.assertEqual(draft["topic_basis"]["status"], "demo")
            self.assertIn("演示稿", draft["body"])
            self.assertNotIn("[", quality.public_text(draft))
            self.assertEqual(any("购买入口" in m for m in draft["missing"]), goal == "sales")
            demo[goal] = draft["body"]
        self.assertEqual(len(set(demo.values())), 3)

    def test_sales_missing_route_leaves_one_action_and_no_fake_pressure(self):
        for end in ("立即下单。", "仅限今天，库存仅剩3件。点击链接下单 https://shop.invalid/a。", "私信咨询。"):
            draft = {**self.output, "body": "冷萃挂耳每包12克。" + end, "cta": end, "missing": []}
            quality.annotate([draft], self.assets, "douyin", "sales")
            self.assertIn("购买入口", "".join(draft["missing"]))
            self.assertNotRegex(quality.public_text(draft), "限今天|仅剩|链接|https|立即下单|请补")
            self.assertRegex(draft["cta"], "核对|确认|对照")
            self.assertEqual(draft["body"].count(draft["cta"]), 1)
            self.assertIn("每包12克", draft["body"])
            self.assertNotIn("购买入口", draft["body"])
        assets = [*self.assets, {"id": "store", "content": "可在京东下单。"}]
        good = {**self.output, "body": "冷萃挂耳每包12克。可在京东下单。", "cta": "可在京东下单。"}
        quality.annotate([good], assets, "xhs", "sales")
        self.assertEqual(good["quality"]["status"], "checked", good)
        self.assertEqual(good["cta"], "可在京东下单。")

    def test_cleaning_preserves_supported_sibling_and_removes_dangling_terms(self):
        assets = [*self.assets, {"id": "offer", "content": "A款七天试用。不支持私信下单。"}]
        draft = {**self.output, "body": "A款七天试用，B款七天试用。冷萃挂耳每包12克，免费试用7天。仅限新客。欢迎留言。",
                 "cta": "欢迎留言。"}
        quality.annotate([draft], assets, "xhs", "reach")
        self.assertEqual(draft["body"], "A款七天试用。冷萃挂耳每包12克。欢迎留言。")
        self.assertEqual(draft["hook"], "")
        draft = {**self.output, "body": "不支持私信下单。请留言。", "cta": "请留言。"}
        quality.annotate([draft], assets, "xhs", "sales")
        self.assertIn("购买入口", "".join(draft["missing"]))
        self.assertIn("不支持私信下单", draft["body"])

    def test_unrelated_answer_cannot_pass_by_repeating_the_wrong_fact_in_the_plan(self):
        draft = {**self.output, "body": "每盒10包。欢迎留言。", "cta": "欢迎留言。",
                 "topic_plan": {"problem": "每包多少克？", "answer": "每盒10包。"},
                 "topic_basis": {"status": "sourced", "sources": [{"quote": "每包多少克？"}]},
                 "evidence": [{"asset_id": "product", "quote": "每盒10包"}]}
        quality.annotate([draft], self.assets, "xhs", "leads")
        self.assertIn("重量", "".join(draft["missing"]))

    def test_real_route_in_demo_is_retained_without_prompting_for_it_again(self):
        assets = [{"id":"temporary", "content":"手冲课每人69元。私信「手冲」预约。"}]
        out, _ = adapters.create_original({"platform":"douyin","topic":"手冲","goal":"sales"}, {},
                                          assets,"","",1,demo=True)
        self.assertEqual(out[0]["body"].count("私信「手冲」预约"),1)
        self.assertNotIn("购买入口","".join(out[0]["missing"]))

    def test_model_receives_only_relevant_guidance_and_redacted_observations(self):
        calls = []
        def request(*args, **kwargs):
            calls.append(args[2]["messages"])
            return {"choices":[{"message":{"content":"{}"}}]}
        obs = {"id":"q","source":"customer_quote","text":"送给朋友的礼物，电话 13800001234",
               "reference":"https://private.invalid/42","context":"someone@example.org"}
        with patch.object(adapters, "candidates", return_value=[("test", {"base_url":"https://model.example","api_key":"test"}, "test")]), patch.object(adapters, "setting", return_value={"retries":0,"timeout":1}), patch.object(adapters, "request_json", side_effect=request):
            adapters.model_json({"question_observations":[obs]}, {}, "", "create")
            adapters.model_json({"brief":{"topic":"更换零件"},"history_results":[{"title":"检修"}]}, {}, "", "create")
        self.assertEqual(len(calls),2)
        first,second = (c[0]["content"] for c in calls)
        self.assertIn("付款人",first)
        self.assertNotIn("观察期",first)
        self.assertNotIn("付款人",second)
        self.assertIn("必要性",second)
        self.assertIn("观察期",second)
        sent = calls[0][1]["content"]
        self.assertIn("送给朋友",sent)
        self.assertNotRegex(sent,"13800001234|someone@|private.invalid")
        self.assertIn("13800001234",obs["text"])


    def test_punctuation_only_duplicates_rejected(self):
        for field in ("title", "body"):
            outputs = adapters.demo_outputs("xhs", "冷萃", 1)
            outputs[1][field] = outputs[0][field] + " ！"
            with self.assertRaisesRegex(ValueError, "标点"):
                adapters.validate_creation({"outputs": outputs}, "xhs")

    def test_fabricated_citation_is_a_retryable_validation_error(self):
        outputs = adapters.demo_outputs("xhs", "冷萃", 1)
        outputs[0]["evidence"] = [{"asset_id": "product", "quote": "一周卖出一万盒"}]
        with self.assertRaisesRegex(ValueError, "原文"):
            adapters.validate_grounded_creation({"outputs": outputs}, "xhs", [], self.assets)

    def test_expired_temporary_cannot_be_reused_before_cleanup(self):
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=25)).isoformat()
        fresh = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self.assertEqual(quality.reusable_temporary({"temporary": "资料"}, old, 24), "")
        self.assertEqual(quality.reusable_temporary({"temporary": "资料"}, fresh, 24), "资料")

    def test_results_keep_unknown_distinct_from_zero_and_reject_invalid(self):
        self.assertEqual(quality.clean_results({"leads": 0, "views": None}), {"leads": 0, "note": ""})
        for bad in ({"views": True}, {"leads": -1}, {"orders": 1.2}, {"spend": float("nan")}, {"spend": float("inf")}, {"views": "100"}, {"score": 99}):
            with self.assertRaises(ValueError):
                quality.clean_results(bad)

    def test_duplicate_model_objects_are_not_silently_accepted_or_echoed(self):
        requests = []
        def respond(url, key, payload, timeout, **kwargs):
            requests.append(copy.deepcopy(payload["messages"]))
            return {"choices":[{"message":{"content":'{"private":"敏感原文"}{}' if len(requests)==1 else '{"ok":true}'}}]}
        options = [("test", {"base_url":"https://model.example", "api_key":"test"}, "test")]
        with patch.object(adapters,"candidates",return_value=options), patch.object(adapters,"request_json",side_effect=respond):
            with patch.object(adapters,"setting",return_value={"retries":0,"timeout":1}), self.assertRaises(ValueError):
                adapters.model_json({}, {}, "", "rewrite")
            self.assertEqual(len(requests),1)
            requests.clear()
            with patch.object(adapters,"setting",return_value={"retries":1,"timeout":1}):
                result,_=adapters.model_json({}, {}, "", "rewrite")
            self.assertEqual(result,{"ok":True})
            self.assertEqual(len(requests),2)
            self.assertIn("一个 JSON", requests[-1][-1]["content"])
            self.assertNotIn("敏感原文",str(requests))
    def test_retry_receives_actionable_feedback(self):
        calls = []
        def request(*args, **kwargs):
            calls.append(copy.deepcopy(args[2]))
            return {"choices": [{"message": {"content": "{}"}}]}
        count = 0
        def validate(result):
            nonlocal count
            count += 1
            if count == 1:
                raise ValueError("事实引用必须来自本次资料")
        with patch.object(adapters, "candidates", return_value=[("test", {"base_url": "https://model.example", "api_key": "test"}, "test")]), patch.object(adapters, "setting", return_value={"retries": 1, "timeout": 1}), patch.object(adapters, "request_json", side_effect=request):
            adapters.model_json({}, {}, "旧提示词", "create", validate)
        self.assertEqual(len(calls), 2)
        self.assertIn("事实引用", calls[1]["messages"][-1]["content"])
        self.assertIn("业务事实只来自 assets", calls[0]["messages"][0]["content"])

    def test_both_generation_routes_receive_goal_and_real_feedback(self):
        seen = []
        history = [{"title": "选择咖啡", "results": {"leads": 3}}]
        def model(prompt, schema, version, kind, validator):
            seen.append(prompt)
            return {"outputs": adapters.demo_outputs("xhs", "冷萃", 1)}, "test"
        with patch.object(adapters, "model_json", side_effect=model):
            outputs, _ = adapters.create({"platform": "xhs", "title": "参考"}, self.assets, "", "", 1, goal="reach", history_results=history)
            original, _ = adapters.create_original({"platform": "xhs", "topic": "冷萃", "goal": "sales"}, {}, self.assets, "", "", 1, history_results=history)
        self.assertEqual(seen[0]["objective"]["goal"], "reach")
        self.assertEqual(seen[1]["objective"]["goal"], "sales")
        self.assertTrue(all(p["history_results"] == history for p in seen))
        self.assertTrue(all(o["goal"] == "reach" and "demo" not in o for o in outputs))
        self.assertTrue(all(o["goal"] == "sales" for o in original))


class OutcomeApiTests(unittest.TestCase):
    setUp = fixture.OriginalTests.setUp
    tearDown = fixture.OriginalTests.tearDown
    post = fixture.OriginalTests.post
    ws = fixture.OriginalTests.ws
    run_task = fixture.OriginalTests.run_task

    def generate(self, goal="sales"):
        status, r = self.post("/api/original", {"platform": "xhs", "topic": "冷萃咖啡", "temporary": "冷萃挂耳每包12克", "goal": goal, "skip_question": True})
        self.assertEqual(status, 202, r)
        self.run_task(r)
        return r

    def test_goal_and_temporary_survive_repeat(self):
        r = self.generate()
        status, repeat = self.post("/api/original", {"brief_id": r["brief_id"], "skip_question": True})
        self.assertEqual(status, 202, repeat)
        self.run_task(repeat)
        self.assertEqual(len(self.ws()["creations"]), 16)
        self.assertTrue(all(c["data"]["goal"] == "sales" for c in self.ws()["creations"]))
        with fixture.D.db() as c:
            payload = json.loads(c.execute("SELECT payload FROM tasks WHERE id=?", (repeat["task_ids"][0],)).fetchone()[0])
        self.assertEqual(payload["temporary"], "冷萃挂耳每包12克")

    def test_invalid_goal_does_not_freeze_credits(self):
        balance = self.c.req("/api/bootstrap")[1]["credits"]
        for value in ("viral", [], None, 42):
            status, _ = self.post("/api/original", {"platform": "xhs", "topic": "咖啡", "temporary": "业务", "goal": value})
            self.assertEqual(status, 400)
        self.assertEqual(self.c.req("/api/bootstrap")[1]["credits"], balance)

    def test_expired_repeat_fails_before_billing(self):
        r = self.generate()
        with fixture.D.db() as c:
            c.execute("UPDATE tasks SET updated_at='2000-01-01T00:00:00+00:00' WHERE id=?", (r["task_ids"][0],))
        balance = self.c.req("/api/bootstrap")[1]["credits"]
        self.assertEqual(self.post("/api/original", {"brief_id": r["brief_id"]})[0], 400)
        self.assertEqual(self.c.req("/api/bootstrap")[1]["credits"], balance)

    def test_results_round_trip_isolation_and_history_scope(self):
        self.generate()
        creation = self.ws()["creations"][0]
        cid = creation["id"]
        status, _ = self.post("/api/results/" + cid, {"results": {"views": 200, "leads": 0, "orders": 2, "spend": 10.5}})
        self.assertEqual(status, 200)
        result = next(c for c in self.ws()["creations"] if c["id"] == cid)["results"]
        self.assertEqual(result["orders"], 2)
        self.assertEqual(result["leads"], 0)
        exported = self.c.req(f"/api/export?project_id={self.p}", raw=True)[1].decode("utf-8-sig")
        exported_row = next(r for r in csv.DictReader(io.StringIO(exported)) if r["稿件ID"] == cid)
        self.assertEqual(exported_row["有效咨询"], "0")
        self.assertEqual(exported_row["创作目标"], "更多人下单")
        self.assertEqual(exported_row["推广花费"], "10.5")
        self.assertEqual(jobs.history_results(self.p, "xhs", "sales"), [])  # Unpublished demo never informs generation.
        self.post("/api/tracking/" + cid, {"status": "published"})
        self.assertEqual(jobs.history_results(self.p, "xhs", "sales"), [])
        with fixture.D.db() as c:
            output = creation["data"]
            output.pop("demo")
            c.execute("UPDATE creation_outputs SET data=? WHERE id=?", (json.dumps(output), cid))
        self.assertEqual(len(jobs.history_results(self.p, "xhs", "sales")), 1)
        for project, platform, goal in ((self.p, "douyin", "sales"), (self.p, "xhs", "reach"), ("other", "xhs", "sales")):
            self.assertEqual(jobs.history_results(project, platform, goal), [])
        other = self.post("/api/projects", {"name": "另一个项目"})[1]["id"]
        status, _ = self.c.req("/api/results/" + cid, "POST", {"project_id": other, "results": {"orders": 9}})
        self.assertEqual(status, 404)
        self.c.req("/api/creations/" + cid, "DELETE", {"project_id": self.p})
        self.assertEqual(self.post("/api/results/" + cid, {"results": {"orders": 9}})[0], 404)
        self.assertEqual(jobs.history_results(self.p, "xhs", "sales"), [])

    def test_recreation_cannot_reinterpret_an_original_brief_as_reference(self):
        r = self.generate()
        self.assertEqual(self.post("/api/create", {"source_id": r["brief_id"]})[0], 400)

    def test_live_recreation_requires_own_material_before_billing(self):
        source = self.ws()["sources"][0]["id"]
        with fixture.D.db() as c:
            c.execute("UPDATE settings SET value='\"live\"' WHERE key='mode'")
        balance = self.c.req("/api/bootstrap")[1]["credits"]
        self.assertEqual(self.post("/api/create", {"source_id": source})[0], 400)
        self.assertEqual(self.c.req("/api/bootstrap")[1]["credits"], balance)


class MethodologyHintsTests(unittest.TestCase):
    """Daolook 方法论 v1 自检：结构性提示，不阻塞、不预测流量。"""

    setUp = fixture.OriginalTests.setUp
    tearDown = fixture.OriginalTests.tearDown

    def setUp(self):
        fixture.OriginalTests.setUp(self)
        self.output = {
            "goal": "sales",
            "title": "冷萃挂耳",
            "titles": [],
            "hook": "",
            "body": "这款挂耳很适合日常喝，风味平衡，包装也好看。你平时喜欢喝什么咖啡？",
            "cta": "你平时喜欢喝什么咖啡？",
            "tags": [],
            "missing": [],
            "audience": "通勤上班族",
            "value": "了解挂耳咖啡怎么选",
            "comment_layout": {"pinned": {"text": "欢迎聊聊你的口味"}, "atmosphere": [], "knowledge": []},
        }

    def test_sales_without_purchase_path_is_hinted(self):
        hints = quality.methodology_hints(self.output, "xhs")
        self.assertTrue(any("购买或咨询路径" in h for h in hints))

    def test_sales_with_purchase_path_not_hinted(self):
        output = {
            **self.output,
            "title": "45 元的冷萃挂耳怎么选",
            "cta": "点击链接下单，或私信咨询",
            "body": "12 克一包 45 元，小店链接下单。你平时喜欢喝什么咖啡？",
            "comment_layout": {"pinned": {"text": "点击链接下单，有问题私信我"}, "atmosphere": [], "knowledge": []},
        }
        self.assertEqual(quality.methodology_hints(output, "xhs"), [])

    def test_goal_specific_cta_hints(self):
        leads = {**self.output, "goal": "leads", "cta": "这款挂耳很好喝", "body": "12 克一包。你平时喜欢喝什么咖啡？"}
        self.assertTrue(any("邀请读者提问或私信" in h for h in quality.methodology_hints(leads, "xhs")))
        reach = {**self.output, "goal": "reach", "cta": "这款挂耳很好喝", "body": "12 克一包。你平时喜欢喝什么咖啡？"}
        self.assertTrue(any("收藏、关注" in h for h in quality.methodology_hints(reach, "xhs")))

    def test_actionable_checklist_and_reader_question_are_recognized(self):
        question = "你会把图案绣在袖口还是口袋？"
        body = ("剪刀已经碰到吊牌了，才想起还想加个刺绣？先把剪刀放下。包装前，留张检查单。\n"
                "□ 属于店内指定布制商品。\n□ 衬衫尚未使用。\n□ 没有提前洗涤。\n□ 吊牌仍然完好。\n"
                "摊开衬衫，想想对方平时会不会把袖子卷起来。")
        draft = {**self.output, "title": "衬衫刺绣前能剪吊牌吗？", "goal": "reach",
                 "body": body + question, "cta": question}
        self.assertEqual(quality.methodology_hints(draft, "xhs"), [])
        self.assertEqual(quality.goal_gaps(draft, []), [])
        self.assertTrue(quality.goal_gaps({**draft, "body": "□\n□\n" + question}, []))
        action = "把这张图截下来。"
        plan = {**draft, "body": "先在草图上画一个实线框，标出插座位置。" + action, "cta": action}
        self.assertFalse(quality.goal_gaps(plan, []))
        self.assertFalse(quality.goal_gaps({**plan, "body": "用实线框标出现在的插座。" + action}, []))
        table = {**plan, "body": "开始时间 → 累计读数\n刚开始 → 50克\n40秒 → 150克\n" + body[:48] * 2 + action}
        self.assertFalse(any("可收藏" in s for s in quality.methodology_hints(table, "xhs")))
        self.assertFalse(any("收藏、关注" in s for s in quality.methodology_hints(plan, "xhs")))

    def test_hook_element_hint(self):
        output = {**self.output, "cta": "链接下单", "title": "一款不错的咖啡", "titles": ["好咖啡推荐"]}
        hints = quality.methodology_hints(output, "xhs")
        self.assertTrue(any("钩子要素" in h for h in hints))
        ok = {**output, "title": "通勤第 3 年，我囤的挂耳", "cta": "链接下单"}
        self.assertFalse(any("钩子要素" in h for h in quality.methodology_hints(ok, "xhs")))

    def test_specificity_and_douyin_hook(self):
        output = {
            **self.output,
            "title": "45 元的冷萃挂耳怎么选",
            "cta": "点击链接下单，或私信咨询",
            "comment_layout": {"pinned": {"text": "链接下单，有问题私信我"}, "atmosphere": [], "knowledge": []},
        }
        hints = quality.methodology_hints(output, "xhs")
        self.assertTrue(any("具体细节" in h for h in hints))
        douyin = {
            "goal": "leads", "title": "挂耳咖啡实测", "hook": "同事都问我这杯是什么",
            "body": "第 3 天实测，12 克一包。想喝的评论区问我。", "cta": "想喝的评论区问我",
        }
        self.assertEqual(quality.methodology_hints(douyin, "douyin"), [])

    def test_pinned_conversion_for_sales(self):
        output = {**self.output, "cta": "链接下单", "comment_layout": {"pinned": {"text": "喜欢可以聊聊"}, "atmosphere": [], "knowledge": []}}
        hints = quality.methodology_hints(output, "xhs")
        self.assertTrue(any("置顶评论" in h for h in hints))

    def test_hints_are_advisory_only(self):
        result = quality.assess({**self.output, "evidence": [{"asset_id": "p", "quote": "冷萃挂耳每包12克"}]},
                                [{"id": "p", "kind": "产品信息", "content": "冷萃挂耳每包12克，每盒10包。"}], "xhs")
        self.assertEqual(result["status"], "checked")
        self.assertTrue(result["hints"])
        self.assertTrue(all("不预测" in result["note"] for _ in [0]))

    def test_methodology_release_and_instruction(self):
        with fixture.D.db() as c:
            rows = c.execute("SELECT prompt FROM skill_versions WHERE name='xhs_creation' AND status='Published'").fetchall()
            douyin = c.execute("SELECT prompt FROM skill_versions WHERE name='douyin_creation' AND status='Published'").fetchall()
            xhs_orig = c.execute("SELECT prompt FROM skill_versions WHERE name='xhs_original' AND status='Published'").fetchall()
            analysis = c.execute("SELECT prompt FROM skill_versions WHERE name='xhs_analysis' AND status='Published'").fetchall()
            overseas_live = c.execute("SELECT prompt FROM skill_versions WHERE name='overseas_original' AND status='Published'").fetchall()
        self.assertTrue(any("Daolook 方法论 v1" in r["prompt"] for r in rows))
        self.assertTrue(any("hiccai-baokuan" in r["prompt"] for r in rows))
        self.assertTrue(any("强反差" in r["prompt"] for r in douyin))
        self.assertTrue(any("5 秒一钩子" in r["prompt"] for r in douyin))
        self.assertTrue(any("超级模因" in r["prompt"] for r in xhs_orig))
        self.assertTrue(any("超级模因" in r["prompt"] for r in analysis))
        self.assertTrue(any("去 Logo 不可替代测试" in r["prompt"] for r in overseas_live))
        self.assertIn("钩子要素", adapters.creation_instruction("xhs"))
        self.assertIn("创意算子", adapters.creation_instruction("douyin"))
        self.assertIn("去 Logo 测试", adapters.creation_instruction("xhs"))

    def test_baokuan_ai_cliche_and_carrier_pitfall_hints(self):
        ai_draft = {
            **self.output,
            "title": "45 元冷萃怎么选",
            "cta": "点击链接下单",
            "body": "在这个快节奏的时代，12 克冷萃重新定义你的咖啡体验，小店链接下单。",
            "comment_layout": {"pinned": {"text": "小店链接下单"}, "atmosphere": [], "knowledge": []},
        }
        hints = quality.methodology_hints(ai_draft, "xhs")
        self.assertTrue(any("AI 套话" in h for h in hints), hints)

        hard_diversion = {
            **self.output,
            "title": "45 元冷萃怎么选",
            "cta": "点击链接下单",
            "body": "12 克一包 45 元，加微信领资料，小店链接下单。",
            "comment_layout": {"pinned": {"text": "小店链接下单"}, "atmosphere": [], "knowledge": []},
        }
        hints = quality.methodology_hints(hard_diversion, "xhs")
        self.assertTrue(any("硬导流" in h for h in hints), hints)

        douyin_bad = {
            "goal": "leads",
            "title": "挂耳咖啡怎么选",
            "hook": "哈喽大家好，今天给大家分享一款挂耳",
            "body": "第 3 天实测，12 克一包，想喝的评论区问我，点赞关注下期再见。",
            "cta": "想喝的评论区问我",
        }
        dy_hints = quality.methodology_hints(douyin_bad, "douyin")
        self.assertTrue(any("寒暄" in h for h in dy_hints), dy_hints)
        self.assertTrue(any("提前收尾" in h for h in dy_hints), dy_hints)


if __name__ == "__main__":
    unittest.main()
