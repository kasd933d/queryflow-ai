-- QueryFlow AI — demo seed data (idempotent)
-- Usage: mysql --database=queryflow < db/seed.sql
--        or, against TiDB Cloud with the admin account: python scripts/seed_cloud.py
--
-- Running this file twice must not add a second copy of any row, which is why
-- nothing here uses a bare multi-row INSERT:
--
--   * customers have a UNIQUE key on email, so the insert updates the existing
--     row instead of failing or duplicating it.
--   * products have no natural unique key, so each row is inserted only when a
--     product with that name is missing.
--   * orders are matched on customer + product + quantity + amount + status,
--     which is enough to recognise a row this file already inserted. Matching
--     on the date is not an option: it is relative to NOW() and changes on
--     every run.
--
-- The file never touches app_users (the sign-in accounts) or ai_audit_logs.
-- scripts/seed_cloud.py refuses to run it if either table is named here.

-- ------------------------------------------------------------------ customers
INSERT INTO customers (name, email, phone, city, created_at) VALUES
('Ali Khan','ali.khan@example.com','+92-300-1111111','Karachi',DATE_SUB(NOW(), INTERVAL 120 DAY)),
('Ayesha Siddiqui','ayesha.siddiqui@example.com','+92-301-2222222','Lahore',DATE_SUB(NOW(), INTERVAL 110 DAY)),
('Usman Raza','usman.raza@example.com','+92-302-3333333','Hyderabad',DATE_SUB(NOW(), INTERVAL 100 DAY)),
('Fatima Noor','fatima.noor@example.com','+92-303-4444444','Islamabad',DATE_SUB(NOW(), INTERVAL 90 DAY)),
('Bilal Ahmed','bilal.ahmed@example.com','+92-304-5555555','Karachi',DATE_SUB(NOW(), INTERVAL 80 DAY)),
('Hina Malik','hina.malik@example.com','+92-305-6666666','Hyderabad',DATE_SUB(NOW(), INTERVAL 70 DAY)),
('Zain Abbas','zain.abbas@example.com','+92-306-7777777','Lahore',DATE_SUB(NOW(), INTERVAL 60 DAY)),
('Mariam Sheikh','mariam.sheikh@example.com','+92-307-8888888','Karachi',DATE_SUB(NOW(), INTERVAL 50 DAY))
ON DUPLICATE KEY UPDATE
  name = VALUES(name),
  phone = VALUES(phone),
  city = VALUES(city);

-- ------------------------------------------------------------------- products
INSERT INTO products (name, category, price, stock_quantity)
SELECT v.name, v.category, v.price, v.stock_quantity
FROM (
            SELECT 'Wireless Mouse'            AS name, 'Electronics' AS category,  24.99 AS price, 150 AS stock_quantity
  UNION ALL SELECT 'Mechanical Keyboard',            'Electronics',                79.00,           60
  UNION ALL SELECT '27-inch Monitor',                 'Electronics',               219.50,           25
  UNION ALL SELECT 'USB-C Hub',                       'Accessories',                34.90,           90
  UNION ALL SELECT 'Laptop Stand',                    'Accessories',                29.99,           70
  UNION ALL SELECT 'Office Chair',                    'Furniture',                 189.00,           15
  UNION ALL SELECT 'Standing Desk',                   'Furniture',                 349.00,            8
  UNION ALL SELECT 'Noise-Cancelling Headphones',     'Audio',                     129.99,           40
) AS v
WHERE NOT EXISTS (SELECT 1 FROM products p WHERE p.name = v.name);

-- --------------------------------------------------------------------- orders
-- Customer and product ids are resolved from the seed rows above, never
-- hard-coded, so this stays correct on a database whose ids differ.
INSERT INTO orders (customer_id, product_id, quantity, total_amount, status, order_date)
SELECT c.id, p.id, v.quantity, v.total_amount, v.status,
       DATE_SUB(NOW(), INTERVAL v.days_ago DAY)
FROM (
            SELECT 'ali.khan@example.com'         AS email, 'Mechanical Keyboard'        AS product, 1 AS quantity,  79.00 AS total_amount, 'delivered' AS status, 45 AS days_ago
  UNION ALL SELECT 'ali.khan@example.com',                  '27-inch Monitor',                      2,             439.00,                'delivered',          35
  UNION ALL SELECT 'ayesha.siddiqui@example.com',           'Standing Desk',                        1,             349.00,                'delivered',          33
  UNION ALL SELECT 'usman.raza@example.com',                'Wireless Mouse',                       3,              74.97,                'delivered',          40
  UNION ALL SELECT 'usman.raza@example.com',                'USB-C Hub',                            2,              69.80,                'shipped',            20
  UNION ALL SELECT 'fatima.noor@example.com',               'Office Chair',                         1,             189.00,                'paid',               12
  UNION ALL SELECT 'bilal.ahmed@example.com',               'Noise-Cancelling Headphones',          2,             259.98,                'delivered',          28
  UNION ALL SELECT 'bilal.ahmed@example.com',               'Laptop Stand',                         1,              29.99,                'delivered',          27
  UNION ALL SELECT 'hina.malik@example.com',                'Mechanical Keyboard',                  2,             158.00,                'shipped',            10
  UNION ALL SELECT 'hina.malik@example.com',                '27-inch Monitor',                      1,             219.50,                'paid',                9
  UNION ALL SELECT 'zain.abbas@example.com',                'Wireless Mouse',                       5,             124.95,                'delivered',          50
  UNION ALL SELECT 'mariam.sheikh@example.com',             'Noise-Cancelling Headphones',          1,             129.99,                'pending',             3
  UNION ALL SELECT 'ayesha.siddiqui@example.com',           'USB-C Hub',                            3,             104.70,                'delivered',          22
  UNION ALL SELECT 'ali.khan@example.com',                  'Wireless Mouse',                       2,              49.98,                'cancelled',          15
  UNION ALL SELECT 'fatima.noor@example.com',               'Standing Desk',                        1,             349.00,                'pending',             2
) AS v
JOIN customers c ON c.email = v.email
JOIN products p ON p.name = v.product
WHERE NOT EXISTS (
  SELECT 1 FROM orders o
  WHERE o.customer_id = c.id
    AND o.product_id = p.id
    AND o.quantity = v.quantity
    AND o.total_amount = v.total_amount
    AND o.status = v.status
);
