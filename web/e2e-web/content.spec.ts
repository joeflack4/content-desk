// A team's repo: connecting it, keeping in step with it, and what happens when both sides changed. The server here has no
// GitHub App, so the browser answers for GitHub's part.
import { expect, test, type Page, type Request } from '@playwright/test';
import type { Data, Item, ItemText } from '../src/types';

const PASSWORD = 'correct horse battery';
const menu = (page: Page) => page.getByRole('button', { name: /^Settings\. Team:/ });
const choose = async (page: Page, what: string) => { await menu(page).click(); await page.locator('.popover').getByRole('button', { name: what, exact: true }).click(); };

async function signIn(page: Page, email: string) {
  await page.goto('/');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(menu(page)).toBeVisible();
}

/** The server says it can connect GitHub. */
const canConnect = (page: Page) => page.route('**/api/me', async (r) => {
  const res = await r.fetch();
  await r.fulfill({ response: res, json: { ...await res.json(), connect: { github: true, drive: false } } });
});
/** The team has a repo. Returns a switch: false, and it has none. */
async function withRepo(page: Page) {
  const state = { on: true };
  await page.route(/\/api\/teams\/\d+$/, async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, json: { ...await res.json(), connection: state.on ? { kind: 'github', repo: 'sam/garden' } : null } });
  });
  return state;
}
const watch = (page: Page, path: string) => {
  const seen: Request[] = [];
  page.on('request', (r) => { if (new URL(r.url()).pathname === path) seen.push(r); });
  return seen;
};

const item: Item = {
  id: 1, number: 1, audience: null, key: 'posts/garden/article.md', title: 'Watering reminders', title_set: false, group: 'written', kind: 'article', platform: 'medium', status: 'ready',
  post_priority: 2, post_priority_from: 'you', creation_priority: null, issues: [], labels: [], project: 'garden', effort: null, blasts: [], links: [], folder: 'posts/garden', path: 'posts/garden/article.md',
  section: null, words: 3, chars: 20, over_limit: false, no_description: false, gaps: [], seconds: null, url: null, posted_at: null, updated_at: '2026-01-01T00:00:00Z', text: 'Water your plants.',
  notes: '', scheduled_on: null, scheduled_time: null, comments: 0,
};
const data: Data = {
  items: [item], issues: [], labels: [], blasts: [], platforms: [{ id: 'medium', name: 'Medium', has_subject: false, limit: null }],
  coverage: { settled: [], unlinked_items: [], unclaimed_files: [], unknown_issues: [], ideas_without_content: [], files: 1 },
  github: { waiting: 0, error: null, last_sync: null, last_push: null, backup_error: null },
};
const text: ItemText = { id: 1, has_subject: false, subject: '', body: 'Water your plants.', notes: '', script: null, hash: 'h', shared_with: [], previews: [], media: [] };
async function withPost(page: Page) {
  await page.route('**/api/items/1/comments', (r) => r.fulfill({ json: { comments: [] } }));
  await page.route('**/api/data', (r) => r.fulfill({ json: data }));
  await page.route('**/api/items/1/text', (r) => r.fulfill({ json: text }));
}

test('connect a repo: to GitHub and back, pick one, and the code leaves the address', async ({ page }) => {
  await canConnect(page);
  await signIn(page, 'sam@example.com');
  const teamId = Number((await (await page.request.get('/api/me')).json()).teams[0].id);
  const repos = ['sam/garden', ...Array.from({ length: 9 }, (_, n) => `sam/other-${n}`)];
  const sent: unknown[] = [];
  await page.route('**/github/start', (r) => r.fulfill({ json: { url: '/?from=github&code=made-up-code&state=made-up-state' } }));
  await page.route('**/api/teams/github/repos', (r) => { sent.push(r.request().postDataJSON()); return r.fulfill({ json: { team: teamId, repos, ticket: 'a-ticket', install: 'https://github.com/apps/desk/installations/new' } }); });
  let finish = () => {};
  const read = new Promise<void>((done) => { finish = done; });
  await page.route('**/github/connect', async (r) => { sent.push(r.request().postDataJSON()); await read; await r.fulfill({ json: { repo: 'sam/garden', files: 12 } }); });
  await choose(page, 'Team settings');
  await expect(page.getByRole('button', { name: 'Connect Google Drive' })).toBeDisabled();
  await page.getByRole('button', { name: 'Connect GitHub' }).click();
  await expect(page.getByRole('heading', { name: 'Connect a repo to Gardeners' })).toBeVisible();
  expect(new URL(page.url()).search).toBe('');
  await expect(page.getByRole('link', { name: 'Give Content Desk access to a repo on GitHub' })).toHaveAttribute('target', '_blank');
  await page.getByLabel('Find a repo').fill('gard');
  await expect(page.getByRole('radio')).toHaveCount(1);
  await page.getByRole('radio', { name: 'sam/garden' }).check();
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Reading the repo');
  const loads = watch(page, '/api/data');
  finish();
  await expect(page).toHaveURL(/#\/blasts$/);
  await expect.poll(() => loads.length).toBeGreaterThan(0);
  expect(sent).toEqual([{ code: 'made-up-code', state: 'made-up-state' }, { ticket: 'a-ticket', repo: 'sam/garden' }]);
});

test('no repo to pick, and a no from GitHub', async ({ page }) => {
  await signIn(page, 'sam@example.com');
  await page.route('**/api/teams/github/repos', (r) => r.fulfill({ json: { team: 1, repos: [], ticket: 't', install: 'https://github.com/apps/desk/installations/new' } }));
  await page.goto('/?from=github&code=c&state=s');
  await expect(page.getByText('No repo to pick yet.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Connect', exact: true })).toHaveCount(0);
  await page.goto('/?from=github&error=access_denied');
  await expect(page.getByRole('heading', { name: "GitHub wasn't connected" })).toBeVisible();
  expect(new URL(page.url()).search).toBe('');
  await page.getByRole('button', { name: 'Back to Content Desk' }).click();
  await expect(page.getByRole('heading', { name: 'Team settings' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Connect GitHub' })).toBeDisabled();         // the real server has no GitHub App
  await expect(page.getByText('Not set up on this server yet')).toBeVisible();
});

test('a connected team shows its repo, and can be disconnected', async ({ page }) => {
  const repo = await withRepo(page);
  await canConnect(page);
  let deleted = 0;
  await page.route('**/connection', (r) => { deleted++; repo.on = false; return r.fulfill({ json: { ok: true } }); });
  await signIn(page, 'sam@example.com');
  await choose(page, 'Team settings');
  await expect(page.getByRole('link', { name: 'sam/garden' })).toHaveAttribute('href', 'https://github.com/sam/garden');
  await page.getByRole('button', { name: 'Disconnect' }).click();
  await expect(page.getByRole('dialog')).toContainText('Nothing changes on GitHub');
  await page.getByRole('button', { name: 'Stay connected' }).click();
  expect(deleted).toBe(0);
  await page.getByRole('button', { name: 'Disconnect' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(page.getByRole('button', { name: 'Connect GitHub' })).toBeEnabled();
  expect(deleted).toBe(1);
});

test('opening reads what is new without losing typed text, and changes are sent after a pause and when the page is hidden', async ({ page }) => {
  await withRepo(page);
  await withPost(page);
  const flushes = watch(page, '/api/flush');
  const loads = watch(page, '/api/data');
  let answer = () => {};
  const opened = new Promise<void>((done) => { answer = done; });
  await page.route('**/api/open', async (r) => { await opened; await r.fulfill({ json: { fresh: true } }); });
  await page.route('**/api/flush', (r) => r.fulfill({ json: { committed: false, labels: 0, error: flushes.length > 1 ? 'GitHub said no' : null } }));
  await page.route('**/api/items', (r) => r.fulfill({ json: { data, undo: null } }));
  await signIn(page, 'sam@example.com');
  await page.goto('/#/content/1');
  await page.getByLabel('Body').fill('typed, not saved');
  const before = loads.length;
  answer();
  await expect.poll(() => loads.length).toBeGreaterThan(before);
  await expect(page.getByLabel('Body')).toHaveValue('typed, not saved');
  await expect.poll(() => flushes.length).toBe(1);
  await page.locator('.post-line').getByRole('button', { name: 'Mark Done' }).click();
  await page.waitForTimeout(3000);
  expect(flushes.length).toBe(1);                              // not yet
  await expect.poll(() => flushes.length, { timeout: 6000 }).toBe(2);
  await expect(page.locator('.github')).toContainText('GitHub: GitHub said no');
  const changed = page.waitForResponse((r) => r.url().endsWith('/api/items'));
  await page.locator('.post-line').getByRole('button', { name: 'Mark Done' }).click();
  await changed;
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  await expect.poll(() => flushes.length, { timeout: 2000 }).toBe(3);
});

test('a team without a repo is never flushed', async ({ page }) => {
  await withPost(page);
  await page.route('**/api/items', (r) => r.fulfill({ json: { data, undo: null } }));
  const flushes = watch(page, '/api/flush');
  await signIn(page, 'sam@example.com');
  await page.goto('/#/content/1');
  await page.locator('.post-line').getByRole('button', { name: 'Mark Done' }).click();
  await page.waitForTimeout(6000);
  expect(flushes.length).toBe(0);
});

test('a commit refused because GitHub changed too: take theirs, after asking', async ({ page }) => {
  await withPost(page);
  const path = 'posts/garden/article.md';
  const sent: unknown[] = [];
  await page.route('**/api/items/1/uncommitted*', (r) => r.fulfill({ json: { files: [{ path, kind: 'changed', text: true }, { path: 'posts/garden/notes.md', kind: 'new', text: true }], pushes: true } }));
  await page.route('**/api/items/1/commit*', (r) => r.fulfill({ status: 409, json: { detail: `${path} was also changed on GitHub. Bring the two together first` } }));
  await page.route('**/api/files/discard', (r) => { sent.push(r.request().postDataJSON()); return r.fulfill({ json: { data } }); });
  await signIn(page, 'sam@example.com');
  await page.goto('/#/content/1');
  await page.getByRole('button', { name: 'Commit 2 files' }).click();
  await page.getByRole('button', { name: 'Commit and push' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('was also changed on GitHub');
  await expect(dialog.getByRole('checkbox', { name: path })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'posts/garden/notes.md' })).not.toBeChecked();
  await dialog.getByRole('button', { name: 'Take the version from GitHub' }).click();
  await expect(dialog).toContainText('Your changes to these files go to the trash.');
  expect(sent).toEqual([]);
  await dialog.getByRole('button', { name: 'Discard my changes' }).click();
  await expect(page.getByText('Took the version from GitHub')).toBeVisible();
  expect(sent).toEqual([{ paths: [path] }]);
});

test('a new team starts with a way in, and can write a post without a repo', async ({ page }) => {
  await signIn(page, 'kim@example.com');
  await choose(page, 'All teams');
  await page.getByLabel('Team name').fill('Writers');
  await page.getByRole('button', { name: 'Create team' }).click();
  await expect(page.getByText('No posts yet.')).toBeVisible();
  await page.getByRole('button', { name: 'New blast' }).first().click();
  await page.getByRole('dialog').getByLabel('Name').fill('First story');
  await page.getByRole('dialog').getByRole('button', { name: /Create|Save|Add/ }).click();
  await page.locator('.blast-table').getByText('First story', { exact: true }).click();
  await page.getByRole('button', { name: 'Add new' }).click();
  const form = page.getByRole('dialog').or(page.locator('form')).first();
  await form.getByRole('checkbox', { name: 'LinkedIn' }).check();
  await form.locator('textarea').fill('Our first post.');
  const added = page.waitForResponse((r) => /\/api\/blasts\/\d+\/posts$/.test(r.url()));
  await form.getByRole('button', { name: /^Add/ }).click();
  const res = await added;
  expect([res.status(), res.ok() ? '' : await res.text()]).toEqual([200, '']);
  await expect(page.getByLabel('Body')).toHaveValue(/Our first post\./);
  await expect(page.getByText('No posts yet.')).toHaveCount(0);
});
