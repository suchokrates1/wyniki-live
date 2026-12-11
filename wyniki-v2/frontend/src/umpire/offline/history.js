import { MatchFinishReason } from '../match-engine/models.js';
import { finishWinnerName, matchConfigPayload, statisticsWithoutMatchId } from '../match/matchPayload.js';

export const HistorySyncState = Object.freeze({
  PENDING: 'PENDING',
  CONFIRMED: 'CONFIRMED',
  CONFLICT: 'CONFLICT',
  REJECTED: 'REJECTED',
});

/** How far back a finished match is still offered to the server. */
export const FINAL_SYNC_WINDOW_MS = 14 * 24 * 60 * 60 * 1000;

/** Rows saved before final-state sync have no syncState. They are confirmed and never sent. */
export function effectiveSyncState(entry) {
  if (!entry?.syncState) return HistorySyncState.CONFIRMED;
  return entry.syncState;
}

export function eligibleForReconcile(entry, notBeforeMs) {
  if (!entry?.clientMatchUuid) return false;
  if (effectiveSyncState(entry) !== HistorySyncState.PENDING) return false;
  if (entry.finishReason === MatchFinishReason.TEST) return false;
  if (entry.endTime == null) return false;
  return entry.endTime >= notBeforeMs;
}

function apiWinnerName(state) {
  const named = (state.finishWinnerName || '').trim();
  if (named) return named;
  if (state.player1Sets > state.player2Sets) {
    return state.isDoubles ? state.getTeam1FullName() : state.player1.getFullName();
  }
  if (state.player2Sets > state.player1Sets) {
    return state.isDoubles ? state.getTeam2FullName() : state.player2.getFullName();
  }
  return null;
}

export function historyEntryFromState(state, nowMs = Date.now()) {
  if (!state || state.finishReason === MatchFinishReason.TEST) return null;
  const endTime = state.matchEndTime ?? nowMs;
  return {
    clientMatchUuid: state.clientMatchUuid,
    serverMatchId: state.matchId ?? null,
    matchId: state.matchId ?? null,
    syncState: HistorySyncState.PENDING,
    courtId: state.courtId,
    courtCode: state.courtId,
    courtName: state.courtName,
    scheduleId: state.scheduleId ?? null,
    player1Name: state.getTeam1DisplayName(),
    player2Name: state.getTeam2DisplayName(),
    player1FullName: state.isDoubles ? state.getTeam1FullName() : state.player1.getFullName(),
    player2FullName: state.isDoubles ? state.getTeam2FullName() : state.player2.getFullName(),
    player1Sets: state.player1Sets,
    player2Sets: state.player2Sets,
    setsHistory: (state.setsHistory || []).map((set) => ({ ...set })),
    duration: state.matchDuration,
    startTime: state.matchStartTime,
    endTime,
    umpireName: state.umpireName,
    winnerName: finishWinnerName(state),
    apiWinnerName: apiWinnerName(state),
    finishReason: state.finishReason,
    injuredPlayerName: state.injuredPlayerName ?? null,
    resultNote: state.resultNote ?? null,
    matchConfig: matchConfigPayload(state),
    statistics: statisticsWithoutMatchId(state),
    player1Stats: { ...state.player1Stats },
    player2Stats: { ...state.player2Stats },
  };
}

export function createHistory({ table } = {}) {
  return {
    async save(entry) {
      if (!entry?.clientMatchUuid) return null;
      const existing = (await table.all()).find((row) => row.clientMatchUuid === entry.clientMatchUuid);
      // a new row has no id key at all: IndexedDB rejects id: undefined on an autoIncrement store
      return table.put(existing?.id != null ? { id: existing.id, ...entry } : { ...entry });
    },

    async list() {
      return (await table.all()).sort((a, b) => (b.startTime || 0) - (a.startTime || 0));
    },

    async get(clientMatchUuid) {
      return (await table.all()).find((row) => row.clientMatchUuid === clientMatchUuid) || null;
    },

    async pendingFinalSync(notBeforeMs) {
      return (await table.all())
        .filter((row) => eligibleForReconcile(row, notBeforeMs))
        .sort((a, b) => (a.endTime || 0) - (b.endTime || 0));
    },

    async pendingCount() {
      return (await table.all())
        .filter((row) => effectiveSyncState(row) === HistorySyncState.PENDING)
        .length;
    },

    async markReconciled(clientMatchUuid, syncState, serverMatchId) {
      const row = await this.get(clientMatchUuid);
      if (!row) return null;
      const next = { ...row, syncState };
      if (serverMatchId != null) {
        next.serverMatchId = serverMatchId;
        next.matchId = serverMatchId;
      }
      return table.put(next);
    },

    async remove(clientMatchUuid) {
      const row = await this.get(clientMatchUuid);
      if (row?.id != null) await table.delete(row.id);
    },

    async clear() {
      await table.clear();
    },
  };
}

export function formatHistoryScore(entry) {
  return `${entry.player1Sets} : ${entry.player2Sets}`;
}

export function historySyncLabelKey(entry) {
  switch (effectiveSyncState(entry)) {
    case HistorySyncState.PENDING: return 'syncStatePending';
    case HistorySyncState.CONFLICT: return 'syncStateConflict';
    case HistorySyncState.REJECTED: return 'syncStateRejected';
    default: return null;
  }
}

/** Accessible name used when the row is not confirmed. The status is part of that name. */
export function historyRowAccessibleName(entry, score, syncLabel) {
  if (!syncLabel) return '';
  return `${entry.player1Name}, ${score}, ${entry.player2Name}. ${syncLabel}`;
}

export function formatHistoryWhen(entry) {
  if (!entry.startTime) return '';
  const date = new Date(entry.startTime);
  const pad = (value) => String(value).padStart(2, '0');
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatHistoryDuration(entry) {
  const total = Math.max(0, Math.floor((entry.duration || 0) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (value) => String(value).padStart(2, '0');
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(seconds)}`
    : `${pad(minutes)}:${pad(seconds)}`;
}
