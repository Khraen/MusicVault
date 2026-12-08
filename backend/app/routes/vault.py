
from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from app.auth import login_required
from app.schemas.vault import VaultResponseSchema
from db.queries.vault import (
    get_vault_songs,
    serialize_vault_song,
)
from db.session import SessionLocal


vault_bp = Blueprint(
    "vault",
    __name__,
    description="User vault management endpoints",
)


@vault_bp.route("/vault")
class VaultResource(MethodView):
    decorators = [login_required]

    @vault_bp.response(200, VaultResponseSchema)
    @vault_bp.alt_response(
        401,
        description="Not logged in",
    )
    @vault_bp.alt_response(
        503,
        description="Database temporarily unavailable",
    )
    def get(self):
        """Retrieve the authenticated user's vault."""

        with SessionLocal() as db:
            try:
                preferences = get_vault_songs(
                    db,
                    g.current_user.id,
                )

                return {
                    "items": [
                        serialize_vault_song(preference)
                        for preference in preferences
                    ]
                }

            except SQLAlchemyError:
                db.rollback()

                current_app.logger.exception(
                    "Failed to retrieve user vault"
                )

                abort(
                    503,
                    message=(
                        "MusicVault database "
                        "temporarily unavailable"
                    ),
                )
