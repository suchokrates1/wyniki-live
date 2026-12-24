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
    launchOptions: {
      args: ['--host-resolver-rules=MAP tour.example 127.0.0.1'],
    },
  },
  webServer: {
    command: `SERIES_HOST_PORT=${port} PYTHONPATH=.. ../.venv/bin/python ../scripts/series_host_e2e.py`,
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: false,
    timeout: 30_000,
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } } },
    { name: 'desktop-dark', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 }, colorScheme: 'dark' } },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
    { name: 'phone-dark', use: { ...devices['Pixel 7'], colorScheme: 'dark' } },
  ],
});
