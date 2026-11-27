import { test, expect } from '@playwright/test';

test('the landing page shows the hero, categories and featured products', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Gear for a calmer, sharper workday' })).toBeVisible();
  await expect(page.locator('#feat ~ .grid article')).toHaveCount(4);
  await page.getByRole('link', { name: 'Shop the collection' }).click();
  await expect(page).toHaveURL(/\/shop$/);
  await expect(page.locator('#result-count')).toHaveText('12 products');
});

test('the main menu reaches shop, pricing and the cart', async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Main' });
  await nav.getByRole('link', { name: 'Pricing' }).click();
  await expect(page.getByRole('heading', { name: 'Pricing' })).toBeVisible();
  await nav.getByRole('link', { name: 'Shop' }).click();
  await expect(page.getByRole('heading', { name: 'Shop' })).toBeVisible();
  await nav.getByRole('link', { name: /Cart/ }).click();
  await expect(page).toHaveURL(/\/login\?next=\/cart$/);
});

test('joining the newsletter confirms the email', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email').fill(`news${Date.now()}@example.com`);
  await page.getByRole('button', { name: 'Join the newsletter' }).click();
  await expect(page.getByRole('status')).toHaveText("You're on the list. Watch your inbox.");
});

test('a newsletter email without a domain ending is refused', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email').fill('someone@localhost');
  await page.getByRole('button', { name: 'Join the newsletter' }).click();
  await expect(page.getByRole('alert')).toHaveText('Enter a valid email address');
});

test('the FAQ answers how fast shipping is', async ({ page }) => {
  await page.goto('/');
  await page.getByText('How fast is shipping?').click();
  await expect(page.getByText('free from $75')).toBeVisible();
});
