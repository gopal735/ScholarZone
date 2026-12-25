import { expect, test } from '@playwright/test';
import { buildScholarship, buildUser, installApiMocks } from './mockApi.js';

test.describe('saved shortlist smoke', () => {
  test('renders saved scholarships and toggles saved state through mocked API', async ({ page }) => {
    const scholarship = buildScholarship({ id: 101, title: 'Mocked Save Scholarship' });
    const mock = await installApiMocks(page, {
      authenticated: true,
      user: buildUser(),
      scholarships: [scholarship],
      savedIds: [101],
    });

    await page.goto('/saved');

    await expect(page.getByRole('heading', { name: 'Saved scholarships' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mocked Save Scholarship' })).toBeVisible();
    await expect(page.getByText('1 saved')).toBeVisible();

    const saveToggle = page.getByRole('button', { name: 'Saved' }).first();
    await expect(saveToggle).toHaveAttribute('aria-pressed', 'true');
    await saveToggle.click();

    await expect(page.getByRole('heading', { name: 'Build a shortlist you can return to.' })).toBeVisible();
    await expect(page.getByText('0 saved')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mocked Save Scholarship' })).toHaveCount(0);
    expect(mock.getSavedIds()).toEqual([]);
  });
});
