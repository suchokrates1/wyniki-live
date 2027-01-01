/* Static + mock-API server for the public a11y scan (CI-friendly, no backend).
   Serves the built frontend from ../../wyniki/static and answers the public
   API endpoints from scripts/a11y-fixtures/*.json so data-dependent routes
   (live scores with an active match, tournaments, bracket, schedule) render. */
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { join, extname, normalize, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const STATIC = normalize(join(__dirname, '..', '..', 'wyniki', 'static'));
const FIXTURES = join(__dirname, 'a11y-fixtures');

const TYPES = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.svg':'image/svg+xml', '.json':'application/json', '.png':'image/png', '.ico':'image/x-icon', '.woff2':'font/woff2', '.map':'application/json' };

// Public API path -> fixture file
const API_MAP = {
  '/api/snapshot': 'snapshot.json',
  '/api/history': 'history.json',
  '/api/tournament/list': 'tournament-list.json',
  '/api/tournament/bracket': 'tournament-bracket.json',
  '/api/tournament/schedule': 'tournament-schedule.json',
  '/api/tournament/info': 'tournament-info.json',
  '/api/players/all': 'players-all.json',
  '/api/ranking': 'ranking.json',
};

async function serveFixture(res, file) {
  try {
    const body = await readFile(join(FIXTURES, file));
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' });
    res.end(body);
  } catch {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('null');
  }
}

export function start(port = 8811) {
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://localhost:${port}`);
    const p = decodeURIComponent(url.pathname);

    if (p.startsWith('/api/')) {
      if (p === '/api/stream') { // SSE: keep open, send nothing (app falls back to polling)
        res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive' });
        res.write(':ok\n\n');
        return; // intentionally left open
      }
      if (API_MAP[p]) return serveFixture(res, API_MAP[p]);
      // one tournament's pages and a player profile reuse the same sample data
      const tournamentPage = p.match(/^\/api\/tournament\/\d+\/(history|bracket|schedule|info)$/);
      if (tournamentPage) return serveFixture(res, { history: 'history.json', bracket: 'tournament-bracket.json', schedule: 'tournament-schedule.json', info: 'tournament-info.json' }[tournamentPage[1]]);
      if (/^\/api\/players\/\d+\/profile$/.test(p)) return serveFixture(res, 'player-profile.json');
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end('null');
      return;
    }

    const mapped = p === '/' ? '/index.html'
      : (p === '/privacy' || p === '/privacy/') ? '/privacy.html'
      : (p === '/admin' || p === '/admin/') ? '/admin.html'
      : (p === '/admin/login' || p === '/admin/login/' || p === '/admin/invite') ? '/admin-login.html'
      : (p === '/organizer' || p === '/organizer/') ? '/organizer.html'
      : (p === '/organizer/login' || p === '/organizer/invite') ? '/organizer-login.html'
      : (p === '/panel' || p === '/panel/') ? '/panel.html'
      : p.startsWith('/overlay/') ? '/overlay.html' // as Flask serves /overlay/<id> and /overlay/<slot>/<id>
      : p;
    const file = normalize(join(STATIC, mapped));
    if (!file.startsWith(STATIC)) { res.writeHead(403); res.end('forbidden'); return; }
    try {
      const s = await stat(file);
      if (s.isDirectory()) throw new Error('dir');
      let body = await readFile(file);
      // ?features=court-next stamps the same meta tag the Flask index adds for PUBLIC_FEATURES
      const features = (url.searchParams.get('features') || '').split(',').filter((f) => /^[a-z0-9-]+$/.test(f));
      if (mapped === '/index.html' && features.length) {
        body = body.toString('utf8').replace('</head>', `<meta name="bt-features" content="${features.join(' ')}">
</head>`);
      }
      res.writeHead(200, { 'content-type': TYPES[extname(file)] || 'application/octet-stream', 'cache-control': 'no-store' });
      res.end(body);
    } catch {
      try { // SPA fallback
        const body = await readFile(join(STATIC, 'index.html'));
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        res.end(body);
      } catch { res.writeHead(404); res.end('not found'); }
    }
  });
  return new Promise((resolve) => server.listen(port, () => {
    console.log(`a11y mock server: http://localhost:${port} (static: ${STATIC})`);
    resolve(server);
  }));
}

// Run standalone: `node scripts/a11y-mock-server.mjs [port]`
if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.endsWith('a11y-mock-server.mjs')) {
  start(Number(process.argv[2]) || 8811);
}
