import { test, expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';

test('Create account sends POST over HTTPS and the account can sign out and sign in', async ({ page, context }) => {
  const authRequests = [];
  page.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/auth/')) authRequests.push({ method: request.method(), url: request.url() });
  });
  await page.goto('/');
  const email = `browser-${randomUUID()}@example.test`;
  const password = 'Generated test password 123!';
  await page.getByLabel('EMAIL', { exact: true }).fill(email);
  await page.getByLabel('PASSWORD', { exact: true }).fill(password);
  const signup = page.getByRole('button', { name: 'Create account', exact: true });
  await expect(signup).toBeEnabled();
  const response = page.waitForResponse(r => new URL(r.url()).pathname === '/auth/signup' && r.request().method() === 'POST');
  await signup.click();
  expect((await response).status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'What are you getting ready for?' })).toBeVisible();
  const cookie = (await context.cookies('https://localhost:8443')).find(c => c.name === 'coach_session');
  expect(cookie?.secure).toBe(true); expect(cookie?.httpOnly).toBe(true);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.getByLabel('EMAIL', { exact: true }).fill(email);
  await page.getByLabel('PASSWORD', { exact: true }).fill(password);
  const login = page.waitForResponse(r => new URL(r.url()).pathname === '/auth/login' && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in →', exact: true }).click();
  expect((await login).status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'What are you getting ready for?' })).toBeVisible();
  const credentialRequests = authRequests.filter(r => ['/auth/signup', '/auth/login'].includes(new URL(r.url).pathname));
  expect(credentialRequests.map(r => r.method)).toEqual(['POST', 'POST']);
  for (const request of credentialRequests) { expect(new URL(request.url).protocol).toBe('https:'); expect(new URL(request.url).search).toBe(''); }
});

test('Without JavaScript, the form has POST semantics and cannot leak credentials via GET', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, ignoreHTTPSErrors: true });
  const page = await context.newPage(); await page.goto('https://localhost:3443');
  await expect(page.locator('form')).toHaveAttribute('method', 'post');
  const signup = page.getByRole('button', { name: 'Create account', exact: true });
  await expect(signup).toHaveAttribute('formmethod', 'post');
  await expect(signup).toBeDisabled();
  await context.close();
});
