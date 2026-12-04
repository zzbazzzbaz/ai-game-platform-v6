from __future__ import annotations

import uuid


def game_sid(game_id: uuid.UUID | str) -> str:
    return str(game_id).replace("-", "")
