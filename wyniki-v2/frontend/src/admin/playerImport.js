import { adminFetch } from './auth.js';
import { planningDivisionKey as sharedPlanningDivisionKey } from '../shared/categories.js';
import {
  importPreviewOffersAi,
  mergeImportPreviewPlayers,
  nameLooksUnclear,
  skippedImportLinesText,
  snapshotImportPlayers,
} from '../shared/playerImportAi.js';

/** Importing a start list: the pasted text, the preview the office corrects, and the confirm. */

const EMPTY_PREVIEW = {
  players: [],
  count: 0,
  needs_attention_count: 0,
  ai_available: false,
  ai_offered: false,
  ai_error: '',
  skipped_lines: [],
};

export function createPlayerImportAdmin() {
  return {
    importText: '',
    importAiBusy: false,
    importAiStatus: '',
    importAiFailed: false,
    importPreviewSeq: 0,
    importPreviewBaseline: [],

    importPreview: { ...EMPTY_PREVIEW },

    importPreviewOffersAi() {
      return importPreviewOffersAi(this.importPreview);
    },

    importPreviewShowsAiButton() {
      return this.importPreviewOffersAi() || Boolean(this.importAiStatus);
    },

    importSkippedLinesText() {
      return skippedImportLinesText(this.importPreview.skipped_lines);
    },

    applyImportPreview(payload, { keepEdits = false } = {}) {
      const incoming = Array.isArray(payload.players) ? payload.players : [];
      const players = keepEdits
        ? mergeImportPreviewPlayers(this.importPreview.players, incoming, this.importPreviewBaseline)
        : incoming;
      this.importPreview = {
        players,
        count: players.length,
        needs_attention_count: Number(payload.needs_attention_count || 0),
        ai_available: Boolean(payload.ai_available),
        ai_offered: Boolean(payload.ai_offered),
        ai_error: String(payload.ai_error || ''),
        skipped_lines: Array.isArray(payload.skipped_lines) ? payload.skipped_lines : [],
      };
      if (!keepEdits) this.importPreviewBaseline = snapshotImportPlayers(players);
    },

    async importPlayers() {
      if (!this.selectedTournament || !this.importText.trim()) {
        this.showToast('Wprowadź dane graczy', 'warning');
        return;
      }

      try {
        const response = await adminFetch(`/admin/api/tournaments/${this.selectedTournament}/players/parse-import`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: this.importText }),
        });

        if (!response.ok) throw new Error('Failed to import players');

        this.importPreviewSeq += 1;
        this.importAiBusy = false; // Escape closes the dialog without closeImportPreview()
        this.importAiStatus = '';
        this.importAiFailed = false;
        this.applyImportPreview(await response.json());
        this.$nextTick(() => this.$refs.importPreviewModal?.showModal());
      } catch (err) {
        console.error('Failed to import players:', err);
        this.showToast('Błąd importu graczy', 'error');
      }
    },

    async improveImportWithAi() {
      if (!this.selectedTournament || !this.importText.trim() || this.importAiBusy) return;
      const seq = this.importPreviewSeq;
      this.importAiBusy = true;
      this.importAiFailed = false;
      this.importAiStatus = 'Trwa poprawianie niejasnych wierszy…';
      try {
        const response = await adminFetch(`/admin/api/tournaments/${this.selectedTournament}/players/parse-import`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            text: this.importText,
            use_ai: true,
            players: this.importPreview.players,
          }),
        });
        if (seq !== this.importPreviewSeq) return;
        if (!response.ok) throw new Error('Failed to improve import');
        const payload = await response.json();
        if (seq !== this.importPreviewSeq) return;
        if (payload.ai_error) {
          this.importAiFailed = true;
          this.importAiStatus = payload.ai_error;
          return;
        }
        this.applyImportPreview(payload, { keepEdits: true });
        if (Number(payload.ai_changed_count || 0) > 0) {
          this.importAiStatus = 'Poprawiono niejasne wiersze. Sprawdź podgląd przed zatwierdzeniem.';
        } else {
          this.importAiStatus = 'AI nie znalazło poprawek. Popraw te wiersze ręcznie.';
        }
      } catch (err) {
        if (seq !== this.importPreviewSeq) return;
        console.error('Failed to improve import players:', err);
        this.importAiFailed = true;
        this.importAiStatus = 'Nie udało się poprawić listy z pomocą AI. Podgląd lokalny został bez zmian.';
      } finally {
        if (seq === this.importPreviewSeq) this.importAiBusy = false;
      }
    },

    normalizeImportGender(value) {
      const raw = String(value || '').trim().toUpperCase();
      if (raw === 'K' || raw === 'M') return raw;
      return '';
    },

    normalizeImportCategory(value) {
      return String(value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    },

    normalizeImportCountry(value) {
      return String(value || '').toUpperCase().replace(/[^A-Z]/g, '').slice(0, 2);
    },

    importPreviewRowKey(player, index) {
      return `${player?.line_number || 'row'}-${player?.raw_line || ''}-${index}`;
    },

    importPreviewDisplayName(player) {
      return `${player?.first_name || ''} ${player?.last_name || ''}`.trim() || player?.name || '';
    },

    importStartGroup(player) {
      if (player?.start_group) return player.start_group;
      return sharedPlanningDivisionKey(
        player?.category || '',
        player?.gender || '',
        this.mixedBandsForTournament(this.selectedTournament),
      );
    },

    importPreviewSummary() {
      const grouped = new Map();
      for (const player of this.importPreview.players || []) {
        const startGroup = this.importStartGroup(player);
        if (!grouped.has(startGroup)) {
          grouped.set(startGroup, { start_group: startGroup, count: 0, players: [] });
        }
        const bucket = grouped.get(startGroup);
        bucket.count += 1;
        bucket.players.push(this.importPreviewDisplayName(player));
      }
      return [...grouped.values()].sort((left, right) => {
        if (left.start_group === 'NIEPRZYPISANI') return 1;
        if (right.start_group === 'NIEPRZYPISANI') return -1;
        return left.start_group.localeCompare(right.start_group, 'pl');
      });
    },

    importPreviewWarnings(player) {
      const warnings = [];
      const firstName = String(player?.first_name || '').trim();
      const lastName = String(player?.last_name || '').trim();
      const country = String(player?.country || '').trim().toUpperCase();

      if (!firstName && !lastName) warnings.push('Brak imienia i nazwiska');
      else if (!firstName || !lastName) warnings.push('Sprawdz podzial imienia i nazwiska');
      if (nameLooksUnclear(firstName, lastName, player?.name || '')) {
        warnings.push('Niepewne imie lub nazwisko - sprawdz znaki lub liczbe slow');
      }
      if (!this.normalizeImportCategory(player?.category || '')) warnings.push('Brak kategorii startowej');
      if (!this.normalizeImportGender(player?.gender || '')) warnings.push('Brak podzialu K/M');
      if (!country) warnings.push('Brak kraju');
      else if (this.normalizeImportCountry(country) !== country) warnings.push('Kraj powinien miec kod 2-literowy');
      return [...new Set(warnings)];
    },

    normalizeImportPreviewPlayer(player) {
      player.first_name = String(player?.first_name || '').trim();
      player.last_name = String(player?.last_name || '').trim();
      player.category = this.normalizeImportCategory(player?.category || '');
      player.gender = this.normalizeImportGender(player?.gender || '');
      player.country = this.normalizeImportCountry(player?.country || '');
    },

    removeImportPreviewPlayer(index) {
      this.importPreview.players.splice(index, 1);
    },

    closeImportPreview() {
      this.importPreviewSeq += 1;
      this.importAiBusy = false;
      this.$refs.importPreviewModal?.close();
    },

    async confirmImportPlayers() {
      if (!this.selectedTournament || !(this.importPreview.players || []).length) {
        this.showToast('Brak graczy do importu', 'warning');
        return;
      }

      try {
        const players = this.importPreview.players.map(player => {
          this.normalizeImportPreviewPlayer(player);
          return {
            name: this.importPreviewDisplayName(player),
            first_name: player.first_name || '',
            last_name: player.last_name || '',
            category: player.category || '',
            gender: player.gender || '',
            country: player.country || '',
          };
        });

        const response = await adminFetch(`/admin/api/tournaments/${this.selectedTournament}/players/bulk`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ players }),
        });

        if (!response.ok) throw new Error('Failed to import players');

        this.showToast(`Zaimportowano ${players.length} graczy`, 'success');
        this.importText = '';
        this.importPreview = { ...EMPTY_PREVIEW };
        this.importPreviewBaseline = [];
        this.importAiStatus = '';
        this.closeImportPreview();
        await this.loadPlayers(this.selectedTournament);
      } catch (err) {
        console.error('Failed to confirm import players:', err);
        this.showToast('Błąd importu graczy', 'error');
      }
    },
  };
}
