import { test, expect } from '@playwright/test';

test.describe('Scenario 7: Two-Tab Synchronization', () => {
  test('changes in tab A reflect in tab B', async ({ context }) => {
    const pageA = await context.newPage();
    const pageB = await context.newPage();
    
    await pageA.goto('/');
    await pageB.goto('/');
    
    await pageA.waitForSelector('[data-testid="scholarship-list"]');
    await pageB.waitForSelector('[data-testid="scholarship-list"]');
    
    await pageA.click('[data-testid="save-scholarship-button"]:first-child');
    await pageA.waitForLoadState('networkidle');
    
    await pageB.waitForTimeout(1000);
    
    const savedInB = await pageB.evaluate(() => {
      return (window as any).__savedScholarshipsCount;
    });
    expect(savedInB).toBeGreaterThan(0);
    
    await pageA.close();
    await pageB.close();
  });

  test('localStorage events sync state across tabs', async ({ context }) => {
    const pageA = await context.newPage();
    const pageB = await context.newPage();
    
    await pageA.goto('/saved');
    await pageB.goto('/saved');
    
    await pageA.waitForSelector('[data-testid="saved-scholarships"]');
    await pageB.waitForSelector('[data-testid="saved-scholarships"]');
    
    await pageA.evaluate(() => {
      localStorage.setItem('savedScholarships', JSON.stringify(['test-id-1']));
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'savedScholarships',
        newValue: JSON.stringify(['test-id-1']),
        storageArea: localStorage
      }));
    });
    
    await pageB.waitForTimeout(500);
    
    const synced = await pageB.evaluate(() => {
      return (window as any).__storageSyncReceived;
    });
    expect(synced).toBe(true);
    
    await pageA.close();
    await pageB.close();
  });

  test('broadcast channel syncs mutations', async ({ context }) => {
    const pageA = await context.newPage();
    const pageB = await context.newPage();
    
    await pageA.goto('/');
    await pageB.goto('/');
    
    await pageA.waitForSelector('[data-testid="scholarship-list"]');
    await pageB.waitForSelector('[data-testid="scholarship-list"]');
    
    await pageA.evaluate(() => {
      const channel = new BroadcastChannel('scholarship-sync');
      channel.postMessage({ type: 'SAVE', payload: { id: 'test-123' } });
    });
    
    await pageB.waitForTimeout(500);
    
    const received = await pageB.evaluate(() => {
      return (window as any).__broadcastReceived;
    });
    expect(received).toBe(true);
    
    await pageA.close();
    await pageB.close();
  });
});