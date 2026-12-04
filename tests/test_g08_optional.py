import hashlib
import unittest
from poetry_agent.core import load_g08_style_prompt
from poetry_agent.studio import run_studio
from tests.test_vfse_v2_integration import _StudioFixtureClient, _modern_brief, _checked


class G08Tests(unittest.TestCase):
    def test_pinned_original_is_injected_only_when_selected(self):
        text = load_g08_style_prompt()
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         '04e9a7ad4445f9920d6189f0adc174bb2ed0d7c038f737a9073552061b32cb1e')
        poem = {'title': '柠檬灯', 'lines': ['柠檬是桌角微小的灯']}
        client = _StudioFixtureClient([_modern_brief(), poem, _checked()])
        result = run_studio('写桌上的柠檬，不超过12行。', client=client, style_mode='g08_original')
        self.assertIn(text, client.requests[1][0])
        self.assertEqual(result['style_engine']['mode'], 'g08_original')
        self.assertEqual(result['style_engine']['prompt_id'], 'g08-original-04e9a7ad')
        self.assertEqual(client.requests[1][2]['thinking'], 'enabled')


if __name__ == '__main__':
    unittest.main()
