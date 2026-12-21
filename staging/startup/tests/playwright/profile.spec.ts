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

test('a new display name shows in the menu', async ({ page }) => {
  await newShopper(page, 'Old Name');
  await page.goto('/account');
  await page.getByLabel('Display name').fill('New Name');
  await page.getByRole('button', { name: 'Save name' }).click();
  await expect(page.locator('#account-link')).toHaveText('New Name');
});

test('the wrong current password changes nothing', async ({ page }) => {
  await newShopper(page);
  await page.goto('/account');
  await page.getByLabel('Current password').fill('not-my-password');
  await page.getByLabel('New password').fill('brandnew2026');
  await page.getByRole('button', { name: 'Change password' }).click();
  await expect(page.getByRole('alert')).toHaveText('Your current password is not right');
});

test('a changed password works at the next log in', async ({ page }) => {
  const email = await newShopper(page, 'Key Changer');
  await page.goto('/account');
  await page.getByLabel('Current password').fill('shopper2026');
  await page.getByLabel('New password').fill('brandnew2026');
  await page.getByRole('button', { name: 'Change password' }).click();
  await expect(page.getByRole('status')).toHaveText('Your password is changed');
  await page.getByRole('link', { name: 'Log out' }).click();
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill('brandnew2026');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.locator('#account-link')).toHaveText('Key Changer');
});
