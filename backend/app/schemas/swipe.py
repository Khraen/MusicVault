from marshmallow import Schema, fields, validate

SWIPE_ACTIONS = ("keep", "pass", "skip")


class SwipeRequestSchema(Schema):
    song_id = fields.UUID(required=True)
    action = fields.String(required=True, validate=validate.OneOf(SWIPE_ACTIONS))
    deck_position = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=0)
    )


class SwipeResponseSchema(Schema):
    song_id = fields.UUID(required=True)
    preference_type = fields.String(required=True)
