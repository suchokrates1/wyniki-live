import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_ZONE, TOURNAMENT_ZONES, zoneOptions } from './timezones.js';

test('the default zone is offered first', () => {
  assert.equal(TOURNAMENT_ZONES[0], DEFAULT_ZONE);
  assert.deepEqual(zoneOptions()[0], { value: 'Europe/Warsaw', label: 'Europe/Warsaw' });
});

test('a zone outside the list stays selectable, and labels read without underscores', () => {
  assert.equal(zoneOptions('America/Mexico_City')[0].label, 'America/Mexico City');
  assert.equal(zoneOptions('Europe/Riga').length, TOURNAMENT_ZONES.length);
});
