import assert from 'node:assert/strict';
import test from 'node:test';
import { FinishMatchRequest, MatchFinishReason } from '../match-engine/models.js';
import { matchState } from '../match-engine/testSupport.js';
import { applyFinishClock, durationSecondsOf, isoOffset, toApiFinishReason, toDirectorSnapshot, toFinishPayload, toMatchEventPayload, toMatchPayload, toStatisticsPayload } from './matchPayload.js';
import { MatchFinishOutcomeApplier } from '../match-engine/matchFinishOutcomeApplier.js';

test('match payload uses Android snake_case and lowercase finish reasons', () => {
  const state = matchState();
  state.matchStartTime = 1_000;
  state.scheduleId = 44;
  const payload = toMatchPayload(state);
  assert.equal(payload.court_id, '1');
  assert.equal(payload.player1_name, 'Jan Kowalski');
  assert.equal(payload.status, 'in_progress');
  assert.equal(payload.schedule_id, 44);
  assert.equal(payload.match_config.games_per_set, 4);
  assert.equal(payload.match_start_time_ms, 1_000);
  assert.equal(payload.serve, 'A');
  assert.equal(payload.player1.is_serving, true);
  assert.equal(payload.player2.is_serving, false);
  assert.equal(toApiFinishReason(MatchFinishReason.WALKOVER), 'walkover');
  assert.equal(toFinishPayload(new FinishMatchRequest({ finishReason: MatchFinishReason.TEST })).finish_reason, 'test');
  assert.equal(toStatisticsPayload(state), null);
});

test('director snapshot is the live tablet fields, including in-game points', () => {
  const state = matchState({ matchId: 42, clientMatchUuid: 'uuid-live' });
  state.matchId = 42;
  state.courtName = 'Kort 2';
  state.matchStartTime = 1_000;
  state.player1Games = 1;
  state.player1Points = 2;
  state.isPlayer1Serving = true;
  const snapshot = toDirectorSnapshot(state);
  assert.equal(snapshot.court_id, '1');
  assert.equal(snapshot.court_name, 'Kort 2');
  assert.equal(snapshot.player1_name, 'Jan Kowalski');
  assert.equal(snapshot.player1_games, 1);
  assert.equal(snapshot.player1_points, 2);
  assert.equal(snapshot.is_player1_serving, true);
  assert.equal(snapshot.match_start_time_ms, 1_000);
  assert.equal(snapshot.games_per_set, 4);
});

test('a live match payload does not send an end time', () => {
  const payload = toMatchPayload(matchState());
  assert.equal('ended_at' in payload, false);
  assert.equal('duration_seconds' in payload, false);
});

test('every finish path sends ended_at and duration_seconds from the match clock', () => {
  const end = Date.UTC(2026, 11, 6, 15, 4, 0);
  for (const reason of [
    MatchFinishReason.NORMAL,
    MatchFinishReason.RETIREMENT,
    MatchFinishReason.WALKOVER,
    MatchFinishReason.TEST,
  ]) {
    const state = matchState({ clientMatchUuid: `uuid-${reason}` });
    state.matchStartTime = end - 2_228_000;
    state.player1Sets = reason === MatchFinishReason.WALKOVER ? 0 : 2;
    MatchFinishOutcomeApplier.apply(
      state,
      new FinishMatchRequest({
        finishReason: reason,
        winnerName: reason === MatchFinishReason.NORMAL || reason === MatchFinishReason.TEST
          ? null
          : state.getTeam1FullName(),
        injuredPlayerName: reason === MatchFinishReason.RETIREMENT ? state.getTeam2FullName() : null,
      }),
      end,
    );
    const request = new FinishMatchRequest({
      finishReason: state.finishReason,
      winnerName: state.finishWinnerName,
      injuredPlayerName: state.injuredPlayerName,
      resultNote: state.resultNote,
    });
    const finish = toFinishPayload(applyFinishClock(state, request));
    const match = toMatchPayload(state);
    assert.equal(finish.ended_at, isoOffset(end), reason);
    assert.equal(Date.parse(finish.ended_at), end, reason);
    assert.match(finish.ended_at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$/, reason);
    assert.equal(finish.duration_seconds, 2228, reason);
    assert.equal(match.ended_at, finish.ended_at, reason);
    assert.equal(match.duration_seconds, 2228, reason);
    assert.equal(durationSecondsOf(state.matchDuration), 2228, reason);
  }
});

test('match payload omits start time before the umpire clock starts', () => {
  const payload = toMatchPayload(matchState());
  assert.equal(payload.match_start_time_ms, null);
  assert.equal(payload.status, 'not_started');
});

test('match-event payload matches Android MatchEventFactory snake_case', () => {
  const state = matchState({ matchId: 42, clientMatchUuid: 'uuid-event' });
  state.matchId = 42;
  state.isPlayer1Serving = true;
  state.player1Sets = 1;
  state.player1Games = 4;
  state.player1Points = 2;
  state.isTiebreak = true;
  state.player1Stats.aces = 2;
  const event = toMatchEventPayload(state, 'Point', 12_345);
  assert.equal(event.event_type, 'point');
  assert.equal(event.court_id, '1');
  assert.equal(event.match_id, 42);
  assert.equal(event.client_match_uuid, 'uuid-event');
  assert.equal(event.player1.name, 'Kowalski');
  assert.equal(event.player1.full_name, 'Jan Kowalski');
  assert.equal(event.player1.flag, 'PL');
  assert.equal(event.player1.is_serving, true);
  assert.equal(event.player2.is_serving, false);
  assert.equal(event.score.player1_points, 2);
  assert.equal(event.score.is_tiebreak, true);
  assert.equal(event.stats.player1_aces, 2);
  assert.equal(event.timestamp, 12_345);
});

test('doubles API names use A / B team strings', () => {
  const state = matchState({
    isDoubles: true,
    team1Name: 'Kowalski / Lis',
    team2Name: 'Nowak / Wojcik',
  });
  const payload = toMatchPayload(state);
  assert.equal(payload.player1_name, 'Kowalski / Lis');
  assert.equal(payload.player2_name, 'Nowak / Wojcik');
  assert.match(payload.player1_name, / \/ /);
});

test('doubles statistics name both pairs and the winning pair, not one player', () => {
  const state = matchState({
    isDoubles: true,
    team1Name: 'Ricci / Walsh',
    team2Name: 'Novák / Ortega',
  });
  state.matchId = 8;
  state.isMatchFinished = true;
  state.player1Sets = 0;
  state.player2Sets = 2;
  const stats = toStatisticsPayload(state);
  assert.equal(stats.player1_name, 'Ricci / Walsh');
  assert.equal(stats.player2_name, 'Novák / Ortega');
  assert.equal(stats.winner, 'Novák / Ortega');
  state.finishReason = MatchFinishReason.RETIREMENT;
  state.finishWinnerName = 'Ricci / Walsh';
  assert.equal(toStatisticsPayload(state, 12).winner, 'Ricci / Walsh');
  assert.equal(toStatisticsPayload(state, 12).match_id, 12);
});

test('statistics name the winner the umpire picked when a walkover leaves no sets', () => {
  const state = matchState({ matchId: 7 });
  state.matchId = 7;
  state.isMatchFinished = true;
  state.finishReason = MatchFinishReason.WALKOVER;
  state.finishWinnerName = state.getTeam2FullName();
  assert.equal(toStatisticsPayload(state).winner, state.player2.getFullName());
});
