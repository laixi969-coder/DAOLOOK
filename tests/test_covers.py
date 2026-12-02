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
