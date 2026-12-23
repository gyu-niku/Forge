"""UNIT-тесты: проверяем отдельные функции из app/logic.py «изнутри».
Запуск: python -m unittest discover -s tests -v
БД и Flask для них не нужны."""
import unittest
from decimal import Decimal

from types import SimpleNamespace

from app.logic import (
    ST_CANCELLED, ST_DELIVERED, ST_PAID, ST_PENDING, ST_SHIPPED,
    add_to_cart, allowed_next_statuses, can_change_status,
    check_cart_availability, validate_checkout_form, validate_registration,
    cart_total,
    escape_like,
    is_safe_redirect,
    parse_catalog_params,
    parse_quantity,
    validate_login,
    validate_product_form,
)


class LoginValidationTests(unittest.TestCase):
    def test_empty_fields_give_two_errors(self):
        email, errors = validate_login("", "")
        self.assertEqual(len(errors), 2)

    def test_email_is_trimmed_and_lowercased(self):
        email, errors = validate_login("  Admin@Forge.RU ", "secret")
        self.assertEqual(email, "admin@forge.ru")
        self.assertEqual(errors, [])

    def test_email_without_at_sign_is_rejected(self):
        _, errors = validate_login("not-an-email", "secret")
        self.assertTrue(errors)

    def test_open_redirect_is_blocked(self):
        self.assertTrue(is_safe_redirect("/catalog?q=1"))
        self.assertFalse(is_safe_redirect("https://evil.com"))
        self.assertFalse(is_safe_redirect("//evil.com"))
        self.assertFalse(is_safe_redirect(None))


class CatalogParamsTests(unittest.TestCase):
    def test_defaults(self):
        p = parse_catalog_params({})
        self.assertEqual((p.sort, p.order), ("name", "asc"))
        self.assertEqual(p.errors, [])

    def test_unknown_sort_field_falls_back_to_default(self):
        # попытка «подсунуть» SQL в параметр сортировки
        p = parse_catalog_params({"sort": "price; DROP TABLE users", "order": "up"})
        self.assertEqual((p.sort, p.order), ("name", "asc"))

    def test_price_with_comma_is_accepted(self):
        p = parse_catalog_params({"price_min": "1000,50"})
        self.assertEqual(p.price_min, Decimal("1000.50"))

    def test_bad_numbers_are_dropped_with_message(self):
        p = parse_catalog_params({"price_min": "abc", "category": "xyz", "price_max": "-5"})
        self.assertIsNone(p.price_min)
        self.assertIsNone(p.category_id)
        self.assertIsNone(p.price_max)
        self.assertEqual(len(p.errors), 3)

    def test_nan_is_not_a_valid_price(self):
        p = parse_catalog_params({"price_min": "NaN"})
        self.assertIsNone(p.price_min)

    def test_swapped_price_range_is_dropped(self):
        p = parse_catalog_params({"price_min": "500", "price_max": "100"})
        self.assertIsNone(p.price_min)
        self.assertIsNone(p.price_max)
        self.assertEqual(len(p.errors), 1)

    def test_escape_like(self):
        self.assertEqual(escape_like("50%_off"), "50\\%\\_off")


class ProductFormTests(unittest.TestCase):
    CATS = {1, 2}

    def form(self, **override):
        data = {"name": "Нож", "price": "1500,5", "stock": "4", "category_id": "1"}
        data.update(override)
        return data

    def test_valid_form(self):
        data, errors = validate_product_form(self.form(), self.CATS)
        self.assertEqual(errors, {})
        self.assertEqual(data["price"], Decimal("1500.50"))
        self.assertEqual(data["stock"], 4)

    def test_every_bad_field_is_reported(self):
        data, errors = validate_product_form(
            self.form(name=" ", price="-1", stock="1.5", category_id="99"), self.CATS
        )
        self.assertEqual(set(errors), {"name", "price", "stock", "category_id"})

    def test_price_too_large(self):
        _, errors = validate_product_form(self.form(price="1e12"), self.CATS)
        self.assertIn("price", errors)


class CartTests(unittest.TestCase):
    def test_add_new_item(self):
        cart, err = add_to_cart({}, 5, 2, stock=10, price=Decimal("100"))
        self.assertIsNone(err)
        self.assertEqual(cart, {"5": 2})

    def test_quantities_accumulate(self):
        cart, _ = add_to_cart({"5": 2}, 5, 3, stock=10, price=Decimal("100"))
        self.assertEqual(cart["5"], 5)

    def test_cannot_exceed_stock_and_cart_is_unchanged(self):
        start = {"5": 4}
        cart, err = add_to_cart(start, 5, 2, stock=5, price=Decimal("100"))
        self.assertIsNotNone(err)
        self.assertEqual(cart, {"5": 4})

    def test_out_of_stock(self):
        _, err = add_to_cart({}, 5, 1, stock=0, price=Decimal("100"))
        self.assertIn("нет в наличии", err)

    def test_product_without_price_cannot_be_added(self):
        _, err = add_to_cart({}, 5, 1, stock=10, price=None)
        self.assertIn("Цена", err)

    def test_original_cart_is_not_mutated(self):
        start = {}
        add_to_cart(start, 1, 1, stock=5, price=Decimal("1"))
        self.assertEqual(start, {})

    def test_parse_quantity(self):
        self.assertEqual(parse_quantity(" 3 "), 3)
        for bad in ("0", "-2", "abc", "", "1.5", "100"):
            with self.assertRaises(ValueError):
                parse_quantity(bad)

    def test_total(self):
        total = cart_total({"1": 2, "2": 1}, {"1": Decimal("100.50"), "2": Decimal("50")})
        self.assertEqual(total, Decimal("251.00"))


class RegistrationTests(unittest.TestCase):
    def form(self, **o):
        d = {"name": "Иван", "email": "Ivan@Mail.ru", "password": "secret123", "password2": "secret123"}
        d.update(o)
        return d

    def test_valid(self):
        data, errors = validate_registration(self.form())
        self.assertEqual(errors, {})
        self.assertEqual(data["email"], "ivan@mail.ru")

    def test_short_password(self):
        _, errors = validate_registration(self.form(password="123", password2="123"))
        self.assertIn("password", errors)

    def test_passwords_must_match(self):
        _, errors = validate_registration(self.form(password2="other-pass"))
        self.assertIn("password2", errors)

    def test_bad_email_and_name(self):
        _, errors = validate_registration(self.form(email="abc", name="И"))
        self.assertEqual(set(errors), {"email", "name"})


class ProductArticleTests(unittest.TestCase):
    def test_article_required_on_create(self):
        base = {"name": "Нож", "price": "1", "stock": "1", "category_id": "1"}
        _, errors = validate_product_form(base, {1}, require_article=True)
        self.assertIn("article", errors)
        data, errors = validate_product_form({**base, "article": "n-105"}, {1}, require_article=True)
        self.assertEqual(errors, {})
        self.assertEqual(data["article"], "N-105")

    def test_article_with_bad_symbols(self):
        base = {"name": "Нож", "price": "1", "stock": "1", "category_id": "1", "article": "н 1;"}
        _, errors = validate_product_form(base, {1}, require_article=True)
        self.assertIn("article", errors)


class CheckoutTests(unittest.TestCase):
    def test_valid_checkout_form(self):
        data, errors = validate_checkout_form(
            {"delivery_address": "Казань, ул. Лесная, 5", "payment_method_id": "2"}, {1, 2})
        self.assertEqual(errors, {})
        self.assertEqual(data["payment_method_id"], 2)

    def test_empty_address_and_unknown_payment(self):
        _, errors = validate_checkout_form(
            {"delivery_address": "  ", "payment_method_id": "9"}, {1, 2})
        self.assertEqual(set(errors), {"delivery_address", "payment_method_id"})

    def test_availability_ok(self):
        products = {"1": SimpleNamespace(name="Нож", price=Decimal("10"), stock=5)}
        self.assertEqual(check_cart_availability({"1": 5}, products), [])

    def test_availability_problems(self):
        products = {
            "1": SimpleNamespace(name="Нож", price=Decimal("10"), stock=1),
            "2": SimpleNamespace(name="Ремень", price=None, stock=9),
        }
        problems = check_cart_availability({"1": 3, "2": 1, "3": 1}, products)
        self.assertEqual(len(problems), 3)


class OrderStatusTests(unittest.TestCase):
    def test_normal_flow(self):
        self.assertTrue(can_change_status(ST_PENDING, ST_PAID))
        self.assertTrue(can_change_status(ST_PAID, ST_SHIPPED))
        self.assertTrue(can_change_status(ST_SHIPPED, ST_DELIVERED))

    def test_cannot_skip_steps_or_go_back(self):
        self.assertFalse(can_change_status(ST_PENDING, ST_DELIVERED))
        self.assertFalse(can_change_status(ST_DELIVERED, ST_PENDING))

    def test_final_statuses_are_final(self):
        self.assertEqual(allowed_next_statuses(ST_CANCELLED), set())
        self.assertFalse(can_change_status(ST_DELIVERED, ST_CANCELLED))

    def test_cancel_only_before_shipping(self):
        self.assertTrue(can_change_status(ST_PENDING, ST_CANCELLED))
        self.assertTrue(can_change_status(ST_PAID, ST_CANCELLED))
        self.assertFalse(can_change_status(ST_SHIPPED, ST_CANCELLED))

    def test_unknown_status_has_no_transitions(self):
        self.assertFalse(can_change_status("Что-то странное", ST_PAID))


if __name__ == "__main__":
    unittest.main()
