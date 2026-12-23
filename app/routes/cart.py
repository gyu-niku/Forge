from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from sqlalchemy import select

from ..extensions import db
from ..logic import add_to_cart, cart_total, is_safe_redirect, parse_quantity
from ..models import Product
from ..security import login_required

bp = Blueprint("cart", __name__, url_prefix="/cart")


def _back(default="catalog.index"):
    """Вернуться туда, откуда пришли (только на свой сайт)."""
    ref = request.form.get("next")
    return redirect(ref if is_safe_redirect(ref) else url_for(default))


@bp.route("/")
@login_required
def view_cart():
    cart = session.get("cart", {})
    products = {}
    if cart:
        ids = [int(k) for k in cart]
        rows = db.session.execute(
            select(Product).where(Product.id.in_(ids))
        ).scalars().all()
        products = {str(p.id): p for p in rows}

    stale = [k for k in cart if k not in products]
    if stale:
        cart = {k: v for k, v in cart.items() if k in products}
        session["cart"] = cart
        flash("Некоторые товары больше не продаются и убраны из корзины.", "warning")

    items = [(products[k], qty) for k, qty in cart.items()]
    total = cart_total(cart, {k: p.price or 0 for k, p in products.items()})
    return render_template("cart.html", items=items, total=total)


@bp.route("/add", methods=["POST"])
@login_required
def add():
    try:
        product_id = int(request.form.get("product_id", ""))
    except ValueError:
        flash("Некорректный товар.", "danger")
        return _back()

    product = db.session.get(Product, product_id)
    if product is None:
        flash("Такого товара не существует.", "danger")
        return _back()

    try:
        quantity = parse_quantity(request.form.get("quantity", "1"))
    except ValueError as error:
        flash(str(error), "danger")
        return _back()

    cart, error = add_to_cart(
        session.get("cart", {}), product.id, quantity, product.stock, product.price
    )
    if error:
        flash(error, "danger")
    else:
        session["cart"] = cart
        flash(f"«{product.name}» добавлен в корзину (×{quantity}).", "success")
    return _back()


@bp.route("/remove", methods=["POST"])
@login_required
def remove():
    cart = dict(session.get("cart", {}))
    cart.pop(request.form.get("product_id", ""), None)
    session["cart"] = cart
    flash("Товар убран из корзины.", "info")
    return redirect(url_for("cart.view_cart"))
