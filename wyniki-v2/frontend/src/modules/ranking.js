import { countedText } from '../shared/plural.js';
import { playerNameMatches } from './players.js';

export function rankingHasData(payload) {
  return Boolean(payload && Array.isArray(payload.categories));
}

export function categoryLabel(category, texts = {}) {
  if (category?.label) return String(category.label);
  const sight = String(category?.sight_class || '').trim();
  const gender = String(category?.gender || '').toUpperCase();
  return [genderLabel(gender, texts), sight].filter(Boolean).join(' ');
}

function genderLabel(gender, texts = {}) {
  if (gender === 'M') return texts.men || 'Men';
  return gender ? (texts.women || 'Women') : '';
}

/** One line of buttons per gender; a category with its own name goes on a line without a gender. */
export function categoryGroups(ranking, texts = {}) {
  const groups = new Map();
  for (const category of ranking?.categories || []) {
    const key = category.label ? '' : String(category.gender || '').toUpperCase();
    if (!groups.has(key)) groups.set(key, { key, name: genderLabel(key, texts), categories: [] });
    groups.get(key).categories.push(category);
  }
  return [...groups.values()];
}

export function movementKind(place, previousPlace) {
  if (previousPlace == null || previousPlace === '') return 'new';
  const now = Number(place);
  const before = Number(previousPlace);
  if (!Number.isFinite(now) || !Number.isFinite(before) || now === before) return 'same';
  return before > now ? 'up' : 'down';
}

export function movementAmount(place, previousPlace) {
  const kind = movementKind(place, previousPlace);
  if (kind === 'new' || kind === 'same') return 0;
  return Math.abs(Number(previousPlace) - Number(place));
}

export function movementText(lang, place, previousPlace, texts = {}) {
  const kind = movementKind(place, previousPlace);
  if (kind === 'new') return texts.new || 'new';
  if (kind === 'same') return texts.same || 'no change';
  const amount = movementAmount(place, previousPlace);
  const forms = kind === 'up' ? texts.upForms : texts.downForms;
  return countedText(lang, forms, amount);
}

export function formatRankingNumber(value, locale) {
  if (value == null || value === '') return null;
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  return number.toLocaleString(locale);
}

export function seasonValue(row, year) {
  const points = row?.season_points || {};
  if (Object.prototype.hasOwnProperty.call(points, year)) return points[year];
  if (Object.prototype.hasOwnProperty.call(points, String(year))) return points[String(year)];
  return null;
}

export function topRows(rows = [], limit = 10) {
  return (Array.isArray(rows) ? rows : []).filter((row) => Number(row?.place) <= limit);
}

export function flattenRankingRows(ranking) {
  const categories = ranking?.categories || [];
  return categories.flatMap((category) => (
    (category.rows || []).map((row) => ({ ...row, category }))
  ));
}

export function searchRankingRows(ranking, { search = '', country = '' } = {}) {
  let rows = flattenRankingRows(ranking);
  if (String(search || '').trim()) {
    rows = rows.filter((row) => playerNameMatches(row, search));
  }
  if (country) {
    const want = String(country).toUpperCase();
    rows = rows.filter((row) => String(row?.country || '').toUpperCase() === want);
  }
  return rows;
}

/** The same search, kept under the category headings; a category without a match is left out. */
export function searchRankingCategories(ranking, filters) {
  const found = searchRankingRows(ranking, filters);
  return (ranking?.categories || [])
    .map((category) => ({ ...category, top: found.filter((row) => row.category === category) }))
    .filter((category) => category.top.length);
}

export function rankingCountryOptions(ranking) {
  const map = {};
  for (const row of flattenRankingRows(ranking)) {
    const code = String(row?.country || '').toUpperCase();
    if (code) map[code] = (map[code] || 0) + 1;
  }
  return Object.keys(map).sort().map((code) => ({ code, count: map[code] }));
}

export function findCategory(ranking, code) {
  const want = String(code || '');
  return (ranking?.categories || []).find((item) => String(item.code) === want) || null;
}
