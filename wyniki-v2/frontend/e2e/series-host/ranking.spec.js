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

async function axe(page) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
}

const themeOf = (testInfo) => (testInfo.project.name.includes('dark') ? 'dark' : 'light');
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const panel = (page) => page.locator('#panel-main-ranking');

test('the ranking tab sits between Live and Tournaments and opens on the top of every category', async ({ page }, testInfo) => {
  await open(page, themeOf(testInfo));
  const tabs = page.locator('.tab-bar [role="tab"]');
  await expect(tabs).toHaveCount(4);
  await expect(tabs.nth(0)).toHaveAttribute('id', 'tab-main-live');
  await expect(tabs.nth(1)).toHaveAttribute('id', 'tab-main-ranking');
  await expect(tabs.nth(2)).toHaveAttribute('id', 'tab-main-tournaments');
  await expect(tabs.nth(3)).toHaveAttribute('id', 'tab-main-players');
  await expect(page.getByText('Dane przykładowe. To nie jest prawdziwy ranking.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ranking', exact: true })).toBeVisible();
  await expect(panel(page).locator('.rk-top')).toHaveCount(8);
  await expect(panel(page).locator('.rk-top h3').first()).toHaveText('Kobiety B1');
  await expect(panel(page).locator('.rk-top').first().locator('tbody')).toHaveCount(10);
  await expect(page.getByRole('button', { name: 'Top 10' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: /Szczegóły/ })).toHaveCount(0);

  const hidden = page.getByRole('rowheader', { name: /Pat0 North1/ });
  await expect(hidden.getByRole('link')).toHaveCount(0);
  await expect(hidden.getByRole('img', { name: 'Polska' })).toHaveCount(1);
  await expect(page.getByRole('rowheader', { name: /Pat0 North2/ }).getByRole('img')).toHaveCount(0);
  await axe(page);
});

test('a full list opens from the overview, with details, and a profile returns to the same player', async ({ page }, testInfo) => {
  await open(page, themeOf(testInfo));
  await page.getByRole('link', { name: 'Pełna lista: Kobiety B1' }).press('Enter');
  await expect(page).toHaveURL(/#ranking(%2F|\/)B1K$/);
  await expect(page.getByRole('heading', { name: 'Kobiety B1' })).toBeFocused();
  await expect(page.getByRole('button', { name: 'Kobiety B1' })).toHaveAttribute('aria-pressed', 'true');
  await expect(panel(page).locator('.rk-full tbody')).toHaveCount(26);

  const details = page.getByRole('button', { name: 'Szczegóły: Pat0 North3' });
  await expect(details).toHaveCount(1);
  await details.press('Enter');
  await expect(details).toHaveAttribute('aria-expanded', 'true');
  await expect(panel(page).locator('.rk-more-row')).toContainText('Miejsce: 4, 2 czerwca 2026, liczony');
  await expect(panel(page).getByText('brak danych').filter({ visible: true }).first()).toBeVisible();
  await axe(page);

  const player = page.getByRole('link', { name: 'Łukasz Nowak' });
  await player.press('Enter');
  await expect(page).toHaveURL(/#players\/global\//);
  await page.goBack();
  await expect(page).toHaveURL(/#ranking(%2F|\/)B1K$/);
  await expect(page.getByRole('link', { name: 'Łukasz Nowak' })).toBeFocused();

  await page.getByRole('button', { name: 'Mężczyźni B2' }).click();
  await page.locator('#tab-main-tournaments').click();
  await expect(page).toHaveURL(/#tournaments$/);
  await page.goBack();
  await expect(page.getByRole('heading', { name: 'Mężczyźni B2' })).toBeVisible();
});

test('search looks through every category and says when nobody matches', async ({ page }, testInfo) => {
  await open(page, themeOf(testInfo), 'ranking/B4M');
  const search = page.getByRole('searchbox', { name: 'Szukaj w rankingu' });
  await search.fill('lukasz');
  await expect(page.getByRole('heading', { name: '1 wynik' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Łukasz Nowak' })).toBeVisible();
  await axe(page);
  await search.fill('nobody');
  await expect(page.getByRole('heading', { name: '0 wyników' })).toBeVisible();
  await expect(panel(page).locator('table')).toBeHidden();
  await page.getByRole('button', { name: 'Mężczyźni B2' }).click();
  await expect(search).toHaveValue('');
  await expect(page).toHaveURL(/#ranking(%2F|\/)B2M$/);
});

for (const width of [760, 390, 320]) {
  test(`at ${width} px the list keeps its headers, says each change once and does not scroll sideways`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page, themeOf(testInfo), 'ranking/B1K');
    await expect(page.getByRole('columnheader', { name: 'Zawodnik' })).toBeVisible();
    const row = page.getByRole('row', { name: /Pat0 North4/ });
    await expect(row.getByText('Nowość').filter({ visible: true })).toHaveCount(1);
    const details = page.getByRole('button', { name: 'Szczegóły: Pat0 North4' });
    await expect(details).toHaveCount(1);
    await details.click();
    await expect(panel(page).locator('.rk-more-row')).toContainText('Sezon 2026: 16. Sezon 2025: 4');
    expect(await sideways(page)).toBeLessThanOrEqual(1);
    await axe(page);
    await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
    expect(await sideways(page)).toBeLessThanOrEqual(1);
  });
}
