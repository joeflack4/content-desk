import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data, Item } from '../src/types';

const json = { 'Content-Type': 'application/json' };
const data = async (r: APIRequestContext) => await (await r.get('/api/data')).json() as Data;
const find = (d: Data, folder: string, platform: string) => d.items.find((i) => i.folder === `posts/${folder}` && i.platform === platform)!;
const panel = (page: Page) => page.locator('.panel');
const head = (page: Page) => page.locator('.panel-title');
const tab = (page: Page, name: string) => page.locator('.versions').getByRole('button', { name, exact: true });
let first: Data;

test.beforeAll(async ({ request }) => {
  expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true);
  first = await data(request);
});
test.afterEach(async ({ request }) => {
  for (const i of (await data(request)).items) {
    if (!first.items.some((x) => x.id === i.id)) await request.delete(`/api/items/${i.id}`);
    else if (i.notes || i.scheduled_on) await request.patch('/api/items', { headers: json, data: { ids: [i.id], notes: '', scheduled_on: null, scheduled_time: null } });
  }
});
const open = async (page: Page, folder: string, platform: string): Promise<Item> => {
  const item = find(first, folder, platform);
  await page.goto(`/#/content/${item.id}`);
  await expect(panel(page).getByLabel('Body')).toBeVisible();
  return item;
};
/** A story that has a short post and no article yet. */
const noArticle = () => first.items.find((i) => i.group === 'written' && i.platform === 'x' && !first.items.some((x) => x.folder === i.folder && x.platform === 'medium'))!;

test('the ID on top follows the platform, and the title shows once', async ({ page }) => {
  const x = await open(page, 'watering-reminders', 'x');
  await expect(head(page)).toHaveText(`#${x.number}`);
  await expect(panel(page).getByText(x.title, { exact: true })).toHaveCount(1);
  await tab(page, 'LinkedIn').click();
  await expect(head(page)).toHaveText(`#${find(first, 'watering-reminders', 'linkedin').number}`);
  const without = noArticle();
  await page.goto(`/#/content/${without.id}`);
  await tab(page, 'Medium').click();
  await expect(head(page)).toHaveText('New');
  await expect(panel(page).getByRole('button', { name: 'Schedule' })).toHaveCount(0);
  await expect(panel(page).getByRole('region', { name: 'Comments' })).toBeHidden();
  await tab(page, 'X').click();
  await expect(head(page)).toHaveText(`#${without.number}`);
});

test('a new Medium text is saved, and is still there after a reload', async ({ page, request }) => {
  const item = noArticle();
  await page.goto(`/#/content/${item.id}`);
  await tab(page, 'Medium').click();
  await expect(panel(page).getByLabel('Subject')).toHaveValue(item.title);
  const save = panel(page).getByRole('button', { name: 'Save for Medium' });
  await panel(page).getByLabel('Subject').fill('');
  await save.click();
  await expect(panel(page).getByRole('alert').filter({ hasText: 'needs a subject' })).toBeVisible();
  await expect(panel(page).getByLabel('Subject')).toBeFocused();
  await panel(page).getByLabel('Subject').fill('A plant that asks');
  await page.keyboard.press('ControlOrMeta+s');
  await expect(panel(page).getByRole('alert').filter({ hasText: 'Type the text first' })).toBeVisible();
  await expect(panel(page).getByLabel('Text for Medium')).toBeFocused();
  await panel(page).getByLabel('Text for Medium').fill('The reminder knows **when**.');
  await save.click();
  await expect(panel(page).getByLabel('Body')).toHaveValue('The reminder knows **when**.');
  await page.reload();
  await expect(panel(page).getByLabel('Body')).toHaveValue('The reminder knows **when**.');
  const made = (await data(request)).items.find((i) => i.folder === item.folder && i.platform === 'medium')!;
  await expect(head(page)).toHaveText(`#${made.number}`);
});

test('comments can be written, changed and deleted, and typed ones wait', async ({ page }) => {
  const x = await open(page, 'watering-reminders', 'x');
  const comments = panel(page).getByRole('region', { name: 'Comments' });
  const box = comments.getByLabel('New comment');
  await comments.getByRole('button', { name: 'Comment', exact: true }).click();
  await expect(comments.getByRole('alert')).toHaveText('Write something first.');
  await box.fill('First thought');
  await box.press('ControlOrMeta+Enter');
  await expect(comments.getByRole('listitem')).toHaveCount(1);
  await box.fill('Second <b>thought</b>\nhttps://example.com/page.');
  await comments.getByRole('button', { name: 'Comment', exact: true }).click();
  await expect(comments.getByRole('listitem')).toHaveCount(2);
  await expect(comments.getByRole('listitem').first()).toContainText('Second <b>thought</b>');
  await expect(comments.getByRole('link', { name: 'https://example.com/page' })).toHaveAttribute('target', '_blank');
  await expect(comments.getByRole('heading')).toHaveText('Comments2');

  await box.fill('Not sent yet');
  await tab(page, 'LinkedIn').click();
  await expect(box).toHaveValue('');
  await expect(comments.getByRole('listitem')).toHaveCount(0);
  await tab(page, 'X').click();
  await expect(box).toHaveValue('Not sent yet');
  await box.fill('');

  const last = comments.getByRole('listitem').last();
  await last.getByRole('button', { name: 'Edit' }).click();
  await last.getByLabel('Change the comment').fill('First thought, better');
  await last.getByRole('button', { name: 'Save comment' }).click();
  await expect(last).toContainText('First thought, better');
  await expect(last).toContainText('edited');
  for (let n = 2; n; n--) {
    await comments.getByRole('listitem').first().getByRole('button', { name: 'Delete' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
    await expect(comments.getByRole('listitem')).toHaveCount(n - 1);
  }
  await expect(page).toHaveURL(new RegExp(`/content/${x.id}$`));
});

test('notes save by themselves, also when you leave at once', async ({ page, request }) => {
  const x = await open(page, 'watering-reminders', 'x');
  const notes = panel(page).locator('details.notes');
  await notes.locator('summary').click();
  await notes.getByLabel('Notes').fill('Ask about the photo\n**not formatted**');
  await expect(notes.getByRole('status')).toHaveText('Saved');
  await page.reload();
  await expect(notes.locator('summary')).toContainText('Ask about the photo');
  await notes.locator('summary').click();
  await expect(notes.getByLabel('Notes')).toHaveValue('Ask about the photo\n**not formatted**');
  await notes.getByLabel('Notes').fill('Changed, then gone');
  await panel(page).getByRole('button', { name: 'Close', exact: true }).click();
  await expect.poll(async () => (await data(request)).items.find((i) => i.id === x.id)!.notes).toBe('Changed, then gone');
});

test('a date, with or without a time, shows on the button and can be cleared', async ({ page, request }) => {
  const x = await open(page, 'watering-reminders', 'x');
  const stored = async () => { const i = (await data(request)).items.find((y) => y.id === x.id)!; return [i.scheduled_on, i.scheduled_time]; };
  const dialog = page.getByRole('dialog', { name: 'Schedule' });
  await panel(page).getByRole('button', { name: 'Schedule' }).click();
  await expect(dialog).toContainText('Nothing is posted by itself yet');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog.getByRole('alert').first()).toHaveText('Type a date, as MM/DD/YYYY.');
  await dialog.getByLabel('Date (MM/DD/YYYY)').fill('01/31/2027');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(panel(page).locator('.schedule-btn')).toHaveText('01/31/2027');
  await expect.poll(stored).toEqual(['2027-01-31', null]);
  await panel(page).locator('.schedule-btn').click();
  await expect(dialog.getByLabel('Date (MM/DD/YYYY)')).toHaveValue('01/31/2027');
  await dialog.getByLabel(/^Time/).fill('9:30');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await page.reload();
  await expect(panel(page).locator('.schedule-btn')).toHaveText('01/31/2027, 09:30');
  await panel(page).locator('.schedule-btn').click();
  await dialog.getByRole('button', { name: 'Clear' }).click();
  await expect(panel(page).locator('.schedule-btn')).toHaveText('Schedule');
  await expect.poll(stored).toEqual([null, null]);
});

test('preview formats a LinkedIn post, and split shows both', async ({ page }) => {
  await open(page, 'watering-reminders', 'linkedin');
  await panel(page).getByLabel('Body').fill('## A heading\n\nSome **bold** words\non two lines\n\n- one\n- two');
  await panel(page).getByRole('radio', { name: 'Split' }).click();
  const preview = panel(page).locator('.preview');
  await expect(preview.locator('h2')).toHaveText('A heading');
  await expect(preview.locator('strong')).toHaveText('bold');
  await expect(preview.locator('li')).toHaveCount(2);
  await expect(preview.locator('br')).toHaveCount(1);
  await expect(preview).toContainText('LinkedIn shows plain text');
  await panel(page).getByLabel('Body').fill('Now **this**');
  await expect(preview.locator('strong')).toHaveText('this');
  expect((await preview.locator('strong').evaluate((el) => Number(getComputedStyle(el).fontWeight)))).toBeGreaterThan(500);
});

test('More holds the file, and priority sits above it', async ({ page }) => {
  const x = await open(page, 'watering-reminders', 'x');
  const more = panel(page).locator('details.more');
  await expect(more.getByText(x.path, { exact: false }).first()).toBeHidden();
  await more.locator('summary').first().click();
  await expect(more.locator('p.path')).toContainText(x.path);
  await expect(more.getByLabel('Posted URL')).toBeVisible();
  await expect(panel(page).getByText(/Post priority .* set/)).toHaveCount(0);
  const top = async (s: string) => (await panel(page).locator(s).first().boundingBox())!.y;
  const order = [await top('.title-btn'), await top('.versions'), await top('.editor'), await top('.post-line'), await top('.comments'), await top('details.notes'), await top('.strip'), await top('details.more')];
  expect(order).toEqual([...order].sort((a, b) => a - b));
});

test('while the text is on its way, it says so', async ({ page }) => {
  let go = () => {};
  const wait = new Promise<void>((done) => { go = done; });
  await page.route('**/api/items/*/text', async (r) => { await wait; await r.continue(); });
  await page.goto(`/#/content/${find(first, 'watering-reminders', 'x').id}`);
  await expect(panel(page).getByRole('status').filter({ hasText: 'Loading the text…' })).toBeVisible();
  go();
  await expect(panel(page).getByLabel('Body')).toBeVisible();
});

test('a post in the Blasts table shows its ID', async ({ page }) => {
  await page.goto('/#/blasts');
  await page.locator('.blast-table tr.row', { hasText: 'Watering reminders' }).click();
  const x = find(first, 'watering-reminders', 'x');
  await expect(page.locator('.posts li', { hasText: `#${x.number}` })).toHaveCount(1);
});
