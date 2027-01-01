/** Turnieje → Ranking: rules, tiers, a preview, publishing and withdrawing, on a mock API. */
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

import { openAdmin, openSection } from './helpers.js';

const NORTH = { id: 1, name: 'North Tour', slug: 'north-tour', members: [], tournaments: [] };
const RULES = {
  format_version: 1, window: { type: 'rolling', weeks: 52 },
  tiers: {
    1000: { label: 'Big events', points: { round: { W: 90, F: 70 }, place: [90, 70, 40] }, best: 2 },
    SMALL: { label: 'Small events', points: { round: { W: 40, F: 20 } }, best: null },
  },
  sources: ['place', 'round', 'group_place'], group_places: { 3: 12 }, best_total: null, require_confirmed_class: true,
  outside_class: 'none', unscored_finishers: 'keep_places', class_change: 'separate', tie_break: ['best_result'],
};
const TOURNAMENTS = [
  { id: 28, name: 'North Cup', start_date: '2026-07-17', end_date: '2026-07-19', city: 'Riga', tier: '1000', counts_for_ranking: 1, is_simulation: 0 },
  { id: 29, name: 'Hill Open', start_date: '2026-05-01', end_date: '2026-05-02', city: 'Oslo', tier: 'HUGE', counts_for_ranking: 0, is_simulation: 0 },
];
const row = (id, name, place, points, previous) => ({ global_player_id: id, name, place, points, previous_place: previous });
const PREVIEW = {
  as_of: '2026-12-01', is_sample: false, fingerprint: 'abc', result_count: 3,
  categories: [
    { code: 'B1K', rows: [row(1, 'Ada North', 1, 90, 2), row(2, 'Beatrice Longsurname-Featherstonehaugh', 2, 70.5, null)] },
    { code: 'B1M', rows: [] },
    { code: 'B2M', rows: [row(3, 'Carl North', 1, 40, 1)] },
  ],
  problems: [{ code: 'unknown_tier', player: '', tournament: 'Hill Open', draw: '', value: 'HUGE' }],
};
const PUBLISHED = { id: 5, as_of: '2026-12-01', published_at: '2026-12-02T10:00:00+00:00', is_sample: false };

async function openRanking(page, { rules = RULES, publications = [], answer = {} } = {}) {
  const sent = [];
  const state = { rules, publications };
  await openAdmin(page, { series: [NORTH] });
  await page.route(/\/admin\/api\/series\/1\/(ranking|tournaments)/, (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/admin/api/series/1', '');
    if (request.method() !== 'GET') sent.push({ path, method: request.method(), body: request.postDataJSON() });
    if (answer[path]) return route.fulfill(answer[path]);
    if (path === '/ranking/rules') { state.rules = request.postDataJSON().rules; return route.fulfill({ json: { rules: state.rules, rules_saved_at: '2026-12-03T08:00:00+00:00' } }); }
    if (path === '/ranking/preview') return route.fulfill({ json: { ...PREVIEW, ...request.postDataJSON() } });
    if (path === '/ranking/publish') { state.publications = [PUBLISHED]; return route.fulfill({ status: 201, json: { publications: state.publications } }); }
    if (request.method() === 'DELETE') { state.publications = []; return route.fulfill({ json: { publications: [] } }); }
    if (path.startsWith('/tournaments/')) return route.fulfill({ json: {} });
    return route.fulfill({ json: { rules: state.rules, rules_saved_at: state.rules ? '2026-12-01T08:00:00+00:00' : null, tournaments: TOURNAMENTS, publications: state.publications } });
  });
  await openSection(page, 'turnieje/ranking', 'Turnieje');
  await expect(page.getByRole('heading', { name: 'Zasady', exact: true })).toBeVisible();
  return sent;
}

async function check(page) {
  const { violations } = await new AxeBuilder({ page }).include('#admin-ranking')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

test('a ranking is worked out, read, published and withdrawn', async ({ page }) => {
  const sent = await openRanking(page);
  await page.getByLabel('Ranking na dzień').fill('2026-12-01');
  await page.getByRole('button', { name: 'Przelicz', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ranking na 01.12.2026' })).toBeFocused();
  await expect(page.locator('#admin-ranking').getByRole('status')).toHaveText('Przeliczone, jeszcze nieopublikowane. Do sprawdzenia: 1.');
  await expect(page.getByText('Hill Open: ranga „HUGE” nie istnieje w zasadach.')).toBeVisible();
  const table = page.getByRole('table', { name: 'Ranking: Kobiety B1' });
  await expect(table.getByRole('row').nth(1)).toHaveText(/1Ada Northw górę o 190/);
  await expect(table.getByRole('row').nth(2)).toContainText('70,5');
  await expect(page.locator('summary').filter({ hasText: 'Mężczyźni B1' })).toHaveCount(0);
  await check(page);
  page.on('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Opublikuj ten ranking' }).click();
  await expect(page.getByText('na stronie serii', { exact: true })).toBeVisible();
  expect(sent.at(-1)).toEqual({ path: '/ranking/publish', method: 'POST', body: { as_of: '2026-12-01', is_sample: false, fingerprint: 'abc' } });
  await page.getByRole('button', { name: 'Usuń ranking na dzień 01.12.2026' }).click();
  await expect(page.getByText('Jeszcze nic.')).toBeVisible();
});

test('changing the day drops the preview, so an old one cannot be published', async ({ page }) => {
  await openRanking(page);
  await page.getByRole('button', { name: 'Przelicz', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Opublikuj ten ranking' })).toBeVisible();
  await page.getByLabel('Przykładowy, do pokazania wyglądu').check();
  await expect(page.getByRole('button', { name: 'Opublikuj ten ranking' })).toHaveCount(0);
});

test('rules are edited and saved whole; unsaved ones are not used', async ({ page }) => {
  const sent = await openRanking(page);
  await page.locator('summary').filter({ hasText: 'Big events' }).click();
  const box = page.locator('details').filter({ hasText: 'Big events' });
  await box.getByLabel('Zwycięzca').fill('95');
  await expect(page.getByText('niezapisane zmiany', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Przelicz', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'niezapisane zmiany' })).toBeVisible();
  await check(page);
  await page.getByRole('button', { name: 'Zapisz zasady' }).click();
  await expect(page.getByText('zapisane 03.12.2026')).toBeVisible();
  const wanted = structuredClone(RULES);
  wanted.tiers[1000].points.round.W = 95;
  expect(sent.at(-1).body.rules).toEqual(wanted);
});

test('limits of a tier and points without a win are set, explained and saved; empty ones stay out', async ({ page }) => {
  const sent = await openRanking(page);
  await page.locator('summary').filter({ hasText: 'Big events' }).click();
  const box = page.locator('details').filter({ hasText: 'Big events' });
  const home = box.getByRole('textbox', { name: 'Ile wyników na rok we własnym kraju' });
  await expect(home).toHaveAccessibleDescription('Turnieje za granicą nie wchodzą do tego limitu.');
  await home.fill('1');
  await box.getByRole('textbox', { name: 'Ile turniejów jednego kraju na rok' }).fill('3');
  await box.getByRole('textbox', { name: 'Ile osób w kategorii co najmniej' }).fill('5');
  const beyond = box.getByLabel('Liczy się dodatkowo, ponad limit najlepszych wyników łącznie');
  await expect(beyond).toBeHidden();
  await page.getByLabel('Ile najlepszych wyników łącznie').fill('6');
  await beyond.check();
  const none = box.getByRole('group', { name: 'Kto nie wygrał żadnego meczu' });
  await none.getByLabel('Grał i przegrał').fill('1,5');
  await none.getByLabel('Nie rozegrał żadnego meczu').fill('0');
  await none.getByLabel('Wygrana walkowerem to też wygrana').uncheck();
  await check(page);
  await page.getByRole('button', { name: 'Zapisz zasady' }).click();
  await expect(page.getByText('zapisane 03.12.2026')).toBeVisible();
  const wanted = structuredClone(RULES);
  Object.assign(wanted.tiers[1000], { home_best_per_year: 1, events_per_country_year: 3, min_entries: 5, beyond_total: true, no_win: { points: 1.5, without_play: 0, walkover_wins: false } });
  wanted.best_total = 6;
  expect(sent.at(-1).body.rules).toEqual(wanted);
});

test('a refused rule leads to its field', async ({ page }) => {
  await openRanking(page, { answer: { '/ranking/rules': { status: 400, json: { error: 'Invalid rules', problems: [{ path: 'tiers.SMALL.points.round.F', message: 'must not rise above tiers.SMALL.points.round.W' }] } } } });
  await page.getByRole('button', { name: 'Zapisz zasady' }).click();
  await expect(page.getByRole('group', { name: 'Zasady nie są zapisane. Popraw:' })).toBeFocused();
  await page.getByRole('button', { name: 'Ranga Small events, Finał: gorszy wynik nie może dać więcej punktów niż lepszy' }).click();
  await expect(page.locator('details').filter({ hasText: 'Small events' }).getByLabel('Finał', { exact: true })).toBeFocused();
});

test('a series without rules starts from a file', async ({ page }) => {
  const sent = await openRanking(page, { rules: null });
  await expect(page.getByText('jeszcze nie zapisane')).toBeVisible();
  const file = page.getByLabel('Wczytaj z pliku');
  await file.setInputFiles({ name: 'rules.json', mimeType: 'application/json', buffer: Buffer.from('{"bonus": 1}') });
  await expect(page.getByRole('button', { name: /^Plik: to nie jest plik zasad/ })).toBeVisible();
  await file.setInputFiles({ name: 'rules.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(RULES)) });
  await expect(page.locator('summary').filter({ hasText: 'Big events' })).toBeVisible();
  await page.getByRole('button', { name: 'Zapisz zasady' }).click();
  await expect.poll(() => sent.at(-1)?.body?.rules).toEqual(RULES);
});

test('a tournament gets a tier from the rules, and a lost tier is shown as lost', async ({ page }) => {
  const sent = await openRanking(page);
  const lost = page.getByLabel('Ranga: Hill Open');
  await expect(lost.locator('option:checked')).toHaveText('HUGE (nie ma w zasadach)');
  await lost.selectOption({ label: 'Small events' });
  await expect.poll(() => sent.at(-1)).toEqual({ path: '/tournaments/29', method: 'PUT', body: { tier: 'SMALL' } });
  await page.getByLabel('Liczy się do rankingu: Hill Open').check();
  await expect.poll(() => sent.at(-1)?.body).toEqual({ counts_for_ranking: true });
});
