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

export function filterPlayersList(players = [], { search = '', gender = '', country = '', category = '' } = {}) {
  let list = Array.isArray(players) ? players : [];
  if (String(search || '').trim()) {
    list = list.filter((player) => playerNameMatches(player, search));
  }
  if (gender === 'M') {
    list = list.filter((player) => String(player?.gender || '').toUpperCase() === 'M');
  } else if (gender === 'F') {
    list = list.filter((player) => ['K', 'F', 'W'].includes(String(player?.gender || '').toUpperCase()));
  }
  if (country) {
    list = list.filter((player) => String(player?.country || '').toUpperCase() === String(country).toUpperCase());
  }
  if (category) {
    list = list.filter((player) => categoryFilterKey(player?.category, player?.gender) === category);
  }
  return list;
}

export function getPlayerCountryOptions(players = []) {
  const map = {};
  for (const player of Array.isArray(players) ? players : []) {
    const country = String(player?.country || '').toUpperCase();
    if (country) map[country] = (map[country] || 0) + 1;
  }
  return Object.entries(map).sort((a, b) => a[0].localeCompare(b[0])).map(([code, count]) => ({ code, count }));
}

export function getPlayerCategoryOptions(players = []) {
  const map = {};
  for (const player of Array.isArray(players) ? players : []) {
    const key = categoryFilterKey(player?.category, player?.gender);
    if (key) map[key] = (map[key] || 0) + 1;
  }
  return categoryFilterKeys(Object.keys(map)).map((name) => ({ name, count: map[name] || 0 }));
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
