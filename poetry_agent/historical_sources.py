"""Fetch and preserve historical dictionary evidence, without choosing a reading."""
import hashlib
import json
import re
import urllib.request
from urllib.parse import urlencode
from pathlib import Path
from html.parser import HTMLParser


class TextExtractor(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1
        if tag in ('p','div','br','li','hr','h1','h2','h3'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)


def extract_sections(html):
    parser=TextExtractor();parser.feed(html)
    text=''.join(parser.parts)
    text=re.sub(r'[ \t\r\f]+',' ',text)
    sections=[]
    matches=list(re.finditer(r'拼音\s*[:：]\s*([^\s]+)\s*韵部\s*[:：]\s*([^\s]+)',text))
    for i,m in enumerate(matches):
        end=matches[i+1].start() if i+1<len(matches) else len(text)
        block=text[m.start():end]
        block=re.split(r'康熙字典|说文解字|說文解字|返回顶部',block,maxsplit=1)[0]
        sections.append({'pinyin':m[1],'rhyme_label':m[2],'source_quote':block.strip(),
                         'verification':'extracted publisher text, contextual sense not selected'})
    return sections,text


def fetch_historical_entries(character,directory,*,rhyme_hint=None,opener=None):
    if not isinstance(character,str) or not re.fullmatch(r'[\u4e00-\u9fff]',character):
        raise ValueError('one Chinese character required')
    params={'c':character}
    if rhyme_hint:params['ct']=rhyme_hint
    url='https://sou-yun.cn/QR.aspx?'+urlencode(params)
    request=urllib.request.Request(url,headers={'User-Agent':'VERSEFORGE-source-review/1.0'})
    with (opener or urllib.request.urlopen)(request,timeout=25) as response:raw=response.read()
    html=raw.decode('utf-8-sig');sections,text=extract_sections(html)
    path=Path(directory);path.mkdir(parents=True,exist_ok=True)
    stem=f'U{ord(character):04X}'+('-'+rhyme_hint if rhyme_hint else '')
    (path/(stem+'.html')).write_bytes(raw)
    result={'character':character,'url':url,'sha256':hashlib.sha256(raw).hexdigest(),
            'sections':sections,'status':'material_available' if sections else 'unusable_source',
            'reading_verified':False,'scope':'Archived publisher entries; no meter target or context-based choice supplied'}
    (path/(stem+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
