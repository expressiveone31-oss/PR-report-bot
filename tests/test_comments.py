import unittest

from src.comments import format_comment_analysis, rank_comments, split_ranked_comments


class CommentWeightTests(unittest.TestCase):
    def test_supported_comments_keep_the_first_ten_as_high_weight(self):
        texts = [f"комментарий номер {i}" for i in range(12)]
        top, rest = split_ranked_comments(texts)
        self.assertEqual(len(top), 10)
        self.assertEqual(rest, ["комментарий номер 10", "комментарий номер 11"])

    def test_without_support_no_comment_is_called_top(self):
        top, rest = rank_comments([
            (0, "первый развёрнутый комментарий"),
            (0, "второй развёрнутый комментарий"),
        ])
        self.assertEqual(top, [])
        self.assertEqual(rest, [
            "первый развёрнутый комментарий",
            "второй развёрнутый комментарий",
        ])

    def test_more_likes_outrank_the_quiet_reply(self):
        top, rest = rank_comments([
            (1, "тихий комментарий под постом"),
            (20, "громкий комментарий под постом"),
        ])
        self.assertEqual(top, ["громкий комментарий под постом", "тихий комментарий под постом"])
        self.assertEqual(rest, [])

    def test_analysis_prompt_includes_weighted_and_remaining_comments(self):
        prompt, urls = format_comment_analysis([{
            "platform": "vk",
            "post_url": "https://vk.com/wall1_1",
            "stats": {
                "comments": 40,
                "top_comments": ["самый поддержанный комментарий"],
                "other_comments": ["ещё одна реплика из обсуждения"],
            },
        }])
        self.assertIn("Высокий вес", prompt)
        self.assertIn("Остальные собранные комментарии", prompt)
        self.assertIn("самый поддержанный комментарий", prompt)
        self.assertIn("ещё одна реплика из обсуждения", prompt)
        self.assertIn("не только верх списка", prompt)
        self.assertEqual(urls, ["https://vk.com/wall1_1"])


if __name__ == "__main__":
    unittest.main()
