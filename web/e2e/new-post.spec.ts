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
  await add.click();                                                   // for which platform?
  await expect(dialog(page).getByRole('alert')).toHaveText('Tick at least one platform.');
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

test('an article needs a subject, and can go out with a short post', async ({ page, request }) => {
  await start(page);
  await dialog(page).getByLabel('X', { exact: true }).check();
  await dialog(page).getByLabel('Medium article').check();
  await expect(dialog(page).getByLabel('X', { exact: true })).toBeChecked();
  await text(page).fill('How the reminder knows.');
  await dialog(page).getByRole('button', { name: 'Add', exact: true }).click();
  await expect(dialog(page).getByRole('alert')).toHaveText('The article needs a subject.');
  await expect(dialog(page).getByLabel('Subject of the article')).toBeFocused();
  await dialog(page).getByLabel('Title').fill('A plant');              // the subject follows the title
  await expect(dialog(page).getByLabel('Subject of the article')).toHaveValue('A plant');
  await dialog(page).getByLabel('Subject of the article').fill('A plant that asks');
  await dialog(page).getByRole('button', { name: 'Add', exact: true }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect.poll(async () => (await data(request)).items.filter((i) => ['A plant that asks', 'A plant'].includes(i.title)).map((i) => i.platform).sort()).toEqual(['medium', 'x']);
});

test('a mistake is shown in the form, and typed text is not lost by accident', async ({ page }) => {
  await start(page);
  await dialog(page).getByLabel('Medium article').check();
  await dialog(page).getByLabel('Subject of the article').fill('S');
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
