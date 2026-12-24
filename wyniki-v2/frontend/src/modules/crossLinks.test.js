import assert from 'node:assert/strict';
import test from 'node:test';
import { indexFromPlayerList, mergePlayerIndex, scheduleMatchLink, sidePeople } from './crossLinks.js';

const index = mergePlayerIndex(
  { 'Anna Nowak': { player_id: 5, global_player_id: 12 }, 'Bez Profilu': { country: 'PL' } },
  indexFromPlayerList([{ name: 'Anna Nowak', global_player_id: 99 }, { name: 'Ewa Kowalska', global_player_id: 7 }]),
);

test('the tournament directory wins over the global list, and nobody without an id gets a link', () => {
  assert.equal(index['Anna Nowak'].global_player_id, 12);
  assert.equal(index['Ewa Kowalska'].global_player_id, 7);
  assert.equal(index['Bez Profilu'], undefined);
});

test('a hidden public profile from the global list stays unlinked', () => {
  const hidden = indexFromPlayerList([{ name: 'Iga Testowa', global_player_id: 4, profile_hidden: true }]);
  assert.deepEqual(sidePeople('Iga Testowa', hidden), [{ name: 'Iga Testowa', href: '' }]);
});

test('a pair is linked person by person; an unknown name stays text', () => {
  assert.deepEqual(sidePeople('Anna Nowak / Ewa Kowalska', index), [
    { name: 'Anna Nowak', href: '#players/global/12' },
    { name: 'Ewa Kowalska', href: '#players/global/7' },
  ]);
  assert.deepEqual(sidePeople('Ktoś Nieznany', index), [{ name: 'Ktoś Nieznany', href: '' }]);
  assert.deepEqual(sidePeople('', index), []);
});

test('a surname in the schedule is linked through the full name it stands for', () => {
  const resolve = (name) => (name === 'Nowak' ? 'Anna Nowak' : name);
  assert.deepEqual(sidePeople('Nowak', index, resolve), [{ name: 'Anna Nowak', href: '#players/global/12' }]);
});

test('a match on court leads to the court, a finished one to its result, a planned one nowhere', () => {
  assert.deepEqual(scheduleMatchLink({ match_status: 'in_progress', court_id: 'k2', match_id: 4 }), { kind: 'live', href: '#live/court/k2' });
  assert.deepEqual(scheduleMatchLink({ status: 'completed', match_status: 'finished', match_id: 4 }), { kind: 'result', href: '#live/history/4' });
  assert.equal(scheduleMatchLink({ status: 'planned', court_id: 'k2' }), null);
  // a result typed in by the office without a match on the tablet has nothing to open
  assert.equal(scheduleMatchLink({ status: 'completed', has_result: true }), null);
});

test('in a past tournament a finished match opens that tournament\'s results, and nothing is live', () => {
  assert.deepEqual(scheduleMatchLink({ status: 'completed', match_id: 9 }, { tournamentId: '31' }), { kind: 'result', href: '#tournaments/31/matches/9' });
  assert.equal(scheduleMatchLink({ match_status: 'in_progress', court_id: 'k2' }, { tournamentId: '31' }), null);
  assert.equal(scheduleMatchLink({ match_status: 'in_progress', has_result: true, match_id: 5 }, { tournamentId: '31' }), null);
});
