"""Простая защита от CSRF (подделки межсайтовых запросов).

Идея: при показе формы мы кладём в неё секретный одноразовый для сессии токен,
который знает только наш сайт. Злоумышленник на чужой странице токен узнать
не может, поэтому его «скрытая форма» на наш сайт будет отклонена.
"""
import hmac
import secrets

from flask import abort, request, session

UNSAFE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def get_token():
    """Токен текущей сессии (создаём при первом обращении)."""
    token = session.get("_csrf")
    if not token:
        token = session["_csrf"] = secrets.token_urlsafe(32)
    return token


def init_csrf(app):
    app.jinja_env.globals["csrf_token"] = get_token

    @app.before_request
    def check_csrf():
        if not app.config.get("CSRF_ENABLED", True):
            return
        if request.method not in UNSAFE_METHODS:
            return
        expected = session.get("_csrf")
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not expected or not sent or not hmac.compare_digest(expected, sent):
            abort(400)
