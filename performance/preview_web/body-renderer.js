/* Video-measured front projection. Inputs remain native HAL coordinates. */
(function(root){
  'use strict';
  const calibration=typeof module!=='undefined'&&module.exports?require('./body-calibration.js'):root.VFBodyCalibration;
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  function interpolate(knots,value){
    const v=clamp(value,0,1);
    let i=1;while(i<knots.length-1&&v>knots[i].value)i++;
    const a=knots[i-1],b=knots[i],f=(v-a.value)/(b.value-a.value);
    const mix=(x,y)=>typeof x==='number'?x+(y-x)*f:Array.isArray(x)?x.map((v,j)=>mix(v,y[j])):
      Object.fromEntries(Object.keys(x).map(k=>[k,mix(x[k],y[k])]));
    return mix(a,b);
  }
  const sample=(channel,value)=>interpolate(calibration.channels[channel],value);
  function project(positions,amplitude=1){
    if(!Array.isArray(positions)||positions.length!==10||positions.some(x=>!Number.isFinite(x)))throw new Error('Expected ten finite native channels');
    const scale=calibration.source_pixels_to_svg;
    const toSVG=point=>point.map((v,i)=>calibration.svg_origin[i]+(v-calibration.source_origin[i])*scale);
    const waist=interpolate(calibration.waist.knots,positions[5]);
    const arms={};let active=0;
    for(const [side,start] of [['left',0],['right',6]]){
      const base=calibration.arms[side];const points={shoulder:toSVG(base.shoulder),elbow:toSVG(base.elbow),wrist:toSVG(base.wrist)};
      for(let c=0;c<4;c++){
        const value=positions[start+c];if(Math.abs(value-.5)>.005)active++;
        const displacement=sample(side+'_'+(c+1),value);
        for(const part of ['elbow','wrist'])points[part]=points[part].map((v,i)=>v+displacement[part][i]*scale*amplitude);
      }
      for(const part of ['shoulder','elbow','wrist'])points[part]=points[part].map((v,i)=>v+waist.arms[side][part][i]*scale*amplitude);
      const hand=sample(side+'_4',positions[start+3]);
      arms[side]={...points,palmWidth:clamp(1+(hand.palm_width-1)*amplitude,.2,4),palmAngle:hand.palm_angle*amplitude,
        palmFacing:clamp((positions[start+3]-.5)*2,0,1)};
    }
    const baseRight=toSVG(calibration.arms.right.shoulder),baseLeft=toSVG(calibration.arms.left.shoulder);
    const pivot=[300,303],r=baseRight.map((v,i)=>v-pivot[i]),l=baseLeft.map((v,i)=>v-pivot[i]);
    const u=arms.right.shoulder.map((v,i)=>v-pivot[i]),v=arms.left.shoulder.map((v,i)=>v-pivot[i]);
    const det=r[0]*l[1]-l[0]*r[1];
    const a=(u[0]*l[1]-v[0]*r[1])/det,c=(-u[0]*l[0]+v[0]*r[0])/det;
    const b=(u[1]*l[1]-v[1]*r[1])/det,d=(-u[1]*l[0]+v[1]*r[0])/det;
    const torsoMatrix=[a,b,c,d,pivot[0]-a*pivot[0]-c*pivot[1],pivot[1]-b*pivot[0]-d*pivot[1]];
    return {arms,torsoMatrix,headDelta:waist.head_delta.map(x=>x*scale*amplitude),
      headWidth:Math.max(.2,1+(waist.head_width-1)*amplitude),faceDelta:waist.face_delta*scale*amplitude,
      waistValue:clamp(positions[5],0,1),neckYaw:(clamp(positions[4],0,1)-.5)*60,
      combinedUnverified:active>1||(active>0&&Math.abs(positions[5]-.5)>.005),
      neckUnverified:Math.abs(positions[4]-.5)>.005,waistUnverified:false,
      outOfRange:positions.some(v=>v<0||v>1)};
  }
  function svg(name,attributes={},children=[]){
    const element=document.createElementNS('http://www.w3.org/2000/svg',name);
    for(const [key,value] of Object.entries(attributes))element.setAttribute(key,value);
    for(const child of children)element.append(child);return element;
  }
  function line(a,b,width,color){return svg('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:color,'stroke-width':width,'stroke-linecap':'round'});}
  function circle(p,r,fill){return svg('circle',{cx:p[0],cy:p[1],r,fill,stroke:'#82938e','stroke-width':1.4});}
  function draw(element,positions,amplitude=1){
    const state=project(positions,amplitude);
    const title=svg('title',{id:'body-model-title'});title.textContent='由正面录像标定的双臂与腰部转向投影';
    const shadow=svg('ellipse',{cx:300,cy:465,rx:130,ry:9,fill:'#dce5df'});
    const pelvis=svg('path',{d:'M255 309Q300 296 345 309L352 365Q300 380 248 365Z',fill:'#dce5df',stroke:'#94a99c','stroke-width':2});
    const struts=svg('path',{d:'M274 370V449M326 370V449',stroke:'#a6b7ab','stroke-width':11,'stroke-linecap':'round'});
    const torso=svg('g',{id:'torso'});
    const shellGroup=svg('g',{transform:`matrix(${state.torsoMatrix.join(' ')})`});
    const shell=svg('path',{d:'M229 162Q247 142 271 145L284 123H316L329 145Q355 143 373 166L348 206Q331 230 333 256L343 301Q300 312 257 301L267 257Q270 232 252 206Z',fill:'#e8eee8',stroke:'#8fa597','stroke-width':2});
    const chest=svg('path',{d:'M251 199Q270 216 294 207M306 207Q332 216 351 199M280 247L274 287M320 247L326 287',fill:'none',stroke:'#a4b5aa','stroke-width':2,transform:`translate(${state.faceDelta*.3} 0)`});
    shellGroup.append(shell,chest);
    const farSide=state.waistValue<.5?'right':'left';
    const armGroups={};
    for(const side of ['right','left']){
      const arm=state.arms[side],group=svg('g',{id:'arm-'+side+'-root'});
      group.append(circle(arm.shoulder,12,'#b9c9be'),line(arm.shoulder,arm.elbow,20,'#dce6dd'),circle(arm.elbow,10,'#445954'),
        line(arm.elbow,arm.wrist,18,'#dae6dc'),circle(arm.wrist,6,'#bccdc0'));
      const [ex,ey]=arm.elbow,[wx,wy]=arm.wrist;
      const rotation=-Math.atan2(wx-ex,wy-ey)*180/Math.PI+arm.palmAngle;
      const hand=svg('g',{id:'hand-'+side,transform:`translate(${wx} ${wy}) rotate(${rotation}) scale(${arm.palmWidth} 1)`});
      const fill=arm.palmFacing>.4?'#bacac0':'#e4ebe2';
      hand.append(svg('rect',{x:-9,y:2,width:18,height:24,rx:6,fill,stroke:'#8fa597','stroke-width':1}));
      for(let i=0;i<4;i++)hand.append(line([-6+i*4,23],[-6+i*4,42-Math.abs(i-1.5)*3],3.2,fill));
      const inward=side==='left'?-1:1;
      hand.append(line([inward*8,9],[inward*15,23],4.2,fill));
      group.append(hand);armGroups[side]=group;
    }
    torso.append(armGroups[farSide],shellGroup,armGroups[farSide==='right'?'left':'right']);
    const neckFace=Math.sin(state.neckYaw*Math.PI/180)*18;
    const head=svg('g',{transform:`translate(${state.headDelta[0]} ${state.headDelta[1]}) translate(300 0) scale(${state.headWidth} 1) translate(-300 0)`});
    head.append(svg('path',{d:'M290 111V126H310V111',fill:'#53645e'}),
      svg('ellipse',{cx:300,cy:69,rx:33,ry:43,fill:'#d5dfd3',stroke:'#94a99c','stroke-width':2}));
    const face=svg('g',{transform:`translate(${300+state.faceDelta*.7+neckFace} 69) scale(${Math.max(.35,1-Math.abs(state.faceDelta)/42)} 1)`});
    face.append(svg('path',{d:'M-19 -2h8m22 0h8M-4 22h8',stroke:'#738c7b','stroke-width':3,'stroke-linecap':'round'}));
    head.append(face);
    torso.append(head);
    const labels=svg('g',{fill:'#6b7d72','font-size':12});
    for(const [x,text] of [[158,'机器人右臂'],[370,'机器人左臂']]){const e=svg('text',{x,y:27});e.textContent=text;labels.append(e);}
    element.replaceChildren(title,shadow,struts,pelvis,torso,labels);
    const note=document.getElementById('body-calibration-note');
    if(note)note.textContent=state.outOfRange?'超出录像范围：画面停在已标定端点':state.neckUnverified?'颈部尚无录像标定':state.combinedUnverified?'复合动作：按单关节投影叠加，待验证':'双臂与腰部正面录像标定 · 倍率仅放大显示';
    return state;
  }
  const api={project,sample,draw,calibration};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.VFBody=api;
})(globalThis);
