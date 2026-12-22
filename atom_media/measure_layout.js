// Measures a composition in a browser, whatever it draws: for chosen moments, the text that covers other text, the text that leaves its zone and the smallest text.
// usage: node measure_layout.js <puppeteer module> <index.html> <json of {times, content_bottom}>
const puppeteer = require(process.argv[2]);
(async () => {
  const ask = JSON.parse(process.argv[4]);
  const browser = await puppeteer.launch({headless: true, args: ['--allow-file-access-from-files', '--enable-unsafe-swiftshader']});
  const page = await browser.newPage(); const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  await page.setViewport({width: 1080, height: 1920});
  await page.goto('file://' + process.argv[3], {waitUntil: 'networkidle0'});
  await page.evaluate(() => document.fonts.ready);
  const moments = [];
  for (const moment of ask.times) {
    const found = await page.evaluate((time, scene, bottom) => {
      window.__timelines['atom-newsletter-video'].seek(time);
      const section = document.querySelectorAll('.scene')[scene];
      const opacity = e => { let o = 1; for (; e; e = e.parentElement) { const s = getComputedStyle(e); if (s.visibility === 'hidden' || s.display === 'none') return 0; o *= +s.opacity; } return o; };
      const texts = [...section.querySelectorAll('*'), ...document.querySelectorAll('.cap, .cap *')]
        .filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) && !e.closest('[data-overlay], .is-repeat') && opacity(e) > 0.35)
        .map(e => { const r = e.getBoundingClientRect(), block = e.closest('.cap, h1, h2, p, li, .row, .meta, .bubble, .bar, .count, .metric, .cta') || e;
          return {block, r, text: e.textContent.trim().slice(0, 40), size: parseFloat(getComputedStyle(e).fontSize) * (e.currentCSSZoom || 1), caption: !!e.closest('.cap')}; })
        .filter(t => t.r.width > 1 && t.r.height > 1);
      const overlaps = [];
      for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
        const a = texts[i], b = texts[j];
        if (a.block === b.block || a.block.contains(b.block) || b.block.contains(a.block)) continue;
        const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
        if (w > 6 && h > 10) overlaps.push(`"${a.text}" covers "${b.text}"`);
        // a headline close above a caption reads as one block with it, though neither covers the other
        else if (a.caption !== b.caption && w > 6 && h > -120 && (a.caption ? b : a).block.matches('h1, h2')) overlaps.push(`"${(a.caption ? b : a).text}" is ${Math.max(0, Math.round(-h))} px from the caption "${(a.caption ? a : b).text}"`);
      }
      // where a look frames its picture above the words, a headline on the picture is a defect, though no text covers another
      const frame = document.querySelector('#root.look-swiss, #root.look-gallery') && section.matches('.split-editorial') && section.querySelector('.image-layer');
      const title = frame && section.querySelector('.headline:not(.is-repeat)');
      const t = title && title.getBoundingClientRect(), f = frame && frame.getBoundingClientRect();
      if (title && opacity(title) > 0.35 && t.top < f.bottom - 6 && t.bottom > f.top + 6) overlaps.push(`"${title.textContent.trim().slice(0, 40)}" is over the framed picture`);
      // in a look the pages without a picture are flat: a headline there must stand out from the ground it is on (contrast of at least 3 to 1)
      if (document.querySelector('#root.look') && section.matches('.g-end, .g-figure, .g-flow, .g-drawn')) {
        const light = colour => { const rgb = (colour.match(/[\d.]+/g) || []).slice(0, 3).map(v => { const c = +v / 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }); return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]; };
        const ground = light(getComputedStyle(section).backgroundColor);
        for (const e of section.querySelectorAll('h2, .big b')) {
          if (opacity(e) <= 0.35) continue;
          const ink = light(getComputedStyle(e).color), ratio = (Math.max(ink, ground) + 0.05) / (Math.min(ink, ground) + 0.05);
          if (ratio < 3) overlaps.push(`"${e.textContent.trim().slice(0, 40)}" does not stand out from its ground (${ratio.toFixed(1)} to 1)`);
        }
      }
      const wrapped = [...document.querySelectorAll('.cap')].filter(e => opacity(e) > 0.35 && e.offsetHeight > parseFloat(getComputedStyle(e).fontSize) * 1.9).map(e => e.textContent.trim().slice(0, 40));
      return {overlaps, wrapped,
        outside: texts.filter(t => t.r.left < 0 || t.r.right > 1081 || (!t.caption && t.r.bottom > bottom + 6)).map(t => `"${t.text}" reaches ${Math.round(t.r.bottom)} px`),
        texts: texts.map(t => ({text: t.text, size: Math.round(t.size)}))};
    }, moment.time, moment.scene, moment.bottom || ask.content_bottom);
    moments.push({...moment, ...found});
  }
  console.log(JSON.stringify({moments, errors}));
  await browser.close();
})();
