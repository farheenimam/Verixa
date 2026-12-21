import { test, expect, type Page } from '@playwright/test';

// Every test shops as a brand new account, so tests never share a cart.
async function newShopper(page: Page, name = 'Test Shopper') {
  await page.goto('/signup');
  await page.getByLabel('Full name').fill(name);
  const email = `shopper${Date.now()}${Math.floor(Math.random() * 1e6)}@example.com`;
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill('shopper2026');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.locator('#account-link')).toHaveText(name);
  return email;
}

test('an item saved for later leaves the cart and can come back', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/glow-light-strip');
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await page.getByRole('button', { name: 'Save Glow Light Strip for later' }).click();
  await expect(page.locator('#cart-count')).toHaveText('0');
  await expect(page.locator('#saved')).toContainText('Glow Light Strip');
  await page.getByRole('button', { name: 'Move Glow Light Strip to cart' }).click();
  await expect(page.locator('#cart-count')).toHaveText('1');
  await expect(page.locator('#saved')).toHaveCount(0);
});

test('a coupon can be taken off again', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/glow-light-strip');
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await page.getByLabel('Coupon code').fill('WELCOME10');
  await page.getByRole('button', { name: 'Apply' }).click();
  await page.getByRole('button', { name: 'Remove coupon' }).click();
  await expect(page.locator('#discount')).toHaveCount(0);
  await expect(page.locator('#total')).toHaveText('$24.00');
});
