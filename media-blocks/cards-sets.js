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

export const SET_VERBS = ['hero', 'shards', 'portal', 'stack', 'code', 'bars', 'chart', 'card', 'blocks', 'ring', 'logo'];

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
      const n = card.layers.length, gap = Math.min(230, 820 / n);
      const slabs = card.layers.map((text, k) => {
        const slab = new THREE.Group(), lit = k === (card.highlight ?? n - 1), colour = lit ? colors[card.tone || 'good'] : '#5a5f73';
        const body = new THREE.Mesh(new RoundedBoxGeometry(330, 34, 330, 4, 16), solid(colour, lit ? .25 : 0)); body.castShadow = body.receiveShadow = true;
        slab.add(body); slab.rotation.set(.52, .78, 0, 'XYZ'); group.add(slab);
        const label = node(`left:640px;width:380px;font:700 44px/1.15 ${FACE};color:#f5f5f7;border-left:4px solid ${colour};padding:6px 0 6px 22px`);
        label.textContent = text;
        return {slab, label, k};
      });
      return (t, a) => { const spread = out(cl((t - .2) / 1.1));
        for (const {slab, label, k} of slabs) { const y = 1150 + (k - (n - 1) / 2) * L(48, gap, spread); slab.position.set(...at(330, y, 0));
          const show = out(cl((t - .8 - k * .35) / .4)); label.style.opacity = show * a; label.style.top = (y - 34) + 'px'; label.style.transform = `translateX(${(1 - show) * 40}px)`; } };
    },
    bars(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, step = Math.min(200, 900 / n), y0 = 1160 - (n - 1) * step / 2;
      const rows = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? 0), colour = lit ? colors[card.tone || 'good'] : '#8b90a4';
        const bar = new THREE.Mesh(new RoundedBoxGeometry(1, 62, 70, 4, 14), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const label = node(`left:100px;width:880px;font:600 40px ${FACE};color:#a1a1a6`); label.textContent = item.label;
        const value = node(`white-space:nowrap;font:800 52px ${FACE};color:${colour}`);
        return {bar, label, value, item, k};
      });
      return (t, a) => { for (const {bar, label, value, item, k} of rows) { const y = y0 + k * step, p = out(cl((t - .25 - k * .18) / 1.1)), width = Math.max(14, 580 * item.value / top * p);
          bar.scale.x = width; bar.position.set(...at(100 + width / 2, y + 30, 0));
          label.style.opacity = value.style.opacity = a * out(cl((t - .2 - k * .18) / .3)); label.style.top = (y - 58) + 'px';
          value.style.left = (100 + width + 24) + 'px'; value.style.top = y + 'px'; value.textContent = p > .98 ? String(item.text ?? item.value) : ''; } };
    },
    card(card, group) {
      const face = painted(760, 880, g => {
        const accent = colors[card.tone || 'good']; g.fillStyle = '#14161f'; g.beginPath(); g.roundRect(0, 0, 760, 880, 52); g.fill();
        g.fillStyle = accent; g.fillRect(70, 96, 110, 12);
        g.fillStyle = '#f5f5f7'; g.font = `800 78px ${FACE}`; let y = 230; for (const line of wrap(g, card.title, 620)) { g.fillText(line, 70, y); y += 90; }
        g.fillStyle = '#a1a1a6'; g.font = `500 48px ${FACE}`; y += 40; for (const line of wrap(g, card.body, 620)) { g.fillText(line, 70, y); y += 66; }
      });
      const panel = new THREE.Group();
      const body = new THREE.Mesh(new RoundedBoxGeometry(780, 900, 36, 6, 18), solid('#232634')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(760, 880), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 20;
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
      const face = painted(900, 660, g => {
        g.fillStyle = '#0d1017'; g.beginPath(); g.roundRect(0, 0, 900, 660, 36); g.fill();
        ['#ff5f57', '#febc2e', '#28c840'].forEach((c, i) => { g.fillStyle = c; g.beginPath(); g.arc(52 + i * 40, 52, 11, 0, 7); g.fill(); });
        g.font = '500 38px ui-monospace,Menlo,Consolas,monospace';
        card.lines.forEach((line, i) => { g.fillStyle = i === (card.highlight ?? -1) ? colors[card.tone || 'good'] : '#c9d1e3'; g.fillText(line, 48, 150 + i * 72); });
      });
      const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(920, 680, 34, 5, 16), solid('#1b1f2b')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(900, 660), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 19;
      panel.add(body, front); group.add(panel);
      return t => { const p = out(cl(t / 1.3)); panel.position.set(...at(540, 1150 + (1 - p) * 420, 0)); panel.rotation.set(L(-.9, -.06, p), Math.sin(t * .6) * .09, 0); };
    },
    chart(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, col = 860 / n, base = 1520;
      const bars = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? n - 1), colour = lit ? colors[card.tone || 'good'] : '#8b90a4', x = 110 + col * (k + .5);
        const bar = new THREE.Mesh(new RoundedBoxGeometry(col * .52, 1, 80, 4, 12), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const value = node(`width:${col}px;text-align:center;white-space:nowrap;font:800 44px ${FACE};color:${colour}`), label = node(`width:${col}px;text-align:center;font:600 30px/1.2 ${FACE};color:#a1a1a6`);
        label.textContent = item.label; return {bar, value, label, item, k, x};
      });
      const line = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({color: colors.accent})); group.add(line);
      return (t, a) => { const tops = [];
        for (const {bar, value, label, item, k, x} of bars) { const p = out(cl((t - .2 - k * .16) / 1)), h = Math.max(8, 620 * item.value / top * p);
          bar.scale.y = h; bar.position.set(...at(x, base - h / 2, 0)); tops.push(new THREE.Vector3(...at(x, base - h - 96, 60)));
          value.style.cssText += `;left:${x - col / 2}px;top:${base - h - 66}px`; value.textContent = p > .98 ? String(item.text ?? item.value) : ''; value.style.opacity = a;
          label.style.left = (x - col / 2) + 'px'; label.style.top = (base + 22) + 'px'; label.style.opacity = a; }
        const drawn = Math.max(2, Math.ceil(n * cl((t - 1.2) / .9))); line.geometry.setFromPoints(tops.slice(0, drawn)); line.visible = t > 1.2; };
    },
    blocks(card, group) {
      const n = card.layers.length, cols = n > 3 ? 2 : 1, rows = Math.ceil(n / cols), w = cols === 2 ? 410 : 640, h = Math.min(220, 860 / rows - 34);
      const blocks = card.layers.map((text, k) => {
        const lit = k === (card.highlight ?? n - 1), face = painted(w, h, g => { g.fillStyle = lit ? colors[card.tone || 'good'] : '#2a2e3f'; g.fillRect(0, 0, w, h);
          g.fillStyle = lit ? '#0b0b0f' : '#f5f5f7'; g.font = `700 40px ${FACE}`; g.textAlign = 'center'; g.textBaseline = 'middle'; const lines = wrap(g, text, w - 60); lines.forEach((s, i) => g.fillText(s, w / 2, h / 2 + (i - (lines.length - 1) / 2) * 48)); });
        const block = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(w + 16, h + 16, 120, 5, 22), solid(lit ? colors[card.tone || 'good'] : '#2a2e3f')); body.castShadow = true;
        const front = new THREE.Mesh(new THREE.PlaneGeometry(w - 20, h - 20), new THREE.MeshBasicMaterial({map: face, toneMapped: false, transparent: true})); front.position.z = 62;
        block.add(body, front); group.add(block); return {block, k};
      });
      return t => { for (const {block, k} of blocks) { const p = out(cl((t - k * .14) / .9)), x = 540 + (cols === 2 ? (k % 2 - .5) * 456 : 0), y = 1150 + (Math.floor(k / cols) - (rows - 1) / 2) * (h + 40);
          block.position.set(...at(x, y, L(-900, 0, p) + Math.sin(t * 2.2 - k * .7) * 34 * p)); block.rotation.set(L(-1.4, 0, p), Math.sin(t * 1.1 - k) * .08, 0); block.visible = p > .02; } };
    },
    ring(card, group) {
      const words = card.layers, chips = words.map(text => {
        const face = painted(440, 120, g => { g.fillStyle = '#1d2130'; g.beginPath(); g.roundRect(0, 0, 440, 120, 60); g.fill(); g.fillStyle = '#f5f5f7'; g.font = `700 40px ${FACE}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 220, 62); });
        const chip = new THREE.Mesh(new THREE.PlaneGeometry(440, 120), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false, side: THREE.DoubleSide})); group.add(chip); return chip;
      });
      const hub = new THREE.Mesh(new THREE.TorusGeometry(300, 4, 12, 160), solid(colors.accent, 1.2)); group.add(hub);
      return t => { const turn = t * .55; chips.forEach((chip, k) => { const a = turn + k / words.length * Math.PI * 2; chip.position.set(...at(540 + Math.sin(a) * 285, 1150 + Math.cos(a) * 190, Math.cos(a) * 380)); chip.material.opacity = out(cl(t / .6)) * (.45 + .55 * (Math.cos(a) + 1) / 2); });
        hub.position.set(...at(540, 1150, 0)); hub.rotation.set(1.25, 0, turn * .3); };
    },
  });

  const built = new Map();
  const nodesBefore = () => [...stage.children];
  return {
    // the objects of a scene, made once
    prepare(scenes) {
      scenes.forEach((card, index) => {
        if (!BUILD[card.verb]) return;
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
