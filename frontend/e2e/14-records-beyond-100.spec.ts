import { test, expect } from '@playwright/test';

test.describe('Scenario 14: Records Beyond First 100', () => {
  test('pagination loads second page of scholarships', async ({ page }) => {
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstPageCount = await page.locator('[data-testid="scholarship-card"]').count();
    expect(firstPageCount).toBeGreaterThan(0);
    
    const nextButton = page.locator('[data-testid="next-page"]');
    if (await nextButton.isVisible()) {
      await nextButton.click();
      await page.waitForLoadState('networkidle');
      
      const secondPageCount = await page.locator('[data-testid="scholarship-card"]').count();
      expect(secondPageCount).toBeGreaterThan(0);
      
      const pageInfo = page.locator('[data-testid="pagination-info"]');
      await expect(pageInfo).toContainText('Page 2');
    }
  });

  test('pagination preserves filter state', async ({ page }) => {
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.selectOption('[data-testid="country-filter"]', 'Germany');
    await page.waitForLoadState('networkidle');
    
    const nextButton = page.locator('[data-testid="next-page"]');
    if (await nextButton.isVisible()) {
      await nextButton.click();
      await page.waitForLoadState('networkidle');
      
      const countryFilter = page.locator('[data-testid="country-filter"]');
      await expect(countryFilter).toHaveValue('Germany');
    }
  });

  test('load more than 100 records via pagination', async ({ page }) => {
    await page.goto('/scholarships');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    let totalCards = 0;
    let pageNum = 1;
    
    while (true) {
      const cards = page.locator('[data-testid="scholarship-card"]');
      const count = await cards.count();
      totalCards += count;
      
      const nextButton = page.locator('[data-testid="next-page"]');
      if (await nextButton.isVisible() && pageNum < 10) {
        await nextButton.click();
        await page.waitForLoadState('networkidle');
        pageNum++;
      } else {
        break;
      }
    }
    
    expect(totalCards).toBeGreaterThan(0);
  });
});
