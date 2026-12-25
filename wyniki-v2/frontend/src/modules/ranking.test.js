import assert from 'node:assert/strict';
import test from 'node:test';
import { SUPPORTED_LANGUAGES } from '../i18n/locale.js';
import { applyTranslationPatches } from '../i18n/runtime.js';
import { TRANSLATIONS, TRANSLATION_PATCHES } from '../i18n/translations.js';
import { movementText, searchRankingCategories, searchRankingRows } from './ranking.js';
import { playerNameMatches } from './players.js';
import { decideStartPage } from './startPage.js';

applyTranslationPatches(TRANSLATIONS, TRANSLATION_PATCHES);

test('movement text covers up, down, same and new in every language, with plurals', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    const texts = TRANSLATIONS[lang].ranking;
    assert.equal(movementText(lang, 3, 5, texts), texts.upForms[lang === 'pl' || lang === 'lt' ? 'few' : 'other'].replace('{n}', '2'), lang);
    assert.equal(movementText(lang, 4, 3, texts), texts.downForms.one.replace('{n}', '1'), lang);
    assert.equal(movementText(lang, 2, 2, texts), texts.same, lang);
    assert.equal(movementText(lang, 1, null, texts), texts.new, lang);
    const many = movementText(lang, 1, 6, texts);
    assert.ok(many.includes('5'), lang);
    assert.notEqual(many, movementText(lang, 3, 5, texts), `${lang} plural`);
  }
});

test('ranking search reuses player matching: any order and no diacritics', () => {
  assert.equal(playerNameMatches({ name: 'Łukasz Nowak' }, 'lukasz'), true);
  assert.equal(playerNameMatches({ name: 'Łukasz Nowak' }, 'nowak lukasz'), true);
  const ranking = {
    categories: [{
      code: 'B1K',
      rows: [
        { name: 'Łukasz Nowak', country: 'PL', place: 1 },
        { name: 'Ada North', country: 'DE', place: 2 },
      ],
    }],
  };
  assert.equal(searchRankingRows(ranking, { search: 'lukasz' }).length, 1);
  assert.equal(searchRankingRows(ranking, { country: 'DE' })[0].name, 'Ada North');
  ranking.categories.push({ code: 'B2K', rows: [{ name: 'Eve South', country: 'PL', place: 7 }, { name: 'Mia West', country: 'PL', place: 10 }] });
  const polish = searchRankingCategories(ranking, { country: 'PL' });
  assert.deepEqual(polish.map((item) => [item.code, item.top.map((row) => row.place)]), [['B1K', [1]], ['B2K', [7, 10]]]);
  assert.deepEqual(searchRankingCategories(ranking, { country: 'DE' }).map((item) => item.code), ['B1K'], 'no empty headings');
});

test('the start page is decided once, and only from the bare address', () => {
  const base = {
    hash: '', firstDataArrived: true, visitorChose: false, alreadyDecided: false,
    serverUnreachable: false, hasActiveTournament: false, hasRanking: false,
  };
  assert.equal(decideStartPage({ ...base, firstDataArrived: false }), null, 'slow answer waits');
  assert.equal(decideStartPage({ ...base, hash: '#players' }), null, 'a hash opens what it says');
  assert.equal(decideStartPage({ ...base, visitorChose: true }), null, 'a visitor who clicked first stays');
  assert.equal(decideStartPage({ ...base, alreadyDecided: true }), null);
  assert.equal(decideStartPage({ ...base, serverUnreachable: true }), null, 'unreachable keeps today');
  assert.equal(decideStartPage({ ...base, hasActiveTournament: true, hasRanking: true }), 'live');
  assert.equal(decideStartPage({ ...base, hasRanking: true }), 'ranking');
  assert.equal(decideStartPage(base), 'tournaments');
});
