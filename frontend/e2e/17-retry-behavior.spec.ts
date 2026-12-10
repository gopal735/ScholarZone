import { test, expect } from '@playwright/test';

test.describe('Scenario 17: Retry Behavior', () => {
  test('retry button on scholarship list refetches data', async ({ page }) => {
    await page.route('**/api/scholarships**', route => route.abort('failed'));
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await expect(page.locator('[data-testid="network-error"]')).toBeVisible();
    
    await page.unroute('**/api/scholarships**');
    await page.click('[data-testid="retry-button"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="scholarship-card"]').first()).toBeVisible();
  });

  test('retry button on detail page refetches data', async ({ page }) => {
    await page.route('**/api/scholarships/**', route => route.abort('failed'));
    await page.goto('/scholarships/1');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="detail-error"]')).toBeVisible();
    
    await page.unroute('**/api/scholarships/**');
    await page.click('[data-testid="detail-retry-button"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="detail-title"]')).toBeVisible();
  });

  test('retry button on dashboard refetches data', async ({ page }) => {
    await page.route('**/api/dashboard**', route => route.abort('failed'));
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard-error"]')).toBeVisible();
    
    await page.unroute('**/api/dashboard**');
    await page.click('[data-testid="dashboard-retry"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard"]')).toBeVisible();
  });

  test('exponential backoff on repeated failures', async ({ page }) => {
    let attempt = 0;
    await page.route('**/api/scholarships**', route => {
      attempt++;
      if (attempt < 3) {
        route.abort('failed');
      } else {
        route.continue();
      }
    });
    
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    for (let i = 0; i < 2; i++) {
      await expect(page.locator('[data-testid="network-error"]')).toBeVisible();
      await page.click('[data-testid="retry-button"]');
      await page.waitForTimeout(1000);
    }
    
    await page.click('[data-testid="retry-button"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="scholarship-card"]').first()).toBeVisible();
    expect(attempt).toBe(3);
  });

  test('save mutation retry succeeds after transient failure', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    let attempt = 0;
    await page.route('**/api/saved**', route => {
      attempt++;
      if (attempt === 1) {
        route.fulfill({ status: 500, body: 'Server error' });
      } else {
        route.fulfill({ status: 200, body: JSON.stringify({ success: true }) });
      }
    });
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-error-toast"]')).toBeVisible();
    
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-success-toast"]')).toBeVisible();
    expect(attempt).toBe(2);
  });
});
