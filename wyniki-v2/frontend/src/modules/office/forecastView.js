/**
 * What the measured matches say, for the office only: a slot length per category
 * band, each fixture's likely duration (from the players' history - never shown to
 * players) and where today's court forecast puts its start.
 */
export function createOfficeForecastView() {
  return {
    autoSuggestedSlots: {},

    /** Slot length the measured matches suggest for this category's band, or 0 when it matches already. */
    autoSuggestedCategoryMinutes(cat) {
      const band = this.autoCategoryBand(cat);
      const suggested = Number(this.autoSuggestedSlots?.[band] || 0);
      if (!suggested || cat?.is_doubles) return 0;
      return suggested === this.autoCategoryMinutes(cat) ? 0 : suggested;
    },

    /** Office-only: how long this fixture is likely to take, from the players' history. */
    planningPredictedLabel(entry) {
      const minutes = Number(entry?.predicted_minutes || 0);
      return minutes ? this.ot('planning.predictedDurationValue').replace('{minutes}', String(minutes)) : '';
    },

    /** Office-only: where today's court forecast puts the start, raw (no 15-minute threshold). */
    planningForecastLabel(entry) {
      if (!entry?.forecast_time || entry.forecast_shift == null) return '';
      const shift = Math.round(Number(entry.forecast_shift) || 0);
      const sign = shift > 0 ? '+' : (shift < 0 ? '−' : '±');
      return `${entry.forecast_time} (${sign}${Math.abs(shift)} min)`;
    },
  };
}
