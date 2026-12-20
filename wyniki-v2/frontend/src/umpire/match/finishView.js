import { MatchFinishReason, StatsMode } from '../match-engine/models.js';

const BASIC_ROWS = Object.freeze([
  { key: 'winnersStat', field: 'winners' },
  { key: 'doubleFaults', field: 'doubleFaults' },
  { key: 'firstServePct', kind: 'pct' },
]);

const ADVANCED_ROWS = Object.freeze([
  { key: 'aces', field: 'aces' },
  { key: 'doubleFaults', field: 'doubleFaults' },
  { key: 'winnersStat', field: 'winners' },
  { key: 'unforcedErrors', field: 'unforcedErrors' },
  { key: 'firstServePct', kind: 'pct' },
]);

export function finishStatRows(state) {
  return state?.statsMode === StatsMode.ADVANCED ? ADVANCED_ROWS : BASIC_ROWS;
}

/**
 * The finished match read back as a score, not as the live point columns.
 *
 * The board only has room for two sets and its point column belongs to the game in play,
 * so a match decided in a third set (or a match tiebreak) needs its own line.
 */
export function finalSetsLine(state) {
  if (!state) return '';
  return `${state.player1Sets} : ${state.player2Sets}`;
}

/** "4:1, 1:4, 10:8" — every set in order, a set decided by a tiebreak as "4:3(5)". */
export function finalSetBySetLine(state) {
  return (state?.setsHistory || []).map((set) => {
    const score = `${set.player1Games}:${set.player2Games}`;
    return !set.isSuperTiebreak && set.tiebreakLoserPoints != null
      ? `${score}(${set.tiebreakLoserPoints})`
      : score;
  }).join(', ');
}

/**
 * The name the umpire picked, as stored. Doubles shows the pair label already used on
 * the scoreboard, not one player from the pair.
 */
export function finishSideLabel(state, recorded) {
  const name = (recorded || '').trim();
  if (!name || !state) return '';
  if (!state.isDoubles) return name;
  if (name === state.getTeam1FullName() || name === state.getTeam1DisplayName()) return state.getTeam1DisplayName();
  if (name === state.getTeam2FullName() || name === state.getTeam2DisplayName()) return state.getTeam2DisplayName();
  return name;
}

/** A test finish has no winner line. Other finishes show one only when a winner is known. */
export function finishScreenWinner(state) {
  if (!state) return '';
  const named = finishSideLabel(state, state.finishWinnerName);
  if (named) return named;
  if (state.finishReason === MatchFinishReason.TEST) return '';
  if (state.player1Sets > state.player2Sets) return state.getTeam1DisplayName();
  if (state.player2Sets > state.player1Sets) return state.getTeam2DisplayName();
  return '';
}

export function showsFinishWinner(state) {
  if (!state || state.finishReason === MatchFinishReason.TEST) return false;
  return Boolean(finishScreenWinner(state));
}

export function finishNoteLine(state) {
  return (state?.resultNote || '').trim();
}

/** The sentence under the title, from the finish actually stored on the match. */
export function finishedReasonText(state, t) {
  if (!state || typeof t !== 'function') return '';
  const winner = finishScreenWinner(state);
  const injured = finishSideLabel(state, state.injuredPlayerName);
  if (state.finishReason === MatchFinishReason.RETIREMENT) {
    return t('matchFinishedRetirement', { injured, winner });
  }
  if (state.finishReason === MatchFinishReason.WALKOVER) {
    return t('matchFinishedWalkover', { winner });
  }
  if (state.finishReason === MatchFinishReason.TEST) {
    return t('matchFinishedTest');
  }
  return winner
    ? t('matchFinishedNormal', { winner })
    : t('matchFinishedNormalNoWinner');
}

export function finishStatValue(state, row) {
  if (!state || !row) return '';
  if (row.kind === 'pct') {
    return `${state.player1Stats.getFirstServePercentage()}% / ${state.player2Stats.getFirstServePercentage()}%`;
  }
  return `${state.player1Stats[row.field]} / ${state.player2Stats[row.field]}`;
}
