from __future__ import annotations

import uuid


def game_sid(game_id: uuid.UUID | str) -> str:
    """将游戏 UUID 格式化为不含连字符的 32 位短标识。"""
    return str(game_id).replace("-", "")
