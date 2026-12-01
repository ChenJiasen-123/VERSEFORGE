/* Body view controls. Historical photographic-fit helpers retained for regression. */
(function(root){
  'use strict';
  const body=typeof module!=='undefined'&&module.exports?require('./body-renderer.js'):root.VFBody;
  let rig,canvas,stage,wrap,gl,program,mode='reference',ready=false,signature='',last=Array(10).fill(.5),magnification=1;
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  function blendViews(models,value){
    let i=1;while(i<models.length-1&&value>models[i].value)i++;
    const a=models[i-1],b=models[i],fraction=clamp((value-a.value)/(b.value-a.value),0,1);
    return {a,b,fraction};
  }
  function targetControls(data,positions,amplitude=1){
    const views=blendViews(data.models,clamp(positions[5],0,1)),points={};
    for(const key of Object.keys(views.a.controls))points[key]=views.a.controls[key].map((v,i)=>v+(views.b.controls[key][i]-v)*views.fraction);
    const neutral=data.models.find(m=>m.value===.5).controls;
    for(const key of Object.keys(points))points[key]=points[key].map((v,i)=>neutral[key][i]+(v-neutral[key][i])*amplitude);
    const waistOnly=Array(10).fill(.5);waistOnly[5]=positions[5];
    const base=body.project(waistOnly,amplitude),pose=body.project(positions,amplitude),scale=.66*217/275;
    for(const side of ['left','right']){
      const e=points[side+'_elbow'].slice(),w=points[side+'_wrist'].slice();
      for(const part of ['shoulder','elbow','wrist'])points[side+'_'+part]=points[side+'_'+part].map((v,i)=>v+(pose.arms[side][part][i]-base.arms[side][part][i])/scale);
      const ew=[w[0]-e[0],w[1]-e[1]],length=Math.hypot(...ew),axis=ew.map(v=>v/length),normal=[axis[1],-axis[0]];
      const newE=points[side+'_elbow'],newW=points[side+'_wrist'];
      const turn=Math.atan2(newW[1]-newE[1],newW[0]-newE[0])+pose.arms[side].palmAngle*Math.PI/180;
      const targetAxis=[Math.cos(turn),Math.sin(turn)],targetNormal=[targetAxis[1],-targetAxis[0]];
      for(const part of ['palm_left','palm_right','fingers']){
        const q=points[side+'_'+part].map((v,i)=>v-w[i]);
        const along=q[0]*axis[0]+q[1]*axis[1],across=(q[0]*normal[0]+q[1]*normal[1])*pose.arms[side].palmWidth;
        points[side+'_'+part]=newW.map((v,i)=>v+targetAxis[i]*along+targetNormal[i]*across);
      }
    }
    const active=positions.map((v,i)=>Math.abs(v-.5)>.005?i:-1).filter(i=>i>=0);
    const wrist=active.length===1&&data.wristModels?.[active[0]];
    return {views:wrist?blendViews(wrist,clamp(positions[active[0]],0,1)):views,points,
      recordedWristSurface:Boolean(wrist)};
  }
  function allModels(data){return [...new Set([...data.models,...Object.values(data.wristModels||{}).flat()])];}
  function vertices(model,target){
    const keys=Object.keys(model.controls),deltas=keys.map(k=>target[k].map((v,i)=>v-model.controls[k][i]));
    return model.points.map((p,i)=>{
      const out=p.slice();for(let k=0;k<keys.length;k++){out[0]+=model.weights[i][k]*deltas[k][0];out[1]+=model.weights[i][k]*deltas[k][1];}return out;
    });
  }
  function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s));return s;}
  function setup(){
    gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,antialias:true,preserveDrawingBuffer:true});
    if(!gl)throw new Error('WebGL unavailable');
    program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,'attribute vec2 point;attribute vec2 uv;varying vec2 tex;void main(){gl_Position=vec4(point,0.,1.);tex=uv;}'));
    gl.attachShader(program,shader(gl.FRAGMENT_SHADER,'precision mediump float;varying vec2 tex;uniform sampler2D picture;uniform float opacity;void main(){vec4 c=texture2D(picture,tex);gl_FragColor=vec4(c.rgb*c.a*opacity,c.a*opacity);}'));
    gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);
    for(const model of allModels(rig)){
      const image=model.image,texture=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,texture);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);model.textureGL=texture;
      model.vertexBuffer=gl.createBuffer();model.uvBuffer=gl.createBuffer();model.indexBuffer=gl.createBuffer();
      const [x,y,w,h]=rig.bounds;
      gl.bindBuffer(gl.ARRAY_BUFFER,model.uvBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(model.points.flatMap(p=>[(p[0]-x)/w,(p[1]-y)/h])),gl.STATIC_DRAW);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,model.indexBuffer);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(model.triangles.flat()),gl.STATIC_DRAW);
    }
  }
  function draw(values,amplitude=1,force=false){
    if(!Array.isArray(values)||values.length!==10||values.some(v=>!Number.isFinite(v)))return;
    last=values.slice();magnification=amplitude;
    if(!ready||mode!=='reference')return;
    const key=values.join(',')+':'+amplitude;if(!force&&key===signature)return;signature=key;
    const target=targetControls(rig,values,amplitude),[x,y,w,h]=rig.bounds;
    const scale=Math.min(canvas.width/w,canvas.height/h),dx=(canvas.width-w*scale)/2,dy=(canvas.height-h*scale)/2;
    gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);
    for(const [model,opacity] of [[target.views.a,1-target.views.fraction],[target.views.b,target.views.fraction]]){
      if(opacity<.00001)continue;
      const points=vertices(model,target.points),data=new Float32Array(points.flatMap(p=>[(dx+(p[0]-x)*scale)/canvas.width*2-1,1-(dy+(p[1]-y)*scale)/canvas.height*2]));
      gl.bindBuffer(gl.ARRAY_BUFFER,model.vertexBuffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.DYNAMIC_DRAW);
      const point=gl.getAttribLocation(program,'point');gl.enableVertexAttribArray(point);gl.vertexAttribPointer(point,2,gl.FLOAT,false,0,0);
      gl.bindBuffer(gl.ARRAY_BUFFER,model.uvBuffer);const uv=gl.getAttribLocation(program,'uv');gl.enableVertexAttribArray(uv);gl.vertexAttribPointer(uv,2,gl.FLOAT,false,0,0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,model.indexBuffer);gl.bindTexture(gl.TEXTURE_2D,model.textureGL);gl.uniform1f(gl.getUniformLocation(program,'opacity'),opacity);
      gl.drawElements(gl.TRIANGLES,model.triangles.length*3,gl.UNSIGNED_SHORT,0);
    }
  }
  function resize(){const rect=stage.getBoundingClientRect(),ratio=Math.min(root.devicePixelRatio||1,2);canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);draw(last,magnification,true);}
  function setMode(value){if(value==='model3d'&&!root.VFRobot3D?.isReady())return;mode=value==='model3d'?'model3d':'channels';wrap.hidden=true;stage.dataset.bodyView=mode;stage.querySelector('#body-model').setAttribute('aria-hidden',String(mode!=='channels'));root.VFRobot3D?.setVisible(mode==='model3d');
    stage.querySelectorAll('.body-view-switch button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));draw(last,magnification,true);}
  async function init(){
    stage=document.querySelector('.body-stage');if(!stage)return;
    const style=document.createElement('style');style.textContent='.body-stage{isolation:isolate}.robot-body-wrap{position:absolute;inset:0;z-index:1;background:#141b24}.robot-body-canvas{width:100%;height:100%;display:block}.body-stage[data-body-view="reference"]>svg{visibility:hidden}.body-view-switch{position:absolute;left:16px;top:16px;display:flex;gap:3px;z-index:4;background:rgba(16,23,32,.72);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.14);padding:4px;border-radius:9px}.body-view-switch button{font-size:12px;border:0;border-radius:6px;background:transparent;padding:5px 10px;min-height:28px;color:#b8c7d8}.body-view-switch button[aria-pressed="true"]{background:#2ea89d;color:#0a131a;font-weight:600}.body-stage .amplitude{z-index:4}.body-stage .unknown-action{z-index:5}';document.head.append(style);
    wrap=document.createElement('div');wrap.className='robot-body-wrap';canvas=document.createElement('canvas');canvas.className='robot-body-canvas';canvas.setAttribute('role','img');canvas.setAttribute('aria-label','这台机器人的实拍纹理关节模型，由动作轨驱动');wrap.append(canvas);stage.prepend(wrap);
    const switching=document.createElement('div');switching.className='body-view-switch';switching.setAttribute('aria-label','身体显示方式');
    for(const [value,label] of [['model3d','三维模型'],['channels','关节示意']]){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.mode=value;b.disabled=value==='model3d';b.addEventListener('click',()=>setMode(value));switching.append(b);}stage.append(switching);
    setMode('channels');
    // The current display exclusively uses the volumetric GLB and its bones.
    // Do not load or initialize the earlier photographic deformation renderer.
  }
  const api={blendViews,targetControls,vertices,allModels,draw,setMode,isReady:()=>ready,mode:()=>mode};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else{root.VFRobotBody=api;if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();}
})(globalThis);
