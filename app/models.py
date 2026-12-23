"""Модели SQLAlchemy. Они описывают УЖЕ СУЩЕСТВУЮЩИЕ таблицы из sql/schema.sql
(users, categories, products) - мы ничего не создаём заново, а только
«рассказываем» Python, как таблицы устроены."""
from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, Integer, func
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

ID = BigInteger().with_variant(Integer, "sqlite")


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(ID, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.Text)


class Product(db.Model):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("stock >= 0", name="products_stock_check"),)

    id = db.Column(ID, primary_key=True)
    category_id = db.Column(ID, db.ForeignKey("categories.id"), nullable=False)
    article = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    price = db.Column(db.Numeric(10, 2))  # NULL = цена ещё не задана
    stock = db.Column(db.Integer, nullable=False, default=0)
    image = db.Column(db.String(255))

    category = db.relationship("Category")


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user','manager','admin')", name="users_role_check"
        ),
    )

    id = db.Column(ID, primary_key=True)
    legacy_key = db.Column(db.Text, unique=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(255), unique=True)
    password_hash = db.Column(db.String(255))
    role = db.Column(db.String(20), nullable=False, default="user")
    created_at = db.Column(db.DateTime, nullable=False, server_default=func.now())

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(
            self.password_hash, password
        )

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_staff(self):
        """Сотрудник мастерской: менеджер или администратор."""
        return self.role in ("manager", "admin")


class PaymentMethod(db.Model):
    __tablename__ = "payment_methods"

    id = db.Column(ID, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)


class OrderStatus(db.Model):
    __tablename__ = "order_statuses"

    id = db.Column(ID, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(ID, primary_key=True)
    source_order_id = db.Column(db.Integer, unique=True)  # номер из старых данных
    user_id = db.Column(ID, db.ForeignKey("users.id"), nullable=False)
    order_date = db.Column(db.Date, nullable=False, default=date.today)
    delivery_address = db.Column(db.Text, nullable=False)
    payment_method_id = db.Column(ID, db.ForeignKey("payment_methods.id"), nullable=False)
    status_id = db.Column(ID, db.ForeignKey("order_statuses.id"), nullable=False)

    user = db.relationship("User")
    payment_method = db.relationship("PaymentMethod")
    status = db.relationship("OrderStatus")
    items = db.relationship(
        "OrderItem", cascade="all, delete-orphan", order_by="OrderItem.id"
    )

    @property
    def total(self):
        return sum((i.unit_price or 0) * i.quantity for i in self.items)


class OrderItem(db.Model):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="order_items_quantity_check"),
        db.UniqueConstraint("order_id", "product_id"),
    )

    id = db.Column(ID, primary_key=True)
    order_id = db.Column(ID, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(ID, db.ForeignKey("products.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

    unit_price = db.Column(db.Numeric(10, 2))

    product = db.relationship("Product")
