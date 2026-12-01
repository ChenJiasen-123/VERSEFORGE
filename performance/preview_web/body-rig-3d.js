/* Ten native channels -> a hierarchical 3D rig. Units are model units, not metres. */
(function(root){
  'use strict';
  const D=Math.PI/180,clamp=v=>Math.max(0,Math.min(1,v));
  const add=(a,b)=>a.map((v,i)=>v+b[i]),scale=(a,s)=>a.map(v=>v*s);
  const rz=(p,a)=>[p[0]*Math.cos(a)-p[1]*Math.sin(a),p[0]*Math.sin(a)+p[1]*Math.cos(a),p[2]];
  const ry=(p,a)=>[p[0]*Math.cos(a)+p[2]*Math.sin(a),p[1],-p[0]*Math.sin(a)+p[2]*Math.cos(a)];
  const config=Object.freeze({shoulderHalfSpan:.39,shoulderHeight:.65,waistHeight:1.05,upperLength:.37,forearmLength:.46,shoulderZeroDeg:6,
    shoulderSpanDeg:17,elbowSpanDeg:48,axialSpanDeg:60,axialRestDeg:56,wristSpanDeg:90,wristRestDeg:20,palmBindDeg:75,waistSpanDeg:70,neckSpanDeg:60});
  function sample(values){
    if(!Array.isArray(values)||values.length!==10||values.some(v=>!Number.isFinite(v)))throw new Error('Expected ten finite native channels');
    const p=values.map(clamp),arms={};
    for(const [side,start,sign] of [['left',0,1],['right',6,-1]]){
      const lift=sign*(config.shoulderZeroDeg+p[start]*config.shoulderSpanDeg)*D;
      const axial=-sign*(config.axialRestDeg-(p[start+1]-.5)*config.axialSpanDeg)*D;
      const bend=sign*p[start+2]*config.elbowSpanDeg*D;
      const wrist=-sign*(config.wristRestDeg+(p[start+3]-.5)*config.wristSpanDeg)*D;
      const shoulder=[sign*config.shoulderHalfSpan,config.shoulderHeight,0];
      const elbow=add(shoulder,rz([0,-config.upperLength,0],lift));
      const fore=rz(ry(rz([0,-1,0],bend),axial),lift);
      const palmAxis=ry([1,0,0],sign*config.palmBindDeg*D);
      const handAxis=rz(ry(rz(ry(palmAxis,wrist),bend),axial),lift);
      const end=add(elbow,scale(fore,config.forearmLength));
      const waist=(p[5]-.5)*config.waistSpanDeg*D;
      const world=q=>add(ry(q,waist),[0,config.waistHeight,0]);
      arms[side]={lift,axial,bend,wrist,shoulder:world(shoulder),elbow:world(elbow),wristPoint:world(end),fore:ry(fore,waist),handAxis:ry(handAxis,waist)};
    }
    return {positions:p,waist:(p[5]-.5)*config.waistSpanDeg*D,neck:(p[4]-.5)*config.neckSpanDeg*D,arms,
      scope:'SDK endpoint spans; frontal proportions from recording. Depth, linkage axes and combined poses remain estimates.'};
  }
  const api={config,sample,ry,rz};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.VFBodyRig3D=api;
})(globalThis);
