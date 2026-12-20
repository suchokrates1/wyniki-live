// Build-time HTML includes for the public page. A marker such as
// `<!-- include: src/pages/public/header.html -->` is replaced with that file
// before Vite touches index.html, in dev and in the production build.

import { readFileSync } from 'node:fs';
import path from 'node:path';

const MARKER = /<!-- include: ([^\s>]+) -->/g;
const ANY_INCLUDE = /<!--\s*include\b/;

function isPublicIndex(ctx) {
  const filename = String(ctx?.filename || '').replace(/\\/g, '/');
  const publicPath = String(ctx?.path || '');
  return filename.endsWith('/index.html') || publicPath === '/' || publicPath === '/index.html';
}

function resolveInclude(root, relative, fromFile) {
  if (!relative || path.isAbsolute(relative) || relative.split(/[\\/]/).includes('..')) {
    throw new Error(`HTML include path is not allowed: ${relative} (from ${fromFile})`);
  }
  const resolved = path.resolve(root, relative);
  const rootResolved = path.resolve(root);
  if (resolved !== rootResolved && !resolved.startsWith(rootResolved + path.sep)) {
    throw new Error(`HTML include path is not allowed: ${relative} (from ${fromFile})`);
  }
  return resolved;
}

function lineMarker(line) {
  const trimmed = line.endsWith('\n') ? line.slice(0, -1) : line;
  const body = trimmed.endsWith('\r') ? trimmed.slice(0, -1) : trimmed;
  const match = body.match(/^[ \t]*<!-- include: ([^\s>]+) -->[ \t]*$/);
  return match ? match[1] : null;
}

function expandIncludes(html, { root, readFile, trail, fromFile }) {
  const leftoverProbe = html.replace(MARKER, '');
  if (ANY_INCLUDE.test(leftoverProbe)) {
    throw new Error(`Unused HTML include marker in ${fromFile}`);
  }

  const parts = html.split(/(\n)/);
  const lines = [];
  for (let i = 0; i < parts.length; i += 2) {
    lines.push(parts[i] + (parts[i + 1] || ''));
  }

  let output = '';
  for (const line of lines) {
    const relative = lineMarker(line);
    if (!relative) {
      if (ANY_INCLUDE.test(line)) {
        throw new Error(`Unused HTML include marker in ${fromFile}`);
      }
      output += line;
      continue;
    }
    const resolved = resolveInclude(root, relative, fromFile);
    if (trail.includes(resolved)) {
      throw new Error(`HTML include cycle: ${[...trail, resolved].join(' → ')}`);
    }
    let partial;
    try {
      partial = readFile(resolved);
    } catch (error) {
      if (error && error.code === 'ENOENT') {
        throw new Error(`Missing HTML include: ${relative} (from ${fromFile})`);
      }
      throw error;
    }
    output += expandIncludes(partial, {
      root,
      readFile,
      trail: [...trail, resolved],
      fromFile: relative,
    });
  }

  if (ANY_INCLUDE.test(output)) {
    throw new Error(`Unused HTML include marker in ${fromFile}`);
  }
  return output;
}

export function expandHtmlIncludes(html, options = {}) {
  const root = options.root || process.cwd();
  const readFile = options.readFile || ((file) => readFileSync(file, 'utf8'));
  return expandIncludes(String(html || ''), {
    root,
    readFile,
    trail: options.trail || [],
    fromFile: options.fromFile || 'index.html',
  });
}

export function htmlIncludesPlugin(options = {}) {
  const root = options.root || process.cwd();
  return {
    name: 'html-includes',
    transformIndexHtml: {
      order: 'pre',
      handler(html, ctx) {
        if (!isPublicIndex(ctx)) return html;
        return expandHtmlIncludes(html, { root, fromFile: 'index.html' });
      },
    },
  };
}
