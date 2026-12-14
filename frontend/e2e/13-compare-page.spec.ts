import { test, expect } from '@playwright/test';

test.describe('Scenario 13: Compare Page Retrieval', () => {
  test('compare page displays selected scholarships side by side', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const scholarshipId = await firstCard.getAttribute('data-scholarship-id');
    
    await firstCard.locator('[data-testid="compare-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await page.goto('/compare');
    await page.waitForSelector('[data-testid="compare-page"]');
    
    const compareTable = page.locator('[data-testid="comparison-table"]');
    await expect(compareTable).toBeVisible();
  });

  test('compare page handles empty state', async ({ page }) => {
    await page.goto('/compare');
    await page.waitForSelector('[data-testid="compare-page"]');
    
    const emptyState = page.locator('[data-testid="compare-empty"]');
    await expect(emptyState).toBeVisible();
    await expect(emptyState).toContainText('Nothing selected for comparison');
  });

  test('remove from comparison updates table', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    await firstCard.locator('[data-testid="compare-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await page.goto('/compare');
    await page.waitForSelector('[data-testid="comparison-table"]');
    
    await page.locator('[data-testid="remove-compare"]').first().click();
    await page.waitForLoadState('networkidle');
    
    const emptyState = page.locator('[data-testid="compare-empty"]');
    await expect(emptyState).toBeVisible();
  });
});
