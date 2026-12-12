import { durationSecondsOf, isoOffset, toApiFinishReason } from '../match/matchPayload.js';
import { FINAL_SYNC_WINDOW_MS, eligibleForReconcile } from './history.js';

export const RECONCILE_BATCH_SIZE = 50;

/**
 * confirmed / applied / created all mean the server now has this final state.
 * conflict and rejected are kept so the tablet does not send the row again.
 * Anything else is left PENDING.
 */
export function syncStateForReconcileStatus(status) {
  if (status === 'confirmed' || status === 'applied' || status === 'created') return 'CONFIRMED';
  if (status === 'conflict') return 'CONFLICT';
  if (status === 'rejected') return 'REJECTED';
  return null;
}

/** Network, auth, and a missing route leave the row PENDING for a later try. */
export function reconcileKeepsPending(status) {
  if (!status) return true;
  if (status === 401 || status === 404 || status === 408 || status === 429) return true;
  if (status >= 500 && status <= 599) return true;
  return status < 200 || status >= 300;
}

function setsHistoryPayload(sets) {
  return (sets || []).map((set) => ({
    set_number: set.setNumber ?? set.set_number,
    player1_games: set.player1Games ?? set.player1_games,
    player2_games: set.player2Games ?? set.player2_games,
    tiebreak_loser_points: set.tiebreakLoserPoints ?? set.tiebreak_loser_points ?? null,
    is_super_tiebreak: Boolean(set.isSuperTiebreak ?? set.is_super_tiebreak),
  }));
}

export function toReconcileItem(entry) {
  const side1 = entry.player1FullName || entry.player1Name || '';
  const side2 = entry.player2FullName || entry.player2Name || '';
  return {
    client_match_uuid: entry.clientMatchUuid,
    court_id: entry.courtCode || entry.courtId,
    schedule_id: entry.scheduleId ?? null,
    player1_name: side1,
    player2_name: side2,
    player1_full_name: side1,
    player2_full_name: side2,
    match_config: entry.matchConfig || null,
    // A walkover before the first serve leaves matchStartTime at 0. Sending that
    // would store 1970 as the start. Omit the field until a real start exists.
    ...(entry.startTime > 0 ? { started_at: isoOffset(entry.startTime) } : {}),
    ended_at: entry.endTime != null ? isoOffset(entry.endTime) : null,
    duration_seconds: entry.duration != null ? durationSecondsOf(entry.duration) : null,
    finish_reason: toApiFinishReason(entry.finishReason),
    winner_name: entry.apiWinnerName || entry.winnerName || null,
    injured_player_name: entry.injuredPlayerName ?? null,
    result_note: entry.resultNote ?? null,
    score: {
      player1_sets: entry.player1Sets,
      player2_sets: entry.player2Sets,
      sets_history: setsHistoryPayload(entry.setsHistory),
    },
    statistics: entry.statistics ?? null,
  };
}

/**
 * Sends every local finished PENDING match from the last 14 days.
 * Live scoring still uses the outbox; this is a second, state-based pass.
 * One run at a time. A second call during a run is folded into a follow-up pass.
 * 404 means the route is not on this server yet: keep PENDING and try later, with no UI error.
 */
export function createMatchReconciler({
  history,
  api,
  now = () => Date.now(),
  online = () => true,
  canSend = () => true,
} = {}) {
  let running = null;

  function reconcilePending() {
    if (!canSend() || !online()) return Promise.resolve({ sent: 0, updated: 0, stopped: false });
    let run;
    run = (running ? running.then(() => reconcileOnce()) : reconcileOnce()).finally(() => {
      if (running === run) running = null;
    });
    running = run;
    return run;
  }

  async function reconcileOnce() {
    if (!canSend() || !online() || !history) return { sent: 0, updated: 0, stopped: false };
    const notBefore = now() - FINAL_SYNC_WINDOW_MS;
    const pending = typeof history.pendingFinalSync === 'function'
      ? await history.pendingFinalSync(notBefore)
      : (await history.list()).filter((row) => eligibleForReconcile(row, notBefore));
    if (!pending.length) return { sent: 0, updated: 0, stopped: false };

    let sent = 0;
    let updated = 0;
    for (let offset = 0; offset < pending.length; offset += RECONCILE_BATCH_SIZE) {
      const batch = pending.slice(offset, offset + RECONCILE_BATCH_SIZE);
      let result;
      try {
        result = await api.reconcileMatches({ matches: batch.map(toReconcileItem) });
      } catch {
        return { sent, updated, stopped: true };
      }
      sent += batch.length;
      const status = result?.status ?? 0;
      if (!result?.ok || reconcileKeepsPending(status)) {
        return { sent, updated, stopped: true, status };
      }
      const results = Array.isArray(result.data?.results) ? result.data.results : [];
      for (const item of results) {
        const syncState = syncStateForReconcileStatus(item?.status);
        if (!syncState || !item.client_match_uuid) continue;
        await history.markReconciled(item.client_match_uuid, syncState, item.match_id ?? null);
        updated += 1;
      }
    }
    return { sent, updated, stopped: false };
  }

  return { reconcilePending };
}
