import os
import re
from dotenv import load_dotenv
import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

load_dotenv()


def split_list(value, separator):
    return [x.strip() for x in re.split(separator, value or "") if x.strip()]


def parse_product(value):
    match = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", value.strip())
    if not match:
        raise ValueError(
            f"Неверный формат товара: {value!r}. Нужно: Название (АРТИКУЛ)"
        )
    return match.group(1).strip(), match.group(2).strip()


def lookup_or_insert(cur, table, value):
    if table not in {"payment_methods", "order_statuses"}:
        raise ValueError("Unsupported lookup table")
    cur.execute(
        f"INSERT INTO {table}(name) VALUES (%s) ON CONFLICT(name) DO NOTHING", (value,)
    )
    cur.execute(f"SELECT id FROM {table} WHERE name = %s", (value,))
    return cur.fetchone()["id"]


def main():
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        keys = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
        missing = [key for key in keys if not os.getenv(key)]
        if missing:
            raise SystemExit(
                "Set DATABASE_URL or these variables: " + ", ".join(missing)
            )
        dsn = make_conninfo(
            host=os.getenv("DB_HOST"),
            port=os.getenv("DB_PORT"),
            dbname=os.getenv("DB_NAME"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
        )

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM orders_source ORDER BY order_id")
            source_rows = cur.fetchall()
            if not source_rows:
                raise SystemExit(
                    "orders_source is empty. Load the CSV into staging table first."
                )

            for row in source_rows:
                source_id = row["order_id"]
                cur.execute(
                    "SELECT id FROM orders WHERE source_order_id = %s", (source_id,)
                )
                if cur.fetchone():
                    print(f"Order {source_id} already imported; skipped.")
                    continue

                name = row["customer"].strip()
                phones = split_list(row["customer_phones"], r"[,;]")
                phone_key = re.sub(r"\D", "", phones[0]) if phones else ""
                legacy_key = f"{name.casefold()}|{phone_key}"

                cur.execute(
                    """INSERT INTO users(legacy_key, name)
                       VALUES (%s, %s)
                       ON CONFLICT(legacy_key) DO UPDATE SET name = EXCLUDED.name
                       RETURNING id""",
                    (legacy_key, name),
                )
                user_id = cur.fetchone()["id"]

                for phone in phones:
                    cur.execute(
                        """INSERT INTO user_phones(user_id, phone) VALUES (%s, %s)
                           ON CONFLICT(user_id, phone) DO NOTHING""",
                        (user_id, phone),
                    )

                payment_id = lookup_or_insert(
                    cur, "payment_methods", row["payment_method"].strip()
                )
                status_id = lookup_or_insert(
                    cur, "order_statuses", row["status"].strip()
                )

                cur.execute(
                    """INSERT INTO orders
                       (source_order_id, user_id, order_date, delivery_address, payment_method_id, status_id)
                       VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                    (
                        source_id,
                        user_id,
                        row["order_date"],
                        row["delivery_address"].strip(),
                        payment_id,
                        status_id,
                    ),
                )
                order_id = cur.fetchone()["id"]

                product_values = split_list(row["products"], r";")
                quantities = split_list(row["quantities"], r";")
                if len(product_values) != len(quantities):
                    raise ValueError(
                        f"Order {source_id}: products and quantities counts differ."
                    )

                for raw_product, raw_qty in zip(product_values, quantities):
                    product_name, article = parse_product(raw_product)
                    quantity = int(raw_qty)
                    if quantity <= 0:
                        raise ValueError(
                            f"Order {source_id}: quantity must be positive."
                        )

                    # Получаем ID категории
                    cur.execute("""
                        SELECT id
                        FROM categories
                        WHERE TRIM(name) = 'Не распределено'
                        LIMIT 1
                        """)

                    category = cur.fetchone()

                    if category is None:
                        raise ValueError(
                            "Category 'Не распределено' was not found in categories."
                        )

                    category_id = category["id"]

                    # Добавляем товар или получаем ID существующего
                    cur.execute(
                        """
                        INSERT INTO products(category_id, article, name, price, stock)
                        VALUES (%s, %s, %s, NULL, 0)
                        ON CONFLICT (article)
                        DO UPDATE SET article = EXCLUDED.article
                        RETURNING id
                        """,
                        (category_id, article, product_name),
                    )

                    product = cur.fetchone()

                    if product is None:
                        raise ValueError(
                            f"Could not create or find product: "
                            f"article={article}, name={product_name}"
                        )

                    product_id = product["id"]

                    cur.execute(
                        """INSERT INTO order_items(order_id, product_id, quantity, unit_price)
                           VALUES (%s, %s, %s, NULL)
                           ON CONFLICT(order_id, product_id) DO NOTHING""",
                        (order_id, product_id, quantity),
                    )
                print(f"Imported order {source_id}")

            print(f"Finished. Staging rows read: {len(source_rows)}")


if __name__ == "__main__":
    main()
