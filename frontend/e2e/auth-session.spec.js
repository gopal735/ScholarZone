import { expect, test } from '@playwright/test';
import { buildUser, installApiMocks } from './mockApi.js';

test.describe('auth/session smoke', () => {
  test('login establishes session and dashboard loads the signed-in user', async ({ page }) => {
    const user = buildUser({ email: 'smoke@example.com' });
    const mock = await installApiMocks(page, { authenticated: false, user });

    await page.goto('/login');
    await page.getByLabel('Email address').fill('smoke@example.com');
    await page.getByLabel('Password', { exact: true }).fill('Password123');
    await page.getByRole('button', { name: 'Sign in' }).click();

    await expect(page.getByRole('status')).toContainText('You are signed in.');
    await expect(page.getByRole('link', { name: 'Dashboard' })).toBeVisible();

    await page.getByRole('link', { name: 'Dashboard' }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByRole('heading', { name: 'Your scholarship command center' })).toBeVisible();
    await expect(page.getByText('Bangladesh')).toBeVisible();
    expect(mock.counters.dashboardCalls).toBeGreaterThan(0);
  });
});
