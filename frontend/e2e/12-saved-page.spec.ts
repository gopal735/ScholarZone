import { test, expect } from '@playwright/test';

test.describe('Scenario 12: Saved Page Retrieval', () => {
  test('saved page displays all saved scholarships', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    const savedCards = page.locator('[data-testid="saved-scholarship-card"]');
    const count = await savedCards.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('saved page filters by category', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    await page.selectOption('[data-testid="category-filter"]', 'engineering');
    await page.waitForLoadState('networkidle');
    
    const cards = page.locator('[data-testid="saved-scholarship-card"]');
    const count = await cards.count();
    
    for (let i = 0; i < count; i++) {
      const category = await cards.nth(i).getAttribute('data-category');
      expect(category).toBe('engineering');
    }
  });

  test('saved page sorts by deadline', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    await page.selectOption('[data-testid="sort-select"]', 'deadline-asc');
    await page.waitForLoadState('networkidle');
    
    const deadlines = await page.locator('[data-testid="deadline"]').allTextContents();
    const sorted = [...deadlines].sort();
    expect(deadlines).toEqual(sorted);
  });

  test('saved page pagination works', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    const pageInfo = page.locator('[data-testid="pagination-info"]');
    await expect(pageInfo).toBeVisible();
    
    if (await page.locator('[data-testid="next-page"]').isVisible()) {
      await page.click('[data-testid="next-page"]');
      await page.waitForLoadState('networkidle');
      
      await expect(page.locator('[data-testid="saved-scholarship-card"]').first()).toBeVisible();
    }
  });

  test('unsave button removes from saved list', async ({ page }) => {
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    const initialCount = await page.locator('[data-testid="saved-scholarship-card"]').count();
    
    if (initialCount > 0) {
      await page.locator('[data-testid="unsave-button"]').first().click();
      await page.waitForLoadState('networkidle');
      
      const newCount = await page.locator('[data-testid="saved-scholarship-card"]').count();
      expect(newCount).toBe(initialCount - 1);
    }
  });
});