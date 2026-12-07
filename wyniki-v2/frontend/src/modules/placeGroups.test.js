import assert from 'node:assert/strict';
import test from 'node:test';
import { buildCategoryPanel } from './bracketPanelModel.js';
import { placeGroupRank, placeGroupTable, podiumFromPlaceGroups, splitPlaceGroupRounds } from './placeGroups.js';

function tb(player1, player2, winner, left, right) {
  return {
    player1,
    player2,
    winner,
    sets: [{ g1: left, g2: right, stb: true }],
  };
}

test('a place group is the round robin named Grupa N. miejsc', () => {
  assert.equal(placeGroupRank('B1 — Grupa 1. miejsc'), 1);
  assert.equal(placeGroupRank('B1 — Grupa 3. miejsc'), 3);
  assert.equal(placeGroupRank('B3 — Półfinał'), null);
  assert.equal(placeGroupRank('B3 — Finał'), null);
  assert.equal(placeGroupRank('B1 — o 3. miejsce'), null);
});

test('first-place group takes 1–3 and the tie-break points break a circle', () => {
  const table = placeGroupTable({
    phase: 'B1 — Grupa 1. miejsc',
    slots: [
      tb('Anna', 'Beata', 'Anna', 10, 4),
      tb('Beata', 'Celina', 'Beata', 10, 6),
      tb('Celina', 'Anna', 'Celina', 10, 8),
    ],
  });
  assert.equal(table.complete, true);
  assert.equal(table.tiebreak, false);
  // Everyone is 1–1. Anna +4, then Beata beats Celina.
  assert.deepEqual(table.standings.map((row) => [row.place, row.name, row.wins, row.games_won, row.games_lost]), [
    [1, 'Anna', 1, 18, 14],
    [2, 'Beata', 1, 14, 16],
    [3, 'Celina', 1, 16, 18],
  ]);
});

test('second-place group continues at place 4, and an open group gives no medals', () => {
  const first = placeGroupTable({
    phase: 'B1 — Grupa 1. miejsc',
    slots: [
      tb('Anna', 'Beata', 'Anna', 10, 2),
      tb('Anna', 'Celina', '', 0, 0),
      tb('Beata', 'Celina', '', 0, 0),
    ],
  });
  const second = placeGroupTable({
    phase: 'B1 — Grupa 2. miejsc',
    slots: [
      tb('Dora', 'Ewa', 'Dora', 10, 7),
      tb('Dora', 'Fela', 'Dora', 10, 1),
      tb('Ewa', 'Fela', 'Ewa', 10, 3),
    ],
  });
  assert.equal(first.complete, false);
  assert.deepEqual(second.standings.map((row) => [row.place, row.name]), [[4, 'Dora'], [5, 'Ewa'], [6, 'Fela']]);
  assert.equal(podiumFromPlaceGroups([first, second]).length, 0);

  const done = placeGroupTable({
    phase: 'B1 — Grupa 1. miejsc',
    slots: [
      tb('Anna', 'Beata', 'Anna', 10, 2),
      tb('Anna', 'Celina', 'Anna', 10, 3),
      tb('Beata', 'Celina', 'Beata', 10, 4),
    ],
  });
  const podium = podiumFromPlaceGroups([done]);
  assert.deepEqual(podium.map((entry) => entry.player), ['Anna', 'Beata', 'Celina']);
  assert.equal(podium[0].place, '1.');
});

test('the bracket shows the place groups as tables and keeps a real final in the draw', () => {
  const panel = buildCategoryPanel({
    name: 'B1',
    groups: [{
      name: 'B1 — Grupa A',
      play_format: 'groups_knockout',
      standings: [{ name: 'Anna', wins: 2, losses: 0 }],
      matches: [],
    }],
    knockout: [
      { phase: 'B1 — Grupa 1. miejsc', slots: [tb('Anna', 'Beata', '', 0, 0), tb('Anna', 'Celina', '', 0, 0), tb('Beata', 'Celina', '', 0, 0)] },
      { phase: 'B3 — Finał', slots: [{ player1: 'X', player2: 'Y', winner: 'X', sets: [{ g1: 4, g2: 1 }] }] },
    ],
  });
  assert.deepEqual(panel.groups.map((group) => group.name), ['B1 — Grupa A', 'B1 — Grupa 1. miejsc']);
  assert.equal(panel.groups[1].tiebreak, false);
  assert.deepEqual(panel.groups[1].rows.map((row) => row.pos), [1, 2, 3]);
  assert.equal(panel.extras.length, 0);
  assert.equal(panel.main?.kind, 'main');
  assert.equal(panel.podium.length, 0);
});

test('place rounds leave the knockout list', () => {
  const split = splitPlaceGroupRounds([
    { phase: 'B1 — Grupa 2. miejsc', slots: [] },
    { phase: 'B3 — Półfinał', slots: [] },
    { phase: 'B1 — Grupa 1. miejsc', slots: [] },
  ]);
  assert.deepEqual(split.rounds.map((round) => round.phase), ['B1 — Grupa 1. miejsc', 'B1 — Grupa 2. miejsc']);
  assert.deepEqual(split.knockout.map((round) => round.phase), ['B3 — Półfinał']);
});
