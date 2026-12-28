// Makes the pictures and clips in docs/images, from the demo's made-up content.
//   npm i --no-save playwright && npx playwright install chromium     (once. It also needs ffmpeg)
//   ./run.sh demo --no-open                                           (in another terminal)
//   node tools/pictures.mjs [--no-chat]
// The chat clip asks the real Claude, so its words differ each time. Look at every picture before you commit it.
import { execFileSync } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const app = process.env.DEMO_URL ?? 'http://127.0.0.1:8766/';
const out = fileURLToPath(new URL('../docs/images/', import.meta.url));
const size = { width: 1280, height: 760 };
const browser = await chromium.launch();
const errors = [];

async function open(options = {}) {
  const context = await browser.newContext({ viewport: size, colorScheme: 'dark', ...options });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('response', (r) => r.status() >= 400 && errors.push(`${r.status()} ${r.url()}`));
  await page.goto(app);
  await page.getByText('Offline maps').first().waitFor();
  return { context, page, go: (name) => page.locator('header, nav').getByText(new RegExp(`^${name}`)).first().click(), pause: (ms) => page.waitForTimeout(ms) };
}

/** Records what `act` does, and saves it as an mp4 and a gif. */
async function clip(name, act) {
  const dir = mkdtempSync(`${tmpdir()}/desk-`);
  const started = Date.now();
  const o = await open({ recordVideo: { dir, size } });
  // A note at the bottom that says what's being pressed.
  const say = (text) => o.page.evaluate((t) => {
    let el = document.getElementById('say');
    if (!el) document.body.append(el = Object.assign(document.createElement('div'), { id: 'say' }));
    el.style.cssText = `position:fixed;left:35%;bottom:64px;transform:translateX(-50%);padding:10px 18px;border-radius:10px;background:#6ea8fe;color:#0b1220;font:600 18px system-ui;z-index:99;pointer-events:none;display:${t ? 'block' : 'none'}`;
    el.textContent = t;
  }, text);
  let from = 0;
  await act({ ...o, say, begin: () => { from = (Date.now() - started) / 1000 - 0.3; } });
  await o.context.close();
  const video = await o.page.video().path();
  const ff = (...args) => execFileSync('ffmpeg', ['-v', 'error', '-y', '-ss', String(Math.max(0, from)), '-i', video, ...args]);
  ff('-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '24', '-movflags', '+faststart', '-an', `${out}${name}.mp4`);
  ff('-vf', 'fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none', `${out}${name}.gif`);
}

{
  const { context, page, go, pause } = await open({ deviceScaleFactor: 2 });
  const shot = async (name, height = size.height) => { await pause(500); await page.screenshot({ path: `${out}${name}.png`, clip: { x: 0, y: 0, width: size.width, height } }); };
  await page.getByText('Offline maps', { exact: true }).first().click();
  await shot('blasts', 600);
  await go('Content');
  await page.getByText('Maps that work without').first().click();
  await page.getByRole('button', { name: 'Full page' }).or(page.locator('[data-tip*="ull page"], [aria-label*="ull page"]')).first().click();
  await page.getByText('Split', { exact: true }).click();
  await page.locator('.preview img').waitFor();
  await shot('post');
  await go('Issues');
  await shot('issues', 470);
  await go('Unlinked');
  await shot('unlinked', 290);
  await context.close();
}

await clip('priorities', async ({ page, go, pause, say, begin }) => {
  await go('Content');
  await pause(500);
  begin();
  await pause(900);
  const box = (n) => page.locator('tbody tr').nth(n).locator('input[type=checkbox]');
  await say('Tick some posts');
  for (const n of [0, 1, 2, 3]) { await box(n).click(); await pause(350); }
  await pause(500);
  await say('5: post priority "medium low"');
  await page.keyboard.press('5');
  await pause(2200);
  await page.getByText('Clear', { exact: true }).click();
  await say('/ to search');
  await page.keyboard.press('/');
  await page.keyboard.type('recipe -camera', { delay: 90 });
  await pause(1800);
  await say('');
  await pause(300);
});

if (!process.argv.includes('--no-chat')) {
  await clip('chat', async ({ page, go, pause, begin }) => {
    await go('Content');
    await page.getByText('Try this with your own app').first().click();
    await page.getByRole('button', { name: 'Chat' }).first().click();
    const ask = page.getByLabel('Message to Claude');
    await ask.waitFor();
    begin();
    await pause(1200);
    await ask.pressSequentially("This is too long for X. Shorten it so that it fits.", { delay: 35 });
    await pause(400);
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Undo' }).or(page.getByText('Undo', { exact: true })).first().waitFor({ timeout: 90000 });
    await pause(4500);
  });
}
await browser.close();
if (errors.length) { console.error('Problems on the page:', errors); process.exit(1); }
