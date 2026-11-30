/* Adapted from HAL SDK face_simulator/web/app.js. Original channel-to-SVG
 * drawing is reused; this module has no simulator API or robot transport. */
(function (root) {
  'use strict';
  const $ = selector => document.querySelector(selector);
  let config = {neutral: Array(32).fill(.5)};
  function attr(id, name, value) { document.getElementById(id).setAttribute(name, value); }
  function path(id, value) { attr(id, 'd', value); }
const LABELS = ['右外眉','左外眉','右内眉','左内眉','右眼水平','左眼水平','双眼俯仰','预留','右上眼睑','左上眼睑','右下眼睑','左下眼睑','右上唇','中上唇','中上唇外突','左上唇','右下唇','中下唇','中下唇外突','左下唇','右嘴角抬升','右嘴角后提','左嘴角抬升','左嘴角后提','右下颌','左下颌','右颈电机','左颈电机','颈部水平转动','预留 29','预留 30','预留 31'];
function draw(p) {
  const delta = i => p[i] - config.neutral[i];
  const brow = (outer, inner, right) => {
    const xo = right ? 182 : 418, xi = right ? 266 : 334;
    const yo = 224 - delta(outer)*48, yi = 219 - delta(inner)*48;
    path('brow-'+(right?'r':'l'), `M${xo} ${yo} Q${(xo+xi)/2} ${(yo+yi)/2-8} ${xi} ${yi}`);
    return [[xo,yo,outer],[xi,yi,inner]];
  };
  const points = [...brow(0,2,true), ...brow(1,3,false)];
  function eye(side, cx, upper, lower, yaw, sign) {
    const top = Math.min(273, 249 + delta(upper)*31);
    const bottom = Math.max(top + .5, 285 - delta(lower)*29);
    const d = `M${cx-43} 267 Q${cx} ${top-10} ${cx+43} 267 Q${cx} ${bottom+7} ${cx-43} 267Z`;
    // Closing lids collapse the full aperture, not only the top curve.
    const close = Math.max(0, (p[upper]-.2)/.8);
    const half = Math.max(.4, 18*(1-close) - Math.max(0,delta(lower))*36);
    const openPath = `M${cx-42} 267 Q${cx} ${267-half*1.7} ${cx+42} 267 Q${cx} ${267+half*1.5} ${cx-42} 267Z`;
    path('socket-'+side, d);
    path('clip-'+side, openPath);
    path('lid-'+side, openPath);
    attr('iris-'+side, 'transform', `translate(${cx+delta(yaw)*36*sign} ${267-delta(6)*32})`);
    points.push([cx,267-half*1.7,upper],[cx,267+half*1.5,lower]);
  }
  eye('r',224,8,10,4,1); eye('l',376,9,11,5,-1);
  const rightCorner = [244-delta(21)*27, 390-delta(20)*53];
  const leftCorner = [356+delta(23)*27, 390-delta(22)*53];
  const jawR = Math.max(0,delta(24))*29, jawL = Math.max(0,delta(25))*29, jaw = (jawR+jawL)/2;
  const upR = 386-delta(12)*23, upL = 386-delta(15)*23;
  const upC = 383-delta(13)*26;
  const gapC = Math.max(0,jaw+(delta(17)+delta(13))*25);
  const gapR = Math.max(0,jawR+(delta(16)+delta(12))*23);
  const gapL = Math.max(0,jawL+(delta(19)+delta(15))*23);
  const lowC = upC+gapC, lowR = upR+gapR, lowL = upL+gapL;
  const upper = `M${rightCorner} Q267 ${upR} 286 ${upC+2} Q294 ${upC-4} 300 ${upC} Q306 ${upC-4} 314 ${upC+2} Q333 ${upL} ${leftCorner}`;
  const lower = `M${rightCorner} Q267 ${lowR} 286 ${lowC+2} Q294 ${lowC-4} 300 ${lowC} Q306 ${lowC-4} 314 ${lowC+2} Q333 ${lowL} ${leftCorner}`;
  path('mouth', `${upper} Q333 ${lowL} 314 ${lowC+2} Q306 ${lowC-4} 300 ${lowC} Q294 ${lowC-4} 286 ${lowC+2} Q267 ${lowR} ${rightCorner}Z`);
  attr('mouth','opacity',Math.max(gapC,gapR,gapL)>.15?1:0);
  path('upper-lip', upper); path('lower-lip', lower);
  attr('upper-lip','stroke-width', 5+p[14]*9); attr('lower-lip','stroke-width', 6+p[18]*10);
  path('jaw-seam', `M184 387 Q197 ${452+jawR} 256 ${466+jaw} Q300 ${494+jaw} 344 ${466+jaw} Q403 ${452+jawL} 416 387`);
  path('chin', `M272 ${448+jaw} Q300 ${456+jaw} 328 ${448+jaw}`);
  const roll = (delta(26)-delta(27))*18, pitch = (delta(26)+delta(27))*12;
  // Horizontal projection conveys yaw, without claiming calibrated 3D geometry.
  const yaw = delta(28)*34;
  attr('head', 'transform', `translate(${yaw} ${pitch}) rotate(${roll} 300 490) translate(300 300) scale(${1-Math.abs(delta(28))*.2} 1) translate(-300 -300)`);
  points.push([...rightCorner,20],[...leftCorner,22],[300,upC,13],[300,lowC,17],[270,460+jawR,24],[330,460+jawL,25]);
  $('#control-points').replaceChildren(...points.map(([x,y,i]) => {
    const dot = document.createElementNS('http://www.w3.org/2000/svg','circle');
    dot.setAttribute('cx',x); dot.setAttribute('cy',y); dot.setAttribute('r',3);
    const title = document.createElementNS('http://www.w3.org/2000/svg','title');
    title.textContent = `[${i}] ${LABELS[i]}: ${p[i].toFixed(3)}`; dot.append(title); return dot;
  }));
}

  root.VFFace = {draw, setNeutral(value) { config.neutral = value.slice(); }};
  // Keep the upstream SDK channel SVG and add the real-robot appearance view.
  let referencePositions = config.neutral.slice();
  const channelDraw = root.VFFace.draw, channelNeutral = root.VFFace.setNeutral;
  root.VFFace.draw = function (values) {
    channelDraw(values); referencePositions = values.slice();
    if (root.VFRobotFace) root.VFRobotFace.draw(values);
  };
  root.VFFace.setNeutral = function (values) {
    channelNeutral(values);
    if (root.VFRobotFace) root.VFRobotFace.setNeutral(values);
  };
  const referenceScript = document.createElement('script');
  referenceScript.src = '/robot-face-renderer.js';
  referenceScript.onload = function () {
    root.VFRobotFace.setNeutral(config.neutral);
    root.VFRobotFace.draw(referencePositions, true);
  };
  document.head.append(referenceScript);
})(window);
