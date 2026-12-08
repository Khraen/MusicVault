"""Graph-based Discovery Engine and Swipe API endpoints."""

import uuid
from typing import ClassVar

from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth import login_required
from app.schemas.discovery import (
    DiscoveryQuerySchema,
    DiscoveryResponseSchema,
    SwipeRequestSchema,
    SwipeResponseSchema,
)
from app.services.discovery import generate_discovery
from db.queries.preferences import set_preference
from db.session import SessionLocal

discovery_bp = Blueprint(
    "discovery",
    __name__,
    description="Graph-based personalized music discovery",
)


# =========================================================
# 1. Request Parameter Processing
# =========================================================


def parse_exclusions(value: str) -> set[str]:
    """Convert comma-separated song UUIDs into an exclusion set."""

    excluded = set()

    for entry in value.split(","):
        entry = entry.strip()

        if not entry:
            continue

        try:
            excluded.add(str(uuid.UUID(entry)))

        except ValueError:
            raise ValueError("Invalid song ID in exclude parameter")

    return excluded


# =========================================================
# 2. Personalized Discovery Endpoint
# =========================================================


@discovery_bp.route("/swipe/deck")
class DiscoveryResource(MethodView):

    decorators: ClassVar[list] = [login_required]

    @discovery_bp.arguments(
        DiscoveryQuerySchema,
        location="query",
    )
    @discovery_bp.response(
        200,
        DiscoveryResponseSchema,
    )
    @discovery_bp.alt_response(
        400,
        description="Invalid discovery parameters",
    )
    @discovery_bp.alt_response(
        401,
        description="Not logged in",
    )
    @discovery_bp.alt_response(
        503,
        description="MusicVault database temporarily unavailable",
    )
    def get(self, query):
        """Return a personalized graph-based discovery deck."""

        try:
            exclusions = parse_exclusions(query["exclude"])

        except ValueError as exc:
            abort(400, message=str(exc))

        with SessionLocal() as db:

            try:
                result = generate_discovery(
                    db=db,
                    user_id=g.current_user.id,
                    limit=query["limit"],
                    exclude=exclusions,
                    seed=query["seed"],
                )

                items = []

                for recommendation in result.items:

                    song = result.songs[recommendation.track_id]

                    path = [
                        result.artists[artist_id].name
                        for artist_id in recommendation.reason_path
                    ]

                    if path:
                        reason_text = "Connected through " + " -> ".join(path)
                    else:
                        reason_text = "Discover a lesser-known artist"

                    items.append(
                        {
                            "song": {
                                "id": song.id,
                                "title": song.title,
                                "artist": song.artist_name,
                                "album": song.album_name or "",
                                "album_image_url": (song.album_image_url),
                                "preview_url": song.preview_url,
                                "spotify_url": song.spotify_url,
                            },
                            "reason": {
                                "text": reason_text,
                                "path": path,
                            },
                            "score": recommendation.score,
                            "components": dict(recommendation.components),
                        }
                    )

            except ValueError as exc:
                abort(400, message=str(exc))

            except SQLAlchemyError:
                db.rollback()

                current_app.logger.exception("Failed to generate discovery deck")

                abort(
                    503,
                    message=("MusicVault database temporarily unavailable"),
                )

        return {
            "items": items,
            "algorithm_version": result.algorithm_version,
        }


# =========================================================
# 3. Record Swipe Decisions
# =========================================================


SWIPE_PREFERENCE_TYPES = {
    "keep": "liked",
    "pass": "disliked",
    "skip": "skipped",
}


@discovery_bp.route("/swipe")
class SwipeResource(MethodView):

    decorators: ClassVar[list] = [login_required]

    @discovery_bp.arguments(
        SwipeRequestSchema,
    )
    @discovery_bp.response(
        200,
        SwipeResponseSchema,
    )
    @discovery_bp.alt_response(
        400,
        description="Invalid swipe decision",
    )
    @discovery_bp.alt_response(
        401,
        description="Not logged in",
    )
    @discovery_bp.alt_response(
        404,
        description="Song not found",
    )
    @discovery_bp.alt_response(
        503,
        description="MusicVault database temporarily unavailable",
    )
    def post(self, data):
        """Persist an authenticated user's swipe decision."""

        preference_type = SWIPE_PREFERENCE_TYPES[data["action"]]

        with SessionLocal() as db:
            try:
                preference = set_preference(
                    db=db,
                    user_id=g.current_user.id,
                    song_id=data["song_id"],
                    preference_type=preference_type,
                )

            except IntegrityError:
                abort(
                    404,
                    message="Song not found.",
                )

            except ValueError as exc:
                abort(
                    400,
                    message=str(exc),
                )

            except SQLAlchemyError:
                db.rollback()

                current_app.logger.exception("Failed to save swipe preference")

                abort(
                    503,
                    message=("MusicVault database temporarily unavailable"),
                )

        return {
            "song_id": preference.song_id,
            "preference_type": preference.preference_type,
        }
