"""Чистая логика приложения БЕЗ обращения к базе данных и Flask.

Здесь живут все «правила»: проверка формы входа, разбор параметров каталога,
проверка формы товара, работа с корзиной. Благодаря тому, что тут нет БД,
эти функции легко проверять unit-тестами (tests/test_logic.py).
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

SORT_FIELDS = ("name", "price", "stock")
SORT_ORDERS = ("asc", "desc")
DEFAULT_SORT = "name"
DEFAULT_ORDER = "asc"

MAX_QTY_PER_ITEM = 99
MAX_PRICE = Decimal("99999999.99")
MAX_STOCK = 1_000_000

ROLE_USER, ROLE_MANAGER, ROLE_ADMIN = "user", "manager", "admin"
ROLE_LABELS = {ROLE_USER: "покупатель", ROLE_MANAGER: "менеджер", ROLE_ADMIN: "админ"}

ST_PENDING = "Ожидает оплаты"
ST_PAID = "Оплачен"
ST_SHIPPED = "Отправлен"
ST_DELIVERED = "Доставлен"
ST_CANCELLED = "Отменён"

ORDER_TRANSITIONS = {
    ST_PENDING: {ST_PAID, ST_CANCELLED},
    ST_PAID: {ST_SHIPPED, ST_CANCELLED},
    ST_SHIPPED: {ST_DELIVERED},
    ST_DELIVERED: set(),
    ST_CANCELLED: set(),
}
# Пока заказ в этих статусах, админ может менять адрес и способ оплаты
ORDER_EDITABLE = {ST_PENDING, ST_PAID}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ARTICLE_RE = re.compile(r"^[A-Za-z0-9\-]{2,50}$")


def parse_int(value):
    """'5' -> 5. Бросает ValueError, если это не целое число."""
    return int(str(value).strip())


def parse_decimal(value):
    """'12,50' -> Decimal('12.50'). Запятая допустима. NaN/Infinity запрещены."""
    text = str(value).strip().replace(",", ".")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError("не число")
    if not number.is_finite():
        raise ValueError("не число")
    return number


def escape_like(text):
    """Экранирует % и _ , чтобы поиск «50%» искал именно «50%»,
    а не превращался в шаблон SQL LIKE."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validate_login(email, password):
    """Проверяет поля формы входа ДО обращения к БД.
    Возвращает (нормализованный_email, список_ошибок)."""
    errors = []
    email = (email or "").strip().lower()
    if not email:
        errors.append("Введите email.")
    elif "@" not in email or len(email) > 255:
        errors.append("Email введён неверно.")
    if not password:
        errors.append("Введите пароль.")
    return email, errors


def is_safe_redirect(target):
    """Разрешаем редирект только на внутренние адреса сайта (/catalog),
    иначе через ?next=https://evil.com можно увести пользователя на чужой сайт."""
    return bool(target) and target.startswith("/") and not target.startswith("//")


@dataclass
class CatalogParams:
    q: str = ""
    category_id: int | None = None
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    in_stock: bool = False
    sort: str = DEFAULT_SORT
    order: str = DEFAULT_ORDER
    errors: list = field(default_factory=list)


def parse_catalog_params(args):
    """Превращает параметры адресной строки (?q=нож&sort=price) в безопасный
    объект. Неверные значения не роняют приложение: они отбрасываются,
    а в errors добавляется понятное сообщение."""
    p = CatalogParams()
    p.q = (args.get("q") or "").strip()[:100]

    raw_cat = (args.get("category") or "").strip()
    if raw_cat:
        try:
            p.category_id = parse_int(raw_cat)
        except ValueError:
            p.errors.append("Категория выбрана неверно — фильтр пропущен.")

    for key, attr, title in (
        ("price_min", "price_min", "Цена «от»"),
        ("price_max", "price_max", "Цена «до»"),
    ):
        raw = (args.get(key) or "").strip()
        if not raw:
            continue
        try:
            value = parse_decimal(raw)
            if value < 0:
                raise ValueError
            setattr(p, attr, value)
        except ValueError:
            p.errors.append(f"{title}: нужно неотрицательное число — фильтр пропущен.")

    if p.price_min is not None and p.price_max is not None and p.price_min > p.price_max:
        p.errors.append("Цена «от» больше цены «до» — ценовой фильтр пропущен.")
        p.price_min = p.price_max = None

    p.in_stock = (args.get("in_stock") or "") in ("1", "on", "true")

    # Сортируем ТОЛЬКО по полям из белого списка (защита от подстановки в SQL)
    sort = (args.get("sort") or DEFAULT_SORT).strip()
    order = (args.get("order") or DEFAULT_ORDER).strip()
    p.sort = sort if sort in SORT_FIELDS else DEFAULT_SORT
    p.order = order if order in SORT_ORDERS else DEFAULT_ORDER
    return p


def validate_product_form(form, valid_category_ids, require_article=False):
    """Проверяет форму товара (создание и редактирование).
    При создании (require_article=True) дополнительно проверяется артикул.
    Возвращает (чистые_данные, словарь_ошибок {поле: сообщение})."""
    errors, data = {}, {}

    if require_article:
        article = (form.get("article") or "").strip().upper()
        if not ARTICLE_RE.match(article):
            errors["article"] = "Артикул: 2-50 символов, латиница, цифры и дефис."
        data["article"] = article

    name = (form.get("name") or "").strip()
    if not name:
        errors["name"] = "Название не может быть пустым."
    elif len(name) > 200:
        errors["name"] = "Название длиннее 200 символов."
    data["name"] = name

    data["description"] = (form.get("description") or "").strip() or None

    try:
        price = parse_decimal(form.get("price") or "")
        if price < 0 or price > MAX_PRICE:
            raise ValueError
        data["price"] = price.quantize(Decimal("0.01"))
    except ValueError:
        errors["price"] = "Цена: введите число от 0 до 99 999 999,99."

    try:
        stock = parse_int(form.get("stock") or "")
        if stock < 0 or stock > MAX_STOCK:
            raise ValueError
        data["stock"] = stock
    except ValueError:
        errors["stock"] = f"Остаток: целое число от 0 до {MAX_STOCK}."

    try:
        category_id = parse_int(form.get("category_id") or "")
        if category_id not in valid_category_ids:
            raise ValueError
        data["category_id"] = category_id
    except ValueError:
        errors["category_id"] = "Выберите существующую категорию."

    image = (form.get("image") or "").strip()
    if len(image) > 255:
        errors["image"] = "Путь к изображению длиннее 255 символов."
    data["image"] = image or None

    return data, errors


def parse_quantity(value):
    """Количество должно быть целым числом от 1 до MAX_QTY_PER_ITEM."""
    try:
        qty = parse_int(value)
    except (ValueError, TypeError):
        raise ValueError("Количество должно быть целым числом.")
    if qty < 1 or qty > MAX_QTY_PER_ITEM:
        raise ValueError(f"Количество: от 1 до {MAX_QTY_PER_ITEM}.")
    return qty


def add_to_cart(cart, product_id, quantity, stock, price):
    """Добавляет товар в корзину. Корзина - словарь {'id товара': количество}.

    Возвращает (новая_корзина, сообщение_об_ошибке_или_None).
    Исходный словарь не изменяется - так проще тестировать.
    """
    if price is None:
        return cart, "Цена товара ещё не установлена — его нельзя заказать."
    if stock <= 0:
        return cart, "Товара нет в наличии."

    key = str(product_id)
    already = cart.get(key, 0)
    if already + quantity > stock:
        left = max(stock - already, 0)
        return cart, (
            f"На складе {stock} шт., в корзине уже {already}. "
            f"Можно добавить ещё {left}."
        )

    new_cart = dict(cart)
    new_cart[key] = already + quantity
    return new_cart, None


def cart_total(cart, prices):
    """Сумма корзины. prices - словарь {'id товара': Decimal-цена}."""
    total = Decimal("0")
    for key, qty in cart.items():
        total += prices[key] * qty
    return total


def validate_registration(form):
    """Проверка формы регистрации. Возвращает (данные, словарь_ошибок)."""
    errors, data = {}, {}

    name = (form.get("name") or "").strip()
    if not 2 <= len(name) <= 150:
        errors["name"] = "Имя: от 2 до 150 символов."
    data["name"] = name

    email = (form.get("email") or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 255:
        errors["email"] = "Введите корректный email."
    data["email"] = email

    password = form.get("password") or ""
    if not 8 <= len(password) <= 128:
        errors["password"] = "Пароль: от 8 до 128 символов."
    elif password != (form.get("password2") or ""):
        errors["password2"] = "Пароли не совпадают."
    data["password"] = password
    return data, errors


def validate_checkout_form(form, valid_payment_ids):
    """Проверка адреса доставки и способа оплаты."""
    errors, data = {}, {}

    address = (form.get("delivery_address") or "").strip()
    if not 5 <= len(address) <= 500:
        errors["delivery_address"] = "Адрес доставки: от 5 до 500 символов."
    data["delivery_address"] = address

    try:
        payment_id = parse_int(form.get("payment_method_id") or "")
        if payment_id not in valid_payment_ids:
            raise ValueError
        data["payment_method_id"] = payment_id
    except ValueError:
        errors["payment_method_id"] = "Выберите способ оплаты."
    return data, errors


def check_cart_availability(cart, products):
    """Перепроверяет корзину прямо перед оформлением: пока человек думал,
    товар могли удалить, поднять цену до «не задана» или раскупить остаток.

    products - словарь {'id': объект с полями name, price, stock}.
    Возвращает список текстов-проблем (пустой список = всё в порядке)."""
    problems = []
    for key, qty in cart.items():
        product = products.get(key)
        if product is None:
            problems.append("Один из товаров больше не продаётся.")
        elif product.price is None:
            problems.append(f"«{product.name}»: цена не установлена.")
        elif product.stock < qty:
            problems.append(
                f"«{product.name}»: в наличии {product.stock} шт., в корзине {qty}."
            )
    return problems


def allowed_next_statuses(current):
    """Список статусов, в которые можно перевести заказ из current."""
    return ORDER_TRANSITIONS.get(current, set())


def can_change_status(current, new):
    return new in allowed_next_statuses(current)


def validate_order_edit(form, valid_payment_ids):
    """Админ меняет адрес и способ оплаты - правила те же, что при оформлении."""
    return validate_checkout_form(form, valid_payment_ids)
