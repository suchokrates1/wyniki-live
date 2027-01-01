import { categoryFilterKey, categoryFilterKeys } from '../shared/categories.js';

export function dedupePlayersList(players = []) {
  const seen = new Map();
  for (const player of Array.isArray(players) ? players : []) {
    const gid = Number(player?.global_player_id);
    const key = Number.isFinite(gid) && gid > 0
      ? `g:${gid}`
      : `n:${String(player?.name || '').trim().toLowerCase()}`;
    const prev = seen.get(key);
    if (!prev || Number(player?.tournament_id || 0) >= Number(prev?.tournament_id || 0)) {
      seen.set(key, player);
    }
  }
  return [...seen.values()].sort((a, b) => {
    const last = String(a?.last_name || a?.name || '').localeCompare(String(b?.last_name || b?.name || ''));
    if (last !== 0) return last;
    return String(a?.first_name || '').localeCompare(String(b?.first_name || ''));
  });
}

/** The list's name: surname first, as the list is ordered ("Antczak Katarzyna"); the full name when the parts are missing. */
export function playerListName(player) {
  const last = String(player?.last_name || '').trim();
  const first = String(player?.first_name || '').trim();
  return last && first ? `${last} ${first}` : String(player?.name || last || first).trim();
}

/** Fold case and diacritics so "lukasz" finds "Łukasz". */
export function foldPlayerText(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/ł/g, 'l')
    .replace(/ø/g, 'o')
    .replace(/đ/g, 'd');
}

/** Every word of the query appears in the name, in any order. */
export function playerNameMatches(player, search = '') {
  const tokens = foldPlayerText(search).trim().split(/\s+/).filter(Boolean);
  if (!tokens.length) return true;
  const hay = foldPlayerText([
    player?.name, player?.first_name, player?.last_name,
  ].filter(Boolean).join(' '));
  return tokens.every((token) => hay.includes(token));
}

/** A name or a country is looked for in every category; without them the chosen category decides. */
export function filterPlayersList(players = [], { search = '', country = '', category = '' } = {}) {
  const list = Array.isArray(players) ? players : [];
  const wanted = String(country || '').toUpperCase();
  if (!String(search || '').trim() && !wanted) {
    return category ? list.filter((player) => categoryFilterKey(player?.category, player?.gender) === category) : list;
  }
  return list.filter((player) => playerNameMatches(player, search)
    && (!wanted || String(player?.country || '').toUpperCase() === wanted));
}

/** The list under category headings, in the order of the buttons; players without a category come last. */
export function groupPlayersByCategory(players = []) {
  const groups = new Map();
  for (const player of players) {
    const key = categoryFilterKey(player?.category, player?.gender);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(player);
  }
  return [...categoryFilterKeys([...groups.keys()]), '']
    .filter((key) => groups.has(key))
    .map((key) => ({ key, players: groups.get(key) }));
}

export function getPlayerCountryOptions(players = []) {
  const map = {};
  for (const player of Array.isArray(players) ? players : []) {
    const country = String(player?.country || '').toUpperCase();
    if (country) map[country] = (map[country] || 0) + 1;
  }
  return Object.entries(map).sort((a, b) => a[0].localeCompare(b[0])).map(([code, count]) => ({ code, count }));
}

export function normalizePlayerProfileMode(mode = 'auto') {
  return mode === 'global' || mode === 'local' ? mode : 'auto';
}

export function getPlayerProfileLookupCandidates(players = [], id, mode = 'auto') {
  const requestedMode = normalizePlayerProfileMode(mode);
  const list = Array.isArray(players) ? players : [];
  const localExists = list.some((player) => Number(player?.id) === Number(id));
  const globalExists = list.some((player) => Number(player?.global_player_id) === Number(id));
  const candidates = [];

  if (requestedMode === 'global') {
    candidates.push(true);
  } else if (requestedMode === 'local') {
    candidates.push(false);
  } else if (globalExists !== localExists) {
    candidates.push(globalExists, localExists);
  } else {
    candidates.push(true, false);
  }

  return candidates.filter((value, index, arr) => arr.indexOf(value) === index);
}
