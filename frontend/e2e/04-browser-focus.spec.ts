import { test, expect } from '@playwright/test';

test.describe('Scenario 4: Browser Focus', () => {
  test('focus event triggers data freshness check', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
    });
    
    await page.waitForLoadState('networkidle');
    
    const freshnessCheck = await page.evaluate(() => {
      return (window as any).__lastFreshnessCheck;
    });
    expect(freshnessCheck).toBeTruthy();
  });

  test('blur event pauses background activity', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('blur'));
    });
    
    const backgroundPaused = await page.evaluate(() => {
      return (window as any).__backgroundPaused;
    });
    expect(backgroundPaused).toBe(true);
  });

  test('focus restores background activity', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('blur'));
    });
    
    await page.evaluate(() => {
      window.dispatchEvent(new Event('focus'));
    });
    
    const backgroundPaused = await page.evaluate(() => {
      return (window as any).__backgroundPaused;
    });
    expect(backgroundPaused).toBe(false);
  });
});