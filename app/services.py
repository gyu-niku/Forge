"""Запросы к БД. Здесь собираем SQL через SQLAlchemy."""
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from .extensions import db
from .logic import escape_like
from .models import Category, Product


def query_products(params):
    """Каталог с поиском, фильтрами и сортировкой по объекту CatalogParams."""
    stmt = select(Product).options(joinedload(Product.category))

    if params.q:
        pattern = "%" + escape_like(params.q) + "%"
        stmt = stmt.where(Product.name.ilike(pattern, escape="\\"))
    if params.category_id is not None:
        stmt = stmt.where(Product.category_id == params.category_id)
    if params.price_min is not None:
        stmt = stmt.where(Product.price >= params.price_min)
    if params.price_max is not None:
        stmt = stmt.where(Product.price <= params.price_max)
    if params.in_stock:
        stmt = stmt.where(Product.stock > 0)

    # params.sort уже проверен по белому списку, getattr безопасен
    column = getattr(Product, params.sort)
    ordering = column.asc() if params.order == "asc" else column.desc()
    if params.sort == "price":
        ordering = ordering.nulls_last()  # товары без цены - в конец списка
    stmt = stmt.order_by(ordering, Product.id)

    return db.session.execute(stmt).scalars().unique().all()


def all_categories():
    return db.session.execute(select(Category).order_by(Category.name)).scalars().all()
