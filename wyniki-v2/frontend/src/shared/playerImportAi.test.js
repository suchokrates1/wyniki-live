import assert from 'node:assert/strict';
import test from 'node:test';

import {
  importPreviewOffersAi,
  mergeImportPreviewPlayers,
  nameLooksUnclear,
  playerNeedsAi,
  skippedImportLinesText,
  snapshotImportPlayers,
} from './playerImportAi.js';

test('a missing country alone does not offer AI', () => {
  assert.equal(playerNeedsAi({ first_name: 'Mira', last_name: 'Ostrowska', country: '', warnings: ['Nie rozpoznano kategorii startowej'] }), false);
  assert.equal(playerNeedsAi({ first_name: 'Mira', last_name: '', warnings: [] }), true);
  assert.equal(playerNeedsAi({
    first_name: 'OSTROWSKA Mira (Klub',
    last_name: 'Test)',
    warnings: ['Niepewne imie lub nazwisko - sprawdz znaki lub liczbe slow'],
  }), true);
  assert.equal(playerNeedsAi({
    first_name: 'Mira',
    last_name: 'Ostrowska',
    warnings: ['sprawdz imienia w innym zdaniu'],
  }), false);
  assert.equal(nameLooksUnclear('Mira', 'Ostrowska'), false);
  assert.equal(nameLooksUnclear('1. Mira', 'Ostrowska'), true);
  assert.equal(nameLooksUnclear('OSTROWSKA Mira (Klub', 'Test)'), true);
  assert.equal(skippedImportLinesText([3, 7]), 'Pominięto wiersze: 3, 7. Sprawdź, czy nie ma tam zawodników.');
  assert.equal(skippedImportLinesText([]), '');
  assert.equal(importPreviewOffersAi({
    ai_available: true,
    players: [{ first_name: 'Mira', last_name: 'Ostrowska', country: '' }],
  }), false);
  assert.equal(importPreviewOffersAi({
    ai_available: false,
    players: [{ first_name: '', last_name: 'Ostrowska' }],
  }), false);
  assert.equal(importPreviewOffersAi({
    ai_available: true,
    players: [{ first_name: '', last_name: 'Ostrowska' }],
  }), true);
});

test('manual preview edits survive an AI refresh', () => {
  const baseline = snapshotImportPlayers([
    { line_number: 2, first_name: '', last_name: 'Nowak', category: 'B1', gender: 'K', country: '' },
    { line_number: 3, first_name: 'Piotr', last_name: 'Lis', category: 'B2', gender: 'M', country: 'DE' },
  ]);
  const current = [
    { line_number: 2, first_name: 'Ewa', last_name: 'Nowak', category: 'B1', gender: 'K', country: 'CZ' },
  ];
  const incoming = [
    { line_number: 2, first_name: 'Anna', last_name: 'Nowak', category: 'B1', gender: 'K', country: '' },
    { line_number: 3, first_name: 'Piotr', last_name: 'Lis', category: 'B2', gender: 'M', country: 'DE' },
  ];
  const merged = mergeImportPreviewPlayers(current, incoming, baseline);
  assert.equal(merged.length, 1);
  assert.equal(merged[0].first_name, 'Ewa');
  assert.equal(merged[0].country, 'CZ');
});
