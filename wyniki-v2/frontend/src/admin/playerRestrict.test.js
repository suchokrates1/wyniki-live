import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { defaultRestrictDraft, restrictionNotes } from './playerRestrict.js';
import { createPlayersView } from '../modules/playersView.js';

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
  const list = readFileSync(new URL('../pages/public/players.html', import.meta.url), 'utf8');
  const profile = readFileSync(new URL('../partials/playerProfile.html', import.meta.url), 'utf8');
  const entries = readFileSync(new URL('../partials/entryList.html', import.meta.url), 'utf8');
  const groups = readFileSync(new URL('../partials/bracketGroups.html', import.meta.url), 'utf8');
  assert.match(list, /player-card__flag" x-show="p.country"/);
  assert.match(profile, /x-show="p.country"/);
  assert.match(profile, /x-show="rival.country"/);
  assert.match(entries, /x-show="entry.country"/);
  assert.match(groups, /x-show="row.country"/);
  const view = createPlayersView();
  view.tr = () => ({});
  view.playerListName = (player) => player.name;
  view.matchesCountText = () => '2 mecze';
  const aria = view.playerCardAria({ name: 'Iga Testowa', category: 'B2', country: '', matches_played: 2 });
  assert.equal(aria, 'Iga Testowa – B2 – 2 mecze');
  assert.equal(aria.includes('undefined'), false);
});

test('a hidden public profile is plain text on the player list', () => {
  const list = readFileSync(new URL('../pages/public/players.html', import.meta.url), 'utf8');
  assert.match(list, /p\.profile_hidden \? null : 'button'/);
  assert.match(list, /!p\.profile_hidden && openPlayerProfile/);
});
