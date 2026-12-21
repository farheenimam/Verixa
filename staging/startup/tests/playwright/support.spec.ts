import { test, expect } from '@playwright/test';

test('a sold out product takes an email for when it is back', async ({ page }) => {
  await page.goto('/shop/clip-reading-light');
  await page.getByLabel('Email me when it is back').fill('reader@example.com');
  await page.getByRole('button', { name: 'Notify me' }).click();
  await expect(page.getByRole('status')).toHaveText('We will email you when it is back');
});

test('a help message gets a reference', async ({ page }) => {
  await page.goto('/support');
  await page.getByLabel('Email').fill('reader@example.com');
  await page.getByLabel('Topic').selectOption('product');
  await page.getByLabel('Message').fill('Which size fits a full keyboard?');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByRole('status')).toHaveText(/^Thanks, we got your message\. Your reference is HELP-\d+\.$/);
});

test('a help message that is too short is refused', async ({ page }) => {
  await page.goto('/support');
  await page.getByLabel('Email').fill('reader@example.com');
  await page.getByLabel('Message').fill('Hi');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByRole('alert')).toHaveText('Write 10 to 1000 characters');
});
