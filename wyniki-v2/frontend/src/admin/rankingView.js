/**
 * Turnieje → Ranking: the rules of a series, which tournaments count and with what tier,
 * a ranking worked out from the results, and publishing it on the page of the series.
 */
import { adminFetch } from './auth.js';
import { pluralPl } from './plural.js';
import {
  codeProblems, draftFromFile, draftToRules, emptyTier, ORDER_LABELS, placeList, ROUNDS, ruleMessage, rulePlace,
  rulesToDraft, sameRules, SOURCES, TIE_BREAKS, usesGroupPlace, YEARLY_LIMITS,
} from './rankingRules.js';
import { dateRange } from '../organizer/route.js';

const ERRORS = {
  'A date is required': 'Podaj datę rankingu.',
  'No rules': 'Najpierw zapisz zasady rankingu.',
  'Invalid rules': 'Zapisane zasady są niepoprawne. Popraw je i zapisz ponownie.',
  'The ranking has changed since the preview': 'Wyniki albo zasady zmieniły się od przeliczenia. Przelicz ranking jeszcze raz.',
  'The ranking is empty': 'Ranking jest pusty, więc nie ma czego opublikować.',
};
const SEX = { K: 'Kobiety', M: 'Mężczyźni' };

export const categoryName = (code) => `${SEX[String(code).slice(-1)] || ''} ${String(code).slice(0, -1)}`.trim();
const people = (count) => `${count} ${pluralPl(count, 'osoba', 'osoby', 'osób')}`;

/** What could not be scored, and what to do about it. */
export function problemText(problem) {
  const who = problem.player || 'Zawodnik bez nazwy';
  const where = `${problem.tournament}${problem.draw ? ` (${categoryName(problem.draw)})` : ''}`;
  return {
    duplicate: `${who}: dwa wyniki w jednej kategorii, ${where}. Żaden z nich nie jest pewny.`,
    unknown_tier: problem.value
      ? `${where}: ranga „${problem.value}” nie istnieje w zasadach. Wybierz inną w części Turnieje.`
      : `${where}: turniej nie ma rangi. Wybierz ją w części Turnieje.`,
    unknown_class: `${who}: nieznana kategoria wzroku „${problem.value}”.`,
    unknown_gender: `${who}: brak płci w bazie zawodników.`,
    no_source: `${who}, ${where}: zasady nie mówią, ile punktów dać za ten wynik.`,
    no_newest_category: `${who}: nie wiadomo, która kategoria jest najnowsza.`,
    no_date: `${where}: turniej nie ma daty.`,
    too_many_events: `Za dużo turniejów jednego kraju w roku (${String(problem.value || '').replace('>', 'przy limicie')}): ${problem.tournament}. Zostaw „Liczy się” tylko przy właściwych.`,
    no_host_country: `${where}: turniej nie ma kraju. Jego wyniki liczą się jak turniej we własnym kraju.`,
    no_player_country: `${who}, ${where}: brak kraju zawodnika. Wynik liczy się jak turniej we własnym kraju.`,
    not_linked: `${who}, ${where}: brak powiązania z bazą zawodników.`,
  }[problem.code] || `${who}, ${where}: nie udało się policzyć punktów.`;
}

export function moveText(row) {
  if (!row.previous_place) return 'nowy';
  const change = row.previous_place - row.place;
  if (!change) return 'bez zmian';
  return change > 0 ? `w górę o ${change}` : `w dół o ${-change}`;
}

export function today(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

const polishDate = (value) => String(value || '').slice(0, 10).split('-').reverse().join('.');

export function createRankingView() {
  return {
    rkSeriesId: '',
    rkData: null,
    rkDraft: null,
    rkSavedRules: null,
    rkAsOf: today(),
    rkSample: false,
    rkPreview: null,
    rkBusy: '',
    rkStatus: '',
    rkError: '',
    rkRuleProblems: [],
    rkRounds: ROUNDS,
    rkSources: SOURCES,
    rkTieBreaks: TIE_BREAKS,
    rkYearlyLimits: YEARLY_LIMITS,
    rkOrderLabels: ORDER_LABELS,
    rkCategoryName: categoryName,
    rkProblemText: problemText,
    rkMoveText: moveText,
    rkPeople: people,
    rkDate: polishDate,
    rkDates: dateRange,

    rkSeries() { return this.seriesList.find((item) => String(item.id) === String(this.rkSeriesId)) || null; },
    rkUsesGroup() { return usesGroupPlace(this.rkDraft); },
    rkPlaceCount(tier) {
      const count = placeList(tier.place).length;
      return count ? `${count} ${pluralPl(count, 'miejsce', 'miejsca', 'miejsc')}` : 'brak';
    },

    /** Shown first when its tab opens; the series list may still be on its way. */
    async openRanking() {
      if (!this.seriesList.length) await this.loadSeries();
      if (!this.rkSeries()) this.rkSeriesId = String(this.seriesList[0]?.id ?? '');
      if (this.rkSeriesId && !this.rkDirty()) await this.loadRanking();
    },

    async rkCall(path, method = 'GET', body) {
      const response = await adminFetch(`/admin/api/series/${this.rkSeriesId}/ranking${path}`, {
        method,
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw Object.assign(new Error(data.error || String(response.status)), { data });
      return data;
    },

    /** One action at a time; its message lands in one place that a screen reader follows. */
    async rkRun(name, status, action) {
      if (this.rkBusy) return;
      this.rkBusy = name;
      this.rkError = '';
      this.rkStatus = status;
      try {
        this.rkStatus = (await action()) || '';
      } catch (error) {
        this.rkStatus = '';
        this.rkError = ERRORS[error.message] || 'Nie udało się. Sprawdź połączenie i spróbuj ponownie.';
      } finally {
        this.rkBusy = '';
      }
    },

    async loadRanking() {
      const wanted = this.rkSeriesId;
      this.rkForget();
      this.rkRuleProblems = [];
      try {
        const data = await this.rkCall('');
        if (wanted !== this.rkSeriesId) return;
        this.rkData = data;
        this.rkUseRules(data.rules);
      } catch {
        this.rkData = null;
        this.rkError = 'Nie udało się wczytać rankingu. Odśwież stronę.';
      }
    },

    async changeRankingSeries(id) {
      if (this.rkDirty() && !window.confirm('Zasady mają niezapisane zmiany. Porzucić je?')) {
        this.$refs.rkSeries.value = this.rkSeriesId;
        return;
      }
      this.rkSeriesId = id;
      this.rkDraft = null;
      await this.loadRanking();
    },

    /** A preview of other settings is not a preview any more. */
    rkForget() {
      this.rkPreview = null;
      this.rkError = '';
      this.rkStatus = '';
    },

    rkUseRules(rules) {
      this.rkDraft = rulesToDraft(rules);
      this.rkSavedRules = draftToRules(this.rkDraft);
    },
    rkDirty() { return Boolean(this.rkDraft) && !sameRules(draftToRules(this.rkDraft), this.rkSavedRules); },

    rkRulesState() {
      if (this.rkDirty()) return { text: 'niezapisane zmiany', tone: 'warn' };
      if (!this.rkData?.rules) return { text: 'jeszcze nie zapisane', tone: 'warn' };
      return { text: `zapisane ${polishDate(this.rkData.rules_saved_at)}`, tone: 'ok' };
    },

    async rkFocus(id) {
      await this.$nextTick();
      const field = document.getElementById(id);
      for (let box = field?.closest('details'); box; box = box.parentElement.closest('details')) box.open = true;
      field?.focus();
    },

    addRankingTier() {
      const tier = emptyTier();
      this.rkDraft.tiers.push(tier);
      this.rkFocus(`rk-tier-${tier.key}-label`);
    },

    removeRankingTier(tier) {
      const used = this.rkData.tournaments.filter((row) => row.tier === tier.code.trim()).length;
      const warning = used ? ` Ma ją ${used} ${pluralPl(used, 'turniej', 'turnieje', 'turniejów')} tej serii.` : '';
      if (!window.confirm(`Usunąć rangę „${tier.label || tier.code || 'bez nazwy'}”?${warning}`)) return;
      this.rkDraft.tiers = this.rkDraft.tiers.filter((item) => item.key !== tier.key);
      this.rkFocus('rk-add-tier');
    },

    async importRankingRules(event) {
      const file = event.target.files?.[0];
      if (!file) return;
      const draft = draftFromFile(await file.text());
      event.target.value = '';
      this.rkRuleProblems = [];
      if (!draft) {
        this.rkRuleProblems = [{ label: 'Plik', message: 'to nie jest plik zasad albo ma pola, których formularz nie zna', field: 'rk-import' }];
        this.rkFocus('rk-rule-problems');
        return;
      }
      this.rkDraft = draft;
      this.showToast('Zasady wczytane z pliku. Sprawdź je i zapisz.', 'success');
    },

    exportRankingRules() {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([JSON.stringify(this.rkSavedRules, null, 2)], { type: 'application/json' }));
      link.download = `${this.rkSeries()?.slug || 'seria'}-zasady-rankingu.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    },

    async saveRankingRules() {
      if (this.rkBusy) return;
      this.rkForget();
      this.rkRuleProblems = codeProblems(this.rkDraft.tiers);
      if (!this.rkRuleProblems.length) {
        await this.rkRun('rules', 'Zapisuję zasady…', async () => {
          try {
            const saved = await this.rkCall('/rules', 'PUT', { rules: draftToRules(this.rkDraft) });
            Object.assign(this.rkData, saved);
            this.rkUseRules(saved.rules);
          } catch (error) {
            if (!error.data?.problems) throw error;
            this.rkRuleProblems = error.data.problems
              .map((item) => ({ ...rulePlace(item.path, this.rkDraft.tiers), message: ruleMessage(item.message) }));
            return '';
          }
          this.showToast('Zasady zapisane', 'success');
          return 'Zasady zapisane.';
        });
      }
      if (this.rkRuleProblems.length) this.rkFocus('rk-rule-problems');
    },

    /** The saved tiers, and the one the tournament has even if the rules lost it. */
    rkTierOptions(current) {
      const tiers = rulesToDraft(this.rkData?.rules).tiers.map((tier) => ({ value: tier.code, label: tier.label }));
      const lost = current && !tiers.some((tier) => tier.value === current);
      return [{ value: '', label: 'bez rangi' }, ...tiers, ...(lost ? [{ value: current, label: `${current} (nie ma w zasadach)` }] : [])];
    },

    async setRankingTournament(row, change) {
      this.rkForget();
      try {
        const response = await adminFetch(`/admin/api/series/${this.rkSeriesId}/tournaments/${row.id}`, {
          method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(change),
        });
        if (!response.ok) throw new Error(String(response.status));
        this.showToast(`Zapisane: ${row.name}`, 'success');
        this.loadSeries();
      } catch {
        this.rkError = `Nie udało się zapisać turnieju ${row.name}. Spróbuj ponownie.`;
      }
      this.rkData.tournaments = (await this.rkCall('').catch(() => this.rkData)).tournaments;
    },

    async previewRanking() {
      this.rkForget();
      if (this.rkDirty()) {
        this.rkError = 'Zasady mają niezapisane zmiany. Zapisz je, zanim przeliczysz ranking.';
        return;
      }
      await this.rkRun('preview', 'Przeliczam ranking…', async () => {
        this.rkPreview = await this.rkCall('/preview', 'POST', { as_of: this.rkAsOf, is_sample: this.rkSample });
        const count = this.rkPreview.problems.length;
        return `Przeliczone, jeszcze nieopublikowane. ${count ? `Do sprawdzenia: ${count}.` : 'Bez uwag.'}`;
      });
      if (this.rkPreview) this.rkFocus('rk-preview-title');
    },

    rkFilled() { return (this.rkPreview?.categories || []).filter((item) => item.rows.length); },

    async publishRanking() {
      const { as_of: asOf, is_sample: isSample, fingerprint } = this.rkPreview;
      const kind = isSample ? 'przykładowy ranking' : 'ranking';
      if (!window.confirm(`Opublikować ${kind} na ${polishDate(asOf)}? Od razu będzie widoczny na stronie serii.`)) return;
      await this.rkRun('publish', 'Publikuję ranking…', async () => {
        const done = await this.rkCall('/publish', 'POST', { as_of: asOf, is_sample: isSample, fingerprint });
        this.rkData.publications = done.publications;
        this.rkPreview = null;
        this.showToast('Ranking opublikowany', 'success');
        return `Ranking na ${polishDate(asOf)} jest opublikowany.`;
      });
      this.rkFocus('rk-calc-title');
    },

    async withdrawRanking(item, index) {
      const after = index ? '' : this.rkData.publications.length > 1
        ? ' Na stronie serii pokaże się poprzedni.' : ' Na stronie serii nie będzie rankingu.';
      if (!window.confirm(`Usunąć ranking na ${polishDate(item.as_of)}? Tego nie można cofnąć.${after}`)) return;
      await this.rkRun('withdraw', 'Usuwam ranking…', async () => {
        this.rkData.publications = (await this.rkCall(`/publications/${item.id}`, 'DELETE')).publications;
        return `Ranking na ${polishDate(item.as_of)} jest usunięty.`;
      });
      this.rkFocus('rk-history-title');
    },
  };
}
