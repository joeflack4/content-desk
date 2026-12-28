import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data, Item } from '../src/types';

const json = { 'Content-Type': 'application/json' };
const data = async (r: APIRequestContext) => await (await r.get('/api/data')).json() as Data;
const find = (d: Data, folder: string, platform: string) => d.items.find((i) => i.folder === `posts/${folder}` && i.platform === platform)!;
const status = async (r: APIRequestContext, id: number) => (await data(r)).items.find((i) => i.id === id)!.status;
const manual = async (r: APIRequestContext) => (await data(r)).blasts.sort((a, b) => a.manual! - b.manual!).map((b) => b.name);
const listed = (page: Page, item: Item) => page.locator('.table-scroll tr.row', { has: page.locator('td.c-id', { hasText: new RegExp(`^${item.number}$`) }) });
const blast = (page: Page, name: string) => page.locator('.blast-table tr.row', { has: page.getByText(name, { exact: true }) });
const panel = (page: Page) => page.locator('.panel');
const tab = (page: Page, name: string) => page.getByRole('navigation').getByRole('link', { name });
const all = (page: Page) => page.getByRole('radio', { name: /^All/ });
let first: Data;

test.beforeAll(async ({ request }) => {
  expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true);
  first = await data(request);
});
test.afterEach(async ({ request }) => {
  const now = await data(request);
  for (const i of first.items) if (now.items.find((x) => x.id === i.id)!.status !== i.status) await request.patch('/api/items', { headers: json, data: { ids: [i.id], status: i.status } });
  for (const [n, b] of [...first.blasts].sort((a, b) => a.manual! - b.manual!).entries()) {
    const seen = (await data(request)).blasts.sort((x, y) => x.manual! - y.manual!).map((x) => x.id);
    await request.post(`/api/blasts/${b.id}/move`, { headers: json, data: { to: n + 1, seen } });
  }
});

test('Mark Done in an open post takes it off the lists, and Show Done brings it back', async ({ page, request }) => {
  const item = find(first, 'watering-reminders', 'x');
  await page.goto(`/#/content/${item.id}`);
  await expect(listed(page, item)).toBeVisible();
  await page.locator('.post-line').getByRole('button', { name: 'Mark Done' }).click();
  await expect(listed(page, item)).toHaveCount(0);
  expect(await status(request, item.id)).toBe('posted');
  await expect(page.locator('.item h1')).toBeVisible();                       // still open, to add its address
  await expect(page.locator('.post-line').getByRole('button', { name: 'Post to X' })).toBeDisabled();
  await page.getByRole('button', { name: /^Show Done/ }).click();
  await expect(listed(page, item)).toBeVisible();
  await page.locator('.post-line').getByRole('button', { name: 'Not Done' }).click();
  await expect(page.locator('.post-line').getByRole('button', { name: 'Mark Done' })).toBeVisible();
  expect(await status(request, item.id)).toBe('ready');
});

test('ticked rows can be marked done together, and Undo brings them back as they were', async ({ page, request }) => {
  const items = [find(first, 'watering-reminders', 'x'), find(first, 'offline-maps', 'linkedin')];
  await page.goto('/#/content');
  for (const i of items) await listed(page, i).getByRole('checkbox').check();
  await page.getByRole('region', { name: 'Selected rows' }).getByRole('button', { name: 'Mark Done' }).click();
  for (const i of items) await expect(listed(page, i)).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Selected rows' })).toHaveCount(0);
  await expect(page.getByText('Marked done: 2 posts')).toBeVisible();
  await page.getByRole('button', { name: 'Undo' }).click();
  for (const i of items) {
    await expect(listed(page, i)).toBeVisible();
    expect(await status(request, i.id)).toBe(i.status);
  }
});

test('a filter by status and a search still find what is done', async ({ page }) => {
  const item = find(first, 'closed-paths', 'x');
  await page.goto('/#/content');
  await expect(listed(page, item)).toHaveCount(0);
  await page.getByRole('searchbox', { name: 'Search content' }).fill(`"${item.title}"`);
  await expect(page.getByText(/Nothing matches\. Of the posts that are done/)).toBeVisible();
  await page.locator('.empty').getByRole('button', { name: 'Show Done' }).click();
  await expect(listed(page, item).first()).toBeVisible();
});

test('done posts leave their blast, and a finished blast goes out of sight and last', async ({ page, request }) => {
  await page.goto('/#/blasts');
  await expect(blast(page, 'Offline maps')).toBeVisible();
  await expect(blast(page, 'Closed paths')).toHaveCount(0);
  await blast(page, 'Larger text').click();
  await expect(page.locator('.posts li')).toHaveCount(3);
  const { items } = first.blasts.find((b) => b.name === 'Larger text')!;
  const before = await manual(request);
  await page.locator('.posts li').first().getByRole('button').first().click();
  await panel(page).getByRole('button', { name: 'Mark Done' }).click();
  await expect(page.locator('.posts li')).toHaveCount(2);
  await expect(page.getByText('1 done, not shown')).toBeVisible();
  // Moving one of the two that are left leaves the hidden one in its place.
  await page.locator('.posts li').first().getByRole('button', { name: /down$/ }).click();
  await expect.poll(async () => (await data(request)).blasts.find((b) => b.name === 'Larger text')!.items).toEqual([items[0], items[2], items[1]]);
  await request.put(`/api/blasts/${first.blasts.find((b) => b.name === 'Larger text')!.id}/items`, { headers: json, data: { items } });

  await request.patch('/api/items', { headers: json, data: { ids: items.slice(1, 2), status: 'posted' } });
  await page.reload();
  await blast(page, 'Larger text').click();
  await page.locator('.posts li').first().getByRole('button').first().click();
  await panel(page).getByRole('button', { name: 'Mark Done' }).click();
  await expect(blast(page, 'Larger text')).toHaveCount(0);
  await expect(page.locator('.blast-table td.c-manual .cell-btn')).toHaveText(['1', '2', '3', '4']);      // no gap where it was
  await page.getByRole('button', { name: 'Undo' }).last().click();
  await expect(blast(page, 'Larger text')).toBeVisible();
  expect(await manual(request)).toEqual(before);
  await page.getByRole('button', { name: /^Show Done/ }).click();
  await expect(blast(page, 'Closed paths')).toBeVisible();
});

test('each tab comes back as you left it', async ({ page }) => {
  const item = find(first, 'watering-reminders', 'x');
  await page.goto('/#/content');
  await listed(page, item).locator('.title').click();
  await expect(panel(page).locator('h1')).toHaveText(item.title);
  await tab(page, 'Blasts').click();
  await expect(blast(page, 'Offline maps')).toBeVisible();
  await expect(panel(page)).toHaveCount(0);
  await blast(page, 'Offline maps').click();
  await page.locator('.posts li').first().getByRole('button').first().click();
  const other = await panel(page).locator('h1').innerText();
  await tab(page, 'Content').click();
  await expect(panel(page).locator('h1')).toHaveText(item.title);
  await tab(page, 'Issues').click();
  await tab(page, 'Blasts').click();
  await expect(panel(page).locator('h1')).toHaveText(other);
  await expect(page.locator('.posts li').first()).toBeVisible();                  // the opened row too
  await tab(page, 'Blasts').click();                                              // the tab you're on changes nothing
  await expect(panel(page)).toBeVisible();
  await panel(page).getByRole('button', { name: /close/i }).click();
  await tab(page, 'Content').click();
  await tab(page, 'Blasts').click();
  await expect(panel(page)).toHaveCount(0);                                       // closed stays closed
  await page.getByRole('radio', { name: 'Panel' }).click();
  await tab(page, 'Unlinked').click();
  await tab(page, 'Blasts').click();
  await expect(page.locator('section.blast').first()).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/unlinked/);
});

test('the place you scrolled to is kept', async ({ page }) => {
  await page.setViewportSize({ width: 1300, height: 400 });
  await page.goto('/#/content');
  await all(page).click();
  const list = page.locator('.table-scroll');
  await list.evaluate((el) => el.scrollTo(0, 180));
  await tab(page, 'Blasts').click();
  await expect(page.locator('.blast-table')).toBeVisible();
  await tab(page, 'Content').click();
  await expect.poll(() => list.evaluate((el) => el.scrollTop)).toBe(180);
});

test('unsaved text still asks before you leave the tab', async ({ page }) => {
  const item = find(first, 'watering-reminders', 'x');
  await page.goto(`/#/content/${item.id}`);
  await page.getByLabel('Body').fill('something new');
  await tab(page, 'Blasts').click();
  await expect(page.getByRole('dialog')).toContainText("isn't saved");
  await page.getByRole('button', { name: 'Keep editing' }).click();
  await expect(page.getByLabel('Body')).toHaveValue('something new');
});
