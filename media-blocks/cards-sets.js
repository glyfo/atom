// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// The set pieces of the cards engine: a verb that brings its own objects instead of moving the units. Each is drawn for a 1080x1920 frame and
// follows the time of its scene, so the same frame is the same picture. The ideas are those of the HyperFrames catalog pieces (glass hero, glass
// shards, exploded stack, bar chart, orbit card, extruded logo), laid out here for a vertical video.
import * as THREE from './three.module.min.js';
import {RoundedBoxGeometry} from './jsm/geometries/RoundedBoxGeometry.js';
import {TextGeometry} from './jsm/geometries/TextGeometry.js';
import {Font} from './jsm/loaders/FontLoader.js';
import FONT from './font.js';

export const SET_VERBS = ['lanes', 'status', 'versus', 'steps', 'hero', 'shards', 'portal', 'stack', 'code', 'bars', 'chart', 'card', 'blocks', 'ring', 'logo'];

export function createSets({scene3d, stage, colors, at}) {
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), out = x => 1 - Math.pow(1 - x, 4), L = (a, b, x) => a + (b - a) * x;
  const font = new Font(FONT);
  const FACE = '-apple-system,"SF Pro Display","Helvetica Neue",Inter,sans-serif';
  const glass = tint => new THREE.MeshPhysicalMaterial({color: tint, metalness: 0, roughness: .04, transmission: 1, thickness: 90, ior: 1.45, clearcoat: 1, iridescence: .5, iridescenceIOR: 1.3, transparent: true});
  const solid = (colour, glow = 0) => new THREE.MeshPhysicalMaterial({color: colour, roughness: .32, metalness: .35, clearcoat: 1, clearcoatRoughness: .18, emissive: colour, emissiveIntensity: glow, transparent: true});
  const painted = (width, height, draw) => {
    const canvas = document.createElement('canvas'); canvas.width = width * 2; canvas.height = height * 2;
    const g = canvas.getContext('2d'); g.scale(2, 2); draw(g);
    const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 8; return map;
  };
  const node = css => { const e = document.createElement('div'); e.style.cssText = 'position:absolute;opacity:0;' + css; stage.appendChild(e); return e; };
  // one word as large as the frame takes it
  const bigWord = text => painted(1000, 360, g => {
    let px = 330; do { g.font = `800 ${px}px ${FACE}`; px -= 6; } while (g.measureText(text).width > 960 && px > 60);
    g.fillStyle = '#f5f5f7'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 500, 180);
  });
  const wrap = (g, text, width) => { const lines = []; let line = ''; for (const word of text.split(' ')) { const next = line ? line + ' ' + word : word; if (g.measureText(next).width > width && line) { lines.push(line); line = word; } else line = next; } lines.push(line); return lines; };

  const BUILD = {
    hero(card, group) {
      const word = new THREE.Mesh(new THREE.PlaneGeometry(1000, 360), new THREE.MeshBasicMaterial({map: bigWord(card.word), transparent: true, toneMapped: false}));
      word.position.set(...at(540, 1100, -60));
      const lens = new THREE.Mesh(new THREE.SphereGeometry(190, 96, 64), glass(0xffffff));
      group.add(word, lens);
      return t => { const p = out(cl(t / 3.2)); lens.position.set(...at(L(-120, 640, p), 1100 + Math.sin(t * 1.3) * 30, 210)); lens.scale.set(1, 1.04 + Math.sin(t * 2) * .02, .72);
        word.scale.setScalar(L(1.14, 1, out(cl(t / 1.2)))); };
    },
    shards(card, group) {
      const word = new THREE.Mesh(new THREE.PlaneGeometry(1000, 360), new THREE.MeshBasicMaterial({map: bigWord(card.word), transparent: true, toneMapped: false, depthWrite: false}));
      word.position.set(...at(540, 1120, 90));
      let seed = 17; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      const pieces = [];
      for (let row = 0; row < 3; row++) for (let col = 0; col < 5; col++) for (let half = 0; half < 2; half++) {
        const w = 190, h = 170, x = 140 + col * w, y = 950 + row * h;
        const pts = half ? [[w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]] : [[-w / 2, -h / 2], [w / 2, -h / 2], [-w / 2, h / 2]];
        const shape = new THREE.Shape(pts.map(([px, py]) => new THREE.Vector2(px * .94, py * .94)));
        const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, {depth: 14, bevelEnabled: true, bevelSize: 3, bevelThickness: 3, bevelSegments: 2}), glass(rnd() > .5 ? 0xd8e2ff : 0xffffff));
        mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 40), new THREE.LineBasicMaterial({color: 0xc8d4ff, transparent: true, opacity: 1}))); group.add(mesh); pieces.push({mesh, home: at(x, y, 0), from: [(rnd() - .5) * 1600, (rnd() - .5) * 2200, rnd() * 900], turn: [rnd() * 5 - 2.5, rnd() * 5 - 2.5, rnd() * 3 - 1.5], delay: rnd() * .45});
      }
      group.add(word);
      return t => { for (const s of pieces) { const p = out(cl((t - s.delay) / 1.2)); s.mesh.position.set(L(s.from[0], s.home[0], p), L(s.from[1], s.home[1], p), L(s.from[2], s.home[2], p));
          s.mesh.rotation.set(s.turn[0] * (1 - p), s.turn[1] * (1 - p), s.turn[2] * (1 - p)); }
        word.material.opacity = out(cl((t - .9) / .5)); };
    },
    stack(card, group) {
      const n = card.layers.length, gap = Math.min(280, 900 / n);
      const slabs = card.layers.map((text, k) => {
        const slab = new THREE.Group(), lit = k === (card.highlight ?? n - 1), colour = lit ? colors[card.tone || 'good'] : '#5a5f73';
        const body = new THREE.Mesh(new RoundedBoxGeometry(400, 44, 400, 4, 16), solid(colour, lit ? .25 : 0)); body.castShadow = body.receiveShadow = true;
        slab.add(body); slab.rotation.set(.52, .78, 0, 'XYZ'); group.add(slab);
        const label = node(`left:680px;width:360px;font:700 56px/1.15 ${FACE};color:#f5f5f7;border-left:4px solid ${colour};padding:6px 0 6px 22px`);
        label.textContent = text;
        return {slab, label, k};
      });
      return (t, a) => { const spread = out(cl((t - .2) / 1.1));
        for (const {slab, label, k} of slabs) { const y = 1150 + (k - (n - 1) / 2) * L(48, gap, spread); slab.position.set(...at(340, y, 0));
          const show = out(cl((t - .8 - k * .35) / .4)); label.style.opacity = show * a; label.style.top = (y - 34) + 'px'; label.style.transform = `translateX(${(1 - show) * 40}px)`; } };
    },
    bars(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, step = Math.min(330, 930 / n), thick = Math.min(130, step * .46), y0 = 1150 - (n - 1) * step / 2;
      const rows = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? 0), colour = lit ? colors[card.tone || 'good'] : '#8b90a4';
        const bar = new THREE.Mesh(new RoundedBoxGeometry(1, thick, 80, 4, 14), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const label = node(`left:80px;width:920px;font:700 54px ${FACE};color:#a1a1a6`); label.textContent = item.label;
        const value = node(`white-space:nowrap;font:800 ${Math.min(96, thick * .78)}px ${FACE};color:${colour}`);
        value.textContent = String(item.text ?? item.value);
        return {bar, label, value, item, k};
      });
      let fitted = 0; const room = () => fitted || (fitted = Math.min(640, 892 - Math.max(...rows.map(r => r.value.offsetWidth))));
      return (t, a) => { room(); for (const {bar, label, value, item, k} of rows) { const y = y0 + k * step, p = out(cl((t - .25 - k * .18) / 1.1)), width = Math.max(14, room() * item.value / top * p);
          bar.scale.x = width; bar.position.set(...at(80 + width / 2, y + thick / 2, 0));
          label.style.opacity = value.style.opacity = a * out(cl((t - .2 - k * .18) / .3)); label.style.top = (y - 76) + 'px';
          value.style.left = (80 + width + 28) + 'px'; value.textContent = String(item.text ?? item.value); value.style.top = (y + thick / 2 - value.offsetHeight / 2) + 'px'; value.style.visibility = p > .98 ? 'visible' : 'hidden'; } };
    },
    card(card, group) {
      const probe = document.createElement('canvas').getContext('2d');
      probe.font = `800 92px ${FACE}`; const titles = wrap(probe, card.title, 720); probe.font = `500 60px ${FACE}`; const bodies = wrap(probe, card.body, 720);
      const high = 270 + titles.length * 106 + 50 + bodies.length * 82;
      const face = painted(860, high, g => {
        const accent = colors[card.tone || 'good']; g.fillStyle = '#14161f'; g.beginPath(); g.roundRect(0, 0, 860, high, 52); g.fill();
        g.fillStyle = accent; g.fillRect(70, 96, 130, 14);
        g.fillStyle = '#f5f5f7'; g.font = `800 92px ${FACE}`; let y = 240; for (const line of titles) { g.fillText(line, 70, y); y += 106; }
        g.fillStyle = '#c3c7d1'; g.font = `500 60px ${FACE}`; y += 50; for (const line of bodies) { g.fillText(line, 70, y); y += 82; }
      });
      const panel = new THREE.Group();
      const body = new THREE.Mesh(new RoundedBoxGeometry(880, high + 20, 36, 6, 18), solid('#232634')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(860, high), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 20;
      panel.add(body, front); group.add(panel);
      return t => { const p = out(cl(t / 1.3)); panel.position.set(...at(540 + (1 - p) * 500, 1165, -(1 - p) * 500)); panel.rotation.set(L(.25, .03, p), L(-1.15, -.1, p) + Math.sin(t * .7) * .06, 0); };
    },
    logo(card, group) {
      const geometry = new TextGeometry(card.word, {font, size: 200, depth: 70, curveSegments: 10, bevelEnabled: true, bevelThickness: 8, bevelSize: 5, bevelSegments: 5});
      geometry.center(); geometry.computeBoundingBox();
      const width = geometry.boundingBox.max.x - geometry.boundingBox.min.x, fit = Math.min(1, 900 / width);
      const chrome = new THREE.MeshPhysicalMaterial({color: 0xe8eaf2, metalness: 1, roughness: .18, clearcoat: 1, transparent: true});
      const mesh = new THREE.Mesh(geometry, chrome); mesh.castShadow = true; group.add(mesh);
      const sweep = new THREE.PointLight(colors.accent, 0, 0, 1.6); group.add(sweep);
      return t => { const p = out(cl(t / 1.8)); mesh.position.set(...at(540, 1100, 0)); mesh.scale.setScalar(fit * L(.86, 1, p)); mesh.rotation.set(L(.2, 0, p), L(-1.0, 0, p) + Math.sin(t * .8) * .05, 0);
        sweep.position.set(...at(L(-200, 1280, cl((t - .6) / 2.2)), 1000, 220)); sweep.intensity = 9000 * Math.sin(Math.PI * cl((t - .6) / 2.2)); };
    },
  };

  Object.assign(BUILD, {
    portal(card, group) {
      const word = new THREE.Mesh(new THREE.PlaneGeometry(1000, 360), new THREE.MeshBasicMaterial({map: bigWord(card.word), transparent: true, toneMapped: false}));
      const frames = Array.from({length: 9}, () => { const f = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(760, 620)), new THREE.LineBasicMaterial({color: colors.accent, transparent: true})); group.add(f); return f; });
      group.add(word);
      return t => { frames.forEach((f, k) => { const u = (k / 9 + t * .16) % 1; f.position.set(...at(540, 1130, -1600 + u * 1750)); f.rotation.z = (1 - u) * .5; f.material.opacity = Math.sin(Math.PI * u) * .8; });
        const p = out(cl((t - .5) / 1.1)); word.position.set(...at(540, 1130, L(-900, 40, p))); word.material.opacity = p; };
    },
    code(card, group) {
      const high = Math.min(980, 170 + card.lines.length * 134);
      const face = painted(940, high, g => {
        g.fillStyle = '#0d1017'; g.beginPath(); g.roundRect(0, 0, 940, high, 36); g.fill();
        ['#ff5f57', '#febc2e', '#28c840'].forEach((c, i) => { g.fillStyle = c; g.beginPath(); g.arc(56 + i * 42, 56, 12, 0, 7); g.fill(); });
        let px = 66; const longest = card.lines.reduce((a, b) => a.length > b.length ? a : b, '');
        do { g.font = `500 ${px}px ui-monospace,Menlo,Consolas,monospace`; px -= 2; } while (g.measureText(longest).width > 850 && px > 30);
        card.lines.forEach((line, i) => { g.fillStyle = i === (card.highlight ?? -1) ? colors[card.tone || 'good'] : '#c9d1e3'; g.fillText(line, 48, 196 + i * 134); });
      });
      const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(960, high + 20, 34, 5, 16), solid('#1b1f2b')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(940, high), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 19;
      panel.add(body, front); group.add(panel);
      return t => { const p = out(cl(t / 1.3)); panel.position.set(...at(540, 1140 + (1 - p) * 420, 0)); panel.rotation.set(L(-.9, -.03, p), Math.sin(t * .6) * .05, 0); };
    },
    chart(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, col = 920 / n, base = 1500;
      const bars = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? n - 1), colour = lit ? colors[card.tone || 'good'] : '#8b90a4', x = 80 + col * (k + .5);
        const bar = new THREE.Mesh(new RoundedBoxGeometry(col * .52, 1, 80, 4, 12), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const value = node(`width:${col}px;text-align:center;white-space:nowrap;font:800 ${Math.min(76, col * .3)}px ${FACE};color:${colour}`), label = node(`width:${col}px;text-align:center;font:700 ${Math.min(46, col * .18)}px/1.2 ${FACE};color:#a1a1a6`);
        label.textContent = item.label; return {bar, value, label, item, k, x};
      });
      const line = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({color: colors.accent})); group.add(line);
      return (t, a) => { const tops = [];
        for (const {bar, value, label, item, k, x} of bars) { const p = out(cl((t - .2 - k * .16) / 1)), h = Math.max(8, 680 * item.value / top * p);
          bar.scale.y = h; bar.position.set(...at(x, base - h / 2, 0)); tops.push(new THREE.Vector3(...at(x, base - h - 96, 60)));
          value.style.cssText += `;left:${x - col / 2}px;top:${base - h - 104}px`; value.textContent = p > .98 ? String(item.text ?? item.value) : ''; value.style.opacity = a;
          label.style.left = (x - col / 2) + 'px'; label.style.top = (base + 22) + 'px'; label.style.opacity = a; }
        const drawn = Math.max(2, Math.ceil(n * cl((t - 1.2) / .9))); line.geometry.setFromPoints(tops.slice(0, drawn)); line.visible = t > 1.2; };
    },
    blocks(card, group) {
      const n = card.layers.length, cols = n > 3 ? 2 : 1, rows = Math.ceil(n / cols), w = cols === 2 ? 440 : 760, h = Math.min(340, 920 / rows - 30);
      const blocks = card.layers.map((text, k) => {
        const lit = k === (card.highlight ?? n - 1), face = painted(w, h, g => { g.fillStyle = lit ? colors[card.tone || 'good'] : '#2a2e3f'; g.fillRect(0, 0, w, h);
          g.fillStyle = lit ? '#0b0b0f' : '#f5f5f7'; g.font = `800 66px ${FACE}`; g.textAlign = 'center'; g.textBaseline = 'middle'; const lines = wrap(g, text, w - 60); lines.forEach((s, i) => g.fillText(s, w / 2, h / 2 + (i - (lines.length - 1) / 2) * 76)); });
        const block = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(w + 16, h + 16, 120, 5, 22), solid(lit ? colors[card.tone || 'good'] : '#2a2e3f')); body.castShadow = true;
        const front = new THREE.Mesh(new THREE.PlaneGeometry(w - 20, h - 20), new THREE.MeshBasicMaterial({map: face, toneMapped: false, transparent: true})); front.position.z = 62;
        block.add(body, front); group.add(block); return {block, k};
      });
      return t => { for (const {block, k} of blocks) { const p = out(cl((t - k * .14) / .9)), x = 540 + (cols === 2 ? (k % 2 - .5) * 480 : 0), y = 1150 + (Math.floor(k / cols) - (rows - 1) / 2) * (h + 40);
          block.position.set(...at(x, y, L(-900, 0, p) + Math.sin(t * 2.2 - k * .7) * 34 * p)); block.rotation.set(L(-1.4, 0, p), Math.sin(t * 1.1 - k) * .08, 0); block.visible = p > .02; } };
    },
    ring(card, group) {
      const words = card.layers, centre = 1140, hub = new THREE.Mesh(new THREE.TorusGeometry(320, 7, 12, 160), solid(colors.accent, 1.1)); group.add(hub);
      const heart = new THREE.Mesh(new THREE.IcosahedronGeometry(card.hub ? 66 : 90, 1), solid(colors.accent, 1.6)); group.add(heart);
      const name = node(`left:390px;width:300px;text-align:center;font:800 44px/1.1 ${FACE};color:${colors.accent}`); name.textContent = card.hub || '';
      const chips = words.map((text, k) => {
        const lit = k === (card.highlight ?? -1), face = painted(400, 150, g => { g.fillStyle = lit ? colors[card.tone || 'good'] : '#232839'; g.beginPath(); g.roundRect(3, 3, 394, 144, 72); g.fill();
          g.strokeStyle = '#8fa3ff'; g.lineWidth = 5; g.stroke(); g.fillStyle = lit ? '#0b0b0f' : '#ffffff'; g.font = `800 62px ${FACE}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 200, 78); });
        const chip = new THREE.Mesh(new THREE.PlaneGeometry(400, 150), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); group.add(chip); return chip;
      });
      return (t, a) => { hub.position.set(...at(540, centre, -40)); heart.position.set(...at(540, centre - (card.hub ? 40 : 0), 0)); heart.rotation.set(t * .7, t, 0); name.style.top = (centre + 40) + 'px'; name.style.opacity = a;
        chips.forEach((chip, k) => { const a = k / words.length * Math.PI * 2 + Math.sin(t * .6) * .12, p = out(cl((t - k * .15) / .7));
          chip.position.set(...at(540 + Math.sin(a) * 310 * p, centre - Math.cos(a) * 340 * p, 40)); chip.material.opacity = p; }); };
    },
  });

  const WHO = {ai: colors.accent, code: '#8fa3ff', rules: '#8fa3ff', person: colors.good};
  Object.assign(BUILD, {
    steps(card, group) {
      const n = card.items.length, height = Math.min(168, (980 - (n - 1) * 22) / n), top = 1130 - (n * height + (n - 1) * 22) / 2;
      const rows = card.items.map((item, k) => {
        const colour = WHO[String(item.by || '').toLowerCase()] || colors.base, y = top + k * (height + 22) + height / 2;
        const slab = new THREE.Mesh(new RoundedBoxGeometry(930, height, 40, 5, 26), solid('#171b2b')); slab.castShadow = slab.receiveShadow = true; group.add(slab);
        const edge = new THREE.Mesh(new RoundedBoxGeometry(14, height - 36, 44, 3, 6), solid(colour, .5)); group.add(edge);
        const label = node(`left:236px;width:560px;font:700 ${Math.min(52, height * .36)}px/1.1 ${FACE};color:#f5f5f7`); label.textContent = item.label;
        const number = node(`left:128px;width:80px;font:800 ${Math.min(50, height * .34)}px ${FACE};color:#6f7590`); number.textContent = String(k + 1);
        const who = node(`right:96px;font:800 30px ${FACE};letter-spacing:.08em;text-transform:uppercase;padding:10px 18px;border-radius:30px;border:3px solid ${colour};color:${colour}`); who.textContent = item.by || '';
        return {slab, edge, label, number, who, y, k};
      });
      const token = node(`left:40px;font:800 30px ${FACE};padding:10px 18px;border-radius:30px;background:${colors[card.tone || 'good']};color:#0b0b0f;white-space:nowrap;z-index:2`);
      token.textContent = card.label || '';
      const stop = card.fix ? (card.highlight ?? 0) : n - 1;
      const fix = node(`left:236px;width:560px;font:800 ${Math.min(34, height * .24)}px ${FACE};color:${colors.good}`); fix.textContent = card.fix ? `\u2713 ${card.fix}` : '';
      return (t, a) => { const walk = cl((t - .7) / Math.max(1.4, stop * .45)) * stop, caught = card.fix ? out(cl((t - 1.4 - stop * .45) / .4)) : 0;
        for (const {slab, edge, label, number, who, y, k} of rows) { const p = out(cl((t - k * .1) / .7)), lit = walk >= k - .05 && t > .7, x = 540 + (1 - p) * 700;
          slab.position.set(...at(x, y, lit ? 24 : -10)); edge.position.set(...at(x - 446, y, lit ? 30 : -6)); slab.material.emissive.set(lit ? '#1c2440' : '#000000'); slab.material.emissiveIntensity = lit ? .7 : 0;
          label.style.opacity = number.style.opacity = a * p; who.style.opacity = item_has(card.items[k]) * a * p * (lit ? 1 : .45);
          const height_ = label.offsetHeight, up = card.fix && k === stop ? 22 : 0; label.style.top = (y - height_ / 2 - up * caught) + 'px';
          if (card.fix && k === stop) { fix.style.top = (y - up + height_ / 2 + 4) + 'px'; fix.style.opacity = a * caught; slab.material.emissive.set(caught > .5 ? '#123a27' : '#4a1512'); slab.material.emissiveIntensity = lit ? .9 : 0; } number.style.top = (y - number.offsetHeight / 2) + 'px'; who.style.top = (y - who.offsetHeight / 2) + 'px'; }
        token.style.top = (top - 74) + 'px'; token.style.opacity = card.label && t > .7 ? a : 0; };
    },
    one(card, group) {
      const tone = colors[card.tone || 'good'], checks = card.checks || [];
      const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(860, 250, 50, 6, 34), solid('#171b2b', .0)); body.castShadow = true; panel.add(body); group.add(panel);
      const name = node(`left:150px;width:600px;text-wrap:balance;font:800 56px/1.1 ${FACE};color:#f5f5f7`); name.textContent = card.label;
      const seal = new THREE.Mesh(new THREE.CylinderGeometry(78, 78, 30, 64), solid(tone, .35)); seal.rotation.x = Math.PI / 2; group.add(seal);
      const mark = node(`font:800 84px ${FACE};color:#0b0b0f;width:160px;text-align:center`); mark.textContent = card.open ? '?' : '\u2713';
      const rows = checks.map((text, k) => { const bar = new THREE.Mesh(new RoundedBoxGeometry(860, 130, 30, 5, 24), solid('#12162a')); bar.castShadow = true; group.add(bar);
        const e = node(`left:200px;width:700px;font:700 46px ${FACE};color:#f5f5f7`); e.textContent = text; const tick = node(`left:132px;font:800 52px ${FACE};color:${tone}`); tick.textContent = card.open ? '\u2192' : '\u2713'; return {bar, e, tick, k}; });
      return (t, a) => { const p = out(cl(t / .8)); panel.position.set(...at(540, 860 - (1 - p) * 120, 0)); name.style.opacity = a * p; name.style.top = (860 - name.offsetHeight / 2) + 'px';
        const stamp = out(cl((t - .8) / .35)); seal.position.set(...at(892, 860 - 120, 80)); seal.scale.setScalar(Math.max(.001, stamp * (1 + Math.sin(Math.PI * cl((t - .8) / .5)) * .35)));
        mark.style.opacity = a * stamp; mark.style.left = '812px'; mark.style.top = (740 - 54) + 'px';
        for (const {bar, e, tick, k} of rows) { const q = out(cl((t - 1.1 - k * .3) / .5)), y = 1070 + k * 152; bar.position.set(...at(540, y, L(-260, 0, q))); bar.visible = q > .02;
          e.style.opacity = tick.style.opacity = a * q; e.style.top = (y - e.offsetHeight / 2) + 'px'; tick.style.top = (y - tick.offsetHeight / 2) + 'px'; } };
    },
  });
  Object.assign(BUILD, {
    versus(card, group) {
      const sides = card.items.map((item, k) => {
        const colour = k ? colors.bad : colors.base;
        const face = painted(440, 620, g => { g.fillStyle = '#131726'; g.beginPath(); g.roundRect(0, 0, 440, 620, 40); g.fill(); g.fillStyle = colour; g.fillRect(48, 64, 90, 10);
          g.textAlign = 'left'; g.fillStyle = '#a1a1a6'; g.font = `700 40px ${FACE}`; wrap(g, item.label, 350).forEach((s, i) => g.fillText(s, 48, 150 + i * 50));
          let px = 118; g.fillStyle = k ? colour : '#f5f5f7'; do { g.font = `800 ${px}px ${FACE}`; px -= 6; } while (wrap(g, String(item.value), 350).some(s => g.measureText(s).width > 350) && px > 44);
          wrap(g, String(item.value), 350).forEach((s, i) => g.fillText(s, 48, 380 + i * (px + 14))); });
        const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(456, 636, 40, 5, 30), solid(k ? '#3a1c22' : '#232736')); body.castShadow = true;
        const front = new THREE.Mesh(new THREE.PlaneGeometry(440, 620), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 22;
        panel.add(body, front); group.add(panel); return {panel, k};
      });
      const sign = node(`left:470px;width:140px;height:140px;border-radius:70px;background:${colors.bad};color:#0b0b0f;text-align:center;font:800 96px/132px ${FACE};z-index:2`); sign.textContent = '\u2260';
      return (t, a) => { for (const {panel, k} of sides) { const p = out(cl((t - k * .45) / .8)), x = 540 + (k ? 1 : -1) * 244; panel.position.set(...at(x + (1 - p) * (k ? 700 : -700), 1130, 0)); panel.rotation.set(0, (k ? -.1 : .1) * p, 0); }
        const q = out(cl((t - 1.05) / .35)); sign.style.top = '752px'; sign.style.opacity = a * q; sign.style.transform = `scale(${L(2.2, 1, q)})`; };
    },
  });
  Object.assign(BUILD, {
    // two ways of doing the same work, side by side: the same thing walks down both, and nothing is ticked
    lanes(card, group) {
      const lanes = card.items.map((item, k) => {
        const colour = k ? colors[card.tone || 'good'] : '#8b90a4', x = 540 + (k ? 1 : -1) * 232, n = item.steps.length, height = Math.min(170, 720 / n);
        const head = node(`left:${x - 210}px;width:420px;text-align:center;font:800 46px ${FACE};color:${colour}`); head.textContent = item.label;
        const rows = item.steps.map((text, i) => {
          const y = 860 + i * (height + 26) + height / 2, slab = new THREE.Mesh(new RoundedBoxGeometry(420, height, 40, 5, 26), solid('#171b2b')); slab.castShadow = true; group.add(slab);
          const label = node(`left:${x - 190}px;width:380px;text-align:center;font:700 44px/1.15 ${FACE};color:#f5f5f7;text-wrap:balance`); label.textContent = text; return {slab, label, y};
        });
        const token = node(`width:420px;left:${x - 210}px;text-align:center;font:800 32px ${FACE};z-index:2`), chip = document.createElement('span');
        chip.style.cssText = `display:inline-block;padding:8px 22px;border-radius:30px;background:${colour};color:#0b0b0f`; chip.textContent = card.label || ''; token.appendChild(chip);
        return {x, head, rows, token, height};
      });
      return (t, a) => { for (const [k, {x, head, rows, token, height}] of lanes.entries()) { const p = out(cl((t - k * .3) / .7)), walk = cl((t - 1) / 2) * (rows.length - 1);
          head.style.opacity = a * p; head.style.top = '770px';
          rows.forEach(({slab, label, y}, i) => { const q = out(cl((t - k * .3 - i * .12) / .7)), lit = walk >= i - .05 && t > 1; slab.position.set(...at(x, y + (1 - q) * 500, lit ? 24 : -10)); slab.material.emissive.set(lit ? '#1c2440' : '#000000'); slab.material.emissiveIntensity = lit ? .7 : 0;
            label.style.opacity = a * q; label.style.top = (y - label.offsetHeight / 2) + 'px'; });
          token.style.top = (rows[0].y + walk * (height + 26) - height / 2 - 24) + 'px'; token.style.opacity = card.label && t > 1 ? a : 0; } };
    },
    // what is claimed, over what the record still says
    status(card, group) {
      const panels = card.items.map((item, k) => {
        const colour = k ? colors.bad : colors.good, y = k ? 1340 : 880;
        const body = new THREE.Mesh(new RoundedBoxGeometry(900, 300, 46, 5, 34), solid('#171b2b')); body.castShadow = true; group.add(body);
        const label = node(`left:130px;width:820px;font:700 46px ${FACE};color:#a1a1a6`); label.textContent = item.label;
        const value = node(`left:130px;width:820px;white-space:nowrap;font:800 110px ${FACE};color:${colour}`); value.textContent = item.value;
        return {body, label, value, y, k};
      });
      const sign = node(`left:470px;width:140px;height:140px;border-radius:70px;background:${colors.bad};color:#0b0b0f;text-align:center;font:800 96px/132px ${FACE};z-index:2`); sign.textContent = '\u2260';
      return (t, a) => { for (const {body, label, value, y, k} of panels) { const p = out(cl((t - k * .9) / .7)); body.position.set(...at(540, y + (1 - p) * 300, 0));
          for (let px = 110; px > 56 && value.scrollWidth > value.clientWidth + 1; px -= 6) value.style.fontSize = (px - 6) + 'px';
          label.style.opacity = value.style.opacity = a * p; label.style.top = (y - 110) + 'px'; value.style.top = (y - 30) + 'px'; }
        const q = out(cl((t - 1.7) / .35)); sign.style.top = '1040px'; sign.style.opacity = a * q; sign.style.transform = `scale(${L(2.2, 1, q)})`; };
    },
  });
  const item_has = item => (item.by ? 1 : 0);

  const built = new Map();
  const nodesBefore = () => [...stage.children];
  return {
    // the objects of a scene, made once
    prepare(scenes) {
      scenes.forEach((card, index) => {
        if (!BUILD[card.verb] || (card.verb === 'one' && !card.label)) return;
        const before = new Set(nodesBefore()), group = new THREE.Group(); group.visible = false; scene3d.add(group);
        const update = BUILD[card.verb](card, group);
        built.set(index, {group, update, nodes: nodesBefore().filter(e => !before.has(e))});
      });
    },
    seek(current, since) {
      for (const [index, set] of built) {
        const on = index === current; set.group.visible = on;
        if (!on) { for (const e of set.nodes) e.style.opacity = 0; continue; }
        const a = out(cl(since / .35));
        set.group.traverse(o => { if (o.material && o.userData.fade !== false) { o.material.transparent = true; } });
        set.update(since, a);
      }
    },
  };
}
