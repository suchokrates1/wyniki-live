import assert from 'node:assert/strict';
import test from 'node:test';
import { FinishMatchRequest, MatchFinishReason } from '../match-engine/models.js';
import { MatchFinishOutcomeApplier } from '../match-engine/matchFinishOutcomeApplier.js';
import { matchState } from '../match-engine/testSupport.js';
import { createHistory, eligibleForReconcile, FINAL_SYNC_WINDOW_MS, formatHistoryDuration, formatHistoryScore, historyEntryFromState, HistorySyncState } from './history.js';
import { createMemoryTable } from './memoryTable.js';

test('history skips TEST finishes and lists newest first', async () => {
  const history = createHistory({ table: createMemoryTable() });
  const testMatch = matchState();
  MatchFinishOutcomeApplier.apply(testMatch, new FinishMatchRequest({ finishReason: MatchFinishReason.TEST }), 5_000);
  assert.equal(historyEntryFromState(testMatch, 5_000), null);

  const real = matchState();
  real.matchStartTime = 1_000;
  real.player1Sets = 2;
  MatchFinishOutcomeApplier.apply(real, new FinishMatchRequest({ finishReason: MatchFinishReason.NORMAL }), 9_000);
  const entry = historyEntryFromState(real, 9_000);
  await history.save(entry);
  const listed = await history.list();
  assert.equal(listed.length, 1);
  assert.equal(formatHistoryScore(listed[0]), '2 : 0');
  assert.equal(listed[0].winnerName, 'Kowalski');
  assert.equal(formatHistoryDuration({ duration: 8_000 }), '00:08');
});

test('history saves a new match without an empty id and updates it on the next save', async () => {
  const history = createHistory({ table: createMemoryTable() });
  const state = matchState();
  state.matchStartTime = 1_000;
  MatchFinishOutcomeApplier.apply(state, new FinishMatchRequest({ finishReason: MatchFinishReason.NORMAL }), 9_000);
  await history.save(historyEntryFromState(state, 9_000));
  state.player1Sets = 2;
  await history.save(historyEntryFromState(state, 10_000));
  const listed = await history.list();
  assert.equal(listed.length, 1);
  assert.equal(listed[0].player1Sets, 2);
  assert.equal(listed[0].syncState, HistorySyncState.PENDING);
});

test('a finished record keeps the final state, and rows from before sync are not sent', async () => {
  const history = createHistory({ table: createMemoryTable() });
  const state = matchState({ clientMatchUuid: 'uuid-final', matchId: 12 });
  state.matchId = 12;
  state.scheduleId = 1377;
  state.courtId = 't33-4';
  state.matchStartTime = 1_000;
  state.player1Sets = 2;
  state.resultNote = 'note';
  const end = Date.now();
  state.matchStartTime = end - 2_228_000;
  MatchFinishOutcomeApplier.apply(state, new FinishMatchRequest({
    finishReason: MatchFinishReason.RETIREMENT,
    winnerName: state.getTeam1FullName(),
    injuredPlayerName: state.getTeam2FullName(),
    resultNote: 'note',
  }), end);
  await history.save(historyEntryFromState(state, end));
  const row = await history.get('uuid-final');
  assert.equal(row.serverMatchId, 12);
  assert.equal(row.syncState, HistorySyncState.PENDING);
  assert.equal(row.finishReason, MatchFinishReason.RETIREMENT);
  assert.equal(row.injuredPlayerName, 'Adam Nowak');
  assert.equal(row.scheduleId, 1377);
  assert.equal(row.courtCode, 't33-4');
  assert.equal(row.player1FullName, 'Jan Kowalski');
  assert.equal(row.endTime, end);
  assert.equal(row.matchConfig.games_per_set, 4);
  assert.ok(row.statistics);
  assert.equal('match_id' in row.statistics, false);
  assert.equal(await history.pendingCount(), 1);

  await history.save({
    clientMatchUuid: 'old-row',
    player1Name: 'Old',
    player2Name: 'Row',
    player1Sets: 1,
    player2Sets: 0,
    startTime: 50,
    endTime: Date.now(),
  });
  const old = await history.get('old-row');
  assert.equal(old.syncState, undefined);
  assert.equal(eligibleForReconcile(old, Date.now() - FINAL_SYNC_WINDOW_MS), false);
  const pending = await history.pendingFinalSync(Date.now() - FINAL_SYNC_WINDOW_MS);
  assert.deepEqual(pending.map((item) => item.clientMatchUuid), ['uuid-final']);
});
