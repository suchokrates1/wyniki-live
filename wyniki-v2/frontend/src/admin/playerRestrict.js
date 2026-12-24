/** Dialog: restrict a global player's birth date, photo, country or public profile. */

import { adminFetch } from './auth.js';

const FOCUSABLE = 'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])';

export function restrictionNotes(player = {}) {
  const flags = player.restrictions || {};
  const notes = [];
  if (flags.birth_date) notes.push('data urodzenia ograniczona');
  if (flags.photo) notes.push('zdjęcie ograniczone');
  if (flags.country) notes.push('kraj ograniczony');
  if (flags.profile_hidden) notes.push('profil publiczny ukryty');
  return notes.join(', ');
}

export function defaultRestrictDraft(state = {}) {
  const flags = state.flags || {};
  // A first restriction starts with the usual choice. Later the dialog shows what is stored.
  const stored = Object.values(flags).some(Boolean);
  return {
    birth_date: stored ? !!flags.birth_date : true,
    photo: stored ? !!flags.photo : true,
    country: !!flags.country,
    profile_hidden: !!flags.profile_hidden,
  };
}

export function createPlayerRestrictAdmin() {
  return {
    playerRestrictOpen: false,
    playerRestrictId: null,
    playerRestrictName: '',
    playerRestrictDraft: { birth_date: true, photo: true, country: false, profile_hidden: false },
    playerRestrictError: '',
    playerRestrictBusy: false,
    playerRestrictReady: false,
    playerRestrictLive: '',
    playerRestrictReturnFocus: null,

    async openPlayerRestrict(player, event) {
      this.playerRestrictReturnFocus = event?.currentTarget || document.activeElement;
      this.playerRestrictId = player.id;
      this.playerRestrictName = `${player.first_name || ''} ${player.last_name || ''}`.trim();
      this.playerRestrictError = '';
      this.playerRestrictLive = '';
      this.playerRestrictBusy = true;
      this.playerRestrictReady = false;
      this.playerRestrictOpen = true;
      try {
        const response = await adminFetch(`/admin/api/global-players/${player.id}/restrictions`);
        const state = await response.json();
        if (!response.ok) throw new Error(state.error || 'Nie udało się wczytać ograniczeń');
        this.playerRestrictDraft = defaultRestrictDraft(state);
        this.playerRestrictReady = true;
      } catch (err) {
        this.playerRestrictError = err.message || 'Nie udało się wczytać ograniczeń';
      } finally {
        this.playerRestrictBusy = false;
        this.$nextTick(() => this._focusRestrictDialog());
      }
    },

    closePlayerRestrict() {
      this.playerRestrictOpen = false;
      this.playerRestrictError = '';
      const back = this.playerRestrictReturnFocus;
      this.playerRestrictReturnFocus = null;
      this.$nextTick(() => back?.focus?.());
    },

    restrictDialogKey(event) {
      if (!this.playerRestrictOpen) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        this.closePlayerRestrict();
        return;
      }
      if (event.key !== 'Tab') return;
      const root = document.getElementById('adm-player-restrict-dialog');
      if (!root) return;
      const nodes = [...root.querySelectorAll(FOCUSABLE)].filter((el) => !el.disabled && el.offsetParent !== null);
      if (!nodes.length) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    },

    _focusRestrictDialog() {
      const root = document.getElementById('adm-player-restrict-dialog');
      const first = root?.querySelector('input, button');
      first?.focus();
    },

    async savePlayerRestrict() {
      if (!this.playerRestrictId || !this.playerRestrictReady) return;
      this.playerRestrictBusy = true;
      this.playerRestrictError = '';
      try {
        const response = await adminFetch(`/admin/api/global-players/${this.playerRestrictId}/restrictions`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.playerRestrictDraft),
        });
        const body = await response.json();
        if (!response.ok) throw new Error(body.error || 'Nie udało się zapisać ograniczeń');
        const extra = body.photo_delete_error ? ` ${body.photo_delete_error}` : '';
        this.playerRestrictLive = `Zapisano ograniczenia dla ${this.playerRestrictName}.${extra}`;
        await this.loadGlobalPlayers();
        this.closePlayerRestrict();
      } catch (err) {
        this.playerRestrictError = err.message || 'Nie udało się zapisać ograniczeń';
        this.playerRestrictLive = this.playerRestrictError;
      } finally {
        this.playerRestrictBusy = false;
      }
    },
  };
}
