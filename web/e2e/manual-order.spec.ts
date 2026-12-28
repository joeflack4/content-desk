import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Blast, Data } from '../src/types';

const FIRST = ['Offline maps', 'Larger text', 'Search that forgives typos', 'Closed paths', 'Cook what you have', 'Watering reminders'];
const json = { 'Content-Type': 'application/json' };

const order = async (r: APIRequestContext) => {
  const { blasts } = await (await r.get('/api/data')).json() as Data;
  const sorted = blasts.sort((a, b) => a.manual! - b.manual!);
  expect(sorted.map((b) => b.manual)).toEqual(sorted.map((_, i) => i + 1));      // 1 to n, whatever happened
  return sorted;
};
const names = async (r: APIRequestContext) => (await order(r)).map((b: Blast) => b.name);
const onScreen = (page: Page) => page.locator('.blast-table tr.row .title').allInnerTexts();
const numbers = (page: Page) => page.locator('.blast-table td.c-manual .cell-btn').allInnerTexts();
const row = (page: Page, name: string) => page.locator('.blast-table tr.row', { has: page.getByText(name, { exact: true }) });
const grip = (page: Page, name: string) => row(page, name).locator('.grip');
const button = (page: Page) => page.getByRole('button', { name: 'Manual order' });

/** With the mouse, as a person does it. `where`: the part of the target row to let go on. */
async function drag(page: Page, name: string, onto: string, where: 'top' | 'bottom', letGo = true) {
  const from = (await grip(page, name).boundingBox())!;
  const to = (await row(page, onto).boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  const y = to.y + (where === 'top' ? 5 : to.height - 5);
  await page.mouse.move(from.x + 40, (from.y + y) / 2, { steps: 6 });
  await page.mouse.move(from.x + 40, y, { steps: 6 });
  if (letGo) await page.mouse.up();
}

test.beforeAll(async ({ request }) => { expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true); 
  await closedPaths(request, 'ready');      // all of it is posted in the demo, and then it's out of sight and always last
});
test.afterAll(async ({ request }) => { await closedPaths(request, 'posted'); });
const closedPaths = async (r: APIRequestContext, status: string) => {
  const d = await (await r.get('/api/data')).json() as Data;
  expect((await r.patch('/api/items', { headers: json, data: { ids: d.items.filter((i) => i.folder === 'posts/closed-paths').map((i) => i.id), status } })).ok()).toBe(true);
};

test.beforeEach(async ({ page, request }) => {
  for (const b of await order(request)) if (!FIRST.includes(b.name)) await request.delete(`/api/blasts/${b.id}`);
  for (const [i, name] of FIRST.entries()) {
    const now = await order(request);
    const r = await request.post(`/api/blasts/${now.find((b) => b.name === name)!.id}/move`, { headers: json, data: { to: i + 1, seen: now.map((b) => b.id) } });
    expect(r.ok()).toBe(true);
  }
  await page.goto('/#/blasts');
  await expect(row(page, 'Offline maps')).toBeVisible();
});

test('the button sorts by manual priority, and back', async ({ page }) => {
  await page.locator('th.c-name button').click();                        // by name, Z to A
  await page.locator('th.c-name button').click();
  const byName = [...FIRST].sort().reverse();
  expect(await onScreen(page)).toEqual(byName);
  await button(page).click();
  await expect(button(page)).toHaveAttribute('aria-pressed', 'true');
  expect(await onScreen(page)).toEqual(FIRST);
  expect(await numbers(page)).toEqual(['1', '2', '3', '4', '5', '6']);
  await button(page).click();
  expect(await onScreen(page)).toEqual(byName);
});

test('dragging up gives the row the number of its place, and renumbers the rest', async ({ page, request }) => {
  await button(page).click();
  await drag(page, 'Cook what you have', 'Larger text', 'top');            // from 5 to 2
  const now = ['Offline maps', 'Cook what you have', 'Larger text', 'Search that forgives typos', 'Closed paths', 'Watering reminders'];
  await expect.poll(() => onScreen(page)).toEqual(now);
  expect(await numbers(page)).toEqual(['1', '2', '3', '4', '5', '6']);
  await expect(page.getByText('Cook what you have: manual priority 2')).toBeVisible();
  expect(await names(request)).toEqual(now);
  await page.reload();
  await expect(row(page, 'Offline maps')).toBeVisible();
  expect(await onScreen(page)).toEqual(now);                               // the order and the sort are still there
});

test('dragging down, to the very end, and to the very top', async ({ page, request }) => {
  await button(page).click();
  await drag(page, 'Larger text', 'Closed paths', 'bottom');               // from 2 to 4
  await expect.poll(() => names(request)).toEqual(['Offline maps', 'Search that forgives typos', 'Closed paths', 'Larger text', 'Cook what you have', 'Watering reminders']);
  await expect(page.locator('.blast-table')).not.toHaveAttribute('inert');
  await drag(page, 'Offline maps', 'Watering reminders', 'bottom');
  await expect.poll(() => names(request)).toEqual(['Search that forgives typos', 'Closed paths', 'Larger text', 'Cook what you have', 'Watering reminders', 'Offline maps']);
  await expect(page.locator('.blast-table')).not.toHaveAttribute('inert');
  await drag(page, 'Watering reminders', 'Search that forgives typos', 'top');
  await expect.poll(() => names(request)).toEqual(['Watering reminders', 'Search that forgives typos', 'Closed paths', 'Larger text', 'Cook what you have', 'Offline maps']);
  await expect.poll(() => onScreen(page)).toEqual(await names(request));
});

test('nothing changes when a row is dropped where it was, or outside the table', async ({ page, request }) => {
  const calls: string[] = [];
  page.on('request', (r) => r.url().endsWith('/move') && calls.push(r.url()));
  await button(page).click();
  await drag(page, 'Larger text', 'Offline maps', 'bottom');               // the gap just above it
  await drag(page, 'Larger text', 'Search that forgives typos', 'top');    // and just below it
  await drag(page, 'Larger text', 'Closed paths', 'top', false);
  await page.mouse.move(300, 60, { steps: 5 });                            // out of the table
  await page.mouse.up();
  await expect(page.locator('.drop-above, .drop-below, .dragging')).toHaveCount(0);
  expect(calls).toEqual([]);
  expect(await names(request)).toEqual(FIRST);
});

for (const [what, prepare] of [
  ['another column', async (page: Page) => { await page.locator('th.c-name button').click(); }],
  ['manual priority, but upside down', async (page: Page) => { await page.locator('th.c-manual button').click(); await page.locator('th.c-manual button').click(); }],
  ['manual priority second', async (page: Page) => { await page.locator('th.c-posts button').click(); await page.locator('th.c-manual button').click({ modifiers: ['Shift'] }); }],
] as const) {
  test(`sorted by ${what}: a drag moves nothing, and switches to the manual order`, async ({ page, request }) => {
    const calls: string[] = [];
    page.on('request', (r) => r.url().endsWith('/move') && calls.push(r.url()));
    await prepare(page);
    await expect(button(page)).toHaveAttribute('aria-pressed', 'false');
    await drag(page, 'Watering reminders', 'Offline maps', 'top');
    await expect(button(page)).toHaveAttribute('aria-pressed', 'true');
    expect(await onScreen(page)).toEqual(FIRST);
    expect(calls).toEqual([]);
    expect(await names(request)).toEqual(FIRST);
    await drag(page, 'Watering reminders', 'Offline maps', 'top');         // now it does
    await expect.poll(async () => (await names(request))[0]).toBe('Watering reminders');
    expect(calls).toHaveLength(1);
  });
}

test('while a search hides rows, dragging is off', async ({ page, request }) => {
  await button(page).click();
  await page.getByRole('searchbox').fill('maps');
  await expect(row(page, 'Larger text')).toHaveCount(0);
  await expect(page.getByText('Clear the search to drag rows')).toBeVisible();
  const shown = await onScreen(page);
  expect(shown.length).toBeGreaterThan(1);
  await drag(page, shown.at(-1)!, shown[0], 'top');
  expect(await names(request)).toEqual(FIRST);
});

test('a number can be typed, in any sort', async ({ page, request }) => {
  await page.locator('th.c-name button').click();
  await row(page, 'Watering reminders').locator('.c-manual .cell-btn').click();
  await page.getByLabel('Move to').fill('3');
  await page.keyboard.press('Enter');
  await expect.poll(() => names(request)).toEqual(['Offline maps', 'Larger text', 'Watering reminders', 'Search that forgives typos', 'Closed paths', 'Cook what you have']);
  await expect(row(page, 'Watering reminders').locator('.c-manual .cell-btn')).toHaveText('3');
  await expect(button(page)).toHaveAttribute('aria-pressed', 'false');     // the sort stays as it was
});

test('the table is locked until the new numbers are saved', async ({ page, request }) => {
  let release = () => {};
  const held = new Promise<void>((r) => { release = r; });
  let calls = 0;
  await page.route('**/move', async (route) => { calls++; await held; await route.continue(); });
  await button(page).click();
  await drag(page, 'Watering reminders', 'Offline maps', 'top');
  const table = page.locator('.blast-table');
  await expect(table).toHaveAttribute('inert');
  await expect(page.getByText('Saving the new order…')).toBeVisible();
  await expect(button(page)).toBeDisabled();
  expect((await onScreen(page))[0]).toBe('Watering reminders');            // already where it was dropped
  await drag(page, 'Closed paths', 'Offline maps', 'top');                 // a second one, too soon
  await page.keyboard.press('1');                                          // and a key that sets a priority
  await page.waitForTimeout(200);
  expect(calls).toBe(1);
  release();
  await expect(table).not.toHaveAttribute('inert');
  expect(await names(request)).toEqual(['Watering reminders', ...FIRST.slice(0, 5)]);
  await drag(page, 'Closed paths', 'Watering reminders', 'top');           // and now it works
  await expect.poll(async () => (await names(request))[0]).toBe('Closed paths');
  await expect(page.locator('.toast')).toHaveCount(1);                     // the message about the first move is gone
});

test('when saving fails, the old order comes back', async ({ page, request }) => {
  await page.route('**/move', (route) => route.abort());
  await button(page).click();
  await drag(page, 'Watering reminders', 'Offline maps', 'top');
  await expect(page.getByRole('alert')).toContainText('Cannot reach Content Desk');
  await expect(page.locator('.blast-table')).not.toHaveAttribute('inert');
  expect(await onScreen(page)).toEqual(FIRST);
  expect(await names(request)).toEqual(FIRST);
});

test('a drag on a screen that is out of date moves nothing, and shows the new order', async ({ page, request }) => {
  await button(page).click();
  const posts = (await (await request.get('/api/data')).json() as Data).blasts.find((b) => b.name === 'Closed paths')!.items;
  await request.post('/api/blasts', { headers: json, data: { name: 'From another program', items: posts } });
  await drag(page, 'Watering reminders', 'Offline maps', 'top');
  await expect(page.getByRole('alert')).toContainText('nothing was moved');
  const now = [...FIRST.slice(0, 5), 'From another program', 'Watering reminders'];
  await expect.poll(() => onScreen(page)).toEqual(now);
  expect(await names(request)).toEqual(now);
});

test('a new blast takes its place, and the ones below move up a number', async ({ page, request }) => {
  await button(page).click();
  const data = await (await request.get('/api/data')).json() as Data;
  // Average 3, as Closed paths and Cook what you have: so it comes after those two.
  await request.post('/api/blasts', { headers: json, data: { name: 'New one', items: data.blasts.find((b) => b.name === 'Closed paths')!.items } });
  await page.reload();
  await expect(row(page, 'New one')).toBeVisible();
  expect(await onScreen(page)).toEqual([...FIRST.slice(0, 5), 'New one', 'Watering reminders']);
  expect(await numbers(page)).toEqual(['1', '2', '3', '4', '5', '6', '7']);
  await row(page, 'New one').locator('.opener').click();
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await page.getByRole('button', { name: 'Delete blast' }).click();
  await expect.poll(() => onScreen(page)).toEqual(FIRST);
  await expect.poll(() => numbers(page)).toEqual(['1', '2', '3', '4', '5', '6']);
});

test('one made with the button, without posts, goes to the end', async ({ page }) => {
  await button(page).click();
  await page.getByRole('button', { name: 'New blast' }).click();
  await page.getByLabel('Name').fill('Empty for now');
  await page.getByRole('button', { name: 'Create' }).click();
  await expect.poll(() => onScreen(page)).toEqual([...FIRST, 'Empty for now']);
});

test('a line shows where the row will land', async ({ page }) => {
  await button(page).click();
  await drag(page, 'Watering reminders', 'Larger text', 'top', false);
  await expect(row(page, 'Larger text')).toHaveClass(/drop-above/);
  await expect(row(page, 'Watering reminders')).toHaveClass(/dragging/);
  const last = (await row(page, 'Watering reminders').boundingBox())!;
  await page.mouse.move(last.x + 60, last.y + last.height - 4, { steps: 5 });
  await page.mouse.move(last.x + 61, last.y + last.height - 4);            // the browser tells about a move with the next one
  await expect(row(page, 'Watering reminders')).toHaveClass(/drop-below/);
  await expect(page.locator('.drop-above, .drop-below')).toHaveCount(1);
  const shadow = await row(page, 'Watering reminders').locator('td').nth(2).evaluate((td) => getComputedStyle(td).boxShadow);
  expect(shadow).toContain('inset');
  await page.screenshot({ path: 'test-results/line.png' });
  await page.mouse.move(300, 60, { steps: 5 });                            // out of the table: no line
  await expect(page.locator('.drop-above, .drop-below')).toHaveCount(0);
  await page.mouse.up();
});

test('undo puts it back', async ({ page, request }) => {
  await button(page).click();
  await drag(page, 'Watering reminders', 'Offline maps', 'top');
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect.poll(() => onScreen(page)).toEqual(FIRST);
  expect(await names(request)).toEqual(FIRST);
});

test('an opened blast can be dropped on, and dragged', async ({ page, request }) => {
  await button(page).click();
  await row(page, 'Larger text').locator('.opener').click();
  const inside = (await page.locator('tr.inside').boundingBox())!;
  const from = (await grip(page, 'Watering reminders').boundingBox())!;
  await page.mouse.move(from.x + 5, from.y + 8);
  await page.mouse.down();
  await page.mouse.move(from.x + 40, inside.y + 30, { steps: 8 });
  await page.mouse.up();                                                    // on its posts: right after it
  await expect.poll(() => names(request)).toEqual(['Offline maps', 'Larger text', 'Watering reminders', ...FIRST.slice(2, 5)]);
  await expect(page.locator('.blast-table')).not.toHaveAttribute('inert');
  await drag(page, 'Larger text', 'Offline maps', 'top');
  await expect.poll(async () => (await names(request)).slice(0, 2)).toEqual(['Larger text', 'Offline maps']);
});

test('a new blast moves to its place when it gets its priority on the page', async ({ page, request }) => {
  const { items } = await (await request.get('/api/data')).json() as Data;
  const loose = items.find((i) => !i.blasts.length)!;
  const before = loose.post_priority;
  try {
    await request.post('/api/priority', { headers: json, data: { target: 'items', ids: [loose.id], which: 'post', level: 6 } });
    await request.post('/api/blasts', { headers: json, data: { name: 'Brand new', items: [loose.id] } });
    await page.reload();
    await button(page).click();
    expect(await onScreen(page)).toEqual([...FIRST, 'Brand new']);
    await row(page, 'Brand new').getByRole('button', { name: /^Post priority of blast/ }).click();
    await page.getByRole('menuitemradio', { name: /very high/i }).click();
    await expect(row(page, 'Brand new').locator('td.c-manual .cell-btn')).toHaveText('2');       // after the other one with 1
    expect(await names(request)).toEqual([FIRST[0], 'Brand new', ...FIRST.slice(1)]);
  } finally {
    await request.post('/api/priority', { headers: json, data: { target: 'items', ids: [loose.id], which: 'post', level: before } });
  }
});
