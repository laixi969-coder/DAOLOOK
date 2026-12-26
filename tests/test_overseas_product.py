import unittest
from unittest.mock import patch

from server import adapters, overseas, overseas_prompt


class ProductShoots(unittest.TestCase):
    brief = dict(topic='南门店手冲体验课', language='en-zh', platform='overseas',
                 market='US', goal='reach', duration=9)
    assets = [{'id': 'a', 'kind': '产品信息', 'content': '器具和咖啡豆由店里提供。'}]
    requirements = '一人，只拍手和器具，不要字幕。'

    def test_only_one_physical_tool_and_no_unsupported_service(self):
        for language in overseas.LANGUAGES:
            brief = {**self.brief, 'language': language}
            outputs, _ = overseas.create(brief, {}, self.assets, self.requirements, '', 1, demo=True)
            self.assertEqual(len({o['first_second'] for o in outputs}), 3)
            for item in outputs:
                self.assertEqual(item['shoot_setup']['people'], 1)
                self.assertEqual(item['shoot_setup']['props'], ['一件手冲器具'])
                self.assertEqual(item['reveal_shot'], 1)
                self.assertEqual(item['casting'], '仅手部')
                self.assertNotRegex(str(item), '纸卡|字卡|纸牌|滤杯|手冲壶|试喝|学员|展示机')
                self.assertTrue(all('手冲器具' in h['visual'] for h in item['hooks']))
                self.assertEqual(item['shots'][-1]['end'], 9)
                self.assertTrue(all(not s['screen_text'] for s in item['shots']))
                self.assertNotRegex(item['body'], '[一-龥]')

    def test_explicit_paper_direction_and_unrelated_assets(self):
        paper = overseas.demo_outputs(self.brief, self.assets, 1, '纸牌转场')
        self.assertTrue(any('纸牌' in o['title'] for o in paper))
        cup = overseas.demo_outputs({**self.brief, 'topic': '马克杯'}, self.assets, 1)
        self.assertTrue(all('杯子' in o['first_second'] for o in cup))

    def test_runtime_addition_preserves_custom_versions(self):
        result = {'outputs': overseas.demo_outputs(self.brief, self.assets, 1)}
        for prompt, expected in ((overseas_prompt.VISUAL_BAOKUAN_PROMPT, True), ('项目自定义拍摄要求', False)):
            with patch.object(adapters, 'model_json', return_value=(result, 'local')) as model:
                overseas.create(self.brief, {}, self.assets, self.requirements, prompt, 1)
                self.assertEqual(overseas_prompt.PRODUCT_DIRECTION in model.call_args.args[2], expected)
