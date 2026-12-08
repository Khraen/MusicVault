
from marshmallow import Schema, fields


class VaultSongSchema(Schema):
    song_id = fields.UUID(required=True)
    spotify_id = fields.String(allow_none=True)
    title = fields.String(required=True)
    artist = fields.String(required=True)
    album = fields.String(allow_none=True)
    album_image_url = fields.String(allow_none=True)
    preference_type = fields.String(required=True)


class VaultResponseSchema(Schema):
    items = fields.List(
        fields.Nested(VaultSongSchema),
        required=True,
    )
