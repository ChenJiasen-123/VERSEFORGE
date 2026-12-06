const $=id=>document.getElementById(id);let csrf='',job=null,busy=false,configured=false;
let pollGeneration=0;let autoPreviewJobId='',autoPreviewKey='',previewEpoch=0,activePerformance=null,activePreviewProgram=null,activePreviewSpec={},candidateFilterJob='',candidateFilter=8,candidateFilterTouched=false,robotConnected=false,robotStopRequested=false;
$('single-poem').checked=new URLSearchParams(location.search).get('single')==='1';
function engineSettings(reset=true){const modern=$('style-mode').value==='g08_original',single=$('single-poem').checked;if(reset)$('polish-enabled').checked=!modern;$('engine-note').textContent=modern?(single?'使用 Gen08 只生成一首，直接查看稿件并制作排演。':'Gen01、Gen02、Gen04–Gen08 每代各 3 首，共 21 首候选；Gen03 缺失。默认不打磨。'):'默认近体诗；自动修订至平仄、表意清晰和自然不过度雕琢通过验收，初次提供 3 首。通过后可选提升方向；每代均可直接选择继续后续工作。';$('polish-enabled').disabled=busy||!modern;if(!modern)$('polish-enabled').checked=true;$('single-poem').disabled=busy||!modern;$('generate').textContent=modern?(single?'生成一首':'生成 21 首候选'):'创作 3 首评审通过作品';}
$('single-poem').onchange=()=>engineSettings(false);$('style-mode').onchange=()=>engineSettings();$('polish-enabled').onchange=()=>engineSettings(false);engineSettings();
function phaseLabel(state){return {queued:'等待创作',planning:'审题与构思',expanding:'Gen08 扩写',writing:'生成候选',checking:'要求核对',panel_reviewing:'双席评审',panel_revising:'古诗打磨',panel_comparing:'改稿对照',panel_retrying:'评审自动重试中',panel_reviewed:'评审已记录',panel_accepted:'作品获双席接受',incomplete:'尚未达到三首通过',completed:'创作已保存',failed:'创作未完成'}[state]||state;}
function renderTimeline(x){$('creation-progress').hidden=false;const root=$('creation-timeline');root.replaceChildren();for(const event of x.timeline||[]){const li=document.createElement('li');const time=document.createElement('time');time.textContent=new Date(event.created*1000).toLocaleTimeString('zh-CN');const label=document.createElement('span');label.textContent=phaseLabel(event.state);li.append(time,label);root.append(li);}}
function renderCandidates(x){const r=x.result;const root=$('poems');root.replaceChildren();$('results').hidden=false;const success=r.candidates.filter(c=>c.poem).length;$('checks').textContent='已生成 '+success+' / 21 首。Gen08 使用本地最终复验原版；选择稿件后可查看对应排演。';const filters=element('div',undefined,'candidate-filters');filters.setAttribute('aria-label','按训练代筛选候选');const grid=element('div',undefined,'candidate-grid');if(candidateFilterJob!==x.id){candidateFilterJob=x.id;candidateFilter=8;candidateFilterTouched=false;}const selectedGen=candidateFilterTouched?candidateFilter:x.status==='completed'?8:0;for(const gen of [0,1,2,4,5,6,7,8]){const b=element('button',gen?'Gen'+String(gen).padStart(2,'0'):'全部 21 首');b.type='button';b.setAttribute('aria-pressed',gen===selectedGen);b.onclick=()=>{candidateFilter=gen;candidateFilterTouched=true;for(const btn of filters.children)btn.setAttribute('aria-pressed',btn===b);for(const card of grid.children)card.hidden=!!gen&&Number(card.dataset.generation)!==gen;};filters.append(b);}for(const c of r.candidates){const card=element('article',undefined,'card candidate-card');card.dataset.generation=c.generation;card.hidden=c.generation!==selectedGen;const selected=c.id===r.selected_candidate_id;card.append(element('h3',c.id+(selected?' · 当前稿件':'')));if(c.poem){card.append(element('h4',c.poem.title),element('pre',c.poem.lines.join('\n')));const actions=element('div',undefined,'toolbar');const adopt=element('button',selected?'已选此稿':'采用此稿');adopt.disabled=x.status!=='completed'||selected;adopt.onclick=async()=>{try{render(await api('/api/jobs/'+x.id+'/select',{candidate_id:c.id}));}catch(e){err(e.message);}};const preview=element('button','查看排演');preview.disabled=x.status!=='completed';preview.onclick=()=>requestPreview({candidate_id:c.id});actions.append(adopt,preview);card.append(actions);for(const issue of c.checks?.issues||[])card.append(element('p',issue,'small'));}else card.append(element('p',c.error||'这份候选未完成'));grid.append(card);}root.append(filters,grid);if(r.expansion){const details=element('details');details.append(element('summary','本题共享的 Gen08 扩写'),element('p',r.expansion.formatted));root.append(details);}}
let audioSelector=false,audioSelectionEpoch=0,audioSelection=null;
function audioPoemKey(spec){
  return spec.candidate_id!==undefined?'candidate:'+String(spec.candidate_id):
    spec.version_index!==undefined?'version:'+String(spec.version_index):'selected:'+JSON.stringify(job?.result?.human_review?.poem??job?.result?.selected_candidate_id??'');
}
function resetAudioSelector(){
  audioSelectionEpoch++;
  audioSelection=null;
  $('audio-selector').hidden=true;
  $('audio-options').replaceChildren();
  $('audio-revision').hidden=true; $('audio-parent-compare').hidden=true;
  $('audio-parent-player').pause(); $('audio-parent-player').removeAttribute('src');
}
function requestPreview(spec,{batch=null,error='',scroll=true}={}){
  if(!job||job.status!=='completed')return;
  if(!audioSelector){startPreview(spec);return;}
  const key=audioPoemKey(spec);
  if(audioSelection&&audioSelection.jobId===job.id&&audioSelection.key===key){
    if(batch && !audioSelection.batchId && updateAudioBatch(audioSelection,batch))pollAudioBatch(audioSelection);
    if(scroll)$('audio-selector').scrollIntoView({block:'nearest'});
    return;
  }
  resetStage();
  const current={jobId:job.id,key,poemSpec:{...spec},epoch:audioSelectionEpoch,batchId:null,submitting:false,chosen:null};
  audioSelection=current;
  $('audio-selector').hidden=false;
  $('audio-target').textContent=spec.candidate_id!==undefined?'稿件：'+spec.candidate_id:
    spec.version_index!==undefined?'版本：'+(job?.result?.versions?.[spec.version_index]?.work_id?versionLabel(job.result.versions[spec.version_index],spec.version_index):spec.version_index===0?'原稿':'第 '+spec.version_index+' 轮修改稿'):'稿件：当前采用版';
  $('audio-status').textContent='点击下方按钮后才会开始生成试听音频。';
  $('audio-generate').hidden=false;
  $('audio-generate').disabled=false;
  $('audio-poll-retry').hidden=true;
  restoreRevisionParent(current);
  if(batch && updateAudioBatch(current,batch))pollAudioBatch(current);
  if(error)$('audio-status').textContent='判断已保存。'+error;
  if(scroll)$('audio-selector').scrollIntoView({block:'nearest'});
}
async function restoreSavedAudition(x){
  const imported=!!x.result?.imported_audio_batch_id;
  if(!audioSelector||(!imported&&(!x.result?.human_review?.poem||!['original','candidate','merge'].includes(x.result.human_review.decision))))return;
  try{
    const {batch}=await api('/api/jobs/'+encodeURIComponent(x.id)+'/saved-audio');
    if(job?.id===x.id&&!audioSelection&&batch){
      if(imported&&batch.settings&&audioSettingsSchema){
        for(const [id,key] of [['audio-voice','voice'],['audio-emotion','emotion'],['audio-speed','speed'],['audio-count','candidate_count'],['audio-alpha','emo_alpha'],['audio-gain','gain']])$(id).value=batch.settings[key];
        $('audio-factor').value=batch.settings.duration_factor??'';audioSettingsChanged();
      }
      requestPreview({},{batch,scroll:false});
    }
  }catch{}
}
function selectorCurrent(current){
  return audioSelection===current&&current.epoch===audioSelectionEpoch&&job?.id===current.jobId;
}
function clearChosenAudio(selector){
  if(!selector)return;
  selector.chosen=null;
  if(!selector.cards)return;
  for(const [,row] of selector.cards){
    row.use.disabled=false;
    row.use.textContent='使用此音频';
  }
}
function candidateMediaUrl(raw){
  if(typeof raw!=='string'||!raw)return null;
  try{
    const url=new URL(raw,location.href);
    return url.origin===location.origin&&['http:','https:'].includes(url.protocol)?url.href:null;
  }catch{return null;}
}
function renderAudioCandidates(current,candidates){
  const root=$('audio-options');
  const cards=current.cards??=new Map();
  const timelineLabels={ctc:'CTC 字级对齐',character:'逐字时间轴',char:'逐字时间轴',word:'词级时间轴',segment:'分段时间轴',char_estimate:'逐字估算时间轴',line:'逐句时间轴',estimated:'估算时间轴',approximate:'估算时间轴',precise:'逐字时间轴',none:'未提供细粒度时间轴'};
  for(const candidate of candidates){
    if(candidate.id==null)continue;
    const id=String(candidate.id);
    const url=candidateMediaUrl(candidate.audio_url);
    let row=cards.get(id);
    if(!row){
      if(!url)continue;
      const card=element('article',undefined,'audio-option');
      const meta=element('p','','small');
      const player=element('audio');
      player.controls=true;
      player.preload='metadata';
      player.src=url;
      player.setAttribute('aria-label','试听 '+id);
      player.onplay=()=>{for(const other of $('audio-selector').querySelectorAll('audio'))if(other!==player)other.pause();};
      const use=element('button','使用此音频');
      use.type='button';
      const link=element('a','查看对应时间轴');
      link.target='_blank';link.rel='noopener';link.hidden=true;
      row={meta,player,use,link,endpointId:candidate.id,source:url,pendingSource:null};
      player.onpause=player.onended=()=>{
        if(row.pendingSource&&row.pendingSource!==row.source){
          row.source=row.pendingSource;
          player.src=row.source;
          row.pendingSource=null;
        }
      };
      use.onclick=()=>{
        if(!selectorCurrent(current)||!current.batchId||current.chosen===id)return;
        current.chosen=id;
        for(const audio of root.querySelectorAll('audio'))audio.pause();
        for(const [otherId,other] of cards){
          const chosen=otherId===id;
          other.use.disabled=chosen;
          other.use.textContent=chosen?'已选择此音频':'使用此音频';
        }
        $('stage-frame').src='about:blank';
        $('stage-frame').removeAttribute('src');
        $('stage-frame').hidden=true;
        $('stage-link').hidden=true;
        $('stage-status').textContent='已选择音频 '+id+'，正在生成节目并载入时间轴…';
        startPreview({...current.poemSpec,audio_batch_id:current.batchId,audio_candidate_id:row.endpointId});
      };
      const adjust=element('button','调整此版'); adjust.type='button';
      adjust.onclick=()=>selectRevisionBase(current,candidate);
      card.append(element('h3',id),meta,player,use,adjust,link);
      cards.set(id,row);
      root.append(card);
    }else if(url&&url!==row.source){
      row.pendingSource=url;
      if(row.player.paused||row.player.ended)row.player.onpause();
    }else if(url===row.source){
      row.pendingSource=null;
    }
    row.endpointId=candidate.id;
    if(!current.revisionBase)selectRevisionBase(current,candidate);
    const duration=candidate.duration_s!=null&&Number.isFinite(Number(candidate.duration_s))?Number(candidate.duration_s).toFixed(1)+' 秒':'';
    const level=(timelineLabels[candidate.timeline_level]||'时间轴精度未标注')+(candidate.timeline_level==='ctc'?' · 估计字 '+(candidate.estimated_chars||0):'');
    const chosenSettings=candidate.settings;const settingsText=chosenSettings?[(audioSettingsSchema?.voices.find(v=>v.id===chosenSettings.voice)?.label||chosenSettings.voice),chosenSettings.emotion,chosenSettings.speed+'速', '音量 '+Math.round(chosenSettings.gain*100)+'%'].join(' · '):'';const text=[settingsText,duration,level].filter(Boolean).join(' · ');
    if(row.meta.textContent!==text)row.meta.textContent=text;
    const timeline=candidateMediaUrl(candidate.timeline_url);
    if(timeline){if(row.link.href!==timeline)row.link.href=timeline;row.link.hidden=false;}
    const chosen=id===current.chosen;
    row.use.disabled=chosen;
    row.use.textContent=chosen?'已选择此音频':'使用此音频';
  }
  return cards.size;
}
function updateAudioBatch(current,batch){
  if(!selectorCurrent(current))return false;
  if(batch.id!=null)current.batchId=batch.id;
  $('audio-poll-retry').hidden=true;
  current.batch=batch;
  $('audio-adjust-submit').disabled=batch.status==='running';
  if(batch.adjustment)$('audio-adjust-status').textContent=batch.adjustment.summary+(batch.adjustment.unsupported.length?'；未落实：'+batch.adjustment.unsupported.join('；'):'');
  const count=renderAudioCandidates(current,Array.isArray(batch.candidates)?batch.candidates:[]);
  if(batch.status==='completed'){
    $('audio-status').textContent=count?'试听并选择一个版本，再制作三维排演。':'本批次没有可试听的音频。';
    $('audio-generate').hidden=count>0;
    $('audio-generate').disabled=count>0;
    return false;
  }
  if(batch.status==='failed'){
    const error=typeof batch.error==='string'&&batch.error?batch.error:'试听音频生成失败。';
    $('audio-status').textContent=error+(count?' 已完成的 '+count+' 个版本仍可试听和使用。':' 可手动重新生成。');
    $('audio-generate').hidden=false;
    $('audio-generate').disabled=false;
    return false;
  }
  $('audio-status').textContent=count?'已有 '+count+' 个版本可试听和使用；其余音频仍在生成。':'正在生成试听音频，请稍候…';
  return true;
}

async function pollAudioBatch(current){
  if(!selectorCurrent(current)||!current.batchId)return;
  try{
    const batch=await api('/api/audio-batches/'+encodeURIComponent(current.batchId));
    if(updateAudioBatch(current,batch))setTimeout(()=>pollAudioBatch(current),1200);
  }catch(e){
    if(!selectorCurrent(current))return;
    $('audio-status').textContent='暂时无法查询试听进度：'+e.message;
    $('audio-poll-retry').hidden=false;
  }
}
let audioSettingsSchema=null;
function readAudioSettings(){
  return {title_pause_s:$('audio-title-pause').value===''?null:Number($('audio-title-pause').value),voice:$('audio-voice').value,emotion:$('audio-emotion').value,speed:$('audio-speed').value,
    candidate_count:Number($('audio-count').value),emo_alpha:Number($('audio-alpha').value),
    duration_factor:$('audio-factor').value===''?null:Number($('audio-factor').value),gain:Number($('audio-gain').value)};
}
function audioSettingsChanged(){
  const voice=audioSettingsSchema?.voices.find(v=>v.id===$('audio-voice').value);
  $('audio-model-note').textContent=voice?voice.model+(voice.note?'；'+voice.note:'')+'；设置会直接传给 GPU 服务器。':'';
  const gain=$('audio-gain');
  if(gain)gain.disabled=!!(voice&&voice.peak_target!=null);
  if(audioSelection&&!audioSelection.submitting){$('audio-generate').hidden=false;$('audio-generate').disabled=false;$('audio-generate').textContent='按当前设置生成试听';}
}
function setupAudioSettings(schema){
  if(!schema)return;audioSettingsSchema=schema;
  for(const [id,items] of [['audio-voice',schema.voices.map(v=>[v.id,v.label])],['audio-emotion',schema.emotions.map(x=>[x,x])],['audio-speed',Object.keys(schema.speeds).map(x=>[x,x])]]){
    $(id).replaceChildren(...items.map(([value,label])=>{const o=document.createElement('option');o.value=value;o.textContent=label;return o;}));
  }
  for(const [id,key] of [['audio-voice','voice'],['audio-emotion','emotion'],['audio-speed','speed'],['audio-count','candidate_count'],['audio-alpha','emo_alpha'],['audio-gain','gain']])$(id).value=schema.defaults[key];
  $('audio-voice').onchange=()=>{const v=schema.voices.find(v=>v.id===$('audio-voice').value);$('audio-emotion').value=v.emotion;$('audio-speed').value=v.speed;$('audio-factor').value='';audioSettingsChanged();};
  for(const id of ['audio-emotion','audio-speed','audio-count','audio-alpha','audio-factor','audio-gain'])$(id).onchange=audioSettingsChanged;
  audioSettingsChanged();
}
$('audio-generate').onclick=async()=>{
  const current=audioSelection;
  if(!current||!selectorCurrent(current)||current.submitting)return;
  current.submitting=true;
  current.batchId=null;
  current.chosen=null;
  current.cards=new Map();
  $('audio-options').replaceChildren();
  $('audio-generate').disabled=true;
  $('audio-poll-retry').hidden=true;
  $('audio-status').textContent='正在提交试听生成请求…';
  try{
    const batch=await api('/api/jobs/'+encodeURIComponent(current.jobId)+'/audio-batch',{...current.poemSpec,audio_settings:readAudioSettings()});
    if(!selectorCurrent(current))return;
    if(!batch.id)throw Error('请求未返回试听批次编号。');
    if(updateAudioBatch(current,batch))setTimeout(()=>pollAudioBatch(current),1200);
  }catch(e){
    if(!selectorCurrent(current))return;
    $('audio-status').textContent=e.message;
    $('audio-generate').disabled=false;
  }finally{current.submitting=false;}
};
function applyRevisionSettings(settings){
  if(!settings)return;
  $('audio-title-pause').value=settings.title_pause_s??'';
  for(const [id,key] of [['audio-voice','voice'],['audio-emotion','emotion'],['audio-speed','speed'],['audio-count','candidate_count'],['audio-alpha','emo_alpha'],['audio-gain','gain']])$(id).value=settings[key];
  $('audio-factor').value=settings.duration_factor??'';
}
function selectRevisionBase(current,candidate){
  if(!selectorCurrent(current))return;
  current.revisionBase={batchId:current.batchId,candidateId:candidate.id};
  let poem=job.result.poem;
  if(current.poemSpec.candidate_id!==undefined)poem=job.result.candidates.find(c=>c.id===current.poemSpec.candidate_id)?.poem;
  if(current.poemSpec.version_index!==undefined)poem=job.result.versions[current.poemSpec.version_index]?.poem;
  if(!Object.keys(current.poemSpec).length&&job.result.human_review?.poem)poem=job.result.human_review.poem;
  $('audio-marked-text').value=job.result.audio_revision?.marked_text||poem?.lines.join('\n')||'';
  $('audio-marked-text').dataset.initial=$('audio-marked-text').value;
  $('audio-adjustment-note').value='';
  $('audio-revision-base').textContent='基于 '+candidate.id+' 调整；旧版音频保留。';
  applyRevisionSettings(candidate.settings||current.batch?.settings);
  $('audio-revision').hidden=false;
}
async function restoreRevisionParent(current){
  const parent=job.result?.audio_revision;
  if(!parent)return;
  try{
    const batch=await api('/api/audio-batches/'+encodeURIComponent(parent.parent_batch_id));
    if(!selectorCurrent(current))return;
    const take=batch.candidates.find(c=>c.id===parent.parent_candidate_id);
    const url=candidateMediaUrl(take?.audio_url);
    if(url){
      $('audio-parent-player').src=url;$('audio-parent-compare').hidden=false;
      const button=$('audio-parent-use');button.disabled=false;
      $('audio-parent-status').textContent='选用时同时恢复对应诗稿、声音与时间轴；新版仍保留在历史记录。';
      button.onclick=async()=>{
        if(!selectorCurrent(current))return;
        button.disabled=true;
        try{
          const original=await api('/api/jobs/'+encodeURIComponent(parent.parent_job_id));
          if(!selectorCurrent(current))return;
          const r=original.result||{}, target=parent.original_poem;
          const same=p=>p&&target&&p.title===target.title&&JSON.stringify(p.lines)===JSON.stringify(target.lines);
          let spec={};
          if(r.mode==='generation_showcase'){
            const c=r.candidates.find(c=>same(c.poem));
            if(!c)throw Error('找不到调整前音频对应的稿件，未替换当前排演。');
            spec={candidate_id:c.id};
          }else if(!same(r.human_review?.poem||r.poem)){
            const index=(r.versions||[]).findIndex(v=>same(v.poem));
            if(index<0)throw Error('调整前诗稿已变化，未替换当前排演。');
            spec={version_index:index};
          }
          $('audio-parent-player').pause();resetStage();render(original);
          applyRevisionSettings(take.settings||batch.settings);
          requestPreview(spec,{batch,scroll:false});
          const selected=audioSelection;
          if(selected?.jobId!==original.id||selected.batchId!==batch.id)throw Error('旧音频选择状态已变化，请重试。');
          const card=selected.cards?.get(String(take.id));
          if(!card)throw Error('调整前音频不可用。');
          card.use.click();
          const page=new URL(location.href);page.searchParams.set('job',original.id);window.history.replaceState(null,'',page);
        }catch(e){$('audio-parent-status').textContent=e.message;}
        finally{button.disabled=false;}
      };
    }
  }catch{}
}
$('audio-parent-player').onplay=()=>{for(const a of $('audio-options').querySelectorAll('audio'))a.pause();};
$('audio-adjust-submit').onclick=async()=>{
  const current=audioSelection,base=current?.revisionBase;
  if(!base||!selectorCurrent(current)||current.submitting)return;
  current.submitting=true;$('audio-adjust-submit').disabled=true;
  $('audio-adjust-status').textContent='正在保存调整，新版将重新合成并对齐…';
  try{
    const result=await api('/api/jobs/'+encodeURIComponent(current.jobId)+'/audio-adjust',{
      ...current.poemSpec,parent_batch_id:base.batchId,parent_candidate_id:base.candidateId,
      revision_id:crypto.randomUUID().replaceAll('-',''),adjustment_notes:$('audio-adjustment-note').value,
      marked_text:$('audio-marked-text').value,script_edited:$('audio-marked-text').value!==$('audio-marked-text').dataset.initial,
      audio_settings:readAudioSettings()});
    if(!selectorCurrent(current))return;
    resetStage();render(result.job);requestPreview({},{batch:result.batch});
    const url=new URL(location.href);url.searchParams.set('job',result.job.id);window.history.replaceState(null,'',url);
    await history();
  }catch(e){if(selectorCurrent(current))$('audio-adjust-status').textContent=e.message;}
  finally{current.submitting=false;if(selectorCurrent(current))$('audio-adjust-submit').disabled=false;}
};
$('audio-poll-retry').onclick=()=>{
  const current=audioSelection;
  if(!current||!current.batchId)return;
  $('audio-poll-retry').hidden=true;
  pollAudioBatch(current);
};

function resetStage(){resetAudioSelector();previewEpoch++;activePerformance=null;activePreviewProgram=null;autoPreviewKey='';$('stage-frame').removeAttribute('src');$('stage-frame').hidden=true;$('stage-link').hidden=true;$('stage-progress').hidden=true;$('retry-preview').hidden=true;$('play-robot').disabled=true;$('stage-logs').replaceChildren();$('stage-status').textContent='完成创作后可查看当前稿件的声音、面部表情与三维动作。';}

let previewReconnectBusy=false,previewReconnectAt=0;
window.addEventListener('message',async event=>{
  const frame=$('stage-frame');
  if(event.source!==frame.contentWindow||event.data?.type!=='vf-preview-reconnect'||!activePerformance?.id)return;
  const old=new URL(frame.src,location.href);
  if(event.origin!==old.origin||previewReconnectBusy||Date.now()-previewReconnectAt<10000)return;
  const epoch=previewEpoch,identity=activePerformance.id;
  const selected=activePreviewProgram?.program_id;
  previewReconnectBusy=true;previewReconnectAt=Date.now();
  try{
    const record=await api('/api/performances/'+encodeURIComponent(identity));
    if(epoch!==previewEpoch||activePerformance?.id!==identity)return;
    if(!record.preview_url)throw Error('排演预览服务尚未就绪。');
    const next=new URL(record.preview_url);
    if(next.protocol!=='http:'||!['127.0.0.1','localhost'].includes(next.hostname))throw Error('展示台地址无效。');
    if(selected)next.searchParams.set('id',selected);
    next.searchParams.set('reconnect',String(Date.now()));
    activePreviewProgram=null;$('play-robot').disabled=true;
    frame.src=next.href;$('stage-link').href=next.href;
    $('stage-status').textContent='已重新连接排演展示台，正在恢复所选节目；未重新生成音频或动作。';
  }catch(e){$('stage-status').textContent='展示台重连失败：'+e.message;$('retry-preview').hidden=false;}
  finally{previewReconnectBusy=false;}
});
function maybeAutoPreview(x){if(audioSelector)return;if(x.id!==autoPreviewJobId||x.status!=='completed'||!x.result?.poem)return;const key=x.id+JSON.stringify(x.result.poem);if(key===autoPreviewKey)return;autoPreviewKey=key;startPreview({});}
async function startPreview(spec){if(!job||job.status!=='completed')return;const epoch=++previewEpoch;activePreviewSpec=spec;activePerformance=null;activePreviewProgram=null;$('play-robot').disabled=true;$('retry-preview').hidden=true;$('stage-status').textContent=spec.audio_candidate_id?'正在载入已选音频 '+spec.audio_candidate_id+' 的朗读、面部表情与三维动作…':'正在为这份稿件准备朗读、面部表情与三维动作…';$('stage-progress').value=0;$('stage-progress').hidden=false;$('stage-frame').src='about:blank';$('stage-frame').removeAttribute('src');$('stage-frame').hidden=true;$('stage-link').hidden=true;try{const w=await api('/api/jobs/'+job.id+'/preview',spec);if(epoch!==previewEpoch)return;pollPerformance(w.id,epoch);}catch(e){if(epoch===previewEpoch){clearChosenAudio(audioSelection);$('stage-status').textContent=e.message;$('retry-preview').hidden=false;}}}
async function pollPerformance(id,epoch){try{const w=await api('/api/performances/'+id);if(epoch!==previewEpoch)return;$('stage-heading').textContent='时间轴与三维排演'+(w.candidate_id&&w.candidate_id!=='selected'?' · '+w.candidate_id:'');$('stage-progress').value=w.percent||0;$('stage-status').textContent=w.status==='completed'?'排演已就绪；下方展示台可播放、拖动时间轴并查看面部与动作。':w.status==='failed'?(w.error_report?.summary||'排演制作未完成，请重试。'):'正在制作排演 · '+(w.logs?.at(-1)||w.stage);$('stage-logs').replaceChildren(...(w.logs||[]).map(line=>element('li',line)));if(w.preview_url){const url=new URL(w.preview_url);if(url.protocol!=='http:'||!['127.0.0.1','localhost'].includes(url.hostname))throw Error('展示台地址无效');if($('stage-frame').getAttribute('src')!==url.href)$('stage-frame').src=url.href;$('stage-frame').hidden=false;$('stage-link').href=url.href;$('stage-link').hidden=false;}if(w.status==='completed'){activePerformance=w;$('play-robot').disabled=!activePreviewProgram;$('stage-progress').hidden=true;}else if(w.status==='failed'){clearChosenAudio(audioSelection);$('retry-preview').hidden=false;$('stage-progress').hidden=true;}else setTimeout(()=>pollPerformance(id,epoch),1000);}catch(e){if(epoch===previewEpoch){clearChosenAudio(audioSelection);$('stage-status').textContent=e.message;$('retry-preview').hidden=false;}}}
$('retry-preview').onclick=()=>startPreview(activePreviewSpec);
window.addEventListener('message',event=>{const frame=$('stage-frame');if(!frame||event.source!==frame.contentWindow||event.data?.type!=='vf-preview-program')return;const pid=event.data.program_id;if(typeof pid==='string'&&/^[0-9a-f]{64}$/.test(pid)&&/^[0-9a-f]{64}$/.test(event.data.audio_pcm_sha256||'')){activePreviewProgram={program_id:pid,audio_pcm_sha256:event.data.audio_pcm_sha256,title:String(event.data.title||''),duration_s:Number(event.data.duration_s)||0};$('play-robot').disabled=false;if(!$('robot-status').textContent||$('robot-status').textContent.startsWith('将推送时间轴当前节目')||$('robot-status').textContent.startsWith('播放任务结束')){const durText=activePreviewProgram.duration_s?activePreviewProgram.duration_s.toFixed(1)+'s · ':'';$('robot-status').textContent='将推送时间轴当前节目：'+(activePreviewProgram.title||'当前排演')+' · '+durText+pid.slice(0,8);}}else if(pid===null){activePreviewProgram=null;$('play-robot').disabled=true;}});
function robotCredentials(){return {host:$('robot-host').value.trim(),port:Number($('robot-port').value),user:$('robot-user').value.trim(),password:$('robot-password').value};}
$('check-robot').onclick=async()=>{const b=$('check-robot');b.disabled=true;$('robot-status').textContent='正在检查 SSH 连接…';try{const r=await api('/api/robot/check',robotCredentials());showRobotConnection(r);$('robot-status').textContent='已连接 '+r.user+'@'+r.host+':'+r.port;}catch(e){$('robot-status').textContent=e.message;}finally{$('robot-password').value='';b.disabled=false;}};
$('play-robot').onclick=async()=>{if(!activePreviewProgram)return;const target={...activePreviewProgram};const b=$('play-robot');b.disabled=true;$('robot-status').textContent='正在部署并请求机器人播放…';for(const a of document.querySelectorAll('#audio-options audio'))a.pause();try{const frame=$('stage-frame');frame.contentWindow.postMessage({type:'vf-preview-pause'},new URL(frame.src).origin);const r=await api('/api/robot/play',{...robotCredentials(),performance_id:activePerformance?.id||'',program_id:target.program_id,audio_pcm_sha256:target.audio_pcm_sha256});robotStopRequested=false;$('stop-status').textContent='';showRobotConnection(r.robot_connection);pollRobot(r.id);}catch(e){$('robot-status').textContent=e.message;b.disabled=!activePreviewProgram;}finally{$('robot-password').value='';}};
async function pollRobot(id){try{const w=await api('/api/performances/'+id);$('robot-status').textContent=w.status==='completed'?'播放任务结束；'+(w.signal_verification?.dispatched_verified?'已收到信号回执。':'请核对机器人实际表现。'):w.status==='stopped'?'本次播放任务已取消；停止请求已发送。':w.status==='failed'?(w.error_report?.summary||'机器人播放未完成'):(w.logs?.at(-1)||'等待机器人回执…');if(['completed','failed','stopped'].includes(w.status)){if(robotStopRequested)$('stop-status').textContent='播放任务已结束，请核对机器人停止状态。';$('play-robot').disabled=!activePreviewProgram;return;}setTimeout(()=>pollRobot(id),1000);}catch(e){$('robot-status').textContent=e.message;$('play-robot').disabled=!activePreviewProgram;}}
async function api(path,data,retry=true){
 const r=await fetch(path,{method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:data?JSON.stringify(data):undefined,cache:'no-store'});
 const x=await r.json();
 if(data&&retry&&r.status===403&&x.code==='session_expired'){
  const s=await api('/api/session');csrf=s.csrf;configured=s.configured;audioSelector=s.audio_selector===true;
  showRobotConnection(s.robot_connection);
  return api(path,data,false);
 }
 if(!r.ok)throw Error(x.error||'请求失败');return x;
}
function err(e=''){$('error').hidden=!e;$('error').textContent=e;}
function lock(v,text=''){busy=v;for(const id of ['style-mode','single-poem','expansion-enabled','polish-enabled'])$(id).disabled=v||($('style-mode').value==='g08_classical'&&['single-poem','polish-enabled'].includes(id));$('status').textContent=text;for(const id of ['generate','new'])$(id).disabled=v||!configured;}
function text(p){return p.title+'\n\n'+p.lines.join('\n');}
function render(x){const changed=job?.id!==x.id,justFinished=job?.status!=='completed'&&x.status==='completed';job=x;renderTimeline(x);if((changed||justFinished)&&x.status==='completed')openJobChat(x.id);const r=x.result||{};if(r.mode==='generation_showcase'){renderCandidates(x);maybeAutoPreview(x);return;}if(r.mode==='workshop'){renderWorkshop(x);if(changed)restoreSavedAudition(x);maybeAutoPreview(x);return;}const root=$('poems');root.replaceChildren();$('results').hidden=false;
const poems=r.sides?Object.entries(r.sides).map(([k,v])=>[k==='original'?'原模型 · 历史作品':'Qwen · 历史作品',v.draft]):[[r.source==='user_selection'?'已选择此代 · '+(r.panel_accepted?'优先指标通过':'尚未通过优先验收'):r.source==='user_import'?'你的诗稿 · 现有录音':'原模型 · '+(r.style_engine?.mode==='g08_classical'?'Gen08 古代诗歌':r.style_engine?.mode==='g08_original'?'Gen08 现代诗歌':'历史流程'),r.poem]];
for(const [label,p] of poems){if(!p)continue;const card=document.createElement('article');card.className='card';const h=document.createElement('h3');h.textContent=label+(r.delivery_status==='pending_rhythm'?' · 待核稿':'');const title=document.createElement('h4');title.textContent=p.title;const body=document.createElement('pre');body.textContent=p.lines.join('\n');card.append(h,title,body);const preview=document.createElement('button');preview.textContent='查看时间轴与三维排演';preview.onclick=()=>requestPreview({});card.append(preview);root.append(card);}
if(r.source==='user_selection'){const back=element('a','返回全部代次、评审意见及提升选项');back.href='/?job='+r.source_job_id;root.append(back);if(r.selected_version_review)root.append(panelDetails({panel:r.selected_version_review}));}if(!poems.some(x=>x[1]))err(r.message||x.error||'没有得到作品');else err();
const c=r.checks||{};const m=c.final_meter?.report;let msg='';if(m)msg={pass:'基本谱检查通过；不等于完整格律认证。',failed:'基本谱发现冲突，作品待修改。',unknown:'平仄或韵部仍有待核项。'}[m.status]||'';else if(r.task?.genre&&r.task.genre!=='modern')msg='本次未完成自动格律核验。';if(c.requirements_confirmed===false)msg+=' 部分题目要求待核对。';if(c.reference_overlap?.matches?.length)msg+=' 与参考原作存在文字重合，不能直接作为原创采用，需重新创作。';$('checks').replaceChildren();if(r.rhythm_verification)$('checks').append(rhythmView(r.rhythm_verification));else $('checks').textContent=msg;$('status').textContent='已保存';if(changed&&r.imported_audio_batch_id)restoreSavedAudition(x);maybeAutoPreview(x);}
async function history(){const rows=await api('/api/jobs');$('history').replaceChildren();for(const r of rows){const b=document.createElement('button');b.textContent=(r.title||r.prompt.slice(0,40))+' · '+new Date(r.created*1000).toLocaleString('zh-CN');b.onclick=async()=>{if(busy||chatBusy)return;try{const x=await api('/api/jobs/'+r.id);$('prompt').value=x.prompt;$('preference').value=x.request?.preference||'';$('style-mode').value=x.request?.style_mode==='g08_original'?'g08_original':'g08_classical';$('expansion-enabled').checked=x.request?.expansion_enabled??true;$('polish-enabled').checked=x.request?.polish??($('style-mode').value==='g08_classical');engineSettings(false);resetStage();renderTimeline(x);if(x.status==='completed')render(x);else if(x.status==='failed')err(x.error);else poll(x.id);}catch(e){err(e.message);}};$('history').append(b);}}
async function poll(id,epoch=++pollGeneration){if(epoch!==pollGeneration)return;lock(true,'正在创作');try{const x=await api('/api/jobs/'+id);if(epoch!==pollGeneration)return;renderTimeline(x);if(['generation_showcase','workshop'].includes(x.result?.mode)&&!['completed','failed'].includes(x.status))render(x);if(x.status==='completed'||x.status==='failed'){lock(false);if(x.status==='completed')render(x);else err(x.error);await history();return;}const n=x.result?.candidates?.length;lock(true,x.result?.mode==='workshop'?'优先指标已通过 '+(x.result.accepted_count||0)+' / '+(x.result.target_accepted_count||3)+' 首 · '+phaseLabel(x.status):n!==undefined?'已完成 '+n+' / 21 个候选':phaseLabel(x.status));setTimeout(()=>poll(id,epoch),1500);}catch(e){lock(false);err(e.message);}}
$('compose-form').onsubmit=async e=>{e.preventDefault();if(busy)return;err();resetStage();lock(true,'正在提交');try{const modern=$('style-mode').value==='g08_original';const x=await api('/api/jobs',{prompt:$('prompt').value,preference:$('preference').value,genre:modern?'modern':'auto',mode:modern?($('single-poem').checked?'single':'generation_showcase'):'workshop',style_mode:$('style-mode').value,expansion_enabled:$('expansion-enabled').checked,polish:$('polish-enabled').checked});autoPreviewJobId=x.id;autoPreviewKey='';$('results').hidden=true;renderTimeline({timeline:[{state:'queued',created:Date.now()/1000}]});poll(x.id);}catch(e){lock(false);err(e.message);}};
$('new').onclick=()=>{if(busy)return;job=null;resetChat();resetStage();$('creation-progress').hidden=true;$('results').hidden=true;$('prompt').value='';$('status').textContent='';err();$('prompt').focus();};
$('download').onclick=()=>{if(!job)return;const r=job.result;let body='# '+job.prompt+'\n\n';if(r.sides){for(const [k,v]of Object.entries(r.sides))body+='## '+k+'\n'+text(v.draft)+'\n\n';}else if(r.mode==='generation_showcase'){for(const c of r.candidates)body+='## '+c.id+'\n'+(c.poem?text(c.poem):c.error||'未完成')+'\n\n';}else if(r.mode==='workshop'){body+=workshopMarkdown(job);}else if(r.poem)body+=text(r.poem);const u=URL.createObjectURL(new Blob([body],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=u;a.download='诗歌候选与创作记录.md';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);};
(async()=>{try{const s=await api('/api/session');csrf=s.csrf;configured=s.configured;audioSelector=s.audio_selector===true;setupAudioSettings(s.audio_settings);showRobotConnection(s.robot_connection);$('connection').textContent=configured?'原模型已连接':'模型未配置';lock(false);await history();await chatHistory();
const savedJob=new URLSearchParams(location.search).get('job');
if(savedJob&&/^[0-9a-f]{32}$/.test(savedJob)){autoPreviewJobId=savedJob;resetStage();const saved=await api('/api/jobs/'+savedJob);if(['completed','failed'].includes(saved.status))render(saved);else poll(savedJob);}
}catch(e){err(e.message);}})();

let conversation=null,chatBusy=false,chatEpoch=0;
function chatError(message=''){$('chat-error').hidden=!message;$('chat-error').textContent=message;}
function chatLock(value){chatBusy=value;for(const id of ['generate','new'])$(id).disabled=value||busy||!configured;$('send-chat').disabled=value||!configured;$('new-chat').disabled=value;$('chat-status').textContent=value?'Agent正在回复…':'';}
function resetChat(){chatEpoch++;conversation=null;$('chat-messages').replaceChildren();$('chat-current').hidden=true;$('chat-context').textContent=job?'围绕当前作品讨论':'自由对话 · 可以先讨论构思';chatLock(false);chatError();}
async function openJobChat(id){resetChat();const epoch=chatEpoch;try{const rows=await api('/api/conversations');if(epoch!==chatEpoch)return;const found=rows.find(x=>x.job_id===id);if(found){const c=await api('/api/conversations/'+found.id);if(epoch===chatEpoch)showConversation(c);}else $('chat-context').textContent='已带上当前作品；发送后开始对话';}catch(e){chatError(e.message);}}
function showConversation(c){conversation=c;$('chat-context').textContent=(c.context.topic||'自由对话')+' · '+(c.context.poem?'携带当前采用作品':'尚无作品');const root=$('chat-messages');root.replaceChildren();for(const m of c.messages){const a=document.createElement('article');a.className='chat-message '+m.role;const label=document.createElement('h3');label.textContent=m.role==='user'?'你':'Agent';const body=document.createElement('div');body.className='reply';body.textContent=m.content;a.append(label,body);if(m.proposal){const box=document.createElement('div');box.className='chat-proposal';const pre=document.createElement('pre');pre.textContent=text(m.proposal);const adopt=document.createElement('button');const used=c.versions.some(v=>v.source===m.id);adopt.textContent=used?'已保存为作品版本':'采用为当前作品';adopt.disabled=c.status==='responding'||!m.rhythm_verification?.complete;if(!m.rhythm_verification?.complete)adopt.textContent='韵律未核验完成，暂不能采用';adopt.onclick=async()=>{try{showConversation(await api('/api/conversations/'+c.id+'/adopt',{message_id:m.id}));}catch(e){chatError(e.message);}};const note=document.createElement('p');note.textContent=m.rhythm_verification?.summary||'候选稿 · 未完成韵律核验';note.className='small';box.append(pre,note,adopt);a.append(box);}if(m.rhythm_verification)a.append(rhythmView(m.rhythm_verification));root.append(a);}
$('chat-current').hidden=!c.versions.length;const select=$('chat-version');select.replaceChildren();c.versions.forEach((v,i)=>{const o=document.createElement('option');o.value=i;o.textContent=(i===0&&v.source==='original'?'原作':'版本 '+i)+' · '+v.poem.title+(JSON.stringify(v.poem)===JSON.stringify(c.context.poem)?'（当前）':'');select.append(o);});const index=c.versions.findLastIndex(v=>JSON.stringify(v.poem)===JSON.stringify(c.context.poem));select.value=String(Math.max(0,index));select.onchange=()=>{$('chat-version-text').textContent=text(c.versions[Number(select.value)].poem);};if(c.versions.length)select.onchange();chatError(c.error||'');chatLock(c.status==='responding');if(c.status==='responding')chatPoll(c.id,chatEpoch);}
async function chatPoll(id,epoch){try{const c=await api('/api/conversations/'+id);if(epoch!==chatEpoch)return;if(c.status==='responding'){setTimeout(()=>chatPoll(id,epoch),1300);return;}showConversation(c);await chatHistory();}catch(e){if(epoch===chatEpoch){chatLock(false);chatError(e.message);}}}
$('chat-form').onsubmit=async e=>{e.preventDefault();if(chatBusy||!configured)return;const content=$('chat-input').value.trim();if(!content)return;chatError();chatLock(true);const epoch=chatEpoch;try{if(!conversation){conversation=await api('/api/conversations',{job_id:job?.id||null});}const c=await api('/api/conversations/'+conversation.id+'/messages',{content});if(epoch!==chatEpoch)return;$('chat-input').value='';showConversation(c);await chatHistory();}catch(e){chatLock(false);chatError(e.message);}};
$('new-chat').onclick=()=>{if(chatBusy)return;resetChat();$('chat-input').focus();};
async function chatHistory(){const rows=await api('/api/conversations');const root=$('chat-history');root.replaceChildren();for(const row of rows){const b=document.createElement('button');b.textContent=(row.title||'自由对话').slice(0,45)+' · '+new Date(row.created*1000).toLocaleString('zh-CN');b.onclick=async()=>{if(chatBusy)return;try{chatEpoch++;showConversation(await api('/api/conversations/'+row.id));}catch(e){chatError(e.message);}};root.append(b);}}

function rhythmView(report){const box=document.createElement('details');box.className='rhythm-report';const summary=document.createElement('summary');summary.textContent=report.summary;box.append(summary);if(report.hard_requirements?.length){const h=document.createElement('h4');h.textContent='硬性要求逐项';const ul=document.createElement('ul');for(const item of report.hard_requirements){const li=document.createElement('li');const st={pass:'通过',failed:'未过',unknown:'待核'}[item.status]||item.status;let t=item.label+'：'+st;if(item.failed?.length)t+='（'+item.failed.map(x=>x.line?'第'+x.line+'句第'+x.character+'字'+(x.text?'「'+x.text+'」':'')+(x.expected?'应'+x.expected+'实'+(x.actual??'待核'):''):'').filter(Boolean).join('；')+'）';if(item.unknown_count)t+='（'+item.unknown_count+'处读音待核）';if(item.id==='rhyme'&&item.groups)t+='［'+item.groups.map(g=>g??'待核').join('、')+'］';li.textContent=t;ul.append(li);}box.append(h,ul);}for(const [title,rows]of [['已检查',report.checked||[]],['尚未完成',report.not_checked||[]]]){if(!rows.length)continue;const h=document.createElement('h4');h.textContent=title;const ul=document.createElement('ul');for(const row of rows){const li=document.createElement('li');li.textContent=row;ul.append(li);}box.append(h,ul);}for(const x of (report.findings||[]).slice(0,30)){const p=document.createElement('p');p.textContent=typeof x==='string'?x:((x.line?'第'+x.line+'句':'')+(x.character?'第'+x.character+'字':'')+(x.text?'「'+x.text+'」':'')+' · '+({failed:'冲突',unknown:'待核'}[x.status]||x.status)+' · '+(x.kind||'规则检查'));box.append(p);}if(report.source_search){const h=document.createElement('h4');h.textContent='自动查谱';box.append(h);const search=report.source_search;const info=document.createElement('p');info.textContent={sources_found:'已查到原始资料，仍须完成谱式解析与正文核对',lookup_failed:'已尝试查找，资料站访问未成功',not_found:'本次检索未找到可靠谱源',form_unresolved:'尚未确定牌名，未盲目套谱'}[search.status]||search.status;box.append(info);for(const item of search.sources||[]){const p=document.createElement('p');const a=document.createElement('a');a.textContent=item.title;a.href=item.url;a.target='_blank';a.rel='noopener noreferrer';p.append(a);box.append(p);}}
const source=report.meter?.report?.rule_source;if(source){const p=document.createElement('p');p.textContent='谱式依据：'+source;box.append(p);}return box;}

function element(tag,content,cls){const e=document.createElement(tag);if(content!==undefined)e.textContent=content;if(cls)e.className=cls;return e;}
function panelDetails(version){const details=element('details');details.append(element('summary','展开评审意见与核验报告'));const review=version.panel?.review;for(const [key,label]of [['substance','情味与表达'],['craft','语言与手法']]){const r=review?.split_raw?.[key];if(!r)continue;details.append(element('h4',label+' · '+(r.decision==='keep'?'接受':'要求修订')),element('p',r.overall_notes));if(r.scene_review)details.append(element('p','场景适配：'+r.scene_review.scene+'；读者/听众：'+r.scene_review.audience+'；'+(r.scene_review.status==='fit'?'适配':'须修订')+'；「'+r.scene_review.quote+'」'+r.scene_review.rationale));for(const f of r.feedback_resolution||[])details.append(element('p','意见复核 '+f.id+'：'+(f.resolved?'已解决':'未解决')+'；「'+f.quote+'」'+f.rationale));for(const [k,a]of Object.entries(r.acceptance_review||{}))details.append(element('p',({meter:'平仄',clarity:'表意清晰',naturalness:'自然不晦涩、不雕琢',requirements:'原题要求'}[k]||k)+'：'+({pass:'通过',revise:'未过',pending:'待核'}[a.status]||a.status)+'；「'+a.quote+'」'+a.rationale));if(r.rhythm_review){details.append(element('p','本席韵律检查：'+r.rhythm_review.status+'；'+r.rhythm_review.basis.join('；')),element('p','改稿保护：'+r.rhythm_review.revision_constraints.join('；')));}for(const t of r.technique_review||[]){details.append(element('p','手法 · '+t.name+'「'+t.quote+'」：'+t.mechanism+'；作用：'+t.effect+'；典源：'+t.source_status+' '+t.source_basis));}for(const s of r.suggestions||[])details.append(element('p','「'+s.quote+'」：'+s.problem+'；建议：'+s.suggestion+'；保留：'+s.preserve));if(!r.suggestions?.length)details.append(element('p','本席未要求修改。'));}if(!review)details.append(element('p','该版本评审未完成，不能当作通过。'));if(version.checks){details.append(rhythmView(version.checks.rhythm));for(const issue of version.checks.shape_issues||[])details.append(element('p','格式问题：'+issue));for(const hit of version.checks.reference_overlap?.matches||[])details.append(element('p','原作重合待审：「'+hit.matched_text+'」—《'+hit.title+'》'));}return details;}
const workshopSelections=new Map(),improvementSelections=new Map();
function versionActions(x,v,i){
const box=element('section',undefined,'version-actions');
const adopt=element('button','选择此代，继续后续工作','primary');adopt.type='button';
adopt.onclick=async()=>{try{adopt.disabled=true;const selected=await api('/api/jobs/'+x.id+'/adopt-version',{version_index:i});pollGeneration++;lock(false);resetStage();render(selected);requestPreview({});await history();}catch(e){err(e.message);adopt.disabled=false;}};
box.append(adopt,element('p',v.panel_accepted?'优先指标已通过；可直接采用，或选择提升方向。':'此代尚未通过优先验收；选择它不会改变评审结论。','small'));
if(!v.panel_accepted){box.append(element('p','系统自动按必改意见迭代，优先指标通过后才开放人工提升选择。','small'));return box;}
const optional=[];for(const [seat,r]of Object.entries(v.panel?.review?.split_raw||{}))for(const [n,row]of (r.improvement_suggestions||[]).entries())optional.push({...row,id:seat+'-improve-'+n});
if(!optional.length){box.append(element('p','评审团没有提出可选提升建议。','small'));return box;}
box.append(element('h4','可选提升方向（不影响本代通过）'));
const key=x.id+':'+i;const ids=improvementSelections.get(key)||new Set();improvementSelections.set(key,ids);
const next=element('button','仅采纳所选建议，进入下一代并复审');next.type='button';next.disabled=!ids.size;
for(const row of optional){const label=element('label');const check=element('input');check.type='checkbox';check.checked=ids.has(row.id);check.onchange=()=>{if(check.checked)ids.add(row.id);else ids.delete(row.id);next.disabled=!ids.size;};label.append(check,document.createTextNode('「'+row.quote+'」'+row.problem+'；提升方向：'+row.suggestion));box.append(label);}
next.onclick=async()=>{try{next.disabled=true;const child=await api('/api/jobs/'+x.id+'/improve',{version_index:i,suggestion_ids:[...ids]});resetStage();poll(child.id);}catch(e){err(e.message);next.disabled=false;}};box.append(next);return box;}
function hardFailLabel(v){const hard=v?.checks?.rhythm?.hard_requirements||[];const failed=hard.filter(x=>x.status==='failed').map(x=>x.label.split('（')[0]);const unknown=hard.filter(x=>x.status==='unknown').map(x=>x.label.split('（')[0]);return (failed.length?' · 硬性未过：'+failed.join('、'):'')+(unknown.length?' · 待核：'+unknown.join('、'):'');}
function hardLine(v){const hard=v?.checks?.rhythm?.hard_requirements||[];if(!hard.length)return null;const p=element('p','硬性要求：'+hard.map(x=>x.label+' '+(x.status==='pass'?'通过':x.status==='failed'?'未过':'待核')).join('；')+'。','small');if(hard.some(x=>x.status==='failed'))p.style.color='#b42318';return p;}
function acceptanceLine(v){const seats=Object.values(v?.panel?.review?.split_raw||{});if(!seats.length)return null;const names={meter:'平仄',clarity:'表意清晰',naturalness:'自然',requirements:'扣题'};const p=element('p','专家验收：'+Object.entries(names).map(([k,n])=>{const s=seats.map(x=>x.acceptance_review?.[k]?.status).filter(Boolean);return n+' '+(!s.length?'未评':s.includes('revise')?'未过':s.includes('pending')?'待核':'通过');}).join(' · '),'small');if(seats.some(x=>Object.values(x.acceptance_review||{}).some(a=>a.status==='revise')))p.style.color='#b42318';return p;}
function versionLabel(v,i){return v.work_id?'作品 '+v.work_id+' · 第 '+(v.revision+1)+' 代 · '+(v.panel_accepted?'优先指标通过':v.panel?'待修订':'待评审')+hardFailLabel(v):(i===0?'原稿':'修改稿 '+i)+hardFailLabel(v);}
function renderWorkshop(x){
const r=x.result;const root=$('poems');root.replaceChildren();$('results').hidden=false;$('checks').replaceChildren();
const finished=x.status==='completed',automatic=!!r.target_accepted_count;
root.append(element('p',r.message||(automatic?'自动修订中：双席已接受 '+(r.accepted_count||0)+' / 3 首。':'历史单轮评审记录；全部诗稿保留。')));
if(r.parent_job_id){const parent=element('a','查看上一批全部代次与评审记录');parent.href='/?job='+r.parent_job_id;root.append(parent);}if(r.brief?.usage_scene){const scene=r.brief.usage_scene;root.append(element('p','本题场景：'+scene.scene+' · 读者/听众：'+scene.audience+' · '+scene.goal,'small'));}
if(r.retry_count&&r.status!=='completed')root.append(element('p','正在自动重试（'+r.retry_count+'次）：'+(r.last_retry_error||''),'small'));if(!r.versions?.length){root.append(element('p','正在审题、选择诗体与使用场景。'));return;}
let selected=r.human_review?.selected_index??workshopSelections.get(x.id)??r.recommended_index??0;
if(!r.versions[selected])selected=0;
let choice=r.human_review?.decision||'';
const accepted=element('div',undefined,'grid');
for(const i of r.accepted_indices||[]){const v=r.versions[i];const card=element('article',undefined,'card');card.append(element('h3','作品 '+v.work_id+' · 双席接受'),element('h4',v.poem.title),element('pre',v.poem.lines.join('\n')));const choose=element('button','选看此稿');choose.onclick=()=>{select.value=String(i);show();candidateBox.scrollIntoView({block:'nearest',behavior:'smooth'});};card.append(choose);accepted.append(card);}
root.append(accepted);
const select=element('select');select.setAttribute('aria-label','选择全部诗稿版本');
r.versions.forEach((v,i)=>{const o=element('option',versionLabel(v,i)+' · '+v.poem.title);o.value=i;select.append(o);});select.value=String(selected);
const candidateBox=element('article',undefined,'card');
function show(){selected=Number(select.value);workshopSelections.set(x.id,selected);const v=r.versions[selected];candidateBox.replaceChildren();candidateBox.append(element('h3',versionLabel(v,selected)),element('h4',v.poem.title),element('pre',v.poem.lines.join('\n')));const hard=hardLine(v);if(hard)candidateBox.append(hard);const acceptance=acceptanceLine(v);if(acceptance)candidateBox.append(acceptance);candidateBox.append(panelDetails(v),versionActions(x,v,selected));if(!v.panel_accepted)candidateBox.append(element('p','此稿尚未获双席接受，保留供你比较与选择。','small'));}
select.onchange=show;show();root.append(element('h3','选择任意历史版本'),select,candidateBox);
const preview=element('button','预览所选稿排演');preview.disabled=!finished;preview.onclick=()=>requestPreview({version_index:selected});root.append(preview);
const process=element('details');process.open=true;process.append(element('summary','全部迭代过程与诗句（'+r.versions.length+' 个版本）'));
for(let i=0;i<r.versions.length;i++){const v=r.versions[i];const step=element('article',undefined,'card');step.append(element('h4',versionLabel(v,i)),element('pre',text(v.poem)),panelDetails(v),versionActions(x,v,i));const row=r.rounds?.find(row=>row.version_index===i);if(row){step.append(element('p','修改说明：'+row.edit.change_notes));for(const a of row.edit.accepted_suggestions||[])step.append(element('p','落实 '+(typeof a==='string'?a:a.id+'：'+a.action)));}process.append(step);}root.append(process);
if(!finished){$('status').textContent='优先指标已通过 '+(r.accepted_count||0)+' / '+(r.target_accepted_count||3)+' 首 · 未通过时自动迭代';return;}if(r.acceptance_policy){$('status').textContent=r.message;return;}
const review=element('section',undefined,'human-review');review.append(element('h3','你的判断'),element('p','文学质量与韵律状态分别记录。选择保留不代表已经合律，也不会触发训练。','small'));const toolbar=element('div',undefined,'toolbar');const buttons={};const merge=element('textarea');merge.setAttribute('aria-label','合并改定作品');merge.hidden=choice!=='merge';merge.value=r.human_review?.decision==='merge'?text(r.human_review.poem):text(r.versions[selected].poem);for(const [key,label]of [['original','保留原稿'],['candidate','采用右侧稿'],['merge','合并改定'],['rewrite','全部打回']]){const b=element('button',label);b.type='button';b.setAttribute('aria-pressed',choice===key);b.onclick=()=>{choice=key;for(const [k,btn]of Object.entries(buttons))btn.setAttribute('aria-pressed',k===key);merge.hidden=key!=='merge';if(key==='merge'&&!merge.value)merge.value=text(r.versions[selected].poem);};buttons[key]=b;toolbar.append(b);}review.append(toolbar,merge);const label=element('label','评语：哪些意见有用，哪些改坏了？');const comment=element('textarea');comment.setAttribute('aria-label','你的评审意见');comment.value=r.human_review?.comment||'';comment.placeholder='可以只写最关键的取舍；不是必须填满。';const save=element('button','保存判断','primary');const saved=element('span',r.human_review?'你的判断已保存；可继续修改。':'尚未审定','small');save.type='button';save.onclick=async()=>{if(!choice&&!comment.value.trim()){err('可以选择保留或打回，也可以直接写修改意见后保存。');return;}if(!choice)choice='revise';let poem=null;if(choice==='merge'){const lines=merge.value.trim().split('\n');const title=lines.shift();while(lines[0]==='')lines.shift();poem={title,lines};}try{save.disabled=true;const updated=await api('/api/jobs/'+x.id+'/review',{decision:choice,selected_index:selected,poem,comment:comment.value,...(audioSelector?{audio_settings:readAudioSettings()}:{} )});render(updated);
if(['original','candidate','merge'].includes(choice))requestPreview({},{batch:updated.audio_batch,error:updated.audio_batch_error});
await history();err();}catch(e){err(e.message);save.disabled=false;}};review.append(label,comment,element('div',undefined,'toolbar'));review.lastChild.append(save,saved);const next=element('button','按我的意见继续下一轮');next.type='button';next.disabled=!r.human_review;next.onclick=async()=>{if(busy)return;if(comment.value!==(r.human_review?.comment||'')||choice!==r.human_review?.decision||(choice==='candidate'&&selected!==r.human_review?.selected_index)||(choice==='merge'&&merge.value.trim()!==text(r.human_review.poem).trim())){err('请先保存刚修改的判断、稿件和评语。');return;}try{next.disabled=true;const y=await api('/api/jobs/'+x.id+'/iterate',{});poll(y.id);}catch(e){next.disabled=false;err(e.message);}};review.append(next,element('p','本批次自动修订结束后，你可选择任意版本；保存意见可再启动一批修订。','small'));root.append(review);
if(r.panel_error)err('本批次尚未完成，所有诗稿已保留。原因：'+r.panel_error);else err();$('status').textContent=automatic?'双席已接受 '+(r.accepted_count||0)+' / 3 首 · 已保存 '+r.versions.length+' 个版本 · '+(r.status==='completed'?'请选择作品':'尚未达到交付目标'):'历史评审记录 · 已保存 '+r.versions.length+' 个版本';}
function workshopMarkdown(x){const r=x.result;let out=(r.message||'')+'\n\n';if(r.brief?.usage_scene)out+='使用场景：'+JSON.stringify(r.brief.usage_scene)+'\n\n';for(let i=0;i<r.versions.length;i++){const v=r.versions[i];out+='## '+versionLabel(v,i)+'\n\n'+text(v.poem)+'\n\n';if(v.checks){out+='韵律状态：'+v.checks.rhythm.summary+'\n\n';if(v.checks.rhythm.hard_requirements?.length)out+='硬性要求：'+v.checks.rhythm.hard_requirements.map(x=>x.label+'='+x.status).join('；')+'\n\n';}for(const [seat,p]of Object.entries(v.panel?.review?.split_raw||{}))out+='评审 '+seat+'：'+JSON.stringify(p,null,2)+'\n\n';const row=r.rounds?.find(row=>row.version_index===i);if(row)out+='修订记录：'+JSON.stringify(row.edit,null,2)+'\n\n';}if(r.human_review)out+='## 你的判断\n\n'+r.human_review.decision+'\n'+r.human_review.comment+'\n';return out;}

function showRobotConnection(connection){if(!connection)return;if(!$('robot-host').value){$('robot-host').value=connection.host;$('robot-user').value=connection.user;$('robot-port').value=connection.port;}robotConnected=true;$('stop-robot').disabled=false;$('stop-target').textContent=connection.user+'@'+connection.host+':'+connection.port;}
$('stop-robot').onclick=async()=>{const button=$('stop-robot');if(button.disabled)return;button.disabled=true;robotStopRequested=true;$('stop-status').textContent='正在发送远端停止命令…';try{const r=await api('/api/robot/stop',{});$('stop-status').textContent=r.message;}catch(e){$('stop-status').textContent='停止命令未送达：'+e.message;}finally{button.disabled=!robotConnected;}};
