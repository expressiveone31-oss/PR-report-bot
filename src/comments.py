"""Как комментарии попадают в анализ /sumup.

Собираем до ста текстов под постом. Если площадка отдала поддержку
(лайки или реакции), первые десять после сортировки — высокий вес,
остальные тоже идут в срез. Без оценки поддержки не выдумываем топ:
все собранные комментарии равноправны.
"""

MAX_COLLECTED_COMMENTS = 100
TOP_WEIGHT_COUNT = 10

HIGH_WEIGHT_HEADING = "Высокий вес — самые поддержанные:"
REST_HEADING = "Остальные собранные комментарии:"


def normalize_comments(texts: list[str], limit: int = MAX_COLLECTED_COMMENTS) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in texts:
        text = " ".join((raw or "").split())
        if len(text) <= 3 or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


def split_ranked_comments(
    texts: list[str],
    *,
    ranked: bool = True,
) -> tuple[list[str], list[str]]:
    """Возвращает (высокий вес, остальные). texts уже отсортированы по поддержке."""
    cleaned = normalize_comments(texts)
    if not cleaned or not ranked:
        return [], cleaned
    return cleaned[:TOP_WEIGHT_COUNT], cleaned[TOP_WEIGHT_COUNT:]


def comment_support(value) -> int:
    """Достаёт число лайков или реакций из поля ответа API."""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return max(value, 0)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    if isinstance(value, dict):
        for key in ("count", "likes", "like_count", "reactions_count"):
            if key in value:
                return comment_support(value.get(key))
        nested = value.get("results") or value.get("reactions") or value.get("items")
        if isinstance(nested, list):
            return sum(comment_support(item) for item in nested)
        return 0
    if isinstance(value, list):
        return sum(comment_support(item) for item in value)
    return 0


def rank_comments(scored: list[tuple[int, str]]) -> tuple[list[str], list[str]]:
    """Сортирует по поддержке. Если поддержки нет ни у кого, топ не назначается."""
    ranked = any(weight > 0 for weight, _ in scored)
    ordered = sorted(scored, key=lambda item: item[0], reverse=True) if ranked else scored
    return split_ranked_comments([text for _, text in ordered], ranked=ranked)


def format_comment_analysis(posts: list[dict]) -> tuple[str, list[str]]:
    """Текст для модели и ссылки постов в том же порядке."""
    blocks: list[str] = []
    post_urls: list[str] = []
    for post in posts:
        stats = post.get("stats") or {}
        top = list(stats.get("top_comments") or [])
        rest = list(stats.get("other_comments") or [])
        if not top and not rest:
            continue
        post_urls.append(post.get("post_url") or "")
        total = stats.get("comments") or 0
        collected = len(top) + len(rest)
        lines = [
            (
                f"ПОСТ {len(post_urls)} ({post.get('platform') or ''}), "
                f"под постом {total} комментариев, в анализ вошло {collected}:"
            )
        ]
        if top:
            lines.append(HIGH_WEIGHT_HEADING)
            lines.extend(f"  — «{text[:240]}»" for text in top)
        if rest:
            lines.append(REST_HEADING)
            lines.extend(f"  — «{text[:240]}»" for text in rest)
        blocks.append("\n".join(lines))

    if not blocks:
        return "", []

    prompt = (
        "Ниже комментарии под постами рекламной кампании. "
        "Разбери все присланные реплики, не только верх списка.\n\n"
        "ПРАВИЛА:\n"
        "- Блок «Высокий вес» — комментарии с большей поддержкой. На них опирайся в первую очередь.\n"
        "- Блок «Остальные» тоже читай. Тема, которая там повторяется, входит в срез, даже если её нет в топе.\n"
        "- Одиночная реплика из остальных не становится выводом.\n"
        "- Если блока высокого веса нет, опоры на лайки не было: важнее темы, которые повторяются.\n"
        "- Пиши о конкретных темах: что упоминали, о чём спорили, что цитировали.\n"
        "- Если упоминается сериал, фильм, бренд, персонаж — назови их по имени.\n"
        "- Если обсуждают конкретную сцену, цитату, момент — опиши, что именно.\n"
        "- Если есть юмор или мемы — скажи, какой именно.\n"
        "- Тональность нейтральная. Вместо «критика» пиши «не все поняли посыл»; "
        "вместо «споры» пиши «мнения разделились».\n"
        "- Без расплывчатых фраз: «отсылки к личностным характеристикам», «шутки и отсылки», «позитивные сигналы».\n"
        "- Структура: «ПОСТ N:» и 2–3 предложения. Используй именно «ПОСТ N:» как заголовок.\n\n"
        + "\n\n".join(blocks)
    )
    return prompt, post_urls
