"""
Telegram комментарии через telegram92 API (RapidAPI).
Host: telegram92.p.rapidapi.com

Получает комментарии к посту по ссылке вида:
  https://t.me/petrovtel/79228
  https://t.me/channel/123
"""

import re
import logging
import aiohttp
import asyncio
from dataclasses import dataclass, field
from typing import Optional
from src.comments import MAX_COLLECTED_COMMENTS, comment_support, rank_comments
from src.config import RAPIDAPI_KEY

logger = logging.getLogger(__name__)

TELEGRAM92_HOST = "telegram92.p.rapidapi.com"
TELEGRAM92_BASE = f"https://{TELEGRAM92_HOST}"
HEADERS = {
    "x-rapidapi-key": RAPIDAPI_KEY,
    "x-rapidapi-host": TELEGRAM92_HOST,
    "Content-Type": "application/json",
}


@dataclass
class TelegramCommentsResult:
    post_url: str
    top_comments: list[str] = field(default_factory=list)
    other_comments: list[str] = field(default_factory=list)
    total_count: Optional[int] = None
    error: Optional[str] = None


def _parse_tg_url(url: str) -> Optional[tuple[str, str]]:
    """Возвращает (peer, msg_id) из ссылки t.me/channel/123."""
    match = re.search(r"t\.me/([^/]+)/(\d+)", url)
    if match:
        return match.group(1), match.group(2)
    return None


async def get_post_comments(post_url: str, limit: int = MAX_COLLECTED_COMMENTS) -> TelegramCommentsResult:
    """Собирает комментарии к Telegram-посту и отделяет самые поддержанные."""
    logger.info(f"[COMMENTS DEBUG] telegram_comments.get_post_comments called for {post_url}")
    
    if not RAPIDAPI_KEY:
        logger.error(f"[COMMENTS DEBUG] RAPIDAPI_KEY not set")
        return TelegramCommentsResult(post_url=post_url, error="RAPIDAPI_KEY не задан")

    parsed = _parse_tg_url(post_url)
    if not parsed:
        logger.error(f"[COMMENTS DEBUG] Failed to parse URL: {post_url}")
        return TelegramCommentsResult(
            post_url=post_url,
            error="Не удалось распарсить ссылку Telegram",
        )

    peer, msg_id = parsed
    logger.info(f"[COMMENTS DEBUG] Parsed: peer={peer}, msg_id={msg_id}")

    try:
        async with aiohttp.ClientSession() as session:
            params = {
                "peer": peer,
                "msg_id": msg_id,
                "limit": str(limit),
                "offset": "0",
                "offset_id": "0",
            }
            async with session.get(
                f"{TELEGRAM92_BASE}/api/discuss",
                headers=HEADERS,
                params=params,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                logger.info(f"[COMMENTS DEBUG] telegram92 response status: {resp.status}")
                if resp.status == 429:
                    logger.warning(f"[COMMENTS DEBUG] telegram92 rate limit for {post_url}, retrying in 5s")
                    await asyncio.sleep(5)
                    async with session.get(
                        f"{TELEGRAM92_BASE}/api/discuss",
                        headers=HEADERS,
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as resp2:
                        if resp2.status == 204:
                            # No Content — комментариев нет, но это не ошибка
                            logger.info(f"[COMMENTS DEBUG] telegram92 returned 204 (no comments available)")
                            return TelegramCommentsResult(
                                post_url=post_url,
                                top_comments=[],
                                total_count=0,
                            )
                        elif resp2.status != 200:
                            text2 = await resp2.text()
                            return TelegramCommentsResult(
                                post_url=post_url,
                                error=f"HTTP {resp2.status} after retry: {text2[:100]}",
                            )
                        data = await resp2.json()
                elif resp.status == 204:
                    # No Content — комментариев нет, но это не ошибка
                    logger.info(f"[COMMENTS DEBUG] telegram92 returned 204 (no comments available)")
                    return TelegramCommentsResult(
                        post_url=post_url,
                        top_comments=[],
                        total_count=0,
                    )
                elif resp.status != 200:
                    text = await resp.text()
                    return TelegramCommentsResult(
                        post_url=post_url,
                        error=f"HTTP {resp.status}: {text[:100]}",
                    )
                else:
                    data = await resp.json()

        # Структура ответа: {"messages": [...], "count": N}
        messages = data.get("messages", [])
        count = data.get("count")
        logger.info(f"[COMMENTS DEBUG] telegram92 response: messages={len(messages)}, count={count}")

        scored = []
        for msg in messages[:limit]:
            text = (msg.get("message") or msg.get("text") or "").strip()
            if text and len(text) > 3:
                weight = comment_support(msg.get("reactions") or msg.get("reactions_count") or msg.get("likes"))
                scored.append((weight, text))
        top, other = rank_comments(scored)

        logger.info(
            f"[COMMENTS DEBUG] TG comments done: peer={peer}, msg_id={msg_id}, "
            f"got={len(scored)}, top={len(top)}, other={len(other)}, total={count}"
        )

        result = TelegramCommentsResult(
            post_url=post_url,
            top_comments=top,
            other_comments=other,
            total_count=count,
        )
        logger.info(f"[COMMENTS DEBUG] Returning {len(result.top_comments)} comments")
        return result

    except Exception as e:
        logger.error(f"[COMMENTS DEBUG] TG comments exception for {post_url}: {e}", exc_info=True)
        return TelegramCommentsResult(post_url=post_url, error=str(e))
