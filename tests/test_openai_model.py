import unittest

from src.config import completion_kwargs


class CompletionKwargsTests(unittest.TestCase):
    def test_current_model_omits_temperature(self):
        kwargs = completion_kwargs("gpt-6.2-sol", temperature=0.4)
        self.assertEqual(kwargs["model"], "gpt-6.2-sol")
        self.assertEqual(kwargs["reasoning_effort"], "low")
        self.assertNotIn("temperature", kwargs)

    def test_older_model_keeps_temperature(self):
        kwargs = completion_kwargs("gpt-4o", temperature=0.2)
        self.assertEqual(kwargs, {"model": "gpt-4o", "temperature": 0.2})


if __name__ == "__main__":
    unittest.main()
