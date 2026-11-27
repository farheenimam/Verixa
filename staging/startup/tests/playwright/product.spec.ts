import { test, expect, type Page } from '@playwright/test';

// Every test shops as a brand new account, so tests never share a cart.
async function newShopper(page: Page, name = 'Test Shopper') {
  await page.goto('/signup');
  await page.getByLabel('Full name').fill(name);
  await page.getByLabel('Email').fill(`shopper${Date.now()}${Math.floor(Math.random() * 1e6)}@example.com`);
  await page.getByLabel('Password').fill('shopper2026');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.locator('#account-link')).toHaveText(name);
}

async function addToCart(page: Page, slug: string, quantity = 1) {
  await page.goto(`/shop/${slug}`);
  await page.getByLabel('Quantity').fill(String(quantity));
  await page.getByRole('button', { name: 'Add to cart' }).click();
}

test('a product page shows price, stock and related products', async ({ page }) => {
  await page.goto('/shop/halo-desk-lamp');
  await expect(page.getByRole('heading', { name: 'Halo Desk Lamp', level: 1 })).toBeVisible();
  await expect(page.locator('#price')).toHaveText('$64.00');
  await expect(page.locator('#stock')).toHaveText('8 in stock');
  await expect(page.locator('section article h3')).toHaveText(['Glow Light Strip', 'Clip Reading Light']);
});

test('a signed in shopper can post a review', async ({ page }) => {
  await newShopper(page, 'Review Writer');
  await page.goto('/shop/mini-speaker');
  const text = `Loud and clear ${Date.now()}`;
  await page.getByLabel('Rating').selectOption('4');
  await page.getByLabel('Your review').fill(text);
  await page.getByRole('button', { name: 'Post review' }).click();
  await expect(page.getByRole('status')).toHaveText('Thanks for your review');
  await expect(page.locator('.review').filter({ hasText: text })).toContainText('Review Writer');
});

test('a sold out product cannot be added to the cart', async ({ page }) => {
  await page.goto('/shop/clip-reading-light');
  await expect(page.locator('#stock')).toHaveText('Sold out');
  await expect(page.getByRole('button', { name: 'Add to cart' })).toHaveCount(0);
});

test('you cannot add more than is in stock', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'usb-desk-microphone', 5);
  await expect(page.getByRole('alert')).toHaveText('Only 3 left in stock');
  await page.goto('/cart');
  await expect(page.locator('#empty')).toBeVisible();
});
