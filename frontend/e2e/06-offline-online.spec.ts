import { test, expect } from '@playwright/test';

test.describe('Scenario 6: Offline/Online Recovery', () => {
  test('offline detection shows indicator', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.context().setOffline(true);
    
    await page.waitForSelector('[data-testid="offline-indicator"]', { timeout: 5000 });
    
    const offlineIndicator = page.locator('[data-testid="offline-indicator"]');
    await expect(offlineIndicator).toBeVisible();
    await expect(offlineIndicator).toContainText('offline');
  });

  test('online recovery refreshes data automatically', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.context().setOffline(true);
    await page.waitForSelector('[data-testid="offline-indicator"]');
    
    await page.context().setOffline(false);
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="offline-indicator"]')).not.toBeVisible();
    
    const refreshed = await page.evaluate(() => {
      return (window as any).__dataRefreshedAfterOnline;
    });
    expect(refreshed).toBe(true);
  });

  test('mutations queued offline sync when online', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    await page.context().setOffline(true);
    
    await page.click('[data-testid="save-scholarship-button"]');
    
    const queued = await page.evaluate(() => {
      return (window as any).__offlineQueue?.length || 0;
    });
    expect(queued).toBeGreaterThan(0);
    
    await page.context().setOffline(false);
    await page.waitForLoadState('networkidle');
    
    const synced = await page.evaluate(() => {
      return (window as any).__offlineQueueSynced;
    });
    expect(synced).toBe(true);
  });

  test('offline banner dismisses on reconnect', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.context().setOffline(true);
    await page.waitForSelector('[data-testid="offline-banner"]');
    
    await page.context().setOffline(false);
    await page.waitForTimeout(1000);
    
    await expect(page.locator('[data-testid="offline-banner"]')).not.toBeVisible();
  });
});