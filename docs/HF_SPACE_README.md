---
title: QueryFlow AI API
emoji: 🔎
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# QueryFlow AI API

This repository is the **Hugging Face Space** for the QueryFlow AI backend (FastAPI +
MySQL). The frontend is deployed separately (Vercel/Netlify) and talks to this Space
over `/api`.

## Using this file

Hugging Face reads the YAML block above from **`README.md` at the root of the Space
repository**; it is what makes the Space a Docker Space listening on port `7860`.

This copy lives in `docs/` so the project's own `README.md` stays unchanged. When you
push the code to the Space:

```bash
cp docs/HF_SPACE_README.md README.md   # inside the Space checkout
```

Do not commit `deploy-secrets/`, `.env` or any `*.pem` file to the Space. The
repository's `.gitignore` already excludes them, and `.dockerignore` keeps them out of
the image as well.

## What the image does

`Dockerfile` (repository root):

1. `python:3.12-slim`
2. installs `backend/requirements.txt`
3. copies `backend/`
4. runs `uvicorn app.main:app --host 0.0.0.0 --port 7860` as uid 1000

The binary dependencies are pure-Python wheels (`pymysql`, `cryptography`), so the
build needs no compilers and finishes in a couple of minutes.

## Configuration

Set every value under **Settings → Variables and secrets** of the Space:

- **Variables** (visible in the Space settings): `APP_ENV`, `CORS_ORIGINS`,
  `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_READ_USER`, `DB_WRITE_USER`, `DB_AUDIT_USER`,
  `DB_SSL_CA_PEM`, `DEFAULT_PROVIDER`, `DEFAULT_MODEL`, `GEMINI_MODELS`, the rate-limit
  and retention values.
- **Secrets** (write-only): `APP_SECRET_KEY`, `DB_READ_PASSWORD`,
  `DB_WRITE_PASSWORD`, `DB_AUDIT_PASSWORD`, `GEMINI_API_KEY`, and
  `OPENAI_API_KEY` / `GROQ_API_KEY` if you use those providers.

`deploy-secrets/hf-env.txt` lists all of them with their values ready to copy.

Spaces has no *Secret Files*, so the TiDB CA certificate travels as text:
`DB_SSL_CA_PEM` holds the whole PEM. At startup the app writes it to a temp file and
uses that path, exactly as it would use `DB_SSL_CA`. A single-line value with literal
`\n` escapes (the form in `hf-env.txt`) works as well.

## Checking it

- The Space shows **Running** once `uvicorn` answers on `7860`.
- `https://<owner>-<space>.hf.space/api/health` returns
  `{"status": "ok", "database": {"connected": true, ...}}`.
- `https://<owner>-<space>.hf.space/docs` is the OpenAPI UI.

`CORS_ORIGINS` must contain the exact frontend origin (scheme included, no trailing
slash). It is read at startup, so changing it restarts the Space.

## Free tier

CPU Basic gives 2 vCPU, 16 GB RAM and a 50 GB disk that is **not persistent** (it is
wiped on every restart; QueryFlow keeps all state in MySQL, so that is fine). A free
Space is paused after 48 hours without requests and wakes on the next visit, which
takes a few seconds. Note that Hugging Face currently requires a PRO subscription to
create a Docker Space on `cpu-basic` hardware — see `DEPLOY.md`.
