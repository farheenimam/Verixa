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

test('a larger desk mat costs more', async ({ page }) => {
  await newShopper(page);
  await page.goto('/shop/felt-desk-mat');
  await page.getByRole('radio', { name: 'Sand' }).check();
  await page.getByRole('radio', { name: /^Extra large/ }).check();
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await expect(page.getByRole('row', { name: /Felt Desk Mat/ })).toContainText('Sand, Extra large');
  await expect(page.locator('#subtotal')).toHaveText('$49.00');  // 29.00 + 20.00
});

test('two colours of one product are separate cart lines', async ({ page }) => {
  await newShopper(page);
  for (const colour of ['Moss', 'Rust']) {
    await page.goto('/shop/felt-desk-mat');
    await page.getByRole('radio', { name: colour }).check();
    await page.getByRole('button', { name: 'Add to cart' }).click();
  }
  await expect(page.getByRole('row', { name: /Felt Desk Mat/ })).toHaveCount(2);
  await expect(page.locator('#subtotal')).toHaveText('$58.00');
});
