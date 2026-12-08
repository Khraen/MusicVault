"""Integration tests for the personalized Taste Graph API."""

from __future__ import annotations

import pytest

from db.session import SessionLocal
from models.artist import Artist, ArtistEdge, ArtistTag, SongArtist
from models.song import Song
from models.user_preference import UserPreference

TASTE_GRAPH_URL = "/api/v1/taste/graph"


@pytest.fixture
def taste_graph_users(clean_database, make_db_user):
    """Create two users with independent taste profiles."""

    first_user = make_db_user("First Taste Listener")
    second_user = make_db_user("Second Taste Listener")
    empty_user = make_db_user("Empty Taste Listener")

    with SessionLocal() as db:
        artists = {
            name: Artist(name=name)
            for name in (
                "First User Artist",
                "Second User Artist",
                "Frontier Artist",
            )
        }

        db.add_all(artists.values())
        db.flush()

        songs = {
            "first": Song(
                title="First User Song",
                artist_name="First User Artist",
                album_name="First Album",
            ),
            "second": Song(
                title="Second User Song",
                artist_name="Second User Artist",
                album_name="Second Album",
            ),
        }

        songs["first"].artist_credits = [
            SongArtist(
                artist=artists["First User Artist"],
                position=1,
            )
        ]

        songs["second"].artist_credits = [
            SongArtist(
                artist=artists["Second User Artist"],
                position=1,
            )
        ]

        db.add_all(songs.values())
        db.flush()

        db.add_all(
            [
                UserPreference(
                    user_id=first_user,
                    song_id=songs["first"].id,
                    preference_type="saved",
                ),
                UserPreference(
                    user_id=second_user,
                    song_id=songs["second"].id,
                    preference_type="liked",
                ),
            ]
        )

        db.add_all(
            [
                ArtistEdge(
                    src_artist_id=artists["First User Artist"].id,
                    dst_artist_id=artists["Frontier Artist"].id,
                    provider="deezer_related",
                    weight=0.9,
                ),
                ArtistTag(
                    artist_id=artists["First User Artist"].id,
                    tag="indie-pop",
                    provider="discovery_demo",
                    weight=0.8,
                ),
            ]
        )

        db.commit()

        return {
            "users": {
                "first": first_user,
                "second": second_user,
                "empty": empty_user,
            },
            "artists": {name: artist.id for name, artist in artists.items()},
        }


def test_taste_graph_requires_login(auth_client):
    """A user must authenticate before accessing their taste graph."""

    response = auth_client.get(TASTE_GRAPH_URL)

    assert response.status_code == 401
    assert response.is_json

    assert response.get_json() == {
        "error": "Unauthorized",
        "message": "You must be logged in to access this resource.",
        "code": "unauthorized",
    }


def test_taste_graph_returns_personalized_graph(
    auth_client,
    log_in,
    taste_graph_users,
):
    """An authenticated user receives their personalized graph."""

    user_id = taste_graph_users["users"]["first"]

    log_in(user_id)

    response = auth_client.get(TASTE_GRAPH_URL)

    assert response.status_code == 200
    assert response.is_json

    body = response.get_json()

    assert set(body.keys()) == {
        "nodes",
        "edges",
        "artists",
    }

    assert len(body["nodes"]) > 0

    node_ids = {node["id"] for node in body["nodes"]}

    first_artist_id = f"artist:{taste_graph_users['artists']['First User Artist']}"

    frontier_artist_id = f"artist:{taste_graph_users['artists']['Frontier Artist']}"

    assert first_artist_id in node_ids
    assert frontier_artist_id in node_ids

    first_artist = next(node for node in body["nodes"] if node["id"] == first_artist_id)

    assert first_artist["kind"] == "artist"

    frontier_artist = next(
        node for node in body["nodes"] if node["id"] == frontier_artist_id
    )

    assert frontier_artist["kind"] == "frontier"

    assert first_artist_id in body["artists"]

    assert len(body["artists"][first_artist_id]["songs"]) == 1

    song = body["artists"][first_artist_id]["songs"][0]

    assert song["title"] == "First User Song"
    assert song["album"] == "First Album"


def test_taste_graph_is_personalized_per_user(
    auth_client,
    log_in,
    taste_graph_users,
):
    """Different users receive graphs based on their own preferences."""

    first_user = taste_graph_users["users"]["first"]
    second_user = taste_graph_users["users"]["second"]

    log_in(first_user)

    first_response = auth_client.get(TASTE_GRAPH_URL)

    assert first_response.status_code == 200

    first_body = first_response.get_json()

    log_in(second_user)

    second_response = auth_client.get(TASTE_GRAPH_URL)

    assert second_response.status_code == 200

    second_body = second_response.get_json()

    first_node_ids = {node["id"] for node in first_body["nodes"]}

    second_node_ids = {node["id"] for node in second_body["nodes"]}

    first_artist_id = f"artist:{taste_graph_users['artists']['First User Artist']}"

    second_artist_id = f"artist:{taste_graph_users['artists']['Second User Artist']}"

    assert first_artist_id in first_node_ids
    assert first_artist_id not in second_node_ids

    assert second_artist_id in second_node_ids
    assert second_artist_id not in first_node_ids


def test_taste_graph_returns_empty_for_user_without_seeds(
    auth_client,
    log_in,
    taste_graph_users,
):
    """A user without positive music preferences receives an empty graph."""

    log_in(taste_graph_users["users"]["empty"])

    response = auth_client.get(TASTE_GRAPH_URL)

    assert response.status_code == 200
    assert response.is_json

    assert response.get_json() == {
        "nodes": [],
        "edges": [],
        "artists": {},
    }


@pytest.mark.parametrize(
    "limit",
    ["0", "-1", "501", "invalid"],
)
def test_taste_graph_rejects_invalid_limits(
    auth_client,
    log_in,
    taste_graph_users,
    limit,
):
    """Invalid graph limits are rejected by request validation."""

    log_in(taste_graph_users["users"]["first"])

    response = auth_client.get(f"{TASTE_GRAPH_URL}?limit={limit}")

    assert response.status_code == 422


def test_taste_graph_respects_requested_limit(
    auth_client,
    log_in,
    taste_graph_users,
):
    """The graph endpoint respects the requested maximum node count."""

    log_in(taste_graph_users["users"]["first"])

    response = auth_client.get(f"{TASTE_GRAPH_URL}?limit=1")

    assert response.status_code == 200

    body = response.get_json()

    assert len(body["nodes"]) == 1

    # Edges cannot reference nodes excluded by the limit.
    node_ids = {node["id"] for node in body["nodes"]}

    for edge in body["edges"]:
        assert edge["src"] in node_ids
        assert edge["dst"] in node_ids

    # Artist details cannot reference excluded artist nodes.
    assert set(body["artists"]).issubset(node_ids)
