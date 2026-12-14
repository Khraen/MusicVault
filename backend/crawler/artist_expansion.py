from __future__ import annotations

import logging
from datetime import timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from crawler.jobs import KIND_EXPAND_ARTIST, LANE_DEEZER
from db.queries import crawl_jobs
from db.session import SessionLocal
from models.artist import ArtistExternalId

log = logging.getLogger("crawler.artist_expansion")


def get_provider_ids(metadata: dict) -> dict[str, set[str]]:
    """Extract supported artist identities from MusicBrainz links."""

    identities = {
        "spotify": set(),
        "deezer": set(),
    }

    for relation in metadata.get("relations", []):
        url = (relation.get("url") or {}).get("resource")

        if not url:
            continue

        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            continue

        host = (parsed.hostname or "").lower()
        parts = parsed.path.strip("/").split("/")

        if len(parts) != 2 or parts[0] != "artist":
            continue

        external_id = parts[1]

        if host == "open.spotify.com":
            identities["spotify"].add(external_id)

        elif host in ("deezer.com", "www.deezer.com"):
            if external_id.isdigit():
                identities["deezer"].add(external_id)

    return identities


def resolve_deezer_identity(client, artist) -> str | None:
    """Resolve Deezer identity using corroborated MusicBrainz links."""

    mbid = artist["mbid"]
    spotify_id = artist["spotify_artist_id"]

    if not mbid or not spotify_id:
        return None

    metadata = client._get(
        f"artist/{mbid}",
        {
            "inc": "url-rels",
            "fmt": "json",
        },
    )

    identities = get_provider_ids(metadata)

    if spotify_id not in identities["spotify"]:
        log.info(
            "Spotify identity not corroborated for %s",
            artist["name"],
        )
        return None

    if len(identities["deezer"]) != 1:
        log.info(
            "No unique Deezer identity for %s",
            artist["name"],
        )
        return None

    return next(iter(identities["deezer"]))


def link_deezer_identity(artist_id, deezer_id: str) -> bool:
    """Attach Deezer identity without overwriting existing identities."""

    with SessionLocal() as db:
        statement = (
            insert(ArtistExternalId)
            .values(
                artist_id=artist_id,
                provider="deezer",
                external_id=deezer_id,
            )
            .on_conflict_do_nothing()
        )

        db.execute(statement)

        owner = db.scalar(
            select(ArtistExternalId.artist_id).where(
                ArtistExternalId.provider == "deezer",
                ArtistExternalId.external_id == deezer_id,
            )
        )

        if owner != artist_id:
            db.rollback()

            log.warning(
                "Deezer identity conflict: %s",
                deezer_id,
            )
            return False

        db.commit()

    return True


def queue_expansion(deezer_id: str):
    """Queue an on-demand artist expansion job."""

    with SessionLocal() as db:
        return crawl_jobs.enqueue(
            db,
            kind=KIND_EXPAND_ARTIST,
            lane=LANE_DEEZER,
            target=deezer_id,
            payload={"depth": 1},
            priority=crawl_jobs.PRIORITY_ON_DEMAND,
            requeue_age=timedelta(days=1),
        )


def expand_artist_identity(client, artist) -> bool:
    """Resolve an artist identity and schedule catalog expansion."""

    with SessionLocal() as db:
        deezer_id = db.scalar(
            select(ArtistExternalId.external_id).where(
                ArtistExternalId.artist_id == artist["id"],
                ArtistExternalId.provider == "deezer",
            )
        )

    if deezer_id is None:
        deezer_id = resolve_deezer_identity(
            client,
            artist,
        )

        if deezer_id is None:
            return False

        if not link_deezer_identity(
            artist["id"],
            deezer_id,
        ):
            return False

        log.info(
            "Linked %s to Deezer artist %s",
            artist["name"],
            deezer_id,
        )

    job_id = queue_expansion(deezer_id)

    log.info(
        "Expansion requested for %s: job=%s",
        artist["name"],
        job_id,
    )

    return True
