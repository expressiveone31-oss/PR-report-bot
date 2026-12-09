import io
import unittest

from openpyxl import Workbook

from src.parsers.mediaplan import MediaPlan, Post, merge_mediaplans
from src.parsers.xlsx_to_csv import xlsx_bytes_to_csv, xlsx_bytes_to_csv_sheets
from src.updater.common import content_has_post_url


def _workbook_bytes() -> bytes:
    wb = Workbook()
    cover = wb.active
    cover.title = "Обложка"
    cover["A1"] = "Проект без ссылок"

    tg = wb.create_sheet("Telegram")
    tg.append(["Канал", "Ссылка на публикацию", "Охват (факт)"])
    tg.append(["Канал А", "https://t.me/channel/101", 1000])

    vk = wb.create_sheet("VK")
    vk.append(["Канал", "Ссылка на публикацию"])
    vk.append(["Канал Б", "https://vk.com/wall-1_2"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class XlsxSheetsTests(unittest.TestCase):
    def test_reads_every_sheet(self):
        sheets = xlsx_bytes_to_csv_sheets(_workbook_bytes())
        self.assertEqual([name for name, _ in sheets], ["Обложка", "Telegram", "VK"])
        joined = "\n".join(content for _, content in sheets)
        self.assertIn("https://t.me/channel/101", joined)
        self.assertIn("https://vk.com/wall-1_2", joined)

    def test_first_sheet_helper_stays_on_the_first_nonempty_tab(self):
        content, name = xlsx_bytes_to_csv(_workbook_bytes())
        self.assertEqual(name, "Обложка")
        self.assertIn("Проект без ссылок", content)

    def test_post_link_detection_skips_cover_sheet(self):
        sheets = xlsx_bytes_to_csv_sheets(_workbook_bytes())
        posev = [name for name, content in sheets if content_has_post_url(content)]
        self.assertEqual(posev, ["Telegram", "VK"])


class MergeMediaplansTests(unittest.TestCase):
    def test_keeps_posts_from_every_sheet_and_drops_duplicate_url(self):
        first = MediaPlan(
            paid_posts=[
                Post("А", "", "telegram", "https://t.me/channel/101", planned_reach=10, cost=100),
            ],
            mp_total_actual_reach=1000,
        )
        second = MediaPlan(
            paid_posts=[
                Post("А повтор", "", "telegram", "https://t.me/channel/101", planned_reach=99),
                Post("Б", "", "vk", "https://vk.com/wall-1_2", planned_reach=20, cost=50),
            ],
            organic_posts=[
                Post("Орг", "", "telegram", "https://t.me/channel/202", is_organic=True),
            ],
            mp_total_actual_reach=500,
        )

        merged = merge_mediaplans([first, second])

        self.assertEqual(
            [post.post_url for post in merged.paid_posts],
            ["https://t.me/channel/101", "https://vk.com/wall-1_2"],
        )
        self.assertEqual(merged.paid_posts[0].planned_reach, 10)
        self.assertEqual([post.post_url for post in merged.organic_posts], ["https://t.me/channel/202"])
        self.assertEqual(merged.total_planned_reach, 30)
        self.assertEqual(merged.total_budget, 150)
        self.assertEqual(merged.mp_total_actual_reach, 1500)

    def test_skips_control_total_when_a_sheet_has_none(self):
        first = MediaPlan(mp_total_actual_reach=1000)
        second = MediaPlan()
        merged = merge_mediaplans([first, second])
        self.assertIsNone(merged.mp_total_actual_reach)
