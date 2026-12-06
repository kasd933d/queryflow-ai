# Deploying QueryFlow AI publicly

Two Vercel projects, one database, **no Docker and no card**:

1. **Database** — TiDB Cloud Starter (MySQL-compatible). This is the primary
   target; Aiven's free MySQL tier is retired on **21 December 2026**.
2. **API** — the FastAPI app as a Vercel **Python function**, its own project with
   Root Directory `backend`.
3. **SPA** — the Vite build, its own project with Root Directory `frontend`.

Every value below is a **placeholder**. Nothing in this file is a usable credential;
real values go into TiDB Cloud and Vercel → Settings → Environment Variables, never
into the repository.

> **Render and Hugging Face Spaces are retired as deployment routes.** Render asks
> for a card even on its free web service, and Hugging Face only allows creating a
> Docker Space on `cpu-basic` with a paid PRO plan (HTTP 402 without it). The
> `Dockerfile`, `.dockerignore`, `docs/HF_SPACE_README.md` and `render.yaml` those
> routes needed were deleted on 2026-12-05; do not add them back. Nothing in this
> repository uses Docker, and `deploy-secrets/hf-env.txt` on a machine that ran the
> old path is a leftover you can delete.

---

## 0. Quick path

Everything that does not need a cloud account is already prepared in this
repository. `deploy-secrets/` is gitignored (prove it with
`git check-ignore -v deploy-secrets/vercel-backend-env.txt`), so nothing in it can be
committed by accident. Never paste these values into an issue, a chat or a commit.

| File | What you still fill in |
| --- | --- |
| `deploy-secrets/admin.env` | `DB_HOST`, `DB_PORT`, `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` from TiDB Cloud (`gateway01.<region>.prod.aws.tidbcloud.com`, `4000`, `<prefix>.root`). Save the CA as `deploy-secrets/ca.pem`. |
| `deploy-secrets/render-env.txt` | `DB_HOST`, `DB_PORT`, `CORS_ORIGINS`, `GEMINI_API_KEY`. Every other value is generated. It is the **source** file now; the name is historical. |
| `deploy-secrets/vercel-backend-env.txt` | Nothing — generated from `render-env.txt` + `ca.pem`. `CORS_ORIGINS` stays temporary until the frontend URL exists. |
| `deploy-secrets/vercel-env.txt` | `VITE_API_URL` = the backend project URL, no trailing slash. |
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
   prefix in every user name — turns the four accounts into
   `<prefix>.qf_reader`, `<prefix>.qf_writer`, `<prefix>.qf_audit` and
   `<prefix>.qf_auth` there.
   Then it tests the TLS connection, creates the `queryflow` database, imports
   `db/schema.sql` and `deploy-secrets/grants_cloud.rendered.sql` under exactly
   those prefixed names, creates your first admin from
   `deploy-secrets/first-admin.env` (`FIRST_ADMIN_USERNAME=` and
   `FIRST_ADMIN_PASSWORD=`; the script never prompts for it, and fails with a
   clear message if either line is empty), and verifies the tables, the four
   accounts' privileges (including that `qf_auth` can insert an account but
   cannot read `customers` or the audit log), and that no `test` account exists.
   Re-running is safe and
   never prints a password.
4. **Backend project** on Vercel (Root Directory `backend`), variables from
   `deploy-secrets/vercel-backend-env.txt`, deploy, check `/api/health`.
5. **Frontend project** on Vercel (Root Directory `frontend`) with
   `VITE_API_URL` = the backend URL, deploy.
6. **Close CORS.** Put the final frontend URL into `CORS_ORIGINS` on the backend
   and redeploy it (the value is read at process start).
7. **Smoke test:**

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/smoke_test.ps1 -ApiBase https://<backend-project>.vercel.app
   ```

   It checks `/api/health`, signs in (password hidden), confirms a provider is
   configured, asks one read question, gets an insert preview **without
   confirming it**, and confirms the rate limiter returns `429`.

---

## 1. Readiness check (verified 2026-12-05)

| Check | Result |
| --- | --- |
| Working tree on `main` | Clean before this change set. |
| Tracked files that look like secrets | Only `.env.example` and `frontend/.env.example`; `.env` has never been committed (it is in `.gitignore`). |
| Provider keys / DB passwords / demo login in tracked files or history | None. History was rewritten with `git filter-repo`; the only remaining literals are `CHANGE_ME_*` placeholders in `db/grants.sql`. |
| Startup with a missing `APP_SECRET_KEY` / DB password | Fails immediately with `Missing required configuration: APP_SECRET_KEY, DB_READ_PASSWORD, ...` and no secret value in the traceback. |
| Startup with a too-short `APP_SECRET_KEY` | Fails with `APP_SECRET_KEY must be at least 32 characters`. |
| Local uvicorn | Unchanged: `cd backend && uvicorn app.main:app --reload` still serves `/api` on `:8000`. |

CLI status on the machine that prepared this:

| CLI | State | Command if missing / not signed in |
| --- | --- | --- |
| `gh` | Installed (2.74.2), signed in as `kasd933d` | `winget install GitHub.cli` then `gh auth login` |
| `vercel` | Installed (66.6.0), signed in (team `Abd`, Hobby) | `npm i -g vercel` then `vercel login` |

---

## 2. Vercel limits that matter here

Read from the official docs on **2026-12-05**. Anything outside this table could
change; re-check before blaming the code.

| Limit | Hobby value | What it means for QueryFlow |
| --- | --- | --- |
| Function max duration | **300 s default and maximum** on Hobby (Pro/Enterprise can go to 800 s / 1800 s beta). | A `POST /api/chat` costs one Gemini call (≈7–30 s) plus up to 30 s of MySQL timeouts; `maxDuration: 300` in `backend/vercel.json` is the ceiling Hobby allows and is ~10× the slowest realistic request. Nothing needs to be split or backgrounded. |
| How a FastAPI app is detected | Framework preset from `requirements.txt`; the function entry is a supported filename — `app.py`, `index.py`, `server.py`, `main.py`, `wsgi.py`, `asgi.py` — at the project root **or inside `src/` or `app/`**. The file must expose `app`. | Root Directory `backend` + `app/main.py` exporting `app` fits the documented rule (`entrypoint: app.main:app`), and `backend/vercel.json` keys `functions` on exactly `app/main.py`. No wrapper module and no `api/` rewrite is needed; every path (`/api/...`, `/docs`) goes to the one function. |
| Config file layout | The CLI (66+) treats a deployed directory as **one service**, and build/runtime keys (`framework`, `functions`, `buildCommand`, `outputDirectory`, …) are only valid **inside** that service — at the top level they fail with "cannot be used with `services` because the owning service is ambiguous". | `backend/vercel.json` therefore declares a single `web` service (`root: "./"`, `framework: fastapi`, `entrypoint: app.main:app`, `functions` with `maxDuration: 300`) plus a catch-all rewrite to it, because a service is internal until a rewrite routes to it. `regions` stays top-level. `frontend/vercel.json` is unchanged and fine: it has no service-scoped build keys, and Vite is detected from `package.json`. |
| Bundle size (uncompressed) | **500 MB** for Python (250 MB for other runtimes). | `fastapi`, `sqlalchemy`, `pymysql`, `cryptography`, `sqlglot`, `google-genai`, `openai`, `groq` together are tens of MB, far below the cap. `backend/.vercelignore` keeps `.venv/`, `tests/` and `__pycache__` out of the upload. |
| Regions | Hobby picks **one** region from the full list (default `iad1`); multiple regions are Pro+. | `sin1` (ap-southeast-1, Singapore) is available and is set in `backend/vercel.json`, matching the TiDB gateway in `ap-southeast-1` so each query stays in-region. |
| Memory | 2 GB per function on Hobby. | The app is I/O-bound; no model is loaded in-process. |
| Concurrency / scaling | Auto-scales; Fluid compute shares one instance between concurrent requests. | Instances are created and frozen without notice, which is why nothing correctness-critical lives in memory (see §6). |
| Request body | Vercel allows large bodies; the app caps its own at 64 KB. | Unchanged. |
| Streaming / WebSockets | Available, but unused here. | `/api/chat` returns one JSON document. |

Two consequences worth stating plainly:

- **Cold start.** A frozen instance pays a Python import warm-up (roughly 1–3 s)
  before the first byte. The frontend should expect one slow first request; the
  app itself needs no change.
- **Nothing is "always running".** There is no scheduler, no worker and no
  keep-alive in this design, so nothing depends on a process surviving.

---

## 3. Environment variables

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
| `DB_SSL_CA_PEM` | the whole `ca.pem` text | PEM from **Connect → CA cert → Download**. On Vercel it travels as text (below). |
| `DB_SSL_VERIFY_IDENTITY` | `true` | Keep it: PyMySQL then checks the CA *and* that the certificate matches `DB_HOST`. |
| `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` | `<prefix>.root` + its password | **local only**, in `deploy-secrets/admin.env`. Never on Vercel: the API never uses them. |

**The user prefix.** TiDB Cloud Starter is multi-tenant: every user name must
carry the instance prefix, the part of the admin user before the dot
(`3pTAoNNegb47Uc8.root` → prefix `3pTAoNNegb47Uc8`). `scripts/make_env.ps1`
reads `DB_ADMIN_USER` from `admin.env` and writes `<prefix>.qf_reader`,
`<prefix>.qf_writer`, `<prefix>.qf_audit` and `<prefix>.qf_auth` into
`render-env.txt` (re-running never double-prefixes), and `cloud_setup.ps1`
creates the accounts under exactly those names. A plain MySQL with no dot in the admin name is left
unprefixed — nothing to do.

**TLS is mandatory.** With no CA configured, PyMySQL connects in plaintext and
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
  the first setup run, and allow Vercel's egress before deploying — Vercel
  functions **do not publish fixed outbound addresses** on Hobby, so a public
  deployment needs `0.0.0.0/0` in that list (or a Secure Compute/Static IPs setup,
  which is a paid feature). Accept that exposure consciously: the three app
  accounts are least-privilege and TLS-verified; only `qf_auth` can touch
  `app_users`, and only by INSERT + SELECT.

**Importing the schema and the accounts.** A hosted database has no shell where
you can run `mysql < file`, so run these from your machine — or let
`scripts/cloud_setup.ps1` do both (recommended: idempotent, and it also creates
the first admin):

```bash
# TiDB: port 4000, prefixed user name, CA-verified TLS.
mysql -h gateway01.<region>.prod.aws.tidbcloud.com -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem < db/schema.sql
# Accounts. Use the cloud variant: db/grants.sql creates '@localhost'
# accounts, which a client connecting from a data centre can never match.
mysql -h <host> -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem < db/grants_cloud.sql
# Optional demo rows (sample data only — never in a database with real data).
# Idempotent: running it again adds no duplicate rows. scripts/seed_cloud.py
# does the same with the admin account from deploy-secrets/admin.env.
mysql -h <host> -P 4000 -u '<prefix>.root' -p \
  --ssl-mode=VERIFY_IDENTITY --ssl-ca=deploy-secrets/ca.pem --database=queryflow < db/seed.sql
python scripts/seed_cloud.py
```

After the accounts step, sign in once as each one, for example:
`mysql -h <host> -P 4000 -u '<prefix>.qf_reader' -p --ssl-ca=deploy-secrets/ca.pem -e "SELECT COUNT(*) FROM queryflow.customers"`.
If it refuses, the IP access list is blocking you.

**Default database name.** `schema.sql` and `grants_cloud.sql` are written with
`queryflow`. `cloud_setup.ps1 -DatabaseName` (or `DB_NAME` in `render-env.txt`)
rewrites both files on the fly, so a different name works — but change it in
one place only: a `DB_NAME` that disagrees with the grants points the API at a
database whose tables nobody can read.

### Vercel backend project (`queryflow-api`)

Set these in **Vercel → the project → Settings → Environment Variables →
Production**. `deploy-secrets/vercel-backend-env.txt` has every value ready to
paste, one `KEY=VALUE` per line.

| Variable | Example placeholder | Required | Where to find it |
| --- | --- | --- | --- |
| `APP_ENV` | `production` | yes | In the file. Production means INFO logging and no verbose error text. |
| `APP_SECRET_KEY` | `<64 hex chars>` | yes | `openssl rand -hex 32` (already generated in `app.env`). |
| `CORS_ORIGINS` | `https://queryflow-ai.vercel.app` | yes | The frontend project's production origin — exact, scheme included, no trailing slash. Temporary until step 6. |
| `DB_HOST`, `DB_PORT`, `DB_NAME` | see table above | yes | Cloud MySQL. |
| `DB_READ_USER`, `DB_READ_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_WRITE_USER`, `DB_WRITE_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_AUDIT_USER`, `DB_AUDIT_PASSWORD` | see above | yes | Cloud MySQL. |
| `DB_AUTH_USER`, `DB_AUTH_PASSWORD` | `<prefix>.qf_auth` + generated | yes | Public sign-up only: `SELECT, INSERT` on `app_users`. Created by `scripts/cloud_setup.ps1`. |
| `SIGNUP_ENABLED` | `true` | optional | `false` closes sign-up immediately, no other change needed. |
| `SIGNUP_DAILY_LIMIT` | `50` | optional | New accounts per UTC day for the whole deployment. |
| `SIGNUP_RATE_LIMIT_PER_HOUR` | `5` | optional | Sign-up attempts per client IP per hour. |
| `SIGNUP_LLM_DAILY_LIMIT` | `20` | optional | LLM calls per day for a self-registered account. |
| `GLOBAL_LLM_DAILY_LIMIT` | `300` | optional | LLM calls per day across every account; 0 disables the cap. |
| `TURNSTILE_SECRET` | empty | optional | Cloudflare Turnstile secret; empty skips the human check. |
| `DB_SSL_CA_PEM` | `-----BEGIN CERTIFICATE-----\n…` | yes | The whole `ca.pem`, **one line with literal `\n`** (the form in the file). |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_CONNECT_TIMEOUT` | `1`, `0`, `15`, `10` | optional | Per-instance pool. Three engines × (1 + 0) = at most 3 MySQL connections per instance, and a 10 s connect timeout instead of PyMySQL's 10 s retry loop. |
| `GEMINI_API_KEY` | `AIza...` (real key) | yes | Google AI Studio → **API keys** → *Create API key*. |
| `DEFAULT_PROVIDER` | `gemini` | yes | In the file. |
| `DEFAULT_MODEL` | `gemini-3.5-flash-lite` | yes | In the file (`gemini-2.5-flash` is retired). |
| `GEMINI_MODELS` | `gemini-3.5-flash-lite,gemini-3.5-flash` | optional | Comma-separated catalog; first entry is the default. |
| `LLM_TIMEOUT_SECONDS` | `15` | optional | Per-attempt provider timeout. A transient failure is retried once, so the worst case stays far below the host's 300 s function limit. |
| `RATE_LIMIT_PER_MINUTE` | `30` | optional | Per-user requests per minute on `/api/chat` and `/api/execute-insert` (`0` disables). |
| `RATE_LIMIT_PER_IP_PER_MINUTE` | `20` | optional | Per-IP ceiling on `/api/chat`; raise it when many users share one IP. |
| `LLM_DAILY_LIMIT_PER_USER` | `100` | optional | LLM calls per user per UTC day, the public cost ceiling (`0` disables). |
| `MAX_ROWS` | `500` | optional | Row cap on generated SELECTs. |
| `SESSION_TTL_MINUTES` | `720` | optional | Sign-in lifetime. |
| `OPENAI_API_KEY`, `GROQ_API_KEY` | empty | optional | Only if you enable those providers; empty hides them in the UI. |

**Providing the CA on Vercel.** Vercel has **no secret files** and its filesystem
is read-only except `/tmp`, so PyMySQL cannot be handed a path:

1. Put the certificate text in `DB_SSL_CA_PEM` — either the whole multi-line PEM
   or one line with literal `\n` escapes (`vercel-backend-env.txt` uses that form,
   because it keeps one variable per line in the file).
2. At startup `backend/app/config.py` normalises it, writes it to
   `/tmp/queryflow-db-ca.pem` (mode `0600`, rewritten only when the content
   changes) and sets `DB_SSL_CA` to that path.
3. `DB_SSL_CA`, if you ever set it explicitly, still wins. Leaving both empty means
   no TLS, which TiDB refuses.

An invalid PEM is a startup error, not a runtime surprise: the process raises
`DB_SSL_CA_PEM does not look like a PEM certificate` and the deployment fails
visibly instead of answering 503 forever.

### Vercel frontend project (`queryflow-frontend`)

| Variable | Example placeholder | Required | Where to find it |
| --- | --- | --- | --- |
| `VITE_API_URL` | `https://queryflow-api.vercel.app` | yes | The backend project URL (**no** trailing slash). |
| Root Directory | `frontend` | yes | Project → **Settings → General → Root Directory**. |
| Build Command | `npm run build` | yes | Also in `frontend/vercel.json`. |
| Output Directory | `dist` | yes | Also in `frontend/vercel.json`. |

`VITE_API_URL` is baked in **at build time**: change it, then redeploy, or the old
value stays in the bundle. `frontend/vercel.json` already adds the SPA rewrite so a
deep link serves `index.html`.

---

## 4. Step-by-step checklist

Do these in order — each step needs the previous one's output.

1. **Cloud database.** Create a **TiDB Cloud Starter** instance (MySQL-compatible),
   copy the host, port `4000`, admin user `<prefix>.root` and the CA certificate.
2. **Schema and accounts.** Run `scripts/cloud_setup.ps1` (or the three `mysql`
   commands from §3, using `db/grants_cloud.sql`, never `db/grants.sql`). Save the
   three passwords in your password manager.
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
4. **Backend project.**

   ```bash
   vercel link --yes --project queryflow-api     # run inside backend/
   vercel deploy --prod
   ```

   Give it the variables from `deploy-secrets/vercel-backend-env.txt` (§5 shows the
   loop that pushes them without echoing a value), then deploy again so they are
   picked up. Wait for `GET /api/health` to answer `{"status":"ok", ...}`.
5. **Frontend project.**

   ```bash
   vercel link --yes --project queryflow-frontend   # run inside frontend/
   vercel deploy --prod
   ```

   Set `VITE_API_URL` to the backend URL **before** that deploy, because it is
   compiled into the bundle.
6. **Close the CORS loop.** Copy the final frontend URL into the backend's
   `CORS_ORIGINS` (exact origin, no trailing slash) and redeploy the backend.
7. **Smoke test** with `scripts/smoke_test.ps1` (§7).

---

## 5. Driving the backend project from the CLI

Root Directory `backend`, entrypoint `app.main:app`, region `sin1` and
`maxDuration: 300` are all in `backend/vercel.json` (inside its single `web`
service, see §2), so a plain `vercel deploy` picks them up. The CLI uploads from
the directory you run it in, which is why the project is deployed from inside
`backend/` — the same place Root Directory points for a Git-connected project.

`vercel link` writes `backend/.vercel/project.json` (project id), `backend/.env.local`
(a local OIDC token) and a two-line `backend/.gitignore`; all of it is ignored by
Git, and none of it is uploaded to the deployment.

### Git-connected deploys (optional, one dashboard step)

`vercel link` also connects the GitHub repository, but a Git-triggered build starts
at the **repository root**, not at the directory you linked from, unless the
project's **Root Directory** is set. The CLI has no flag for that field, and the
repo root has no `vercel.json`, so a push fails with
`[MISSING_SERVICES] Project framework is set to "services", but no services are
declared`. Both projects are therefore **disconnected from Git** and deploy from the
CLI, which uploads the directory you run it in.

If you want push-to-deploy instead:

1. Vercel → `queryflow-api` → **Settings → General → Root Directory** → `backend` →
   **Save**. Same for `queryflow-frontend` → `frontend`.
2. Reconnect: `vercel git connect` from `backend/` and from `frontend/`.

After that a push to `main` deploys both projects. Keep the CLI path as the
fallback for when a build needs to be triggered without a commit.

Pushing the variables without printing them (bash; `--force` overwrites):

```bash
cd backend
while IFS='=' read -r name value; do
  case "$name" in ''|\#*) continue ;; esac
  printf '%s' "$value" | vercel env add "$name" production --force >/dev/null
  echo "set $name"
done < ../deploy-secrets/vercel-backend-env.txt
```

Only the **names** are echoed; values travel through stdin and never appear in the
terminal, a shell history file or a process list. `vercel env ls` lists the names
again. For a local run against the deployed settings, `vercel env pull .env.local`
inside `backend/` fetches them (that file is gitignored).

Logs while something misbehaves:

```bash
vercel logs <deployment-url>            # streaming
vercel inspect <deployment-url>         # build output, function size, region
```

A startup failure (`Missing required configuration`, `DB_SSL_CA_PEM does not look
like a PEM certificate`) appears in the build logs of the deployment itself,
because the module is imported when the function is first bundled.

---

## 6. Serverless behaviour, honestly

What lives where, and what that costs:

| Concern | Where it is stored | Consequence |
| --- | --- | --- |
| Idempotency of a confirmed insert | MySQL table `insert_idempotency` (1-hour TTL) | An exact replay returns the stored response even if it lands on a different instance. Safe. |
| Daily LLM cap | MySQL table `llm_daily_usage` | One row per user per UTC day, shared by every instance. Safe. |
| Sessions and insert previews | HMAC-signed tokens, no server state | Any instance can verify them. Safe. |
| Audit rows | MySQL `ai_audit_logs` | Written before the response is returned. Safe. |
| **Per-minute rate limits** | **In-process memory** (slowapi) | **Not shared between instances.** Vercel may run several at once, so the effective ceiling is roughly `RATE_LIMIT_PER_MINUTE × running instances`, and a fresh instance starts at zero. The daily cap and the Gemini spend cap are the real cost ceilings; treat the per-minute limit as burst smoothing. |
| Schema cache | In-process, TTL-based, rebuilt on demand | A new instance re-reads `INFORMATION_SCHEMA` once. Only latency. |
| `/tmp/queryflow-db-ca.pem` | Recreated from `DB_SSL_CA_PEM` on every cold start | Nothing to persist; the file is derived, never authoritative. |
| **Persistent background threads / cron** | **None** | There is no scheduler, no queue and no daemon. Anything that must happen on a schedule (audit purge, session cleanup) is a script you run: `scripts/purge_audit_logs.py`. |

**Connection budget.** Each instance builds three engines (reader, writer, audit)
and `DB_POOL_SIZE=1` + `DB_MAX_OVERFLOW=0` caps it at **3 connections** (one per
account); connections are recycled at 280 s, `pool_pre_ping` replaces dead ones,
and a request waits at most 15 s for a free slot. TiDB Starter allows 400
concurrent connections (5 000 with a spending limit), so even a hundred warm
instances stay inside it — but a traffic spike creates instances faster than TiDB
creates capacity, so keep `LLM_DAILY_LIMIT_PER_USER` low on a public demo.

Because `DB_MAX_OVERFLOW=0`, two requests that land on the *same* instance at the
same moment share its one reader connection through a 15 s queue instead of
opening a second one. That is the intended trade on a demo budget; raise
`DB_POOL_SIZE` before raising traffic.

**A dropped link is retried once.** A frozen instance wakes up with dead sockets
in its pools. `pool_pre_ping` catches the dead one at checkout and
`db._connect` disposes the pool and dials once more, so a single stale link does
not become a `503`. Only the connection is retried — never the caller's statement,
so an INSERT cannot run twice.

**Read-only sessions are best-effort, not the boundary.** `qf_reader` holds only
`SELECT` grants, which is what actually prevents a write. `sql_guard` also asks for
`SET SESSION TRANSACTION READ ONLY` and ignores a refusal: TiDB implements
`READ ONLY` as a no-op and answers `1235` unless `tidb_enable_noop_functions` is
on. Before that was made non-fatal, every read question on TiDB returned
`DB_UNAVAILABLE` — the guard statement, not the connection, was failing.

**Cold start and timeouts.** A frozen instance warms up in roughly 1–3 s. A chat
request is one model call (≈7–30 s) plus MySQL work, all inside the 300 s cap; the
slowest realistic case is a self-correction retry, which is still ~60 s. The
frontend should show its own loading state, not rely on the network.

---

## 7. Post-deploy smoke test

```bash
API=https://queryflow-api.vercel.app
SPA=https://queryflow-frontend.vercel.app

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
   error here means `CORS_ORIGINS` does not list the exact frontend origin.

`scripts/smoke_test.ps1 -ApiBase $API` automates 1, 3, 4, 5-without-confirming and
the `429`, prompting for the password with no echo.

---

## 8. Free-tier behaviour

- **Vercel Hobby is free without a card** for this workload: functions are billed
  per invocation and active CPU, and the Hobby allowance covers a demo. A frozen
  instance costs nothing; the first request after a quiet period pays the cold
  start (1–3 s). Check **Usage** in the dashboard rather than assuming.
- **TiDB Cloud Starter quota.** 5 GiB of row storage and 50 M request units a
  month. When either is used up the instance **refuses new connections** until
  the quota resets or you raise the spending limit; `/api/health` then reports
  `database.connected: false`. Watch **Usage** on the instance overview.
- **TiDB idle and connection limits.** The public endpoint drops connections that
  sit idle for ~340 s, and Starter allows 400 concurrent connections.
  `backend/app/db.py` recycles pooled connections every 280 s and `pool_pre_ping`
  replaces dead ones, so the first request after a freeze costs one reconnect
  rather than an error.
- **IP access list.** Hobby functions have no fixed outbound address, so TiDB needs
  `0.0.0.0/0` (see §3). Tighter rules need paid Vercel features; the app accounts
  are least-privilege either way.
- **Free databases may pause, throttle or be deleted** after inactivity. Treat
  any free tier as a demo, not a system of record.
- **Region.** `sin1` (Singapore) is set for the function; keep the TiDB instance in
  `ap-southeast-1`, or every query pays cross-continent latency and more request
  units.
- **Provider CA certificates expire.** When TLS starts failing with a certificate
  error, download the CA again, replace `DB_SSL_CA_PEM` and redeploy.

---

## 9. Keeping the public demo safe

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

## 9b. Public sign-up: rollout, off switch, removing an account

Sign-up lives in `POST /api/auth/register`; the SPA reaches it from **Create an account** on the sign-in
screen. Rolling it out to an existing deployment is four steps, all idempotent:

```powershell
# 1. new columns + unique email index (email optional, is_admin=0 for everyone)
cd backend; python scripts/migrate_signup.py --promote-admin <your-account>
cd ..

# 2. the qf_auth grants on an existing deployment (re-running is safe)
cd backend; python scripts/apply_signup_grants.py; cd ..
#    A brand-new deployment gets the same account from the normal setup path:
#    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/cloud_setup.ps1

# 3. the new environment variables, from deploy-secrets/vercel-backend-env.txt
#    (DB_AUTH_USER/DB_AUTH_PASSWORD plus the SIGNUP_* and GLOBAL_LLM_DAILY_LIMIT values)
# 4. redeploy the backend, then the frontend for the new sign-up screen
```

`--promote-admin` is the only way an account gets `is_admin = 1`; registration always writes 0 and the
API re-reads the flag on every request, so the role never travels in the token.

**Turn sign-up off instantly**: set `SIGNUP_ENABLED=false` on Vercel (or in `.env`) and redeploy, or just
`vercel env add SIGNUP_ENABLED production` with `false` and redeploy. The endpoint answers
`403 SIGNUP_DISABLED`; existing sessions and logins are unaffected.

**Delete an account** with the admin credentials. Its tokens stop working immediately because
`require_user` finds no row; audit rows are kept on purpose (the log is append-only):

```sql
DELETE FROM app_users WHERE username = 'name';
```

**What a public account can do**: read-only chat over `customers`, `products`, `orders`, its own audit
rows, and its own 20 questions per day (shared 300/day ceiling). Asked to add a record it is told that
inserts are limited to the workspace owner, and `/api/execute-insert` returns `403 ADMIN_ONLY` even if
a preview token were somehow obtained.

## 10. Rotating the Gemini key and capping spend

Rotation checklist:

1. Google AI Studio → **API keys** → *Create API key* (same project) → copy the new key.
2. Vercel → `queryflow-api` → **Settings → Environment Variables** → edit
   `GEMINI_API_KEY` → save, then **Redeploy** (variable changes need a new deployment
   to reach a running function).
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

## 11. What only you can do

- **Create the TiDB Cloud (or other MySQL 8) instance and the Vercel projects**
  (the projects already exist and deploy from the CLI; only the optional
  **Root Directory** field in *Settings → General* needs a dashboard visit, §5).
- Paste the secrets into Vercel (or let the CLI push them from
  `deploy-secrets/vercel-backend-env.txt`), and set `VITE_API_URL`.
- Click through the **CORS loop** (frontend URL → backend `CORS_ORIGINS` → redeploy).
- Create the Gemini key and set the spend cap.
- Choose and store the admin password, and run `create_user.py` against the cloud DB.
- Rotate the Gemini key that was pasted into a chat earlier.

Everything else — schema, grants, code, CI, this runbook — is in the repository.
