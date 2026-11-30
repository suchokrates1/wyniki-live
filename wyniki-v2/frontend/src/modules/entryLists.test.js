import assert from 'node:assert/strict';
import test from 'node:test';

import { buildBracketCategories } from './bracket.js';
import { buildCategoryPanel } from './bracketPanelModel.js';
import { entryListsByCategory } from './entryLists.js';

const category = (id, label, band, drawn = false) => ({ id, label, preset_key: '', hint_bands: [band], drawn });
const player = (name, band, gender = '') => ({ name, last_name: name.split(' ').pop(), category: band, gender });

const TORUN = {
  categories: [
    category(37, 'B1', 'B1'),
    category(38, 'B1 Plus', 'B1', true),
    category(40, 'B3', 'B3'),
    category(41, 'B4', 'B4', true),
  ],
  // a new profile has no gender yet; B1 and B3 are open to everybody
  players: [player('Ewa Nowak', 'B3', 'K'), player('Anna Łąka', 'B3'), player('Jan Lipa', 'B3', 'M'), player('Maria Testowa', 'B1')],
  mixed_bands: [],
};

test('a waiting category lists its players alphabetically, whatever their gender', () => {
  const lists = entryListsByCategory(TORUN);
  assert.deepEqual([...lists.keys()], ['B1', 'B3']);
  assert.deepEqual(lists.get('B1'), ['Maria Testowa']);
  assert.deepEqual(lists.get('B3'), ['Jan Lipa', 'Anna Łąka', 'Ewa Nowak']);
});

test('two waiting categories that claim the same player show no list', () => {
  const lists = entryListsByCategory({
    ...TORUN,
    categories: [category(37, 'B1', 'B1'), category(38, 'B1 Plus', 'B1'), category(40, 'B3', 'B3')],
  });
  assert.deepEqual([...lists.keys()], ['B3']);
});

test('the list replaces the empty groups and leaves drawn categories alone', () => {
  const groups = [
    { name: 'B1 Plus', play_format: 'round_robin', players: [{ name: 'Ola Plus' }], standings: [], matches: [] },
    { name: 'B3 — Grupa A', players: [], standings: [], matches: [] },
    { name: 'B3 — Grupa B', players: [], standings: [], matches: [] },
  ];
  const cats = buildBracketCategories({ groups, knockout: {}, awaiting_draw: TORUN });
  assert.deepEqual(cats.map((cat) => [cat.name, cat.groups.length, cat.entries?.length || 0]), [
    ['B1', 0, 1],
    ['B1 Plus', 1, 0],
    ['B3', 0, 3],
  ]);
});

test('the panel links a listed player to the profile', () => {
  const players = { 'Maria Testowa': { player_id: 5, global_player_id: 9, country: 'PL' } };
  const [b1] = buildBracketCategories({ groups: [], knockout: {}, awaiting_draw: TORUN });
  const panel = buildCategoryPanel(b1, { players });
  assert.equal(panel.hasGroups, false);
  assert.deepEqual(panel.entries, [{ name: 'Maria Testowa', href: '#players/global/9', country: 'PL' }]);
});

test('an answer without the lists, as older servers send, changes nothing', () => {
  assert.deepEqual(buildBracketCategories({ groups: [], knockout: {} }), []);
});
