/**
 * Organizer series home: download the series ZIP in both themes.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => { try { localStorage.setItem('organizer-lang', 'pl'); } catch { /* none */ } });
});

const ME = {
  account: { id: 5, email: 'organizer@example.org', name: 'Jan Testowy' },
  series: [{
    id: 1, name: 'North Tour', slug: 'north-tour', website: 'https://tour.example', valid_until: '2027-10-31', role: 'owner',
    tournaments: [
      { id: 31, name: 'North Cup', start_date: '2026-08-25', end_date: '2026-08-29', city: 'Riga', country: 'LV', tier: '50', is_public: 1, is_simulation: 0 },
    ],
  }],
};

const ZIP = Buffer.from('UEsFBgAAAAAAAAAAAAAAAAAAAAAAAA==', 'base64');

async function openPanel(page, theme) {
  await page.route(/\/organizer\/api\/me$/, (route) => (route.request().headers().authorization === 'Bearer org-token'
    ? route.fulfill({ json: ME })
    : route.fulfill({ status: 401, json: {} })));
  await page.route(/\/organizer\/api\/series\/1\/export$/, (route) => route.fulfill({
    status: 200,
    headers: {
      'Content-Type': 'application/zip',
      'Content-Disposition': 'attachment; filename="north-tour-export-2026-12-24.zip"',
      'Cache-Control': 'no-store',
    },
    body: ZIP,
  }));
  await page.addInitScript(() => { sessionStorage.setItem('wyniki-organizer-token', 'org-token'); });
  await page.goto('/organizer');
  await page.evaluate((value) => document.documentElement.setAttribute('data-theme', value), theme);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('North Tour');
}

for (const theme of ['light', 'dark']) {
  test(`organizer series download works in the ${theme} theme`, async ({ page }) => {
    await openPanel(page, theme);
    const button = page.getByRole('button', { name: 'Pobierz dane (CSV i JSON)' });
    await expect(button).toBeVisible();
    await expect(page.getByText('Turnieje, zawodnicy, mecze i miejsca tej serii.')).toBeVisible();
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
    await expect(page.getByRole('status').filter({ hasText: 'Plik z danymi serii' })).toContainText('Plik z danymi serii został pobrany.');
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
  });
}
