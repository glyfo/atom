// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// Backdrops of the cards engine: something slow and dim behind the stage, so that the words stay the brightest thing. Every value follows the time.
import * as THREE from './three.module.min.js';

export const BACKDROPS = ['orb', 'galaxy', 'halftone', 'liquid'];

export function createBackdrop({kind, scene3d, rim, accent, at}) {
  if (!BACKDROPS.includes(kind)) return () => {};
  if (kind === 'galaxy') {
    let seed = 23; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const points = [], shades = [], inner = new THREE.Color(accent), outer = new THREE.Color(rim);
    for (let i = 0; i < 5200; i++) { const d = Math.pow(rnd(), .7) * 1150, arm = (i % 3) * 2.094 + d * .0052 + (rnd() - .5) * .7;
      points.push(Math.cos(arm) * d, (rnd() - .5) * 90 * (1 - d / 1400), Math.sin(arm) * d); const c = inner.clone().lerp(outer, d / 1150); shades.push(c.r, c.g, c.b); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(points, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(shades, 3));
    const stars = new THREE.Points(g, new THREE.PointsMaterial({size: 11, vertexColors: true, transparent: true, opacity: .8, depthWrite: false, blending: THREE.AdditiveBlending}));
    const tilt = new THREE.Group(); tilt.add(stars); tilt.position.set(...at(540, 1250, -900)); tilt.rotation.x = 1.0; scene3d.add(tilt);
    return t => { stars.rotation.y = t * .09; };
  }
  if (kind === 'orb') {
    const orb = new THREE.Mesh(new THREE.SphereGeometry(700, 96, 64), new THREE.MeshPhysicalMaterial({color: 0x11142a, metalness: .5, roughness: .62, iridescence: .7, iridescenceIOR: 1.8, transparent: true, opacity: .3, depthWrite: false}));
    orb.position.set(...at(540, 2050, -900)); scene3d.add(orb);
    return t => { orb.rotation.y = t * .12; orb.scale.setScalar(1 + Math.sin(t * .5) * .02); };
  }
  const shader = kind === 'halftone'
    ? `float v=sin(uv.x*5.0+time*.5)+sin(uv.y*7.0-time*.4)+sin((uv.x+uv.y)*4.0+time*.3); vec2 cell=fract(gl_FragCoord.xy/22.0)-.5; float dot_=smoothstep(.02,-.02,length(cell)-.11*(v/3.0+.65)); gl_FragColor=vec4(tint,dot_*.3*edge);`
    : `vec2 p=uv*3.0; for(int i=1;i<5;i++){p+=vec2(.6/float(i)*sin(float(i)*p.y+time*.35),.6/float(i)*cos(float(i)*p.x+time*.3));} float v=.5+.5*sin(p.x+p.y); gl_FragColor=vec4(tint,pow(v,3.0)*.22*edge);`;
  const material = new THREE.ShaderMaterial({transparent: true, depthWrite: false, uniforms: {time: {value: 0}, tint: {value: new THREE.Color(rim)}},
    vertexShader: 'varying vec2 uv_;void main(){uv_=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}',
    fragmentShader: `uniform float time;uniform vec3 tint;varying vec2 uv_;void main(){vec2 uv=uv_;float edge=smoothstep(0.0,.3,uv.y)*smoothstep(1.0,.65,uv.y);${shader}}`});
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(1500, 2600), material); plane.position.set(...at(540, 960, -800)); scene3d.add(plane);
  return t => { material.uniforms.time.value = t; };
}
