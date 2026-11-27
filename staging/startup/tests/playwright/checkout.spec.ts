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

async function fillAddress(page: Page, postal = '54000') {
  await page.getByLabel('Full name').fill('Sana Tester');
  await page.getByLabel('Address').fill('7 Garden Street');
  await page.getByLabel('City').fill('Karachi');
  await page.getByLabel('Postal code').fill(postal);
  await page.getByLabel('Country').selectOption('PK');
}

test('checkout goes through shipping, review and confirmation', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'mini-speaker');
  await page.getByRole('link', { name: 'Checkout' }).click();
  await fillAddress(page);
  await page.getByLabel(/Express/).check();
  await page.getByRole('button', { name: 'Continue to review' }).click();
  await expect(page.getByRole('heading', { name: 'Review your order' })).toBeVisible();
  await expect(page.locator('#shipping')).toHaveText('$14.99');
  await expect(page.locator('#tax')).toHaveText('$3.60');  // 8% of 45.00
  await expect(page.locator('#total')).toHaveText('$63.59');
  await page.getByRole('button', { name: 'Place order' }).click();
  await expect(page.getByRole('heading', { name: /^Order FW-\d+$/ })).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('Thank you! Your order is processing.');
});

test('a bad postal code stops checkout at the shipping step', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'mini-speaker');
  await page.goto('/checkout');
  await fillAddress(page, '!!');
  await page.getByRole('button', { name: 'Continue to review' }).click();
  await expect(page.getByRole('alert')).toHaveText('Enter a valid postal code');
  await expect(page.locator('.steps li[aria-current]')).toHaveText('1. Shipping');
});

test('standard shipping is free from $75', async ({ page }) => {
  await newShopper(page);
  await addToCart(page, 'wool-laptop-sleeve', 2);
  await page.goto('/checkout');
  await expect(page.getByText('Standard (3-5 days): $0.00')).toBeVisible();
  await expect(page.getByText('Express (1-2 days): $14.99')).toBeVisible();
});
