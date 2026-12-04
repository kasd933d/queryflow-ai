-- QueryFlow AI — least-privilege MySQL accounts for a *hosted* database
--
-- Same grants as db/grants.sql, but the accounts are host '%' instead of
-- 'localhost': a cloud MySQL only accepts TCP connections from another machine,
-- and a 'localhost' account never matches a client arriving from Render.
--
-- BEFORE RUNNING: replace every CHANGE_ME_* value below with a long random
-- password and put the same values in the Render dashboard (DB_READ_PASSWORD,
-- DB_WRITE_PASSWORD, DB_AUDIT_PASSWORD). Nothing else in the repo contains a
-- usable password.
--
--   openssl rand -base64 24     # generate one per account
--
-- '%' means "any host that can reach the server", so restrict it at the network
-- layer as well: the provider's IP allowlist (Aiven, TiDB Cloud) or its firewall
-- should only admit your API host.
--
-- Usage, from your machine, against the cloud server (TLS usually required):
--   mysql -h <host> -P <port> -u <admin> -p --ssl-mode=REQUIRED < db/grants_cloud.sql

-- qf_reader: generated read queries and the sign-in lookup. Read-only.
CREATE USER IF NOT EXISTS 'qf_reader'@'%' IDENTIFIED BY 'CHANGE_ME_reader_password';
GRANT SELECT ON queryflow.customers TO 'qf_reader'@'%';
GRANT SELECT ON queryflow.products  TO 'qf_reader'@'%';
GRANT SELECT ON queryflow.orders    TO 'qf_reader'@'%';
-- Login only needs to read users; no app account may create or change one.
GRANT SELECT ON queryflow.app_users TO 'qf_reader'@'%';

-- qf_writer: confirmed single-row inserts, dedupe rows and the daily LLM counter.
CREATE USER IF NOT EXISTS 'qf_writer'@'%' IDENTIFIED BY 'CHANGE_ME_writer_password';
GRANT SELECT, INSERT ON queryflow.customers TO 'qf_writer'@'%';
GRANT SELECT, INSERT ON queryflow.products  TO 'qf_writer'@'%';
GRANT SELECT, INSERT ON queryflow.orders    TO 'qf_writer'@'%';
-- Idempotency rows are claimed, completed and released, so this is the one table
-- where qf_writer needs UPDATE and DELETE.
GRANT SELECT, INSERT, UPDATE, DELETE ON queryflow.insert_idempotency TO 'qf_writer'@'%';
-- One counter row per user per day: incremented, never deleted.
GRANT SELECT, INSERT, UPDATE ON queryflow.llm_daily_usage TO 'qf_writer'@'%';

-- The audit table holds raw prompts, so it gets its own account: only the audit
-- logger can read or append it, and neither data account has any access.
CREATE USER IF NOT EXISTS 'qf_audit'@'%' IDENTIFIED BY 'CHANGE_ME_audit_password';
GRANT SELECT, INSERT ON queryflow.ai_audit_logs TO 'qf_audit'@'%';

FLUSH PRIVILEGES;
