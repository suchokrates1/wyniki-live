/**
 * Ranking tab on the series host: published data, keyboard, phone table roles, zoom.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { ANALYTICS_CONSENT_KEY } from '../../src/consent/analytics.js';
import { STORAGE_KEY as INSTALL_HINT_KEY } from '../../src/modules/iosInstallHint.js';

async function open(page, theme, hash = 'ranking') {
  await page.addInitScript(({ consentKey, hintKey }) => {
    try {
      localStorage.setItem('lang', 'pl');
      localStorage.setItem(consentKey, 'rejected');
      localStorage.setItem(hintKey, '1');
    } catch { /* private mode */ }
  }, { consentKey: ANALYTICS_CONSENT_KEY, hintKey: INSTALL_HINT_KEY });
  await page.emulateMedia({ colorScheme: theme });
  await page.goto(`/?lang=pl#${hash}`);
  await expect(page.locator('.tab-bar')).toBeVisible();
}

test('the ranking tab sits between Live and Tournaments and shows sample data', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await open(page, theme);
  const tabs = page.locator('.tab-bar [role="tab"]');
  await expect(tabs).toHaveCount(4);
  await expect(tabs.nth(0)).toHaveAttribute('id', 'tab-main-live');
  await expect(tabs.nth(1)).toHaveAttribute('id', 'tab-main-ranking');
  await expect(tabs.nth(2)).toHaveAttribute('id', 'tab-main-tournaments');
  await expect(tabs.nth(3)).toHaveAttribute('id', 'tab-main-players');
  await expect(page.getByText('Dane przykładowe. To nie jest prawdziwy ranking.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ranking', exact: true })).toBeVisible();
  await expect(page.locator('.ranking-section')).toHaveCount(8);
  const hidden = page.getByRole('rowheader', { name: /Pat0 North1/ });
  await expect(hidden.getByRole('link')).toHaveCount(0);
  await expect(hidden.getByRole('img', { name: 'Polska' })).toHaveCount(1);
  const noCountry = page.getByRole('rowheader', { name: /Pat0 North2/ });
  await expect(noCountry.getByRole('img')).toHaveCount(0);
  const missingSeason = page.getByRole('button', { name: /Szczegóły: Pat0 North3/ });
  if (!(await page.getByText('brak danych').first().isVisible().catch(() => false))) {
    await missingSeason.click();
  }
  await expect(page.getByText('brak danych').first()).toBeVisible();
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
});

test('a full list, search, details and a profile return keep the player link', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await open(page, theme, 'ranking/B1K');
  await expect(page).toHaveURL(/#ranking\/B1K/);
  const table = page.locator('#panel-main-ranking table.ranking-table').first();
  await expect(table).toBeVisible();
  await expect(table.locator('tbody tr')).not.toHaveCount(0);
  await page.getByRole('button', { name: 'Top 10' }).click();
  await page.locator('#ranking-search-input').fill('lukasz');
  await expect(page.getByRole('link', { name: /Łukasz Nowak/ })).toBeVisible();
  await page.locator('#ranking-search-input').fill('');
  await page.getByRole('button', { name: /B1 kobiety|B1 women/ }).click();
  const details = page.getByRole('button', { name: /Szczegóły: Łukasz Nowak/ });
  await details.focus();
  await page.keyboard.press('Enter');
  await expect(details).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('.ranking-details').filter({ visible: true }).getByText('liczony')).toBeVisible();
  const player = page.getByRole('link', { name: /Łukasz Nowak/ }).first();
  await player.focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#players\/global\//);
  await page.goBack();
  await expect(page).toHaveURL(/#ranking/);
  await expect(page.getByRole('link', { name: /Łukasz Nowak/ }).first()).toBeFocused();
});

test('phone width keeps table roles, and 320 px with 200 % text does not scroll sideways', async ({ page }, testInfo) => {
  const theme = testInfo.project.name.includes('dark') ? 'dark' : 'light';
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, theme, 'ranking/B1K');
  const table = page.locator('#panel-main-ranking table.ranking-table').first();
  await expect(table).toBeVisible();
  expect(await table.evaluate((el) => el.getAttribute('role') || el.tagName)).toMatch(/TABLE|table/i);
  await expect(table.locator('th[scope="col"]').first()).toBeVisible();
  await expect(table.locator('th[scope="row"]').first()).toBeVisible();

  await page.setViewportSize({ width: 320, height: 720 });
  await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
