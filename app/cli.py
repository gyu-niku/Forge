"""Команды терминала: создать пользователя и наполнить каталог демо-данными."""
import click
from sqlalchemy import select

from .extensions import db
from .models import Category, OrderStatus, PaymentMethod, Product, User


def register_cli(app):
    @app.cli.command("create-user")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option("--role", type=click.Choice(["user", "manager", "admin"]), default="user")
    def create_user(email, name, password, role):
        """Создать пользователя (или сменить пароль существующему)."""
        email = email.strip().lower()
        user = db.session.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if user is None:
            user = User(email=email, name=name, role=role)
            db.session.add(user)
        else:
            user.name, user.role = name, role
        user.set_password(password)
        db.session.commit()
        click.echo(f"Готово: {email} ({role})")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Категории, цены и остатки для демонстрации (можно запускать повторно)."""
        demo = [
            ("N101", "Нож «Таёжный»", "Ножи", "5500.00", 8),
            ("N102", "Нож «Охотничий»", "Ножи", "6800.00", 3),
            ("N103", "Нож «Шеф»", "Ножи", "7400.00", 0),
            ("L201", "Ремень «Классика»", "Ремни", "1800.00", 15),
            ("L202", "Ремень «Кузнец»", "Ремни", "2100.00", 6),
            ("L301", "Сумка «Мастерская»", "Сумки", "7200.00", 4),
            ("L401", "Ножны кожаные", "Ножны", "1200.00", 20),
            ("L501", "Кошелёк", "Кошельки", "1500.00", 12),
        ]
        for article, name, cat_name, price, stock in demo:
            category = db.session.execute(
                select(Category).where(Category.name == cat_name)
            ).scalar_one_or_none()
            if category is None:
                category = Category(name=cat_name)
                db.session.add(category)
                db.session.flush()

            product = db.session.execute(
                select(Product).where(Product.article == article)
            ).scalar_one_or_none()
            if product is None:
                product = Product(article=article, name=name)
                db.session.add(product)
            product.category_id = category.id
            product.price = price
            product.stock = stock
        for name in ("Ожидает оплаты", "Оплачен", "Отправлен", "Доставлен", "Отменён"):
            if db.session.execute(select(OrderStatus).where(OrderStatus.name == name)).scalar_one_or_none() is None:
                db.session.add(OrderStatus(name=name))
        for name in ("Карта", "Наличные", "Перевод"):
            if db.session.execute(select(PaymentMethod).where(PaymentMethod.name == name)).scalar_one_or_none() is None:
                db.session.add(PaymentMethod(name=name))
        db.session.commit()
        click.echo(f"Каталог заполнен: {len(demo)} товаров.")
