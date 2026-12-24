"""Provider boundary regressions, using synthetic merchant facts."""
import copy
import json
import unittest
from unittest.mock import patch

from server import adapters, content_quality, skills


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.assets = [{"id": "event", "kind": "产品信息", "content": "周六下午陶艺体验课，每人80元。现场提供陶泥和工具。"}]
        self.obs = [{"id": "q", "text": "第一次来要买工具吗？电话13800000000", "source": "customer_quote"}]
        self.version = {k:v for _, release in skills.RELEASES for k,v in release.items()}
        self.calls = []
        self.answers = []
        self.options = {"retries": 1, "timeout": 60}
        for attr, kwargs in [
            ("request_json", dict(side_effect=self.respond)),
            ("setting", dict(return_value=self.options)),
            ("candidates", dict(return_value=[("local", {"base_url": "http://localhost", "api_key": "-"}, "test")]))
        ]:
            mocked = patch.object(adapters, attr, **kwargs)
            mocked.start()
            self.addCleanup(mocked.stop)
        choices = [
            ("自备物品", "第一次做陶艺要买工具吗", "空手能做吗？", "只想试一次，可以先用现场的工具。", "先看看自己的工具清单。"),
            ("在家练习", "想在家捏陶泥要备什么", "家里有工具吗？", "材料和工具都有的话，在家也可以练手。", "找一张能清洗的桌子。"),
            ("同行预算", "两个人做陶艺怎么算钱", "按人还是按桌？", "约朋友一起，先按人数算总费用。", "问朋友的预算。"),
            ("时间安排", "周六下午去做陶艺", "路上要多久？", "时间排不开就换个周末再考虑。", "翻开日历核对空档。"),
            ("到店准备", "体验陶艺前要准备什么", "要带围裙吗？", "怕弄脏衣服可以穿旧衣服。", "先问清现场有什么。"),
            ("长期添置", "在家练陶艺要买一套吗", "常用哪件工具？", "经常用到的再考虑自己买。", "记下反复用的工具。"),
        ]
        self.rows = {k: dict(标题=t, 封面=c, 依据=self.assets[0]["content"].split("。")[int(i not in (2,3))],
                             取舍=r, 行动=a, 镜头="近景拍手捏陶泥") for i,(k,t,c,r,a) in enumerate(choices)}

    def respond(self, url, key, payload, timeout, **kwargs):
        self.calls.append(copy.deepcopy(payload["messages"]))
        reply = self.answers.pop(0)
        raw = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        return {"choices": [{"message":{"content":raw}}]}

    def generate(self, platform="xhs", reference=False, version=None):
        self.calls.clear()
        version = version or self.version[platform + ("_creation" if reference else "_original")]
        duplicate = adapters.demo_outputs(platform, "做陶艺", 1)[0]
        self.answers = [{"outputs": [duplicate]*7}, self.rows]
        if reference:
            return adapters.create({"platform": platform, "title": "参考"}, self.assets, "", version, 1, observations=self.obs)
        return adapters.create_original({"platform": platform, "topic": "陶艺课"}, {}, self.assets, "", version, 1, observations=self.obs)

    def test_two_routes_use_only_configured_retry_and_keep_provenance(self):
        for p in ("xhs", "douyin"):
            for ref in (False, True):
                with self.subTest(p=p, ref=ref):
                    results, provider = self.generate(p, ref)
                    self.assertEqual(len(self.calls), 2)
                    self.assertNotIn("13800000000", str(self.calls))
                    self.assertEqual(provider, "local/test")
                    adapters.validate_topic_creation({"outputs":results}, p, [], self.assets, self.obs)
                    self.assertEqual(len(set(d["cover_text"] for d in results)), 6)
                    for d in results:
                        self.assertNotIn("demo", d)
                        self.assertEqual(d["topic_basis"]["status"], "hypothesis")
                        self.assertIn(d["evidence"][0]["quote"], d["body"])
                        self.assertIn(d["value"], d["body"])

    def test_rejects_bad_quotes_missing_angles_and_repeated_reasons(self):
        key = "自备物品"
        original = copy.deepcopy(self.rows)
        for patch_row in ({"依据":"别家不送工具"}, {"取舍": self.rows["同行预算"]["取舍"]}, {"行动":""}, {"标题":"仅剩1个名额"}):
            self.rows = copy.deepcopy(original)
            self.rows[key].update(patch_row)
            with self.assertRaises(ValueError):
                self.generate()
            self.assertEqual(len(self.calls), 2)
        del self.rows[key]
        with self.assertRaises(ValueError):
            self.generate()

    def test_no_added_budget_or_overriding_admin_or_unavailable_evidence(self):
        self.options["retries"] = 0
        with self.assertRaises(ValueError):
            self.generate()
        self.assertEqual(len(self.calls), 1)
        self.options["retries"] = 1
        with self.assertRaises(ValueError):
            self.generate(version="管理员编辑的版本")
        self.assertIn("管理员编辑的版本", str(self.calls[-1]))
        self.assets[0]["content"] += "内部成本信息。"
        with self.assertRaises(ValueError):
            self.generate()
        self.assets.clear()
        with self.assertRaises(ValueError):
            self.generate()

    def test_only_a_number_opening_or_call_to_action_changed(self):
        outputs = adapters.demo_outputs("xhs", "陶艺", 1)
        for i, d in enumerate(outputs):
            d.update(body=f"第{i+1}篇：问题{i}？现场提供陶泥和工具，先体验再决定是否添置工具。行动{i}", cta=f"行动{i}")
        with self.assertRaisesRegex(ValueError, "理由重复"):
            adapters.validate_topic_creation({"outputs": outputs}, "xhs", [], self.assets, None)

    def test_repair_decision_distinct_from_returning_parts(self):
        draft = {"title":"修车小贴士", "cover_text":"这次换什么", "body":"换下的旧件可以交还。", "goal":"leads",
                 "topic_plan":{"problem":"这次该不该换？"}, "topic_basis":{"status":"sourced"}}
        material = [{"id":"a","content":"可交还旧件。尚未上线检测报告服务。"}]
        self.answers = [{"output":{"body":"交还旧件后就放心了。"}},
                        {"output":{"body":"交还旧件无法判断是否需要更换。先问清故障依据和可选处理。","title":"越界"}}]
        d, _ = adapters.rewrite(draft, "只改正文", skills.DOUYIN_REWRITE_V1, "douyin", assets=material)
        self.assertEqual(len(self.calls), 2)
        self.assertIn("故障依据", d["body"])
        self.assertEqual(d["title"], draft["title"])
        self.assertFalse(content_quality.repair_question("要不要换包装", "礼物包装"))
        self.assertTrue(content_quality.repair_question("怎么知道这次需要换", "维修前"))

    def test_narrow_edit_rejects_copying_title_and_ignores_unasked_changes(self):
        draft = {"title":"选茶攻略", "cover_text":"怕喝不完？", "body":"先试饮再考虑整盒。"}
        self.answers = [{"output":{"cover_text":"选茶攻略！"}}, '{"cover_text":"先试一包还是买整盒？","body":"越界"}\n\x60\x60\x60']
        d, _ = adapters.rewrite(draft, "只改封面文案", skills.XHS_REWRITE_V1, "xhs")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(d["cover_text"],"先试一包还是买整盒？")
        self.assertEqual(d["body"], draft["body"])

    def test_anchored_workshop_uses_one_customer_question_only_once(self):
        self.assets[0]["content"] = "周三在湖畔教室办陶艺体验课，限招8人，每人120元。现场提供工具。"
        self.obs[0]["text"] = "第一次要自备工具吗？"
        self.rows = {slot: n%2+1 for n,slot in enumerate(("新手准备","同行预算","日程冲突","到店路程","动手体验","人数上限"))}
        results, _ = self.generate()
        self.assertEqual(sum(d["topic_basis"]["status"] == "sourced" for d in results), 1)
        self.assertIn("工具", results[0]["cover_text"])
        self.assertEqual(results[0]["topic_plan"]["refs"], [{"id":"q","quote":"自备工具"}])
        self.assertTrue(all("模型选标题" in d["topic_plan"]["relevance"] for d in results))
        self.assertEqual(len(set(d["value"] for d in results)), 6)
        self.rows["到店路程"] = True
        with self.assertRaises(ValueError):
            self.generate()

    def test_selected_copy_does_not_override_specific_or_admin_instructions(self):
        material = [{"id":"a", "content":"周订每周自取一束，不提供配送。"}]
        draft = {"title":"鲜花周订", "cover_text":"鲜花周订", "body":material[0]["content"],
                 "topic_plan":{"problem":"可以送到家吗？"}, "topic_basis":{"status":"sourced"}}
        def rewrite(instruction,version=skills.XHS_REWRITE_V1):
            return adapters.rewrite(draft, instruction, version, "xhs", assets=material)[0]
        self.answers = [{"choice": True}, {"choice":2}]
        edited = rewrite("只改标题")
        self.assertIn("自取", edited["title"])
        self.assertEqual(edited["body"],draft["body"])
        self.assertEqual(len(self.calls),2)
        for instruction, version in [("只改标题，保留鲜花",skills.XHS_REWRITE_V1), ("只改标题","管理员规则")]:
            self.answers = [{"output":{"title":"鲜花只能自取吗？"}}]
            self.assertEqual(rewrite(instruction, version)["title"],"鲜花只能自取吗？")
        draft["topic_basis"]["review_required"] = True
        self.answers = [{"output":{"title":"一周一束鲜花"}}]
        self.assertEqual(rewrite("只改标题")["title"], "一周一束鲜花")
        self.assertNotIn("可以送到家吗", str(self.calls[-1]))

    def test_negative_service_boundaries_also_apply_to_open_ended_rewrites(self):
        draft = {"title":"原稿", "cover_text":"原稿", "body":"原来的正文"}
        for material, claim in [("不含底片。", "可带走原片"), ("不含底片。","原片含在套餐里"),
                                ("不含底片。","可额外购买原片服务"), ("不提供配送。", "每周都能送上门"),
                                ("路线设有休息点。", "适合体力较弱者"),
                                ("配送到家。","免费配送")]:
            with self.subTest(claim=claim):
                self.answers = [{"output":{"body":claim+"。先看清套餐。"}}]
                result, _ = adapters.rewrite(draft, "完善文案", "", "xhs", assets=[{"id":"a","content":material}])
                self.assertEqual(result["body"],"先看清套餐。")
