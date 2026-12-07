// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// Reusable Three.js root-zone cutaway. Timeline time drives every animated value.
import * as THREE from './three.module.min.js';

const host = document.querySelector('[data-atom-graphic="root-zone-cutaway-3d"]');
if (host) {
  const canvas = host.querySelector('canvas');
  const width = host.clientWidth || 510;
  const height = host.clientHeight || 1000;
  // HyperFrames captures frames through Chromium screenshots. Keep the current
  // WebGL buffer available until capture so the 3D layer is not omitted.
  const renderer = new THREE.WebGLRenderer({canvas, alpha: true, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance'});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, width / height, 0.1, 80);
  camera.position.set(0, 0.35, 15);
  scene.add(new THREE.HemisphereLight(0xe8f0d7, 0x203328, 2.2));
  const key = new THREE.DirectionalLight(0xffc574, 3.2);
  key.position.set(-4, 7, 8); scene.add(key);
  const fill = new THREE.PointLight(0x79c5ae, 22, 18);
  fill.position.set(3, 1, 5); scene.add(fill);
  const root = new THREE.Group(); scene.add(root);
  root.scale.set(0.82, 0.9, 0.86);
  const soilMaterial = new THREE.MeshStandardMaterial({color: 0x4e3928, roughness: 0.96});
  const lowerSoil = new THREE.Mesh(new THREE.BoxGeometry(5.5, 5.5, 1.5), soilMaterial);
  lowerSoil.position.set(0, -1.45, -0.9); root.add(lowerSoil);
  const topSoil = new THREE.Mesh(new THREE.BoxGeometry(5.5, 0.42, 1.6), new THREE.MeshStandardMaterial({color: 0x293c2a, roughness: 0.9}));
  topSoil.position.set(0, 1.35, -0.55); root.add(topSoil);
  const vineStem = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.085, 2.25, 14), new THREE.MeshStandardMaterial({color: 0x71854b, roughness: 0.82}));
  vineStem.position.set(0, 2.43, -0.42); root.add(vineStem);
  const leafMaterial = new THREE.MeshStandardMaterial({color: 0x718b50, roughness: 0.78, side: THREE.DoubleSide});
  for (const [x,y,rotation] of [[-0.38,2.7,-0.48],[0.39,3.02,0.44],[-0.3,3.42,-0.3],[0.31,3.62,0.36]]) {
    const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.34, 16, 12), leafMaterial);
    leaf.scale.set(1.25, 0.5, 0.12); leaf.position.set(x,y,-0.42); leaf.rotation.z=rotation; root.add(leaf);
  }
  const cutFace = new THREE.Mesh(new THREE.BoxGeometry(5.34, 3.75, 0.08), new THREE.MeshStandardMaterial({color: 0x765038, roughness: 0.95}));
  cutFace.position.set(0, -0.7, -0.08); root.add(cutFace);
  // Subtle strata give the soil volume readable depth without noisy decoration.
  for (let i = 0; i < 4; i++) {
    const line = new THREE.Mesh(new THREE.BoxGeometry(5.35, 0.025, 0.02), new THREE.MeshBasicMaterial({color: i % 2 ? 0x9c7045 : 0x355139, transparent: true, opacity: 0.62}));
    line.position.set(0, 0.62 - i * 0.78, 0.0); root.add(line);
  }
  const rootMaterial = new THREE.MeshStandardMaterial({color: 0xd9b878, roughness: 0.72});
  const rootCurves = [
    [[-0.55,1.5,0.12],[-0.48,.7,.22],[-.25,.0,.28],[-.62,-.8,.34]],
    [[-.2,1.5,.12],[-.08,.7,.26],[.22,.05,.3],[.62,-.75,.34]],
    [[.18,1.5,.12],[.32,.78,.2],[.14,.12,.28],[-.06,-.6,.34]],
    [[.52,1.5,.12],[.61,.65,.18],[.92,.05,.28],[1.1,-.55,.34]],
    [[.0,.35,.34],[-.72,.12,.4],[-1.0,-.24,.44],[-1.18,-.65,.45]],
    [[.22,.08,.34],[.72,-.18,.4],[.93,-.56,.45],[1.38,-.8,.48]],
  ];
  for (const points of rootCurves) {
    const curve = new THREE.CatmullRomCurve3(points.map(([x,y,z]) => new THREE.Vector3(x,y,z)));
    root.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 32, 0.035, 7, false), rootMaterial));
  }
  const sensor = new THREE.Group();
  const probe = new THREE.Mesh(new THREE.CylinderGeometry(.12,.18,2.0,20), new THREE.MeshStandardMaterial({color:0x9ca99a,metalness:.72,roughness:.25}));
  probe.position.set(1.68, .08, .46); sensor.add(probe);
  const sensorHead = new THREE.Mesh(new THREE.BoxGeometry(.72,.48,.5), new THREE.MeshStandardMaterial({color:0xe5b667,metalness:.24,roughness:.38}));
  sensorHead.position.set(1.68, 1.16, .46); sensor.add(sensorHead);
  const sensorFace = new THREE.Mesh(new THREE.BoxGeometry(.38,.13,.025), new THREE.MeshBasicMaterial({color:0x1b3429}));
  sensorFace.position.set(1.68,1.18,.72); sensor.add(sensorFace); root.add(sensor);
  const droplets = new THREE.Group(); root.add(droplets);
  const dropMaterial = new THREE.MeshStandardMaterial({color:0x77c9dc,metalness:.15,roughness:.18,emissive:0x14343b});
  for (let i=0;i<9;i++) {
    const drop = new THREE.Mesh(new THREE.SphereGeometry(.075 + (i%3)*.012,12,10),dropMaterial);
    drop.userData.phase = i / 9; drop.userData.x = -.9 + (i%3)*.75; droplets.add(drop);
  }
  function renderAt(progress=0) {
    const p = Math.max(0, Math.min(1, progress));
    root.rotation.y = -.16 + p * .32;
    root.position.y = Math.sin(p*Math.PI*2) * .045;
    droplets.children.forEach(drop => {
      const t = (p * .76 + drop.userData.phase) % 1;
      drop.position.set(drop.userData.x + Math.sin(t*6.28)*.08, .9 - t*3.3, .62 + Math.sin(t*3.14)*.06);
      drop.visible = t < .82;
    });
    renderer.render(scene,camera);
    window.__atomGraphicsReady = true;
    host.dataset.atomGraphicsReady = 'true';
    host.dataset.atomWebglRenderer = renderer.getContext().getParameter(renderer.getContext().RENDERER);
    host.dataset.atomDrawCalls = String(renderer.info.render.calls);
    host.dataset.atomTriangles = String(renderer.info.render.triangles);
  }
  const draw = () => {
    const timeline = window.__timelines?.['atom-newsletter-video'];
    const start = Number(host.dataset.start || 0), duration = Number(host.dataset.duration || 1);
    renderAt(timeline ? (timeline.time() - start) / duration : 0);
  };
  const attach = () => {
    const timeline = window.__timelines?.['atom-newsletter-video'];
    if (timeline) { timeline.eventCallback('onUpdate', draw); draw(); }
    else requestAnimationFrame(attach);
  };
  window.__atomGraphicsReady = false;
  attach();
}
