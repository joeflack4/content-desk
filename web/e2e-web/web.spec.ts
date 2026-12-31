import { expect, test, type Page } from '@playwright/test';
import type { Data, Item, ItemText } from '../src/types';

const PASSWORD = 'correct horse battery';
const menu = (page: Page) => page.getByRole('button', { name: 'Menu', exact: true });
/** The page may draw anew while the menu opens, so a click can find it gone: then once more. */
const choose = (page: Page, what: string) => expect(async () => {
  if (!await page.locator('.popover').isVisible()) await menu(page).click();
  await page.locator('.popover').getByRole('button', { name: what, exact: true }).click({ timeout: 1000 });
}).toPass();
/** What the menu says. Again if it opened on the page from before. */
const inTeam = (page: Page, name: string) => expect(async () => {
  if (!await page.locator('.popover').isVisible()) await menu(page).click({ timeout: 1000 });
  await expect(page.locator('.popover')).toContainText(`Team: ${name}`, { timeout: 500 });
  await page.keyboard.press('Escape');
}).toPass();

async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto('/');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(menu(page)).toBeVisible();
}

// The content routes are another part of the server: here the browser answers them, with one made-up post.
const item: Item = {
  id: 1, number: 1, audience: null, key: 'posts/garden/social-posts.md#X@x', title: 'Watering reminders', title_set: false, group: 'written', kind: 'post', platform: 'x', status: 'ready',
  post_priority: 2, post_priority_from: 'you', creation_priority: null, issues: [], labels: [], project: 'garden', effort: null, blasts: [], links: [], folder: 'posts/garden', path: 'posts/garden/social-posts.md',
  section: 'X', words: 3, chars: 20, notes: '', scheduled_on: null, scheduled_time: null, comments: 0, over_limit: false, no_description: false, gaps: [], seconds: null, url: null, posted_at: null, updated_at: '2026-01-01T00:00:00Z', text: 'Water your plants.',
};
const data: Data = {
  items: [item], issues: [], labels: [], blasts: [], platforms: [{ id: 'x', name: 'X', has_subject: false, limit: 280 }],
  posting: Object.fromEntries(['medium', 'linkedin', 'x', 'bluesky', 'youtube'].map((p) => [p, { url: 'https://example.com/new', usual: 'https://example.com/new', username: null }])) as Data['posting'],
  coverage: { settled: [], unlinked_items: [], unclaimed_files: [], unknown_issues: [], ideas_without_content: [], files: 1 },
  github: { files: [], waiting: 0, error: null, last_sync: null, last_push: null, backup_error: null },
};
const body = 'Water your plants. ![The bed](https://example.com/bed.png) ![The map](map.png)';
const text: ItemText = { id: 1, has_subject: false, subject: '', body, notes: '', script: null, hash: 'h', previews: [],
  media: [{ path: 'posts/garden/clip.mp4', url: 'https://github.com/sam/garden/blob/main/posts/garden/clip.mp4' }, { path: 'posts/garden/map.png', url: null }] };
async function withPost(page: Page) {
  await page.route('**/api/items/1/comments', (r) => r.fulfill({ json: { comments: [] } }));
  await page.route('**/api/data', (r) => r.fulfill({ json: data }));
  await page.route('**/api/items/1/text', (r) => r.fulfill({ json: text }));
}
/** An article: its text has a preview. */
const article = async (page: Page) => {
  await withPost(page);
  await page.route('**/api/data', (r) => r.fulfill({ json: { ...data, items: [{ ...item, platform: 'medium', kind: 'article' }], platforms: [{ id: 'medium', name: 'Medium', has_subject: false, limit: null }] } }));
};

test('invite somebody with a copied link, and they sign up with it', async ({ page, browser }) => {
  await signIn(page, 'sam@example.com');
  await choose(page, 'Team settings');
  await expect(page.getByRole('button', { name: 'Connect GitHub' })).toBeDisabled();
  await expect(page.getByRole('list', { name: 'Members' })).toContainText('sam@example.com');
  await page.getByLabel('Their email').fill('ada@example.com');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await expect(page.getByRole('list', { name: 'Open invites' })).toContainText('ada@example.com');
  await page.getByRole('button', { name: 'Copy link' }).click();
  await expect(page.getByRole('button', { name: 'Copied' })).toBeVisible();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  expect(link).toContain('/#/invite/');

  const other = await (await browser.newContext()).newPage();
  await other.goto(link);
  await expect(other.getByRole('heading', { name: 'Join Gardeners' })).toBeVisible();
  await other.getByLabel('Your name').fill('Ada');
  await other.getByLabel('Email').fill('ada@example.com');
  await other.getByLabel('Password').fill(PASSWORD);
  await other.getByRole('button', { name: 'Sign up and join' }).click();
  await inTeam(other, 'Gardeners');
  await expect(other).toHaveURL(/#\/blasts$/);
  await other.goto(link);
  await expect(other.getByRole('alert')).toContainText("doesn't work any more");
  await other.context().close();
});

test('signed out: sign in, what email would do, and no way to sign up without an invite', async ({ page }) => {
  await page.goto('/#/content');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(page.getByText('To sign up, you need an invite link.')).toBeVisible();
  await page.getByRole('link', { name: 'Forgot your password?' }).click();
  await expect(page.getByText("Email isn't set up yet, so a password can't be reset by mail.")).toBeVisible();
  await page.goto('/#/signup');
  await expect(page.getByText('you can only sign up with an invite link')).toBeVisible();
  await page.goto('/#/signin');
  await page.getByLabel('Email').fill('sam@example.com');
  await page.getByLabel('Password').fill('not the password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toContainText('Wrong email or password');
});

test('make a team and switch between them', async ({ page }) => {
  await signIn(page, 'kim@example.com');
  const asked: string[] = [];
  page.on('request', (r) => { if (r.url().endsWith('/api/data')) asked.push(r.headers()['x-team']); });
  await page.getByRole('navigation').getByRole('link', { name: 'Content' }).click();
  await choose(page, 'All teams');
  await expect(page.getByRole('list', { name: 'Your teams' })).toContainText('Cooks');
  await page.getByLabel('Team name').fill('Bakers');
  await page.getByRole('button', { name: 'Create team' }).click();
  await inTeam(page, 'Bakers');
  await expect(page).toHaveURL(/#\/blasts$/);
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  const bakers = asked.at(-1);
  await choose(page, 'Switch to Cooks');
  await inTeam(page, 'Cooks');
  await expect.poll(() => asked.at(-1)).not.toBe(bakers);
  await page.reload();
  await inTeam(page, 'Cooks');                                  // the one you were in last
  await choose(page, 'All teams');
  await page.getByRole('button', { name: 'Open Bakers' }).click();
  await inTeam(page, 'Bakers');
});

test('change your password, see the usage, and get a notice from 75%', async ({ page }) => {
  await signIn(page, 'lee@example.com');
  await choose(page, 'Account settings');
  await expect(page.getByText('lee@example.com')).toBeVisible();
  await expect(page.getByText('Verified', { exact: true })).toBeVisible();
  await expect(page.getByRole('meter', { name: 'Text stored' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Not shown' })).toBeVisible();
  await page.getByLabel('Current password').fill(PASSWORD);
  await page.getByLabel('New password').fill('a brand new password');
  await page.getByRole('button', { name: 'Change password' }).click();
  await expect(page.getByText('Changed.')).toBeVisible();
  await choose(page, 'Sign out');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await page.route('**/api/account/usage', (r) => r.fulfill({ json: { usage: [{ id: 'text', name: 'Text stored', used: 24e6, limit: 30e6, unit: 'bytes', resets_at: null, share: 0.8, note: '' }], unavailable: [] } }));
  await signIn(page, 'lee@example.com', 'a brand new password');
  await page.getByRole('link', { name: 'Text stored: 80% used' }).click();
  await expect(page.getByText('80% of the limit is used.')).toBeVisible();
});

test('the chat is off and says why, on hover and with the keyboard', async ({ page }) => {
  await withPost(page);
  await signIn(page, 'sam@example.com');
  const asked: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/api/chat')) asked.push(r.url()); });
  await page.goto('/#/content/1/full/chat');
  const chat = page.getByRole('tab', { name: 'Chat' });
  await expect(chat).toHaveAttribute('aria-disabled', 'true');
  await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
  await page.goto('/#/content/1');
  const button = page.locator('.panel').getByRole('button', { name: 'Chat' });
  const tip = page.getByRole('tooltip');
  await button.hover();
  await expect(tip).toHaveText("The chat isn't available on the web. It works in the local app");
  await button.click({ force: true });
  await expect(page).toHaveURL(/#\/content\/1$/);
  await page.mouse.move(0, 400);
  await expect(tip).toBeHidden();
  await page.locator('.panel').getByRole('button', { name: /close/i }).focus();
  await page.keyboard.press('Shift+Tab');
  await expect(button).toBeFocused();
  await expect(tip).toContainText("isn't available on the web");
  expect(asked).toEqual([]);
});

test('pictures and videos are plain links, and nothing is loaded', async ({ page }) => {
  await article(page);
  await signIn(page, 'sam@example.com');
  const loaded: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/api/file') || r.url().includes('example.com')) loaded.push(r.url()); });
  await page.goto('/#/content/1');
  const media = page.getByRole('list', { name: 'Pictures and videos' });
  await expect(media.getByRole('link', { name: 'clip.mp4' })).toHaveAttribute('href', /github\.com\/sam\/garden\/blob/);
  await expect(media).toContainText('map.png');
  await expect(media.getByRole('link')).toHaveCount(1);
  await expect(page.locator('.panel img, .panel video')).toHaveCount(0);
  await page.getByRole('radio', { name: 'Preview' }).click();
  await expect(page.locator('.preview .md').getByRole('link', { name: 'The bed' })).toHaveAttribute('href', 'https://example.com/bed.png');
  await expect(page.locator('.preview .md')).toContainText('The map');
  await expect(page.locator('.preview .md img')).toHaveCount(0);
  expect(loaded).toEqual([]);
});

test('with email: sign up, verify by the link in the mail, sign in, and reset the password', async ({ page }) => {
  const app = `http://127.0.0.1:${Number(process.env.E2E_PORT ?? 8791) + 1}`;
  const link = async (kind: string) => {
    const sent = await (await page.request.get(`${app}/test/outbox`)).json() as { to: string[]; from: string; text: string }[];
    const mail = sent.filter((m) => m.to[0] === 'ada2@example.com' && m.text.includes(`#/${kind}/`)).at(-1)!;
    expect(mail.from).toBe('Content Desk <content-desk@example.com>');
    return new RegExp(`${app}/#/${kind}/[\\w-]+`).exec(mail.text)![0];
  };
  await page.goto(`${app}/#/signup`);
  await page.getByLabel('Your name').fill('Ada');
  await page.getByLabel('Email').fill('ada2@example.com');
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByLabel('Team name').fill('Readers');
  await page.getByRole('button', { name: 'Sign up' }).click();
  await expect(page.getByRole('status')).toContainText('Check your mail');
  await page.goto(await link('verify'));
  await page.getByRole('button', { name: 'Verify my email' }).click();
  await page.getByRole('link', { name: 'Sign in' }).click();
  await page.getByLabel('Email').fill('ada2@example.com');
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await inTeam(page, 'Readers');
  await choose(page, 'Sign out');
  await page.getByRole('link', { name: 'Forgot your password?' }).click();
  await expect(page.getByRole('heading', { name: 'Forgot your password?' })).toBeVisible();
  await page.getByLabel('Email').fill('ada2@example.com');
  await page.getByRole('button', { name: 'Send the link' }).click();
  await expect(page.getByRole('status')).toContainText('a mail is on its way');
  await page.goto(await link('reset'));
  await page.getByLabel('New password').fill('a brand new password');
  await page.getByRole('button', { name: 'Set password' }).click();
  await page.getByRole('link', { name: 'Sign in' }).click();
  await page.getByLabel('Email').fill('ada2@example.com');
  await page.getByLabel('Password').fill('a brand new password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await inTeam(page, 'Readers');
});

test('unsaved text asks before you switch to a settings page', async ({ page }) => {
  await withPost(page);
  await signIn(page, 'sam@example.com');
  await page.goto('/#/content/1');
  await page.getByLabel('Body').fill('something new');
  await choose(page, 'All teams');
  await expect(page.getByRole('dialog')).toContainText("isn't saved");
  await page.getByRole('button', { name: 'Keep editing' }).click();
  await expect(page.getByLabel('Body')).toHaveValue('something new');
  await choose(page, 'All teams');
  await page.getByRole('button', { name: 'Discard' }).click();
  await expect(page.getByRole('heading', { name: 'All teams' })).toBeVisible();
});

test('at phone width nothing runs off the screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 760 });
  const fits = async () => expect(await page.evaluate(() => Math.max(...[...document.querySelectorAll('body, .page')].map((e) => e.scrollWidth - e.clientWidth)))).toBeLessThanOrEqual(0);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await fits();
  await signIn(page, 'sam@example.com');
  await expect(async () => {                                   // the page draws the menu again when the posts arrive
    const box = (await menu(page).boundingBox())!;
    expect(box.x + box.width).toBeGreaterThan(340);            // at the right
    expect(box.y).toBeLessThan(20);                            // at the top
  }).toPass({ timeout: 5000 });
  await fits();
  for (const [what, heading] of [['Team settings', 'Team settings'], ['Account settings', 'Account settings'], ['All teams', 'All teams']]) {
    await choose(page, what);
    await expect(page.getByRole('heading', { name: heading })).toBeVisible();
    await fits();
  }
  await choose(page, 'Team settings');
  await page.getByLabel('Their email').fill('a-rather-long-made-up-address@example.com');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Copy link' })).toBeInViewport();
  await fits();
});
