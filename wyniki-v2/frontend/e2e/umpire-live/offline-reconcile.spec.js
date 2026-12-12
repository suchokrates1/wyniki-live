/**
 * Same scenario as the Android emulator test OfflineReconcileE2ETest:
 * start online, finish offline, and check the server kept the tablet's end
 * time rather than the reconnect. Not part of CI. Needs a backend with the
 * reconcile route (wyniki-live PR #157) and this PWA (PR #156).
 *
 *   UMPIRE_LIVE_BASE_URL=http://127.0.0.1:18087 E2E_ADMIN_PASSWORD=… \
 *     npx playwright test -c playwright.umpire-live.config.js e2e/umpire-live/offline-reconcile.spec.js
 */
import { expect, test } from './device.js';
import {
  authorizeCourt,
  basicPoint,
  cleanupFixture,
  createFixture,
  openUmpire,
  playGame,
  startMatch,
  waitForMatch,
} from './live.js';

const OFFLINE_BEFORE_FINISH_MS = 90_000;
const RECONNECT_AFTER_END_MS = 90_000;
const END_WINDOW_MS = 60_000;

test('a match finished offline keeps its score, winner, and the tablet end time', async ({ context }) => {
  test.setTimeout(420_000);
  const fixture = await createFixture({ label: 'PWA offline reconcile' });
  try {
    const page = await openUmpire(context);
    await authorizeCourt(page, fixture, 1);
    const [winner, loser] = fixture.players;
    await startMatch(page, { players: [winner, loser], gamesPerSet: 4, setsToWin: 1 });
    await waitForMatch(
      fixture.marker,
      (row) => row.player1_name === winner.full && row.status === 'in_progress',
      { message: 'match created while online' },
    );

    await context.setOffline(true);
    const offlineAt = Date.now();
    for (let game = 0; game < 3; game += 1) await playGame(page, true);
    for (let point = 0; point < 3; point += 1) await basicPoint(page, true);
    while (Date.now() - offlineAt < OFFLINE_BEFORE_FINISH_MS) {
      await page.waitForTimeout(250);
    }

    await basicPoint(page, true);
    await expect(page.getByRole('heading', { name: 'Match Finished!' })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId('finish-reason')).toHaveText(`Match finished. ${winner.last} wins.`);
    await expect(page.getByRole('button', { name: 'Finish Match' })).toHaveCount(0);
    const deviceEnd = await recordedEndMs(page);

    // Reconnect only after the recorded end is outside the 60s window, so a
    // server that stamps the arrival time cannot pass.
    while (Date.now() < deviceEnd + RECONNECT_AFTER_END_MS) {
      await page.waitForTimeout(250);
    }
    const reconnectedAt = Date.now();
    await context.setOffline(false);

    const { match } = await waitForMatch(
      fixture.marker,
      (row) => row.player1_name === winner.full && row.status === 'finished' && row.score?.player1_sets === 1,
      { timeoutMs: 90_000, message: 'reconciled final score' },
    );
    expect(match.score.player2_sets).toBe(0);
    expect(match.winner_name).toBe(winner.full);
    const finishedAt = Date.parse(match.finished_at);
    expect(Number.isNaN(finishedAt), `finished_at ${match.finished_at}`).toBe(false);
    expect(Math.abs(finishedAt - deviceEnd), `finished_at ${match.finished_at} vs tablet ${deviceEnd}`).toBeLessThanOrEqual(END_WINDOW_MS);
    expect(Math.abs(finishedAt - reconnectedAt), 'finished_at must not be the reconnect').toBeGreaterThan(END_WINDOW_MS);
    expect(page.__errors || []).toEqual([]);
  } finally {
    await context.setOffline(false).catch(() => {});
    await cleanupFixture(fixture);
  }
});

test('a walkover shows who won and the server stores finish_reason walkover', async ({ context }) => {
  const fixture = await createFixture({ label: 'PWA walkover' });
  try {
    const page = await openUmpire(context);
    await authorizeCourt(page, fixture, 1);
    const [winner, loser] = fixture.players;
    await startMatch(page, { players: [winner, loser], gamesPerSet: 4, setsToWin: 1 });
    await waitForMatch(
      fixture.marker,
      (row) => row.player1_name === winner.full && row.status === 'in_progress',
      { message: 'match created before the walkover' },
    );

    await page.getByRole('button', { name: 'Finish Match' }).click();
    await page.getByRole('button', { name: 'Walkover', exact: true }).click();
    const prompt = page.getByText('Who wins the walkover?');
    await expect(prompt).toBeVisible();
    await prompt.locator('xpath=..').getByRole('button', { name: winner.full }).click();

    await expect(page.getByRole('heading', { name: 'Match Finished!' })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId('finish-reason')).toHaveText(`Walkover. ${winner.full} wins.`);
    await expect(page.getByRole('button', { name: 'Finish Match' })).toHaveCount(0);

    const { match } = await waitForMatch(
      fixture.marker,
      (row) => row.player1_name === winner.full && row.status === 'finished' && row.finish_reason === 'walkover',
      { timeoutMs: 30_000, message: 'walkover stored' },
    );
    expect(match.winner_name).toBe(winner.full);
    expect(match.score.player1_sets).toBe(0);
    expect(match.score.player2_sets).toBe(0);
    expect(loser.full).not.toBe(match.winner_name);
    expect(page.__errors || []).toEqual([]);
  } finally {
    await cleanupFixture(fixture);
  }
});

/** The end the tablet stored when the umpire finished, not the time of this read. */
async function recordedEndMs(page) {
  const deadline = Date.now() + 15_000;
  while (Date.now() < deadline) {
    const end = await page.evaluate(async () => {
      try {
        const raw = localStorage.getItem('umpire.active_match');
        const fromState = raw ? JSON.parse(raw)?.state?.matchEndTime : null;
        if (fromState) return fromState;
      } catch { /* the history row is the other copy */ }
      const db = await new Promise((resolve, reject) => {
        const request = indexedDB.open('umpire-pwa');
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      try {
        const rows = await new Promise((resolve, reject) => {
          const request = db.transaction('history', 'readonly').objectStore('history').getAll();
          request.onsuccess = () => resolve(request.result || []);
          request.onerror = () => reject(request.error);
        });
        return rows.map((row) => row.endTime).find((value) => value > 0) || null;
      } finally {
        db.close();
      }
    }).catch(() => null);
    if (end > 0) return end;
    await page.waitForTimeout(200);
  }
  throw new Error('the tablet did not record when the match ended');
}
