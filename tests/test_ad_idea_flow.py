"""Commercial creative flow through HTTP, queued work and the provider boundary."""
import json
import os
import unittest
from unittest.mock import patch

from server import adapters, content_quality, jobs, overseas
from tests import test_original as fixture


FACT = "学员可在同一杯咖啡加奶前后分别试喝。周六下午店内咖啡体验课，限招6人，每人128元。店里提供器具和咖啡豆。"
BRIEF = {"topic": "咖啡体验课", "temporary": FACT, "creative_mode": "commercial", "skip_question": True}
IDEAS = (("一杯喝两次", "奶线当分界", "先猜哪杯是拿铁"), ("杯底做刻度", "一勺奶的倒放", "同桌各选一口"))
BLACKLIST = ["咖啡豆慢镜头飞溅", "晨光里的笑脸", "价签弹窗倒计时"]


class CommercialFlowTests(unittest.TestCase):
    post = fixture.OriginalTests.post
    ws = fixture.OriginalTests.ws
    run_task = fixture.OriginalTests.run_task

    def setUp(self):
        fixture.OriginalTests.setUp(self)
        self.addCleanup(fixture.OriginalTests.tearDown, self)
        fixture.OriginalTests.formal_account(self)
        with fixture.D.db() as db:
            db.execute("UPDATE settings SET value='\"live\"' WHERE key='mode'")
        self.requests = []
        self.fail_review = False
        for method, options in (
            ("fetch_benchmark", {"return_value": {"examples": []}}),
            ("candidates", {"return_value": [("test", {"base_url": "https://example.invalid", "api_key": "-"}, "model")]}),
            ("request_json", {"side_effect": self.provider}),
        ):
            mocked = patch.object(adapters, method, **options)
            mocked.start()
            self.addCleanup(mocked.stop)
            if method == "candidates":
                self.route_patch = mocked

    def test_local_codex_through_real_creation_queue_state(self):
        from tests.test_codex_provider import MODEL, OPERATION, response
        self.route_patch.stop()
        status, reply = self.post("/api/original", {**BRIEF, "platform": "xhs"})
        self.assertEqual(status, 202)
        with fixture.D.db() as db:
            owner = db.execute("SELECT user_id FROM projects WHERE id=?", (self.p,)).fetchone()[0]

        def turn(command, **kwargs):
            user = json.loads(kwargs["input"].split("【user】\n")[-1])
            return response(text=json.dumps(self.batch(user), ensure_ascii=False))

        env = {"HOST": "127.0.0.1", "DAOLOOK_PUBLIC_ORIGIN": "https://localhost:8743",
               "DAOLOOK_CODEX_MODEL": MODEL, "DAOLOOK_CODEX_USER": owner,
               "DAOLOOK_EXTERNAL_PRICES": json.dumps({OPERATION: {"input_per_million": 1, "output_per_million": 1}})}
        with patch.dict(os.environ, env), patch("server.codex_provider.subprocess.run", side_effect=turn) as cli:
            task, = self.run_task(reply)
        self.assertEqual(task["state"], "SUCCEEDED", task["error"])
        self.assertEqual(task["model"], "codex/" + MODEL)
        self.assertEqual(cli.call_count,1)
        rows = self.ws()["creations"]
        result = json.loads(task["result"])
        self.assertEqual(result["review_source"], "rules")
        self.assertEqual(result["recommended_id"], rows[0]["id"])
        self.assertEqual(result["creation_ids"][0], rows[0]["id"])
        self.assertEqual(rows[0]["platform_review"]["rank"], 1)
        self.assertTrue(all(not row["picked_at"] and not row["saved"] for row in rows))
        self.assertTrue(all("platform_review" not in row["data"] for row in rows))
        self.assertGreaterEqual(len(rows), 6)
        self.assertEqual({r["data"]["ad_idea"]["focus"] for r in rows}, {"click"})

    def provider(self, url, key, payload, timeout, billing=None):
        messages = payload["messages"]
        user = json.loads(messages[1]["content"])
        self.requests.append((messages[0]["content"], user))
        if "draft" in user:
            reply = {"output": {"cover_text": "同一杯加奶前后怎么尝？", "ad_idea": {"idea": "擅自改写"}}}
        else:
            reply = self.batch(user)
        return {"choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}}]}

    def batch(self, user):
        source = user.get("brief") or user["reference"]
        platform, assets, batch = source["platform"], user["assets"], user["batch"]
        abroad = platform in overseas.PLATFORMS
        outputs = (overseas.demo_outputs(source, assets, batch) if abroad
                   else adapters.demo_outputs(platform, BRIEF["topic"], batch, assets, "leads"))
        for output in outputs:
            output.pop("demo", None)
            output["body"] = output["body"].replace("【演示稿】", "")
            output["topic_plan"]["answer"] = FACT
            output["missing"] = []
        if "ad_cards" not in user:
            outputs[0].update(ad_idea={"score": 100}, ad_route="A")
            return {"outputs": outputs}
        routes = []
        for i, card in enumerate(user["ad_cards"]["routes"]):
            routes.append({
                "key": card["key"], "operators": [o["id"] for o in card["operators"]],
                "idea": IDEAS[batch - 1][i], "anchor": "咖啡体验课" if abroad else "同一杯咖啡",
                "leap": ("同一杯代替两只杯子", "倒奶的界线代替剪辑", "猜错杯数揭开体验流程")[i],
                "hook": ("邀朋友数杯子", "截下颜色变化", "猜下一口风味")[i],
                "judges": [[1 if self.fail_review else 18] * 5 for _ in range(3)], "red_flags": [],
            })
        for i, output in enumerate(outputs):
            output["ad_route"] = routes[i % 3]["key"]
            if platform == "douyin" and user["ad_cards"]["platforms"]["douyin"]["focus"] == "twist":
                output["storyboard"][:0] = ["杯边停着一只手，轻敲空位", "手指转向杯上第二道刻度"]
                output["ad_turn"] = {"misread": "似乎少了一杯", "clue": "轻敲空位", "reveal": "手指转向"}
            if output.get("target_platform") == "youtube":
                output.update(ending_type="反转后硬广", misread=f"以为第{i+1}杯上桌",
                              clue="杯把的位置没变", reveal=f"第{i+1}次只给同一杯加奶")
        return {"outputs": outputs, "ad_plan": {"blacklist": BLACKLIST, "routes": routes}}

    def submit(self, path, data):
        status, response = self.post(path, data)
        self.assertEqual(status, 202, response)
        task = self.run_task(response)[0]
        self.assertEqual(task["state"], "SUCCEEDED", task["error"])
        return [r for r in self.ws()["creations"] if r["task_id"] == task["id"]]

    def check_batches(self, path, data):
        first = self.submit(path, {**BRIEF, **data})
        system, user = self.requests[0]
        self.assertIn("ad_plan", system)
        cards = {c["key"]: c for c in user["ad_cards"]["routes"]}
        self.assertEqual(len(cards), 3)
        self.assertIn(len(first), (3,) if path == "/api/overseas/create" else (6, 7, 8))
        plans = [r["data"]["ad_idea"] for r in first]
        self.assertEqual({p["idea"] for p in plans}, set(IDEAS[0]))
        self.assertEqual({p["rank"] for p in plans}, {1, 2, 3})
        for row, plan in zip(first, plans):
            self.assertEqual(plan["score"], 90)
            self.assertEqual(plan["judges"], [90, 90, 90])
            self.assertEqual(plan["operators"], [o["name"] for o in cards[plan["key"]]["operators"]])
            self.assertEqual(plan["blacklist"], BLACKLIST)
            self.assertNotIn(BLACKLIST[0], content_quality.public_text(row["data"]))
        if path == "/api/create":
            repeat = {"source_id": data["source_id"], "again": True}
        else:
            self.assertEqual(self.ws()["briefs"][0]["data"]["creative_mode"], data.get("creative_mode", "commercial"))
            repeat = {"brief_id": first[0]["source_id"]}
        second = self.submit(path, {**repeat, "skip_question": True})
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(user["ad_cards"]["platforms"], self.requests[-1][1]["ad_cards"]["platforms"])
        previous = self.requests[-1][1]["previous_outputs"]
        self.assertCountEqual([p["ad_idea"] for p in previous], [p["idea"] for p in plans])
        self.assertEqual({r["data"]["ad_idea"]["idea"] for r in second}, set(IDEAS[1]))
        return first[0]

    def test_original_and_scoped_rewrite(self):
        row = self.check_batches("/api/original", {"platform": "xhs"})
        self.submit(f"/api/creations/{row['id']}/rewrite", {"revision": 0, "instruction": "只改封面文案，更贴近日常选择"})
        request = self.requests[-1][1]
        self.assertEqual(request["context"]["ad_idea"]["idea"], row["data"]["ad_idea"]["idea"])
        self.assertEqual(row["data"]["ad_idea"]["focus"], "click")
        self.assertIn("吸引点击", request["context"]["ad_idea"]["focus"])
        self.assertNotIn("ad_idea", request["draft"])
        self.assertNotIn("platform_review", str(request))
        self.assertNotIn(BLACKLIST[0], str(request))
        edited = next(r for r in self.ws()["creations"] if r["id"] == row["id"])
        self.assertEqual(edited["data"]["cover_text"], "同一杯加奶前后怎么尝？")
        self.assertNotIn("platform_review", edited)
        self.assertEqual(edited["data"]["ad_idea"]["idea"], row["data"]["ad_idea"]["idea"])

    def test_reference_inherits_commercial_mode(self):
        source = {"platform": "douyin", "title": "同一盏灯的两种用法", "body": "手伸进镜头，转动灯头。"}
        sid = fixture.D.uid()
        with fixture.D.db() as db:
            db.execute("INSERT INTO source_contents VALUES (?,?,?,?,?,?,?)",
                       (sid, self.p, "douyin", "", fixture.D.dumps(source), 0, fixture.D.now()))
        first = self.check_batches("/api/create", {"source_id": sid, "creative_mode": "commercial_idea"})
        self.assertEqual(first["data"]["ad_idea"]["focus"], "idea")
        self.assertEqual(self.requests[0][1]["reference"]["title"], source["title"])

    def test_overseas_three_platforms(self):
        self.check_batches("/api/overseas/create", {"platform": "overseas"})
        expected = {"tiktok": "click", "instagram": "idea", "youtube": "twist"}
        rules = self.requests[0][1]["ad_cards"]["platforms"]
        self.assertEqual({p:r["focus"] for p,r in rules.items()}, expected)
        for row in self.ws()["creations"]:
            output = row["data"]
            self.assertEqual(output["ad_idea"]["focus"], expected[output["target_platform"]])

    def test_single_platform_gets_only_its_own_approach(self):
        for target, focus in (("instagram", "idea"), ("youtube", "twist"), ("tiktok", "click")):
            with self.subTest(target=target):
                rows = self.submit("/api/overseas/create", {**BRIEF, "platform": target})
                self.assertEqual(len(rows), 3)
                self.assertEqual(list(self.requests[-1][1]["ad_cards"]["platforms"]), [target])
                self.assertEqual({r["data"]["ad_idea"]["focus"] for r in rows}, {focus})
        self.assertEqual(len(self.requests), 3)

    def test_explicit_priority_survives_another_batch_without_changing_business_goal(self):
        row = self.check_batches("/api/original", {
            "platform": "douyin", "creative_mode": "commercial_follow", "goal": "reach",
        })
        self.assertEqual(row["data"]["goal"], "reach")
        for system, user in self.requests:
            self.assertEqual(user["ad_cards"]["platforms"]["douyin"]["focus"], "follow")
            self.assertIn("吸引关注", system)
        for item in self.ws()["creations"]:
            self.assertEqual(item["data"]["ad_idea"]["creative_mode"], "commercial_follow")
            self.assertEqual(item["data"]["ad_idea"]["focus"], "follow")

    def test_douyin_twist_must_be_visible_in_the_early_shots(self):
        data = {**BRIEF, "platform": "douyin"}
        valid = self.submit("/api/original", data)
        self.assertTrue(all("ad_turn" not in row["data"] for row in valid))
        self.assertTrue(all(row["data"]["ad_idea"]["turn_shot"] == 2 for row in valid))
        batch = self.batch
        def late_turn(user):
            result = batch(user)
            scenes = result["outputs"][0]["storyboard"]
            scenes.append(scenes.pop(1))
            return result
        with patch.object(self, "batch", side_effect=late_turn):
            status, response = self.post("/api/original", data)
            self.assertEqual(status, 202)
            with self.assertRaises(ValueError):
                self.run_task(response)
            jobs.fail(response["task_ids"][0], "未通过反转检查")
        self.assertEqual(len(self.ws()["creations"]), len(valid))

    def test_explicit_twist_rejects_plain_overseas_demos_even_with_high_scores(self):
        status, response = self.post("/api/overseas/create", {
            **BRIEF, "creative_mode": "commercial_twist", "platform": "tiktok",
        })
        self.assertEqual(status, 202)
        task_id = response["task_ids"][0]
        with self.assertRaises(ValueError) as error:
            jobs.run(task_id)
        jobs.fail(task_id, str(error.exception))
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(self.ws()["creations"])

    def test_standard_mode_ignores_ad_request_and_forged_provider_metadata(self):
        outputs = self.submit("/api/original", {**BRIEF, "creative_mode": "standard", "platform": "xhs",
                                                "requirements": "商业广告创意"})
        system, user = self.requests[0]
        self.assertNotIn("ad_cards", user)
        self.assertNotIn("ad_plan", system)
        self.assertTrue(outputs)
        for row in outputs:
            self.assertNotIn("ad_idea", row["data"])
            self.assertNotIn("ad_route", row["data"])

    def test_invalid_mode_and_failed_review_do_not_cost_credits_or_save_drafts(self):
        before = self.c.req("/api/bootstrap")[1]["credits"]["balance"]
        data = {**BRIEF, "platform": "xhs"}
        for invalid in ("bogus", [], True):
            self.assertEqual(self.post("/api/original", {**data, "creative_mode": invalid})[0], 400)
        self.fail_review = True
        status, response = self.post("/api/original", data)
        self.assertEqual(status, 202, response)
        task_id = response["task_ids"][0]
        self.assertLess(self.c.req("/api/bootstrap")[1]["credits"]["balance"], before)
        with self.assertRaises(ValueError) as error:
            jobs.run(task_id)
        jobs.fail(task_id, str(error.exception))
        self.assertEqual(len(self.requests), 2)
        original, retry = [req["ad_cards"]["routes"] for _, req in self.requests]
        for first, revised in zip(original, retry):
            self.assertNotEqual(first["operators"], revised["operators"])
            self.assertIn(revised["rejections"][0]["idea"], IDEAS[0])
        self.assertEqual(self.c.req("/api/bootstrap")[1]["credits"]["balance"], before)
        self.assertFalse(self.ws()["creations"])
        self.assertFalse(self.ws()["briefs"])
