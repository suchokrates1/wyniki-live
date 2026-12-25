/**
 * The ranking rules as a form: rules document → draft of text fields → rules document.
 * The server decides what is allowed; here a field only has to survive the trip there and back.
 */
export const ROUNDS = [
  { code: 'W', label: 'Zwycięzca' }, { code: 'F', label: 'Finał' }, { code: 'SF', label: 'Półfinał' },
  { code: 'QF', label: 'Ćwierćfinał' }, { code: 'R16', label: '1/8 finału' }, { code: 'R32', label: '1/16 finału' },
  { code: 'R64', label: '1/32 finału' }, { code: 'Q', label: 'Kwalifikacje' },
];
export const SOURCES = [
  { value: 'place', label: 'miejsce w turnieju' }, { value: 'round', label: 'runda, w której odpadł' },
  { value: 'place_as_round', label: 'miejsce przeliczone na rundę' }, { value: 'group_place', label: 'miejsce w grupie' },
];
export const TIE_BREAKS = [
  { value: 'best_result', label: 'lepszy najlepszy wynik' }, { value: 'latest_result', label: 'lepszy ostatni wynik' },
  { value: 'more_tournaments', label: 'więcej turniejów' }, { value: 'fewer_tournaments', label: 'mniej turniejów' },
];
export const ORDER_LABELS = ['Najpierw', 'Potem', 'Następnie', 'Na końcu'];

export const TIER_LIMITS = [
  { key: 'best_per_year', label: 'Ile wyników na rok', hint: 'Najlepsze z każdego roku.' },
  { key: 'home_best_per_year', label: 'Ile wyników na rok we własnym kraju', hint: 'Turnieje za granicą nie wchodzą do tego limitu.' },
  { key: 'events_per_country_year', label: 'Ile turniejów jednego kraju na rok', hint: 'Gdy będzie więcej, zobaczysz ostrzeżenie. Punkty zostają.' },
  { key: 'min_entries', label: 'Ile osób w kategorii co najmniej', hint: 'Gdy jest mniej, nikt nie dostaje punktów.' },
];

const GROUP_ROWS = [1, 2, 3, 4, 5, 6];
const TIE_SLOTS = 3;
let lastKey = 0;

const text = (value) => (value === null || value === undefined ? '' : String(value));
const slots = (list, size) => Array.from({ length: Math.max(size, list.length) }, (_, index) => list[index] || '');

/** "12" → 12, "2,5" → 2.5. Anything else stays text, and the server names the field. */
export function fieldNumber(value) {
  const plain = String(value ?? '').trim().replace(',', '.');
  return /^\d+(\.\d+)?$/.test(plain) ? Number(plain) : plain;
}

/** "2000, 1600 1300" → [2000, 1600, 1300]. A comma separates, so a fraction needs a dot. */
export function placeList(value) {
  return String(value || '').split(/[\s,;]+/).filter(Boolean).map((item) => (/^\d+(\.\d+)?$/.test(item) ? Number(item) : item));
}

export function emptyTier(code = '', tier = {}) {
  lastKey += 1;
  return {
    key: lastKey,
    code,
    label: text(tier.label),
    best: text(tier.best),
    limits: Object.fromEntries(TIER_LIMITS.map(({ key }) => [key, text(tier[key])])),
    beyond: Boolean(tier.beyond_total),
    beyondGiven: tier.beyond_total !== undefined,
    noWin: { points: text(tier.no_win?.points), without: text(tier.no_win?.without_play), walkover: tier.no_win?.walkover_wins ?? true },
    round: Object.fromEntries(ROUNDS.map((round) => [round.code, text(tier.points?.round?.[round.code])])),
    place: (tier.points?.place || []).join(', '),
    sources: tier.sources ? [...tier.sources] : null,
  };
}

const topPoints = (tier) => Math.max(0, Number(tier.round.W) || 0, Number(placeList(tier.place)[0]) || 0);

export function rulesToDraft(rules) {
  const group = rules?.group_places || {};
  const rows = [...new Set([...GROUP_ROWS, ...Object.keys(group).map(Number)])].sort((a, b) => a - b);
  return {
    windowType: rules?.window?.type || 'rolling',
    windowSize: text(rules?.window?.weeks ?? rules?.window?.count ?? 52),
    tiers: Object.entries(rules?.tiers || {}).map(([code, tier]) => emptyTier(code, tier))
      .sort((a, b) => topPoints(b) - topPoints(a) || a.code.localeCompare(b.code)),
    sources: slots(rules?.sources || ['place', 'round'], SOURCES.length),
    group: rows.map((place) => ({ place, value: text(group[place]) })),
    bestTotal: text(rules?.best_total),
    confirmed: rules?.require_confirmed_class ?? true,
    outside: rules?.outside_class || 'none',
    unscored: rules?.unscored_finishers || 'keep_places',
    classChange: rules?.class_change || 'separate',
    tieBreak: slots(rules?.tie_break || [], TIE_SLOTS),
  };
}

export function usesGroupPlace(draft) {
  return [draft.sources, ...draft.tiers.map((tier) => tier.sources || [])].some((list) => list.includes('group_place'));
}

function tierRules(tier) {
  const round = Object.fromEntries(ROUNDS.filter(({ code }) => String(tier.round[code]).trim())
    .map(({ code }) => [code, fieldNumber(tier.round[code])]));
  const place = placeList(tier.place);
  return {
    label: tier.label.trim(),
    points: { ...(Object.keys(round).length ? { round } : {}), ...(place.length ? { place } : {}) },
    best: String(tier.best).trim() ? fieldNumber(tier.best) : null,
    ...Object.fromEntries(TIER_LIMITS.filter(({ key }) => String(tier.limits[key]).trim()).map(({ key }) => [key, fieldNumber(tier.limits[key])])),
    ...(tier.beyond || tier.beyondGiven ? { beyond_total: tier.beyond } : {}),
    ...(`${tier.noWin.points}${tier.noWin.without}`.trim()
      ? { no_win: { points: fieldNumber(tier.noWin.points), without_play: fieldNumber(tier.noWin.without), walkover_wins: tier.noWin.walkover } } : {}),
    ...(tier.sources ? { sources: [...tier.sources] } : {}),
  };
}

export function draftToRules(draft) {
  const size = fieldNumber(draft.windowSize);
  const group = Object.fromEntries(draft.group.filter((row) => String(row.value).trim()).map((row) => [String(row.place), fieldNumber(row.value)]));
  return {
    format_version: 1,
    window: draft.windowType === 'rolling' ? { type: 'rolling', weeks: size } : { type: 'seasons', count: size },
    tiers: Object.fromEntries(draft.tiers.map((tier) => [tier.code.trim(), tierRules(tier)])),
    sources: draft.sources.filter(Boolean),
    ...(usesGroupPlace(draft) ? { group_places: group } : {}),
    best_total: String(draft.bestTotal).trim() ? fieldNumber(draft.bestTotal) : null,
    require_confirmed_class: draft.confirmed,
    outside_class: draft.outside,
    unscored_finishers: draft.unscored,
    class_change: draft.classChange,
    tie_break: draft.tieBreak.filter(Boolean),
  };
}

/** The same content whatever the order of keys: JSON objects have none. */
export function sameRules(a, b) {
  const sorted = (value) => {
    if (Array.isArray(value)) return value.map(sorted);
    if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map((key) => [key, sorted(value[key])]));
    return value;
  };
  return JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
}

/** A rules file as a draft, or null when the form could not hold all of it. */
export function draftFromFile(content) {
  let rules;
  try { rules = JSON.parse(content); } catch { return null; }
  if (!rules || typeof rules !== 'object' || Array.isArray(rules)) return null;
  try {
    const draft = rulesToDraft(rules);
    return sameRules(draftToRules(draft), rules) ? draft : null;
  } catch { return null; }
}

const MESSAGES = [
  [/^is required/, 'uzupełnij to pole'],
  [/^must (not be empty|be a non-empty list|name)/, 'uzupełnij to pole'],
  [/^must be text/, 'uzupełnij to pole'],
  [/^must be an integer of at least 1/, 'wpisz liczbę całkowitą, co najmniej 1'],
  [/^must be null or an integer/, 'wpisz liczbę całkowitą, co najmniej 1, albo zostaw puste'],
  [/^must be at most (\d+)/, 'najwyżej $1'],
  [/^must be a number from 0/, 'wpisz liczbę, najwyżej dwa miejsca po przecinku'],
  [/^must not rise/, 'gorszy wynik nie może dać więcej punktów niż lepszy'],
  [/^is listed twice/, 'ta sama pozycja jest wybrana dwa razy'],
  [/exclude each other/, '„więcej turniejów” i „mniej turniejów” wykluczają się'],
  [/^a tier code has/, 'kod rangi może mieć najwyżej 20 znaków'],
];

export function ruleMessage(message) {
  const found = MESSAGES.find(([pattern]) => pattern.test(message));
  if (!found) return 'niepoprawna wartość';
  return found[1].replace('$1', (message.match(found[0]) || [])[1] || '');
}

const TOP_FIELDS = [
  ['window', 'Okres', 'window'], ['sources', 'Za co są punkty', 'source-0'], ['group_places', 'Miejsca w grupie', 'group-1'],
  ['best_total', 'Ile wyników łącznie', 'best-total'], ['tie_break', 'Przy równej liczbie punktów', 'tie-0'],
];

/** Where a problem is: words for the list and the id of the field to go to. */
export function rulePlace(path, tiers) {
  const tier = tiers.filter((item) => path === `tiers.${item.code.trim()}` || path.startsWith(`tiers.${item.code.trim()}.`))
    .sort((a, b) => b.code.length - a.code.length)[0];
  if (tier) {
    const rest = path.slice(`tiers.${tier.code.trim()}`.length + 1);
    const base = `rk-tier-${tier.key}`;
    const name = `Ranga ${tier.label.trim() || tier.code}`;
    const round = ROUNDS.find(({ code }) => rest === `points.round.${code}`);
    if (round) return { label: `${name}, ${round.label}`, field: `${base}-${round.code}` };
    const place = rest.match(/^points\.place(?:\[(\d+)\])?/);
    if (place) return { label: `${name}, punkty za miejsca${place[1] ? `, ${Number(place[1]) + 1}. miejsce` : ''}`, field: `${base}-place` };
    if (rest.startsWith('points')) return { label: `${name}, punkty`, field: `${base}-W` };
    if (rest === 'best') return { label: `${name}, ile wyników`, field: `${base}-best` };
    const limit = TIER_LIMITS.find(({ key }) => rest === key);
    if (limit) return { label: `${name}, ${limit.label.toLowerCase()}`, field: `${base}-${limit.key}` };
    if (rest === 'no_win.without_play') return { label: `${name}, punkty bez rozegranego meczu`, field: `${base}-without` };
    if (rest.startsWith('no_win')) return { label: `${name}, punkty za same porażki`, field: `${base}-no-win` };
    if (rest === 'label') return { label: `${name}, nazwa`, field: `${base}-label` };
    return { label: name, field: `${base}-code` };
  }
  if (path.startsWith('tiers')) return { label: 'Rangi turniejów', field: 'rk-add-tier' };
  const top = TOP_FIELDS.find(([key]) => path.startsWith(key));
  return top ? { label: top[1], field: `rk-${top[2]}` } : { label: 'Zasady', field: '' };
}

/** Codes are the keys of the document, so two equal ones would silently become one. */
export function codeProblems(tiers) {
  const seen = new Set();
  return tiers.flatMap((tier) => {
    const code = tier.code.trim();
    const wrong = !code ? 'podaj kod rangi' : seen.has(code) ? 'ten kod ma już inna ranga' : '';
    seen.add(code);
    return wrong ? [{ label: `Ranga ${tier.label.trim() || code || 'bez nazwy'}`, message: wrong, field: `rk-tier-${tier.key}-code` }] : [];
  });
}
