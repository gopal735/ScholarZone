import { test, expect } from '@playwright/test';

test.describe('Scenario 18: Stale Cache Invalidation', () => {
  test('focus event invalidates stale cache and refetches', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const initialCards = await page.locator('[data-testid="scholarship-card"]').all();
    const initialCount = initialCards.length;
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('blur'));
    });
    await page.waitForTimeout(1000);
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
    });
    await page.waitForLoadState('networkidle');
    
    const refreshed = await page.evaluate(() => {
      return (window as any).__cacheInvalidated;
    });
    expect(refreshed).toBe(true);
  });

  test('visibility change invalidates stale cache', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForTimeout(1000);
    
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { value: false, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForLoadState('networkidle');
    
    const cacheInvalidated = await page.evaluate(() => {
      return (window as any).__cacheInvalidated;
    });
    expect(cacheInvalidated).toBe(true);
  });

  test('cross-tab mutation invalidates cache', async ({ context }) => {
    const pageA = await context.newPage();
    const pageB = await context.newPage();
    
    await pageA.goto('/');
    await pageB.goto('/');
    await pageA.waitForSelector('[data-testid="scholarship-list"]');
    await pageB.waitForSelector('[data-testid="scholarship-list"]');
    
    await pageA.evaluate(() => {
      localStorage.setItem('scholarzone:data-refresh', Date.now().toString());
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'scholarzone:data-refresh',
        newValue: Date.now().toString(),
        storageArea: localStorage
      }));
    });
    
    await pageB.waitForTimeout(1000);
    
    const cacheInvalidated = await pageB.evaluate(() => {
      return (window as any).__cacheInvalidated;
    });
    expect(cacheInvalidated).toBe(true);
    
    await pageA.close();
    await pageB.close();
  });

  test('online event after offline invalidates cache', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.context().setOffline(true);
    await page.waitForSelector('[data-testid="offline-indicator"]');
    
    await page.context().setOffline(false);
    await page.waitForLoadState('networkidle');
    
    const cacheInvalidated = await page.evaluate(() => {
      return (window as any).__cacheInvalidated;
    });
    expect(cacheInvalidated).toBe(true);
  });

  test('dashboard mutation invalidates related caches', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.click('[data-testid="save-scholarship-button"]');
    await page.waitForLoadState('networkidle');
    
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const savedIndicator = page.locator('[data-testid="scholarship-card"]').first().locator('[data-testid="saved-indicator"]');
    await expect(savedIndicator).toBeVisible();
  });
});
