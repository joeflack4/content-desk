import { expect, test } from '@playwright/test';

test('one menu, behind the person icon: shortcuts and post addresses, and no names locally', async ({ page }) => {
  await page.goto('/#/content');
  const menu = page.getByRole('button', { name: 'Menu', exact: true });
  await expect(menu).toHaveText('');
  await expect(page.getByRole('button', { name: 'Keyboard shortcuts' })).toHaveCount(0);
  await menu.click();
  const open = page.locator('.popover');
  await expect(open.getByRole('button')).toHaveText(['Keyboard shortcuts', 'Post addresses']);
  await expect(open).not.toContainText('User:');
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');                       // the first entry has the focus
  await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await page.keyboard.press('?');
  await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible();
});

test('waiting shows a spinner: the first load, and a change on its way', async ({ page, request }) => {
  let answer = () => {};
  const held = new Promise<void>((done) => { answer = done; });
  await page.route('**/api/data', async (r) => { await held; await r.continue(); });
  await page.goto('/#/content');
  await expect(page.getByRole('status').filter({ hasText: 'Loading…' }).locator('.spinner')).toBeVisible();
  await page.waitForTimeout(3300);
  await expect(page.getByText('Loading…')).toBeVisible();         // no server to wake up locally
  answer();
  await expect(page.getByRole('navigation')).toBeVisible();
  let finish = () => {};
  const slow = new Promise<void>((done) => { finish = done; });
  await page.route('**/api/sync', async (r) => { await slow; await r.continue(); });
  await page.getByRole('button', { name: 'Sync', exact: true }).click();
  await expect(page.locator('.sync .spinner')).toBeVisible();
  finish();
  await expect(page.locator('.sync .spinner')).toHaveCount(0);
  await page.route('**/api/priority', async (r) => { await new Promise((done) => setTimeout(done, 1500)); await r.continue(); });
  const item = (await (await request.get('/api/data')).json()).items[0] as { id: number };
  await page.goto(`/#/content/${item.id}/full`);
  await expect(page.locator('.item h1')).toBeVisible();
  await page.locator('.item h1').click({ position: { x: 1, y: 1 } });
  await page.keyboard.press('Escape');
  await page.keyboard.press('3');
  await expect(page.locator('.topbar').getByText('Saving…')).toBeVisible();
  await expect(page.locator('.topbar').getByText('Saving…')).toHaveCount(0);
  await page.keyboard.press('0');
});
