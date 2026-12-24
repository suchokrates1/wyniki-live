import { profileHref } from './bracketCards.js';
import { splitTeamDisplayName } from '../shared/teamDisplay.js';

// Where a name or a match leads: a player's profile, the court a match is being played on,
// or the result of a finished match. Only to places that exist: a name nobody knows stays text.

const LIVE = new Set(['in_progress', 'live']);
const FINISHED = new Set(['finished', 'completed']);

/** One directory from several: earlier sources win (the tournament's own before the global list). */
export function mergePlayerIndex(...sources) {
  const index = {};
  for (const source of sources) {
    for (const [name, entry] of Object.entries(source || {})) {
      const key = String(name || '').trim();
      if (key && !index[key] && (entry?.global_player_id || entry?.player_id)) index[key] = entry;
    }
  }
  return index;
}

/** The all-players list as a directory keyed by name. */
export function indexFromPlayerList(players = []) {
  const index = {};
  for (const player of players || []) {
    const name = String(player?.name || '').trim();
    if (name && player?.global_player_id) {
      index[name] = {
        global_player_id: player.global_player_id,
        country: player.country || '',
        profile_hidden: !!player.profile_hidden,
      };
    }
  }
  return index;
}

/** The people on one side, each with a link to their profile when we know them. */
export function sidePeople(name, index = {}, resolve = (value) => value) {
  const full = String(resolve(name) || name || '').trim();
  if (!full) return [];
  const pair = splitTeamDisplayName(full);
  const people = pair ? [pair[0], pair[1]] : [full];
  return people.map((person) => {
    const text = String(person || '').trim();
    return { name: text, href: profileHref(text, index) || profileHref(resolve(text), index) };
  });
}

export function liveCourtHref(courtId) {
  return courtId ? `#live/court/${encodeURIComponent(courtId)}` : '';
}

/**
 * The link a schedule row offers besides the names: the court while the match is on,
 * its result once it is over. `tournamentId` is set in a past tournament's schedule,
 * where there is no live court to go to.
 */
export function scheduleMatchLink(match, { tournamentId = '' } = {}) {
  const status = String(match?.match_status || match?.status || '');
  if (!tournamentId && LIVE.has(status) && match?.court_id) {
    return { kind: 'live', href: liveCourtHref(match.court_id) };
  }
  // a partial score of a match still on court is not a result yet: history does not have it
  const finished = !LIVE.has(status) && (FINISHED.has(status) || FINISHED.has(String(match?.status || '')) || !!match?.has_result);
  if (finished && match?.match_id) {
    const href = tournamentId
      ? `#tournaments/${encodeURIComponent(tournamentId)}/matches/${encodeURIComponent(match.match_id)}`
      : `#live/history/${encodeURIComponent(match.match_id)}`;
    return { kind: 'result', href };
  }
  return null;
}
