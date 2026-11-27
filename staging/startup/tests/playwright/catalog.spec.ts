import { test, expect } from '@playwright/test';

test('search finds products whatever the case', async ({ page }) => {
  await page.goto('/shop');
  await page.getByRole('searchbox', { name: 'Search' }).fill('HALO');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('article h3')).toHaveText(['Halo Desk Lamp']);
});

test('a search with no match says so', async ({ page }) => {
  await page.goto('/shop?q=submarine');
  await expect(page.locator('#no-results')).toHaveText('No products match "submarine"');
});

test('filtering by category shows only that category', async ({ page }) => {
  await page.goto('/shop');
  await page.getByLabel('Category').selectOption('audio');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('article h3')).toHaveText(['Studio Headphones', 'Mini Speaker', 'USB Desk Microphone']);
});

test('sorting by price puts the cheapest first', async ({ page }) => {
  await page.goto('/shop');
  await page.getByLabel('Sort by').selectOption('price_asc');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('article h3').first()).toHaveText('Cable Tidy Kit');
});

test('the catalog is split into pages of six', async ({ page }) => {
  await page.goto('/shop');
  await expect(page.locator('article')).toHaveCount(6);
  await page.getByRole('navigation', { name: 'Pages' }).getByRole('link', { name: '2' }).click();
  await expect(page.locator('article')).toHaveCount(6);
  await expect(page.locator('article h3').last()).toHaveText('Tech Pouch');
});

test('a product that does not exist shows a not found page', async ({ page }) => {
  const response = await page.goto('/shop/flying-carpet');
  expect(response?.status()).toBe(404);
  await expect(page.getByRole('heading', { name: 'Product not found' })).toBeVisible();
});
