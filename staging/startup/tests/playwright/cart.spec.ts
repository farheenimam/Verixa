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

test('the cart adds up quantities and updates them', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'felt-desk-mat', 2);
  await addToCart(page, 'tech-pouch');
  await expect(page.locator('#subtotal')).toHaveText('$80.00');  // 2 x 29.00 + 22.00
  await expect(page.locator('#cart-count')).toHaveText('3');
  await page.getByLabel('Quantity of Felt Desk Mat').fill('1');
  await page.getByRole('row', { name: /Felt Desk Mat/ }).getByRole('button', { name: 'Update' }).click();
  await expect(page.locator('#subtotal')).toHaveText('$51.00');
});

test('WELCOME10 takes 10% off the subtotal', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'oak-monitor-stand');
  await page.getByLabel('Coupon code').fill('welcome10');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.locator('#coupon')).toHaveText('WELCOME10');
  await expect(page.locator('#discount')).toHaveText('-$8.90');
  await expect(page.locator('#total')).toHaveText('$80.10');
});

test('an unknown coupon is refused', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'tech-pouch');
  await page.getByLabel('Coupon code').fill('FREESTUFF');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.getByRole('alert')).toHaveText('That code is not valid');
  await expect(page.locator('#discount')).toHaveCount(0);
});

test('removing the last item empties the cart', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'cable-tidy-kit');
  await page.getByRole('button', { name: 'Remove Cable Tidy Kit' }).click();
  await expect(page.locator('#empty')).toBeVisible();
  await expect(page.locator('#cart-count')).toHaveText('0');
});
