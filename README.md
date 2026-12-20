# datamix

An interface to unify non-usual data—capture provenance-tracked conversation snippets and screenshots, surface long-horizon links, and make calibrated decisions.

## Quick Start (Docker Compose — Local)

```bash
cp .env.example .env
# Generate a 32-byte urlsafe base64 APP_MASTER_KEY and set POSTGRES_PASSWORD in .env:
python3 -c "import os, base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"

# Build and start db, migrations, api, worker, and caddy on http://127.0.0.1:8080
make up

# Mint a single-use bootstrap admin referral code
make bootstrap-admin
```

Open `http://localhost:8080/register`, enter the bootstrap referral code, enroll your passkey, and save the 10 single-use recovery codes.

## Enabling Cloudflare Tunnel + Access

1. In Cloudflare Zero Trust, create a Tunnel pointing to `http://caddy:8080` and configure a Cloudflare Access policy for your allowed users.
2. Update `.env`:
   - `WEBAUTHN_RP_ID=datamix.yourdomain.com`
   - `WEBAUTHN_ORIGIN=https://datamix.yourdomain.com`
   - `COOKIE_SECURE=true`
   - `CLOUDFLARE_TUNNEL_TOKEN=<your-tunnel-token>`
3. Start with the `cloudflare` profile:
   ```bash
   make up-cloudflare
   ```

## Local Development (Isolated Virtual Environments)

- **Backend (`backend/.venv`, Python 3.12 via `uv`, PEP 621 compatible with `python -m venv`)**:
  ```bash
  uv sync --project backend
  make dev-db
  make migrate
  make dev-api
  ```
- **Frontend (`frontend/node_modules`, Node 20)**:
  ```bash
  npm --prefix frontend ci
  make dev-web
  ```
- **Tests & lint**:
  ```bash
  make lint
  make test
  ```
