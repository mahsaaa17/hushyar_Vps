from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

FOLDER = Path("/opt/hooshyar/data/interviews")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NS = {"w": W[1:-1]}

def txt(cell):
    return "".join(x.text or "" for x in cell.findall(".//w:t", NS)).strip()

def merge(cell):
    p = cell.find("./w:tcPr/w:vMerge", NS)
    if p is None:
        return "-"
    return p.get(W + "val", "continue")

# بررسی مصاحبه شماره 2
path = next(FOLDER.glob("مصاحبه شماره 2*.docx"))
print("\n========== INTERVIEW 2 ==========")
print("FILE:", path.name)

with ZipFile(path) as z:
    root = ET.fromstring(z.read("word/document.xml"))

tables = root.findall(".//w:tbl", NS)
print("TOTAL TABLES:", len(tables))

for ti, table in enumerate(tables, 1):
    rows = table.findall("./w:tr", NS)
    print(f"\nTABLE {ti} | ROWS: {len(rows)}")
    for ri, row in enumerate(rows[:4], 1):
        cells = row.findall("./w:tc", NS)
        print("ROW", ri, "| CELLS:", len(cells))
        print("TEXT:", [txt(c)[:120] for c in cells])

# بررسی ردیف خالی مصاحبه شماره 8
path = next(FOLDER.glob("مصاحبه شماره 8*.docx"))
print("\n========== INTERVIEW 8 ==========")
print("FILE:", path.name)

with ZipFile(path) as z:
    root = ET.fromstring(z.read("word/document.xml"))

tables = root.findall(".//w:tbl", NS)
for table in tables:
    rows = table.findall("./w:tr", NS)
    if not rows:
        continue

    headers = [txt(c) for c in rows[0].findall("./w:tc", NS)]
    if headers == ["متن مصاحبه", "مفاهیم معنادار", "کد"]:
        for ri in range(18, 26):
            if ri > len(rows):
                continue
            cells = rows[ri - 1].findall("./w:tc", NS)
            print("\nROW", ri)
            for ci, cell in enumerate(cells, 1):
                print(
                    "COLUMN", ci,
                    "| MERGE:", merge(cell),
                    "| TEXT:", repr(txt(cell))
                )
        break

print("\nINSPECTION FINISHED")
