import { foldPlayerText } from './players.js';

/** Countries by their name in the page language, narrowed to those that contain the typed text. */
export function narrowCountries(options, query, locale) {
  const wanted = foldPlayerText(query).trim();
  return options
    .filter((option) => !wanted || foldPlayerText(option.name).includes(wanted))
    .sort((a, b) => a.name.localeCompare(b.name, locale));
}

/** The country filter: a button that opens a list with a field on top. Focus stays in the field, arrows move in the list. */
export function createRankingCountries() {
  return {
    countryOpen: false,
    countryQuery: '',
    countryActive: 0,
    countryHits: '',

    countryOptions() {
      const all = this.rankingCountryChoices().map((option) => ({ ...option, name: this.rankingCountryName(option.code) }));
      const found = narrowCountries(all, this.countryQuery, this.locale());
      if (this.countryQuery.trim()) return found;
      return [{ code: '', name: this.rankingText().allCountries || '' }, ...found];
    },

    countryChosenName() {
      return this.rankingCountry ? this.rankingCountryName(this.rankingCountry) : this.rankingText().allCountries || '';
    },

    countryOptionId(option) {
      return `ranking-country-${option?.code || 'all'}`;
    },

    countryActiveId() {
      const option = this.countryOpen ? this.countryOptions()[this.countryActive] : null;
      return option ? this.countryOptionId(option) : null;
    },

    openCountries() {
      this.countryQuery = '';
      this.countryHits = '';
      this.countryOpen = true;
      this.countryActive = Math.max(0, this.countryOptions().findIndex((option) => option.code === this.rankingCountry));
      this.$nextTick(() => {
        document.getElementById('ranking-country-input')?.focus();
        this.showActiveCountry();
      });
    },

    closeCountries(returnFocus = false) {
      if (!this.countryOpen) return;
      this.countryOpen = false;
      if (returnFocus) document.getElementById('ranking-country-button')?.focus();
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
      this.rankingCountry = option.code;
      this.closeCountries(true);
      this.announceRankingHits();
    },
  };
}
