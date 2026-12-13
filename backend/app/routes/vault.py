
from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from app.auth import login_required
from app.schemas.vault import (
    CatalogSearchQuerySchema,
    CatalogSearchResponseSchema,
    VaultResponseSchema,
    VaultSaveSchema,
    VaultSongSchema,
)
from db.queries.vault import (
    get_vault_songs,
    remove_song_from_vault,
    save_song_to_vault,
    save_spotify_track_to_vault,
    search_catalog,
    serialize_song,
    serialize_vault_song,
)
from db.session import SessionLocal


vault_bp = Blueprint(
    "vault",
    __name__,
    description="User vault management endpoints",
)


def database_error(db):
    db.rollback()
    current_app.logger.exception("Vault database operation failed")
    abort(
        503,
        message="MusicVault database temporarily unavailable",
    )


@vault_bp.route("/vault")
class VaultResource(MethodView):
    decorators = [login_required]

    @vault_bp.response(200, VaultResponseSchema)
    @vault_bp.alt_response(401, description="Not logged in")
    @vault_bp.alt_response(
        503, description="Database temporarily unavailable"
    )
    def get(self):
        """Retrieve the authenticated user's vault."""

        with SessionLocal() as db:
            try:
                preferences = get_vault_songs(
                    db, g.current_user.id
                )

                return {
                    "items": [
                        serialize_vault_song(preference)
                        for preference in preferences
                    ]
                }

            except SQLAlchemyError:
                database_error(db)


    @vault_bp.arguments(VaultSaveSchema)
    @vault_bp.response(200, VaultSongSchema)
    @vault_bp.alt_response(401, description="Not logged in")
    @vault_bp.alt_response(404, description="Song not found")
    @vault_bp.alt_response(
        503, description="Database temporarily unavailable"
    )
    def post(self, payload):
        """Save a local or Spotify song to the user's vault."""

        with SessionLocal() as db:
            try:
                if "track" in payload:
                    preference = save_spotify_track_to_vault(
                        db,
                        g.current_user.id,
                        payload["track"],
                    )
                else:
                    preference = save_song_to_vault(
                        db,
                        g.current_user.id,
                        payload["song_id"],
                    )

                if preference is None:
                    abort(404, message="Song not found")

                return serialize_vault_song(preference)

            except SQLAlchemyError:
                database_error(db)



@vault_bp.route("/vault/<uuid:song_id>")
class VaultSongResource(MethodView):
    decorators = [login_required]

    @vault_bp.response(204)
    @vault_bp.alt_response(401, description="Not logged in")
    @vault_bp.alt_response(404, description="Saved song not found")
    @vault_bp.alt_response(
        503, description="Database temporarily unavailable"
    )
    def delete(self, song_id):
        """Remove a song from the authenticated user's vault."""

        with SessionLocal() as db:
            try:
                removed = remove_song_from_vault(
                    db,
                    g.current_user.id,
                    song_id,
                )

                if not removed:
                    abort(404, message="Saved song not found")

                return None

            except SQLAlchemyError:
                database_error(db)


@vault_bp.route("/songs/search")
class CatalogSearchResource(MethodView):
    decorators = [login_required]

    @vault_bp.arguments(
        CatalogSearchQuerySchema,
        location="query",
    )
    @vault_bp.response(200, CatalogSearchResponseSchema)
    @vault_bp.alt_response(401, description="Not logged in")
    @vault_bp.alt_response(
        503, description="Database temporarily unavailable"
    )
    def get(self, args):
        """Search the local music catalog without Spotify."""

        query = args["q"].strip()

        if not query:
            abort(422, message="Enter a song or artist name")

        with SessionLocal() as db:
            try:
                songs = search_catalog(
                    db,
                    query,
                    args["limit"],
                )

                return {
                    "items": [
                        serialize_song(song)
                        for song in songs
                    ]
                }

            except SQLAlchemyError:
                database_error(db)
