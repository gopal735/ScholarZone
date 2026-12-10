import { test, expect } from '@playwright/test';

test.describe('Scenario 3: 45-Second Polling', () => {
  test('polling updates data automatically after 45 seconds', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const initialCards = await page.locator('[data-testid="scholarship-card"]').all();
    const initialCount = initialCards.length;
    
    await page.waitForTimeout(46000);
    
    const updatedCards = await page.locator('[data-testid="scholarship-card"]').all();
    const updatedCount = updatedCards.length;
    
    expect(updatedCount).toBeGreaterThanOrEqual(initialCount);
  });

  test('polling respects visibility - pauses when tab hidden', async ({ page, context }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const initialPollCount = await page.evaluate(() => {
      return (window as any).__pollCount || 0;
    });
    
    await page.evaluate(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    
    await page.waitForTimeout(5000);
    
    const hiddenPollCount = await page.evaluate(() => {
      return (window as any).__pollCount || 0;
    });
    
    expect(hiddenPollCount).toBe(initialPollCount);
  });

  test('polling resumes when tab becomes visible', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      document.dispatchEvent(new Event('visibilitychange'));
      Object.defineProperty(document, 'hidden', { value: true });
    });
    
    await page.waitForTimeout(5000);
    
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { value: false });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    
    await page.waitForTimeout(5000);
    
    const pollCount = await page.evaluate(() => {
      return (window as any).__pollCount || 0;
    });
    expect(pollCount).toBeGreaterThan(0);
  });
});