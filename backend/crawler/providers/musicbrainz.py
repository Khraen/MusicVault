"""MusicBrainz provider for artist genre and tag enrichment."""

from __future__ import annotations

import time
import unicodedata

from dataclasses import dataclass

import requests

BASE_URL = "https://musicbrainz.org/ws/2"

USER_AGENT = "MusicVault/1.0 " "(https://github.com/Khraen/MusicVault)"

REQUEST_INTERVAL = 1.1
REQUEST_TIMEOUT = 20


class MusicBrainzError(Exception):
    """MusicBrainz metadata retrieval failed."""


@dataclass(frozen=True)
class ArtistMetadata:
    """Genre and tag metadata for a MusicBrainz artist."""

    mbid: str
    name: str
    genres: dict[str, int]
    tags: dict[str, int]


def normalize_name(value: str) -> str:
    """Normalize text for conservative artist matching."""

    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class MusicBrainzClient:
    """Rate-limited client for public MusicBrainz metadata."""

    def __init__(self, session: requests.Session):
        self.session = session
        self.last_request = 0.0

        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            }
        )

    # =====================================================
    # 1. Rate-Limited API Requests
    # =====================================================

    def _get(self, endpoint: str, params: dict) -> dict:
        """Execute a paced MusicBrainz API request."""

        for attempt in range(3):

            elapsed = time.monotonic() - self.last_request

            if elapsed < REQUEST_INTERVAL:
                time.sleep(REQUEST_INTERVAL - elapsed)

            self.last_request = time.monotonic()

            try:
                response = self.session.get(
                    f"{BASE_URL}/{endpoint}",
                    params=params,
                    timeout=REQUEST_TIMEOUT,
                )

                if response.status_code in (429, 503):
                    if attempt < 2:
                        time.sleep(5 * (attempt + 1))
                        continue

                response.raise_for_status()

                data = response.json()

                if not isinstance(data, dict):
                    raise MusicBrainzError("Unexpected MusicBrainz response")

                return data

            except requests.RequestException as exc:
                raise MusicBrainzError("MusicBrainz request failed") from exc

            except ValueError as exc:
                raise MusicBrainzError("Invalid MusicBrainz response") from exc

        raise MusicBrainzError("MusicBrainz temporarily unavailable")

    # =====================================================
    # 2. Artist Identity Lookup
    # =====================================================

    def find_artist(self, name: str) -> str | None:
        """Find a unique, high-confidence artist match."""

        escaped = name.replace("\\", "\\\\").replace('"', '\\"')

        data = self._get(
            "artist",
            {
                "query": f'artist:"{escaped}"',
                "fmt": "json",
                "limit": 10,
            },
        )

        matches = [
            artist
            for artist in data.get("artists", [])
            if normalize_name(artist.get("name", "")) == normalize_name(name)
        ]

        # Do not assign metadata when the identity is
        # ambiguous or the search response is incomplete.
        if len(matches) != 1:
            return None

        if data.get("count", 0) > 10:
            return None

        match = matches[0]

        if int(match.get("score", 0)) < 95:
            return None

        return match.get("id")

    # =====================================================
    # 3. Metadata Normalization
    # =====================================================

    @staticmethod
    def _normalize_metadata(entries: list) -> dict[str, int]:
        """Normalize names and retain positive community counts."""

        normalized = {}

        for entry in entries:

            name = entry.get("name", "")
            name = " ".join(name.lower().split())

            if not name or len(name) > 100:
                continue

            try:
                count = int(entry.get("count", 0))
            except (ValueError, TypeError):
                continue

            if count <= 0:
                continue

            normalized[name] = max(
                normalized.get(name, 0),
                count,
            )

        return dict(
            sorted(
                normalized.items(),
                key=lambda item: (-item[1], item[0]),
            )
        )

    # =====================================================
    # 4. Artist Genre and Tag Retrieval
    # =====================================================

    def get_artist(
        self,
        name: str,
        mbid: str | None = None,
    ) -> ArtistMetadata | None:
        """Retrieve verified artist genres and community tags."""

        artist_id = mbid or self.find_artist(name)

        if artist_id is None:
            return None

        data = self._get(
            f"artist/{artist_id}",
            {
                "inc": "genres+tags",
                "fmt": "json",
            },
        )

        return ArtistMetadata(
            mbid=artist_id,
            name=data.get("name", name),
            genres=self._normalize_metadata(data.get("genres", [])),
            tags=self._normalize_metadata(data.get("tags", [])),
        )
