import { publicApi } from '../api/publicApi.js';
import { profileHref } from './bracketCards.js';
import { indexFromPlayerList, liveCourtHref, mergePlayerIndex, scheduleMatchLink, sidePeople } from './crossLinks.js';
import { shortDisplayedName } from '../shared/labelDisplay.js';
import { splitTeamDisplayName } from '../shared/teamDisplay.js';

const REVEAL_TRIES = 40;
const REVEAL_STEP_MS = 150;

/**
 * Links between the views: names to profiles in the schedule, on the courts and in the
 * results; a match being played to its court; a finished one to its result.
 *
 * The schedule cards and the scoreboards are drawn for the eye and hidden from screen
 * readers, which hear one sentence instead. So the names drawn there are links for a
 * mouse or a finger only (out of the tab order), and the same links follow the sentence
 * for screen readers and the keyboard.
 */
export function createCrossLinksView() {
  return {
    playerDirectory: null,
    tournamentPlayerDirectory: null,
    _directoryRequested: '',
    _tournamentDirectoryRequested: '',
    _pendingReveal: null,
    _indexMemo: null,

    _requestDirectory(scope) {
      if (scope === 'tournament') {
        const id = String(this.selectedTournamentId || '');
        if (!id || this._tournamentDirectoryRequested === id) return;
        this._tournamentDirectoryRequested = id;
        this.tournamentPlayerDirectory = null;
        publicApi.getTournamentPlayerDirectory(id, this._tournamentAccessQuery?.() || '')
          .then((data) => { if (this._tournamentDirectoryRequested === id) this.tournamentPlayerDirectory = data?.players || {}; })
          .catch(() => {});
        return;
      }
      if (this._directoryRequested) return;
      this._directoryRequested = 'active';
      publicApi.getActivePlayerDirectory()
        .then((data) => { this.playerDirectory = data?.players || {}; })
        .catch(() => {});
    },

    /** Name -> profile ids: the tournament's own directory first, then the all-players list. */
    playerIndex(scope = 'live') {
      this._requestDirectory(scope);
      const sources = scope === 'tournament'
        ? [this.tournamentPlayerDirectory, this.tournamentBracket?.players, this.allPlayers]
        : [this.playerDirectory, this.bracketData?.players, this.allPlayers];
      const memo = this._indexMemo;
      if (memo && memo.scope === scope && memo.sources.every((source, i) => source === sources[i])) return memo.index;
      const index = mergePlayerIndex(sources[0], sources[1], indexFromPlayerList(sources[2]));
      this._indexMemo = { scope, sources, index };
      return index;
    },

    playerProfileHref(name, scope = 'live') {
      return profileHref(String(name || '').trim(), this.playerIndex(scope));
    },

    /** One side of a schedule row: each person with a profile link when there is one. */
    schedulePeople(name, otherName, scope = 'live') {
      const people = sidePeople(name, this.playerIndex(scope), (value) => this.resolveBracketName(value) || value);
      return people.length ? people : [{ name: this.scheduleParticipantName(name, otherName), href: '' }];
    },

    scheduleLink(match, scope = 'live') {
      return scheduleMatchLink(match, { tournamentId: scope === 'tournament' ? this.selectedTournamentId : '' });
    },

    crossText() {
      return this.tr().crossLinks || {};
    },

    scheduleLinkText(link) {
      const text = this.crossText();
      return link?.kind === 'live' ? (text.watchLive || 'Na żywo') : (text.result || 'Wynik');
    },

    scheduleLinkSpoken(link, match) {
      const text = this.crossText();
      if (link?.kind === 'live') return `${text.watchLiveSpoken || 'Zobacz na żywo'}: ${this.scheduleCourtLabel(match)}`;
      return text.resultSpoken || 'Wynik meczu w historii';
    },

    /** The links that follow a schedule row's spoken sentence: profiles, then the court or the result. */
    scheduleAccessLinks(match, scope = 'live') {
      const people = [
        ...this.schedulePeople(match?.player1_name, match?.player2_name, scope),
        ...this.schedulePeople(match?.player2_name, match?.player1_name, scope),
      ].filter((person) => person.href).map((person) => ({ href: person.href, label: this.profileLinkLabel(person.name) }));
      const link = this.scheduleLink(match, scope);
      return link ? [...people, { href: link.href, label: this.scheduleLinkSpoken(link, match) }] : people;
    },

    profileLinkLabel(name) {
      return `${this.crossText().profile || 'Profil'}: ${name}`;
    },

    /** Profile links for the two sides playing on a court, for screen readers and the keyboard. */
    liveProfileLinks(courtId) {
      const index = this.playerIndex('live');
      return ['A', 'B']
        .flatMap((side) => sidePeople(this.getSpokenPlayerName(courtId, side), index))
        .filter((person) => person.href);
    },

    /** The scoreboard links a single player's name; a pair is linked person by person below it. */
    liveNameHref(fullName) {
      if (splitTeamDisplayName(fullName)) return '';
      return this.playerProfileHref(fullName, 'live');
    },

    /** The next match under a court, person by person, in the short form shown there. */
    courtNextPeople(next) {
      if (!next || next.last) return [];
      const index = this.playerIndex('live');
      const sideOf = (name, other) => sidePeople(this.scheduleParticipantName(name, other), index)
        .map((person) => ({ ...person, short: shortDisplayedName(name, person.name) || person.name }));
      return [sideOf(next.player1_name, next.player2_name), sideOf(next.player2_name, next.player1_name)];
    },

    liveCourtHref(courtId) {
      return liveCourtHref(courtId);
    },

    /**
     * After a link to a court or a result: wait for it to be drawn, bring it into view and
     * move focus there, so a screen reader starts reading where the link pointed.
     */
    revealPendingTarget() {
      const target = this._pendingReveal;
      if (!target || typeof document === 'undefined') return;
      let tries = 0;
      const attempt = () => {
        if (this._pendingReveal !== target) return;
        const found = this._revealNode(target, tries);
        if (found) {
          this._pendingReveal = null;
          if (!found.focus.hasAttribute('tabindex')) found.focus.setAttribute('tabindex', '-1');
          found.scroll.scrollIntoView?.({ block: 'start' });
          found.focus.focus?.({ preventScroll: true });
          return;
        }
        tries += 1;
        if (tries < REVEAL_TRIES) setTimeout(attempt, REVEAL_STEP_MS);
        else this._pendingReveal = null;
      };
      setTimeout(attempt, 0);
    },

    _revealNode(target, tries) {
      if (target.kind === 'court') {
        const section = document.getElementById(`kort-${target.id}`);
        // the heading is read out; the court is what comes into view
        return section ? { scroll: section, focus: document.getElementById(`heading-${target.id}`) || section } : null;
      }
      const selector = `[data-match-id="${CSS.escape(String(target.id))}"]`;
      const node = [...document.querySelectorAll(selector)].find((item) => item.offsetParent !== null);
      if (!node) {
        // a filter may hide it: clear the filters once, half-way through waiting
        if (tries === Math.floor(REVEAL_TRIES / 4) && this.historyHasActiveFilters?.()) this.clearHistoryFilters();
        return null;
      }
      if (!this.isMatchExpanded(target.id)) this.toggleMatchDetails(target.id);
      return { scroll: node, focus: node };
    },

    courtSummaryId(courtId) {
      return 'k' + courtId + '-summary';
    },

    courtNextEstimateText(courtId) {
      return ' ' + this.courtNext(courtId).estimated_time + ' (' + this.scheduleShiftLabel(this.courtNext(courtId)) + ')';
    },
  };
}
