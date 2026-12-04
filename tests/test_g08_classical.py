import unittest
from tests.test_studio import Client,brief
from poetry_agent.studio import run_studio
class ClassicalGen8Tests(unittest.TestCase):
 def test_classical_prompt_reaches_writer_without_modern_rules(self):
  b=brief(genre='wujue',topic='春日归家',max_lines=4,requirements=['五言绝句'],examples=[],pattern='ze_rhyme')
  p={'title':'春归','lines':['小雨过柴扉，','春风拂客衣。','儿童迎巷口，','笑指燕初归。']}
  c=Client([b,p,{'checks':[]}])
  r=run_studio('写一首五言绝句，春日归家。',client=c,style_mode='g08_classical',allow_revision=False)
  writer=c.requests[1][0]
  self.assertIn('古典风格引擎',writer)
  self.assertIn('对面落笔',writer)
  self.assertNotIn('现代诗必须分节呼吸',writer)
  self.assertNotIn('不要押韵',writer)
  self.assertEqual(r['style_engine']['mode'],'g08_classical')
  self.assertEqual(r['model'],'fixture')
  self.assertEqual(r['poem'],p)
