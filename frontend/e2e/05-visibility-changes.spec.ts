import { test, expect } from '@playwright/test';

test.describe('Scenario 5: Visibility Changes', () => {
  test('document.hidden = true pauses polling', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    
    await page.waitForTimeout(2000);
    
    const isPaused = await page.evaluate(() => {
      return (window as any).__pollingPaused;
    });
    expect(isPaused).toBe(true);
  });

  test('document.hidden = false resumes polling', async ({ page }) => {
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
    
    await page.waitForTimeout(2000);
    
    const isPaused = await page.evaluate(() => {
      return (window as any).__pollingPaused;
    });
    expect(isPaused).toBe(false);
  });

  test('pagehide event saves state', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }));
    });
    
    const stateSaved = await page.evaluate(() => {
      return (window as any).__stateSaved;
    });
    expect(stateSaved).toBe(true);
  });

  test('pageshow event restores state', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.evaluate(() => {
      window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true }));
    });
    
    await page.evaluate(() => {
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }));
    });
    
    const stateRestored = await page.evaluate(() => {
      return (window as any).__stateRestored;
    });
    expect(stateRestored).toBe(true);
  });
});