import unittest

try:
    import flask_sqlalchemy
except ImportError:
    raise unittest.SkipTest("Установите зависимости: pip install -r requirements.txt")

from app import create_app
from app.extensions import db
from app.models import (
    Category, Order, OrderStatus, PaymentMethod, Product, User,
)


class BlackboxBase(unittest.TestCase):
    CSRF = False

    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "CSRF_ENABLED": self.CSRF,
            }
        )
        with self.app.app_context():
            db.create_all()
            knives = Category(name="Ножи")
            belts = Category(name="Ремни")
            db.session.add_all([knives, belts])
            db.session.flush()
            db.session.add_all(
                [
                    Product(article="N1", name="Нож Таёжный", category_id=knives.id, price=5500, stock=8),
                    Product(article="N2", name="Нож Охотничий", category_id=knives.id, price=6800, stock=0),
                    Product(article="L1", name="Ремень Классика", category_id=belts.id, price=1800, stock=3),
                    Product(article="L2", name="Ремень Пустой", category_id=belts.id, price=None, stock=5),
                ]
            )
            db.session.add_all([PaymentMethod(name=n) for n in ("Карта", "Наличные")])
            db.session.add_all(
                [OrderStatus(name=n) for n in
                 ("Ожидает оплаты", "Оплачен", "Отправлен", "Доставлен", "Отменён")]
            )
            for email, name, role in (
                ("user@forge.ru", "Покупатель", "user"),
                ("user2@forge.ru", "Другой покупатель", "user"),
                ("manager@forge.ru", "Менеджер", "manager"),
                ("admin@forge.ru", "Админ", "admin"),
            ):
                u = User(email=email, name=name, role=role)
                u.set_password("pass123")
                db.session.add(u)
            db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def login(self, email="user@forge.ru", password="pass123", client=None):
        return (client or self.client).post(
            "/login", data={"email": email, "password": password}, follow_redirects=True
        )

    def logged_client(self, email):
        """Отдельный «браузер», уже вошедший под указанным пользователем."""
        client = self.app.test_client()
        self.login(email, client=client)
        return client

    def names_in_order(self, html):
        """Возвращает названия товаров в том порядке, как они на странице."""
        found = [(html.find(n), n) for n in
                 ("Нож Таёжный", "Нож Охотничий", "Ремень Классика", "Ремень Пустой")
                 if n in html]
        return [n for _, n in sorted(found)]


class AuthTests(BlackboxBase):
    def test_login_page_opens(self):
        self.assertEqual(self.client.get("/login").status_code, 200)

    def test_correct_credentials_log_in(self):
        resp = self.login()
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Добро пожаловать", resp.get_data(as_text=True))

    def test_wrong_password_is_rejected(self):
        resp = self.client.post("/login", data={"email": "user@forge.ru", "password": "bad"})
        self.assertEqual(resp.status_code, 401)
        self.assertIn("Неверный email или пароль", resp.get_data(as_text=True))

    def test_unknown_email_gives_same_message(self):
        resp = self.client.post("/login", data={"email": "no@forge.ru", "password": "x"})
        self.assertEqual(resp.status_code, 401)
        self.assertIn("Неверный email или пароль", resp.get_data(as_text=True))

    def test_empty_form_is_rejected(self):
        resp = self.client.post("/login", data={"email": "", "password": ""})
        self.assertEqual(resp.status_code, 400)

    def test_logout(self):
        self.login()
        resp = self.client.post("/logout", follow_redirects=True)
        self.assertIn("Вы вышли", resp.get_data(as_text=True))
        self.assertEqual(self.client.get("/cart/").status_code, 302)  # снова на логин

    def test_external_redirect_is_ignored(self):
        resp = self.client.post(
            "/login?next=https://evil.com",
            data={"email": "user@forge.ru", "password": "pass123"},
        )
        self.assertNotIn("evil.com", resp.headers["Location"])


class CatalogTests(BlackboxBase):
    def get(self, query=""):
        resp = self.client.get("/catalog" + query)
        self.assertEqual(resp.status_code, 200)
        return resp.get_data(as_text=True)

    def test_catalog_is_public(self):
        html = self.get()
        self.assertIn("Нож Таёжный", html)

    def test_sort_by_price_asc_puts_null_price_last(self):
        order = self.names_in_order(self.get("?sort=price&order=asc"))
        self.assertEqual(
            order, ["Ремень Классика", "Нож Таёжный", "Нож Охотничий", "Ремень Пустой"]
        )

    def test_sort_by_price_desc(self):
        order = self.names_in_order(self.get("?sort=price&order=desc"))
        self.assertEqual(order[:3], ["Нож Охотничий", "Нож Таёжный", "Ремень Классика"])

    def test_search_by_name(self):
        order = self.names_in_order(self.get("?q=Таёжный"))
        self.assertEqual(order, ["Нож Таёжный"])

    def test_search_nothing_found(self):
        self.assertIn("ничего не найдено", self.get("?q=Космолёт"))

    def test_filter_by_price_range(self):
        order = self.names_in_order(self.get("?price_min=2000&price_max=6000"))
        self.assertEqual(order, ["Нож Таёжный"])

    def test_filter_in_stock(self):
        order = self.names_in_order(self.get("?in_stock=1"))
        self.assertNotIn("Нож Охотничий", order)
        self.assertIn("Нож Таёжный", order)

    def test_filter_by_category(self):
        with self.app.app_context():
            belts_id = Category.query.filter_by(name="Ремни").one().id
        order = self.names_in_order(self.get(f"?category={belts_id}"))
        self.assertEqual(sorted(order), ["Ремень Классика", "Ремень Пустой"])

    def test_garbage_parameters_do_not_crash(self):
        html = self.get("?price_min=abc&sort=DROP%20TABLE&category=xx&order=zzz")
        self.assertIn("Нож Таёжный", html)

    def test_sql_injection_in_search_is_harmless(self):
        self.assertIn("ничего не найдено", self.get("?q=' OR '1'='1"))


class CartTests(BlackboxBase):
    def product_id(self, article):
        with self.app.app_context():
            return Product.query.filter_by(article=article).one().id

    def add(self, article, qty="1"):
        return self.client.post(
            "/cart/add",
            data={"product_id": self.product_id(article), "quantity": qty},
            follow_redirects=True,
        )

    def test_anonymous_cannot_use_cart(self):
        resp = self.client.post("/cart/add", data={"product_id": 1, "quantity": 1})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_add_item(self):
        self.login()
        self.assertIn("добавлен в корзину", self.add("N1", "2").get_data(as_text=True))
        cart_html = self.client.get("/cart/").get_data(as_text=True)
        self.assertIn("Нож Таёжный", cart_html)
        self.assertIn("11 000,00", cart_html)  # 2 x 5500

    def test_cannot_add_more_than_stock(self):
        self.login()
        self.assertIn("На складе 3", self.add("L1", "5").get_data(as_text=True))

    def test_cannot_add_out_of_stock(self):
        self.login()
        self.assertIn("нет в наличии", self.add("N2").get_data(as_text=True))

    def test_cannot_add_product_without_price(self):
        self.login()
        self.assertIn("Цена товара ещё не установлена", self.add("L2").get_data(as_text=True))

    def test_bad_quantity(self):
        self.login()
        self.assertIn("целым числом", self.add("N1", "abc").get_data(as_text=True))

    def test_unknown_product(self):
        self.login()
        resp = self.client.post(
            "/cart/add", data={"product_id": 99999, "quantity": 1}, follow_redirects=True
        )
        self.assertIn("не существует", resp.get_data(as_text=True))


class AdminUpdateTests(BlackboxBase):
    def pid(self):
        with self.app.app_context():
            return Product.query.filter_by(article="N1").one().id

    def cat_id(self):
        with self.app.app_context():
            return Category.query.filter_by(name="Ножи").one().id

    def payload(self, **o):
        d = {"name": "Нож Новый", "price": "6000", "stock": "10",
             "category_id": self.cat_id(), "description": "", "image": ""}
        d.update(o)
        return d

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get(f"/admin/products/{self.pid()}/edit")
        self.assertEqual(resp.status_code, 302)

    def test_regular_user_gets_403(self):
        self.login()
        self.assertEqual(self.client.get(f"/admin/products/{self.pid()}/edit").status_code, 403)

    def test_admin_updates_product(self):
        self.login("admin@forge.ru")
        resp = self.client.post(
            f"/admin/products/{self.pid()}/edit", data=self.payload(), follow_redirects=True
        )
        self.assertIn("Товар обновлён", resp.get_data(as_text=True))
        with self.app.app_context():
            p = db.session.get(Product, self.pid())
            self.assertEqual(p.name, "Нож Новый")
            self.assertEqual(p.stock, 10)

    def test_invalid_data_is_not_saved(self):
        self.login("admin@forge.ru")
        resp = self.client.post(
            f"/admin/products/{self.pid()}/edit", data=self.payload(price="-5", stock="x")
        )
        self.assertEqual(resp.status_code, 400)
        with self.app.app_context():
            self.assertEqual(db.session.get(Product, self.pid()).name, "Нож Таёжный")

    def test_missing_product_gives_404(self):
        self.login("admin@forge.ru")
        self.assertEqual(self.client.get("/admin/products/99999/edit").status_code, 404)


class RegistrationTests(BlackboxBase):
    def register(self, **o):
        data = {"name": "Новый", "email": "new@forge.ru", "password": "longpass1", "password2": "longpass1"}
        data.update(o)
        return self.client.post("/register", data=data, follow_redirects=True)

    def test_register_logs_in(self):
        self.assertIn("Регистрация прошла успешно", self.register().get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(User.query.filter_by(email="new@forge.ru").one().role, "user")

    def test_duplicate_email(self):
        resp = self.client.post("/register", data={
            "name": "Дубль", "email": "user@forge.ru", "password": "longpass1", "password2": "longpass1"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("уже зарегистрирован", resp.get_data(as_text=True))

    def test_cannot_choose_admin_role(self):
        self.register(role="admin")
        with self.app.app_context():
            self.assertEqual(User.query.filter_by(email="new@forge.ru").one().role, "user")

    def test_short_password(self):
        resp = self.client.post("/register", data={
            "name": "Новый", "email": "n@forge.ru", "password": "1", "password2": "1"})
        self.assertEqual(resp.status_code, 400)


class OrderBase(BlackboxBase):
    def pid(self, article):
        with self.app.app_context():
            return Product.query.filter_by(article=article).one().id

    def pay_id(self):
        with self.app.app_context():
            return PaymentMethod.query.first().id

    def stock(self, article):
        with self.app.app_context():
            return Product.query.filter_by(article=article).one().stock

    def status_id(self, name):
        with self.app.app_context():
            return OrderStatus.query.filter_by(name=name).one().id

    def order_status(self, order_id):
        with self.app.app_context():
            return db.session.get(Order, order_id).status.name

    def add_to_cart(self, client, article="N1", qty="2"):
        return client.post("/cart/add", data={"product_id": self.pid(article), "quantity": qty})

    def checkout(self, client, address="Казань, ул. Лесная, 5"):
        return client.post(
            "/checkout",
            data={"delivery_address": address, "payment_method_id": self.pay_id()},
            follow_redirects=True,
        )

    def place_order(self, client=None, article="N1", qty="2"):
        """Покупатель кладёт товар в корзину и оформляет заказ. Возвращает id заказа."""
        client = client or self.logged_client("user@forge.ru")
        self.add_to_cart(client, article, qty)
        self.checkout(client)
        with self.app.app_context():
            return Order.query.order_by(Order.id.desc()).first().id


class CheckoutTests(OrderBase):
    def test_checkout_requires_login(self):
        self.assertEqual(self.client.get("/checkout").status_code, 302)

    def test_empty_cart_cannot_be_checked_out(self):
        client = self.logged_client("user@forge.ru")
        resp = client.get("/checkout", follow_redirects=True)
        self.assertIn("Корзина пуста", resp.get_data(as_text=True))

    def test_successful_order(self):
        client = self.logged_client("user@forge.ru")
        self.add_to_cart(client, "N1", "2")
        resp = self.checkout(client)
        html = resp.get_data(as_text=True)
        self.assertIn("оформлен", html)
        self.assertIn("Ожидает оплаты", html)
        self.assertIn("11 000,00", html)           # 2 x 5500
        self.assertEqual(self.stock("N1"), 6)      # 8 - 2 списано со склада
        # корзина очищена
        self.assertIn("Корзина пуста", client.get("/cart/").get_data(as_text=True))
        # заказ виден в истории
        self.assertIn("Нож Таёжный", client.get("/orders/1").get_data(as_text=True))

    def test_price_is_frozen_in_order(self):
        order_id = self.place_order()
        with self.app.app_context():
            product = Product.query.filter_by(article="N1").one()
            product.price = 9999
            db.session.commit()
        admin = self.logged_client("admin@forge.ru")
        html = admin.get(f"/orders/{order_id}").get_data(as_text=True)
        self.assertIn("11 000,00", html)   # старая цена 5500 x 2, а не новая 9999

    def test_empty_address_is_rejected_and_nothing_changes(self):
        client = self.logged_client("user@forge.ru")
        self.add_to_cart(client, "N1", "2")
        resp = self.checkout(client, address="  ")
        self.assertIn("Адрес доставки", resp.get_data(as_text=True))
        self.assertEqual(self.stock("N1"), 8)
        with self.app.app_context():
            self.assertEqual(Order.query.count(), 0)

    def test_stock_sold_out_between_cart_and_checkout(self):
        client = self.logged_client("user@forge.ru")
        self.add_to_cart(client, "L1", "3")
        with self.app.app_context():     # пока человек думал, остаток уменьшился
            Product.query.filter_by(article="L1").one().stock = 1
            db.session.commit()
        resp = self.checkout(client)
        self.assertIn("в наличии 1", resp.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(Order.query.count(), 0)
        self.assertEqual(self.stock("L1"), 1)

    def test_orders_history_shows_only_own_orders(self):
        self.place_order()
        other = self.logged_client("user2@forge.ru")
        self.assertIn("пока нет заказов", other.get("/orders").get_data(as_text=True))

    def test_foreign_order_is_hidden(self):
        order_id = self.place_order()
        other = self.logged_client("user2@forge.ru")
        self.assertEqual(other.get(f"/orders/{order_id}").status_code, 404)


class StaffOrderTests(OrderBase):
    def test_regular_user_cannot_open_staff_pages(self):
        client = self.logged_client("user@forge.ru")
        self.assertEqual(client.get("/staff/orders").status_code, 403)

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get("/staff/orders").status_code, 302)

    def test_manager_sees_all_orders(self):
        self.place_order()
        manager = self.logged_client("manager@forge.ru")
        html = manager.get("/staff/orders").get_data(as_text=True)
        self.assertIn("Покупатель", html)
        self.assertIn("Ожидает оплаты", html)

    def test_manager_changes_status_in_correct_order(self):
        order_id = self.place_order()
        manager = self.logged_client("manager@forge.ru")
        resp = manager.post(
            f"/staff/orders/{order_id}/status",
            data={"status_id": self.status_id("Оплачен")}, follow_redirects=True)
        self.assertIn("«Ожидает оплаты» → «Оплачен»", resp.get_data(as_text=True))
        self.assertEqual(self.order_status(order_id), "Оплачен")

    def test_skipping_a_status_is_rejected(self):
        order_id = self.place_order()
        manager = self.logged_client("manager@forge.ru")
        resp = manager.post(
            f"/staff/orders/{order_id}/status",
            data={"status_id": self.status_id("Доставлен")}, follow_redirects=True)
        self.assertIn("Нельзя перевести", resp.get_data(as_text=True))
        self.assertEqual(self.order_status(order_id), "Ожидает оплаты")

    def test_user_cannot_change_status(self):
        order_id = self.place_order()
        user = self.logged_client("user@forge.ru")
        resp = user.post(f"/staff/orders/{order_id}/status",
                         data={"status_id": self.status_id("Оплачен")})
        self.assertEqual(resp.status_code, 403)

    def test_cancel_needs_confirmation_and_restocks(self):
        order_id = self.place_order(article="N1", qty="2")
        self.assertEqual(self.stock("N1"), 6)
        manager = self.logged_client("manager@forge.ru")
        page = manager.get(f"/staff/orders/{order_id}/cancel")   # страница подтверждения
        self.assertIn("Отмену нельзя будет откатить", page.get_data(as_text=True))
        self.assertEqual(self.order_status(order_id), "Ожидает оплаты")  # GET ничего не меняет
        manager.post(f"/staff/orders/{order_id}/cancel", follow_redirects=True)
        self.assertEqual(self.order_status(order_id), "Отменён")
        self.assertEqual(self.stock("N1"), 8)

    def test_cancelled_order_cannot_be_cancelled_again(self):
        order_id = self.place_order()
        manager = self.logged_client("manager@forge.ru")
        manager.post(f"/staff/orders/{order_id}/cancel")
        resp = manager.post(f"/staff/orders/{order_id}/cancel", follow_redirects=True)
        self.assertIn("отменить нельзя", resp.get_data(as_text=True))
        self.assertEqual(self.stock("N1"), 8)  # склад не увеличился дважды

    def test_admin_edits_order_but_manager_cannot(self):
        order_id = self.place_order()
        pay = self.pay_id()
        data = {"delivery_address": "Москва, ул. Новая, 1", "payment_method_id": pay}
        manager = self.logged_client("manager@forge.ru")
        self.assertEqual(manager.post(f"/staff/orders/{order_id}/edit", data=data).status_code, 403)
        admin = self.logged_client("admin@forge.ru")
        resp = admin.post(f"/staff/orders/{order_id}/edit", data=data, follow_redirects=True)
        self.assertIn("Москва, ул. Новая, 1", resp.get_data(as_text=True))


class AdminProductsTests(OrderBase):
    def payload(self, **o):
        with self.app.app_context():
            cat = Category.query.filter_by(name="Ножи").one().id
        d = {"article": "N-500", "name": "Нож Новый", "price": "4200", "stock": "5",
             "category_id": cat, "description": "", "image": ""}
        d.update(o)
        return d

    def test_manager_cannot_manage_products(self):
        manager = self.logged_client("manager@forge.ru")
        self.assertEqual(manager.get("/admin/products").status_code, 403)
        self.assertEqual(manager.post("/admin/products/new", data=self.payload()).status_code, 403)

    def test_admin_adds_product_and_it_appears_in_catalog(self):
        admin = self.logged_client("admin@forge.ru")
        resp = admin.post("/admin/products/new", data=self.payload(), follow_redirects=True)
        self.assertIn("добавлен", resp.get_data(as_text=True))
        self.assertIn("Нож Новый", self.client.get("/catalog").get_data(as_text=True))

    def test_duplicate_article_rejected(self):
        admin = self.logged_client("admin@forge.ru")
        resp = admin.post("/admin/products/new", data=self.payload(article="n1"))
        self.assertEqual(resp.status_code, 400)
        self.assertIn("уже существует", resp.get_data(as_text=True))

    def test_invalid_new_product(self):
        admin = self.logged_client("admin@forge.ru")
        resp = admin.post("/admin/products/new", data=self.payload(article="", price="x", stock="-1"))
        self.assertEqual(resp.status_code, 400)

    def test_delete_asks_confirmation_first(self):
        admin = self.logged_client("admin@forge.ru")
        pid = self.pid("L2")
        page = admin.get(f"/admin/products/{pid}/delete")
        self.assertIn("безвозвратно", page.get_data(as_text=True))
        self.assertEqual(self.stock("L2"), 5)           # GET ничего не удалил
        admin.post(f"/admin/products/{pid}/delete", follow_redirects=True)
        with self.app.app_context():
            self.assertIsNone(db.session.get(Product, pid))

    def test_product_with_orders_cannot_be_deleted(self):
        self.place_order(article="N1")
        admin = self.logged_client("admin@forge.ru")
        resp = admin.post(f"/admin/products/{self.pid('N1')}/delete", follow_redirects=True)
        self.assertIn("Нельзя удалить товар", resp.get_data(as_text=True))
        with self.app.app_context():
            self.assertIsNotNone(Product.query.filter_by(article="N1").first())


class ExceptionalSituationTests(BlackboxBase):
    def test_unknown_page_shows_friendly_404(self):
        resp = self.client.get("/no-such-page")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("Вернуться в каталог", resp.get_data(as_text=True))

    def test_wrong_http_method_shows_405_page(self):
        resp = self.client.get("/cart/add")
        self.assertEqual(resp.status_code, 405)

    def test_database_failure_does_not_crash(self):
        with self.app.app_context():
            db.drop_all()          # имитируем «БД сломалась»
        resp = self.client.get("/catalog")
        self.assertEqual(resp.status_code, 503)
        self.assertIn("База данных недоступна", resp.get_data(as_text=True))


class CsrfTests(BlackboxBase):
    CSRF = True

    def test_post_without_token_is_rejected(self):
        resp = self.client.post("/login", data={"email": "user@forge.ru", "password": "pass123"})
        self.assertEqual(resp.status_code, 400)

    def test_post_with_token_from_form_works(self):
        import re
        html = self.client.get("/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', html).group(1)
        resp = self.client.post("/login", data={
            "email": "user@forge.ru", "password": "pass123", "_csrf": token})
        self.assertEqual(resp.status_code, 302)


if __name__ == "__main__":
    unittest.main()
