import { publicApi } from '../api/publicApi.js';
import { countryName } from '../shared/plural.js';
import { loadRanking, saveRanking } from './offlineRanking.js';
import {
  categoryLabel,
  findCategory,
  formatRankingNumber,
  movementAmount,
  movementKind,
  movementText,
  rankingCountryOptions,
  rankingHasData,
  searchRankingRows,
  seasonValue,
  topRows,
} from './ranking.js';
import { decideStartPage } from './startPage.js';

function safeLocalStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function createRankingView() {
  return {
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
    rankingPhone: false,
    rankingReturn: null,
    rankingTableRows: [],
    rankingTableKey: '',
    rankingTableCaption: '',
    startDecided: false,
    visitorChose: false,
    menuReady: false,
    _rankingSearchTimer: null,
    _rankingPhoneBound: false,

    rankingText() {
      return this.tr()?.ranking || {};
    },

    rankingCategoryLabel(category) {
      return categoryLabel(category, this.rankingText());
    },

    rankingNumber(value) {
      return formatRankingNumber(value, this.locale());
    },

    rankingSeasonCell(row, year) {
      const value = seasonValue(row, year);
      if (value == null || value === '') return this.rankingText().noData || 'no data';
      return this.rankingNumber(value);
    },

    rankingMoveKind(row) {
      return movementKind(row?.place, row?.previous_place);
    },

    rankingMoveAmount(row) {
      return movementAmount(row?.place, row?.previous_place);
    },

    rankingMoveText(row) {
      return movementText(this.lang, row?.place, row?.previous_place, this.rankingText());
    },

    rankingCountryName(code) {
      return countryName(this.lang, code);
    },

    rankingCountryChoices() {
      return rankingCountryOptions(this.ranking);
    },

    rankingOverviewCategories() {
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

    rankingSearchRows() {
      return searchRankingRows(this.ranking, {
        search: this.rankingSearch,
        country: this.rankingCountry,
      });
    },

    rankingCountedText(row) {
      const template = this.rankingText().countedOf || '{counted} of {played}';
      return template
        .replace('{counted}', this.rankingNumber(row?.tournaments_counted) ?? '')
        .replace('{played}', this.rankingNumber(row?.tournaments_played) ?? '');
    },

    rankingStaleText() {
      if (!this.rankingStaleSince) return '';
      const time = this.rankingStaleSince.toLocaleTimeString(this.locale(), { hour: '2-digit', minute: '2-digit' });
      const template = this.tr()?.pwa?.staleBanner || 'Brak sieci · dane z {time}';
      return template.replace('{time}', time);
    },

    rankingAsOfText() {
      const raw = this.ranking?.as_of;
      if (!raw) return '';
      const date = new Date(`${raw}T00:00:00`);
      const shown = Number.isNaN(date.getTime())
        ? raw
        : date.toLocaleDateString(this.locale(), { year: 'numeric', month: 'long', day: 'numeric' });
      return (this.rankingText().asOf || 'as of {date}').replace('{date}', shown);
    },

    rankingDetailsOpen(row) {
      return Boolean(this.rankingOpen[row?.global_player_id]);
    },

    rankingDetailColspan() {
      const seasons = this.rankingPhone ? 0 : (this.ranking?.seasons || []).length;
      const extra = this.rankingPhone ? 0 : 2;
      return 4 + seasons + extra;
    },

    prepareRankingTable(category, rows) {
      this.rankingTableRows = rows || [];
      this.rankingTableKey = category?.code || '';
      this.rankingTableCaption = `${this.rankingCategoryLabel(category)}, ${this.rankingAsOfText()}`;
    },

    toggleRankingDetails(row) {
      const id = row?.global_player_id;
      this.rankingOpen = { ...this.rankingOpen, [id]: !this.rankingOpen[id] };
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
      if (!back) return;
      this.rankingCategory = back.category || '';
      this.rankingSearch = back.search || '';
      this.rankingCountry = back.country || '';
      this.$nextTick?.(() => {
        const keyed = document.getElementById(`ranking-player-${back.tableKey || back.category || ''}-${back.playerId}`);
        const any = keyed || document.querySelector(`[id^="ranking-player-"][id$="-${back.playerId}"]`);
        any?.focus();
      });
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

    formatCountedHits(n) {
      const forms = this.rankingText().hitsForms || {};
      const form = forms[new Intl.PluralRules(this.locale()).select(n)] || forms.other || '{n}';
      return String(form).replace('{n}', this.rankingNumber(n) ?? String(n));
    },

    bindRankingPhone() {
      if (this._rankingPhoneBound || typeof window === 'undefined') return;
      this._rankingPhoneBound = true;
      const media = window.matchMedia('(max-width: 640px)');
      const apply = () => { this.rankingPhone = media.matches; };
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
