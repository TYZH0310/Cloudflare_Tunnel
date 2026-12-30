import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  use: { baseURL: 'http://127.0.0.1:18090', locale: 'en-US', trace: 'retain-on-failure', channel: 'msedge' },
});
