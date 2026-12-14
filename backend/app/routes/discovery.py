"""Graph-based Discovery Engine and Swipe API endpoints."""

import uuid
from typing import ClassVar

import requests
from flask import current_app, g
from flask.views import MethodView
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from app.auth import login_required
from app.schemas.discovery import (
    DiscoveryQuerySchema,
    DiscoveryResponseSchema,
    PreviewResponseSchema,
)
from app.services.discovery import generate_discovery
from app.services.preview import (
    PreviewUnavailable,
    resolve_preview,
)
from crawler.pacing import TokenBucket
from crawler.providers.deezer import DeezerClient, DeezerError
from crawler.runtime import deezer_rps
from db.session import SessionLocal
from models.song import Song

discovery_bp = Blueprint(
    "discovery",
    __name__,
    description="Graph-based personalized music discovery",
)

# Shared rate limiter for on-demand preview requests.
_preview_limiter = TokenBucket(deezer_rps())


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
# 3. On-Demand Audio Preview Endpoint
# =========================================================


@discovery_bp.route("/songs/<uuid:song_id>/preview")
class PreviewResource(MethodView):

    decorators: ClassVar[list] = [login_required]

    @discovery_bp.response(
        200,
        PreviewResponseSchema,
    )
    @discovery_bp.alt_response(
        401,
        description="Not logged in",
    )
    @discovery_bp.alt_response(
        404,
        description="Song or audio preview unavailable",
    )
    @discovery_bp.alt_response(
        503,
        description="Preview service temporarily unavailable",
    )
    def get(self, song_id):
        """Return a current audio preview for a song."""

        with SessionLocal() as db:
            try:
                song = db.get(Song, song_id)

                if song is None:
                    abort(404, message="Song not found")

                with requests.Session() as session:
                    client = DeezerClient(
                        limiter=_preview_limiter,
                        session=session,
                    )

                    preview_url = resolve_preview(
                        db=db,
                        song=song,
                        client=client,
                    )

                return {
                    "song_id": song_id,
                    "preview_url": preview_url,
                }

            except PreviewUnavailable:
                abort(404, message="Audio preview unavailable")

            except DeezerError:
                current_app.logger.warning(
                    "Deezer preview retrieval failed for song %s",
                    song_id,
                )

                abort(
                    503,
                    message="Audio preview temporarily unavailable",
                )

            except SQLAlchemyError:
                db.rollback()

                current_app.logger.exception("Failed to resolve audio preview")

                abort(
                    503,
                    message="MusicVault database temporarily unavailable",
                )
