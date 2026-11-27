import { test, expect } from '@playwright/test';

test('signing up creates an account and shows the new name', async ({ page }) => {
  await page.goto('/signup');
  await page.getByLabel('Full name').fill('Sana Tester');
  await page.getByLabel('Email').fill(`sana${Date.now()}@example.com`);
  await page.getByLabel('Password').fill('quality2026');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('status')).toHaveText('Welcome to Fernway');
  await expect(page.locator('#account-link')).toHaveText('Sana Tester');
});

test('a password without a number is refused at sign up', async ({ page }) => {
  await page.goto('/signup');
  await page.getByLabel('Full name').fill('Weak Password');
  await page.getByLabel('Email').fill(`weak${Date.now()}@example.com`);
  await page.getByLabel('Password').fill('onlyletters');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('alert')).toHaveText('Use at least 8 characters with a number');
});

test('a wrong password keeps you on the login page', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill('demo@fernway.test');
  await page.getByLabel('Password').fill('not-the-password');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('alert')).toHaveText('Wrong email or password');
  await expect(page).toHaveURL(/\/login$/);
});

test('logging in returns you to the page you asked for', async ({ page }) => {
  await page.goto('/account');
  await expect(page).toHaveURL(/\/login\?next=\/account$/);
  await page.getByLabel('Email').fill('demo@fernway.test');
  await page.getByLabel('Password').fill('fernway-demo-1');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('heading', { name: 'Your account' })).toBeVisible();
  await expect(page.locator('#profile-name')).toHaveText('Demo Tester');
});
