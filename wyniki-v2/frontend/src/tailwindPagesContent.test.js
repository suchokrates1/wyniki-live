import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import pagesConfig from '../tailwind.pages.config.js';

const FRONTEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function walkFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const next = path.join(dir, entry.name);
    if (entry.isDirectory()) return walkFiles(next);
    return [next];
  });
}

function htmlFiles(dir) {
  return walkFiles(dir).filter((file) => file.endsWith('.html'));
}

function posixRel(file) {
  return path.relative(FRONTEND, file).split(path.sep).join('/');
}

function globToRegExp(pattern) {
  const source = String(pattern).replace(/^\.\//, '');
  let regex = '^';
  for (let i = 0; i < source.length; i += 1) {
    const char = source[i];
    if (char === '*' && source[i + 1] === '*') {
      regex += '.*';
      i += 1;
      if (source[i + 1] === '/') i += 1;
    } else if (char === '*') {
      regex += '[^/]*';
    } else if ('\\.[]{}()+-?^$|'.includes(char)) {
      regex += `\\${char}`;
    } else {
      regex += char;
    }
  }
  return new RegExp(`${regex}$`);
}

function pagePartials() {
  return [
    path.join(FRONTEND, 'admin.html'),
    path.join(FRONTEND, 'office.html'),
    ...htmlFiles(path.join(FRONTEND, 'src/admin')),
    ...htmlFiles(path.join(FRONTEND, 'src/modules/office')),
  ].map(posixRel);
}

function scannedFiles() {
  const files = [
    path.join(FRONTEND, 'admin.html'),
    path.join(FRONTEND, 'office.html'),
    path.join(FRONTEND, 'index.html'),
    path.join(FRONTEND, 'organizer.html'),
    ...walkFiles(path.join(FRONTEND, 'src')),
  ].map(posixRel);
  const matchers = pagesConfig.content.map(globToRegExp);
  return files.filter((file) => matchers.some((matcher) => matcher.test(file)));
}

test('admin and office partials are in the Tailwind content list', () => {
  const scanned = new Set(scannedFiles());
  const missing = pagePartials().filter((file) => !scanned.has(file));
  assert.deepEqual(missing, [], `Tailwind pages config does not scan: ${missing.join(', ')}`);
});

test('the admin and office stylesheet does not scan organizer or public partials', () => {
  const leaked = scannedFiles().filter((file) =>
    file.endsWith('.html') && (
      file.startsWith('src/organizer/')
      || file.startsWith('src/partials/')
      || file.startsWith('src/pages/public/')
    ),
  );
  assert.deepEqual(leaked, [], `Organizer or public HTML leaked into the pages scan: ${leaked.join(', ')}`);
});
