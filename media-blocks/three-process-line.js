// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// Reusable Three.js process line: 2 to 5 stations on a conveyor, artifacts that travel from station to station and stop at each one. It says nothing about
// a subject, so it serves any process. Timeline time drives every animated value (the same frame is the same picture).
import * as THREE from './three.module.min.js';

const host = document.querySelector('[data-atom-graphic="process-line-3d"]');
if (host) {
  const canvas = host.querySelector('canvas');
  const steps = Math.max(2, Math.min(5, Number(host.dataset.steps || 3)));
  const width = host.clientWidth || 510;
  const height = host.clientHeight || 1000;
  const css = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim();
  const accent = new THREE.Color(/^#[0-9a-f]{6}$/i.test(css) ? css : '#ff7757');
  // HyperFrames captures frames through Chromium screenshots: keep the WebGL buffer until the capture.
  const renderer = new THREE.WebGLRenderer({canvas, alpha: true, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance'});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 120);
  scene.add(new THREE.HemisphereLight(0xdfe7f2, 0x1a2230, 2.1));
  const key = new THREE.DirectionalLight(0xffffff, 2.6); key.position.set(-5, 9, 7); scene.add(key);
  const glow = new THREE.PointLight(accent, 30, 22); glow.position.set(2, 3, 4); scene.add(glow);
  const rim = new THREE.DirectionalLight(0x9db8ff, 1.6); rim.position.set(6, 5, -8); scene.add(rim);

  // The line runs from the bottom of the panel to the top, in depth: station i sits at distance i of the path.
  const length = 13;
  const pathAt = u => new THREE.Vector3(Math.sin(u * Math.PI * 1.2) * 0.9, 0.5, length / 2 - u * length);
  const line = new THREE.Group(); scene.add(line);
  const belt = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.16, length + 4), new THREE.MeshStandardMaterial({color: 0x232b38, metalness: 0.5, roughness: 0.45}));
  belt.position.set(0, 0.04, 0); line.add(belt);
  for (const side of [-1.3, 1.3]) {
    const rail = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.22, length + 4), new THREE.MeshStandardMaterial({color: 0x9aa7b8, metalness: 0.85, roughness: 0.25}));
    rail.position.set(side, 0.14, 0); line.add(rail);
  }
  const stations = [];
  for (let i = 0; i < steps; i++) {
    const station = new THREE.Group();
    const body = new THREE.Mesh(new THREE.BoxGeometry(2.3, 1.4, 1.3), new THREE.MeshStandardMaterial({color: 0x4a5a74, metalness: 0.45, roughness: 0.38}));
    body.position.y = 0.85; station.add(body);
    const cap = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.12, 1.5), new THREE.MeshStandardMaterial({color: accent, emissive: accent, emissiveIntensity: 0.25, metalness: 0.2, roughness: 0.4}));
    cap.position.y = 1.6; station.add(cap);
    for (let d = 0; d <= i; d++) { // one lamp more at each station: the order of the steps
      const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 10), new THREE.MeshStandardMaterial({color: 0xffffff, emissive: accent, emissiveIntensity: 0.1}));
      lamp.position.set(-0.85 + d * 0.34, 1.86, 0.5); station.add(lamp);
    }
    station.position.copy(pathAt(i / (steps - 1))); station.position.x += 0; station.position.y = 0;
    station.rotation.y = 0; line.add(station); stations.push(station);
  }
  const artifacts = [];
  for (let k = 0; k < 4; k++) {
    const cube = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.62, 0.62), new THREE.MeshStandardMaterial({color: 0xdfe6ef, emissive: accent, emissiveIntensity: 0, metalness: 0.3, roughness: 0.4}));
    cube.userData.offset = k / 4; line.add(cube); artifacts.push(cube);
  }
  const smooth = x => x * x * (3 - 2 * x);
  // The position of an artifact along the line: it moves between stations and rests at each one (stop and go).
  const travel = value => {
    const v = (((value % 1) + 1) % 1) * (steps - 1); const index = Math.floor(v); const local = v - index;
    return (index + smooth(Math.min(1, Math.max(0, (local - 0.25) / 0.5)))) / (steps - 1);
  };
  function renderAt(progress = 0) {
    const p = Math.max(0, Math.min(1, progress));
    const angle = -0.30 + p * 0.28;
    camera.position.set(Math.sin(angle) * 6.5, 10.2, 15.2 + Math.cos(angle) * 1.2);
    camera.lookAt(0, 0.5, 1.7); // a tall panel: aim a little nearer so the line fills it instead of sinking to its bottom
    artifacts.forEach(cube => {
      const u = travel(p * 1.15 + cube.userData.offset);
      const at = pathAt(Math.min(1, u)); cube.position.set(at.x, 0.55 + Math.abs(Math.sin(u * Math.PI * (steps - 1))) * 0.05, at.z);
      cube.rotation.y = u * Math.PI * 2;
      cube.material.emissiveIntensity = Math.min(1, u * 1.1) * 0.9; // an artifact that has gone through more stations glows more: it has been checked
      cube.visible = true;
    });
    stations.forEach((station, i) => {
      const near = Math.max(0, 1 - Math.abs(travel(p * 1.15) - i / (steps - 1)) * (steps - 1) * 1.6);
      station.children[1].material.emissiveIntensity = 0.25 + near * 0.9;
    });
    renderer.render(scene, camera);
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
    if (timeline) { const previous = timeline.eventCallback('onUpdate'); timeline.eventCallback('onUpdate', () => { if (previous) previous(); draw(); }); draw(); }
    else requestAnimationFrame(attach);
  };
  window.__atomGraphicsReady = false;
  attach();
}
