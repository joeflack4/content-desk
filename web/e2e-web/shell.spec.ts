// The top bar and the post buttons on the web, with real posts in a team of their own. The platforms are never loaded.
import { expect, test, type Page } from '@playwright/test';
import type { Data } from '../src/types';

const PASSWORD = 'correct horse battery';
const PLATFORMS = /^https:\/\/([\w-]+\.)*(x\.com|linkedin\.com|bsky\.app|medium\.com|youtube\.com)\//;
test.beforeEach(({ context }) => context.route(PLATFORMS, (r) => r.fulfill({ contentType: 'text/html', body: '<title>blocked</title>' })));

const menu = (page: Page) => page.getByRole('button', { name: 'Menu', exact: true });
const popover = (page: Page) => page.locator('.popover');
const line = (page: Page) => page.locator('.post-line');
const dialog = (page: Page) => page.getByRole('dialog');

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email').fill('lee@example.com');
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(menu(page)).toBeVisible();
}
/** The API as the signed-in page sees it. */
const api = <T,>(page: Page, method: string, url: string, body?: unknown) => page.evaluate(async ([method, url, body]) => {
  const me = await (await fetch('/api/me')).json();
  const res = await fetch(url as string, { method: method as string, headers: { 'Content-Type': 'application/json', 'X-Team': String(me.teams[0].id) }, body: body as string | undefined });
  return res.json();
}, [method, url, body === undefined ? undefined : JSON.stringify(body)] as const) as Promise<T>;
const address = (page: Page, username: string, url: string) => api(page, 'PUT', '/api/posting', { platform: 'x', username, url });
const opens = async (page: Page, click: () => Promise<void>) => {
  const [tab] = await Promise.all([page.context().waitForEvent('page'), click()]);
  await tab.waitForLoadState();
  const url = tab.url();
  await tab.close();
  return url;
};

let made: number[] = [];
/** A blast with a post for X and one for Bluesky, once. */
async function posts(page: Page) {
  if (!made.length) {
    const blast = await api<{ id: number }>(page, 'POST', '/api/blasts', { name: 'Seed swap' });
    made = (await api<{ ids: number[] }>(page, 'POST', `/api/blasts/${blast.id}/posts`, { platforms: ['x', 'bluesky'], title: 'Seed swap', body: 'Bring seeds & pots.' })).ids;
    await page.reload();
  }
  const data = await api<Data>(page, 'GET', '/api/data');
  return Object.fromEntries(data.items.filter((i) => made.includes(i.id)).map((i) => [i.platform, i])) as Record<'x' | 'bluesky', Data['items'][number]>;
}

test('the menu names you and the team, and cuts long names', async ({ page }) => {
  await signIn(page);
  const long = 'Leopold Alexander Featherstonehaugh';
  await api(page, 'PATCH', '/api/account', { name: long });
  await page.reload();
  await expect(menu(page)).toHaveText('');
  await menu(page).click();
  const user = popover(page).getByText('User:');
  await expect(user.locator('[aria-hidden]')).toHaveText('Leopold Alexander Feath…');
  await expect(user.locator('.sr')).toHaveText(long);
  await user.hover();
  await expect(page.getByRole('tooltip')).toHaveText(long);
  await expect(popover(page).getByText('Team:')).toContainText('Painters');
  await expect(popover(page).getByRole('button')).toHaveText(['All teams', 'Team settings', 'Account settings', 'Keyboard shortcuts', 'Sign out']);
  await popover(page).getByRole('button', { name: 'Keyboard shortcuts' }).click();
  await expect(dialog(page)).toContainText('Post priority');
  await api(page, 'PATCH', '/api/account', { name: 'Lee' });
});

test('a sleeping server: a spinner, and after a while what takes so long', async ({ page }) => {
  await signIn(page);
  let answer = () => {};
  const held = new Promise<void>((done) => { answer = done; });
  await page.route('**/api/data', async (r) => { await held; await r.continue(); });
  await page.reload();
  const waiting = page.locator('.splash .spinner-line');
  await expect(waiting).toHaveText('Loading…');
  await expect(waiting).toHaveText('Waking up the server…', { timeout: 5000 });
  answer();
  await expect(page.getByRole('navigation')).toBeVisible();
});

test('Post to X: asks for the user name once, and opens the address with the text', async ({ page }) => {
  await signIn(page);
  const { x } = await posts(page);
  await address(page, '', 'https://x.com/{username}/compose?text={text}');
  await page.goto(`/#/content/${x.id}`);
  await page.reload();
  await line(page).getByRole('button', { name: 'Post to X' }).click();
  await dialog(page).getByLabel('Your X user name').fill('lee_paints');
  const url = await opens(page, () => dialog(page).getByRole('button', { name: 'Open X' }).click());
  expect(url).toBe(`https://x.com/lee_paints/compose?text=${encodeURIComponent('Bring seeds & pots.')}`);
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('Bring seeds & pots.');
  await expect(page.locator('.toast').first()).toContainText('Copied');
  await expect.poll(async () => (await api<Data>(page, 'GET', '/api/data')).posting.x.username).toBe('lee_paints');
  expect(await opens(page, () => line(page).getByRole('button', { name: 'Post to X' }).click())).toContain('/lee_paints/');
  await address(page, '', '');
});

test('Post All opens each post by its own button', async ({ page }) => {
  await signIn(page);
  const { x, bluesky } = await posts(page);
  await page.goto(`/#/content/${x.id}`);
  await line(page).getByRole('button', { name: 'Post All' }).click();
  const list = dialog(page).getByRole('list', { name: 'To post' });
  await expect(list.getByRole('listitem')).toHaveCount(2);
  expect(await opens(page, () => list.getByRole('button', { name: `Open Bluesky, ID ${bluesky.number}` }).click())).toContain('https://bsky.app/intent/compose?text=Bring%20seeds');
  await expect(list.getByText('Opened')).toHaveCount(1);
  await expect(dialog(page).getByRole('button', { name: 'Copy a prompt for an agent' })).toBeVisible();
});

test('post addresses in Team settings are there after a reload', async ({ page }) => {
  await signIn(page);
  await page.goto('/#/team');
  const x = page.getByRole('form', { name: 'X' });
  await x.getByLabel('User name').fill('lee_paints');
  await x.getByLabel('Address').fill('https://x.com/new/{username}');
  await x.getByRole('button', { name: 'Save X' }).click();
  await expect(page.locator('.toast')).toContainText('Saved for X');
  await page.reload();
  await expect(x.getByLabel('User name')).toHaveValue('lee_paints');
  await expect(x.getByLabel('Address')).toHaveValue('https://x.com/new/{username}');
  await x.getByRole('button', { name: 'Use the usual address' }).click();
  await expect(x.getByLabel('Address')).toHaveValue('https://x.com/intent/post?text={text}');
  await address(page, '', '');
});

test('what waits for GitHub: the list, the choice for a conflict, and Send now', async ({ page }) => {
  await signIn(page);
  await page.route(/\/api\/teams\/\d+$/, async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, json: { ...await res.json(), connection: { kind: 'github', repo: 'lee/garden' } } });
  });
  let files = [{ path: 'posts/seeds/x.md', conflict: true }, { path: 'posts/seeds/bluesky.md', conflict: true }, { path: 'posts/seeds/linkedin.md', conflict: false }];
  const change = async () => {
    const data = await api<Data>(page, 'GET', '/api/data');
    return { ...data, github: { ...data.github, files } };
  };
  const real = await change();
  await page.route('**/api/data', (r) => r.fulfill({ json: { ...real, github: { ...real.github, files } } }));
  const sent: [string, unknown][] = [];
  let finish = () => {};
  const slow = new Promise<void>((done) => { finish = done; });
  let hold = false;
  await page.route('**/api/flush', async (r) => {
    if (hold) await slow;
    await r.fulfill({ json: { committed: false, labels: 0, error: 'GitHub cannot be reached', waiting: true } });
  });
  await page.route(/\/api\/files\/(keep|discard)$/, (r) => {
    const paths = (r.request().postDataJSON() as { paths: string[] }).paths;
    sent.push([new URL(r.request().url()).pathname, paths]);
    files = files.filter((f) => !paths.includes(f.path));
    return r.fulfill({ json: { data: { ...real, github: { ...real.github, files } } } });
  });
  await page.reload();
  const status = page.locator('.github');
  await expect(status).toContainText('Saved. 3 changes waiting for GitHub. 2 need your choice');
  await status.getByRole('button').click();
  await expect(popover(page)).toContainText('Nothing is lost while GitHub can\'t be reached');
  await expect(popover(page).getByRole('list', { name: 'Waiting files' }).getByRole('listitem')).toHaveCount(3);
  await popover(page).getByRole('button', { name: 'Keep mine of posts/seeds/x.md' }).click();
  await expect.poll(() => sent.length).toBe(1);
  await popover(page).getByRole('button', { name: 'Take the version from GitHub of posts/seeds/bluesky.md' }).click();
  await expect(dialog(page)).toContainText('goes to the trash');
  expect(sent).toHaveLength(1);
  await dialog(page).getByRole('button', { name: 'Discard my version' }).click();
  await expect.poll(() => sent).toEqual([['/api/files/keep', ['posts/seeds/x.md']], ['/api/files/discard', ['posts/seeds/bluesky.md']]]);
  await expect(status).toContainText('Saved. 1 change waiting for GitHub. GitHub cannot be reached');
  await status.getByRole('button').click();
  await expect(popover(page)).toContainText('Last problem: GitHub cannot be reached');
  hold = true;
  await popover(page).getByRole('button', { name: 'Send now' }).click();
  await expect(status).toContainText('Sending…');
  await expect(status.locator('.spinner')).toBeVisible();
  finish();
  await expect(status.getByRole('button')).toContainText('1 change waiting');
  await expect(page.getByRole('button', { name: /^Commit \d/ })).toHaveCount(0);
});
