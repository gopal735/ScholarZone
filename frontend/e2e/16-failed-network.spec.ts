import { test, expect } from '@playwright/test';

test.describe('Scenario 16: Failed Network Requests', () => {
  test('scholarship list shows error state on network failure', async ({ page }) => {
    await page.route('**/api/scholarships**', route => route.abort('failed'));
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await expect(page.locator('[data-testid="network-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="network-error"]')).toContainText('unavailable');
  });

  test('detail page shows error state on network failure', async ({ page }) => {
    await page.route('**/api/scholarships/**', route => route.abort('failed'));
    await page.goto('/scholarships/1');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="detail-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-error"]')).toContainText('couldn');
  });

  test('save mutation shows error on network failure', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.route('**/api/saved**', route => route.abort('failed'));
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-error-toast"]')).toBeVisible();
  });

  test('dashboard shows error on network failure', async ({ page }) => {
    await page.route('**/api/dashboard**', route => route.abort('failed'));
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="dashboard-error"]')).toContainText('could not load');
  });

  test('compare page shows error on network failure', async ({ page }) => {
    await page.route('**/api/scholarships/**', route => route.abort('failed'));
    await page.goto('/compare');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="compare-error"]')).toBeVisible();
  });
});
