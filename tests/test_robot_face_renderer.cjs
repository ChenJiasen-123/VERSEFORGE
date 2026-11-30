const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const face = require('../performance/preview_web/robot-face-renderer.js');
const neutral = face.DEFAULT_NEUTRAL.slice();

test('rest closes the photographed aperture instead of retaining teeth pixels',()=>{
  assert.equal(face.mouthOpening(neutral,neutral),0);
  for(const x of [345,365,385,400]){
    const upper=face.closeReferenceMouth(x,552,neutral,neutral);
    const lower=face.closeReferenceMouth(x,562,neutral,neutral);
    assert.ok(Math.abs(lower-upper)<.2,`visible rest aperture at x=${x}`);
  }
});

test('jaw opening is reversible across arbitrary playback seeks',()=>{
  const open=neutral.slice();open[24]=open[25]=.4;
  const closed=[face.closeReferenceMouth(370,552,neutral,neutral),face.closeReferenceMouth(370,562,neutral,neutral)];
  const opened=[face.closeReferenceMouth(370,552,open,neutral),face.closeReferenceMouth(370,562,open,neutral)];
  assert.ok(opened[1]-opened[0]>10);
  assert.deepEqual([face.closeReferenceMouth(370,552,neutral,neutral),face.closeReferenceMouth(370,562,neutral,neutral)],closed);
  assert.deepEqual(face.deformPoint(200,300,neutral,neutral,face.deformationControls(neutral,neutral)),[200,300]);
});

test('mouth closure preserves ordered skin geometry and excludes eye region',()=>{
  for(const jaw of [0,.1,.4,1]){
    const p=neutral.slice();p[24]=p[25]=jaw;
    let previous=-Infinity;
    for(let y=520;y<=595;y+=.25){const mapped=face.closeReferenceMouth(370,y,p,neutral);assert.ok(mapped>=previous-1e-9);previous=mapped;}
    assert.equal(face.closeReferenceMouth(370,445,p,neutral),445);
    assert.equal(face.closeReferenceMouth(200,557,p,neutral),557);
  }
});

test('SDK channel view closes at rest and opens from actual jaw targets',()=>{
  const attrs=new Map();const elements=new Map();
  const element=id=>{if(!elements.has(id))elements.set(id,{setAttribute(k,v){attrs.set(id+':'+k,v);},replaceChildren(){},append(){}});return elements.get(id);};
  const document={querySelector(){return element('control-points');},getElementById:element,createElement(){return {};},createElementNS(){return {setAttribute(){},append(){}};},head:{append(){}}};
  const window={};vm.runInNewContext(fs.readFileSync(require.resolve('../performance/preview_web/face-renderer.js'),'utf8'),{window,document});
  window.VFFace.setNeutral(neutral);window.VFFace.draw(neutral);
  assert.equal(attrs.get('mouth:opacity'),0);
  assert.equal(attrs.get('upper-lip:d'),attrs.get('lower-lip:d'));
  const opened=neutral.slice();opened[24]=opened[25]=.4;window.VFFace.draw(opened);
  assert.equal(attrs.get('mouth:opacity'),1);
  assert.notEqual(attrs.get('upper-lip:d'),attrs.get('lower-lip:d'));
});
