import { test, expect } from '@playwright/test';

test.describe('Scenario 9: Duplicate Save', () => {
  test('save same scholarship twice shows duplicate warning', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="duplicate-save-warning"]')).toBeVisible();
    await expect(page.locator('[data-testid="duplicate-save-warning"]')).toContainText('already saved');
  });

  test('duplicate save does not create duplicate entry', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const scholarshipId = await firstCard.getAttribute('data-scholarship-id');
    
    await firstCard.locator('[data-testid="save-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await firstCard.locator('[data-testid="save-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    const savedCards = page.locator(`[data-scholarship-id="${scholarshipId}"]`);
    const count = await savedCards.count();
    expect(count).toBe(1);
  });

  test('save then unsave then save again works correctly', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    await page.locator('[data-testid="unsave-button"]').first().click();
    await page.waitForLoadState('networkidle');
    
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-success-toast"]')).toBeVisible();
  });
});