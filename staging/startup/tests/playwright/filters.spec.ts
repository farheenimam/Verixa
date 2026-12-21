import { test, expect } from '@playwright/test';

test('a price limit hides dearer products', async ({ page }) => {
  await page.goto('/shop');
  await page.getByLabel('Up to $').fill('22');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('article h3')).toHaveText(['Cable Tidy Kit', 'Clip Reading Light', 'Tech Pouch']);
});

test('in stock only hides sold out products', async ({ page }) => {
  await page.goto('/shop?category=lighting');
  await page.getByLabel('In stock only').check();
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('article h3')).toHaveText(['Halo Desk Lamp', 'Glow Light Strip']);
});

test('filters stay on when you change pages', async ({ page }) => {
  await page.goto('/shop?max_price=100');
  await expect(page.locator('#result-count')).toHaveText('10 products');
  await page.getByRole('navigation', { name: 'Pages' }).getByRole('link', { name: '2' }).click();
  await expect(page.locator('article')).toHaveCount(4);
  await expect(page.getByLabel('Up to $')).toHaveValue('100');
});
