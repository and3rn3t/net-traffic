# CLAUDE.md — NetInsight (net-traffic)

**Read `AGENTS.md` first** — it holds the architecture, commands, conventions, schema gotcha
and deploy flow. This file only adds Claude-specific notes.

React dashboard on Cloudflare + FastAPI/Scapy backend on a Raspberry Pi 5. npm, not pnpm.

## Claude-specific notes

- Frontend done gate: `npm run validate && npm run test:run`. Backend: `cd backend && ruff check . && ruff format --check . && python -m pytest`.
- Schema changes touch both `services/storage/base.py` and `utils/migrations.py`.
- Pushing to `main` deploys the frontend — don't commit or push unless asked; never SSH to
  the Pi or restart its services unprompted.
- When a Cloudflare MCP connector is available, use it to inspect the `net-traffic-site`
  Worker rather than guessing from `cloudflare.config.ts`.
