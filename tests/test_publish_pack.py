from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from tests import test_rewrite as fixture
from server import db as D, jobs, publish_pack


class PublishPackTests(unittest.TestCase):
    tearDown = fixture.RewriteTests.tearDown
    post = fixture.RewriteTests.post

    def setUp(self):
        self.prepare_draft()
        path = self.route + "/publish-pack/studio"
        photo = self.post(path, {"action": "photo", "id": self.photo})[1]
        status, result = self.post(path, {"action": "scope", "id": self.photo,
                                          "scope": "deliver", "digest": photo["digest"]})
        self.assertEqual(status, 200, result)

    def prepare_draft(self):
        fixture.RewriteTests.setUp(self)
        self.project = self.p
        photo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2uoAAAAASUVORK5CYII="
        self.photo = self.post("/api/assets", {"kind": "图片", "name": "门店图", "content": photo})[1]["id"]
        with D.db() as c:
            c.execute("INSERT INTO source_contents(id,project_id,platform,url,data,created_at) VALUES (?,?,?,?,?,?)",
                      ("a"*32, self.project, "xhs", "", "{}", D.now()))
            self.content = {"title": "手冲挂耳", "body": "本周到店价199元，仅限会员。\n营业期间可在门店购买。",
                             "cover_text": "手冲挂耳", "tags": ["咖啡"], "image_asset_ids": [self.photo]}
            c.execute("INSERT INTO creation_outputs(id,source_id,project_id,data,created_at) VALUES (?,?,?,?,?)",
                      ("b"*32, "a"*32, self.project, D.dumps(self.content), D.now()))
        self.route = "/api/creations/" + "b"*32

    def confirm_with_price(self):
        aid = self.post("/api/assets", {"kind": "产品信息", "name": "门店价格",
                                        "content": "本周到店价199元，仅限会员。营业期间可在门店购买。"})[1]["id"]
        task = self.post("/api/original", {"topic": "价格", "platform": "xhs", "assets": [aid],
                                           "skip_question": True})[1]["task_ids"][0]
        with D.db() as c:
            c.execute("UPDATE creation_outputs SET task_id=? WHERE id=?", (task, "b"*32))
        digest = self.c.req(self.route + "?project_id=" + self.project)[1]["source_digest"]
        status, result = self.post(self.route + "/ready", {"revision": 0, "source_digest": digest})
        self.assertEqual(status, 200, result)

    def get(self, extra="", project=None, revision=0):
        return self.c.req(self.route + f"/publish-pack?project_id={project or self.project}&revision={revision}" + extra)

    def test_new_revision_cannot_use_an_earlier_booking_page_preview(self):
        with D.db() as c:
            self.content.update(body="拆开纸封。\n冲泡挂耳。\n到京东下单。", goal="sales", cta="欢迎咨询。")
            c.execute("UPDATE creation_outputs SET data=? WHERE id=?", (D.dumps(self.content), "b"*32))
        self.confirm_with_price()
        path = self.route + "/publish-pack/studio"
        old = self.post(path, {"revision": 0})[1]
        self.assertIn("到京东下单", old["pages"][2]["text"])
        self.assertTrue(any("京东" in m for m in old["issues"]))
        changes = {"body":"拆开纸封。\n冲泡挂耳。\n先核对包装规格和到手价。"}
        self.assertEqual(self.post(self.route + "/edit", {"revision":0,"changes":changes})[0], 200)
        digest = self.c.req(self.route + "?project_id=" + self.project)[1]["source_digest"]
        self.assertEqual(self.post(self.route + "/ready", {"revision":1,"source_digest":digest})[0], 200)
        new = self.post(path, {"revision":1})[1]
        args = dict(action="export", confirmed=True, revision=1, files=["a"*64]*3)
        for preview, code in ((old,409), (new,200)):
            result = self.post(path, dict(args, state=preview["state"], digests=[p["digest"] for p in preview["pages"]]))
            self.assertEqual(result[0], code, result)

    def test_final_title_and_unpictured_body_rechecked_by_both_exports(self):
        with D.db() as c:
            self.content.update(title="七天试用", body="拆开纸封。\n冲泡挂耳。\n京东有售。", goal="sales",
                                cta="欢迎咨询。", missing=["内部记录"], quality={"status": "checked"})
            c.execute("UPDATE creation_outputs SET data=? WHERE id=?", (D.dumps(self.content), "b"*32))
        self.confirm_with_price()
        path = self.route + "/publish-pack/studio"
        view = self.post(path, {"revision": 0})[1]
        self.assertNotIn("京东", "".join(page["text"] for page in view["pages"]))
        self.assertTrue(any("标题" in m and "试用" in m for m in view["issues"]), view["issues"])
        self.assertTrue(any("正文" in m and "京东" in m for m in view["issues"]), view["issues"])
        self.assertEqual(set(view["copy"]), {"title", "body", "tags"})
        args = dict(action="export", confirmed=True, revision=0, state=view["state"],
                    digests=[p["digest"] for p in view["pages"]], files=["a"*64]*3)
        self.assertEqual(self.post(path, args)[0], 409)
        self.assertEqual(self.get("&check=" + self.get()[1]["state"])[0], 409)
        self.assertEqual(self.post(path, {**args, "roles": ["cover"], "files": ["a"*64]})[0], 200)
        changes = {"title": "手冲挂耳", "body": "拆开纸封。\n冲泡挂耳。\n先核对包装规格和到手价。"}
        self.assertEqual(self.post(self.route + "/edit", {"revision": 0, "changes": changes})[0], 200)
        digest = self.c.req(self.route + "?project_id=" + self.project)[1]["source_digest"]
        self.assertEqual(self.post(self.route + "/ready", {"revision": 1, "source_digest": digest})[0], 200)
        fixed = self.post(path, {"revision": 1})[1]
        self.assertFalse(fixed["issues"])
        self.assertEqual(self.post(path, {**args, "revision": 1, "state": fixed["state"]})[0], 200)
        self.assertEqual(self.get("&check=" + self.get(revision=1)[1]["state"], revision=1)[0], 200)

    def test_confirmation_project_and_revision_required_for_preview_and_export(self):
        self.assertEqual(self.get()[0], 409)
        self.confirm_with_price()
        status, preview = self.get()
        self.assertEqual(status, 200, preview)
        self.assertEqual(len(preview["pages"]), 3)
        self.assertEqual(list(preview["images"]), [self.photo])
        self.assertTrue(all(p["photo"] == self.photo for p in preview["pages"]))
        self.assertIn("199元，仅限会员。", preview["pages"][1]["svg"])
        self.assertEqual(preview["copy"]["body"], self.content["body"])
        check = "&check=" + preview["state"]
        self.assertEqual(self.get(check)[1], {"ok": True})
        other = self.c.req("/api/projects", "POST", {"name": "其他项目"})[1]["id"]
        self.assertEqual(self.get(check, project=other)[0], 404)
        edited = self.post(self.route + "/edit", {"revision": 0, "changes": {"title":"改过的标题"}})
        self.assertEqual(edited[0], 200, edited)
        self.assertEqual(self.get(check)[0], 409)
        self.assertEqual(self.get(revision=1)[0], 409)

    def test_unlinked_photos_require_selection_and_deleted_media_invalidates_export(self):
        with D.db() as c:
            c.execute("UPDATE creation_outputs SET data=json_remove(data,'$.image_asset_ids') WHERE id=?", ("b"*32,))
        self.confirm_with_price()
        self.assertEqual(self.get()[1]["pages"], [])
        self.assertEqual(self.get("&photo=" + "c"*32)[0], 409)
        status, preview = self.get("&photo=" + self.photo)
        self.assertEqual(status, 200, preview)
        self.c.req("/api/assets/"+self.photo, "DELETE", {"project_id":self.project})
        self.assertEqual(self.get("&photo="+self.photo+"&check="+preview["state"])[0], 409)
        self.assertEqual(self.get()[1], {"choices": [], "pages": []})
        with D.db() as c:
            c.execute("UPDATE source_contents SET platform='douyin' WHERE id=?", ("a"*32,))
        self.assertEqual(self.get()[0], 400)

    def test_latest_saved_colors_reach_every_page_and_invalidate_a_stale_export(self):
        self.confirm_with_price()
        previous = self.get()[1]
        colors = ["#fff0db", "#152839", "#963d48"]
        status, task = self.post("/api/cover", {"creation_id": "b"*32, "brief": {
            "title": "另一个封面标题", "reference_colors": colors}})
        self.assertEqual(status, 202, task)
        jobs.run(task["task_ids"][0])
        self.assertEqual(self.get("&check=" + previous["state"])[0], 409)
        pack = self.get()[1]
        for page in pack["pages"]:
            self.assertIn(colors[0], page["svg"])
            self.assertIn(colors[1], page["svg"])
            self.assertIn(colors[2], page["svg"])
            self.assertNotIn("另一个封面标题", page["svg"])
        self.assertEqual(pack["copy"]["body"], self.content["body"])
        self.assertEqual(self.get("&check=" + pack["state"])[1], {"ok": True})

    def test_saved_direction_and_crop_follow_the_approved_cover_only(self):
        from xml.etree import ElementTree

        self.confirm_with_price()
        previous = self.get()[1]
        inner_pages = previous["pages"][1:]
        for style, crop, align in (("portrait", "center", "xMidYMid"), ("portrait", "bottom", "xMidYMax"),
                                   ("method", "bottom", "xMidYMax")):
            with self.subTest(style=style, crop=crop):
                status, task = self.post("/api/cover", {"creation_id": "b"*32, "brief": {
                    "style": style, "crop": crop, "asset_id": self.photo,
                    "title": "试排标题", "subtitle": "未确认副标题", "brand": "试排署名", "points": ["试排清单"]}})
                self.assertEqual(status, 202, task)
                jobs.run(task["task_ids"][0])
                self.assertEqual(self.get("&check=" + previous["state"])[0], 409)
                pack = self.get()[1]
                svg = ElementTree.fromstring(pack["pages"][0]["svg"])
                self.assertEqual("".join(svg.itertext()), self.content["cover_text"])
                self.assertEqual(svg.find(".//{*}image").get("preserveAspectRatio"), align + " slice")
                frame = svg.find(".//{*}svg")
                self.assertEqual(int(frame.get("x")) == 0, style == "portrait")
                self.assertEqual(pack["pages"][0]["photo"], self.photo)
                self.assertEqual(pack["pages"][1:], inner_pages)
                self.assertEqual(self.get("&check=" + pack["state"])[0], 200)
                previous = pack

    def test_opener_gives_way_to_evidence_and_complete_booking_terms(self):
        opener = "第一次来，要自己带壶吗？"
        answer = "器具和咖啡豆由店里提供。先来试试握壶的手感，再决定买不买。"
        close = "周六，南门店手冲体验课。每人128元，限招6人。想和朋友一起来，私信「手冲」先问余位。"
        body = "\n\n".join((opener, answer, close))
        self.assertEqual(publish_pack.info_pages({"body":body,"cover_text":"要先买一套器具吗？"}), [answer, close])
        for separator in ("\n", ""):
            body = separator.join((opener, "器具由店里提供。", "周六，南门店开课。", "体验价69元。",
                                   "周六上午场除外。", "私信预约。"))
            evidence, terms = publish_pack.info_pages({"body":body})
            self.assertEqual(evidence, "器具由店里提供。")
            self.assertEqual(terms.replace("\n",""), "周六，南门店开课。体验价69元。周六上午场除外。私信预约。")

    def test_sections_keep_checklists_and_readings_with_their_headings(self):
        first = "先看吊牌\n□ 商品尚未使用\n□ 没有洗涤\n□ 吊牌完好"
        second = "再选位置\n衣领、袖口或口袋，先比一比平时的穿法。"
        for sep in ("\n\n", "\r\n  \r\n"):
            self.assertEqual(publish_pack.info_pages({"body": first + sep + second}), [first, second])
        readings = "开始时间 → 累计重量\n开始 → 50克\n40秒 → 150克\n1分10秒 → 250克\n1分40秒 → 350克"
        answer = "先把秤归零。\n之后的读数都是累计重量。"
        self.assertEqual(publish_pack.info_pages({"body": answer + "\n\n" + readings}), [answer, readings])
        from xml.etree import ElementTree
        svg = ElementTree.fromstring(publish_pack.text_svg(readings, 2, "brand", None))
        self.assertEqual("".join(svg.itertext()), readings.replace("\n", ""))
        arrows = [t.get("x") for t in svg.findall(".//{*}text") if t.text == "→"]
        self.assertEqual(len(arrows), 5)
        self.assertEqual(len(set(arrows)), 1)

    def test_single_paragraph_drafts_keep_restrictions_and_never_export_empty_pages(self):
        for body in ("挂耳咖啡199元。仅限到店会员。温水冲开即可。",
                     "挂耳咖啡199元。\n仅限到店会员。\n温水冲开即可。"):
            points = publish_pack.info_pages({"body": body})
            self.assertEqual(len(points), 2)
            self.assertIn("199元", points[0])
            self.assertIn("仅限到店会员", points[0])
            self.assertEqual(points[1], "温水冲开即可。")
        long = "原始背景文字" * 180 + "。另外有冷萃做法。也可以做成热饮。"
        self.assertEqual(publish_pack.info_pages({"body":long}), ["另外有冷萃做法。", "也可以做成热饮。"])
        self.assertEqual(publish_pack.info_pages({"body":"品质好", "cta":"品质好", "title":"好咖啡"}), [])
        self.assertEqual(publish_pack.info_pages({"body":"到店可试饮", "hook":"想知道风味吗？"}), ["到店可试饮", "想知道风味吗？"])
        with D.db() as c:
            c.execute("UPDATE creation_outputs SET data=json_set(data,'$.body','只有一段') WHERE id=?", ("b"*32,))
        self.post(self.route + "/ready", {"revision": 0})
        result = self.get()[1]
        self.assertTrue(result["needs_edit"])
        self.assertEqual(result["pages"], [])
        self.assertNotIn("state", result)

    def test_changes_to_selected_facts_invalidate_confirmation_and_open_download(self):
        product = {"name":"门店价格","kind":"产品信息","content":"本周到店价199元，仅限会员。营业期间可在门店购买。"}
        aid = self.post("/api/assets", product)[1]["id"]
        task = self.post("/api/original",{"topic":"价格","platform":"xhs","assets":[aid],"skip_question":True})[1]["task_ids"][0]
        cid = "b"*32
        with D.db() as c:
            c.execute("UPDATE creation_outputs SET task_id=? WHERE id=?", (task, cid))
        def view():
            return self.c.req(self.route+"?project_id="+self.project)[1]
        def confirm(digest):
            return self.post(self.route+"/ready",{"revision":0,"source_digest":digest})
        original = view()["source_digest"]
        self.c.req("/api/assets/"+aid,"PATCH",{**product,"project_id":self.project,"content":"会员价189元。"})
        self.assertEqual(confirm(original)[0],409)
        self.assertEqual(self.post(self.route+"/ready",{"revision":0})[0],409)
        self.assertEqual(confirm(view()["source_digest"])[0],409)
        self.c.req("/api/assets/"+aid,"PATCH",{**product,"project_id":self.project})
        original = view()["source_digest"]
        self.assertEqual(confirm(original)[0],200)
        old_pack = self.get()[1]["state"]
        self.c.req("/api/assets/"+aid,"PATCH",{**product,"project_id":self.project,"content":product["content"].replace("199", "299")})
        updated = view()
        self.assertTrue(updated["readiness_stale"])
        self.assertIsNone(updated["ready_at"])
        self.assertNotEqual(original,updated["source_digest"])
        self.assertEqual(confirm(original)[0],409)
        self.assertEqual(self.get("&check="+old_pack)[0],409)
        self.assertEqual(confirm(updated["source_digest"])[0],409)
        self.assertEqual(self.get("&check="+old_pack)[0],409)
        self.assertTrue(updated["data"]["quality"]["blockers"])
        self.assertEqual(self.get()[0],409)
        self.c.req("/api/assets/"+aid,"PATCH",{**product,"project_id":self.project})
        self.assertEqual(confirm(view()["source_digest"])[0],200)
        new_pack = self.get()[1]["state"]
        self.assertEqual(self.get("&check="+new_pack)[0],200)
        self.c.req("/api/assets/"+aid,"DELETE",{"project_id":self.project})
        self.assertEqual(self.get("&check="+new_pack)[0],409)
        self.assertTrue(view()["readiness_stale"])

    def test_legacy_confirmation_can_be_reviewed_after_publication_and_keeps_first_timestamp(self):
        cid = "b"*32
        legacy = "2026-01-01T08:00:00+00:00"
        with D.db() as c:
            c.execute("INSERT INTO creation_readiness(creation_id,revision,first_confirmed_at,confirmed_at) VALUES (?,0,?,?)",
                      (cid,legacy,legacy))
        self.assertEqual(self.post("/api/tracking/"+cid,{"status":"published"})[0],200)
        self.assertEqual(self.get()[0],409)
        view = self.c.req(self.route+"?project_id="+self.project)[1]
        self.assertTrue(view["readiness_stale"])
        self.assertEqual(self.post(self.route+"/ready",{"revision":0,"source_digest":view["source_digest"]})[0],200)
        self.assertEqual(self.get()[0],200)
        with D.db() as c:
            self.assertEqual(c.execute("SELECT first_confirmed_at FROM creation_readiness WHERE creation_id=?",(cid,)).fetchone()[0],legacy)

    def test_zip_opens_with_standard_reader_and_chinese_filenames(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "图文.zip"
            js = ("const {zip}=require('./web/publish-pack.js');"
                  "const {writeFileSync}=require('node:fs');"
                  "zip([['1-封面.png',new Uint8Array([0,127,255])],['正文.txt',new TextEncoder().encode('完整正文')]])"
                  ".arrayBuffer().then(b=>writeFileSync(process.argv[1],Buffer.from(b)))")
            subprocess.run(["node", "-e", js, str(dest)], cwd=root, check=True)
            with zipfile.ZipFile(dest) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read("正文.txt").decode(), "完整正文")
                self.assertEqual(archive.read("1-封面.png"), bytes([0,127,255]))

    def test_offers_without_price_keep_their_conditions_and_multiline_cover_keeps_the_title(self):
        for body in ("本周买一赠一。\n仅限会员。\n欢迎进店参观。","免费换新。仅限会员。门店周末营业。"):
            pages = publish_pack.info_pages({"body": body})
            self.assertEqual(len(pages),2)
            self.assertIn("仅限会员",pages[0])
        title = "\r\n".join(["会员","专享"]*9)
        from xml.etree import ElementTree
        for style in ("brand", "method", "portrait"):
            svg = publish_pack.layouts({"title": title}, ["内页一", "内页二"], style=style, crop="bottom")[0]
            cover = ElementTree.fromstring(svg)
            visible = "".join(node.text or "" for node in cover.findall(".//{*}text"))
            self.assertEqual("".join(visible.split()), "".join(title.split()))
            self.assertEqual(cover.find(".//{*}image").get("preserveAspectRatio"), "xMidYMax slice")

    def test_inner_svg_groups_multiline_points_into_cards_and_emits_contrast_metadata(self):
        from xml.etree import ElementTree

        text = "1. 先看豆子烘焙日期\n2. 水温控制在90度\n3. 闷蒸30秒再注水"
        svg = publish_pack.inner_svg(text, 0, ("#f8f5ec", "#1f241e", "#b4432a"))
        root = ElementTree.fromstring(svg)
        self.assertEqual("".join(root.itertext()), text.replace("\n", ""))
        self.assertRegex(root.get("data-text-box"), r"^\d+,\d+,\d+,\d+$")
        self.assertEqual(root.get("data-text-ink"), "#1f241e")
        # Multi-item structured text renders one subtle card rect per item.
        cards = [r for r in root.findall(".//{*}rect") if r.get("fill-opacity") == "0.06"]
        self.assertEqual(len(cards), 3)
        self.assertEqual(root.find(".//{*}image").get("preserveAspectRatio"), "xMidYMid slice")
