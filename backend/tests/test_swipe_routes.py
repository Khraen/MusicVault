from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from db.queries.swipes import record_swipe
from db.session import SessionLocal
from models.song import Song
from models.swipe_event import SwipeEvent
from models.user_preference import UserPreference

SWIPE_URL = "/api/v1/swipe"


@pytest.fixture
def make_song(clean_database):
    def _make(title="Swipe Song"):
        with SessionLocal() as db:
            song = Song(title=title, artist_name="Swipe Artist")
            db.add(song)
            db.commit()
            return song.id

    return _make


@pytest.fixture
def swiper(make_db_user, log_in):
    user_id = make_db_user("Swipe Listener")
    log_in(user_id)
    return user_id


def swipe_events_for(user_id):
    with SessionLocal() as db:
        return db.scalars(
            select(SwipeEvent)
            .where(SwipeEvent.user_id == user_id)
            .order_by(SwipeEvent.created_at)
        ).all()


def preference_for(user_id, song_id):
    with SessionLocal() as db:
        return db.scalar(
            select(UserPreference).where(
                UserPreference.user_id == user_id,
                UserPreference.song_id == song_id,
            )
        )


def count_rows(model):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_swipe_requires_login(auth_client):
    response = auth_client.post(
        SWIPE_URL, json={"song_id": str(uuid.uuid4()), "action": "keep"}
    )

    assert response.status_code == 401
    assert response.get_json() == {
        "error": "Unauthorized",
        "message": "You must be logged in to access this resource.",
        "code": "unauthorized",
    }


@pytest.mark.parametrize(
    ("action", "preference_type"),
    [("keep", "liked"), ("pass", "disliked"), ("skip", "skipped")],
)
def test_swipe_records_event_and_preference(
    auth_client, swiper, make_song, action, preference_type
):
    song_id = make_song()

    response = auth_client.post(
        SWIPE_URL,
        json={"song_id": str(song_id), "action": action, "deck_position": 2},
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "song_id": str(song_id),
        "preference_type": preference_type,
    }

    events = swipe_events_for(swiper)
    assert len(events) == 1
    assert events[0].song_id == song_id
    assert events[0].action == action
    assert events[0].deck_position == 2

    preference = preference_for(swiper, song_id)
    assert preference is not None
    assert preference.preference_type == preference_type


def test_deck_position_is_optional(auth_client, swiper, make_song):
    song_id = make_song()

    response = auth_client.post(
        SWIPE_URL, json={"song_id": str(song_id), "action": "keep"}
    )

    assert response.status_code == 200
    assert swipe_events_for(swiper)[0].deck_position is None


def test_swiping_again_logs_both_and_keeps_latest_preference(
    auth_client, swiper, make_song
):
    song_id = make_song()

    first = auth_client.post(
        SWIPE_URL, json={"song_id": str(song_id), "action": "keep"}
    )
    second = auth_client.post(
        SWIPE_URL, json={"song_id": str(song_id), "action": "pass"}
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert [event.action for event in swipe_events_for(swiper)] == ["keep", "pass"]
    assert preference_for(swiper, song_id).preference_type == "disliked"
    assert count_rows(UserPreference) == 1


def test_unknown_song_returns_404_and_writes_nothing(auth_client, swiper):
    response = auth_client.post(
        SWIPE_URL, json={"song_id": str(uuid.uuid4()), "action": "keep"}
    )

    assert response.status_code == 404
    body = response.get_json()
    assert body["error"] == "Not Found"
    assert "code" not in body
    assert count_rows(SwipeEvent) == 0
    assert count_rows(UserPreference) == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "keep"},
        {"song_id": "not-a-uuid", "action": "keep"},
        {"song_id": "00000000-0000-4000-8000-000000000000"},
        {"song_id": "00000000-0000-4000-8000-000000000000", "action": "love"},
        {
            "song_id": "00000000-0000-4000-8000-000000000000",
            "action": "keep",
            "deck_position": -1,
        },
    ],
)
def test_invalid_payload_returns_422(auth_client, swiper, payload):
    response = auth_client.post(SWIPE_URL, json=payload)

    assert response.status_code == 422
    assert count_rows(SwipeEvent) == 0


def test_swipes_are_scoped_to_the_logged_in_user(
    auth_client, swiper, make_db_user, make_song
):
    other_user = make_db_user("Other Listener")
    song_id = make_song()

    auth_client.post(SWIPE_URL, json={"song_id": str(song_id), "action": "keep"})

    assert len(swipe_events_for(swiper)) == 1
    assert swipe_events_for(other_user) == []
    assert preference_for(other_user, song_id) is None


def test_record_swipe_rejects_unknown_action(swiper, make_song):
    song_id = make_song()

    with SessionLocal() as db, pytest.raises(ValueError, match="action must be one of"):
        record_swipe(db, swiper, song_id, "love")

    assert count_rows(SwipeEvent) == 0
