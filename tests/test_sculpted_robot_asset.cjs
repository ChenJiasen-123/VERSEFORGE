const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const asset=name=>fs.readFileSync(path.join(__dirname,'../performance/preview_web',name));
const face=JSON.parse(asset('robot-face-geometry.json'));

function shippedGlb(){
  const bytes=asset('robot-native10.glb'),jsonLength=bytes.readUInt32LE(12),binaryStart=28+jsonLength;
  const gltf=JSON.parse(bytes.subarray(20,20+jsonLength).toString());
  const read=(id,index)=>{
    const a=gltf.accessors[id],v=gltf.bufferViews[a.bufferView],size={5121:1,5123:2,5125:4,5126:4}[a.componentType];
    const count={SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16}[a.type],start=binaryStart+(v.byteOffset||0)+(a.byteOffset||0)+index*(v.byteStride||count*size);
    return Array.from({length:count},(_,k)=>a.componentType===5126?bytes.readFloatLE(start+k*size):a.componentType===5125?bytes.readUInt32LE(start+k*size):a.componentType===5123?bytes.readUInt16LE(start+k*size):bytes.readUInt8(start+k*size));
  };
  return {gltf,read};
}

test('both shipped hands are connected anatomical surfaces with volume and opposed thumbs',()=>{
  const {gltf,read}=shippedGlb();
  const palms=[];
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    const material=gltf.materials[primitive.material].name;
    if(material!=='AnatomicalHandShell')continue;
    const first=read(primitive.indices,0)[0],bone=read(primitive.attributes.JOINTS_0,first)[0];
    const name=gltf.nodes[gltf.skins[0].joints[bone]].name,side=name==='left_4'?'left':name==='right_4'?'right':null;
    assert.ok(side,'all hand surfaces must follow the corresponding wrist');
    const matrix=read(gltf.skins[0].inverseBindMatrices,bone),angle=(side==='left'?1:-1)*75*Math.PI/180;
    const points=Array.from({length:gltf.accessors[primitive.indices].count},(_,i)=>{
      const p=read(primitive.attributes.POSITION,read(primitive.indices,i)[0]);
      const x=matrix[0]*p[0]+matrix[4]*p[1]+matrix[8]*p[2]+matrix[12];
      const y=matrix[1]*p[0]+matrix[5]*p[1]+matrix[9]*p[2]+matrix[13];
      const z=matrix[2]*p[0]+matrix[6]*p[1]+matrix[10]*p[2]+matrix[14];
      return [Math.cos(angle)*x-Math.sin(angle)*z,y,Math.sin(angle)*x+Math.cos(angle)*z];
    });
    const palm=points.filter(p=>p[1]>-.17&&p[1]<-.035&&Math.abs(p[0])<.06);
    const thickness=Math.max(...palm.map(p=>p[2]))-Math.min(...palm.map(p=>p[2]));
    assert.ok(thickness>.045,'palm must retain a substantial three-dimensional section');
    const thumb=points.filter(p=>p[0]*(side==='left'?1:-1)<-.055&&p[1]>-.27);
    assert.ok(thumb.length>10&&Math.min(...thumb.map(p=>p[2]))<-.03,'opposed thumb must occupy the palmar plane');
    const edges=new Map(),neighbors=new Map();let volume=0;
    for(let i=0;i<points.length;i+=3){
      const [a,b,c]=points.slice(i,i+3);
      volume+=(a[0]*(b[1]*c[2]-b[2]*c[1])+a[1]*(b[2]*c[0]-b[0]*c[2])+a[2]*(b[0]*c[1]-b[1]*c[0]))/6;
      const keys=[a,b,c].map(p=>p.map(v=>v.toFixed(6)).join(','));
      for(const [j,k] of [[0,1],[1,2],[2,0]]){const key=[keys[j],keys[k]].sort().join('|');edges.set(key,(edges.get(key)||0)+1);for(const [a,b]of [[keys[j],keys[k]],[keys[k],keys[j]]]){if(!neighbors.has(a))neighbors.set(a,new Set());neighbors.get(a).add(b);}}
    }
    assert.ok([...edges.values()].every(count=>count===2),'hand must be a closed solid surface');
    assert.ok(Math.abs(volume)>.0006,'hand must enclose actual volume');
    const visited=new Set(),queue=[neighbors.keys().next().value];while(queue.length){const key=queue.pop();if(visited.has(key))continue;visited.add(key);for(const adjacent of neighbors.get(key))if(!visited.has(adjacent))queue.push(adjacent);}
    assert.equal(visited.size,neighbors.size,'palm and five fingers must form one connected surface, not separate tubes');palms.push(side);
  }
  assert.deepEqual(palms.sort(),['left','right']);
});

test('exported eye openings match the recorded width and height targets',()=>{
  const {gltf,read}=shippedGlb();
  const observed=JSON.parse(fs.readFileSync(path.join(__dirname,'../experiments/simulator_comparison/facial_feature_observations.json')));
  const primitive=gltf.meshes.flatMap(m=>m.primitives).filter(p=>gltf.materials[p.material].name==='SculptedSilicone').sort((a,b)=>gltf.accessors[b.indices].count-gltf.accessors[a.indices].count)[0];
  const edges=new Map(),positions=new Map();
  for(let i=0;i<gltf.accessors[primitive.indices].count;i+=3){
    const keys=[];
    for(let j=0;j<3;j++){const p=read(primitive.attributes.POSITION,read(primitive.indices,i+j)[0]),key=p.map(v=>v.toFixed(6)).join(',');positions.set(key,p);keys.push(key);}
    for(const [a,b]of [[0,1],[1,2],[2,0]]){const key=[keys[a],keys[b]].sort().join('|');edges.set(key,(edges.get(key)||0)+1);}
  }
  const boundary=[...new Set([...edges].filter(([edge,count])=>count===1).flatMap(([edge])=>edge.split('|')))];
  const pixels=boundary.map(key=>{const p=positions.get(key);return [p[0]*352.56+344.5-240,838-(p[1]-1.05)*352.56-285];});
  for(const [i,lo,hi]of [[0,50,100],[1,110,155]]){
    const actual=pixels.filter(p=>p[0]>lo&&p[0]<hi&&p[1]>78&&p[1]<101),target=observed.eye_contours[i];
    assert.ok(actual.length>20);
    for(const axis of [0,1])for(const limit of [Math.min,Math.max])assert.ok(Math.abs(limit(...actual.map(p=>p[axis]))-limit(...target.map(p=>p[axis])))<1,'visible opening must match the observed contour bounds');
  }
});

test('shipped ears contain two closed cartilage surfaces with actual depth',()=>{
  const {gltf,read}=shippedGlb(),neighbors=new Map(),edges=new Map(),triangles=[];
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    if(gltf.materials[primitive.material].name!=='SculptedEar')continue;
    for(let i=0;i<gltf.accessors[primitive.indices].count;i+=3){
      const p=Array.from({length:3},(_,j)=>read(primitive.attributes.POSITION,read(primitive.indices,i+j)[0]));
      const keys=p.map(v=>v.map(x=>x.toFixed(6)).join(','));triangles.push({p,keys});
      for(const [a,b]of [[0,1],[1,2],[2,0]]){
        const key=[keys[a],keys[b]].sort().join('|');edges.set(key,(edges.get(key)||0)+1);
        for(const [u,v]of [[a,b],[b,a]]){if(!neighbors.has(keys[u]))neighbors.set(keys[u],new Set());neighbors.get(keys[u]).add(keys[v]);}
      }
    }
  }
  assert.ok(triangles.length>10000,'ear folds must be resolved by actual geometry');
  assert.ok([...edges.values()].every(n=>n===2),'cartilage shells must be closed');
  const pending=new Set(neighbors.keys()),components=[];
  while(pending.size){
    const visited=new Set(),queue=[pending.values().next().value];
    while(queue.length){const k=queue.pop();if(visited.has(k))continue;visited.add(k);pending.delete(k);queue.push(...[...neighbors.get(k)].filter(v=>!visited.has(v)));}
    components.push(visited);
  }
  assert.equal(components.length,2,'each ear must be one continuous surface');
  for(const component of components){
    const selected=triangles.filter(t=>component.has(t.keys[0]));let volume=0;
    for(const {p:[a,b,c]}of selected)volume+=(a[0]*(b[1]*c[2]-b[2]*c[1])+a[1]*(b[2]*c[0]-b[0]*c[2])+a[2]*(b[0]*c[1]-b[1]*c[0]))/6;
    const points=selected.flatMap(t=>t.p);
    assert.ok(volume>.00001,'ear shell must enclose volume with outward winding');
    assert.ok(Math.max(...points.map(p=>p[2]))-Math.min(...points.map(p=>p[2]))>.035,'ear must have an oblique three-dimensional section');
  }
});

test('sculpt has a subdivided head, projecting nose, eye sockets and volumetric lips',()=>{
  assert.ok(face.head.points.length>5000);
  assert.ok(face.head.triangles.length>20000);
  assert.ok(face.nose_depth_over_cheek>.03);
  assert.equal(face.eyes.length,2);
  assert.ok(Math.max(...face.lips.points.map(p=>p[2]))-Math.min(...face.lips.points.map(p=>p[2]))>.01);
  for(const part of [face.head,face.lips,...face.nostrils]){
    assert.ok(part.points.flat().every(Number.isFinite));
    assert.ok(part.triangles.flat().every(i=>Number.isInteger(i)&&i>=0&&i<part.points.length));
  }
});

test('shipped lip corners join without folded or zero-area ribbon triangles',()=>{
  const {gltf,read}=shippedGlb();let checked=0;
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    if(gltf.materials[primitive.material].name!=='SculptedLips')continue;
    for(let i=0;i<gltf.accessors[primitive.indices].count;i+=3){
      const [a,b,c]=Array.from({length:3},(_,j)=>read(primitive.attributes.POSITION,read(primitive.indices,i+j)[0]));
      const area=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
      assert.ok(area>1e-14,'the neutral lip surface must face forward without folding at the mouth corners');checked++;
    }
  }
  assert.ok(checked>50);
  for(const i of [0,10])assert.deepEqual(face.lips.points[i],face.lips.points[face.lips.inner_offset+i],'inner seam must close at the same outer mouth corner');
});

test('shipped vermilion has convex upper and lower rolls, with a fuller lower lip',()=>{
  const {gltf,read}=shippedGlb(),points=[];
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    if(gltf.materials[primitive.material].name!=='SculptedLips')continue;
    for(let i=0;i<gltf.accessors[primitive.indices].count;i++)points.push(read(primitive.attributes.POSITION,read(primitive.indices,i)[0]));
  }
  const upperOuter=face.lips.points[5],lowerOuter=face.lips.points[15];
  const centreX=(upperOuter[0]+lowerOuter[0])/2-.014,seamY=(face.mouth_inner[5][1]+face.mouth_inner[15][1])/2+2.125;
  const middle=points.filter(p=>Math.abs(p[0]-centreX)<.0045);
  const upper=middle.filter(p=>p[1]>seamY+.001),lower=middle.filter(p=>p[1]<seamY-.001);
  assert.ok(upper.length>5&&lower.length>5);
  const upperFront=Math.max(...upper.map(p=>p[2])),lowerFront=Math.max(...lower.map(p=>p[2]));
  assert.ok(upperFront>upperOuter[2]+.001,'upper lip body must roll forward instead of forming a recessed ribbon');
  assert.ok(lowerFront>lowerOuter[2]+.002,'lower lip needs a rounded three-dimensional body');
  assert.ok(lowerFront>upperFront+.001,'the recorded fuller lower lip must retain more projection than the upper lip');
});

test('facial constraints retain their landmark identity after mouth-corner welding',()=>{
  const ids=face.head.landmark_indices;
  assert.equal(ids.length,468);
  assert.equal(ids[78],ids[61]);assert.equal(ids[308],ids[291]);
  for(const id of [33,133,159,145,263,362,386,374,61,291,152]){
    const actual=face.head.points[ids[id]],target=face.face.points[id];
    for(const axis of [0,1])assert.ok(Math.abs(actual[axis]-target[axis])<1e-6,'subdivision must constrain the correct facial vertex after welding');
  }
});

test('shipped nasal cavities join the head surface at their complete rims',()=>{
  const {gltf,read}=shippedGlb();
  const primitives=gltf.meshes.flatMap(m=>m.primitives);
  const head=primitives.filter(p=>gltf.materials[p.material].name==='SculptedSilicone').sort((a,b)=>gltf.accessors[b.indices].count-gltf.accessors[a.indices].count)[0];
  const keys=primitive=>new Set(Array.from({length:gltf.accessors[primitive.indices].count},(_,i)=>read(primitive.attributes.POSITION,read(primitive.indices,i)[0]).map(v=>v.toFixed(6)).join(',')));
  const headVertices=keys(head),cavityVertices=new Set();
  for(const primitive of primitives.filter(p=>gltf.materials[p.material].name==='NasalCavity'))for(const key of keys(primitive))cavityVertices.add(key);
  assert.ok(cavityVertices.size>40);
  assert.equal([...cavityVertices].filter(key=>!headVertices.has(key)).length,2,'only the two recessed cavity cores may differ from the shared skin rim');
});

test('shipped GLB contains real skinned geometry and embedded face albedo texture',()=>{
  const bytes=asset('robot-native10.glb');
  assert.equal(bytes.readUInt32LE(0),0x46546c67);assert.equal(bytes.readUInt32LE(4),2);assert.equal(bytes.readUInt32LE(8),bytes.length);
  const gltf=JSON.parse(bytes.subarray(20,20+bytes.readUInt32LE(12)).toString());
  const actor=gltf.nodes.find(n=>n.name==='RecordedRobot_Native10');
  assert.equal(actor.extras.modelRevision,'bionic-textured-v19');
  assert.ok((gltf.images?.length||0)>=1,'embedded face albedo image must be packed in GLB');
  assert.ok((gltf.textures?.length||0)>=1,'embedded face albedo texture must be packed in GLB');
  assert.equal(gltf.skins.length,1);assert.equal(gltf.skins[0].joints.length,13);
  const jointNames=gltf.skins[0].joints.map(i=>gltf.nodes[i].name);
  assert.ok(jointNames.includes('eye_right')&&jointNames.includes('eye_left'),'GLB skin must include articulated eye bones');
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    assert.ok(primitive.attributes.POSITION!==undefined);
    assert.ok(primitive.attributes.JOINTS_0!==undefined);
    assert.ok(primitive.attributes.WEIGHTS_0!==undefined);
  }
});

test('inset eye globes remain behind the recorded eyelid rims',()=>{
  for(const eye of face.eyes){
    for(const p of eye.lid){
      const q=1-((p[0]-eye.center[0])/eye.radius[0])**2-((p[1]-eye.center[1])/eye.radius[1])**2;
      const z=eye.center[2]+eye.radius[2]*Math.sqrt(Math.max(.001,q));
      assert.ok(z<p[2]-.001,'eyeball must not penetrate the lid surface');
    }
  }
  assert.equal(face.nostrils.length,2);
  for(const bowl of face.nostrils){
    assert.ok(bowl.points.length>16,'nasal rim needs enough geometry for a smooth opening');
    assert.ok(bowl.points.every(p=>p[2]>.12),'nasal carving must not connect to the back of the skull');
    const center=bowl.points.at(-1)[2],rim=bowl.points.slice(0,-1).map(p=>p[2]);
    assert.ok(center<rim.reduce((a,b)=>a+b,0)/rim.length-.005,'nostril is an inward recess');
    assert.ok(bowl.triangles.every(([a,b,c])=>{const p=bowl.points;return (p[b][0]-p[a][0])*(p[c][1]-p[a][1])-(p[b][1]-p[a][1])*(p[c][0]-p[a][0])>0;}),'cavity triangles need consistent outward orientation');
  }
});

test('shipped iris geometry matches the measured projected ellipse',()=>{
  const observed=JSON.parse(fs.readFileSync(path.join(__dirname,'../experiments/simulator_comparison/facial_feature_observations.json')));
  const bytes=asset('robot-native10.glb'),jsonLength=bytes.readUInt32LE(12);
  const gltf=JSON.parse(bytes.subarray(20,20+jsonLength).toString()),binaryStart=28+jsonLength;
  const values=(id,index)=>{
    const a=gltf.accessors[id],v=gltf.bufferViews[a.bufferView],size={5123:2,5125:4,5126:4}[a.componentType];
    const count=a.type==='VEC3'?3:a.type==='VEC4'?4:1,start=binaryStart+(v.byteOffset||0)+(a.byteOffset||0)+index*(v.byteStride||count*size);
    return Array.from({length:count},(_,k)=>a.componentType===5126?bytes.readFloatLE(start+k*size):a.componentType===5125?bytes.readUInt32LE(start+k*size):bytes.readUInt16LE(start+k*size));
  };
  const spans=[];
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    if(gltf.materials[primitive.material].name!=='MeasuredIris')continue;
    const points=Array.from({length:gltf.accessors[primitive.indices].count},(_,i)=>values(primitive.attributes.POSITION,values(primitive.indices,i)[0]));
    assert.ok(primitive.attributes.COLOR_0!==undefined,'iris pigment must survive the baked GLB export');
    const pigment=Array.from({length:gltf.accessors[primitive.indices].count},(_,i)=>values(primitive.attributes.COLOR_0,values(primitive.indices,i)[0])[0]);
    assert.ok(Math.max(...pigment)-Math.min(...pigment)>.035,'iris must retain radial pigment and a dark limbus');
    for(let i=0;i<points.length;i+=3){
      const [a,b,c]=points.slice(i,i+3),u=b.map((x,k)=>x-a[k]),v=c.map((x,k)=>x-a[k]);
      assert.ok(Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])>1e-14,'iris fan must not contain zero-area center triangles');
    }
    spans.push({center:(Math.min(...points.map(p=>p[0]))+Math.max(...points.map(p=>p[0])))/2,
      width:Math.max(...points.map(p=>p[0]))-Math.min(...points.map(p=>p[0])),height:Math.max(...points.map(p=>p[1]))-Math.min(...points.map(p=>p[1]))});
  }
  spans.sort((a,b)=>a.center-b.center);assert.equal(spans.length,2);
  for(const eye of [0,1]){
    const [a,c,b,d]=observed.iris_boundary_crop_pixels[eye];
    const width=Math.hypot(a[0]-b[0],a[1]-b[1])/352.56;
    const height=Math.hypot(c[0]-d[0],c[1]-d[1])/352.56;
    assert.ok(Math.abs(spans[eye].width-width)<.002);
    assert.ok(Math.abs(spans[eye].height-height)<.002);
    assert.ok(spans[eye].height/spans[eye].width<.9,'projected iris must not revert to an arbitrary circle');
  }
});

test('recorded head outline and waist-to-knee proportion constrain the actual asset',()=>{
  const observed=JSON.parse(fs.readFileSync(path.join(__dirname,'../experiments/simulator_comparison/robot_shape_observations.json')));
  const outline=observed.head_outline_crop_pixels;
  const px=face.head.points.map(p=>(p[0]-.014)*352.56+344.5-240);
  const py=face.head.points.map(p=>838-(1.075+p[1])*352.56-285);
  for(const [values,axis] of [[px,0],[py,1]]){
    assert.ok(Math.abs(Math.min(...values)-Math.min(...outline.map(p=>p[axis])))<4);
    assert.ok(Math.abs(Math.max(...values)-Math.max(...outline.map(p=>p[axis])))<4);
  }
  const bytes=asset('robot-native10.glb'),gltf=JSON.parse(bytes.subarray(20,20+bytes.readUInt32LE(12)).toString());
  // Read actual knee-front vertices from the binary geometry, not its metadata.
  const binaryStart=28+bytes.readUInt32LE(12),knees=[],seen=new Set();
  for(const primitive of gltf.meshes.flatMap(m=>m.primitives)){
    const id=primitive.attributes.POSITION;if(seen.has(id))continue;seen.add(id);
    const a=gltf.accessors[id],view=gltf.bufferViews[a.bufferView],stride=view.byteStride||12;
    assert.equal(a.componentType,5126);
    const start=binaryStart+(view.byteOffset||0)+(a.byteOffset||0);
    for(let i=0;i<a.count;i++){
      const offset=start+i*stride,x=bytes.readFloatLE(offset),y=bytes.readFloatLE(offset+4),z=bytes.readFloatLE(offset+8);
      if(x>.08&&x<.25&&y>-.19&&y<-.03&&z>.095)knees.push(y);
    }
  }
  assert.ok(knees.length>10,'actual knee cap geometry must exist at the observed height');
  const projection=observed.projection,worldY=knees.reduce((a,b)=>a+b,0)/knees.length;
  const predicted=observed.body_source_pixels.waist_y-(worldY-projection.waist_world_y)*projection.pixels_per_model_unit;
  assert.ok(Math.abs(predicted-observed.body_source_pixels.knee_center_y)<10);
});

test('rear skull has zero facial UV leakage and closed cranium encloses rear mask without clipping',()=>{
  for(let i=0;i<face.head.points.length;i++){
    if(face.head.points[i][2]<-0.025){
      const [u,v]=face.head.uv[i];
      assert.ok(!(u>0.2&&u<0.8&&v>0.15&&v<0.72),`rear vertex ${i} leaked facial UV (${u}, ${v})`);
    }
  }
  const {gltf,read}=shippedGlb();
  const primitives=gltf.meshes.flatMap(m=>m.primitives);
  const head=primitives.filter(p=>gltf.materials[p.material].name==='SculptedSilicone').sort((a,b)=>gltf.accessors[b.indices].count-gltf.accessors[a.indices].count)[0];
  const cranium=primitives.find(p=>gltf.materials[p.material].name==='CraniumShell');
  assert.ok(cranium,'shipped GLB must contain CraniumShell');
  let maxHeadRearR=0,maxCraniumCrownY=-Infinity,minCraniumNapeZ=Infinity,lowerCraniumMaxZ=-Infinity;
  const headCount=gltf.accessors[head.indices].count;
  for(let i=0;i<headCount;i++){
    const idx=read(head.indices,i)[0];
    const p=read(head.attributes.POSITION,idx);
    const uv=read(head.attributes.TEXCOORD_0,idx);
    if(p[2]<-0.025){
      assert.ok(!(uv[0]>0.2&&uv[0]<0.8&&uv[1]>0.15&&uv[1]<0.72),'shipped GLB rear vertex must not sample facial features');
    }
    if(p[2]<-0.06){
      const dy=(p[1]-2.340)/0.215;
      const u=Math.max(0,-dy);
      const rx=0.181*(1-0.44*Math.pow(u,1.75));
      const ry=dy>=0?0.222:0.190;
      const rz=0.176*(1-0.50*Math.pow(u,1.55));
      const r=Math.hypot((p[0]+0.014)/rx,(p[1]-2.340)/ry,(p[2]+0.042)/rz);
      if(r>maxHeadRearR)maxHeadRearR=r;
    }
  }
  const cranCount=gltf.accessors[cranium.indices].count;
  for(let i=0;i<cranCount;i++){
    const p=read(cranium.attributes.POSITION,read(cranium.indices,i)[0]);
    if(p[1]>maxCraniumCrownY)maxCraniumCrownY=p[1];
    if(p[2]<minCraniumNapeZ)minCraniumNapeZ=p[2];
    if(p[1]<2.20&&p[2]>lowerCraniumMaxZ)lowerCraniumMaxZ=p[2];
  }
  assert.ok(maxHeadRearR<0.99,`rear silicone mask (${maxHeadRearR}) must stay inside CraniumShell without clipping`);
  assert.ok(maxCraniumCrownY>2.55,'cranium shell must close over the crown');
  assert.ok(minCraniumNapeZ<-0.20,'cranium shell must retain rounded occipital depth');
  assert.ok(lowerCraniumMaxZ>-0.10,'lower cranium must tuck cleanly inward toward the neck');
});
