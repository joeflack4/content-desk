import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Data, Item } from '../src/types';

test.use({ permissions: ['clipboard-read', 'clipboard-write'] });
/** The platforms are never loaded: each gets an empty page from here. */
test.beforeEach(({ context }) => context.route(/^https:\/\/([\w-]+\.)*(x\.com|linkedin\.com|bsky\.app|medium\.com|youtube\.com)\//, (r) => r.fulfill({ contentType: 'text/html', body: '<title>blocked</title>' })));
const json = { 'Content-Type': 'application/json' };
const data = async (r: APIRequestContext) => await (await r.get('/api/data')).json() as Data;
const find = (d: Data, folder: string, platform: string) => d.items.find((i) => i.folder === `posts/${folder}` && i.platform === platform)!;
const button = (page: Page, name: string | RegExp) => page.locator('.post-line').getByRole('button', { name, exact: true });
const line = (page: Page) => page.locator('.post-line');
const dialog = (page: Page) => page.getByRole('dialog');
const prompt = (page: Page) => page.getByLabel('Prompt');
const body = (page: Page) => page.getByLabel('Body');
/** The button beside "Post to …", or the one inside Post All, for a prompt for an agent. */
const agent = (page: Page) => button(page, 'Copy a prompt for an agent').click();
const agentAll = async (page: Page, within = page.locator('.post-line')) => {
  await within.getByRole('button', { name: 'Post All', exact: true }).click();
  await dialog(page).getByRole('button', { name: 'Copy a prompt for an agent' }).click();
};
const agentAllAfterSaving = async (page: Page) => {
  await button(page, 'Post All').click();
  await dialog(page).getByRole('button', { name: 'Save' }).click();
  await dialog(page).getByRole('button', { name: 'Copy a prompt for an agent' }).click();
};
/** The tab that a click opens: its address. */
const opens = async (page: Page, click: () => Promise<void>) => {
  const [tab] = await Promise.all([page.context().waitForEvent('page'), click()]);
  await tab.waitForLoadState();
  const url = tab.url();
  await tab.close();
  return url;
};
const clipboard = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
const row = (page: Page, name: string) => page.locator('.blast-table tr.row', { has: page.getByText(name, { exact: true }) });

const open = async (page: Page, r: APIRequestContext, folder: string, platform: string): Promise<Item> => {
  const item = find(await data(r), folder, platform);
  await page.goto(`/#/content/${item.id}`);
  await expect(page.locator('.item h1')).toBeVisible();
  return item;
};
/** Whatever a test did to a text or a status is put back. */
const keep = async (r: APIRequestContext, item: Item, work: () => Promise<void>) => {
  const before = await (await r.get(`/api/items/${item.id}/text`)).json();
  try { await work(); } finally {
    const now = await (await r.get(`/api/items/${item.id}/text`)).json();
    if (now.body !== before.body) expect((await r.put(`/api/items/${item.id}/text`, { headers: json, data: { subject: before.subject, body: before.body, hash: now.hash } })).ok()).toBe(true);
    await r.patch('/api/items', { headers: json, data: { ids: [item.id], status: item.status } });
  }
};

test.beforeAll(async ({ request }) => { expect((await request.post('/api/sync', { headers: json, data: {} })).ok()).toBe(true); });

test('the button goes by the open tab, and the prompt for an agent can be copied', async ({ page, request }) => {
  const item = await open(page, request, 'watering-reminders', 'x');
  await agent(page);
  await expect(prompt(page)).toHaveValue(new RegExp(`Use the skill /post-x for the post with ID ${item.number}\\.`));
  const text = await prompt(page).inputValue();
  expect(text).toContain(item.key);
  expect(text).toContain(item.text);
  expect(text).toContain('Opus');
  await dialog(page).getByRole('button', { name: 'Copy' }).click();
  await expect(dialog(page).getByRole('status')).toContainText('Copied');
  expect(await clipboard(page)).toBe(text);
  await page.keyboard.press('Escape');
  await expect(dialog(page)).toHaveCount(0);
  await page.locator('.versions').getByRole('button', { name: 'LinkedIn' }).click();
  await expect(button(page, 'Post to LinkedIn')).toBeEnabled();
  await expect(button(page, 'Post to X')).toHaveCount(0);
});

test('when copying is refused, the prompt is selected', async ({ page, request }) => {
  await page.addInitScript(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no')); });
  await open(page, request, 'watering-reminders', 'x');
  await agent(page);
  await expect(prompt(page)).toHaveValue(/skill/);
  await dialog(page).getByRole('button', { name: 'Copy' }).click();
  await expect(dialog(page).getByRole('status')).toContainText("Couldn't copy");
  expect(await prompt(page).evaluate((el: HTMLTextAreaElement) => el.selectionEnd - el.selectionStart)).toBeGreaterThan(100);
});

test('unsaved text is saved before there is a prompt', async ({ page, request }) => {
  const item = await open(page, request, 'watering-reminders', 'bluesky');
  await keep(request, item, async () => {
    await body(page).fill('A new text for {id}, not saved.');
    await agent(page);
    await expect(dialog(page)).toContainText("isn't saved yet");
    await expect(prompt(page)).toHaveCount(0);
    await dialog(page).getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByText('Unsaved changes')).toBeVisible();          // nothing was saved
    await agent(page);
    await dialog(page).getByRole('button', { name: 'Save' }).click();
    await expect(prompt(page)).toHaveValue(/A new text for \{id\}, not saved\./);
    expect(find(await data(request), 'watering-reminders', 'bluesky').text).toBe('A new text for {id}, not saved.');
  });
});

test('when saving fails, the reason is on screen and there is no prompt', async ({ page, request }) => {
  await open(page, request, 'watering-reminders', 'x');
  await page.route('**/api/items/*/text', (r) => (r.request().method() === 'PUT' ? r.fulfill({ status: 409, json: { detail: 'The file changed on disk.' } }) : r.continue()));
  await body(page).fill('Mine');
  await agent(page);
  await dialog(page).getByRole('button', { name: 'Save' }).click();
  await expect(dialog(page)).toHaveCount(0);
  await expect(page.getByRole('alert')).toContainText('The file changed on disk.');
  await expect(body(page)).toHaveValue('Mine');
});

test('gaps and too long texts are named beside the button, and in the dialog', async ({ page, request }) => {
  await open(page, request, 'offline-maps', 'linkedin');
  await expect(line(page)).toContainText('a gap: [article link]');
  await button(page, 'Post to LinkedIn').click();
  await expect(dialog(page)).toContainText('Post it anyway?');
  await expect(dialog(page)).toContainText('a gap: [article link]');
  await page.keyboard.press('Escape');
  const long = await open(page, request, 'larger-text', 'x');
  await expect(line(page)).toContainText(`too long: ${long.chars} of 280 characters`);
  await open(page, request, 'watering-reminders', 'x');
  await expect(line(page).locator('.not-ready')).toHaveCount(0);
});

test('posted, without a platform, and a tab without text: no prompt, and the reason', async ({ page, request }) => {
  await open(page, request, 'closed-paths', 'x');
  await expect(button(page, 'Post to X')).toBeDisabled();
  await expect(line(page)).toContainText('Posted. Change its status');
  await expect(button(page, 'Post All')).toBeDisabled();
  await expect(line(page)).toContainText('Nothing left to post in the blast');
  await open(page, request, 'loose-ends', 'none');
  await expect(button(page, 'Post')).toBeDisabled();
  await expect(line(page)).toContainText('Choose its platform first');
  await expect(button(page, 'Post All')).toHaveCount(0);                    // it's in no blast
  await open(page, request, 'quiet-lamp', 'x');
  await page.locator('.versions').getByRole('button', { name: 'Bluesky' }).click();
  await expect(button(page, 'Post to Bluesky')).toBeDisabled();
  await expect(line(page)).toContainText('Save the Bluesky text first');
});

test('Post All in an open post saves what was typed, and leaves out what is posted', async ({ page, request }) => {
  const item = await open(page, request, 'forgiving-search', 'x');
  await keep(request, item, async () => {
    await body(page).fill('Typed just now.');
    await agentAllAfterSaving(page);
    await expect(prompt(page)).toHaveValue(/Use the skill \/post-blast for the blast with ID 3\./);
    const text = await prompt(page).inputValue();
    expect(text).toContain('Search that forgives typos');
    expect(text).toContain(`ID ${item.number}, key ${item.key}`);
    expect(text).not.toContain('posts/forgiving-search/blog-post.md');       // it's posted
    await expect(dialog(page)).toContainText('Left out');
    expect(find(await data(request), 'forgiving-search', 'x').text).toBe('Typed just now.');
  });
});

test('a post in two blasts asks which one', async ({ page, request }) => {
  await open(page, request, 'march-devlog', 'youtube');
  await expect(button(page, 'Post to YouTube')).toBeEnabled();
  await button(page, 'Post All').click();
  await page.locator('.popover').getByRole('button', { name: 'Cook what you have' }).click();
  await dialog(page).getByRole('button', { name: 'Copy a prompt for an agent' }).click();
  await expect(prompt(page)).toHaveValue(/blast with ID 1\./);
});

test('Post All in the opened row of the Blasts table', async ({ page, request }) => {
  await page.goto('/#/blasts');
  await row(page, 'Offline maps').locator('.opener').click();
  const inside = page.locator('tr.inside');
  await expect(inside).toContainText("in the blast aren't ready");
  await agentAll(page, inside);
  await expect(prompt(page)).toHaveValue(/blast with ID 5\./);
  await expect(dialog(page)).toContainText('LinkedIn, ID 8: a gap: [article link]');
  const text = await prompt(page).inputValue();
  await dialog(page).getByRole('button', { name: 'Copy' }).click();
  await expect(dialog(page).getByRole('status')).toContainText('Copied');
  expect(await clipboard(page)).toBe(text);
  await dialog(page).getByRole('button', { name: 'Close' }).click();
  await expect(inside).toBeVisible();                                        // the row stays open

  // Text that isn't saved in the open post of that blast counts here too.
  const item = find(await data(request), 'offline-maps', 'linkedin');
  await keep(request, item, async () => {
    await inside.locator('.posts').getByRole('button', { name: item.title, exact: true }).first().click();
    await body(page).fill('Changed beside the table.');
    await inside.getByRole('button', { name: 'Post All' }).click();
    await expect(dialog(page)).toContainText("isn't saved yet");
    await dialog(page).getByRole('button', { name: 'Save' }).click();
    await dialog(page).getByRole('button', { name: 'Copy a prompt for an agent' }).click();
    await expect(prompt(page)).toHaveValue(/blast with ID 5\./);
    expect(find(await data(request), 'offline-maps', 'linkedin').text).toBe('Changed beside the table.');
  });
});

test('Post to X opens its page for a new post in a new tab, with the text, and copies it', async ({ page, request }) => {
  const item = await open(page, request, 'watering-reminders', 'x');
  const url = await opens(page, () => button(page, 'Post to X').click());
  const { body: saved } = await (await request.get(`/api/items/${item.id}/text`)).json() as { body: string };
  expect(url).toBe(`https://x.com/intent/post?text=${encodeURIComponent(saved)}`);
  await expect(page.locator('.toast')).toContainText("Copied. Paste it there if it isn't filled in.");
  expect(await clipboard(page)).toBe(saved);
  await expect(dialog(page)).toHaveCount(0);
});

test('when copying is refused, the tab still opens, and the page says so', async ({ page, request }) => {
  await page.addInitScript(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no')); });
  await open(page, request, 'watering-reminders', 'x');
  expect(await opens(page, () => button(page, 'Post to X').click())).toContain('https://x.com/intent/post');
  await expect(page.locator('.toast')).toContainText("Couldn't copy the text");
});

test('unsaved text is saved first, and then the tab has it', async ({ page, request }) => {
  const item = await open(page, request, 'watering-reminders', 'bluesky');
  await keep(request, item, async () => {
    await body(page).fill('Just typed, not saved.');
    await button(page, 'Post to Bluesky').click();
    await dialog(page).getByRole('button', { name: 'Save' }).click();
    expect(await opens(page, () => dialog(page).getByRole('button', { name: 'Open Bluesky' }).click())).toBe(`https://bsky.app/intent/compose?text=${encodeURIComponent('Just typed, not saved.')}`);
  });
});

test('a gap does not block: post it anyway', async ({ page, request }) => {
  await open(page, request, 'offline-maps', 'linkedin');
  await button(page, 'Post to LinkedIn').click();
  expect(await opens(page, () => dialog(page).getByRole('button', { name: 'Post it anyway' }).click())).toBe('https://www.linkedin.com/feed/?shareActive=true');
});

test('an article is copied with its title and formatting', async ({ page, request }) => {
  const item = (await data(request)).items.find((i) => i.platform === 'medium' && i.text.trim())!;
  await keep(request, item, async () => {
    expect((await request.patch('/api/items', { headers: json, data: { ids: [item.id], status: 'ready' } })).ok()).toBe(true);
    await page.goto(`/#/content/${item.id}`);
    // With a gap in it, the page asks first.
    const anyway = dialog(page).getByRole('button', { name: 'Post it anyway' });
    const asks = item.gaps.length > 0 || item.over_limit;
    if (asks) await button(page, 'Post to Medium').click();
    expect(await opens(page, () => (asks ? anyway : button(page, 'Post to Medium')).click())).toBe('https://medium.com/new-story');
    await expect(page.locator('.toast').first()).toContainText('Copied');
    const [html, plain] = await page.evaluate(async () => {
      const [c] = await navigator.clipboard.read();
      return [await (await c.getType('text/html')).text(), await (await c.getType('text/plain')).text()];
    });
    expect(html).toContain('<h1>');
    expect(html).toContain('<p>');
    expect(plain.length).toBeGreaterThan(20);
  });
});

test('an address that needs your user name asks once, saves it, and opens the right one', async ({ page, request }) => {
  const set = (username: string, url: string) => request.put('/api/posting', { headers: json, data: { platform: 'x', username, url } });
  expect((await set('', 'https://x.com/{username}/compose')).ok()).toBe(true);
  try {
    await open(page, request, 'watering-reminders', 'x');
    await button(page, 'Post to X').click();
    const name = dialog(page).getByLabel('Your X user name');
    await name.fill('two words');
    await expect(dialog(page).getByRole('button', { name: 'Open X' })).toBeDisabled();
    await name.fill('@sam.w');
    expect(await opens(page, () => dialog(page).getByRole('button', { name: 'Open X' }).click())).toBe('https://x.com/sam.w/compose');
    await expect.poll(async () => (await data(request)).posting.x.username).toBe('sam.w');
    expect(await opens(page, () => button(page, 'Post to X').click())).toBe('https://x.com/sam.w/compose');
  } finally {
    await set('', '');
  }
});

test('Post All has a button for each post, and marks what was opened', async ({ page, request }) => {
  await page.goto('/#/blasts');
  await row(page, 'Offline maps').locator('.opener').click();
  await page.locator('tr.inside').getByRole('button', { name: 'Post All' }).click();
  const list = dialog(page).getByRole('list', { name: 'To post' });
  const count = await list.getByRole('listitem').count();
  expect(count).toBeGreaterThan(1);
  const linkedin = list.getByRole('listitem').filter({ hasText: 'LinkedIn, ID 8' });
  await expect(linkedin).toContainText('Not ready: a gap: [article link]');
  await linkedin.getByRole('button', { name: 'Open LinkedIn, ID 8' }).click();
  await expect(linkedin).toContainText('Post it anyway?');
  expect(await opens(page, () => linkedin.getByRole('button', { name: 'Post it anyway' }).click())).toContain('linkedin.com/feed');
  await expect(linkedin).toContainText('Opened');
  await expect(list.getByText('Opened')).toHaveCount(1);
  expect((await data(request)).items.find((i) => i.number === 8)!.status).not.toBe('posted');
});

test('Post addresses in the menu are saved, and the usual one comes back', async ({ page }) => {
  await page.goto('/#/content');
  const show = async () => {
    await page.getByRole('button', { name: 'Menu' }).click();
    await page.getByRole('button', { name: 'Post addresses' }).click();
  };
  await show();
  const x = dialog(page).getByRole('form', { name: 'X' });
  await x.getByLabel('Address').fill('https://x.com/compose/{username}?t={text}');
  await x.getByLabel('User name').fill('sam');
  await x.getByRole('button', { name: 'Save X' }).click();
  await expect(page.locator('.toast')).toContainText('Saved for X');
  await page.reload();
  await show();
  await expect(x.getByLabel('Address')).toHaveValue('https://x.com/compose/{username}?t={text}');
  await expect(x.getByLabel('User name')).toHaveValue('sam');
  await x.getByRole('button', { name: 'Use the usual address' }).click();
  await expect(x.getByLabel('Address')).toHaveValue('https://x.com/intent/post?text={text}');
  await x.getByLabel('User name').fill('');
  await x.getByRole('button', { name: 'Save X' }).click();
  await expect(x.getByRole('button', { name: 'Use the usual address' })).toHaveCount(0);
});
