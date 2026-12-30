// The start page in seven views: an automatic WCAG check (axe), no side scroll, and a visible focus on each Tab stop.
// Usage: node tools/a11y/check.mjs PAGE_FOLDER [SHOT_FOLDER]. Needs `npm ci` in tools/a11y and a Chromium.
// CHROME=/path/to/chrome picks the browser. Exit code 1 when a check fails.
import { chromium } from 'playwright-core';
import { createRequire } from 'node:module';
import { mkdirSync, readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const [folder, shots] = process.argv.slice(2);
if (!folder) { console.error('usage: node tools/a11y/check.mjs PAGE_FOLDER [SHOT_FOLDER]'); process.exit(2); }
const axe = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8');
const url = pathToFileURL(path.resolve(folder, 'index.html')).href;
if (shots) mkdirSync(shots, { recursive: true });

// 200 % zoom of a 1280 px window shows the page at 640 CSS pixels, twice as large.
const views = [
  ['wide', 1440, 900, 'light', 1], ['wide-dark', 1440, 900, 'dark', 1], ['900', 900, 900, 'light', 1],
  ['phone', 390, 844, 'light', 1], ['phone-dark', 390, 844, 'dark', 1], ['360', 360, 740, 'light', 1],
  ['zoom-200', 640, 400, 'light', 2],
];
const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
let bad = 0;
for (const [name, width, height, scheme, scale] of views) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale, colorScheme: scheme });
  await page.goto(url, { waitUntil: 'load' });
  const problems = [];
  await page.addScriptTag({ content: axe });
  const result = await page.evaluate(() => axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa', 'best-practice'] }));
  for (const v of result.violations) problems.push(`axe ${v.id} (${v.impact}): ${v.nodes.length} place(s), first: ${v.nodes[0].target.join(' ')}`);
  const side = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (side > 0) problems.push(`scrolls ${side} px to the side`);
  if (name === 'wide' || name === 'phone') {
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press('Tab');
      const f = await page.evaluate(() => {
        const e = document.activeElement;
        if (!e || e === document.body) return null;
        const s = getComputedStyle(e);
        const shown = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
        return { what: `${e.tagName.toLowerCase()} "${(e.textContent || '').trim().slice(0, 40)}"`, shown, first: e.dataset.seen === '1' };
      });
      if (!f || f.first) break;
      await page.evaluate(() => { document.activeElement.dataset.seen = '1'; });
      if (!f.shown) problems.push(`focus not visible on ${f.what}`);
    }
  }
  if (shots) await page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: true });
  console.log(problems.length ? 'WRONG' : 'ok   ', name);
  for (const p of problems) console.log('     ', p);
  bad += problems.length;
  await page.close();
}
await browser.close();
process.exit(bad ? 1 : 0);
