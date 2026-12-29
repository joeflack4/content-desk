import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data } from '../src/types';

const json = { 'Content-Type': 'application/json' };
const data = async (r: APIRequestContext) => await (await r.get('/api/data')).json() as Data;
const panel = (page: Page) => page.locator('.panel');
const change = (page: Page) => panel(page).locator('h1 button');
const input = (page: Page) => panel(page).getByLabel('Title', { exact: true });
let first: Data;
const find = (folder: string, platform: string) => first.items.find((i) => i.folder === `posts/${folder}` && i.platform === platform)!;

test.beforeAll(async ({ request }) => {
  expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true);
  first = await data(request);
});
test.afterEach(async ({ request }) => {
  for (const i of (await data(request)).items) if (i.title_set) await request.put(`/api/items/${i.id}/title`, { headers: json, data: { title: '' } });
});

test('a title can be set, shows in the table, and can be taken back', async ({ page }) => {
  const item = find('watering-reminders', 'linkedin');
  await page.goto(`/#/content/${item.id}`);
  await change(page).click();
  await expect(input(page)).toHaveValue(item.title);
  await input(page).fill('Reminders, for LinkedIn');
  await input(page).press('Enter');
  await expect(change(page)).toHaveText('Reminders, for LinkedIn');
  await expect(page.locator('.table-scroll').getByText('Reminders, for LinkedIn')).toBeVisible();
  await page.reload();
  await expect(change(page)).toHaveText('Reminders, for LinkedIn');
  await change(page).click();
  await input(page).press('Escape');                                    // changes nothing, and the panel stays
  await expect(change(page)).toHaveText('Reminders, for LinkedIn');
  await change(page).click();
  await panel(page).getByRole('button', { name: 'Use the automatic title' }).click();
  await expect(change(page)).toHaveText(item.title);
  await change(page).click();
  await expect(panel(page).getByRole('button', { name: 'Use the automatic title' })).toHaveCount(0);
});

test('unsaved text is still there after the title changes', async ({ page }) => {
  await page.goto(`/#/content/${find('watering-reminders', 'x').id}`);
  await panel(page).getByLabel('Body').fill('typed, not saved');
  await change(page).click();
  await input(page).fill('Another name');
  await panel(page).getByRole('button', { name: 'Save title' }).click();
  await expect(change(page)).toHaveText('Another name');
  await expect(panel(page).getByLabel('Body')).toHaveValue('typed, not saved');
  await expect(panel(page).locator('.banner.warn')).toHaveCount(0);
});

test('posts that share a text share the title, and the page says so', async ({ page, request }) => {
  const item = find('offline-maps', 'x');
  await page.goto(`/#/content/${item.id}`);
  await change(page).click();
  await expect(panel(page).getByText('Bluesky shares this text, and the title.')).toBeVisible();
  await input(page).fill('Maps');
  await input(page).press('Enter');
  await expect(change(page)).toHaveText('Maps');
  expect((await data(request)).items.filter((i) => i.title === 'Maps').map((i) => i.platform).sort()).toEqual(['bluesky', 'x']);
});

test('a new post can be given a title', async ({ page, request }) => {
  await page.goto('/#/blasts');
  await page.locator('.blast-table tr.row', { hasText: 'Watering reminders' }).click();
  await page.getByRole('button', { name: 'Add new' }).click();
  await page.getByRole('dialog').getByLabel('LinkedIn').check();
  await page.getByRole('dialog').getByLabel('Title').fill('A name of its own');
  await page.getByRole('dialog').getByLabel('Text').fill('The first line is something else.');
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await expect(change(page)).toHaveText('A name of its own');
  const made = (await data(request)).items.find((i) => i.title === 'A name of its own')!;
  expect((await request.delete(`/api/items/${made.id}`)).ok()).toBe(true);
});
