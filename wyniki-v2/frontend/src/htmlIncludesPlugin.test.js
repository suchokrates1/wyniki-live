import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { expandHtmlIncludes, htmlIncludesPlugin } from '../htmlIncludesPlugin.js';

function fixture(files) {
  const root = mkdtempSync(path.join(tmpdir(), 'html-includes-'));
  for (const [relative, contents] of Object.entries(files)) {
    const full = path.join(root, relative);
    mkdirSync(path.dirname(full), { recursive: true });
    writeFileSync(full, contents);
  }
  return root;
}

test('an include marker is replaced with the file text', () => {
  const root = fixture({
    'src/pages/public/header.html': '        <header>Live</header>\n',
  });
  const html = '<body>\n<!-- include: src/pages/public/header.html -->\n</body>\n';
  assert.equal(
    expandHtmlIncludes(html, { root }),
    '<body>\n        <header>Live</header>\n</body>\n',
  );
});

test('nested includes expand in order', () => {
  const root = fixture({
    'src/pages/public/schedule.html': 'A\n<!-- include: src/pages/public/day.html -->\nC\n',
    'src/pages/public/day.html': 'B\n',
  });
  const html = '<!-- include: src/pages/public/schedule.html -->\n';
  assert.equal(expandHtmlIncludes(html, { root }), 'A\nB\nC\n');
});

test('a missing include file fails', () => {
  const root = fixture({});
  assert.throws(
    () => expandHtmlIncludes('<!-- include: src/pages/public/missing.html -->', { root }),
    /Missing HTML include: src\/pages\/public\/missing.html/,
  );
});

test('an unused or malformed include marker fails', () => {
  const root = fixture({
    'src/pages/public/header.html': '<header></header>\n',
  });
  assert.throws(
    () => expandHtmlIncludes('<!-- include: -->', { root }),
    /Unused HTML include marker/,
  );
  assert.throws(
    () => expandHtmlIncludes('<!-- include src/pages/public/header.html -->', { root }),
    /Unused HTML include marker/,
  );
});

test('an include cycle fails', () => {
  const root = fixture({
    'src/pages/public/a.html': '<!-- include: src/pages/public/b.html -->\n',
    'src/pages/public/b.html': '<!-- include: src/pages/public/a.html -->\n',
  });
  assert.throws(
    () => expandHtmlIncludes('<!-- include: src/pages/public/a.html -->', { root }),
    /HTML include cycle/,
  );
});

test('dollar sequences in a partial are inserted literally', () => {
  const root = fixture({
    'src/pages/public/price.html': 'cost $& $1 $$ $` $\'\n',
  });
  const html = '<!-- include: src/pages/public/price.html -->\n';
  assert.equal(
    expandHtmlIncludes(html, { root }),
    'cost $& $1 $$ $` $\'\n',
  );
});

test('the plugin rewrites index.html and leaves other pages alone', () => {
  const root = fixture({
    'src/pages/public/header.html': '<header>Public</header>',
  });
  const plugin = htmlIncludesPlugin({ root });
  const handler = plugin.transformIndexHtml.handler;
  assert.equal(plugin.transformIndexHtml.order, 'pre');
  const source = '<!-- include: src/pages/public/header.html -->';
  assert.equal(
    handler(source, { filename: path.join(root, 'index.html'), path: '/index.html' }),
    '<header>Public</header>',
  );
  assert.equal(
    handler(source, { filename: path.join(root, 'office.html'), path: '/office.html' }),
    source,
  );
});

test('the plugin reads files from disk', () => {
  const root = fixture({
    'src/pages/public/footer.html': '<footer></footer>',
  });
  assert.equal(
    expandHtmlIncludes('<!-- include: src/pages/public/footer.html -->', {
      root,
      readFile: (file) => readFileSync(file, 'utf8'),
    }),
    '<footer></footer>',
  );
});
