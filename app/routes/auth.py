from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import select

from ..extensions import db
from sqlalchemy.exc import IntegrityError

from ..logic import is_safe_redirect, validate_login, validate_registration
from ..models import User

bp = Blueprint("auth", __name__)

BAD_CREDENTIALS = "Неверный email или пароль."


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email, errors = validate_login(
            request.form.get("email"), request.form.get("password")
        )
        if errors:
            for message in errors:
                flash(message, "danger")
            return render_template("login.html", email=email), 400

        user = db.session.execute(
            select(User).where(User.email == email)
        ).scalar_one_or_none()

        if user is None or not user.check_password(request.form["password"]):
            flash(BAD_CREDENTIALS, "danger")
            return render_template("login.html", email=email), 401

        session.clear()
        session["user_id"] = user.id
        flash(f"Добро пожаловать, {user.name}!", "success")

        target = request.args.get("next")
        return redirect(target if is_safe_redirect(target) else url_for("catalog.index"))

    return render_template("login.html", email="")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("catalog.index"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        data, errors = validate_registration(request.form)
        if not errors:
            exists = db.session.execute(
                select(User).where(User.email == data["email"])
            ).scalar_one_or_none()
            if exists:
                errors["email"] = "Пользователь с таким email уже зарегистрирован."
        if errors:
            return render_template("register.html", form=request.form, errors=errors), 400

        user = User(name=data["name"], email=data["email"], role="user")
        user.set_password(data["password"])
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            errors["email"] = "Пользователь с таким email уже зарегистрирован."
            return render_template("register.html", form=request.form, errors=errors), 400

        session.clear()
        session["user_id"] = user.id
        flash("Регистрация прошла успешно. Добро пожаловать!", "success")
        return redirect(url_for("catalog.index"))

    return render_template("register.html", form={}, errors={})
