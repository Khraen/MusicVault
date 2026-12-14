
from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class CatalogSongSchema(Schema):
    song_id = fields.UUID(required=True)
    spotify_id = fields.String(allow_none=True)
    title = fields.String(required=True)
    artist = fields.String(required=True)
    album = fields.String(allow_none=True)
    album_image_url = fields.String(allow_none=True)


class VaultSongSchema(CatalogSongSchema):
    preference_type = fields.String(required=True)


class VaultResponseSchema(Schema):
    items = fields.List(
        fields.Nested(VaultSongSchema),
        required=True,
    )



class VaultArtistSchema(Schema):
    spotify_id = fields.String(
        required=True,
        validate=validate.Length(min=1, max=255),
    )
    name = fields.String(
        required=True,
        validate=validate.Length(min=1, max=500),
    )


class VaultAlbumSchema(Schema):
    spotify_id = fields.String(allow_none=True)
    name = fields.String(
        allow_none=True,
        validate=validate.Length(max=500),
    )
    image_url = fields.Url(allow_none=True)


class VaultTrackSchema(Schema):
    spotify_id = fields.String(
        required=True,
        validate=validate.Length(min=1, max=255),
    )
    title = fields.String(
        required=True,
        validate=validate.Length(min=1, max=500),
    )
    artists = fields.List(
        fields.Nested(VaultArtistSchema),
        required=True,
        validate=validate.Length(min=1),
    )
    album = fields.Nested(
        VaultAlbumSchema,
        required=True,
    )
    duration_ms = fields.Integer(
        allow_none=True,
        validate=validate.Range(min=0),
    )
    popularity = fields.Integer(
        allow_none=True,
        validate=validate.Range(min=0, max=100),
    )
    explicit = fields.Boolean(allow_none=True)
    spotify_url = fields.Url(allow_none=True)
    isrc = fields.String(
        allow_none=True,
        validate=validate.Length(max=32),
    )


class VaultSaveSchema(Schema):
    song_id = fields.UUID()
    track = fields.Nested(VaultTrackSchema)

    @validates_schema
    def validate_source(self, data, **kwargs):
        if ("song_id" in data) == ("track" in data):
            raise ValidationError(
                "Provide either song_id or track, not both."
            )



class CatalogSearchQuerySchema(Schema):
    q = fields.String(
        required=True,
        validate=validate.Length(min=1, max=200),
    )

    limit = fields.Integer(
        load_default=30,
        validate=validate.Range(min=1, max=100),
    )


class CatalogSearchResponseSchema(Schema):
    items = fields.List(
        fields.Nested(CatalogSongSchema),
        required=True,
    )
