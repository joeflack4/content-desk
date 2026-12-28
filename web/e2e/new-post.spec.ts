import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data } from '../src/types';

const json = { 'Content-Type': 'application/json' };
const data = async (r: APIRequestContext) => await (await r.get('/api/data')).json() as Data;
const row = (page: Page, name: string) => page.locator('.blast-table tr.row', { has: page.getByText(name, { exact: true }) });
const dialog = (page: Page) => page.getByRole('dialog');
const text = (page: Page) => dialog(page).getByLabel('Text');
let first: Data;

test.beforeAll(async ({ request }) => {
  expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true);
  first = await data(request);
});
test.afterEach(async ({ request }) => {
  for (const i of (await data(request)).items) if (!first.items.some((x) => x.id === i.id)) await request.delete(`/api/items/${i.id}`);
});
const start = async (page: Page) => {
  await page.goto('/#/blasts');
  await row(page, 'Watering reminders').click();
  await page.getByRole('button', { name: 'Add new' }).click();
  await expect(dialog(page)).toContainText('New post in Watering reminders');
};

test('one text for two platforms makes two posts, and opens the first', async ({ page, request }) => {
  await start(page);
  await expect(page.getByRole('button', { name: 'Add existing', includeHidden: true })).toHaveCount(1);
  const add = dialog(page).getByRole('button', { name: 'Add', exact: true });
  await text(page).fill('Basil wilts on Mondays.');
  await expect(add).toBeDisabled();                                    // for which platform?
  await dialog(page).getByLabel('X', { exact: true }).check();
  await dialog(page).getByLabel('Bluesky').check();
  await expect(dialog(page).getByText('X: 23/280')).toBeVisible();
  await expect(dialog(page).getByText('posts/watering-reminders/')).toBeVisible();
  await add.click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.locator('.posts li')).toHaveCount(5);
  await expect(page.locator('.panel').getByLabel('Body')).toHaveValue('Basil wilts on Mondays.');
  const made = (await data(request)).items.filter((i) => i.text === 'Basil wilts on Mondays.');
  expect(made.map((i) => i.platform).sort()).toEqual(['bluesky', 'x']);
});

test('an article needs a subject, and has a text of its own', async ({ page, request }) => {
  await start(page);
  await dialog(page).getByLabel('X', { exact: true }).check();
  await dialog(page).getByLabel('Medium article').check();
  await expect(dialog(page).getByLabel('X', { exact: true })).not.toBeChecked();
  await text(page).fill('How the reminder knows.');
  await expect(dialog(page).getByRole('button', { name: 'Add', exact: true })).toBeDisabled();
  await dialog(page).getByLabel('Subject').fill('A plant that asks');
  await dialog(page).getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.locator('.panel h1')).toHaveText('A plant that asks');
  expect((await data(request)).items.find((i) => i.title === 'A plant that asks')!.platform).toBe('medium');
});

test('a mistake is shown in the form, and typed text is not lost by accident', async ({ page }) => {
  await start(page);
  await dialog(page).getByLabel('Medium article').check();
  await dialog(page).getByLabel('Subject').fill('S');
  await text(page).fill('Text\n\n## Before publishing\n\n- check');
  await dialog(page).getByRole('button', { name: 'Add', exact: true }).click();
  await expect(dialog(page).getByRole('alert')).toContainText("wouldn't be posted");
  page.once('dialog', (d) => d.dismiss());
  await dialog(page).getByRole('button', { name: 'Cancel' }).click();
  await expect(text(page)).toHaveValue(/Before publishing/);
  page.once('dialog', (d) => d.accept());
  await dialog(page).getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog(page)).toHaveCount(0);
});
