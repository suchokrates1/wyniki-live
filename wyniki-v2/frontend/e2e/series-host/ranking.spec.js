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
  // measured from the top: a row half under the sticky header would count as a small target
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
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
  await expect(panel(page).locator('.rk-hits')).toHaveText('1 wynik');
  await expect(panel(page).locator('.rk-top h3')).toHaveText(['Kobiety B1']);
  await expect(page.getByRole('link', { name: 'Łukasz Nowak' })).toBeVisible();
  await axe(page);
  await search.fill('nobody');
  await expect(panel(page).locator('.rk-hits')).toHaveText('0 wyników');
  await expect(panel(page).locator('table')).toHaveCount(0);
  await page.getByRole('button', { name: 'Mężczyźni B2' }).click();
  await expect(search).toHaveValue('');
  await expect(page).toHaveURL(/#ranking(%2F|\/)B2M$/);
});

test('the country list narrows while typing, works from the keyboard and closes on Escape', async ({ page }, testInfo) => {
  await open(page, themeOf(testInfo));
  const button = page.locator('#ranking-country-button');
  const input = page.getByRole('combobox', { name: 'Kraj' });
  await expect(button).toHaveAccessibleName('Kraj: Wszystkie kraje');
  await button.press('Enter');
  await expect(input).toBeFocused();
  await expect(page.locator('#ranking-country-list').getByRole('option')).toHaveText(['Wszystkie kraje', 'Polska']);
  await expect(input).toHaveAttribute('aria-activedescendant', 'ranking-country-all');
  await axe(page);
  expect(await sideways(page)).toBeLessThanOrEqual(1);

  await input.fill('xyz');
  await expect(page.locator('#ranking-country-list').getByRole('option')).toHaveCount(0);
  await expect(page.locator('#ranking-country-popup p')).toHaveText('Nie ma takiego kraju');
  await input.press('Escape');
  await expect(input).toBeHidden();
  await expect(button).toBeFocused();

  await button.press('Enter');
  await input.press('ArrowDown');
  await expect(input).toHaveAttribute('aria-activedescendant', 'ranking-country-PL');
  await input.fill('POL');
  await expect(page.locator('#ranking-country-list').getByRole('option')).toHaveText(['Polska']);
  await input.press('Enter');
  await expect(button).toBeFocused();
  await expect(button).toHaveAccessibleName('Kraj: Polska');
  await expect(panel(page).locator('.rk-hits')).toHaveText(/^\d+ wynik/);
  await expect(panel(page).locator('.rk-top h3')).toHaveCount(8);
  await expect(panel(page).locator('.rk-top').first().locator('tbody')).toHaveCount(25);
  await expect(panel(page).locator('.rk-top').first().locator('.rk-place').nth(2)).toHaveText('4');
  await axe(page);

  await button.click();
  await page.locator('#ranking-country-list').getByRole('option', { name: 'Wszystkie kraje' }).click();
  await expect(panel(page).locator('.rk-top')).toHaveCount(8);
  await button.click();
  await page.getByRole('heading', { name: 'Ranking', exact: true }).click();
  await expect(input).toBeHidden();
});

test('Live without a tournament says so and offers only what has something to show', async ({ page }, testInfo) => {
  await page.route(/\/api\/(stream|events)/, (route) => route.abort());
  await page.route('**/api/snapshot*', (route) => route.fulfill({ json: { courts: {}, tournament_name: null } }));
  await open(page, themeOf(testInfo), 'live');
  const empty = page.locator('.live-no-tournament');
  await expect(empty.getByRole('heading', { name: 'Brak aktywnego turnieju' })).toBeVisible();
  await expect(empty.getByRole('heading')).toHaveCSS('text-align', 'center');
  await expect(page.locator('.live-subnav')).toBeHidden();
  await expect(empty.getByRole('link')).toHaveText(['Turnieje', 'Ranking']);
  const [box, links] = await Promise.all([empty.boundingBox(), empty.getByRole('link').evaluateAll((all) => all.map((el) => el.getBoundingClientRect()).map((r) => [r.left, r.right]))]);
  expect(Math.abs((links[0][0] + links[1][1]) / 2 - (box.x + box.width / 2)), 'the buttons are centred').toBeLessThanOrEqual(2);
  await axe(page);
  await empty.getByRole('link', { name: 'Ranking' }).click();
  await expect(page.locator('#tab-main-ranking')).toHaveAttribute('aria-selected', 'true');
});

test('on a wide screen the category buttons are in one row, with the search to their right', async ({ page }, testInfo) => {
  for (const [width, rows] of [[1920, 1], [1400, 1], [1120, 1], [1000, 3]]) {
    await page.setViewportSize({ width, height: 900 });
    await open(page, themeOf(testInfo));
    const tops = await panel(page).locator('.rk-btn').evaluateAll((all) => all.map((el) => Math.round(el.getBoundingClientRect().top)));
    expect(tops).toHaveLength(9);
    expect(new Set(tops).size, `${width} px`).toBe(rows);
    const [buttons, search] = await Promise.all(['.rk-pick', '.rk-find'].map((part) => panel(page).locator(part).boundingBox()));
    if (width >= 1400) expect(search.x, 'the search is to the right').toBeGreaterThan(buttons.x + buttons.width);
    else expect(search.y, 'the search is below').toBeGreaterThanOrEqual(buttons.y + buttons.height);
    expect(await sideways(page)).toBeLessThanOrEqual(1);
  }
});

for (const width of [760, 390, 360, 320]) {
  test(`at ${width} px the list keeps its headers, says each change once and does not scroll sideways`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page, themeOf(testInfo), 'ranking/B1K');
    await expect(page.getByRole('columnheader', { name: 'Zawodnik' })).toBeVisible();
    const row = page.getByRole('row', { name: /Pat0 North4/ });
    await expect(row.getByText('Nowość').filter({ visible: true })).toHaveCount(1);
    const details = page.getByRole('button', { name: 'Szczegóły: Pat0 North4' });
    await expect(details).toHaveCount(1);
    const box = await details.boundingBox();
    expect(Math.min(box.width, box.height), 'a real touch target').toBeGreaterThanOrEqual(44);
    if (width < 640) expect(box.width, 'only the arrow').toBeLessThanOrEqual(48);
    await details.click();
    await expect(panel(page).locator('.rk-more-row')).toContainText('Sezon 2026: 16. Sezon 2025: 4');
    expect(await sideways(page)).toBeLessThanOrEqual(1);
    await axe(page);
    await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
    expect(await sideways(page)).toBeLessThanOrEqual(1);
  });
}
