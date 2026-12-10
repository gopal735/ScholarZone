import { test, expect } from '@playwright/test';

test.describe('Scenario 15: Detail Page Consistency', () => {
  test('detail page matches directory card data', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const scholarshipId = await firstCard.getAttribute('data-scholarship-id');
    const cardTitle = await firstCard.locator('h3').textContent();
    const cardCountry = await firstCard.locator('[data-testid="card-country"]').textContent();
    const cardFunding = await firstCard.locator('[data-testid="card-funding"]').textContent();
    
    await firstCard.locator('[data-testid="details-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="detail-title"]')).toContainText(cardTitle || '');
    await expect(page.locator('[data-testid="detail-country"]')).toContainText(cardCountry || '');
    await expect(page.locator('[data-testid="detail-funding"]')).toContainText(cardFunding || '');
  });

  test('detail page shows expanded data not in card', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    await firstCard.locator('[data-testid="details-button"]').click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="detail-description"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-eligibility"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-requirements"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-documents"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-official-links"]')).toBeVisible();
    await expect(page.locator('[data-testid="detail-verification"]')).toBeVisible();
  });

  test('detail page verification status matches card', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const cardVerified = await firstCard.getAttribute('data-verified');
    
    await firstCard.locator('[data-testid="details-button"]').click();
    await page.waitForLoadState('networkidle');
    
    const detailVerified = await page.locator('[data-testid="detail-verification-status"]').getAttribute('data-verified');
    expect(detailVerified).toBe(cardVerified);
  });

  test('detail page deadline matches card deadline', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const firstCard = page.locator('[data-testid="scholarship-card"]').first();
    const cardDeadline = await firstCard.locator('[data-testid="card-deadline"]').textContent();
    
    await firstCard.locator('[data-testid="details-button"]').click();
    await page.waitForLoadState('networkidle');
    
    const detailDeadline = await page.locator('[data-testid="detail-deadline"]').textContent();
    expect(detailDeadline).toBe(cardDeadline);
  });
});
