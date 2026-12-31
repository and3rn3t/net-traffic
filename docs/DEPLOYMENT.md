# Deployment

NetInsight deploys in two halves (see [ARCHITECTURE.md](./ARCHITECTURE.md) for why):

| Piece | Where | How it ships |
| --- | --- | --- |
| Frontend (React) | Cloudflare Worker `net-traffic-site` → `net-traffic.andernet.dev` | GitHub Actions on push to `main` |
| Backend (FastAPI) | Raspberry Pi 5, systemd `netinsight-backend` | `git pull`, `pip install -r requirements.txt` in the venv, then a service restart on the Pi |
| Public API | Cloudflare Tunnel `netinsight-backend` → `net-backend.andernet.dev` | `cloudflared` systemd service on the Pi |

Pi install (OS prep, venv, systemd unit, capture permissions) is in
[DEPLOYMENT_RASPBERRY_PI.md](./DEPLOYMENT_RASPBERRY_PI.md). This page covers the frontend, the
tunnel, and configuration.

## Frontend: Cloudflare Worker

A Worker (a small program on Cloudflare) named `net-traffic-site` serves the built files. No server
code runs, so there is nothing to bill: Cloudflare serves files like these for free. Its settings
are in `cloudflare.config.ts`, and `cf` is Cloudflare's command line tool, which reads them.

### How CI deploys

`.github/workflows/ci-cd.yml` runs on every push and PR to `main`. On a **push to `main`**,
after unit tests pass, it:

1. Builds `dist/` in GitHub Actions (`npm run build`) with `VITE_API_BASE_URL` and
   `VITE_USE_REAL_API` from **GitHub repository secrets**.
2. Uploads the prebuilt `dist/` with `npx cf deploy ./dist`.

Consequences:

- `VITE_*` values are baked in at CI build time. **Variables set in the Cloudflare dashboard have
  no effect** — change the GitHub secrets and re-run the deploy instead.
- PRs don't get preview deployments; only `main` deploys.
- Pushes that only touch `docs/**` or `*.md` skip CI entirely.

### One-time setup

Repeat only for a fresh account.

1. **API token** — Cloudflare dashboard → My Profile → API Tokens → Create Token → the
   *Edit Cloudflare Workers* template.
2. **GitHub secrets** (Settings → Secrets and variables → Actions):

   | Secret | Value |
   | --- | --- |
   | `CLOUDFLARE_API_TOKEN` | token from step 1 |
   | `CLOUDFLARE_ACCOUNT_ID` | dashboard → account overview sidebar |
   | `VITE_API_BASE_URL` | `https://net-backend.andernet.dev` |
   | `VITE_USE_REAL_API` | `true` |

The first deploy creates the Worker and points `net-traffic.andernet.dev` at it. The address is in
`cloudflare.config.ts`, and so is the rule that every address gets `index.html`, because the app
picks the page itself.

### Manual deploy

```bash
npx cf auth login           # once per computer
VITE_USE_REAL_API=true VITE_API_BASE_URL=https://net-backend.andernet.dev npm run deploy:cloudflare
npm run verify:deployment   # what is live, and since when
```

### Troubleshooting

- **The deploy job fails with an authentication error** — `CLOUDFLARE_ACCOUNT_ID` is wrong, or the
  token can't edit Workers (step 1).
- **Site loads but shows mock data / calls localhost** — the `VITE_*` GitHub secrets were
  missing at build time. Fix the secrets and re-run the workflow.
- **Going back to Cloudflare Pages** — the old `net-traffic` Pages project keeps its last version.
  Remove the address under the Worker's *Domains* in the dashboard, then set it up again under the
  Pages project's *Custom domains*.

## Backend tunnel: Cloudflare Tunnel

`cloudflared` makes an outbound-only connection from the Pi to Cloudflare, so no router ports
are opened, and HTTPS/WSS come for free.

### Setup

Run as the `pi` user — **not** with `sudo` (see troubleshooting below).

```bash
# Install (ARM64)
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64 -o ~/cloudflared
sudo install -m 755 ~/cloudflared /usr/local/bin/cloudflared && rm ~/cloudflared

# Authenticate, create the tunnel and its DNS route
cloudflared tunnel login
cloudflared tunnel create netinsight-backend
cloudflared tunnel route dns netinsight-backend net-backend.andernet.dev

# Write ~/.cloudflared/config.yml, then install the systemd service
./scripts/setup-cloudflared-config.sh
sudo ./scripts/setup-cloudflared-service.sh
```

The resulting `~/.cloudflared/config.yml`:

```yaml
tunnel: netinsight-backend
credentials-file: /home/pi/.cloudflared/<tunnel-uuid>.json

ingress:
  - hostname: net-backend.andernet.dev
    service: http://localhost:8000
  - service: http_status:404
```

`tunnel route dns` creates the proxied CNAME (`→ <tunnel-id>.cfargotunnel.com`) and its
certificate — don't edit that record by hand.

Verify: `curl https://net-backend.andernet.dev/api/health`, or run
`./scripts/verify-deployment.sh` on the Pi. Manage with
`sudo systemctl {status,restart} cloudflared` and `sudo journalctl -u cloudflared -f`.

### Tunnel troubleshooting

- **`Unable to reach the origin service`** — the tunnel is up but the backend isn't:
  `sudo systemctl status netinsight-backend`, `curl http://localhost:8000/api/health`, and
  check `service:` in `config.yml`. Then `cloudflared tunnel validate` and restart.
- **`Cannot determine default origin certificate path`** — `login`/`create`/`route` were run
  with `sudo`, which points `~` at `/root`. Re-run them as `pi`, or use
  `sudo -u pi cloudflared …` / `TUNNEL_ORIGIN_CERT=/home/pi/.cloudflared/cert.pem`.
- **Hostname not resolving** — check for `net-backend-andernet.dev` (hyphen) typos;
  `dig net-backend.andernet.dev CNAME`.

## Configuration

### Frontend (`.env`, see `.env.example`)

| Variable | Default | Notes |
| --- | --- | --- |
| `VITE_USE_REAL_API` | `false` | `false` = built-in mock data (`src/lib/mockData.ts`). |
| `VITE_API_BASE_URL` | `http://localhost:8000` | WebSocket URL is derived from it (`https` → `wss`). |

Locally these come from `.env`; in production from GitHub secrets (above).
`npm run validate:env` checks them.

### Backend (`backend/.env`, see `backend/.env.example`)

Every setting has a default in `backend/utils/config.py`, so the backend starts without a
`.env` — but create one (`npm run ensure-env`) and set at least:

| Variable | Why |
| --- | --- |
| `NETWORK_INTERFACE` | Interface to capture on (default `eth0`; list with `ip link show`). |
| `ALLOWED_ORIGINS` | CORS allow-list, e.g. `https://net-traffic.andernet.dev,http://localhost:5001`. |
| `DB_PATH`, `DATA_RETENTION_DAYS` | SQLite location and retention (defaults `netinsight.db`, 30). |
| `DEFAULT_ADMIN_PASSWORD` | Optional. Password for the `admin` user created on first boot; if unset, a random one is generated and printed once in the service log (`journalctl -u netinsight-backend`). |
| `JWT_SECRET_KEY` | Signs the logins. If unset, a random one is made at each start, so a restart signs everybody out. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | How long a login lasts (default 30). After that the website asks again. |

`backend/.env.example` documents most of the rest (DNS/DPI/fingerprinting toggles, rate
limit, logging, remote capture, slow-query thresholds); `backend/utils/config.py` is the
complete list, including `GEOIP_DB_PATH`, `OUI_DB_PATH`, `WEBHOOK_URL` and
`BANDWIDTH_ALERT_THRESHOLD_MB`. `net.andernet.dev` is a stale domain — drop it from
`ALLOWED_ORIGINS` if you see it.

### Accounts

Every route and the WebSocket need a login. Only `/`, `/api/auth/login` and `/api/health` answer
without one, and `/api/health` then says only whether the backend runs. A new route is closed
until it is named in `OPEN_PATHS` (`backend/utils/auth_dependencies.py`).

- The website shows a sign-in page first. Change the first password with
  `POST /api/auth/change-password`.
- Scripts use an API key in the `X-API-Key` header. Make one with `POST /api/auth/api-keys` and
  put it in `NETINSIGHT_API_KEY` for the scripts in `scripts/`. A key has the role of its user.
- Deleting old data and starting or stopping the capture need the role `operator` or `admin`.

### CORS / WebSocket problems

- **CORS errors in the browser** — the page's exact origin (scheme included) must be in
  `ALLOWED_ORIGINS`; restart the backend after editing.
- **WebSocket fails** — confirm `VITE_API_BASE_URL` is `https://…` (so the client uses
  `wss://`), and that the tunnel and backend are up. `./scripts/verify-api-connection.sh
  https://net-backend.andernet.dev` checks health, CORS and WebSocket from any machine.
