import base64
import unittest
import xml.etree.ElementTree as ET
from server import covers


class CoverTests(unittest.TestCase):
    def test_content_recommendation_without_invented_numbers(self):
        p = covers.plan({"title": "收纳方法清单"})
        self.assertEqual(p["recommended"], "method")
        self.assertEqual(p["brief"]["title"], "收纳方法清单")
        self.assertEqual(p["brief"]["points"], [])

    def test_all_layouts_escape_and_preserve_text(self):
        title = "<测试>&中文标题"
        for style in ("brand", "method", "portrait"):
            p = covers.prepare({"title": title}, {"style": style}, [])
            result = covers.render(p)
            svg = base64.b64decode(result["url"].split(",")[1])
            root = ET.fromstring(svg)
            text = "".join(root.itertext())
            self.assertIn(title, text)
            self.assertEqual(root.attrib["width"], "1080")
            self.assertEqual(root.attrib["height"], "1440")

    def test_portrait_requires_real_asset_before_save(self):
        p = covers.prepare({"title": "真实体验"}, {"style": "portrait"}, [])
        self.assertFalse(covers.render(p)["validation"]["ready"])
        with self.assertRaises(ValueError):
            covers.render(p, final=True)

    def test_reference_colors_only_style_the_cover_and_survive_reopening(self):
        colors = ["#F8F6EF", "#282828", "#A32537"]
        prepared = covers.prepare({"title": "另一种内容"}, {"reference_colors": colors}, [])
        first = covers.render(prepared, final=True)
        root = ET.fromstring(base64.b64decode(first["url"].partition(",")[2]))
        self.assertEqual(root.find("{*}rect").get("fill"), "#f8f6ef")
        self.assertEqual(root.find("{*}g").get("fill"), "#282828")
        self.assertTrue(root.findall(".//{*}rect[@fill='#a32537']"))
        self.assertFalse(root.findall(".//{*}image"))
        reopened = covers.prepare({"title": "新的稿件"}, first["brief"], [])
        self.assertEqual(covers.render(reopened)["url"], first["url"])
        self.assertEqual(covers.reference_palette(["#999999"]), ("#999999", "#000000", "#000000"))
        self.assertEqual(covers.reference_palette(["#151515", "#171717"])[1], "#ffffff")
        for invalid in (None, "#ffffff", ["#123"], ["#ffffff"] * 7, ['" onload="x']):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                covers.prepare({"title": "测试"}, {"reference_colors": invalid}, [])

    def test_reject_overflow_and_unowned_or_unsafe_assets(self):
        for brief in (
            {"title": "字" * 37},
            {"subtitle": "\n".join(["一"] * 8)},
            {"points": ["一"] * 4},
            {"asset_id": "someone-elses"},
            {"style": "unknown"},
        ):
            with self.assertRaises(ValueError):
                covers.prepare({"title": "标题"}, brief, [])
        with self.assertRaises(ValueError):
            covers.prepare(
                {"title": "标题"},
                {"asset_id": "x"},
                [
                    {
                        "id": "x",
                        "name": "x",
                        "kind": "图片",
                        "content": "https://example.com/image.png",
                    }
                ],
            )

    def test_real_photo_embedded_and_crop_retained(self):
        photo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2uoAAAAASUVORK5CYII="
        p = covers.prepare(
            {"title": "我的真实照片"},
            {"style": "portrait", "asset_id": "a", "crop": "top"},
            [{"id": "a", "name": "本人照片", "kind": "图片", "content": photo}],
        )
        result = covers.render(p, final=True)
        svg = base64.b64decode(result["url"].split(",")[1]).decode()
        self.assertIn(photo, svg)
        self.assertIn("xMidYMin slice", svg)
        self.assertTrue(result["validation"]["ready"])
        self.assertFalse(result["demo"])

    def test_same_photo_copy_and_palette_produce_three_distinct_compositions(self):
        title = "用毛线搭一棵树"
        boxes = {}
        for style in ("brand", "method", "portrait"):
            brief = {**covers.plan({"title": title})["brief"], "style": style,
                     "reference_colors": ["#ffffff", "#101010"]}
            svg = ET.fromstring(covers.cover_svg(brief, "photo"))
            frame = svg.find(".//{*}svg")
            x, y, w, h = (int(frame.get(key)) for key in ("x", "y", "width", "height"))
            headline = svg.find(f".//{{*}}text[.='{title}']")
            self.assertIsNotNone(headline)
            boxes[style] = (x, y, w, h, int(headline.get("x")), int(headline.get("y")))
        x, y, w, h, tx, ty = boxes["brand"]
        self.assertTrue(x > 0 and w < 1080 and ty < y)
        x, y, w, h, tx, ty = boxes["method"]
        self.assertTrue(tx < x and y < ty < y + h)
        x, y, w, h, tx, ty = boxes["portrait"]
        self.assertEqual((x, y, w), (0, 0, 1080))
        self.assertGreater(ty, y + h)

    def test_semantic_wrap_preserves_text_avoids_widows_and_respects_punctuation(self):
        # Prevents lone single-char widow on last line while preserving every character.
        lines = covers.semantic_wrap("手冲挂耳咖啡怎么选", 8)
        self.assertEqual("".join(lines), "手冲挂耳咖啡怎么选")
        self.assertEqual(len(lines), 2)
        self.assertGreaterEqual(len(lines[-1]), 2)
        sentence = "实线框，画出插座现在的位置。"
        self.assertEqual(covers.semantic_wrap(sentence, 13, covers.cover_units),
                         ["实线框，", "画出插座现在的位置。"])
        # Never starts a line with closing punctuation or splits digit+unit.
        sample = "到店只要199元，今天不买就亏了！"
        wrapped = covers.semantic_wrap(sample, 8)
        self.assertEqual("".join(wrapped), sample)
        for line in wrapped:
            self.assertNotIn(line[0], covers.NO_LINE_START)
        self.assertTrue(any("199元" in line for line in wrapped))
        # Words starting with unit chars like 元旦 remain normal standalone words.
        newyear = covers.semantic_wrap("元旦假期去哪里喝咖啡", 6)
        self.assertEqual("".join(newyear), "元旦假期去哪里喝咖啡")

    def test_overlay_style_requires_photo_adapts_to_crop_and_emits_text_metadata(self):
        photo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2uoAAAAASUVORK5CYII="
        no_photo = covers.prepare({"title": "氛围感大片"}, {"style": "overlay"}, [])
        self.assertFalse(covers.render(no_photo)["validation"]["ready"])
        with self.assertRaises(ValueError):
            covers.render(no_photo, final=True)
        asset = [{"id": "a", "name": "场景图", "kind": "图片", "content": photo}]
        center = covers.render(
            covers.prepare({"title": "氛围感大片"}, {"style": "overlay", "asset_id": "a", "crop": "center"}, asset),
            final=True,
        )
        bottom = covers.render(
            covers.prepare({"title": "氛围感大片"}, {"style": "overlay", "asset_id": "a", "crop": "bottom"}, asset),
            final=True,
        )
        root_center = ET.fromstring(base64.b64decode(center["url"].split(",")[1]))
        root_bottom = ET.fromstring(base64.b64decode(bottom["url"].split(",")[1]))
        self.assertEqual(root_center.get("data-overlay"), "1")
        self.assertEqual(root_bottom.get("data-overlay"), "1")
        cy = int(root_center.get("data-text-box").split(",")[1])
        by = int(root_bottom.get("data-text-box").split(",")[1])
        # crop=bottom preserves lower subject -> places text at top; crop=center places text at bottom scrim.
        self.assertLess(by, 300)
        self.assertGreater(cy, 700)
        self.assertRegex(root_center.get("data-text-ink"), r"^#[0-9a-fA-F]{6}$")
        frame = root_center.find(".//{*}svg")
        self.assertEqual((frame.get("x"), frame.get("y"), frame.get("width"), frame.get("height")), ("0", "0", "1080", "1440"))

    def test_long_model_names_do_not_overprint_the_photo(self):
        for title in ("实测SurfaceLaptopStudio", "为什么选PhilipsSonicareDiamondClean", "新品" + "W" * 31):
            with self.subTest(title=title):
                brief = {**covers.plan({"title": title})["brief"], "style": "method"}
                svg = ET.fromstring(covers.cover_svg(brief, "photo"))
                runs = svg.findall(".//{*}text")
                self.assertEqual("".join(run.text for run in runs), title)
                for run in runs:
                    right = int(run.get("x")) + covers.cover_units(run.text) * int(run.get("font-size"))
                    self.assertLess(right, int(svg.find(".//{*}svg").get("x")))
