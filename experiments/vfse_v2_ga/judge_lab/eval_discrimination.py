"""Exact rank U/AUC, no scipy required. All dispersions use population std ddof=0."""
import statistics as st
from build_pool import load,dump,HERE
def spread(xs): return {'n':len(xs),'mean':st.mean(xs),'median':st.median(xs),'std':st.pstdev(xs),'min':min(xs),'max':max(xs),'range':max(xs)-min(xs)}
def main():
    pool={p['poem_id']:p for p in load('pool_v1.json')}; key=load('sample_key.json')['mapping']
    rows=[dict(s,**{k:pool[key[s['anonymous_id']]][k] for k in ('source_group','title','old_v6')}) for s in load('v7_scores.json')['scores']]
    real=[s['score_100'] for s in rows if s['source_group']=='corpus_held_out']; ai=[s['score_100'] for s in rows if s['source_group']!='corpus_held_out']
    u=sum((a>b)+.5*(a==b) for a in real for b in ai); auc=u/(len(real)*len(ai))
    c=[s for s in rows if s['source_group']=='gen6_C']
    allscores={key[s['anonymous_id']]:s for s in load('v7_scores.json')['scores']}
    allscores.update({load('supplement_key.json')[s['anonymous_id']]:s for s in load('v7_supplement.json')['scores']})
    full=[p for p in pool.values() if p['source_group']=='gen6_C']
    whim=[]
    for p in full:
        j=p['old_v6']['judge']; ds=j.get('dimensions',j.get('raw',{}).get('dimensions',{}))
        if 'whimsical_twist' in ds: whim.append(ds['whimsical_twist']['score'])
    result={'auc':auc,'U':u,'human':spread(real),'ai':spread(ai),'mean_gap':st.mean(real)-st.mean(ai),'median_gap':st.median(real)-st.median(ai),'sample_C_v7':spread([s['score_100'] for s in c]),'sample_C_v6_raw':spread([s['old_v6']['score'] for s in c]),'full_C_v6_raw':spread([p['old_v6']['score'] for p in full]),'full_C_v7_ancillary':spread([allscores[p['poem_id']]['score_100'] for p in full]),'full_C_whimsical_twist':spread(whim) if whim else None}
    dump('discrimination_metrics.json',result)
    lines=['# Judge v7 区分度实验','',f'固定种子 7122026；4 held_out 真诗 + 12 AI。Mann–Whitney U={u:g}/48，AUC={auc:.4f}（同分计半）；均值差 {result["mean_gap"]:.2f}，中位数差 {result["median_gap"]:.2f}（真诗−AI，100分制）。','',f'真诗均值 {st.mean(real):.2f} / 中位数 {st.median(real):.2f}；AI 均值 {st.mean(ai):.2f} / 中位数 {st.median(ai):.2f}。','', '## Gen6 C 离散度（总体标准差 ddof=0）','', '|范围|v7 std / 极差（100）|v6 std / 极差（5）|v6 std / 极差（线性乘20）|','|---|---|---|---|']
    for label,a,b in [('盲评4首',result['sample_C_v7'],result['sample_C_v6_raw']),('全8首（含后续非严格盲评补读）',result['full_C_v7_ancillary'],result['full_C_v6_raw'])]: lines.append(f'|{label}|{a["std"]:.3f} / {a["range"]:.2f}|{b["std"]:.3f} / {b["range"]:.2f}|{20*b["std"]:.3f} / {20*b["range"]:.2f}|')
    lines+=['',f'全C组 v6 literary_quality max={result["full_C_v6_raw"]["max"]:.2f}。这只是观测上限，并非rubric硬上限。whimsical_twist：{result["full_C_whimsical_twist"]}。不能把不同量纲直接比较；v7低分段压缩也是可能的副作用。','', '主分析的负结果：4首C的v7标准差1.738，小于v6同尺度2.165，极差4.18也小于5.00，不能宣称这4首内部区分度改善。全8首补读的v7标准差11.968大于v6同尺度3.307，但补读并非严格盲评，只是辅助证据。','', '## 否决规则与拦截','', 'raw=20×六维加权和；每个标签因子相乘，再取所有命中标签最低封顶。系数与封顶在 rubric_v7.py 冻结；不依据来源施加。所有标签最高封顶≤74。','']
    for s in c: lines.append(f'- 《{s["title"]}》：v6 {s["old_v6"]["score"]:.2f}/5 → v7 {s["score_100"]:.2f}/100；raw {s["raw_100"]:.2f}；'+', '.join(s['taste_veto_flags']))
    lines+=['','主分析4/4首C被标记，v7为34.27–38.45，旧v6为75–80/100；其原始六维分也未达到75，因此这些实例不能单独证明“高raw被veto救回”的增量收益。规则对六维全5分的严重标签仍可封顶至69或72，程序另验证这一性质。主分析12首AI中11首、4首真诗中2首命中标签，须由人类后续校准是否过严。','', '拦截是本评委自身标签与规则的一致性，尚无独立人类真值，不能声称准确率或假阳性率。真诗《大地之诗》同样被结尾说满折损，避免以真诗身份豁免。','', '## 16首完整对照','', '|匿名ID|来源|标题|v7|v6 /5|退稿理由|veto|','|---|---|---|---:|---:|---|---|']
    for s in rows: lines.append('|'+ '|'.join([s['anonymous_id'],s['source_group'],s['title'],str(s['score_100']),str(s['old_v6']['score']) if s['old_v6'] else '缺失',s['rejection_reason'],', '.join(s['taste_veto_flags']) or '无'])+'|')
    lines+=['','## 边界、复现与限制','', '语料和旧评分原样抽取，源文件 SHA-256 见 source_manifest.json。old_v6.score 明确采用 literary_quality_raw；style/fitness 等另存原始 components，不能混用。语料无 v6 则保持 null。','', '单次 Codex 离线主观评审，来源和旧分在16首评分前隐藏；非独立人类评分，标题可能被认出，不能保证认知盲态。结构检查时暴露《空夹值班》，它不在16首主分析内；补评显式标明非严格盲态，不合并AUC。只评一次，不按AUC调分。4首真诗/4首C都很小，探索性结果不证明普遍改进；六维仍可能相关，未验证正交性。','', '12对为目的性高信息量设计，非随机总体效应估计；前4对AI按旧v6≥4/5选取。category统一为诗歌对读以免泄漏配对类型。v6缺真诗分数，前4题一致率不可计算，明确排除；共同可比子集另报。四类精确一致与折叠平局方向一致分别统计；门槛差值>5/100，否则两首均≥75为高平局，其余低平局。','', '重现：依次运行 build_pool.py、offline_ratings.py、build_pairs.py --prepare、supplement_ratings.py、build_pairs.py、eval_discrimination.py、build_html.py、validate.py。脚本只使用标准库，不含模型服务或网络调用。评分复现指重放已保存判断，不是重生成主观判断。']
    (HERE/'discrimination_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(__import__('json').dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
