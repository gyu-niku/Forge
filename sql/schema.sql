CREATE TABLE orders_source (
    order_id INTEGER PRIMARY KEY,
    order_date DATE NOT NULL,
    customer TEXT NOT NULL,
    customer_phones TEXT,
    delivery_address TEXT NOT NULL,
    payment_method TEXT NOT NULL,
    products TEXT NOT NULL,
    quantities TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE users (
    id BIGSERIAL PRIMARY KEY,
    legacy_key TEXT UNIQUE,
    name VARCHAR(150) NOT NULL,
    email VARCHAR(255) UNIQUE,
    password_hash VARCHAR(255),
    role VARCHAR(20) NOT NULL DEFAULT 'user' CHECK (role IN ('user','manager','admin')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE user_phones (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    phone VARCHAR(40) NOT NULL,
    UNIQUE(user_id, phone)
);
CREATE TABLE categories (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT
);
CREATE TABLE products (
    id BIGSERIAL PRIMARY KEY,
    category_id BIGINT NOT NULL REFERENCES categories(id),
    article VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    description TEXT,
    price NUMERIC(10,2),
    stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
    image VARCHAR(255)
);
CREATE TABLE materials (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE
);
CREATE TABLE product_materials (
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    material_id BIGINT NOT NULL REFERENCES materials(id),
    PRIMARY KEY(product_id, material_id)
);
CREATE TABLE payment_methods (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE
);
CREATE TABLE order_statuses (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE
);
CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    source_order_id INTEGER UNIQUE,
    user_id BIGINT NOT NULL REFERENCES users(id),
    order_date DATE NOT NULL,
    delivery_address TEXT NOT NULL,
    payment_method_id BIGINT NOT NULL REFERENCES payment_methods(id),
    status_id BIGINT NOT NULL REFERENCES order_statuses(id)
);
CREATE TABLE order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price NUMERIC(10,2),
    UNIQUE(order_id, product_id)
);
CREATE TABLE request_statuses (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE
);
CREATE TABLE custom_requests (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    request_status_id BIGINT NOT NULL REFERENCES request_statuses(id),
    product_type VARCHAR(120) NOT NULL,
    description TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE reviews (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    product_id BIGINT NOT NULL REFERENCES products(id),
    rating SMALLINT NOT NULL CHECK(rating BETWEEN 1 AND 5),
    comment TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO categories(name, description)
VALUES ('Не распределено', 'Категория для импортированных товаров без категории в источнике');

INSERT INTO payment_methods(name) VALUES ('Карта'), ('Наличные'), ('Перевод');
INSERT INTO order_statuses(name) VALUES ('Доставлен'), ('Оплачен'), ('Ожидает оплаты'), ('Отправлен'), ('Отменён');
INSERT INTO request_statuses(name) VALUES ('Новая'), ('В обработке'), ('Согласована'), ('Отклонена'), ('Завершена');
