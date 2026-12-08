"""Discovery Engine API request and response schemas."""

from marshmallow import Schema, fields, validate

# =========================================================
# 1. Request Query Parameters
# =========================================================


class DiscoveryQuerySchema(Schema):
    limit = fields.Integer(
        load_default=10,
        validate=validate.Range(min=1, max=100),
    )

    exclude = fields.String(
        load_default="",
        validate=validate.Length(max=40000),
    )

    seed = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.Length(max=100),
    )


# =========================================================
# 2. Song Metadata
# =========================================================


class DiscoverySongSchema(Schema):
    id = fields.UUID(required=True)
    title = fields.String(required=True)
    artist = fields.String(required=True)
    album = fields.String(required=True)

    album_image_url = fields.Url(
        required=True,
        allow_none=True,
    )

    preview_url = fields.Url(
        required=True,
        allow_none=True,
    )

    spotify_url = fields.Url(
        required=True,
        allow_none=True,
    )


# =========================================================
# 3. Recommendation Explanation
# =========================================================


class DiscoveryReasonSchema(Schema):
    text = fields.String(required=True)

    path = fields.List(
        fields.String(),
        required=True,
    )


# =========================================================
# 4. Recommendation Score Components
# =========================================================


class DiscoveryScoreSchema(Schema):
    graph = fields.Float(required=True)
    similarity = fields.Float(required=True)
    discovery = fields.Float(required=True)


# =========================================================
# 5. Individual Deck Item
# =========================================================


class DiscoveryItemSchema(Schema):
    song = fields.Nested(
        DiscoverySongSchema,
        required=True,
    )

    reason = fields.Nested(
        DiscoveryReasonSchema,
        required=True,
    )

    score = fields.Float(required=True)

    components = fields.Nested(
        DiscoveryScoreSchema,
        required=True,
    )


# =========================================================
# 6. Complete Discovery Response
# =========================================================


class DiscoveryResponseSchema(Schema):
    items = fields.List(
        fields.Nested(DiscoveryItemSchema),
        required=True,
    )

    algorithm_version = fields.String(required=True)


class SwipeRequestSchema(Schema):
    """Validate a user's Keep, Pass, or Skip decision."""

    song_id = fields.UUID(required=True)

    action = fields.String(
        required=True,
        validate=validate.OneOf(["keep", "pass", "skip"]),
    )

    deck_position = fields.Integer(
        required=True,
        validate=validate.Range(min=0),
    )


class SwipeResponseSchema(Schema):
    """Response returned after recording a swipe decision."""

    song_id = fields.UUID(required=True)
    preference_type = fields.String(required=True)
