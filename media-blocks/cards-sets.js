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

export const SET_VERBS = ['bento', 'statement', 'lanes', 'status', 'versus', 'steps', 'stack', 'code', 'bars', 'chart', 'card', 'blocks', 'ring', 'logo'];

export function createSets({scene3d, stage, colors, at}) {
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), out = x => 1 - Math.pow(1 - x, 4), L = (a, b, x) => a + (b - a) * x;
  const font = new Font(FONT);
  const FACE = '-apple-system,"SF Pro Display","Helvetica Neue",Inter,sans-serif';
  const solid = colour => new THREE.MeshBasicMaterial({color: colour, transparent: true, toneMapped: false});  // flat: no light, no shine, no bevel to catch it
  const painted = (width, height, draw) => {
    const canvas = document.createElement('canvas'); canvas.width = width * 2; canvas.height = height * 2;
    const g = canvas.getContext('2d'); g.scale(2, 2); draw(g);
    const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 8; return map;
  };
  const node = css => { const e = document.createElement('div'); e.style.cssText = 'position:absolute;opacity:0;' + css; stage.appendChild(e); return e; };
  const wrap = (g, text, width) => { const lines = []; let line = ''; for (const word of text.split(' ')) { const next = line ? line + ' ' + word : word; if (g.measureText(next).width > width && line) { lines.push(line); line = word; } else line = next; } lines.push(line); return lines; };

  const BUILD = {
    stack(card, group) {
      const n = card.layers.length, height = Math.min(190, 780 / n);
      const rows = card.layers.map((text, k) => {
        const lit = k === (card.highlight ?? n - 1), y = 1130 + (k - (n - 1) / 2) * (height + 18);
        const bar = new THREE.Mesh(new RoundedBoxGeometry(860, height, 20, 6, 30), solid(lit ? colors.good : '#1c1c1e')); group.add(bar);
        const label = node(`left:110px;width:860px;text-align:center;font:600 56px ${FACE};color:#f5f5f7`); label.textContent = text;
        return {bar, label, y, k};
      });
      return (t, a) => { for (const {bar, label, y, k} of rows) { const p = out(cl((t - k * .18) / .9)); bar.position.set(...at(540, y + (1 - p) * 90, 0)); bar.material.opacity = p;
          label.style.opacity = a * p; label.style.top = (y + (1 - p) * 90 - label.offsetHeight / 2) + 'px'; } };
    },
    bars(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, step = Math.min(330, 930 / n), thick = Math.min(130, step * .46), y0 = 1150 - (n - 1) * step / 2;
      const rows = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? 0), colour = lit ? colors[card.tone || 'good'] : '#a1a1a6';
        const bar = new THREE.Mesh(new RoundedBoxGeometry(1, thick, 80, 4, 14), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const label = node(`left:80px;width:920px;font:500 54px ${FACE};color:#86868b`); label.textContent = item.label;
        const value = node(`white-space:nowrap;font:600 ${Math.min(96, thick * .78)}px ${FACE};color:${colour}`);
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
      probe.font = `600 92px ${FACE}`; const titles = wrap(probe, card.title, 720); probe.font = `500 60px ${FACE}`; const bodies = wrap(probe, card.body, 720);
      const high = 270 + titles.length * 106 + 50 + bodies.length * 82;
      const face = painted(860, high, g => {
        const accent = colors[card.tone || 'good']; g.fillStyle = '#1c1c1e'; g.beginPath(); g.roundRect(0, 0, 860, high, 52); g.fill();
        g.fillStyle = accent; g.fillRect(70, 96, 130, 14);
        g.fillStyle = '#f5f5f7'; g.font = `600 92px ${FACE}`; let y = 240; for (const line of titles) { g.fillText(line, 70, y); y += 106; }
        g.fillStyle = '#a1a1a6'; g.font = `500 60px ${FACE}`; y += 50; for (const line of bodies) { g.fillText(line, 70, y); y += 82; }
      });
      const panel = new THREE.Group();
      const body = new THREE.Mesh(new RoundedBoxGeometry(880, high + 20, 36, 6, 18), solid('#1c1c1e')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(860, high), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 20;
      panel.add(body, front); group.add(panel);
      return t => { const p = out(cl(t / 1.3)); panel.position.set(...at(540 + (1 - p) * 500, 1165, -(1 - p) * 500)); panel.rotation.set(L(.25, .03, p), L(-1.15, -.1, p) + Math.sin(t * .7) * .06, 0); };
    },
    logo(card, group) {
      const word = node(`left:60px;width:960px;text-align:center;white-space:nowrap;font:600 210px ${FACE};letter-spacing:-.04em;color:#f5f5f7`); word.textContent = card.word;
      return t => { for (let px = parseFloat(word.style.fontSize); px > 80 && word.scrollWidth > word.clientWidth + 1; px -= 8) word.style.fontSize = (px - 8) + 'px';
        const p = out(cl(t / 1.4)); word.style.opacity = p; word.style.top = (1020 - (1 - p) * -30) + 'px'; };
    },
  };

  Object.assign(BUILD, {
    code(card, group) {
      const high = Math.min(980, 170 + card.lines.length * 134);
      const face = painted(940, high, g => {
        g.fillStyle = '#1c1c1e'; g.beginPath(); g.roundRect(0, 0, 940, high, 36); g.fill();
        let px = 66; const longest = card.lines.reduce((a, b) => a.length > b.length ? a : b, '');
        do { g.font = `500 ${px}px ui-monospace,Menlo,Consolas,monospace`; px -= 2; } while (g.measureText(longest).width > 850 && px > 30);
        card.lines.forEach((line, i) => { g.fillStyle = i === (card.highlight ?? -1) ? colors[card.tone || 'good'] : '#d2d2d7'; g.fillText(line, 48, 196 + i * 134); });
      });
      const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(960, high + 20, 34, 5, 16), solid('#1c1c1e')); body.castShadow = true;
      const front = new THREE.Mesh(new THREE.PlaneGeometry(940, high), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 19;
      panel.add(body, front); group.add(panel);
      return t => { const p = out(cl(t / 1.3)); panel.position.set(...at(540, 1140 + (1 - p) * 420, 0)); panel.rotation.set(L(-.9, -.03, p), Math.sin(t * .6) * .05, 0); };
    },
    chart(card, group) {
      const n = card.items.length, top = Math.max(...card.items.map(i => i.value)) || 1, col = 920 / n, base = 1500;
      const bars = card.items.map((item, k) => {
        const lit = k === (card.highlight ?? n - 1), colour = lit ? colors[card.tone || 'good'] : '#a1a1a6', x = 80 + col * (k + .5);
        const bar = new THREE.Mesh(new RoundedBoxGeometry(col * .52, 1, 80, 4, 12), solid(colour, lit ? .25 : 0)); bar.castShadow = true; group.add(bar);
        const value = node(`width:${col}px;text-align:center;white-space:nowrap;font:600 ${Math.min(76, col * .3)}px ${FACE};color:${colour}`), label = node(`width:${col}px;text-align:center;font:500 ${Math.min(46, col * .18)}px/1.2 ${FACE};color:#86868b`);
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
        const lit = k === (card.highlight ?? n - 1), face = painted(w, h, g => { g.fillStyle = lit ? colors[card.tone || 'good'] : '#1c1c1e'; g.fillRect(0, 0, w, h);
          g.fillStyle = lit ? '#0b0b0f' : '#f5f5f7'; g.font = `600 66px ${FACE}`; g.textAlign = 'center'; g.textBaseline = 'middle'; const lines = wrap(g, text, w - 60); lines.forEach((s, i) => g.fillText(s, w / 2, h / 2 + (i - (lines.length - 1) / 2) * 76)); });
        const block = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(w + 16, h + 16, 120, 5, 22), solid(lit ? colors[card.tone || 'good'] : '#1c1c1e')); body.castShadow = true;
        const front = new THREE.Mesh(new THREE.PlaneGeometry(w - 20, h - 20), new THREE.MeshBasicMaterial({map: face, toneMapped: false, transparent: true})); front.position.z = 62;
        block.add(body, front); group.add(block); return {block, k};
      });
      return t => { for (const {block, k} of blocks) { const p = out(cl((t - k * .14) / .9)), x = 540 + (cols === 2 ? (k % 2 - .5) * 480 : 0), y = 1150 + (Math.floor(k / cols) - (rows - 1) / 2) * (h + 40);
          block.position.set(...at(x, y, L(-900, 0, p) + Math.sin(t * 2.2 - k * .7) * 34 * p)); block.rotation.set(L(-1.4, 0, p), Math.sin(t * 1.1 - k) * .08, 0); block.visible = p > .02; } };
    },
    ring(card, group) {
      const words = card.layers, centre = 1140, hub = new THREE.Mesh(new THREE.TorusGeometry(320, 3, 12, 160), solid('#3a3a3c')); group.add(hub);
      const heart = new THREE.Mesh(new THREE.SphereGeometry(card.hub ? 34 : 60, 48, 32), solid(colors.accent)); group.add(heart);
      const name = node(`left:390px;width:300px;text-align:center;font:600 44px/1.1 ${FACE};color:${colors.accent}`); name.textContent = card.hub || '';
      const chips = words.map((text, k) => {
        const lit = k === (card.highlight ?? -1), face = painted(400, 150, g => { g.fillStyle = lit ? colors[card.tone || 'good'] : '#1c1c1e'; g.beginPath(); g.roundRect(3, 3, 394, 144, 72); g.fill();
          g.fillStyle = lit ? '#0b0b0f' : '#ffffff'; let px = 62; do { g.font = `600 ${px}px ${FACE}`; px -= 2; } while (g.measureText(text).width > 340 && px > 28); g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 200, 78); });
        const chip = new THREE.Mesh(new THREE.PlaneGeometry(400, 150), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); group.add(chip); return chip;
      });
      return (t, a) => { hub.position.set(...at(540, centre, -40)); heart.position.set(...at(540, centre - (card.hub ? 40 : 0), 0)); heart.rotation.set(t * .7, t, 0); name.style.top = (centre + 40) + 'px'; name.style.opacity = a;
        chips.forEach((chip, k) => { const a = k / words.length * Math.PI * 2 + Math.sin(t * .6) * .12, p = out(cl((t - k * .15) / .7));
          chip.position.set(...at(540 + Math.sin(a) * 310 * p, centre - Math.cos(a) * 340 * p, 40)); chip.material.opacity = p; }); };
    },
  });

  const WHO = {ai: colors.accent, code: '#86868b', rules: '#86868b', person: '#f5f5f7'};
  Object.assign(BUILD, {
    steps(card, group) {
      const n = card.items.length, height = Math.min(168, (980 - (n - 1) * 22) / n), top = 1130 - (n * height + (n - 1) * 22) / 2;
      const rows = card.items.map((item, k) => {
        const colour = WHO[String(item.by || '').toLowerCase()] || colors.base, y = top + k * (height + 22) + height / 2;
        const slab = new THREE.Mesh(new RoundedBoxGeometry(930, height, 40, 5, 26), solid('#1c1c1e')); slab.castShadow = slab.receiveShadow = true; group.add(slab);
        const edge = new THREE.Mesh(new RoundedBoxGeometry(14, height - 36, 44, 3, 6), solid(colour, .5)); group.add(edge);
        const label = node(`left:236px;width:560px;font:500 ${Math.min(52, height * .36)}px/1.1 ${FACE};color:#f5f5f7`); label.textContent = item.label;
        const number = node(`left:128px;width:80px;font:600 ${Math.min(50, height * .34)}px ${FACE};color:#a1a1a6`); number.textContent = String(k + 1);
        const who = node(`right:104px;font:500 34px ${FACE};color:${colour}`); who.textContent = item.by || '';
        return {slab, edge, label, number, who, y, k};
      });
      const token = node(`left:80px;width:920px;text-align:center;font:500 40px ${FACE};color:#86868b`);
      token.textContent = card.label || '';
      const stop = card.fix ? (card.highlight ?? 0) : n - 1;
      const fix = node(`left:236px;width:560px;font:600 ${Math.min(34, height * .24)}px ${FACE};color:${colors.good}`); fix.textContent = card.fix ? `\u2713 ${card.fix}` : '';
      return (t, a) => { const walk = cl((t - .7) / Math.max(1.4, stop * .45)) * stop, caught = card.fix ? out(cl((t - 1.4 - stop * .45) / .4)) : 0;
        for (const {slab, edge, label, number, who, y, k} of rows) { const p = out(cl((t - k * .1) / .7)), lit = walk >= k - .05 && t > .7, x = 540 + (1 - p) * 700;
          slab.position.set(...at(x, y, lit ? 24 : -10)); edge.position.set(...at(x - 446, y, lit ? 30 : -6)); slab.material.color.set(lit ? '#2c2c2e' : '#1c1c1e');
          label.style.opacity = number.style.opacity = a * p; who.style.opacity = item_has(card.items[k]) * a * p * (lit ? 1 : .45);
          const height_ = label.offsetHeight, up = card.fix && k === stop ? 22 : 0; label.style.top = (y - height_ / 2 - up * caught) + 'px';
          if (card.fix && k === stop) { fix.style.top = (y - up + height_ / 2 + 4) + 'px'; fix.style.opacity = a * caught; slab.material.color.set(caught > .5 ? '#0b2a4a' : '#2c2c2e'); } number.style.top = (y - number.offsetHeight / 2) + 'px'; who.style.top = (y - who.offsetHeight / 2) + 'px'; }
        token.style.top = (top - 90) + 'px'; token.style.opacity = card.label && t > .7 ? a : 0; };
    },
    one(card, group) {
      const tone = colors[card.tone || 'good'], checks = card.checks || [];
      const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(860, 250, 50, 6, 34), solid('#1c1c1e', .0)); body.castShadow = true; panel.add(body); group.add(panel);
      const name = node(`left:150px;width:600px;text-wrap:balance;font:600 56px/1.1 ${FACE};color:#f5f5f7`); name.textContent = card.label;
      const seal = new THREE.Mesh(new THREE.CylinderGeometry(78, 78, 30, 64), solid(tone, .35)); seal.rotation.x = Math.PI / 2; group.add(seal);
      const mark = node(`font:600 84px ${FACE};color:#0b0b0f;width:160px;text-align:center`); mark.textContent = card.open ? '?' : '\u2713';
      const rows = checks.map((text, k) => { const bar = new THREE.Mesh(new RoundedBoxGeometry(860, 130, 30, 5, 24), solid('#1c1c1e')); bar.castShadow = true; group.add(bar);
        const e = node(`left:200px;width:700px;font:500 46px ${FACE};color:#f5f5f7`); e.textContent = text; const tick = node(`left:132px;font:600 52px ${FACE};color:${tone}`); tick.textContent = card.open ? '\u2192' : '\u2713'; return {bar, e, tick, k}; });
      return (t, a) => { const p = out(cl(t / .8)); panel.position.set(...at(540, 860 - (1 - p) * 120, 0)); name.style.opacity = a * p; name.style.top = (860 - name.offsetHeight / 2) + 'px';
        const stamp = out(cl((t - .8) / .35)); seal.position.set(...at(892, 860 - 120, 80)); seal.scale.setScalar(Math.max(.001, stamp * (1 + Math.sin(Math.PI * cl((t - .8) / .5)) * .35))); seal.visible = !card.open;
        mark.style.opacity = card.open ? 0 : a * stamp; mark.style.left = '812px'; mark.style.top = (740 - 54) + 'px';
        for (const {bar, e, tick, k} of rows) { const q = out(cl((t - 1.1 - k * .3) / .5)), y = 1070 + k * 152; bar.position.set(...at(540, y, L(-260, 0, q))); bar.visible = q > .02;
          e.style.opacity = tick.style.opacity = a * q; e.style.top = (y - e.offsetHeight / 2) + 'px'; tick.style.top = (y - tick.offsetHeight / 2) + 'px'; } };
    },
  });
  Object.assign(BUILD, {
    versus(card, group) {
      const sides = card.items.map((item, k) => {
        const colour = k ? colors.bad : colors.base;
        const face = painted(440, 620, g => { g.fillStyle = '#1c1c1e'; g.beginPath(); g.roundRect(0, 0, 440, 620, 40); g.fill();
          g.textAlign = 'left'; g.fillStyle = '#86868b'; g.font = `600 40px ${FACE}`; wrap(g, item.label, 350).forEach((s, i) => g.fillText(s, 48, 150 + i * 50));
          let px = 118; g.fillStyle = k ? colour : '#f5f5f7'; do { g.font = `600 ${px}px ${FACE}`; px -= 6; } while (wrap(g, String(item.value), 350).some(s => g.measureText(s).width > 350) && px > 44);
          wrap(g, String(item.value), 350).forEach((s, i) => g.fillText(s, 48, 380 + i * (px + 14))); });
        const panel = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(456, 636, 40, 5, 30), solid('#1c1c1e')); body.castShadow = true;
        const front = new THREE.Mesh(new THREE.PlaneGeometry(440, 620), new THREE.MeshBasicMaterial({map: face, transparent: true, toneMapped: false})); front.position.z = 22;
        panel.add(body, front); group.add(panel); return {panel, k};
      });
      const sign = node(`left:470px;width:140px;height:140px;border-radius:70px;background:${colors.bad};color:#0b0b0f;text-align:center;font:600 96px/132px ${FACE};z-index:2`); sign.textContent = '\u2260';
      return (t, a) => { for (const {panel, k} of sides) { const p = out(cl((t - k * .45) / .8)), x = 540 + (k ? 1 : -1) * 244; panel.position.set(...at(x + (1 - p) * (k ? 700 : -700), 1130, 0)); panel.rotation.set(0, (k ? -.1 : .1) * p, 0); }
        const q = out(cl((t - 1.05) / .35)); sign.style.top = '752px'; sign.style.opacity = a * q; sign.style.transform = `scale(${L(2.2, 1, q)})`; };
    },
  });
  Object.assign(BUILD, {
    // two ways of doing the same work, side by side: the same thing walks down both, and nothing is ticked
    lanes(card, group) {
      const lanes = card.items.map((item, k) => {
        const colour = k ? colors[card.tone || 'good'] : '#a1a1a6', x = 540 + (k ? 1 : -1) * 232, n = item.steps.length, height = Math.min(170, 720 / n);
        const head = node(`left:${x - 210}px;width:420px;text-align:center;font:600 46px ${FACE};color:${colour}`); head.textContent = item.label;
        const rows = item.steps.map((text, i) => {
          const y = 860 + i * (height + 26) + height / 2, slab = new THREE.Mesh(new RoundedBoxGeometry(420, height, 40, 5, 26), solid('#1c1c1e')); slab.castShadow = true; group.add(slab);
          const label = node(`left:${x - 190}px;width:380px;text-align:center;font:500 44px/1.15 ${FACE};color:#f5f5f7;text-wrap:balance`); label.textContent = text; return {slab, label, y};
        });
        const token = null;
        return {x, head, rows, token, height};
      });
      const name = node(`left:80px;width:920px;text-align:center;font:500 40px ${FACE};color:#86868b`); name.textContent = card.label || '';
      return (t, a) => { name.style.top = '680px'; name.style.opacity = a; for (const [k, {x, head, rows, height}] of lanes.entries()) { const p = out(cl((t - k * .3) / .7)), walk = cl((t - 1) / 2) * (rows.length - 1);
          head.style.opacity = a * p; head.style.top = '770px';
          rows.forEach(({slab, label, y}, i) => { const q = out(cl((t - k * .3 - i * .12) / .7)), lit = walk >= i - .05 && t > 1; slab.position.set(...at(x, y + (1 - q) * 500, lit ? 24 : -10)); slab.material.color.set(lit ? '#2c2c2e' : '#1c1c1e');
            label.style.opacity = a * q; label.style.top = (y - label.offsetHeight / 2) + 'px'; });
} };
    },
    // what is claimed, over what the record still says
    status(card, group) {
      const panels = card.items.map((item, k) => {
        const colour = k ? colors.bad : colors.good, y = k ? 1340 : 880;
        const body = new THREE.Mesh(new RoundedBoxGeometry(900, 300, 46, 5, 34), solid('#1c1c1e')); body.castShadow = true; group.add(body);
        const label = node(`left:130px;width:820px;font:500 46px ${FACE};color:#86868b`); label.textContent = item.label;
        const value = node(`left:130px;width:820px;white-space:nowrap;font:600 110px ${FACE};color:${colour}`); value.textContent = item.value;
        return {body, label, value, y, k};
      });
      const sign = node(`left:470px;width:140px;height:140px;border-radius:70px;background:${colors.bad};color:#0b0b0f;text-align:center;font:600 96px/132px ${FACE};z-index:2`); sign.textContent = '\u2260';
      return (t, a) => { for (const {body, label, value, y, k} of panels) { const p = out(cl((t - k * .9) / .7)); body.position.set(...at(540, y + (1 - p) * 300, 0));
          for (let px = 110; px > 56 && value.scrollWidth > value.clientWidth + 1; px -= 6) value.style.fontSize = (px - 6) + 'px';
          label.style.opacity = value.style.opacity = a * p; label.style.top = (y - 110) + 'px'; value.style.top = (y - 30) + 'px'; }
        const q = out(cl((t - 1.7) / .35)); sign.style.top = '1040px'; sign.style.opacity = a * q; sign.style.transform = `scale(${L(2.2, 1, q)})`; };
    },
  });
  Object.assign(BUILD, {
    bento(card, group) {
      const n = card.items.length, boxes = n === 3 ? [[540, 900, 920, 380], [305, 1320, 450, 420], [775, 1320, 450, 420]] : [[305, 930, 450, 440], [775, 930, 450, 440], [305, 1390, 450, 440], [775, 1390, 450, 440]];
      const tiles = card.items.map((item, k) => {
        const [x, y, w, h] = boxes[k], body = new THREE.Mesh(new RoundedBoxGeometry(w, h, 20, 6, 44), solid('#1c1c1e')); group.add(body);
        const value = node(`left:${x - w / 2 + 20}px;width:${w - 40}px;text-align:center;white-space:nowrap;font:600 130px ${FACE};letter-spacing:-.03em;color:#f5f5f7`); value.textContent = item.value;
        const label = node(`left:${x - w / 2 + 36}px;width:${w - 72}px;text-align:center;text-wrap:balance;font:500 40px/1.2 ${FACE};color:#86868b`); label.textContent = item.label;
        if (k === (card.highlight ?? 0)) value.style.color = colors.accent;
        return {body, value, label, x, y, w, k};
      });
      return (t, a) => { for (const {body, value, label, x, y, w, k} of tiles) { const p = out(cl((t - .15 - k * .16) / .8));
          for (let px = 130; px > 48 && value.scrollWidth > value.clientWidth + 1; px -= 6) value.style.fontSize = (px - 6) + 'px';
          body.position.set(...at(x, y + (1 - p) * 60, 0)); body.scale.setScalar(L(.92, 1, p)); body.material.opacity = p;
          value.style.opacity = label.style.opacity = a * p; value.style.top = (y - 100 + (1 - p) * 60) + 'px'; label.style.top = (y + 62 + (1 - p) * 60) + 'px'; } };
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
