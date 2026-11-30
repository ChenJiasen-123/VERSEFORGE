/* Original robot reference pixels + parameter-driven texture mesh.
 * This is a visual reference, not a calibrated robot or measured video replay.
 * HAL channel meanings are the same as the existing SDK SVG renderer. */
(function (root) {
  'use strict';
  const CROP = Object.freeze({x: 170, y: 235, width: 390, height: 540});
  const DEFAULT_NEUTRAL = [.5,.5,.5,.5,.5,.5,.5,.5,.2,.2,.5,.5,.2,.5,0,.2,.2,.5,0,.2,.5,.2,.5,.2,0,0,.5,.5,.5,.5,.5,.5];
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const MOUTH = Object.freeze({left:328, right:416, centerY:557, sourceHalfGap:5});
  const smooth = x => {x=clamp(x,0,1);return x*x*(3-2*x);};

  function mouthOpening(p,neutral) {
    // The photograph already contains an open mouth. Zero jaw must close that
    // photographed aperture, rather than merely stopping further stretching.
    const jaw=(Math.max(0,p[24]-neutral[24])+Math.max(0,p[25]-neutral[25]))/2;
    const upper=(p[12]-neutral[12]+p[13]-neutral[13]+p[15]-neutral[15])/3;
    const lower=(p[16]-neutral[16]+p[17]-neutral[17]+p[19]-neutral[19])/3;
    return clamp(jaw*34+Math.max(0,upper+lower)*10,0,25);
  }

  function closeReferenceMouth(x,y,p,neutral) {
    if(x<=MOUTH.left||x>=MOUTH.right)return y;
    const edge=smooth((x-MOUTH.left)/12)*smooth((MOUTH.right-x)/12);
    const center=MOUTH.centerY,half=MOUTH.sourceHalfGap;
    const gap=mouthOpening(p,neutral)/2;
    const offset=y-center,distance=Math.abs(offset);
    if(distance<=half)return center+offset*(gap/half*edge+1-edge);
    // Bring both lips together while tapering into the surrounding skin. The
    // interior strip becomes zero-area at rest: its teeth pixels cannot remain.
    const fade=1-smooth((distance-half)/27);
    return y+Math.sign(offset)*(gap-half)*fade*edge;
  }

  function deformationControls(p, neutral) {
    const d = i => p[i] - neutral[i];
    const controls = [];
    const add = (x,y,dx,dy,rx,ry) => controls.push({x,y,dx,dy,rx,ry});
    // Robot right appears on the viewer's left; preserve SDK paired-eye signs.
    add(278,411,0,-d(0)*27,29,22); add(334,414,0,-d(2)*23,24,21);
    add(451,411,0,-d(1)*27,29,22); add(402,414,0,-d(3)*23,24,21);
    add(310,445,d(4)*16,-d(6)*12,12,9);
    add(427,445,-d(5)*16,-d(6)*12,12,9);
    const rightClose = clamp(d(8)/.8, -.2, 1), leftClose = clamp(d(9)/.8, -.2, 1);
    add(309,434,0,rightClose*10,24,5.5);
    add(309,455,0,-rightClose*7-d(10)*10,24,5.5);
    add(428,434,0,leftClose*10,24,5.5);
    add(428,455,0,-leftClose*7-d(11)*10,24,5.5);
    // Per-side lip shape; the aperture itself is handled by closeReferenceMouth.
    add(345,549,0,-d(12)*13,13,8); add(370,548,0,-d(13)*15-d(14)*3,14,7);
    add(395,549,0,-d(15)*13,13,8);
    add(345,566,0,d(16)*13,13,8); add(370,567,0,d(17)*15+d(18)*4,14,7);
    add(395,566,0,d(19)*13,13,8);
    add(333,556,-d(21)*13,-d(20)*17,16,13);
    add(410,556,d(23)*13,-d(22)*17,16,13);
    const jawR = Math.max(0,d(24)), jawL = Math.max(0,d(25));
    add(367,607,0,(jawR+jawL)*17,77,29);
    return controls;
  }

  function deformPoint(x,y,p,neutral,controls) {
    const closedY=closeReferenceMouth(x,y,p,neutral);
    let dx=0,dy=0;
    for (const c of controls) {
      if (!c.dx && !c.dy) continue;
      const sx=(x-c.x)/c.rx,sy=(y-c.y)/c.ry;
      const weight=Math.exp(-.5*(sx*sx+sy*sy));
      dx+=c.dx*weight;dy+=c.dy*weight;
    }
    const headWeight=Math.exp(-.5*(((x-365)/132)**2+((y-449)/171)**2)) * clamp((690-y)/65,0,1);
    const yaw=p[28]-neutral[28],roll=((p[26]-neutral[26])-(p[27]-neutral[27]))*.18;
    const pitch=((p[26]-neutral[26])+(p[27]-neutral[27]))*17;
    const vx=x-365,vy=y-618;
    dx+=(Math.cos(roll)*vx-Math.sin(roll)*vy-vx+yaw*34)*headWeight;
    dy+=(Math.sin(roll)*vx+Math.cos(roll)*vy-vy+pitch)*headWeight;
    return [x+dx,closedY+dy];
  }

  // Pure helpers are exposed for renderer tests, without a DOM or GPU.
  if (typeof module==='object' && module.exports) {
    module.exports={deformationControls,deformPoint,closeReferenceMouth,mouthOpening,MOUTH,CROP,DEFAULT_NEUTRAL};
    return;
  }
  if (!root.document) return;
  let neutral=DEFAULT_NEUTRAL.slice(),positions=neutral.slice(),signature='';
  let mode='reference',imageReady=false,canvas,stage,wrap,context,gl,renderer,observer;
  const image=new Image();

  function shader(type,source) {
    const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);
    if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }

  function initializeGL() {
    gl=canvas.getContext('webgl',{alpha:false,antialias:true,premultipliedAlpha:false});
    if (!gl) return null;
    const program=gl.createProgram();
    gl.attachShader(program,shader(gl.VERTEX_SHADER,'attribute vec2 point;attribute vec2 uv;varying vec2 tex;void main(){gl_Position=vec4(point,0.,1.);tex=uv;}'));
    gl.attachShader(program,shader(gl.FRAGMENT_SHADER,'precision mediump float;varying vec2 tex;uniform sampler2D picture;void main(){gl_FragColor=texture2D(picture,tex);}'));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const mesh=makeMesh(64,80);
    const uv=new Float32Array(mesh.points.flatMap(([x,y])=>[x/image.naturalWidth,y/image.naturalHeight]));
    const uvBuffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,uvBuffer);gl.bufferData(gl.ARRAY_BUFFER,uv,gl.STATIC_DRAW);
    const tex=gl.getAttribLocation(program,'uv');gl.enableVertexAttribArray(tex);gl.vertexAttribPointer(tex,2,gl.FLOAT,false,0,0);
    const vertices=gl.createBuffer(),point=gl.getAttribLocation(program,'point');
    gl.bindBuffer(gl.ARRAY_BUFFER,vertices);gl.bufferData(gl.ARRAY_BUFFER,mesh.points.length*8,gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(point);gl.vertexAttribPointer(point,2,gl.FLOAT,false,0,0);
    const index=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,index);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(mesh.triangles.flat()),gl.STATIC_DRAW);
    const texture=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
    return function renderGL(controls) {
      const viewport=fitViewport();
      gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.576,.58,.56,1);gl.clear(gl.COLOR_BUFFER_BIT);
      const data=new Float32Array(mesh.points.length*2);
      mesh.points.forEach(([x,y],i)=>{
        const [px,py]=deformPoint(x,y,positions,neutral,controls);
        data[i*2]=(viewport.x+(px-CROP.x)*viewport.scale)/canvas.width*2-1;
        data[i*2+1]=1-(viewport.y+(py-CROP.y)*viewport.scale)/canvas.height*2;
      });
      gl.bindBuffer(gl.ARRAY_BUFFER,vertices);gl.bufferSubData(gl.ARRAY_BUFFER,0,data);
      gl.drawElements(gl.TRIANGLES,mesh.triangles.length*3,gl.UNSIGNED_SHORT,0);
    };
  }

  function makeMesh(cols,rows) {
    const points=[],triangles=[];
    const xs=[...new Set([...Array.from({length:cols+1},(_,i)=>CROP.x+CROP.width*i/cols),328,340,352,364,376,388,404,416])].sort((a,b)=>a-b);
    const ys=[...new Set([...Array.from({length:rows+1},(_,i)=>CROP.y+CROP.height*i/rows),552,553,555,557,559,561,562])].sort((a,b)=>a-b);
    for(const y of ys)for(const x of xs)points.push([x,y]);
    for(let y=0;y<ys.length-1;y++)for(let x=0;x<xs.length-1;x++){
      const a=y*xs.length+x,b=a+1,c=a+xs.length,d=c+1;
      triangles.push([a,b,c],[b,d,c]);
    }
    return {points,triangles};
  }

  function fitViewport() {
    const scale=Math.min(canvas.width/CROP.width,canvas.height/CROP.height);
    return {scale,x:(canvas.width-CROP.width*scale)/2,y:(canvas.height-CROP.height*scale)/2};
  }

  function initialize2D() {
    // Low-resolution fallback uses the same texture and deformation equations.
    context=canvas.getContext('2d');
    const mesh=makeMesh(26,36);
    return function render2D(controls) {
      const view=fitViewport();context.setTransform(1,0,0,1,0,0);context.fillStyle='#93948f';context.fillRect(0,0,canvas.width,canvas.height);
      const points=mesh.points.map(([x,y])=>{const q=deformPoint(x,y,positions,neutral,controls);return [view.x+(q[0]-CROP.x)*view.scale,view.y+(q[1]-CROP.y)*view.scale];});
      for(const tri of mesh.triangles){
        const [a,b,c]=tri.map(i=>mesh.points[i]),[u,v,w]=tri.map(i=>points[i]);
        const den=a[0]*(b[1]-c[1])+b[0]*(c[1]-a[1])+c[0]*(a[1]-b[1]);
        const aa=(u[0]*(b[1]-c[1])+v[0]*(c[1]-a[1])+w[0]*(a[1]-b[1]))/den;
        const cc=(u[0]*(c[0]-b[0])+v[0]*(a[0]-c[0])+w[0]*(b[0]-a[0]))/den;
        const ee=(u[0]*(b[0]*c[1]-c[0]*b[1])+v[0]*(c[0]*a[1]-a[0]*c[1])+w[0]*(a[0]*b[1]-b[0]*a[1]))/den;
        const bb=(u[1]*(b[1]-c[1])+v[1]*(c[1]-a[1])+w[1]*(a[1]-b[1]))/den;
        const dd=(u[1]*(c[0]-b[0])+v[1]*(a[0]-c[0])+w[1]*(b[0]-a[0]))/den;
        const ff=(u[1]*(b[0]*c[1]-c[0]*b[1])+v[1]*(c[0]*a[1]-a[0]*c[1])+w[1]*(a[0]*b[1]-b[0]*a[1]))/den;
        context.save();context.beginPath();context.moveTo(...u);context.lineTo(...v);context.lineTo(...w);context.closePath();context.clip();
        context.setTransform(aa,bb,cc,dd,ee,ff);context.drawImage(image,0,0);context.restore();
      }
    };
  }

  function draw(values,force=false) {
    if (!Array.isArray(values) || values.length!==32 || values.some(v=>!Number.isFinite(v))) return;
    const next=values.map(v=>clamp(v,0,1));
    const key=next.map(v=>v.toFixed(5)).join(',');
    if (!force && key===signature) return;
    positions=next;signature=key;
    if (imageReady && renderer && mode==='reference') renderer(deformationControls(positions,neutral));
  }

  function resize() {
    const box=stage.getBoundingClientRect(),ratio=Math.min(root.devicePixelRatio||1,2);
    canvas.width=Math.max(2,Math.round(box.width*ratio));canvas.height=Math.max(2,Math.round(box.height*ratio));
    draw(positions,true);
  }

  function setMode(value) {
    mode=value==='channels'?'channels':'reference';stage.dataset.robotView=mode;
    wrap.hidden=mode!=='reference';
    stage.querySelectorAll('.robot-view-switch button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
    const svg=stage.querySelector('svg#face');if(svg)svg.setAttribute('aria-hidden',String(mode==='reference'));
    draw(positions,true);
  }

  function init() {
    stage=document.querySelector('.face-stage');if(!stage)return;
    const style=document.createElement('style');style.textContent=`
.face-stage{isolation:isolate}.robot-photo-wrap{position:absolute;inset:0;background:#93948f;z-index:1}.robot-photo-canvas{width:100%;height:100%;display:block}.face-stage[data-robot-view="reference"]>svg#face{visibility:hidden}.robot-view-switch{position:absolute;top:10px;left:10px;z-index:4;display:flex;gap:2px;padding:3px;border:1px solid #ffffff40;background:#ffffffcf;backdrop-filter:blur(8px);border-radius:9px}.robot-view-switch button{min-height:28px;padding:4px 9px;font-size:11px;border:0;background:transparent;color:#334256;border-radius:6px}.robot-view-switch button[aria-pressed="true"]{background:#344b59;color:white}.robot-photo-note{position:absolute;bottom:8px;left:10px;right:10px;z-index:3;padding:5px 8px;font-size:10px;line-height:1.45;color:#fff;background:#26313bd6;border-radius:5px;pointer-events:none}.face-stage[data-robot-view="channels"] .robot-photo-note{color:#334256;background:#ffffffdf}`;
    document.head.append(style);
    wrap=document.createElement('div');wrap.className='robot-photo-wrap';
    canvas=document.createElement('canvas');canvas.className='robot-photo-canvas';canvas.setAttribute('role','img');canvas.setAttribute('aria-label','实机参考纹理随节目32路目标通道变形，非标定物理仿真');wrap.append(canvas);stage.prepend(wrap);
    const switching=document.createElement('div');switching.className='robot-view-switch';switching.setAttribute('aria-label','面部显示方式');
    for(const [value,label] of [['reference','实机外观'],['channels','通道示意']]){
      const button=document.createElement('button');button.type='button';button.dataset.mode=value;button.textContent=label;button.addEventListener('click',()=>setMode(value));switching.append(button);
    }
    const note=document.createElement('div');note.className='robot-photo-note';note.textContent='实机参考纹理 · 参数驱动示意，非标定仿真／实测视频';
    stage.append(switching,note);setMode('reference');
    image.onload=()=>{
      imageReady=true;
      try{renderer=initializeGL();}catch(error){gl=null;}
      if(!renderer){
        // A canvas cannot switch from a failed WebGL context to 2D; replace it.
        const replacement=canvas.cloneNode();canvas.replaceWith(replacement);canvas=replacement;
        renderer=initialize2D();
      }
      canvas.dataset.engine=gl?'webgl-mesh':'canvas-mesh';resize();
    };
    image.onerror=()=>{note.textContent='实机参考图未加载，已切换 SDK 通道示意';setMode('channels');};
    image.src='/robot-reference.jpg';
    if(root.ResizeObserver){observer=new ResizeObserver(resize);observer.observe(stage);}else root.addEventListener('resize',resize);
  }
  root.VFRobotFace={draw,setMode,setNeutral(values){if(Array.isArray(values)&&values.length===32){neutral=values.slice();signature='';draw(positions,true);}},
    isReady(){return imageReady&&!!renderer;},mode(){return mode;}};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})(typeof window!=='undefined'?window:globalThis);
