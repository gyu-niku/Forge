"""Настройки приложения. Секреты берём из файла .env (он в .gitignore)."""
import os

from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()


def build_database_uri():
    """Собирает строку подключения к PostgreSQL.

    Поддерживаем те же переменные, что и scripts/import_orders.py:
    либо DATABASE_URL целиком, либо DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD.
    """
    url = os.getenv("DATABASE_URL")
    if url:
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    keys = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [key for key in keys if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            "Не заданы настройки БД. Укажите DATABASE_URL или переменные: "
            + ", ".join(missing)
            + " (см. .env.example)"
        )
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        database=os.getenv("DB_NAME"),
    ).render_as_string(hide_password=False)


def load_config():
    return {
        "SECRET_KEY": os.getenv("SECRET_KEY", "dev-only-change-me"),
        "SQLALCHEMY_DATABASE_URI": build_database_uri(),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
    }
