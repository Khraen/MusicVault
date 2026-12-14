"""Database-backed graph-based music discovery service."""

from __future__ import annotations

import uuid

from collections import Counter
from dataclasses import dataclass, replace

from sqlalchemy.orm import Session

from app.services.deck_ranking import (
    CatalogArtist,
    CatalogTrack,
    DeckItem,
    rank_deck,
)

from app.services.graph_walk import (
    ALGORITHM_VERSION,
    Edge,
    UserSeeds,
    build_graph,
)

from app.services.similarity import TrackFeatures

from db.queries.discovery import (
    DiscoveryInputs,
    get_discovery_inputs,
)

from models.artist import Artist
from models.song import Song

# =========================================================
# 1. Discovery Result Container
# =========================================================


@dataclass(frozen=True)
class DiscoveryResult:
    """Personalized discovery results and associated metadata."""

    algorithm_version: str
    items: list[DeckItem]
    songs: dict[str, Song]
    artists: dict[str, Artist]


# =========================================================
# 2. Track Feature Construction
# =========================================================


def build_track_features(song: Song) -> TrackFeatures:
    """Convert a database song into similarity-scoring features."""

    artist_ids = frozenset(str(credit.artist_id) for credit in song.artist_credits)

    genres = frozenset(
        genre.lower()
        for credit in song.artist_credits
        for genre in (credit.artist.genres or [])
    )

    return TrackFeatures(
        track_id=str(song.id),
        artists=artist_ids,
        genres=genres,
        audio=dict(song.audio_features or {}),
    )


# =========================================================
# 3. Artist Graph Construction
# =========================================================


def build_edges(inputs: DiscoveryInputs) -> list[Edge]:
    """Convert stored artist relationships into graph edges.

    Deezer related-artist relationships are traversable in
    both directions so artists with incoming relationships
    can also initiate personalized discovery.

    Original provider relationships remain unchanged in
    the database.
    """

    edges = []

    for relationship in inputs.edges:

        source = str(relationship.src_artist_id)
        target = str(relationship.dst_artist_id)

        if source == target:
            continue

        edges.append(
            Edge(
                source,
                target,
                relationship.provider,
                relationship.weight,
            )
        )

        # Deezer similarity relationships can be explored
        # from either connected artist.
        if relationship.provider == "deezer_related":

            edges.append(
                Edge(
                    target,
                    source,
                    relationship.provider,
                    relationship.weight,
                )
            )

    return edges


def build_catalog_artists(
    inputs: DiscoveryInputs,
) -> list[CatalogArtist]:
    """Construct artist metadata used by the deck ranker."""

    top_tags = {}

    for tag in inputs.tags:
        top_tags.setdefault(
            str(tag.artist_id),
            tag.tag,
        )

    return [
        CatalogArtist(
            artist_id=str(artist.id),
            fans=artist.fans,
            top_tag=top_tags.get(str(artist.id)),
        )
        for artist in inputs.artists
    ]


# =========================================================
# 4. Candidate Track Construction
# =========================================================


def build_catalog_tracks(
    songs: list[Song],
) -> list[CatalogTrack]:
    """Convert database songs into graph ranking candidates."""

    tracks = []

    for song in songs:
        if not song.artist_credits:
            continue

        primary_artist = min(
            song.artist_credits,
            key=lambda credit: credit.position,
        )

        tracks.append(
            CatalogTrack(
                artist_id=str(primary_artist.artist_id),
                features=build_track_features(song),
            )
        )

    return tracks


# =========================================================
# 5. Personalized User Seeds
# =========================================================


def build_user_seeds(
    inputs: DiscoveryInputs,
) -> UserSeeds:
    """Construct personalized graph inputs from stored user data."""

    saved_artists = set()
    liked_artists = set()
    disliked_artists = Counter()
    top_track_artists = []

    excluded_song_ids = {
        preference.song_id
        for preference in inputs.preferences
        if preference.preference_type in ("disliked", "skipped")
    }

    for preference in inputs.preferences:

        artist_ids = {
            str(credit.artist_id) for credit in preference.song.artist_credits
        }

        if preference.preference_type == "saved":
            saved_artists.update(artist_ids)

        elif preference.preference_type == "liked":
            liked_artists.update(artist_ids)

            # Liked artists must also contribute starting
            # mass to personalized graph traversal.
            saved_artists.update(artist_ids)

        elif preference.preference_type == "disliked":
            disliked_artists.update(artist_ids)

    for entry in inputs.top_songs:

        if entry.song_id in excluded_song_ids:
            continue

        if not entry.song.artist_credits:
            continue

        primary_artist = min(
            entry.song.artist_credits,
            key=lambda credit: credit.position,
        )

        top_track_artists.append(str(primary_artist.artist_id))

    return UserSeeds(
        saved_artists=frozenset(saved_artists),
        top_track_artists=tuple(top_track_artists),
        liked_artists=frozenset(liked_artists),
        dislikes=dict(disliked_artists),
    )


# =========================================================
# 6. Excluded Songs
# =========================================================


def build_exclusions(
    inputs: DiscoveryInputs,
) -> set[str]:
    """Identify songs that must not appear in recommendations."""

    excluded = {
        str(preference.song_id)
        for preference in inputs.preferences
        if preference.preference_type in ("disliked", "skipped")
    }

    excluded.update(str(song.id) for song in inputs.recommendations.seeds)

    return excluded


# =========================================================
# 7. Optional Artist Exploration
# =========================================================


def apply_artist_seed(
    seeds: UserSeeds,
    seed: str | None,
    artists: dict[str, Artist],
) -> UserSeeds:
    """Focus discovery on an explicitly selected artist."""

    if seed is None:
        return seeds

    prefix = "artist:"

    if not seed.startswith(prefix):
        raise ValueError("seed must use the artist:<uuid> format")

    try:
        artist_id = str(uuid.UUID(seed[len(prefix) :]))

    except ValueError as exc:
        raise ValueError("Invalid seed artist ID") from exc

    if artist_id not in artists:
        raise ValueError("Seed artist not found")

    # Focus graph traversal on the selected artist while
    # preserving the user's positive and negative feedback.
    return replace(
        seeds,
        saved_artists=frozenset({artist_id}),
        top_track_artists=(),
        liked_artists=(seeds.liked_artists | seeds.saved_artists),
    )


# =========================================================
# 8. Discovery Engine
# =========================================================


def generate_discovery(
    db: Session,
    user_id: uuid.UUID,
    limit: int = 20,
    time_range: str = "medium_term",
    exclude: set[str] | None = None,
    seed: str | None = None,
) -> DiscoveryResult:
    """Generate personalized graph-based song recommendations."""

    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")

    inputs = get_discovery_inputs(
        db,
        user_id,
        time_range,
    )

    artists = {str(artist.id): artist for artist in inputs.artists}

    edges = build_edges(inputs)
    graph = build_graph(edges)

    seeds = build_user_seeds(inputs)

    seeds = apply_artist_seed(
        seeds,
        seed,
        artists,
    )

    catalog_artists = build_catalog_artists(inputs)

    catalog_tracks = build_catalog_tracks(inputs.recommendations.candidates)

    seed_features = [
        build_track_features(song) for song in inputs.recommendations.seeds
    ]

    exclusions = build_exclusions(inputs)

    if exclude:
        exclusions.update(exclude)

    items = rank_deck(
        graph=graph,
        seeds=seeds,
        seed_features=seed_features,
        artists=catalog_artists,
        tracks=catalog_tracks,
        limit=limit,
        exclude=exclusions,
    )

    songs = {str(song.id): song for song in inputs.recommendations.candidates}

    return DiscoveryResult(
        algorithm_version=ALGORITHM_VERSION,
        items=items,
        songs=songs,
        artists=artists,
    )
