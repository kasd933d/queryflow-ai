-- QueryFlow AI — least-privilege MySQL accounts
--
-- BEFORE RUNNING: replace every CHANGE_ME_* value below with a long random
-- password and put the same values in .env (DB_READ_PASSWORD,
-- DB_WRITE_PASSWORD, DB_AUDIT_PASSWORD). Nothing else in the repo contains a
-- usable password, so these three literals are the only copy.
--
--   openssl rand -base64 24     # generate one per account
--
-- 'localhost' means "this machine only"; see the note at the bottom for a
-- hosted MySQL, where the API connects from another host.
-- Usage: mysql -u root -p < db/grants.sql
-- Existing installs: rerun the file after editing the passwords, or `ALTER USER`
-- each account and rerun the GRANTs (they are idempotent).

-- qf_reader: generated read queries and the sign-in lookup. Read-only.
CREATE USER IF NOT EXISTS 'qf_reader'@'localhost' IDENTIFIED BY 'CHANGE_ME_reader_password';
GRANT SELECT ON queryflow.customers TO 'qf_reader'@'localhost';
GRANT SELECT ON queryflow.products  TO 'qf_reader'@'localhost';
GRANT SELECT ON queryflow.orders    TO 'qf_reader'@'localhost';
-- Login only needs to read users; no app account may create or change one.
GRANT SELECT ON queryflow.app_users TO 'qf_reader'@'localhost';

-- qf_writer: confirmed single-row inserts, dedupe rows and the daily LLM counter.
CREATE USER IF NOT EXISTS 'qf_writer'@'localhost' IDENTIFIED BY 'CHANGE_ME_writer_password';
GRANT SELECT, INSERT ON queryflow.customers TO 'qf_writer'@'localhost';
GRANT SELECT, INSERT ON queryflow.products  TO 'qf_writer'@'localhost';
GRANT SELECT, INSERT ON queryflow.orders    TO 'qf_writer'@'localhost';
-- Idempotency rows are claimed, completed and released, so this is the one table
-- where qf_writer needs UPDATE and DELETE.
GRANT SELECT, INSERT, UPDATE, DELETE ON queryflow.insert_idempotency TO 'qf_writer'@'localhost';
-- One counter row per user per day: incremented, never deleted.
GRANT SELECT, INSERT, UPDATE ON queryflow.llm_daily_usage TO 'qf_writer'@'localhost';

-- The audit table holds raw prompts, so it gets its own account: only the audit
-- logger can read or append it, and neither data account has any access.
CREATE USER IF NOT EXISTS 'qf_audit'@'localhost' IDENTIFIED BY 'CHANGE_ME_audit_password';
GRANT SELECT, INSERT ON queryflow.ai_audit_logs TO 'qf_audit'@'localhost';

-- qf_auth: public sign-up only (SELECT + INSERT on app_users, nothing else).
CREATE USER IF NOT EXISTS 'qf_auth'@'localhost' IDENTIFIED BY 'CHANGE_ME_auth_password';
GRANT SELECT, INSERT ON queryflow.app_users TO 'qf_auth'@'localhost';

-- Hosted databases: the app connects from another machine, so the accounts must
-- be reachable. Replace 'localhost' with '%' in every statement above (or run
--   UPDATE mysql.user SET host = '%' WHERE user LIKE 'qf\_%';
-- and FLUSH PRIVILEGES) — but only if the provider's firewall already limits
-- access to your API host.

-- Existing installations: grants are additive, so remove the old reader grant
-- once (skip this on a fresh install, where qf_reader never had it).
-- REVOKE SELECT ON queryflow.ai_audit_logs FROM 'qf_reader'@'localhost';

FLUSH PRIVILEGES;
