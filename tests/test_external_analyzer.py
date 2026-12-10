import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram.types import MessageEntity

from main import message_to_external_markdown
from src.analyzer.external_analyzer import (
    DESCRIPTION_PROMPT,
    SYSTEM_PROMPT,
    classify_description_reply,
    generate_external_post,
    rewrite_project_description,
    word_count,
)


def response(content: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


class ExternalAnalyzerTests(unittest.IsolatedAsyncioTestCase):
    def test_restores_text_link_with_utf16_offsets(self):
        text = "🔥 Канал принёс результат"
        # Telegram offset в UTF-16: emoji занимает два code units, затем пробел.
        entity = MessageEntity(
            type="text_link",
            offset=3,
            length=5,
            url="https://example.com/channel",
        )
        message = SimpleNamespace(text=text, entities=[entity])
        self.assertEqual(
            message_to_external_markdown(message),
            "🔥 [Канал](https://example.com/channel) принёс результат",
        )

    def test_description_prompt_rewrites_and_post_prompt_keeps_it(self):
        self.assertIn("Не вставляй его дословно", DESCRIPTION_PROMPT)
        self.assertIn("нативную интеграцию", DESCRIPTION_PROMPT)
        self.assertIn("уличного интервью", DESCRIPTION_PROMPT)
        self.assertIn("Не добавляй места", DESCRIPTION_PROMPT)
        self.assertIn("дословно", SYSTEM_PROMPT)
        self.assertNotIn("Не вставляй черновик дословно", SYSTEM_PROMPT)
        self.assertNotIn("Не вставляй его дословно", SYSTEM_PROMPT)

    def test_description_reply_is_approve_reject_or_replace(self):
        self.assertEqual(classify_description_reply("Да."), "approve")
        self.assertEqual(classify_description_reply("  ок "), "approve")
        self.assertEqual(classify_description_reply("Нет"), "reject")
        own = "В ноябре дропнули пост у блогера Патрики ТВ."
        self.assertEqual(classify_description_reply(own), "replace")

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_rewrites_description_before_the_report(self, create):
        create.return_value = response("В ноябре реализовали нативную интеграцию.")
        draft = "В ноябре дропнули пост у блогера Патрики ТВ."
        result = await rewrite_project_description(draft)
        self.assertEqual(result, "В ноябре реализовали нативную интеграцию.")
        self.assertEqual(create.await_args.kwargs["messages"][1]["content"], draft)
        self.assertIn("Не вставляй его дословно", create.await_args.kwargs["messages"][0]["content"])

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_keeps_approved_description_verbatim_in_the_post(self, create):
        create.return_value = response("Готовый пост")
        approved = "В ноябре реализовали нативную интеграцию у блогера Патрики ТВ."
        result = await generate_external_post("Внутренний отчёт", approved)
        self.assertEqual(result, "Готовый пост")
        user_message = create.await_args.kwargs["messages"][1]["content"]
        self.assertIn(approved, user_message)
        self.assertIn("УТВЕРЖДЁННОЕ ОПИСАНИЕ ПРОЕКТА", user_message)
        self.assertIn("дословно", create.await_args.kwargs["messages"][0]["content"])

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_returns_first_post_when_word_count_is_valid(self, create):
        post = " ".join(["слово"] * 130)
        create.return_value = response(post)
        result = await generate_external_post("Внутренний отчёт с фактами")
        self.assertEqual(result, post)
        self.assertEqual(create.await_count, 1)
        self.assertEqual(word_count(result), 130)

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_does_not_trim_long_post_with_required_link_lists(self, create):
        post = " ".join(["публикация"] * 300)
        create.return_value = response(post)
        result = await generate_external_post("Внутренний отчёт с фактами")
        self.assertEqual(result, post)
        self.assertEqual(create.await_count, 1)

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_returns_short_formal_post_without_expansion(self, create):
        short = " ".join(["коротко"] * 10)
        create.return_value = response(short)
        result = await generate_external_post("Внутренний отчёт с фактами")
        self.assertEqual(result, short)
        self.assertEqual(create.await_count, 1)

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_adds_organic_lines_when_the_model_skips_them(self, create):
        create.return_value = response(
            "Описание.\n\nВместо 100 просмотров получили 150.\n\n"
            "Лучше всего отработали каналы:\n• Канал"
        )
        report = (
            "Плановый paid-охват: 100\n"
            "Фактический paid-охват: 150\n"
            "Общий охват с органикой: 1 800\n"
            "Органический охват: 300 просмотров\n"
        )
        result = await generate_external_post(report, "Описание.")
        self.assertLess(result.index("Органический охват: 300 просмотров."), result.index("Лучше всего"))
        self.assertLess(result.index("Общий охват с органикой: 1 800."), result.index("Лучше всего"))

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_renames_old_paid_results_heading(self, create):
        create.return_value = response("Вступление\n\nСильные paid-результаты:\n• Канал — 10 при плане 5")
        result = await generate_external_post("Внутренний отчёт с фактами")
        self.assertIn("Лучше всего отработали каналы:", result)
        self.assertNotIn("Сильные paid-результаты:", result)

    @patch("src.analyzer.external_analyzer.client.chat.completions.create", new_callable=AsyncMock)
    async def test_uses_fact_based_fallback_when_openai_is_unavailable(self, create):
        create.side_effect = ConnectionError("Connection error")
        report = """Проект: Тест
Плановый paid-охват: 100
Фактический paid-охват: 150
Общий охват с органикой: 180
Выполнение paid-плана: 150%
Органический охват: 30 просмотров
Фактический CPV с учётом органики: 1,00 ₽

СВЕРХРЕЗУЛЬТАТЫ

[Paid](https://example.com/paid) — 150 просмотров при плане 100 (1,5× плана)

ВСЕ ПУБЛИКАЦИИ

• [Paid](https://example.com/paid)

ОРГАНИКА

• [Organic](https://example.com/organic)
"""

        result = await generate_external_post(report, "Продвигали аниме в развлекательных каналах.")

        self.assertTrue(result.startswith("Продвигали аниме в развлекательных каналах."))
        self.assertIn("Вместо 100 просмотров получили 150.", result)
        self.assertIn("Превысили план на 50%.", result)
        self.assertIn("Органический охват: 30 просмотров.", result)
        self.assertIn("Общий охват с органикой: 180.", result)
        self.assertIn("Лучше всего отработали каналы:", result)
        self.assertIn("• [Paid](https://example.com/paid) — 150 просмотров при плане 100 (1,5× плана)", result)
        self.assertNotIn("Сильные paid-результаты:", result)
        self.assertIn("Все вышедшие публикации:\n• [Paid](https://example.com/paid)", result)
        self.assertIn("Органические публикации:\n• [Organic](https://example.com/organic)", result)


if __name__ == "__main__":
    unittest.main()
