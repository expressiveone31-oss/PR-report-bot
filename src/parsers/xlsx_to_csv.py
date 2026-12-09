"""
Конвертер Excel (.xlsx) → CSV строка.
Читает все вкладки.
Сохраняет значения ячеек как есть, формулы заменяет на cached_value.
"""

import csv
import io
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def _sheet_to_csv(sheet) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    for row in sheet.iter_rows(values_only=True):
        str_row = []
        for cell in row:
            if cell is None:
                str_row.append("")
            elif isinstance(cell, float):
                # Убираем лишние нули: 25000.0 → 25000
                if cell == int(cell):
                    str_row.append(str(int(cell)))
                else:
                    str_row.append(str(cell))
            else:
                str_row.append(str(cell))
        writer.writerow(str_row)
    return output.getvalue()


def xlsx_bytes_to_csv_sheets(xlsx_bytes: bytes) -> list[tuple[str, str]]:
    """Конвертирует каждую вкладку xlsx в CSV. Возвращает [(sheet_name, csv)]."""
    import openpyxl

    wb = openpyxl.load_workbook(
        io.BytesIO(xlsx_bytes),
        read_only=True,
        data_only=True,   # берём cached значения, не формулы
        keep_links=False,
    )
    sheets: list[tuple[str, str]] = []
    try:
        for sheet in wb.worksheets:
            try:
                dims = sheet.dimensions
            except AttributeError:
                dims = "n/a (read-only mode)"
            content = _sheet_to_csv(sheet)
            logger.info(f"xlsx: reading sheet '{sheet.title}', dims={dims}, len={len(content)}")
            if content.strip():
                sheets.append((sheet.title, content))
    finally:
        wb.close()
    return sheets


def xlsx_bytes_to_csv(xlsx_bytes: bytes) -> tuple[str, str]:
    """
    Конвертирует первую непустую вкладку xlsx в CSV.
    Возвращает (csv_content, sheet_name).
    """
    sheets = xlsx_bytes_to_csv_sheets(xlsx_bytes)
    if not sheets:
        return "", ""
    return sheets[0][1], sheets[0][0]
