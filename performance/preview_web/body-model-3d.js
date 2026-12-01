import * as THREE from './vendor/three.module.js';
import { GLTFExporter } from './vendor/GLTFExporter.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { buildAnatomicalHand } from './hand-surface.js';

const rig=window.VFBodyRig3D,C=rig.config;
let stage,wrap,renderer,scene,camera,actor,skin,skeleton,waist,neck,bones=[],armBones={},eyeBones={},visible=false,ready=false,last=Array(10).fill(.5),manual=false,gaze={rightYaw:0,leftYaw:0,pitch:0},gazeInputs=[],gazeSweepEpoch=0;
let poseInputs=[],keys=[],lastKey='',previewEpoch=0,orbitControls,loadedAsset=false,fittedFace,handTemplates,faceTexture=null,faceFocus=false,handFocus=null,inspectionLight;
const materials={
  white:new THREE.MeshPhysicalMaterial({name:'PearlWhiteShell',color:'#eff2f5',roughness:.16,metalness:.04,clearcoat:.88,clearcoatRoughness:.09,envMapIntensity:.95}),
  black:new THREE.MeshStandardMaterial({name:'MechanicalJoint',color:'#1c2226',roughness:.44,metalness:.24}),
  steel:new THREE.MeshStandardMaterial({name:'BrushedMetal',color:'#a2abad',metalness:.78,roughness:.25}),
  cranium:new THREE.MeshPhysicalMaterial({name:'CraniumShell',color:'#e0d5c3',roughness:.30,metalness:.02,clearcoat:.35,clearcoatRoughness:.22}),
  skin:new THREE.MeshStandardMaterial({color:'#ddb4a2',roughness:.62}),
  palm:new THREE.MeshPhysicalMaterial({name:'HandShell',color:'#eceff2',roughness:.22,metalness:.04,clearcoat:.72,clearcoatRoughness:.14})
};

function bone(name,parent,position=[0,0,0]){const b=new THREE.Bone();b.name=name;b.position.fromArray(position);parent.add(b);bones.push(b);return b;}
function mesh(parent,geometry,material,position=[0,0,0],scale=[1,1,1]){const m=new THREE.Mesh(geometry,material);m.position.fromArray(position);m.scale.fromArray(scale);parent.add(m);return m;}
function ellipsoid(parent,position,scale,material=materials.white){return mesh(parent,new THREE.SphereGeometry(1,28,20),material,position,scale);}
function link(parent,length,top,bottom,offset=0,material=materials.white){return mesh(parent,new THREE.CylinderGeometry(top,bottom,length,24,1),material,[0,-length/2-offset,0]);}
function ring(parent,position,radius,width,material=materials.steel){const m=mesh(parent,new THREE.TorusGeometry(radius,width,8,32),material,position);m.rotation.x=Math.PI/2;return m;}
function profileShell(parent,profile,position=[0,0,0],material=materials.white){
  const curve=new THREE.CatmullRomCurve3(profile.map(([y,x,z])=>new THREE.Vector3(x,y,z)),false,'catmullrom',.25);
  const vertices=[],indices=[],segments=48,levels=48;
  for(let j=0;j<=levels;j++){
    const p=curve.getPoint(j/levels);
    for(let i=0;i<=segments;i++){
      const a=i/segments*Math.PI*2;vertices.push(Math.cos(a)*p.x,p.y,Math.sin(a)*p.z);
      if(j&&i<segments){const n=j*(segments+1)+i,b=n-segments-1;indices.push(b,n,b+1,b+1,n,n+1);}
    }
  }
  for(const [row,flip] of [[0,false],[levels,true]]){const center=vertices.length/3;vertices.push(0,profile[row===0?0:profile.length-1][0],0);for(let i=0;i<segments;i++){const a=row*(segments+1)+i,b=a+1;indices.push(center,...(flip?[b,a]:[a,b]));}}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));g.setIndex(indices);g.computeVertexNormals();return mesh(parent,g,material,position);
}
function seam(parent,points,radius=.0018,material=materials.black){const path=new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(...p)),false,'catmullrom',.35);return mesh(parent,new THREE.TubeGeometry(path,64,radius,6,false),material);}
function torsoShell(parent){
  const profile=[[0,.216,.134],[.06,.182,.122],[.15,.170,.124],[.25,.192,.138],[.36,.244,.158],[.48,.306,.168],[.60,.334,.148],[.72,.314,.124],[.817,.252,.098]];
  const curve=new THREE.CatmullRomCurve3(profile.map(([y,x,z])=>new THREE.Vector3(x,y,z)),false,'catmullrom',.35);
  const levels=Array.from({length:65},(_,i)=>{const p=curve.getPoint(i/64);return [p.y,p.x,p.z];});
  const bust=(x,y)=>{
    const vertical=Math.exp(-(((y-.535)/.108)**2));
    const lobes=Math.exp(-(((x-.128)/.092)**2))+Math.exp(-(((x+.128)/.092)**2));
    const valley=.010*Math.exp(-(((y-.53)/.10)**2)-(x/.036)**2);
    return Math.max(0,.064*vertical*lobes-valley);
  };
  const vertices=[],uv=[],index=[],segments=64;
  for(let j=0;j<levels.length;j++)for(let i=0;i<=segments;i++){
    const [y,rx,rz]=levels[j],a=i/segments*Math.PI*2,x=Math.cos(a)*rx;
    const front=Math.max(0,Math.sin(a));
    vertices.push(x,y,Math.sin(a)*rz+bust(x,y)*front);uv.push(i/segments,j/(levels.length-1));
    if(j&&i<segments){const n=j*(segments+1)+i,p=n-segments-1;index.push(p,n,p+1,p+1,n,n+1);}
  }
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.setIndex(index);g.computeVertexNormals();mesh(parent,g,materials.white);
  const sampleLevel=y=>levels.reduce((a,b)=>Math.abs(b[0]-y)<Math.abs(a[0]-y)?b:a);
  const frontZ=(x,y)=>{const p=sampleLevel(y),f=Math.sqrt(Math.max(.01,1-(x/p[1])**2));return p[2]*f+bust(x,y)*f;};
  for(const sign of [-1,1]){
    // Crisp curved under-bust black seam sweeping up into the underarm.
    const edge=[[.322,.69],[.292,.595],[.250,.502],[.198,.466],[.136,.458],[.078,.468],[.036,.486]].map(([x,y])=>[sign*x,y,frontZ(sign*x,y)+.0018]);
    seam(parent,edge,.0022,materials.black);
    // Sleek flush recessed waist flank lattice vents on +/-X sides (Three.js theta=+/-PI/2).
    const ventH=.21,ventY=.175;
    const lp=sampleLevel(ventY),rx=lp[1];
    const vent=mesh(parent,new THREE.CylinderGeometry(.168,.182,ventH,16,1,false,sign>0?Math.PI/2-.38:-Math.PI/2-.38,.76),materials.black,[0,ventY,0]);
    vent.scale.set(1.015,1,.74);
    for(const [p0,p1] of [
      [[rx*.99,.075,.040],[rx*.96,.275,-.030]],
      [[rx*.96,.075,-.035],[rx*.99,.275,.045]],
      [[rx*1.005,.155,.048],[rx*.98,.265,.005]],
      [[rx*.98,.085,.005],[rx*1.005,.185,-.042]]
    ]){
      const pts=[p0,p1].map(([x,y,z])=>[sign*x,y,z]);
      seam(parent,pts,.0052,materials.white);
    }
    const bezelTop=[[.176,.282,.042],[.184,.282,0],[.176,.282,-.042]].map(([x,y,z])=>[sign*x,y,z]);
    const bezelBot=[[.178,.068,.045],[.188,.068,0],[.178,.068,-.045]].map(([x,y,z])=>[sign*x,y,z]);
    seam(parent,bezelTop,.0024,materials.black);seam(parent,bezelBot,.0024,materials.black);
  }
  profileShell(parent,[[-.022,.226,.138],[.028,.218,.134]]);
  const beltTop=Array.from({length:65},(_,i)=>{const a=i/64*Math.PI*2;return [Math.cos(a)*.220,.028,Math.sin(a)*.136];});
  const beltBot=Array.from({length:65},(_,i)=>{const a=i/64*Math.PI*2;return [Math.cos(a)*.228,-.022,Math.sin(a)*.140];});
  seam(parent,beltTop,.0018,materials.black);seam(parent,beltBot,.0018,materials.black);
  for(const dx of [-.11,-.04,.04,.11])ellipsoid(parent,[dx,.004,frontZ(dx,.004)+.004],[.0038,.0038,.002],materials.black);
  // Raised flared collar with crisp U-shaped front opening.
  const collarPoints=[],collarIndices=[];
  for(let row=0;row<=14;row++)for(let i=0;i<=64;i++){
    const t=row/14,a=i/64*Math.PI*2,front=Math.max(0,Math.sin(a));
    collarPoints.push(Math.cos(a)*(.098+(.252-.098)*(1-t)**2.8),.817+.185*t-.125*t*front**10,Math.sin(a)*(.098*(1-t)+.080*t));
    if(row&&i<64){const n=row*65+i,b=n-65;collarIndices.push(b,n,b+1,b+1,n,n+1);}
  }
  const collar=new THREE.BufferGeometry();collar.setAttribute('position',new THREE.Float32BufferAttribute(collarPoints,3));collar.setIndex(collarIndices);collar.computeVertexNormals();
  const collarMat=materials.white.clone();collarMat.side=THREE.DoubleSide;mesh(parent,collar,collarMat);
}
function headMesh(parent){
  if(fittedFace){
    const skinMaterial=new THREE.MeshPhysicalMaterial({name:'SculptedSilicone',color:faceTexture?'#ffffff':'#d8ae9d',map:faceTexture||null,roughness:.58,clearcoat:.06,clearcoatRoughness:.62,envMapIntensity:.38,side:THREE.DoubleSide});
    skinMaterial.shadowSide=THREE.FrontSide;
    const lipMaterial=new THREE.MeshPhysicalMaterial({name:'SculptedLips',color:'#ffffff',map:faceTexture||null,vertexColors:!faceTexture,roughness:.48,clearcoat:.12,clearcoatRoughness:.45,envMapIntensity:.38,side:THREE.DoubleSide});
    const cavityMaterial=new THREE.MeshStandardMaterial({name:'NasalCavity',color:'#ffffff',vertexColors:true,roughness:1,side:THREE.DoubleSide});
    const earMaterial=new THREE.MeshPhysicalMaterial({name:'SculptedEar',color:'#e4baa8',roughness:.58,clearcoat:.06,clearcoatRoughness:.60,envMapIntensity:.38,side:THREE.DoubleSide});
    const parts=[['head',fittedFace.head,skinMaterial],['lips',fittedFace.lips,lipMaterial],...fittedFace.nostrils.map((p,i)=>['nostril'+i,p,cavityMaterial]),...fittedFace.ears.map((p,i)=>['ear'+i,p,earMaterial])];
    for(const [name,part,material] of parts){
      const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(part.points.flat(),3));g.setAttribute('uv',new THREE.Float32BufferAttribute(part.uv.flat(),2));if(part.colors&&material.vertexColors)g.setAttribute('color',new THREE.Float32BufferAttribute(part.colors.flat(),3));g.setIndex(part.triangles.flat());g.computeVertexNormals();const m=mesh(parent,g,material);m.name='fitted_'+name;
    }
    // Rigid cream rear cranium shell cap (visible from 3/4 and side views behind the silicone mask).
    const cap=mesh(parent,new THREE.SphereGeometry(1,36,24,Math.PI*1.04,Math.PI*.92,Math.PI*.04,Math.PI*.78),materials.cranium,[.014,.212,-.056],[.167,.216,.178]);
    cap.name='rear_cranium_shell';
    for(let ei=0;ei<fittedFace.eyes.length;ei++){
      const eye=fittedFace.eyes[ei],side=ei===0?'right':'left';
      const eyeBone=bone('eye_'+side,parent,eye.center);
      eyeBones[side]=eyeBone;
      ellipsoid(eyeBone,[0,0,0],eye.radius,new THREE.MeshPhysicalMaterial({name:'RecordedSclera',color:'#e4e0dc',roughness:.22,clearcoat:.9,clearcoatRoughness:.06}));
      const eyeCap=(radius,offset,material,name)=>{
        const vertices=[],indices=[],colors=[],segments=96,rings=name==='iris'?32:8;
        const pigment=new THREE.Color('#2d1e1b'),lightPigment=new THREE.Color('#5a3f37'),limbus=new THREE.Color('#120c0c');
        const point=(rho,a)=>{
          const rx=radius,ry=radius*eye.iris_radii[1]/eye.iris_radii[0],angle=eye.iris_angle;
          const dx=Math.cos(a)*rx*rho,dy=Math.sin(a)*ry*rho;
          const x=eye.iris[0]+dx*Math.cos(angle)-dy*Math.sin(angle),y=eye.iris[1]+dx*Math.sin(angle)+dy*Math.cos(angle);
          const q=1-((x-eye.center[0])/eye.radius[0])**2-((y-eye.center[1])/eye.radius[1])**2;
          vertices.push(x-eye.center[0],y-eye.center[1],eye.radius[2]*Math.sqrt(Math.max(.001,q))+offset);
          if(name==='iris'){
            const fiber=(Math.sin(a*79+2*Math.sin(a*13)+rho*5)+Math.sin(a*137-rho*8))*.25+.5;
            const color=pigment.clone().lerp(lightPigment,.18+.45*fiber);
            color.lerp(limbus,Math.max(0,(rho-.82)/.18)*.88);
            color.multiplyScalar(1-.22*Math.exp(-(((rho-.51)/.055)**2)));colors.push(color.r,color.g,color.b);
          }
        };
        point(0,0);
        for(let r=1;r<=rings;r++)for(let j=0;j<=segments;j++){
          point(r/rings,j/segments*Math.PI*2);
          if(j<segments){const n=1+(r-1)*(segments+1)+j;if(r===1)indices.push(0,n,n+1);else{const p=n-segments-1;indices.push(p,n,p+1,p+1,n,n+1);}}
        }
        const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));if(colors.length)g.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));g.setIndex(indices);g.computeVertexNormals();const m=mesh(eyeBone,g,material);m.name=name;
      };
      eyeCap(eye.iris_radius*1.04,.0002,new THREE.MeshPhysicalMaterial({name:'MeasuredIris',color:'#ffffff',vertexColors:true,roughness:.24,specularIntensity:.5,envMapIntensity:.5,clearcoat:1,clearcoatRoughness:.03,side:THREE.DoubleSide}),'iris');
      eyeCap(eye.iris_radius*.44,.0004,new THREE.MeshPhysicalMaterial({name:'RecordedPupil',color:'#0c0808',roughness:.15,specularIntensity:.6,envMapIntensity:.5,clearcoat:1,clearcoatRoughness:.03}),'pupil');
    }
    const mouth=fittedFace.mouth_inner,center=new THREE.Vector3();mouth.forEach(p=>center.add(new THREE.Vector3(...p)));center.divideScalar(mouth.length);center.z-=.012;
    const vertices=center.toArray(),indices=[];mouth.forEach((p,i)=>{vertices.push(p[0],p[1],p[2]-.004);indices.push(0,i+1,(i+1)%mouth.length+1);});
    const mouthGeometry=new THREE.BufferGeometry();mouthGeometry.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));mouthGeometry.setIndex(indices);mouthGeometry.computeVertexNormals();mesh(parent,mouthGeometry,new THREE.MeshStandardMaterial({color:'#5a3c38',roughness:.9,side:THREE.DoubleSide}));
    link(parent,.12,.056,.042,-.01,materials.black);for(let i=0;i<3;i++)ring(parent,[0,i*.028,0],.045,.0055);
    mesh(parent,new THREE.BoxGeometry(.078,.052,.066),materials.black,[0,-.014,.012]);
    mesh(parent,new THREE.TorusGeometry(.024,.0032,8,32),materials.steel,[0,-.012,.048]);
    for(const x of [-.028,.028])for(const y of [-.030,.008])ellipsoid(parent,[x,y,.047],[.0036,.0036,.002],materials.steel);
    return;
  }
  throw new Error('Sculpted facial geometry is required');
}
function buildActor(){
  actor=new THREE.Group();actor.name='RecordedRobot_Native10';actor.userData={modelRevision:'bionic-textured-v19',handGeometry:{topology:'Continuous anatomical surface including finger webs',source:'MIT WebXR input assets, fitted to recorded robot proportions',scope:'Approximate morphology and fixed rest posture; no independent finger actuators'},surface:'Baked de-lit silicone face albedo + glossy pearl-white lacquer body',shapeReference:'User recordings (v0/v1/v2) + robot_shape_observations.json',kneeCenterY:-.09,faceGeometry:fittedFace?{vertices:fittedFace.head.points.length,triangles:fittedFace.head.triangles.length,noseDepthOverCheek:fittedFace.nose_depth_over_cheek,eyeSockets:fittedFace.eyes.length,nostrils:fittedFace.nostrils.length,volumetricLips:true,depthBasis:fittedFace.depth_basis,multiviewFit:fittedFace.multiview_fit}:null,rigConfig:{...C},channels:['left_1','left_2','left_3','left_4','neck_yaw','waist','right_1','right_2','right_3','right_4'],rangeBasis:'SDK endpoint spans; proportions from frontal recordings',calibrationScope:'Depth, mechanical linkage and combined poses are estimates',units:'arbitrary model units'};
  actor.userData.previewLighting={elevation:40,key:1.65,fill:0.95,environment:0.60,shadowMapSize:2048};
  const base=bone('base_fixed',actor);waist=bone('waist',base,[0,C.waistHeight,0]);
  torsoShell(waist);
  profileShell(base,[[.68,.038,.11],[.74,.185,.152],[.85,.282,.172],[.96,.256,.152],[1.045,.220,.135]]);
  for(const sign of [-1,1]){
    profileShell(base,[[-.015,.084,.090],[.08,.092,.096],[.30,.118,.120],[.55,.138,.140],[.78,.145,.144],[.90,.118,.130],[1.00,.06,.098]],[sign*.152,0,-.004]);
    ellipsoid(base,[sign*.152,-.09,.015],[.090,.106,.078],materials.black);
    ellipsoid(base,[sign*.152,-.09,.081],[.072,.088,.018]);
    profileShell(base,[[-.35,.076,.073],[-.20,.081,.082]],[sign*.152,0,0]);
    seam(base,[[sign*.276,.78,.075],[sign*.224,.69,.124],[sign*.174,.58,.138],[sign*.116,.46,.126]],.0014,materials.black);
  }
  neck=bone('neck_yaw',waist,[-.014,1.075,0]);headMesh(neck);
  for(const [side,sign] of [['left',1],['right',-1]]){
    const shoulder=bone(side+'_1',waist,[sign*C.shoulderHalfSpan,C.shoulderHeight,0]);
    // Sleek contoured deltoid cap blended smoothly toward the torso.
    mesh(shoulder,new THREE.SphereGeometry(1,32,20,0,Math.PI*2,0,Math.PI*.54),materials.white,[-sign*.024,.024,0],[.094,.082,.084]);
    const rim=ring(shoulder,[-sign*.014,-.006,0],.082,.0028,materials.black);rim.scale.z=.88;
    const axial=bone(side+'_2',shoulder);link(axial,C.upperLength-.065,.074,.058,.010);
    const elbow=bone(side+'_3',axial,[0,-C.upperLength,0]);
    ellipsoid(elbow,[0,.018,0],[.058,.076,.056],materials.black);
    // Sculpted forearm shell with subtle outer elbow wrap & round dark pivot cap.
    link(elbow,C.forearmLength-.07,.068,.043,.042);
    ellipsoid(elbow,[sign*.022,-.018,0],[.046,.064,.044],materials.white);
    const pivot=mesh(elbow,new THREE.CylinderGeometry(.016,.016,.014,20),materials.black,[sign*.063,-.022,0]);pivot.rotation.z=Math.PI/2;
    ring(elbow,[0,-C.forearmLength+.018,0],.042,.0055,materials.black);
    const wrist=bone(side+'_4',elbow,[0,-C.forearmLength,0]);buildAnatomicalHand(wrist,sign,handTemplates[side],C.palmBindDeg);
    armBones[side]={shoulder,axial,elbow,wrist};
  }
  applyPose(Array(10).fill(.5));scene.add(actor);actor.updateMatrixWorld(true);
  // Rigid shells bind 100% to their motor bone. This produces a real glTF skin
  // and editable bone hierarchy, while retaining the robot's hard surfaces.
  const source=[];actor.traverse(o=>{if(o.isMesh)source.push(o);});
  const positions=[],normals=[],uvs=[],colors=[],skinIndex=[],skinWeight=[],indices=[],groups=[],mats=[];let offset=0;
  for(const part of source){
    let parent=part.parent;while(parent&&!parent.isBone)parent=parent.parent;
    const boneIndex=bones.indexOf(parent),g=part.geometry.clone().applyMatrix4(part.matrixWorld).toNonIndexed(),p=g.attributes.position,n=g.attributes.normal,uv=g.attributes.uv,color=g.attributes.color;
    for(let i=0;i<p.count;i+=3){
      const selected=part.material;
      let material=mats.indexOf(selected);if(material<0){material=mats.length;mats.push(selected);}
      const start=indices.length;
      for(let j=0;j<3;j++){
        const k=i+j,point=new THREE.Vector3(p.getX(k),p.getY(k),p.getZ(k));positions.push(point.x,point.y,point.z);normals.push(n.getX(k),n.getY(k),n.getZ(k));
        uvs.push(uv?uv.getX(k):0,uv?uv.getY(k):0);
        colors.push(color?color.getX(k):1,color?color.getY(k):1,color?color.getZ(k):1);
        skinIndex.push(boneIndex,0,0,0);skinWeight.push(1,0,0,0);indices.push(offset++);
      }
      const previous=groups.at(-1);if(previous&&previous[2]===material&&previous[0]+previous[1]===start)previous[1]+=3;else groups.push([start,3,material]);
    }
    part.removeFromParent();g.dispose();
  }
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));geometry.setAttribute('normal',new THREE.Float32BufferAttribute(normals,3));geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(skinIndex,4));geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(skinWeight,4));geometry.setIndex(indices);groups.forEach(g=>geometry.addGroup(...g));
  skeleton=new THREE.Skeleton(bones);skin=new THREE.SkinnedMesh(geometry,mats);skin.name='RobotShell_Skinned';skin.frustumCulled=false;skin.castShadow=true;skin.receiveShadow=true;actor.add(skin);skin.bind(skeleton);actor.updateMatrixWorld(true);
}
function applyGaze(rightYaw=gaze.rightYaw,leftYaw=gaze.leftYaw,pitch=gaze.pitch){
  const clampRad=(v,m)=>Math.max(-m,Math.min(m,Number.isFinite(v)?v:0));
  gaze={rightYaw:clampRad(rightYaw,.38),leftYaw:clampRad(leftYaw,.38),pitch:clampRad(pitch,.26)};
  if(eyeBones.right)eyeBones.right.rotation.set(-gaze.pitch,gaze.rightYaw,0);
  if(eyeBones.left)eyeBones.left.rotation.set(-gaze.pitch,gaze.leftYaw,0);
  actor?.updateMatrixWorld(true);
}
function setGaze(rightYaw,leftYaw=rightYaw,pitch=0){applyGaze(rightYaw,leftYaw,pitch);render();}
function setFace(values,neutral){
  if(!ready||!Array.isArray(values)||values.length<7)return;
  if(manual&&gazeInputs.length)return;
  const n=Array.isArray(neutral)&&neutral.length>=7?neutral:Array(32).fill(.5);
  const d4=values[4]-n[4],d5=values[5]-n[5],d6=values[6]-n[6];
  applyGaze(d4*.46,-d5*.46,d6*.32);
  if(visible)render();
}
function runComplexChoreography(){
  // 12-channel poetic choreography: [t, positions(10), yaw, pitch]
  // Channels: 0:L_shoulder 1:L_axial 2:L_elbow 3:L_wrist 4:neck 5:waist 6:R_shoulder 7:R_axial 8:R_elbow 9:R_wrist
  const seq=[
    {t:0.0, p:[.50,.50,.50,.50,.50,.50,.50,.50,.50,.50], yaw:0.00, pitch:0.00},
    {t:0.7, p:[.46,.48,.42,.48,.56,.52,.62,.58,.58,.62], yaw:0.30, pitch:0.12},
    {t:1.8, p:[.35,.40,.30,.40,.72,.68,.88,.78,.86,.82], yaw:0.24, pitch:0.10},
    {t:3.2, p:[.86,.78,.72,.78,.52,.50,.86,.78,.72,.78], yaw:0.00, pitch:0.16},
    {t:4.4, p:[.92,.82,.88,.84,.40,.46,.66,.58,.52,.55], yaw:-0.34, pitch:0.04},
    {t:5.8, p:[.84,.72,.82,.22,.24,.28,.34,.36,.28,.35], yaw:-0.26, pitch:-0.04},
    {t:7.1, p:[.62,.58,.58,.55,.38,.42,.68,.64,.66,.26], yaw:0.16, pitch:-0.08},
    {t:8.5, p:[.50,.50,.50,.50,.50,.50,.50,.50,.50,.50], yaw:0.00, pitch:0.00}
  ];
  previewEpoch++;gazeSweepEpoch++;
  const epoch=previewEpoch,gEpoch=gazeSweepEpoch,origin=performance.now();
  manual=true;
  const check=wrap?.querySelector('.robot-3d-pose input[type=checkbox]');if(check)check.checked=true;
  const audio=document.getElementById('audio');if(audio)audio.pause();
  // Also populate authoring keyframes so user can export JSON / animated GLB directly.
  keys=seq.slice(1).map(s=>s.p.slice());
  const out=wrap?.querySelector('.robot-3d-pose output');if(out)out.textContent=keys.length+' 帧';
  handFocus=null;if(faceFocus){faceFocus=false;cameraPreset(.32,.06);}
  const total=seq.at(-1).t;
  const tick=()=>{
    if(epoch!==previewEpoch||gEpoch!==gazeSweepEpoch||!ready)return;
    const t=(performance.now()-origin)/1000;
    let prev=seq[0],next=seq.at(-1);
    for(let i=1;i<seq.length;i++){if(t<=seq[i].t){prev=seq[i-1];next=seq[i];break;}}
    const f=next.t>prev.t?Math.max(0,Math.min(1,(t-prev.t)/(next.t-prev.t))):1;
    const s=f*f*(3-2*f);
    const p=prev.p.map((v,i)=>v+(next.p[i]-v)*s);
    const yaw=prev.yaw+(next.yaw-prev.yaw)*s,pitch=prev.pitch+(next.pitch-prev.pitch)*s;
    poseInputs.forEach((input,i)=>input.value=p[i].toFixed(2));
    if(gazeInputs[0])gazeInputs[0].value=(yaw/.36).toFixed(2);
    if(gazeInputs[1])gazeInputs[1].value=(pitch/.24).toFixed(2);
    applyGaze(yaw,yaw,pitch);applyPose(p);render();
    const note=document.getElementById('body-calibration-note');
    if(note)note.textContent=t<total?`复杂动作演示中 · ${t.toFixed(1)}s / ${total.toFixed(1)}s（10通道上肢+颈腰+眼球联动）`:'复杂动作演示完成 · 可点导出动作JSON或导出GLB';
    if(t<total)requestAnimationFrame(tick);
  };
  tick();
}
function runGazeSweep(){
  const epoch=++gazeSweepEpoch,origin=performance.now();
  const keys=[[0,0,0],[.55,-.34,0],[1.15,.34,0],[1.65,0,.20],[2.15,0,-.18],[2.6,0,0]];
  const tick=()=>{
    if(epoch!==gazeSweepEpoch||!ready)return;
    const t=(performance.now()-origin)/1000;
    let prev=keys[0],next=keys.at(-1);
    for(let i=1;i<keys.length;i++){if(t<=keys[i][0]){prev=keys[i-1];next=keys[i];break;}}
    const f=next[0]>prev[0]?Math.max(0,Math.min(1,(t-prev[0])/(next[0]-prev[0]))):1;
    const s=f*f*(3-2*f);
    const yaw=prev[1]+(next[1]-prev[1])*s,pitch=prev[2]+(next[2]-prev[2])*s;
    applyGaze(yaw,yaw,pitch);
    if(gazeInputs[0])gazeInputs[0].value=(yaw/.36).toFixed(2);
    if(gazeInputs[1])gazeInputs[1].value=(pitch/.24).toFixed(2);
    render();
    if(t<keys.at(-1)[0])requestAnimationFrame(tick);
  };
  tick();
}
function applyPose(values){
  const p=rig.sample(values);waist.rotation.y=p.waist;neck.rotation.y=p.neck;
  for(const side of ['left','right']){const b=armBones[side],a=p.arms[side];if(!b)continue;b.shoulder.rotation.z=a.lift;b.axial.rotation.y=a.axial;b.elbow.rotation.z=a.bend;b.wrist.rotation.y=a.wrist;}
  applyGaze(gaze.rightYaw,gaze.leftYaw,gaze.pitch);
  if(ready&&handFocus&&orbitControls){const target=handTarget(),delta=target.clone().sub(orbitControls.target);camera.position.add(delta);orbitControls.target.copy(target);camera.lookAt(target);handInspection();}
  return p;
}
function buildStudioSpace(){
  const envGroup=new THREE.Group();envGroup.name='StudioSpace3D';
  // Architectural satin-matte dark studio floor receiving soft shadows.
  const floor=new THREE.Mesh(
    new THREE.CircleGeometry(14,72),
    new THREE.MeshStandardMaterial({color:'#1b232e',roughness:.72,metalness:.18})
  );
  floor.rotation.x=-Math.PI/2;floor.position.y=-.39;floor.receiveShadow=true;envGroup.add(floor);
  // Subtle perspective spatial grid fading cleanly into horizon fog.
  const grid=new THREE.GridHelper(16,32,'#364b60','#243242');
  grid.position.y=-.388;grid.material.transparent=true;grid.material.opacity=.45;envGroup.add(grid);
  // Tiered circular 3D stage pedestal beneath the robot.
  const baseDisc=new THREE.Mesh(
    new THREE.CylinderGeometry(.92,1.02,.055,64),
    new THREE.MeshStandardMaterial({color:'#232d3a',roughness:.42,metalness:.55})
  );
  baseDisc.position.y=-.362;baseDisc.receiveShadow=true;envGroup.add(baseDisc);
  const topDisc=new THREE.Mesh(
    new THREE.CylinderGeometry(.68,.72,.022,64),
    new THREE.MeshStandardMaterial({color:'#2b3746',roughness:.32,metalness:.48})
  );
  topDisc.position.y=-.325;topDisc.receiveShadow=true;envGroup.add(topDisc);
  // Subtle luminous teal stage accent ring.
  const haloRing=new THREE.Mesh(
    new THREE.TorusGeometry(.705,.0065,12,72),
    new THREE.MeshBasicMaterial({color:'#3ec9b8'})
  );
  haloRing.rotation.x=Math.PI/2;haloRing.position.y=-.333;envGroup.add(haloRing);
  const outerRing=new THREE.Mesh(
    new THREE.TorusGeometry(.955,.004,10,72),
    new THREE.MeshStandardMaterial({color:'#5a738a',metalness:.7,roughness:.3})
  );
  outerRing.rotation.x=Math.PI/2;outerRing.position.y=-.336;envGroup.add(outerRing);
  // Distant subtle studio light-pillar panels for 3D depth parallax when orbiting.
  const panelMat=new THREE.MeshBasicMaterial({color:'#263445',transparent:true,opacity:.55,side:THREE.DoubleSide});
  for(const sx of [-1,1]){
    const pillar=new THREE.Mesh(new THREE.PlaneGeometry(.9,3.8),panelMat);
    pillar.position.set(sx*2.6,1.5,-3.6);pillar.rotation.y=-sx*.38;envGroup.add(pillar);
  }
  scene.add(envGroup);
}
function render(){
  if(!ready||!visible)return;
  const b=canvasBox();
  camera.aspect=b.width/b.height;camera.updateProjectionMatrix();
  renderer.render(scene,camera);
}
function handTarget(){return new THREE.Vector3(0,-.16,0).applyMatrix4(armBones[handFocus].wrist.matrixWorld);}
function handInspection(){
  if(inspectionLight)inspectionLight.intensity=handFocus ? .65 : 0;
  if(!renderer)return;if(!handFocus){renderer.clippingPlanes=[];return;}
  const frame=armBones[handFocus].wrist.matrixWorld.clone().multiply(new THREE.Matrix4().makeRotationY((handFocus==='left'?1:-1)*C.palmBindDeg*Math.PI/180));
  renderer.clippingPlanes=[new THREE.Plane(new THREE.Vector3(1,0,0),.16),new THREE.Plane(new THREE.Vector3(-1,0,0),.16),new THREE.Plane(new THREE.Vector3(0,1,0),.43),new THREE.Plane(new THREE.Vector3(0,-1,0),.06),new THREE.Plane(new THREE.Vector3(0,0,1),.14),new THREE.Plane(new THREE.Vector3(0,0,-1),.14)].map(p=>p.applyMatrix4(frame));
}
function cameraPreset(yaw=0,pitch=faceFocus?.01:.07){
  const target=handFocus?handTarget():faceFocus?new THREE.Vector3(0,2.30,0):new THREE.Vector3(0,1.02,0);
  const radius=handFocus?.95:faceFocus?1.22:5.95;
  const direction=new THREE.Vector3(Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),Math.cos(yaw)*Math.cos(pitch));camera.up.set(0,1,0);
  if(handFocus){const frame=armBones[handFocus].wrist.getWorldQuaternion(new THREE.Quaternion()).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),(handFocus==='left'?1:-1)*C.palmBindDeg*Math.PI/180));direction.applyQuaternion(frame);camera.up.applyQuaternion(frame);}
  camera.position.copy(target).addScaledVector(direction,radius);camera.lookAt(target);orbitControls?.target.copy(target);orbitControls?.update();handInspection();render();
}
async function loadActor(){
  const gltf=await new GLTFLoader().loadAsync('/robot-native10.glb');actor=gltf.scene.getObjectByName('RecordedRobot_Native10')||gltf.scene;scene.add(actor);
  bones=[];actor.traverse(o=>{if(o.isBone)bones.push(o);if(o.isSkinnedMesh){skin=o;skeleton=o.skeleton;o.frustumCulled=false;o.castShadow=true;o.receiveShadow=true;const materials=Array.isArray(o.material)?o.material:[o.material];materials.filter(m=>m.name==='SculptedSilicone').forEach(m=>m.shadowSide=THREE.FrontSide);}});
  waist=actor.getObjectByName('waist');neck=actor.getObjectByName('neck_yaw');
  eyeBones={right:actor.getObjectByName('eye_right'),left:actor.getObjectByName('eye_left')};
  for(const side of ['left','right'])armBones[side]={shoulder:actor.getObjectByName(side+'_1'),axial:actor.getObjectByName(side+'_2'),elbow:actor.getObjectByName(side+'_3'),wrist:actor.getObjectByName(side+'_4')};
  if(!skin||!waist||!neck||Object.values(armBones).some(a=>Object.values(a).some(v=>!v)))throw new Error('GLB missing native motor bones');
  // glTF carries eye pigment/clearcoat, but environment intensity belongs to
  // this preview's lighting setup. Restore the same value used during build.
  const loadedMaterials=Array.isArray(skin.material)?skin.material:[skin.material];
  loadedMaterials.filter(m=>['MeasuredIris','RecordedPupil'].includes(m.name)).forEach(m=>m.envMapIntensity=.15);
  loadedAsset=true;applyPose(last);
}
const canvasBox=()=>({width:Math.max(2,stage.clientWidth),height:Math.max(2,stage.clientHeight)});
function configureLighting(profile){
  if(!profile)return;
  const light=scene.children.find(o=>o.isDirectionalLight),fill=scene.children.find(o=>o.isHemisphereLight);
  const elevation=profile.elevation*Math.PI/180;
  light.position.copy(light.target.position).add(new THREE.Vector3(0,5*Math.sin(elevation),5*Math.cos(elevation)));
  light.intensity=profile.key;fill.intensity=profile.fill;scene.environmentIntensity=profile.environment;
  if(light.shadow.map){light.shadow.map.dispose();light.shadow.map=null;}
  light.shadow.mapSize.set(profile.shadowMapSize,profile.shadowMapSize);
}
function resize(){if(!renderer)return;const b=canvasBox();renderer.setSize(b.width,b.height,false);render();}
function draw(values){last=values.slice();if(!ready||!visible)return;if(manual){setNote();return;}const key=values.join(',');if(key!==lastKey){lastKey=key;applyPose(values);render();}setNote();}
function setNote(){if(visible)document.getElementById('body-calibration-note').textContent=manual?'三维手动组合调姿 · 不改变节目轨迹':'三维关节模型 · 组合姿态与深度待实机验证';}
function setVisible(value){visible=value;if(wrap)wrap.hidden=!visible;if(visible){lastKey='';if(!manual)applyPose(last);resize();setNote();}}
function currentPose(){return manual?poseInputs.map(i=>+i.value):last.slice();}
function download(name,blob){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function authoredClips(){
  const frames=keys.length?keys:[currentPose()];let time=0,previous=Array(10).fill(.5);
  return frames.map((p,i)=>{const duration=Math.max(2,...p.map((v,j)=>Math.abs(v-previous[j])/.25));const clip={id:'model3d-'+(i+1),kind:'pose',at:time,duration_s:duration,positions:p.slice()};time+=duration;previous=p;return clip;});
}
function animationClip(){
  const clips=authoredClips(),poses=[Array(10).fill(.5),...clips.map(c=>c.positions)],times=[0,...clips.map(c=>c.at+c.duration_s)];
  const tracks=[];
  for(const [name,axis,read] of [['waist',[0,1,0],s=>s.waist],['neck_yaw',[0,1,0],s=>s.neck],
    ...['left','right'].flatMap(side=>[[side+'_1',[0,0,1],s=>s.arms[side].lift],[side+'_2',[0,1,0],s=>s.arms[side].axial],[side+'_3',[0,0,1],s=>s.arms[side].bend],[side+'_4',[0,1,0],s=>s.arms[side].wrist]])]){
    const values=poses.flatMap(p=>new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(...axis),read(rig.sample(p))).toArray());
    tracks.push(new THREE.QuaternionKeyframeTrack(name+'.quaternion',times,values));
  }
  return new THREE.AnimationClip('CombinedNative10',times.at(-1),tracks);
}
async function exportGLB(){return new GLTFExporter().parseAsync(actor,{binary:true,onlyVisible:true,animations:keys.length?[animationClip()]:[]});}
function controls(){
  const bar=document.createElement('div');bar.className='robot-3d-tools';
  for(const [label,fn] of [['正面',()=>cameraPreset()],['3/4',()=>cameraPreset(.65,faceFocus?.01:.08)],['侧面',()=>cameraPreset(Math.PI/2)],['面部',()=>{handFocus=null;faceFocus=!faceFocus;cameraPreset();}],['眼球扫视',()=>{handFocus=null;if(!faceFocus){faceFocus=true;cameraPreset();}runGazeSweep();}],['复杂动作',()=>runComplexChoreography()],['左手',()=>{handFocus=handFocus==='left'?null:'left';faceFocus=false;cameraPreset();}],['右手',()=>{handFocus=handFocus==='right'?null:'right';faceFocus=false;cameraPreset();}],['掌面',()=>{handFocus=handFocus||'left';faceFocus=false;cameraPreset(Math.PI);}],['线框',()=>{const list=Array.isArray(skin.material)?skin.material:[skin.material];const wire=!list[0].wireframe;list.forEach(m=>m.wireframe=wire);render();}],['放大',()=>{stage.classList.toggle('model-expanded');resize();}],['导出GLB',async()=>download('robot-native10.glb',new Blob([await exportGLB()],{type:'model/gltf-binary'}))]]){const b=document.createElement('button');b.type='button';b.textContent=label;b.addEventListener('click',fn);bar.append(b);}
  wrap.append(bar);
  const details=document.createElement('details');details.className='robot-3d-pose';const summary=document.createElement('summary');summary.textContent='组合调姿';details.append(summary);
  const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';label.append(check,' 手动调姿');details.append(label);
  check.addEventListener('change',()=>{previewEpoch++;manual=check.checked;if(manual){document.getElementById('audio').pause();poseInputs.forEach((i,k)=>i.value=last[k]);}applyPose(currentPose());render();setNote();});
  const names=['左肩抬放','左臂旋转','左肘','左腕','颈部','腰部','右肩抬放','右臂旋转','右肘','右腕'];
  for(let i=0;i<10;i++){const row=document.createElement('label');row.textContent=names[i];const input=document.createElement('input');input.type='range';input.min=0;input.max=1;input.step=.01;input.value=.5;input.setAttribute('aria-label','三维调姿 '+names[i]);input.addEventListener('input',()=>{previewEpoch++;if(!manual){manual=true;check.checked=true;document.getElementById('audio').pause();}applyPose(currentPose());render();setNote();});poseInputs.push(input);row.append(input);details.append(row);}
  gazeInputs=[];
  for(const [gLabel,axis] of [['眼球左右','yaw'],['眼球上下','pitch']]){
    const row=document.createElement('label');row.textContent=gLabel;const input=document.createElement('input');input.type='range';input.min=-1;input.max=1;input.step=.02;input.value=0;input.setAttribute('aria-label','三维调姿 '+gLabel);
    input.addEventListener('input',()=>{gazeSweepEpoch++;const yaw=(+gazeInputs[0].value)*.36,pitch=(+gazeInputs[1].value)*.24;setGaze(yaw,yaw,pitch);});
    gazeInputs.push(input);row.append(input);details.append(row);
  }
  const count=document.createElement('output');count.setAttribute('aria-live','polite');count.textContent='0 帧';details.append(count);
  for(const [label,fn] of [['记录关键帧',()=>{previewEpoch++;keys.push(currentPose());count.textContent=keys.length+' 帧';}],['清空',()=>{previewEpoch++;keys=[];count.textContent='0 帧';}],['预演动作',()=>{
    const clips=authoredClips(),epoch=++previewEpoch,origin=performance.now();manual=true;check.checked=true;document.getElementById('audio').pause();
    const tick=()=>{if(epoch!==previewEpoch||!manual||!visible)return;const t=(performance.now()-origin)/1000;let previous=Array(10).fill(.5),p;
      for(const clip of clips){if(t>=clip.at+clip.duration_s){previous=clip.positions;continue;}const f=Math.max(0,(t-clip.at)/clip.duration_s);p=previous.map((v,i)=>v+(clip.positions[i]-v)*f);break;}
      p=p||clips.at(-1).positions;poseInputs.forEach((input,i)=>input.value=p[i]);applyPose(p);render();setNote();if(t<clips.at(-1).at+clips.at(-1).duration_s)requestAnimationFrame(tick);
    };tick();
  }],['导出动作JSON',()=>download('robot-combined-action.json',new Blob([JSON.stringify({schema_version:'vf-body-authoring-1',neck_owner:'body',clips:authoredClips()},null,2)],{type:'application/json'}))]]){const b=document.createElement('button');b.type='button';b.textContent=label;b.addEventListener('click',fn);details.append(b);}wrap.append(details);
}
async function init(){
  stage=document.querySelector('.body-stage');if(!stage)return;
  wrap=document.createElement('div');wrap.className='robot-3d-wrap';wrap.hidden=true;stage.append(wrap);
  const style=document.createElement('style');style.textContent='.robot-3d-wrap{position:absolute;inset:0;z-index:2;background:radial-gradient(ellipse at 50% 35%,#222d3b 0%,#141b24 72%,#0f141b 100%)}.robot-3d-wrap[hidden]{display:none}.robot-3d-wrap canvas{width:100%;height:100%;display:block;touch-action:none}.body-stage[data-body-view="model3d"]>svg{visibility:hidden}.robot-3d-tools{position:absolute;left:16px;bottom:16px;display:flex;flex-wrap:wrap;gap:6px;max-width:calc(100% - 32px);z-index:4}.robot-3d-tools button,.robot-3d-pose button{border:1px solid rgba(255,255,255,.16);border-radius:8px;background:rgba(18,25,35,.72);backdrop-filter:blur(10px);color:#e8eff7;font-size:12px;padding:6px 11px;min-height:32px;transition:background .15s,border-color .15s}.robot-3d-tools button:hover,.robot-3d-pose button:hover{background:rgba(46,168,157,.28);border-color:rgba(62,201,184,.65)}.robot-3d-pose{position:absolute;right:16px;top:16px;max-height:calc(100% - 88px);overflow:auto;width:196px;background:rgba(16,23,32,.78);backdrop-filter:blur(12px);border:1px solid rgba(255,255,255,.14);color:#e4edf7;border-radius:11px;padding:8px 10px;font-size:11px;z-index:4;box-shadow:0 8px 30px rgba(0,0,0,.35)}.robot-3d-pose:not([open]){width:auto}.robot-3d-pose>label{display:flex;align-items:center;justify-content:space-between;gap:6px;margin:4px 0}.robot-3d-pose input[type=range]{width:92px}.robot-3d-pose summary{cursor:pointer;font-weight:600;letter-spacing:.03em;padding:2px 4px}.robot-3d-pose output{display:block;margin:6px 0;color:#7de0d4;font-size:11px}';document.head.append(style);
  style.textContent+='.body-stage[data-body-view="model3d"] .amplitude{display:none}';
  style.textContent+='.body-stage.model-expanded{position:fixed!important;inset:14px!important;height:auto!important;z-index:1000;border:1px solid rgba(255,255,255,.16);border-radius:16px;box-shadow:0 16px 80px rgba(0,0,0,.65)}.model-expanded .body-view-switch{top:16px;left:16px}.model-expanded .robot-3d-pose{top:16px;right:16px}.model-expanded .robot-3d-tools{bottom:18px;left:18px}';
  window.addEventListener('keydown',e=>{if(e.key==='Escape'&&stage.classList.contains('model-expanded')){stage.classList.remove('model-expanded');resize();}});
  try{
    renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.NeutralToneMapping;renderer.toneMappingExposure=1.05;renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;wrap.append(renderer.domElement);
    scene=new THREE.Scene();scene.background=new THREE.Color('#18212c');scene.fog=new THREE.FogExp2('#18212c',.052);scene.environmentIntensity=.55;
    inspectionLight=new THREE.AmbientLight('#ffffff',0);scene.add(inspectionLight);
    const pmrem=new THREE.PMREMGenerator(renderer),room=new RoomEnvironment();scene.environment=pmrem.fromScene(room,.04).texture;room.dispose();pmrem.dispose();
    scene.add(new THREE.HemisphereLight('#f2f7ff','#324052',.9));
    const light=new THREE.DirectionalLight('#fff8f0',1.75);light.position.set(1.2,4.4,3.4);light.target.position.set(0,1.2,0);light.castShadow=true;light.shadow.mapSize.set(2048,2048);Object.assign(light.shadow.camera,{left:-1.8,right:1.8,top:2.8,bottom:-1.8,near:.2,far:12});light.shadow.bias=-.00015;light.shadow.normalBias=.008;scene.add(light,light.target);
    const rim=new THREE.DirectionalLight('#9fd4ff',1.05);rim.position.set(-2.6,3.2,-2.8);scene.add(rim);
    buildStudioSpace();
    camera=new THREE.PerspectiveCamera(31,1,.08,50);
    orbitControls=new OrbitControls(camera,renderer.domElement);orbitControls.enablePan=true;orbitControls.minDistance=.75;orbitControls.maxDistance=9.5;orbitControls.minPolarAngle=.25;orbitControls.maxPolarAngle=Math.PI*.53;orbitControls.target.set(0,1.18,0);orbitControls.addEventListener('change',render);
    cameraPreset(.18,.06);
    if(new URL(location.href).searchParams.has('build-model')){
      [fittedFace,handTemplates,faceTexture]=await Promise.all([
        fetch('/robot-face-geometry.json').then(r=>r.json()),
        fetch('/robot-hand-geometry.json').then(r=>r.json()),
        new THREE.TextureLoader().loadAsync('/robot-head-albedo.jpg').then(t=>{t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;return t;})
      ]);
      buildActor();
    }else await loadActor();
    configureLighting(actor.userData.previewLighting);controls();ready=true;wrap.dataset.engine='three-skinned-native10';
    new ResizeObserver(resize).observe(stage);const button=stage.querySelector('[data-mode=model3d]');if(button)button.disabled=false;
    window.VFRobotBody.setMode('model3d');
    if(new URL(location.href).searchParams.get('view')==='face'){faceFocus=true;stage.classList.add('model-expanded');cameraPreset();resize();}
    const view=new URL(location.href).searchParams.get('view');if(view==='left-hand'||view==='right-hand'){handFocus=view==='left-hand'?'left':'right';faceFocus=false;stage.classList.add('model-expanded');cameraPreset();resize();}
  }catch(error){wrap.dataset.error=String(error);console.error('3D robot model:',error);}
}
window.VFRobot3D={draw,setFace,setGaze,runGazeSweep,runComplexChoreography,setVisible,isReady:()=>ready,exportGLB,authoredClips,getState:()=>({ready,visible,manual,loadedAsset,revision:actor?.userData.modelRevision,faceGeometry:actor?.userData.faceGeometry,handGeometry:actor?.userData.handGeometry,handFocus,positions:currentPose(),gaze:{...gaze},hasEyeBones:Boolean(eyeBones.left&&eyeBones.right),keyframeCount:keys.length,boneCount:bones.length,skinned:Boolean(skin?.isSkinnedMesh),joints:ready?Object.fromEntries(['left','right'].map(side=>[side,{elbow:armBones[side].elbow.getWorldPosition(new THREE.Vector3()).toArray(),wrist:armBones[side].wrist.getWorldPosition(new THREE.Vector3()).toArray()}])):null})};
if(document.readyState==='loading'||!document.querySelector('.body-view-switch'))document.addEventListener('DOMContentLoaded',init,{once:true});else init();
