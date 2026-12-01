const test=require('node:test');
const assert=require('node:assert/strict');
const body=require('../performance/preview_web/body-renderer.js');
const neutral=Array(10).fill(.5);
const pose=(i,v)=>neutral.map((x,j)=>i===j?v:x);
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);

test('positive shoulder lift moves both hands outward with the recorded small range',()=>{
  const low=body.project(pose(0,0)),high=body.project(pose(0,1));
  assert.ok(high.arms.left.wrist[0]>low.arms.left.wrist[0]);
  assert.ok(distance(low.arms.left.wrist,high.arms.left.wrist)<60);
  assert.deepEqual(low.arms.right,high.arms.right);
  assert.ok(body.project(pose(6,1)).arms.right.wrist[0]<body.project(pose(6,0)).arms.right.wrist[0]);
});
test('elbow flexion foreshortens the forearm rather than bending it across the torso',()=>{
  for(const [index,side] of [[2,'left'],[8,'right']]){
    const low=body.project(pose(index,0)).arms[side],high=body.project(pose(index,1)).arms[side];
    assert.ok(distance(high.elbow,high.wrist)<distance(low.elbow,low.wrist));
    assert.ok(Math.abs(high.wrist[0]-low.wrist[0])<10);
  }
});
test('wrist turns change the palm silhouette without moving the arm pivots',()=>{
  const low=body.project(pose(3,0)).arms.left,high=body.project(pose(3,1)).arms.left;
  assert.deepEqual(low.wrist,high.wrist);assert.deepEqual(low.elbow,high.elbow);
  assert.ok(low.palmWidth>1);assert.ok(high.palmWidth>1);
  assert.ok(Math.abs(high.palmAngle-low.palmAngle)<20);
  assert.notEqual(low.palmFacing,high.palmFacing);
});
test('magnification scales measured displacement without clamping the input early',()=>{
  const n=body.project(neutral).arms.left.wrist;
  const one=body.project(pose(0,1)).arms.left.wrist,four=body.project(pose(0,1),4).arms.left.wrist;
  assert.ok(Math.abs((four[0]-n[0])-4*(one[0]-n[0]))<1e-9);
});
test('projection is deterministic, does not mutate inputs, and exposes unverified scope',()=>{
  const values=pose(1,.65),snapshot=JSON.stringify(values),first=body.project(values);
  body.project(pose(8,0));assert.deepEqual(body.project(values),first);assert.equal(JSON.stringify(values),snapshot);
  values[8]=1;assert.equal(body.project(values).combinedUnverified,true);
  assert.equal(body.project(pose(4,.6)).neckUnverified,true);
  assert.equal(body.project(pose(5,0)).waistUnverified,false);
  assert.equal(body.project(pose(0,1.1)).outOfRange,true);
});
test('waist uses measured shoulder compression, stable pelvis and opposite face turns',()=>{
  const low=body.project(pose(5,0)),high=body.project(pose(5,1)),n=body.project(neutral);
  for(const state of [low,high]){
    const width=state.arms.left.shoulder[0]-state.arms.right.shoulder[0];
    assert.ok(width<n.arms.left.shoulder[0]-n.arms.right.shoulder[0]);
    const [a,b,c,d,e,f]=state.torsoMatrix;
    assert.ok(Math.abs(a*300+c*303+e-300)<1e-9);
    assert.ok(Math.abs(b*300+d*303+f-303)<1e-9);
  }
  assert.ok(low.faceDelta<0);assert.ok(high.faceDelta>0);
  assert.ok(low.headDelta[0]>0);assert.ok(high.headDelta[0]<0);
  assert.ok(low.arms.left.wrist[0]<n.arms.left.wrist[0]);
  assert.ok(high.arms.right.wrist[0]>n.arms.right.wrist[0]);
});
