import { attachBattery } from './offline/battery.js';
import { umpireClientHeaders } from './offline/clientHeaders.js';

// A request with no answer must end: on a venue network that accepts the connection and
// then goes quiet, fetch would otherwise wait for minutes while the umpire keeps scoring.
export const REQUEST_TIMEOUT_MS = 15_000;
// How much longer than its own wait a long poll may take before it is given up.
const LONG_POLL_MARGIN_MS = 10_000;

export function createUmpireApi({
  fetchImpl = fetch,
  requestTimeoutMs = REQUEST_TIMEOUT_MS,
  getToken = () => null,
  getClientHeaders = () => umpireClientHeaders(),
  getBattery = () => ({ level: null, charging: null }),
} = {}) {
  async function request(path, options = {}) {
    const headers = {
      Accept: 'application/json',
      ...getClientHeaders(),
      ...(options.headers || {}),
    };
    if (options.body && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }
    const token = getToken();
    const skipAuth = String(path).includes('/authorize');
    if (token && !skipAuth) headers.Authorization = `Bearer ${token}`;
    const { timeoutMs = requestTimeoutMs, ...fetchOptions } = options;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetchImpl(path, { ...fetchOptions, headers, signal: controller.signal });
      let data = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }
      return { ok: response.ok, status: response.status, data };
    } catch (error) {
      // Timeout (AbortError) and network failures must not bubble as uncaught rejections —
      // callers clear pinBusy/loading from the returned `{ ok: false }` shape.
      return {
        ok: false,
        status: 0,
        data: null,
        aborted: error?.name === 'AbortError',
        error,
      };
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    getActiveTournaments() {
      return request('/api/tournaments/active');
    },

    getCourts(tournamentId) {
      const query = tournamentId != null ? `?tournament_id=${encodeURIComponent(tournamentId)}` : '';
      return request(`/api/courts${query}`);
    },

    authorizeCourt(courtId, pin) {
      return request(`/api/courts/${encodeURIComponent(courtId)}/authorize`, {
        method: 'POST',
        body: JSON.stringify({ pin }),
      });
    },

    getPlayers(courtId) {
      const query = courtId ? `?court_id=${encodeURIComponent(courtId)}` : '';
      return request(`/api/players${query}`);
    },

    addPlayer(payload) {
      return request('/api/players', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    createMatch(payload) {
      return request('/api/matches', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    updateMatch(matchId, payload) {
      return request(`/api/matches/${encodeURIComponent(matchId)}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
    },

    finishMatch(matchId, payload) {
      return request(`/api/matches/${encodeURIComponent(matchId)}/finish`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    reconcileMatches(payload) {
      return request('/api/umpire/matches/reconcile', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    sendStatistics(payload) {
      return request('/api/match-statistics', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    logMatchEvent(payload) {
      return request('/api/match-events', {
        method: 'POST',
        body: JSON.stringify(attachBattery(payload, getBattery())),
      });
    },

    sendHeartbeat(payload) {
      return request('/api/umpire-heartbeat', {
        method: 'POST',
        body: JSON.stringify(attachBattery(payload, getBattery())),
      });
    },

    getDirectorCommands({ courtId, matchId, clientMatchUuid, waitMs = 0 } = {}) {
      const params = new URLSearchParams();
      if (courtId) params.set('court_id', String(courtId));
      if (matchId != null) params.set('match_id', String(matchId));
      if (clientMatchUuid) params.set('client_match_uuid', clientMatchUuid);
      if (waitMs) params.set('wait_ms', String(waitMs));
      const query = params.toString() ? `?${params}` : '';
      return request(`/api/umpire/commands${query}`, { timeoutMs: waitMs + LONG_POLL_MARGIN_MS });
    },

    sendPanic({ courtId, note } = {}) {
      return request('/api/umpire/panic', {
        method: 'POST',
        body: JSON.stringify({
          court_id: courtId || undefined,
          note: note || '',
        }),
      });
    },

    readPanicThread(token) {
      return request(`/api/umpire/panic/${encodeURIComponent(token)}`);
    },

    sendPanicFollowUp(token, note) {
      return request(`/api/umpire/panic/${encodeURIComponent(token)}`, {
        method: 'POST',
        body: JSON.stringify({ note: note || '' }),
      });
    },

    ackDirectorCommand(commandId, courtId) {
      return request(`/api/umpire/commands/${encodeURIComponent(commandId)}/ack`, {
        method: 'POST',
        body: JSON.stringify(courtId ? { court_id: courtId } : {}),
      });
    },

    getSuggestedMatch(courtId, tournamentId) {
      const params = new URLSearchParams();
      if (tournamentId != null) params.set('tournament_id', String(tournamentId));
      const query = params.toString() ? `?${params}` : '';
      return request(`/api/courts/${encodeURIComponent(courtId)}/suggested-match${query}`);
    },
  };
}
