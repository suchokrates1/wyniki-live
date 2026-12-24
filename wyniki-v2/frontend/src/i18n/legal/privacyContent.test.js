import assert from 'node:assert/strict';
import { test } from 'node:test';
import { SUPPORTED_LANGUAGES } from '../locale.js';
import {
  PRIVACY_SECTION_IDS,
  getPrivacyContent,
  privacySectionIds,
} from './privacyContent.js';

function collectEmpty(value, prefix = '') {
  if (Array.isArray(value)) {
    return value.flatMap((item, index) => collectEmpty(item, `${prefix}[${index}]`));
  }
  if (value && typeof value === 'object') {
    return Object.entries(value).flatMap(([key, child]) => (
      collectEmpty(child, prefix ? `${prefix}.${key}` : key)
    ));
  }
  return typeof value === 'string' && !value.trim() ? [prefix] : [];
}

test('every language has the same privacy section ids', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    assert.deepEqual(privacySectionIds(lang), [...PRIVACY_SECTION_IDS], lang);
  }
});

test('privacy content has no empty strings', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    const empty = collectEmpty(getPrivacyContent(lang));
    assert.deepEqual(empty, [], lang);
  }
});

test('every language says the app stores ANDROID_ID and the device model', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    const text = JSON.stringify(getPrivacyContent(lang));
    assert.match(text, /ANDROID_ID/, lang);
    assert.match(text, /mod[eè]l/i, lang);
  }
});

test('cookie section keeps the analityka anchor', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    const cookies = getPrivacyContent(lang).sections.find((item) => item.id === 'analityka');
    assert.ok(cookies, lang);
    assert.ok(cookies.heading);
    assert.ok(cookies.paragraphs.some((paragraph) => /stats\.dawidsuchodolski\.pl/i.test(paragraph)), lang);
  }
});

test('no language promises to replace a player name with a label', () => {
  for (const lang of SUPPORTED_LANGUAGES) {
    const rights = getPrivacyContent(lang).sections.find((item) => item.id === 'rights');
    assert.doesNotMatch(JSON.stringify(rights), /[„“«‘"]\s?\p{L}+ 1\s?["”“»’]/u, lang);
  }
});
