
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from models.user_preference import UserPreference


VAULT_PREFERENCE_TYPES = ("liked", "saved")


def get_vault_songs(
    db: Session,
    user_id: uuid.UUID,
) -> list[UserPreference]:
    """Retrieve songs belonging to the user's personal vault."""

    statement = (
        select(UserPreference)
        .options(joinedload(UserPreference.song))
        .where(
            UserPreference.user_id == user_id,
            UserPreference.preference_type.in_(
                VAULT_PREFERENCE_TYPES
            ),
        )
        .order_by(
            UserPreference.created_at.desc(),
            UserPreference.id,
        )
    )

    return list(db.scalars(statement))


def serialize_vault_song(
    preference: UserPreference,
) -> dict:
    """Convert a saved preference into a vault song response."""

    song = preference.song

    return {
        "song_id": str(song.id),
        "spotify_id": song.spotify_track_id,
        "title": song.title,
        "artist": song.artist_name,
        "album": song.album_name,
        "album_image_url": song.album_image_url,
        "preference_type": preference.preference_type,
    }
