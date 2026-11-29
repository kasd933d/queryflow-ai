-- QueryFlow AI — demo seed data
-- Usage: mysql -u root -p < db/seed.sql

USE queryflow;

INSERT INTO customers (name, email, phone, city, created_at) VALUES
('Ali Khan','ali.khan@example.com','+92-300-1111111','Karachi',DATE_SUB(NOW(), INTERVAL 120 DAY)),
('Ayesha Siddiqui','ayesha.siddiqui@example.com','+92-301-2222222','Lahore',DATE_SUB(NOW(), INTERVAL 110 DAY)),
('Usman Raza','usman.raza@example.com','+92-302-3333333','Hyderabad',DATE_SUB(NOW(), INTERVAL 100 DAY)),
('Fatima Noor','fatima.noor@example.com','+92-303-4444444','Islamabad',DATE_SUB(NOW(), INTERVAL 90 DAY)),
('Bilal Ahmed','bilal.ahmed@example.com','+92-304-5555555','Karachi',DATE_SUB(NOW(), INTERVAL 80 DAY)),
('Hina Malik','hina.malik@example.com','+92-305-6666666','Hyderabad',DATE_SUB(NOW(), INTERVAL 70 DAY)),
('Zain Abbas','zain.abbas@example.com','+92-306-7777777','Lahore',DATE_SUB(NOW(), INTERVAL 60 DAY)),
('Mariam Sheikh','mariam.sheikh@example.com','+92-307-8888888','Karachi',DATE_SUB(NOW(), INTERVAL 50 DAY));

INSERT INTO products (name, category, price, stock_quantity) VALUES
('Wireless Mouse','Electronics',24.99,150),
('Mechanical Keyboard','Electronics',79.00,60),
('27-inch Monitor','Electronics',219.50,25),
('USB-C Hub','Accessories',34.90,90),
('Laptop Stand','Accessories',29.99,70),
('Office Chair','Furniture',189.00,15),
('Standing Desk','Furniture',349.00,8),
('Noise-Cancelling Headphones','Audio',129.99,40);

INSERT INTO orders (customer_id, product_id, quantity, total_amount, status, order_date) VALUES
(1,2,1,79.00,'delivered',DATE_SUB(NOW(), INTERVAL 45 DAY)),
(1,3,2,439.00,'delivered',DATE_SUB(NOW(), INTERVAL 35 DAY)),
(2,7,1,349.00,'delivered',DATE_SUB(NOW(), INTERVAL 33 DAY)),
(3,1,3,74.97,'delivered',DATE_SUB(NOW(), INTERVAL 40 DAY)),
(3,4,2,69.80,'shipped',DATE_SUB(NOW(), INTERVAL 20 DAY)),
(4,6,1,189.00,'paid',DATE_SUB(NOW(), INTERVAL 12 DAY)),
(5,8,2,259.98,'delivered',DATE_SUB(NOW(), INTERVAL 28 DAY)),
(5,5,1,29.99,'delivered',DATE_SUB(NOW(), INTERVAL 27 DAY)),
(6,2,2,158.00,'shipped',DATE_SUB(NOW(), INTERVAL 10 DAY)),
(6,3,1,219.50,'paid',DATE_SUB(NOW(), INTERVAL 9 DAY)),
(7,1,5,124.95,'delivered',DATE_SUB(NOW(), INTERVAL 50 DAY)),
(8,8,1,129.99,'pending',DATE_SUB(NOW(), INTERVAL 3 DAY)),
(2,4,3,104.70,'delivered',DATE_SUB(NOW(), INTERVAL 22 DAY)),
(1,1,2,49.98,'cancelled',DATE_SUB(NOW(), INTERVAL 15 DAY)),
(4,7,1,349.00,'pending',DATE_SUB(NOW(), INTERVAL 2 DAY));
