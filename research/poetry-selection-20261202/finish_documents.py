from pathlib import Path
import sys, json, hashlib, re, datetime

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'var/poetry-document-deps'))
sys.path.insert(0,str(Path(__file__).parent))
import collect as c
from opencc import OpenCC
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

cc=OpenCC('t2s')
W=Path(__file__).parent
fixes=[]
def correction(row, old, new, evidence):
    changed=False
    for i,line in enumerate(row['lines']):
        if old in line:
            row['lines'][i]=line.replace(old,new);changed=True
    if changed:fixes.append({'title':row['title'],'before':old,'after':new,'evidence':evidence})

def rows_for(kind):
    p=W/(kind+'-records.json')
    original=c.read(p)
    # Never rewrite the immutable downloaded source files.
    backup=W/(kind+'-before-display-normalization.json')
    if not backup.exists():c.dump(backup,original)
    if kind=='classical':
        rows=[x for x in original if x['genre']!='曲' and x.get('origin')!='supplement']
        assert len(rows)==88
        reasons=c.read(W/'classical-reasons.json');assert len(reasons)==len(rows)
        for x,reason in zip(rows,reasons):x['reason']=reason
        for x in c.read(W/'classical-supplement.json'):
            x.update({'origin':'supplement','source_status':'Public original transcription cross-checked against stated source','rights_status':'Historical original; modern annotations excluded','training_approved':False})
            rows.append(x)
        rows.sort(key=lambda x:{'诗':0,'词':1,'曲':2}[x['genre']])
    else:
        rows=original
        assert len(rows)==100
        for row in rows:
            if row['title']=='再别康桥':correction(row,'长蒿','长篙','https://www.cup.edu.cn/pub/jwc/docs/2018-03/20180319165125501073.pdf')
            if row['title'].startswith('你是人间的四月天'):correction(row,'那篇鹅黄','那片鹅黄','https://www.rthk.hk/oldassets/files/extra_file/20260424173339_1600440021.pdf')
            if row['title']=='村姑':correction(row,'干★边','干刍边','https://run.unl.pt/server/api/core/bitstreams/ff3f4b46-341e-4ea3-a027-e3e91495a218/content ; p110; citation DAI 2015:39-40')
            if row['title']=='沙扬挪拉——赠日本女郎':
                fixes.append({'title':row['title'],'before':row['title'],'after':'沙扬娜拉——赠日本女郎','evidence':'https://zh.wikisource.org/zh-hant/沙揚娜拉#十八'})
                row['title']='沙扬娜拉——赠日本女郎'
            if row['title']=='残诗':
                row['lines']=['怨谁？怨谁？这不是青天里打雷？','关着，锁上；赶明儿瓷花砖上堆灰！','别瞧这白石台阶儿光润，赶明儿，唉，','石缝里长草，石板上青青的全是霉！','那廊下的青玉缸里养着鱼真凤尾，','可还有谁给换水，谁给捞草，谁给喂？','要不了三五天准翻着白肚鼓着眼，','不浮着死，也就让冰分儿压一个扁！','顶可怜是那几个红嘴绿毛的鹦哥，','让娘娘教得顶乖，会跟着洞箫唱歌，','真娇养惯，喂食一迟，就叫人名儿骂，','现在，您叫去！就剩空院子给您答话！……']
                row['collation_url']='https://zh.wikisource.org/wiki/殘詩'
                fixes.append({'title':'残诗','action':'Replace faulty lineation and 莓 with complete 12-line Wikisource transcription','evidence':row['collation_url']})
            if row['title']=='瓶花':
                # Keep the author's quotation as epigraph, but not editorial credit line in reader document.
                row['lines']=[z for z in row['lines'] if not z.startswith('——范成大')]
                row['epigraph_author']='范成大';row['epigraph_title']='瓶花二之一'
    for row in rows:
        row.setdefault('source_body_sha256',row.get('body_sha256'))
        row['source_title']=row.get('source_title',row['title'])
        row['title']=cc.convert(row['title'])
        row['lines']=[cc.convert(z) for z in row['lines']]
        # Dates belong to the provenance record, not the selected poem body.
        while row['lines'] and re.match(r'^(一九[〇零一二三四五六七八九\d].*(年|伦敦)|\d{4}年)',row['lines'][-1]):
            row['date_note']=row['lines'].pop()
        row['display_body_sha256']=hashlib.sha256('\n'.join(row['lines']).encode()).hexdigest()
        row['id']=hashlib.sha256((str(row.get('author'))+'\0'+row['title']+'\0'+row['display_body_sha256']).encode()).hexdigest()[:16]
        row['editorial_status']='Assistant selected reading candidate; not human-approved training gold'
        assert row['lines'] and row.get('reason') and not any('★' in z or '\ufffd' in z for z in row['lines']),row['title']
    assert len(rows)==100
    assert len({r['display_body_sha256'] for r in rows})==100
    return rows

def configure(doc):
    sec=doc.sections[0];sec.top_margin=Cm(2.0);sec.bottom_margin=Cm(1.9);sec.left_margin=Cm(2.3);sec.right_margin=Cm(2.3)
    for n,font,size in [('Normal','宋体',11),('Title','黑体',22),('Heading 1','黑体',17),('Heading 2','黑体',13)]:
        s=doc.styles[n];s.font.name=font;s.font.size=Pt(size);s._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),font)
    normal=doc.styles['Normal'].paragraph_format;normal.line_spacing=1.35;normal.space_after=Pt(4)
    foot=sec.footer.paragraphs[0];foot.alignment=1
    fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');foot._p.append(fld)
    doc.core_properties.title='诗歌选读';doc.core_properties.author='';doc.core_properties.subject='题目、正文与简短选入理由'

def append(doc,kind,rows):
    doc.add_heading('现代诗选读' if kind=='modern' else '古典诗词曲选读',level=1)
    for i,row in enumerate(rows,1):
        doc.add_heading(f'{i:03d}　{row["title"]}',level=2)
        p=doc.add_paragraph();p.paragraph_format.space_after=Pt(6)
        if len(row['lines'])<=9:p.paragraph_format.keep_together=True
        p.add_run('\n'.join(row['lines']))
        p=doc.add_paragraph();p.paragraph_format.space_after=Pt(14)
        p.add_run('选入理由：').bold=True
        p.add_run(row['reason'])
        for run in p.runs:run.font.size=Pt(10);run.font.color.rgb=RGBColor.from_string('555555')

def main():
    allrows={k:rows_for(k) for k in ['classical','modern']}
    for kind,rows in allrows.items():
        c.render(kind,rows)
        doc=Document();configure(doc);append(doc,kind,rows)
        stem='现代诗100首' if kind=='modern' else '古典诗词曲100首'
        doc.save(c.OUT/(stem+'.docx'))
        print('SAVED',stem,len(rows),flush=True)
    doc=Document();configure(doc)
    append(doc,'classical',allrows['classical']);doc.add_page_break();append(doc,'modern',allrows['modern'])
    doc.save(c.OUT/'诗歌选读200首.docx')
    c.dump(W/'text-corrections.json',fixes)
    c.dump(W/'progress.json',{'modern':100,'classical':100,'status':'draft_complete_under_verification','updated_local':datetime.datetime.now().isoformat(),'training_started':False})

if __name__=='__main__':main()
