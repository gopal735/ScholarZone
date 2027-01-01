import { expect, test } from '@playwright/test';
import { buildScholarship, buildUser, installApiMocks } from './mockApi.js';

test.describe('freshness smoke', () => {
  test('dashboard refetches on focus/visibility and applications refetches on focus', async ({ page }) => {
    const scholarship = buildScholarship({ id: 202, title: 'Freshness Scholarship' });
    const mock = await installApiMocks(page, {
      authenticated: true,
      user: buildUser(),
      scholarships: [scholarship],
      savedIds: [202],
    });

    await page.goto('/dashboard');
    await expect(page.getByRole('heading', { name: 'Your scholarship command center' })).toBeVisible();
    await expect.poll(() => mock.counters.dashboardCalls).toBeGreaterThan(0);
    const afterLoad = mock.counters.dashboardCalls;

    // Background refresh is throttled (5s window) to avoid noisy refetches.
    await page.waitForTimeout(5100);
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect.poll(() => mock.counters.dashboardCalls).toBeGreaterThan(afterLoad);

    await page.goto('/applications');
    await expect(page.getByRole('heading', { name: 'Your applications' })).toBeVisible();
    await expect.poll(() => mock.counters.applicationsCalls).toBeGreaterThan(0);
    const appsAfterLoad = mock.counters.applicationsCalls;

    await page.waitForTimeout(5100);
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect.poll(() => mock.counters.applicationsCalls).toBeGreaterThan(appsAfterLoad);
  });

  test('scholarship detail refetches on focus/visibility', async ({ page }) => {
    const scholarship = buildScholarship({ id: 303, title: 'Detail Freshness Scholarship' });
    const mock = await installApiMocks(page, {
      authenticated: true,
      user: buildUser(),
      scholarships: [scholarship],
      savedIds: [303],
    });

    await page.goto('/scholarships/303');
    await expect(page.getByRole('heading', { name: 'Detail Freshness Scholarship' })).toBeVisible();
    await expect.poll(() => mock.counters.scholarshipDetailCalls).toBeGreaterThan(0);
    const afterLoad = mock.counters.scholarshipDetailCalls;

    await page.waitForTimeout(5100);
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect.poll(() => mock.counters.scholarshipDetailCalls).toBeGreaterThan(afterLoad);
  });
});
