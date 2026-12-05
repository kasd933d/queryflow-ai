# Deploying QueryFlow AI publicly

Three parts deploy independently, **no Docker anywhere**:

1. **Database** — TiDB Cloud Starter (MySQL-compatible). This is the primary
   target; Aiven's free MySQL tier is retired on **21 December 2026**.
2. **API** — FastAPI on Render (Python runtime, `render.yaml` blueprint).
3. **SPA** — the Vite build on Vercel (root directory `frontend`).

Every value below is a **placeholder**. Nothing in this file is a usable credential;
real values go into each host's dashboard (Render → Environment, Vercel → Settings →
Environment Variables), never into the repository.

---

## 0. Quick path

Everything that does not need a cloud account is already prepared in this
repository. `deploy-secrets/` is gitignored (prove it with
`git check-ignore -v deploy-secrets/render-env.txt`), so nothing in it can be
committed by accident. Never paste these values into an issue, a chat or a commit.

| File | What you still fill in |
| --- | --- |
| `deploy-secrets/admin.env` | `DB_HOST`, `DB_PORT`, `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` from TiDB Cloud (`gateway01.<region>.prod.aws.tidbcloud.com`, `4000`, `<prefix>.root`). Save the CA as `deploy-secrets/ca.pem`. |
| `deploy-secrets/render-env.txt` | `DB_HOST`, `DB_PORT`, `CORS_ORIGINS`, `GEMINI_API_KEY`. Every other value is generated. |
| `deploy-secrets/vercel-env.txt` | `VITE_API_URL` = your Render URL, no trailing slash. |
| `deploy-secrets/grants_cloud.rendered.sql` | Nothing — already rendered with the generated DB passwords. |
| `deploy-secrets/app.env` | Nothing — holds the generated `APP_SECRET_KEY`. |

Order:

1. **TiDB Cloud.** Create a **Starter** instance (MySQL-compatible), open
   **Connect** and copy the **Host** (`gateway01.<region>.prod.aws.tidbcloud.com`),
   **Port** (`4000`) and the **User** (`<prefix>.root`). In the same dialog click
   **CA cert → Download** and save the PEM as `deploy-secrets/ca.pem`. Then add
   your own IP under **Data Access → IP Access List**.
2. **Fill `admin.env`** with that host, port, admin user and password.
3. **Run the setup script:**

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/cloud_setup.ps1
   ```

   It first runs `scripts/make_env.ps1`, which copies the host/port into
   `render-env.txt` and — because TiDB Cloud Starter requires its instance
   prefix in every user name — turns the three accounts into
   `<prefix>.qf_reader`, `<prefix>.qf_writer` and `<prefix>.qf_audit` there.
   Then it tests the TLS connection, creates the `queryflow` database, imports
   `db/schema.sql` and `deploy-secrets/grants_cloud.rendered.sql` under exactly
   those prefixed names, creates your first admin from
   `deploy-secrets/first-admin.env` (`FIRST_ADMIN_USERNAME=` and
   `FIRST_ADMIN_PASSWORD=`; the script never prompts for it, and fails with a
   clear message if either line is empty), and verifies the tables, the three
   accounts' privileges, and that no `test` account exists. Re-running is safe and
   never prints a password.
4. **Render.** New → **Blueprint** → this repository, add `ca.pem` as a Secret
   File, paste every line of `deploy-secrets/render-env.txt` into **Environment**
   (fill the blank ones first), then **Deploy**.
5. **Vercel.** New Project → Root Directory `frontend` → set `VITE_API_URL` from
   `deploy-secrets/vercel-env.txt` → **Deploy**.
6. **Close CORS.** Put the final Vercel URL into `CORS_ORIGINS` on Render and
   redeploy the backend (it is read at startup).
7. **Smoke test:**

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/smoke_test.ps1 -ApiBase https://<your-render-url>
   ```

   It checks `/api/health`, signs in (password hidden), confirms a provider is
   configured, asks one read question, gets an insert preview **without
   confirming it**, and confirms the rate limiter returns `429`.

---

## 1. Readiness check (verified 2026-12-03)

| Check | Result |
| --- | --- |
| Working tree on `main` | Clean, nothing uncommitted. |
| Tracked files that look like secrets | Only `.env.example` and `frontend/.env.example`; `.env` has never been committed (it is in `.gitignore`). |
| Provider keys / DB passwords / demo login in tracked files or history | None. History was rewritten with `git filter-repo`; the only remaining literals are `CHANGE_ME_*` placeholders in `db/grants.sql`. |
| CI on `main` | Green — run [47186734315](https://github.com/kasd933d/queryflow-ai/actions/runs/47186734315), commit `941b216`. |
| Startup with a missing `APP_SECRET_KEY` / DB password | Fails immediately with `Missing required configuration: APP_SECRET_KEY, DB_READ_PASSWORD, ...` and no secret value in the traceback. |
| Startup with a too-short `APP_SECRET_KEY` | Fails with `APP_SECRET_KEY must be at least 32 characters`. |

CLI status on the machine that prepared this:

| CLI | State | Command if missing / not signed in |
| --- | --- | --- |
| `gh` | Installed (2.74.2), signed in as `kasd933d` | `winget install GitHub.cli` then `gh auth login` |
| `vercel` | Installed (66.6.0), signed in (team `Abd`, Hobby) | `npm i -g vercel` then `vercel login` |
| `render` | **Not installed** | `winget install render.cli` (or `brew install render`), then `render login` |

The Render CLI is only needed if you want to drive Render from a terminal. The
blueprint works without it: Render dashboard → **New → Blueprint** → pick this repo.

---

## 2. Environment variables

### Generated by you (not by a provider)

| Variable | How to generate |
| --- | --- |
| `APP_SECRET_KEY` | `openssl rand -hex 32` (32+ chars; rotating it signs everyone out and voids open insert previews). |
| `DB_READ_PASSWORD`, `DB_WRITE_PASSWORD`, `DB_AUDIT_PASSWORD` | `openssl rand -base64 24` — one per account, different values. |
| First admin password | You choose it; put it in `deploy-secrets/first-admin.env` as `FIRST_ADMIN_PASSWORD=` (read by `scripts/cloud_setup.ps1`, never echoed). |

### TiDB Cloud Starter (primary database)

TiDB Cloud Starter is MySQL-compatible. Its free quota is 5 GiB of row storage,
5 GiB of columnar storage and 50 million request units per month, and the free
instance may be paused or resume on the next query. Aiven's free MySQL tier is
retired on **21 December 2026**, so start on TiDB.

| Variable | Value on TiDB Cloud Starter | Where to find it |
| --- | --- | --- |
| `DB_HOST` | `gateway01.<region>.prod.aws.tidbcloud.com` | TiDB Cloud console → your instance → **Connect** → *Public* endpoint → **Host**. |
| `DB_PORT` | `4000` | Same dialog. It is `4000`, never `3306`. |
| `DB_NAME` | `queryflow` | Created by `scripts/cloud_setup.ps1` (`CREATE DATABASE queryflow`). |
| `DB_READ_USER` | `<prefix>.qf_reader` | `make_env.ps1`/`cloud_setup.ps1` add the prefix; already in `render-env.txt`. |
| `DB_READ_PASSWORD` | generated | Already in `deploy-secrets/render-env.txt`. |
| `DB_WRITE_USER` | `<prefix>.qf_writer` | Automatic, see below. |
| `DB_WRITE_PASSWORD` | generated | Already in `deploy-secrets/render-env.txt`. |
| `DB_AUDIT_USER` | `<prefix>.qf_audit` | Automatic, see below. |
| `DB_AUDIT_PASSWORD` | generated | Already in `deploy-secrets/render-env.txt`. |
| `DB_SSL_CA` | `/etc/secrets/ca.pem` | PEM from **Connect → CA cert → Download**; on Render it is a Secret File (below). |
| `DB_SSL_VERIFY_IDENTITY` | `true` | Keep it: PyMySQL then checks the CA *and* that the certificate matches `DB_HOST`. |
| `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` | `<prefix>.root` + its password | **local only**, in `deploy-secrets/admin.env`. Never on Render: the API never uses them. |

**The user prefix.** TiDB Cloud Starter is multi-tenant: every user name must
carry the instance prefix, the part of the admin user before the dot
(`3pTAoNNegb47Uc8.root` → prefix `3pTAoNNegb47Uc8`). `scripts/make_env.ps1`
reads `DB_ADMIN_USER` from `admin.env` and writes `<prefix>.qf_reader`,
`<prefix>.qf_writer` and `<prefix>.qf_audit` into `render-env.txt` (re-running
never double-prefixes), and `cloud_setup.ps1` creates the accounts under
exactly those names. A plain MySQL with no dot in the admin name is left
unprefixed — nothing to do.

**TLS is mandatory.** With `DB_SSL_CA` empty, PyMySQL connects in plaintext and
TiDB refuses the connection. The `mysql` client needs
`--ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem` (MariaDB clients:
`--ssl-ca=… --ssl-verify-server-cert`); `cloud_setup.ps1` picks the right pair
for the client it finds.

**Schema notes for TiDB** (already handled in `db/schema.sql`):

- `ENGINE=InnoDB` is parsed and ignored — TiDB always stores rows in TiKV.
- `CHECK (…)` constraints are **not enforced** while TiDB's
`tidb_enable_check_constraint` is off, which is the default and which this setup
never changes. The API's insert guard validates values server-side; the checks
only matter for hand-written SQL.
- `FOREIGN KEY` is enforced from TiDB 6.6 (GA in 8.5) and adds a little write
cost. On an older instance the keys exist but do nothing — `SHOW CREATE TABLE
orders` marks an ineffective key `/* FOREIGN KEY INVALID */`.
- `utf8mb4_unicode_ci` is supported; TiDB's own default is `utf8mb4_bin`, which is
why the schema sets the collation explicitly at every level.
- No triggers, events or stored procedures are used, and Starter would not run
  them reliably.
- **Idle connections die after ~340 s**, and the docs recommend a maximum
  connection lifetime of about 5 minutes. `backend/app/db.py` recycles pooled
  connections every 280 s for that reason. Starter allows 400 concurrent
  connections (5 000 with a spending limit).
- **Access list.** Add your own IP under **Data Access → IP Access List** before
  the first setup run, and add Render's outbound addresses (service → *Connect* →
  **Outbound**) before deploying. Free-plan outbound addresses can change, so
  re-check after a redeploy.

**Importing the schema and the accounts.** A hosted database has no shell where
you can run `mysql < file`, so run these from your machine — or let
`scripts/cloud_setup.ps1` do both (recommended: idempotent, and it also creates
the first admin):

```bash
# TiDB: port 4000, prefixed user name, CA-verified TLS.
mysql -h gateway01.<region>.prod.aws.tidbcloud.com -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem < db/schema.sql
# Accounts. Use the cloud variant: db/grants.sql creates '@localhost'
# accounts, which a client connecting from Render can never match. Every
# account name needs the prefix on TiDB (cloud_setup.ps1 does it for you).
mysql -h <host> -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem < db/grants_cloud.sql
# Optional demo rows (sample data only — never in a database with real data).
mysql -h <host> -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem < db/seed.sql
```

After the accounts step, sign in once as each one, for example:
`mysql -h <host> -P 4000 -u '<prefix>.qf_reader' -p --ssl-ca=deploy-secrets/ca.pem -e "SELECT COUNT(*) FROM queryflow.customers"`.
If it refuses, the IP access list is blocking you.

**Default database name.** `schema.sql` and `grants_cloud.sql` are written with
`queryflow`. `cloud_setup.ps1 -DatabaseName` (or `DB_NAME` in `render-env.txt`)
rewrites both files on the fly, so a different name works — but change it in
one place only: a `DB_NAME` that disagrees with the grants points the API at a
database whose tables nobody can read.

### Other MySQL 8 hosts (Railway, paid Aiven)

Any MySQL 8 works unchanged: set `DB_HOST`/`DB_PORT` (Railway `3306`, Aiven
often a non-3306 port), leave the account names unprefixed, and point
`DB_SSL_CA` at that provider's CA. Aiven's **free** MySQL tier retires on
21 December 2026, so it is no longer the starting point.

### Render backend

Set these in the Render dashboard, **Environment** tab of the `queryflow-api`
service (`render.yaml` already declares them; `sync: false` means you paste them).

| Variable | Example placeholder | Required | Where to find it |
| --- | --- | --- | --- |
| `APP_ENV` | `production` | yes | Set by the blueprint. |
| `APP_SECRET_KEY` | `<64 hex chars>` | yes | `openssl rand -hex 32`. The blueprint's `generateValue: true` already creates one; set it by hand only if you build the service manually. |
| `CORS_ORIGINS` | `https://queryflow-ai.vercel.app` | yes | Your Vercel production URL — exact origin, scheme included, no trailing slash. |
| `DB_HOST`, `DB_PORT`, `DB_NAME` | see table above | yes | Cloud MySQL. |
| `DB_READ_USER`, `DB_READ_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_WRITE_USER`, `DB_WRITE_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_AUDIT_USER`, `DB_AUDIT_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_SSL_CA` | `/etc/secrets/ca.pem` | yes | Render Secret File (below); the PEM comes from TiDB Cloud **Connect → CA cert**. |
| `GEMINI_API_KEY` | `AIza...` (real key) | yes | Google AI Studio → **API keys** → *Create API key*. |
| `DEFAULT_PROVIDER` | `gemini` | yes | Blueprint value. |
| `DEFAULT_MODEL` | `gemini-3.5-flash-lite` | yes | Blueprint value (`gemini-2.5-flash` is retired). |
| `GEMINI_MODELS` | `gemini-3.5-flash-lite,gemini-3.5-flash` | optional | Comma-separated catalog; first entry is the default. |
| `RATE_LIMIT_PER_MINUTE` | `30` | optional | Per-user requests per minute on `/api/chat` and `/api/execute-insert` (`0` disables). |
| `RATE_LIMIT_PER_IP_PER_MINUTE` | `20` | optional | Per-IP ceiling on `/api/chat`; raise it when many users share one IP. |
| `LLM_DAILY_LIMIT_PER_USER` | `100` | optional | LLM calls per user per UTC day, the public cost ceiling (`0` disables). |
| `MAX_ROWS` | `500` | optional | Row cap on generated SELECTs. |
| `SESSION_TTL_MINUTES` | `720` | optional | Sign-in lifetime. |
| `OPENAI_API_KEY`, `GROQ_API_KEY` | empty | optional | Only if you enable those providers; empty hides them in the UI. |

**Providing the CA on Render.** PyMySQL needs a file path, not PEM text:

1. Render dashboard → `queryflow-api` → **Environment** → **Secret Files** → *Add Secret File*.
2. Filename `ca.pem`, contents = the provider's CA certificate (the whole PEM, from
   `-----BEGIN CERTIFICATE-----` to `-----END CERTIFICATE-----`).
3. Render mounts it read-only at `/etc/secrets/ca.pem`, which is exactly the value
   `render.yaml` gives `DB_SSL_CA`.

### Vercel frontend

| Variable | Example placeholder | Required | Where to find it |
| --- | --- | --- | --- |
| `VITE_API_URL` | `https://queryflow-api.onrender.com` | yes | The Render service URL (**no** trailing slash). |
| Root Directory | `frontend` | yes | Vercel project → **Settings → General → Root Directory**. |
| Build Command | `npm run build` | yes | Also in `frontend/vercel.json`. |
| Output Directory | `dist` | yes | Also in `frontend/vercel.json`. |

`VITE_API_URL` is baked in **at build time**: change it, then redeploy, or the old
value stays in the bundle. `frontend/vercel.json` already adds the SPA rewrite so a
deep link serves `index.html`.

---

## 3. Step-by-step checklist

Do these in order — each step needs the previous one's output.

1. **Cloud database.** Create a **TiDB Cloud Starter** instance (MySQL-compatible),
   copy the host, port `4000`, admin user `<prefix>.root` and the CA certificate.
2. **Schema and accounts.** Run the three `mysql` commands from §2, using
   `db/grants_cloud.sql` (never `db/grants.sql`, whose `@'localhost'` accounts cannot
   authenticate a Render client). Save the three passwords in your password manager.
3. **First admin user.** No account exists after a fresh import and no app account may
   write `app_users`, so run this **once, from your machine, against the cloud DB**:

   ```bash
   cd backend
   DB_HOST=<host> DB_PORT=<port> DB_NAME=queryflow DB_SSL_CA=./ca.pem \
   DB_ADMIN_USER=<admin> DB_ADMIN_PASSWORD=<admin pw> \
     ./.venv/Scripts/python.exe scripts/create_user.py --username <your-admin>
   # prompts for the password twice, no echo; pick a strong random one, e.g.
   #   openssl rand -base64 24
   # It reads APP_SECRET_KEY etc. from .env as well, so keep .env local.
   ```

   Resetting a password also bumps `session_epoch`, which signs that user out
   everywhere. `scripts/revoke_sessions.py --username <name>` signs out without
   changing the password.
4. **Render backend.** Dashboard → **New → Blueprint** → this repository →
   `render.yaml`. Paste every `sync: false` value (§2), add the `ca.pem` Secret File,
   then **Deploy**. Wait for `/api/health` to answer.
5. **Vercel frontend.** **Add New → Project** → this repository → Root Directory
   `frontend` → set `VITE_API_URL` to the Render URL → **Deploy**.
6. **Close the CORS loop.** Copy the final Vercel URL into Render's `CORS_ORIGINS`
   (exact origin, no trailing slash) and **redeploy the backend** — CORS is read at
   startup, so without this the browser blocks every request.

---

## 4. Hugging Face Spaces backend (Docker, free tier)

Render asks for a card even on its free plan. A Hugging Face **Space** with the
**Docker** SDK is the alternative implemented in this repository: Hugging Face builds
the root `Dockerfile` on its own machines (no Docker on yours), installs
`backend/requirements.txt`, copies `backend/` and runs
`uvicorn app.main:app --host 0.0.0.0 --port 7860`.

> **Check the plan first.** Hugging Face currently only allows creating a Docker
> Space on the free `cpu-basic` hardware with a paid plan (PRO for a personal
> account; without it creation fails with HTTP 402). `cpu-basic` itself costs
> nothing per hour once the Space exists. If you are not on PRO, this host will also
> ask for a card, so read §6 before starting.

### 4.1 Create the Space

1. <https://huggingface.co/new-space>.
2. **Space name** `queryflow-api`; **SDK: Docker**; **Docker template: Blank**;
   **Hardware: CPU basic (free)**; **Visibility: Public** (free Spaces must be
   public; the API still requires sign-in, and rate limits apply).
3. It stays in *Building* or *Runtime error* until code is pushed — expected.

### 4.2 Create the token by hand

You need one token; no other credential is required.

1. <https://huggingface.co/settings/tokens> → **Create new token**.
2. Name it e.g. `queryflow-space`, permissions **Write** (a fine-grained token
   needs *Write access to contents of repositories you own*, scoped to this Space).
3. Copy it immediately — it is shown once. This token is the **password** for the
   `git push` in 4.3; your username is your Hugging Face user name.

Do not paste the token into this repository, `deploy-secrets/` or a chat.

### 4.3 Push this repository to the Space

The Space is its own git repository on `huggingface.co`, not a mirror of GitHub.
`git archive` ships only **committed** files, so the gitignored `deploy-secrets/` and
`*.pem` files cannot travel with it:

```bash
# from the project root, with the Space checked out next to it
cd "/e/QueryFlow AI"
git clone https://huggingface.co/spaces/<owner>/queryflow-api ../hf-space \
  || (cd ../hf-space && git pull)
git archive --format=tar HEAD | tar -x -C ../hf-space
cd ../hf-space
cp docs/HF_SPACE_README.md README.md    # the Space's front matter: sdk + app_port
git add -A
git status --short                     # deploy-secrets/ and *.pem must NOT appear
git commit -m "Deploy QueryFlow AI API"
git push                               # username = HF user, password = the token
```

The push triggers a build; *Logs* shows `pip install` and then `Uvicorn running on
http://0.0.0.0:7860`. Every later `git push` rebuilds the image, and
**Settings → Factory reboot** forces one without a code change.

### 4.4 Add the variables

**Settings → Variables and secrets**. `deploy-secrets/hf-env.txt` (gitignored, like
`render-env.txt`) lists every value ready to copy. Spaces has no *Secret Files*, so
the CA certificate becomes the text variable `DB_SSL_CA_PEM`; the app writes it to a
temp file at startup and uses that path instead of `DB_SSL_CA`.

| Name | Kind | Value |
| --- | --- | --- |
| `APP_ENV` | variable | `production` (also set in the `Dockerfile`). |
| `APP_SECRET_KEY` | **secret** | The generated key from `app.env`. |
| `CORS_ORIGINS` | variable | Your frontend origin, e.g. `https://queryflow-ai.vercel.app` — exact, no trailing slash. |
| `DB_HOST`, `DB_PORT`, `DB_NAME` | variables | TiDB values (`gateway01.<region>.prod.aws.tidbcloud.com`, `4000`, `queryflow`). |
| `DB_READ_USER`, `DB_WRITE_USER`, `DB_AUDIT_USER` | variables | `<prefix>.qf_reader`, `<prefix>.qf_writer`, `<prefix>.qf_audit`. |
| `DB_READ_PASSWORD`, `DB_WRITE_PASSWORD`, `DB_AUDIT_PASSWORD` | **secrets** | As generated by `cloud_setup.ps1`. |
| `DB_SSL_CA_PEM` | variable | The whole `ca.pem` text, either multi-line or one line with `\n` escapes (what `hf-env.txt` contains). |
| `DB_SSL_VERIFY_IDENTITY` | variable | `true`. |
| `GEMINI_API_KEY` | **secret** | Google AI Studio key. |
| `DEFAULT_PROVIDER`, `DEFAULT_MODEL`, `GEMINI_MODELS` | variables | `gemini`, `gemini-3.5-flash-lite`, the comma-separated catalogue. |
| `OPENAI_API_KEY`, `GROQ_API_KEY` | **secrets** | Optional; leave unset to hide those providers. |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_IP_PER_MINUTE`, `LLM_DAILY_LIMIT_PER_USER`, `MAX_ROWS`, `SESSION_TTL_MINUTES`, `AUDIT_RETENTION_DAYS` | variables | `30`, `20`, `100`, `500`, `720`, `90` — the same ceilings `render.yaml` sets. |

A Space variable is a single-line field, so `DB_SSL_CA_PEM` in `hf-env.txt` is stored
with literal `\n` between the certificate lines; the backend converts those back to
real newlines at startup. If your field accepts multiple lines, the plain PEM works
too. `DB_SSL_CA` (a path) still wins if you ever mount a secret file.

Saving a variable restarts the Space; it is ready again when the header shows
**Running**.

### 4.5 Point the frontend at it

The API is at `https://<owner>-<space>.hf.space` (note the hyphen between owner and
Space name; the Space page's *Embed this Space* dialog shows the exact URL).

1. Put that URL into `VITE_API_URL` on Vercel (no trailing slash) and redeploy — the
   value is baked in at build time.
2. Put the Vercel origin into `CORS_ORIGINS` here and let the Space restart.

### 4.6 Health check

```bash
curl -s https://<owner>-<space>.hf.space/api/health
# {"status":"ok","database":{"connected":true,"name":"queryflow",...,"audit_connected":true},...}
```

`connected: true` proves the Space reaches TiDB over TLS with `DB_SSL_CA_PEM`; if it
is `false`, read *Logs* for the PyMySQL error (the usual causes are a wrong CA text
or a Render/Hugging Face egress address missing from TiDB's **IP Access List** — add
`0.0.0.0/0` only if you accept that exposure). `/docs` on the same host is the
OpenAPI UI.

### 4.7 Free-tier behaviour

- `cpu-basic`: 2 vCPU, 16 GB RAM, 50 GB **ephemeral** disk — wiped on restart. All
  state lives in MySQL, so nothing is lost.
- The Space pauses after **48 hours without requests**. The next visit wakes it
  (tens of seconds); the API returns 503/504 until `uvicorn` is up again.
- Sleep time cannot be configured on `cpu-basic`.
- Logs are kept for the running session; copy anything you need to keep.

---

## 5. Post-deploy smoke test

```bash
API=https://queryflow-api.onrender.com
SPA=https://queryflow-ai.vercel.app

# 1. Health: status ok, database.connected true. Public, no token needed.
curl -s $API/api/health

# 2. Sign in, keep the token.
TOKEN=$(curl -s -X POST $API/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"<your-admin>","password":"<password>"}' | jq -r .token)

# 3. The header catalog: at least one provider configured: true.
curl -s $API/api/models -H "Authorization: Bearer $TOKEN"

# 4. One read question.
curl -s -X POST $API/api/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"message":"How many customers do we have?","history":[]}'
```

Then in the browser:

5. **Insert needs a confirmation.** Ask "add a customer", check the preview card
   shows the fields, and that nothing is written until **Confirm & Insert into MySQL**
   is clicked. `POST /api/execute-insert` without a valid `preview_id` must return
   `410 PREVIEW_EXPIRED` / `403`, never insert.
6. **Rate limit.** Send more than `RATE_LIMIT_PER_MINUTE` requests in a minute and
   confirm `429 RATE_LIMITED`; more than `LLM_DAILY_LIMIT_PER_USER` in a day and
   confirm `429 DAILY_LIMIT_REACHED`.
7. **From a browser tab**, not curl: load the SPA, sign in, ask one question. A CORS
   error here means `CORS_ORIGINS` does not list the exact Vercel origin.

---

## 6. Free-tier behaviour

- **Render free web service** sleeps after ~15 minutes of inactivity. The first
  request after that waits out a cold start (tens of seconds) and can time out in the
  browser — retry once. The first `/api/health` after a sleep may also be slow
  because it opens a fresh database connection.
- **The per-minute limiter is in-process memory.** Run exactly one instance (the
  default); with two, each has its own counters and the effective limit doubles. The
  daily cap is a MySQL row, so it stays exact across restarts and instances.
- **TiDB Cloud Starter quota.** 5 GiB of row storage and 50 M request units a
  month. When either is used up the instance **refuses new connections** until
  the quota resets or you raise the spending limit; `/api/health` then reports
  `database.connected: false`. Watch **Usage** on the instance overview.
- **TiDB idle and connection limits.** The public endpoint drops connections that
  sit idle for ~340 s (Render's free instance sleeps after ~15 min), and Starter
  allows 400 concurrent connections. `backend/app/db.py` recycles pooled
  connections every 280 s and `pool_pre_ping` replaces dead ones, so the first
  request after a sleep costs one reconnect rather than an error.
- **Free databases may pause, throttle or be deleted** after inactivity. Treat
  any free tier as a demo, not a system of record.
- **Region.** Pick a TiDB region near the Render region (both usually `aws`),
  or every query pays cross-continent latency and more request units.
- **Provider CA certificates expire.** When TLS starts failing with a certificate
  error, download the CA again and replace the `ca.pem` Secret File.

---

## 7. Keeping the public demo safe

- **Sign-up is closed by design.** The API only exposes `POST /api/auth/login`; there
  is no registration route, so a visitor cannot create an account. Accounts exist only
  because you ran `scripts/create_user.py`.
- **A fresh cloud import has no users at all.** The local demo account (`test`) lives
  in your machine's XAMPP database; it is not part of the schema or the seed. Confirm
  with `SELECT id, username, is_active FROM app_users;` against the cloud DB and
  create only the accounts you want. Use `--inactive` for accounts that must exist but
  must not be able to sign in.
- **Inserts stay inside the demo tables.** `backend/app/services/insert_guard.py`
  hard-codes the writable tables (`customers`, `products`, `orders`), the writable
  columns per table, and rejects anything else with `403 TABLE_NOT_ALLOWED`. It never
  executes model-written SQL: the INSERT is rebuilt server-side with identifiers from
  that whitelist and values passed as parameters. `app_users`, the audit log,
  `insert_idempotency` and `llm_daily_usage` are not writable by the app accounts.
- **A confirmed insert is one row, once.** The preview token is bound to the table and
  the exact values (`PREVIEW_VALUES_MISMATCH`) and expires after
  `PREVIEW_TTL_MINUTES`; idempotency keys stop a retry from inserting twice.
- **Use a separate demo database.** Import `db/schema.sql` + `db/seed.sql` into
  something like `queryflow_demo`, point `DB_NAME` there, and keep real data in a
  different database. Then a public visitor can only write sample rows, and you can
  re-import the seed to reset the demo.
- **Give demo visitors their own account** with a throwaway password, and revoke it
  with `scripts/revoke_sessions.py --username <name>` when the demo ends.
- **Rotate any key you ever pasted into a chat**, including the Gemini key typed
  earlier in this project: treat it as compromised.

---

## 8. Rotating the Gemini key and capping spend

Rotation checklist:

1. Google AI Studio → **API keys** → *Create API key* (same project) → copy the new key.
2. Render dashboard → `queryflow-api` → **Environment** → edit `GEMINI_API_KEY` →
   save (this redeploys).
3. Check `GET /api/models` shows `configured: true` and ask one question.
4. Delete the old key in AI Studio once the new one answers.
5. Optionally set `LLM_DAILY_LIMIT_PER_USER` low enough that a busy day cannot drain
   your credits — it is checked before the model call.

Spend cap:

1. AI Studio → **Spend** page → **Monthly spend cap** → *Edit spend cap* → enter an
   amount (for example `5`). You need the project's editor, owner or admin role.
2. Treat it as a ceiling, not a kill switch: Google documents the project cap as
   experimental and roughly **10 minutes** behind actual spending, so a burst can
   overshoot before it trips. The per-user daily cap and the per-minute limits are
   what stop a burst, not the spend cap.
3. Optionally add a **Google Cloud Billing budget with a spend cap** for the Gemini API
   service; if both exist, whichever sees the cost first blocks the project.
4. Review AI Studio → **Usage** weekly; a key with no traffic for a month can be
   deleted.

---

## 9. What only you can do

- **Create the TiDB Cloud (or other MySQL 8) database, the Render and Vercel
  accounts/projects.**
- Paste every secret into the Render and Vercel dashboards (`sync: false` values, the
  `ca.pem` Secret File, `VITE_API_URL`).
- Click **Deploy** on Render and Vercel, and apply the Render Blueprint.
- Create the Gemini key and set the spend cap.
- Choose and store the admin password, and run `create_user.py` against the cloud DB.
- Rotate the Gemini key that was pasted into a chat earlier.

Everything else — schema, grants, code, CI, this runbook — is in the repository.
