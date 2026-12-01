const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const rig=JSON.parse(fs.readFileSync(require.resolve('../performance/preview_web/robot-body-model.json'),'utf8'));
const model=require('../performance/preview_web/robot-body-renderer.js');
const neutral=Array(10).fill(.5),pose=(index,value)=>neutral.map((v,i)=>i===index?value:v);

test('recorded waist views reproduce their source joint and facial controls',()=>{
  for(const frame of rig.models){
    const target=model.targetControls(rig,pose(5,frame.value)).points;
    for(const [key,point] of Object.entries(frame.controls))for(let i=0;i<2;i++)assert.ok(Math.abs(target[key][i]-point[i])<1e-8,key);
    const warped=model.vertices(frame,target);
    for(let i=0;i<warped.length;i++)for(let j=0;j<2;j++)assert.ok(Math.abs(warped[i][j]-frame.points[i][j])<1e-8);
  }
});
test('embedded mesh weights pin the anatomical visual handles',()=>{
  const frame=rig.models[2],target=structuredClone(frame.controls);target.left_wrist[0]+=40;
  const warped=model.vertices(frame,target);
  for(const [key,point] of Object.entries(frame.controls)){
    const index=frame.points.findIndex(p=>Math.hypot(p[0]-point[0],p[1]-point[1])<.002);
    assert.ok(index>=0,key);
    assert.ok(Math.hypot(warped[index][0]-target[key][0],warped[index][1]-target[key][1])<.01,key);
  }
});
test('arm articulation changes the reference person while keeping waist and hips fixed',()=>{
  const base=model.targetControls(rig,neutral).points,raised=model.targetControls(rig,pose(0,1)).points;
  assert.ok(raised.left_wrist[0]>base.left_wrist[0]);
  assert.deepEqual(raised.waist_left,base.waist_left);assert.deepEqual(raised.hip_right,base.hip_right);
  assert.deepEqual(raised.right_wrist,base.right_wrist);
});
test('wrist deformation changes palm width without moving its pivot and remains seek-independent',()=>{
  const low=model.targetControls(rig,pose(3,0)).points,high=model.targetControls(rig,pose(3,1)).points;
  assert.deepEqual(low.left_wrist,high.left_wrist);
  assert.notDeepEqual(low.left_palm_left,high.left_palm_left);
  model.targetControls(rig,pose(5,1));assert.deepEqual(model.targetControls(rig,pose(3,0)).points,low);
});
test('isolated wrist turns select the recorded palm surfaces rather than stretching one image',()=>{
  for(const channel of [3,9])for(const value of [0,.35,.65,1]){
    const target=model.targetControls(rig,pose(channel,value));
    assert.equal(target.recordedWristSurface,true);
    const frame=target.views.fraction===1?target.views.b:target.views.a;
    assert.equal(frame.value,value);assert.ok(frame.texture.includes('wrist-'+channel));
  }
  const combined=pose(3,1);combined[0]=1;
  assert.equal(model.targetControls(rig,combined).recordedWristSurface,false);
  assert.equal(model.targetControls(rig,pose(5,1)).recordedWristSurface,false);
});
test('normal-size isolated motions do not invert texture triangles across the recorded range',()=>{
  const area=p=>(p[1][0]-p[0][0])*(p[2][1]-p[0][1])-(p[1][1]-p[0][1])*(p[2][0]-p[0][0]);
  for(const channel of [0,1,2,3,5,6,7,8,9])for(const value of [0,.25,.35,.5,.65,.75,1]){
    const target=model.targetControls(rig,pose(channel,value));
    for(const [frame,opacity] of [[target.views.a,1-target.views.fraction],[target.views.b,target.views.fraction]]){
      if(opacity<1e-5)continue;
      const warped=model.vertices(frame,target.points);
      for(const tri of frame.triangles)assert.ok(area(tri.map(i=>frame.points[i]))*area(tri.map(i=>warped[i]))>=-1e-3,`fold at channel ${channel}, value ${value}`);
    }
  }
});
