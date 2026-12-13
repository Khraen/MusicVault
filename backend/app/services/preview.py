"""Manage temporary audio preview URLs."""

import re
import time
from urllib.parse import parse_qs, urlsplit

from sqlalchemy.orm import Session

from crawler.providers.deezer import DeezerClient
from models.song import Song

PREVIEW_EXPIRATION_BUFFER = 60


class PreviewUnavailable(Exception):
    """A playable preview could not be obtained."""


# =========================================================
# 1. Preview URL Expiration
# =========================================================


def preview_expiration(preview_url: str | None) -> int | None:
    """Extract the expiration timestamp from a Deezer URL."""

    if not preview_url:
        return None

    query = parse_qs(urlsplit(preview_url).query)
    token = query.get("hdnea", [""])[0]

    match = re.search(r"(?:^|~)exp=(\d+)(?:~|$)", token)

    if match is None:
        return None

    return int(match.group(1))


def preview_is_valid(preview_url: str | None) -> bool:
    """Determine whether a signed preview can still be used."""

    if not preview_url:
        return False

    expiration = preview_expiration(preview_url)

    if expiration is None:
        return False

    return expiration > time.time() + PREVIEW_EXPIRATION_BUFFER


# =========================================================
# 2. Preview Retrieval and Refresh
# =========================================================


def resolve_preview(
    db: Session,
    song: Song,
    client: DeezerClient,
) -> str:
    """Return a cached preview or retrieve a fresh one."""

    if preview_is_valid(song.preview_url):
        return song.preview_url

    # Preserve existing previews for non-Deezer songs.
    if not song.deezer_track_id:
        if (
            song.preview_url
            and preview_expiration(song.preview_url) is None
            and urlsplit(song.preview_url).scheme == "https"
        ):
            return song.preview_url

        raise PreviewUnavailable("No audio preview available")

    # Retrieve fresh track metadata from Deezer.
    track = client.track(song.deezer_track_id)
    fresh_url = track.get("preview_url")

    if not fresh_url:
        raise PreviewUnavailable("Deezer returned no audio preview")

    if urlsplit(fresh_url).scheme != "https":
        raise PreviewUnavailable("Invalid audio preview URL")

    expiration = preview_expiration(fresh_url)

    if expiration is not None and not preview_is_valid(fresh_url):
        raise PreviewUnavailable("Deezer returned an expired preview")

    # Cache the refreshed URL without changing song metadata.
    song.preview_url = fresh_url

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return fresh_url
