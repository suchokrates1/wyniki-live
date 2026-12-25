import assert from 'node:assert/strict';
import test from 'node:test';
import { narrowCountries } from './rankingCountries.js';

const options = [
  { code: 'DE', name: 'Niemcy' }, { code: 'ES', name: 'Hiszpania' }, { code: 'GB', name: 'Wielka Brytania' },
  { code: 'LT', name: 'Litwa' }, { code: 'PL', name: 'Polska' }, { code: 'SK', name: 'Słowacja' },
];
const codes = (query) => narrowCountries(options, query, 'pl').map((option) => option.code);

test('countries go by name and narrow while typing, without diacritics', () => {
  assert.deepEqual(codes(''), ['ES', 'LT', 'DE', 'PL', 'SK', 'GB']);
  assert.deepEqual(codes('slow'), ['SK']);
  assert.deepEqual(codes(' BRYT'), ['GB']);
  assert.deepEqual(codes('xyz'), []);
});
