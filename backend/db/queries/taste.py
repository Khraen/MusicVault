"""Database queries for personalized Taste Graph construction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select, union
from sqlalchemy.orm import Session, selectinload

from models.artist import Artist, ArtistEdge, ArtistTag, SongArtist
from models.song import Song
from models.user_preference import UserPreference
from models.user_top_song import TIME_RANGES, UserTopSong

POSITIVE_PREFERENCES = ("liked", "saved")
EXCLUDED_PREFERENCES = ("disliked", "skipped")
DEFAULT_TIME_RANGE = "medium_term"


@dataclass(frozen=True)
class TasteGraphInputs:
    """Database records required to construct one user's taste graph."""

    seed_artist_ids: set[uuid.UUID]
    artists: list[Artist]
    edges: list[ArtistEdge]
    tags: list[ArtistTag]
    songs: list[Song]


def get_taste_graph_inputs(
    db: Session,
    user_id: uuid.UUID,
    time_range: str = DEFAULT_TIME_RANGE,
) -> TasteGraphInputs:
    """Retrieve personalized artists, relationships, tags and songs.

    Established artists are derived from liked/saved songs and ranked
    listening history. Disliked and skipped songs are excluded from
    positive seeds.

    Related artists are retrieved through stored similarity edges but
    are not treated as established profile artists.
    """

    if time_range not in TIME_RANGES:
        raise ValueError(
            f"time_range must be one of {', '.join(TIME_RANGES)} "
            f"(got {time_range!r})"
        )

    # 1. Identify positive preference and listening-history songs.
    preferred_songs = select(UserPreference.song_id).where(
        UserPreference.user_id == user_id,
        UserPreference.preference_type.in_(POSITIVE_PREFERENCES),
    )

    top_songs = select(UserTopSong.song_id).where(
        UserTopSong.user_id == user_id,
        UserTopSong.time_range == time_range,
    )

    positive_song_ids = union(
        preferred_songs,
        top_songs,
    ).subquery()

    # 2. Exclude songs explicitly disliked or skipped.
    excluded_song_ids = select(UserPreference.song_id).where(
        UserPreference.user_id == user_id,
        UserPreference.preference_type.in_(EXCLUDED_PREFERENCES),
    )

    seed_song_ids = select(positive_song_ids.c.song_id).where(
        positive_song_ids.c.song_id.not_in(excluded_song_ids)
    )

    # 3. Identify established artists from credited seed songs.
    seed_artist_ids = set(
        db.scalars(
            select(SongArtist.artist_id)
            .where(SongArtist.song_id.in_(seed_song_ids))
            .distinct()
        ).all()
    )

    if not seed_artist_ids:
        return TasteGraphInputs(
            seed_artist_ids=set(),
            artists=[],
            edges=[],
            tags=[],
            songs=[],
        )

    # 4. Retrieve similarity relationships touching established artists.
    edges = list(
        db.scalars(
            select(ArtistEdge)
            .where(
                (ArtistEdge.src_artist_id.in_(seed_artist_ids))
                | (ArtistEdge.dst_artist_id.in_(seed_artist_ids))
            )
            .order_by(
                ArtistEdge.src_artist_id,
                ArtistEdge.dst_artist_id,
                ArtistEdge.provider,
            )
        ).all()
    )

    # 5. Include established artists and their graph neighbors.
    graph_artist_ids = set(seed_artist_ids)

    for edge in edges:
        graph_artist_ids.add(edge.src_artist_id)
        graph_artist_ids.add(edge.dst_artist_id)

    artists = list(
        db.scalars(
            select(Artist).where(Artist.id.in_(graph_artist_ids)).order_by(Artist.id)
        ).all()
    )

    # 6. Retrieve tags belonging to established artists.
    tags = list(
        db.scalars(
            select(ArtistTag)
            .where(ArtistTag.artist_id.in_(seed_artist_ids))
            .order_by(
                ArtistTag.artist_id,
                ArtistTag.tag,
                ArtistTag.provider,
            )
        ).all()
    )

    # 7. Retrieve songs credited to established artists.
    songs = list(
        db.scalars(
            select(Song)
            .join(SongArtist, SongArtist.song_id == Song.id)
            .where(SongArtist.artist_id.in_(seed_artist_ids))
            .options(selectinload(Song.artist_credits).selectinload(SongArtist.artist))
            .order_by(Song.id)
            .distinct()
        ).all()
    )

    return TasteGraphInputs(
        seed_artist_ids=seed_artist_ids,
        artists=artists,
        edges=edges,
        tags=tags,
        songs=songs,
    )
