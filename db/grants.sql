-- QueryFlow AI — least-privilege MySQL accounts
-- Replace the example passwords before any non-local use, and replace '%' with
-- the app host if you are not using Docker.
-- Usage: mysql -u root -p < db/grants.sql

CREATE USER IF NOT EXISTS 'qf_reader'@'%' IDENTIFIED BY 'REDACTED-reader-password';
GRANT SELECT ON queryflow.customers TO 'qf_reader'@'%';
GRANT SELECT ON queryflow.products  TO 'qf_reader'@'%';
GRANT SELECT ON queryflow.orders    TO 'qf_reader'@'%';
-- Login only needs to read users; no app account may create or change one.
GRANT SELECT ON queryflow.app_users TO 'qf_reader'@'%';

CREATE USER IF NOT EXISTS 'qf_writer'@'%' IDENTIFIED BY 'REDACTED-writer-password';
GRANT SELECT, INSERT ON queryflow.customers TO 'qf_writer'@'%';
GRANT SELECT, INSERT ON queryflow.products  TO 'qf_writer'@'%';
GRANT SELECT, INSERT ON queryflow.orders    TO 'qf_writer'@'%';
-- Idempotency rows are claimed, completed and released, so this is the one table
-- where qf_writer needs UPDATE and DELETE.
GRANT SELECT, INSERT, UPDATE, DELETE ON queryflow.insert_idempotency TO 'qf_writer'@'%';

-- The audit table holds raw prompts, so it gets its own account: only the audit
-- logger can read or append it, and neither data account has any access.
CREATE USER IF NOT EXISTS 'qf_audit'@'%' IDENTIFIED BY 'REDACTED-audit-password';
GRANT SELECT, INSERT ON queryflow.ai_audit_logs TO 'qf_audit'@'%';

-- Existing installations: grants are additive, so remove the old reader grant
-- once (skip this on a fresh install, where qf_reader never had it).
-- REVOKE SELECT ON queryflow.ai_audit_logs FROM 'qf_reader'@'%';

FLUSH PRIVILEGES;
