// Continuous anatomical topology adapted from the MIT WebXR input assets.
// See vendor/WEBXR-HAND-LICENSE.txt and robot-hand-geometry.json provenance.
import * as THREE from './vendor/three.module.js';

export function buildAnatomicalHand(parent,sign,template,palmBindDeg){
  const group=new THREE.Group();group.name=sign>0?'AnatomicalHand_left':'AnatomicalHand_right';
  group.rotation.y=sign*palmBindDeg*Math.PI/180;parent.add(group);
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(template.points.flat(),3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(template.colors.flat(),3));
  geometry.setIndex(template.triangles.flat());geometry.computeVertexNormals();
  const material=new THREE.MeshStandardMaterial({name:'AnatomicalHandShell',color:'#ffffff',vertexColors:true,roughness:.45,metalness:.02});
  const hand=new THREE.Mesh(geometry,material);hand.name='ContinuousHandSurface';group.add(hand);
}
