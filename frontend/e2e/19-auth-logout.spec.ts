import { test, expect } from '@playwright/test';

test.describe('Scenario 19: Authentication and Logout', () => {
  test('unauthenticated user redirected to login from dashboard', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard-signed-out"]')).toBeVisible();
    await expect(page.locator('[data-testid="dashboard-signed-out"]')).toContainText('Sign in');
  });

  test('unauthenticated user redirected to login from applications', async ({ page }) => {
    await page.goto('/applications');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="applications-signed-out"]')).toBeVisible();
    await expect(page.locator('[data-testid="applications-signed-out"]')).toContainText('Sign in');
  });

  test('login flow redirects to dashboard', async ({ page }) => {
    await page.goto('/login');
    await page.waitForSelector('[data-testid="login-form"]');
    
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="password-input"]', 'password123');
    await page.click('[data-testid="login-submit"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.locator('[data-testid="dashboard"]')).toBeVisible();
  });

  test('logout clears session and redirects to home', async ({ page }) => {
    await page.goto('/login');
    await page.waitForSelector('[data-testid="login-form"]');
    
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="password-input"]', 'password123');
    await page.click('[data-testid="login-submit"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page).toHaveURL(/\/dashboard/);
    
    await page.click('[data-testid="logout-button"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page).toHaveURL('/');
    await expect(page.locator('[data-testid="scholarship-list"]')).toBeVisible();
  });

  test('logout clears saved scholarships from localStorage', async ({ page }) => {
    await page.goto('/login');
    await page.waitForSelector('[data-testid="login-form"]');
    
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="password-input"]', 'password123');
    await page.click('[data-testid="login-submit"]');
    await page.waitForLoadState('networkidle');
    
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    await page.locator('[data-testid="save-button"]').first().click();
    await page.waitForLoadState('networkidle');
    
    await page.click('[data-testid="logout-button"]');
    await page.waitForLoadState('networkidle');
    
    const savedIds = await page.evaluate(() => {
      return localStorage.getItem('savedScholarships');
    });
    expect(savedIds).toBeNull();
  });

  test('session persists across page reloads', async ({ page }) => {
    await page.goto('/login');
    await page.waitForSelector('[data-testid="login-form"]');
    
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="password-input"]', 'password123');
    await page.click('[data-testid="login-submit"]');
    await page.waitForLoadState('networkidle');
    
    await page.reload();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard"]')).toBeVisible();
  });

  test('protected API calls return 401 when unauthenticated', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    
    const response = await page.request.get('/api/dashboard');
    expect(response.status()).toBe(401);
  });
});
