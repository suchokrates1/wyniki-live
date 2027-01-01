import assert from 'node:assert/strict';
import test from 'node:test';
import { applyHashRoute, buildHashFromState } from './routing.js';

function fakeApp(extra = {}) {
  const calls = [];
  const stub = (name) => () => calls.push(name);
  return {
    calls,
    fetchBracket: stub('fetchBracket'), fetchSchedule: stub('fetchSchedule'), fetchHistory: stub('fetchHistory'),
    fetchInitialData: stub('fetchInitialData'), fetchTournaments: stub('fetchTournaments'), onTournamentSelected: stub('onTournamentSelected'),
    fetchAllPlayers: stub('fetchAllPlayers'), fetchPlayerProfile: stub('fetchPlayerProfile'),
    fetchRanking: stub('fetchRanking'),
    ...extra,
  };
}

test('ranking routes keep the category in the hash both ways', () => {
  assert.equal(buildHashFromState({ activeTab: 'ranking', rankingCategory: '' }), 'ranking');
  assert.equal(buildHashFromState({ activeTab: 'ranking', rankingCategory: 'B1K' }), 'ranking/B1K');
  const app = fakeApp();
  applyHashRoute(app, '#ranking/B2M');
  assert.equal(app.activeTab, 'ranking');
  assert.equal(app.rankingCategory, 'B2M');
  assert.ok(app.calls.includes('fetchRanking'));
});
