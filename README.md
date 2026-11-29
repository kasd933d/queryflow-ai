# QueryFlow AI

Ask questions about your MySQL data in plain English. QueryFlow AI generates SQL, runs it through a
guard that only allows read-only `SELECT`s, and shows the SQL it executed. Adding a record always
requires an editable preview and an explicit **Confirm & Insert into MySQL** click.

## Stack

- **Database:** MySQL 8 (tested against XAMPP MariaDB 10.4 — see the compatibility note below)
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 + PyMySQL, sqlglot, slowapi
- **Frontend:** React 18, Vite, Tailwind CSS 3, lucide-react, Vitest
- **LLM providers:** Gemini, OpenAI or Groq (selected in the header, keys stay server-side)

## Setup (10 commands)

```bash
# 1. Database (run from the project root)
mysql -u root -p < db/schema.sql
mysql -u root -p < db/seed.sql
mysql -u root -p < db/grants.sql

# 2. Backend
cp .env.example .env            # then set APP_SECRET_KEY and at least one provider API key
cd backend && python -m venv .venv
.venv/Scripts/activate          # Windows; use `source .venv/bin/activate` on macOS/Linux
pip install -r requirements.txt
uvicorn app.main:app --reload   # http://localhost:8000

# 3. Frontend (new terminal, from the project root)
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Open <http://localhost:5173>. The API docs are at <http://localhost:8000/docs>.

## Database accounts

`db/grants.sql` creates three least-privilege accounts:

| Account | Rights | Used for |
| --- | --- | --- |
| `qf_reader` | `SELECT` on `customers`, `products`, `orders` only | every generated read query |
| `qf_writer` | `SELECT, INSERT` on the data tables; all rights on `insert_idempotency` | confirmed inserts, dedupe rows |
| `qf_audit` | `SELECT, INSERT` on `ai_audit_logs` only | audit rows and `GET /api/logs` |

The audit table holds raw prompts, so it has its own account: neither data account can read or write
it, and a guard bug in the read path cannot reach the prompts. No account can `UPDATE` or `DELETE`
`ai_audit_logs`, so audit rows are append-only; `qf_writer`'s `UPDATE`/`DELETE` covers only the
`insert_idempotency` rows it claims and releases. The audit log lives in `ai_audit_logs` (`system: true` in
the schema explorer). Grants are additive, so an existing install must also run
`REVOKE SELECT ON queryflow.ai_audit_logs FROM 'qf_reader'@'%';` (and the same for `qf_writer`) once.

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
5. Confirmation verifies the HMAC preview token (table + audit id + expiry), claims the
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
then deletes the test row. It runs when the seed database is reachable and skips otherwise. Cleanup
needs `DELETE`, which `qf_writer` deliberately lacks, so the test uses `DB_ADMIN_USER` /
`DB_ADMIN_PASSWORD` (defaults: `root` with an empty password, as XAMPP ships).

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
  that response, while the same key with different values is `409 IDEMPOTENCY_CONFLICT`. Each preview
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
- Rate limits are per client IP (`RATE_LIMIT_PER_MINUTE`, default 30/min) on `/chat` and
  `/execute-insert`.
- `/api/health` reports `degraded` (amber in the header) when the data connection works but the
  audit account does not, because no request could then be recorded.
- Audit rows contain prompts, which may include personal data. Keep `AUDIT_RETENTION_DAYS` (default
  90) and purge manually as an administrator — every app account is denied `DELETE`:

  ```sql
  DELETE FROM ai_audit_logs WHERE created_at < NOW() - INTERVAL 90 DAY;
  ```

- The app never sends API keys or DB passwords to the browser, and text from the model or database
  is rendered as React text only (no `dangerouslySetInnerHTML`).

## Project layout

```
db/                 schema.sql, seed.sql, grants.sql
backend/app/        config, db, schemas, errors, limiter, main
backend/app/llm/    provider adapters + prompts (Gemini, OpenAI, Groq)
backend/app/services/ router, sql_guard, insert_guard, schema_service, audit, tokens
backend/app/routes/ chat, insert, schema, logs, health
backend/tests/      guard, insert, schema, token, router and HTTP tests
frontend/src/       api client, hooks, components, utils, tests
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
