"""Enrich the MusicVault artist catalog using MusicBrainz.

Usage:
    python -m crawler.enrichment --limit 30
    python -m crawler.enrichment --limit 100
    python -m crawler.enrichment --limit 30 --dry-run
"""

from __future__ import annotations

import argparse

from datetime import datetime, timezone

import requests

from sqlalchemy import case, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from crawler.providers.musicbrainz import (
    ArtistMetadata,
    MusicBrainzClient,
    MusicBrainzError,
)

from db.session import SessionLocal

from models.artist import Artist, ArtistTag, SongArtist
from models.user_preference import UserPreference

PROVIDER = "musicbrainz"

DEFAULT_LIMIT = 30

MAX_GENRES = 8
MAX_TAGS = 5


# =========================================================
# 1. Select Artists for Enrichment
# =========================================================


def get_target_artists(db, limit: int) -> list:
    """Prioritize positively rated artists and catalog artists."""

    artists = Artist.__table__
    credits = SongArtist.__table__
    preferences = UserPreference.__table__
    tags = ArtistTag.__table__

    preferred = exists(
        select(1)
        .select_from(
            credits.join(
                preferences,
                preferences.c.song_id == credits.c.song_id,
            )
        )
        .where(
            credits.c.artist_id == artists.c.id,
            preferences.c.preference_type.in_(("liked", "saved")),
        )
    )

    has_songs = exists(
        select(1).select_from(credits).where(credits.c.artist_id == artists.c.id)
    )

    has_tags = exists(
        select(1)
        .select_from(tags)
        .where(
            tags.c.artist_id == artists.c.id,
            tags.c.provider == PROVIDER,
        )
    )

    priority = case(
        (preferred, 0),
        (has_songs, 1),
        else_=2,
    )

    query = (
        select(
            artists.c.id,
            artists.c.name,
            artists.c.mbid,
            artists.c.genres,
            artists.c.genres_source,
        )
        .where(
            has_songs,
            ~has_tags,
            or_(
                artists.c.genres_source.is_(None),
                artists.c.genres_source != PROVIDER,
            ),
        )
        .order_by(
            priority,
            artists.c.fans.desc().nulls_last(),
            artists.c.name,
            artists.c.id,
        )
        .limit(limit)
    )

    return list(db.execute(query).mappings().all())


# =========================================================
# 2. Verify MusicBrainz Identity Ownership
# =========================================================


def mbid_available(db, artist_id, mbid: str) -> bool:
    """Prevent duplicate MusicBrainz IDs in the artist catalog."""

    artists = Artist.__table__

    existing = db.execute(
        select(artists.c.id).where(
            artists.c.mbid == mbid,
            artists.c.id != artist_id,
        )
    ).first()

    return existing is None


# =========================================================
# 3. Persist Genre and Tag Metadata
# =========================================================


def save_metadata(
    db,
    artist,
    metadata: ArtistMetadata,
) -> tuple[int, int]:
    """Store real genres and musical tags for an artist."""

    artists = Artist.__table__
    tags = ArtistTag.__table__

    if not mbid_available(
        db,
        artist["id"],
        metadata.mbid,
    ):
        raise ValueError("MusicBrainz ID belongs to another artist record")

    genres = list(metadata.genres)[:MAX_GENRES]

    # Use recognized genres as musical tags.
    # General community labels such as decades or
    # listener-created descriptions are not imported.
    musical_tags = list(metadata.genres.items())[:MAX_TAGS]

    values = {
        "mbid": metadata.mbid,
    }

    # Preserve existing non-MusicBrainz genre metadata.
    if not artist["genres"] or artist["genres_source"] == PROVIDER:
        values.update(
            {
                "genres": genres,
                "genres_source": PROVIDER,
                "genres_fetched_at": datetime.now(timezone.utc),
            }
        )

    db.execute(update(artists).where(artists.c.id == artist["id"]).values(**values))

    if musical_tags:

        highest_count = max(count for _, count in musical_tags)

        for tag, count in musical_tags:

            weight = count / highest_count

            statement = insert(tags).values(
                artist_id=artist["id"],
                tag=tag,
                provider=PROVIDER,
                weight=weight,
            )

            statement = statement.on_conflict_do_update(
                index_elements=[
                    tags.c.artist_id,
                    tags.c.tag,
                    tags.c.provider,
                ],
                set_={
                    "weight": weight,
                },
            )

            db.execute(statement)

    return len(genres), len(musical_tags)


# =========================================================
# 4. Artist Enrichment Workflow
# =========================================================


def enrich_catalog(
    limit: int,
    dry_run: bool = False,
) -> None:
    """Retrieve and persist metadata for catalog artists."""

    enriched = 0
    skipped = 0
    failed = 0

    with SessionLocal() as db:
        artists = get_target_artists(db, limit)

    print(f"Selected {len(artists)} artists for enrichment")

    if dry_run:
        print("Dry-run mode: no database changes")

    with requests.Session() as session:

        client = MusicBrainzClient(session)

        for index, artist in enumerate(artists, start=1):

            name = artist["name"]

            print(
                f"[{index}/{len(artists)}] {name}",
                flush=True,
            )

            try:

                metadata = client.get_artist(
                    name,
                    artist["mbid"],
                )

                if metadata is None:
                    print("  Skipped: no unambiguous match")
                    skipped += 1
                    continue

                if not metadata.genres:
                    print("  Skipped: no recognized genres")
                    skipped += 1
                    continue

                if dry_run:

                    print("  Genres: " + ", ".join(list(metadata.genres)[:MAX_GENRES]))

                    enriched += 1
                    continue

                with SessionLocal() as db:

                    genre_count, tag_count = save_metadata(
                        db,
                        artist,
                        metadata,
                    )

                    db.commit()

                enriched += 1

                print(f"  Saved {genre_count} genres " f"and {tag_count} musical tags")

            except MusicBrainzError as exc:

                failed += 1

                print(f"  Provider error: {exc}")
                print("  Stopping to avoid repeated requests")

                break

            except Exception as exc:

                failed += 1

                print("  Enrichment failed: " f"{type(exc).__name__}")

                print("  Stopping enrichment")

                raise

    print("\nEnrichment complete")

    print(f"Enriched: {enriched}")
    print(f"Skipped:  {skipped}")
    print(f"Failed:   {failed}")


# =========================================================
# 5. Command-Line Entry Point
# =========================================================


def main() -> None:

    parser = argparse.ArgumentParser(
        description=("Enrich MusicVault artists using MusicBrainz")
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help="Maximum number of artists to process",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Retrieve metadata without modifying PostgreSQL",
    )

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be greater than zero")

    enrich_catalog(
        limit=args.limit,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
