import { publicApi } from '../api/publicApi.js';
import { loadSnapshot, saveSnapshot } from './offlineSnapshot.js';
import { formatQuickInfoHtml as renderQuickInfoHtml } from './quickInfoFormat.js';
import { createPublicAttrView } from './publicAttrView.js';

/** localStorage throws outright in some private-mode browsers. */
function safeLocalStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function createLiveRuntimeView() {
  return {
    ...createPublicAttrView(),
    courts: {},
    publicCourtIds: {},
    loading: true,
    error: null,
    lastUpdate: null,
    // When set, the scores on screen came from storage, not from the server.
    staleSince: null,
    tournamentName: null,
    snapshotUnreachable: false,
    tournamentQuickInfo: null,
    _eventSource: null,
    _sseRetryTimer: null,
    _sseFailures: 0,
    _visibilityBound: false,

    async fetchInitialData() {
      try {
        const data = await publicApi.getSnapshot();
        this.applySnapshot(data);
        this.staleSince = null;
        this.lastUpdate = new Date();
        this.error = null;
        this.snapshotUnreachable = false;
        saveSnapshot(safeLocalStorage(), data);
        this.fetchTournamentQuickInfo();
        await this.fetchRanking?.();
        this.loading = false;
        this.applyStartPage?.();
      } catch (err) {
        this.snapshotUnreachable = true;
        // Offline, or the server is unreachable. Showing the last scores we had,
        // clearly marked with when they are from, beats showing an error page.
        const cached = loadSnapshot(safeLocalStorage());
        if (cached) {
          this.applySnapshot(cached);
          this.staleSince = new Date(cached.savedAt);
          this.error = null;
        } else {
          this.error = err.message;
        }
        await this.fetchRanking?.();
        this.loading = false;
        this.applyStartPage?.();
      }
    },

    applySnapshot(data) {
      const courts = data.courts || {};
      this.courts = courts;
      this.publicCourtIds = Object.keys(courts).reduce((acc, courtId) => {
        acc[String(courtId)] = true;
        return acc;
      }, {});
      this.tournamentName = data.tournament_name || null;
      this.tournamentSeries = Array.isArray(data.tournament_series) ? data.tournament_series : [];
      this.refreshCourtAnnouncements?.();
    },

    noActiveTournament() {
      return !this.loading && !this.error && !this.tournamentName;
    },

    staleTime() {
      if (!this.staleSince) return '';
      return this.staleSince.toLocaleTimeString(this.locale(), { hour: '2-digit', minute: '2-digit' });
    },

    staleBannerText() {
      const template = this.tr()?.pwa?.staleBanner || 'Brak sieci · dane z {time}';
      return template.replace('{time}', this.staleTime());
    },

    _bindVisibilityReconnect() {
      if (this._visibilityBound) return;
      this._visibilityBound = true;
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) return;
        this.error = null;
        this._sseFailures = 0;
        this.connectSSE();
        if (this.activeTab === 'live' && this.liveSubTab === 'scores') {
          this.fetchInitialData();
        }
      });
    },

    connectSSE() {
      this._bindVisibilityReconnect();
      if (this._sseRetryTimer) {
        clearTimeout(this._sseRetryTimer);
        this._sseRetryTimer = null;
      }
      if (this._eventSource) {
        this._eventSource.close();
        this._eventSource = null;
      }

      const eventSource = new EventSource('/api/stream');
      this._eventSource = eventSource;

      eventSource.addEventListener('court_update', (e) => {
        try {
          let data = JSON.parse(e.data);
          const courtId = String(data.court_id);
          if (!this.publicCourtIds[courtId]) return;
          const prev = this.courts[courtId];

          this._sseFailures = 0;
          this.error = null;
          // Live data is flowing again, so what is on screen is no longer stale.
          this.staleSince = null;

          if (prev?.watch_url && !data.watch_url) {
            data = { ...data, watch_url: prev.watch_url };
          }
          this.courts[courtId] = data;
          this.lastUpdate = new Date();
          if (prev?.match_status?.active && !data?.match_status?.active) {
            this.fetchHistory();
            if (this.liveSubTab === 'schedule') this.fetchSchedule();
            else this.refreshCourtNextSchedule();
          } else if (this.liveSubTab === 'schedule' || this.courtNextEnabled?.()) {
            // every point moves the court forecast a little; the schedule follows once a minute
            this.refreshScheduleQuietly();
          }
        } catch { /* ignore parse errors */ }
      });

      eventSource.onopen = () => {
        this._sseFailures = 0;
        this.error = null;
      };

      eventSource.onerror = () => {
        if (this._eventSource === eventSource) {
          eventSource.close();
          this._eventSource = null;
        }
        this._sseFailures += 1;
        const hidden = document.hidden;
        const retryMs = hidden ? 15000 : 5000;
        if (!hidden && this._sseFailures >= 3) {
          this.error = this.tr?.()?.connection?.lost || 'Połączenie przerwane';
        }
        this._sseRetryTimer = setTimeout(() => this.connectSSE(), retryMs);
      };
    },

    formatQuickInfoHtml(message) {
      return renderQuickInfoHtml(message);
    },

    async fetchTournamentQuickInfo(tournamentId = null) {
      try {
        const data = tournamentId
          ? await publicApi.getTournamentQuickInfo(tournamentId)
          : await publicApi.getActiveQuickInfo();
        this.tournamentQuickInfo = data?.message ? data : null;
      } catch {
        this.tournamentQuickInfo = null;
      }
    },
  };
}
