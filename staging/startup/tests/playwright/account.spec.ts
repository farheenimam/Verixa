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

async function buyTechPouch(page: Page, name: string) {
  await page.goto('/shop/tech-pouch');
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await page.goto('/checkout');
  await page.getByLabel('Full name').fill(name);
  await page.getByLabel('Address').fill('1 Test Lane');
  await page.getByLabel('City').fill('Dubai');
  await page.getByLabel('Postal code').fill('00000');
  await page.getByRole('button', { name: 'Continue to review' }).click();
  await page.getByRole('button', { name: 'Place order' }).click();
  await expect(page.getByRole('heading', { name: /^Order FW-\d+$/ })).toBeVisible();
}

test('a placed order shows up in the account', async ({ page }) => {
  await newShopper(page);
  await page.goto('/account');
  await expect(page.locator('#no-orders')).toBeVisible();
  await buyTechPouch(page, 'Order Owner');
  await page.getByRole('link', { name: 'All orders' }).click();
  await expect(page.getByRole('table', { name: 'Orders' }).locator('tbody tr')).toHaveCount(1);
});

test('choosing the Pro plan updates the account', async ({ page }) => {
  await newShopper(page);
  await page.goto('/pricing');
  await page.getByRole('button', { name: 'Choose Pro' }).click();
  await expect(page.getByRole('status')).toHaveText('Your plan is updated');
  await expect(page.locator('#plan')).toHaveText('Pro');
});

test('another account cannot open my order', async ({ page, browser }) => {
  await newShopper(page, 'First Buyer');
  await buyTechPouch(page, 'First Buyer');
  const orderUrl = page.url();
  const context = await browser.newContext();
  const other = await context.newPage();
  await newShopper(other, 'Second Buyer');
  const response = await other.goto(orderUrl);
  expect(response?.status()).toBe(404);
  await expect(other.getByRole('heading', { name: 'Order not found' })).toBeVisible();
  await context.close();
});
