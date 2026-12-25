/**
 * Turnieje → Serie i konta: a series (a tour such as TWT), the people who run it, and the
 * tournaments it ranks with their tier. People get an invitation link to set a password;
 * when no mail goes out the link is shown here to pass on by hand.
 */
import { adminFetch } from './auth.js';
import { LANGUAGES } from '../organizer/i18n/index.js';
import { LOGO_VARIANTS } from '../shared/seriesLogo.js';
import { TIERS, dateRange, tierLabel } from '../organizer/route.js';

const SERIES_ERRORS = {
  'A valid e-mail is required': 'Podaj poprawny adres e-mail.',
  'PNG, JPEG or WebP only': 'Logo: tylko PNG, JPEG albo WebP.',
  'File too large': 'Plik większy niż 2 MB.',
  'Invalid host': 'To nie jest poprawna domena.',
  'Host is the main site': 'Ta domena należy do strony głównej.',
  'Host already used': 'Ta domena jest już przypisana do innej serii.',
  'PNG only': 'Ikona: tylko PNG.',
  'Icon must be square': 'Ikona musi być kwadratowa.',
  'Icon must be at least 512x512': 'Ikona musi mieć co najmniej 512×512 pikseli.',
  'short_name is too long': 'Krótka nazwa jest za długa.',
  'tagline is too long': 'Opis strony jest za długi.',
  'color_light must be #rrggbb': 'Kolor jasnego motywu: podaj #rrggbb.',
  'color_dark must be #rrggbb': 'Kolor ciemnego motywu: podaj #rrggbb.',
  'color_header must be #rrggbb': 'Kolor nagłówka: podaj #rrggbb.',
  'color_light fails WCAG AA 4.5:1 against the text on it': 'Kolor jasnego motywu: za słaby kontrast z tekstem na nim.',
  'color_light fails WCAG AA 4.5:1 as text on the page background': 'Kolor jasnego motywu: za słaby kontrast z tłem strony.',
  'color_light fails WCAG AA 4.5:1 as text on the card background': 'Kolor jasnego motywu: za słaby kontrast z tłem karty.',
  'color_light fails WCAG AA 4.5:1 as text on the accent wash over the page': 'Kolor jasnego motywu: za słaby kontrast z własnym tłem na stronie.',
  'color_light fails WCAG AA 4.5:1 as text on the accent wash over the card': 'Kolor jasnego motywu: za słaby kontrast z własnym tłem na karcie.',
  'color_dark fails WCAG AA 4.5:1 against the text on it': 'Kolor ciemnego motywu: za słaby kontrast z tekstem na nim.',
  'color_dark fails WCAG AA 4.5:1 as text on the page background': 'Kolor ciemnego motywu: za słaby kontrast z tłem strony.',
  'color_dark fails WCAG AA 4.5:1 as text on the card background': 'Kolor ciemnego motywu: za słaby kontrast z tłem karty.',
  'color_dark fails WCAG AA 4.5:1 as text on the accent wash over the page': 'Kolor ciemnego motywu: za słaby kontrast z własnym tłem na stronie.',
  'color_dark fails WCAG AA 4.5:1 as text on the accent wash over the card': 'Kolor ciemnego motywu: za słaby kontrast z własnym tłem na karcie.',
  'color_header fails WCAG AA 4.5:1 against the text on it': 'Kolor nagłówka: za słaby kontrast z tekstem na nim.',
};

export const ROLE_OPTIONS = [
  { value: 'owner', label: 'właściciel' },
  { value: 'editor', label: 'edytor' },
  { value: 'local', label: 'organizator turnieju' },
];

export function memberStatus(member) {
  if (member.disabled) return { text: 'wyłączone', tone: 'warn' };
  if (!member.has_password) return { text: 'czeka na ustawienie hasła', tone: '' };
  return { text: 'aktywne', tone: 'ok' };
}

/** Tournaments not yet in the series, newest first, for the "add" list. */
export function attachableTournaments(all, series) {
  const taken = new Set((series?.tournaments || []).map((row) => row.id));
  return [...(all || [])]
    .filter((row) => !taken.has(row.id))
    .sort((a, b) => String(b.start_date || '').localeCompare(String(a.start_date || '')));
}

const emptyDraft = () => ({ name: '', website: '', valid_until: '', max_tournaments_per_year: 0, max_courts: 0 });

export function createSeriesView() {
  return {
    seriesList: [],
    seriesDraft: emptyDraft(),
    seriesMemberDraft: {},
    seriesAttachDraft: {},
    seriesInvite: null,
    seriesError: '',
    seriesContact: '',
    // rules of a series may name other tiers; the one a tournament has is always listed
    seriesTiers(current = '') {
      const codes = current && !TIERS.includes(current) ? [current, ...TIERS] : TIERS;
      return [{ value: '', label: 'bez rangi' }, ...codes.map((tier) => ({ value: tier, label: tierLabel(tier) }))];
    },
    seriesRoles() { return ROLE_OPTIONS; },
    seriesLanguages() { return LANGUAGES; },
    seriesMemberStatus: memberStatus,
    seriesTierLabel: tierLabel,
    seriesDates: dateRange,

    seriesAttachable(item) {
      return attachableTournaments(this.tournaments, item);
    },

    memberDraft(item) {
      if (!this.seriesMemberDraft[item.id]) this.seriesMemberDraft[item.id] = { email: '', name: '', role: 'editor', language: 'en' };
      return this.seriesMemberDraft[item.id];
    },

    attachDraft(item) {
      if (!this.seriesAttachDraft[item.id]) this.seriesAttachDraft[item.id] = { tournament_id: '', tier: '' };
      return this.seriesAttachDraft[item.id];
    },

    async _seriesCall(url, method = 'GET', body) {
      this.seriesError = '';
      const form = body instanceof FormData;
      const response = await adminFetch(url, {
        method,
        headers: body && !form ? { 'Content-Type': 'application/json' } : undefined,
        body: body && !form ? JSON.stringify(body) : body,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        this.seriesError = SERIES_ERRORS[data.error] || 'Nie udało się zapisać zmian. Spróbuj ponownie.';
        throw new Error(data.error || String(response.status));
      }
      return data;
    },

    async loadSeries() {
      try {
        this.seriesList = await this._seriesCall('/admin/api/series');
        this.seriesContact = (await this._seriesCall('/admin/api/series/settings')).contact_email;
      } catch (err) {
        console.error('Failed to load series:', err);
      }
    },

    async saveSeriesContact() {
      try {
        this.seriesContact = (await this._seriesCall('/admin/api/series/settings', 'PUT', { contact_email: this.seriesContact })).contact_email;
        this.showToast('Adres zapisany', 'success');
      } catch { /* message shown */ }
    },

    async createSeries() {
      if (!this.seriesDraft.name.trim()) {
        this.seriesError = 'Podaj nazwę serii.';
        return;
      }
      try {
        await this._seriesCall('/admin/api/series', 'POST', this.seriesDraft);
        this.seriesDraft = emptyDraft();
        this.showToast('Seria dodana', 'success');
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async saveSeries(item) {
      try {
        await this._seriesCall(`/admin/api/series/${item.id}`, 'PATCH', {
          name: item.name, website: item.website, valid_until: item.valid_until,
          max_tournaments_per_year: item.max_tournaments_per_year, max_courts: item.max_courts,
          host: item.host, short_name: item.short_name, tagline: item.tagline,
          color_light: item.color_light, color_dark: item.color_dark, color_header: item.color_header,
        });
        this.showToast('Seria zapisana', 'success');
      } catch { /* message shown */ }
    },

    seriesLogoVariants() { return LOGO_VARIANTS; },

    async uploadSeriesLogo(item, event, v = LOGO_VARIANTS[0]) {
      const file = event.target.files?.[0];
      if (!file) return;
      const body = new FormData();
      body.append('logo', file);
      try {
        Object.assign(item, await this._seriesCall(`/admin/api/series/${item.id}/logo${v.variant ? `?variant=${v.variant}` : ''}`, 'POST', body));
        this.showToast('Logo zapisane', 'success');
      } catch { /* message shown */ }
      event.target.value = '';
    },

    async removeSeriesLogo(item, v = LOGO_VARIANTS[0]) {
      try {
        Object.assign(item, await this._seriesCall(`/admin/api/series/${item.id}/logo${v.variant ? `?variant=${v.variant}` : ''}`, 'DELETE'));
      } catch { /* message shown */ }
    },

    seriesSiteHref(item) {
      return item?.host ? `https://${item.host}` : '';
    },

    seriesColourPreview(value) {
      return /^#[0-9a-fA-F]{6}$/.test(String(value || '').trim()) ? String(value).trim() : 'transparent';
    },

    async uploadSeriesIcon(item, event) {
      const file = event.target.files?.[0];
      if (!file) return;
      const body = new FormData();
      body.append('icon', file);
      try {
        Object.assign(item, await this._seriesCall(`/admin/api/series/${item.id}/icon`, 'POST', body));
        this.showToast('Ikona zapisana', 'success');
      } catch { /* message shown */ }
      event.target.value = '';
    },

    async removeSeriesIcon(item) {
      try {
        Object.assign(item, await this._seriesCall(`/admin/api/series/${item.id}/icon`, 'DELETE'));
      } catch { /* message shown */ }
    },

    async deleteSeries(item) {
      if (!window.confirm(`Usunąć serię „${item.name}”? Turnieje zostają, znika tylko przypisanie i dostęp osób.`)) return;
      try {
        await this._seriesCall(`/admin/api/series/${item.id}`, 'DELETE');
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async addSeriesMember(item) {
      const draft = this.memberDraft(item);
      try {
        this.seriesInvite = { seriesId: item.id, ...(await this._seriesCall(`/admin/api/series/${item.id}/members`, 'POST', draft)) };
        this.seriesMemberDraft[item.id] = { email: '', name: '', role: 'editor', language: 'en' };
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async reinviteSeriesMember(item, member) {
      try {
        this.seriesInvite = { seriesId: item.id, ...(await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}/invite`, 'POST')) };
      } catch { /* message shown */ }
    },

    async toggleSeriesMember(item, member) {
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}`, 'PATCH', { disabled: !member.disabled });
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async setSeriesMemberLanguage(item, member, language) {
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}`, 'PATCH', { language });
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    /** A tournament organizer's tournaments (the API lists them as "5,6"). */
    seriesMemberGranted(member) {
      return String(member.granted || '').split(',').filter(Boolean).map(Number);
    },

    async toggleSeriesGrant(item, member, tournamentId, on) {
      const ids = this.seriesMemberGranted(member).filter((id) => id !== tournamentId);
      if (on) ids.push(tournamentId);
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}`, 'PATCH', { tournament_ids: ids });
        member.granted = ids.join(',');
      } catch { /* message shown */ }
    },

    async setSeriesMemberRole(item, member, role) {
      try {
        const updated = await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}`, 'PATCH', { role });
        if (Array.isArray(updated.members)) item.members = updated.members;
      } catch { /* message shown */ }
    },

    async removeSeriesMember(item, member) {
      if (!window.confirm(`Odebrać ${member.email} dostęp do serii „${item.name}”?`)) return;
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/members/${member.id}`, 'DELETE');
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async attachSeriesTournament(item) {
      const draft = this.attachDraft(item);
      if (!draft.tournament_id) {
        this.seriesError = 'Wybierz turniej.';
        return;
      }
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/tournaments/${draft.tournament_id}`, 'PUT', { tier: draft.tier });
        this.seriesAttachDraft[item.id] = { tournament_id: '', tier: '' };
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async setSeriesTier(item, row, tier) {
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/tournaments/${row.id}`, 'PUT', { tier });
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async detachSeriesTournament(item, row) {
      try {
        await this._seriesCall(`/admin/api/series/${item.id}/tournaments/${row.id}`, 'DELETE');
        await this.loadSeries();
      } catch { /* message shown */ }
    },

    async copySeriesInvite() {
      try {
        await navigator.clipboard.writeText(this.seriesInvite.invite_url);
        this.showToast('Link skopiowany', 'success');
      } catch {
        this.showToast('Zaznacz link i skopiuj ręcznie', 'warning');
      }
    },
  };
}
