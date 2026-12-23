from flask import Flask, g, render_template, session


def create_app(test_config=None):
    from .cli import register_cli
    from .config import load_config
    from .extensions import db, migrate

    app = Flask(__name__)
    app.config.update(load_config() if test_config is None else test_config)

    db.init_app(app)
    migrate.init_app(app, db)
    register_cli(app)

    from .csrf import init_csrf
    from .routes import admin, auth, cart, catalog, orders
    from sqlalchemy.exc import SQLAlchemyError

    init_csrf(app)

    for module in (auth, catalog, cart, admin, orders):
        app.register_blueprint(module.bp)

    @app.before_request
    def load_user():
        """Перед каждым запросом достаём текущего пользователя из сессии."""
        from .models import User

        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            g.user = db.session.get(User, user_id)
            if g.user is None:
                session.clear()

    @app.context_processor
    def inject_globals():
        cart = session.get("cart", {})
        from .logic import ROLE_LABELS

        return {
            "current_user": g.get("user"),
            "cart_count": sum(cart.values()),
            "role_labels": ROLE_LABELS,
        }

    @app.template_filter("money")
    def money(value):
        if value is None:
            return "цена не задана"
        return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " ₽"

    def error_page(title, text, code):
        return render_template("error.html", title=title, text=text), code

    @app.errorhandler(400)
    def bad_request(_):
        return error_page(
            "Некорректный запрос",
            "Форма устарела или данные неверны. Обновите страницу и повторите действие.",
            400,
        )

    @app.errorhandler(405)
    def method_not_allowed(_):
        return error_page("Действие недоступно", "Этот адрес не поддерживает такое действие.", 405)

    @app.errorhandler(SQLAlchemyError)
    def database_error(_):
        db.session.rollback()
        return error_page(
            "База данных недоступна",
            "Не удаётся связаться с базой данных. Попробуйте позже или сообщите администратору.",
            503,
        )

    @app.errorhandler(403)
    def forbidden(_):
        return error_page("Доступ запрещён", "У вас нет прав для этой страницы.", 403)

    @app.errorhandler(404)
    def not_found(_):
        return error_page("Не найдено", "Такой страницы или товара нет.", 404)

    @app.errorhandler(500)
    def server_error(_):
        db.session.rollback()
        return error_page("Ошибка сервера", "Что-то пошло не так. Попробуйте позже.", 500)

    return app
