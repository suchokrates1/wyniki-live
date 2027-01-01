import { focusWhenDrawn } from './focusWhenDrawn.js';
import { foldPlayerText } from './players.js';

/** Countries by their name in the page language, narrowed to those that contain the typed text. */
export function narrowCountries(options, query, locale) {
  const wanted = foldPlayerText(query).trim();
  return options
    .filter((option) => !wanted || foldPlayerText(option.name).includes(wanted))
    .sort((a, b) => a.name.localeCompare(b.name, locale));
}

/** Where each country list takes its countries from, keeps the choice, and whom it tells. */
const LISTS = {
  ranking: { choices: 'rankingCountryChoices', chosen: 'rankingCountry', changed: 'announceRankingHits' },
  players: { choices: 'playerCountryOptions', chosen: 'playerCountry', changed: 'onPlayerFilterChange' },
};

/** The country filter: a button that opens a list with a field on top. Focus stays in the field, arrows move in the list. */
export function createCountryFilters() {
  return {
    /** The state of one list, for the x-data of countryFilter.html. */
    countryFilter(kind) {
      return { countryKind: kind, countryOpen: false, countryQuery: '', countryActive: 0, countryHits: '' };
    },

    countryOptions() {
      const all = this[LISTS[this.countryKind].choices]().map((option) => ({ ...option, name: this.rankingCountryName(option.code) }));
      const found = narrowCountries(all, this.countryQuery, this.locale());
      if (this.countryQuery.trim()) return found;
      return [{ code: '', name: this.rankingText().allCountries || '' }, ...found];
    },

    countryChosen() {
      return this[LISTS[this.countryKind].chosen];
    },

    countryChosenName() {
      return this.countryChosen() ? this.rankingCountryName(this.countryChosen()) : this.rankingText().allCountries || '';
    },

    countryOptionId(option) {
      return `${this.countryKind}-country-${option?.code || 'all'}`;
    },

    countryActiveId() {
      const option = this.countryOpen ? this.countryOptions()[this.countryActive] : null;
      return option ? this.countryOptionId(option) : null;
    },

    openCountries() {
      this.countryQuery = '';
      this.countryHits = '';
      this.countryOpen = true;
      this.countryActive = Math.max(0, this.countryOptions().findIndex((option) => option.code === this.countryChosen()));
      focusWhenDrawn(() => (this.countryOpen ? document.getElementById(`${this.countryKind}-country-input`) : null), {
        preventScroll: true,
        onFocus: () => {
          document.getElementById(`${this.countryKind}-country-popup`)?.scrollIntoView({ block: 'nearest' });
          this.showActiveCountry();
        },
      });
    },

    closeCountries(returnFocus = false) {
      if (!this.countryOpen) return;
      this.countryOpen = false;
      if (returnFocus) document.getElementById(`${this.countryKind}-country-button`)?.focus();
    },

    narrowCountryList() {
      this.countryActive = 0;
      const found = this.countryOptions().length;
      this.countryHits = found ? this.formatCountedHits(found) : this.rankingText().countryNone;
    },

    moveCountry(step) {
      const count = this.countryOptions().length;
      if (!count) return;
      this.countryActive = (this.countryActive + step + count) % count;
      this.showActiveCountry();
    },

    showActiveCountry() {
      this.$nextTick(() => document.getElementById(this.countryActiveId())?.scrollIntoView({ block: 'nearest' }));
    },

    chooseCountry(option = this.countryOptions()[this.countryActive]) {
      if (!option) return;
      const list = LISTS[this.countryKind];
      this[list.chosen] = option.code;
      this.closeCountries(true);
      this[list.changed]();
    },
  };
}
