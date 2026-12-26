/**
 * Series card: download the series ZIP. Mock API, both themes, axe, a real download.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

import { openAdmin, openSection } from './helpers.js';

const NORTH = {
  id: 1, name: 'North Tour', slug: 'north-tour', country: '', website: 'https://tour.example', valid_until: '2027-10-31',
  members: [],
  tournaments: [{ id: 28, name: 'North Cup', start_date: '2026-07-17', end_date: '2026-07-19', city: 'Riga', tier: '50' }],
};

const ZIP = Buffer.from('UEsFBgAAAAAAAAAAAAAAAAAAAAAAAA==', 'base64');

async function openExport(page, theme) {
  await openAdmin(page, { series: [NORTH] });
  await page.evaluate((value) => document.documentElement.setAttribute('data-theme', value), theme);
  await page.route(/\/admin\/api\/series\/1\/export$/, (route) => route.fulfill({
    status: 200,
    headers: {
      'Content-Type': 'application/zip',
      'Content-Disposition': 'attachment; filename="north-tour-export-2026-12-24.zip"',
      'Cache-Control': 'no-store',
    },
    body: ZIP,
  }));
  await openSection(page, 'turnieje/series', 'Turnieje');
}

for (const theme of ['light', 'dark']) {
  test(`admin series download works in the ${theme} theme`, async ({ page }) => {
    await openExport(page, theme);
    const card = page.getByRole('region', { name: 'Seria North Tour' });
    const button = card.getByRole('button', { name: /Pobierz dane \(CSV i JSON\)/ });
    await expect(button).toBeVisible();
    await expect(card.getByText('Turnieje, zawodnicy, mecze i miejsca tej serii.')).toBeVisible();
    const box = await button.boundingBox();
    expect(box.height).toBeGreaterThanOrEqual(44);
    await button.evaluate((node) => node.focus({ focusVisible: true }));
    await expect(button).toBeFocused();
    const outline = await button.evaluate((node) => getComputedStyle(node).outlineStyle);
    expect(outline).not.toBe('none');
    const pending = page.waitForEvent('download');
    await button.click();
    const download = await pending;
    expect(download.suggestedFilename()).toBe('north-tour-export-2026-12-24.zip');
    await expect(page.getByRole('status').filter({ hasText: 'Pobrano plik' })).toContainText('Pobrano plik z danymi serii.');
    const results = await new AxeBuilder({ page }).include('#admin-series')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
  });
}
