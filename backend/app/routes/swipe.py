from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from app.auth import login_required
from app.schemas.swipe import SwipeRequestSchema, SwipeResponseSchema
from db.queries.swipes import record_swipe
from db.session import SessionLocal
from models.song import Song

swipe_bp = Blueprint(
    "swipe",
    __name__,
    description="Swipe deck endpoints",
)


@swipe_bp.route("/swipe")
class SwipeResource(MethodView):
    decorators = [login_required]

    @swipe_bp.arguments(SwipeRequestSchema)
    @swipe_bp.response(200, SwipeResponseSchema)
    @swipe_bp.alt_response(401, description="Not logged in")
    @swipe_bp.alt_response(404, description="Song not found")
    @swipe_bp.alt_response(503, description="Database temporarily unavailable")
    def post(self, payload):
        with SessionLocal() as db:
            try:
                if db.get(Song, payload["song_id"]) is None:
                    abort(404)

                preference = record_swipe(
                    db,
                    g.current_user.id,
                    payload["song_id"],
                    payload["action"],
                    deck_position=payload["deck_position"],
                )
                result = {
                    "song_id": preference.song_id,
                    "preference_type": preference.preference_type,
                }
            except SQLAlchemyError:
                db.rollback()
                current_app.logger.exception("Failed to record swipe")
                abort(503, message="MusicVault database temporarily unavailable")

        return result
