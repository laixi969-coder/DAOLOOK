"""Commercial batches must earn their review in the same bounded creation request."""
import json
import unittest
from unittest.mock import patch

from server import ad_ideas, adapters, overseas, skills


FACT = "山间咖啡课可用同一杯咖啡分别尝加奶前后的味道。店里提供器具和咖啡豆。"
ASSETS = [{"id": "cup", "kind": "产品信息", "content": FACT}]
BRIEF = {"platform": "xhs", "topic": "咖啡体验课商业广告", "goal": "leads"}
VERSION = next(r["xhs_original"] for _, r in reversed(skills.RELEASES) if "xhs_original" in r)


def response(cards):
    outputs = adapters.demo_outputs("xhs", "咖啡体验课", 1, ASSETS)[:6]
    origins = ("认一认杯把的方向", "一杯画出两道奶线", "猜猜下一口的味道")
    routes = []
    for index, card in enumerate(cards["routes"]):
        routes.append({
            "key": card["key"], "operators": [o["id"] for o in card["operators"]],
            "idea": origins[index], "anchor": "同一杯咖啡",
            "leap": ("用杯把定位先后", "把奶线当时间轴", "把尝味变成猜谜")[index],
            "hook": ("截图对比杯把", "描出奶线", "邀朋友猜味")[index],
            "judges": [[18] * 5 for _ in range(3)], "red_flags": [], "score": 100,
        })
    for i, output in enumerate(outputs):
        output["ad_route"] = routes[i % 3]["key"]
        output["image_suggestions"] = ["侧拍同一杯咖啡加奶前后的液面"]
    return {"outputs": outputs, "ad_plan": {"blacklist": ["飞溅的豆子", "咖啡慢镜头", "窗边的笑脸"], "routes": routes}}


class AdReviewTests(unittest.TestCase):
    def setUp(self):
        self.review = ad_ideas.Review(dict(brief=BRIEF, requirements="", assets=ASSETS, batch=1, previous_outputs=[]), "xhs")

    def test_auto_needs_explicit_intent_and_mode_wins(self):
        for text in ("咖啡馆新品广告", "广告创意", "品牌推广", "产品TVC", "ad campaign", "make a product ad"):
            self.assertTrue(ad_ideas.enabled("auto", text, ""), text)
            self.assertTrue(ad_ideas.enabled("auto", "", text), text)
            self.assertFalse(ad_ideas.enabled("standard", text, text))
        for text in ("不需要广告片", "不要商业广告，写教程", "注意广告法，别有广告腔", "减少广告感", "no product ads", "咖啡课招生"):
            self.assertFalse(ad_ideas.enabled("auto", "", text), text)
            self.assertTrue(ad_ideas.enabled("commercial", "", text))

    def test_demo_gets_local_exercises_only(self):
        with patch.object(adapters, "model_json") as model:
            abroad = {**BRIEF, "platform": "youtube", "language": "en-zh", "duration": 12, "market": "US"}
            for outputs, _ in (
                adapters.create_original(BRIEF, {}, ASSETS, "", VERSION, 1, demo=True),
                adapters.create({"platform": "douyin", "demo": True}, ASSETS, "广告片", "", 1),
                overseas.create(abroad, {}, ASSETS, "", "", 1, demo=True),
            ):
                self.assertTrue(all(o["demo"] and "ad_idea" not in o for o in outputs))
                preview = outputs[0]["ad_preview"]
                self.assertEqual(len({r["name"] for r in preview}), 3)
                self.assertTrue(all(len(r["questions"]) == 2 and r["example"] for r in preview))
                self.assertNotIn("score", str(preview))
            plain, _ = adapters.create_original({**BRIEF, "creative_mode":"standard"}, {}, ASSETS, "", VERSION, 1, demo=True)
            self.assertNotIn("ad_preview", plain[0])
            model.assert_not_called()

    def test_preview_uses_the_target_platform_and_manual_priority(self):
        for selection, expected in (
            ("commercial", ["idea", "twist", "click"]),
            ("commercial_follow", ["follow"] * 3),
        ):
            outputs = [{"target_platform": p} for p in ("instagram", "youtube", "tiktok")]
            ad_ideas.preview(outputs, {"platform": "overseas", "creative_mode": selection}, "", ASSETS, 1)
            previews = [o["ad_preview"][0] for o in outputs]
            self.assertEqual([p["focus"] for p in previews], expected)
            self.assertTrue(all(p["approach"] and p["creative_mode"] == selection for p in previews))

    def test_platform_focus_changes_need_the_actual_request(self):
        review = ad_ideas.Review(dict(brief=BRIEF, requirements="重点吸引关注", assets=ASSETS, batch=1,
                                      previous_outputs=[]), "xhs", "commercial")
        result = response(review.cards())
        route = result["ad_plan"]["routes"][0]
        route.update(focus="follow", focus_source="虚构的要求")
        with self.assertRaisesRegex(ValueError, "click"):
            review.validate(result)
        route.update(focus_source="吸引关注")
        review.validate(result)
        self.assertEqual(result["outputs"][0]["ad_idea"]["focus"], "follow")

    def test_manual_focus_cannot_be_silently_replaced_by_model(self):
        for focus in ("idea", "click", "follow", "twist"):
            with self.subTest(focus=focus):
                selection = "commercial_" + focus
                self.assertTrue(ad_ideas.enabled(selection, "", ""))
                review = ad_ideas.Review(dict(brief=BRIEF, requirements="", assets=ASSETS, batch=1,
                                              previous_outputs=[]), "xhs", selection)
                result = response(review.cards())
                result["ad_plan"]["routes"][0]["focus"] = "click" if focus != "click" else "twist"
                with self.assertRaisesRegex(ValueError, focus):
                    review.validate(result)
                self.assertTrue(all("ad_idea" not in o for o in result["outputs"]))

    def test_score_is_recomputed_and_route_rank_does_not_reorder_drafts(self):
        result = response(self.review.cards())
        first, second, _ = result["ad_plan"]["routes"]
        first["judges"] = [[16, 16, 16, 17, 17]] * 3
        second["judges"] = [[20] * 5] * 3
        second["red_flags"] = [4]
        titles = [o["title"] for o in result["outputs"]]
        self.review.validate(result)
        self.assertEqual(titles, [o["title"] for o in result["outputs"]])
        scored = [o["ad_idea"] for o in result["outputs"]]
        self.assertEqual([(r["score"], r["rank"]) for r in scored], [(82, 3), (85, 2), (90, 1)] * 2)
        self.assertEqual(scored[1]["penalties"], ["概念空心 −15"])
        self.assertNotIn("ad_route", result["outputs"][0])

    def test_unusable_cards_or_phantom_production_are_never_accepted(self):
        for issue in ("missing", "wrong operator", "invalid score", "bad flag", "empty blacklist", "duplicate",
                      "stale", "empty route", "wrong anchor", "unknown key", "same hook", "internal", "blacklisted"):
            with self.subTest(issue=issue):
                review = ad_ideas.Review(dict(brief=BRIEF, requirements="", assets=ASSETS, batch=2,
                                              previous_outputs=[{"ad_idea": "杯把变时针"}]), "xhs")
                result = response(review.cards())
                first, second, _ = result["ad_plan"]["routes"]
                if issue == "missing":
                    del result["ad_plan"]
                elif issue == "wrong operator":
                    first["operators"] = ["OP-Z99", "OP-N99"]
                elif issue == "invalid score":
                    first["judges"][0][0] = True
                elif issue == "bad flag":
                    first["red_flags"] = [9]
                elif issue == "empty blacklist":
                    result["ad_plan"]["blacklist"] = ["空", "空！", "空。"]
                elif issue == "duplicate":
                    second["idea"] = first["idea"] + "！"
                elif issue == "stale":
                    first["idea"] = "杯把变时针。"
                elif issue == "empty route":
                    result["outputs"][0]["ad_route"] = second["key"]
                elif issue == "wrong anchor":
                    result["outputs"][0]["image_suggestions"] = ["拍一朵花"]
                elif issue == "unknown key":
                    first["key"] = "F"
                elif issue == "internal":
                    result["outputs"][0]["body"] += "算子 OP-M04"
                elif issue == "blacklisted":
                    result["outputs"][0]["body"] = result["ad_plan"]["blacklist"][0]
                else:
                    second["hook"] = first["hook"]
                with self.assertRaises(ValueError):
                    review.validate(result)
                self.assertTrue(all("ad_idea" not in o for o in result["outputs"]))

    def generate(self, change, *, retries=1, providers=1, image=False):
        calls = self.calls = []
        assets = list(ASSETS)
        if image:
            assets.append({"id": "image", "kind": "图片", "content": "data:image/png;base64,AAAA"})
        def provider(url, key, payload, timeout, billing):
            messages = payload["messages"]
            user = messages[1]["content"]
            if image:
                user = user[0]["text"]
            cards = json.loads(user)["ad_cards"]
            calls.append((cards, messages))
            result = response(cards)
            change(result, len(calls))
            return {"choices": [{"message": {"content": json.dumps(result)}}]}
        options = [(str(i), {"base_url": "https://example.invalid", "api_key": "-"}, "model") for i in range(providers)]
        with patch.object(adapters, "candidates", return_value=options), patch.object(adapters, "request_json", side_effect=provider), \
                patch.object(adapters, "setting", return_value={"timeout": 30, "retries": retries}):
            return adapters.create_original(BRIEF, {}, assets, "一人拍摄", VERSION, 1)[0]

    def test_single_retry_identifies_every_draft_missing_its_visual_detail(self):
        def change(result, attempt):
            if attempt == 1:
                for i in (3, 5):
                    result["outputs"][i]["image_suggestions"] = ["桌面特写"]

        drafts = self.generate(change)
        (cards, _), (retry_cards, messages) = self.calls
        self.assertEqual(cards, retry_cards)
        for index in (4, 6):
            key = drafts[index - 1]["ad_idea"]["key"]
            self.assertIn(f"第{index}篇（路线{key}）", messages[-1]["content"])
        self.assertNotIn("第1篇", messages[-1]["content"])
        self.assertEqual(len(drafts), 6)

    def test_veto_rotates_only_the_rejected_pair_and_preserves_image_on_backup(self):
        def change(result, attempt):
            first = result["ad_plan"]["routes"][0]
            if attempt == 1:
                first["judges"][0][1] = 13  # Still well above 82 overall.
            else:
                first["idea"] = "指尖留在杯把上"
        result = self.generate(change, retries=0, providers=2, image=True)
        (initial, _), (revised, messages) = self.calls
        self.assertEqual(initial["routes"][1:], revised["routes"][1:])
        self.assertTrue({o["id"] for o in initial["routes"][0]["operators"]}.isdisjoint(
            {o["id"] for o in revised["routes"][0]["operators"]}))
        self.assertEqual(messages[1]["content"][1]["image_url"]["url"], "data:image/png;base64,AAAA")
        self.assertIn("品牌关联一票否决", messages[2]["content"])
        self.assertEqual(result[0]["ad_idea"]["idea"], "指尖留在杯把上")
        self.assertEqual(result[0]["ad_idea"]["rejections"][0]["idea"], "认一认杯把的方向")
        self.assertFalse(result[1]["ad_idea"]["rejections"])

    def test_two_rewrites_max_even_with_multiple_providers(self):
        def change(result, attempt):
            route = result["ad_plan"]["routes"][0]
            route["idea"] = ("倒放加奶", "杯把刻度", "奶滴落点")[attempt - 1]
            if attempt == 1:
                route["red_flags"] = [1]
            elif attempt == 2:
                route["judges"] = [[20, 20, 12, 20, 20]] * 3
            else:
                route["judges"] = [[16] * 5] * 3
        with self.assertRaisesRegex(ValueError, "80分未满82"):
            self.generate(change, retries=2, providers=2)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(len({o["id"] for cards, _ in self.calls for o in cards["routes"][0]["operators"]}), 6)
        self.assertIn("红线1", self.calls[1][1][2]["content"])
        self.assertIn("新意不足", self.calls[2][1][2]["content"])

    def test_batch_format_retry_retains_the_full_contract(self):
        def change(result, attempt):
            if attempt == 1:
                result["outputs"] = []
        result = self.generate(change)
        self.assertEqual(len(result), 6)
        self.assertEqual(self.calls[0][0], self.calls[1][0])
        self.assertIn("ad_plan", self.calls[1][1][0]["content"])
        self.assertFalse(result[0]["ad_idea"]["rejections"])
