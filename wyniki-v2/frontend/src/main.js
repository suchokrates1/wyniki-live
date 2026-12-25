import Alpine from 'alpinejs';
import { ignoreCancelledAlpineTransitions } from './shared/alpineTransitions.js';
import {
  describeSpeechSet as describeSpeechSetForScreenReader,
  describeSpeechSetSequence as describeSpeechSetSequenceForScreenReader,
  spokenScore as spokenScoreForScreenReader,
} from './a11y/scoreNarration.js';
import { initTabsA11y } from './a11y/tabs.js';
import { DEFAULT_LANGUAGE, isSupportedLanguage, LANGUAGE_LABELS, resolveLocale, SUPPORTED_LANGUAGES } from './i18n/locale.js';
import { applyTranslationPatches, lookupTranslation } from './i18n/runtime.js';
import { TRANSLATIONS, TRANSLATION_PATCHES } from './i18n/translations.js';
import { warnMissingTranslationKeys } from './i18n/validation.js';
import { createBracketView } from './modules/bracketView.js';
import { createBracketPanelView } from './modules/bracketPanel.js';
import { registerBracketPhases } from './modules/bracketPhases.js';
import { createProfilePanelView } from './modules/profilePanel.js';
import { createResultsPanelView } from './modules/resultsPanel.js';
import { createHistoryView } from './modules/historyView.js';
import { createLiveCourtView } from './modules/liveCourtView.js';
import { createCourtAnnouncementsView } from './modules/courtAnnouncements.js';
import { createLiveRuntimeView } from './modules/liveRuntimeView.js';
import { createPlayersView } from './modules/playersView.js';
import { registerPwaPush, registerPwaShell } from './modules/pwaShellView.js';
import { createScheduleView } from './modules/scheduleView.js';
import { createScheduleShiftView } from './modules/scheduleShiftView.js';
import { createCrossLinksView } from './modules/crossLinksView.js';
import { bindSubnavOverflow } from './modules/subnavOverflow.js';
import { createTournamentView } from './modules/tournamentsView.js';
import { createSeriesMarkView } from './modules/seriesMark.js';
import { createFinalPlacingsView } from './modules/finalPlacings.js';
import { createRankingView } from './modules/rankingView.js';
import { applyHashRoute, updateHashFromState } from './modules/routing.js';
import { formatTemplate as fmt } from './shared/text.js';
import { formatPlayerClassification } from './shared/categories.js';
import { isTeamDisplayName } from './shared/teamDisplay.js';
import { privacyHref } from './shared/privacyHref.js';
import { registerAnalyticsConsent } from './consent/banner.js';
import { mountPartials } from './shared/partials.js';
import { BRACKET_PARTIALS } from './partials/index.js';
import './styles/fonts.css';
import './main.css';
import './styles/mobile.css';
import './styles/bracket.css';
import './styles/profile.css';
import './styles/results.css';
import './styles/series-mark.css';
import './styles/ranking.css';

function codeToFlag(code) {
  if (!code || code.length < 2) return '';
  return 'https://flagcdn.com/w40/' + code.toLowerCase().slice(0, 2) + '.png';
}

applyTranslationPatches(TRANSLATIONS, TRANSLATION_PATCHES);

if (import.meta.env.DEV) {
  warnMissingTranslationKeys(TRANSLATIONS, SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE);
}

function getTranslation(lang) {
  return lookupTranslation(TRANSLATIONS, lang, DEFAULT_LANGUAGE);
}

/* ============================================================
   ALPINE.JS APP
   ============================================================ */
window.Alpine = Alpine;
registerAnalyticsConsent(Alpine);
registerPwaShell(Alpine);
registerPwaPush(Alpine);
registerBracketPhases(Alpine);

Alpine.data('tennisApp', () => ({
  lang: 'pl',
  supportedLanguages: SUPPORTED_LANGUAGES,
  languageLabels: LANGUAGE_LABELS,
  darkMode: false,
  ...createHistoryView(),
  ...createPlayersView(),
  ...createBracketView(),
  ...createBracketPanelView(),
  ...createProfilePanelView(),
  ...createResultsPanelView(),
  ...createLiveRuntimeView(),
  ...createLiveCourtView(),
  ...createCourtAnnouncementsView(),
  ...createScheduleView(),
  ...createScheduleShiftView(),
  ...createCrossLinksView(),
  ...createTournamentView(),
  ...createSeriesMarkView(),
  ...createFinalPlacingsView(),
  ...createRankingView(),
  activeTab: 'live',
  // Live sub-tab state
  liveSubTab: 'scores',

  _navigating: false,

  /** Stable x-for keys — Alpine crashes on reorder when :key is undefined. */
  forKey(...parts) {
    return parts.map((part, index) => (
      part == null || part === '' ? `_${index}` : String(part)
    )).join('|');
  },

  init() {
    // Restore language from URL param or localStorage
    const urlParams = new URLSearchParams(location.search);
    const urlLang = urlParams.get('lang');
    const urlTournamentId = urlParams.get('tournament_id') || urlParams.get('tid');
    this.privateTournamentAccessKey = urlParams.get('access_key') || urlParams.get('key') || '';
    this.simulationStage = urlParams.get('etap') || urlParams.get('stage') || '';
    if (urlLang && isSupportedLanguage(urlLang)) {
      this.lang = urlLang;
    } else {
      const savedLang = localStorage.getItem('lang');
      if (savedLang && isSupportedLanguage(savedLang)) this.lang = savedLang;
    }
    this.onLangChange();
    // Restore dark mode preference
    const savedTheme = localStorage.getItem('theme');
    if (savedTheme === 'dark' || (!savedTheme && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
      this.darkMode = true;
      document.documentElement.setAttribute('data-theme', 'dark');
    }
    this._applyHash();
    if (urlTournamentId && !location.hash) {
      this.activeTab = 'tournaments';
      this.selectedTournamentId = String(urlTournamentId);
      this.selectedPlayerId = null;
      this.historySubTab = 'bracket';
      this.onTournamentSelected();
      this._updateHash(true);
    }
    window.addEventListener('hashchange', () => this._applyHash());
    window.addEventListener('popstate', () => this._applyHash());
    this.connectSSE();
    this.fetchInitialData();
    this.fetchHistory();
    this.fetchTournaments();
    this.fetchAllPlayers();
    if (this.courtNextEnabled()) {
      this.refreshCourtNextSchedule();
      setInterval(() => this.refreshCourtNextSchedule(), 3 * 60 * 1000);
    }
  },

  /* --- Hash routing --- */
  _applyHash() {
    applyHashRoute(this);
  },

  async openMainTab(tab) {
    this.markVisitorChose?.();
    if (tab === 'live') {
      this.activeTab = 'live';
      this.liveSubTab = 'scores';
      this.selectedPlayerId = null;
      this.selectedTournamentId = '';
      await this.fetchInitialData();
    } else if (tab === 'tournaments') {
      this.activeTab = 'tournaments';
      this.selectedTournamentId = '';
      this.selectedPlayerId = null;
      await this.fetchTournaments();
    } else if (tab === 'ranking') {
      this.activeTab = 'ranking';
      this.selectedPlayerId = null;
      this.selectedTournamentId = '';
      this.rankingCategory = '';
      await this.fetchRanking();
    } else if (tab === 'players') {
      this.activeTab = 'players';
      this.selectedPlayerId = null;
      this.playerProfile = null;
      this._profileIsGlobal = false;
      this.playerSearch = '';
      this.playerGender = '';
      this.playerCountry = '';
      this.playerCategory = '';
      await this.fetchAllPlayers();
    }
    this._updateHash();
  },

  bindLiveSubnavOverflow(el) {
    bindSubnavOverflow(el);
  },

  async openLiveSubTab(subTab) {
    this.liveSubTab = subTab;
    if (subTab === 'bracket') await this.fetchBracket();
    else if (subTab === 'schedule') await this.fetchSchedule();
    else if (subTab === 'history') await this.fetchHistory();
    else await this.fetchInitialData();
    this._updateHash();
  },

  async selectLiveBracketCategory(categoryName) {
    this.bracketCategory = categoryName;
    await this.fetchBracket();
    this._updateHash(true);
  },

  _updateHash(replace = false) {
    updateHashFromState(this, replace);
  },

  /* --- Flag helper --- */
  codeToFlag(code) { return codeToFlag(code); },
  formatPlayerClassification(category) { return formatPlayerClassification(category); },

  /* --- Translation helpers --- */
  tr() { return getTranslation(this.lang); },
  uiText() {
    return { ...(TRANSLATIONS.pl.ui || {}), ...(this.tr().ui || {}) };
  },
  acc() {
    return { ...(TRANSLATIONS.pl.accessibility || {}), ...(this.tr().accessibility || {}) };
  },
  unknownCompetitorLabel(...names) {
    if (names.some((name) => isTeamDisplayName(name))) {
      return this.acc().unknownPair || this.acc().unknownPlayer || 'zawodnik nieustalony';
    }
    return this.acc().unknownPlayer || 'zawodnik nieustalony';
  },
  locale() {
    return resolveLocale(this.lang);
  },

  t(key, values = {}) {
    const tr = this.tr();
    const val = key.split('.').reduce((o, k) => o?.[k], tr);
    if (typeof val === 'string') return fmt(val, values);
    // Fallback for special keys
    if (key === 'setLabel') return fmt(this.acc().set || 'Set {number}', values);
    if (key === 'courtLabel') return fmt(tr.courtLabel || 'Kort {court}', values);
    if (key === 'navLabel') return tr.navLabel || 'Nawigacja';
    return '';
  },

  formatText(str, values = {}) {
    return fmt(str || '', values);
  },

  privacyHref(hash = '') {
    return privacyHref(this.lang, hash);
  },

  onLangChange() {
    document.documentElement.lang = this.tr().htmlLang || this.lang;
    document.title = this.publicPageTitle();
    const description = this.uiText().pageDescription;
    if (description) {
      document.querySelector('meta[name="description"]')?.setAttribute('content', description);
    }
    localStorage.setItem('lang', this.lang);
    // Update ?lang= URL parameter
    const url = new URL(location.href);
    url.searchParams.set('lang', this.lang);
    history.replaceState(null, '', url.toString());
  },

  /* --- Dark mode --- */
  toggleDarkMode() {
    this.darkMode = !this.darkMode;
    const theme = this.darkMode ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('theme', theme);
  },

  /* --- Live runtime methods are composed from modules/liveRuntimeView.js --- */

  /* --- Tournament view methods are composed from modules/tournamentsView.js --- */

  /* --- Bracket view methods are composed from modules/bracketView.js --- */

  spokenScore(left, right) {
    return spokenScoreForScreenReader(this.acc(), left, right);
  },

  describeSpeechSet(set, index = 0) {
    return describeSpeechSetForScreenReader(this.acc(), set, index);
  },

  describeSpeechSetSequence(sets = []) {
    return describeSpeechSetSequenceForScreenReader(this.acc(), sets);
  },

  describeBracketSetsForSpeech(sets = []) {
    return this.describeSpeechSetSequence((sets || []).map((set) => ({
      left: set?.g1 ?? 0,
      right: set?.g2 ?? 0,
      tb: set?.tb ?? null,
      stb: !!set?.stb,
    })));
  },

  describeHistorySetsForSpeech(match) {
    return this.describeSpeechSetSequence(this.getMatchSets(match).map((set) => ({
      left: set?.a ?? 0,
      right: set?.b ?? 0,
      tb: set?.tb ?? null,
      stb: !!set?.isSuperTB,
    })));
  },

  buildCompletedMatchAria({ intro = [], playerA, playerB, winnerName = '', scoreText = '', details = [] }) {
    const unknownCompetitor = this.unknownCompetitorLabel(playerA, playerB);
    const parts = [...intro.filter(Boolean)];
    parts.push(`${playerA || unknownCompetitor} ${this.acc().versus || 'kontra'} ${playerB || unknownCompetitor}`);
    if (winnerName) {
      parts.push(`${this.acc().winner || 'Zwyciezca'}: ${winnerName}`);
    }
    if (scoreText) {
      parts.push(`${this.acc().result || 'Wynik meczu'}: ${scoreText}`);
    }
    parts.push(...details.filter(Boolean));
    return parts.join('. ');
  },

  /* --- Schedule view methods are composed from modules/scheduleView.js --- */

  /* --- Players view methods are composed from modules/playersView.js --- */

  /* --- SSE and DOM animations are composed from modules/liveRuntimeView.js --- */

  /* --- Live court methods are composed from modules/liveCourtView.js --- */

  /* --- History view methods are composed from modules/historyView.js --- */
}));

ignoreCancelledAlpineTransitions();
mountPartials(document.body, BRACKET_PARTIALS);
Alpine.start();

// APG keyboard support (roving tabindex + arrow keys) for all [role=tablist].
initTabsA11y();

/** Keep native <select> filters clear of the fixed phone tab bar before the OS picker opens. */
function keepSelectClearOfTabBar(select) {
  if (!(select instanceof HTMLSelectElement)) return;
  if (!select.classList.contains('player-dropdown') && select.id !== 'langSelect') return;
  if (!window.matchMedia('(max-width: 640px)').matches) return;
  select.scrollIntoView({ block: 'center', inline: 'nearest' });
}

document.addEventListener('focusin', (event) => keepSelectClearOfTabBar(event.target), true);
document.addEventListener(
  'pointerdown',
  (event) => {
    const select = event.target instanceof Element ? event.target.closest('select') : null;
    keepSelectClearOfTabBar(select);
  },
  true,
);

if ('serviceWorker' in navigator) {
  const registerSiteSw = () => {
    navigator.serviceWorker.register('/site-sw.js').then((registration) => {
      // The update toast needs the registration, and it may mount either side
      // of this promise, so publish it both ways.
      window.__wynikiSwRegistration = registration;
      window.dispatchEvent(new CustomEvent('wyniki:sw-registered', { detail: registration }));
    }).catch(() => {});
  };
  if (document.readyState === 'complete') {
    registerSiteSw();
  } else {
    window.addEventListener('load', registerSiteSw);
  }
}
