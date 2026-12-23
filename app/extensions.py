"""Расширения Flask создаём отдельно от приложения,
чтобы их можно было импортировать в моделях без циклических импортов."""
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
migrate = Migrate()
