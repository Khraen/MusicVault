"""Integration tests for personalized Taste Graph database queries."""

from __future__ import annotations

import pytest

from db.queries.taste import get_taste_graph_inputs
from db.session import SessionLocal
from models.artist import Artist, ArtistEdge, ArtistTag, SongArtist
from models.song import Song
from models.user_preference import UserPreference
from models.user_top_song import UserTopSong


@pytest.fixture
def taste_catalog(clean_database, make_db_user):
    """Create two independent users and a shared artist/song catalog."""

    first_user = make_db_user("Taste Listener One")
    second_user = make_db_user("Taste Listener Two")
    empty_user = make_db_user("Empty Listener")

    with SessionLocal() as db:
        artists = {
            name: Artist(name=name)
            for name in (
                "Saved Artist",
                "Liked Artist",
                "Top Artist",
                "Disliked Artist",
                "Skipped Artist",
                "Second User Artist",
                "Frontier Artist",
                "Unrelated Artist",
            )
        }

        db.add_all(artists.values())
        db.flush()

        songs = {
            name: Song(
                title=name,
                artist_name=artist_name,
            )
            for name, artist_name in (
                ("saved-song", "Saved Artist"),
                ("liked-song", "Liked Artist"),
                ("top-song", "Top Artist"),
                ("disliked-song", "Disliked Artist"),
                ("skipped-song", "Skipped Artist"),
                ("second-user-song", "Second User Artist"),
            )
        }

        artist_for_song = {
            "saved-song": "Saved Artist",
            "liked-song": "Liked Artist",
            "top-song": "Top Artist",
            "disliked-song": "Disliked Artist",
            "skipped-song": "Skipped Artist",
            "second-user-song": "Second User Artist",
        }

        for song_name, song in songs.items():
            song.artist_credits = [
                SongArtist(
                    artist=artists[artist_for_song[song_name]],
                    position=1,
                )
            ]

        db.add_all(songs.values())
        db.flush()

        # First user's positive preferences.
        db.add_all(
            [
                UserPreference(
                    user_id=first_user,
                    song_id=songs["saved-song"].id,
                    preference_type="saved",
                ),
                UserPreference(
                    user_id=first_user,
                    song_id=songs["liked-song"].id,
                    preference_type="liked",
                ),
                UserPreference(
                    user_id=first_user,
                    song_id=songs["disliked-song"].id,
                    preference_type="disliked",
                ),
                UserPreference(
                    user_id=first_user,
                    song_id=songs["skipped-song"].id,
                    preference_type="skipped",
                ),
            ]
        )

        # Ranked listening history, including two songs that must be excluded.
        db.add_all(
            [
                UserTopSong(
                    user_id=first_user,
                    song_id=songs["top-song"].id,
                    time_range="medium_term",
                    rank=1,
                ),
                UserTopSong(
                    user_id=first_user,
                    song_id=songs["disliked-song"].id,
                    time_range="medium_term",
                    rank=2,
                ),
                UserTopSong(
                    user_id=first_user,
                    song_id=songs["skipped-song"].id,
                    time_range="medium_term",
                    rank=3,
                ),
            ]
        )

        # Second user has an independent listening profile.
        db.add(
            UserTopSong(
                user_id=second_user,
                song_id=songs["second-user-song"].id,
                time_range="medium_term",
                rank=1,
            )
        )

        # Similarity relationships touching the first user's artists.
        # The database only permits the defined relationship providers.
        db.add_all(
            [
                ArtistEdge(
                    src_artist_id=artists["Saved Artist"].id,
                    dst_artist_id=artists["Frontier Artist"].id,
                    provider="deezer_related",
                    weight=0.9,
                ),
                ArtistEdge(
                    src_artist_id=artists["Top Artist"].id,
                    dst_artist_id=artists["Frontier Artist"].id,
                    provider="deezer_related",
                    weight=0.7,
                ),
                # An unrelated relationship must not enter the graph.
                ArtistEdge(
                    src_artist_id=artists["Unrelated Artist"].id,
                    dst_artist_id=artists["Second User Artist"].id,
                    provider="deezer_related",
                    weight=0.5,
                ),
            ]
        )

        # Multiple providers can supply the same tag.
        db.add_all(
            [
                ArtistTag(
                    artist_id=artists["Saved Artist"].id,
                    tag="indie-pop",
                    provider="deezer",
                    weight=0.8,
                ),
                ArtistTag(
                    artist_id=artists["Saved Artist"].id,
                    tag="indie-pop",
                    provider="spotify",
                    weight=0.9,
                ),
                ArtistTag(
                    artist_id=artists["Liked Artist"].id,
                    tag="indie-rock",
                    provider="deezer",
                    weight=0.7,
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
            "songs": {name: song.id for name, song in songs.items()},
        }


def test_positive_preferences_and_top_songs_create_seed_artists(
    taste_catalog,
):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    expected = {
        taste_catalog["artists"]["Saved Artist"],
        taste_catalog["artists"]["Liked Artist"],
        taste_catalog["artists"]["Top Artist"],
    }

    assert inputs.seed_artist_ids == expected


def test_disliked_and_skipped_songs_are_excluded_from_seeds(
    taste_catalog,
):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    assert taste_catalog["artists"]["Disliked Artist"] not in inputs.seed_artist_ids

    assert taste_catalog["artists"]["Skipped Artist"] not in inputs.seed_artist_ids


def test_related_artists_are_retrieved_as_graph_neighbors(
    taste_catalog,
):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    artist_ids = {artist.id for artist in inputs.artists}

    assert taste_catalog["artists"]["Saved Artist"] in artist_ids
    assert taste_catalog["artists"]["Frontier Artist"] in artist_ids

    assert taste_catalog["artists"]["Unrelated Artist"] not in artist_ids


def test_frontier_artists_are_not_positive_seed_artists(
    taste_catalog,
):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    assert taste_catalog["artists"]["Frontier Artist"] not in inputs.seed_artist_ids


def test_tags_are_retrieved_for_established_artists(taste_catalog):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    tag_pairs = {(tag.artist_id, tag.tag) for tag in inputs.tags}

    assert (
        taste_catalog["artists"]["Saved Artist"],
        "indie-pop",
    ) in tag_pairs

    assert (
        taste_catalog["artists"]["Liked Artist"],
        "indie-rock",
    ) in tag_pairs

    # Frontier artists do not receive profile tags.
    assert all(
        tag.artist_id != taste_catalog["artists"]["Frontier Artist"]
        for tag in inputs.tags
    )


def test_artist_songs_are_retrieved_for_established_artists(
    taste_catalog,
):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

    song_ids = {song.id for song in inputs.songs}

    assert taste_catalog["songs"]["saved-song"] in song_ids
    assert taste_catalog["songs"]["liked-song"] in song_ids
    assert taste_catalog["songs"]["top-song"] in song_ids

    assert taste_catalog["songs"]["second-user-song"] not in song_ids


def test_user_graph_inputs_are_isolated(taste_catalog):
    with SessionLocal() as db:
        first = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
        )

        second = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["second"],
        )

    assert first.seed_artist_ids != second.seed_artist_ids

    assert second.seed_artist_ids == {taste_catalog["artists"]["Second User Artist"]}


def test_empty_user_returns_empty_graph_inputs(taste_catalog):
    with SessionLocal() as db:
        inputs = get_taste_graph_inputs(
            db,
            taste_catalog["users"]["empty"],
        )

    assert inputs.seed_artist_ids == set()
    assert inputs.artists == []
    assert inputs.edges == []
    assert inputs.tags == []
    assert inputs.songs == []


def test_invalid_time_range_is_rejected(taste_catalog):
    with SessionLocal() as db, pytest.raises(
        ValueError,
        match="time_range must be one of",
    ):
        get_taste_graph_inputs(
            db,
            taste_catalog["users"]["first"],
            time_range="all_time",
        )
