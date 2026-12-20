import assert from 'node:assert/strict';
import test from 'node:test';
import { FinishMatchRequest, MatchFinishReason } from '../match-engine/models.js';
import { MatchFinishOutcomeApplier } from '../match-engine/matchFinishOutcomeApplier.js';
import { matchState } from '../match-engine/testSupport.js';
import { isoOffset } from '../match/matchPayload.js';
import { createHistory, historyEntryFromState, HistorySyncState } from './history.js';
import { createMemoryTable } from './memoryTable.js';
import {
  createMatchReconciler,
  RECONCILE_BATCH_SIZE,
  syncStateForReconcileStatus,
  toReconcileItem,
} from './reconcile.js';

const NOW = 1_700_000_000_000;

function entry(id, overrides = {}) {
  return {
    clientMatchUuid: `uuid-${id}`,
    syncState: HistorySyncState.PENDING,
    endTime: NOW - id,
    startTime: NOW - id - 60_000,
    duration: 60_000,
    finishReason: MatchFinishReason.NORMAL,
    courtId: 't33-4',
    courtCode: 't33-4',
    scheduleId: 1377,
    player1Name: 'Kowalski',
    player2Name: 'Nowak',
    player1FullName: 'Jan Kowalski',
    player2FullName: 'Adam Nowak',
    player1Sets: 2,
    player2Sets: 0,
    setsHistory: [{ setNumber: 1, player1Games: 4, player2Games: 1, tiebreakLoserPoints: null, isSuperTiebreak: false }],
    apiWinnerName: 'Jan Kowalski',
    statistics: { player1_name: 'Jan Kowalski', player2_name: 'Adam Nowak', winner: 'Jan Kowalski' },
    ...overrides,
  };
}

async function seed(count, extras = []) {
  const history = createHistory({ table: createMemoryTable() });
  for (let id = 1; id <= count; id += 1) await history.save(entry(id));
  for (const row of extras) await history.save(row);
  return history;
}

test('reconcile status mapping keeps conflict and rejected, and confirms the three success states', () => {
  assert.equal(syncStateForReconcileStatus('confirmed'), HistorySyncState.CONFIRMED);
  assert.equal(syncStateForReconcileStatus('applied'), HistorySyncState.CONFIRMED);
  assert.equal(syncStateForReconcileStatus('created'), HistorySyncState.CONFIRMED);
  assert.equal(syncStateForReconcileStatus('conflict'), HistorySyncState.CONFLICT);
  assert.equal(syncStateForReconcileStatus('rejected'), HistorySyncState.REJECTED);
  assert.equal(syncStateForReconcileStatus('nope'), null);
});

test('a walkover before play does not send an epoch start', () => {
  const state = matchState({ clientMatchUuid: 'uuid-wo-early' });
  assert.equal(state.matchStartTime, 0);
  const end = Date.UTC(2026, 11, 11, 18, 0, 0);
  MatchFinishOutcomeApplier.apply(state, new FinishMatchRequest({
    finishReason: MatchFinishReason.WALKOVER,
    winnerName: state.getTeam1FullName(),
  }), end);
  const item = toReconcileItem(historyEntryFromState(state, end));
  assert.equal('started_at' in item, false);
  assert.equal(JSON.stringify(item).includes('1970'), false);
  assert.equal(item.finish_reason, 'walkover');
  assert.equal(item.ended_at, isoOffset(end));

  state.matchStartTime = end - 60_000;
  const played = toReconcileItem(historyEntryFromState(state, end));
  assert.equal(played.started_at, isoOffset(state.matchStartTime));
  assert.notEqual(played.started_at, played.ended_at);
});

test('reconcile item uses the contract field names', () => {
  const item = toReconcileItem(entry(7));
  assert.equal(item.client_match_uuid, 'uuid-7');
  assert.equal(item.court_id, 't33-4');
  assert.equal(item.schedule_id, 1377);
  assert.equal(item.player1_name, 'Jan Kowalski');
  assert.equal(item.player1_full_name, 'Jan Kowalski');
  assert.equal(item.finish_reason, 'normal');
  assert.equal(item.winner_name, 'Jan Kowalski');
  assert.equal(item.duration_seconds, 60);
  assert.equal(item.score.player1_sets, 2);
  assert.equal(item.score.sets_history[0].set_number, 1);
  assert.equal(item.score.sets_history[0].player1_games, 4);
  assert.equal(item.score.sets_history[0].tiebreak_loser_points, null);
  assert.equal('match_id' in item.statistics, false);
  assert.match(item.ended_at, /T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$/);
});

test('reconciler sends batches of 50, stores status and match id, and does not send the same row again', async () => {
  const history = await seed(51);
  const batches = [];
  const api = {
    async reconcileMatches(body) {
      batches.push(body.matches.length);
      return {
        ok: true,
        status: 200,
        data: {
          results: body.matches.map((item, index) => ({
            client_match_uuid: item.client_match_uuid,
            status: index === 0 ? 'created' : 'confirmed',
            match_id: 900 + index,
          })),
        },
      };
    },
  };
  const reconciler = createMatchReconciler({ history, api, now: () => NOW, online: () => true });
  const first = await reconciler.reconcilePending();
  assert.deepEqual(batches, [RECONCILE_BATCH_SIZE, 1]);
  assert.equal(first.sent, 51);
  assert.equal(first.updated, 51);
  assert.equal((await history.get('uuid-1')).syncState, HistorySyncState.CONFIRMED);
  assert.equal((await history.get('uuid-1')).serverMatchId, 900);
  batches.length = 0;
  const second = await reconciler.reconcilePending();
  assert.deepEqual(batches, []);
  assert.equal(second.sent, 0);
});

test('a failed reconcile leaves PENDING, including 404, 401 and a thrown network error', async () => {
  for (const failure of [
    { ok: false, status: 500, data: null },
    { ok: false, status: 404, data: null },
    { ok: false, status: 401, data: null },
    { ok: false, status: 0, data: null },
  ]) {
    const history = await seed(1);
    const reconciler = createMatchReconciler({
      history,
      api: { reconcileMatches: async () => failure },
      now: () => NOW,
      online: () => true,
    });
    const result = await reconciler.reconcilePending();
    assert.equal(result.stopped, true, String(failure.status));
    assert.equal((await history.get('uuid-1')).syncState, HistorySyncState.PENDING, String(failure.status));
  }

  const history = await seed(1);
  const reconciler = createMatchReconciler({
    history,
    api: { reconcileMatches: async () => { throw new Error('offline'); } },
    now: () => NOW,
    online: () => true,
  });
  const thrown = await reconciler.reconcilePending();
  assert.equal(thrown.stopped, true);
  assert.equal((await history.get('uuid-1')).syncState, HistorySyncState.PENDING);
});

test('conflict and rejected are stored and not sent again', async () => {
  const history = await seed(2);
  let calls = 0;
  const reconciler = createMatchReconciler({
    history,
    api: {
      async reconcileMatches(body) {
        calls += 1;
        return {
          ok: true,
          status: 200,
          data: {
            results: [
              { client_match_uuid: body.matches[0].client_match_uuid, status: 'conflict', match_id: 3, reason: 'score' },
              { client_match_uuid: body.matches[1].client_match_uuid, status: 'rejected', reason: 'court' },
            ],
          },
        };
      },
    },
    now: () => NOW,
    online: () => true,
  });
  await reconciler.reconcilePending();
  // Older end time is sent first, and that row is the conflict.
  assert.equal((await history.get('uuid-2')).syncState, HistorySyncState.CONFLICT);
  assert.equal((await history.get('uuid-2')).player1Sets, 2);
  assert.equal((await history.get('uuid-1')).syncState, HistorySyncState.REJECTED);
  await reconciler.reconcilePending();
  assert.equal(calls, 1);
});

test('old rows and tutorial mode are never sent', async () => {
  const history = await seed(0, [
    entry('old', { syncState: undefined, clientMatchUuid: 'old-row' }),
    entry('test', { finishReason: MatchFinishReason.TEST, clientMatchUuid: 'tutorial-1' }),
  ]);
  let calls = 0;
  const api = { reconcileMatches: async () => { calls += 1; return { ok: true, status: 200, data: { results: [] } }; } };
  const blocked = createMatchReconciler({
    history,
    api,
    now: () => NOW,
    online: () => true,
    canSend: () => false,
  });
  await blocked.reconcilePending();
  assert.equal(calls, 0);

  const open = createMatchReconciler({ history, api, now: () => NOW, online: () => true, canSend: () => true });
  const result = await open.reconcilePending();
  assert.equal(result.sent, 0);
  assert.equal(calls, 0);
  assert.equal((await history.get('old-row')).player1Sets, 2);
  assert.equal((await history.get('tutorial-1')).finishReason, MatchFinishReason.TEST);
});

test('a row saved without syncState is not the same as a missing uuid lookup above', async () => {
  const history = createHistory({ table: createMemoryTable() });
  await history.save({
    clientMatchUuid: 'legacy',
    player1Sets: 1,
    player2Sets: 0,
    endTime: NOW,
    startTime: NOW - 1000,
  });
  let calls = 0;
  const reconciler = createMatchReconciler({
    history,
    api: { reconcileMatches: async () => { calls += 1; return { ok: true, status: 200, data: { results: [] } }; } },
    now: () => NOW,
    online: () => true,
  });
  await reconciler.reconcilePending();
  assert.equal(calls, 0);
  assert.equal((await history.get('legacy')).player1Sets, 1);
});
