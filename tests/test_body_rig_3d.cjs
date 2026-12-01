const test=require('node:test'),assert=require('node:assert/strict');
const r=require('../performance/preview_web/body-rig-3d.js'),n=Array(10).fill(.5);
const distance=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
test('all motor combinations preserve rigid upper-arm and forearm lengths',()=>{
  for(let mask=0;mask<1024;mask++){
    const p=n.map((_,i)=>(mask>>i)&1),state=r.sample(p);
    for(const arm of Object.values(state.arms)){
      assert.ok(Math.abs(distance(arm.shoulder,arm.elbow)-r.config.upperLength)<1e-10);
      assert.ok(Math.abs(distance(arm.elbow,arm.wristPoint)-r.config.forearmLength)<1e-10);
      assert.ok([...arm.elbow,...arm.wristPoint].every(Number.isFinite));
    }
  }
});
test('native shoulder lift remains within its 17-degree configured span',()=>{
  for(const [index,side,sign] of [[0,'left',1],[6,'right',-1]]){
    const low=n.slice(),high=n.slice();low[index]=0;high[index]=1;
    const a=r.sample(low).arms[side],b=r.sample(high).arms[side];
    assert.ok(sign*(b.elbow[0]-a.elbow[0])>0);
    assert.ok(Math.abs(Math.abs(b.lift-a.lift)-17*Math.PI/180)<1e-10);
    assert.ok(b.wristPoint[1]<b.shoulder[1]);
  }
});
test('axial rotation and elbow bend have depth, wrist rotation preserves its pivot',()=>{
  const p=n.slice();p[1]=1;p[2]=1;const a=r.sample(p);assert.ok(Math.abs(a.arms.left.wristPoint[2])>.05);
  p[3]=1;const b=r.sample(p);assert.deepEqual(a.arms.left.wristPoint,b.arms.left.wristPoint);
  assert.notDeepEqual(a.arms.left.handAxis,b.arms.left.handAxis);
});
test('waist rotates both arms, independent neck does not change body geometry, seeks are deterministic',()=>{
  const baseline=r.sample(n),p=n.slice();p[4]=1;assert.deepEqual(r.sample(p).arms,baseline.arms);
  p[5]=1;assert.notDeepEqual(r.sample(p).arms.left.wristPoint,baseline.arms.left.wristPoint);
  const saved=r.sample(p);r.sample(Array(10).fill(0));assert.deepEqual(r.sample(p),saved);assert.equal(n[5],.5);
});
