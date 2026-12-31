// How Cloudflare hosts the dashboard. Read by cf, Cloudflare's command line tool.
// CI builds dist/ and deploys it with `cf deploy ./dist`, so the build-time settings (VITE_USE_REAL_API,
// VITE_API_BASE_URL) come from GitHub repository secrets (see ci-cd.yml).
import { defineConfig } from 'cf/config';

export default defineConfig({
  worker: {
    name: 'net-traffic-site',
    compatibilityDate: '2026-12-31',
    // Every deploy points this address at the Worker, taking it over from whatever held it before.
    domains: ['net-traffic.andernet.dev'],
    // No server code runs, and Cloudflare serves files like these for free.
    assets: {
      // The app picks the page from the address, so every address gets index.html.
      notFoundHandling: 'single-page-application',
    },
  },
});
