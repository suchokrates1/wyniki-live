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
          courts: [], series: [{ id: 1, name: 'Takei World Tennis Tour', tier: 'CH50' }],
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
  await expect(page.getByText('Do Google zostaną wysłane tylko niejasne wiersze, bez kategorii B1–B4.')).toBeVisible();
  expect(requests.filter((row) => row.body && row.body.use_ai === true)).toEqual([]);

  await page.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Poprawiono niejasne wiersze' })).toBeVisible();
  expect(requests.find((row) => row.body && row.body.use_ai === true).body.use_ai).toBe(true);
});
