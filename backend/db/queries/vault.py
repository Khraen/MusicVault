
from __future__ import annotations

import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload
from db.queries.top_songs import upsert_spotify_song

from models.song import Song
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


def serialize_song(song: Song) -> dict:
    """Convert a catalog song into an API response."""

    return {
        "song_id": str(song.id),
        "spotify_id": song.spotify_track_id,
        "title": song.title,
        "artist": song.artist_name,
        "album": song.album_name,
        "album_image_url": song.album_image_url,
    }


def serialize_vault_song(
    preference: UserPreference,
) -> dict:
    """Convert a preference into a vault song response."""

    return {
        **serialize_song(preference.song),
        "preference_type": preference.preference_type,
    }


def search_catalog(
    db: Session,
    query: str,
    limit: int = 30,
) -> list[Song]:
    """Search locally stored songs by title or artist."""

    statement = (
        select(Song)
        .where(
            or_(
                Song.title.icontains(query, autoescape=True),
                Song.artist_name.icontains(
                    query, autoescape=True
                ),
            )
        )
        .order_by(Song.title, Song.id)
        .limit(limit)
    )

    return list(db.scalars(statement))


def save_song_to_vault(
    db: Session,
    user_id: uuid.UUID,
    song_id: uuid.UUID,
) -> UserPreference | None:
    """Save a catalog song without duplicating positive preferences."""

    if db.get(Song, song_id) is None:
        return None

    statement = insert(UserPreference).values(
        user_id=user_id,
        song_id=song_id,
        preference_type="saved",
    )

    statement = statement.on_conflict_do_update(
        constraint="uq_user_preferences_user_song",
        set_={
            "preference_type": "saved",
            "rating": None,
            "updated_at": func.now(),
        },
        where=UserPreference.preference_type.not_in(
            VAULT_PREFERENCE_TYPES
        ),
    )

    db.execute(statement)
    db.commit()

    return db.scalar(
        select(UserPreference)
        .options(joinedload(UserPreference.song))
        .where(
            UserPreference.user_id == user_id,
            UserPreference.song_id == song_id,
        )
        .execution_options(populate_existing=True)
    )


def remove_song_from_vault(
    db: Session,
    user_id: uuid.UUID,
    song_id: uuid.UUID,
) -> bool:
    """Remove a liked or saved song from the user's vault."""

    statement = delete(UserPreference).where(
        UserPreference.user_id == user_id,
        UserPreference.song_id == song_id,
        UserPreference.preference_type.in_(
            VAULT_PREFERENCE_TYPES
        ),
    )

    result = db.execute(statement)
    db.commit()

    return result.rowcount > 0



def save_spotify_track_to_vault(
    db: Session,
    user_id: uuid.UUID,
    track: dict,
) -> UserPreference | None:
    """Import a Spotify track and save it to the user's vault."""

    song = upsert_spotify_song(db, track)

    # Ensure the song has an internal database UUID.
    db.flush()

    return save_song_to_vault(
        db,
        user_id,
        song.id,
    )
