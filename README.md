# QueryFlow AI

Ask questions about your MySQL data in plain English. QueryFlow AI generates SQL, runs it through a
guard that only allows read-only `SELECT`s, and shows the SQL it executed. Adding a record always
requires an editable preview and an explicit **Confirm & Insert into MySQL** click.

## Live Demo

**[queryflow-frontend.vercel.app](https://queryflow-frontend.vercel.app)** — the app running against the
hosted API ([`queryflow-api.vercel.app/api/health`](https://queryflow-api.vercel.app/api/health))
and a managed MySQL database.

Sign in, or use **Create an account** on the sign-in screen. Self-registered accounts are read-only
(no inserts), get 20 questions per UTC day and share the demo dataset; the operator account keeps
inserts and 100 questions a day.

## Stack

- **Database:** MySQL 8 (tested against XAMPP MariaDB 10.4 — see the compatibility note below)
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 + PyMySQL, sqlglot, slowapi
- **Frontend:** React 18, Vite, Tailwind CSS 3, lucide-react, Vitest
- **LLM providers:** Gemini, OpenAI or Groq (selected in the header, keys stay server-side)

## Setup (no Docker)

```bash
# 1. Database (run from the project root, as a MySQL admin)
mysql -u root -p < db/schema.sql
mysql -u root -p < db/seed.sql
#    Edit db/grants.sql first: replace the three CHANGE_ME_* passwords.
mysql -u root -p < db/grants.sql

# 2. Configuration
cp .env.example .env
#    Fill in APP_SECRET_KEY (`openssl rand -hex 32`), the three DB passwords you
#    just set in db/grants.sql, and at least one provider API key.
#    The app refuses to start with blanks, so a half-configured deployment fails
#    immediately instead of running with a known default.

# 3. Backend
cd backend && python -m venv .venv
.venv/Scripts/activate          # Windows; use `source .venv/bin/activate` on macOS/Linux
pip install -r requirements.txt
python scripts/create_user.py --username sara   # prompts for a password; one per person
uvicorn app.main:app --reload   # http://localhost:8000

# 4. Frontend (new terminal, from the project root)
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Open <http://localhost:5173> and sign in with the account created above, or use **Create an account** on
that screen to sign up. The API docs are at
<http://localhost:8000/docs>. In development the Vite dev server proxies `/api` to
`http://127.0.0.1:8000`, so the SPA uses a relative API path and no `VITE_API_URL` is needed.

Nothing in the runtime uses Docker: the database runs as a normal MySQL service (XAMPP MariaDB
locally, a managed MySQL in the cloud) and the API is a plain uvicorn process.

## Database accounts

`db/grants.sql` creates four least-privilege accounts:

| Account | Rights | Used for |
| --- | --- | --- |
| `qf_reader` | `SELECT` on `customers`, `products`, `orders`, plus `SELECT` on `app_users` for login | every generated read query, sign-in lookup |
| `qf_writer` | `SELECT, INSERT` on the data tables; all rights on `insert_idempotency`; `SELECT, INSERT, UPDATE` on `llm_daily_usage` | confirmed inserts, dedupe rows, the daily LLM counter |
| `qf_audit` | `SELECT, INSERT` on `ai_audit_logs` only | audit rows and `GET /api/logs` |
| `qf_auth` | `SELECT, INSERT` on `app_users` only | public sign-up (`POST /api/auth/register`) |

The audit table holds raw prompts, so it has its own account: neither data account can read or write
it, and a guard bug in the read path cannot reach the prompts. No account can `UPDATE` or `DELETE`
`ai_audit_logs`, so audit rows are append-only; `qf_writer`'s `UPDATE`/`DELETE` covers only the
`insert_idempotency` rows it claims and releases. The audit log lives in `ai_audit_logs` (`system: true` in
the schema explorer). Grants are additive, so an existing install must also run
`REVOKE SELECT ON queryflow.ai_audit_logs FROM 'qf_reader'@'%';` (and the same for `qf_writer`) once,
using whichever host your accounts were created with (`db/grants.sql` defaults to `localhost`).

## Sign-in and per-user identity

The PRD lists multi-user authentication as a v1 non-goal; it was added at the owner's request because
`/api/logs` serves prompts and `/api/execute-insert` writes rows. Every `/api` route except
`/api/health` and `/api/auth/login` now requires a session:

- `POST /api/auth/login` checks `app_users` with PBKDF2-SHA256 (260k rounds, per-user salt) and returns
  an HMAC-SHA256 session token (id, username, expiry). Login is limited to 10 attempts/minute per IP.
- `GET /api/auth/me` returns the current identity. There is no session table: signing out is the
  browser dropping the token, and every token expires after `SESSION_TTL_MINUTES` (default 720).
  Every token also carries the user's `session_epoch`, which `require_user` compares with the stored
  value on each request, so a deactivated account is locked out at once and
  `python scripts/revoke_sessions.py --username sara` (or `--all`) ends that user's issued tokens
  without touching the password; resetting a password does the same for that account.
- Missing or invalid tokens get `401 AUTH_REQUIRED` / `401 AUTH_INVALID` with `WWW-Authenticate: Bearer`.
  The SPA shows the sign-in screen again on any 401.
- `POST /api/chat`, `/api/execute-insert` and `/api/cancel-insert` record the signed-in username in
  `ai_audit_logs.app_user`, and `GET /api/logs` only returns that user's rows.
- Rate limits are keyed per signed-in user (falling back to the client IP for anonymous calls).
- Only `qf_auth` can write `app_users`, and only by INSERT (see *Public sign-up* below). Create,
  reset or promote accounts with `python scripts/create_user.py --username sara [--admin]`
  (admin credentials, password typed via `getpass`). `app_users` is hidden from `/api/schema` and
  from the model's schema text.

## Public sign-up

`POST /api/auth/register` creates a **normal** account and returns the same `{token, expires_at, user}`
body as login, so the browser is signed in immediately. There is no role in the request: the walkthrough
writes `is_admin = 0` and only the operator scripts can change that. `GET /api/auth/me` re-reads the
flag from the database on every request, so a token can never be edited into an admin session.

- **Username**: 3-30 characters, letters/digits/underscore. **Password**: at least 10 characters,
  rejected when it is a common password, a repeated pattern, or contains the username at least three
  characters long.
- **Email is optional** and never used for sign-in. Requiring an address without sending a verification
  mail would promise a recovery path that does not exist, so it is only stored (lowercase, unique when
  given) if the person wants to leave one.
- **Read-only by default.** A self-registered account can ask questions but never insert: the chat
  answers that adding records is limited to the workspace owner, and `/api/execute-insert` returns
  `403 ADMIN_ONLY`. Inserts stay with the operator account because every user shares one demo dataset;
  a per-user row cap would not stop one visitor from filling the customers table that everyone else
  queries.
- **Abuse limits.** `SIGNUP_RATE_LIMIT_PER_HOUR` (default 5) per client IP, where the IP comes from the
  proxy's `X-Forwarded-For`; `SIGNUP_DAILY_LIMIT` (default 50) accounts per UTC day across the whole
  deployment; a hidden honeypot field; and `SIGNUP_ENABLED=false` closes the endpoint immediately.
- **Quota.** A new account gets `SIGNUP_LLM_DAILY_LIMIT` calls per UTC day (default 20) while the
  operator's admin account keeps `LLM_DAILY_LIMIT_PER_USER` (default 100). `GLOBAL_LLM_DAILY_LIMIT`
  (default 300) caps every account together and answers `429 GLOBAL_LIMIT_REACHED` with a friendly
  "come back tomorrow" message before the provider is called, so a spent demo costs nothing.
- **Optional human check.** Set `TURNSTILE_SECRET` and the endpoint verifies a Cloudflare Turnstile
  token (free); leave it empty and the check is skipped.

Turning sign-up off, deleting an account, or promoting one — all with the admin credentials:

```bash
# instantly: no new accounts, existing sessions keep working
vercel env add SIGNUP_ENABLED production   # then enter: false
# or locally: set SIGNUP_ENABLED=false in .env and restart

# delete a user (their tokens stop working at once; audit rows are kept)
mysql --database=queryflow -u '<admin>' -p -e "DELETE FROM app_users WHERE username = 'name';"

# make an existing account the operator's
cd backend && python scripts/migrate_signup.py --promote-admin name
```

**Existing installations** must add the table, the audit column and the reader grant once (the login
lookup reads `app_users` through `qf_reader`):

```sql
CREATE TABLE IF NOT EXISTS app_users (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  session_epoch INT UNSIGNED NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_app_users_username (username)
) ENGINE=InnoDB;
ALTER TABLE ai_audit_logs
  ADD COLUMN app_user VARCHAR(64) NOT NULL DEFAULT 'system' AFTER execution_status,
  ADD KEY idx_audit_user (app_user, id);
GRANT SELECT ON queryflow.app_users TO 'qf_reader'@'%';
-- Sessions can be revoked (see the script above); without this column the login
-- lookup and every authenticated request fail.
ALTER TABLE app_users ADD COLUMN session_epoch INT UNSIGNED NOT NULL DEFAULT 0;

-- Public deployments: the per-user daily LLM counter, plus the writer's grant.
CREATE TABLE IF NOT EXISTS llm_daily_usage (
  app_user VARCHAR(64) NOT NULL,
  usage_date DATE NOT NULL,
  request_count INT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (app_user, usage_date)
) ENGINE=InnoDB;
GRANT SELECT, INSERT, UPDATE ON queryflow.llm_daily_usage TO 'qf_writer'@'%';
-- (use the host your grants use: '%' for a hosted database, 'localhost' locally)
```

Rows written before this change keep `app_user = 'system'`, so they will not appear in any user's
scoped feed. `SESSION_TTL_MINUTES` and the signing key (`APP_SECRET_KEY`) are the only knobs.
Tokens issued before the `session_epoch` column existed carry no epoch and count as epoch 0, so
adding it signs nobody out.

## How a request flows

1. The message plus recent history goes to the selected provider with the live `INFORMATION_SCHEMA`
   text, today's date and the clarification budget.
2. The model returns one validated `AIDecision` (`AMBIGUOUS`, `READ`, `INSERT`, `UNSUPPORTED`).
   Invalid JSON is retried once, then surfaces as `502 LLM_ERROR`.
3. **READ:** `sql_guard` masks string literals, rejects comments/multiple statements/write nodes,
   enforces the table allowlist and parameter contract, caps rows at 500 (+1 to detect truncation)
   and executes on the read-only connection. A retryable MySQL error triggers exactly one
   self-correction attempt.
4. **INSERT:** `insert_guard` discards unknown and server-managed columns, validates and resolves
   references, computes `total_amount` for orders, and returns a preview. The model's own
   `sql_query` is display-only and is never executed.
5. Confirmation verifies the HMAC preview token (table + audit id + expiry + a hash of the values
   the preview showed, so it cannot authorize different data), claims the
   `idempotency_key` in MySQL (an exact replay returns the stored response, the same key with
   different values is a `409`), re-validates every value on the server, builds the parameterized
   `INSERT` itself and runs it in one transaction.
6. Every request writes exactly one audit row per state change (`SUCCESS`, `FAILED`, `BLOCKED`,
   `CLARIFICATION`, `PENDING_CONFIRMATION`, `CANCELLED`, `EXPIRED`).

## Tests

```bash
cd backend && python -m pytest -q        # unit/API tests: no MySQL or API key needed
cd frontend && npx vitest run            # CSV export and insert validation
cd frontend && npm run build             # production build
```

### Golden routing suite

`backend/tests/golden/prompts.json` holds the PRD Section 9 routing prompts (`AMBIGUOUS`,
`READ`, `INSERT`, `UNSUPPORTED`, including the clarification-pill click, the follow-up turn and the
SQL-injection name) with their expected intents. `backend/tests/test_golden_prompts.py` replays the
raw provider text stored in `backend/tests/golden/recordings/` through the real
`generate_decision` path (fence stripping, coercion, `AIDecision` validation), so it runs with no
API key and no MySQL connection. The schema in the prompt is the frozen snapshot in
`backend/tests/golden/schema.txt`, so replays are deterministic.

The shipped `recordings/gemini.json` is marked `"source": "synthetic"`: it holds hand-written
placeholder replies, not provider output, until a real recording is made. To record real responses
(billable, one call per prompt) and overwrite the file:

```bash
cd backend && python scripts/record_golden_prompts.py                 # default provider/model
cd backend && python scripts/record_golden_prompts.py --provider openai --model gpt-4o-mini
```

The recorder prints `ok`/`MISMATCH` per prompt and exits non-zero on any mismatch, so it doubles as
a live routing check. Without a real key it exits `2` and records nothing.

`backend/tests/test_insert_live_db.py` is the one exception: it builds a real order preview, confirms
it through `POST /api/execute-insert`, checks the computed `total_amount` and the `SUCCESS` audit row,
then deletes the test row. It runs when the seed database is reachable and skips otherwise. It creates
its own temporary account (random username and password) and signs in with it, then deletes it — no
fixture account with a shared password exists in the schema, the seed data or the tests. Cleanup needs
`DELETE`, which `qf_writer` deliberately lacks, so the test uses `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD`
(defaults: `root` with an empty password, as XAMPP ships locally).

## Live provider check (optional)

After adding a real key to `.env`, this opt-in script sends four real prompts through the same
`handle_chat` flow the API uses and prints each intent, generated SQL and result count:

```bash
cd backend && python scripts/check_live_llm.py            # default provider/model
cd backend && python scripts/check_live_llm.py --provider openai --model gpt-4o-mini
```

It exits with code `2` without calling the provider if the key is missing or looks like a `your-`
placeholder, or if MySQL is unreachable. It makes billable provider calls and writes one audit row
per prompt; the insert prompt only creates a preview, so seed data is not changed.

## Configuration notes

- `QUERY_FAILED` is an added error code returned with `status: "ERROR"` when a guarded query passes
  validation but MySQL still rejects it (for example after a failed self-correction). `UNSUPPORTED`
  requests are audited as `BLOCKED`.
- Idempotency for `POST /api/execute-insert` lives in MySQL (`insert_idempotency`, 1-hour TTL), so
  dedupe survives restarts and works across uvicorn workers. A row holds the idempotency key, the
  target table, a SHA-256 of the confirmed values and the stored response: an exact replay returns
  that response. A confirmation whose values no longer match the preview is refused with
  `403 PREVIEW_VALUES_MISMATCH` before the store is consulted, and a key reused with a different
  payload is `409 IDEMPOTENCY_CONFLICT`. Each preview
  card generates one key and reuses it on retries. Existing installs must create the table (see
  `db/schema.sql`) and grant `qf_writer` `SELECT, INSERT, UPDATE, DELETE` on it.
- `insert_idempotency` is internal bookkeeping: it is never shown in `/api/schema` and never appears
  in the schema text sent to the model, which only ever sees `customers`, `products` and `orders`.
  `ai_audit_logs` stays visible but flagged `system: true`.
- The preview token is HMAC-SHA256 signed with `APP_SECRET_KEY`; rotate the key to invalidate all
  outstanding previews. Set a long random value (`openssl rand -hex 32`).
- `MAX_EXECUTION_TIME` is MySQL 8 syntax. On MariaDB the guard automatically falls back to
  `max_statement_time`; if neither is supported, the session simply runs without a per-query timeout.
- MariaDB 10.4 accepts the schema and seed files as written (the `CHECK` constraints are parsed and
  ignored). MySQL 8 enforces them. MariaDB also reports `int(10) unsigned` rather than `int unsigned`
  in the schema explorer — purely cosmetic.
- Rate limits are per signed-in user (`RATE_LIMIT_PER_MINUTE`, default 30/min) on `/chat` and
  `/execute-insert`, keyed by the session token with the client IP as the fallback. `/api/chat`
  additionally has a per-IP ceiling (`RATE_LIMIT_PER_IP_PER_MINUTE`, default 20/min, using
  `X-Forwarded-For` behind a proxy) so one account cannot farm provider credits and one IP cannot
  create many accounts to do it. Both are in-process per worker.
- Every chat call also spends from a MySQL-backed daily counter
  (`LLM_DAILY_LIMIT_PER_USER`, default 100 per UTC day, `0` disables it). The counter survives
  restarts and is shared across workers; a spent cap answers `429 DAILY_LIMIT_REACHED` before the
  model is contacted. That table is the cost ceiling of a public deployment.
- `/api/health` reports `degraded` (amber in the header) when the data connection works but the
  audit account does not, because no request could then be recorded.
- Audit rows contain prompts, which may include personal data. Email addresses and phone numbers are
  masked as `[email]` / `[phone]` before a row is written, and `AUDIT_RETENTION_DAYS` (default 90)
  drives the purge script. Every app account is denied `DELETE` on the audit table, so the script
  connects with `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD` (defaults: `root` with an empty password):

  ```bash
  cd backend && python scripts/purge_audit_logs.py --dry-run          # count, delete nothing
  cd backend && python scripts/purge_audit_logs.py                    # uses AUDIT_RETENTION_DAYS
  cd backend && python scripts/purge_audit_logs.py --days 30          # override the window
  ```

- The app never sends API keys or DB passwords to the browser, and text from the model or database
  is rendered as React text only (no `dangerouslySetInnerHTML`).

## Configuration reference

Every backend value comes from `.env` at the project root (or the process environment, which takes
precedence). `.env` is git-ignored; `.env.example` lists the same keys with placeholders only.

| Variable | Example | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` / `production` | Production means INFO logging and no verbose error text in responses. |
| `APP_SECRET_KEY` | `openssl rand -hex 32` | Signs session tokens and insert-preview tokens. Required, 32+ chars. |
| `CORS_ORIGINS` | `https://app.example.com` | Comma-separated browser origins allowed to call the API. `*` is refused outside development. |
| `DB_HOST`, `DB_PORT`, `DB_NAME` | `localhost`, `3306`, `queryflow` | MySQL server the schema was imported into. |
| `DB_READ_USER` / `DB_READ_PASSWORD` | `qf_reader` (TiDB: `<prefix>.qf_reader`) | SELECT-only account for generated queries and the sign-in lookup. |
| `DB_WRITE_USER` / `DB_WRITE_PASSWORD` | `qf_writer` | Confirmed inserts, dedupe rows, daily LLM counter. |
| `DB_AUDIT_USER` / `DB_AUDIT_PASSWORD` | `qf_audit` | Audit rows only (`ai_audit_logs`). |
| `DB_AUTH_USER` / `DB_AUTH_PASSWORD` | `qf_auth` (TiDB: `<prefix>.qf_auth`) | Public sign-up only: `SELECT, INSERT` on `app_users`. |
| `DB_SSL_CA` | `/etc/secrets/ca.pem` | CA certificate for a hosted MySQL; empty for a local server. |
| `DB_SSL_VERIFY_IDENTITY` | `true` | Verify the server certificate hostname. |
| `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD` | `root`, empty | Operator scripts only (`create_user`, `revoke_sessions`, `purge_audit_logs`), never the app. |
| `DEFAULT_PROVIDER`, `DEFAULT_MODEL` | `gemini`, `gemini-3.5-flash-lite` | Provider/model the UI starts on. |
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY` | empty | Server-side provider keys; empty disables that provider. |
| `GEMINI_MODELS`, `OPENAI_MODELS`, `GROQ_MODELS` | comma separated | Model catalog; the first entry is that provider's default. |
| `RATE_LIMIT_PER_MINUTE` | `30` | Per-user requests/minute on `/chat` and `/execute-insert`. |
| `RATE_LIMIT_PER_IP_PER_MINUTE` | `20` | Extra per-IP ceiling on `/api/chat`. |
| `LLM_DAILY_LIMIT_PER_USER` | `100` | LLM calls per user per UTC day (the admin account's cap). |
| `SIGNUP_LLM_DAILY_LIMIT` | `20` | Same cap for self-registered accounts. |
| `GLOBAL_LLM_DAILY_LIMIT` | `300` | Calls per UTC day across every account; 0 disables. |
| `SIGNUP_ENABLED` | `true` | `false` closes `POST /api/auth/register` immediately. |
| `SIGNUP_DAILY_LIMIT` | `50` | New accounts per UTC day across the deployment. |
| `SIGNUP_RATE_LIMIT_PER_HOUR` | `5` | Sign-up attempts per client IP per hour. |
| `TURNSTILE_SECRET` | empty | Cloudflare Turnstile secret; empty skips the human check. |
| `MAX_ROWS` | `500` | Row cap for a generated SELECT. |
| `QUERY_TIMEOUT_MS` | `10000` | Per-query MySQL timeout where the server supports one. |
| `PREVIEW_TTL_MINUTES` | `15` | How long an insert preview stays confirmable. |
| `CLARIFICATION_MAX_ROUNDS` | `2` | Follow-up questions the model may ask. |
| `HISTORY_MAX_MESSAGES` | `10` | Conversation turns sent with each prompt. |
| `AUDIT_RETENTION_DAYS` | `90` | Window for `scripts/purge_audit_logs.py`. |
| `SESSION_TTL_MINUTES` | `720` | Sign-in lifetime. |
| `VITE_API_URL` | `https://api.example.com` | **Frontend** build-time setting (`frontend/.env` or the host's dashboard). Empty = same origin. |

## Deploying for public use

The stack has three parts that deploy independently: a MySQL database, the FastAPI service and the
static React build. No Docker anywhere.

**1. Database.** TiDB Cloud Starter is the primary target (MySQL-compatible); Railway or a paid
Aiven plan work the same way. Import the schema and the least-privilege accounts, then hand the API
the credentials:

```bash
mysql -h <host> -P <port> -u <admin> -p < db/schema.sql
mysql -h <host> -P <port> -u <admin> -p < db/grants_cloud.sql   # after editing the CHANGE_ME passwords
mysql -h <host> -P <port> -u <admin> -p < db/seed.sql           # optional demo rows
```

The API connects from another machine, so use `db/grants_cloud.sql`: it creates the same three
least-privilege accounts with host `%`, while `db/grants.sql` creates them `@'localhost'`, which a
hosted MySQL never matches for a client arriving from Render. `%` means "any host that can reach
the server", so keep the provider's IP allowlist or firewall limited to your API host. Set
`DB_HOST`, `DB_PORT`, `DB_NAME`, the three account pairs and `DB_SSL_CA` to the CA file the
provider gives you. Leaving `DB_SSL_CA` empty means "no TLS", which a hosted MySQL will normally
refuse — that is the intended nudge.

On **TiDB Cloud Starter** TLS is mandatory (`--ssl-mode=VERIFY_IDENTITY --ssl-ca=ca.pem`), the port
is `4000`, and every user name must carry the instance prefix, so the accounts are
`<prefix>.qf_reader`, `<prefix>.qf_writer` and `<prefix>.qf_audit`. `scripts/make_env.ps1` (called by
`scripts/cloud_setup.ps1`) adds that prefix to `render-env.txt` and the setup script creates the
accounts under the same names.

`DEPLOY.md` has the full runbook: the exact variable tables per platform, the order of the steps,
a post-deploy smoke test, free-tier behaviour and how to keep the public demo safe.

**2. First admin user.** No account exists after a fresh import, and no app account may write
`app_users`, so run the script once against the cloud database from your machine (the script reads
the same `.env`, including `DB_SSL_CA`):

```bash
cd backend
DB_HOST=<host> DB_PORT=<port> DB_NAME=queryflow DB_SSL_CA=./ca.pem \
  DB_ADMIN_USER=<admin> DB_ADMIN_PASSWORD=<admin password> \
  python scripts/create_user.py --username admin
# prompts twice: password, no echo; resets the password (and signs out) if the user exists
```

Further users are created the same way; `scripts/revoke_sessions.py --username <name>` signs one out
without changing the password.

**3. API on Vercel (Python function).** Its own Vercel project with Root Directory `backend`:
`app/main.py` exports the FastAPI `app`, and `backend/vercel.json` sets region `sin1` and
`maxDuration: 300` (the Hobby maximum, ~10x a slow Gemini turn). The CA certificate travels as the
`DB_SSL_CA_PEM` variable, because Vercel's filesystem is read-only apart from `/tmp`; the app writes
it there at startup. Set `APP_ENV=production` and `CORS_ORIGINS` to the SPA's origin. Any other
Python host still works: install `backend/requirements.txt` and run
`uvicorn app.main:app --host 0.0.0.0 --port $PORT` (`backend/Procfile` has that line).

**4. Frontend on Vercel (or Netlify).** Root directory `frontend`, build `npm run build`, output
`dist`. `frontend/vercel.json` adds the SPA rewrite so a deep link serves `index.html`. Set
`VITE_API_URL` to the API origin (`https://queryflow-api.vercel.app`) in the host's environment
variables — it is baked in at build time, so change it before building, and redeploy after changing
it. Netlify uses the same build/output and a `[[redirects]]` rule equivalent to the Vercel rewrite.

**5. Check it.** Load the SPA, sign in, ask one question, and confirm `GET /api/health` reports
`status: "ok"` with `database.connected: true`. If the browser shows a CORS error, `CORS_ORIGINS`
does not list the SPA's exact origin (scheme included, no trailing slash).

The daily LLM cap, idempotency and audit rows are all MySQL rows, so any instance may serve any
request. The **per-minute** limits are in-process memory: exact for one uvicorn worker, approximate on
Vercel, where several instances each keep their own counters. Keep `LLM_DAILY_LIMIT_PER_USER` low
enough that a busy day cannot drain your provider credits.

## Secrets in this repository

The history and the working tree contain **no** provider API keys, database passwords, signing keys or
demo account. Specifically:

- `.env` has never been committed (it is in `.gitignore`, along with `.env.local` and `.dev.vars`).
- `.env.example` holds placeholders only; `backend/app/config.py` has no default password or secret
  and refuses to start when one is blank, so a copied template cannot run by accident.
- `db/grants.sql` and `db/grants_cloud.sql` ship `CHANGE_ME_*` placeholders that must be replaced
  before either is executed.
- Tests need no credentials: the unit/API suites patch MySQL, and the opt-in live test creates a
  temporary account with a random password instead of reusing a fixture login.

If you fork this and ever commit a real key, rotate it at the provider first, then rewrite history
(`git filter-repo --invert-paths --path .env`) — deleting it in a later commit is not enough.

## Project layout

```
db/                 schema.sql, seed.sql, grants.sql, grants_cloud.sql (host '%')
backend/app/        config, db, schemas, errors, limiter, main
backend/app/llm/    provider adapters + prompts (Gemini, OpenAI, Groq)
backend/app/services/ router, sql_guard, insert_guard, schema_service, audit, tokens
backend/app/routes/ auth, chat, insert, schema, logs, health
backend/tests/      guard, insert, schema, token, auth, router and HTTP tests
frontend/src/       api client, hooks, components, utils, tests
DEPLOY.md           deployment runbook: env vars, checklist, smoke tests
db/grants_cloud.sql  least-privilege accounts for a hosted MySQL (host '%')
backend/vercel.json Vercel project config: region sin1, maxDuration 300
backend/.vercelignore  keeps .venv/tests out of the function bundle
backend/Procfile    one-line uvicorn command for hosts that read one
frontend/vercel.json  SPA build + rewrite for Vercel
```

## Troubleshooting

- **Header shows "Disconnected"** — MySQL is not running or `.env` credentials are wrong. Start
  MySQL/XAMPP, then use **Retry**.
- **`LLM_ERROR` / provider disabled** — no valid API key for that provider in `.env`. Placeholder
  values starting with `your-` count as unset.
- **`410 PREVIEW_EXPIRED`** — previews live `PREVIEW_TTL_MINUTES` (default 15). Ask again to get a
  fresh card.
- **`503 DB_UNAVAILABLE`** — the reader/writer account cannot connect; re-run `db/grants.sql` and
  check `DB_HOST`, `DB_PORT`, `DB_NAME`.
- **Sign-in fails / instant sign-out** — `401 INVALID_CREDENTIALS` means no matching active row in
  `app_users`; create one with `scripts/create_user.py`. Instant sign-out after a reload means
  `APP_SECRET_KEY` changed, which invalidates every issued session token.
- **`500` on every prompt after upgrading** — the audit table predates `app_user`; run the migration
  SQL in *Sign-in and per-user identity* (or re-run `db/schema.sql` on a fresh install).
