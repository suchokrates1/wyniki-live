import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatPhaseFromCodes } from './phaseFromCodes.js';

const PL = {
  women: 'Kobiety', men: 'Mężczyźni', doubles: 'Debel',
  final: 'Finał', semifinal: 'Półfinał', quarterfinal: 'Ćwierćfinał',
  round: 'Runda {n}', roundOf: '1/{n} finału',
  placeFor: 'o {number}. miejsce', placesRange: 'o miejsca {from}–{to}',
  consolation: 'Pocieszenie', placeGroup: 'Grupa {n}. miejsc',
  group: 'Faza grupowa', groupRematch: 'Faza grupowa — rewanż',
};
const EN = {
  women: 'Women', men: 'Men', doubles: 'Doubles',
  final: 'Final', semifinal: 'Semifinal', quarterfinal: 'Quarterfinal',
  round: 'Round {n}', roundOf: 'Round of {players}',
  placeFor: 'Match for place {number}', placesRange: 'Places {from}–{to}',
  consolation: 'Consolation', placeGroup: 'Place group {n}',
  group: 'Group stage', groupRematch: 'Group stage — rematch',
};
const DE = {
  men: 'Männer', final: 'Finale', semifinal: 'Halbfinale', quarterfinal: 'Viertelfinale',
  round: 'Runde {n}', roundOf: 'Runde der letzten {players}',
  placeFor: 'Spiel um Platz {number}', placesRange: 'Plätze {from}–{to}',
  consolation: 'Trostrunde', placeGroup: 'Platzgruppe {n}',
  groupRematch: 'Gruppenphase — Rückspiel',
};
const IT = {
  men: 'Uomini', final: 'Finale', semifinal: 'Semifinale', quarterfinal: 'Quarti di finale',
  round: 'Turno {n}', roundOf: 'Turno dei {players}',
  placeFor: 'Partita per il {number}° posto', placesRange: 'Posti {from}–{to}',
  consolation: 'Consolazione', placeGroup: 'Girone dei {n} posti',
};
const ES = {
  men: 'Hombres', final: 'Final', semifinal: 'Semifinal', quarterfinal: 'Cuartos de final',
  round: 'Ronda {n}', roundOf: 'Ronda de {players}',
  placeFor: 'Partido por el puesto {number}', placesRange: 'Puestos {from}–{to}',
  consolation: 'Consolación', placeGroup: 'Grupo del puesto {n}',
};
const FR = {
  men: 'Hommes', final: 'Finale', semifinal: 'Demi-finale', quarterfinal: 'Quart de finale',
  round: 'Tour {n}', roundOf: 'Tour des {players}',
  placeFor: 'Match pour la {number}e place', placesRange: 'Places {from}–{to}',
  consolation: 'Consolante', placeGroup: 'Groupe des {n}es places',
};
const LT = {
  men: 'Vyrai', final: 'Finalas', semifinal: 'Pusfinalis', quarterfinal: 'Ketvirtfinalis',
  round: '{n} ratas', roundOf: '1/{n} finalo',
  placeFor: 'Dėl {number} vietos', placesRange: 'Dėl {from}–{to} vietų',
  consolation: 'Paguoda', placeGroup: '{n} vietų grupė',
  groupRematch: 'Grupių etapas — revanšas',
};

const LANGS = [
  ['pl', PL, 'B1 Mężczyźni — Runda 2', 'Pocieszenie Ćwierćfinał', 'o miejsca 5–8', '1/8 finału', 'B1 — Grupa 1. miejsc'],
  ['en', EN, 'B1 Men — Round 2', 'Consolation Quarterfinal', 'Places 5–8', 'Round of 16', 'B1 — Place group 1'],
  ['de', DE, 'B1 Männer — Runde 2', 'Trostrunde Viertelfinale', 'Plätze 5–8', 'Runde der letzten 16', 'B1 — Platzgruppe 1'],
  ['it', IT, 'B1 Uomini — Turno 2', 'Consolazione Quarti di finale', 'Posti 5–8', 'Turno dei 16', 'B1 — Girone dei 1 posti'],
  ['es', ES, 'B1 Hombres — Ronda 2', 'Consolación Cuartos de final', 'Puestos 5–8', 'Ronda de 16', 'B1 — Grupo del puesto 1'],
  ['fr', FR, 'B1 Hommes — Tour 2', 'Consolante Quart de finale', 'Places 5–8', 'Tour des 16', 'B1 — Groupe des 1es places'],
  ['lt', LT, 'B1 Vyrai — 2 ratas', 'Paguoda Ketvirtfinalis', 'Dėl 5–8 vietų', '1/8 finalo', 'B1 — 1 vietų grupė'],
];

test('a numbered round is named from its code in every language', () => {
  const row = { phase: 'B1 MEN — R2', stage: 'knockout', draw: 'main', round: 'RD2' };
  for (const [lang, labels, expected] of LANGS) {
    assert.equal(formatPhaseFromCodes(row, labels), expected, lang);
  }
});

test('consolation, a place band, a round of 16 and a place group', () => {
  const consolation = { phase: 'B1 Men — 06 Consolation Ćwierćfinał', stage: 'knockout', draw: 'consolation', round: 'QF' };
  const band = { phase: 'B1 Men — o miejsca 5–8', stage: 'knockout', draw: 'main', round: 'P5_8' };
  const roundOf = { phase: 'B1 Men — 1/8 finału', stage: 'knockout', draw: 'main', round: 'R16' };
  const places = { phase: 'B1 — Grupa 1. miejsc', stage: 'group', draw: 'place_group', round: 'PG1' };
  for (const [, labels, , consolationText, bandText, roundText, groupText] of LANGS) {
    assert.equal(formatPhaseFromCodes(consolation, labels, { roundOnly: true }), consolationText);
    assert.equal(formatPhaseFromCodes(band, labels, { roundOnly: true }), bandText);
    assert.equal(formatPhaseFromCodes(roundOf, labels, { roundOnly: true }), roundText);
    assert.equal(formatPhaseFromCodes(places, labels), groupText);
  }
});

test('a group letter stays in the stored label, and a missing code falls back', () => {
  assert.equal(formatPhaseFromCodes({ phase: 'B1 Men — Grupa A', stage: 'group', draw: 'main', round: null }, PL), '');
  assert.equal(formatPhaseFromCodes({ phase: 'Grupowa', stage: 'group', draw: 'main' }, PL), '');
  assert.equal(formatPhaseFromCodes({ phase: 'B1 Men — Finał' }, PL), '');
  assert.equal(
    formatPhaseFromCodes({ phase: 'B2 Mężczyźni o 5. miejsce', stage: 'knockout', draw: 'main', round: 'P5' }, PL),
    '',
  );
  assert.equal(
    formatPhaseFromCodes({ phase: 'Grupowa — Rewanż', stage: 'group', draw: 'main', round: 'RM' }, EN),
    'Group stage — rematch',
  );
});

test('a consolation place round keeps both the draw and the round', () => {
  const row = { phase: 'B1 Men — 08 Consolation 5–8 Runda 2', stage: 'knockout', draw: 'consolation.P5_8', round: 'RD2' };
  assert.equal(formatPhaseFromCodes(row, EN, { roundOnly: true }), 'Consolation Places 5–8 Round 2');
});
