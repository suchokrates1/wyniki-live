/** Import preview: local parse first, AI only after the office asks. */
import { expect, test } from '@playwright/test';

import { openAdmin } from './helpers.js';

const LOCAL_PREVIEW = {
  count: 2,
  needs_attention_count: 1,
  ai_available: true,
  ai_offered: true,
  ai_unclear_count: 1,
  ai_error: '',
  ai_changed_count: 0,
  skipped_lines: [3, 7],
  players: [
    { line_number: 1, raw_line: 'Nowak B1K', name: 'Nowak', first_name: '', last_name: 'Nowak', category: 'B1', gender: 'K', country: '', warnings: ['Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska'], needs_ai: true },
    { line_number: 2, raw_line: 'Piotr Lis B2M DE', name: 'Piotr Lis', first_name: 'Piotr', last_name: 'Lis', category: 'B2', gender: 'M', country: 'DE', warnings: [], needs_ai: false },
  ],
};

test('the import preview offers AI only for unclear lines and keeps a typed correction', async ({ page }) => {
  const calls = [];
  await openAdmin(page, {
    onRequest: (call) => calls.push(call),
  });
  await page.route(/\/admin\/api\/tournaments\/\d+\/players\/parse-import/, async (route) => {
    const body = route.request().postDataJSON();
    calls.push({ url: route.request().url(), method: 'POST', body });
    if (body.use_ai === true) {
      return route.fulfill({
        json: {
          ...LOCAL_PREVIEW,
          players: [
            { ...LOCAL_PREVIEW.players[0], first_name: 'Ewa', name: 'Ewa Nowak', needs_ai: false, warnings: [] },
            LOCAL_PREVIEW.players[1],
          ],
          ai_offered: false,
          ai_unclear_count: 0,
          ai_changed_count: 1,
        },
      });
    }
    return route.fulfill({ json: LOCAL_PREVIEW });
  });

  await page.locator('.adm-rail__item', { hasText: 'Zawodnicy' }).click();
  await page.getByRole('tab', { name: 'Zgłoszenia do turnieju' }).click();
  await page.locator('#adm-entries-tournament').selectOption('32');
  await page.locator('summary', { hasText: 'Import graczy z pliku tekstowego' }).click();
  await page.locator('#adm-entry-import').fill('Nowak B1K\nPiotr Lis B2M DE');
  await page.getByRole('button', { name: 'Analizuj i pokaż podsumowanie' }).click();

  const dialog = page.getByRole('dialog').filter({ hasText: 'Podsumowanie importu graczy' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Popraw z pomocą AI' })).toBeVisible();
  await expect(dialog.getByText('Pominięto wiersze: 3, 7. Sprawdź, czy nie ma tam zawodników.')).toBeVisible();
  await expect(dialog.getByRole('status')).toHaveCount(1);
  await expect(dialog.getByText('Do Google zostaną wysłane tylko niejasne wiersze, bez kategorii B1–B4.')).toBeVisible();
  expect(calls.filter((call) => call.body && call.body.use_ai === true)).toEqual([]);

  const firstName = dialog.locator('tbody tr').first().locator('input').first();
  await firstName.fill('Ewa');
  const aiButton = dialog.getByRole('button', { name: 'Popraw z pomocą AI' });
  await aiButton.click();
  await expect(aiButton).toHaveAttribute('aria-disabled', 'false');
  await expect(dialog.getByRole('status')).toContainText('Poprawiono niejasne wiersze');
  await expect(aiButton).toBeVisible();
  await expect(firstName).toHaveValue('Ewa');
  const aiCall = calls.find((call) => call.body && call.body.use_ai === true);
  expect(aiCall.body.players[0].first_name).toBe('Ewa');
});

test('an AI failure leaves the local preview and announces the problem', async ({ page }) => {
  await openAdmin(page);
  await page.route(/\/admin\/api\/tournaments\/\d+\/players\/parse-import/, async (route) => {
    const body = route.request().postDataJSON();
    if (body.use_ai === true) {
      return route.fulfill({ json: { ...LOCAL_PREVIEW, ai_error: 'Nie udało się poprawić listy z pomocą AI. Podgląd lokalny został bez zmian.' } });
    }
    return route.fulfill({ json: LOCAL_PREVIEW });
  });

  await page.locator('.adm-rail__item', { hasText: 'Zawodnicy' }).click();
  await page.getByRole('tab', { name: 'Zgłoszenia do turnieju' }).click();
  await page.locator('#adm-entries-tournament').selectOption('32');
  await page.locator('summary', { hasText: 'Import graczy z pliku tekstowego' }).click();
  await page.locator('#adm-entry-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Analizuj i pokaż podsumowanie' }).click();

  const dialog = page.getByRole('dialog').filter({ hasText: 'Podsumowanie importu graczy' });
  await dialog.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(dialog.getByRole('status')).toContainText('Podgląd lokalny został bez zmian');
  await expect(dialog.getByRole('status')).toHaveClass(/text-error/);
  await expect(dialog.locator('tbody tr').first().locator('input').nth(1)).toHaveValue('Nowak');
});

test('an unchanged AI answer asks the office to correct the rows by hand', async ({ page }) => {
  await openAdmin(page);
  await page.route(/\/admin\/api\/tournaments\/\d+\/players\/parse-import/, async (route) => {
    const body = route.request().postDataJSON();
    if (body.use_ai === true) {
      return route.fulfill({ json: { ...LOCAL_PREVIEW, ai_changed_count: 0 } });
    }
    return route.fulfill({ json: LOCAL_PREVIEW });
  });

  await page.locator('.adm-rail__item', { hasText: 'Zawodnicy' }).click();
  await page.getByRole('tab', { name: 'Zgłoszenia do turnieju' }).click();
  await page.locator('#adm-entries-tournament').selectOption('32');
  await page.locator('summary', { hasText: 'Import graczy z pliku tekstowego' }).click();
  await page.locator('#adm-entry-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Analizuj i pokaż podsumowanie' }).click();

  const dialog = page.getByRole('dialog').filter({ hasText: 'Podsumowanie importu graczy' });
  await dialog.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(dialog.getByRole('status')).toContainText('AI nie znalazło poprawek. Popraw te wiersze ręcznie.');
});

test('a cancelled preview ignores a late AI answer', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await openAdmin(page);
  await page.route(/\/admin\/api\/tournaments\/\d+\/players\/parse-import/, async (route) => {
    const body = route.request().postDataJSON();
    if (body.use_ai === true) {
      await held;
      return route.fulfill({
        json: {
          ...LOCAL_PREVIEW,
          players: [{ ...LOCAL_PREVIEW.players[0], first_name: 'Ewa', name: 'Ewa Nowak' }],
          ai_changed_count: 1,
        },
      });
    }
    return route.fulfill({ json: LOCAL_PREVIEW });
  });

  await page.locator('.adm-rail__item', { hasText: 'Zawodnicy' }).click();
  await page.getByRole('tab', { name: 'Zgłoszenia do turnieju' }).click();
  await page.locator('#adm-entries-tournament').selectOption('32');
  await page.locator('summary', { hasText: 'Import graczy z pliku tekstowego' }).click();
  await page.locator('#adm-entry-import').fill('Nowak B1K');
  await page.getByRole('button', { name: 'Analizuj i pokaż podsumowanie' }).click();

  const dialog = page.getByRole('dialog').filter({ hasText: 'Podsumowanie importu graczy' });
  await dialog.getByRole('button', { name: 'Popraw z pomocą AI' }).click();
  await expect(dialog.getByRole('button', { name: 'Popraw z pomocą AI' })).toHaveAttribute('aria-disabled', 'true');
  await dialog.getByRole('button', { name: 'Anuluj' }).click();
  await expect(dialog).toHaveJSProperty('open', false);
  release();
  await page.waitForTimeout(200);
  expect(errors).toEqual([]);
  await expect(dialog).toHaveJSProperty('open', false);
  await expect(dialog.locator('tbody tr').first().locator('input').first()).toHaveValue('');
});

test('after Escape during an AI request the button works in the next preview', async ({ page }) => {
  let aiCalls = 0;
  await openAdmin(page);
  await page.route(/\/admin\/api\/tournaments\/\d+\/players\/parse-import/, async (route) => {
    if (route.request().postDataJSON().use_ai !== true) return route.fulfill({ json: LOCAL_PREVIEW });
    aiCalls += 1;
    if (aiCalls === 1) return undefined; // the first answer never comes
    return route.fulfill({ json: { ...LOCAL_PREVIEW, ai_changed_count: 0 } });
  });
  await page.locator('.adm-rail__item', { hasText: 'Zawodnicy' }).click();
  await page.getByRole('tab', { name: 'Zgłoszenia do turnieju' }).click();
  await page.locator('#adm-entries-tournament').selectOption('32');
  await page.locator('summary', { hasText: 'Import graczy z pliku tekstowego' }).click();
  await page.locator('#adm-entry-import').fill('Nowak B1K');
  const analyse = page.getByRole('button', { name: 'Analizuj i pokaż podsumowanie' });
  const dialog = page.getByRole('dialog').filter({ hasText: 'Podsumowanie importu graczy' });
  const ask = dialog.getByRole('button', { name: 'Popraw z pomocą AI' });
  await analyse.click();
  await ask.click();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveJSProperty('open', false);
  await analyse.click();
  await ask.click();
  await expect(dialog.getByRole('status')).toContainText('AI nie znalazło poprawek');
  await expect(ask).toBeFocused();
});
