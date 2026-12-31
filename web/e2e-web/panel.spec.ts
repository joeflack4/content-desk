// The post panel on the web, on real content: two people of one team, and what each of them may do.
import { expect, test, type Page } from '@playwright/test';

const PASSWORD = 'correct horse battery';
const menu = (page: Page) => page.getByRole('button', { name: /^Settings\. Team:/ });
const choose = async (page: Page, what: string) => { await menu(page).click(); await page.locator('.popover').getByRole('button', { name: what, exact: true }).click(); };
const panel = (page: Page) => page.locator('.panel');

async function signIn(page: Page, email: string) {
  await page.goto('/');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(menu(page)).toBeVisible();
}

test('a new Medium text is kept, and a second person reads a comment but cannot change it', async ({ page, browser }) => {
  await signIn(page, 'sam@example.com');
  await choose(page, 'All teams');
  await page.getByLabel('Team name').fill('Growers');
  await page.getByRole('button', { name: 'Create team' }).click();
  await expect(page.getByText('No posts yet.')).toBeVisible();
  await page.getByRole('button', { name: 'New blast' }).first().click();
  await page.getByRole('dialog').getByLabel('Name').fill('Seeds');
  await page.getByRole('dialog').getByRole('button', { name: /Create|Save|Add/ }).click();
  await page.locator('.blast-table').getByText('Seeds', { exact: true }).click();
  await page.getByRole('button', { name: 'Add new' }).click();
  await page.getByRole('dialog').getByRole('checkbox', { name: 'LinkedIn' }).check();
  await page.getByRole('dialog').getByLabel('Title').fill('Sowing early');
  await page.getByRole('dialog').getByLabel('Text').fill('Sow in March.');
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await expect(panel(page).getByLabel('Body')).toHaveValue('Sow in March.');

  await panel(page).locator('.versions').getByRole('button', { name: 'Medium' }).click();
  await expect(panel(page).getByLabel('Subject')).toHaveValue('Sowing early');
  await panel(page).getByLabel('Text for Medium').fill('Sow in March, under glass.');
  await panel(page).getByRole('button', { name: 'Save for Medium' }).click();
  await expect(panel(page).getByLabel('Body')).toHaveValue('Sow in March, under glass.');
  await page.reload();
  await expect(panel(page).getByLabel('Body')).toHaveValue('Sow in March, under glass.');

  const comments = panel(page).getByRole('region', { name: 'Comments' });
  await comments.getByLabel('New comment').fill('Which month for the north?');
  await comments.getByRole('button', { name: 'Comment', exact: true }).click();
  await expect(comments.getByRole('listitem')).toContainText('Sam');
  await expect(comments.getByRole('button', { name: 'Edit' })).toHaveCount(1);
  const address = page.url();

  await page.goto('/#/blasts');
  const team = Number(await page.evaluate(async () => (await (await fetch('/api/me')).json()).teams.find((t: { name: string }) => t.name === 'Growers').id));
  await page.goto(`/#/team`);
  await expect(page.getByRole('list', { name: 'Members' })).toContainText('sam@example.com');
  await page.getByLabel('Their email').fill('bo@example.com');
  await page.getByRole('button', { name: 'Invite', exact: true }).click();
  await page.getByRole('button', { name: 'Copy link' }).click();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  expect(team).toBeGreaterThan(0);

  const other = await (await browser.newContext()).newPage();
  await other.goto(link);
  await other.getByLabel('Your name').fill('Bo');
  await other.getByLabel('Email').fill('bo@example.com');
  await other.getByLabel('Password').fill(PASSWORD);
  await other.getByRole('button', { name: 'Sign up and join' }).click();
  await expect(menu(other)).toBeVisible();
  await other.goto(address);
  const seen = panel(other).getByRole('region', { name: 'Comments' });
  await expect(seen.getByRole('listitem')).toContainText('Which month for the north?');
  await expect(seen.getByRole('listitem')).toContainText('Sam');
  await expect(seen.getByRole('button', { name: /Edit|Delete/ })).toHaveCount(0);
  await seen.getByLabel('New comment').fill('April there.');
  await seen.getByRole('button', { name: 'Comment', exact: true }).click();
  await expect(seen.getByRole('listitem')).toHaveCount(2);
  await expect(seen.getByRole('listitem').first()).toContainText('April there.');
  await expect(seen.getByRole('button', { name: 'Edit' })).toHaveCount(1);
  await other.context().close();
});
