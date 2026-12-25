import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';

import {
  codeProblems, draftFromFile, draftToRules, emptyTier, fieldNumber, placeList, ruleMessage, rulePlace, rulesToDraft, sameRules,
} from './rankingRules.js';

const RULES = {
  format_version: 1,
  window: { type: 'rolling', weeks: 52 },
  tiers: {
    SMALL: { label: 'Small events', points: { round: { W: 40, F: 20.5 } }, best: null },
    BIG: { label: 'Big events', points: { round: { W: 90, F: 70 }, place: [90, 70, 40.25] }, best: 2, sources: ['round'], best_per_year: 2, home_best_per_year: 1, events_per_country_year: 3, min_entries: 5, beyond_total: true, no_win: { points: 1, without_play: 0, walkover_wins: false } },
  },
  sources: ['place', 'round', 'group_place'],
  group_places: { 3: 12, 4: 16 },
  best_total: 4,
  require_confirmed_class: false,
  outside_class: 'own_category',
  unscored_finishers: 'close_up',
  class_change: 'carry',
  tie_break: ['best_result', 'latest_result'],
};

test('rules survive the form unchanged', () => {
  assert.ok(sameRules(draftToRules(rulesToDraft(RULES)), RULES));
  const seasons = { ...RULES, window: { type: 'seasons', count: 2 }, sources: ['round'], best_total: null, tie_break: [] };
  delete seasons.group_places;
  assert.ok(sameRules(draftToRules(rulesToDraft(seasons)), seasons));
});

test('the tier worth most comes first, whatever order the server sent', () => {
  assert.deepEqual(rulesToDraft(RULES).tiers.map((tier) => tier.code), ['BIG', 'SMALL']);
});

test('a half-filled pair of fixed points goes to the server, an empty one stays out', () => {
  const draft = rulesToDraft(RULES);
  draft.tiers[1].noWin.points = '1';
  assert.deepEqual(draftToRules(draft).tiers.SMALL.no_win, { points: 1, without_play: '', walkover_wins: true });
  draft.tiers[1].noWin.points = ' ';
  assert.equal('no_win' in draftToRules(draft).tiers.SMALL, false);
  const off = { ...RULES, tiers: { SMALL: { ...RULES.tiers.SMALL, beyond_total: false } } };
  assert.ok(draftFromFile(JSON.stringify(off)));
});

test('a file the form cannot hold whole is refused, not trimmed', () => {
  assert.ok(draftFromFile(JSON.stringify(RULES)));
  assert.equal(draftFromFile(JSON.stringify({ ...RULES, bonus: 5 })), null);
  assert.equal(draftFromFile(JSON.stringify({ ...RULES, tiers: null })), null);
  assert.equal(draftFromFile('[]'), null);
  assert.equal(draftFromFile('not json'), null);
});

test('numbers: a decimal comma in one field, a separating comma in the list', () => {
  assert.equal(fieldNumber(' 2,5 '), 2.5);
  assert.equal(fieldNumber('many'), 'many');
  assert.deepEqual(placeList('100,80, 60 40.5\n20'), [100, 80, 60, 40.5, 20]);
  assert.deepEqual(placeList('100, x'), [100, 'x']);
});

test('a problem from the server points at its field', () => {
  const { tiers } = rulesToDraft(RULES);
  const big = tiers[0].key;
  assert.deepEqual(rulePlace('tiers.BIG.points.round.F', tiers), { label: 'Ranga Big events, Finał', field: `rk-tier-${big}-F` });
  assert.deepEqual(rulePlace('tiers.BIG.points.place[2]', tiers), { label: 'Ranga Big events, punkty za miejsca, 3. miejsce', field: `rk-tier-${big}-place` });
  assert.deepEqual(rulePlace('tiers.BIG.home_best_per_year', tiers), { label: 'Ranga Big events, ile wyników na rok we własnym kraju', field: `rk-tier-${big}-home_best_per_year` });
  assert.equal(rulePlace('tiers.BIG.no_win.points', tiers).field, `rk-tier-${big}-no-win`);
  assert.equal(rulePlace('tiers', []).field, 'rk-add-tier');
  assert.equal(rulePlace('window.weeks', tiers).field, 'rk-window');
  assert.equal(ruleMessage('must be at most 156'), 'najwyżej 156');
  assert.equal(ruleMessage('something new'), 'niepoprawna wartość');
});

test('an empty or repeated tier code is caught before saving', () => {
  const problems = codeProblems([emptyTier('A'), emptyTier(' A '), emptyTier('')]);
  assert.deepEqual(problems.map((item) => item.message), ['ten kod ma już inna ranga', 'podaj kod rangi']);
});

test('the published example systems open in the form', () => {
  const folder = new URL('../../../docs/ranking-examples/', import.meta.url);
  const files = readdirSync(folder).filter((name) => name.endsWith('.json'));
  assert.ok(files.length >= 3);
  for (const name of files) assert.ok(draftFromFile(readFileSync(new URL(name, folder), 'utf8')), name);
});
