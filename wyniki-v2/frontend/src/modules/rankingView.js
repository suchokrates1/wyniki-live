import { publicApi } from '../api/publicApi.js';
import { loadRanking, saveRanking } from './offlineRanking.js';
import {
  categoryGroups,
  findCategory,
  rankingCountryOptions,
  rankingHasData,
  searchRankingCategories,
  searchRankingRows,
  topRows,
} from './ranking.js';
import { createCountryFilters } from './countryFilter.js';
import { focusWhenDrawn } from './focusWhenDrawn.js';
import { createRankingTexts } from './rankingTexts.js';
import { decideStartPage } from './startPage.js';

function safeLocalStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function movementAllowed() {
  return typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches);
}

export function createRankingView() {
  return {
    ...createRankingTexts(),
    ...createCountryFilters(),
    ranking: null,
    rankingLoading: false,
    rankingError: null,
    rankingStaleSince: null,
    hasRanking: false,
    rankingReady: false,
    rankingCategory: '',
    rankingSearch: '',
    rankingCountry: '',
    rankingSearchHits: '',
    rankingOpen: {},
    rankingFolding: {},
    rankingNarrow: false,
    rankingReturn: null,
    startDecided: false,
    visitorChose: false,
    menuReady: false,
    _rankingSearchTimer: null,
    _rankingPhoneBound: false,

    rankingCountryChoices() {
      return rankingCountryOptions(this.ranking);
    },

    /** The top of every category, or under the same headings everyone who matches the search. */
    rankingOverviewCategories() {
      if (this.rankingSearchActive()) return searchRankingCategories(this.ranking, this.rankingFilters());
      return (this.ranking?.categories || []).map((category) => ({
        ...category,
        top: topRows(category.rows, 10),
      }));
    },

    rankingFullCategory() {
      return findCategory(this.ranking, this.rankingCategory);
    },

    rankingSearchActive() {
      return Boolean(String(this.rankingSearch || '').trim() || this.rankingCountry);
    },

    rankingFilters() {
      return { search: this.rankingSearch, country: this.rankingCountry };
    },

    rankingSearchRows() {
      return searchRankingRows(this.ranking, this.rankingFilters());
    },

    rankingGroups() {
      return categoryGroups(this.ranking, this.rankingText());
    },

    rankingChosen(code) {
      return !this.rankingSearchActive() && (this.rankingFullCategory()?.code || '') === code;
    },

    rankingDetailsOpen(row) {
      return Boolean(this.rankingOpen[row?.global_player_id]);
    },

    rankingDetailColspan() {
      return this.rankingNarrow ? 4 : 6 + (this.ranking?.seasons || []).length;
    },

    toggleRankingDetails(row) {
      const id = row?.global_player_id;
      const closing = Boolean(this.rankingOpen[id]);
      this.rankingOpen = { ...this.rankingOpen, [id]: !closing };
      // the row stays, inert, until it has folded (.rk-closing in motion.css)
      if (!closing || !movementAllowed()) return;
      this.rankingFolding = { ...this.rankingFolding, [id]: true };
      setTimeout(() => { this.rankingFolding = { ...this.rankingFolding, [id]: false }; }, 180);
    },

    rankingPlayerHref(row) {
      return `#players/global/${row.global_player_id}`;
    },

    rememberRankingPlace(row, categoryCode = '') {
      this.rankingReturn = {
        category: this.rankingCategory,
        tableKey: categoryCode || this.rankingCategory || '',
        search: this.rankingSearch,
        country: this.rankingCountry,
        playerId: row?.global_player_id,
      };
    },

    restoreRankingPlace() {
      const back = this.rankingReturn;
      this.rankingReturn = null; // once: a later Back to another list must not land here
      if (!back || (back.category || '') !== (this.rankingCategory || '')) return;
      this.rankingSearch = back.search || '';
      this.rankingCountry = back.country || '';
      const id = `ranking-player-${back.tableKey || back.category || ''}-${back.playerId}`;
      focusWhenDrawn(() => document.getElementById(id) || document.querySelector(`[id^="ranking-player-"][id$="-${back.playerId}"]`));
    },

    /** The link that opens a full list disappears with the overview, so focus moves to the list's heading. */
    openRankingList(code) {
      this.chooseRankingCategory(code);
      this.$nextTick?.(() => document.getElementById('ranking-list-heading')?.focus());
    },

    chooseRankingCategory(code) {
      this.rankingSearch = '';
      this.rankingCountry = '';
      this.rankingSearchHits = '';
      this.rankingCategory = code || '';
      this.activeTab = 'ranking';
      this._updateHash();
    },

    onRankingSearchInput() {
      clearTimeout(this._rankingSearchTimer);
      this._rankingSearchTimer = setTimeout(() => this.announceRankingHits(), 400);
    },

    announceRankingHits() {
      if (!this.rankingSearchActive()) {
        this.rankingSearchHits = '';
        return;
      }
      this.rankingSearchHits = this.formatCountedHits(this.rankingSearchRows().length);
    },

    bindRankingPhone() {
      if (this._rankingPhoneBound || typeof window === 'undefined') return;
      this._rankingPhoneBound = true;
      const media = window.matchMedia('(max-width: 900px)');
      const apply = () => { this.rankingNarrow = media.matches; };
      apply();
      media.addEventListener?.('change', apply);
    },

    async fetchRanking() {
      this.rankingLoading = true;
      this.rankingError = null;
      try {
        const data = await publicApi.getRanking();
        const ranking = data && rankingHasData(data.ranking) ? data.ranking : null;
        this.ranking = ranking;
        this.hasRanking = Boolean(ranking);
        this.rankingStaleSince = null;
        if (ranking) saveRanking(safeLocalStorage(), ranking);
      } catch (err) {
        const cached = loadRanking(safeLocalStorage());
        if (cached) {
          this.ranking = cached.ranking;
          this.hasRanking = rankingHasData(cached.ranking);
          this.rankingStaleSince = new Date(cached.savedAt);
        } else {
          this.ranking = null;
          this.hasRanking = false;
          this.rankingError = err.message || 'error';
        }
      } finally {
        this.rankingLoading = false;
        this.rankingReady = true;
        this.menuReady = true;
        if (this.rankingCategory && !findCategory(this.ranking, this.rankingCategory)) {
          this.rankingCategory = '';
        }
        this.bindRankingPhone();
        this.applyStartPage();
      }
    },

    applyStartPage() {
      const tab = decideStartPage({
        hash: location.hash,
        firstDataArrived: !this.loading && this.rankingReady,
        visitorChose: this.visitorChose,
        alreadyDecided: this.startDecided,
        serverUnreachable: Boolean(this.snapshotUnreachable),
        hasActiveTournament: Boolean(this.tournamentName),
        hasRanking: this.hasRanking,
      });
      if (!tab) {
        if (!this.loading && this.rankingReady) this.startDecided = true;
        return;
      }
      this.startDecided = true;
      if (tab === 'live') return;
      this.activeTab = tab;
      if (tab === 'tournaments') this.fetchTournaments?.();
      this._updateHash(true);
    },

    markVisitorChose() {
      this.visitorChose = true;
    },
  };
}
