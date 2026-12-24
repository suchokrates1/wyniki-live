/** Organizer import: local recognise first, AI only on request, texts from i18n. */
import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => { try { localStorage.setItem('organizer-lang', 'pl'); } catch { /* none */ } });
});

test('the organizer preview asks before sending unclear lines to AI', async ({ page }) => {
  const requests = [];
  await page.route(/\/organizer\/api\/.*/, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/organizer/api', '');
    const method = request.method();
    let body = null;
    try { body = request.postDataJSON(); } catch { body = null; }
    requests.push({ method, path, body });
    if (path === '/me') {
      return route.fulfill({
        json: {
          account: { id: 5, email: 'organizer@example.org' },
          contact_email: 'organizers@blindtennis.app',
          series: [{
            id: 1, name: 'Takei World Tennis Tour', slug: 'twt', role: 'owner', valid_until: '2027-10-31',
            tournaments: [{ id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19', active: 0, tier: 'CH50' }],
          }],
        },
      });
    }
    if (path === '/tournaments/28' && method === 'GET') {
      return route.fulfill({
        json: {
          id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19',
          city: 'Düren', country: 'DE', active: 0, is_public: 1, court_count: 2, read_only: false,
          courts: [], overlays: [], series: [{ id: 1, name: 'Takei World Tennis Tour', tier: 'CH50' }],
        },
      });
    }
    if (path === '/tournaments/28/players' && method === 'GET') return route.fulfill({ json: [] });
    if (path === '/tournaments/28/categories') return route.fulfill({ json: { categories: [] } });
    if (path === '/tournaments/28/players/parse-import') {
      const preview = {
        count: 1,
        ai_available: true,
        ai_offered: body?.use_ai === true ? false : true,
        ai_error: '',
        ai_changed_count: body?.use_ai === true ? 1 : 0,
        skipped_lines: [3, 7],
        players: [{
          line_number: 1, name: body?.use_ai ? 'Ewa Nowak' : 'Nowak',
          first_name: body?.use_ai ? 'Ewa' : '', last_name: 'Nowak',
          category: 'B1', gender: 'K', country: '', warnings: body?.use_ai ? [] : ['Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska'],
          needs_ai: body?.use_ai !== true,
        }],
      };
      return route.fulfill({ json: preview });
    }
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => { sessionStorage.setItem('wyniki-organizer-token', 'org-token'); });
  await page.goto('/organizer#/twt/t/28/zawodnicy');

  await page.locator('#org-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Rozpoznaj' }).click();
  await expect(page.getByRole('button', { name: 'Popraw z pomocą AI' })).toBeVisible();
  await expect(page.getByText('Pominięto wiersze: 3, 7. Sprawdź, czy nie ma tam zawodników.')).toBeVisible();
  await expect(page.locator('[aria-live="polite"]')).toHaveCount(1);
  await expect(page.getByText('Do Google zostaną wysłane tylko niejasne wiersze, bez kategorii B1–B4.')).toBeVisible();
  expect(requests.filter((row) => row.body && row.body.use_ai === true)).toEqual([]);

  await page.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Poprawiono niejasne wiersze' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Popraw z pomocą AI' })).toBeVisible();
  expect(requests.find((row) => row.body && row.body.use_ai === true).body.use_ai).toBe(true);
});

test('an organizer AI failure is announced without the success colour', async ({ page }) => {
  await page.route(/\/organizer\/api\/.*/, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/organizer/api', '');
    const method = request.method();
    let body = null;
    try { body = request.postDataJSON(); } catch { body = null; }
    if (path === '/me') {
      return route.fulfill({
        json: {
          account: { id: 5, email: 'organizer@example.org' },
          contact_email: 'organizers@blindtennis.app',
          series: [{
            id: 1, name: 'Takei World Tennis Tour', slug: 'twt', role: 'owner', valid_until: '2027-10-31',
            tournaments: [{ id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19', active: 0, tier: 'CH50' }],
          }],
        },
      });
    }
    if (path === '/tournaments/28' && method === 'GET') {
      return route.fulfill({
        json: {
          id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19',
          city: 'Düren', country: 'DE', active: 0, is_public: 1, court_count: 2, read_only: false,
          courts: [], overlays: [], series: [{ id: 1, name: 'Takei World Tennis Tour', tier: 'CH50' }],
        },
      });
    }
    if (path === '/tournaments/28/players' && method === 'GET') return route.fulfill({ json: [] });
    if (path === '/tournaments/28/categories') return route.fulfill({ json: { categories: [] } });
    if (path === '/tournaments/28/players/parse-import') {
      return route.fulfill({
        json: {
          count: 1,
          ai_available: true,
          ai_offered: true,
          ai_error: body?.use_ai === true ? 'Nie udało się poprawić listy z pomocą AI. Podgląd lokalny został bez zmian.' : '',
          ai_changed_count: 0,
          players: [{
            line_number: 1, name: 'Nowak', first_name: '', last_name: 'Nowak',
            category: 'B1', gender: 'K', country: '',
            warnings: ['Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska'],
            needs_ai: true,
          }],
        },
      });
    }
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => { sessionStorage.setItem('wyniki-organizer-token', 'org-token'); });
  await page.goto('/organizer#/twt/t/28/zawodnicy');
  await page.locator('#org-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Rozpoznaj' }).click();
  await page.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  const status = page.getByRole('status').filter({ hasText: 'Podgląd lokalny został bez zmian' });
  await expect(status).toBeVisible();
  await expect(status).toHaveClass(/adm-modal__error/);
  await expect(status).not.toHaveClass(/org-note/);
});

test('cancelling the organizer preview ignores a late AI answer', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await page.route(/\/organizer\/api\/.*/, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/organizer/api', '');
    const method = request.method();
    let body = null;
    try { body = request.postDataJSON(); } catch { body = null; }
    if (path === '/me') {
      return route.fulfill({
        json: {
          account: { id: 5, email: 'organizer@example.org' },
          contact_email: 'organizers@blindtennis.app',
          series: [{
            id: 1, name: 'Takei World Tennis Tour', slug: 'twt', role: 'owner', valid_until: '2027-10-31',
            tournaments: [{ id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19', active: 0, tier: 'CH50' }],
          }],
        },
      });
    }
    if (path === '/tournaments/28' && method === 'GET') {
      return route.fulfill({
        json: {
          id: 28, name: '5th Dürener Handicup 2026', start_date: '2026-07-17', end_date: '2026-07-19',
          city: 'Düren', country: 'DE', active: 0, is_public: 1, court_count: 2, read_only: false,
          courts: [], overlays: [], series: [{ id: 1, name: 'Takei World Tennis Tour', tier: 'CH50' }],
        },
      });
    }
    if (path === '/tournaments/28/players' && method === 'GET') return route.fulfill({ json: [] });
    if (path === '/tournaments/28/categories') return route.fulfill({ json: { categories: [] } });
    if (path === '/tournaments/28/players/parse-import') {
      if (body?.use_ai === true) await held;
      return route.fulfill({
        json: {
          count: 1,
          ai_available: true,
          ai_offered: body?.use_ai !== true,
          ai_error: '',
          ai_changed_count: body?.use_ai === true ? 1 : 0,
          players: [{
            line_number: 1, name: body?.use_ai ? 'Ewa Nowak' : 'Nowak',
            first_name: body?.use_ai ? 'Ewa' : '', last_name: 'Nowak',
            category: 'B1', gender: 'K', country: '',
            warnings: body?.use_ai ? [] : ['Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska'],
            needs_ai: body?.use_ai !== true,
          }],
        },
      });
    }
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => { sessionStorage.setItem('wyniki-organizer-token', 'org-token'); });
  await page.goto('/organizer#/twt/t/28/zawodnicy');
  await page.locator('#org-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Rozpoznaj' }).click();
  await page.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(page.getByRole('button', { name: 'Popraw z pomocą AI' })).toHaveAttribute('aria-disabled', 'true');
  await page.getByRole('button', { name: 'Anuluj' }).click();
  await expect(page.getByRole('button', { name: 'Dodaj wszystkich' })).toHaveCount(0);
  release();
  await page.waitForTimeout(200);
  expect(errors).toEqual([]);
  await expect(page.getByText('Ewa Nowak')).toHaveCount(0);
});
