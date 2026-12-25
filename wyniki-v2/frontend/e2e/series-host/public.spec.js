/**
 * The public page on a series host wears that series' brand, and axe finds no
 * WCAG A/AA violations on desktop and phone, light and dark.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { ANALYTICS_CONSENT_KEY } from '../../src/consent/analytics.js';
import { STORAGE_KEY as INSTALL_HINT_KEY } from '../../src/modules/iosInstallHint.js';

async function open(page, theme) {
  await page.addInitScript(({ consentKey, hintKey }) => {
    try {
      localStorage.setItem('lang', 'pl');
      localStorage.setItem(consentKey, 'rejected');
      localStorage.setItem(hintKey, '1');
    } catch { /* private mode */ }
  }, { consentKey: ANALYTICS_CONSENT_KEY, hintKey: INSTALL_HINT_KEY });
  await page.emulateMedia({ colorScheme: theme });
  await page.goto('/?lang=pl');
  await expect(page.locator('.tab-bar')).toBeVisible();
}

async function accent(page) {
  return page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim());
}

test('the series host shows North Tour, not the main-site brand', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await open(page, theme);
  await expect(page).toHaveTitle(/North Tour/);
  await expect(page.locator('h1.header-title img.header-logo')).toHaveAttribute('alt', 'North Tour');
  await expect(page.locator('h1.header-title')).toHaveCount(1);
  await expect(page.getByRole('link', { name: 'Dla organizatorów' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Polityka prywatności' })).toBeVisible();
  await expect(page.locator('.vm-footer__powered')).toContainText('Technologia');
  await expect(page.getByRole('link', { name: /Vest Media/ })).toBeVisible();
  const manifest = await page.evaluate(async () => (await fetch('/site.webmanifest')).json());
  expect(manifest).toMatchObject({ name: 'North Tour', short_name: 'North' });
});

test('switching to dark keeps the dark accent, not the light one', async ({ page }) => {
  await open(page, 'light');
  await expect.poll(() => accent(page)).toBe('#0a5fd0');
  await page.locator('button.dark-mode-toggle').last().click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect.poll(() => accent(page)).toBe('#9ad1ff');
});

test('the series-host public page passes axe', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await open(page, theme);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
});

async function openNotificationsPanel(page) {
  // The suite serves plain HTTP on tour.example, which is not a secure context,
  // so the bell never appears on its own. Open the same panel Alpine would show.
  await page.waitForFunction(() => window.Alpine && document.querySelector('.push-wrap'));
  await page.evaluate(() => {
    const data = window.Alpine.$data(document.querySelector('.push-wrap'));
    data.denied = false;
    data.needsHomeScreen = false;
    data.available = true;
    data.open = true;
  });
  await expect(page.locator('.push-panel')).toBeVisible();
  await expect(page.locator('.push-panel__save')).toBeVisible();
}

test('the notifications panel save button passes axe', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await open(page, theme);
  await openNotificationsPanel(page);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
});

test('the header colour reaches both window edges without sideways scrolling', async ({ page }, testInfo) => {
  if (!testInfo.project.name.includes('phone')) await page.setViewportSize({ width: 1600, height: 900 });
  await open(page, testInfo.project.name.includes('dark') ? 'dark' : 'light');
  const { width, height } = await page.locator('.header').evaluate((el) => ({
    width: document.documentElement.clientWidth, height: Math.round(el.getBoundingClientRect().height),
  }));
  const patch = (x, y) => page.screenshot({ clip: { x, y, width: 3, height: 3 } });
  const inside = await patch(Math.round(width / 2), 2);
  expect((await patch(0, 2)).equals(inside), 'left edge').toBe(true);
  expect((await patch(width - 3, 2)).equals(inside), 'right edge').toBe(true);
  expect((await patch(0, height + 10)).equals(inside), 'below the header is the page').toBe(false);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
});
