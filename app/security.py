"""Декораторы доступа: кто может открывать страницу."""
from functools import wraps

from flask import abort, g, redirect, request, url_for, flash


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Для этого действия нужно войти в аккаунт.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def staff_required(view):
    """Страница для сотрудников: менеджер или администратор."""

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_staff:
            abort(403)
        return view(*args, **kwargs)

    return wrapped
