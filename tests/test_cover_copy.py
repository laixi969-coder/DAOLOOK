"""Domestic covers, buying alternatives and targeted copy revisions."""
import copy
import unittest
from unittest.mock import patch

from server import adapters, content_quality, covers, skills


class CoverCopyTests(unittest.TestCase):
    def setUp(self):
        self.fact = "店里提供器具和咖啡豆"
        self.assets = [{"kind":"产品信息", "id":"a", "content":self.fact + "。"}]
        self.draft = {
            "title":"周六手冲体验课", "cover_text":"周六手冲体验课",
            "titles":["第一次手冲要买壶吗？", "保证当天送到", "全网唯一"],
            "goal":"leads", "body":"第一次手冲要买壶吗？店里提供器具和咖啡豆。把买壶的决定留到上完课。你会怎么选？",
            "cta":"你会怎么选？", "audience":"新手", "value":"比较在家练习和店内体验",
            "topic_plan":{"problem":"能帮我送到家吗？电话13800000000", "relevance":"送人还是自己用"},
            "topic_basis":{"status":"sourced", "sources":[{"quote":"我想先学再买"}]},
            "evidence":[{"asset_id":"a", "quote":self.fact}],
        }

    def test_goal_order_public_sentences_and_manual_preservation(self):
        for goal, first in [("reach", "把买壶的决定留到上完课"), ("leads", "第一次手冲要买壶吗？"), ("sales", self.fact)]:
            draft = {**self.draft, "cover_text":"手动分行\n别动它", "goal":goal}
            original = copy.deepcopy(draft)
            plan = covers.plan(draft, self.assets)
            names = [o["title"] for o in plan["choices"]]
            self.assertEqual(names[0], first)
            self.assertEqual(len(set(names)), 3)
            self.assertTrue(all(x in draft["body"] for x in names))
            self.assertNotRegex(str(names), "保证|全网|电话|送到家|我想先学|你会怎么选")
            self.assertEqual(plan["brief"]["title"], draft["cover_text"])
            self.assertEqual(draft, original)

    def test_reference_unavailable_stale_or_forbidden(self):
        for assets in ([], [{"id":"other","content":self.fact}], [{"id":"a","content":"现在需要自带"}],
                       [{"id":"a","content":self.fact,"kind":"禁用词"}]):
            self.assertFalse(covers.plan(self.draft, assets)["choices"])
        no_quote = {**self.draft, "body":"明天能拿到吗？"}
        self.assertFalse(covers.plan(no_quote, self.assets)["choices"])

    def test_a_relevant_observation_can_rank_existing_copy_but_never_supply_new_text(self):
        draft = copy.deepcopy(self.draft)
        draft["body"] = "要约几个人同行？" + draft["body"]
        draft["titles"] = ["要约几个人同行？"]
        basis = draft["topic_basis"]
        basis["sources"] = [{"source":"customer_quote","quote":"我在外地，需要先买壶吗？"}]
        self.assertEqual(covers.plan(draft, self.assets)["choices"][0]["title"], "第一次手冲要买壶吗？")
        basis["review_required"] = True
        self.assertEqual(covers.plan(draft, self.assets)["choices"][0]["title"], "要约几个人同行？")

    def test_generation_uses_public_question_without_slicing_conditions(self):
        fact = "基础版每平方米89元，不含拆旧"
        assets = [{"id":"a", "content":fact+"。"}]
        draft = {**self.draft, "body":"拆旧也算在内吗？"+fact+"。现在仅剩3个名额。你会怎么选？",
                 "title":"装修报价","cover_text":"装修\n报价","evidence":[{"asset_id":"a","quote":fact}]}
        self.assertEqual(covers.plan(draft,assets)["choices"], [{"label":"疑问","title":"拆旧也算在内吗？"}])
        content_quality.annotate([draft],assets,"xhs","leads")
        self.assertEqual(draft["cover_text"],"拆旧也算在内吗？")
        self.assertIn(fact,draft["body"])
        self.assertNotIn("仅剩",draft["body"])

    def test_competitive_boasts_not_allowed_to_escape_to_cover_body_or_comments(self):
        bad = "比同行便宜一半。"
        draft = {**self.draft,"cover_text":"全网唯一", "body":bad + self.draft["body"],
                 "comment_layout":{"pinned":{"text":"别家都做不到。"},"knowledge":[bad]}}
        self.assertIn("比较",str(content_quality.assess(draft,self.assets,"xhs")["issues"]))
        content_quality.annotate([draft],self.assets,"xhs","leads")
        self.assertNotRegex(content_quality.public_text(draft), "同行|别家|全网唯一")
        self.assertIn("比较对象", str(draft["quality"]["issues"]))
        self.assertIn("买壶", draft["cover_text"])

    def test_duplicate_arguments_and_shared_evidence_are_distinct(self):
        common = "店里提供器具和咖啡豆。"
        def sample(title, reason, action):
            return {**copy.deepcopy(self.draft),"title":title, "body":title+common+reason+action, "cta":action}
        drafts = [sample("要先买壶吗？","上过课再决定买不买。","你会买吗？"),
                  sample("带壶还是借壶？","上过课再决定买不买。","你会带吗？"),
                  sample("时间怎么安排？","比起在家练，先算上来回时间。","你准备哪天来？")]
        content_quality.annotate(drafts,self.assets,"douyin","leads")
        self.assertIn("同一段理由", str(drafts[1]["quality"]["hints"]))
        self.assertNotIn("同一段理由", str(drafts[2]["quality"]["hints"]))

    def test_generated_service_and_coaching_need_current_facts(self):
        for material, claim, valid in [
            ("尚未上线维修前检测报告服务。", "检测报告服务已上线", "换下的旧件可以交还"),
            ("店里提供器具和咖啡豆。", "店员全程指导", "店里提供器具和咖啡豆"),
            ("店里提供器具和咖啡豆。", "器具免费", "店里提供器具和咖啡豆"),
            ("手冲课每人69元。", "买壶省69元", "手冲体验课"),
            ("需提前三个工作日预订。", "提前三天预订", "白瓷杯可刻日期"),
        ]:
            draft = adapters.demo_outputs("xhs", "体验", 1)[0]
            assets = [{"id":"a", "content":valid+"。"+material}]
            reply = {"output":{"title":valid+"，"+claim+"！", "comments":{"pinned":valid+"。"+claim+"！"}}}
            with patch.object(adapters, "model_json", return_value=(reply, "fixture")):
                updated,_ = adapters.rewrite(draft, "改标题和置顶", "", "xhs", assets=assets)
            self.assertIn(valid, updated["title"])
            self.assertNotIn(claim, content_quality.public_text(updated))
            assets.append({"id":"notice", "content":claim+"。"})
            with patch.object(adapters, "model_json", return_value=(reply, "fixture")):
                supported,_ = adapters.rewrite(draft, "改标题和置顶", "", "xhs", assets=assets)
            self.assertIn(claim, supported["title"])

    def test_edit_one_field_with_an_overbroad_provider_response(self):
        for label, key in [("封面","cover_text"),("封面标题","cover_text"),("封面文案","cover_text"),
                           ("封面文字","cover_text"),("前三秒","hook"),("开场","hook"),("标题","title")]:
            original = copy.deepcopy(self.draft)
            reply = {"output":{"title":"新手学手冲要准备什么？","cover_text":"先买壶还是先试？","body":"越界正文","hook":"放下空壶，先试手感。"}}
            with patch.object(adapters,"model_json",return_value=(reply,"fixture")):
                updated,_ = adapters.rewrite(self.draft, "只改"+label+"，给个理由。", "", "douyin", assets=self.assets)
            self.assertEqual(updated[key],reply["output"][key])
            self.assertTrue(all(updated.get(k)==self.draft.get(k) for k in reply["output"] if k!=key))
            self.assertEqual(self.draft,original)
        with patch.object(adapters,"model_json",return_value=({"output":{"cover_text":"新"*37}},"fixture")):
            with self.assertRaisesRegex(ValueError,"36"):
                adapters.rewrite(self.draft, "只改封面", "", "douyin", assets=self.assets)

    def test_demo_one_field_and_short_layout(self):
        out,_ = adapters.rewrite(self.draft,"只改封面文案","","xhs",demo=True,assets=self.assets)
        self.assertEqual(out["body"],self.draft["body"])
        self.assertEqual(out["cover_text"],"第一次手冲要买壶吗？")
        for title in ("要先买一套器具吗？","第一次手冲要先买壶吗？","周六上课\n要自己带器具吗？"):
            lines, size, _ = covers.fit_title(title,924,112,900)
            self.assertEqual("".join(lines),title.replace("\n",""))
            self.assertTrue(all(covers.cover_units(line)*size <= 924 and len(line)>=3 for line in lines))
        self.assertEqual(len(covers.fit_title("周六上课\n自己带壶？",924,112,900)[0]),2)

    def test_both_creation_paths_use_choices_and_preserve_admin_rules(self):
        current = {k:v for _,r in skills.RELEASES for k,v in r.items()}
        def provider(prompt,schema,version,kind,validator):
            self.assertIn("沿用旧物",prompt["instruction"])
            self.assertIn("封面",prompt["instruction"])
            self.assertNotRegex(version,"用「XX」|唯一钥匙|点击率稳定|时代集体情绪锚点")
            outputs = adapters.demo_outputs(p,"周末体验",1)
            for item in outputs:
                item["evidence"] = self.draft["evidence"]
            validator({"outputs":outputs})
            return {"outputs":outputs},"fixture"
        for p in ("xhs","douyin"):
            custom = current[p+"_original"]+"\n管理员保留规则"
            self.assertEqual(skills.creation_prompt(custom,p),custom)
            with patch.object(adapters,"model_json",side_effect=provider) as client:
                adapters.create_original({"platform":p,"topic":"课"},{},self.assets,"",current[p+"_original"],1)
                adapters.create({"platform":p,"title":"笔记"},self.assets,"",current[p+"_creation"],1)
                self.assertEqual(client.call_count,2)
