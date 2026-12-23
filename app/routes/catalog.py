from flask import Blueprint, flash, render_template, request

from ..logic import parse_catalog_params
from ..services import all_categories, query_products

bp = Blueprint("catalog", __name__)


@bp.route("/")
@bp.route("/catalog")
def index():
    params = parse_catalog_params(request.args)
    for message in params.errors:
        flash(message, "warning")
    return render_template(
        "catalog.html",
        products=query_products(params),
        categories=all_categories(),
        p=params,
    )
