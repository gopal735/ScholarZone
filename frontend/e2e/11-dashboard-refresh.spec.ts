import { test, expect } from '@playwright/test';

test.describe('Scenario 11: Dashboard Refresh', () => {
  test('dashboard refresh button updates all sections', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.click('[data-testid="dashboard-refresh"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="applications-section"]')).toBeVisible();
    await expect(page.locator('[data-testid="saved-section"]')).toBeVisible();
    await expect(page.locator('[data-testid="recommendations-section"]')).toBeVisible();
  });

  test('dashboard auto-refreshes on focus', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('blur'));
    });
    
    await page.waitForTimeout(1000);
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
    });
    
    await page.waitForLoadState('networkidle');
    
    const refreshed = await page.evaluate(() => {
      return (window as any).__dashboardRefreshedOnFocus;
    });
    expect(refreshed).toBe(true);
  });

  test('dashboard shows loading skeletons during refresh', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.click('[data-testid="dashboard-refresh"]');
    
    await expect(page.locator('[data-testid="skeleton-loader"]')).toBeVisible();
    
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="skeleton-loader"]')).not.toBeVisible();
  });

  test('dashboard preserves expanded sections on refresh', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.click('[data-testid="expand-applications"]');
    await expect(page.locator('[data-testid="applications-expanded"]')).toBeVisible();
    
    await page.click('[data-testid="dashboard-refresh"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="applications-expanded"]')).toBeVisible();
  });
});