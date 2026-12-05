import hashlib,json,tempfile,unittest
from pathlib import Path
from poetry_agent.historical_sources import extract_sections
from poetry_agent.snapshot_readings import snapshot_cards,select_snapshot_readings,sense_passages,usable_sense_quote


class SnapshotTests(unittest.TestCase):
    def test_part_of_speech_or_orphan_citation_is_not_a_sense(self):
        for text in ('〈副〉','〈名〉','拼音：chóng','词义区段摘录：。——《说文》'):
            self.assertFalse(usable_sense_quote(text))
        for text in ('再次，另一次，重新，又','鸟叫，喻寻求志趣相投的朋友','归，返也。——《广雅》'):
            self.assertTrue(usable_sense_quote(text))
    def test_given_sense_id_retrieves_exact_publisher_text_before_independent_review(self):
        with tempfile.TemporaryDirectory() as d:
            self.material(d)
            class Client:
                calls=0
                def complete(self,system,user,**kwargs):
                    self.calls+=1;payload=json.loads(user)
                    if self.calls==1:
                        entry=payload['cases'][0]['entries'][0]
                        sid=next(k for k,v in entry['sense_passages'].items() if '里面' in v)
                        value={'choices':[{'id':'1-1','card_id':entry['id'],'sense_id':sid,
                            'basis':'中','rationale':'当前方位'}]}
                    else:
                        assert payload['proposals'][0]['sense_quote']=='里面；中央。'
                        value={'checks':[{'id':'1-1','character':'中','verdict':'supported','reason':'本句方位可通'}]}
                    return {'content':json.dumps(value)}
            result=select_snapshot_readings({'lines':['中']},d,Client())
            self.assertEqual(result['status'],'pass')
            self.assertEqual(result['decisions'][0]['sense'],'里面；中央。')
            self.assertEqual(sense_passages({'source_quote':'  甲\n\n乙。\n'}),{'s1':'甲','s2':'乙。'})
            self.assertEqual(sense_passages({'source_quote':'拼音：zhōng 韵部：东\n里面。'}),{'s1':'里面。'})

    def test_fabricated_local_quote_is_withheld_without_discarding_other_positions(self):
        with tempfile.TemporaryDirectory() as d:
            self.material(d)
            class Client:
                calls=0
                def complete(self,system,user,**kwargs):
                    self.calls+=1;payload=json.loads(user)
                    if self.calls==1:
                        cid=payload['cases'][0]['entries'][0]['id']
                        value={'choices':[{'id':f'1-{j}','card_id':cid,
                            'sense_quote':'里面' if j==1 else '捏造的释义','basis':'中','rationale':'方位'} for j in (1,2)]}
                    else:
                        assert len(payload['proposals'])==1
                        value={'checks':[{'id':'1-1','character':'中','verdict':'supported','reason':'有据'}]}
                    return {'content':json.dumps(value)}
            c=Client();result=select_snapshot_readings({'lines':['中中']},d,c)
            self.assertEqual(result['status'],'unknown')
            self.assertEqual(len(result['decisions']),1)
            self.assertEqual(result['rejected_proposals'][0]['id'],'1-2')
            self.assertEqual(c.calls,2)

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
