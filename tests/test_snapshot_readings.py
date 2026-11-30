import hashlib,json,tempfile,unittest
from pathlib import Path
from poetry_agent.historical_sources import extract_sections
from poetry_agent.snapshot_readings import snapshot_cards,select_snapshot_readings


class SnapshotTests(unittest.TestCase):
    def material(self,directory):
        html='<p>拼音：zhōng 韵部：东</p><p>里面；中央。</p>'.encode()
        stem=Path(directory)/'U4E2D';stem.with_suffix('.html').write_bytes(html)
        row={'character':'中','url':'https://sou-yun.cn/QR.aspx?c=%E4%B8%AD',
            'sha256':hashlib.sha256(html).hexdigest(),'sections':extract_sections(html.decode())[0]}
        stem.with_suffix('.json').write_text(json.dumps(row),encoding='utf-8')
        return stem,row

    def test_byte_hash_and_section_text_both_need_to_match(self):
        with tempfile.TemporaryDirectory() as d:
            stem,row=self.material(d);cards,missing=snapshot_cards(d,'中')
            self.assertEqual(len(cards),1);self.assertEqual(missing,[])
            row['sections'][0]['pinyin']='zhòng'
            stem.with_suffix('.json').write_text(json.dumps(row),encoding='utf-8')
            self.assertEqual(snapshot_cards(d,'中'),({},['中']))
            self.material(d);stem.with_suffix('.html').write_bytes(b'changed')
            self.assertEqual(snapshot_cards(d,'中'),({},['中']))

    def test_independent_rejection_withholds_exact_position_without_reroll(self):
        with tempfile.TemporaryDirectory() as d:
            self.material(d)
            class Client:
                calls=0
                def complete(self,system,user,**kwargs):
                    self.calls+=1;payload=json.loads(user)
                    if self.calls==1:
                        assert 'tones' not in user and 'rhyme' not in user
                        cid=payload['cases'][0]['entries'][0]['id']
                        value={'choices':[{'id':f'1-{j}','card_id':cid,'sense_quote':'里面',
                            'basis':'中','rationale':'方位'} for j in (1,2)]}
                    else:
                        assert 'tone' not in payload['proposals'][0]
                        value={'checks':[{'id':f'1-{j}','character':'中',
                            'verdict':'supported' if j==1 else 'uncertain','reason':'当前语境依据'} for j in (1,2)]}
                    return {'content':json.dumps(value)}
            client=Client();r=select_snapshot_readings({'title':'复核','lines':['中中']},d,client)
            self.assertEqual(client.calls,2);self.assertEqual(r['status'],'unknown')
            self.assertEqual([p['position'] for p in r['decisions']],[1])
            self.assertEqual(len(r['unresolved']),1)

    def test_no_source_is_not_an_automatic_reading(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(snapshot_cards(d,'中'),({},['中']))

    def test_registered_source_is_an_option_not_an_automatic_context_pass(self):
        with tempfile.TemporaryDirectory() as d:
            card={'character':'中','pinyin':'zhōng','sense':'里面','tone':'P','rhyme':'东',
                'source':'audited fixture','source_quote':'里面，中央','verified':True}
            class Client:
                calls=0
                def complete(self,system,user,**kwargs):
                    self.calls+=1;payload=json.loads(user)
                    assert payload['cases'][0]['entries'][0]['id']=='registered-c'
                    return {'content':json.dumps({'choices':[{'id':'1-1','card_id':None}]})}
            c=Client();result=select_snapshot_readings({'lines':['中']},d,c,registered_cards={'c':card})
            self.assertEqual(c.calls,1)
            self.assertEqual(result['decisions'],[])
            self.assertEqual(result['status'],'unknown')

if __name__=='__main__':unittest.main()
