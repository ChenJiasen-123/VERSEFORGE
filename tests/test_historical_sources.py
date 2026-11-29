import unittest
from poetry_agent.historical_sources import extract_sections


class HistoricalSourceTests(unittest.TestCase):
    def test_actual_pinyin_sections_remain_separate(self):
        sections,_=extract_sections('<div>拼音：kōng 韵部：东</div><p>徒然</p><hr><div>拼音：kòng 韵部：送</div><p>闲暇</p>')
        self.assertEqual([s['pinyin'] for s in sections],['kōng','kòng'])
        self.assertNotIn('闲暇',sections[0]['source_quote'])
    def test_script_text_is_not_dictionary_evidence(self):
        sections,_=extract_sections('<script>拼音：x 韵部：假</script><p>验证页面</p>')
        self.assertEqual(sections,[])


if __name__=='__main__':unittest.main()
