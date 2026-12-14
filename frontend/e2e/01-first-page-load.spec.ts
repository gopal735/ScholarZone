import { test, expect } from '@playwright/test';

test.describe('Scenario 1: First Page Load', () => {
  test('loads scholarships page and displays scholarship directory', async ({ page }) => {
    await page.goto('/scholarships');
    await expect(page.locator('[data-testid="scholarship-list"]')).toBeVisible({ timeout: 10000 });
    const cards = page.locator('[data-testid="scholarship-card"]');
    await expect(cards.first()).toBeVisible({ timeout: 10000 });
    const count = await cards.count();
    expect(count).toBeGreaterThan(0);
  });
});