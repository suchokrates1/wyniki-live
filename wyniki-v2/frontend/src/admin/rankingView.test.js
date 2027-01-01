import assert from 'node:assert/strict';
import test from 'node:test';

import { categoryName, problemText } from './rankingProblems.js';
import { moveText, today } from './rankingView.js';

test('a category code reads as words', () => {
  assert.equal(categoryName('B1K'), 'Kobiety B1');
  assert.equal(categoryName('B4M'), 'Mężczyźni B4');
});

test('movement is said, not only drawn', () => {
  assert.equal(moveText({ place: 2, previous_place: null }), 'nowy');
  assert.equal(moveText({ place: 2, previous_place: 5 }), 'w górę o 3');
  assert.equal(moveText({ place: 5, previous_place: 2 }), 'w dół o 3');
  assert.equal(moveText({ place: 5, previous_place: 5 }), 'bez zmian');
});

test('a problem names the tournament and what to do; an unknown one still reads', () => {
  assert.match(problemText({ code: 'unknown_tier', tournament: 'Hill Open', value: 'HUGE' }), /Hill Open: ranga „HUGE” nie istnieje/);
  assert.match(problemText({ code: 'unknown_tier', tournament: 'Hill Open', value: '' }), /nie ma rangi/);
  assert.match(problemText({ code: 'no_source', player: 'Ada North', tournament: 'Hill Open', draw: 'B1K' }), /Ada North, Hill Open \(Kobiety B1\)/);
  assert.match(problemText({ code: 'too_many_events', tournament: 'Hill Open, North Cup', value: 'NO 2026: 2 > 1' }), /\(NO 2026: 2 przy limicie 1\): Hill Open, North Cup\./);
  assert.match(problemText({ code: 'new', player: 'Ada North', tournament: 'Hill Open' }), /nie udało się/);
});

test('the day offered is the local one', () => {
  assert.equal(today(new Date(2027, 0, 5, 0, 30)), '2027-01-05');
});
