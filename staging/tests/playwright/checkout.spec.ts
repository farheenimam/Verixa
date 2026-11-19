import { test, expect, type Page } from '@playwright/test';

async function logIn(page: Page, password = 'shop-demo-pass') {
  await page.goto('/login');
  await page.getByLabel('Email').fill('demo@shop.test');
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Log in' }).click();
}

test('a wrong password shows an error and stays on the login page', async ({ page }) => {
  await logIn(page, 'not-the-password');
  await expect(page.getByRole('alert')).toHaveText('Wrong email or password');
  await expect(page).toHaveURL(/\/login$/);
});

test('logging in lands on the products page', async ({ page }) => {
  await logIn(page);
  await expect(page).toHaveURL(/\/products$/);
  await expect(page.locator('#user')).toHaveText('demo@shop.test');
});

test('the cart total counts every item and its quantity', async ({ page }) => {
  await logIn(page);
  await page.getByRole('button', { name: 'Add Notebook to cart' }).click();
  await page.getByRole('link', { name: 'Products' }).click();
  await page.getByRole('button', { name: 'Add Notebook to cart' }).click();
  await page.getByRole('link', { name: 'Products' }).click();
  await page.getByRole('button', { name: 'Add Pen set to cart' }).click();
  await expect(page.locator('#total')).toHaveText('Total: $11.25');  // 2 x 4.50 + 2.25
});

test('checkout places an order and empties the cart', async ({ page }) => {
  await logIn(page);
  await page.getByRole('button', { name: 'Add Backpack to cart' }).click();
  await page.getByRole('button', { name: 'Checkout' }).click();
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible();
  await expect(page.locator('#order')).toHaveText(/^ORD-\d{4}$/);
  await page.getByRole('link', { name: 'Cart' }).click();
  await expect(page.locator('#empty')).toBeVisible();
});
