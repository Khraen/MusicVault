from __future__ import annotations

import argparse
import logging
import time

import requests
from sqlalchemy import exists, select

from crawler.artist_expansion import expand_artist_identity
from crawler.enrichment import save_metadata
from crawler.providers.musicbrainz import (
    MusicBrainzClient,
    MusicBrainzError,
)
from db.session import SessionLocal
from models.artist import Artist, ArtistTag, SongArtist
from models.user_preference import UserPreference

PROVIDER = "musicbrainz"

DEFAULT_POLL_INTERVAL = 30
RETRY_INTERVAL = 300
UNMATCHED_RETRY_INTERVAL = 3600
PROVIDER_BACKOFF = 60

log = logging.getLogger("crawler.metadata_worker")


def positive_preference_exists():
    artists = Artist.__table__
    credits = SongArtist.__table__
    preferences = UserPreference.__table__

    return exists(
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


def get_pending_artists():
    artists = Artist.__table__
    tags = ArtistTag.__table__

    has_tags = exists(
        select(1)
        .select_from(tags)
        .where(
            tags.c.artist_id == artists.c.id,
            tags.c.provider == PROVIDER,
        )
    )

    statement = (
        select(
            artists.c.id,
            artists.c.name,
            artists.c.mbid,
            artists.c.genres,
            artists.c.genres_source,
        )
        .where(
            positive_preference_exists(),
            ~has_tags,
        )
        .order_by(
            artists.c.name,
            artists.c.id,
        )
    )

    with SessionLocal() as db:
        return list(db.execute(statement).mappings().all())


def get_pending_expansions():
    artists = Artist.__table__

    statement = (
        select(
            artists.c.id,
            artists.c.name,
            artists.c.mbid,
            artists.c.spotify_artist_id,
        )
        .where(
            positive_preference_exists(),
            artists.c.mbid.is_not(None),
            artists.c.spotify_artist_id.is_not(None),
            artists.c.last_expanded_at.is_(None),
        )
        .order_by(
            artists.c.name,
            artists.c.id,
        )
    )

    with SessionLocal() as db:
        return list(db.execute(statement).mappings().all())


def enrich_artist(client, artist) -> bool:
    metadata = client.get_artist(
        artist["name"],
        artist["mbid"],
    )

    if metadata is None:
        log.info(
            "No unambiguous match for %s",
            artist["name"],
        )
        return False

    if not metadata.genres:
        log.info(
            "No recognized genres for %s",
            artist["name"],
        )
        return False

    with SessionLocal() as db:
        genre_count, tag_count = save_metadata(
            db,
            artist,
            metadata,
        )

        db.commit()

    log.info(
        "Enriched %s: %s genres, %s musical tags",
        artist["name"],
        genre_count,
        tag_count,
    )

    return True


def process_artists(
    client,
    artists,
    handler,
    retry_after,
    task,
):
    for artist in artists:
        key = (task, artist["id"])

        if time.monotonic() < retry_after.get(key, 0):
            continue

        try:
            success = handler(client, artist)

            retry_after[key] = time.monotonic() + (
                RETRY_INTERVAL if success else UNMATCHED_RETRY_INTERVAL
            )

        except MusicBrainzError as exc:
            log.warning(
                "MusicBrainz request failed for %s: %s",
                artist["name"],
                exc,
            )

            retry_after[key] = time.monotonic() + RETRY_INTERVAL

            time.sleep(PROVIDER_BACKOFF)
            return False

        except Exception:
            log.exception(
                "%s failed for %s",
                task,
                artist["name"],
            )

            retry_after[key] = time.monotonic() + RETRY_INTERVAL

    return True


def run_worker(poll_interval: int) -> None:
    retry_after = {}

    log.info("MusicBrainz metadata and expansion worker started")

    with requests.Session() as session:
        client = MusicBrainzClient(session)

        while True:
            try:
                pending = get_pending_artists()

                log.info(
                    "%s artists awaiting enrichment",
                    len(pending),
                )

                healthy = process_artists(
                    client,
                    pending,
                    enrich_artist,
                    retry_after,
                    "metadata",
                )

                if healthy:
                    expansions = get_pending_expansions()

                    log.info(
                        "%s artists awaiting expansion",
                        len(expansions),
                    )

                    process_artists(
                        client,
                        expansions,
                        expand_artist_identity,
                        retry_after,
                        "expansion",
                    )

                time.sleep(poll_interval)

            except KeyboardInterrupt:
                log.info("Metadata worker stopped")
                return

            except Exception:
                log.exception("Worker polling failed")
                time.sleep(RETRY_INTERVAL)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=("Automatically enrich and expand " "MusicVault artists")
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_POLL_INTERVAL,
    )

    args = parser.parse_args()

    if args.interval < 1:
        parser.error("--interval must be greater than zero")

    logging.basicConfig(
        level=logging.INFO,
        format=("%(asctime)s %(levelname)s " "%(name)s %(message)s"),
    )

    run_worker(args.interval)


if __name__ == "__main__":
    main()
