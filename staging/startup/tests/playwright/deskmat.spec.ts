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

test('the headline price follows the chosen size', async ({ page }) => {
  await page.goto('/shop/felt-desk-mat');
  const shown = page.locator('#price span:visible');
  await expect(shown).toHaveText('$29.00');
  await page.getByRole('radio', { name: /^Large/ }).check();
  await expect(shown).toHaveText('$39.00');
});

test('the desk set adds three products and reaches free shipping', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/felt-desk-mat');
  await page.getByRole('button', { name: 'Add all 3 to cart' }).click();
  await expect(page.locator('#cart-count')).toHaveText('3');
  await expect(page.locator('#subtotal')).toHaveText('$132.50');  // 29.00 + 89.00 + 14.50
  await expect(page.locator('#free-shipping')).toHaveText('You have free standard shipping');
});

test('the cart says how much is missing for free shipping', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/tech-pouch');
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await expect(page.locator('#free-shipping')).toHaveText('$53.00 away from free standard shipping');
});

test('the lowest rated review can be read first', async ({ page }) => {
  await page.goto('/shop/studio-headphones');
  await page.getByRole('link', { name: 'Lowest rated' }).click();
  await expect(page.locator('.review').first()).toContainText('Lina');
});

test('a shopper can ask about a product', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/felt-desk-mat');
  const text = `Is it washable ${Date.now()}?`;
  await page.getByLabel('Your question').fill(text);
  await page.getByRole('button', { name: 'Ask' }).click();
  await expect(page.getByRole('status')).toHaveText('Your question is posted');
  await expect(page.locator('.qa div').filter({ hasText: text })).toContainText('Not answered yet');
});
