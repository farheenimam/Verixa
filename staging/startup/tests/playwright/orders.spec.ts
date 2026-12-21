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

async function buy(page: Page, slug: string) {
  await page.goto(`/shop/${slug}`);
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await page.goto('/checkout');
  await page.getByLabel('Full name').fill('Order Owner');
  await page.getByLabel('Address').fill('1 Test Lane');
  await page.getByLabel('City').fill('Dubai');
  await page.getByLabel('Postal code').fill('00000');
  await page.getByRole('button', { name: 'Continue to review' }).click();
  await page.getByRole('button', { name: 'Place order' }).click();
  await expect(page.getByRole('heading', { name: /^Order FW-\d+$/ })).toBeVisible();
}

// Only this test buys the cable kit, so its stock is not moved by another test.
test('cancelling an order puts its items back in stock', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/cable-tidy-kit');
  const before = await page.locator('#stock').textContent();
  await buy(page, 'cable-tidy-kit');
  await page.getByRole('button', { name: 'Cancel order' }).click();
  await expect(page.getByRole('status')).toHaveText('This order is cancelled.');
  await expect(page.getByRole('button', { name: 'Cancel order' })).toHaveCount(0);
  await page.goto('/shop/cable-tidy-kit');
  await expect(page.locator('#stock')).toHaveText(before ?? '');
});

test('buy again puts the items of an order back in the cart', async ({ page }) => {
  await newShopper(page);
  await buy(page, 'tech-pouch');
  await expect(page.locator('#cart-count')).toHaveText('0');
  await page.getByRole('button', { name: 'Buy again' }).click();
  await expect(page.getByRole('row', { name: /Tech Pouch/ })).toBeVisible();
  await expect(page.locator('#cart-count')).toHaveText('1');
});
