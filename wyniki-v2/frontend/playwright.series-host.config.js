import { defineConfig, devices } from '@playwright/test';

// Public page on a series host: Flask serves the branded shell for tour.example.
const port = Number(process.env.SERIES_HOST_PORT) || 18831;

export default defineConfig({
  testDir: './e2e/series-host',
  testMatch: '**/*.spec.js',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 60_000,
  reporter: [['list']],
  use: {
    baseURL: `http://tour.example:${port}`,
    locale: 'pl-PL',
    contextOptions: { reducedMotion: 'reduce' }, // checks look at a page at rest; motion.spec.js turns movement on
    launchOptions: {
      args: ['--host-resolver-rules=MAP tour.example 127.0.0.1'],
    },
  },
  webServer: {
    command: 'node scripts/series-host-e2e.mjs',
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: false,
    timeout: 30_000,
    env: { SERIES_HOST_PORT: String(port) },
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } } },
    { name: 'desktop-dark', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 }, colorScheme: 'dark' } },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
    { name: 'phone-dark', use: { ...devices['Pixel 7'], colorScheme: 'dark' } },
  ],
});
