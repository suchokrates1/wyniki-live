import { MatchFinishReason, MatchStatus } from '../match-engine/models.js';

const FINISH_REASON_API = {
  [MatchFinishReason.NORMAL]: 'normal',
  [MatchFinishReason.TEST]: 'test',
  [MatchFinishReason.RETIREMENT]: 'retirement',
  [MatchFinishReason.WALKOVER]: 'walkover',
};

const STATUS_API = {
  [MatchStatus.NOT_STARTED]: 'not_started',
  [MatchStatus.IN_PROGRESS]: 'in_progress',
  [MatchStatus.FINISHED]: 'finished',
};

export function toApiFinishReason(reason) {
  return FINISH_REASON_API[reason] || 'normal';
}

export function matchApiStatus(state) {
  if (state.isMatchFinished) return STATUS_API[MatchStatus.FINISHED];
  if (state.matchStartTime > 0) return STATUS_API[MatchStatus.IN_PROGRESS];
  return STATUS_API[MatchStatus.NOT_STARTED];
}

/** ISO 8601 with a numeric offset, from the device clock. */
export function isoOffset(epochMs, date = new Date(epochMs)) {
  const pad = (value, width = 2) => String(Math.trunc(Math.abs(value))).padStart(width, '0');
  const offsetMinutes = -date.getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? '+' : '-';
  const hours = Math.floor(Math.abs(offsetMinutes) / 60);
  const minutes = Math.abs(offsetMinutes) % 60;
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
    + `T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
    + `${sign}${pad(hours)}:${pad(minutes)}`;
}

export function durationSecondsOf(durationMs) {
  const seconds = Math.floor(Math.max(0, Number(durationMs) || 0) / 1000);
  return Math.min(seconds, 2_147_483_647);
}

/** Clock fields for a match the tablet has already finished. Omitted while it is in play. */
export function finishedMatchClock(state) {
  if (!state?.isMatchFinished && state?.matchEndTime == null) return {};
  return {
    ended_at: state?.matchEndTime != null ? isoOffset(state.matchEndTime) : null,
    duration_seconds: durationSecondsOf(state?.matchDuration),
  };
}

/**
 * A finish the umpire already named keeps that request and only gains the clock
 * when the caller did not set it. The dialog builds the request before the end
 * time is known; the state has it once the outcome is applied.
 */
export function applyFinishClock(state, request = {}) {
  if (!state?.isMatchFinished && state?.matchEndTime == null) return request;
  const clock = finishedMatchClock(state);
  return {
    ...request,
    endedAt: request.endedAt ?? clock.ended_at ?? null,
    durationSeconds: request.durationSeconds ?? clock.duration_seconds ?? null,
  };
}

export function matchConfigPayload(state) {
  return {
    games_per_set: state.matchConfig.gamesPerSet,
    sets_to_win: state.matchConfig.setsToWin,
    tiebreak_points: state.matchConfig.tiebreakPoints,
    super_tiebreak_points: state.matchConfig.superTiebreakPoints,
    tiebreak_at_games: state.matchConfig.tiebreakAt,
    no_advantage: state.matchConfig.noAdvantage || state.noAdvantage,
    tiebreak_only: state.matchConfig.tiebreakOnly,
    stats_mode: state.statsMode,
  };
}

export function toMatchPayload(state) {
  return {
    id: state.matchId || 0,
    court_id: state.courtId,
    player1_name: state.isDoubles ? state.getTeam1FullName() : state.player1.getFullName(),
    player2_name: state.isDoubles ? state.getTeam2FullName() : state.player2.getFullName(),
    match_start_time_ms: state.matchStartTime > 0 ? state.matchStartTime : null,
    score: {
      player1_sets: state.player1Sets,
      player2_sets: state.player2Sets,
      player1_games: state.player1Games,
      player2_games: state.player2Games,
      player1_points: state.player1Points,
      player2_points: state.player2Points,
      sets_history: (state.setsHistory || []).map((set) => ({
        set_number: set.setNumber,
        player1_games: set.player1Games,
        player2_games: set.player2Games,
        tiebreak_loser_points: set.tiebreakLoserPoints,
        is_super_tiebreak: set.isSuperTiebreak,
      })),
    },
    serve: state.isPlayer1Serving ? 'A' : 'B',
    player1: { is_serving: Boolean(state.isPlayer1Serving) },
    player2: { is_serving: !state.isPlayer1Serving },
    status: matchApiStatus(state),
    schedule_id: state.scheduleId,
    client_match_uuid: state.clientMatchUuid,
    finish_reason: toApiFinishReason(state.finishReason),
    winner_name: state.finishWinnerName,
    injured_player_name: state.injuredPlayerName,
    result_note: state.resultNote,
    match_config: matchConfigPayload(state),
    ...finishedMatchClock(state),
  };
}

/** Live editable fields as they sit on the tablet — for the director panel. */
export function toDirectorSnapshot(state) {
  if (!state) return null;
  const payload = toMatchPayload(state);
  return {
    court_id: payload.court_id || '',
    court_name: state.courtName || payload.court_id || '',
    player1_name: payload.player1_name || '',
    player2_name: payload.player2_name || '',
    is_doubles: Boolean(state.isDoubles),
    player1_sets: payload.score.player1_sets,
    player2_sets: payload.score.player2_sets,
    player1_games: payload.score.player1_games,
    player2_games: payload.score.player2_games,
    player1_points: payload.score.player1_points,
    player2_points: payload.score.player2_points,
    sets_history: payload.score.sets_history,
    is_player1_serving: Boolean(state.isPlayer1Serving),
    is_tiebreak: Boolean(state.isTiebreak),
    is_super_tiebreak: Boolean(state.isSuperTiebreak),
    match_start_time_ms: payload.match_start_time_ms,
    match_duration_ms: state.matchDuration || 0,
    games_per_set: payload.match_config.games_per_set,
    sets_to_win: payload.match_config.sets_to_win,
    tiebreak_at_games: payload.match_config.tiebreak_at_games,
    no_advantage: Boolean(payload.match_config.no_advantage),
    tiebreak_only: Boolean(payload.match_config.tiebreak_only),
    stats_mode: payload.match_config.stats_mode || 'ADVANCED',
  };
}

export function toFinishPayload(request) {
  return {
    finish_reason: toApiFinishReason(request.finishReason),
    winner_name: request.winnerName ?? null,
    injured_player_name: request.injuredPlayerName ?? null,
    result_note: request.resultNote ?? null,
    ended_at: request.endedAt ?? null,
    duration_seconds: request.durationSeconds ?? null,
  };
}

// `state` must stay a MatchState: a `{ ...state }` copy loses getTeam1FullName and every
// retirement or walkover then threw after the finish (3.12 live test). Pass matchId instead.
export function toStatisticsPayload(state, matchId = state.matchId) {
  if (!state.isMatchFinished) return null;
  if (state.finishReason === MatchFinishReason.TEST) return null;
  // In doubles the side is the pair, as on the match row; one player's name named only half of it.
  const team1 = state.isDoubles ? state.getTeam1FullName() : state.player1.getFullName();
  const team2 = state.isDoubles ? state.getTeam2FullName() : state.player2.getFullName();
  // The winner the umpire named (walkover, retirement) comes first; a walkover has no sets.
  const named = (state.finishWinnerName || '').trim();
  let winner = null;
  if (named && named === state.getTeam1FullName()) winner = team1;
  else if (named && named === state.getTeam2FullName()) winner = team2;
  else if (state.player1Sets > state.player2Sets) winner = team1;
  else if (state.player2Sets > state.player1Sets) winner = team2;
  return {
    match_id: matchId,
    player1_name: team1,
    player2_name: team2,
    player1_stats: playerStatsPayload(state.player1Stats),
    player2_stats: playerStatsPayload(state.player2Stats),
    match_duration_ms: state.matchDuration,
    winner,
    stats_mode: state.statsMode,
  };
}

/** POST /match-statistics fields without match_id, for the reconcile body. */
export function statisticsWithoutMatchId(state) {
  const payload = toStatisticsPayload(state);
  if (!payload) return null;
  const rest = { ...payload };
  delete rest.match_id;
  return rest;
}

function playerStatsPayload(stats) {
  return {
    aces: stats.aces,
    double_faults: stats.doubleFaults,
    winners: stats.winners,
    forced_errors: stats.forcedErrors,
    unforced_errors: stats.unforcedErrors,
    first_serves: stats.firstServesTotal,
    first_serves_in: stats.firstServesIn,
    first_serve_percentage: stats.getFirstServePercentage(),
  };
}

const POINT_EVENT_API = {
  Point: 'point',
  ServeChange: 'serve_change',
  SideChange: 'side_change',
  Game: 'game',
  Set: 'set',
};

export function toApiEventType(event) {
  return POINT_EVENT_API[event] || event;
}

export function toMatchEventPayload(state, eventType, nowMs = Date.now()) {
  return {
    court_id: state.courtId,
    match_id: state.matchId,
    client_match_uuid: state.clientMatchUuid,
    event_type: toApiEventType(eventType),
    player1: eventPlayer(state, true),
    player2: eventPlayer(state, false),
    score: {
      player1_sets: state.player1Sets,
      player2_sets: state.player2Sets,
      player1_games: state.player1Games,
      player2_games: state.player2Games,
      player1_points: state.player1Points,
      player2_points: state.player2Points,
      is_tiebreak: state.isTiebreak,
      is_super_tiebreak: state.isSuperTiebreak,
      match_finished: Boolean(state.isMatchFinished),
      sets_history: (state.setsHistory || []).map((set) => ({
        set_number: set.setNumber,
        player1_games: set.player1Games,
        player2_games: set.player2Games,
        tiebreak_loser_points: set.tiebreakLoserPoints,
        is_super_tiebreak: set.isSuperTiebreak,
      })),
      stats_mode: state.statsMode,
    },
    stats: {
      player1_aces: state.player1Stats.aces,
      player1_double_faults: state.player1Stats.doubleFaults,
      player1_winners: state.player1Stats.winners,
      player1_unforced_errors: state.player1Stats.unforcedErrors,
      player1_first_serve_pct: state.player1Stats.getFirstServePercentage(),
      player2_aces: state.player2Stats.aces,
      player2_double_faults: state.player2Stats.doubleFaults,
      player2_winners: state.player2Stats.winners,
      player2_unforced_errors: state.player2Stats.unforcedErrors,
      player2_first_serve_pct: state.player2Stats.getFirstServePercentage(),
    },
    timestamp: nowMs,
  };
}

function eventPlayer(state, isPlayer1) {
  const player = isPlayer1 ? state.player1 : state.player2;
  const serving = isPlayer1 ? state.isPlayer1Serving : !state.isPlayer1Serving;
  if (!state.isDoubles) {
    return {
      name: player.getDisplayName(),
      full_name: player.getFullName(),
      flag: player.flag || null,
      is_serving: serving,
    };
  }
  return {
    name: isPlayer1 ? state.getTeam1DisplayName() : state.getTeam2DisplayName(),
    full_name: isPlayer1 ? state.getTeam1FullName() : state.getTeam2FullName(),
    flag: player.flag || null,
    is_serving: serving,
  };
}

export function finishWinnerName(state) {
  if (state.finishWinnerName) return state.finishWinnerName;
  if (state.player1Sets > state.player2Sets) return state.getTeam1DisplayName();
  if (state.player2Sets > state.player1Sets) return state.getTeam2DisplayName();
  if (state.player1Games > state.player2Games) return state.getTeam1DisplayName();
  if (state.player2Games > state.player1Games) return state.getTeam2DisplayName();
  let history1 = 0;
  let history2 = 0;
  for (const set of state.setsHistory || []) {
    if (set.player1Games > set.player2Games) history1 += 1;
    else if (set.player2Games > set.player1Games) history2 += 1;
  }
  if (history1 > history2) return state.getTeam1DisplayName();
  if (history2 > history1) return state.getTeam2DisplayName();
  return '';
}
