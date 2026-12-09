"""Доступ к боту только с разрешённых Telegram user id."""

from __future__ import annotations

import logging
import re
from typing import Any, Awaitable, Callable, Optional

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

logger = logging.getLogger(__name__)

_ID_SPLIT = re.compile(r"[\s,;]+")


def parse_allowed_telegram_ids(raw: Optional[str]) -> frozenset[int]:
    """Разбирает ALLOWED_TELEGRAM_IDS: числа через запятую, пробел или точку с запятой.

    Пустая строка — пустой набор: бот никого не пускает, пока список не задан.
    """
    if not raw or not raw.strip():
        return frozenset()

    allowed: set[int] = set()
    for token in _ID_SPLIT.split(raw.strip()):
        if not token:
            continue
        if not token.isdigit():
            raise ValueError(
                f"ALLOWED_TELEGRAM_IDS: «{token}» не похоже на Telegram id. "
                "Нужны положительные числа через запятую."
            )
        allowed.add(int(token))
    return frozenset(allowed)


def is_allowed_telegram_id(user_id: Optional[int], allowed_ids: frozenset[int]) -> bool:
    return user_id is not None and user_id in allowed_ids


class AllowlistMiddleware(BaseMiddleware):
    """Отсекает сообщения и кнопки до обработчиков команд."""

    def __init__(self, allowed_ids: frozenset[int]) -> None:
        self.allowed_ids = allowed_ids

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        user_id = getattr(user, "id", None)
        if is_allowed_telegram_id(user_id, self.allowed_ids):
            return await handler(event, data)

        logger.warning("Access denied for telegram user id=%s", user_id)
        if user_id is None:
            text = "Нет доступа."
        else:
            text = f"Нет доступа. Твой Telegram id: {user_id}."

        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        elif isinstance(event, Message):
            await event.answer(text, parse_mode=None)
        return None
