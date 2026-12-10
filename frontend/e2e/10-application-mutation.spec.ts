import { test, expect } from '@playwright/test';

test.describe('Scenario 10: Application Mutation', () => {
  test('application form submits successfully', async ({ page }) => {
    await page.goto('/apply/test-scholarship-id');
    await page.waitForSelector('[data-testid="application-form"]');
    
    await page.fill('[data-testid="full-name-input"]', 'Test User');
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="statement-input"]', 'Test statement');
    
    await page.click('[data-testid="submit-application"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="application-success"]')).toBeVisible();
  });

  test('application mutation updates dashboard', async ({ page }) => {
    await page.goto('/apply/test-scholarship-id');
    await page.waitForSelector('[data-testid="application-form"]');
    
    await page.fill('[data-testid="full-name-input"]', 'Test User');
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="statement-input"]', 'Test statement');
    
    await page.click('[data-testid="submit-application"]');
    await page.waitForLoadState('networkidle');
    
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await expect(page.locator('[data-testid="applications-list"]')).toContainText('test-scholarship-id');
  });

  test('application validation shows errors', async ({ page }) => {
    await page.goto('/apply/test-scholarship-id');
    await page.waitForSelector('[data-testid="application-form"]');
    
    await page.click('[data-testid="submit-application"]');
    
    await expect(page.locator('[data-testid="validation-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="validation-error"]')).toContainText('required');
  });

  test('draft application saves to localStorage', async ({ page }) => {
    await page.goto('/apply/test-scholarship-id');
    await page.waitForSelector('[data-testid="application-form"]');
    
    await page.fill('[data-testid="full-name-input"]', 'Test User');
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    
    await page.click('[data-testid="save-draft"]');
    
    const draft = await page.evaluate(() => {
      return localStorage.getItem('application-draft-test-scholarship-id');
    });
    expect(draft).toBeTruthy();
    
    const parsed = JSON.parse(draft!);
    expect(parsed.fullName).toBe('Test User');
  });
});