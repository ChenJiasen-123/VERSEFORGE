import json
from pathlib import Path
import tempfile
import threading
import unittest

from poetry_agent.generation_showcase import run_generation_showcase, trained_prompts
from poetry_agent.core import load_g08_style_prompt, load_vfse_v2_expansion_prompt

ANCHOR={'topic_route':'concrete_to_abstract','entry_anchor':'窗边的一片叶','world_scale':'叶脉与河流',
        'stance_and_relation':'明亮平和','arc_turn':'由一叶看见河流','avoid':'空洞口号'}


class FixtureClient:
    model='fixture-not-a-real-model'
    mock=True
    def __init__(self):
        self.requests=[];self.lock=threading.Lock()
    def complete(self,system,user,**kwargs):
        payload=json.loads(user)
        with self.lock:
            self.requests.append((system,payload,kwargs));index=len(self.requests)
        if payload.get('kind')=='vfse_v2_expand_scene':value=ANCHOR
        elif payload.get('kind')=='rpe_generate_poem':
            value={'title':'离线样稿'+str(index),'lines':['叶脉伸向窗外','一条河在掌心转弯']}
        else:
            value={'genre':'modern','topic':payload['prompt'],'max_lines':12,
                   'requirements':['现代诗，不超过12行'],'examples':[],'required_words':[],'forbidden_words':[]}
        return {'content':json.dumps(value,ensure_ascii=False)}


class GenerationShowcaseTests(unittest.TestCase):
    def test_seven_frozen_prompts_match_archives_and_local_gen08(self):
        rows=trained_prompts()
        self.assertEqual([r['generation'] for r in rows],[1,2,4,5,6,7,8])
        self.assertEqual(rows[-1]['text'],load_g08_style_prompt())
        root=Path(__file__).resolve().parents[1]
        for row in rows:
            self.assertEqual(row['text'],(root/row['source']).read_text(encoding='utf-8-sig').strip())

    def test_twenty_one_independent_drafts_share_one_original_expansion_and_never_evolve(self):
        client=FixtureClient();phases=[]
        with tempfile.TemporaryDirectory() as folder:
            r=run_generation_showcase('窗边的一片叶',client=client,directory=folder,
                progress=lambda phase,*rest:phases.append(phase))
        self.assertEqual(len(r['candidates']),21)
        self.assertEqual({g:sum(c['generation']==g for c in r['candidates']) for g in (1,2,4,5,6,7,8)},
                         {g:3 for g in (1,2,4,5,6,7,8)})
        self.assertEqual(r['selected_candidate_id'],'Gen08-1')
        self.assertFalse(r['polish']);self.assertEqual(r['calls'],23)
        expansion=[x for x in client.requests if x[1].get('kind')=='vfse_v2_expand_scene']
        writers=[x for x in client.requests if x[1].get('kind')=='rpe_generate_poem']
        self.assertEqual(len(expansion),1);self.assertEqual(len(writers),21)
        self.assertTrue(expansion[0][0].startswith(load_vfse_v2_expansion_prompt()))
        self.assertEqual(len({w[1]['scene_expansion_anchor'] for w in writers}),1)
        self.assertEqual({w[1]['style_prompt'] for w in writers},{r['text'] for r in trained_prompts()})
        self.assertIn('expanding',phases)

    def test_expansion_can_be_disabled_without_changing_the_frozen_prompts(self):
        client=FixtureClient()
        with tempfile.TemporaryDirectory() as folder:
            r=run_generation_showcase('树叶',client=client,directory=folder,expansion_enabled=False)
        self.assertIsNone(r['expansion']);self.assertEqual(r['calls'],22)
        for _,payload,_ in client.requests:
            self.assertNotEqual(payload.get('kind'),'vfse_v2_expand_scene')
            self.assertNotIn('scene_expansion_anchor',payload)


if __name__=='__main__':unittest.main()
