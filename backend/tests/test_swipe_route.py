"""Integration tests for the Keep, Pass, and Skip API."""

from __future__ import annotations

import uuid

import pytest

from db.queries.preferences import get_preference
from db.session import SessionLocal
from models.song import Song

SWIPE_URL = "/api/v1/swipe"


@pytest.fixture
def swipe_setup(clean_database, make_db_user):
    """Create an authenticated user and a song to swipe on."""

    user_id = make_db_user("Swipe Listener")

    with SessionLocal() as db:
        song = Song(
            title="Test Swipe Song",
            artist_name="Test Artist",
        )

        db.add(song)
        db.commit()

        song_id = song.id

    return {
        "user_id": user_id,
        "song_id": song_id,
    }


def test_swipe_requires_login(auth_client, swipe_setup):
    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": str(swipe_setup["song_id"]),
            "action": "keep",
            "deck_position": 0,
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("action", "expected_type"),
    [
        ("keep", "liked"),
        ("pass", "disliked"),
        ("skip", "skipped"),
    ],
)
def test_swipe_persists_preference(
    auth_client,
    log_in,
    swipe_setup,
    action,
    expected_type,
):
    log_in(swipe_setup["user_id"])

    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": str(swipe_setup["song_id"]),
            "action": action,
            "deck_position": 0,
        },
    )

    assert response.status_code == 200

    body = response.get_json()

    assert body == {
        "song_id": str(swipe_setup["song_id"]),
        "preference_type": expected_type,
    }

    # Verify persistence using a fresh database session.
    with SessionLocal() as db:
        preference = get_preference(
            db,
            swipe_setup["user_id"],
            swipe_setup["song_id"],
        )

        assert preference is not None
        assert preference.preference_type == expected_type


def test_repeated_swipe_updates_existing_preference(
    auth_client,
    log_in,
    swipe_setup,
):
    log_in(swipe_setup["user_id"])

    for action, expected in (
        ("keep", "liked"),
        ("pass", "disliked"),
        ("skip", "skipped"),
    ):
        response = auth_client.post(
            SWIPE_URL,
            json={
                "song_id": str(swipe_setup["song_id"]),
                "action": action,
                "deck_position": 0,
            },
        )

        assert response.status_code == 200
        assert response.get_json()["preference_type"] == expected

    with SessionLocal() as db:
        preference = get_preference(
            db,
            swipe_setup["user_id"],
            swipe_setup["song_id"],
        )

        assert preference.preference_type == "skipped"


@pytest.mark.parametrize(
    "action",
    ["invalid", "save", "", None],
)
def test_invalid_swipe_action_is_rejected(
    auth_client,
    log_in,
    swipe_setup,
    action,
):
    log_in(swipe_setup["user_id"])

    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": str(swipe_setup["song_id"]),
            "action": action,
            "deck_position": 0,
        },
    )

    assert response.status_code == 422


def test_invalid_song_id_format_is_rejected(
    auth_client,
    log_in,
    swipe_setup,
):
    log_in(swipe_setup["user_id"])

    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": "not-a-uuid",
            "action": "keep",
            "deck_position": 0,
        },
    )

    assert response.status_code == 422


def test_unknown_song_returns_not_found(
    auth_client,
    log_in,
    swipe_setup,
):
    log_in(swipe_setup["user_id"])

    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": str(uuid.uuid4()),
            "action": "keep",
            "deck_position": 0,
        },
    )

    assert response.status_code == 404


def test_negative_deck_position_is_rejected(
    auth_client,
    log_in,
    swipe_setup,
):
    log_in(swipe_setup["user_id"])

    response = auth_client.post(
        SWIPE_URL,
        json={
            "song_id": str(swipe_setup["song_id"]),
            "action": "keep",
            "deck_position": -1,
        },
    )

    assert response.status_code == 422
