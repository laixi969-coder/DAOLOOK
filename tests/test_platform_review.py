"""Compare the actual copy and shots without trusting route scores."""
import copy
import unittest
from unittest.mock import patch

from server import platform_review


def draft(title, body=None, **extra):
    return dict(title=title, body=body or title, **extra)


def shot(action, words=""):
    return dict(action=action, screen_text=words, line="")


class ReviewTest(unittest.TestCase):
    def test_same_pair_changes_with_business_goal(self):
        a = draft("怎么选？", "先比较两种材质，再试样品。", image_suggestions=["两块布"])
        b = draft("如何下单？", "到店核对价格。", image_suggestions=["价目表"])
        c = draft("哪种好？", "告诉我你的预算是多少？", image_suggestions=["布料"])
        for goal, expected in (("reach", a), ("sales", b), ("leads", c)):
            self.assertIs(platform_review.rank([b,c,a], "xhs", goal)[0], expected)

    def test_explicit_focus_wins_over_platform_default(self):
        drafts = [draft("外套要干洗吗？","不用干洗。"), draft("每周看一块布","按以下步骤辨别。")]
        self.assertIs(platform_review.rank(drafts, "xhs", "leads")[0], drafts[0])
        for d in drafts:
            d["ad_idea"] = {"focus":"follow"}
        self.assertIs(platform_review.rank(drafts, "xhs", "leads")[0], drafts[1])

    def test_mixed_overseas_compares_each_shoot_against_its_own_target(self):
        samples=[draft(p, target_platform=p, shots=[shot("看画面")]) for p in ("tiktok","instagram","youtube")]
        ranks = platform_review.rank(samples, "overseas", "leads")
        self.assertEqual({o["title"]:o["platform_review"]["focus"] for o in ranks},
                         {"tiktok":"click","instagram":"idea","youtube":"twist"})
        self.assertEqual(sum(o["platform_review"]["rank"]==1 for o in ranks),1)

    def test_platform_changes_what_counts_as_an_opening(self):
        def sample(title, scene):
            return draft(title, image_suggestions=[scene], shots=[shot(scene)])
        a = sample("怎么选？", "静置两件产品")
        b = sample("两种颜色", "首秒盯住左侧颜色")
        self.assertIs(platform_review.rank([b,a], "xhs", "reach")[0], a)
        self.assertIs(platform_review.rank([a,b], "tiktok", "reach")[0], b)

    def test_turn_verified_in_storyboard_beats_route_score(self):
        a = draft("左边还是右边", storyboard=["以为到站，手急停","移向门口","按下把手"],
                  ad_idea={"turn_shot":3,"score":100})
        b = copy.deepcopy(a)
        b["ad_idea"] = {"turn_shot":2,"score":82}
        result = platform_review.rank([a,b],"douyin","reach")
        self.assertIs(result[0], b)
        self.assertIn("移向门口", b["platform_review"]["reason"])

    def test_visual_transformation_and_callback_are_different_goals(self):
        a = draft("画面",shots=[shot("左右并排"),shot("圆形拼成一朵花，定格")])
        b = draft("谜底",shots=[shot("留个空位","Where is the key?"),shot("手指敲空位","The key is here.")],clue="空位")
        self.assertIs(platform_review.rank([b,a],"instagram","reach")[0],a)
        self.assertIs(platform_review.rank([a,b],"youtube","reach")[0],b)

    @patch("server.codex_provider.complete",side_effect=AssertionError("ranking must stay local"))
    def test_no_external_review_and_no_blocked_or_demo_winners(self, complete):
        blocked=draft("禁用示例",quality={"blockers":["有冲突"]},platform_review={"rank":1})
        good=draft("普通成稿")
        self.assertIs(platform_review.rank([blocked,good],"xhs","sales")[0],good)
        self.assertNotIn("platform_review",blocked)
        self.assertNotIn("platform_review",platform_review.rank([blocked],"xhs","sales")[0])
        same=[draft("甲"),draft("乙")]
        self.assertEqual([o["platform_review"]["rank"] for o in platform_review.rank(same,"xhs","leads")],[1,2])
        self.assertEqual(same[0]["platform_review"]["source"],"rules")
        self.assertIn("同分",same[0]["platform_review"]["reason"])
        for row in platform_review.rank(same,"xhs","leads",demo=True):
            self.assertNotIn("platform_review",row)
        complete.assert_not_called()

    def test_share_copy_cannot_change_ranking(self):
        for p in ("xhs", "douyin", "tiktok", "instagram", "youtube"):
            def run(cta):
                a = draft("比较两种用法", body="先移动再停下。" + cta, cta=cta,
                          storyboard=["伸手拿走", "露出一张纸"], shots=[shot("伸手拿走", "Guess?"),shot("露出一张纸",cta)])
                b = draft("先看哪边？", storyboard=["手指折返"], shots=[shot("手指折返")])
                rows = platform_review.rank([a,b], p, "reach")
                return [d["title"] for d in rows], a["platform_review"]["marks"]
            self.assertEqual(run("收藏这组对照"),run("留好这组对照"))
            self.assertEqual(run("Share this with a friend"), run("Send this to a friend"))

    def test_single_take_interaction_beats_an_empty_invitation(self):
        for p in ("instagram","tiktok"):
            flat = draft("开场",shots=[shot("0–1秒手放好物品。","Share this with a friend")])
            play = draft("挑战",shots=[shot("0–1秒指针沿边滑动。1–4秒指针对准刻线。4–6秒指针静止。","Pause on the mark.")])
            first = platform_review.rank([flat,play],p,"reach")[0]
            self.assertIs(first,play)
            self.assertEqual(first["platform_review"]["version"],2)
            self.assertIn("参与",first["platform_review"]["reason"])

    def test_repeated_words_are_not_a_visual_reveal(self):
        flat = draft("现在停吗",storyboard=["按下开关", "静物，字幕写着推翻和揭晓"])
        active = draft("现在停吗",storyboard=["握住拉环，响了一声","拉环转成提手"],
                       ad_idea={"turn_shot":2,"anchor":"提手","score":10})
        self.assertIs(platform_review.rank([flat,active],"douyin","reach")[0],active)

    def test_descriptions_and_instructions_do_not_mean_the_same_thing(self):
        def evidence(overlay):
            d=draft("游戏", shots=[shot("0–1秒手推圆片。1–3秒圆片停在星星上。",overlay)])
            return platform_review.rank([d],"tiktok","reach")[0]["platform_review"]["reason"]
        for description in ["A quick tap.","The perfect match.","My first guess.","One last pause."]:
            self.assertNotIn("观众能参与", evidence(description))
        for instruction in ["Tap on the star.", "Can you spot it?", "Pause on a star."]:
            self.assertIn("观众能参与",evidence(instruction))

    def test_optional_trailing_duration_does_not_replace_action(self):
        def rank(scene):
            d=draft("会发生什么？",storyboard=["伸手，布后露出木块","02｜1–4秒｜近景｜"+scene],
                    ad_idea={"turn_shot":2,"anchor":"夹子变成底座"})
            return platform_review.rank([d],"douyin","reach")[0]["platform_review"]["marks"]
        self.assertEqual(rank("夹子变成底座｜真相"), rank("夹子变成底座｜真相｜3秒"))
        self.assertEqual(rank("纯色背景｜真相"), rank("纯色背景｜夹子变成底座｜3秒"))

    def test_conditions_and_opposite_evidence_beat_a_repeated_question(self):
        a = draft("怎么量？","怎么量？先比一比。")
        b = draft("装得下吗？","能放进去，因为收起的长度比盒子短。\\n展开长＞盒长＞折起长。")
        self.assertIs(platform_review.rank([a,b], "xhs","reach")[0],b)

    def test_composition_requires_change_not_merely_a_guide(self):
        still = draft("拍摄",shots=[shot("0–1秒一条标线。1–4秒手指沿线移动。")])
        active = draft("动作",shots=[shot("0–1秒一条标线。1–4秒物体先下移，又升起。")])
        self.assertIs(platform_review.rank([still,active],"instagram","reach")[0],active)
