"""Заказы: оформление и история (покупатель) + обработка (менеджер/админ)."""
from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, session, url_for,
)
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..logic import (
    ST_CANCELLED, ST_PENDING, ORDER_EDITABLE, allowed_next_statuses,
    can_change_status, check_cart_availability, validate_checkout_form,
    validate_order_edit,
)
from ..models import Order, OrderItem, OrderStatus, PaymentMethod, Product
from ..security import admin_required, login_required, staff_required

bp = Blueprint("orders", __name__)


def _status_by_name(name):
    return db.session.execute(
        select(OrderStatus).where(OrderStatus.name == name)
    ).scalar_one_or_none()


def _payment_methods():
    return db.session.execute(select(PaymentMethod).order_by(PaymentMethod.id)).scalars().all()


def _load_cart_products(cart, lock=False):
    """Товары из корзины ОДНИМ запросом. При lock=True строки блокируются до конца
    транзакции (SELECT ... FOR UPDATE), чтобы два покупателя одновременно
    не купили последний экземпляр."""
    if not cart:
        return {}
    ids = [int(k) for k in cart]
    stmt = select(Product).where(Product.id.in_(ids))
    if lock:
        stmt = stmt.with_for_update()
    rows = db.session.execute(stmt).scalars().all()
    return {str(p.id): p for p in rows}


@bp.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    cart = session.get("cart", {})
    if not cart:
        flash("Корзина пуста — нечего оформлять.", "warning")
        return redirect(url_for("cart.view_cart"))

    methods = _payment_methods()
    products = _load_cart_products(cart, lock=request.method == "POST")
    problems = check_cart_availability(cart, products)

    if request.method == "POST":
        if problems:
            db.session.rollback()
            for message in problems:
                flash(message, "danger")
            return redirect(url_for("cart.view_cart"))

        data, errors = validate_checkout_form(request.form, {m.id for m in methods})
        status = _status_by_name(ST_PENDING)
        if status is None:
            errors["payment_method_id"] = "В системе нет статуса заказа. Обратитесь к администратору."
        if errors:
            db.session.rollback()
            return render_template(
                "checkout.html", items=_items(cart, products), total=_total(cart, products),
                methods=methods, form=request.form, errors=errors,
            ), 400

        try:
            order = Order(
                user_id=g.user.id,
                delivery_address=data["delivery_address"],
                payment_method_id=data["payment_method_id"],
                status_id=status.id,
            )
            for key, qty in cart.items():
                product = products[key]
                order.items.append(
                    OrderItem(product_id=product.id, quantity=qty, unit_price=product.price)
                )
                product.stock -= qty
            db.session.add(order)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Не удалось оформить заказ из-за ошибки базы данных. Корзина сохранена, попробуйте ещё раз.", "danger")
            return redirect(url_for("orders.checkout"))

        session["cart"] = {}
        flash(f"Заказ №{order.id} оформлен! Статус: «{ST_PENDING}».", "success")
        return redirect(url_for("orders.order_detail", order_id=order.id))

    for message in problems:
        flash(message, "warning")
    return render_template(
        "checkout.html", items=_items(cart, products), total=_total(cart, products),
        methods=methods, form={}, errors={}, blocked=bool(problems),
    )


def _items(cart, products):
    return [(products[k], q) for k, q in cart.items() if k in products]


def _total(cart, products):
    return sum((products[k].price or 0) * q for k, q in cart.items() if k in products)


@bp.route("/orders")
@login_required
def my_orders():
    orders = db.session.execute(
        select(Order).where(Order.user_id == g.user.id).order_by(Order.id.desc())
    ).scalars().all()
    return render_template("my_orders.html", orders=orders)


@bp.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = db.session.get(Order, order_id)
    if order is None or (order.user_id != g.user.id and not g.user.is_staff):
        abort(404)
    statuses = []
    if g.user.is_staff:
        names = allowed_next_statuses(order.status.name) - {ST_CANCELLED}
        statuses = db.session.execute(
            select(OrderStatus).where(OrderStatus.name.in_(list(names))).order_by(OrderStatus.id)
        ).scalars().all() if names else []
    can_cancel = g.user.is_staff and can_change_status(order.status.name, ST_CANCELLED)
    can_edit = g.user.is_admin and order.status.name in ORDER_EDITABLE
    return render_template(
        "order_detail.html", order=order, next_statuses=statuses,
        can_cancel=can_cancel, can_edit=can_edit,
    )


@bp.route("/staff/orders")
@staff_required
def staff_orders():
    stmt = select(Order).order_by(Order.id.desc())
    selected = request.args.get("status", "")
    if selected.isdigit():
        stmt = stmt.where(Order.status_id == int(selected))
    orders = db.session.execute(stmt).scalars().all()
    statuses = db.session.execute(select(OrderStatus).order_by(OrderStatus.id)).scalars().all()
    return render_template(
        "staff_orders.html", orders=orders, statuses=statuses, selected=selected
    )


@bp.route("/staff/orders/<int:order_id>/status", methods=["POST"])
@staff_required
def change_status(order_id):
    order = db.session.get(Order, order_id)
    if order is None:
        abort(404)
    new = db.session.get(OrderStatus, request.form.get("status_id", type=int) or 0)
    if new is None:
        flash("Выберите статус.", "danger")
    elif new.name == ST_CANCELLED:
        flash("Для отмены используйте кнопку «Отменить заказ».", "danger")
    elif not can_change_status(order.status.name, new.name):
        flash(f"Нельзя перевести заказ из «{order.status.name}» в «{new.name}».", "danger")
    else:
        old = order.status.name
        order.status_id = new.id
        try:
            db.session.commit()
            flash(f"Статус заказа №{order.id}: «{old}» → «{new.name}».", "success")
        except SQLAlchemyError:
            db.session.rollback()
            flash("Не удалось изменить статус: ошибка базы данных.", "danger")
    return redirect(url_for("orders.order_detail", order_id=order_id))


@bp.route("/staff/orders/<int:order_id>/cancel", methods=["GET", "POST"])
@staff_required
def cancel_order(order_id):
    """Отмена необратима (возвращает товары на склад) - просим подтверждение."""
    order = db.session.get(Order, order_id)
    if order is None:
        abort(404)
    if not can_change_status(order.status.name, ST_CANCELLED):
        flash(f"Заказ в статусе «{order.status.name}» отменить нельзя.", "danger")
        return redirect(url_for("orders.order_detail", order_id=order_id))

    if request.method == "POST":
        cancelled = _status_by_name(ST_CANCELLED)
        if cancelled is None:
            flash("В БД нет статуса «Отменён». Выполните sql/002_manager_role_and_statuses.sql.", "danger")
            return redirect(url_for("orders.order_detail", order_id=order_id))
        try:
            for item in order.items:
                item.product.stock += item.quantity
            order.status_id = cancelled.id
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Не удалось отменить заказ: ошибка базы данных.", "danger")
            return redirect(url_for("orders.order_detail", order_id=order_id))
        flash(f"Заказ №{order.id} отменён, товары возвращены на склад.", "success")
        return redirect(url_for("orders.order_detail", order_id=order_id))

    return render_template(
        "confirm.html",
        title=f"Отменить заказ №{order.id}?",
        text="Отмену нельзя будет откатить. Товары вернутся на склад, статус станет «Отменён».",
        action=url_for("orders.cancel_order", order_id=order.id),
        button="Да, отменить заказ",
        cancel_url=url_for("orders.order_detail", order_id=order.id),
    )


@bp.route("/staff/orders/<int:order_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_order(order_id):
    """Изменение заказа (адрес, оплата) - только администратор."""
    order = db.session.get(Order, order_id)
    if order is None:
        abort(404)
    if order.status.name not in ORDER_EDITABLE:
        flash(f"Заказ в статусе «{order.status.name}» изменять нельзя.", "danger")
        return redirect(url_for("orders.order_detail", order_id=order_id))

    methods = _payment_methods()
    if request.method == "POST":
        data, errors = validate_order_edit(request.form, {m.id for m in methods})
        if errors:
            return render_template(
                "order_edit.html", order=order, methods=methods,
                form=request.form, errors=errors,
            ), 400
        try:
            order.delivery_address = data["delivery_address"]
            order.payment_method_id = data["payment_method_id"]
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Не удалось сохранить заказ: ошибка базы данных.", "danger")
            return redirect(url_for("orders.edit_order", order_id=order_id))
        flash(f"Заказ №{order.id} изменён.", "success")
        return redirect(url_for("orders.order_detail", order_id=order_id))

    return render_template(
        "order_edit.html", order=order, methods=methods, errors={},
        form={"delivery_address": order.delivery_address,
              "payment_method_id": order.payment_method_id},
    )
