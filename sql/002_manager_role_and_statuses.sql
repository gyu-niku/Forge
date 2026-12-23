-- Запуск: psql -U postgres -h localhost -d forge -f sql/002_manager_role_and_statuses.sql

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('user', 'manager', 'admin'));

INSERT INTO order_statuses(name) VALUES ('Отправлен'), ('Отменён')
ON CONFLICT (name) DO NOTHING;
