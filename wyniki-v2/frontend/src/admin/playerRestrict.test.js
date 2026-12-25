import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { defaultRestrictDraft, restrictionNotes } from './playerRestrict.js';

test('birth date and photo start checked; country and profile stay off until stored', () => {
  assert.deepEqual(defaultRestrictDraft({ flags: {} }), {
    birth_date: true,
    photo: true,
    country: false,
    profile_hidden: false,
  });
  assert.deepEqual(defaultRestrictDraft({ flags: { country: true, profile_hidden: true } }), {
    birth_date: false,
    photo: false,
    country: true,
    profile_hidden: true,
  });
});

test('restricted fields are named in text', () => {
  assert.equal(
    restrictionNotes({ restrictions: { birth_date: true, photo: false, country: true, profile_hidden: true } }),
    'data urodzenia ograniczona, kraj ograniczony, profil publiczny ukryty',
  );
});

test('a missing country leaves no flag image and no empty announcement', () => {
  const list = readFileSync(new URL('../pages/public/playersTable.html', import.meta.url), 'utf8');
  const profile = readFileSync(new URL('../partials/playerProfile.html', import.meta.url), 'utf8');
  const entries = readFileSync(new URL('../partials/entryList.html', import.meta.url), 'utf8');
  const groups = readFileSync(new URL('../partials/bracketGroups.html', import.meta.url), 'utf8');
  assert.match(list, /<img x-show="p.country"/);
  assert.match(profile, /x-show="p.country"/);
  assert.match(profile, /x-show="rival.country"/);
  assert.match(entries, /x-show="entry.country"/);
  assert.match(groups, /x-show="row.country"/);
});

test('a hidden public profile is plain text on the player list', () => {
  const list = readFileSync(new URL('../pages/public/playersTable.html', import.meta.url), 'utf8');
  assert.match(list, /<a x-show="!p\.profile_hidden"/);
  assert.match(list, /class="rk-plain" x-show="p\.profile_hidden"/);
});
