import unittest
from datetime import date

from server import content_quality
from server.claim_checks import check_claims


class ClaimCheckTests(unittest.TestCase):
    def check(self, source, copy):
        assets = source if isinstance(source, list) else [{"id": "source", "content": source}]
        checks, issues = check_claims(copy, assets, date(2026, 11, 26))
        for check in checks:
            if "source" in check:
                quote = check["source"]
                original = next(a["content"] for a in assets if a["id"] == quote["asset_id"])
                self.assertIn(quote["quote"], original)
        return checks, issues

    def test_demo_does_not_ask_for_supplied_information_or_echo_private_notes(self):
        from server import adapters
        material = dict(id="temporary",content="手冲体验课只收 6 人，每人 69 元。适合初学者。")
        draft = adapters.demo_outputs("xhs","手冲体验课",1,[material])[0]
        self.assertIn("69 元",draft["body"])
        self.assertNotIn("请补充",draft["body"])
        material["content"]="内部成本 23 元。"
        self.assertNotIn("23 元",adapters.demo_outputs("xhs","手冲体验课",1,[material])[0]["body"])

    def test_event_capacity_and_store_name_survive_rephrasing(self):
        source = "周六在南门店办手冲体验课，只收 6 人，每人 69 元，提供器具和咖啡豆。私信「手冲」预约。"
        for text in (source, source.replace("体验课，", "体验课。")):
            checks, issues = self.check(source, text)
            self.assertEqual(issues, [])
            self.assertEqual({c["kind"] for c in checks}, {"price", "capacity", "channel"})
        for before, after in [("6 人", "60 人"), ("69 元", "99 元")]:
            checks, issues = self.check(source, source.replace(before, after))
            self.assertTrue(issues)
            pending = [c for c in checks if c["status"] == "review"]
            self.assertEqual(len(pending), 1)
            self.assertIn(before, pending[0]["suggestion"])
        self.assertEqual(self.check(source, "两人团购，镜头前有 6 人")[0], [])
        for source in ["会员价69元", "线上69元，门店99元", "仅限南门店69元"]:
            checks, issues = self.check(source, "每人 79 元")
            self.assertTrue(issues)
            self.assertNotIn("suggestion", checks[0])

    def test_otherwise_valid_citation_cannot_cover_a_changed_price(self):
        output = {"title": "到店体验", "body": "现在只要99元。欢迎留言咨询。", "audience": "顾客",
                  "value": "了解价格", "cta": "欢迎留言咨询。", "evidence": [{"asset_id": "p", "quote": "售价199元"}]}
        for platform in ("xhs", "douyin"):
            result = content_quality.assess(output, [{"id": "p", "content": "售价199元，仅限到店。"}], platform)
            self.assertEqual(result["status"], "needs_input")
            self.assertIn("现在只要99元", result["issues"][0])
            self.assertEqual(result["claim_checks"][0]["source"]["asset_id"], "p")
            self.assertIn("199", result["claim_checks"][0]["source"]["quote"])

    def test_product_specific_evidence_instead_of_a_bag_of_numbers(self):
        for source, valid, wrong in [
            ("商品A售价99元，商品B售价199元", "商品B只需199元", "商品B只需99元"),
            ("美式售价19元，拿铁售价29元", "拿铁29元", "拿铁19元"),
            ("美式售价19元", "美式售价19元", "拿铁售价19元"),
            ("小份15元和大份25元", "大份25元", "大份15元"),
            ("小杯每杯250毫升，大杯每杯500毫升", "大杯500ml", "大杯250ml"),
            ("试饮装每包5克和正装每包100克", "试饮装每包5克", "试饮装每包100克"),
            ("试吃装9元，正装39元", "试吃装9元", "试吃装39元"),
            ("小样2毫升，正装50毫升", "小样2ml", "小样50ml"),
            ("250ml装99元、500ml装199元", "0.5升装199元", "0.5升装99元"),
        ]:
            with self.subTest(source=source):
                self.assertFalse(self.check(source, valid)[1])
                self.assertTrue(self.check(source, wrong)[1])

    def test_conditions_stay_with_their_price(self):
        source = "199元到店价、99元仅限会员。"
        checks, issues = self.check(source, "到店价199元，会员价99元。")
        self.assertFalse(issues)
        self.assertEqual([c["status"] for c in checks], ["matched", "matched"])
        self.assertTrue(self.check(source, "每人只要99元")[1])
        self.assertTrue(self.check(source, "非会员价99元")[1])
        self.assertTrue(self.check("售价199元。仅限到店。", "线上只要199元")[1])

    def test_bare_product_price_and_generic_product_reference(self):
        for copy in ("美式19元", "本品19元", "本品售价19元", "只要19元"):
            self.assertFalse(self.check("美式售价19元", copy)[1], copy)
        checks, issues = self.check("美式售价19元", "拿铁19元")
        self.assertTrue(issues)
        self.assertEqual(checks[0]["status"], "review")

    def test_explicit_promotion_restrictions_stay_with_the_price(self):
        source = "优惠价99元，仅限三人团购。"
        for copy in ("优惠价99元，仅限三人团购。", "3人拼团只要99元"):
            self.assertFalse(self.check(source, copy)[1], copy)
        for copy in ("全场优惠价99元", "两人团购只需99元", "13人团购只需99元", "无需三人团购也能享99元"):
            self.assertTrue(self.check(source, copy)[1], copy)
        source = "售价99元。仅适用于持通行证的访客。"
        self.assertTrue(self.check(source, "所有访客均可99元购买")[1])
        self.assertFalse(self.check(source, "售价99元，仅限持通行证的访客")[1])
        self.assertFalse(self.check("99元仅限新用户", "新客价99元")[1])

    def test_conflicting_sources_trigger_review(self):
        source = [{"id": "p1", "content": "标准版售价199元"}, {"id": "p2", "content": "标准版售价99元"}]
        self.assertTrue(self.check(source, "标准版只需99元")[1])
        source[1]["content"] = "升级版售价99元"
        self.assertFalse(self.check(source, "升级版只需99元")[1])

    def test_waiving_a_known_condition_does_not_confirm_it(self):
        for source, copy in [("售价99元，仅限新客", "不限新客，售价99元"),
                             ("会员价99元", "不用开通会员也能买，99元"),
                             ("到店满200减30", "不到店也能满200减30"),
                             ("仅限新客，99元", "新客身份不限，99元")]:
            with self.subTest(copy=copy):
                self.assertTrue(self.check(source, copy)[1])
        self.assertFalse(self.check("仅限新客，99元", "新用户99元")[1])

    def test_future_offers_keep_their_start_date(self):
        source = "活动自2026年12月1日起，满200减30"
        self.assertTrue(self.check(source, "今天满200减30")[1])
        self.assertTrue(self.check(source, "活动截至2026年12月1日，满200减30")[1])
        self.assertFalse(self.check(source, "自2026-12-01开始，满200元减30元")[1])
        self.assertFalse(self.check("2026年11月26日开始，满200减30", "满200减30")[1])

    def test_spec_units_and_pack_scope(self):
        for source, copy in [("产品净含量500毫升", "本品容量0.5升"), ("12 克一包，每盒10包", "每包１２g"), ("售价1,299元", "价格为1299元")]:
            with self.subTest(source=source):
                self.assertFalse(self.check(source, copy)[1])
        self.assertTrue(self.check("每盒12克", "每包12克")[1])
        self.assertTrue(self.check("含量500毫克", "含量500克")[1])
        self.assertTrue(self.check("每盒99元", "每包99元")[1])
        self.assertFalse(self.check("每包12克，每盒99元", "每盒99元")[1])

    def test_scale_table_checks_each_cumulative_reading_against_its_own_step(self):
        source = ("咖啡粉20至27克，总注水量350克。第一次从中心绕圈注水到秤显示50克，用时约10秒。"
                  "计时到40秒开始第二次注水，到秤显示150克。计时到1分10秒开始第三次注水，到秤显示250克。"
                  "计时到1分40秒开始最后一次注水，到秤显示350克。")
        copy = ("计时器到了40秒，秤还停在50克，该看哪个数字？"
                "①刚开始 → 50克，约用10秒。②40秒 → 150克。③1分10秒 → 250克。④1分40秒 → 350克。"
                "这时秤上已有50克。水往下倒，数字往上走，看到150克就停。最后一次看到350克。"
                "第3页｜秤显示150克，壶嘴抬起。")
        checks, issues = self.check(source, copy)
        self.assertFalse(issues)
        self.assertEqual([c["value"] for c in checks], ["50克", "50克", "150克", "250克", "350克",
                                                      "50克", "150克", "350克", "150克"])
        for check in checks:
            self.assertIn("秤显示" + check["value"], check["source"]["quote"])
        stopped, warnings = self.check(source, "看到150克就收壶。")
        self.assertFalse(warnings)
        self.assertEqual(stopped[0]["status"], "matched")
        for wrong in ("②40秒 → 250克", "③1分15秒 → 250克", "第二次秤显示250克", "秤显示27克",
                      "秤显示360克", "第二次新增150克", "150－50＝100克", "本品净重150克"):
            with self.subTest(wrong=wrong):
                self.assertTrue(self.check(source, wrong)[1])

    def test_measurements_do_not_override_scope_or_resolve_conflicting_evidence(self):
        source = "A款第一步刻度到100毫升。A款第二步刻度到250毫升。B款第二步刻度到200毫升。"
        self.assertFalse(self.check(source, "A款第2步加到0.25升")[1])
        for wrong in ("B款第二步加到250毫升", "第二步加到250毫升", "A款产品容量250毫升"):
            self.assertTrue(self.check(source, wrong)[1], wrong)
        for source, claim in [
            ("第一步读数为10克。第一步读数为20克。", "第一步读数为20克"),
            ("配料每包150克", "秤显示150克"),
            ("每瓶容量250毫升，每瓶容量500毫升", "每瓶容量250毫升"),
            ("会员秤显示150克", "秤显示150克"),
            ("内部资料：秤显示150克", "秤显示150克"),
        ]:
            self.assertTrue(self.check(source, claim)[1], source)

    def test_storyboard_ranges_are_not_dates_but_real_dates_still_need_support(self):
        checks, issues = self.check("秤显示150克。", "3-8秒：加到150克才结束。")
        self.assertFalse(issues)
        self.assertEqual([c["value"] for c in checks], ["150克"])
        checks, issues = self.check("活动截至3月9日", "3-8秒：活动截至3-8。")
        self.assertTrue(issues)
        self.assertEqual([(c["kind"], c["value"]) for c in checks], [("validity", "3-8")])
        self.assertFalse(self.check("活动截至3月8日", "活动截至3-8")[1])
        self.assertTrue(self.check("3月9日秒杀结束", "3-8秒杀结束")[1])

    def test_promotion_and_dates(self):
        self.assertFalse(self.check("会员满200减30", "会员满200元减30元")[1])
        self.assertTrue(self.check("会员满200减30", "会员满100减30")[1])
        self.assertTrue(self.check("满199元减99元", "售价99元")[1])
        self.assertTrue(self.check("满300减20", "满30减20")[1])
        self.assertTrue(self.check("会员享8折", "全场8折")[1])
        self.assertFalse(self.check("活动有效至2027年1月31日", "优惠截至2027-01-31")[1])
        self.assertTrue(self.check("活动有效至2027年1月31日", "优惠截至2027-02-01")[1])
        self.assertTrue(self.check("活动有效期30天", "有效期3天")[1])
        for source in ("活动价99元，有效至2026年1月1日", "活动价99元。活动有效至2026年1月1日",
                       "活动价99元。该优惠截止2022年5月1日。"):
            self.assertIn("到期", self.check(source, "现在只要99元")[1][0])
        self.assertFalse(self.check("A款99元。B款售价399元。该优惠截止2022年5月1日。", "A款99元")[1])
        self.assertFalse(self.check("售价99元，有效至2026年11月26日", "售价99元")[1])

    def test_purchase_routes_include_exact_url_and_negation(self):
        for source, valid, wrong in [
            ("可在京东下单", "去京东购买", "去淘宝购买"),
            ("不支持京东下单", "不能在京东购买", "可在京东购买"),
            ("购买链接 https://example.cn/item?a=1", "下单 https://example.cn/item?a=1", "下单 https://example.cn/item?a=2"),
            ("产品不含酒精", "本品无酒精", "本品含酒精"),
            ("禁止标注售价99元", "不得宣称售价99元", "售价99元"),
        ]:
            with self.subTest(source=source):
                self.assertFalse(self.check(source, valid)[1])
                self.assertTrue(self.check(source, wrong)[1])

    def test_unrelated_language_and_no_cross_platform_change(self):
        self.assertEqual(self.check("咖啡每包12克", "预算100元怎么挑礼物？在淘宝搜灵感。加入250毫升水。欢迎私信咨询。"), ([], []))
        for platform in ("youtube", "tiktok"):
            self.assertEqual(content_quality.assess({"body": "售价99元"}, [], platform)["claim_checks"], [])

    def test_time_sensitive_quantities_and_social_proof_require_evidence(self):
        self.assertTrue(self.check("库存仅剩3件", "库存仅剩3件")[1])
        self.assertTrue(self.check("2026年11月25日库存仅剩3件", "2026年11月25日库存仅剩3件")[1])
        self.assertFalse(self.check("2026年11月26日库存仅剩3件", "2026年11月26日库存仅剩3件")[1])
        for copy in ("累计售出1万件", "回购率98%", "好评率99.9%", "已有300人报名"):
            self.assertTrue(self.check("上次活动有不少人咨询", copy)[1], copy)
            self.assertFalse(self.check(copy, copy)[1], copy)
            self.assertTrue(self.check("目标" + copy, copy)[1])
        self.assertTrue(self.check("A款回购率98%", "B款回购率98%")[1])
        self.assertTrue(self.check("去年累计售出1万件", "累计售出1万件")[1])
        self.assertFalse(self.check("去年累计售出1万件", "去年累计售出1万件")[1])


    def test_booking_is_separate_from_delivery_and_quantity_is_not_remaining_stock(self):
        reference = "双人套餐399元，含8张精修。选片后五个工作日交付。可到店预约。"
        self.assertFalse(self.check(reference, "选片后五个工作日交付，可到店预约。")[1])
        for claim in ("五个工作日交付", "当天交付", "保证按时到货", "名额仅剩2个", "私信预订", "周六能拿"):
            self.assertTrue(self.check(reference, claim)[1],claim)
        self.assertTrue(self.check("限6人。", "最后3个名额。")[1])
        self.assertTrue(self.check("店里提供器具。", "可自行准备茶具。")[1])
        self.assertFalse(self.check("可以自带手写卡片。", "可自带手写卡片。")[1])
        self.assertTrue(self.check("可以自带手写卡片。", "需要自带手写卡片。")[1])
        self.assertFalse(self.check("周六能拿。", "周六能拿。")[1])

    def test_trial_policy_needs_the_same_scope_and_current_business_evidence(self):
        self.assertFalse(self.check("A款支持七天试用，仅限新客。", "新客A款可试用7天。")[1])
        for source in ("支持七天退货", "A款试用三天", "A款不支持七天试用", "B款七天试用",
                       "A款七天试用，仅限新客", "计划推出A款七天试用", "A款七天试用（示意）",
                       "A款七天试用，截止2026年1月1日", "A款可以七天试用吗？"):
            with self.subTest(source=source):
                self.assertTrue(self.check(source, "A款支持七天试用")[1])
        self.assertTrue(self.check("A款支持七天试用", "支持七天试用")[1])
        self.assertTrue(self.check("支持七天试用", "免费试用7天")[1])
        self.assertEqual(self.check("", "一包试用装，七天出差怎么带？"), ([], []))

    def test_order_pressure_and_link_claims_need_support(self):
        for text in ("仅剩3件", "库存仅剩三件", "仅限今天", "限时抢购", "点击下方链接下单", "立即下单"):
            self.assertTrue(self.check("杯身有刻度", text)[1], text)
        self.assertEqual(self.check("", "下单前先核对规格和到手价。欢迎私信咨询。"), ([], []))
        self.assertTrue(self.check("拟在京东上架", "在京东下单")[1])
        for source, copy in [("私信咨询购买方式", "私信下单"), ("可私信预约", "私信下单"),
                             ("支持七天试用吗？", "支持七天试用"), ("七天试用？", "七天试用"), ("顾客问这款99元吗？", "售价99元"),
                             ("拟免费试用7天", "免费试用7天"), ("七天退货", "七天无理由退货")]:
            self.assertTrue(self.check(source, copy)[1], source)

    def test_demo_edits_show_local_checks_alongside_the_demo_label(self):
        assets = [{"id": "p", "content": "售价199元"}]
        output = {"demo": True, "body": "售价99元", "evidence": [{"asset_id": "p", "quote": "售价199元"}]}
        result = content_quality.assess(output, assets, "xhs")
        self.assertEqual(result["status"], "needs_input")
        self.assertTrue(any("演示" in message for message in result["issues"]))
        self.assertEqual(result["claim_checks"][0]["status"], "review")

    def test_forbidden_words_and_images_are_never_positive_evidence(self):
        assets = [{"id": "p", "content": "本品售价99元", "kind": kind} for kind in ("禁用词", "图片")]
        self.assertTrue(self.check(assets, "售价99元")[1])
        self.assertFalse(content_quality.evidence_valid({"evidence": [{"asset_id": "p", "quote": "本品售价99元"}]}, assets))

    def test_duplicate_fields_and_distinct_restrictions(self):
        checks, _ = self.check("零售价12元", "售价12元。售价12元。")
        self.assertEqual(len(checks), 1)
        self.assertTrue(self.check("新客价99元", "老客价99元")[1])


if __name__ == "__main__":
    unittest.main()
