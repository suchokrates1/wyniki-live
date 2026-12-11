import {
  getRegularSetWins as getRegularSetWinsForCourt,
  getSetIndices as getSetIndicesForCourt,
  getSetScore as getSetScoreForCourt,
  getStoredSetScore as getStoredSetScoreForCourt,
  getSuperTiebreakScore as getSuperTiebreakScoreForCourt,
  getTiebreakInfo as getTiebreakInfoForCourt,
  hasSuperTiebreak as hasSuperTiebreakForCourt,
  isDecidingSuperTiebreak as isDecidingSuperTiebreakForCourt,
  isSuperTiebreak as isSuperTiebreakForCourt,
  isTiebreak as isTiebreakForCourt,
  resolveDisplayPoints as resolveDisplayPointsForCourt,
} from './liveScores.js';
import {
  getCourtDisplayLabel as getLocalizedCourtDisplayLabel,
  getSortedCourtIds,
  localizeCourtLabel as localizeCourtLabelValue,
} from '../shared/courtLabels.js';
import { formatDuration } from '../shared/date.js';
import { calcMatchTime } from '../shared/matchTime.js';
import { formatTemplate as fmt } from '../shared/text.js';
import { isPendingCompetitorName } from '../shared/labelDisplay.js';
import { formatTeamLabelForWrap, isTeamDisplayName, lastNameToken, splitTeamDisplayName, TEAM_WRAP_BREAK } from '../shared/teamDisplay.js';
import { publicApi } from '../api/publicApi.js';
import { nextMatchForCourt, pageFeatures } from './courtNext.js';
import { overlayScoreLabels } from '../shared/overlayLabel.js';
import { renderTvScoreboard } from '../shared/tvScoreboard.js';
import { sanitizeWatchUrl } from '../shared/watchUrl.js';

export function createLiveCourtView() {
  return {
    serveAnimTick: 0,
    resolveDisplayPoints(court, side) {
      return resolveDisplayPointsForCourt(court, side);
    },

    getCourtIds() {
      return getSortedCourtIds(this.courts);
    },

    getCourtDisplayLabel(courtId) {
      return getLocalizedCourtDisplayLabel(this.courts, courtId, (court) => this.t('courtLabel', { court }));
    },

    localizeCourtLabel(label, forcePrefix = false) {
      return localizeCourtLabelValue(label, {
        forcePrefix,
        formatCourtLabel: (court) => this.t('courtLabel', { court }),
      });
    },

    isMatchActive(courtId) {
      return this.courts[courtId]?.match_status?.active || false;
    },

    getPlayerName(courtId, side) {
      const player = this.courts[courtId]?.[side];
      let name = '';
      if (player) {
        const full = player.full_name;
        if (full && String(full).trim()) name = String(full).trim();
        else {
          const surname = player.surname;
          if (surname && surname !== '-') name = surname;
        }
      }
      if (!name) {
        const tr = this.tr();
        name = side === 'A' ? tr.players.defaultA : tr.players.defaultB;
      }
      return formatTeamLabelForWrap(name);
    },

    /** A name from the court's data, not the "Player A" stand-in. */
    hasNamedPlayer(courtId, side) {
      const player = this.courts[courtId]?.[side];
      if (!player) return false;
      const surname = String(player.surname || '').trim();
      return !!String(player.full_name || '').trim() || (!!surname && surname !== '-');
    },

    /** Nobody on the court: a screen reader hears "no match", not "Player A versus Player B". */
    isCourtEmpty(courtId) {
      return !this.hasNamedPlayer(courtId, 'A') && !this.hasNamedPlayer(courtId, 'B');
    },

    getSpokenPlayerName(courtId, side) {
      return String(this.getPlayerName(courtId, side) || '').replaceAll(TEAM_WRAP_BREAK, '');
    },

    isTeamDisplayName(value) {
      return isTeamDisplayName(value);
    },

    playerHasFlag(courtId, side) {
      const player = this.courts[courtId]?.[side];
      return !!(player?.flag_url || player?.flag_code);
    },

    playerHasPartnerFlag(courtId, side) {
      const player = this.courts[courtId]?.[side];
      if (!player) return false;
      const partnerCode = String(player.flag_code_partner || '').toUpperCase();
      if (!/^[A-Z]{2}$/.test(partnerCode)) return false;
      const primary = String(player.flag_code || '').toUpperCase();
      return partnerCode !== primary;
    },

    playerFlagStyle(courtId, side, partner = false) {
      const player = this.courts[courtId]?.[side] || {};
      const url = partner
        ? (player.flag_url_partner || this.codeToFlag(player.flag_code_partner))
        : (player.flag_url || this.codeToFlag(player.flag_code));
      return url ? { backgroundImage: `url(${url})` } : {};
    },

    getHeadingAria(courtId) {
      // Tournament name is already announced by the H2 above the courts.
      // VoiceOver heading/region swipe lands here, so include the same
      // spoken score line that getScoreSummary() builds; .score-summary only announces changes.
      const courtLabel = this.getCourtDisplayLabel(courtId);
      if (this.isCourtEmpty(courtId)) return `${courtLabel}: ${this.acc().noMatch || 'brak meczu'}`;
      const nameA = this.getSpokenPlayerName(courtId, 'A');
      const nameB = this.getSpokenPlayerName(courtId, 'B');
      const vs = this.acc().versus || 'kontra';
      const names = `${courtLabel}: ${nameA} ${vs} ${nameB}`;
      const score = this.getScoreSummary(courtId);
      return score ? `${names}. ${score}` : names;
    },

    isTiebreak(courtId) {
      return isTiebreakForCourt(this.courts[courtId]);
    },

    getRegularSetWins(courtId) {
      return getRegularSetWinsForCourt(this.courts[courtId]);
    },

    isDecidingSuperTiebreak(courtId) {
      return isDecidingSuperTiebreakForCourt(this.courts[courtId]);
    },

    isSuperTiebreak(courtId) {
      return isSuperTiebreakForCourt(this.courts[courtId]);
    },

    getDisplayPoints(courtId, side) {
      return this.resolveDisplayPoints(this.courts[courtId], side);
    },

    getPointsLabel(courtId) {
      const tr = this.tr();
      const cols = tr.table?.columns || {};
      if (this.isSuperTiebreak(courtId)) return cols.superTieBreak || 'Super TB';
      if (this.isTiebreak(courtId)) return cols.tieBreak || 'Tie Break';
      return cols.points || 'Punkty';
    },

    getSetIndices(courtId) {
      return getSetIndicesForCourt(this.courts[courtId]);
    },

    hasSuperTiebreak(courtId) {
      return hasSuperTiebreakForCourt(this.courts[courtId]);
    },

    getSuperTiebreakScore(courtId) {
      return getSuperTiebreakScoreForCourt(this.courts[courtId]);
    },

    getTiebreakInfo(courtId, setIdx) {
      return getTiebreakInfoForCourt(this.courts[courtId], setIdx);
    },

    getStoredSetScore(court, side, setIdx) {
      return getStoredSetScoreForCourt(court, side, setIdx);
    },

    getSetScore(courtId, side, setIdx) {
      return getSetScoreForCourt(this.courts[courtId], side, setIdx);
    },

    getCurrentSetLabel(courtId) {
      const tr = this.tr();
      const currentSet = this.courts[courtId]?.current_set || 1;
      if (this.isSuperTiebreak(courtId)) {
        return tr.table?.columns?.superTieBreak || tr.superTieBreakLabel || 'Super TB';
      }
      return (tr.footer?.set || 'Set') + ' ' + currentSet;
    },

    getScoreSummary(courtId) {
      const court = this.courts[courtId];
      if (!court || this.isCourtEmpty(courtId)) return '';
      const a = this.acc();
      const isTie = this.isTiebreak(courtId);
      const isSuper = this.isSuperTiebreak(courtId);
      const currentSet = parseInt(court.current_set) || 1;

      const serve = court.serve;
      const servingText = a.serving || 'serwuje';
      const servingPart = serve === 'A'
        ? `${this.getSpokenPlayerName(courtId, 'A')} ${servingText}`
        : serve === 'B'
          ? `${this.getSpokenPlayerName(courtId, 'B')} ${servingText}`
          : null;

      const pointsLabel = isTie
        ? (isSuper ? (a.superTieBreak || 'super tie-break') : (a.tieBreak || 'tie-break'))
        : (a.points || 'punkty');

      const ptsA = this.getDisplayPoints(courtId, 'A');
      const ptsB = this.getDisplayPoints(courtId, 'B');

      const parts = [];
      if (servingPart) parts.push(servingPart);
      parts.push(`${pointsLabel} ${this.spokenScore(ptsA, ptsB)}`);

      const setIndices = this.getSetIndices(courtId);
      setIndices.forEach(idx => {
        const sA = this.getSetScore(courtId, 'A', idx);
        const sB = this.getSetScore(courtId, 'B', idx);
        const numA = parseInt(sA) || 0;
        const numB = parseInt(sB) || 0;
        const include = idx === 1 || currentSet >= idx || numA > 0 || numB > 0;
        if (!include) return;

        const setLabel = isSuper && idx === currentSet
          ? (a.superTieBreak || 'super tie-break')
          : fmt(a.set || 'Set {number}', { number: idx });
        const isActive = currentSet === idx;
        const segment = isActive
          ? `${setLabel}, ${a.active || 'aktywny'}, ${this.spokenScore(sA, sB)}`
          : `${setLabel}, ${this.spokenScore(sA, sB)}`;
        parts.push(segment);
      });

      return parts.join('. ').trim();
    },

    getScore(courtId, player) {
      const court = this.courts[courtId];
      if (!court) return { sets: [], points: '-' };
      const playerData = court[player];
      if (!playerData) return { sets: [], points: '-' };
      return {
        sets: playerData.sets || [],
        points: playerData.points || '0'
      };
    },

    formatTime(seconds) {
      return formatDuration(seconds);
    },

    courtMatchClock(courtId) {
      return calcMatchTime(this.courts[courtId]);
    },

    scoreboardLabels() {
      const history = this.tr()?.history || {};
      const scoreboard = this.tr()?.scoreboard || {};
      const bracket = this.tr()?.bracket || {};
      const short = overlayScoreLabels(this.lang) || {};
      return {
        placeFor: short.placeFor,
        placesRange: short.placesRange,
        consolation: short.consolation,
        women: history.catWomen,
        men: history.catMen,
        mixed: history.catMixed,
        doubles: history.catDoubles,
        group: scoreboard.phaseGroup || history.phaseGroup,
        groupRematch: history.phaseGroupRematch,
        knockout: history.phaseKnockout,
        r16: scoreboard.phaseR16 || '1/8',
        qf: scoreboard.phaseQF,
        sf: scoreboard.phaseSF,
        final: scoreboard.phaseFinal || bracket.finalLabel,
        semifinal: bracket.semifinal || scoreboard.phaseSF,
        quarterfinal: bracket.quarterfinal,
        round: this.tr()?.bracketView?.round,
        roundOf: bracket.roundOf,
        placeGroup: this.tr()?.bracketView?.placeGroup,
        third: bracket.thirdPlace,
      };
    },

    courtWatchUrl(courtId) {
      return sanitizeWatchUrl(this.courts[courtId]?.watch_url);
    },

    courtNextEnabled() {
      if (!this._pageFeatures) this._pageFeatures = pageFeatures();
      return this._pageFeatures.has('court-next');
    },

    /** Refresh the schedule behind the court strips without the schedule tab's spinner or announcement. */
    async refreshCourtNextSchedule() {
      if (!this.courtNextEnabled()) return;
      try {
        const data = await publicApi.getActiveSchedule();
        if (data) this.scheduleData = data;
      } catch { /* keep the last schedule */ }
    },

    courtNext(courtId) {
      if (!this.courtNextEnabled()) return null;
      const court = this.courts[courtId];
      const live = !!court?.match_status?.active;
      const liveNames = live
        ? ['A', 'B'].map((side) => court?.[side]?.full_name || court?.[side]?.surname || '')
        : null;
      const next = nextMatchForCourt(this.scheduleData, courtId, { liveNames });
      // an idle court with nothing left today has nothing to announce
      if (next?.last && !live) return null;
      return next;
    },

    courtNextShortName(name, otherName) {
      const full = this.scheduleParticipantName(name, otherName);
      // "1. B1 Men — Grupa A" is the whole label; the last word is only the group letter.
      if (isPendingCompetitorName(name)) return full;
      const pair = splitTeamDisplayName(full);
      if (pair) return `${lastNameToken(pair[0])} / ${lastNameToken(pair[1])}`;
      return lastNameToken(full) || full;
    },

    courtNextNames(next) {
      if (!next || next.last) return '';
      return `${this.courtNextShortName(next.player1_name, next.player2_name)} – ${this.courtNextShortName(next.player2_name, next.player1_name)}`;
    },

    courtNextSpoken(next) {
      const text = this.tr().courtNext || {};
      if (!next) return '';
      if (next.last) return text.last || '';
      const time = next.scheduled_time ? `${this.scheduleTimeSpeech(next)}, ` : '';
      return `${text.spoken || text.label || ''}: ${time}${this.scheduleMatchupLabel(next)}. ${this.scheduleCategoryLabel(next)}`;
    },

    renderLiveTvScoreboard(courtId) {
      // Decorative only — homepage keeps the spoken heading + .score-summary live region.
      // `lang` is passed from the template so Alpine rebuilds the header word (Kort/Court/Platz/Kortas).
      const court = this.courts[courtId] || {};
      return renderTvScoreboard({
        courtId,
        court: {
          ...court,
          A: { ...(court.A || {}), full_name: this.getSpokenPlayerName(courtId, 'A') },
          B: { ...(court.B || {}), full_name: this.getSpokenPlayerName(courtId, 'B') },
        },
        courtName: this.getCourtDisplayLabel(courtId),
        look: {
          flags: true,
          clock: true,
          phase: true,
          scale: 1,
          anim_speed: 1,
          anim_set: true,
          watch: true,
          labels: this.scoreboardLabels(),
          nameHref: (name) => this.liveNameHref?.(name) || '',
        },
        onAnimTick: () => { this.serveAnimTick += 1; },
      });
    },
  };
}