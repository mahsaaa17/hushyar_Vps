from pathlib import Path
from zipfile import ZipFile
from collections import Counter
from docx import Document
import xml.etree.ElementTree as ET
import json

FOLDER = Path("/opt/hooshyar/data/interviews")
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

files = sorted(FOLDER.glob("*.docx"))

print(f"\nتعداد فایل‌های پیدا شده: {len(files)}")
print("=" * 75)

for path in files:
    print(f"\nفایل: {path.name}")

    try:
        doc = Document(path)

        with ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))

        tables = root.findall(".//w:body/w:tbl", NS)
        print(f"تعداد جدول‌ها: {len(tables)}")

        for ti, table in enumerate(tables, 1):
            rows = table.findall("./w:tr", NS)
            print(f"\n  جدول {ti}: {len(rows)} ردیف")

            if not rows:
                continue

            def cell_text(tc):
                return "".join(
                    node.text or ""
                    for node in tc.findall(".//w:t", NS)
                ).strip()

            first_row = rows[0]
            headers = [
                cell_text(tc)
                for tc in first_row.findall("./w:tc", NS)
            ]
            print(f"  سرستون‌ها: {headers}")

            counts = Counter()
            vmerge_count = 0
            gridspan_count = 0
            empty_rows = 0
            data_rows = rows[1:]

            for row in data_rows:
                cells = row.findall("./w:tc", NS)
                values = [cell_text(tc) for tc in cells]

                if not any(values):
                    empty_rows += 1

                for tc in cells:
                    tcpr = tc.find("./w:tcPr", NS)
                    if tcpr is not None:
                        if tcpr.find("./w:vMerge", NS) is not None:
                            vmerge_count += 1
                        if tcpr.find("./w:gridSpan", NS) is not None:
                            gridspan_count += 1

                for i, value in enumerate(values[:3]):
                    if value:
                        counts[i] += 1

            print(f"  تعداد ردیف داده: {len(data_rows)}")
            print(f"  تعداد سلول‌های غیرخالی ستون اول: {counts[0]}")
            print(f"  تعداد سلول‌های غیرخالی ستون دوم: {counts[1]}")
            print(f"  تعداد سلول‌های غیرخالی ستون سوم: {counts[2]}")
            print(f"  ردیف‌های کاملاً خالی: {empty_rows}")
            print(f"  سلول‌های دارای تگ vMerge: {vmerge_count}")
            print(f"  سلول‌های دارای تگ gridSpan: {gridspan_count}")

            if len(headers) != 3:
                print("  هشدار: تعداد ستون‌های سرستون با انتظار سه ستون متفاوت است.")

    except Exception as e:
        print(f"  خطا در خواندن فایل: {type(e).__name__}: {e}")

print("\n" + "=" * 75)
print("پایان بررسی فایل‌ها")
