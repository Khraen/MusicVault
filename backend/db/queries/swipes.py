from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from db.queries.preferences import set_preference
from models.swipe_event import SwipeEvent
from models.user_preference import UserPreference

PREFERENCE_BY_ACTION = {
    "keep": "liked",
    "pass": "disliked",
    "skip": "skipped",
}


def record_swipe(
    db: Session,
    user_id: uuid.UUID,
    song_id: uuid.UUID,
    action: str,
    deck_position: int | None = None,
    algorithm_version: str | None = None,
) -> UserPreference:
    preference_type = PREFERENCE_BY_ACTION.get(action)
    if preference_type is None:
        raise ValueError(
            f"action must be one of {', '.join(PREFERENCE_BY_ACTION)} (got {action!r})"
        )

    db.add(
        SwipeEvent(
            user_id=user_id,
            song_id=song_id,
            action=action,
            deck_position=deck_position,
            algorithm_version=algorithm_version,
        )
    )
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise

    return set_preference(db, user_id, song_id, preference_type)
