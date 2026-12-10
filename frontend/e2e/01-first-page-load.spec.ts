import { test, expect } from '@playwright/test';

test.describe('Scenario 1: First Page Load', () => {
  test('loads homepage and displays scholarship directory', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('h1')).toContainText('Scholarship');
    await expect(page.locator('[data-testid="scholarship-list"]')).toBeVisible();
    const cards = page.locator('[data-testid="scholarship-card"]');
    await expect(cards.first()).toBeVisible();
    const count = await cards.count();
    expect(count).toBeGreaterThan(0);
  });

  test('loads dashboard page for authenticated user', async ({ page }) => {
    await page.goto('/dashboard');
    await expect(page.locator('[data-testid="dashboard"]')).toBeVisible();
  });

  test('loads saved scholarships page', async ({ page }) => {
    await page.goto('/saved');
    await expect(page.locator('[data-testid="saved-scholarships"]')).toBeVisible();
  });

  test('loads compare page', async ({ page }) => {
    await page.goto('/compare');
    await expect(page.locator('[data-testid="compare-page"]')).toBeVisible();
  });
});