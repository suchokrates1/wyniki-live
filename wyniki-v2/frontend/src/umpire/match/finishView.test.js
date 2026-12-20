import assert from 'node:assert/strict';
import test from 'node:test';
import { FinishMatchRequest, MatchConfig, MatchFinishReason, SetScore, StatsMode } from '../match-engine/models.js';
import { MatchFinishOutcomeApplier } from '../match-engine/matchFinishOutcomeApplier.js';
import { matchState } from '../match-engine/testSupport.js';
import { umpireText } from '../i18n.js';
import { hydrateMatchState, serializeMatchState } from './matchStateIo.js';
import { createMatchController } from './matchController.js';
import { MatchView, matchChrome } from './matchViews.js';
import { finishWinnerName } from './matchPayload.js';
import {
  finalSetBySetLine,
  finalSetsLine,
  finishedReasonText,
  finishNoteLine,
  finishStatRows,
  finishStatValue,
  showsFinishWinner,
} from './finishView.js';

test('basic finish stats omit aces and unforced errors', () => {
  const state = matchState({
    matchConfig: new MatchConfig({ statsMode: StatsMode.BASIC }),
    statsMode: StatsMode.BASIC,
  });
  assert.deepEqual(finishStatRows(state).map((row) => row.key), [
    'winnersStat',
    'doubleFaults',
    'firstServePct',
  ]);
});

test('advanced finish stats keep the Android rows', () => {
  const state = matchState({
    matchConfig: new MatchConfig({ statsMode: StatsMode.ADVANCED }),
    statsMode: StatsMode.ADVANCED,
  });
  assert.deepEqual(finishStatRows(state).map((row) => row.key), [
    'aces',
    'doubleFaults',
    'winnersStat',
    'unforcedErrors',
    'firstServePct',
  ]);
});

test('finish stat values read live match statistics', () => {
  const state = matchState({ statsMode: StatsMode.BASIC });
  state.player1Stats.winners = 8;
  state.player2Stats.winners = 3;
  state.player1Stats.firstServesIn = 8;
  state.player1Stats.firstServesTotal = 10;
  assert.equal(finishStatValue(state, { field: 'winners' }), '8 / 3');
  assert.equal(finishStatValue(state, { kind: 'pct' }), '80% / 0%');
});

test('the finish card spells out every set, match tiebreak included', () => {
  const state = matchState();
  state.player1Sets = 2;
  state.player2Sets = 1;
  state.setsHistory.push(new SetScore({ setNumber: 1, player1Games: 4, player2Games: 1 }));
  state.setsHistory.push(new SetScore({ setNumber: 2, player1Games: 1, player2Games: 4 }));
  state.setsHistory.push(new SetScore({
    setNumber: 3, player1Games: 10, player2Games: 8, tiebreakLoserPoints: 8, isSuperTiebreak: true,
  }));

  assert.equal(finalSetsLine(state), '2 : 1');
  assert.equal(finalSetBySetLine(state), '4:1, 1:4, 10:8');
});

test('a set won in a tiebreak carries the loser points', () => {
  const state = matchState();
  state.player1Sets = 1;
  state.setsHistory.push(new SetScore({
    setNumber: 1, player1Games: 4, player2Games: 3, tiebreakLoserPoints: 5,
  }));
  assert.equal(finalSetBySetLine(state), '4:3(5)');
});

function pl(key, vars) {
  return umpireText('pl', key, vars);
}

function finish(state, request, nowMs = 9_000) {
  state.matchStartTime = 1_000;
  MatchFinishOutcomeApplier.apply(state, request, nowMs);
  return state;
}

test('the finished screen says how the match ended, in every reason', () => {
  const normal = finish(matchState(), new FinishMatchRequest({ finishReason: MatchFinishReason.NORMAL }));
  normal.player1Sets = 2;
  assert.equal(finishedReasonText(normal, pl), 'Mecz zakończony. Wygrywa Kowalski.');
  assert.equal(showsFinishWinner(normal), true);

  const noWinner = finish(matchState(), new FinishMatchRequest({ finishReason: MatchFinishReason.NORMAL }));
  assert.equal(finishedReasonText(noWinner, pl), 'Mecz zakończony.');

  const retirement = finish(matchState(), new FinishMatchRequest({
    finishReason: MatchFinishReason.RETIREMENT,
    injuredPlayerName: 'Adam Nowak',
    winnerName: 'Jan Kowalski',
    resultNote: 'lewy nadgarstek',
  }));
  retirement.player1Sets = 1;
  retirement.player2Sets = 0;
  assert.equal(finishedReasonText(retirement, pl), 'Krecz: Adam Nowak. Wygrywa Jan Kowalski.');
  assert.equal(finishNoteLine(retirement), 'lewy nadgarstek');
  assert.equal(finalSetsLine(retirement), '1 : 0');

  const walkover = finish(matchState(), new FinishMatchRequest({
    finishReason: MatchFinishReason.WALKOVER,
    winnerName: 'Jan Kowalski',
  }));
  assert.equal(finishedReasonText(walkover, pl), 'Walkower. Wygrywa Jan Kowalski.');
  assert.equal(walkover.player1Sets, 0);
  assert.equal(finalSetsLine(walkover), '0 : 0');

  const testFinish = finish(matchState(), new FinishMatchRequest({ finishReason: MatchFinishReason.TEST }));
  testFinish.player1Sets = 2;
  assert.equal(finishedReasonText(testFinish, pl), 'Koniec meczu testowego. Wynik nie zostanie zapisany.');
  assert.equal(showsFinishWinner(testFinish), false);
  assert.equal(
    finishedReasonText(testFinish, (key, vars) => umpireText('en', key, vars)),
    'Test match ended. The result will not be saved.',
  );
});

test('doubles uses the pair label already on the scoreboard', () => {
  const state = matchState({
    isDoubles: true,
    team1Name: 'Kowalski / Lis',
    team2Name: 'Nowak / Wojcik',
  });
  finish(state, new FinishMatchRequest({
    finishReason: MatchFinishReason.RETIREMENT,
    injuredPlayerName: state.getTeam2FullName(),
    winnerName: state.getTeam1FullName(),
  }));
  assert.equal(finishedReasonText(state, pl), 'Krecz: Nowak / Wojcik. Wygrywa Kowalski / Lis.');
});

test('Finish match stays hidden on a finished match, including after reload, and returns for a new match', () => {
  const state = matchState();
  const ctl = createMatchController({ now: () => 9_000 });
  ctl.initialize(state);
  ctl.setFirstServer(1);
  assert.equal(ctl.chrome().showFinish, true);
  ctl.finishMatchWithOutcome(new FinishMatchRequest({
    finishReason: MatchFinishReason.RETIREMENT,
    injuredPlayerName: state.getTeam2FullName(),
    winnerName: state.getTeam1FullName(),
    resultNote: 'lewy nadgarstek',
  }));
  assert.equal(ctl.view, MatchView.MATCH_FINISHED);
  assert.equal(ctl.chrome().showFinish, false);

  const restored = hydrateMatchState(serializeMatchState(state));
  const reloaded = createMatchController();
  reloaded.restoreSnapshot({ state: restored, view: MatchView.MATCH_FINISHED, canUndo: false });
  assert.equal(reloaded.chrome().showFinish, false);
  assert.equal(matchChrome(restored, MatchView.MATCH_FINISHED, false).showFinish, false);
  assert.equal(finishedReasonText(restored, pl), 'Krecz: Adam Nowak. Wygrywa Jan Kowalski.');
  assert.equal(finishNoteLine(restored), 'lewy nadgarstek');

  const next = matchState();
  ctl.initialize(next);
  ctl.setFirstServer(1);
  assert.equal(ctl.chrome().showFinish, true);
  assert.equal(ctl.view === MatchView.MATCH_FINISHED, false);
});

test('finish winner falls back to set history when live sets are empty', () => {
  const state = matchState();
  state.player2Sets = 2;
  assert.equal(finishWinnerName(state), 'Nowak');
  state.player2Sets = 0;
  state.setsHistory.push({ setNumber: 1, player1Games: 0, player2Games: 4 });
  state.setsHistory.push({ setNumber: 2, player1Games: 0, player2Games: 4 });
  assert.equal(finishWinnerName(state), 'Nowak');
});
