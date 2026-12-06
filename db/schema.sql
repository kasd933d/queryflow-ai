-- QueryFlow AI — database schema (MySQL 8.0 and TiDB Cloud Starter)
-- Usage: mysql -u root -p < db/schema.sql
--
-- The statements below run unchanged on MySQL 8 and on TiDB Cloud Starter
-- (MySQL-compatible). TiDB differences worth knowing:
--
--   * ENGINE=InnoDB is parsed and ignored: TiDB always stores rows in TiKV.
--   * The CHECK (...) constraints are enforced by MySQL 8, but TiDB ignores
--     CHECK while tidb_enable_check_constraint is OFF, which is its default and
--     which this setup never changes. The API's insert guard validates values
--     server-side, so this is a second line of defence, not the only one.
--   * FOREIGN KEY constraints are enforced by TiDB 6.6+ (GA in 8.5). Older
--     TiDB instances accept the syntax and silently do not enforce it; check
--     with SHOW CREATE TABLE orders (an ineffective key carries the comment
--     /* FOREIGN KEY INVALID */).
--   * utf8mb4_unicode_ci is supported by both. TiDB's *default* collation is
--     utf8mb4_bin, which is why the database and tables below set it explicitly.
--   * AUTO_INCREMENT values are allocated in batches, so ids may have gaps and
--     may jump after a restart. Nothing depends on them being contiguous.

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS queryflow CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE queryflow;
CREATE TABLE customers (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  email VARCHAR(150) NOT NULL,
  phone VARCHAR(20) NULL,
  city VARCHAR(80) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_customers_email (email),
  KEY idx_customers_city (city)
) ENGINE=InnoDB;

CREATE TABLE products (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  category VARCHAR(60) NOT NULL,
  price DECIMAL(10,2) NOT NULL CHECK (price > 0),
  stock_quantity INT NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
  KEY idx_products_category (category)
) ENGINE=InnoDB;

CREATE TABLE orders (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  customer_id INT UNSIGNED NOT NULL,
  product_id INT UNSIGNED NOT NULL,
  quantity INT NOT NULL CHECK (quantity > 0),
  total_amount DECIMAL(12,2) NOT NULL,
  status ENUM('pending','paid','shipped','delivered','cancelled') NOT NULL DEFAULT 'pending',
  order_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers(id),
  CONSTRAINT fk_orders_product FOREIGN KEY (product_id) REFERENCES products(id),
  KEY idx_orders_date (order_date),
  KEY idx_orders_status (status)
) ENGINE=InnoDB;

CREATE TABLE insert_idempotency (
  idempotency_key VARCHAR(128) NOT NULL,
  target_table VARCHAR(64) NOT NULL,
  payload_hash CHAR(64) NOT NULL,
  response JSON NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at DATETIME NOT NULL,
  PRIMARY KEY (idempotency_key, target_table),
  KEY idx_idempotency_expires (expires_at)
) ENGINE=InnoDB;

-- Per-user daily LLM counter, so a public deployment cannot be farmed for
-- provider credits. Written by qf_writer, one row per user per UTC day.
CREATE TABLE llm_daily_usage (
  app_user VARCHAR(64) NOT NULL,
  usage_date DATE NOT NULL,
  request_count INT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (app_user, usage_date)
) ENGINE=InnoDB;

CREATE TABLE app_users (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) NOT NULL,
  -- Optional contact address for self-registered accounts. It is never used to
  -- sign in, so an unverified address can only hurt its owner, not the login.
  email VARCHAR(150) NULL,
  password_hash VARCHAR(255) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  -- The only role there is. Registration always writes 0; the operator scripts
  -- promote an account, and the API re-reads this per request.
  is_admin TINYINT(1) NOT NULL DEFAULT 0,
  session_epoch INT UNSIGNED NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_app_users_username (username),
  UNIQUE KEY uq_app_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE ai_audit_logs (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_prompt TEXT NOT NULL,
  intent_type ENUM('AMBIGUOUS','READ','INSERT','UNSUPPORTED') NOT NULL,
  generated_sql TEXT NULL,
  execution_status ENUM('SUCCESS','FAILED','BLOCKED','CLARIFICATION','PENDING_CONFIRMATION','CANCELLED','EXPIRED') NOT NULL,
  app_user VARCHAR(64) NOT NULL DEFAULT 'system',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_audit_created (created_at),
  KEY idx_audit_user (app_user, id)
) ENGINE=InnoDB;
