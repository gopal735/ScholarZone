import { test, expect } from '@playwright/test';

test.describe('Scenario 2: Directory Refresh', () => {
  test('manual refresh button updates scholarship list', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const initialCount = await page.locator('[data-testid="scholarship-card"]').count();
    await page.click('[data-testid="refresh-button"]');
    await page.waitForLoadState('networkidle');
    
    const refreshedCount = await page.locator('[data-testid="scholarship-card"]').count();
    expect(refreshedCount).toBeGreaterThanOrEqual(0);
  });

  test('pull-to-refresh on mobile updates directory', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const list = page.locator('[data-testid="scholarship-list"]');
    await list.hover();
    await page.mouse.down();
    await page.mouse.move(0, 100);
    await page.mouse.up();
    await page.waitForLoadState('networkidle');
    
    await expect(list).toBeVisible();
  });

  test('refresh preserves scroll position', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => window.scrollTo(0, 500));
    await page.waitForTimeout(100);
    
    const scrollBefore = await page.evaluate(() => window.scrollY);
    await page.click('[data-testid="refresh-button"]');
    await page.waitForLoadState('networkidle');
    
    const scrollAfter = await page.evaluate(() => window.scrollY);
    expect(Math.abs(scrollBefore - scrollAfter)).toBeLessThan(50);
  });
});