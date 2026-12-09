import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.access import (
    AllowlistMiddleware,
    is_allowed_telegram_id,
    parse_allowed_telegram_ids,
)


class ParseAllowedTelegramIdsTests(unittest.TestCase):
    def test_empty_means_nobody(self):
        self.assertEqual(parse_allowed_telegram_ids(None), frozenset())
        self.assertEqual(parse_allowed_telegram_ids("  "), frozenset())

    def test_splits_commas_spaces_and_semicolons(self):
        self.assertEqual(
            parse_allowed_telegram_ids(" 10, 20;30\n40 "),
            frozenset({10, 20, 30, 40}),
        )

    def test_rejects_non_numeric_token(self):
        with self.assertRaises(ValueError):
            parse_allowed_telegram_ids("123, abc")


class AllowlistMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_listed_user_reaches_handler(self):
        middleware = AllowlistMiddleware(frozenset({42}))
        event = SimpleNamespace(from_user=SimpleNamespace(id=42), answer=AsyncMock())
        handler = AsyncMock(return_value="ok")

        result = await middleware(handler, event, {})

        self.assertEqual(result, "ok")
        handler.assert_awaited_once()
        event.answer.assert_not_awaited()

    async def test_unknown_message_is_rejected_with_own_id(self):
        from datetime import datetime, timezone

        from aiogram.types import Chat, Message, User

        middleware = AllowlistMiddleware(frozenset({42}))
        event = Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=7, type="private"),
            from_user=User(id=7, is_bot=False, first_name="A"),
            text="/sumup",
        )
        handler = AsyncMock()

        with patch.object(Message, "answer", new_callable=AsyncMock) as answer:
            result = await middleware(handler, event, {})

        self.assertIsNone(result)
        handler.assert_not_awaited()
        answer.assert_awaited_once_with(
            "Нет доступа. Твой Telegram id: 7.",
            parse_mode=None,
        )

    async def test_unknown_callback_is_rejected(self):
        from aiogram.types import CallbackQuery, User

        middleware = AllowlistMiddleware(frozenset({42}))
        event = CallbackQuery(
            id="1",
            from_user=User(id=7, is_bot=False, first_name="A"),
            chat_instance="chat",
            data="picture:confirm",
        )
        handler = AsyncMock()

        with patch.object(CallbackQuery, "answer", new_callable=AsyncMock) as answer:
            result = await middleware(handler, event, {})

        self.assertIsNone(result)
        handler.assert_not_awaited()
        answer.assert_awaited_once_with(
            "Нет доступа. Твой Telegram id: 7.",
            show_alert=True,
        )

    def test_missing_user_is_not_allowed(self):
        self.assertFalse(is_allowed_telegram_id(None, frozenset({1})))
        self.assertTrue(is_allowed_telegram_id(1, frozenset({1})))
