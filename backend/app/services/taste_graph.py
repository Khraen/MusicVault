
"""Build personalized Taste Graph responses from database inputs."""

from __future__ import annotations

import re
import uuid

from collections import defaultdict
from dataclasses import dataclass

from app.services.graph_walk import DEFAULT_PROVIDER_WEIGHTS
from db.queries.taste import TasteGraphInputs


@dataclass(frozen=True)
class TasteGraphResult:
    """Complete graph response for the frontend."""

    nodes: list[dict]
    edges: list[dict]
    artists: dict[str, dict]


def _artist_node_id(artist_id: uuid.UUID) -> str:
    """Return the shared identifier used by Taste Graph and Discovery."""

    return f"artist:{artist_id}"


def _tag_node_id(tag: str) -> str:
    """Create a normalized, stable identifier for a musical tag."""

    normalized = re.sub(r"[^a-z0-9]+", "-", tag.lower()).strip("-")

    return f"tag:{normalized}"


def _normalize_tag_label(tag: str) -> str:
    """Create a readable display label for a musical tag."""

    return " ".join(tag.split()).title()


def _valid_weight(value: float | None) -> float:
    """Return a finite, non-negative relationship weight."""

    if value is None:
        return 1.0

    try:
        weight = float(value)
    except (TypeError, ValueError):
        return 0.0

    if not 0.0 <= weight <= 1.0 or not weight < float("inf"):
        return 0.0

    return weight


def build_taste_graph(
    inputs: TasteGraphInputs,
    limit: int = 150,
) -> TasteGraphResult:
    """Construct a personalized artist, frontier and tag graph."""

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    artists_by_id = {
        artist.id: artist
        for artist in inputs.artists
    }

    seed_ids = inputs.seed_artist_ids & artists_by_id.keys()

    if not seed_ids:
        return TasteGraphResult(
            nodes=[],
            edges=[],
            artists={},
        )

    # 1. Classify established and frontier artists.
    frontier_ids = set()

    for edge in inputs.edges:
        if edge.src_artist_id in seed_ids:
            frontier_ids.add(edge.dst_artist_id)

        if edge.dst_artist_id in seed_ids:
            frontier_ids.add(edge.src_artist_id)

    frontier_ids.difference_update(seed_ids)
    frontier_ids.intersection_update(artists_by_id.keys())

    # 2. Associate songs with established artists.
    songs_by_artist = defaultdict(dict)

    for song in inputs.songs:
        for credit in song.artist_credits:
            if credit.artist_id in seed_ids:
                songs_by_artist[credit.artist_id][str(song.id)] = {
                    "id": str(song.id),
                    "title": song.title,
                    "album": song.album_name or "",
                }

    # 3. Build established artist nodes.
    artist_nodes = []

    for artist_id in sorted(seed_ids, key=str):
        artist = artists_by_id[artist_id]

        artist_nodes.append(
            {
                "id": _artist_node_id(artist_id),
                "kind": "artist",
                "label": artist.name,
                "weight": float(len(songs_by_artist[artist_id])),
            }
        )

    # 4. Build frontier nodes.
    frontier_connections = defaultdict(set)

    for edge in inputs.edges:
        if edge.src_artist_id in seed_ids and edge.dst_artist_id in frontier_ids:
            frontier_connections[edge.dst_artist_id].add(edge.src_artist_id)

        if edge.dst_artist_id in seed_ids and edge.src_artist_id in frontier_ids:
            frontier_connections[edge.src_artist_id].add(edge.dst_artist_id)

    frontier_nodes = []

    for artist_id in sorted(frontier_ids, key=str):
        artist = artists_by_id[artist_id]

        frontier_nodes.append(
            {
                "id": _artist_node_id(artist_id),
                "kind": "frontier",
                "label": artist.name,
                "weight": float(len(frontier_connections[artist_id])),
            }
        )

    # 5. Aggregate artist tags across providers.
    tag_provider_weights = defaultdict(list)
    tag_artists = defaultdict(set)

    for tag in inputs.tags:
        if tag.artist_id not in seed_ids:
            continue

        key = (tag.artist_id, tag.tag.strip())

        if not key[1]:
            continue

        tag_provider_weights[key].append(_valid_weight(tag.weight))
        tag_artists[key[1]].add(tag.artist_id)

    tag_edges = []

    for (artist_id, tag_name), weights in sorted(
        tag_provider_weights.items(),
        key=lambda item: (str(item[0][0]), item[0][1].lower()),
    ):
        tag_edges.append(
            {
                "src": _artist_node_id(artist_id),
                "dst": _tag_node_id(tag_name),
                "kind": "tagged",
                "weight": sum(weights) / len(weights),
            }
        )

    # 6. Build tag nodes.
    tag_nodes = []

    for tag_name in sorted(tag_artists, key=str.lower):
        tag_nodes.append(
            {
                "id": _tag_node_id(tag_name),
                "kind": "tag",
                "label": _normalize_tag_label(tag_name),
                "weight": float(len(tag_artists[tag_name])),
            }
        )

    # 7. Aggregate similarity relationships.
    # Treat relationships as undirected and retain the highest score
    # for each provider and unordered artist pair.

    provider_scores = {}

    for edge in inputs.edges:
        source_id = edge.src_artist_id
        target_id = edge.dst_artist_id

        if source_id == target_id:
            continue

        if source_id not in artists_by_id or target_id not in artists_by_id:
            continue

        provider_weight = DEFAULT_PROVIDER_WEIGHTS.get(edge.provider)

        if provider_weight is None:
            continue

        pair = tuple(sorted((str(source_id), str(target_id))))
        key = (pair, edge.provider)

        score = _valid_weight(edge.weight)

        provider_scores[key] = max(
            provider_scores.get(key, 0.0),
            score,
        )

    similarity_weights = defaultdict(float)

    for ((source, target), provider), score in provider_scores.items():
        similarity_weights[(source, target)] += (
            DEFAULT_PROVIDER_WEIGHTS[provider] * score
        )

    similarity_edges = [
        {
            "src": f"artist:{source}",
            "dst": f"artist:{target}",
            "kind": "similar",
            "weight": weight,
        }
        for (source, target), weight in sorted(similarity_weights.items())
    ]

    # 8. Enforce the node limit.
    ordered_nodes = [
        *artist_nodes,
        *frontier_nodes,
        *tag_nodes,
    ]

    nodes = ordered_nodes[:limit]

    kept_ids = {
        node["id"]
        for node in nodes
    }

    # 9. Retain only edges with valid endpoints.
    edges = [
        edge
        for edge in [*similarity_edges, *tag_edges]
        if edge["src"] in kept_ids and edge["dst"] in kept_ids
    ]

    # 10. Construct artist detail records.
    artist_details = {}

    for artist_id in sorted(seed_ids, key=str):
        node_id = _artist_node_id(artist_id)

        if node_id not in kept_ids:
            continue

        artist_details[node_id] = {
            "songs": sorted(
                songs_by_artist[artist_id].values(),
                key=lambda song: (song["title"].lower(), song["id"]),
            )
        }

    return TasteGraphResult(
        nodes=nodes,
        edges=edges,
        artists=artist_details,
    )
