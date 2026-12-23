"""Управление товарами (только администратор): список, добавление,
изменение, удаление."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..extensions import db
from ..logic import validate_product_form
from ..models import Product
from ..security import admin_required
from ..services import all_categories

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _form_from_product(product):
    return {
        "name": product.name,
        "description": product.description or "",
        "price": "" if product.price is None else product.price,
        "stock": product.stock,
        "category_id": product.category_id,
        "image": product.image or "",
    }


@bp.route("/products")
@admin_required
def list_products():
    products = db.session.execute(
        select(Product).order_by(Product.article)
    ).scalars().all()
    return render_template("admin_products.html", products=products)


@bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def new_product():
    categories = all_categories()
    if request.method == "POST":
        data, errors = validate_product_form(
            request.form, {c.id for c in categories}, require_article=True
        )
        if not errors:
            taken = db.session.execute(
                select(Product).where(Product.article == data["article"])
            ).scalar_one_or_none()
            if taken:
                errors["article"] = "Товар с таким артикулом уже существует."
        if errors:
            return render_template(
                "product_edit.html", product=None, categories=categories,
                form=request.form, errors=errors,
            ), 400

        product = Product(**data)
        db.session.add(product)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Не удалось добавить товар: артикул уже занят.", "danger")
            return redirect(url_for("admin.new_product"))
        flash(f"Товар «{product.name}» добавлен.", "success")
        return redirect(url_for("admin.list_products"))

    return render_template(
        "product_edit.html", product=None, categories=categories,
        form={"stock": 0}, errors={},
    )


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)

    categories = all_categories()

    if request.method == "POST":
        data, errors = validate_product_form(request.form, {c.id for c in categories})
        if errors:
            return (
                render_template(
                    "product_edit.html", product=product, categories=categories,
                    form=request.form, errors=errors,
                ),
                400,
            )
        try:
            for field, value in data.items():
                setattr(product, field, value)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Не удалось сохранить товар: ошибка базы данных.", "danger")
            return redirect(url_for("admin.edit_product", product_id=product_id))

        flash("Товар обновлён.", "success")
        return redirect(url_for("admin.list_products"))

    return render_template(
        "product_edit.html", product=product, categories=categories,
        form=_form_from_product(product), errors={},
    )


@bp.route("/products/<int:product_id>/delete", methods=["GET", "POST"])
@admin_required
def delete_product(product_id):
    """Удаление необратимо, поэтому сначала страница подтверждения (GET),
    а само удаление - только по POST."""
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)

    if request.method == "POST":
        try:
            db.session.delete(product)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash(
                "Нельзя удалить товар: он есть в заказах или отзывах. "
                "Установите остаток 0, чтобы убрать его из продажи.",
                "danger",
            )
            return redirect(url_for("admin.list_products"))
        flash(f"Товар «{product.name}» удалён.", "success")
        return redirect(url_for("admin.list_products"))

    return render_template(
        "confirm.html",
        title="Удалить товар?",
        text=f"Товар «{product.name}» ({product.article}) будет удалён безвозвратно.",
        action=url_for("admin.delete_product", product_id=product.id),
        button="Да, удалить",
        cancel_url=url_for("admin.list_products"),
    )
