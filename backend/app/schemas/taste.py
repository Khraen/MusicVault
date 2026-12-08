"""Taste Graph API request and response schemas."""

from marshmallow import Schema, fields, validate


class TasteGraphQuerySchema(Schema):
    """Validate Taste Graph query parameters."""

    limit = fields.Integer(
        load_default=150,
        validate=validate.Range(min=1, max=500),
    )


class TasteNodeSchema(Schema):
    """A node representing an artist, tag, or frontier artist."""

    id = fields.String(required=True)

    kind = fields.String(
        required=True,
        validate=validate.OneOf(["artist", "tag", "frontier"]),
    )

    label = fields.String(required=True)
    weight = fields.Float(required=True)


class TasteEdgeSchema(Schema):
    """A relationship connecting two graph nodes."""

    src = fields.String(required=True)
    dst = fields.String(required=True)

    kind = fields.String(
        required=True,
        validate=validate.OneOf(["similar", "tagged"]),
    )

    weight = fields.Float(required=True)


class TasteSongSchema(Schema):
    """Song information displayed in the artist detail panel."""

    id = fields.String(required=True)
    title = fields.String(required=True)
    album = fields.String(required=True)


class TasteArtistDetailSchema(Schema):
    """Additional information associated with an established artist."""

    songs = fields.List(
        fields.Nested(TasteSongSchema),
        required=True,
    )


class TasteGraphResponseSchema(Schema):
    """Complete Taste Graph API response."""

    nodes = fields.List(
        fields.Nested(TasteNodeSchema),
        required=True,
    )

    edges = fields.List(
        fields.Nested(TasteEdgeSchema),
        required=True,
    )

    artists = fields.Dict(
        keys=fields.String(),
        values=fields.Nested(TasteArtistDetailSchema),
        required=True,
    )
