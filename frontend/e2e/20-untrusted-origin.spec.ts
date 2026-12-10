import { test, expect } from '@playwright/test';

test.describe('Scenario 20: Rejected Untrusted-Origin Mutation', () => {
  test('save mutation from different origin is rejected', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.route('**/api/saved**', route => {
      const headers = route.request().headers();
      const origin = headers['origin'] || headers['Origin'];
      
      if (origin && !origin.includes('localhost:5173') && !origin.includes('127.0.0.1:5173')) {
        route.fulfill({ 
          status: 403, 
          body: JSON.stringify({ error: 'Untrusted origin' }),
          headers: { 'Content-Type': 'application/json' }
        });
      } else {
        route.continue();
      }
    });
    
    await page.evaluate(() => {
      const originalFetch = window.fetch;
      window.fetch = async (url, options) => {
        return originalFetch(url, {
          ...options,
          headers: {
            ...options?.headers,
            'Origin': 'https://evil-site.com'
          }
        });
      };
    });
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-error-toast"]')).toBeVisible();
    await expect(page.locator('[data-testid="save-error-toast"]')).toContainText('Untrusted origin');
  });

  test('dashboard mutation from different origin is rejected', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForSelector('[data-testid="dashboard"]');
    
    await page.route('**/api/dashboard**', route => {
      const headers = route.request().headers();
      const origin = headers['origin'] || headers['Origin'];
      
      if (route.request().method() !== 'GET' && origin && !origin.includes('localhost:5173') && !origin.includes('127.0.0.1:5173')) {
        route.fulfill({ 
          status: 403, 
          body: JSON.stringify({ error: 'Untrusted origin' }),
          headers: { 'Content-Type': 'application/json' }
        });
      } else {
        route.continue();
      }
    });
    
    await page.evaluate(() => {
      const originalFetch = window.fetch;
      window.fetch = async (url, options) => {
        if (options?.method !== 'GET') {
          return originalFetch(url, {
            ...options,
            headers: {
              ...options?.headers,
              'Origin': 'https://evil-site.com'
            }
          });
        }
        return originalFetch(url, options);
      };
    });
    
    await page.click('[data-testid="save-scholarship-button"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="dashboard-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="dashboard-error"]')).toContainText('Untrusted origin');
  });

  test('application mutation from different origin is rejected', async ({ page }) => {
    await page.goto('/apply/test-scholarship-id');
    await page.waitForSelector('[data-testid="application-form"]');
    
    await page.route('**/api/applications**', route => {
      const headers = route.request().headers();
      const origin = headers['origin'] || headers['Origin'];
      
      if (route.request().method() !== 'GET' && origin && !origin.includes('localhost:5173') && !origin.includes('127.0.0.1:5173')) {
        route.fulfill({ 
          status: 403, 
          body: JSON.stringify({ error: 'Untrusted origin' }),
          headers: { 'Content-Type': 'application/json' }
        });
      } else {
        route.continue();
      }
    });
    
    await page.evaluate(() => {
      const originalFetch = window.fetch;
      window.fetch = async (url, options) => {
        if (options?.method !== 'GET') {
          return originalFetch(url, {
            ...options,
            headers: {
              ...options?.headers,
              'Origin': 'https://evil-site.com'
            }
          });
        }
        return originalFetch(url, options);
      };
    });
    
    await page.fill('[data-testid="full-name-input"]', 'Test User');
    await page.fill('[data-testid="email-input"]', 'test@example.com');
    await page.fill('[data-testid="statement-input"]', 'Test statement');
    await page.click('[data-testid="submit-application"]');
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="application-error"]')).toBeVisible();
    await expect(page.locator('[data-testid="application-error"]')).toContainText('Untrusted origin');
  });

  test('CSRF token validation on mutations', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    await page.route('**/api/saved**', route => {
      const headers = route.request().headers();
      const csrfToken = headers['x-csrf-token'] || headers['X-CSRF-Token'];
      
      if (!csrfToken) {
        route.fulfill({ 
          status: 403, 
          body: JSON.stringify({ error: 'Missing CSRF token' }),
          headers: { 'Content-Type': 'application/json' }
        });
      } else {
        route.continue();
      }
    });
    
    await page.evaluate(() => {
      const originalFetch = window.fetch;
      window.fetch = async (url, options) => {
        return originalFetch(url, {
          ...options,
          headers: {
            ...options?.headers,
            'X-CSRF-Token': undefined
          }
        });
      };
    });
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-error-toast"]')).toBeVisible();
    await expect(page.locator('[data-testid="save-error-toast"]')).toContainText('CSRF');
  });

  test('same-origin mutations succeed', async ({ page }) => {
    await page.goto('/');
    await page.waitForSelector('[data-testid="scholarship-list"]');
    
    const saveButton = page.locator('[data-testid="save-button"]').first();
    await saveButton.click();
    await page.waitForLoadState('networkidle');
    
    await expect(page.locator('[data-testid="save-success-toast"]')).toBeVisible();
  });
});
