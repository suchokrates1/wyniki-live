import { countryName } from '../shared/plural.js';
import {
  categoryLabel,
  formatRankingNumber,
  movementAmount,
  movementKind,
  movementText,
  seasonValue,
} from './ranking.js';

/** What the ranking page says: numbers, dates and sentences in the page language. */
export function createRankingTexts() {
  return {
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
      return raw ? (this.rankingText().asOf || 'as of {date}').replace('{date}', this.rankingDate(raw)) : '';
    },

    rankingDate(raw) {
      const date = new Date(`${raw}T00:00:00`);
      if (Number.isNaN(date.getTime())) return String(raw || '');
      return date.toLocaleDateString(this.locale(), { year: 'numeric', month: 'long', day: 'numeric' });
    },

    rankingResultText(result) {
      const texts = this.rankingText();
      return [
        `${texts.resultPlace}: ${this.rankingNumber(result.place) ?? texts.noData}`,
        this.rankingDate(result.date),
        result.counted ? texts.countedYes : texts.countedNo,
      ].filter(Boolean).join(', ');
    },

    /** What the wide table shows in its own columns, said in the details of a narrow one. */
    rankingSeasonsText(row) {
      const texts = this.rankingText();
      const seasons = (this.ranking?.seasons || [])
        .map((year) => `${(texts.season || '{year}').replace('{year}', year)}: ${this.rankingSeasonCell(row, year)}`);
      return [...seasons, `${texts.counted}: ${this.rankingCountedText(row)}`].join('. ');
    },

    rankingDetailsLabel(row) {
      return (this.rankingText().details || 'Details: {name}').replace('{name}', row.name);
    },

    formatCountedHits(n) {
      const forms = this.rankingText().hitsForms || {};
      const form = forms[new Intl.PluralRules(this.locale()).select(n)] || forms.other || '{n}';
      return String(form).replace('{n}', this.rankingNumber(n) ?? String(n));
    },
  };
}
