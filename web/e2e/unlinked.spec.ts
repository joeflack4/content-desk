import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data } from '../src/types';

const json = { 'Content-Type': 'application/json' };
const cover = async (r: APIRequestContext) => (await (await r.get('/api/data')).json() as Data).coverage;
const badge = (page: Page) => page.locator('nav .badge');
const FILE = 'ideas/old-list.md';

test.beforeAll(async ({ request }) => { expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true); });
test.beforeEach(async ({ page, request }) => {
  const { settled } = await cover(request);
  if (settled.length) await request.post('/api/unlinked', { headers: json, data: { how: 'open', entries: settled.map((x) => [x.kind, x.key]) } });
  await page.goto('/#/unlinked');
  await expect(badge(page)).toHaveText('2');               // the demo has one post and one file
});

test('a hidden file no longer counts, and can be shown again', async ({ page, request }) => {
  await page.getByRole('button', { name: `Hide ${FILE}` }).click();
  await expect(badge(page)).toHaveText('1');
  await expect(page.getByRole('button', { name: `Hide ${FILE}` })).toHaveCount(0);
  await page.reload();
  await expect(badge(page)).toHaveText('1');
  await page.locator('details.settled summary').click();
  await page.getByRole('button', { name: `Show again: ${FILE}` }).click();
  await expect(badge(page)).toHaveText('2');
  expect((await cover(request)).settled).toEqual([]);
});

test('with everything hidden, the count is gone and the hidden things are still there', async ({ page }) => {
  await page.getByRole('button', { name: 'Hide the folder ideas' }).click();
  await expect(badge(page)).toHaveText('1');
  await page.getByLabel('Select all on this page').check();
  await page.locator('.bulk').getByRole('button', { name: 'Hide' }).click();
  await expect(badge(page)).toHaveCount(0);
  await expect(page.getByText('Nothing left to link')).toBeVisible();
  await page.locator('details.settled summary').click();
  await expect(page.locator('details.settled li')).toHaveCount(2);
  await expect(page.getByText('Folder, 1 file')).toBeVisible();
});

test('undo brings a hidden post back', async ({ page }) => {
  await page.locator('.list li').getByRole('button', { name: /^Hide/ }).click();
  await expect(badge(page)).toHaveText('1');
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(badge(page)).toHaveText('2');
});

test('a file can be linked to an issue, which then shows it', async ({ page }) => {
  await page.getByRole('button', { name: `Link ${FILE} to an issue` }).click();
  await page.getByPlaceholder('Find an issue').fill('#12');
  await page.keyboard.press('Enter');
  await expect(badge(page)).toHaveText('1');
  await page.getByText('Files you linked to an issue').click();
  await expect(page.locator('details.settled').getByText('#12')).toBeVisible();
  await page.goto('/#/issues/12');
  await expect(page.getByRole('heading', { name: 'Files (1)' })).toBeVisible();
  await expect(page.getByText(FILE, { exact: true })).toBeVisible();
  await page.goto('/#/unlinked');
  await page.getByText('Files you linked to an issue').click();
  await page.getByRole('button', { name: `Unlink: ${FILE}` }).click();
  await expect(badge(page)).toHaveText('2');
});
