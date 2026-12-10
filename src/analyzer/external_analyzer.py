"""Генерация короткого поста для внешнего рабочего чата из /sumup."""

import logging
import re

from openai import AsyncOpenAI

from src.config import OPENAI_API_KEY, OPENAI_MODEL, completion_kwargs

logger = logging.getLogger(__name__)

MAX_REPORT_CHARS = 50_000

client = AsyncOpenAI(api_key=OPENAI_API_KEY)

DESCRIPTION_PROMPT = """Ты редактируешь черновик описания посева для внешнего
рабочего чата. Верни только готовое описание, без заголовка и без комментариев.

Перепиши черновик спокойным формальным текстом от первого лица множественного
числа. Не вставляй его дословно и не оставляй разговорный стиль.
Сохрани факты: когда, кто, что делали, о чём спрашивали, что вручали.
Жаргон замени на нейтральные слова. Если формат однозначно читается из
текста, назови его: вопросы прохожим на камеру — уличное интервью,
публикация у блогера — нативная интеграция.
Если в черновике два такта — как прошла интеграция и чем она закончилась
для участников — раздели их на два абзаца.
Не добавляй места, людей, бренды, цифры и предметы, которых нет в черновике.
Не подменяй сказанное близким: подписка не становится промокодом.
Без оценок, эмодзи и метафор.

Образец тона, не набор фактов. Черновик: «В ноябре дропнули пост у блогера
Патрики ТВ — блогер спрашивал у прохожих, что им подарили на прошлый НГ,
снимал это на камеру. Тем, кому ничего не подарили, дарил подписку на Плюс.
Между делом спрашивал, каким они представляют идеальный корпоративный
подарок.» Описание: «В ноябре реализовали нативную интеграцию у блогера
Патрики ТВ в формате уличного интервью. Блогер общался с прохожими, задавая
вопросы о том, какие новогодние подарки они получали в прошлом году и каким
они представляют идеальный корпоративный подарок, и снимал разговор на камеру.

Участникам, которые не получали подарков, блогер дарил подписку на Плюс.»"""

SYSTEM_PROMPT = """Ты превращаешь внутренний отчёт о посеве в формальный пост для
внешнего рабочего чата. Тебе переданы уже утверждённое описание проекта и
внутренний отчёт.

Используй только факты, числа, названия и ссылки из входных данных. Не добавляй
причин, оценок или названий тайтлов от себя. Не используй эмодзи, метафоры,
крючки, разговорные слова и оценочные формулировки.

СТРУКТУРА ОБЯЗАТЕЛЬНА:
1. Первые абзацы — утверждённое описание проекта. Поставь его дословно, с теми
   же абзацами. Не переписывай, не сокращай и не дополняй.
2. Сразу после описания — блок охвата, каждая цифра с новой строки:
   плановый paid-охват, фактический paid-охват и перевыполнение плана.
   При 178% выполнения пиши «превысили план на 78%», а не «на 178%».
   Перевыполнение считай только по paid.
   Затем отдельной строкой органический охват из строки «Органический охват».
   Затем отдельной строкой фактический общий охват из строки
   «Общий охват с органикой». Эти две строки не пропускай и не складывай
   в paid-факт. Если строки в отчёте нет — не выдумывай число.
3. Добавь блок с заголовком ровно «Лучше всего отработали каналы:». Под ним укажи
   1–3 самых сильных paid-результата с названиями, ссылками, фактом и планом.
   Не используй заголовок «Сильные paid-результаты:».
4. Добавь одну деталь вовлечённости только если в отчёте есть точное сравнение с
   обычными показателями канала. Иначе пропусти этот абзац.
5. Укажи фактический CPV и плановый CPV, если оба есть.
6. В конце добавь «Все вышедшие публикации:» и ВСЕ paid-ссылки из раздела
   «ВСЕ ПУБЛИКАЦИИ». Если есть раздел «ОРГАНИКА», добавь «Органические публикации:»
   со ВСЕМИ organic-ссылками.

Telegram legacy Markdown: ссылки только в виде [Название](ссылка), жирный шрифт —
только *так*. Верни только готовый пост."""


_DESCRIPTION_APPROVE = frozenset({
    "да", "ок", "окей", "okay", "ok", "хорошо", "утверждаю",
    "годится", "оставляем", "верно", "подходит", "давай", "+",
})
_DESCRIPTION_REJECT = frozenset({
    "нет", "не", "неа", "не надо", "не нравится", "нет спасибо",
})


def classify_description_reply(text: str) -> str:
    """Ответ на предложенное описание: approve, reject или replace."""
    normalized = (text or "").strip().casefold().strip(" .,!?:;")
    if normalized in _DESCRIPTION_APPROVE:
        return "approve"
    if normalized in _DESCRIPTION_REJECT:
        return "reject"
    return "replace"


def word_count(text: str) -> int:
    return len([word for word in text.split() if word])


def _report_value(report: str, label: str) -> str:
    match = re.search(rf"^{re.escape(label)}:\s*(.+)$", report, flags=re.MULTILINE)
    return match.group(1).strip() if match else ""


def _report_section(report: str, heading: str) -> list[str]:
    match = re.search(
        rf"(?:^|\n)\s*{re.escape(heading)}\s*\n+(.*?)(?=\n\s*[А-ЯЁ][А-ЯЁ\s-]{{3,}}\s*\n|\Z)",
        report,
        flags=re.DOTALL,
    )
    if not match:
        return []
    return [line.strip() for line in match.group(1).splitlines() if line.strip().startswith("•")]


def _report_section_lines(report: str, heading: str) -> list[str]:
    match = re.search(
        rf"(?:^|\n)\s*{re.escape(heading)}\s*\n+(.*?)(?=\n\s*[А-ЯЁ][А-ЯЁ\s-]{{3,}}\s*\n|\Z)",
        report,
        flags=re.DOTALL,
    )
    if not match:
        return []
    return [line.strip() for line in match.group(1).splitlines() if line.strip()]


def _fallback_external_post(report: str, project_description: str) -> str:
    """Собирает фактический пост, когда OpenAI временно недоступен."""
    project = _report_value(report, "Проект") or "проекта"
    paid_plan = _report_value(report, "Плановый paid-охват")
    paid_actual = _report_value(report, "Фактический paid-охват")
    completion = _report_value(report, "Выполнение paid-плана")
    organic = _report_value(report, "Органический охват")
    total_with_organic = _report_value(report, "Общий охват с органикой")
    actual_cpv = _report_value(report, "Фактический CPV с учётом органики")
    planned_cpv = _report_value(report, "Плановый CPV")

    lines = [project_description.strip() or f"Результаты посева по {project}."]
    if paid_plan and paid_actual:
        lines.extend(["", f"Вместо {paid_plan} просмотров получили {paid_actual}."])
    if completion:
        match = re.search(r"(-?\d+(?:[,.]\d+)?)%", completion)
        if match:
            overperformance = float(match.group(1).replace(",", ".")) - 100
            if overperformance >= 0:
                lines.append(f"Превысили план на {overperformance:.0f}%.")
            else:
                lines.append(f"Выполнение плана составило {completion}.")
    if organic:
        lines.append(f"Органический охват: {organic}.")
    if total_with_organic:
        lines.append(f"Общий охват с органикой: {total_with_organic}.")

    strong_results = [
        line for line in _report_section_lines(report, "СВЕРХРЕЗУЛЬТАТЫ")
        if "при плане" in line.casefold()
    ][:3]
    if strong_results:
        lines.extend(["", "Лучше всего отработали каналы:"])
        lines.extend(f"• {line}" for line in strong_results)

    if actual_cpv:
        cpv_line = f"Фактический CPV: {actual_cpv}"
        if planned_cpv:
            cpv_line += f" при плановом {planned_cpv}"
        lines.extend(["", cpv_line + "."])

    paid_links = _report_section(report, "ВСЕ ПУБЛИКАЦИИ")
    organic_links = _report_section(report, "ОРГАНИКА")
    if paid_links:
        lines.extend(["", "Все вышедшие публикации:", *paid_links])
    if organic_links:
        lines.extend(["", "Органические публикации:", *organic_links])
    return "\n".join(lines)


def _ensure_organic_lines(post: str, report: str) -> str:
    """Добавляет органику и общий охват, если модель их пропустила."""
    organic = _report_value(report, "Органический охват")
    total = _report_value(report, "Общий охват с органикой")
    missing: list[str] = []
    if organic and "органическ" not in post.casefold():
        missing.append(f"Органический охват: {organic}.")
    if total and "общий охват" not in post.casefold():
        missing.append(f"Общий охват с органикой: {total}.")
    if not missing:
        return post
    block = "\n".join(missing)
    marker = "Лучше всего отработали каналы:"
    if marker in post:
        return post.replace(marker, f"{block}\n\n{marker}", 1)
    return post.rstrip() + "\n\n" + block


async def rewrite_project_description(draft: str) -> str:
    """Возвращает отредактированное описание проекта, без отчёта и цифр."""
    draft = (draft or "").strip()
    if not draft:
        raise ValueError("Описание проекта пустое")

    logger.info("Rewriting project description: chars=%s model=%s", len(draft), OPENAI_MODEL)
    response = await client.chat.completions.create(
        **completion_kwargs(temperature=0.55),
        messages=[
            {"role": "system", "content": DESCRIPTION_PROMPT},
            {"role": "user", "content": draft},
        ],
        timeout=60,
    )
    result = (response.choices[0].message.content or "").strip()
    result = re.sub(r"^```(?:\w+)?\s*|\s*```$", "", result).strip()
    if not result:
        raise ValueError("OpenAI вернул пустое описание")
    logger.info("Project description rewritten: chars=%s", len(result))
    return result


async def generate_external_post(internal_report: str, project_description: str = "") -> str:
    """Возвращает Telegram Markdown-пост из полного внутреннего отчёта."""
    internal_report = (internal_report or "").strip()
    if not internal_report:
        raise ValueError("Внутренний отчёт пуст")
    if len(internal_report) > MAX_REPORT_CHARS:
        raise ValueError(
            f"Отчёт слишком длинный: {len(internal_report):,} символов. "
            f"Лимит — {MAX_REPORT_CHARS:,}."
        )

    logger.info("Generating external post: input_chars=%s model=%s", len(internal_report), OPENAI_MODEL)
    try:
        response = await client.chat.completions.create(
            **completion_kwargs(temperature=0.55),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"УТВЕРЖДЁННОЕ ОПИСАНИЕ ПРОЕКТА:\n{project_description.strip()}\n\n"
                    f"ВНУТРЕННИЙ ОТЧЁТ:\n{internal_report}"
                ),
            },
            ],
            timeout=90,
        )
    except Exception as exc:
        logger.warning("External post generation failed, using deterministic fallback: %s", exc)
        return _fallback_external_post(internal_report, project_description)
    result = (response.choices[0].message.content or "").strip()
    result = result.replace("Сильные paid-результаты:", "Лучше всего отработали каналы:")
    result = _ensure_organic_lines(result, internal_report)
    if not result:
        raise ValueError("OpenAI вернул пустой пост")

    logger.info("External post generated: words=%s", word_count(result))
    return result
