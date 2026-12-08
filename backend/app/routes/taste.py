"""Personalized Taste Graph API endpoints."""

from typing import ClassVar

from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from app.auth import login_required
from app.schemas.taste import (
    TasteGraphQuerySchema,
    TasteGraphResponseSchema,
)
from app.services.taste_graph import build_taste_graph
from db.queries.taste import get_taste_graph_inputs
from db.session import SessionLocal

taste_bp = Blueprint(
    "taste",
    __name__,
    description="Personalized musical taste graph endpoints",
)


@taste_bp.route("/taste/graph")
class TasteGraphResource(MethodView):
    decorators: ClassVar[list] = [login_required]

    @taste_bp.arguments(
        TasteGraphQuerySchema,
        location="query",
    )
    @taste_bp.response(
        200,
        TasteGraphResponseSchema,
    )
    @taste_bp.alt_response(
        401,
        description="Not logged in",
    )
    @taste_bp.alt_response(
        503,
        description="MusicVault database temporarily unavailable",
    )
    def get(self, args):
        """Return the authenticated user's personalized taste graph."""

        with SessionLocal() as db:
            try:
                inputs = get_taste_graph_inputs(
                    db,
                    g.current_user.id,
                )

                result = build_taste_graph(
                    inputs,
                    limit=args["limit"],
                )

            except SQLAlchemyError:
                db.rollback()

                current_app.logger.exception(
                    "Failed to generate personalized taste graph"
                )

                abort(
                    503,
                    message=("MusicVault database temporarily unavailable"),
                )

            except ValueError as exc:
                abort(
                    400,
                    message=str(exc),
                )

        return {
            "nodes": result.nodes,
            "edges": result.edges,
            "artists": result.artists,
        }
