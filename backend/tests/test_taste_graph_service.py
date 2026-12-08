"""Unit tests for personalized Taste Graph construction."""

from __future__ import annotations

import uuid
from types import SimpleNamespace as Record

from app.services.taste_graph import build_taste_graph
from db.queries.taste import TasteGraphInputs


def make_artist(name):
    return Record(id=uuid.uuid4(), name=name)


def make_edge(source, target, provider="deezer_related", weight=0.8):
    return Record(
        src_artist_id=source.id,
        dst_artist_id=target.id,
        provider=provider,
        weight=weight,
    )


def make_tag(artist, tag, provider="discovery_demo", weight=0.8):
    return Record(
        artist_id=artist.id,
        tag=tag,
        provider=provider,
        weight=weight,
    )


def make_song(title, artist, album="Test Album"):
    song_id = uuid.uuid4()

    return Record(
        id=song_id,
        title=title,
        album_name=album,
        artist_credits=[
            Record(
                artist_id=artist.id,
                artist=artist,
                position=1,
            )
        ],
    )


def make_inputs(
    seeds,
    frontier=(),
    edges=(),
    tags=(),
    songs=(),
):
    artists = [*seeds, *frontier]

    return TasteGraphInputs(
        seed_artist_ids={artist.id for artist in seeds},
        artists=artists,
        edges=list(edges),
        tags=list(tags),
        songs=list(songs),
    )


def test_established_artists_become_artist_nodes():
    artist = make_artist("Saved Artist")

    result = build_taste_graph(make_inputs([artist]))

    assert len(result.nodes) == 1

    node = result.nodes[0]

    assert node == {
        "id": f"artist:{artist.id}",
        "kind": "artist",
        "label": "Saved Artist",
        "weight": 0.0,
    }


def test_related_artists_become_frontier_nodes():
    established = make_artist("Established Artist")
    frontier = make_artist("New Artist")

    result = build_taste_graph(
        make_inputs(
            [established],
            [frontier],
            [make_edge(established, frontier)],
        )
    )

    frontier_nodes = [node for node in result.nodes if node["kind"] == "frontier"]

    assert len(frontier_nodes) == 1
    assert frontier_nodes[0]["id"] == f"artist:{frontier.id}"
    assert frontier_nodes[0]["label"] == "New Artist"


def test_similarity_edges_are_deduplicated_across_directions():
    first = make_artist("Artist One")
    second = make_artist("Artist Two")

    result = build_taste_graph(
        make_inputs(
            [first, second],
            edges=[
                make_edge(first, second, weight=0.8),
                make_edge(second, first, weight=0.6),
            ],
        )
    )

    similar_edges = [edge for edge in result.edges if edge["kind"] == "similar"]

    assert len(similar_edges) == 1

    expected_endpoints = {
        f"artist:{first.id}",
        f"artist:{second.id}",
    }

    actual_endpoints = {
        similar_edges[0]["src"],
        similar_edges[0]["dst"],
    }

    assert actual_endpoints == expected_endpoints


def test_similarity_weights_use_provider_trust():
    first = make_artist("Artist One")
    second = make_artist("Artist Two")

    result = build_taste_graph(
        make_inputs(
            [first, second],
            edges=[
                make_edge(first, second, "lastfm_similar", 0.8),
                make_edge(first, second, "deezer_related", 0.5),
            ],
        )
    )

    [edge] = [edge for edge in result.edges if edge["kind"] == "similar"]

    expected = (1.0 * 0.8) + (0.8 * 0.5)

    assert edge["weight"] == expected


def test_tags_are_aggregated_across_providers():
    artist = make_artist("Saved Artist")

    result = build_taste_graph(
        make_inputs(
            [artist],
            tags=[
                make_tag(artist, "indie-pop", "discovery_demo", 0.8),
                make_tag(artist, "indie-pop", "another_provider", 1.0),
            ],
        )
    )

    tag_nodes = [node for node in result.nodes if node["kind"] == "tag"]

    assert len(tag_nodes) == 1
    assert tag_nodes[0]["id"] == "tag:indie-pop"
    assert tag_nodes[0]["label"] == "Indie-Pop"

    tagged_edges = [edge for edge in result.edges if edge["kind"] == "tagged"]

    assert len(tagged_edges) == 1
    assert tagged_edges[0]["weight"] == 0.9


def test_artist_details_contain_associated_songs():
    artist = make_artist("Saved Artist")
    song = make_song("Example Song", artist, "Example Album")

    result = build_taste_graph(make_inputs([artist], songs=[song]))

    detail = result.artists[f"artist:{artist.id}"]

    assert detail["songs"] == [
        {
            "id": str(song.id),
            "title": "Example Song",
            "album": "Example Album",
        }
    ]


def test_node_limit_does_not_leave_orphaned_edges():
    established = make_artist("Established Artist")
    frontier = make_artist("Frontier Artist")

    result = build_taste_graph(
        make_inputs(
            [established],
            [frontier],
            edges=[make_edge(established, frontier)],
            tags=[make_tag(established, "indie-pop")],
        ),
        limit=1,
    )

    assert len(result.nodes) == 1
    assert result.nodes[0]["kind"] == "artist"
    assert result.edges == []
    assert set(result.artists) == {f"artist:{established.id}"}


def test_empty_graph_returns_empty_response():
    result = build_taste_graph(make_inputs([]))

    assert result.nodes == []
    assert result.edges == []
    assert result.artists == {}


def test_invalid_graph_limit_is_rejected():
    result_inputs = make_inputs([])

    for limit in (0, -1, 501):
        try:
            build_taste_graph(result_inputs, limit=limit)
        except ValueError as exc:
            assert "limit must be between" in str(exc)
        else:
            raise AssertionError(f"Expected invalid limit {limit} to fail")
