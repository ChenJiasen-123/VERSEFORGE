/* Read-only display: local audio or reported robot software time, never robot control. */
'use strict';
const $ = id => document.getElementById(id);
const core = window.VFTimeline;
const audio = $('audio');
const phaseNames = {prepare:'起势',stroke:'落点',hold:'保持',retract:'收势',pose:'姿态过渡',action:'原生动作',neutral:'中性姿态',unknown:'轨迹未知',gap:'片段间歇'};
const bodyNames = ['左臂抬放','左臂旋转','左肘弯曲','左手旋转','颈部转向','腰部转向','右臂抬放','右臂旋转','右肘弯曲','右手旋转'];
let payload, program, timeline, duration=0, raf=0, lastFace=null, lastLine=-2, loopRange=null;
let dragging=false, channelTick=-1, faceButtons=[],bodyButtons=[],bodyBlocks=[],mouthButtons=[],lineButtons=[],mouthTimeline=[], amplitude=1;
let mode='local',loadedProgramId='',programs=[],loading=false,loadSequence=0,loadController=null,listController=null;
let listTimer=0,missingProgramId='',missingProgramRetryAt=0;
let listRefreshFailed=false;
let pollTimer=0,pollController=null,pollEpoch=0,runtimeCursor=0,runtime=null,runtimeStatus='idle',runtimeFeedback=[],runtimeFrameTime=0,lastRuntimeReceipt=0;
const terminalEvents=new Set(['finished','failed','stopped','disconnected','interrupted','connection_closed','connection_failed']);
function svgElement(name,attributes={}) { const e=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [k,v] of Object.entries(attributes))e.setAttribute(k,v);return e; }
function clamp(value,min,max){return Math.max(min,Math.min(max,value));}
function busyReady(ready){const enabled=ready&&mode==='local'&&!loading;['play','previous','next','loop','speed','mute','seek'].forEach(id=>$(id).disabled=!enabled);lineButtons.forEach(button=>button.disabled=!enabled);$('program-select').disabled=loading||mode==='robot'||!programs.length;document.body.classList.toggle('robot-follow',mode==='robot');}
function showError(message){$('load-error').hidden=false;$('load-error-text').textContent=message;$('playback-state').textContent='载入失败';}
function notifyParentProgram(info){try{if(window.parent&&window.parent!==window)window.parent.postMessage({type:'vf-preview-program',...info},'*');}catch(_){}}
window.addEventListener('message',event=>{if(event.source===window.parent&&event.data?.type==='vf-preview-pause'){audio.pause();updatePlayState();}});
function clearLoop(){loopRange=null;$('loop').setAttribute('aria-pressed','false');$('loop-note').hidden=true;}
function visualTime(){return mode==='robot'?runtimeFrameTime:audio.currentTime;}
function updatePlayState(){if(mode==='robot'){$('play-icon').setAttribute('href','#i-play');$('play-label').textContent='跟随遥测';$('playback-state').textContent=runtimeStatus==='stale'?'遥测过期，已停驻':'只读跟随';return;}const playing=!audio.paused&&!audio.ended;$('play-icon').setAttribute('href',playing?'#i-pause':'#i-play');$('play-label').textContent=playing?'暂停':'播放节目';$('play').setAttribute('aria-label',playing?'暂停节目':'播放节目');$('playback-state').textContent=audio.ended?'播放结束':playing?'同步播放中':'已暂停';}
function seek(t){
  if(!program||mode!=='local'||loading)return;const value=clamp(t,0,duration);
  if(loopRange&&(value<loopRange.start||value>=loopRange.end)){
    const index=core.lineAt(timeline.face.onsets,timeline.face.line_end,value).index;
    if(index>=0){loopRange={start:timeline.face.onsets[index],end:timeline.face.onsets[index+1]||timeline.face.line_end||duration};$('loop-note').textContent='循环 '+core.formatTime(loopRange.start)+' — '+core.formatTime(loopRange.end);}
    else clearLoop();
  }
  audio.currentTime=value;render(value);
}
async function togglePlay(){if(!program||mode!=='local'||loading)return;if(!audio.paused){audio.pause();return;}if(audio.ended||audio.currentTime>=duration-.01)seek(loopRange?.start||0);try{await audio.play();}catch(error){showError('音频无法播放：'+error.message+'。可重新载入后再试。');}}
function renderBody(sample){
  if(program?.head_control_mode==='autonomous_mouth_v1'){sample={...sample,positions:[...sample.positions]};sample.positions[4]=program.body.profile?.neutral?.[4]??0.5;}
  window.VFBody.draw($('body-model'),sample.positions,amplitude);
  window.VFRobotBody?.draw(sample.positions,amplitude);
  window.VFRobot3D?.draw(sample.positions);
  $('body-model').classList.toggle('unknown',sample.unknownAction);
  $('unknown-action').hidden=!sample.unknownAction;
  $('body-phase').textContent=sample.activeEvent?.form_group?'完整22式':(phaseNames[sample.phase]||sample.phase);
  const eventText=sample.activeEvent
    ?(sample.activeEvent.form_id
      ?('第'+sample.activeEvent.form_id+'式 · '+(sample.activeEvent.form_name||sample.activeEvent.action_id))
      :sample.activeEvent.action_id.replace(/:/g,' · '))
    :'保持上一姿态';
  $('body-event-name').textContent=eventText;$('body-event-name').title=sample.activeEvent?(sample.activeEvent.form_name||sample.activeEvent.action_id):'保持上一姿态';
  $('body-fraction').textContent=sample.activeEvent?Math.round(sample.fraction*100)+'%':'—';
}
function buildChannels(){
  for(const [id,count,names] of [['face-channels',32,null],['body-channels',10,bodyNames]]){
    $(id).replaceChildren();
    for(let i=0;i<count;i++){const cell=document.createElement('div');cell.className='channel-cell';const name=document.createElement('span');name.textContent=names?names[i]:'CH '+String(i).padStart(2,'0');const output=document.createElement('output');output.textContent='0.000';const bar=document.createElement('i');cell.append(name,output,bar);$(id).append(cell);}
  }
}
function updateChannels(face,body){
  for(const [id,values,neutral] of [['face-channels',face,payload.face_presets.neutral],['body-channels',body,program.body.profile.neutral]]){
    [...$(id).children].forEach((cell,i)=>{cell.querySelector('output').textContent=values[i].toFixed(3);cell.querySelector('i').style.width=(values[i]*100)+'%';cell.classList.toggle('changed',Math.abs(values[i]-neutral[i])>.015);});
  }
}
function readMouthEvents(){
  const fromProgram=program&&program.mouth&&Array.isArray(program.mouth.events)?program.mouth.events:null;
  const authored=timeline&&timeline.mouth&&Array.isArray(timeline.mouth.events)?timeline.mouth.events:null;
  const raw=fromProgram||authored||[];const rows=[];
  for(const event of raw){
    if(!event||typeof event.t!=='number'||!Number.isFinite(event.t))continue;
    if(typeof event.duration_s!=='number'||!Number.isFinite(event.duration_s)||event.duration_s<0)continue;
    if(rows.length&&event.t<rows[rows.length-1].t)continue;
    rows.push(event);
  }
  return rows;
}
function mouthTitle(event){
  const open=typeof event.open==='number'&&Number.isFinite(event.open)?event.open.toFixed(2):'—';
  const closure=event.closure_s>0?' · '+event.initial+' 闭唇 '+Math.round(event.closure_s*1000)+'ms → 韵母':'';
  return core.formatTime(event.t)+' · '+(event.pinyin||'—')+' · '+(event.final||'—')+' · 张 '+open+closure;
}
function render(t){
  if(!program)return;
  t=clamp(t,0,duration);
  const face=core.sampleFace(program.face.frames,t)||program.face.frames[0];
  const body=core.sampleBody(program.body.events,program.body.profile,t);
  if(face!==lastFace){window.VFFace.draw(face.positions);window.VFRobot3D?.setFace?.(face.positions,payload.face_presets.neutral);lastFace=face;$('frame-indicator').textContent=Math.min(program.face.frames.length,Math.floor(t*program.fps)+1)+' / '+program.face.frames.length+' 帧';}
  renderBody(body);
  $('time-current').textContent=core.formatTime(t);$('seek').value=t;$('seek').setAttribute('aria-valuetext',t.toFixed(2)+' 秒，共 '+duration.toFixed(2)+' 秒');
  const track=$('audio-track'),ratio=duration>0?t/duration:0;$('playhead').style.left=(track.offsetLeft+track.clientWidth*ratio)+'px';
  const line=core.lineAt(timeline.face.onsets,timeline.face.line_end,t);
  if(line.index!==lastLine){lineButtons.forEach((button,i)=>{button.classList.toggle('active',i===line.index);button.setAttribute('aria-current',i===line.index?'true':'false');});$('line-counter').textContent=line.index<0?'共 '+lineButtons.length+' 句':String(line.index+1).padStart(2,'0')+' / '+String(lineButtons.length).padStart(2,'0');$('lyric-state').textContent=line.index<0?(t<timeline.face.onsets[0]?'开场留白':'结束留白'):'当前诗句';if(line.index>=0&&$('follow').checked){lineButtons[line.index]?.scrollIntoView({block:'nearest',inline:'nearest',behavior:'smooth'});}lastLine=line.index;}
  let cueIndex=0;timeline.face.cues.forEach((cue,i)=>{if(cue.t<=t)cueIndex=i;});const cue=timeline.face.cues[cueIndex];
  $('face-cue').textContent=cue?(cue.kind==='preset'?cue.name:(cue.note||'自定义表情')):'逐帧表情轨';
  faceButtons.forEach((button,i)=>button.classList.toggle('active',i===cueIndex));
  bodyButtons.forEach((button,i)=>{const block=bodyBlocks[i];button.classList.toggle('active',Boolean(block)&&t>=block.start&&t<block.end);});
  const mouth=core.sampleMouth(mouthTimeline,t);
  mouthButtons.forEach((button,i)=>button.classList.toggle('active',i===mouth.index));
  if($('channel-details')?.open||document.querySelector('.channel-details').open){const tick=Math.floor(t*10);if(channelTick!==tick){updateChannels(face.positions,body.positions);channelTick=tick;}}
  window.VFPreviewState={time:t,faceTime:face.t,bodyPhase:body.phase,bodyPositions:body.positions.slice(),line:line.index,mouthOpen:mouth.event&&typeof mouth.event.open==='number'?mouth.event.open:0,mouthChar:mouth.event?mouth.event.char||'':'',mouthCue:mouth.event?(mouth.event.pinyin||'')+' · '+(mouth.event.final||''):'',playing:mode==='local'&&!audio.paused,mode,programId:loadedProgramId,runtimeStatus:runtimeStatus};
}
function sampleEventActive(event,t){return t>=event.t&&t<event.t+event.duration_s;}
function tick(){
  if(mode!=='local')return;
  if(loopRange&&audio.currentTime>=loopRange.end-.015){audio.currentTime=loopRange.start;}
  render(audio.currentTime);
  if(mode==='local'&&!audio.paused&&!audio.ended)raf=requestAnimationFrame(tick);
}
function buildPoem(){
  $('poem-lines').replaceChildren();lineButtons=[];
  payload.poem.lines.filter(line=>line.trim()).forEach((line,i)=>{
    const li=document.createElement('li'),button=document.createElement('button'),n=document.createElement('span'),text=document.createElement('span');n.className='line-index';n.textContent=String(i+1).padStart(2,'0');text.textContent=line;button.append(n,text);button.title='定位到 '+core.formatTime(timeline.face.onsets[i]);button.addEventListener('click',()=>{seek(timeline.face.onsets[i]);if(loopRange)setLoop(i);});li.append(button);$('poem-lines').append(li);lineButtons.push(button);
  });
}
function clip(track,start,end,label,classes,title){
  const button=document.createElement('button');button.className='timeline-clip '+classes;button.style.left=(start/duration*100)+'%';button.style.width=(Math.max(.02,end-start)/duration*100)+'%';button.textContent=label;button.title=title;button.setAttribute('aria-label',title);button.addEventListener('pointerdown',e=>e.stopPropagation());button.addEventListener('click',e=>{e.stopPropagation();seek(start);$('selected-event').textContent=title;});track.append(button);return button;
}
function groupBodyBlocks(events){
  const blocks=[];
  for(const event of events||[]){
    const start=event.t,end=event.t+event.duration_s;
    const group=typeof event.form_group==='string'&&event.form_group.trim()?event.form_group.trim():'';
    const last=blocks[blocks.length-1];
    if(group&&last&&last.group===group){
      last.end=Math.max(last.end,end);
      continue;
    }
    const label=event.form_id
      ?('第'+event.form_id+'式'+(event.form_name?' · '+event.form_name:''))
      :(event.form_name||phaseNames[event.phase]||event.action_name||'姿态');
    blocks.push({
      group,
      start,
      end,
      label,
      phase:group?'action':(event.phase||'pose'),
      ident:event.form_group||event.action_id||label,
      formName:event.form_name||'',
    });
  }
  return blocks;
}
function buildTimeline(){
  $('ruler').replaceChildren();const every=duration>90?15:duration>45?10:5;const ticks=[];for(let t=0;t<duration;t+=every)ticks.push(t);ticks.push(duration);ticks.forEach(t=>{const e=document.createElement('span');e.style.left=(t/duration*100)+'%';e.textContent=core.formatTime(t).slice(0,5);$('ruler').append(e);});
  const peaks=payload.waveform.peaks;let top='',bottom='';peaks.forEach((peak,i)=>{const x=i/(peaks.length-1)*1000,y=Math.max(1,peak*24);top+=(i?'L':'M')+x.toFixed(2)+' '+(30-y).toFixed(2);bottom='L'+x.toFixed(2)+' '+(30+y).toFixed(2)+bottom;});$('waveform').replaceChildren(svgElement('path',{d:top+bottom+'Z'}));
  $('face-track').replaceChildren();faceButtons=timeline.face.cues.map((cue,i)=>{const end=timeline.face.cues[i+1]?.t||duration;const text=cue.kind==='preset'?cue.name:'自定义';return clip($('face-track'),cue.t,end,text,'face-clip',core.formatTime(cue.t)+' · '+(cue.note||text));});
  bodyBlocks=groupBodyBlocks(program.body.events);
  $('body-track').replaceChildren();bodyButtons=bodyBlocks.map(block=>clip($('body-track'),block.start,block.end,block.label,'body-clip phase-'+block.phase,core.formatTime(block.start)+' · '+block.label+' · '+(block.end-block.start).toFixed(2)+' 秒'));
  $('mouth-track').replaceChildren();mouthButtons=[];mouthTimeline=readMouthEvents();
  for(const event of mouthTimeline){
    const short=String(event.char||'·').slice(0,2)+'·'+(event.final||'—');
    mouthButtons.push(clip($('mouth-track'),event.t,event.t+event.duration_s,short,'mouth-clip',mouthTitle(event)));
  }
}
function seekFromPointer(event){const rect=$('audio-track').getBoundingClientRect();seek((event.clientX-rect.left)/rect.width*duration);}
function setLoop(index){
  if(mode!=='local'||!program)return;
  const onsets=timeline.face.onsets;const i=clamp(index,0,onsets.length-1);loopRange={start:onsets[i],end:onsets[i+1]||timeline.face.line_end||duration};$('loop').setAttribute('aria-pressed','true');$('loop-note').hidden=false;$('loop-note').textContent='循环 '+core.formatTime(loopRange.start)+' — '+core.formatTime(loopRange.end);if(audio.currentTime<loopRange.start||audio.currentTime>=loopRange.end)seek(loopRange.start);
}

async function readJSON(url,signal){const response=await fetch(url,{cache:'no-store',signal});if(!response.ok){let detail='';try{detail=(await response.json()).error||'';}catch(_){}throw new Error(detail||'读取失败（'+response.status+'）');}return response.json();}
function stopLocalPlayback(){cancelAnimationFrame(raf);raf=0;audio.pause();audio.removeAttribute('src');audio.load();clearLoop();dragging=false;}
async function refreshPrograms(options={}){
  listController?.abort();const controller=new AbortController();listController=controller;$('refresh-programs').disabled=true;
  try{
    const data=await readJSON('/api/programs',controller.signal);if(listController!==controller)return;
    if(listRefreshFailed){listRefreshFailed=false;$('load-error').hidden=true;}
    const oldIds=new Set(programs.map(row=>row.id));const hadPrograms=programs.length>0;
    programs=Array.isArray(data.programs)?data.programs:[];const newCount=programs.filter(row=>!oldIds.has(row.id)).length;
    $('program-list-note').textContent=hadPrograms&&newCount?'新增 '+newCount+' 个节目可选':programs.length+' 个节目';
    const wanted=options.id||loadedProgramId||data.default_id||programs[0]?.id||'';
    $('program-select').replaceChildren();
    if(!programs.length){const option=document.createElement('option');option.textContent='尚无已校验节目';option.value='';$('program-select').append(option);}
    for(const row of programs){const option=document.createElement('option');option.value=row.id;option.textContent=row.title+' · '+core.formatTime(row.duration_s)+' · '+row.id.slice(0,8);$('program-select').append(option);}
    if(programs.some(row=>row.id===wanted))$('program-select').value=wanted;
    if(options.id&&mode==='local')await loadProgram(options.id);
    else if((options.loadDefault||(!program&&!loading))&&mode==='local'&&wanted)await loadProgram(wanted);
    if(!programs.length&&!program&&mode==='local'){$('program-title').textContent='尚无可预览节目';$('program-subtitle').textContent='校验完成的节目包登记后，会自动出现在这里。';$('playback-state').textContent='等待节目';}
    busyReady(Boolean(program));
  }catch(error){if(error.name!=='AbortError'){
    listRefreshFailed=true;
    if(program){
      $('program-list-note').textContent='节目列表暂时断连，正在重连；当前节目保留。';
    }else showError('节目列表未能刷新：'+error.message);
    if(window.parent!==window)window.parent.postMessage({type:'vf-preview-reconnect',program_id:loadedProgramId},'*');
  }}
  finally{if(listController===controller){listController=null;$('refresh-programs').disabled=false;}}
}
async function loadProgram(id){
  if(!id)return false;
  const sequence=++loadSequence;loadController?.abort();const controller=new AbortController();loadController=controller;const loadTimeout=setTimeout(()=>controller.abort(),20000);loading=true;window.VFPreviewReady=false;window.VFPreviewState={mode,programId:null,loading:true};program=null;loadedProgramId='';notifyParentProgram({program_id:null,title:'',duration_s:0});stopLocalPlayback();busyReady(false);$('load-error').hidden=true;$('playback-state').textContent='正在读取节目';
  try{
    const data=await readJSON('/api/program?id='+encodeURIComponent(id),controller.signal);if(sequence!==loadSequence)return false;
    if(data.program_id&&data.program_id!==id)throw new Error('服务器返回了不同节目的数据');
    payload=data;program=payload.program;timeline=payload.timeline;duration=program.duration_s;loadedProgramId=data.program_id||id;missingProgramId='';document.body.classList.remove('program-unavailable');
    if($('runtime-error').dataset.kind==='missing-program'){$('runtime-error').hidden=true;$('runtime-error').textContent='';delete $('runtime-error').dataset.kind;}
    lastFace=null;lastLine=-2;channelTick=-1;runtimeFrameTime=mode==='robot'?clamp(runtime?.elapsed_s||0,0,duration):0;
    bodyBlocks=groupBodyBlocks(program.body.events);
    $('program-title').textContent=program.title||payload.poem.title;$('program-subtitle').textContent=duration.toFixed(1)+'s · '+program.face.frames.length+' 帧 · '+bodyBlocks.length+' 动作';
    const defaultHead=program.head_control_mode==='autonomous_mouth_v1';
    const motion=program.provenance?.motion_reference;$('motion-reference').textContent=defaultHead?('眼神、眨眼与头颈沿用机器人默认 · 仅接管嘴型 · 预览不模拟现场跟随 · 身体22式（跳过颈部）'): motion?motion.catalog_forms+' 式参考集 · 身体 '+motion.body_gain+'× · 头部 '+motion.head_gain+'×'+(motion.amplitude_limited?' · 限幅配置':' · 专用幅度配置'):'本节目未记录参考动作幅度';
    $('time-total').textContent=core.formatTime(duration);$('seek').max=duration;window.VFFace.setNeutral(payload.face_presets.neutral);
    buildPoem();buildChannels();buildTimeline();updateChannels(program.face.frames[0].positions,program.body.profile.neutral);
    audio.src=payload.audio_url;audio.playbackRate=+$('speed').value;audio.load();$('verification-note').textContent='节目包校验通过 · 画面为目标示意';
    if([...$('program-select').options].some(option=>option.value===loadedProgramId))$('program-select').value=loadedProgramId;
    notifyParentProgram({program_id:loadedProgramId,audio_pcm_sha256:program.audio.pcm_sha256,title:program.title||payload.poem?.title||'',duration_s:duration});
    loading=false;busyReady(true);updatePlayState();render(visualTime());window.VFPreviewReady=true;return true;
  }catch(error){if(sequence===loadSequence){program=null;loadedProgramId='';loading=false;notifyParentProgram({program_id:null,title:'',duration_s:0});showError(error.name==='AbortError'?'节目载入超时，请重试。':error.message);busyReady(false);}return false;}
  finally{clearTimeout(loadTimeout);if(sequence===loadSequence){loading=false;loadController=null;busyReady(Boolean(program));}}
}
function setConnection(label,note,kind){$('connection-label').textContent=label;$('connection-note').textContent=note;$('connection-status').dataset.state=kind||'';}
function addRuntimeFeedback(event){
  const name=event.event||event.msg_type||'event';
  if(name==='hal_feedback'||event.error||terminalEvents.has(name)||name==='preflight'){
    runtimeFeedback.push(event);if(runtimeFeedback.length>40)runtimeFeedback.shift();
    $('runtime-feedback-count').textContent=runtimeFeedback.length+' 条';$('runtime-feedback').textContent=runtimeFeedback.map(item=>JSON.stringify(item,null,2)).join('\n\n');
    if(name==='hal_feedback'){
      const feedback=event.feedback||event.data||event;
      const detail=Array.isArray(feedback)?feedback[feedback.length-1]:feedback;
      $('runtime-ack').textContent=detail?.action_id?(String(detail.action_id)+' · '+String(detail.status??'回执')):detail?.msg_type||'收到 SDK 反馈';
    }
  }
}
function resetRuntimePanel(){runtimeFeedback=[];runtime=null;runtimeFrameTime=0;runtimeStatus='idle';lastRuntimeReceipt=0;missingProgramId='';missingProgramRetryAt=0;['audio','face','body'].forEach(name=>$('runtime-'+name).textContent='0');$('runtime-ack').textContent='尚无';$('runtime-feedback-count').textContent='0 条';$('runtime-feedback').textContent='尚无反馈；下发计数不代表实际动作已完成。';$('runtime-error').hidden=true;delete $('runtime-error').dataset.kind;}
function updateRuntimePanel(status,summary){
  runtimeStatus=status;const modeName=summary?.mode==='live_ros2'?'ROS2 实机通道':summary?.mode==='dry_run'?'Dry Run · 模拟执行':'等待会话';
  $('runtime-mode').textContent=modeName;$('runtime-mode').dataset.mode=summary?.mode||'idle';
  const name=summary?.last_event||summary?.event||'';const finished=summary?.finished||terminalEvents.has(name);
  const statusText=finished?(status==='stale'?'历史会话已结束，时间轴已停驻':name==='finished'?'执行已结束，时间轴已停驻':'执行终止，时间轴已停驻'):status==='stale'?'遥测过期 / 断连，时间轴已停驻':status==='idle'?'等待执行会话':'正在跟随软件执行时间';
  $('runtime-status').textContent=statusText;$('runtime-status').dataset.state=status==='stale'?'stale':finished?'finished':status;
  $('runtime-session').textContent=summary?'会话 '+String(summary.session_id||'未提供')+' · 节目 '+String(summary.program_id||'未提供'):'等待会话与节目 ID。';
  if(summary){$('runtime-progress').textContent=core.formatTime(summary.elapsed_s||0)+' / '+core.formatTime(summary.duration_s||duration);const counts=summary.counts||{};for(const key of ['audio','face','body'])$('runtime-'+key).textContent=String(counts[key==='audio'?'audio_chunks':key]??0);}
  if(finished)setConnection('会话已结束',modeName,'finished');else if(status==='stale')setConnection('遥测过期','画面已停驻','stale');else if(summary?.mode==='live_ros2')setConnection('跟随机器人','软件时间 · 非实测姿态','live');else if(summary?.mode==='dry_run')setConnection('跟随模拟执行','没有真实机器人动作','dry_run');else setConnection('等待执行遥测','本机音频保持暂停','idle');
  updatePlayState();
}
function stopPolling(){clearTimeout(pollTimer);pollTimer=0;pollEpoch++;pollController?.abort();pollController=null;cancelAnimationFrame(raf);raf=0;}
function startRuntimeAnimation(){
  cancelAnimationFrame(raf);raf=0;
  const animate=()=>{
    if(mode!=='robot'||!runtime||loading||loadedProgramId!==runtime.program_id)return;
    const age=(performance.now()-lastRuntimeReceipt)/1000;
    const final=runtime.finished||terminalEvents.has(runtime.last_event||runtime.event);
    if(runtimeStatus==='stale'||age>5||final){if(age>5&&!final)updateRuntimePanel('stale',runtime);if(final){runtimeFrameTime=clamp(runtime.elapsed_s||0,0,duration);render(runtimeFrameTime);}return;}
    // At most one second of visual interpolation from the reported elapsed time.
    // This is a target preview, never a measured DAC/actuator position.
    runtimeFrameTime=clamp((runtime.elapsed_s||0)+Math.min(age,1),0,duration);render(runtimeFrameTime);raf=requestAnimationFrame(animate);
  };
  raf=requestAnimationFrame(animate);
}
async function pollRuntime(epoch){
  if(mode!=='robot'||epoch!==pollEpoch)return;
  const controller=new AbortController();pollController=controller;const timeout=setTimeout(()=>controller.abort(),4000);
  try{
    const data=await readJSON('/api/runtime?after='+runtimeCursor,controller.signal);if(mode!=='robot'||epoch!==pollEpoch)return;
    if($('runtime-error').dataset.kind==='connection'){$('runtime-error').hidden=true;$('runtime-error').textContent='';delete $('runtime-error').dataset.kind;}
    if(Number.isInteger(data.cursor)&&data.cursor>=0)runtimeCursor=data.cursor;
    const summary=data.session;const events=Array.isArray(data.events)?data.events:[];
    if(summary&&summary.session_id!==runtime?.session_id){resetRuntimePanel();runtime={...summary,counts:{}};}
    let latestProgress=null;
    for(const event of events){
      if(summary?.session_id&&event.session_id&&event.session_id!==summary.session_id)continue;
      addRuntimeFeedback(event);
      if(event.elapsed_s!==undefined||event.t!==undefined)latestProgress=event;
      if(runtime){runtime.counts={...runtime.counts,...event.counts};const problems=[event.error,...(event.cleanup_errors||[]),...(event.unconfirmed_body_actions?.length?['未确认的上肢动作：'+event.unconfirmed_body_actions.join('、')]:[])].filter(Boolean);if(problems.length){$('runtime-error').textContent=problems.join('；');$('runtime-error').dataset.kind='execution';$('runtime-error').hidden=false;}}
    }
    if(summary){
      const wasRuntime=runtime;runtime={...runtime,...summary};
      if(latestProgress){runtime.elapsed_s=latestProgress.elapsed_s??latestProgress.t??runtime.elapsed_s;runtime.counts={...wasRuntime?.counts,...latestProgress.counts};lastRuntimeReceipt=performance.now();}
      else if(!lastRuntimeReceipt)lastRuntimeReceipt=performance.now();
      updateRuntimePanel(data.status||'idle',runtime);
      if(runtime.program_id&&runtime.program_id!==loadedProgramId&&(runtime.program_id!==missingProgramId||Date.now()>=missingProgramRetryAt)){
        if(!programs.some(row=>row.id===runtime.program_id))await refreshPrograms({id:runtime.program_id});
        if(mode!=='robot'||epoch!==pollEpoch)return;
        const loaded=await loadProgram(runtime.program_id);
        if(!loaded){missingProgramId=runtime.program_id;missingProgramRetryAt=Date.now()+10000;document.body.classList.add('program-unavailable');$('program-title').textContent='当前执行节目未在本地登记';$('program-subtitle').textContent='节目 '+runtime.program_id+' · 目标画面暂停';$('runtime-error').textContent='当前执行节目的版本尚未登记，目标画面暂停。请上传或登记同一节目包后刷新。';$('runtime-error').dataset.kind='missing-program';$('runtime-error').hidden=false;}
      }
      if(mode==='robot'&&epoch===pollEpoch&&program&&loadedProgramId===runtime.program_id){
        if(data.status==='stale'||runtime.finished||terminalEvents.has(runtime.last_event||runtime.event)){
          cancelAnimationFrame(raf);raf=0;runtimeFrameTime=clamp(runtime.elapsed_s||0,0,duration);render(runtimeFrameTime);
        }else if(latestProgress||!raf)startRuntimeAnimation();
      }
    }else{updateRuntimePanel(data.status||'idle',null);cancelAnimationFrame(raf);raf=0;}
  }catch(error){
    if(mode==='robot'&&epoch===pollEpoch){updateRuntimePanel('stale',runtime);$('runtime-error').textContent='遥测读取中断，时间轴已停驻：'+(error.name==='AbortError'?'请求超时':error.message);$('runtime-error').dataset.kind='connection';$('runtime-error').hidden=false;cancelAnimationFrame(raf);raf=0;}
  }finally{clearTimeout(timeout);if(pollController===controller)pollController=null;if(mode==='robot'&&epoch===pollEpoch)pollTimer=setTimeout(()=>pollRuntime(epoch),700);}
}
function switchMode(next){
  if(next===mode)return;stopPolling();if(loading){++loadSequence;loadController?.abort();loadController=null;loading=false;}audio.pause();cancelAnimationFrame(raf);raf=0;clearLoop();dragging=false;mode=next;$('runtime-panel').hidden=mode!=='robot';
  $('mode-hint').textContent=mode==='robot'?'只读跟随执行器；不播放本机声音，不发送机器人控制。':'本机音频驱动目标画面，不连接机器人。';
  $('keyboard-hint').textContent=mode==='robot'?'遥测只读':'Space · ← →';$('keyboard-hint').title=mode==='robot'?'跟随遥测 · 时间轴只读':'空格播放/暂停 · 左右方向键移动 1 秒';$('poem-control-hint').textContent=mode==='robot'?'当前句由执行遥测定位':'点击诗句定位播放';busyReady(Boolean(program));
  if(mode==='robot'){runtimeCursor=0;resetRuntimePanel();setConnection('等待执行遥测','本机音频保持暂停','idle');pollRuntime(pollEpoch);}
  else{setConnection('本地预览','未连接机器人','local');runtimeStatus='idle';if(program)render(audio.currentTime);updatePlayState();}
}
$('program-select').addEventListener('change',()=>{if(mode==='local')loadProgram($('program-select').value);});
$('refresh-programs').addEventListener('click',()=>{missingProgramRetryAt=0;refreshPrograms();});
$('view-mode').addEventListener('change',()=>switchMode($('view-mode').value));
$('play').addEventListener('click',togglePlay);
$('retry').addEventListener('click',()=>mode==='robot'&&runtime?.program_id?loadProgram(runtime.program_id):programs.length?loadProgram($('program-select').value):refreshPrograms({loadDefault:true}));
$('seek').addEventListener('input',event=>seek(+event.target.value));
$('previous').addEventListener('click',()=>{if(mode!=='local')return;const current=audio.currentTime;const candidates=timeline.face.onsets.filter(t=>t<current-.15);seek(candidates.length?candidates[candidates.length-1]:0);});
$('next').addEventListener('click',()=>{if(mode==='local')seek(timeline.face.onsets.find(t=>t>audio.currentTime+.15)??duration);});
$('loop').addEventListener('click',()=>{if(mode!=='local')return;if(loopRange)clearLoop();else setLoop(core.lineAt(timeline.face.onsets,timeline.face.line_end,audio.currentTime).index);});
$('speed').addEventListener('change',()=>{if(mode==='local')audio.playbackRate=+$('speed').value;});
$('mute').addEventListener('click',()=>{audio.muted=!audio.muted;$('mute').setAttribute('aria-pressed',String(audio.muted));$('mute').setAttribute('aria-label',audio.muted?'取消静音':'静音');$('mute').style.opacity=audio.muted?'.45':'1';});
$('amplitude').addEventListener('change',()=>{amplitude=+$('amplitude').value;render(visualTime());});
$('show-points').addEventListener('change',()=>$('face').parentElement.classList.toggle('points',$('show-points').checked));
$('fullscreen').addEventListener('click',()=>{const active=document.body.classList.toggle('presentation');const label=$('fullscreen-label');if(label)label.textContent=active?'退出专注':'专注展示';$('fullscreen').setAttribute('aria-pressed',String(active));render(visualTime());});
const channelDetails=$('channel-details'),toggleDetailsBtn=$('toggle-details'),closeDetailsBtn=$('close-details');
const syncDetailsButton=()=>{if(toggleDetailsBtn&&channelDetails)toggleDetailsBtn.setAttribute('aria-expanded',String(channelDetails.open));};
toggleDetailsBtn?.addEventListener('click',()=>{if(!channelDetails)return;channelDetails.open=!channelDetails.open;syncDetailsButton();});
closeDetailsBtn?.addEventListener('click',()=>{if(!channelDetails)return;channelDetails.open=false;syncDetailsButton();});
for(const id of ['audio-track','face-track','body-track','mouth-track','ruler']){
  const element=$(id);element.addEventListener('pointerdown',event=>{if(mode!=='local'||!program||event.button!==0)return;dragging=true;element.setPointerCapture(event.pointerId);seekFromPointer(event);});element.addEventListener('pointermove',event=>{if(dragging&&mode==='local')seekFromPointer(event);});element.addEventListener('pointerup',()=>dragging=false);element.addEventListener('pointercancel',()=>dragging=false);
}
audio.addEventListener('play',()=>{if(mode!=='local'){audio.pause();return;}updatePlayState();cancelAnimationFrame(raf);raf=requestAnimationFrame(tick);});
audio.addEventListener('pause',()=>{if(mode!=='local')return;updatePlayState();cancelAnimationFrame(raf);raf=0;render(audio.currentTime);});
audio.addEventListener('ended',()=>{if(mode==='local'){updatePlayState();render(audio.currentTime);}});
audio.addEventListener('seeked',()=>{if(mode==='local'&&!loading)render(audio.currentTime);});
audio.addEventListener('timeupdate',()=>{if(mode==='local'&&audio.paused&&!loading)render(audio.currentTime);});
audio.addEventListener('waiting',()=>{if(mode==='local')$('playback-state').textContent='正在缓冲';});
audio.addEventListener('playing',()=>{if(mode==='local')updatePlayState();});
audio.addEventListener('error',()=>{if(program&&mode==='local'&&!loading)showError('音频未能载入，可刷新节目列表或重新启动预览服务。');});
window.addEventListener('resize',()=>{if(program)render(visualTime());});
if(window.ResizeObserver){new ResizeObserver(()=>{if(program)render(visualTime());}).observe($('audio-track'));}
document.querySelector('.channel-details').addEventListener('toggle',()=>{channelTick=-1;syncDetailsButton();if(program)render(visualTime());});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&channelDetails?.open&&!document.querySelector('.body-stage.model-expanded')){channelDetails.open=false;syncDetailsButton();return;}if(mode!=='local'||!program||['INPUT','SELECT','BUTTON','TEXTAREA'].includes(document.activeElement.tagName))return;if(event.code==='Space'){event.preventDefault();togglePlay();}if(event.code==='ArrowLeft'){event.preventDefault();seek(audio.currentTime-1);}if(event.code==='ArrowRight'){event.preventDefault();seek(audio.currentTime+1);}});
function scheduleProgramRefresh(){clearTimeout(listTimer);listTimer=setTimeout(async()=>{if(!listController)await refreshPrograms();scheduleProgramRefresh();},10000);}
window.addEventListener('pagehide',()=>{clearTimeout(listTimer);stopPolling();loadController?.abort();listController?.abort();audio.pause();});
(async()=>{
  const params=new URLSearchParams(window.location.search||'');
  const requestedId=params.get('id')||params.get('program')||'';
  const requestedMode=params.get('mode')==='robot'?'robot':'local';
  const requestedAutoplay=params.get('autoplay')==='1';
  await refreshPrograms({id:requestedId||undefined,loadDefault:true});
  if(requestedMode==='robot'){
    $('view-mode').value='robot';
    switchMode('robot');
  }else if(requestedAutoplay&&program){
    togglePlay().catch(()=>{});
  }
  scheduleProgramRefresh();
})();
