import { test, expect } from '@playwright/test';

test.describe('Scenario 8: Successful Save', () => {
  test('save button adds scholarship to saved list', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const scholarshipId = await firstCard.getAttribute('data-scholarship-id');
    
    await firstCard.locator('[data-testid="save-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-success-toast"]')).toBeVisible();
    
    await page.goto('/saved');
    await page.waitForSelector('[data-testid="saved-scholarships"]');
    
    const savedCard = page.locator(`[data-scholarship-id="${scholarshipId}"]`);
    await expect(savedCard).toBeVisible();
  });

  test('save button shows loading state during request', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    
    await expect(saveButton).toHaveAttribute('data-loading', 'true');
    
    await page.waitForLoadState('networkidle');
    
    await expect(saveButton).not.toHaveAttribute('data-loading', 'true');
  });

  test('duplicate save shows already-saved state', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="already-saved-toast"]')).toBeVisible();
  });
});