import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPlayersView } from './playersView.js';
import { dedupePlayersList, filterPlayersList, groupPlayersByCategory, playerListName } from './players.js';

test('the list shows the surname first, as it is ordered', () => {
  assert.equal(playerListName({ first_name: 'Katarzyna', last_name: 'Antczak', name: 'Katarzyna Antczak' }), 'Antczak Katarzyna');
  assert.equal(playerListName({ first_name: 'Álvaro', last_name: 'Azofra de Rivas' }), 'Azofra de Rivas Álvaro');
});

test('a player without split names keeps the full name', () => {
  assert.equal(playerListName({ name: 'A. Rimelkytė' }), 'A. Rimelkytė');
  assert.equal(playerListName({ last_name: 'Rimelkytė', name: 'A. Rimelkytė' }), 'A. Rimelkytė');
});

test('the list is ordered by surname, then first name', () => {
  const list = dedupePlayersList([
    { id: 1, first_name: 'Tomasz', last_name: 'Błoński', name: 'Tomasz Błoński' },
    { id: 2, first_name: 'Grzegorz', last_name: 'Bzowski', name: 'Grzegorz Bzowski' },
    { id: 3, first_name: 'Marcin', last_name: 'Błoński', name: 'Marcin Błoński' },
    { id: 4, first_name: 'Katarzyna', last_name: 'Antczak', name: 'Katarzyna Antczak' },
  ]);
  assert.deepEqual(list.map(playerListName), ['Antczak Katarzyna', 'Błoński Marcin', 'Błoński Tomasz', 'Bzowski Grzegorz']);
});

const people = [
  { id: 1, name: 'Ada Lis', category: 'B2', gender: 'K', country: 'PL' },
  { id: 2, name: 'Jan Lis', category: 'B1', gender: 'M', country: 'DE' },
  { id: 3, name: 'Eva Roth', category: 'B1', gender: 'F', country: 'DE' },
  { id: 4, name: 'Kim Oak', category: '', gender: '', country: '' },
];
const ids = (list) => list.map((player) => player.id);

test('players stand under category headings, without a category last', () => {
  assert.deepEqual(groupPlayersByCategory(people).map((group) => [group.key, ids(group.players)]), [
    ['B1K', [3]], ['B1M', [2]], ['B2K', [1]], ['', [4]],
  ]);
  assert.deepEqual(groupPlayersByCategory([]), []);
});

test('a name or a country is looked for in every category, otherwise the category decides', () => {
  assert.deepEqual(ids(filterPlayersList(people, { category: 'B1K' })), [3]);
  assert.deepEqual(ids(filterPlayersList(people, { category: 'B1K', search: 'lis' })), [1, 2]);
  assert.deepEqual(ids(filterPlayersList(people, { country: 'de', search: 'lis' })), [2]);
  assert.deepEqual(ids(filterPlayersList(people)), [1, 2, 3, 4]);
});

test('choosing a category clears the search and the country', () => {
  const view = createPlayersView();
  Object.assign(view, { allPlayers: people, playerSearch: 'lis', playerCountry: 'DE' });
  view.filterPlayers();
  assert.equal(view.playerCategoryChosen(''), false);
  view.choosePlayerCategory('B2K');
  assert.deepEqual([view.playerSearch, view.playerCountry, ids(view.filteredPlayers)], ['', '', [1]]);
  assert.equal(view.playerCategoryChosen('B2K'), true);
});
